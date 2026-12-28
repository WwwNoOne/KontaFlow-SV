"""Espacio de trabajo por empresa: defaults, contexto, boot, color y cierre estricto (KF-29.2)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import frappe
from frappe import _

from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.usuarios.reglas_espacio import (
	CAMPO_COLOR_EMPRESA,
	CAMPOS_COLOR_EMPRESA,
	CLAVE_DEFAULT_COMPANY_ERPNEXT,
	CLAVE_DEFAULT_EMPRESA,
	CLAVE_DEFAULT_PERIODO,
	DOCTYPES_ESPACIO,
	EVENTO_CONTEXTO_TRABAJO,
	PALETA_EMPRESAS,
	condicion_permiso_empresa,
	construir_contexto_trabajo,
	elegir_color_libre,
	origen_valido,
)


def instalar_campos_color_empresa(empresas: Sequence[str] | None = None) -> dict[str, Any]:
	"""Instala ``kf_color`` en ``Company`` y asigna color a las empresas que no tienen (en orden de creación).

	Si se indica ``empresas``, solo consulta y asigna color sobre ese subconjunto de ``Company``
	sin modificar otras empresas del sitio.
	"""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(CAMPOS_COLOR_EMPRESA, update=True)

	filtros: dict[str, Any] = {}
	if empresas is not None:
		lista_empresas = [e for e in empresas if e]
		if not lista_empresas:
			return {"colores_asignados": {}}
		filtros["name"] = ["in", lista_empresas]

	filas = frappe.get_all(
		"Company",
		filters=filtros,
		fields=["name", CAMPO_COLOR_EMPRESA],
		order_by="creation asc, name asc",
		limit_page_length=0,
	)

	colores_en_uso: list[str] = []
	for emp in filas:
		color_actual = (emp.get(CAMPO_COLOR_EMPRESA) or "").strip()
		if color_actual in PALETA_EMPRESAS:
			colores_en_uso.append(color_actual)

	asignados: dict[str, str] = {}
	for emp in filas:
		color_actual = (emp.get(CAMPO_COLOR_EMPRESA) or "").strip()
		if color_actual in PALETA_EMPRESAS:
			continue
		nuevo_color = elegir_color_libre(colores_en_uso)
		frappe.db.set_value("Company", emp["name"], CAMPO_COLOR_EMPRESA, nuevo_color, update_modified=False)
		colores_en_uso.append(nuevo_color)
		asignados[emp["name"]] = nuevo_color

	return {"colores_asignados": asignados}


def color_para_nueva_empresa() -> str:
	"""Devuelve el color a asignar a una empresa nueva según los colores ya usados en ``Company``."""
	existentes = frappe.get_all(
		"Company",
		pluck=CAMPO_COLOR_EMPRESA,
		limit_page_length=0,
	)
	return elegir_color_libre(existentes)


def _leer_empresa_trabajo_guardada(user: str) -> str | None:
	if not user or user in ("Administrator", "Guest"):
		return None
	# De este valor dependen permisos: se lee de la base y no de ``defaults::{user}``, que otra
	# petición puede volver a llenar con el valor anterior mientras el cambio se confirma.
	valor = frappe.db.get_value(
		"DefaultValue",
		{"parent": user, "defkey": CLAVE_DEFAULT_EMPRESA},
		"defvalue",
		order_by="creation desc",
	)
	if not isinstance(valor, str):
		return None
	limpio = valor.strip()
	return limpio or None


def _guardar_empresa_trabajo(empresa: str, usuario: str) -> None:
	"""Guarda ``kf_empresa_trabajo`` y el ``company`` de ERPNext, y limpia su caché al terminar la transacción.

	Frappe limpia ``defaults::{usuario}`` al escribir, antes de confirmar; una lectura simultánea
	repone el valor anterior sin caducidad. La limpieza se registra antes de escribir porque el
	propio guardado puede encolar la publicación de los eventos.
	"""

	def limpiar_cache() -> None:
		frappe.defaults.clear_defaults_cache(usuario)

	frappe.db.after_commit.add(limpiar_cache)
	frappe.db.after_rollback.add(limpiar_cache)
	frappe.defaults.set_user_default(CLAVE_DEFAULT_EMPRESA, empresa, user=usuario)
	frappe.defaults.set_user_default(CLAVE_DEFAULT_COMPANY_ERPNEXT, empresa, user=usuario)


def _usuario_tiene_acceso_empresa(company: str, user: str) -> bool:
	if not company or not isinstance(company, str):
		return False
	if user == getattr(frappe.session, "user", None):
		return _tiene_acceso(company)
	if not frappe.db.exists("Company", company):
		return False
	try:
		return bool(frappe.has_permission("Company", "read", company, user=user))
	except frappe.DoesNotExistError:
		return False


def _usuario_tiene_rol_app(user: str | None) -> bool:
	from kontaflow_sv.api import ROLES_ACCESO_APP

	if not user or user == "Guest":
		return False
	if user == "Administrator":
		return True
	return bool(ROLES_ACCESO_APP.intersection(frappe.get_roles(user)))


def _empresas_accesibles_usuario(user: str) -> list[dict[str, str | None]]:
	if not user or user == "Guest":
		return []
	filas = frappe.get_list(
		"Company",
		fields=["name", CAMPO_COLOR_EMPRESA],
		order_by="name asc",
		limit_page_length=0,
		user=user,
	)
	resultado: list[dict[str, str | None]] = []
	for fila in filas:
		color = (fila.get(CAMPO_COLOR_EMPRESA) or "").strip()
		resultado.append(
			{
				"company": fila["name"],
				"color": color if color in PALETA_EMPRESAS else None,
			}
		)
	return resultado


def empresa_trabajo_actual(user: str | None = None) -> str | None:
	"""Devuelve la empresa de trabajo activa del usuario o ``None`` (siempre ``None`` para Administrator)."""
	usuario = user or getattr(frappe.session, "user", None)
	if not usuario or usuario in ("Administrator", "Guest"):
		return None
	guardada = _leer_empresa_trabajo_guardada(usuario)
	if not guardada:
		return None
	if not _usuario_tiene_acceso_empresa(guardada, usuario):
		return None
	return guardada


def contexto_trabajo(user: str | None = None, *, persistir_unica: bool = False) -> dict[str, Any]:
	"""Devuelve el contexto de trabajo del usuario (``company``, ``color``, ``periodo``, ``requiere_eleccion``, ``empresas``)."""
	usuario = user or getattr(frappe.session, "user", None)
	if not usuario or usuario == "Guest":
		return construir_contexto_trabajo(usuario, None, [])

	if not _usuario_tiene_rol_app(usuario):
		return {
			"company": None,
			"color": None,
			"periodo": None,
			"requiere_eleccion": False,
			"empresas": [],
		}

	empresas = _empresas_accesibles_usuario(usuario)
	if usuario == "Administrator":
		return construir_contexto_trabajo("Administrator", None, empresas)

	guardada = _leer_empresa_trabajo_guardada(usuario)
	ctx = construir_contexto_trabajo(usuario, guardada, empresas)

	empresas_validas = {item["company"] for item in ctx["empresas"]}
	guardada_valida = bool(guardada and guardada in empresas_validas)
	if persistir_unica and not guardada_valida and ctx["company"]:
		_guardar_empresa_trabajo(ctx["company"], usuario)
		frappe.local.flags.commit = True

	return ctx


def fijar_empresa_trabajo(company: str, origen: str | None = None) -> dict[str, Any]:
	"""Fija ``kf_empresa_trabajo`` y ``company`` para el usuario en sesión y publica ``kf_contexto_trabajo``.

	``origen`` identifica a la pestaña que pide el cambio; solo se devuelve en el evento, para que
	esa pestaña no lo confunda con el cambio de otra.
	"""
	usuario = frappe.session.user
	if not _usuario_tiene_rol_app(usuario):
		frappe.throw(
			_("No tiene permiso para cambiar la empresa de trabajo."),
			frappe.PermissionError,
		)

	if not isinstance(company, str) or not company.strip():
		frappe.throw(_("Indique la empresa de trabajo."), frappe.ValidationError)
	empresa = company.strip()
	if origen is not None and not origen_valido(origen):
		frappe.throw(_("El identificador de la pestaña no es válido."), frappe.ValidationError)

	if not _tiene_acceso(empresa):
		frappe.throw(_("No tiene acceso a la empresa indicada."), frappe.PermissionError)

	if usuario != "Administrator":
		_guardar_empresa_trabajo(empresa, usuario)

	ctx = contexto_trabajo(usuario)
	mensaje = {**ctx, "origen": origen} if origen else ctx
	frappe.publish_realtime(EVENTO_CONTEXTO_TRABAJO, mensaje, user=usuario, after_commit=True)
	return ctx


def boot_session(bootinfo: Any) -> None:
	"""Hook ``boot_session``: expone el contexto de trabajo y la paleta fija en ``bootinfo``."""
	usuario = getattr(frappe.session, "user", None)
	if not usuario or usuario == "Guest":
		return

	ctx = contexto_trabajo(usuario, persistir_unica=True)
	bootinfo.kf_contexto_trabajo = ctx
	bootinfo.kf_paleta_empresas = PALETA_EMPRESAS

	if (
		ctx.get("company")
		and getattr(bootinfo, "user", None)
		and isinstance(bootinfo.user.get("defaults"), dict)
	):
		bootinfo.user["defaults"][CLAVE_DEFAULT_EMPRESA] = ctx["company"]
		bootinfo.user["defaults"][CLAVE_DEFAULT_COMPANY_ERPNEXT] = ctx["company"]


def verificar_empresa_trabajo(company: str, *, pantalla: bool = False) -> None:
	"""Rechaza el acceso cuando el usuario tiene empresa de trabajo y ``company`` es otra."""
	empresa_activa = empresa_trabajo_actual()
	if not empresa_activa:
		return
	if company != empresa_activa:
		mensaje = (
			_("Esta pantalla es de {0}. Cambie la empresa de trabajo para abrirla.").format(company)
			if pantalla
			else _("Este documento es de {0}. Cambie la empresa de trabajo para abrirlo.").format(company)
		)
		frappe.throw(mensaje, frappe.PermissionError)


def permission_query_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Hook ``permission_query_conditions`` para los cuatro DocTypes de KontaFlow."""
	usuario = user or getattr(frappe.session, "user", None)
	if not usuario or usuario == "Administrator":
		return ""
	if not doctype or doctype not in DOCTYPES_ESPACIO:
		return ""
	empresa_activa = empresa_trabajo_actual(usuario)
	if not empresa_activa:
		return ""
	return condicion_permiso_empresa(
		doctype,
		empresa_activa,
		lambda valor: frappe.db.escape(valor, percent=False),
	)


