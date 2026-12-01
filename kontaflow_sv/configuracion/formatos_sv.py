"""Patrones de formato de documentos de identificación y registro fiscal en El Salvador."""

from __future__ import annotations

import re

# Solo dígitos ASCII (0-9): ``\d`` aceptaría dígitos Unicode fuera de ASCII.
PATRON_DUI = re.compile(r"^(?:[0-9]{9}|[0-9]{8}-[0-9])$")
PATRON_NIT_14 = re.compile(r"^(?:[0-9]{14}|[0-9]{4}-[0-9]{6}-[0-9]{3}-[0-9])$")
PATRON_NIT_9 = re.compile(r"^[0-9]{9}$")
PATRON_NRC = re.compile(r"^[0-9]{1,8}$")


def es_dui_valido(valor: str) -> bool:
	"""Devuelve True si ``valor`` tiene formato de DUI (9 dígitos, con o sin guion)."""
	return bool(PATRON_DUI.fullmatch(valor))


def es_nit_valido(valor: str) -> bool:
	"""Devuelve True si ``valor`` tiene formato de NIT (14 dígitos con o sin guiones, o 9 dígitos)."""
	return bool(PATRON_NIT_14.fullmatch(valor) or PATRON_NIT_9.fullmatch(valor))
