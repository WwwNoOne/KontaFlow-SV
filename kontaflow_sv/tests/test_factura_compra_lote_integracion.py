"""Pruebas de integración (con MariaDB) para aprobación en lote de DTE de compra (KF-10.3).

``aprobar_lote_dte_compra`` confirma (``commit``) por cada DTE contabilizado y revierte (``rollback``)
cuando un DTE falla. Por eso los fixtures usan un token propio y toda limpieza se ejecuta de forma
acotada y explícita con ``FixturesDePrueba`` y ``tests/limpieza.py`` (incluyendo ``Error Log``).
"""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import patch

import frappe
from erpnext.accounts.doctype.purchase_invoice.purchase_invoice import PurchaseInvoice
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.bandeja.reglas import (
	ESTADO_APROBADO,
	ESTADO_CONTABILIZADO,
	ESTADO_RECIBIDO,
)
from kontaflow_sv.configuracion.cuentas_enlace import PAPELES_POR_CLAVE
from kontaflow_sv.factura_compra import lote as modulo_lote
from kontaflow_sv.factura_compra.reglas import (
	MENSAJE_LOTE_CON_ADVERTENCIAS,
	MENSAJE_LOTE_ERROR_INESPERADO,
	MENSAJE_LOTE_GASTO_POR_CLASIFICAR,
	MENSAJE_LOTE_YA_CONTABILIZADO,
	RESULTADO_CONTABILIZADO,
	RESULTADO_ERROR,
	RESULTADO_OMITIDO,
	RESULTADO_RECHAZADO,
)
from kontaflow_sv.ingesta import servicio as ingesta_servicio
from kontaflow_sv.tests.fixtures import FixturesDePrueba, ccf_con_importes
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte,
	borrar_facturas_compra,
	borrar_periodos,
	borrar_proveedores_creados,
)

NIT_EMP_LOTE_A = "06149000000401"
NIT_EMP_LOTE_B = "06149000000402"
DOCTYPE_DTE = "KontaFlow DTE Compra"
DOCTYPE_PI = "Purchase Invoice"

CLASIFICACION_PRUEBA = (
	"1 - Gravada",
	"2 - Gasto",
	"2 - Comercio",
	"2 - Gastos de administración sin donación",
)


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


def _asegurar_cost_center(company: str, abbr: str) -> str:
	cc = frappe.db.get_value("Company", company, "cost_center")
	if cc:
		return cc
	cc_existente = frappe.db.get_value("Cost Center", {"company": company, "is_group": 0}, "name")
	if cc_existente:
		return cc_existente
	raiz = frappe.db.get_value("Cost Center", {"company": company, "is_group": 1}, "name")
	doc = frappe.get_doc(
		{
			"doctype": "Cost Center",
			"cost_center_name": f"Principal {abbr}",
			"parent_cost_center": raiz,
			"company": company,
			"is_group": 0,
		}
	).insert(ignore_permissions=True)
	return doc.name


def _configurar_empresa_contable(company: str, abbr: str) -> dict[str, str]:
	cxp = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Liability", "account_type": "Payable", "is_group": 0},
		"name",
	) or _crear_cuenta_hoja(company, f"Proveedores {abbr}", "Liability", "Payable")
	gasto_por_clasificar = _crear_cuenta_hoja(company, f"Gastos por Clasificar {abbr}", "Expense")
	gasto_clasificado = _crear_cuenta_hoja(company, f"Servicios Generales {abbr}", "Expense")
	redondeo = _crear_cuenta_hoja(company, f"Diferencias Redondeo {abbr}", "Expense", "Round Off")
	iva_credito = _crear_cuenta_hoja(company, f"IVA Credito Fiscal {abbr}", "Asset", "Tax")
	iva_percibido = _crear_cuenta_hoja(company, f"IVA Percibido {abbr}", "Asset", "Tax")
	ret_iva = _crear_cuenta_hoja(company, f"Retencion IVA Por Pagar {abbr}", "Liability", "Tax")
	ret_renta = _crear_cuenta_hoja(company, f"Retencion Renta Por Pagar {abbr}", "Liability", "Tax")
	cost_center = _asegurar_cost_center(company, abbr)

	frappe.db.set_value(
		"Company",
		company,
		{
			PAPELES_POR_CLAVE["proveedores"].campo: cxp,
			PAPELES_POR_CLAVE["gastos_por_clasificar"].campo: gasto_por_clasificar,
			PAPELES_POR_CLAVE["iva_credito"].campo: iva_credito,
			PAPELES_POR_CLAVE["iva_percibido"].campo: iva_percibido,
			PAPELES_POR_CLAVE["retencion_iva_por_pagar"].campo: ret_iva,
			PAPELES_POR_CLAVE["retencion_renta_por_pagar"].campo: ret_renta,
			"round_off_account": redondeo,
			"cost_center": cost_center,
			"round_off_cost_center": cost_center,
		},
		update_modified=False,
	)
	return {
		"cxp": cxp,
		"gasto_por_clasificar": gasto_por_clasificar,
		"gasto_clasificado": gasto_clasificado,
		"redondeo": redondeo,
		"iva_credito": iva_credito,
		"iva_percibido": iva_percibido,
		"ret_iva": ret_iva,
		"ret_renta": ret_renta,
		"cost_center": cost_center,
	}


class TestFacturaCompraLoteIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._retirar_fixtures)
		cls.fx.preparar()
		cls.emp_a = cls.fx.empresa("FLA", NIT_EMP_LOTE_A, clasificacion=CLASIFICACION_PRUEBA)
		cls.emp_b = cls.fx.empresa("FLB", NIT_EMP_LOTE_B, clasificacion=CLASIFICACION_PRUEBA)
		cls.fx.asegurar_anio_fiscal(2026, cls.emp_a.name)
		cls.fx.asegurar_anio_fiscal(2026, cls.emp_b.name)
		cls.cuentas_a = _configurar_empresa_contable(cls.emp_a.name, cls.emp_a.abbr)
		cls.cuentas_b = _configurar_empresa_contable(cls.emp_b.name, cls.emp_b.abbr)
		cls.usuario_a = cls.fx.usuario("fla", cls.emp_a.name, "Accounts User")
		cls.usuario_sin_rol = cls.fx.usuario("flp", cls.emp_a.name, "Purchase User")
		frappe.db.commit()

	@classmethod
	def _retirar_fixtures(cls):
		frappe.set_user("Administrator")
		try:
			cls.fx.limpiar()
		finally:
			frappe.db.commit()

	def _limpiar_datos(self):
		empresas = self.fx.nombres_de_empresas()
		self.fx.registrar_proveedores_de_empresas()
		borrar_facturas_compra(empresas, nombres_eliminados=self.fx.facturas_eliminadas)
		borrar_dte(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)
		if self.fx.documentos_proveedores:
			borrar_proveedores_creados(self.fx.documentos_proveedores, self.fx.proveedores_previos)

	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		# Las pruebas que esperan un rechazo dejan su mensaje en ``message_log``; cada prueba parte de cero.
		frappe.local.message_log = []
		self._limpiar_datos()
		frappe.db.commit()

	def tearDown(self):
		frappe.set_user("Administrator")
		self._limpiar_datos()
		frappe.db.commit()
		super().tearDown()

	def _nit_unico(self, sufijo: int) -> str:
		return f"98000000{sufijo:06d}"

	def _asignar_cuenta_gasto_proveedor(self, proveedor: str, company: str, cuenta_gasto: str) -> None:
		sup = frappe.get_doc("Supplier", proveedor)
		sup.append("kf_cuentas_gasto", {"company": company, "cuenta_gasto": cuenta_gasto})
		sup.save(ignore_permissions=True)

	def _ingestar_ccf(
		self,
		numero: int,
		*,
		empresa: str | None = None,
		receptor_nit: str = NIT_EMP_LOTE_A,
		fecha: str = "2026-10-15",
		gravada: str = "100.00",
		iva: str | None = None,
		clasificar_gasto: bool = True,
		**extra,
	) -> str:
		company = empresa or self.emp_a.name
		nit = self._nit_unico(numero)
		self.fx.registrar_documentos_proveedor(nit)
		dte_json = ccf_con_importes(
			numero,
			fecha,
			gravada=gravada,
			iva=iva,
			receptor_nit=receptor_nit,
			**{"emisor.nit": nit, "emisor.nombre": f"PROV LOTE {numero} {self.fx.token}", **extra},
		)
		res = ingesta_servicio.ingestar_dte_compra(company, dte_json)
		dte_name = res["name"]
		if clasificar_gasto:
			proveedor = frappe.db.get_value(DOCTYPE_DTE, dte_name, "proveedor")
			cuentas = self.cuentas_a if company == self.emp_a.name else self.cuentas_b
			self._asignar_cuenta_gasto_proveedor(proveedor, company, cuentas["gasto_clasificado"])
		return dte_name

	def _borrar_error_log(self, titulo: str) -> None:
		frappe.set_user("Administrator")
		for nombre in frappe.get_all("Error Log", filters={"method": titulo}, pluck="name"):
			frappe.delete_doc("Error Log", nombre, ignore_permissions=True)
		frappe.db.commit()

	def test_tanda_mixta_respeta_orden_y_clasifica_los_siete_casos(self):
		"""Mutación que detecta: alterar el orden de respuesta, aceptar advertencias/gasto sin clasificar/descuadre,
		no validar borradores aprobados o dejar HTML en el motivo de rechazo."""
		# 1. CCF elegible
		dte_1 = self._ingestar_ccf(401, gravada="100.00")
		# 2. Con advertencias (IVA 20.00 sobre gravada 100.00)
		dte_2 = self._ingestar_ccf(402, gravada="100.00", iva="20.00")
		# 3. Gasto a «Gastos por clasificar» (sin cuenta de gasto en proveedor)
		dte_3 = self._ingestar_ccf(403, gravada="100.00", clasificar_gasto=False)
		# 4. Partida descuadrada
		dte_4 = self._ingestar_ccf(404, gravada="100.00")
		frappe.db.set_value(DOCTYPE_DTE, dte_4, "total_pagar", 99.00, update_modified=False)
		# 5. Aprobado con borrador correcto
		dte_5 = self._ingestar_ccf(405, gravada="150.00")
		pi_5_name = api.crear_factura_compra(dte_5)["factura"]
		# 6. Aprobado con borrador alterado en 0.01
		dte_6 = self._ingestar_ccf(406, gravada="100.00")
		pi_6_name = api.crear_factura_compra(dte_6)["factura"]
		pi_6 = frappe.get_doc(DOCTYPE_PI, pi_6_name)
		pi_6.taxes[0].tax_amount = float(Decimal(str(pi_6.taxes[0].tax_amount)) + Decimal("0.01"))
		pi_6.save(ignore_permissions=True)
		# 7. Ya contabilizado
		dte_7 = self._ingestar_ccf(407, gravada="80.00")
		pi_7_name = api.crear_factura_compra(dte_7)["factura"]
		frappe.get_doc(DOCTYPE_PI, pi_7_name).submit()

		frappe.db.commit()

		entrada = [dte_1, dte_2, dte_3, dte_4, dte_5, dte_6, dte_7]
		resultados = api.aprobar_lote_dte_compra(entrada)

		self.assertEqual([r["dte"] for r in resultados], entrada)
		self.assertEqual(getattr(frappe.local, "message_log", []), [])

		# 1. CCF elegible -> contabilizado
		self.assertEqual(resultados[0]["resultado"], RESULTADO_CONTABILIZADO)
		self.assertTrue(resultados[0]["factura"])
		self.assertIsNone(resultados[0]["motivo"])
		self.assertEqual(frappe.db.get_value(DOCTYPE_PI, resultados[0]["factura"], "docstatus"), 1)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_1, "estado"), ESTADO_CONTABILIZADO)
		self.assertIn(f"PROV LOTE 401 {self.fx.token}", resultados[0]["proveedor"])
		self.assertTrue(resultados[0]["numero_control"])

		# 2. Con advertencias -> omitido
		self.assertEqual(resultados[1]["resultado"], RESULTADO_OMITIDO)
		self.assertEqual(resultados[1]["motivo"], MENSAJE_LOTE_CON_ADVERTENCIAS)
		self.assertIsNone(resultados[1]["factura"])

		# 3. Gasto a «Gastos por clasificar» -> omitido con su mensaje
		self.assertEqual(resultados[2]["resultado"], RESULTADO_OMITIDO)
		self.assertEqual(resultados[2]["motivo"], MENSAJE_LOTE_GASTO_POR_CLASIFICAR)
		self.assertIsNone(resultados[2]["factura"])

		# 4. Partida descuadrada -> omitido
		self.assertEqual(resultados[3]["resultado"], RESULTADO_OMITIDO)
		self.assertIn("no cuadra", resultados[3]["motivo"].lower())
		self.assertIsNone(resultados[3]["factura"])

		# 5. Aprobado con borrador correcto -> contabilizado
		self.assertEqual(resultados[4]["resultado"], RESULTADO_CONTABILIZADO)
		self.assertEqual(resultados[4]["factura"], pi_5_name)
		self.assertIsNone(resultados[4]["motivo"])
		self.assertEqual(frappe.db.get_value(DOCTYPE_PI, pi_5_name, "docstatus"), 1)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_5, "estado"), ESTADO_CONTABILIZADO)

		# 6. Aprobado con borrador alterado en 0.01 -> rechazado en texto plano sin HTML; borrador y DTE intactos
		self.assertEqual(resultados[5]["resultado"], RESULTADO_RECHAZADO)
		self.assertIsNone(resultados[5]["factura"])
		self.assertNotIn("<", resultados[5]["motivo"])
		self.assertNotIn(">", resultados[5]["motivo"])
		self.assertIn("no coincide", resultados[5]["motivo"].lower())
		self.assertEqual(frappe.db.get_value(DOCTYPE_PI, pi_6_name, "docstatus"), 0)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_6, "estado"), ESTADO_APROBADO)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_6, "factura_compra"), pi_6_name)

		# 7. Ya contabilizado -> omitido
		self.assertEqual(resultados[6]["resultado"], RESULTADO_OMITIDO)
		self.assertEqual(resultados[6]["motivo"], MENSAJE_LOTE_YA_CONTABILIZADO)
		self.assertIsNone(resultados[6]["factura"])

	def test_fallo_en_validacion_revierte_factura_estado_bitacora_y_limpia_message_log(self):
		"""Mutación que detecta: quitar el ``rollback`` cuando falla ``submit()`` de un DTE elegible."""
		dte_name = self._ingestar_ccf(410, gravada="100.00")
		bitacora_antes = len(frappe.get_doc(DOCTYPE_DTE, dte_name).bitacora)
		frappe.db.commit()

		get_gl_original = PurchaseInvoice.get_gl_entries

		def gl_descuadrado(self_pi, *args, **kwargs):
			entries = list(get_gl_original(self_pi, *args, **kwargs) or [])
			if entries:
				copia = dict(entries[0])
				copia["debit"] = float(Decimal(str(copia.get("debit") or 0)) + Decimal("0.05"))
				entries[0] = frappe._dict(copia)
			return entries

		with patch.object(PurchaseInvoice, "get_gl_entries", gl_descuadrado):
			resultados = api.aprobar_lote_dte_compra([dte_name])

		self.assertEqual(len(resultados), 1)
		self.assertEqual(resultados[0]["resultado"], RESULTADO_RECHAZADO)
		self.assertIsNone(resultados[0]["factura"])
		self.assertIn("cuenta de redondeo", resultados[0]["motivo"].lower())
		self.assertEqual(getattr(frappe.local, "message_log", []), [])

		dte_despues = frappe.get_doc(DOCTYPE_DTE, dte_name)
		self.assertEqual(dte_despues.estado, ESTADO_RECIBIDO)
		self.assertFalse(dte_despues.factura_compra)
		self.assertEqual(len(dte_despues.bitacora), bitacora_antes)
		self.assertEqual(
			frappe.db.count(DOCTYPE_PI, {"kf_dte_compra": dte_name}),
			0,
		)

	def test_excepcion_inesperada_registra_error_log_y_procesa_siguiente_dte(self):
		"""Mutación que detecta: abortar el lote ante excepción inesperada o no guardar el ``Error Log``."""
		dte_falla = self._ingestar_ccf(420, gravada="100.00")
		dte_ok = self._ingestar_ccf(421, gravada="120.00")
		frappe.db.commit()

		titulo_error = f"Error inesperado al aprobar DTE en lote ({dte_falla})"[:140]
		self.addCleanup(self._borrar_error_log, titulo_error)

		crear_real = modulo_lote.crear_factura_compra

		def crear_con_fallo(dte):
			if dte == dte_falla:
				raise RuntimeError("Fallo inesperado simulado KF-10.3")
			return crear_real(dte)

		with patch.object(modulo_lote, "crear_factura_compra", side_effect=crear_con_fallo):
			resultados = api.aprobar_lote_dte_compra([dte_falla, dte_ok])

		self.assertEqual(len(resultados), 2)
		self.assertEqual(resultados[0]["resultado"], RESULTADO_ERROR)
		self.assertEqual(resultados[0]["motivo"], MENSAJE_LOTE_ERROR_INESPERADO)
		self.assertIsNone(resultados[0]["factura"])
		self.assertEqual(resultados[1]["resultado"], RESULTADO_CONTABILIZADO)
		self.assertTrue(resultados[1]["factura"])

		frappe.db.rollback()
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_falla, "estado"), ESTADO_RECIBIDO)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_ok, "estado"), ESTADO_CONTABILIZADO)
		self.assertTrue(frappe.get_all("Error Log", filters={"method": titulo_error}, pluck="name"))

	def test_once_dte_rechaza_toda_la_tanda_sin_procesar_ninguno(self):
		"""Mutación que detecta: permitir más de 10 DTE en una sola llamada."""
		dtes = [self._ingestar_ccf(430 + i, gravada="50.00") for i in range(11)]
		frappe.db.commit()

		with self.assertRaises(frappe.ValidationError) as ctx:
			api.aprobar_lote_dte_compra(dtes)
		self.assertIn("10", str(ctx.exception))

		for nombre in dtes:
			self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, nombre, "estado"), ESTADO_RECIBIDO)
		self.assertEqual(frappe.db.count(DOCTYPE_PI, {"company": self.emp_a.name}), 0)

	def test_dte_de_empresa_sin_acceso_rechaza_toda_la_tanda_con_permission_error(self):
		"""Mutación que detecta: validar permisos DTE a DTE después de procesar los anteriores."""
		dte_a = self._ingestar_ccf(450, empresa=self.emp_a.name, receptor_nit=NIT_EMP_LOTE_A)
		dte_b = self._ingestar_ccf(451, empresa=self.emp_b.name, receptor_nit=NIT_EMP_LOTE_B)
		frappe.db.commit()

		frappe.set_user(self.usuario_a)
		with self.assertRaises(frappe.PermissionError) as ctx:
			api.aprobar_lote_dte_compra([dte_a, dte_b])
		self.assertIn("No tiene acceso a la empresa", str(ctx.exception))

		frappe.set_user("Administrator")
		frappe.db.rollback()
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_a, "estado"), ESTADO_RECIBIDO)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_b, "estado"), ESTADO_RECIBIDO)
		self.assertEqual(frappe.db.count(DOCTYPE_PI, {"company": self.emp_a.name}), 0)

	def test_usuario_sin_rol_de_revision_rechaza_tanda_con_permission_error(self):
		"""Mutación que detecta: omitir la comprobación de ``ROLES_REVISION`` al inicio del lote."""
		dte_a = self._ingestar_ccf(455, empresa=self.emp_a.name, receptor_nit=NIT_EMP_LOTE_A)
		frappe.db.commit()

		frappe.set_user(self.usuario_sin_rol)
		with self.assertRaises(frappe.PermissionError) as ctx:
			api.aprobar_lote_dte_compra([dte_a])
		self.assertIn(
			"Su rol no tiene permiso para aprobar y contabilizar DTE de compra.",
			str(ctx.exception),
		)

		frappe.set_user("Administrator")
		frappe.db.rollback()
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_a, "estado"), ESTADO_RECIBIDO)
		self.assertFalse(frappe.db.get_value(DOCTYPE_DTE, dte_a, "factura_compra"))
		self.assertEqual(frappe.db.count(DOCTYPE_PI, {"company": self.emp_a.name}), 0)

	def test_tanda_con_dte_inexistente_rechaza_toda_la_tanda_sin_procesar_elegible(self):
		"""Prepara un DTE elegible y un nombre de DTE inexistente en la misma tanda.

		Espera ``ValidationError`` nombrando el DTE inexistente y que el DTE elegible
		permanezca en «Recibido» sin factura creada.
		Mutación que detecta: validar la existencia de cada DTE dentro del bucle de
		aprobación (después de procesar el primero) en lugar de validarla antes en
		``validar_acceso_tanda``.
		"""
		dte_ok = self._ingestar_ccf(456, gravada="100.00")
		frappe.db.commit()

		dte_inexistente = f"KF-DTE-NO-EXISTE-{self.fx.token}"
		with self.assertRaises(frappe.ValidationError) as ctx:
			api.aprobar_lote_dte_compra([dte_ok, dte_inexistente])
		self.assertIn("no existe", str(ctx.exception).lower())
		self.assertIn(dte_inexistente, str(ctx.exception))

		frappe.db.rollback()
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_ok, "estado"), ESTADO_RECIBIDO)
		self.assertFalse(frappe.db.get_value(DOCTYPE_DTE, dte_ok, "factura_compra"))
		self.assertEqual(frappe.db.count(DOCTYPE_PI, {"kf_dte_compra": dte_ok}), 0)

	def test_nombres_repetidos_se_procesan_una_sola_vez(self):
		"""Mutación que detecta: no deduplicar la lista de DTE recibida."""
		dte_name = self._ingestar_ccf(460, gravada="100.00")
		frappe.db.commit()

		resultados = api.aprobar_lote_dte_compra([dte_name, dte_name, dte_name])
		self.assertEqual(len(resultados), 1)
		self.assertEqual(resultados[0]["dte"], dte_name)
		self.assertEqual(resultados[0]["resultado"], RESULTADO_CONTABILIZADO)
		self.assertEqual(frappe.db.count(DOCTYPE_PI, {"kf_dte_compra": dte_name}), 1)

	def test_checklist_cuenta_aprobados_sin_contabilizar_y_bloquea_declarar(self):
		"""Mutación que detecta: no contar los DTE en «Aprobado» en el checklist o permitir declarar con DTE sin contabilizar."""
		# Mes terminado (septiembre 2026) para comprobar que el bloqueo viene de los DTE sin contabilizar.
		dte_1 = self._ingestar_ccf(470, fecha="2026-09-10", gravada="100.00")
		dte_2 = self._ingestar_ccf(471, fecha="2026-09-12", gravada="100.00")
		periodo = frappe.db.get_value(DOCTYPE_DTE, dte_1, "periodo")

		items_antes = {item["clave"]: item for item in api.checklist_periodo(periodo)}
		self.assertIn("dte_aprobados_sin_contabilizar", items_antes)
		self.assertEqual(
			items_antes["dte_aprobados_sin_contabilizar"]["etiqueta"],
			"DTE aprobados sin contabilizar",
		)
		self.assertEqual(items_antes["dte_aprobados_sin_contabilizar"]["valor"], 0)
		self.assertEqual(items_antes["dte_aprobados_sin_contabilizar"]["estado"], "ok")

		api.crear_factura_compra(dte_1)
		items_despues = {item["clave"]: item for item in api.checklist_periodo(periodo)}
		self.assertEqual(items_despues["dte_aprobados_sin_contabilizar"]["valor"], 1)
		# Desde KF-04.4.2 este punto bloquea declarar y cerrar (estado «bloquea»).
		self.assertEqual(items_despues["dte_aprobados_sin_contabilizar"]["estado"], "bloquea")

		# Con DTE sin contabilizar (1 recibido, 1 aprobado), declarar se bloquea con el mensaje de la decisión 4.
		api.cambiar_estado_periodo(periodo, "En revisión")
		with self.assertRaises(frappe.ValidationError) as ctx:
			api.cambiar_estado_periodo(periodo, "Declarado", confirmacion="Septiembre 2026")
		self.assertIn(
			"Hay 2 DTE sin contabilizar en el período (1 recibido, 1 aprobado). "
			"Contabilícelos o descártelos antes de declarar el período.",
			str(ctx.exception),
		)
		self.assertEqual(frappe.db.get_value("KontaFlow Periodo", periodo, "estado"), "En revisión")
		# Comprobamos también que dte_2 sigue en Recibido sin afectar el conteo de Aprobado.
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_2, "estado"), ESTADO_RECIBIDO)
