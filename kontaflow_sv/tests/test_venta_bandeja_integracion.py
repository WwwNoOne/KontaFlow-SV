"""Pruebas de integración de la parte 1 de ventas: vista previa, bandeja y checklist (KF-13.1b).

Se ejecutan contra MariaDB vía ``bench --site kf.localhost run-tests``.
Usa ``FixturesDePrueba`` con token propio, sin ``commit``, y limpia únicamente lo que crea.
"""

from __future__ import annotations

from decimal import Decimal

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.bandeja import servicio as bandeja_servicio
from kontaflow_sv.configuracion.cuentas_enlace import PAPELES_POR_CLAVE
from kontaflow_sv.ingesta import servicio_venta as ingesta_venta
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.tests.fixtures import FixturesDePrueba, forzar_estado_periodo
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte_venta,
	borrar_periodos,
)
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B
from kontaflow_sv.tests.utilidades_periodo import indicar_remanente_cero
from kontaflow_sv.tests.utilidades_venta import (
	CLAVES_CLIENTES_PRUEBA,
	construir_ccf_venta,
	construir_fe_v2,
	construir_fex_v3,
	construir_nc_venta,
	construir_nd_venta,
)

DOCTYPE_DTE_VENTA = "KontaFlow DTE Venta"
D = Decimal


def _crear_cuenta_hoja(
	company: str,
	nombre: str,
	root_type: str,
	account_type: str | None = None,
) -> str:
	madre = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": root_type, "is_group": 1},
		"name",
	)
	if not madre:
		raise AssertionError(f"La empresa {company} no tiene grupo {root_type}.")
	doc = frappe.get_doc(
		{
			"doctype": "Account",
			"company": company,
			"account_name": nombre,
			"parent_account": madre,
			"root_type": root_type,
			"account_type": account_type,
			"is_group": 0,
		}
	).insert(ignore_permissions=True)
	return doc.name


def _asignar_cuentas_enlace_venta(company: str, abbr: str) -> dict[str, str]:
	cxc_defecto = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Asset", "account_type": "Receivable", "is_group": 0},
		"name",
	) or _crear_cuenta_hoja(company, f"Clientes Defecto {abbr}", "Asset", "Receivable")
	cxc_especial = _crear_cuenta_hoja(company, f"Clientes Especial {abbr}", "Asset", "Receivable")
	ventas = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Income", "is_group": 0},
		"name",
	) or _crear_cuenta_hoja(company, f"Ventas Gravadas {abbr}", "Income", "Income Account")
	iva_cons = _crear_cuenta_hoja(company, f"IVA Debito Consumidor {abbr}", "Liability", "Tax")
	iva_contrib = _crear_cuenta_hoja(company, f"IVA Debito Contribuyentes {abbr}", "Liability", "Tax")
	iva_perc_pagar = _crear_cuenta_hoja(company, f"IVA Percibido Por Pagar {abbr}", "Liability", "Tax")
	iva_ret_favor = _crear_cuenta_hoja(company, f"IVA Retenido A Favor {abbr}", "Asset", "Tax")
	renta_favor = _crear_cuenta_hoja(company, f"Renta Retenida A Favor {abbr}", "Asset", "Tax")
	trib_esp = _crear_cuenta_hoja(company, f"Tributos Especiales Por Pagar {abbr}", "Liability", "Tax")

	frappe.db.set_value(
		"Company",
		company,
		{
			PAPELES_POR_CLAVE["clientes"].campo: cxc_defecto,
			PAPELES_POR_CLAVE["ventas"].campo: ventas,
			PAPELES_POR_CLAVE["iva_debito_consumidor"].campo: iva_cons,
			PAPELES_POR_CLAVE["iva_debito_contribuyentes"].campo: iva_contrib,
			PAPELES_POR_CLAVE["iva_percibido_por_pagar"].campo: iva_perc_pagar,
			PAPELES_POR_CLAVE["iva_retenido"].campo: iva_ret_favor,
			PAPELES_POR_CLAVE["renta_retenida_a_favor"].campo: renta_favor,
			PAPELES_POR_CLAVE["tributos_especiales_por_pagar"].campo: trib_esp,
		},
		update_modified=False,
	)
	return {
		"cxc_defecto": cxc_defecto,
		"cxc_especial": cxc_especial,
		"ventas": ventas,
		"iva_debito_consumidor": iva_cons,
		"iva_debito_contribuyentes": iva_contrib,
		"iva_percibido_por_pagar": iva_perc_pagar,
		"iva_retenido": iva_ret_favor,
		"renta_retenida_a_favor": renta_favor,
		"tributos_especiales_por_pagar": trib_esp,
	}


class TestVentaBandejaYVistaPreviaIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		cls.fx.registrar_documentos_cliente(*CLAVES_CLIENTES_PRUEBA)
		a = cls.fx.empresa("VA", NIT_EMPRESA_A)
		b = cls.fx.empresa("VB", NIT_EMPRESA_B)
		cls.empresa_a, cls.abbr_a = a.name, a.abbr
		cls.empresa_b, cls.abbr_b = b.name, b.abbr
		cls.cuentas_a = _asignar_cuentas_enlace_venta(cls.empresa_a, cls.abbr_a)
		cls.fx.asegurar_anio_fiscal(2025, cls.empresa_a)
		cls.fx.asegurar_anio_fiscal(2026, cls.empresa_a)
		cls.manager_a = cls.fx.usuario("vma", cls.empresa_a, "Accounts Manager")
		cls.user_a = cls.fx.usuario("vua", cls.empresa_a, "Accounts User")
		cls.manager_b = cls.fx.usuario("vmb", cls.empresa_b, "Accounts Manager")

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		cls.fx.limpiar()

	def setUp(self):
		frappe.set_user("Administrator")
		empresas = self.fx.nombres_de_empresas()
		borrar_dte_venta(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	def tearDown(self):
		frappe.set_user("Administrator")

	def _ingestar_venta(self, texto_json: str, *, empresa: str | None = None) -> str:
		emp = empresa or self.empresa_a
		return ingesta_venta.ingestar_dte_venta(emp, texto_json)["name"]

	def test_vista_previa_cada_tipo_de_dte_venta_y_cuenta_cxc_cliente(self):
		"""Mutación que detecta: fallar la vista previa en algún tipo (01/03/05/06/11) o ignorar ``Party Account`` del cliente."""
		dte_01 = self._ingestar_venta(construir_fe_v2(1, NIT_EMPRESA_A, fecha="2026-09-04"))
		dte_03 = self._ingestar_venta(construir_ccf_venta(2, NIT_EMPRESA_A, fecha="2026-09-05"))
		dte_05 = self._ingestar_venta(construir_nc_venta(3, NIT_EMPRESA_A, fecha="2026-09-06"))
		dte_06 = self._ingestar_venta(construir_nd_venta(4, NIT_EMPRESA_A, fecha="2026-09-07"))
		dte_11 = self._ingestar_venta(construir_fex_v3(5, NIT_EMPRESA_A, fecha="2026-09-08"))

		for tipo, nombre in (
			("01", dte_01),
			("03", dte_03),
			("05", dte_05),
			("06", dte_06),
			("11", dte_11),
		):
			with self.subTest(tipo=tipo):
				res = api.vista_previa_partida_venta(nombre)
				self.assertEqual(res["tipo_dte"], tipo)
				self.assertEqual(res["estado"], "cuadrada")
				self.assertTrue(res["cuadra"])
				self.assertTrue(res["completa"])
				self.assertEqual(res["total_debe"], res["total_haber"])
				self.assertEqual(res["problemas"], [])

		# 01 usa base sin IVA e IVA débito consumidor
		res_01 = api.vista_previa_partida_venta(dte_01)
		lineas_01 = {l["clave"]: l for l in res_01["lineas"]}
		self.assertEqual(lineas_01["ventas"]["haber"], "25.00")
		self.assertEqual(lineas_01["iva_debito"]["haber"], "3.25")
		self.assertEqual(lineas_01["iva_debito"]["cuenta"], self.cuentas_a["iva_debito_consumidor"])

		# 05 invierte Debe/Haber
		res_05 = api.vista_previa_partida_venta(dte_05)
		lineas_05 = {l["clave"]: l for l in res_05["lineas"]}
		self.assertEqual(lineas_05["clientes"]["haber"], "113.00")
		self.assertEqual(lineas_05["ventas"]["debe"], "100.00")

		# 11 incluye flete y seguro en ventas
		res_11 = api.vista_previa_partida_venta(dte_11)
		lineas_11 = {l["clave"]: l for l in res_11["lineas"]}
		self.assertEqual(lineas_11["flete"]["haber"], "50.00")
		self.assertEqual(lineas_11["seguro"]["haber"], "25.00")

		# Party Account del cliente prevalece sobre default_receivable_account
		cliente_03 = frappe.db.get_value(DOCTYPE_DTE_VENTA, dte_03, "cliente")
		cli_doc = frappe.get_doc("Customer", cliente_03)
		cli_doc.append("accounts", {"company": self.empresa_a, "account": self.cuentas_a["cxc_especial"]})
		cli_doc.save(ignore_permissions=True)

		def _restaurar_cuentas_cliente():
			frappe.set_user("Administrator")
			if frappe.db.exists("Customer", cliente_03):
				doc_cli = frappe.get_doc("Customer", cliente_03)
				doc_cli.set("accounts", [f for f in doc_cli.accounts if f.company != self.empresa_a])
				doc_cli.save(ignore_permissions=True)

		self.addCleanup(_restaurar_cuentas_cliente)

		res_03 = api.vista_previa_partida_venta(dte_03)
		lineas_03 = {l["clave"]: l for l in res_03["lineas"]}
		self.assertEqual(lineas_03["clientes"]["cuenta"], self.cuentas_a["cxc_especial"])

	def test_transiciones_bandeja_venta_bitacora_motivo_y_periodo_cerrado(self):
		"""Mutación que detecta: no registrar bitácora, omitir motivo en descarte/restauración o permitir cambios en período cerrado."""
		dte = self._ingestar_venta(construir_ccf_venta(10, NIT_EMPRESA_A, fecha="2025-03-10"))

		frappe.set_user(self.user_a)
		r1 = api.cambiar_estado_dte_venta(dte, "En revisión")
		self.assertEqual((r1["estado_anterior"], r1["estado"]), ("Recibido", "En revisión"))
		r2 = api.cambiar_estado_dte_venta(dte, "Recibido")
		self.assertEqual((r2["estado_anterior"], r2["estado"]), ("En revisión", "Recibido"))
		api.cambiar_estado_dte_venta(dte, "En revisión")

		frappe.set_user(self.manager_a)
		with self.assertRaises(frappe.ValidationError):
			api.cambiar_estado_dte_venta(dte, "Descartado", motivo="   ")
		api.cambiar_estado_dte_venta(dte, "Descartado", motivo="Factura anulada")

		# Descartado no tiene vista previa de partida
		with self.assertRaises(frappe.ValidationError):
			api.vista_previa_partida_venta(dte)

		with self.assertRaises(frappe.ValidationError):
			api.cambiar_estado_dte_venta(dte, "Recibido", motivo="")
		api.cambiar_estado_dte_venta(dte, "Recibido", motivo="Rehabilitada por auditoría")

		doc = frappe.get_doc(DOCTYPE_DTE_VENTA, dte)
		self.assertEqual(doc.estado, "Recibido")
		self.assertEqual(len(doc.bitacora), 5)

		# Período cerrado bloquea cambios
		frappe.set_user("Administrator")
		forzar_estado_periodo(doc.periodo, "Cerrado")
		frappe.set_user(self.manager_a)
		with self.assertRaises(frappe.ValidationError):
			api.cambiar_estado_dte_venta(dte, "En revisión")

	def test_traslado_de_periodo_venta_en_plazo_y_fuera_de_plazo(self):
		"""Mutación que detecta: permitir trasladar ventas fuera del plazo de 3 meses o no marcar ``fuera_de_periodo``."""
		dte = self._ingestar_venta(construir_ccf_venta(11, NIT_EMPRESA_A, fecha="2025-03-10"))
		per_abril = periodo_servicio.obtener_o_crear_periodo(self.empresa_a, 2025, 4)["name"]
		per_julio = periodo_servicio.obtener_o_crear_periodo(self.empresa_a, 2025, 7)["name"]

		frappe.set_user(self.user_a)
		destinos = api.periodos_destino_dte_venta(dte)
		nombres_destinos = [p["name"] for p in destinos]
		self.assertIn(per_abril, nombres_destinos)
		self.assertNotIn(per_julio, nombres_destinos)

		res = api.mover_dte_venta_de_periodo(dte, per_abril, motivo="Reclasificación de mes")
		self.assertEqual(res["periodo"], per_abril)
		self.assertEqual(res["fuera_de_periodo"], 1)

		with self.assertRaises(frappe.ValidationError):
			api.mover_dte_venta_de_periodo(dte, per_julio, motivo="Fuera de plazo")

	def test_descargar_original_dte_venta(self):
		"""Mutación que detecta: no devolver los bytes exactos del JSON original en ``obtener_dte_original`` para ventas."""
		crudo = construir_fe_v2(12, NIT_EMPRESA_A, fecha="2025-03-12")
		dte = self._ingestar_venta(crudo)

		frappe.set_user(self.user_a)
		nombre, contenido = bandeja_servicio.obtener_dte_original(dte, doctype=DOCTYPE_DTE_VENTA)
		codigo_gen = frappe.db.get_value(DOCTYPE_DTE_VENTA, dte, "codigo_generacion")
		self.assertEqual(nombre, f"{codigo_gen}.json")
		self.assertEqual(contenido.decode("utf-8"), crudo)

	def test_permisos_y_aislamiento_entre_empresas_en_ventas(self):
		"""Mutación que detecta: omitir control de rol o ``_tiene_acceso`` en la bandeja o vista previa de ventas."""
		dte = self._ingestar_venta(construir_ccf_venta(13, NIT_EMPRESA_A, fecha="2025-03-13"))

		# Accounts User no puede descartar
		frappe.set_user(self.user_a)
		with self.assertRaises(frappe.PermissionError):
			api.cambiar_estado_dte_venta(dte, "Descartado", motivo="Sin permiso")

		# Usuario de otra empresa no puede acceder a ninguna operación
		frappe.set_user(self.manager_b)
		with self.assertRaises(frappe.PermissionError):
			api.vista_previa_partida_venta(dte)
		with self.assertRaises(frappe.PermissionError):
			api.cambiar_estado_dte_venta(dte, "En revisión")
		with self.assertRaises(frappe.PermissionError):
			api.periodos_destino_dte_venta(dte)
		with self.assertRaises(frappe.PermissionError):
			bandeja_servicio.obtener_dte_original(dte, doctype=DOCTYPE_DTE_VENTA)

	def test_checklist_periodo_bloquea_con_ventas_pendientes_y_no_bloquea_sin_ventas(self):
		"""Mutación que detecta: no bloquear el período con ventas pendientes o bloquear cuando no hay ventas."""
		periodo = periodo_servicio.obtener_o_crear_periodo(self.empresa_a, 2025, 3)["name"]
		indicar_remanente_cero(periodo)

		# Sin ventas: no bloquea
		checklist_sin = {item["clave"]: item for item in periodo_servicio.checklist_periodo(periodo)}
		self.assertEqual(checklist_sin["dte_venta_cargados"]["valor"], 0)
		self.assertEqual(checklist_sin["dte_venta_cargados"]["estado"], "ok")
		self.assertEqual(checklist_sin["dte_venta_por_revisar"]["estado"], "ok")
		verif_sin = periodo_servicio.verificar_periodo(periodo, "Declarado")
		self.assertEqual(verif_sin["bloqueos"], [])

		# Con una venta pendiente (Recibido): bloquea
		self._ingestar_venta(construir_fe_v2(14, NIT_EMPRESA_A, fecha="2025-03-14"))
		checklist_con = {item["clave"]: item for item in periodo_servicio.checklist_periodo(periodo)}
		self.assertEqual(checklist_con["dte_venta_cargados"]["valor"], 1)
		self.assertEqual(checklist_con["dte_venta_cargados"]["estado"], "ok")
		self.assertEqual(checklist_con["dte_venta_por_revisar"]["valor"], 1)
		self.assertEqual(checklist_con["dte_venta_por_revisar"]["estado"], "bloquea")
		verif_con = periodo_servicio.verificar_periodo(periodo, "Declarado")
		self.assertTrue(any("DTE de venta sin contabilizar" in b for b in verif_con["bloqueos"]))
