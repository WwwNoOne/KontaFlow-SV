"""Instalación idempotente de roles, perfiles y permisos de solo lectura del Auxiliar (KF-29.1)."""

from __future__ import annotations

from typing import Any

import frappe
from frappe.permissions import setup_custom_perms

from kontaflow_sv.usuarios.reglas import (
	DOCTYPES_SOLO_LECTURA_AUXILIAR,
	PERFILES_DESPACHO,
	PERFILES_ORDENADOS,
	ROL_AUXILIAR,
	roles_difieren,
)

_PERMISOS_SOLO_LECTURA_AUXILIAR: dict[str, int] = {
	"read": 1,
	"select": 1,
	"write": 0,
	"create": 0,
	"delete": 0,
	"submit": 0,
	"cancel": 0,
	"amend": 0,
	"report": 0,
	"export": 0,
	"import": 0,
	"share": 0,
	"print": 0,
	"email": 0,
	"if_owner": 0,
}


def _asegurar_rol_auxiliar() -> bool:
	"""Crea el rol «Auxiliar KontaFlow» si no existe. Devuelve ``True`` si lo creó."""
	if frappe.db.exists("Role", ROL_AUXILIAR):
		rol = frappe.get_doc("Role", ROL_AUXILIAR)
		cambiado = False
		if not rol.desk_access:
			rol.desk_access = 1
			cambiado = True
		if rol.disabled:
			rol.disabled = 0
			cambiado = True
		if cambiado:
			rol.save(ignore_permissions=True)
		return False

	rol = frappe.new_doc("Role")
	rol.update(
		{
			"role_name": ROL_AUXILIAR,
			"desk_access": 1,
			"is_custom": 1,
			"disabled": 0,
		}
	)
	rol.insert(ignore_permissions=True)
	return True


def _sincronizar_perfiles() -> dict[str, list[str]]:
	"""Crea o restaura los tres ``Role Profile`` del despacho según el cuadro oficial."""
	logger = frappe.logger("kontaflow_sv")
	creados: list[str] = []
	restaurados: list[str] = []

	for nombre in PERFILES_ORDENADOS:
		roles_esperados = PERFILES_DESPACHO[nombre]
		if not frappe.db.exists("Role Profile", nombre):
			doc = frappe.new_doc("Role Profile")
			doc.role_profile = nombre
			for rol in roles_esperados:
				doc.append("roles", {"role": rol})
			doc.insert(ignore_permissions=True)
			creados.append(nombre)
			continue

		doc = frappe.get_doc("Role Profile", nombre)
		roles_actuales = [fila.role for fila in (doc.get("roles") or [])]
		if roles_difieren(roles_actuales, roles_esperados):
			doc.set("roles", [])
			for rol in roles_esperados:
				doc.append("roles", {"role": rol})
			doc.save(ignore_permissions=True)
			restaurados.append(nombre)
			logger.warning(
				"Se restauraron los roles del perfil '%s' (tenía %s, se dejaron %s).",
				nombre,
				sorted(set(roles_actuales)),
				list(roles_esperados),
			)

	return {"creados": creados, "restaurados": restaurados}


def _asegurar_permiso_solo_lectura(doctype: str) -> str | None:
	"""Asegura un ``Custom DocPerm`` de solo lectura para ``Auxiliar KontaFlow`` en ``doctype``."""
	if not frappe.db.exists("DocType", doctype):
		return None

	setup_custom_perms(doctype)

	existente = frappe.db.get_value(
		"Custom DocPerm",
		{"parent": doctype, "role": ROL_AUXILIAR, "permlevel": 0, "if_owner": 0},
		"name",
	)
	if not existente:
		perm = frappe.get_doc(
			{
				"doctype": "Custom DocPerm",
				"parent": doctype,
				"parenttype": "DocType",
				"parentfield": "permissions",
				"role": ROL_AUXILIAR,
				"permlevel": 0,
				**_PERMISOS_SOLO_LECTURA_AUXILIAR,
			}
		)
		perm.insert(ignore_permissions=True)
		frappe.clear_cache(doctype=doctype)
		return "creado"

	perm = frappe.get_doc("Custom DocPerm", existente)
	cambios = {
		campo: valor
		for campo, valor in _PERMISOS_SOLO_LECTURA_AUXILIAR.items()
		if int(bool(perm.get(campo))) != valor
	}
	if cambios:
		perm.update(cambios)
		perm.save(ignore_permissions=True)
		frappe.clear_cache(doctype=doctype)
		frappe.logger("kontaflow_sv").warning(
			"Se restauró el permiso de solo lectura de '%s' en '%s' (%s).",
			ROL_AUXILIAR,
			doctype,
			cambios,
		)
		return "restaurado"

	return None


def instalar_perfiles_y_roles() -> dict[str, Any]:
	"""Instala o sincroniza el rol Auxiliar, los tres perfiles y los ``Custom DocPerm`` de solo lectura."""
	rol_creado = _asegurar_rol_auxiliar()
	perfiles = _sincronizar_perfiles()

	permisos_creados: list[str] = []
	permisos_restaurados: list[str] = []
	for doctype, _razon in DOCTYPES_SOLO_LECTURA_AUXILIAR:
		resultado = _asegurar_permiso_solo_lectura(doctype)
		if resultado == "creado":
			permisos_creados.append(doctype)
		elif resultado == "restaurado":
			permisos_restaurados.append(doctype)

	return {
		"rol_auxiliar_creado": rol_creado,
		"perfiles_creados": perfiles["creados"],
		"perfiles_restaurados": perfiles["restaurados"],
		"custom_docperms_creados": permisos_creados,
		"custom_docperms_restaurados": permisos_restaurados,
	}
