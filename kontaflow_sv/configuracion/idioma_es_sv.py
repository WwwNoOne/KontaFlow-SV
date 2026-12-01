"""Idioma español salvadoreño (``es-SV``): instalación idempotente del registro ``Language``."""

from __future__ import annotations

CODIGO_IDIOMA = "es-SV"
NOMBRE_IDIOMA = "Español (El Salvador)"
IDIOMA_BASE = "es"


def instalar_idioma_es_sv() -> None:
	"""Crea o asegura el registro ``Language`` ``es-SV`` basado en ``es`` de forma idempotente."""
	import frappe

	if not frappe.db.exists("Language", CODIGO_IDIOMA):
		doc = frappe.get_doc(
			{
				"doctype": "Language",
				"language_code": CODIGO_IDIOMA,
				"language_name": NOMBRE_IDIOMA,
				"based_on": IDIOMA_BASE,
				"enabled": 1,
			}
		)
		doc.insert(ignore_permissions=True)
		return

	doc = frappe.get_doc("Language", CODIGO_IDIOMA)
	cambios = False
	if doc.based_on != IDIOMA_BASE:
		doc.based_on = IDIOMA_BASE
		cambios = True
	if not int(doc.enabled or 0):
		doc.enabled = 1
		cambios = True
	if cambios:
		doc.save(ignore_permissions=True)
