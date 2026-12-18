"""Pruebas de integración de la parte 2 de ventas: factura de venta, control GL, lote y checklist (KF-13.1b).

Se ejecutan contra MariaDB vía ``bench --site kf.localhost run-tests``.
Usa ``FixturesDePrueba`` con token propio y limpia únicamente lo que crea.
"""

from __future__ import annotations

import re
from decimal import Decimal

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.factura_venta.reglas import (
	DOCTYPE_DTE_VENTA,
	DOCTYPE_FACTURA_VENTA,
	MENSAJE_ENLACE_MANUAL,
	MENSAJE_LOTE_CON_ADVERTENCIAS,
	MENSAJE_LOTE_DESCARTADO,
	MENSAJE_LOTE_YA_CONTABILIZADO,
	MENSAJE_PIE_NO_CONTABILIZO,
	MENSAJE_SIN_CLIENTE_FACTURA,
	RESULTADO_CONTABILIZADO,
	RESULTADO_OMITIDO,
	es_clave_impuesto_venta,
)
from kontaflow_sv.factura_venta.servicio import instalar_campos_factura_venta
from kontaflow_sv.ingesta import servicio_venta as ingesta_venta
from kontaflow_sv.partida.servicio_venta import calcular_partida_dte_venta
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.tests.fixtures import FixturesDePrueba, forzar_estado_periodo
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte_venta,
	borrar_facturas_venta,
	borrar_periodos,
)
from kontaflow_sv.tests.test_venta_bandeja_integracion import _asignar_cuentas_enlace_venta
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B
from kontaflow_sv.tests.utilidades_periodo import (
	fijar_tipo_ingreso_empresa,
	indicar_remanente_cero,
	restaurar_tipo_ingreso_empresa,
)
from kontaflow_sv.tests.utilidades_venta import (
	CLAVES_CLIENTES_PRUEBA,
	construir_ccf_venta,
	construir_ccf_venta_con_percepcion_y_retenciones,
	construir_fe_v2,
	construir_fe_v2_con_fovial_y_cotrans,
	construir_fex_v3,
	construir_nc_venta,
	construir_nd_venta,
)

D = Decimal


def _resumen_gl_por_cuenta(voucher_no: str) -> dict[str, tuple[Decimal, Decimal]]:
	filas = frappe.get_all(
		"GL Entry",
		filters={"voucher_type": DOCTYPE_FACTURA_VENTA, "voucher_no": voucher_no, "is_cancelled": 0},
		fields=["account", "debit", "credit"],
		limit_page_length=0,
	)
	acumulado: dict[str, list[Decimal]] = {}
	for fila in filas:
		cuenta = fila["account"]
		if cuenta not in acumulado:
			acumulado[cuenta] = [D("0.00"), D("0.00")]
		acumulado[cuenta][0] += D(str(fila["debit"])).quantize(D("0.01"))
		acumulado[cuenta][1] += D(str(fila["credit"])).quantize(D("0.01"))
	return {cuenta: (par[0], par[1]) for cuenta, par in acumulado.items()}


def _resumen_partida_por_cuenta(partida: dict) -> dict[str, tuple[Decimal, Decimal]]:
	acumulado: dict[str, list[Decimal]] = {}
	for linea in partida["lineas"]:
		cuenta = linea["cuenta"]
		if cuenta not in acumulado:
			acumulado[cuenta] = [D("0.00"), D("0.00")]
		acumulado[cuenta][0] += linea["debe"]
		acumulado[cuenta][1] += linea["haber"]
	return {cuenta: (par[0], par[1]) for cuenta, par in acumulado.items()}


class TestFacturaVentaIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		instalar_campos_factura_venta()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		cls.fx.registrar_documentos_cliente(*CLAVES_CLIENTES_PRUEBA)
		a = cls.fx.empresa("FVA", NIT_EMPRESA_A)
		b = cls.fx.empresa("FVB", NIT_EMPRESA_B)
		cls.empresa_a, cls.abbr_a = a.name, a.abbr
		cls.empresa_b, cls.abbr_b = b.name, b.abbr
		cls.cuentas_a = _asignar_cuentas_enlace_venta(cls.empresa_a, cls.abbr_a)
		cls.fx.asegurar_anio_fiscal(2025, cls.empresa_a)
		cls.fx.asegurar_anio_fiscal(2026, cls.empresa_a)
		cls.manager_a = cls.fx.usuario("fvma", cls.empresa_a, "Accounts Manager")
		cls.user_a = cls.fx.usuario("fvua", cls.empresa_a, "Accounts User")
		cls.sys_manager_a = cls.fx.usuario("fvsm", cls.empresa_a, "System Manager")
		cls.manager_b = cls.fx.usuario("fvmb", cls.empresa_b, "Accounts Manager")

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		cls.fx.limpiar()
		# El lote confirma (commit) cada DTE contabilizado: sin confirmar la limpieza, el rollback final
		# del ejecutor de pruebas la desharía y quedarían restos (como en test_factura_compra_lote_integracion).
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		empresas = self.fx.nombres_de_empresas()
		borrar_facturas_venta(empresas, nombres_eliminados=self.fx.facturas_eliminadas)
		borrar_dte_venta(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	def tearDown(self):
		frappe.set_user("Administrator")

	def _ingestar(self, texto_json: str) -> str:
		return ingesta_venta.ingestar_dte_venta(self.empresa_a, texto_json)["name"]

	def _crear_contabilizar_y_verificar_gl(self, dte_name: str) -> str:
		dte_doc = frappe.get_doc(DOCTYPE_DTE_VENTA, dte_name)
		partida, _moneda = calcular_partida_dte_venta(dte_doc)
		self.assertEqual(partida["estado"], "cuadrada")

		creada = api.crear_factura_venta(dte_name)
		factura_name = creada["factura"]
		self.assertEqual(creada["estado"], "Aprobado")

		factura = frappe.get_doc(DOCTYPE_FACTURA_VENTA, factura_name)
		factura.submit()

		dte_actualizado = frappe.get_doc(DOCTYPE_DTE_VENTA, dte_name)
		self.assertEqual(dte_actualizado.estado, "Contabilizado")
		self.assertEqual(dte_actualizado.factura_venta, factura_name)

		self.assertEqual(_resumen_gl_por_cuenta(factura_name), _resumen_partida_por_cuenta(partida))
		return factura_name

	def test_libro_mayor_exacto_fe_01(self):
		"""Mutación que detecta: errar la base sin IVA o la cuenta de IVA consumidor en ``Sales Invoice`` 01."""
		dte = self._ingestar(construir_fe_v2(101, NIT_EMPRESA_A, fecha="2026-09-04"))
		self._crear_contabilizar_y_verificar_gl(dte)

	def test_libro_mayor_exacto_ccf_03_con_percepcion_y_retenciones(self):
		"""Mutación que detecta: invertir el signo de percepción, retención de IVA o renta retenida en el GL de 03."""
		dte = self._ingestar(
			construir_ccf_venta_con_percepcion_y_retenciones(102, NIT_EMPRESA_A, fecha="2026-09-05")
		)
		self._crear_contabilizar_y_verificar_gl(dte)

	def test_libro_mayor_exacto_nc_05(self):
		"""Mutación que detecta: no invertir los asientos del GL en la nota de crédito de venta 05."""
		dte = self._ingestar(construir_nc_venta(103, NIT_EMPRESA_A, fecha="2026-09-06"))
		self._crear_contabilizar_y_verificar_gl(dte)

	def test_libro_mayor_exacto_nd_06(self):
		"""Mutación que detecta: tratar la nota de débito 06 como devolución en ``Sales Invoice``."""
		dte = self._ingestar(construir_nd_venta(104, NIT_EMPRESA_A, fecha="2026-09-07"))
		self._crear_contabilizar_y_verificar_gl(dte)

	def test_libro_mayor_exacto_fex_11_con_flete_y_seguro(self):
		"""Mutación que detecta: omitir flete/seguro o aplicar impuestos por defecto en la FEX 11."""
		dte = self._ingestar(construir_fex_v3(105, NIT_EMPRESA_A, fecha="2026-09-08"))
		self._crear_contabilizar_y_verificar_gl(dte)

	def test_libro_mayor_exacto_venta_con_fovial_y_cotrans(self):
		"""Mutación que detecta: no contabilizar FOVIAL (D1) y COTRANS (C8) en ``tributos_especiales_por_pagar``."""
		dte = self._ingestar(construir_fe_v2_con_fovial_y_cotrans(106, NIT_EMPRESA_A, fecha="2026-09-09"))
		self._crear_contabilizar_y_verificar_gl(dte)

	def test_cabecera_factura_venta_creada_desde_dte(self):
		"""Mutación que detecta: omitir banderas de cabecera de ``Sales Invoice`` o agregar impuestos ajenos a la partida."""
		dte = self._ingestar(construir_ccf_venta(120, NIT_EMPRESA_A, fecha="2026-09-10"))
		dte_doc = frappe.get_doc(DOCTYPE_DTE_VENTA, dte)
		partida, _moneda = calcular_partida_dte_venta(dte_doc)
		cuentas_impuesto_partida = [
			linea["cuenta"] for linea in partida["lineas"] if es_clave_impuesto_venta(linea["clave"])
		]

		factura_name = api.crear_factura_venta(dte)["factura"]
		inv = frappe.get_doc(DOCTYPE_FACTURA_VENTA, factura_name)

		self.assertEqual(inv.docstatus, 0)
		self.assertFalse(inv.taxes_and_charges)
		self.assertEqual(int(inv.ignore_pricing_rule), 1)
		self.assertEqual(int(inv.update_stock), 0)
		self.assertEqual(int(inv.is_pos), 0)
		self.assertEqual(int(inv.disable_rounded_total), 1)
		self.assertEqual(str(inv.due_date), str(inv.posting_date))
		self.assertEqual(inv.kf_dte_venta, dte)
		self.assertEqual([fila.account_head for fila in inv.taxes], cuentas_impuesto_partida)

	def test_control_rechaza_factura_alterada_en_importe(self):
		"""Mutación que detecta: permitir contabilizar una ``Sales Invoice`` cuyo importe fue alterado respecto al DTE."""
		dte = self._ingestar(construir_ccf_venta(107, NIT_EMPRESA_A, fecha="2026-09-10"))
		factura_name = api.crear_factura_venta(dte)["factura"]

		inv = frappe.get_doc(DOCTYPE_FACTURA_VENTA, factura_name)
		inv.items[0].rate = inv.items[0].rate + 1
		inv.save(ignore_permissions=True)

		with self.assertRaisesRegex(frappe.ValidationError, r"El total de la factura") as ctx:
			inv.submit()
		self.assertIn(MENSAJE_PIE_NO_CONTABILIZO, str(ctx.exception))

	def test_control_rechaza_factura_alterada_en_cuenta_debit_to(self):
		"""Mutación que detecta: permitir contabilizar una ``Sales Invoice`` con ``debit_to`` distinta a la del DTE."""
		dte = self._ingestar(construir_ccf_venta(121, NIT_EMPRESA_A, fecha="2026-09-10"))
		factura_name = api.crear_factura_venta(dte)["factura"]

		inv = frappe.get_doc(DOCTYPE_FACTURA_VENTA, factura_name)
		inv.debit_to = self.cuentas_a["cxc_especial"]
		inv.save(ignore_permissions=True)

		with self.assertRaisesRegex(frappe.ValidationError, r"La cuenta de Clientes de la factura") as ctx:
			inv.submit()
		self.assertIn(MENSAJE_PIE_NO_CONTABILIZO, str(ctx.exception))

	def test_control_rechaza_factura_alterada_en_fecha_fuera_de_periodo(self):
		"""Mutación que detecta: permitir contabilizar una ``Sales Invoice`` con ``posting_date`` fuera del período."""
		dte = self._ingestar(construir_ccf_venta(122, NIT_EMPRESA_A, fecha="2026-09-10"))
		factura_name = api.crear_factura_venta(dte)["factura"]

		inv = frappe.get_doc(DOCTYPE_FACTURA_VENTA, factura_name)
		inv.posting_date = "2026-10-05"
		inv.due_date = "2026-10-05"
		inv.set("payment_schedule", [])
		inv.save(ignore_permissions=True)

		with self.assertRaisesRegex(frappe.ValidationError, r"está fuera del período") as ctx:
			inv.submit()
		self.assertIn(MENSAJE_PIE_NO_CONTABILIZO, str(ctx.exception))

	def test_rechazo_crear_factura_venta_rol_sin_permiso(self):
		"""Un System Manager sin rol de Contabilidad no puede crear la factura y el DTE no cambia.

		ERPNext no da permiso de creación de ``Sales Invoice`` a System Manager, así que el rechazo llega
		al insertar la factura, después de ``ROLES_REVISION`` (System Manager es rol de revisión), igual
		que en compras con ``Purchase Invoice``. Mutación que detecta: crear la factura con
		``ignore_permissions`` o dejar el DTE en «Aprobado» sin factura.
		"""
		dte = self._ingestar(construir_fe_v2(123, NIT_EMPRESA_A, fecha="2026-09-10"))
		frappe.set_user(self.sys_manager_a)
		with self.assertRaises(frappe.PermissionError):
			api.crear_factura_venta(dte)
		frappe.set_user("Administrator")
		self.assertFalse(frappe.db.get_value(DOCTYPE_DTE_VENTA, dte, "factura_venta"))
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE_VENTA, dte, "estado"), "Recibido")
		self.assertFalse(frappe.db.exists("Sales Invoice", {"kf_dte_venta": dte}))

	def test_rechazo_crear_factura_venta_ya_creada(self):
		"""Mutación que detecta: permitir crear una segunda factura de venta sobre el mismo DTE."""
		dte = self._ingestar(construir_fe_v2(124, NIT_EMPRESA_A, fecha="2026-09-10"))
		factura_name = api.crear_factura_venta(dte)["factura"]
		with self.assertRaisesRegex(
			frappe.ValidationError,
			re.escape(f"El DTE ya tiene la factura de venta «{factura_name}» enlazada."),
		):
			api.crear_factura_venta(dte)

	def test_rechazo_crear_factura_venta_dte_descartado(self):
		"""Mutación que detecta: permitir crear factura de venta desde un DTE en estado «Descartado»."""
		dte = self._ingestar(construir_fe_v2(125, NIT_EMPRESA_A, fecha="2026-09-10"))
		api.cambiar_estado_dte_venta(dte, "Descartado", motivo="Anulado de prueba")
		with self.assertRaisesRegex(
			frappe.ValidationError,
			re.escape(
				"No puede crear la factura de venta de un DTE en estado «Descartado»; "
				"solo se admiten DTE en «Recibido» o «En revisión»."
			),
		):
			api.crear_factura_venta(dte)

	def test_rechazo_crear_factura_venta_dte_contabilizado(self):
		"""Mutación que detecta: permitir crear factura de venta desde un DTE en estado «Contabilizado»."""
		dte = self._ingestar(construir_fe_v2(126, NIT_EMPRESA_A, fecha="2026-09-10"))
		frappe.db.set_value(
			DOCTYPE_DTE_VENTA,
			dte,
			{"estado": "Contabilizado", "factura_venta": None},
			update_modified=False,
		)
		with self.assertRaisesRegex(
			frappe.ValidationError,
			re.escape(
				"No puede crear la factura de venta de un DTE en estado «Contabilizado»; "
				"solo se admiten DTE en «Recibido» o «En revisión»."
			),
		):
			api.crear_factura_venta(dte)

	def test_rechazo_crear_factura_venta_periodo_no_editable(self):
		"""Mutación que detecta: permitir crear factura de venta cuando el período del DTE está «Declarado»."""
		dte = self._ingestar(construir_fe_v2(127, NIT_EMPRESA_A, fecha="2026-09-10"))
		periodo = frappe.db.get_value(DOCTYPE_DTE_VENTA, dte, "periodo")
		forzar_estado_periodo(periodo, "Declarado")
		with self.assertRaisesRegex(
			frappe.ValidationError,
			re.escape(
				f"No puede modificar este DTE porque el período Septiembre 2026 ({periodo}) "
				"está en estado «Declarado»."
			),
		):
			api.crear_factura_venta(dte)

	def test_rechazo_crear_factura_venta_sin_cliente(self):
		"""Mutación que detecta: permitir crear factura de venta cuando el DTE no tiene cliente enlazado."""
		dte = self._ingestar(construir_fe_v2(128, NIT_EMPRESA_A, fecha="2026-09-10"))
		frappe.db.set_value(DOCTYPE_DTE_VENTA, dte, "cliente", None, update_modified=False)
		with self.assertRaisesRegex(frappe.ValidationError, re.escape(MENSAJE_SIN_CLIENTE_FACTURA)):
			api.crear_factura_venta(dte)

	def test_rechazo_crear_factura_venta_partida_no_cuadrada(self):
		"""Mutación que detecta: permitir crear factura de venta cuando la partida del DTE no está cuadrada."""
		dte = self._ingestar(construir_ccf_venta(129, NIT_EMPRESA_A, fecha="2026-09-10"))
		frappe.db.set_value(DOCTYPE_DTE_VENTA, dte, "total_pagar", 999.00, update_modified=False)
		with self.assertRaisesRegex(frappe.ValidationError, r"La partida no cuadra") as ctx:
			api.crear_factura_venta(dte)
		self.assertIn("<ul>", str(ctx.exception))
		self.assertIn("<li>", str(ctx.exception))

	def test_eliminar_borrador_factura_venta_devuelve_dte_a_en_revision(self):
		"""Mutación que detecta: no devolver el DTE a «En revisión» ni limpiar ``factura_venta`` al borrar el borrador."""
		dte = self._ingestar(construir_fe_v2(108, NIT_EMPRESA_A, fecha="2026-09-11"))
		factura_name = api.crear_factura_venta(dte)["factura"]
		self.fx.facturas_eliminadas.append(factura_name)
		frappe.delete_doc(DOCTYPE_FACTURA_VENTA, factura_name, ignore_permissions=True)

		doc = frappe.get_doc(DOCTYPE_DTE_VENTA, dte)
		self.assertEqual(doc.estado, "En revisión")
		self.assertFalse(doc.factura_venta)

	def test_cancelar_factura_venta_contabilizada_devuelve_dte_a_en_revision(self):
		"""Mutación que detecta: no devolver el DTE a «En revisión» ni limpiar ``factura_venta`` al cancelar la factura."""
		dte = self._ingestar(construir_fe_v2(109, NIT_EMPRESA_A, fecha="2026-09-12"))
		factura_name = self._crear_contabilizar_y_verificar_gl(dte)
		factura = frappe.get_doc(DOCTYPE_FACTURA_VENTA, factura_name)
		factura.cancel()

		doc = frappe.get_doc(DOCTYPE_DTE_VENTA, dte)
		self.assertEqual(doc.estado, "En revisión")
		self.assertFalse(doc.factura_venta)

	def test_validate_rechaza_enlace_manual_kf_dte_venta_en_factura_nueva(self):
		"""Mutación que detecta: permitir insertar una ``Sales Invoice`` nueva con ``kf_dte_venta`` puesto a mano."""
		dte = self._ingestar(construir_fe_v2(110, NIT_EMPRESA_A, fecha="2026-09-13"))
		cliente = frappe.db.get_value(DOCTYPE_DTE_VENTA, dte, "cliente")
		cost_center = frappe.get_cached_value("Company", self.empresa_a, "cost_center")

		manual_con_enlace = frappe.get_doc(
			{
				"doctype": DOCTYPE_FACTURA_VENTA,
				"company": self.empresa_a,
				"customer": cliente,
				"kf_dte_venta": dte,
				"posting_date": "2026-09-13",
				"set_posting_time": 1,
				"due_date": "2026-09-13",
				"debit_to": self.cuentas_a["cxc_defecto"],
				"disable_rounded_total": 1,
				"update_stock": 0,
				"items": [
					{
						"item_name": "Servicio manual",
						"description": "Servicio manual",
						"qty": 1,
						"rate": 50.0,
						"income_account": self.cuentas_a["ventas"],
						"uom": "Nos",
						"cost_center": cost_center,
					}
				],
			}
		)
		with self.assertRaisesRegex(frappe.ValidationError, re.escape(MENSAJE_ENLACE_MANUAL)):
			manual_con_enlace.insert(ignore_permissions=True)

	def test_validate_rechaza_cambiar_kf_dte_venta_en_factura_existente(self):
		"""Mutación que detecta: no comprobar cambios de ``kf_dte_venta`` en una ``Sales Invoice`` ya guardada."""
		dte = self._ingestar(construir_fe_v2(130, NIT_EMPRESA_A, fecha="2026-09-13"))
		factura_name = api.crear_factura_venta(dte)["factura"]
		inv = frappe.get_doc(DOCTYPE_FACTURA_VENTA, factura_name)
		inv.kf_dte_venta = None
		with self.assertRaisesRegex(frappe.ValidationError, re.escape(MENSAJE_ENLACE_MANUAL)):
			inv.save(ignore_permissions=True)

	def test_factura_venta_del_dte_no_se_puede_editar_a_mano(self):
		"""Mutación que detecta: permitir editar manualmente el campo ``factura_venta`` en ``KontaFlow DTE Venta``."""
		dte = self._ingestar(construir_fe_v2(131, NIT_EMPRESA_A, fecha="2026-09-13"))
		api.crear_factura_venta(dte)
		dte_doc = frappe.get_doc(DOCTYPE_DTE_VENTA, dte)
		dte_doc.factura_venta = None
		with self.assertRaisesRegex(
			frappe.ValidationError,
			r"solo se pueden cambiar mediante las acciones del flujo",
		):
			dte_doc.save(ignore_permissions=True)

	def test_factura_venta_manual_sin_dte_funciona_normal(self):
		"""Mutación que detecta: interferir con el ciclo crear/contabilizar/cancelar de una ``Sales Invoice`` manual sin DTE."""
		dte = self._ingestar(construir_fe_v2(132, NIT_EMPRESA_A, fecha="2026-09-13"))
		cliente = frappe.db.get_value(DOCTYPE_DTE_VENTA, dte, "cliente")
		cost_center = frappe.get_cached_value("Company", self.empresa_a, "cost_center")

		manual = frappe.get_doc(
			{
				"doctype": DOCTYPE_FACTURA_VENTA,
				"company": self.empresa_a,
				"customer": cliente,
				"posting_date": "2026-09-13",
				"set_posting_time": 1,
				"due_date": "2026-09-13",
				"debit_to": self.cuentas_a["cxc_defecto"],
				"disable_rounded_total": 1,
				"update_stock": 0,
				"items": [
					{
						"item_name": "Servicio manual",
						"description": "Servicio manual",
						"qty": 1,
						"rate": 50.0,
						"income_account": self.cuentas_a["ventas"],
						"uom": "Nos",
						"cost_center": cost_center,
					}
				],
			}
		)
		manual.insert(ignore_permissions=True)
		manual.submit()
		self.assertEqual(manual.docstatus, 1)
		manual.cancel()
		self.assertEqual(manual.docstatus, 2)

	def test_lote_mixto_elegibles_advertencias_descuadrado_descartado_y_contabilizado(self):
		"""Mutación que detecta: omitir «Aprobado con borrador» o devolver un motivo incorrecto al filtrar DTE en lote."""
		dte_ok = self._ingestar(construir_fe_v2(111, NIT_EMPRESA_A, fecha="2026-09-14"))
		dte_aprobado_borrador = self._ingestar(construir_fe_v2(118, NIT_EMPRESA_A, fecha="2026-09-14"))
		borrador_name = api.crear_factura_venta(dte_aprobado_borrador)["factura"]

		dte_adv = self._ingestar(construir_ccf_venta(112, NIT_EMPRESA_A, fecha="2026-09-14"))
		frappe.db.set_value(
			DOCTYPE_DTE_VENTA, dte_adv, "advertencias", "Advertencia de prueba", update_modified=False
		)
		dte_desc = self._ingestar(construir_ccf_venta(113, NIT_EMPRESA_A, fecha="2026-09-14"))
		frappe.db.set_value(DOCTYPE_DTE_VENTA, dte_desc, "total_pagar", 999.00, update_modified=False)
		dte_descartado = self._ingestar(construir_fe_v2(114, NIT_EMPRESA_A, fecha="2026-09-14"))
		api.cambiar_estado_dte_venta(dte_descartado, "Descartado", motivo="Anulado")
		dte_ya = self._ingestar(construir_fe_v2(115, NIT_EMPRESA_A, fecha="2026-09-14"))
		self._crear_contabilizar_y_verificar_gl(dte_ya)

		frappe.set_user(self.user_a)
		resultados = api.aprobar_lote_dte_venta(
			[dte_ok, dte_aprobado_borrador, dte_adv, dte_desc, dte_descartado, dte_ya]
		)
		por_dte = {r["dte"]: r for r in resultados}

		self.assertEqual(por_dte[dte_ok]["resultado"], RESULTADO_CONTABILIZADO)
		self.assertTrue(por_dte[dte_ok]["factura"])
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE_VENTA, dte_ok, "estado"), "Contabilizado")

		self.assertEqual(por_dte[dte_aprobado_borrador]["resultado"], RESULTADO_CONTABILIZADO)
		self.assertEqual(por_dte[dte_aprobado_borrador]["factura"], borrador_name)
		self.assertEqual(
			frappe.db.get_value(DOCTYPE_DTE_VENTA, dte_aprobado_borrador, "estado"),
			"Contabilizado",
		)

		self.assertEqual(por_dte[dte_adv]["resultado"], RESULTADO_OMITIDO)
		self.assertEqual(por_dte[dte_adv]["motivo"], MENSAJE_LOTE_CON_ADVERTENCIAS)

		self.assertEqual(por_dte[dte_desc]["resultado"], RESULTADO_OMITIDO)
		self.assertIn("La partida no cuadra", por_dte[dte_desc]["motivo"])

		self.assertEqual(por_dte[dte_descartado]["resultado"], RESULTADO_OMITIDO)
		self.assertEqual(por_dte[dte_descartado]["motivo"], MENSAJE_LOTE_DESCARTADO)

		self.assertEqual(por_dte[dte_ya]["resultado"], RESULTADO_OMITIDO)
		self.assertEqual(por_dte[dte_ya]["motivo"], MENSAJE_LOTE_YA_CONTABILIZADO)

	def test_checklist_detecta_venta_contabilizada_sin_factura_valida(self):
		"""Mutación que detecta: no revisar ``factura_venta`` con ``docstatus=1`` en la checklist de período."""
		dte_valido = self._ingestar(construir_fe_v2(116, NIT_EMPRESA_A, fecha="2026-09-15"))
		self._crear_contabilizar_y_verificar_gl(dte_valido)
		periodo = frappe.db.get_value(DOCTYPE_DTE_VENTA, dte_valido, "periodo")
		tipo_ingreso_anterior = fijar_tipo_ingreso_empresa(self.empresa_a)
		self.addCleanup(restaurar_tipo_ingreso_empresa, self.empresa_a, tipo_ingreso_anterior)
		indicar_remanente_cero(periodo)

		# Con factura validada: checklist y verificación OK
		checklist_ok = {item["clave"]: item for item in periodo_servicio.checklist_periodo(periodo)}
		self.assertEqual(checklist_ok["dte_venta_contabilizados_sin_factura_valida"]["valor"], 0)
		self.assertEqual(checklist_ok["dte_venta_contabilizados_sin_factura_valida"]["estado"], "ok")
		self.assertEqual(periodo_servicio.verificar_periodo(periodo, "Declarado")["bloqueos"], [])

		# Si un DTE contabilizado pierde su factura válida: checklist y verificación bloquean
		dte_huerfano = self._ingestar(construir_fe_v2(117, NIT_EMPRESA_A, fecha="2026-09-15"))
		frappe.db.set_value(
			DOCTYPE_DTE_VENTA,
			dte_huerfano,
			{"estado": "Contabilizado", "factura_venta": None},
			update_modified=False,
		)
		checklist_mal = {item["clave"]: item for item in periodo_servicio.checklist_periodo(periodo)}
		self.assertEqual(checklist_mal["dte_venta_contabilizados_sin_factura_valida"]["valor"], 1)
		self.assertEqual(checklist_mal["dte_venta_contabilizados_sin_factura_valida"]["estado"], "bloquea")
		verif_mal = periodo_servicio.verificar_periodo(periodo, "Declarado")
		self.assertTrue(any("factura de venta validada" in b for b in verif_mal["bloqueos"]))
