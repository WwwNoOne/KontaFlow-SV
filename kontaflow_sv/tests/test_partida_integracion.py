"""Pruebas de integración (con MariaDB, sin commit) para la vista previa de partida de compra (KF-10.1)."""

from __future__ import annotations

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.bandeja.servicio import cambiar_estado_dte
from kontaflow_sv.configuracion.cuentas_enlace import PAPELES_POR_CLAVE
from kontaflow_sv.ingesta import servicio as ingesta_servicio
from kontaflow_sv.kontaflow_sv.doctype.kontaflow_dte_compra.kontaflow_dte_compra import _firma
from kontaflow_sv.tests.fixtures import FixturesDePrueba, ccf_con_importes

NIT_EMP_1 = "06149000000201"
NIT_EMP_2 = "06149000000202"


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


def _asignar_cuentas_enlace_minimas(company: str, abbr: str) -> dict[str, str]:
	cxp_defecto = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Liability", "account_type": "Payable", "is_group": 0},
		"name",
	) or _crear_cuenta_hoja(company, f"Proveedores Defecto {abbr}", "Liability", "Payable")
	cxp_especial = _crear_cuenta_hoja(company, f"Proveedores Especial {abbr}", "Liability", "Payable")
	gasto_proveedor = _crear_cuenta_hoja(company, f"Gasto Proveedor {abbr}", "Expense")
	gasto_por_clasificar = _crear_cuenta_hoja(company, f"Gastos por Clasificar {abbr}", "Expense")
	iva_credito = _crear_cuenta_hoja(company, f"IVA Credito Fiscal {abbr}", "Asset", "Tax")
	iva_percibido = _crear_cuenta_hoja(company, f"IVA Percibido {abbr}", "Asset", "Tax")
	ret_iva = _crear_cuenta_hoja(company, f"Retencion IVA Por Pagar {abbr}", "Liability", "Tax")
	ret_renta = _crear_cuenta_hoja(company, f"Retencion Renta Por Pagar {abbr}", "Liability", "Tax")

	frappe.db.set_value(
		"Company",
		company,
		{
			PAPELES_POR_CLAVE["proveedores"].campo: cxp_defecto,
			PAPELES_POR_CLAVE["gastos_por_clasificar"].campo: gasto_por_clasificar,
			PAPELES_POR_CLAVE["iva_credito"].campo: iva_credito,
			PAPELES_POR_CLAVE["iva_percibido"].campo: iva_percibido,
			PAPELES_POR_CLAVE["retencion_iva_por_pagar"].campo: ret_iva,
			PAPELES_POR_CLAVE["retencion_renta_por_pagar"].campo: ret_renta,
		},
		update_modified=False,
	)
	return {
		"cxp_defecto": cxp_defecto,
		"cxp_especial": cxp_especial,
		"gasto_proveedor": gasto_proveedor,
		"gasto_por_clasificar": gasto_por_clasificar,
		"iva_credito": iva_credito,
		"iva_percibido": iva_percibido,
		"ret_iva": ret_iva,
		"ret_renta": ret_renta,
	}


