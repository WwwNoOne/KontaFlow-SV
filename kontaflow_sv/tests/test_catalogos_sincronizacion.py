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

	def test_restaura_departamento_seccion_y_notas_modificados_a_mano(self):
		frappe.db.set_value(DOCTYPE_CATALOGO, "CAT-013-05-26", "departamento", "99")
		frappe.db.set_value(DOCTYPE_CATALOGO, "CAT-015-D4", "seccion", "9")
		frappe.db.set_value(DOCTYPE_CATALOGO, "CAT-014-22", "notas", "9,9")

		resumen = sincronizar_catalogos()
		self.assertEqual(resumen, {"creados": 0, "actualizados": 3, "desactivados": 0})

		self.assertEqual(frappe.db.get_value(DOCTYPE_CATALOGO, "CAT-013-05-26", "departamento"), "05")
		self.assertEqual(frappe.db.get_value(DOCTYPE_CATALOGO, "CAT-015-D4", "seccion"), "1,2")
		self.assertEqual(frappe.db.get_value(DOCTYPE_CATALOGO, "CAT-014-22", "notas"), "1,4")

	def test_sincronizacion_crea_y_restaura_cat008(self):
		distritos = frappe.get_all(
			DOCTYPE_CATALOGO,
			filters={"catalogo": "CAT-008", "activo": 1},
			fields=["name", "codigo", "departamento", "descripcion"],
			limit_page_length=0,
		)
		self.assertEqual(len(distritos), 263)
		con_depto = [d for d in distritos if d["departamento"]]
		sin_depto = [d for d in distritos if not d["departamento"]]
		self.assertEqual(len(con_depto), 262)
		self.assertEqual([d["name"] for d in sin_depto], ["CAT-008-00"])

		por_nombre = {d["name"]: d for d in distritos}
		self.assertEqual(por_nombre["CAT-008-06-14"]["descripcion"], "SAN SALVADOR")
		self.assertEqual(por_nombre["CAT-008-06-14"]["departamento"], "06")

		frappe.db.set_value(
			DOCTYPE_CATALOGO,
			"CAT-008-06-14",
			{"departamento": "99", "activo": 0},
		)
		resumen = sincronizar_catalogos()
		self.assertEqual(resumen, {"creados": 0, "actualizados": 1, "desactivados": 0})
		restaurado = frappe.get_doc(DOCTYPE_CATALOGO, "CAT-008-06-14")
		self.assertEqual(restaurado.departamento, "06")
		self.assertEqual(restaurado.activo, 1)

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

	def test_permisos_escritura_y_borrado_por_rol_en_operaciones_reales(self):
		token = uuid.uuid4().hex[:6]
		usuarios_creados: list[str] = []
		nombre_ficticio = "CAT-022-97"

		def _crear_usuario(sufijo: str, rol: str) -> str:
			correo = f"kf.cat.{sufijo}.{token}@example.com"
			frappe.get_doc(
				{
					"doctype": "User",
					"email": correo,
					"first_name": f"Prueba {sufijo}",
					"send_welcome_email": 0,
					"roles": [{"role": rol}],
				}
			).insert(ignore_permissions=True)
			usuarios_creados.append(correo)
			return correo

		try:
			for sufijo, rol in (
				("am", "Accounts Manager"),
				("au", "Accounts User"),
				("pu", "Purchase User"),
			):
				correo = _crear_usuario(sufijo, rol)
				frappe.set_user(correo)

				doc = frappe.get_doc(DOCTYPE_CATALOGO, "CAT-022-36")
				self.assertEqual(doc.descripcion, "NIT")
				self.assertFalse(frappe.has_permission(DOCTYPE_CATALOGO, "write", doc=doc))
				self.assertFalse(frappe.has_permission(DOCTYPE_CATALOGO, "delete", doc=doc))

				doc.descripcion = f"Editado por {rol}"
				with self.assertRaises(frappe.PermissionError):
					doc.save()

				with self.assertRaises(frappe.PermissionError):
					frappe.delete_doc(DOCTYPE_CATALOGO, "CAT-022-36")

				frappe.set_user("Administrator")
				self.assertTrue(frappe.db.exists(DOCTYPE_CATALOGO, "CAT-022-36"))
				self.assertEqual(frappe.db.get_value(DOCTYPE_CATALOGO, "CAT-022-36", "descripcion"), "NIT")

			correo_sm = _crear_usuario("sm", "System Manager")
			if frappe.db.exists(DOCTYPE_CATALOGO, nombre_ficticio):
				frappe.delete_doc(DOCTYPE_CATALOGO, nombre_ficticio, force=True, ignore_permissions=True)

			frappe.set_user(correo_sm)
			creado = frappe.get_doc(
				{
					"doctype": DOCTYPE_CATALOGO,
					"catalogo": "CAT-022",
					"codigo": "97",
					"descripcion": "Temporal System Manager",
					"activo": 1,
				}
			).insert()
			self.assertEqual(creado.name, nombre_ficticio)

			creado.descripcion = "Temporal editado"
			creado.save()
			self.assertEqual(
				frappe.db.get_value(DOCTYPE_CATALOGO, nombre_ficticio, "descripcion"),
				"Temporal editado",
			)

			frappe.delete_doc(DOCTYPE_CATALOGO, nombre_ficticio)
			self.assertFalse(frappe.db.exists(DOCTYPE_CATALOGO, nombre_ficticio))
		finally:
			frappe.set_user("Administrator")
			if frappe.db.exists(DOCTYPE_CATALOGO, nombre_ficticio):
				frappe.delete_doc(DOCTYPE_CATALOGO, nombre_ficticio, force=True, ignore_permissions=True)
			for correo in reversed(usuarios_creados):
				if frappe.db.exists("User", correo):
					frappe.delete_doc("User", correo, force=True, ignore_permissions=True)
