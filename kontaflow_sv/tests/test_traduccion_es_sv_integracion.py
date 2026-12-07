"""Pruebas de integración del idioma ``es-SV`` y sus traducciones sobre ``kf.localhost``."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.tests import IntegrationTestCase
from frappe.translate import clear_cache, get_all_translations

from kontaflow_sv.configuracion.idioma_es_sv import (
	CODIGO_IDIOMA,
	IDIOMA_BASE,
	NOMBRE_IDIOMA,
	instalar_idioma_es_sv,
)


class TestTraduccionEsSvIntegracion(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self._lang_original = getattr(frappe.local, "lang", None)

	def tearDown(self):
		frappe.local.lang = self._lang_original
		frappe.set_user("Administrator")
		super().tearDown()

	def test_idioma_es_sv_existe_tras_migrate_y_segunda_instalacion_es_idempotente(self):
		self.assertTrue(
			frappe.db.exists("Language", CODIGO_IDIOMA),
			"Tras migrate debe existir el idioma es-SV",
		)
		doc = frappe.get_doc("Language", CODIGO_IDIOMA)
		self.assertEqual(doc.language_code, CODIGO_IDIOMA)
		self.assertEqual(doc.language_name, NOMBRE_IDIOMA)
		self.assertEqual(doc.based_on, IDIOMA_BASE)
		self.assertEqual(int(doc.enabled or 0), 1)
		modificado_inicial = doc.modified

		instalar_idioma_es_sv()

		doc_despues = frappe.get_doc("Language", CODIGO_IDIOMA)
		self.assertEqual(doc_despues.based_on, IDIOMA_BASE)
		self.assertEqual(int(doc_despues.enabled or 0), 1)
		self.assertEqual(
			doc_despues.modified,
			modificado_inicial,
			"La segunda ejecución de instalar_idioma_es_sv no debe modificar el registro Language",
		)

	def test_traduccion_es_sv_cubre_glosario_cae_a_es_y_no_altera_es(self):
		clear_cache()

		frappe.local.lang = IDIOMA_BASE
		traduccion_es_general_ledger = _("General Ledger")
		self.assertEqual(traduccion_es_general_ledger, "Balance general")
		self.assertEqual(_("Fiscal Year"), "Año fiscal")

		frappe.local.lang = CODIGO_IDIOMA
		self.assertEqual(_("General Ledger"), "Libro mayor")
		self.assertEqual(_("Balance Sheet"), "Balance general")
		self.assertEqual(_("Journal Entry"), "Partida contable")
		self.assertEqual(_("Profit and Loss Statement"), "Estado de resultados")
		self.assertEqual(_("Liability"), "Pasivo")
		self.assertEqual(_("Expense"), "Gastos")
		self.assertEqual(_("No {0} created"), "No hay registros de {0}")
		self.assertEqual(_("List View"), "Vista de lista")
		self.assertEqual(
			_("A legal entity with its own books, like your business or a subsidiary."),
			"Entidad legal con contabilidad propia, como su negocio o una subsidiaria.",
		)
		# Texto fuera del glosario: cae a la traducción base «es».
		self.assertEqual(_("Fiscal Year"), "Año fiscal")

		frappe.local.lang = IDIOMA_BASE
		self.assertEqual(_("General Ledger"), traduccion_es_general_ledger)

	def test_traducciones_del_navegador_heredan_de_es(self):
		# Lo que recibe el Desk (boot y /api/method/frappe.translate.load_all_translations).
		clear_cache()
		traducciones = get_all_translations(CODIGO_IDIOMA)
		self.assertEqual(traducciones.get("General Ledger"), "Libro mayor")
		self.assertEqual(traducciones.get("Balance Sheet"), "Balance general")
		self.assertEqual(
			traducciones.get("Fiscal Year"), get_all_translations(IDIOMA_BASE).get("Fiscal Year")
		)
		self.assertTrue(traducciones.get("Fiscal Year"))

	def test_instalacion_no_cambia_idioma_de_sistema_ni_de_usuario(self):
		idioma_sistema_antes = frappe.db.get_single_value("System Settings", "language")
		idioma_admin_antes = frappe.db.get_value("User", "Administrator", "language")

		instalar_idioma_es_sv()

		self.assertEqual(
			frappe.db.get_single_value("System Settings", "language"),
			idioma_sistema_antes,
		)
		self.assertEqual(
			frappe.db.get_value("User", "Administrator", "language"),
			idioma_admin_antes,
		)
