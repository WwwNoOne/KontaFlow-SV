"""Pruebas de integración de la página Desk «Alta de empresa SV» y el hook de Company (KF-08.5c)."""

from __future__ import annotations

from pathlib import Path

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv import hooks
from kontaflow_sv.api import definicion_campos_fiscales, papeles_cuentas_enlace
from kontaflow_sv.configuracion.campos_fiscales import listar_definicion_campos_fiscales
from kontaflow_sv.configuracion.cuentas_enlace import PAPELES_CUENTA


class TestPaginaAltaEmpresaSV(IntegrationTestCase):
	"""Comprueba la instalación de la Page alta-empresa-sv y el registro doctype_js de Company."""

	def test_pagina_alta_empresa_sv_existe_con_roles(self):
		self.assertTrue(frappe.db.exists("Page", "alta-empresa-sv"))
		pagina = frappe.get_doc("Page", "alta-empresa-sv")
		self.assertEqual(pagina.title, "Alta de empresa SV")
		self.assertEqual(pagina.module, "KontaFlow SV")
		roles = {fila.role for fila in pagina.roles}
		self.assertEqual(roles, {"System Manager", "Accounts Manager"})

	def test_hooks_registra_doctype_js_de_company(self):
		self.assertIsInstance(hooks.doctype_js, dict)
		self.assertEqual(hooks.doctype_js.get("Company"), "public/js/company.js")
		ruta_js = Path(frappe.get_app_path("kontaflow_sv")) / hooks.doctype_js["Company"]
		self.assertTrue(ruta_js.is_file(), f"No existe el archivo {ruta_js}")

	def test_api_papeles_cuentas_enlace_devuelve_todos_los_papeles(self):
		listado = papeles_cuentas_enlace()
		self.assertEqual([p["clave"] for p in listado], [p.clave for p in PAPELES_CUENTA])

	def test_api_definicion_campos_fiscales_devuelve_definicion_en_solo_lectura(self):
		listado = definicion_campos_fiscales()
		self.assertEqual(listado, listar_definicion_campos_fiscales())
		self.assertIn("GET", frappe.allowed_http_methods_for_whitelisted_func[definicion_campos_fiscales])
