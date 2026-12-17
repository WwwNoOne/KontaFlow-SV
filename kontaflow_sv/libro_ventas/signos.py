"""Reglas de signo para los importes de los libros de IVA de ventas."""

from __future__ import annotations

from decimal import Decimal

import frappe

from kontaflow_sv.ingesta.dte_venta import TIPO_CCF, TIPO_FE, TIPO_FEX, TIPO_NC, TIPO_ND

TIPOS_POSITIVOS: frozenset[str] = frozenset({TIPO_FE, TIPO_CCF, TIPO_ND, TIPO_FEX})
TIPOS_NEGATIVOS: frozenset[str] = frozenset({TIPO_NC})


def signo_venta(tipo_dte: str | None) -> int:
	"""Devuelve ``1`` para 01, 03, 06 y 11; ``-1`` para 05; falla si el tipo no tiene regla."""
	if tipo_dte in TIPOS_POSITIVOS:
		return 1
	if tipo_dte in TIPOS_NEGATIVOS:
		return -1
	raise frappe.ValidationError(f"No hay una regla de signo para el tipo de DTE {tipo_dte}.")


def aplicar_signo_venta(tipo_dte: str | None, importes: dict[str, Decimal]) -> dict[str, Decimal]:
	"""Aplica el signo del libro de ventas y normaliza el cero sin perder su escala."""
	factor = signo_venta(tipo_dte)
	return {campo: importe * factor if importe else importe.copy_abs() for campo, importe in importes.items()}
