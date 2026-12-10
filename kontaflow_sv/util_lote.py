"""Utilidades compartidas para procesos por lote (texto plano y limpieza de message_log)."""

from __future__ import annotations

import html
import re
from typing import Any

import frappe

_RE_ETIQUETAS_HTML = re.compile(r"<[^>]+>")


def texto_plano(valor: object) -> str:
	"""Convierte un mensaje de excepción a texto plano sin etiquetas HTML."""
	texto = html.unescape(_RE_ETIQUETAS_HTML.sub("", str(valor or "")))
	return " ".join(texto.split())


def limpiar_message_log(indice_inicial: int, modulo_frappe: Any = None) -> None:
	"""Elimina los mensajes agregados a ``frappe.local.message_log`` durante un elemento fallido."""
	objetivo = frappe if modulo_frappe is None else modulo_frappe
	local = getattr(objetivo, "local", None)
	log = getattr(local, "message_log", None)
	if isinstance(log, list):
		del log[indice_inicial:]
