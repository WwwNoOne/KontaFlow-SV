"""Pruebas de integración para crear la cuenta «IVA crédito fiscal» sobre ``kf.localhost``."""

from __future__ import annotations

import uuid
from io import BytesIO
from unittest.mock import patch

import frappe
import openpyxl
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.api import crear_cuenta_iva_credito, importar_catalogo_cuentas
from kontaflow_sv.configuracion.campos_fiscales import instalar_campos_fiscales
from kontaflow_sv.configuracion.cuentas_enlace import instalar_cuentas_enlace_campos
from kontaflow_sv.tests.fixtures import FixturesDePrueba
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A


def _xlsx_bytes(filas: list[list[object]]) -> bytes:
	libro = openpyxl.Workbook()
	hoja = libro.active
	for fila in filas:
		hoja.append(fila)
	salida = BytesIO()
	libro.save(salida)
	libro.close()
	return salida.getvalue()


def _catalogo_ficticio_sin_iva_credito() -> list[list[object]]:
	"""Catálogo ficticio sin «IVA crédito fiscal», con 1106 libre y grupo Pagos anticipados."""
	return [
		["id_cuenta", "nombre_cuenta"],
		[1, "ACTIVO"],
		[11, "ACTIVO CORRIENTE"],
		[1101, "EFECTIVO Y EQUIVALENTES"],
		[110101, "CAJA CHICA"],
		[1102, "CUENTAS POR COBRAR"],
		[110201, "CLIENTES LOCALES"],
		[1107, "IMPUESTOS POR RECUPERAR"],
		[1108, "PAGOS ANTICIPADOS"],
		[110801, "SEGUROS PAGADOS POR ANTICIPADO"],
		[2, "PASIVO"],
		[21, "PASIVO CORRIENTE"],
		[2101, "PROVEEDORES LOCALES"],
		[3, "PATRIMONIO"],
		[31, "CAPITAL SOCIAL"],
		[4, "GASTOS"],
		[41, "GASTOS OPERATIVOS"],
		[5, "INGRESOS"],
		[51, "VENTAS GRAVADAS"],
	]


