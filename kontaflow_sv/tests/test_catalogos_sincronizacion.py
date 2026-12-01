"""Pruebas de integración de ``sincronizar_catalogos`` y permisos sobre ``kf.localhost``."""

from __future__ import annotations

import uuid

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv.catalogos.sincronizar import DOCTYPE_CATALOGO, sincronizar_catalogos


class TestSincronizacionCatalogosHacienda(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		sincronizar_catalogos()

	def tearDown(self):
		frappe.set_user("Administrator")
		sincronizar_catalogos()
		super().tearDown()

	def test_primera_ejecucion_crea_y_segunda_es_idempotente(self):
		# Quita un solo registro conocido para comprobar la creación sin borrar el catálogo real.
		frappe.delete_doc(DOCTYPE_CATALOGO, "CAT-022-37", force=True, ignore_permissions=True)
		primera = sincronizar_catalogos()
		self.assertEqual(primera, {"creados": 1, "actualizados": 0, "desactivados": 0})
		self.assertTrue(frappe.db.exists(DOCTYPE_CATALOGO, "CAT-022-37"))

		segunda = sincronizar_catalogos()
		self.assertEqual(segunda, {"creados": 0, "actualizados": 0, "desactivados": 0})

	def test_restaura_registro_modificado_a_mano(self):
		frappe.db.set_value(
			DOCTYPE_CATALOGO,
			"CAT-022-36",
			{"descripcion": "EDITADO A MANO", "activo": 0},
		)
		resumen = sincronizar_catalogos()
		self.assertEqual(resumen, {"creados": 0, "actualizados": 1, "desactivados": 0})

		doc = frappe.get_doc(DOCTYPE_CATALOGO, "CAT-022-36")
		self.assertEqual(doc.descripcion, "NIT")
		self.assertEqual(doc.activo, 1)

	def test_desactiva_registro_fuera_del_json_sin_borrarlo(self):
		codigo_ficticio = "99"
		nombre_ficticio = f"CAT-022-{codigo_ficticio}"
		if frappe.db.exists(DOCTYPE_CATALOGO, nombre_ficticio):
			frappe.delete_doc(DOCTYPE_CATALOGO, nombre_ficticio, force=True, ignore_permissions=True)

		try:
			doc = frappe.get_doc(
				{
					"doctype": DOCTYPE_CATALOGO,
					"catalogo": "CAT-022",
					"codigo": codigo_ficticio,
					"descripcion": "Registro ficticio obsoleto",
					"activo": 1,
				}
			)
			doc.insert(ignore_permissions=True)
			self.assertEqual(doc.name, nombre_ficticio)

			resumen = sincronizar_catalogos()
			self.assertEqual(resumen, {"creados": 0, "actualizados": 0, "desactivados": 1})
			self.assertTrue(frappe.db.exists(DOCTYPE_CATALOGO, nombre_ficticio))
			self.assertEqual(frappe.db.get_value(DOCTYPE_CATALOGO, nombre_ficticio, "activo"), 0)

			repeticion = sincronizar_catalogos()
			self.assertEqual(repeticion, {"creados": 0, "actualizados": 0, "desactivados": 0})
		finally:
			if frappe.db.exists(DOCTYPE_CATALOGO, nombre_ficticio):
				frappe.delete_doc(DOCTYPE_CATALOGO, nombre_ficticio, force=True, ignore_permissions=True)

	def test_permisos_accounts_user_solo_lectura(self):
		token = uuid.uuid4().hex[:6]
		correo = f"kf.cat.{token}@example.com"
		frappe.get_doc(
			{
				"doctype": "User",
				"email": correo,
				"first_name": "Prueba",
				"send_welcome_email": 0,
				"roles": [{"role": "Accounts User"}],
			}
		).insert(ignore_permissions=True)
		try:
			frappe.set_user(correo)
			self.assertTrue(frappe.has_permission(DOCTYPE_CATALOGO, "read"))
			self.assertFalse(frappe.has_permission(DOCTYPE_CATALOGO, "create"))
			self.assertFalse(frappe.has_permission(DOCTYPE_CATALOGO, "write"))
			self.assertFalse(frappe.has_permission(DOCTYPE_CATALOGO, "delete"))

			doc = frappe.get_doc(DOCTYPE_CATALOGO, "CAT-022-36")
			self.assertEqual(doc.descripcion, "NIT")

			with self.assertRaises(frappe.PermissionError):
				frappe.get_doc(
					{
						"doctype": DOCTYPE_CATALOGO,
						"catalogo": "CAT-022",
						"codigo": "98",
						"descripcion": "No permitido",
					}
				).insert()
		finally:
			frappe.set_user("Administrator")
			if frappe.db.exists("User", correo):
				frappe.delete_doc("User", correo, force=True, ignore_permissions=True)
