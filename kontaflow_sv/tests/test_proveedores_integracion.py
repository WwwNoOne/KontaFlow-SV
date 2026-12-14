"""Pruebas de integración (con MariaDB, sin commit) para proveedores desde DTE y cuentas de gasto (KF-09)."""

from __future__ import annotations

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.ingesta import servicio as ingesta_servicio
from kontaflow_sv.patches import (
	v0_kf09_1_documento_normalizado_proveedor as parche_doc_supplier,
)
from kontaflow_sv.patches import (
	v0_kf09_2_proveedor_en_dte_compra as parche_dte_proveedor,
)
from kontaflow_sv.proveedores import servicio as proveedores_servicio
from kontaflow_sv.tests.fixtures import FixturesDePrueba, fse_con_importes
from kontaflow_sv.tests.utilidades import construir_ccf

NIT_EMP_1 = "06149000000101"
NIT_EMP_2 = "06149000000102"


def _cuenta_gasto_hoja(company: str) -> str:
	cuenta = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Expense", "is_group": 0, "disabled": 0},
		"name",
	)
	if not cuenta:
		raise AssertionError(f"La empresa {company} no tiene cuenta de gasto de detalle.")
	return cuenta


def _cuenta_activo_hoja(company: str) -> str:
	cuenta = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Asset", "is_group": 0, "disabled": 0},
		"name",
	)
	if not cuenta:
		raise AssertionError(f"La empresa {company} no tiene cuenta de activo de detalle.")
	return cuenta


def _cuenta_grupo_gasto(company: str) -> str:
	cuenta = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Expense", "is_group": 1},
		"name",
	)
	if not cuenta:
		raise AssertionError(f"La empresa {company} no tiene cuenta de gasto de grupo.")
	return cuenta


