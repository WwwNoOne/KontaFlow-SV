"""Utilidades compartidas para procesos por lote (texto plano y limpieza de message_log)."""

from __future__ import annotations

import html
import re
from typing import Any

import frappe
from frappe import _

from kontaflow_sv.bandeja.reglas import ROLES_REVISION
from kontaflow_sv.ingesta.servicio import _tiene_acceso

DOCTYPE_DTE_COMPRA = "KontaFlow DTE Compra"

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


def validar_acceso_tanda(
	dtes_unicos: list[str],
	*,
	mensaje_sin_permiso: str | None = None,
) -> dict[str, Any]:
	"""Verifica rol, lectura y acceso a la empresa de todos los DTE antes de tocar ninguno.

	``mensaje_sin_permiso`` debe llegar ya traducido desde el llamador (con un literal en ``_()``).
	"""
	usuario = frappe.session.user
	es_admin = usuario == "Administrator"
	roles = frappe.get_roles(usuario)
	if not es_admin and not (ROLES_REVISION & set(roles)):
		frappe.throw(
			mensaje_sin_permiso
			or _("Su rol no tiene permiso para ejecutar esta acción sobre los DTE de compra."),
			frappe.PermissionError,
		)

	frappe.has_permission(DOCTYPE_DTE_COMPRA, "read", throw=True)

	cabeceras: dict[str, Any] = {}
	for nombre in dtes_unicos:
		cabecera = frappe.db.get_value(
			DOCTYPE_DTE_COMPRA,
			nombre,
			["name", "company", "numero_control", "emisor_nombre", "proveedor"],
			as_dict=True,
		)
		if not cabecera:
			frappe.throw(
				_("El DTE de compra «{0}» no existe.").format(nombre),
				title=_("DTE no encontrado"),
			)
		if not _tiene_acceso(cabecera.company):
			frappe.throw(
				_("No tiene acceso a la empresa del DTE «{0}».").format(nombre),
				frappe.PermissionError,
			)
		frappe.has_permission(DOCTYPE_DTE_COMPRA, "read", doc=nombre, throw=True)
		cabeceras[nombre] = cabecera

	return cabeceras
