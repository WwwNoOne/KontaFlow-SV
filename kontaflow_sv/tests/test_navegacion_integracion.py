"""Pruebas de integración de la capa de navegación KontaFlow SV (KF-23)."""

from __future__ import annotations

import uuid

import frappe
from frappe.apps import get_apps, get_route
from frappe.tests import IntegrationTestCase

from kontaflow_sv.api import tiene_acceso_app


class TestNavegacionIntegracion(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		self.usuarios_creados: list[str] = []
		frappe.set_user("Administrator")
		self.addCleanup(self._limpiar_usuarios)

	def _limpiar_usuarios(self):
		frappe.set_user("Administrator")
		for correo in reversed(self.usuarios_creados):
			if frappe.db.exists("User", correo):
				frappe.delete_doc("User", correo, force=True, ignore_permissions=True)

	def _crear_usuario_con_roles(self, roles: list[str]) -> str:
		correo = f"kf_nav_{uuid.uuid4().hex[:8]}@ejemplo.sv"
		doc = frappe.get_doc(
			{
				"doctype": "User",
				"email": correo,
				"first_name": "Prueba",
				"last_name": "Navegación",
				"enabled": 1,
				"send_welcome_email": 0,
				"roles": [{"role": rol} for rol in roles],
			}
		)
		doc.insert(ignore_permissions=True)
		self.usuarios_creados.append(correo)
		return correo

	def test_workspace_sidebar_y_dock_existen_con_destinos_validos(self):
		self.assertTrue(frappe.db.exists("Workspace", "KontaFlow SV"))
		workspace = frappe.get_doc("Workspace", "KontaFlow SV")
		self.assertEqual(workspace.standard, 1)

		for fila in workspace.links:
			if fila.type != "Link":
				continue
			self.assertTrue(
				frappe.db.exists(fila.link_type, fila.link_to),
				f"Enlace roto en Workspace: {fila.link_type} -> {fila.link_to}",
			)

		for atajo in workspace.shortcuts:
			self.assertTrue(
				frappe.db.exists(atajo.type, atajo.link_to),
				f"Atajo roto en Workspace: {atajo.type} -> {atajo.link_to}",
			)

		self.assertTrue(frappe.db.exists("Sidebar", "KontaFlow SV"))
		sidebar = frappe.get_doc("Sidebar", "KontaFlow SV")
		self.assertEqual(sidebar.standard, 1)
		self.assertEqual(sidebar.items[0].label, "Inicio")

		for item in sidebar.items:
			if item.type != "Link" or item.link_type == "URL":
				continue
			self.assertTrue(
				frappe.db.exists(item.link_type, item.link_to),
				f"Enlace roto en Sidebar: {item.link_type} -> {item.link_to}",
			)

		dock_name = frappe.db.get_value("Dock", {"app": "kontaflow_sv", "standard": 1}, "name")
		self.assertTrue(dock_name, "No existe Dock estándar para kontaflow_sv")
		dock = frappe.get_doc("Dock", dock_name)
		self.assertEqual(dock.items[0].title, "Inicio")

		for item in dock.items:
			if item.link_type == "URL":
				self.assertTrue(item.url)
				continue
			self.assertTrue(
				frappe.db.exists(item.link_type, item.link_to),
				f"Enlace roto en Dock: {item.link_type} -> {item.link_to}",
			)

	def test_destinos_de_ventas_existen_en_sitio(self):
		"""Mutación: quitar la página ``subir-dte-venta`` o el DocType ``KontaFlow DTE Venta`` hace fallar esta prueba."""
		self.assertTrue(frappe.db.exists("DocType", "KontaFlow DTE Venta"))
		self.assertTrue(frappe.db.exists("Page", "subir-dte-venta"))

	def test_get_route_kontaflow_devuelve_ruta_esperada(self):
		self.assertEqual(get_route("kontaflow_sv"), "/desk/panel-despacho")

	def test_tiene_acceso_app_segun_rol(self):
		self.assertTrue(tiene_acceso_app())

		for rol in ("System Manager", "Accounts Manager", "Accounts User"):
			correo = self._crear_usuario_con_roles([rol])
			frappe.set_user(correo)
			if hasattr(frappe.local, "request_cache"):
				frappe.local.request_cache.clear()
			self.assertTrue(tiene_acceso_app(), f"Debería dar acceso al rol {rol!r}")
			nombres_apps = {app["name"] for app in get_apps()}
			self.assertIn("kontaflow_sv", nombres_apps, f"get_apps() debe incluir kontaflow_sv para {rol!r}")

		correo_sin_acceso = self._crear_usuario_con_roles(["Desk User"])
		frappe.set_user(correo_sin_acceso)
		if hasattr(frappe.local, "request_cache"):
			frappe.local.request_cache.clear()
		self.assertFalse(tiene_acceso_app())
		nombres_apps = {app["name"] for app in get_apps()}
		self.assertNotIn("kontaflow_sv", nombres_apps)
