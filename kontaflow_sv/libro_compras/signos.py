"""Signo de los importes de salida del Libro de Compras."""

from decimal import Decimal

import frappe


def signo(tipo_dte: str | None) -> int:
	"""Devuelve el signo del tipo de DTE o falla si aún no tiene regla."""
	if tipo_dte in ("03", "06", "14"):
		return 1
	if tipo_dte == "05":
		return -1
	raise frappe.ValidationError(f"No hay una regla de signo para el tipo de DTE {tipo_dte}.")


def aplicar_signo(tipo_dte: str | None, importes: dict[str, Decimal]) -> dict[str, Decimal]:
	"""Devuelve los importes con el signo del libro y normaliza el cero sin perder su escala."""
	factor = signo(tipo_dte)
	return {campo: importe * factor if importe else importe.copy_abs() for campo, importe in importes.items()}
