"""Pruebas de integración del importador de catálogo de cuentas sobre ``kf.localhost``."""

from __future__ import annotations

import uuid
from io import BytesIO
from unittest import mock

import frappe
import openpyxl
from frappe.tests import IntegrationTestCase

from kontaflow_sv.api import importar_catalogo_cuentas
from kontaflow_sv.catalogo_cuentas.nucleo import MENSAJE_ARCHIVO_ILEGIBLE
from kontaflow_sv.configuracion.alta_empresa import CAMPO_MARCA_CATALOGO
from kontaflow_sv.tests.fixtures import FixturesDePrueba


def _xlsx_bytes(filas: list[list[object]]) -> bytes:
	libro = openpyxl.Workbook()
	hoja = libro.active
	for fila in filas:
		hoja.append(fila)
	salida = BytesIO()
	libro.save(salida)
	libro.close()
	return salida.getvalue()


def _catalogo_ficticio() -> list[list[object]]:
	return [
		["id_cuenta", "nombre_cuenta"],
		[1, "ACTIVO"],
		[11, "CORRIENTE"],
		[1101, "EFECTIVO Y EQUIVALENTES"],
		[110101, "CAJA GENERAL"],
		[110103, "EFECTIVO EN BANCOS"],
		[11010301, "CUENTA CORRIENTE"],
		[2, "PASIVO"],
		[21, "PASIVO CORRIENTE"],
		[2101, "PROVEED0RES LOCALES"],
		[3, "PATRIMONIO"],
		[31, "CAPITAL SOCIAL"],
		[4, "EGRESOS"],
		[41, "GASTOS OPERATIVOS"],
		[5, "INGRESOS"],
		[51, "VENTAS"],
		[6, "LIQUIDADORA DE RESULTADOS"],
		[61, "CUENTA DE CIERRE"],
		[6101, "PERDIDAS O GANANCIAS"],
	]