def has_permission(doc: Any, ptype: str | None = None, user: str | None = None) -> bool:
	"""Hook ``has_permission`` para los cuatro DocTypes de KontaFlow (solo niega si es de otra empresa)."""
	usuario = user or getattr(frappe.session, "user", None)
	if not usuario or usuario == "Administrator":
		return True
	empresa_activa = empresa_trabajo_actual(usuario)
	if not empresa_activa:
		return True
	doc_company = doc.get("company") if hasattr(doc, "get") else getattr(doc, "company", None)
	if doc_company and doc_company != empresa_activa:
		return False
	return True


def impedir_compartir_documento_espacio(doc: Any, method: str | None = None) -> None:
	"""Hook ``doc_events`` (``DocShare.validate``): impide compartir los cuatro DocTypes de KontaFlow."""
	share_doctype = doc.get("share_doctype") if hasattr(doc, "get") else getattr(doc, "share_doctype", None)
	if share_doctype in DOCTYPES_ESPACIO:
		frappe.throw(
			_(
				"Los documentos de KontaFlow no se comparten uno por uno. "
				"Si quiere asignarlo a otra persona, esa persona debe tener la empresa "
				"en «Usuarios del despacho» y estar trabajando en ella."
			),
			frappe.PermissionError,
		)


def empresa_de_documento(doctype: str, name: str) -> dict[str, str | None]:
	"""Devuelve la empresa de un documento de KontaFlow solo si el usuario tiene acceso a la app, al DocType y a la empresa."""
	usuario = getattr(frappe.session, "user", None)
	if not _usuario_tiene_rol_app(usuario):
		return {"company": None}
	if not isinstance(doctype, str) or doctype not in DOCTYPES_ESPACIO:
		return {"company": None}
	if not isinstance(name, str) or not name.strip():
		return {"company": None}
	if not frappe.has_permission(doctype, "read"):
		return {"company": None}
	company = frappe.db.get_value(doctype, name.strip(), "company")
	if not company or not _tiene_acceso(company):
		return {"company": None}
	return {"company": company}
