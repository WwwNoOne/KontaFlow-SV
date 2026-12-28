"""Pruebas de integración de Período contable (KF-25.1).

Se ejecutan contra MariaDB vía ``bench --site kf.localhost run-tests``.
Usa ``FixturesDePrueba`` con token propio y limpia únicamente lo que crea,
incluidos ``Accounting Period``, ``Journal Entry`` y ``Fiscal Year`` propios si faltaba.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import frappe
from erpnext.accounts.doctype.accounting_period.accounting_period import ClosedAccountingPeriod
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, getdate, now_datetime, nowdate

from kontaflow_sv import api
from kontaflow_sv.ingesta import servicio as ingesta_servicio
from kontaflow_sv.kontaflow_sv.doctype.kontaflow_periodo.kontaflow_periodo import KontaFlowPeriodo
from kontaflow_sv.patches import v0_kf25_1_periodo_en_dte_compra
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.tests.fixtures import (
	FixturesDePrueba,
	ccf_con_importes,
	marcar_dte_contabilizado_para_prueba,
	nc_con_importes,
)
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte,
	borrar_facturas_compra,
	borrar_periodos,
)
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B
from kontaflow_sv.tests.utilidades_periodo import indicar_remanente_cero, registrar_acuse_prueba

DOCTYPE_DTE = "KontaFlow DTE Compra"
DOCTYPE_PERIODO = "KontaFlow Periodo"
DOCTYPE_AP = "Accounting Period"
D = Decimal


class TestPeriodoIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls._asientos_creados: list[str] = []
		cls._anio_fiscal_creado: str | None = None
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		a = cls.fx.empresa("PA", NIT_EMPRESA_A)
		b = cls.fx.empresa("PB", NIT_EMPRESA_B)
		cls.empresa_a, cls.abbr_a = a.name, a.abbr
		cls.empresa_b, cls.abbr_b = b.name, b.abbr
		cls.usuario_manager_a = cls.fx.usuario("pma", cls.empresa_a, "Accounts Manager")
		cls.usuario_user_a = cls.fx.usuario("pua", cls.empresa_a, "Accounts User")
		cls.usuario_sys_a = cls.fx.usuario("psm", cls.empresa_a, "System Manager")
		cls.usuario_manager_b = cls.fx.usuario("pmb", cls.empresa_b, "Accounts Manager")

		# Garantiza un año fiscal que cubra 2025 para probar el rechazo/aceptación de Journal Entry.
		if not frappe.db.exists(
			"Fiscal Year",
			{"year_start_date": ["<=", "2025-03-15"], "year_end_date": [">=", "2025-03-15"], "disabled": 0},
		):
			fy = frappe.get_doc(
				{
					"doctype": "Fiscal Year",
					"year": f"2025-{cls.fx.token}",
					"year_start_date": "2025-01-01",
					"year_end_date": "2025-12-31",
				}
			).insert(ignore_permissions=True)
			cls._anio_fiscal_creado = fy.name

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		for nombre_je in reversed(cls._asientos_creados):
			if frappe.db.exists("Journal Entry", nombre_je):
				frappe.delete_doc("Journal Entry", nombre_je, force=True, ignore_permissions=True)
		cls._asientos_creados.clear()
		cls.fx.limpiar()
		if cls._anio_fiscal_creado and frappe.db.exists("Fiscal Year", cls._anio_fiscal_creado):
			frappe.delete_doc("Fiscal Year", cls._anio_fiscal_creado, force=True, ignore_permissions=True)
			cls._anio_fiscal_creado = None

	def setUp(self):
		frappe.set_user("Administrator")
		for nombre_je in reversed(self._asientos_creados):
			if frappe.db.exists("Journal Entry", nombre_je):
				frappe.delete_doc("Journal Entry", nombre_je, force=True, ignore_permissions=True)
		self._asientos_creados.clear()
		empresas = self.fx.nombres_de_empresas()
		borrar_facturas_compra(empresas)
		borrar_dte(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	def tearDown(self):
		frappe.set_user("Administrator")

	def _cuentas_asiento(self, company: str) -> tuple[str, str]:
		cuentas = frappe.get_all(
			"Account",
			filters={
				"company": company,
				"is_group": 0,
				"account_type": ["not in", ["Receivable", "Payable"]],
			},
			pluck="name",
			limit=2,
		)
		self.assertEqual(len(cuentas), 2, f"Faltan cuentas hoja para construir Journal Entry en {company}")
		return cuentas[0], cuentas[1]

	def _crear_asiento_borrador(self, company: str, posting_date: str):
		cuenta_debe, cuenta_haber = self._cuentas_asiento(company)
		je = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": company,
				"posting_date": posting_date,
				"voucher_type": "Journal Entry",
				"accounts": [
					{"account": cuenta_debe, "debit_in_account_currency": 10},
					{"account": cuenta_haber, "credit_in_account_currency": 10},
				],
			}
		)
		je.insert(ignore_permissions=True)
		self._asientos_creados.append(je.name)
		return je

	def _cerrar_periodo(self, periodo_nombre: str):
		titulo = frappe.db.get_value(DOCTYPE_PERIODO, periodo_nombre, "titulo")
		indicar_remanente_cero(periodo_nombre)
		periodo_servicio.cambiar_estado_periodo(periodo_nombre, "En revisión")
		periodo_servicio.cambiar_estado_periodo(periodo_nombre, "Declarado", confirmacion=titulo)
		registrar_acuse_prueba(periodo_nombre)
		periodo_servicio.cambiar_estado_periodo(periodo_nombre, "Cerrado", confirmacion=titulo)

	# 1. La ingesta crea el período y asigna periodo
	def test_ingesta_crea_periodo_y_asigna_dte(self):
		r = ingesta_servicio.ingestar_dte_compra(
			self.empresa_a, ccf_con_importes(1, "2025-03-10", gravada="100.00")
		)
		esperado = f"{self.abbr_a}-2025-03"
		self.assertTrue(frappe.db.exists(DOCTYPE_PERIODO, esperado))
		periodo = frappe.get_doc(DOCTYPE_PERIODO, esperado)
		self.assertEqual(periodo.estado, "Abierto")
		self.assertEqual(periodo.titulo, "Marzo 2025")
		self.assertEqual(str(periodo.fecha_inicio), "2025-03-01")
		self.assertEqual(str(periodo.fecha_fin), "2025-03-31")

		dte = frappe.get_doc(DOCTYPE_DTE, r["name"])
		self.assertEqual(dte.periodo, esperado)
		self.assertEqual(dte.fuera_de_periodo, 0)

	# 2. Con el mes cerrado, el DTE va al siguiente período abierto marcado fuera_de_periodo
	def test_dte_en_mes_cerrado_va_al_siguiente_abierto_fuera_de_periodo(self):
		marzo = periodo_servicio.periodo_de(self.empresa_a, 2025, 3)["name"]
		self._cerrar_periodo(marzo)

		r = ingesta_servicio.ingestar_dte_compra(
			self.empresa_a, ccf_con_importes(2, "2025-03-15", gravada="50.00")
		)
		abril = f"{self.abbr_a}-2025-04"
		self.assertTrue(frappe.db.exists(DOCTYPE_PERIODO, abril))
		dte = frappe.get_doc(DOCTYPE_DTE, r["name"])
		self.assertEqual(dte.periodo, abril)
		self.assertEqual(dte.fuera_de_periodo, 1)

	# 3. Recorrido completo de estados con bitácora y totales conservados al reabrir
	def test_recorrido_completo_estados_y_bitacora(self):
		periodo_nombre = periodo_servicio.periodo_de(self.empresa_a, 2025, 4)["name"]
		dte = ingesta_servicio.ingestar_dte_compra(
			self.empresa_a, ccf_con_importes(3, "2025-04-05", gravada="100.00")
		)["name"]
		marcar_dte_contabilizado_para_prueba(dte)

		indicar_remanente_cero(periodo_nombre)
		periodo_servicio.cambiar_estado_periodo(periodo_nombre, "En revisión")
		periodo_servicio.cambiar_estado_periodo(periodo_nombre, "Abierto")
		periodo_servicio.cambiar_estado_periodo(periodo_nombre, "En revisión")
		periodo_servicio.cambiar_estado_periodo(periodo_nombre, "Declarado", confirmacion="Abril 2025")
		registrar_acuse_prueba(periodo_nombre)
		periodo_servicio.cambiar_estado_periodo(periodo_nombre, "Cerrado", confirmacion="Abril 2025")

		cerrado = frappe.get_doc(DOCTYPE_PERIODO, periodo_nombre)
		self.assertEqual(cerrado.estado, "Cerrado")
		congelado_previo = cerrado.congelado_en
		total_previo = D(str(cerrado.total_gravado))
		sha_previo = cerrado.libro_compras_sha256
		nombre_archivo_previo = frappe.db.get_value(
			"File",
			{
				"file_url": cerrado.libro_compras_archivo,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": periodo_nombre,
			},
			"file_name",
		)
		nombres_ventas_previos = {
			campo: frappe.db.get_value(
				"File",
				{
					"file_url": cerrado.get(campo),
					"attached_to_doctype": DOCTYPE_PERIODO,
					"attached_to_name": periodo_nombre,
				},
				"file_name",
			)
			for campo in ("libro_ventas_contrib_archivo", "libro_ventas_consumidor_archivo")
		}
		nombre_acuse_previo = frappe.db.get_value(
			"File",
			{
				"file_url": cerrado.acuse_f07,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": periodo_nombre,
			},
			"file_name",
		)
		self.assertTrue(nombre_archivo_previo)
		self.assertTrue(sha_previo)
		self.assertIsNotNone(congelado_previo)
		self.assertEqual(total_previo, D("100"))

		periodo_servicio.cambiar_estado_periodo(periodo_nombre, "En revisión", motivo="Falta un CCF")
		reabierto = frappe.get_doc(DOCTYPE_PERIODO, periodo_nombre)
		self.assertEqual(reabierto.estado, "En revisión")
		# Al reabrir se conservan los totales congelados anteriores
		self.assertEqual(D(str(reabierto.total_gravado)), total_previo)
		self.assertEqual(reabierto.congelado_en, congelado_previo)
		# Y también el anexo y el acuse del F-07 presentado (KF-14.3 §7)
		self.assertEqual(reabierto.anexo3_archivo, cerrado.anexo3_archivo)
		self.assertEqual(reabierto.anexo3_sha256, cerrado.anexo3_sha256)
		self.assertEqual(reabierto.acuse_f07, cerrado.acuse_f07)

		self.assertEqual(len(reabierto.bitacora), 8)
		pares = [(f.estado_anterior, f.estado_nuevo) for f in reabierto.bitacora]
		self.assertEqual(
			pares,
			[
				("Abierto", "Abierto"),
				("Abierto", "En revisión"),
				("En revisión", "Abierto"),
				("Abierto", "En revisión"),
				("En revisión", "Declarado"),
				("Declarado", "Declarado"),
				("Declarado", "Cerrado"),
				("Cerrado", "En revisión"),
			],
		)
		self.assertEqual(
			reabierto.bitacora[-1].motivo,
			f"Falta un CCF · Libro congelado anterior: {nombre_archivo_previo} (SHA-256 {sha_previo[:12]})"
			" · Libro de ventas a contribuyentes anterior: "
			f"{nombres_ventas_previos['libro_ventas_contrib_archivo']} "
			f"(SHA-256 {cerrado.libro_ventas_contrib_sha256[:12]})"
			" · Libro de ventas a consumidor final anterior: "
			f"{nombres_ventas_previos['libro_ventas_consumidor_archivo']} "
			f"(SHA-256 {cerrado.libro_ventas_consumidor_sha256[:12]})"
			" · Se conserva el F-07 presentado, versión 1 (Original): "
			f"acuse {nombre_acuse_previo} (SHA-256 {cerrado.acuse_f07_sha256[:12]})",
		)
		self.assertEqual(reabierto.bitacora[-1].usuario, "Administrator")
		self.assertIsNotNone(reabierto.bitacora[-1].fecha)

	# 4. El cierre congela totales por período, con nota de crédito que resta
	def test_cierre_congela_totales_con_nota_de_credito_que_resta(self):
		dte_ccf = ingesta_servicio.ingestar_dte_compra(
			self.empresa_a,
			ccf_con_importes(10, "2025-05-05", gravada="200.00", exenta="20.00", no_suj="10.00"),
		)["name"]
		dte_nc = ingesta_servicio.ingestar_dte_compra(
			self.empresa_a,
			nc_con_importes(
				11,
				fecha="2025-05-12",
				gravada="50.00",
				iva="6.50",
				percibido="0.50",
				retenido="1.00",
			),
		)["name"]
		marcar_dte_contabilizado_para_prueba(dte_ccf)
		marcar_dte_contabilizado_para_prueba(dte_nc)
		mayo = f"{self.abbr_a}-2025-05"
		self._cerrar_periodo(mayo)

		doc = frappe.get_doc(DOCTYPE_PERIODO, mayo)
		self.assertEqual(doc.cantidad_dte, 2)
		self.assertEqual(D(str(doc.total_gravado)), D("150"))
		self.assertEqual(D(str(doc.total_exento)), D("20"))
		self.assertEqual(D(str(doc.total_no_sujeto)), D("10"))
		self.assertEqual(D(str(doc.iva_credito)), D("19.5"))
		self.assertEqual(D(str(doc.iva_percibido)), D("-0.5"))
		self.assertEqual(D(str(doc.iva_retenido)), D("-1"))
		# CCF montoTotalOperacion = 200+20+10+26 = 256.00; NC montoTotalOperacion = 50+6.50 = 56.50 -> 199.50
		self.assertEqual(D(str(doc.monto_total_operacion)), D("199.5"))
		self.assertIsNotNone(doc.congelado_en)

	# 5 y 6. El cierre crea Accounting Period y bloquea Journal Entry; reabrir lo desactiva y acepta Journal Entry
	def test_cierre_bloquea_journal_entry_y_reapertura_desbloquea(self):
		marzo = periodo_servicio.periodo_de(self.empresa_a, 2025, 3)["name"]
		self._cerrar_periodo(marzo)

		nombre_ap = f"KontaFlow 2025-03 - {self.abbr_a}"
		self.assertTrue(frappe.db.exists(DOCTYPE_AP, nombre_ap))
		self.assertEqual(frappe.db.get_value(DOCTYPE_AP, nombre_ap, "disabled"), 0)

		with self.assertRaises(ClosedAccountingPeriod):
			self._crear_asiento_borrador(self.empresa_a, "2025-03-15")

		periodo_servicio.cambiar_estado_periodo(marzo, "En revisión", motivo="Corrección contable")
		self.assertTrue(frappe.db.exists(DOCTYPE_AP, nombre_ap))  # no se borra
		self.assertEqual(frappe.db.get_value(DOCTYPE_AP, nombre_ap, "disabled"), 1)

		je = self._crear_asiento_borrador(self.empresa_a, "2025-03-15")
		self.assertTrue(frappe.db.exists("Journal Entry", je.name))

	# 7. Un Accounting Period ajeno superpuesto rechaza el cierre sin modificarlo
	def test_accounting_period_ajeno_superpuesto_rechaza_cierre(self):
		ap_ajeno = frappe.new_doc(DOCTYPE_AP)
		ap_ajeno.company = self.empresa_a
		ap_ajeno.period_name = f"Cierre Externo {self.fx.token}"
		ap_ajeno.start_date = "2025-06-01"
		ap_ajeno.end_date = "2025-06-30"
		ap_ajeno.append("closed_documents", {"document_type": "Journal Entry", "closed": 1})
		ap_ajeno.insert(ignore_permissions=True)

		junio = periodo_servicio.periodo_de(self.empresa_a, 2025, 6)["name"]
		indicar_remanente_cero(junio)
		periodo_servicio.cambiar_estado_periodo(junio, "En revisión")
		periodo_servicio.cambiar_estado_periodo(junio, "Declarado", confirmacion="Junio 2025")
		registrar_acuse_prueba(junio)

		with self.assertRaises(frappe.ValidationError) as cm:
			periodo_servicio.cambiar_estado_periodo(junio, "Cerrado", confirmacion="Junio 2025")
		self.assertIn(ap_ajeno.name, str(cm.exception))

		# El período no cambió a Cerrado y el Accounting Period ajeno quedó intacto
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, junio, "estado"), "Declarado")
		self.assertEqual(frappe.db.get_value(DOCTYPE_AP, ap_ajeno.name, "disabled"), 0)

	# 8. No se puede declarar ni cerrar un mes que no ha terminado
	def test_no_se_puede_declarar_mes_en_curso(self):
		hoy = getdate(nowdate())
		actual = periodo_servicio.periodo_de(self.empresa_a, hoy.year, hoy.month)["name"]
		periodo_servicio.cambiar_estado_periodo(actual, "En revisión")
		with self.assertRaises(frappe.ValidationError) as cm:
			periodo_servicio.cambiar_estado_periodo(actual, "Declarado")
		self.assertIn("terminado", str(cm.exception).lower())
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, actual, "estado"), "En revisión")

	# 9. Cambiar estado con doc.save() se rechaza
	def test_cambiar_estado_con_save_directo_se_rechaza(self):
		julio = periodo_servicio.periodo_de(self.empresa_a, 2025, 7)["name"]
		doc = frappe.get_doc(DOCTYPE_PERIODO, julio)
		doc.estado = "En revisión"
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, julio, "estado"), "Abierto")

	# 10. Accounts User no puede declarar, cerrar ni reabrir
	def test_accounts_user_solo_puede_pasar_entre_abierto_y_en_revision(self):
		agosto = periodo_servicio.periodo_de(self.empresa_a, 2025, 8)["name"]
		frappe.set_user(self.usuario_user_a)

		periodo_servicio.cambiar_estado_periodo(agosto, "En revisión")
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, agosto, "estado"), "En revisión")

		with self.assertRaises(frappe.PermissionError):
			periodo_servicio.cambiar_estado_periodo(agosto, "Declarado")

		periodo_servicio.cambiar_estado_periodo(agosto, "Abierto")
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, agosto, "estado"), "Abierto")

		frappe.set_user("Administrator")
		indicar_remanente_cero(agosto)
		periodo_servicio.cambiar_estado_periodo(agosto, "En revisión")
		periodo_servicio.cambiar_estado_periodo(agosto, "Declarado", confirmacion="Agosto 2025")

		frappe.set_user(self.usuario_user_a)
		with self.assertRaises(frappe.PermissionError):
			periodo_servicio.cambiar_estado_periodo(agosto, "Cerrado")
		with self.assertRaises(frappe.PermissionError):
			periodo_servicio.cambiar_estado_periodo(agosto, "En revisión", motivo="Intento sin permiso")

	# 11. Usuario limitado a empresa A no ve ni cambia períodos de empresa B
	def test_aislamiento_entre_empresas(self):
		periodo_a = periodo_servicio.periodo_de(self.empresa_a, 2025, 9)["name"]
		periodo_b = periodo_servicio.periodo_de(self.empresa_b, 2025, 9)["name"]

		frappe.set_user(self.usuario_manager_a)
		visibles = [p.name for p in frappe.get_list(DOCTYPE_PERIODO, fields=["name"])]
		self.assertIn(periodo_a, visibles)
		self.assertNotIn(periodo_b, visibles)

		with self.assertRaises(frappe.PermissionError):
			periodo_servicio.cambiar_estado_periodo(periodo_b, "En revisión")
		with self.assertRaises(frappe.PermissionError):
			periodo_servicio.checklist_periodo(periodo_b)
		with self.assertRaises(frappe.PermissionError):
			periodo_servicio.periodo_de(self.empresa_b, 2025, 10)

	# 12. Parche post_model_sync es idempotente
	def test_parche_asigna_periodo_y_es_idempotente(self):
		r = ingesta_servicio.ingestar_dte_compra(
			self.empresa_a, ccf_con_importes(20, "2025-10-12", gravada="80.00")
		)
		octubre = f"{self.abbr_a}-2025-10"
		# Simula un DTE preexistente sin período (anterior a KF-25.1)
		frappe.db.set_value(DOCTYPE_DTE, r["name"], {"periodo": None, "fuera_de_periodo": 0})
		borrar_periodos([self.empresa_a], [octubre])
		self.assertFalse(frappe.db.exists(DOCTYPE_PERIODO, octubre))

		# El parche confirma tras crear los períodos; en la prueba no se confirma, para que la limpieza
		# (que no confirma) se revierta junto con todo lo demás y no queden restos en el sitio.
		with patch.object(frappe.db, "commit") as confirmar:
			v0_kf25_1_periodo_en_dte_compra.execute()
		confirmar.assert_called_once()
		self.assertTrue(frappe.db.exists(DOCTYPE_PERIODO, octubre))
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, r["name"], "periodo"), octubre)

		# Segunda ejecución: idempotente, no duplica ni falla
		modificado_antes = frappe.db.get_value(DOCTYPE_DTE, r["name"], "modified")
		with patch.object(frappe.db, "commit"):
			v0_kf25_1_periodo_en_dte_compra.execute()
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, r["name"], "periodo"), octubre)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, r["name"], "modified"), modificado_antes)

	# 13. No se borra un período con DTE asociados
	def test_no_se_borra_periodo_con_dte(self):
		ingesta_servicio.ingestar_dte_compra(
			self.empresa_a, ccf_con_importes(21, "2025-11-08", gravada="40.00")
		)
		noviembre = f"{self.abbr_a}-2025-11"
		with self.assertRaises(frappe.ValidationError):
			frappe.delete_doc(DOCTYPE_PERIODO, noviembre, ignore_permissions=True)
		self.assertTrue(frappe.db.exists(DOCTYPE_PERIODO, noviembre))

	# Checklist y contrato API
	def test_checklist_y_endpoints_api(self):
		# Un DTE normal, uno con advertencia de IVA, y uno fuera de período en 2025-04
		marzo = periodo_servicio.periodo_de(self.empresa_a, 2025, 3)["name"]
		self._cerrar_periodo(marzo)

		ingesta_servicio.ingestar_dte_compra(
			self.empresa_a, ccf_con_importes(30, "2025-04-02", gravada="100.00")
		)
		ingesta_servicio.ingestar_dte_compra(
			self.empresa_a, ccf_con_importes(31, "2025-04-03", gravada="100.00", iva="20.00")
		)
		ingesta_servicio.ingestar_dte_compra(
			self.empresa_a, ccf_con_importes(32, "2025-03-20", gravada="50.00")
		)
		abril = f"{self.abbr_a}-2025-04"
		items = {item["clave"]: item for item in api.checklist_periodo(abril)}
		self.assertEqual(items["dte_compra_cargados"]["valor"], 3)
		self.assertEqual(items["dte_compra_cargados"]["estado"], "ok")
		self.assertEqual(items["dte_con_advertencias"]["valor"], 1)
		self.assertEqual(items["dte_con_advertencias"]["estado"], "aviso")
		self.assertEqual(items["dte_fuera_de_periodo"]["valor"], 1)
		self.assertEqual(items["dte_fuera_de_periodo"]["estado"], "aviso")

		self.assertIn(api.cambiar_estado_periodo, frappe.whitelisted)
		self.assertEqual(
			frappe.allowed_http_methods_for_whitelisted_func[api.cambiar_estado_periodo], ("POST",)
		)
		self.assertIn(api.periodo_de, frappe.whitelisted)
		self.assertEqual(frappe.allowed_http_methods_for_whitelisted_func[api.periodo_de], ("POST",))
		self.assertIn(api.checklist_periodo, frappe.whitelisted)

	# 14. Protección de totales congelados, congelado_en y bitácora (System Manager)
	def test_system_manager_no_puede_alterar_congelados_ni_bitacora_pero_si_notas(self):
		dte = ingesta_servicio.ingestar_dte_compra(
			self.empresa_a, ccf_con_importes(40, "2025-05-08", gravada="100.00")
		)["name"]
		marcar_dte_contabilizado_para_prueba(dte)
		mayo = f"{self.abbr_a}-2025-05"
		self._cerrar_periodo(mayo)

		frappe.set_user(self.usuario_sys_a)

		# notas sigue siendo editable manualmente
		doc = frappe.get_doc(DOCTYPE_PERIODO, mayo)
		doc.notas = "Nota de cierre revisada"
		doc.save()
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, mayo, "notas"), "Nota de cierre revisada")

		# Alterar un total congelado se rechaza
		doc = frappe.get_doc(DOCTYPE_PERIODO, mayo)
		total_original = D(str(doc.total_gravado))
		doc.total_gravado = float(total_original + D("50"))
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		self.assertEqual(D(str(frappe.db.get_value(DOCTYPE_PERIODO, mayo, "total_gravado"))), total_original)

		# Alterar congelado_en se rechaza
		doc = frappe.get_doc(DOCTYPE_PERIODO, mayo)
		congelado_original = doc.congelado_en
		doc.congelado_en = add_to_date(congelado_original, hours=1)
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, mayo, "congelado_en"), congelado_original)

		# Editar una fila de la bitácora se rechaza
		doc = frappe.get_doc(DOCTYPE_PERIODO, mayo)
		motivo_original = doc.bitacora[0].motivo or ""
		doc.bitacora[0].motivo = "Motivo alterado"
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		recargado = frappe.get_doc(DOCTYPE_PERIODO, mayo)
		self.assertEqual(recargado.bitacora[0].motivo or "", motivo_original)

		# Borrar una fila de la bitácora se rechaza
		cantidad_filas = len(recargado.bitacora)
		recargado.bitacora.pop()
		with self.assertRaises(frappe.ValidationError):
			recargado.save()
		self.assertEqual(len(frappe.get_doc(DOCTYPE_PERIODO, mayo).bitacora), cantidad_filas)

		# Añadir una fila de bitácora manualmente se rechaza
		doc = frappe.get_doc(DOCTYPE_PERIODO, mayo)
		doc.append(
			"bitacora",
			{
				"fecha": now_datetime(),
				"usuario": self.usuario_sys_a,
				"estado_anterior": "Cerrado",
				"estado_nuevo": "Cerrado",
				"motivo": "Entrada manual",
			},
		)
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		self.assertEqual(len(frappe.get_doc(DOCTYPE_PERIODO, mayo).bitacora), cantidad_filas)

		# Período nuevo con totales, congelado_en o bitácora también se rechaza
		for campos_extra in (
			{"total_gravado": 10},
			{"congelado_en": now_datetime()},
			{
				"bitacora": [
					{
						"fecha": now_datetime(),
						"usuario": self.usuario_sys_a,
						"estado_anterior": "Abierto",
						"estado_nuevo": "Abierto",
						"motivo": "Manual",
					}
				]
			},
		):
			nuevo = frappe.new_doc(DOCTYPE_PERIODO)
			nuevo.update({"company": self.empresa_a, "anio": 2025, "mes": 1, **campos_extra})
			with self.assertRaises(frappe.ValidationError):
				nuevo.insert()

	# 15. Con escrituras previas en la transacción, un choque en obtener_o_crear_periodo no revierte
	def test_obtener_o_crear_periodo_con_escritura_previa_no_revierte_transaccion(self):
		febrero = periodo_servicio.periodo_de(self.empresa_a, 2025, 2)["name"]

		# Escritura previa en la transacción actual
		frappe.db.set_value(DOCTYPE_PERIODO, febrero, "notas", "Escritura previa intacta")
		self.assertGreater(frappe.db.transaction_writes, 0)

		enero_nombre = f"{self.abbr_a}-2025-01"
		externo = {
			"name": enero_nombre,
			"company": self.empresa_a,
			"anio": 2025,
			"mes": 1,
			"titulo": "Enero 2025",
			"estado": "Abierto",
			"fecha_inicio": "2025-01-01",
			"fecha_fin": "2025-01-31",
		}

		def leer_simulado(nombre: str, conexion_propia: bool = False):
			return externo if conexion_propia else None

		with (
			patch.object(
				KontaFlowPeriodo,
				"insert",
				side_effect=frappe.DuplicateEntryError(DOCTYPE_PERIODO, enero_nombre),
			),
			patch.object(periodo_servicio, "_leer_periodo", side_effect=leer_simulado),
		):
			with self.assertRaises(frappe.ValidationError) as cm:
				periodo_servicio.obtener_o_crear_periodo(self.empresa_a, 2025, 1)

		self.assertIn("Otro usuario creó el mismo período al mismo tiempo", str(cm.exception))
		self.assertEqual(
			frappe.db.get_value(DOCTYPE_PERIODO, febrero, "notas"),
			"Escritura previa intacta",
		)

	# 16. Atomicidad del cierre: si falla el guardado del período, se revierte el Accounting Period y no queda archivo huérfano
	def test_cierre_atomico_revierte_accounting_period_si_falla_guardado(self):
		"""Mutación que detecta: no revertir el savepoint (dejar Accounting Period o File) o dejar el .xlsx huérfano en disco."""
		abril = periodo_servicio.periodo_de(self.empresa_a, 2025, 4)["name"]
		indicar_remanente_cero(abril)
		periodo_servicio.cambiar_estado_periodo(abril, "En revisión")
		periodo_servicio.cambiar_estado_periodo(abril, "Declarado", confirmacion="Abril 2025")
		res_acuse = registrar_acuse_prueba(abril)
		url_acuse = res_acuse["acuse_f07"]

		nombre_ap = f"KontaFlow 2025-04 - {self.abbr_a}"
		self.assertFalse(frappe.db.exists(DOCTYPE_AP, nombre_ap))

		carpeta_privada = Path(frappe.get_site_path("private", "files"))
		definitivos_antes = (
			{p.name for p in carpeta_privada.glob("*_definitivo*.xlsx") if self.empresa_a in p.name}
			if carpeta_privada.is_dir()
			else set()
		)

		ap_creado_antes_del_fallo = False
		file_creado_antes_del_fallo = False

		def fallar_guardado(_self, *args, **kwargs):
			nonlocal ap_creado_antes_del_fallo, file_creado_antes_del_fallo
			ap_creado_antes_del_fallo = bool(frappe.db.exists(DOCTYPE_AP, nombre_ap))
			file_creado_antes_del_fallo = bool(
				frappe.db.exists(
					"File",
					{
						"attached_to_doctype": DOCTYPE_PERIODO,
						"attached_to_name": abril,
						"file_url": ["!=", url_acuse],
					},
				)
			)
			raise RuntimeError("Fallo simulado al guardar el período")

		with patch.object(KontaFlowPeriodo, "save", fallar_guardado):
			with self.assertRaises(RuntimeError):
				periodo_servicio.cambiar_estado_periodo(abril, "Cerrado", confirmacion="Abril 2025")

		self.assertTrue(ap_creado_antes_del_fallo)
		self.assertTrue(file_creado_antes_del_fallo)
		self.assertFalse(frappe.db.exists(DOCTYPE_AP, nombre_ap))
		self.assertFalse(
			frappe.db.exists(
				"File",
				{
					"attached_to_doctype": DOCTYPE_PERIODO,
					"attached_to_name": abril,
					"file_url": ["!=", url_acuse],
				},
			)
		)
		definitivos_despues = (
			{p.name for p in carpeta_privada.glob("*_definitivo*.xlsx") if self.empresa_a in p.name}
			if carpeta_privada.is_dir()
			else set()
		)
		self.assertEqual(definitivos_despues - definitivos_antes, set())
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, abril, "estado"), "Declarado")