class TestCatalogoCuentasIntegracion(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.token = uuid.uuid4().hex[:6].upper()
		self.fx = FixturesDePrueba(token=self.token)
		self.fx.preparar()
		self.archivos_creados: list[str] = []
		self.gl_entries_creados: list[str] = []
		self.items_creados: list[str] = []
		self.uoms_creadas: list[str] = []
		self.grupos_creados: list[str] = []

	def tearDown(self):
		frappe.set_user("Administrator")
		for item_name in reversed(self.items_creados):
			if frappe.db.exists("Item", item_name):
				frappe.delete_doc("Item", item_name, force=True, ignore_permissions=True)
		for grupo in reversed(self.grupos_creados):
			if frappe.db.exists("Item Group", grupo):
				frappe.delete_doc("Item Group", grupo, force=True, ignore_permissions=True)
		for uom_name in reversed(self.uoms_creadas):
			if frappe.db.exists("UOM", uom_name):
				frappe.delete_doc("UOM", uom_name, force=True, ignore_permissions=True)
		for gl_name in reversed(self.gl_entries_creados):
			frappe.db.delete("GL Entry", {"name": gl_name})
		for file_name in reversed(self.archivos_creados):
			if frappe.db.exists("File", file_name):
				frappe.delete_doc("File", file_name, force=True, ignore_permissions=True)
		self.fx.limpiar()
		super().tearDown()

	def _subir_xlsx(self, etiqueta: str, filas: list[list[object]]) -> str:
		doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"kf_coa_{etiqueta}_{self.token}.xlsx",
				"content": _xlsx_bytes(filas),
				"is_private": 0,
			}
		).insert(ignore_permissions=True)
		self.archivos_creados.append(doc.name)
		return doc.file_url

	def test_vista_previa_no_escribe_y_confirmar_reemplaza_catalogo(self):
		empresa = self.fx.empresa("COA", None)
		file_url = self._subir_xlsx("formato_a", _catalogo_ficticio())

		cuentas_antes = set(frappe.get_all("Account", filters={"company": empresa.name}, pluck="name"))
		self.assertGreater(len(cuentas_antes), 0)
		plantillas_antes = frappe.get_all(
			"Item Tax Template", filters={"company": empresa.name}, pluck="name"
		)
		self.assertGreater(len(plantillas_antes), 0)

		# confirmar=0: devuelve vista previa sin escribir nada
		previa = importar_catalogo_cuentas(
			company=empresa.name,
			file_url=file_url,
			mapa_clases={"6": "Equity"},
			confirmar=0,
		)
		self.assertFalse(previa["importado"])
		self.assertTrue(previa["valido"])
		self.assertEqual(previa["errores"], [])
		self.assertEqual(previa["resumen"]["total_cuentas"], 18)
		self.assertEqual(len(previa["muestra"]), 18)
		self.assertEqual(
			set(frappe.get_all("Account", filters={"company": empresa.name}, pluck="name")),
			cuentas_antes,
		)

		# confirmar=1: reemplaza el catálogo anterior con el árbol importado
		resultado = importar_catalogo_cuentas(
			company=empresa.name,
			file_url=file_url,
			mapa_clases={"6": "Equity"},
			confirmar=1,
		)
		self.assertTrue(resultado["importado"])
		self.assertTrue(resultado["valido"])

		cuentas_despues = frappe.get_all(
			"Account",
			filters={"company": empresa.name},
			fields=[
				"name",
				"account_number",
				"account_name",
				"parent_account",
				"is_group",
				"root_type",
				"account_currency",
			],
			limit_page_length=0,
		)
		self.assertEqual(len(cuentas_despues), 18)

		nombres_despues = {c["name"] for c in cuentas_despues}
		self.assertTrue(cuentas_antes.isdisjoint(nombres_despues))

		por_numero = {c["account_number"]: c for c in cuentas_despues}
		self.assertEqual(por_numero["1"]["root_type"], "Asset")
		self.assertEqual(por_numero["1"]["is_group"], 1)
		self.assertFalse(por_numero["1"]["parent_account"])
		self.assertEqual(por_numero["6"]["root_type"], "Equity")
		self.assertEqual(por_numero["1101"]["parent_account"], por_numero["11"]["name"])
		self.assertEqual(por_numero["1101"]["is_group"], 1)
		self.assertEqual(por_numero["110101"]["parent_account"], por_numero["1101"]["name"])
		self.assertEqual(por_numero["110101"]["is_group"], 0)
		self.assertEqual(por_numero["11010301"]["parent_account"], por_numero["110103"]["name"])
		self.assertEqual(por_numero["2101"]["account_name"], "PROVEED0RES LOCALES")
		for cuenta in cuentas_despues:
			self.assertEqual(cuenta["account_currency"], "USD")
		self.assertEqual(
			frappe.get_all("Item Tax Template", filters={"company": empresa.name}, pluck="name"),
			[],
		)

	def test_rechaza_empresa_con_partida_en_el_mayor(self):
		empresa = self.fx.empresa("GL", None)
		file_url = self._subir_xlsx("gl", _catalogo_ficticio())
		cuenta_detalle = frappe.db.get_value("Account", {"company": empresa.name, "is_group": 0}, "name")
		self.assertTrue(cuenta_detalle)

		gl = frappe.get_doc(
			{
				"doctype": "GL Entry",
				"name": f"KF-GL-{self.token}",
				"company": empresa.name,
				"account": cuenta_detalle,
				"posting_date": frappe.utils.today(),
				"debit": 10,
				"credit": 0,
			}
		)
		gl.db_insert()
		self.gl_entries_creados.append(gl.name)

		with self.assertRaises(frappe.ValidationError):
			importar_catalogo_cuentas(
				company=empresa.name,
				file_url=file_url,
				mapa_clases={"6": "Equity"},
				confirmar=1,
			)

	def test_rechaza_usuario_con_solo_accounts_user(self):
		empresa = self.fx.empresa("USR", None)
		usuario = self.fx.usuario("solo_user", empresa.name, "Accounts User")
		file_url = self._subir_xlsx("usr", _catalogo_ficticio())

		frappe.set_user(usuario)
		with self.assertRaises(frappe.PermissionError):
			importar_catalogo_cuentas(
				company=empresa.name,
				file_url=file_url,
				mapa_clases={"6": "Equity"},
				confirmar=0,
			)

	def test_rechaza_si_item_usa_item_tax_template_y_mantiene_catalogo(self):
		empresa = self.fx.empresa("ITT", None)
		file_url = self._subir_xlsx("itt", _catalogo_ficticio())

		plantillas_antes = set(
			frappe.get_all("Item Tax Template", filters={"company": empresa.name}, pluck="name")
		)
		self.assertGreater(len(plantillas_antes), 0)
		plantilla = sorted(plantillas_antes)[0]

		item_group = frappe.db.get_value("Item Group", {"is_group": 0}, "name") or frappe.db.get_value(
			"Item Group", {}, "name"
		)
		if not item_group:
			# Sin asistente tampoco hay grupos de artículos: se crea uno propio y se borra al final.
			item_group = (
				frappe.get_doc(
					{"doctype": "Item Group", "item_group_name": f"KF Grupo {self.token}", "is_group": 0}
				)
				.insert(ignore_permissions=True)
				.name
			)
			self.grupos_creados.append(item_group)
		uom = frappe.db.get_value("UOM", {}, "name")
		if not uom:
			# El sitio de desarrollo no pasó por el asistente y puede no tener UOM.
			uom = (
				frappe.get_doc({"doctype": "UOM", "uom_name": f"KF UOM {self.token}"})
				.insert(ignore_permissions=True)
				.name
			)
			self.uoms_creadas.append(uom)
		self.assertTrue(item_group)
		self.assertTrue(uom)

		item = frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": f"KF-ITEM-{self.token}",
				"item_name": f"Artículo prueba {self.token}",
				"item_group": item_group,
				"stock_uom": uom,
				"is_stock_item": 0,
				"taxes": [{"item_tax_template": plantilla}],
			}
		).insert(ignore_permissions=True)
		self.items_creados.append(item.name)

		cuentas_antes = set(frappe.get_all("Account", filters={"company": empresa.name}, pluck="name"))
		self.assertGreater(len(cuentas_antes), 0)

		with self.assertRaises(frappe.ValidationError) as ctx:
			importar_catalogo_cuentas(
				company=empresa.name,
				file_url=file_url,
				mapa_clases={"6": "Equity"},
				confirmar=1,
			)

		mensaje = str(ctx.exception)
		self.assertIn("No se puede reemplazar el catálogo de cuentas", mensaje)
		self.assertIn("empresas nuevas", mensaje)
		self.assertIn(plantilla, mensaje)

		cuentas_despues = set(frappe.get_all("Account", filters={"company": empresa.name}, pluck="name"))
		self.assertEqual(len(cuentas_despues), len(cuentas_antes))
		self.assertEqual(cuentas_despues, cuentas_antes)
		self.assertEqual(
			set(frappe.get_all("Item Tax Template", filters={"company": empresa.name}, pluck="name")),
			plantillas_antes,
		)

	def test_rechaza_system_manager_sin_accounts_manager(self):
		# Igual que el importador de ERPNext: solo Accounts Manager (decisión del orquestador,
		# iteración 2). No se suplanta a Administrator para dar acceso a System Manager.
		empresa = self.fx.empresa("SM", None)
		usuario = self.fx.usuario("sysmgr", empresa.name, "System Manager")
		file_url = self._subir_xlsx("sm", _catalogo_ficticio())
		cuentas_antes = set(frappe.get_all("Account", filters={"company": empresa.name}, pluck="name"))

		frappe.set_user(usuario)
		try:
			with self.assertRaises(frappe.PermissionError):
				importar_catalogo_cuentas(
					company=empresa.name,
					file_url=file_url,
					mapa_clases={"6": "Equity"},
					confirmar=1,
				)
			self.assertEqual(frappe.session.user, usuario)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(
			set(frappe.get_all("Account", filters={"company": empresa.name}, pluck="name")),
			cuentas_antes,
		)

	def test_accounts_manager_real_importa_de_punta_a_punta(self):
		# Camino feliz con un usuario Accounts Manager (no Administrator): only_for,
		# validate_user_perms y el borrado de Account con sus permisos reales.
		empresa = self.fx.empresa("AM", None)
		usuario = self.fx.usuario("acctmgr", empresa.name, "Accounts Manager")
		file_url = self._subir_xlsx("am", _catalogo_ficticio())

		frappe.set_user(usuario)
		try:
			resultado = importar_catalogo_cuentas(
				company=empresa.name,
				file_url=file_url,
				mapa_clases={"6": "Equity"},
				confirmar=1,
			)
		finally:
			frappe.set_user("Administrator")

		self.assertTrue(resultado["importado"])
		numeros = set(frappe.get_all("Account", filters={"company": empresa.name}, pluck="account_number"))
		self.assertEqual(len(numeros), resultado["resumen"]["total_cuentas"])
		self.assertFalse(frappe.local.flags.get("ignore_update_nsm"))

	def test_fallo_a_mitad_de_create_charts_mantiene_catalogo_y_no_fija_marca(self):
		empresa = self.fx.empresa("ERR", None)
		file_url = self._subir_xlsx("err_charts", _catalogo_ficticio())

		cuentas_antes = set(frappe.get_all("Account", filters={"company": empresa.name}, pluck="name"))
		self.assertGreater(len(cuentas_antes), 0)
		self.assertFalse(frappe.db.get_value("Company", empresa.name, CAMPO_MARCA_CATALOGO))

		previo_root = frappe.local.flags.get("ignore_root_company_validation")
		previo_nsm = frappe.local.flags.get("ignore_update_nsm")

		def _fallar_a_mitad(*_args, **_kwargs):
			frappe.local.flags.ignore_update_nsm = "activada-por-create_charts"
			frappe.local.flags.ignore_root_company_validation = "activada-por-create_charts"
			raise RuntimeError("Fallo simulado a mitad de create_charts")

		try:
			with mock.patch(
				"kontaflow_sv.catalogo_cuentas.servicio.create_charts",
				side_effect=_fallar_a_mitad,
			):
				with self.assertRaisesRegex(RuntimeError, "Fallo simulado"):
					importar_catalogo_cuentas(
						company=empresa.name,
						file_url=file_url,
						mapa_clases={"6": "Equity"},
						confirmar=1,
					)

			cuentas_despues = set(frappe.get_all("Account", filters={"company": empresa.name}, pluck="name"))
			self.assertEqual(cuentas_despues, cuentas_antes)
			self.assertFalse(frappe.db.get_value("Company", empresa.name, CAMPO_MARCA_CATALOGO))
			self.assertEqual(frappe.local.flags.get("ignore_update_nsm"), previo_nsm)
			self.assertEqual(frappe.local.flags.get("ignore_root_company_validation"), previo_root)
		finally:
			frappe.local.flags.ignore_root_company_validation = previo_root
			frappe.local.flags.ignore_update_nsm = previo_nsm

	def test_json_invalido_en_mapa_clases_y_excluir_clases_por_api(self):
		empresa = self.fx.empresa("JSN", None)
		file_url = self._subir_xlsx("json_bad", _catalogo_ficticio())

		with self.assertRaisesRegex(frappe.ValidationError, "mapa de clases no es un JSON válido"):
			importar_catalogo_cuentas(
				company=empresa.name,
				file_url=file_url,
				mapa_clases="{json invalido",
				confirmar=0,
			)

		with self.assertRaisesRegex(frappe.ValidationError, "clases excluidas no es un JSON válido"):
			importar_catalogo_cuentas(
				company=empresa.name,
				file_url=file_url,
				excluir_clases="[6, invalido",
				confirmar=0,
			)

	def test_archivo_ilegible_muestra_mensaje_en_usted_y_registra_detalle_tecnico(self):
		empresa = self.fx.empresa("ILG", None)
		doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"kf_coa_ilegible_{self.token}.xls",
				"content": b"contenido que no es un libro excel",
				"is_private": 0,
			}
		).insert(ignore_permissions=True)
		self.archivos_creados.append(doc.name)

		with mock.patch("kontaflow_sv.catalogo_cuentas.servicio.frappe.log_error") as mock_log:
			previa = importar_catalogo_cuentas(
				company=empresa.name,
				file_url=doc.file_url,
				confirmar=0,
			)

		self.assertFalse(previa["valido"])
		self.assertEqual(previa["errores"], [MENSAJE_ARCHIVO_ILEGIBLE])
		mock_log.assert_called_once()
		kwargs = mock_log.call_args.kwargs
		self.assertIn(".xls", kwargs.get("message", ""))