class TestCrearCuentaIvaIntegracion(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		instalar_campos_fiscales()
		instalar_cuentas_enlace_campos()
		self.token = uuid.uuid4().hex[:6].upper()
		self.fx = FixturesDePrueba(token=self.token)
		self.fx.preparar()
		self.archivos_creados: list[str] = []

	def tearDown(self):
		frappe.set_user("Administrator")
		for file_name in reversed(self.archivos_creados):
			if frappe.db.exists("File", file_name):
				frappe.delete_doc("File", file_name, force=True, ignore_permissions=True)
		self.fx.limpiar()
		super().tearDown()

	def _importar_catalogo(self, company: str, etiqueta: str) -> dict[str, str]:
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"kf_iva_{etiqueta}_{self.token}.xlsx",
				"content": _xlsx_bytes(_catalogo_ficticio_sin_iva_credito()),
				"is_private": 0,
			}
		).insert(ignore_permissions=True)
		self.archivos_creados.append(file_doc.name)
		res = importar_catalogo_cuentas(company=company, file_url=file_doc.file_url, confirmar=1)
		self.assertTrue(res["importado"])
		cuentas = frappe.get_all(
			"Account",
			filters={"company": company},
			fields=["name", "account_number"],
			limit_page_length=0,
		)
		return {c["account_number"]: c["name"] for c in cuentas}

	def test_api_whitelisted_solo_post(self):
		self.assertIn(api.crear_cuenta_iva_credito, frappe.whitelisted)
		self.assertEqual(
			frappe.allowed_http_methods_for_whitelisted_func[api.crear_cuenta_iva_credito],
			("POST",),
		)

	def test_confirmar_cero_no_escribe(self):
		empresa = self.fx.empresa("IVP", NIT_EMPRESA_A)
		por_num = self._importar_catalogo(empresa.name, "previa")

		previa = crear_cuenta_iva_credito(company=empresa.name, forma="mayor", confirmar=0, asignar=1)
		self.assertFalse(previa["creada"])
		self.assertFalse(previa["ya_existe"])
		self.assertFalse(previa["asignada"])
		self.assertEqual(previa["opcion"]["forma"], "mayor")
		self.assertEqual(previa["opcion"]["madre"], por_num["11"])
		self.assertEqual(previa["opcion"]["codigo"], "1106")
		self.assertGreaterEqual(len(previa["opciones"]), 2)
		self.assertFalse(frappe.db.exists("Account", previa["cuenta"]))
		self.assertFalse(frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_credito"))

	def test_confirmar_uno_forma_mayor_crea_asigna_y_no_duplica(self):
		empresa = self.fx.empresa("IVM", NIT_EMPRESA_A)
		por_num = self._importar_catalogo(empresa.name, "mayor")

		creada = crear_cuenta_iva_credito(company=empresa.name, forma="mayor", confirmar=1, asignar=1)
		self.assertTrue(creada["creada"])
		self.assertFalse(creada["ya_existe"])
		self.assertTrue(creada["asignada"])

		cuenta_name = creada["cuenta"]
		self.assertTrue(frappe.db.exists("Account", cuenta_name))
		datos = frappe.db.get_value(
			"Account",
			cuenta_name,
			["parent_account", "account_number", "is_group", "root_type", "account_type", "account_currency"],
			as_dict=True,
		)
		self.assertEqual(datos["parent_account"], por_num["11"])
		self.assertEqual(datos["account_number"], "1106")
		self.assertEqual(datos["is_group"], 0)
		self.assertEqual(datos["root_type"], "Asset")
		self.assertEqual(datos["account_type"], "Tax")
		self.assertEqual(datos["account_currency"], "USD")
		self.assertEqual(
			frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_credito"),
			cuenta_name,
		)

		# Segunda llamada detecta la cuenta existente, informa kf_cuenta_iva_credito y no crea otra.
		repetida = crear_cuenta_iva_credito(company=empresa.name, forma="mayor", confirmar=1, asignar=1)
		self.assertFalse(repetida["creada"])
		self.assertTrue(repetida["ya_existe"])
		self.assertFalse(repetida["asignada"])
		self.assertEqual(repetida["cuenta"], cuenta_name)
		self.assertEqual(repetida["kf_cuenta_iva_credito"], cuenta_name)

	def test_confirmar_uno_asignar_cero_crea_y_no_toca_kf_cuenta_iva_credito(self):
		empresa = self.fx.empresa("IVN", NIT_EMPRESA_A)
		por_num = self._importar_catalogo(empresa.name, "no_asignar")

		creada = crear_cuenta_iva_credito(company=empresa.name, forma="mayor", confirmar=1, asignar=0)
		self.assertTrue(creada["creada"])
		self.assertFalse(creada["ya_existe"])
		self.assertFalse(creada["asignada"])

		cuenta_name = creada["cuenta"]
		self.assertTrue(frappe.db.exists("Account", cuenta_name))
		self.assertEqual(frappe.db.get_value("Account", cuenta_name, "parent_account"), por_num["11"])
		self.assertFalse(frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_credito"))

		# Si ya existe pero no está asignada, devuelve kf_cuenta_iva_credito=None y no asigna nada.
		repetida = crear_cuenta_iva_credito(company=empresa.name, forma="mayor", confirmar=1, asignar=1)
		self.assertFalse(repetida["creada"])
		self.assertTrue(repetida["ya_existe"])
		self.assertFalse(repetida["asignada"])
		self.assertIsNone(repetida["kf_cuenta_iva_credito"])
		self.assertFalse(frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_credito"))

	def test_confirmar_uno_forma_subcuenta_crea_y_asigna(self):
		empresa = self.fx.empresa("IVS", NIT_EMPRESA_A)
		por_num = self._importar_catalogo(empresa.name, "sub")
		madre_pagos = por_num["1108"]

		creada = crear_cuenta_iva_credito(
			company=empresa.name,
			forma="subcuenta",
			madre=madre_pagos,
			confirmar=1,
			asignar=1,
		)
		self.assertTrue(creada["creada"])
		self.assertTrue(creada["asignada"])

		cuenta_name = creada["cuenta"]
		datos = frappe.db.get_value(
			"Account",
			cuenta_name,
			["parent_account", "account_number", "is_group", "root_type", "account_type", "account_currency"],
			as_dict=True,
		)
		self.assertEqual(datos["parent_account"], madre_pagos)
		self.assertEqual(datos["account_number"], "110802")
		self.assertEqual(datos["is_group"], 0)
		self.assertEqual(datos["root_type"], "Asset")
		self.assertEqual(datos["account_type"], "Tax")
		self.assertEqual(datos["account_currency"], "USD")
		self.assertEqual(
			frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_credito"),
			cuenta_name,
		)

	def test_rechaza_madre_fuera_de_opciones(self):
		empresa = self.fx.empresa("IVR", NIT_EMPRESA_A)
		por_num = self._importar_catalogo(empresa.name, "rechazo")

		with self.assertRaises(frappe.ValidationError):
			crear_cuenta_iva_credito(
				company=empresa.name,
				forma="subcuenta",
				madre=por_num["1101"],
				confirmar=1,
				asignar=1,
			)

		with self.assertRaises(frappe.ValidationError):
			crear_cuenta_iva_credito(
				company=empresa.name,
				forma="subcuenta",
				madre=por_num["1107"],
				confirmar=1,
				asignar=1,
			)

	def test_rechaza_usuario_con_solo_accounts_user(self):
		empresa = self.fx.empresa("IVU", None)
		self._importar_catalogo(empresa.name, "user")
		usuario = self.fx.usuario("solo_user_iva", empresa.name, "Accounts User")
		frappe.set_user(usuario)

		with self.assertRaises(frappe.PermissionError):
			crear_cuenta_iva_credito(company=empresa.name, forma="mayor", confirmar=0)

		with self.assertRaises(frappe.PermissionError):
			crear_cuenta_iva_credito(company=empresa.name, forma="mayor", confirmar=1)

	def test_atomicidad_si_falla_asignacion_no_queda_cuenta_creada(self):
		empresa = self.fx.empresa("IVA", NIT_EMPRESA_A)
		self._importar_catalogo(empresa.name, "atom")

		previa = crear_cuenta_iva_credito(company=empresa.name, forma="mayor", confirmar=0, asignar=1)
		cuenta_esperada = previa["cuenta"]

		with (
			patch(
				"kontaflow_sv.configuracion.crear_cuenta_iva.aplicar_cuentas_enlace_empresa",
				side_effect=frappe.ValidationError("Fallo simulado al asignar"),
			),
			self.assertRaises(frappe.ValidationError),
		):
			crear_cuenta_iva_credito(company=empresa.name, forma="mayor", confirmar=1, asignar=1)

		self.assertFalse(frappe.db.exists("Account", cuenta_esperada))
		self.assertFalse(frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_credito"))

	def test_atomicidad_rechazo_real_kf_08_6_sin_patch_no_deja_cuenta_creada(self):
		empresa = self.fx.empresa("IVK", NIT_EMPRESA_A)
		self._importar_catalogo(empresa.name, "atom_real")

		previa = crear_cuenta_iva_credito(company=empresa.name, forma="mayor", confirmar=0, asignar=1)
		cuenta_esperada = previa["cuenta"]

		# Ocupa otro papel con el mismo nombre de cuenta para provocar un rechazo real de KF-08.6
		# (una misma cuenta no puede asignarse a «IVA crédito fiscal» y «Remanente de IVA»).
		frappe.db.set_value("Company", empresa.name, "kf_cuenta_remanente_iva", cuenta_esperada)

		with self.assertRaises(frappe.ValidationError):
			crear_cuenta_iva_credito(company=empresa.name, forma="mayor", confirmar=1, asignar=1)

		self.assertFalse(frappe.db.exists("Account", cuenta_esperada))
		self.assertFalse(frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_credito"))
