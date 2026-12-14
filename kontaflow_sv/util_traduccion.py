"""Traducción segura para módulos de reglas puras (sin importar ``frappe`` a nivel de módulo)."""

from __future__ import annotations


def _(texto: str) -> str:
	"""Traduce con Frappe cuando hay sitio inicializado; sin sitio (unitarias puras) devuelve el literal."""
	try:
		import frappe
	except ImportError:
		return texto

	local = getattr(frappe, "local", None)
	if getattr(local, "site", None):
		return frappe._(texto)
	return texto
