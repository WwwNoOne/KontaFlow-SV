"""Utilidades compartidas para procesos por lote (texto plano y limpieza de message_log)."""

from __future__ import annotations

import html
import re
from typing import Any

import frappe
from frappe import _

from kontaflow_sv.bandeja.reglas import ROLES_CONTABILIZACION, ROLES_REVISION
from kontaflow_sv.ingesta.dte_venta import DOCTYPE_DTE_VENTA
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.usuarios.espacio import verificar_empresa_trabajo

DOCTYPE_DTE_COMPRA = "KontaFlow DTE Compra"
_CAMPOS_CABECERA_POR_DOCTYPE: dict[str, list[str]] = {
	DOCTYPE_DTE_COMPRA: ["name", "company", "numero_control", "emisor_nombre", "proveedor"],
	DOCTYPE_DTE_VENTA: [
		"name",
		"company",
		"periodo",
		"numero_control",
		"receptor_nombre",
		"cliente",
		"fecha_emision",
		"hora_emision",
	],
}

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


def _validar_acceso_tanda_doctype(
	dtes_unicos: list[str],
	*,
	doctype: str,
	mensaje_sin_permiso: str | None = None,
	roles_permitidos: frozenset[str] = ROLES_REVISION,
) -> dict[str, Any]:
	"""Verifica rol, lectura y acceso a la empresa de todos los DTE del DocType indicado."""
	if doctype not in _CAMPOS_CABECERA_POR_DOCTYPE:
		frappe.throw(_("Tipo de documento DTE no admitido."), frappe.ValidationError)

	usuario = frappe.session.user
	es_admin = usuario == "Administrator"
	roles = frappe.get_roles(usuario)
	if not es_admin and not (roles_permitidos & set(roles)):
		mensaje_defecto = (
			_("Su rol no tiene permiso para ejecutar esta acción sobre los DTE de venta.")
			if doctype == DOCTYPE_DTE_VENTA
			else _("Su rol no tiene permiso para ejecutar esta acción sobre los DTE de compra.")
		)
		frappe.throw(mensaje_sin_permiso or mensaje_defecto, frappe.PermissionError)

	frappe.has_permission(doctype, "read", throw=True)

	campos = _CAMPOS_CABECERA_POR_DOCTYPE[doctype]
	cabeceras: dict[str, Any] = {}
	for nombre in dtes_unicos:
		cabecera = frappe.db.get_value(doctype, nombre, campos, as_dict=True)
		if not cabecera:
			mensaje_no_encontrado = (
				_("El DTE de venta «{0}» no existe.").format(nombre)
				if doctype == DOCTYPE_DTE_VENTA
				else _("El DTE de compra «{0}» no existe.").format(nombre)
			)
			frappe.throw(mensaje_no_encontrado, title=_("DTE no encontrado"))
		if not _tiene_acceso(cabecera.company):
			frappe.throw(
				_("No tiene acceso a la empresa del DTE «{0}».").format(nombre),
				frappe.PermissionError,
			)
		verificar_empresa_trabajo(cabecera.company)
		frappe.has_permission(doctype, "read", doc=nombre, throw=True)
		cabeceras[nombre] = cabecera

	return cabeceras


def validar_acceso_tanda(
	dtes_unicos: list[str],
	*,
	mensaje_sin_permiso: str | None = None,
) -> dict[str, Any]:
	"""Verifica rol de revisión, lectura y acceso a la empresa de todos los DTE de compra antes de tocar ninguno.

	``mensaje_sin_permiso`` debe llegar ya traducido desde el llamador (con un literal en ``_()``).
	"""
	return _validar_acceso_tanda_doctype(
		dtes_unicos,
		doctype=DOCTYPE_DTE_COMPRA,
		mensaje_sin_permiso=mensaje_sin_permiso,
		roles_permitidos=ROLES_REVISION,
	)


def validar_acceso_tanda_venta(
	dtes_unicos: list[str],
	*,
	mensaje_sin_permiso: str | None = None,
) -> dict[str, Any]:
	"""Verifica rol de revisión, lectura y acceso a la empresa de todos los DTE de venta antes de tocar ninguno."""
	return _validar_acceso_tanda_doctype(
		dtes_unicos,
		doctype=DOCTYPE_DTE_VENTA,
		mensaje_sin_permiso=mensaje_sin_permiso,
		roles_permitidos=ROLES_REVISION,
	)


def validar_acceso_tanda_contabilizacion(
	dtes_unicos: list[str],
	*,
	mensaje_sin_permiso: str | None = None,
) -> dict[str, Any]:
	"""Verifica rol de contabilización, lectura y acceso a la empresa de todos los DTE de compra."""
	return _validar_acceso_tanda_doctype(
		dtes_unicos,
		doctype=DOCTYPE_DTE_COMPRA,
		mensaje_sin_permiso=mensaje_sin_permiso,
		roles_permitidos=ROLES_CONTABILIZACION,
	)


def validar_acceso_tanda_venta_contabilizacion(
	dtes_unicos: list[str],
	*,
	mensaje_sin_permiso: str | None = None,
) -> dict[str, Any]:
	"""Verifica rol de contabilización, lectura y acceso a la empresa de todos los DTE de venta."""
	return _validar_acceso_tanda_doctype(
		dtes_unicos,
		doctype=DOCTYPE_DTE_VENTA,
		mensaje_sin_permiso=mensaje_sin_permiso,
		roles_permitidos=ROLES_CONTABILIZACION,
	)