class TestProveedoresIntegracion(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.fx = FixturesDePrueba()
		self.fx.preparar()
		self.emp1 = self.fx.empresa("P1", NIT_EMP_1)
		self.emp2 = self.fx.empresa("P2", NIT_EMP_2)
		self.token = self.fx.token

	def _nit_unico(self, sufijo: int) -> str:
		# 14 dígitos sintéticos derivados del sufijo para evitar choques entre pruebas.
		return f"99000000{sufijo:06d}"

	def _dui_unico(self, sufijo: int) -> str:
		return f"9{sufijo:07d}-1"

	def test_dte_proveedor_nuevo_crea_supplier_y_address(self):
		nit = self._nit_unico(101)
		nombre_prov = f"PROVEEDOR NUEVO {self.token}"
		dte_json = construir_ccf(
			101,
			receptor_nit=NIT_EMP_1,
			version_dte=4,
			**{
				"emisor.nit": nit,
				"emisor.nrc": "321456",
				"emisor.nombre": nombre_prov,
				"emisor.codActividad": "62010",
				"emisor.direccion": {
					"departamento": "06",
					"municipio": "23",
					"distrito": "14",
					"complemento": "Colonia Escalón, Pasaje 1 #10",
				},
			},
		)
		res = ingesta_servicio.ingestar_dte_compra(self.emp1.name, dte_json)
		dte = frappe.get_doc("KontaFlow DTE Compra", res["name"])

		self.assertEqual(dte.proveedor, nombre_prov)
		prov = frappe.get_doc("Supplier", dte.proveedor)
		self.assertEqual(prov.kf_documento_normalizado, nit)
		self.assertEqual(prov.tax_id, nit)
		self.assertEqual(prov.country, "El Salvador")
		self.assertEqual(prov.kf_tipo_documento, "CAT-022-36")
		self.assertEqual(prov.kf_nrc, "321456")
		self.assertEqual(prov.kf_actividad_economica, "CAT-019-62010")
		self.assertEqual(prov.kf_departamento, "CAT-012-06")
		self.assertEqual(prov.kf_municipio, "CAT-013-06-23")
		self.assertEqual(prov.kf_distrito, "CAT-008-06-14")
		self.assertTrue(prov.supplier_primary_address)

		addr = frappe.get_doc("Address", prov.supplier_primary_address)
		self.assertEqual(addr.address_line1, "Colonia Escalón, Pasaje 1 #10")
		self.assertEqual(addr.country, "El Salvador")
		self.assertTrue(addr.city)
		self.assertEqual(addr.is_primary_address, 1)

	def test_segundo_dte_mismo_nit_empareja_sin_crear_otro(self):
		nit = self._nit_unico(102)
		nombre_prov = f"PROVEEDOR REPETIDO {self.token}"
		dte_1 = construir_ccf(
			102, receptor_nit=NIT_EMP_1, **{"emisor.nit": nit, "emisor.nombre": nombre_prov}
		)
		dte_2 = construir_ccf(
			103, receptor_nit=NIT_EMP_1, **{"emisor.nit": nit, "emisor.nombre": nombre_prov}
		)

		r1 = ingesta_servicio.ingestar_dte_compra(self.emp1.name, dte_1)
		r2 = ingesta_servicio.ingestar_dte_compra(self.emp1.name, dte_2)

		p1 = frappe.db.get_value("KontaFlow DTE Compra", r1["name"], "proveedor")
		p2 = frappe.db.get_value("KontaFlow DTE Compra", r2["name"], "proveedor")
		self.assertEqual(p1, p2)
		self.assertEqual(frappe.db.count("Supplier", {"kf_documento_normalizado": nit}), 1)

	def test_dte_14_crea_proveedor_desde_receptor(self):
		dui = self._dui_unico(104)
		dui_norm = dui.replace("-", "")
		dte_json = fse_con_importes(
			104,
			emisor_nit=NIT_EMP_1,
			tipo_documento="13",
			num_documento=dui,
		)
		res = ingesta_servicio.ingestar_dte_compra(self.emp1.name, dte_json)
		proveedor = frappe.db.get_value("KontaFlow DTE Compra", res["name"], "proveedor")
		self.assertTrue(proveedor)

		prov = frappe.get_doc("Supplier", proveedor)
		self.assertEqual(prov.kf_documento_normalizado, dui_norm)
		self.assertEqual(prov.kf_tipo_documento, "CAT-022-13")
		self.assertEqual(prov.tax_id, dui_norm)

	def test_nombre_repetido_con_otro_nit_recibe_sufijo(self):
		nit1 = self._nit_unico(105)
		nit2 = self._nit_unico(106)
		nombre_comun = f"DISTRIBUIDORA COMUN {self.token}"

		r1 = ingesta_servicio.ingestar_dte_compra(
			self.emp1.name,
			construir_ccf(105, receptor_nit=NIT_EMP_1, **{"emisor.nit": nit1, "emisor.nombre": nombre_comun}),
		)
		r2 = ingesta_servicio.ingestar_dte_compra(
			self.emp1.name,
			construir_ccf(106, receptor_nit=NIT_EMP_1, **{"emisor.nit": nit2, "emisor.nombre": nombre_comun}),
		)

		p1 = frappe.db.get_value("KontaFlow DTE Compra", r1["name"], "proveedor")
		p2 = frappe.db.get_value("KontaFlow DTE Compra", r2["name"], "proveedor")
		self.assertEqual(p1, nombre_comun)
		self.assertEqual(p2, f"{nombre_comun} ({nit2})")
		self.assertNotEqual(p1, p2)

	def test_nrc_distinto_da_advertencia_y_no_cambia_proveedor(self):
		nit = self._nit_unico(107)
		nombre_prov = f"PROVEEDOR NRC {self.token}"

		r1 = ingesta_servicio.ingestar_dte_compra(
			self.emp1.name,
			construir_ccf(
				107,
				receptor_nit=NIT_EMP_1,
				**{"emisor.nit": nit, "emisor.nombre": nombre_prov, "emisor.nrc": "111111"},
			),
		)
		r2 = ingesta_servicio.ingestar_dte_compra(
			self.emp1.name,
			construir_ccf(
				108,
				receptor_nit=NIT_EMP_1,
				**{"emisor.nit": nit, "emisor.nombre": nombre_prov, "emisor.nrc": "222222"},
			),
		)

		dte2 = frappe.get_doc("KontaFlow DTE Compra", r2["name"])
		self.assertEqual(dte2.proveedor, frappe.db.get_value("KontaFlow DTE Compra", r1["name"], "proveedor"))
		self.assertIn("222222", dte2.advertencias or "")
		self.assertIn("111111", dte2.advertencias or "")
		self.assertEqual(frappe.db.get_value("Supplier", dte2.proveedor, "kf_nrc"), "111111")

	def test_accounts_user_sin_permiso_de_crear_supplier_sube_dte_y_crea_proveedor(self):
		usuario = self.fx.usuario("auxprov", self.emp1.name, "Accounts User")
		nit = self._nit_unico(109)
		nombre_prov = f"PROVEEDOR AUX {self.token}"

		frappe.set_user(usuario)
		try:
			self.assertFalse(frappe.has_permission("Supplier", "create"))
			res = ingesta_servicio.ingestar_dte_compra(
				self.emp1.name,
				construir_ccf(
					109,
					receptor_nit=NIT_EMP_1,
					**{"emisor.nit": nit, "emisor.nombre": nombre_prov},
				),
			)
		finally:
			frappe.set_user("Administrator")

		proveedor = frappe.db.get_value("KontaFlow DTE Compra", res["name"], "proveedor")
		self.assertEqual(proveedor, nombre_prov)

	def test_kf_documento_normalizado_es_unico_en_base(self):
		nit = self._nit_unico(110)
		frappe.get_doc(
			{
				"doctype": "Supplier",
				"supplier_name": f"SUP UNICO A {self.token}",
				"kf_documento_normalizado": nit,
			}
		).insert(ignore_permissions=True)

		with self.assertRaises(frappe.UniqueValidationError):
			frappe.get_doc(
				{
					"doctype": "Supplier",
					"supplier_name": f"SUP UNICO B {self.token}",
					"kf_documento_normalizado": nit,
				}
			).insert(ignore_permissions=True)

	def test_proveedor_es_campo_de_flujo_protegido_en_dte(self):
		nit = self._nit_unico(111)
		res = ingesta_servicio.ingestar_dte_compra(
			self.emp1.name,
			construir_ccf(
				111,
				receptor_nit=NIT_EMP_1,
				**{"emisor.nit": nit, "emisor.nombre": f"SUP FLUJO 1 {self.token}"},
			),
		)
		otro_sup = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": f"SUP FLUJO 2 {self.token}"}
		).insert(ignore_permissions=True)

		dte = frappe.get_doc("KontaFlow DTE Compra", res["name"])
		dte.proveedor = otro_sup.name
		with self.assertRaises(frappe.ValidationError):
			dte.save()

		dte.reload()
		dte.proveedor = otro_sup.name
		dte.flags.cambio_flujo_autorizado = True
		dte.save()
		self.assertEqual(frappe.db.get_value("KontaFlow DTE Compra", res["name"], "proveedor"), otro_sup.name)

	def test_parche_documento_normalizado_idempotente_y_sin_duplicados(self):
		nit_unico = self._nit_unico(112)
		nit_dup = self._nit_unico(113)
		sup_ok = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": f"SUP PARCHE OK {self.token}"}
		).insert(ignore_permissions=True)
		sup_dup1 = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": f"SUP PARCHE DUP1 {self.token}"}
		).insert(ignore_permissions=True)
		sup_dup2 = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": f"SUP PARCHE DUP2 {self.token}"}
		).insert(ignore_permissions=True)
		# Simula proveedores creados antes de KF-09 (tax_id informado, kf_documento_normalizado vacío).
		frappe.db.set_value(
			"Supplier",
			sup_ok.name,
			"tax_id",
			f"{nit_unico[:4]}-{nit_unico[4:10]}-{nit_unico[10:13]}-{nit_unico[13:]}",
			update_modified=False,
		)
		frappe.db.set_value("Supplier", sup_dup1.name, "tax_id", nit_dup, update_modified=False)
		frappe.db.set_value("Supplier", sup_dup2.name, "tax_id", nit_dup, update_modified=False)

		logs_registrados = []
		with (
			patch.object(parche_doc_supplier, "instalar_campos_fiscales"),
			patch.object(parche_doc_supplier, "instalar_campos_proveedor"),
			patch.object(frappe.db, "commit"),
			patch.object(frappe, "log_error", side_effect=lambda **kw: logs_registrados.append(kw)),
		):
			parche_doc_supplier.execute()
			self.assertEqual(
				frappe.db.get_value("Supplier", sup_ok.name, "kf_documento_normalizado"), nit_unico
			)
			self.assertFalse(frappe.db.get_value("Supplier", sup_dup1.name, "kf_documento_normalizado"))
			self.assertFalse(frappe.db.get_value("Supplier", sup_dup2.name, "kf_documento_normalizado"))
			self.assertTrue(any(nit_dup in str(log.get("title", "")) for log in logs_registrados))

			# Segunda ejecución: idempotente
			parche_doc_supplier.execute()
			self.assertEqual(
				frappe.db.get_value("Supplier", sup_ok.name, "kf_documento_normalizado"), nit_unico
			)

	def test_parche_proveedor_en_dte_compra_es_idempotente(self):
		nit = self._nit_unico(114)
		res = ingesta_servicio.ingestar_dte_compra(
			self.emp1.name,
			construir_ccf(
				114,
				receptor_nit=NIT_EMP_1,
				**{"emisor.nit": nit, "emisor.nombre": f"SUP PARCHE DTE {self.token}"},
			),
		)
		proveedor_original = frappe.db.get_value("KontaFlow DTE Compra", res["name"], "proveedor")
		frappe.db.set_value("KontaFlow DTE Compra", res["name"], "proveedor", None, update_modified=False)

		with (
			patch.object(parche_dte_proveedor, "instalar_campos_fiscales"),
			patch.object(parche_dte_proveedor, "instalar_campos_proveedor"),
			patch.object(frappe.db, "commit"),
		):
			parche_dte_proveedor.execute()
			self.assertEqual(
				frappe.db.get_value("KontaFlow DTE Compra", res["name"], "proveedor"),
				proveedor_original,
			)
			# Segunda ejecución: idempotente y sin duplicar proveedores
			parche_dte_proveedor.execute()
			self.assertEqual(frappe.db.count("Supplier", {"kf_documento_normalizado": nit}), 1)

	def test_validacion_tabla_cuentas_gasto_en_supplier(self):
		gasto_e1 = _cuenta_gasto_hoja(self.emp1.name)
		gasto_e2 = _cuenta_gasto_hoja(self.emp2.name)
		activo_e1 = _cuenta_activo_hoja(self.emp1.name)
		grupo_e1 = _cuenta_grupo_gasto(self.emp1.name)

		sup = frappe.get_doc({"doctype": "Supplier", "supplier_name": f"SUP CUENTAS {self.token}"})
		sup.append("kf_cuentas_gasto", {"company": self.emp1.name, "cuenta_gasto": gasto_e1})
		sup.insert(ignore_permissions=True)

		# Duplicar empresa falla
		sup.append("kf_cuentas_gasto", {"company": self.emp1.name, "cuenta_gasto": gasto_e1})
		with self.assertRaises(frappe.ValidationError):
			sup.save(ignore_permissions=True)

		# Cuenta de otra empresa falla
		sup.reload()
		sup.kf_cuentas_gasto[0].cuenta_gasto = gasto_e2
		with self.assertRaises(frappe.ValidationError):
			sup.save(ignore_permissions=True)

		# Cuenta de grupo falla
		sup.reload()
		sup.kf_cuentas_gasto[0].cuenta_gasto = grupo_e1
		with self.assertRaises(frappe.ValidationError):
			sup.save(ignore_permissions=True)

		# Cuenta que no es Expense falla
		sup.reload()
		sup.kf_cuentas_gasto[0].cuenta_gasto = activo_e1
		with self.assertRaises(frappe.ValidationError):
			sup.save(ignore_permissions=True)

	def test_api_cuenta_gasto_proveedor_tres_casos_y_permiso_empresa(self):
		gasto_e1 = _cuenta_gasto_hoja(self.emp1.name)
		gasto_e2 = _cuenta_gasto_hoja(self.emp2.name)

		sup = frappe.get_doc({"doctype": "Supplier", "supplier_name": f"SUP API {self.token}"})
		sup.append("kf_cuentas_gasto", {"company": self.emp1.name, "cuenta_gasto": gasto_e1})
		sup.insert(ignore_permissions=True)

		# Caso 1: cuenta en el proveedor
		res1 = api.cuenta_gasto_proveedor(sup.name, self.emp1.name)
		self.assertEqual(res1, {"cuenta": gasto_e1, "origen": "proveedor"})

		# Caso 2: sin cuenta en el proveedor, usa kf_cuenta_gastos_por_clasificar de la empresa
		frappe.db.set_value(
			"Company", self.emp2.name, "kf_cuenta_gastos_por_clasificar", gasto_e2, update_modified=False
		)
		res2 = api.cuenta_gasto_proveedor(sup.name, self.emp2.name)
		self.assertEqual(res2, {"cuenta": gasto_e2, "origen": "por_clasificar"})

		# Caso 3: ni el proveedor ni la empresa tienen cuenta
		frappe.db.set_value(
			"Company", self.emp2.name, "kf_cuenta_gastos_por_clasificar", None, update_modified=False
		)
		res3 = api.cuenta_gasto_proveedor(sup.name, self.emp2.name)
		self.assertIsNone(res3["cuenta"])
		self.assertIsNone(res3["origen"])
		self.assertIn("Gastos por clasificar", res3["mensaje"])

		# Permisos: usuario restringido a emp1 no puede consultar emp2
		usuario = self.fx.usuario("permprov", self.emp1.name, "Accounts User")
		frappe.set_user(usuario)
		try:
			with self.assertRaises(frappe.PermissionError):
				api.cuenta_gasto_proveedor(sup.name, self.emp2.name)
		finally:
			frappe.set_user("Administrator")

	def test_supplier_manual_se_empareja_al_ingerir_dte_y_rechaza_duplicado_manual(self):
		"""Mutación que detecta: no rellenar ni validar duplicados de ``kf_documento_normalizado`` en ``validar_proveedor_doc``."""
		nit = self._nit_unico(115)
		nit_con_guiones = f"{nit[:4]}-{nit[4:10]}-{nit[10:13]}-{nit[13:]}"
		sup_manual = frappe.get_doc(
			{
				"doctype": "Supplier",
				"supplier_name": f"ACME MANUAL {self.token}",
				"tax_id": nit_con_guiones,
			}
		).insert(ignore_permissions=True)
		self.assertEqual(sup_manual.kf_documento_normalizado, nit)

		res = ingesta_servicio.ingestar_dte_compra(
			self.emp1.name,
			construir_ccf(
				115,
				receptor_nit=NIT_EMP_1,
				**{"emisor.nit": nit, "emisor.nombre": sup_manual.supplier_name},
			),
		)
		self.assertEqual(
			frappe.db.get_value("KontaFlow DTE Compra", res["name"], "proveedor"),
			sup_manual.name,
		)
		self.assertEqual(frappe.db.count("Supplier", {"kf_documento_normalizado": nit}), 1)

		with self.assertRaisesRegex(frappe.ValidationError, sup_manual.name):
			frappe.get_doc(
				{
					"doctype": "Supplier",
					"supplier_name": f"ACME MANUAL DUP {self.token}",
					"tax_id": nit_con_guiones,
				}
			).insert(ignore_permissions=True)

	def test_duplicados_sin_depurar_no_crean_tercero_en_ingesta_ni_en_parche(self):
		"""Mutación que detecta: no buscar proveedores sin ``kf_documento_normalizado`` con igual ``tax_id``."""
		nit = self._nit_unico(116)
		sup_a = frappe.get_doc({"doctype": "Supplier", "supplier_name": f"SUP SINDEP A {self.token}"}).insert(
			ignore_permissions=True
		)
		sup_b = frappe.get_doc({"doctype": "Supplier", "supplier_name": f"SUP SINDEP B {self.token}"}).insert(
			ignore_permissions=True
		)
		frappe.db.set_value(
			"Supplier",
			sup_a.name,
			{"tax_id": nit, "kf_documento_normalizado": None},
			update_modified=False,
		)
		frappe.db.set_value(
			"Supplier",
			sup_b.name,
			{"tax_id": nit, "kf_documento_normalizado": None},
			update_modified=False,
		)

		res = ingesta_servicio.ingestar_dte_compra(
			self.emp1.name,
			construir_ccf(
				116,
				receptor_nit=NIT_EMP_1,
				**{"emisor.nit": nit, "emisor.nombre": f"EMISOR SINDEP {self.token}"},
			),
		)
		dte = frappe.get_doc("KontaFlow DTE Compra", res["name"])
		self.assertFalse(dte.proveedor)
		self.assertIn("sin depurar", dte.advertencias or "")
		self.assertIn(sup_a.name, dte.advertencias or "")
		self.assertIn(sup_b.name, dte.advertencias or "")
		self.assertEqual(frappe.db.count("Supplier", {"kf_documento_normalizado": nit}), 0)

		# En el parche KF-09.2 tampoco debe crear un tercero y debe registrar con log_error.
		logs_parche = []
		with (
			patch.object(parche_dte_proveedor, "instalar_campos_fiscales"),
			patch.object(parche_dte_proveedor, "instalar_campos_proveedor"),
			patch.object(frappe.db, "commit"),
			patch.object(frappe, "log_error", side_effect=lambda **kw: logs_parche.append(kw)),
		):
			parche_dte_proveedor.execute()

		self.assertFalse(frappe.db.get_value("KontaFlow DTE Compra", res["name"], "proveedor"))
		self.assertEqual(frappe.db.count("Supplier", {"kf_documento_normalizado": nit}), 0)
		self.assertTrue(
			any(
				res["name"] in str(log.get("title", "")) and nit in str(log.get("message", ""))
				for log in logs_parche
			)
		)

	def test_parche_kf09_2_aisla_fallo_de_un_dte_y_enlaza_los_demas(self):
		"""Mutación que detecta: omitir el savepoint y ``try/except`` por DTE en ``v0_kf09_2_proveedor_en_dte_compra``."""
		nit_falla = self._nit_unico(117)
		nit_ok = self._nit_unico(118)
		r_falla = ingesta_servicio.ingestar_dte_compra(
			self.emp1.name,
			construir_ccf(
				117,
				receptor_nit=NIT_EMP_1,
				**{"emisor.nit": nit_falla, "emisor.nombre": f"SUP FALLA {self.token}"},
			),
		)
		r_ok = ingesta_servicio.ingestar_dte_compra(
			self.emp1.name,
			construir_ccf(
				118,
				receptor_nit=NIT_EMP_1,
				**{"emisor.nit": nit_ok, "emisor.nombre": f"SUP OK {self.token}"},
			),
		)
		prov_ok_esperado = frappe.db.get_value("KontaFlow DTE Compra", r_ok["name"], "proveedor")
		frappe.db.set_value("KontaFlow DTE Compra", r_falla["name"], "proveedor", None, update_modified=False)
		frappe.db.set_value("KontaFlow DTE Compra", r_ok["name"], "proveedor", None, update_modified=False)

		original = parche_dte_proveedor.resolver_o_crear_proveedor_para_parche

		def resolver_con_fallo(**kw):
			if kw.get("documento_crudo") == nit_falla:
				raise RuntimeError("Fallo simulado al crear proveedor")
			return original(**kw)

		logs_registrados = []
		with (
			patch.object(parche_dte_proveedor, "instalar_campos_fiscales"),
			patch.object(parche_dte_proveedor, "instalar_campos_proveedor"),
			patch.object(parche_dte_proveedor, "TAMANO_LOTE", 1),
			patch.object(
				parche_dte_proveedor,
				"resolver_o_crear_proveedor_para_parche",
				side_effect=resolver_con_fallo,
			),
			patch.object(frappe.db, "commit"),
			patch.object(frappe, "log_error", side_effect=lambda **kw: logs_registrados.append(kw)),
		):
			parche_dte_proveedor.execute()

		self.assertFalse(frappe.db.get_value("KontaFlow DTE Compra", r_falla["name"], "proveedor"))
		self.assertEqual(
			frappe.db.get_value("KontaFlow DTE Compra", r_ok["name"], "proveedor"),
			prov_ok_esperado,
		)
		self.assertTrue(any(r_falla["name"] in str(log.get("title", "")) for log in logs_registrados))

	def test_api_cuenta_gasto_proveedor_respeta_user_permission_de_supplier(self):
		"""Mutación que detecta: omitir ``doc=proveedor`` en ``frappe.has_permission`` de ``cuenta_gasto_proveedor``."""
		sup_permitido = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": f"SUP PERM A {self.token}"}
		).insert(ignore_permissions=True)
		sup_restringido = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": f"SUP PERM B {self.token}"}
		).insert(ignore_permissions=True)

		usuario = self.fx.usuario("permsup", self.emp1.name, "Accounts User")
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": usuario,
				"allow": "Supplier",
				"for_value": sup_permitido.name,
			}
		).insert(ignore_permissions=True)

		frappe.set_user(usuario)
		try:
			res_ok = api.cuenta_gasto_proveedor(sup_permitido.name, self.emp1.name)
			self.assertIn("cuenta", res_ok)
			with self.assertRaises(frappe.PermissionError) as ctx_restringido:
				api.cuenta_gasto_proveedor(sup_restringido.name, self.emp1.name)
			with self.assertRaises(frappe.PermissionError) as ctx_inexistente:
				api.cuenta_gasto_proveedor(f"SUP NO EXISTE {self.token}", self.emp1.name)
			self.assertEqual(str(ctx_restringido.exception), "No tiene acceso al proveedor indicado.")
			self.assertEqual(str(ctx_restringido.exception), str(ctx_inexistente.exception))
		finally:
			frappe.set_user("Administrator")

	def test_proveedores_sin_normalizar_con_documento_encuentra_candidatos_con_guiones_y_espacios(self):
		"""Mutación que detecta: romper la equivalencia de ``_proveedores_sin_normalizar_con_documento`` con guiones o espacios
		(incluido el espacio duro U+00A0). Es una prueba de equivalencia: también pasa si se lee todo
		sin prefiltro; el prefiltro lo fija ``test_proveedores_sin_normalizar_filtra_por_documento_en_sql``."""
		nit = self._nit_unico(119)
		nit_otro = self._nit_unico(120)
		nit_guiones = f"{nit[:4]}-{nit[4:10]}-{nit[10:13]}-{nit[13:]}"
		nit_espacios = f" {nit[:4]} {nit[4:10]} {nit[10:13]} {nit[13:]} "

		sup_guiones = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": f"SUP PEND GUION {self.token}"}
		).insert(ignore_permissions=True)
		sup_espacios = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": f"SUP PEND ESP {self.token}"}
		).insert(ignore_permissions=True)
		sup_otro = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": f"SUP PEND OTRO {self.token}"}
		).insert(ignore_permissions=True)
		sup_letras = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": f"SUP PEND LETRAS {self.token}"}
		).insert(ignore_permissions=True)
		# Espacio duro (U+00A0), típico de copiar y pegar: Python lo trata como separador y el
		# prefiltro SQL (que quita todo lo que no es dígito) también.
		sup_nbsp = frappe.get_doc(
			{"doctype": "Supplier", "supplier_name": f"SUP PEND NBSP {self.token}"}
		).insert(ignore_permissions=True)

		frappe.db.set_value(
			"Supplier",
			sup_guiones.name,
			{"tax_id": nit_guiones, "kf_documento_normalizado": None},
			update_modified=False,
		)
		frappe.db.set_value(
			"Supplier",
			sup_espacios.name,
			{"tax_id": nit_espacios, "kf_documento_normalizado": None},
			update_modified=False,
		)
		frappe.db.set_value(
			"Supplier",
			sup_otro.name,
			{"tax_id": nit_otro, "kf_documento_normalizado": None},
			update_modified=False,
		)
		frappe.db.set_value(
			"Supplier",
			sup_letras.name,
			{"tax_id": f"NIT-{nit}", "kf_documento_normalizado": None},
			update_modified=False,
		)

		frappe.db.set_value(
			"Supplier",
			sup_nbsp.name,
			{"tax_id": f"{nit[:4]}\u00a0{nit[4:]}", "kf_documento_normalizado": None},
			update_modified=False,
		)

		encontrados = proveedores_servicio._proveedores_sin_normalizar_con_documento(nit)
		self.assertEqual(encontrados, sorted([sup_guiones.name, sup_espacios.name, sup_nbsp.name]))

	def test_editar_supplier_existente_cuyo_documento_choca_con_otro_se_rechaza(self):
		"""Mutación que detecta: no validar duplicados de documento al editar un ``Supplier`` existente."""
		nit = self._nit_unico(121)
		nit_guiones = f"{nit[:4]}-{nit[4:10]}-{nit[10:13]}-{nit[13:]}"
		sup_1 = frappe.get_doc(
			{
				"doctype": "Supplier",
				"supplier_name": f"SUP EXISTENTE 1 {self.token}",
				"tax_id": nit,
			}
		).insert(ignore_permissions=True)
		sup_2 = frappe.get_doc(
			{
				"doctype": "Supplier",
				"supplier_name": f"SUP EXISTENTE 2 {self.token}",
			}
		).insert(ignore_permissions=True)

		sup_2.tax_id = nit_guiones
		with self.assertRaises(frappe.ValidationError) as ctx:
			sup_2.save(ignore_permissions=True)
		self.assertIn(
			f"Ya existe el proveedor «{sup_1.name}» con el documento {nit}; use ese registro. "
			"Corrija el NIT o el documento del proveedor duplicado, o deshabilite uno de los dos, "
			"y vuelva a intentarlo.",
			str(ctx.exception),
		)

	def test_editar_supplier_sin_cambiar_su_documento_no_choca_consigo_mismo(self):
		"""Mutación que detecta: omitir la exclusión ``name != doc.name`` o fallar al re-guardar un ``Supplier`` existente."""
		nit = self._nit_unico(122)
		sup = frappe.get_doc(
			{
				"doctype": "Supplier",
				"supplier_name": f"SUP PROPIO {self.token}",
				"tax_id": nit,
			}
		).insert(ignore_permissions=True)
		self.assertEqual(sup.kf_documento_normalizado, nit)

		# Caso 1: editar otro campo con kf_documento_normalizado ya poblado
		sup.kf_nrc = "1234567"
		sup.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Supplier", sup.name, "kf_documento_normalizado"), nit)

		# Caso 2: registro sin normalizar cuyo tax_id coincide consigo mismo al guardar
		frappe.db.set_value("Supplier", sup.name, "kf_documento_normalizado", None, update_modified=False)
		sup.reload()
		sup.kf_nrc = "7654321"
		sup.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("Supplier", sup.name, "kf_documento_normalizado"), nit)
