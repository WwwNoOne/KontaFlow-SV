"""Pruebas de integración (con MariaDB, sin commit) para factura de compra desde DTE (KF-10.2)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import patch

import frappe
from erpnext.accounts.doctype.purchase_invoice.purchase_invoice import PurchaseInvoice
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.bandeja.reglas import (
	ACCION_CONTABILIZACION,
	ACCION_FACTURA_CANCELADA,
	ACCION_FACTURA_CREADA,
	ACCION_FACTURA_ELIMINADA,
	ESTADO_APROBADO,
	ESTADO_CONTABILIZADO,
	ESTADO_EN_REVISION,
)
from kontaflow_sv.bandeja.servicio import cambiar_estado_dte
from kontaflow_sv.configuracion.cuentas_enlace import PAPELES_POR_CLAVE
from kontaflow_sv.factura_compra.reglas import (
	MENSAJE_ENLACE_MANUAL,
	MENSAJE_SIN_PROVEEDOR_FACTURA,
)
from kontaflow_sv.ingesta import servicio as ingesta_servicio
from kontaflow_sv.kontaflow_sv.doctype.kontaflow_dte_compra.kontaflow_dte_compra import _firma
from kontaflow_sv.tests.fixtures import (
	FixturesDePrueba,
	ccf_con_importes,
	fse_con_importes,
	nc_con_importes,
	nd_con_importes,
)

NIT_EMP_1 = "06149000000301"
NIT_EMP_2 = "06149000000302"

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
	gasto_reclasificado = _crear_cuenta_hoja(company, f"Servicios Profesionales {abbr}", "Expense")
	redondeo = _crear_cuenta_hoja(company, f"Diferencias Redondeo {abbr}", "Expense", "Round Off")
	iva_credito = _crear_cuenta_hoja(company, f"IVA Credito Fiscal {abbr}", "Asset", "Tax")
	iva_percibido = _crear_cuenta_hoja(company, f"IVA Percibido {abbr}", "Asset", "Tax")
	ret_iva = _crear_cuenta_hoja(company, f"Retencion IVA Por Pagar {abbr}", "Liability", "Tax")
	ret_renta = _crear_cuenta_hoja(company, f"Retencion Renta Por Pagar {abbr}", "Liability", "Tax")
	caja = _crear_cuenta_hoja(company, f"Caja General {abbr}", "Asset", "Cash")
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
		"gasto_reclasificado": gasto_reclasificado,
		"redondeo": redondeo,
		"iva_credito": iva_credito,
		"iva_percibido": iva_percibido,
		"ret_iva": ret_iva,
		"ret_renta": ret_renta,
		"caja": caja,
		"cost_center": cost_center,
	}


def _gl_agrupado_por_cuenta(voucher_no: str) -> dict[str, tuple[Decimal, Decimal]]:
	filas = frappe.get_all(
		"GL Entry",
		filters={"voucher_type": "Purchase Invoice", "voucher_no": voucher_no, "is_cancelled": 0},
		fields=["account", "debit", "credit"],
		limit_page_length=0,
	)
	agrupado: dict[str, list[Decimal]] = {}
	for fila in filas:
		debe = Decimal(str(fila.debit or 0)).quantize(Decimal("0.01"))
		haber = Decimal(str(fila.credit or 0)).quantize(Decimal("0.01"))
		if fila.account not in agrupado:
			agrupado[fila.account] = [Decimal("0.00"), Decimal("0.00")]
		agrupado[fila.account][0] += debe
		agrupado[fila.account][1] += haber
	return {cuenta: (par[0], par[1]) for cuenta, par in agrupado.items()}


def _partida_agrupada_por_cuenta(vista_previa: dict) -> dict[str, tuple[Decimal, Decimal]]:
	agrupado: dict[str, list[Decimal]] = {}
	for linea in vista_previa["lineas"]:
		cuenta = linea["cuenta"]
		debe = Decimal(linea["debe"])
		haber = Decimal(linea["haber"])
		if cuenta not in agrupado:
			agrupado[cuenta] = [Decimal("0.00"), Decimal("0.00")]
		agrupado[cuenta][0] += debe
		agrupado[cuenta][1] += haber
	return {cuenta: (par[0], par[1]) for cuenta, par in agrupado.items()}


class TestFacturaCompraIntegracion(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.fx = FixturesDePrueba()
		self.fx.preparar()
		self.addCleanup(self.fx.limpiar)
		self.emp1 = self.fx.empresa("FC1", NIT_EMP_1, clasificacion=CLASIFICACION_PRUEBA)
		self.emp2 = self.fx.empresa("FC2", NIT_EMP_2, clasificacion=CLASIFICACION_PRUEBA)
		self.fx.asegurar_anio_fiscal(2026, self.emp1.name)
		self.cuentas1 = _configurar_empresa_contable(self.emp1.name, self.emp1.abbr)
		self.token = self.fx.token

	def _nit_unico(self, sufijo: int) -> str:
		return f"97000000{sufijo:06d}"

	def _ingestar_ccf(
		self,
		numero: int,
		*,
		gravada: str = "120.00",
		fecha: str = "2026-10-15",
		**extra,
	) -> str:
		nit = self._nit_unico(numero)
		dte_json = ccf_con_importes(
			numero,
			fecha,
			gravada=gravada,
			receptor_nit=NIT_EMP_1,
			**{"emisor.nit": nit, "emisor.nombre": f"PROV FC {numero} {self.token}", **extra},
		)
		res = ingesta_servicio.ingestar_dte_compra(self.emp1.name, dte_json)
		return res["name"]

	def test_ccf_crea_factura_en_borrador_actualiza_dte_y_conserva_firma(self):
		"""Mutación que detecta: omitir campos obligatorios de la factura, no aprobar el DTE o alterar su ``_firma``."""
		dte_name = self._ingestar_ccf(301)
		dte_antes = frappe.get_doc("KontaFlow DTE Compra", dte_name)
		firma_antes = _firma(dte_antes)

		res = api.crear_factura_compra(dte_name)
		self.assertEqual(res["dte"], dte_name)
		self.assertEqual(res["estado"], ESTADO_APROBADO)
		self.assertTrue(res["factura"])

		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		self.assertEqual(pi.docstatus, 0)
		self.assertEqual(pi.company, self.emp1.name)
		self.assertEqual(pi.supplier, dte_antes.proveedor)
		self.assertEqual(pi.kf_dte_compra, dte_name)
		self.assertEqual(pi.bill_no, dte_antes.numero_control)
		self.assertEqual(str(pi.bill_date), "2026-10-15")
		self.assertEqual(str(pi.posting_date), "2026-10-15")
		self.assertEqual(int(pi.set_posting_time), 1)
		self.assertEqual(pi.credit_to, self.cuentas1["cxp"])
		self.assertEqual(int(pi.is_return), 0)
		self.assertEqual(int(pi.disable_rounded_total), 1)
		self.assertFalse(pi.taxes_and_charges)
		self.assertEqual(Decimal(str(pi.grand_total)).quantize(Decimal("0.01")), Decimal("135.60"))

		dte_despues = frappe.get_doc("KontaFlow DTE Compra", dte_name)
		self.assertEqual(dte_despues.estado, ESTADO_APROBADO)
		self.assertEqual(dte_despues.factura_compra, pi.name)
		self.assertEqual(_firma(dte_despues), firma_antes)
		self.assertEqual(len(dte_despues.bitacora), 1)
		self.assertEqual(dte_despues.bitacora[0].accion, ACCION_FACTURA_CREADA)
		self.assertEqual(dte_despues.bitacora[0].estado_nuevo, ESTADO_APROBADO)
		self.assertEqual(dte_despues.bitacora[0].motivo, pi.name)

	def test_segundo_intento_sobre_mismo_dte_se_rechaza_nombrando_la_factura(self):
		"""Mutación que detecta: permitir crear dos facturas del mismo DTE o no nombrar la factura existente."""
		dte_name = self._ingestar_ccf(302)
		res = api.crear_factura_compra(dte_name)

		with self.assertRaises(frappe.ValidationError) as ctx:
			api.crear_factura_compra(dte_name)
		self.assertIn(res["factura"], str(ctx.exception))

	def test_submit_genera_gl_identico_a_partida_sin_redondeo_y_contabiliza_dte(self):
		"""Mutación que detecta: diferencia entre GL y partida de KF-10.1, uso de redondeo o no pasar DTE a Contabilizado."""
		dte_name = self._ingestar_ccf(303, gravada="120.00")
		vista = api.vista_previa_partida_compra(dte_name)
		res = api.crear_factura_compra(dte_name)

		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		pi.submit()

		gl = _gl_agrupado_por_cuenta(pi.name)
		self.assertEqual(gl, _partida_agrupada_por_cuenta(vista))
		self.assertNotIn(self.cuentas1["redondeo"], gl)

		dte = frappe.get_doc("KontaFlow DTE Compra", dte_name)
		self.assertEqual(dte.estado, ESTADO_CONTABILIZADO)
		self.assertEqual(dte.bitacora[-1].accion, ACCION_CONTABILIZACION)
		self.assertEqual(dte.bitacora[-1].motivo, pi.name)

	def test_borrador_alterado_en_un_centavo_en_impuesto_se_rechaza_al_submit(self):
		"""Mutación que detecta: omitir ``comparar_factura_con_partida`` o duplicar problemas con ``verificar_cxp_en_gl``."""
		dte_name = self._ingestar_ccf(304, gravada="100.00")
		res = api.crear_factura_compra(dte_name)

		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		pi.taxes[0].tax_amount = 13.01
		pi.save()

		with self.assertRaises(frappe.ValidationError) as ctx:
			pi.submit()
		mensaje = str(ctx.exception)
		self.assertIn("<ul>", mensaje)
		self.assertEqual(mensaje.count("<li>"), 2)
		self.assertIn("El total de la factura", mensaje)
		self.assertIn("IVA crédito fiscal", mensaje)
		self.assertIn("13.01", mensaje)
		self.assertIn("13.00", mensaje)
		self.assertNotIn("abona a Proveedores", mensaje)
		self.assertIn("<p>No se contabilizó", mensaje)

		self.assertEqual(
			frappe.db.count("GL Entry", {"voucher_type": "Purchase Invoice", "voucher_no": pi.name}),
			0,
		)
		self.assertEqual(frappe.db.get_value("KontaFlow DTE Compra", dte_name, "estado"), ESTADO_APROBADO)

	def test_descuadre_gl_antes_de_redondeo_se_rechaza_al_submit(self):
		"""Mutación que detecta: quitar la comprobación 4 (Debe = Haber en ``get_gl_entries``) de ``before_submit``."""
		dte_name = self._ingestar_ccf(305, gravada="100.00")
		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])

		original_get_gl = PurchaseInvoice.get_gl_entries

		def _gl_con_diferencia_redondeo(self_doc, *args, **kwargs):
			entradas = original_get_gl(self_doc, *args, **kwargs)
			if self_doc.name == pi.name:
				entradas = [dict(e) for e in entradas]
				for entrada in entradas:
					if entrada.get("debit"):
						entrada["debit"] = float(entrada["debit"]) + 0.05
						break
			return entradas

		with patch.object(PurchaseInvoice, "get_gl_entries", _gl_con_diferencia_redondeo):
			with self.assertRaises(frappe.ValidationError) as ctx:
				pi.submit()
		self.assertIn("ERPNext la habría llevado a la cuenta de redondeo", str(ctx.exception))
		self.assertEqual(
			frappe.db.count("GL Entry", {"voucher_type": "Purchase Invoice", "voucher_no": pi.name}),
			0,
		)
		self.assertEqual(frappe.db.get_value("KontaFlow DTE Compra", dte_name, "estado"), ESTADO_APROBADO)

	def test_cxp_en_gl_rechaza_diferencia_proveedores_no_vista_por_campos(self):
		"""Mutación que detecta: quitar ``verificar_cxp_en_gl`` de ``before_submit`` cuando comparación y campos pasan."""
		dte_name = self._ingestar_ccf(3051, gravada="100.00")
		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])

		original_get_gl = PurchaseInvoice.get_gl_entries

		def _gl_cuadrado_con_cxp_reducido(self_doc, *args, **kwargs):
			entradas = original_get_gl(self_doc, *args, **kwargs)
			if self_doc.name == pi.name:
				entradas = [dict(e) for e in entradas]
				for entrada in entradas:
					if entrada.get("account") == self.cuentas1["cxp"] and entrada.get("credit"):
						entrada["credit"] = float(entrada["credit"]) - 0.35
						break
				entradas.append(
					{
						"account": self.cuentas1["redondeo"],
						"debit": 0.0,
						"credit": 0.35,
					}
				)
			return entradas

		with patch.object(PurchaseInvoice, "get_gl_entries", _gl_cuadrado_con_cxp_reducido):
			with self.assertRaises(frappe.ValidationError) as ctx:
				pi.submit()
		mensaje = str(ctx.exception)
		self.assertIn("<ul>", mensaje)
		self.assertEqual(mensaje.count("<li>"), 1)
		self.assertIn("La factura abona a Proveedores", mensaje)
		self.assertEqual(
			frappe.db.count("GL Entry", {"voucher_type": "Purchase Invoice", "voucher_no": pi.name}),
			0,
		)
		self.assertEqual(frappe.db.get_value("KontaFlow DTE Compra", dte_name, "estado"), ESTADO_APROBADO)

	def test_reclasificar_cuenta_de_gasto_en_borrador_pasa_submit(self):
		"""Mutación que detecta: rechazar la reclasificación de ``expense_account`` en las filas ``items``."""
		dte_name = self._ingestar_ccf(306, gravada="100.00")
		res = api.crear_factura_compra(dte_name)

		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		pi.items[0].expense_account = self.cuentas1["gasto_reclasificado"]
		pi.save()
		pi.submit()

		gl = _gl_agrupado_por_cuenta(pi.name)
		self.assertIn(self.cuentas1["gasto_reclasificado"], gl)
		self.assertEqual(gl[self.cuentas1["gasto_reclasificado"]], (Decimal("100.00"), Decimal("0.00")))
		self.assertEqual(
			frappe.db.get_value("KontaFlow DTE Compra", dte_name, "estado"), ESTADO_CONTABILIZADO
		)

	def test_eliminar_borrador_y_cancelar_validada_devuelven_dte_a_en_revision(self):
		"""Mutación que detecta: no sincronizar ``on_trash`` o ``on_cancel`` hacia «En revisión» sin enlace."""
		dte_name = self._ingestar_ccf(307, gravada="100.00")
		res1 = api.crear_factura_compra(dte_name)
		self.fx.registrar_factura_eliminada(res1["factura"])

		frappe.delete_doc("Purchase Invoice", res1["factura"])
		dte = frappe.get_doc("KontaFlow DTE Compra", dte_name)
		self.assertEqual(dte.estado, ESTADO_EN_REVISION)
		self.assertFalse(dte.factura_compra)
		self.assertEqual(dte.bitacora[-1].accion, ACCION_FACTURA_ELIMINADA)

		res2 = api.crear_factura_compra(dte_name)
		pi2 = frappe.get_doc("Purchase Invoice", res2["factura"])
		pi2.submit()
		pi2.cancel()

		dte.reload()
		self.assertEqual(dte.estado, ESTADO_EN_REVISION)
		self.assertFalse(dte.factura_compra)
		self.assertEqual(dte.bitacora[-1].accion, ACCION_FACTURA_CANCELADA)

	def test_nota_credito_05_crea_return_y_gl_invertido(self):
		"""Mutación que detecta: no activar ``is_return`` o invertir mal los signos en una nota de crédito (05)."""
		dte_json = nc_con_importes(
			308, receptor_nit=NIT_EMP_1, fecha="2026-10-15", gravada="100.00", iva="13.00"
		)
		res_ing = ingesta_servicio.ingestar_dte_compra(self.emp1.name, dte_json)
		dte_name = res_ing["name"]
		vista = api.vista_previa_partida_compra(dte_name)

		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		self.assertEqual(int(pi.is_return), 1)
		self.assertFalse(pi.return_against)
		pi.submit()

		gl = _gl_agrupado_por_cuenta(pi.name)
		self.assertEqual(gl, _partida_agrupada_por_cuenta(vista))
		self.assertEqual(gl[self.cuentas1["cxp"]], (Decimal("113.00"), Decimal("0.00")))
		self.assertEqual(gl[self.cuentas1["gasto_por_clasificar"]], (Decimal("0.00"), Decimal("100.00")))
		self.assertEqual(gl[self.cuentas1["iva_credito"]], (Decimal("0.00"), Decimal("13.00")))

	def test_fse_14_con_retencion_renta(self):
		"""Mutación que detecta: no mapear FSE (14) con retención de renta como ``Deduct`` o fallar al contabilizar."""
		dte_json = fse_con_importes(
			309,
			emisor_nit=NIT_EMP_1,
			fecha="2026-10-15",
			compra="100.00",
			descuento_item="0.00",
			descu="0.00",
			renta="10.00",
			tipo_documento="13",
			num_documento="97000309-1",
		)
		res_ing = ingesta_servicio.ingestar_dte_compra(self.emp1.name, dte_json)
		dte_name = res_ing["name"]
		vista = api.vista_previa_partida_compra(dte_name)

		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		pi.submit()

		gl = _gl_agrupado_por_cuenta(pi.name)
		self.assertEqual(gl, _partida_agrupada_por_cuenta(vista))
		self.assertEqual(gl[self.cuentas1["gasto_por_clasificar"]], (Decimal("100.00"), Decimal("0.00")))
		self.assertEqual(gl[self.cuentas1["ret_renta"]], (Decimal("0.00"), Decimal("10.00")))
		self.assertEqual(gl[self.cuentas1["cxp"]], (Decimal("0.00"), Decimal("90.00")))

	def test_rechazo_al_crear_partida_descuadrada(self):
		"""Mutación que detecta: no rechazar una partida descuadrada al crear la factura o no usar lista HTML."""
		dte_desc = self._ingestar_ccf(310, gravada="100.00")
		frappe.db.set_value("KontaFlow DTE Compra", dte_desc, "total_pagar", 113.01, update_modified=False)
		with self.assertRaises(frappe.ValidationError) as ctx:
			api.crear_factura_compra(dte_desc)
		mensaje = str(ctx.exception)
		self.assertIn("<ul>", mensaje)
		self.assertIn("<li>", mensaje)
		self.assertIn("La partida no cuadra", mensaje)

	def test_rechazo_al_crear_partida_incompleta(self):
		"""Mutación que detecta: no rechazar una partida incompleta (sin cuenta de enlace) al crear la factura."""
		dte_inc = self._ingestar_ccf(311, gravada="100.00")
		campo_iva = PAPELES_POR_CLAVE["iva_credito"].campo
		frappe.db.set_value("Company", self.emp1.name, campo_iva, None, update_modified=False)
		try:
			with self.assertRaises(frappe.ValidationError) as ctx:
				api.crear_factura_compra(dte_inc)
			mensaje = str(ctx.exception)
			self.assertIn("<ul>", mensaje)
			self.assertIn("<li>", mensaje)
			self.assertIn("IVA crédito fiscal", mensaje)
		finally:
			frappe.db.set_value(
				"Company", self.emp1.name, campo_iva, self.cuentas1["iva_credito"], update_modified=False
			)

	def test_rechazo_al_crear_sin_proveedor(self):
		"""Mutación que detecta: permitir crear factura cuando el DTE no tiene proveedor enlazado."""
		dte_sin_prov = self._ingestar_ccf(312, gravada="100.00")
		frappe.db.set_value("KontaFlow DTE Compra", dte_sin_prov, "proveedor", None, update_modified=False)
		with self.assertRaises(frappe.ValidationError) as ctx:
			api.crear_factura_compra(dte_sin_prov)
		self.assertIn(MENSAJE_SIN_PROVEEDOR_FACTURA, str(ctx.exception))

	def test_rechazo_al_crear_dte_descartado(self):
		"""Mutación que detecta: permitir crear factura desde un DTE en estado «Descartado»."""
		dte_descartado = self._ingestar_ccf(313, gravada="100.00")
		cambiar_estado_dte(dte_descartado, "Descartado", "Duplicado de prueba")
		with self.assertRaises(frappe.ValidationError) as ctx:
			api.crear_factura_compra(dte_descartado)
		self.assertIn(
			"No puede crear la factura de compra de un DTE en estado «Descartado»; "
			"solo se admiten DTE en «Recibido» o «En revisión».",
			str(ctx.exception),
		)

	def test_rechazo_al_crear_periodo_declarado(self):
		"""Mutación que detecta: permitir crear factura cuando el período del DTE está «Declarado»."""
		dte_per = self._ingestar_ccf(314, gravada="100.00")
		periodo = frappe.db.get_value("KontaFlow DTE Compra", dte_per, "periodo")
		frappe.db.set_value("KontaFlow Periodo", periodo, "estado", "Declarado", update_modified=False)
		try:
			with self.assertRaises(frappe.ValidationError) as ctx:
				api.crear_factura_compra(dte_per)
			self.assertIn(
				f"No puede modificar este DTE porque el período Octubre 2026 ({periodo}) está en estado «Declarado».",
				str(ctx.exception),
			)
		finally:
			frappe.db.set_value("KontaFlow Periodo", periodo, "estado", "Abierto", update_modified=False)

	def test_rechazo_al_crear_usuario_sin_acceso_empresa(self):
		"""Mutación que detecta: omitir la comprobación de acceso a la empresa del DTE al crear la factura."""
		dte_name = self._ingestar_ccf(3141, gravada="100.00")
		usuario_emp2 = self.fx.usuario("u2", self.emp2.name, "Accounts User")
		frappe.set_user(usuario_emp2)
		try:
			with self.assertRaises(frappe.PermissionError) as ctx:
				api.crear_factura_compra(dte_name)
			self.assertIn("No tiene acceso al DTE indicado", str(ctx.exception))
		finally:
			frappe.set_user("Administrator")

	def test_usuario_sin_permiso_de_crear_purchase_invoice_recibe_permission_error(self):
		"""Mutación que detecta: usar ``ignore_permissions=True`` al insertar la ``Purchase Invoice``.

		Un usuario contable con acceso a la empresa al que se le niega solo el permiso ``create`` de
		``Purchase Invoice``: el resto del flujo (lectura del DTE, cuentas, proveedor) sigue permitido,
		así que el rechazo solo puede venir de ``insert()`` respetando el permiso de ERPNext.
		"""
		dte_name = self._ingestar_ccf(3142, gravada="100.00")
		usuario = self.fx.usuario("sinpi", self.emp1.name, "Accounts User")
		original = frappe.permissions.has_permission

		def _sin_crear_factura(doctype, ptype="read", *args, **kwargs):
			if doctype == "Purchase Invoice" and ptype == "create":
				return False
			return original(doctype, ptype, *args, **kwargs)

		frappe.set_user(usuario)
		try:
			with patch("frappe.permissions.has_permission", side_effect=_sin_crear_factura):
				with self.assertRaises(frappe.PermissionError):
					api.crear_factura_compra(dte_name)
		finally:
			frappe.set_user("Administrator")
		self.assertFalse(frappe.db.exists("Purchase Invoice", {"kf_dte_compra": dte_name}))
		self.assertFalse(frappe.db.get_value("KontaFlow DTE Compra", dte_name, "factura_compra"))

	def test_kf_dte_compra_puesto_a_mano_se_rechaza(self):
		"""Mutación que detecta: quitar el hook ``validate`` que impide falsificar ``kf_dte_compra``."""
		dte_name = self._ingestar_ccf(315, gravada="100.00")
		proveedor = frappe.db.get_value("KontaFlow DTE Compra", dte_name, "proveedor")

		factura_manual = frappe.get_doc(
			{
				"doctype": "Purchase Invoice",
				"company": self.emp1.name,
				"supplier": proveedor,
				"kf_dte_compra": dte_name,
				"posting_date": "2026-10-15",
				"set_posting_time": 1,
				"credit_to": self.cuentas1["cxp"],
				"disable_rounded_total": 1,
				"cost_center": self.cuentas1["cost_center"],
				"items": [
					{
						"item_name": "Manual",
						"description": "Manual",
						"qty": 1,
						"rate": 100.0,
						"expense_account": self.cuentas1["gasto_por_clasificar"],
						"uom": "Nos",
						"cost_center": self.cuentas1["cost_center"],
					}
				],
			}
		)
		with self.assertRaises(frappe.ValidationError) as ctx:
			factura_manual.insert()
		self.assertIn(MENSAJE_ENLACE_MANUAL, str(ctx.exception))

	def test_cambiar_kf_dte_compra_en_factura_existente_se_rechaza(self):
		"""Mutación que detecta: no comprobar cambios de ``kf_dte_compra`` en una factura ya guardada."""
		dte_name = self._ingestar_ccf(3151, gravada="100.00")
		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		pi.kf_dte_compra = None
		with self.assertRaises(frappe.ValidationError) as ctx:
			pi.save()
		self.assertIn(MENSAJE_ENLACE_MANUAL, str(ctx.exception))

	def test_enmendar_factura_cancelada_con_campo_copiado_se_rechaza(self):
		"""Mutación que detecta: permitir enmendar con ``frappe.copy_doc(pi)`` una factura creada desde un DTE."""
		dte_name = self._ingestar_ccf(316, gravada="100.00")
		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		pi.submit()
		pi.cancel()

		enmendada = frappe.copy_doc(pi)
		enmendada.amended_from = pi.name
		# En pruebas ``frappe.copy_doc`` conserva ``docstatus`` (``frappe.in_test``); al enmendar
		# desde la pantalla la copia nace en borrador.
		enmendada.docstatus = 0
		with self.assertRaises(frappe.ValidationError) as ctx:
			enmendada.insert()
		self.assertIn(
			f"Esta factura se creó desde el DTE «{dte_name}»; para corregirla, créela de nuevo desde el DTE.",
			str(ctx.exception),
		)

	def test_enmendar_factura_cancelada_sin_campo_copiado_se_rechaza(self):
		"""Mutación que detecta: exigir que ``kf_dte_compra`` venga copiado para rechazar la enmienda."""
		dte_name = self._ingestar_ccf(317, gravada="100.00")
		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		pi.submit()
		pi.cancel()

		enmendada = frappe.copy_doc(pi, ignore_no_copy=False)
		enmendada.amended_from = pi.name
		# En pruebas ``frappe.copy_doc`` conserva ``docstatus`` (``frappe.in_test``); al enmendar
		# desde la pantalla la copia nace en borrador.
		enmendada.docstatus = 0
		self.assertFalse(enmendada.get("kf_dte_compra"))
		with self.assertRaises(frappe.ValidationError) as ctx:
			enmendada.insert()
		self.assertIn(
			f"Esta factura se creó desde el DTE «{dte_name}»; para corregirla, créela de nuevo desde el DTE.",
			str(ctx.exception),
		)

	def test_submit_rechaza_desmarcar_disable_rounded_total(self):
		"""Mutación que detecta: no rechazar en ``before_submit`` el desmarque de ``disable_rounded_total`` o duplicar con el GL."""
		dte_name = self._ingestar_ccf(318, gravada="100.31")
		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		pi.disable_rounded_total = 0
		pi.save()

		with self.assertRaises(frappe.ValidationError) as ctx:
			pi.submit()
		mensaje = str(ctx.exception)
		self.assertIn("Deshabilitar total redondeado", mensaje)
		self.assertNotIn("abona a Proveedores", mensaje)
		self.assertEqual(
			frappe.db.count("GL Entry", {"voucher_type": "Purchase Invoice", "voucher_no": pi.name}),
			0,
		)

	def test_submit_rechaza_is_paid_con_modo_de_pago(self):
		"""Mutación que detecta: permitir ``is_paid = 1`` en ``before_submit`` o duplicar el rechazo con el GL."""
		dte_name = self._ingestar_ccf(319, gravada="100.00")
		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		pi.is_paid = 1
		if frappe.db.exists("Mode of Payment", "Cash"):
			pi.mode_of_payment = "Cash"
		pi.cash_bank_account = self.cuentas1["caja"]
		pi.paid_amount = pi.grand_total
		pi.save()

		with self.assertRaises(frappe.ValidationError) as ctx:
			pi.submit()
		mensaje = str(ctx.exception)
		self.assertIn("Pagada", mensaje)
		self.assertNotIn("abona a Proveedores", mensaje)

	def test_submit_rechaza_write_off_amount(self):
		"""Mutación que detecta: permitir ``write_off_amount`` distinto de cero en ``before_submit`` o duplicar con el GL."""
		dte_name = self._ingestar_ccf(320, gravada="100.00")
		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		pi.write_off_amount = 1.00
		pi.write_off_account = self.cuentas1["gasto_reclasificado"]
		pi.write_off_cost_center = self.cuentas1["cost_center"]
		pi.save()

		with self.assertRaises(frappe.ValidationError) as ctx:
			pi.submit()
		mensaje = str(ctx.exception)
		self.assertIn("Write Off Amount", mensaje)
		self.assertNotIn("abona a Proveedores", mensaje)

	def test_submit_rechaza_posting_date_fuera_de_periodo(self):
		"""Mutación que detecta: no comprobar que ``posting_date`` caiga dentro del período del DTE."""
		dte_name = self._ingestar_ccf(321, gravada="100.00", fecha="2026-10-15")
		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		pi.posting_date = "2026-11-05"
		pi.save()

		with self.assertRaises(frappe.ValidationError) as ctx:
			pi.submit()
		mensaje = str(ctx.exception)
		self.assertIn("Fecha de contabilización", mensaje)
		self.assertIn("fuera del período", mensaje)

	def test_submit_rechaza_si_dte_no_apunta_a_la_factura(self):
		"""Mutación que detecta: no comprobar en ``before_submit`` que el DTE siga apuntando a esta factura."""
		dte_name = self._ingestar_ccf(322, gravada="100.00")
		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		frappe.db.set_value("KontaFlow DTE Compra", dte_name, "factura_compra", None, update_modified=False)

		with self.assertRaises(frappe.ValidationError) as ctx:
			pi.submit()
		self.assertIn("no apunta a esta factura", str(ctx.exception))

	def test_submit_rechaza_si_proveedor_no_coincide_con_dte(self):
		"""Mutación que detecta: no comprobar en ``before_submit`` que ``supplier`` coincida con el DTE."""
		dte_1 = self._ingestar_ccf(323, gravada="100.00")
		dte_2 = self._ingestar_ccf(324, gravada="50.00")
		otro_proveedor = frappe.db.get_value("KontaFlow DTE Compra", dte_2, "proveedor")

		res = api.crear_factura_compra(dte_1)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		pi.supplier = otro_proveedor
		# La dirección del proveedor anterior la rechazaría ERPNext antes del control de KontaFlow.
		pi.supplier_address = None
		pi.address_display = None
		pi.save()

		with self.assertRaises(frappe.ValidationError) as ctx:
			pi.submit()
		self.assertIn("El proveedor de la factura", str(ctx.exception))

	def test_submit_rechaza_si_partida_queda_incompleta_tras_crear_borrador(self):
		"""Mutación que detecta: no recalcular la partida de KF-10.1 en ``before_submit`` (comprobación 2)."""
		dte_name = self._ingestar_ccf(325, gravada="100.00")
		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		campo_iva = PAPELES_POR_CLAVE["iva_credito"].campo
		frappe.db.set_value("Company", self.emp1.name, campo_iva, None, update_modified=False)
		try:
			with self.assertRaises(frappe.ValidationError) as ctx:
				pi.submit()
			self.assertIn("IVA crédito fiscal", str(ctx.exception))
		finally:
			frappe.db.set_value(
				"Company", self.emp1.name, campo_iva, self.cuentas1["iva_credito"], update_modified=False
			)

	def test_periodo_no_editable_rechaza_on_submit(self):
		"""Mutación que detecta: no validar período editable en ``on_submit`` de una factura enlazada."""
		dte_name = self._ingestar_ccf(326, gravada="100.00")
		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		periodo = frappe.db.get_value("KontaFlow DTE Compra", dte_name, "periodo")
		frappe.db.set_value("KontaFlow Periodo", periodo, "estado", "Declarado", update_modified=False)
		try:
			with self.assertRaises(frappe.ValidationError) as ctx:
				pi.submit()
			self.assertIn(
				f"No puede modificar este DTE porque el período Octubre 2026 ({periodo}) está en estado «Declarado».",
				str(ctx.exception),
			)
		finally:
			frappe.db.set_value("KontaFlow Periodo", periodo, "estado", "Abierto", update_modified=False)

	def test_periodo_no_editable_rechaza_on_cancel_de_factura_enlazada(self):
		"""Mutación que detecta: no validar período editable en ``on_cancel`` de una factura enlazada."""
		dte_name = self._ingestar_ccf(327, gravada="100.00")
		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		pi.submit()
		periodo = frappe.db.get_value("KontaFlow DTE Compra", dte_name, "periodo")
		frappe.db.set_value("KontaFlow Periodo", periodo, "estado", "Declarado", update_modified=False)
		try:
			with self.assertRaises(frappe.ValidationError) as ctx:
				pi.cancel()
			self.assertIn(
				f"No puede modificar este DTE porque el período Octubre 2026 ({periodo}) está en estado «Declarado».",
				str(ctx.exception),
			)
		finally:
			frappe.db.set_value("KontaFlow Periodo", periodo, "estado", "Abierto", update_modified=False)

	def test_periodo_no_editable_rechaza_on_trash_de_borrador_enlazado(self):
		"""Mutación que detecta: no validar período editable en ``on_trash`` de un borrador enlazado."""
		dte_name = self._ingestar_ccf(328, gravada="100.00")
		res = api.crear_factura_compra(dte_name)
		periodo = frappe.db.get_value("KontaFlow DTE Compra", dte_name, "periodo")
		frappe.db.set_value("KontaFlow Periodo", periodo, "estado", "Declarado", update_modified=False)
		try:
			with self.assertRaises(frappe.ValidationError) as ctx:
				frappe.delete_doc("Purchase Invoice", res["factura"])
			self.assertIn(
				f"No puede modificar este DTE porque el período Octubre 2026 ({periodo}) está en estado «Declarado».",
				str(ctx.exception),
			)
		finally:
			frappe.db.set_value("KontaFlow Periodo", periodo, "estado", "Abierto", update_modified=False)

	def test_periodo_no_editable_permite_on_cancel_si_dte_ya_no_enlaza_factura(self):
		"""Mutación que detecta: validar período editable antes de verificar si el DTE apunta a la factura en ``on_cancel``."""
		dte_name = self._ingestar_ccf(329, gravada="100.00")
		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		pi.submit()
		periodo = frappe.db.get_value("KontaFlow DTE Compra", dte_name, "periodo")
		frappe.db.set_value("KontaFlow DTE Compra", dte_name, "factura_compra", None, update_modified=False)
		frappe.db.set_value("KontaFlow Periodo", periodo, "estado", "Declarado", update_modified=False)
		try:
			pi.cancel()
			self.assertEqual(pi.docstatus, 2)
			self.assertEqual(
				frappe.db.get_value("KontaFlow DTE Compra", dte_name, "estado"), ESTADO_CONTABILIZADO
			)
		finally:
			frappe.db.set_value("KontaFlow Periodo", periodo, "estado", "Abierto", update_modified=False)

	def test_nota_credito_05_con_impuesto_alterado_se_rechaza_al_submit(self):
		"""Mutación que detecta: no rechazar al contabilizar una nota de crédito (05) con impuesto alterado en 0.01."""
		dte_json = nc_con_importes(
			330, receptor_nit=NIT_EMP_1, fecha="2026-10-15", gravada="100.00", iva="13.00"
		)
		res_ing = ingesta_servicio.ingestar_dte_compra(self.emp1.name, dte_json)
		dte_name = res_ing["name"]
		res = api.crear_factura_compra(dte_name)

		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		pi.taxes[0].tax_amount = -13.01
		pi.save()

		with self.assertRaises(frappe.ValidationError) as ctx:
			pi.submit()
		mensaje = str(ctx.exception)
		self.assertIn("13.01", mensaje)
		self.assertIn("13.00", mensaje)
		self.assertIn("No se contabilizó", mensaje)
		self.assertEqual(
			frappe.db.count("GL Entry", {"voucher_type": "Purchase Invoice", "voucher_no": pi.name}),
			0,
		)

	def test_nota_debito_06_crea_contabiliza_y_gl_igual_a_partida(self):
		"""Mutación que detecta: tratar mal la nota de débito (06) al crear o contabilizar la factura."""
		dte_json = nd_con_importes(
			331, receptor_nit=NIT_EMP_1, fecha="2026-10-15", gravada="100.00", iva="13.00"
		)
		res_ing = ingesta_servicio.ingestar_dte_compra(self.emp1.name, dte_json)
		dte_name = res_ing["name"]
		vista = api.vista_previa_partida_compra(dte_name)

		res = api.crear_factura_compra(dte_name)
		pi = frappe.get_doc("Purchase Invoice", res["factura"])
		self.assertEqual(int(pi.is_return), 0)
		pi.submit()

		gl = _gl_agrupado_por_cuenta(pi.name)
		self.assertEqual(gl, _partida_agrupada_por_cuenta(vista))
		self.assertEqual(
			frappe.db.get_value("KontaFlow DTE Compra", dte_name, "estado"), ESTADO_CONTABILIZADO
		)