class TestPartidaCompraIntegracion(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.fx = FixturesDePrueba()
		self.fx.preparar()
		self.addCleanup(self.fx.limpiar)
		self.emp1 = self.fx.empresa("PA1", NIT_EMP_1)
		self.emp2 = self.fx.empresa("PA2", NIT_EMP_2)
		self.cuentas1 = _asignar_cuentas_enlace_minimas(self.emp1.name, self.emp1.abbr)
		self.token = self.fx.token

	def _nit_unico(self, sufijo: int) -> str:
		return f"98000000{sufijo:06d}"

	def _ingestar_ccf(self, numero: int, nit_emisor: str, nombre_emisor: str) -> str:
		dte_json = ccf_con_importes(
			numero,
			"2026-10-15",
			gravada="120.00",
			receptor_nit=NIT_EMP_1,
			**{"emisor.nit": nit_emisor, "emisor.nombre": nombre_emisor},
		)
		res = ingesta_servicio.ingestar_dte_compra(self.emp1.name, dte_json)
		return res["name"]

	def test_proveedor_con_cuenta_de_gasto_usa_esa_cuenta(self):
		"""Mutación que detecta: ignorar ``kf_cuentas_gasto`` del proveedor y usar siempre «Gastos por clasificar»."""
		nit = self._nit_unico(201)
		dte_name = self._ingestar_ccf(201, nit, f"PROV CON CUENTA {self.token}")
		proveedor = frappe.db.get_value("KontaFlow DTE Compra", dte_name, "proveedor")

		sup = frappe.get_doc("Supplier", proveedor)
		sup.append(
			"kf_cuentas_gasto",
			{"company": self.emp1.name, "cuenta_gasto": self.cuentas1["gasto_proveedor"]},
		)
		sup.save(ignore_permissions=True)

		res = api.vista_previa_partida_compra(dte_name)
		self.assertEqual(res["estado"], "cuadrada")
		self.assertEqual(res["problemas"], [])
		self.assertEqual(res["avisos"], [])
		lineas = {linea["clave"]: linea for linea in res["lineas"]}
		self.assertEqual(lineas["gasto"]["cuenta"], self.cuentas1["gasto_proveedor"])
		self.assertEqual(lineas["gasto"]["debe"], "120.00")
		self.assertEqual(lineas["iva_credito"]["cuenta"], self.cuentas1["iva_credito"])
		self.assertEqual(lineas["iva_credito"]["debe"], "15.60")
		self.assertEqual(lineas["proveedores"]["cuenta"], self.cuentas1["cxp_defecto"])
		self.assertEqual(lineas["proveedores"]["haber"], "135.60")

	def test_proveedor_sin_cuenta_usa_gastos_por_clasificar_y_aviso(self):
		"""Mutación que detecta: no usar «Gastos por clasificar» o no emitir el aviso cuando el proveedor no tiene cuenta."""
		nit = self._nit_unico(202)
		dte_name = self._ingestar_ccf(202, nit, f"PROV SIN CUENTA {self.token}")

		res = api.vista_previa_partida_compra(dte_name)
		self.assertEqual(res["estado"], "cuadrada")
		lineas = {linea["clave"]: linea for linea in res["lineas"]}
		self.assertEqual(lineas["gasto"]["cuenta"], self.cuentas1["gasto_por_clasificar"])
		self.assertTrue(any("Gastos por clasificar" in aviso for aviso in res["avisos"]))

	def test_cxp_del_supplier_prevalece_sobre_defecto_empresa(self):
		"""Mutación que detecta: leer siempre ``default_payable_account`` en vez de ``find_party_account``."""
		nit = self._nit_unico(203)
		dte_name = self._ingestar_ccf(203, nit, f"PROV CXP PROPIA {self.token}")
		proveedor = frappe.db.get_value("KontaFlow DTE Compra", dte_name, "proveedor")

		# Antes de asignar fila en Supplier.accounts usa la cuenta por defecto de la empresa.
		res_defecto = api.vista_previa_partida_compra(dte_name)
		lineas_defecto = {linea["clave"]: linea for linea in res_defecto["lineas"]}
		self.assertEqual(lineas_defecto["proveedores"]["cuenta"], self.cuentas1["cxp_defecto"])

		# Al asignar cuenta CxP propia en Supplier.accounts prevalece sobre la de la empresa.
		sup = frappe.get_doc("Supplier", proveedor)
		sup.append(
			"accounts",
			{"company": self.emp1.name, "account": self.cuentas1["cxp_especial"]},
		)
		sup.save(ignore_permissions=True)

		res_propia = api.vista_previa_partida_compra(dte_name)
		lineas_propia = {linea["clave"]: linea for linea in res_propia["lineas"]}
		self.assertEqual(lineas_propia["proveedores"]["cuenta"], self.cuentas1["cxp_especial"])

	def test_cxp_sin_permiso_de_lectura_sobre_account_obtiene_vista_previa(self):
		"""Mutación que detecta: volver a ``get_party_account`` en ``_resolver_cuenta_cxp``."""
		nit = self._nit_unico(207)
		dte_name = self._ingestar_ccf(207, nit, f"PROV SIN PERM CTA {self.token}")
		usuario_emp1 = self.fx.usuario("sincta", self.emp1.name, "Accounts User")

		has_permission_original = frappe.has_permission

		def _has_permission_sin_account(doctype, *args, **kwargs):
			if doctype == "Account":
				if kwargs.get("throw"):
					raise frappe.PermissionError("Sin permiso sobre Account")
				return False
			return has_permission_original(doctype, *args, **kwargs)

		frappe.set_user(usuario_emp1)
		try:
			with patch("frappe.has_permission", side_effect=_has_permission_sin_account):
				res = api.vista_previa_partida_compra(dte_name)
		finally:
			frappe.set_user("Administrator")

		self.assertEqual(res["estado"], "cuadrada")
		lineas = {linea["clave"]: linea for linea in res["lineas"]}
		self.assertEqual(lineas["proveedores"]["cuenta"], self.cuentas1["cxp_defecto"])

	def test_usuario_sin_acceso_a_empresa_del_dte_recibe_permission_error(self):
		"""Mutación que detecta: omitir ``frappe.has_permission`` sobre el documento DTE."""
		nit = self._nit_unico(204)
		dte_name = self._ingestar_ccf(204, nit, f"PROV PERM {self.token}")
		usuario_emp2 = self.fx.usuario("sinacc", self.emp2.name, "Accounts User")

		frappe.set_user(usuario_emp2)
		try:
			with self.assertRaises(frappe.PermissionError):
				api.vista_previa_partida_compra(dte_name)
		finally:
			frappe.set_user("Administrator")

	def test_tiene_acceso_falso_lanza_permission_error_aunque_pase_permiso_documento(self):
		"""Mutación que detecta: omitir la comprobación ``_tiene_acceso(doc.company)`` tras el permiso del documento."""
		nit = self._nit_unico(208)
		dte_name = self._ingestar_ccf(208, nit, f"PROV SIN EMP {self.token}")
		usuario_emp1 = self.fx.usuario("sinemp", self.emp1.name, "Accounts User")

		frappe.set_user(usuario_emp1)
		try:
			with (
				patch("kontaflow_sv.partida.servicio._tiene_acceso", return_value=False),
				self.assertRaisesRegex(frappe.PermissionError, "empresa"),
			):
				api.vista_previa_partida_compra(dte_name)
		finally:
			frappe.set_user("Administrator")

	def test_dte_descartado_lanza_validation_error(self):
		"""Mutación que detecta: permitir calcular la vista previa en un DTE descartado."""
		nit = self._nit_unico(205)
		dte_name = self._ingestar_ccf(205, nit, f"PROV DESC {self.token}")
		cambiar_estado_dte(dte_name, "Descartado", motivo="Prueba de descarte")

		with self.assertRaisesRegex(frappe.ValidationError, "descartado"):
			api.vista_previa_partida_compra(dte_name)

	def test_vista_previa_no_modifica_dte_ni_firma(self):
		"""Mutación que detecta: guardar algo en el DTE o incluir el campo HTML en ``_firma``."""
		nit = self._nit_unico(206)
		dte_name = self._ingestar_ccf(206, nit, f"PROV INMUT {self.token}")

		doc_antes = frappe.get_doc("KontaFlow DTE Compra", dte_name)
		modified_antes = doc_antes.modified
		firma_antes = _firma(doc_antes)
		self.assertNotIn("partida_propuesta_html", firma_antes)

		res = api.vista_previa_partida_compra(dte_name)
		self.assertEqual(res["estado"], "cuadrada")

		doc_despues = frappe.get_doc("KontaFlow DTE Compra", dte_name)
		self.assertEqual(doc_despues.modified, modified_antes)
		self.assertEqual(_firma(doc_despues), firma_antes)
