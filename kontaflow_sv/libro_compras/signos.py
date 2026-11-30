"""Neteo de descuentos globales y signo de los importes de salida del Libro de Compras."""

from decimal import Decimal

import frappe

_DESCUENTOS_CATEGORIA = (
	("total_gravada", "descu_gravada"),
	("total_exenta", "descu_exenta"),
	("total_no_suj", "descu_no_suj"),
)
_CLAVES_DESCUENTO = frozenset(campo for _, campo in _DESCUENTOS_CATEGORIA)


def importes_netos(importes: dict[str, Decimal]) -> dict[str, Decimal]:
	"""Devuelve una copia con las bases netas de descuento global y sin las claves ``descu_*``."""
	netos = {campo: valor for campo, valor in importes.items() if campo not in _CLAVES_DESCUENTO}
	for campo_total, campo_descu in _DESCUENTOS_CATEGORIA:
		if campo_total in netos:
			netos[campo_total] = netos[campo_total] - importes.get(campo_descu, Decimal(0))
	return netos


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
