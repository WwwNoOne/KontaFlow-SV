"""Servicio de gestión de usuarios del despacho, perfiles y matriz de empresas (KF-29.1)."""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

import frappe
from frappe import _

from kontaflow_sv.usuarios.instalacion import instalar_perfiles_y_roles
from kontaflow_sv.usuarios.reglas import (
	PERFIL_ADMIN,
	PERFILES_DESPACHO,
	PERFILES_ORDENADOS,
	ErrorUsuarioDespacho,
	normalizar_correo,
	normalizar_empresas,
	parsear_booleano,
	planificar_cambio_una_empresa,
	planificar_permisos_empresa,
	roles_de_perfil,
	validar_empresas_para_perfil,
	validar_no_auto_desactivacion,
	validar_no_auto_perdida_admin,
	validar_queda_otro_admin_activo,
)

_USUARIOS_SISTEMA_EXCLUIDOS: tuple[str, ...] = ("Administrator", "Guest")


def _exigir_administracion() -> None:
	frappe.only_for("System Manager")


def _parsear_lista_empresas(empresas: list[str] | str | None) -> list[str] | None:
	if empresas is None:
		return None
	if isinstance(empresas, str):
		texto = empresas.strip()
		if not texto:
			return []
		try:
			datos = json.loads(texto)
		except ValueError:
			return [texto]
		if isinstance(datos, list):
			return [str(x) for x in datos if x is not None]
		frappe.throw(_("La lista de empresas no tiene un formato válido."), frappe.ValidationError)
	if isinstance(empresas, (list, tuple, set)):
		return [str(x) for x in empresas if x is not None]
	frappe.throw(_("La lista de empresas no tiene un formato válido."), frappe.ValidationError)


def _validar_empresas_existen(empresas: list[str]) -> None:
	if not empresas:
		return
	existentes = set(
		frappe.get_all(
			"Company",
			filters={"name": ["in", empresas]},
			pluck="name",
			limit_page_length=0,
		)
	)
	faltantes = [e for e in empresas if e not in existentes]
	if faltantes:
		frappe.throw(
			_("Las siguientes empresas no existen: {0}.").format(", ".join(faltantes)),
			frappe.ValidationError,
		)


def _obtener_usuario_despacho(usuario: str):
	if not isinstance(usuario, str) or not usuario.strip():
		frappe.throw(_("Indique el usuario."), frappe.ValidationError)
	nombre = usuario.strip().lower()
	if nombre in {"administrator", "guest"}:
		frappe.throw(_("No puede modificar este usuario del sistema."), frappe.ValidationError)
	if not frappe.db.exists("User", nombre):
		frappe.throw(_("El usuario «{0}» no existe.").format(nombre), frappe.DoesNotExistError)
	doc = frappe.get_doc("User", nombre)
	if doc.user_type != "System User":
		frappe.throw(_("Solo se pueden administrar usuarios del despacho desde esta pantalla."))
	return doc


def _perfil_actual_de_doc(user_doc: Any) -> str | None:
	perfiles = [fila.role_profile for fila in (user_doc.get("role_profiles") or []) if fila.role_profile]
	for p in perfiles:
		if p in PERFILES_DESPACHO:
			return p
	return perfiles[0] if perfiles else None


def _admins_activos() -> list[str]:
	usuarios_activos = set(
		frappe.get_all(
			"User",
			filters={
				"enabled": 1,
				"user_type": "System User",
				"name": ["not in", list(_USUARIOS_SISTEMA_EXCLUIDOS)],
			},
			pluck="name",
			limit_page_length=0,
		)
	)
	if not usuarios_activos:
		return []
	con_perfil_admin = frappe.get_all(
		"User Role Profile",
		filters={
			"parent": ["in", list(usuarios_activos)],
			"parenttype": "User",
			"role_profile": PERFIL_ADMIN,
		},
		pluck="parent",
		limit_page_length=0,
	)
	return sorted(set(con_perfil_admin))


def _empresas_asignadas_usuario(usuario: str) -> list[str]:
	filas = frappe.get_all(
		"User Permission",
		filters={"user": usuario, "allow": "Company"},
		pluck="for_value",
		limit_page_length=0,
	)
	return sorted(set(filas))


def _sincronizar_user_permissions(usuario: str, a_crear: list[str], a_borrar: list[str]) -> None:
	_validar_empresas_existen(a_crear)
	for empresa in a_crear:
		if frappe.db.exists(
			"User Permission",
			{
				"user": usuario,
				"allow": "Company",
				"for_value": empresa,
				"apply_to_all_doctypes": 1,
			},
		):
			continue
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": usuario,
				"allow": "Company",
				"for_value": empresa,
				"apply_to_all_doctypes": 1,
			}
		).insert(ignore_permissions=True)

	for empresa in a_borrar:
		nombres = frappe.get_all(
			"User Permission",
			filters={"user": usuario, "allow": "Company", "for_value": empresa},
			pluck="name",
			limit_page_length=0,
		)
		for nombre in nombres:
			frappe.delete_doc("User Permission", nombre, force=True, ignore_permissions=True)

	frappe.clear_cache(user=usuario)


def _tiene_correo_salida_configurado() -> bool:
	return bool(frappe.db.exists("Email Account", {"enable_outgoing": 1, "default_outgoing": 1}))


def _generar_enlace_contrasena(user_doc: Any, *, intentar_correo: bool = False) -> tuple[str, bool]:
	"""Genera un enlace de un solo uso de Frappe y, si aplica y hay correo de salida, envía la invitación."""
	enlace = user_doc._reset_password(send_email=False)
	correo_enviado = False
	if intentar_correo and _tiene_correo_salida_configurado():
		try:
			user_doc.password_reset_mail(enlace)
			correo_enviado = True
		except Exception:
			frappe.logger("kontaflow_sv").warning(
				"No se pudo enviar el correo de invitación a '%s'; el enlace de contraseña sigue disponible.",
				user_doc.name,
				exc_info=True,
			)
	return enlace, correo_enviado


def _asegurar_perfil_existe(perfil: str) -> None:
	if not frappe.db.exists("Role Profile", perfil):
		instalar_perfiles_y_roles()


def listar_usuarios_despacho() -> dict[str, Any]:
	"""Devuelve los usuarios del despacho, sus perfiles y empresas asignadas para la tabla y la matriz."""
	_exigir_administracion()

	empresas = frappe.get_all(
		"Company",
		fields=["name", "abbr"],
		order_by="name asc",
		limit_page_length=0,
	)
	filas_usuarios = frappe.get_all(
		"User",
		filters={
			"user_type": "System User",
			"name": ["not in", list(_USUARIOS_SISTEMA_EXCLUIDOS)],
		},
		fields=[
			"name",
			"email",
			"first_name",
			"last_name",
			"full_name",
			"enabled",
			"last_active",
			"last_login",
		],
		order_by="full_name asc, name asc",
		limit_page_length=0,
	)

	nombres_usuarios = [u["name"] for u in filas_usuarios]
	perfiles_por_usuario: dict[str, list[str]] = defaultdict(list)
	empresas_por_usuario: dict[str, set[str]] = defaultdict(set)

	if nombres_usuarios:
		for fila in frappe.get_all(
			"User Role Profile",
			filters={"parent": ["in", nombres_usuarios], "parenttype": "User"},
			fields=["parent", "role_profile"],
			limit_page_length=0,
		):
			if fila.get("role_profile"):
				perfiles_por_usuario[fila["parent"]].append(fila["role_profile"])

		for fila in frappe.get_all(
			"User Permission",
			filters={"user": ["in", nombres_usuarios], "allow": "Company"},
			fields=["user", "for_value"],
			limit_page_length=0,
		):
			if fila.get("for_value"):
				empresas_por_usuario[fila["user"]].add(fila["for_value"])

	usuario_sesion = frappe.session.user
	usuarios: list[dict[str, Any]] = []
	for u in filas_usuarios:
		nombre = u["name"]
		lista_perfiles = perfiles_por_usuario.get(nombre, [])
		perfil = next((p for p in lista_perfiles if p in PERFILES_DESPACHO), None)
		if perfil is None and lista_perfiles:
			perfil = lista_perfiles[0]

		ultimo_acceso = u.get("last_active") or u.get("last_login")
		usuarios.append(
			{
				"name": nombre,
				"email": u.get("email") or nombre,
				"first_name": u.get("first_name") or "",
				"last_name": u.get("last_name") or "",
				"full_name": u.get("full_name") or nombre,
				"perfil": perfil or "",
				"es_admin": perfil == PERFIL_ADMIN,
				"empresas": sorted(empresas_por_usuario.get(nombre, set())),
				"enabled": int(bool(u.get("enabled"))),
				"last_active": str(ultimo_acceso) if ultimo_acceso else "",
				"es_actual": nombre == usuario_sesion,
			}
		)

	return {
		"perfiles": list(PERFILES_ORDENADOS),
		"empresas": [{"name": e["name"], "abbr": e.get("abbr") or ""} for e in empresas],
		"usuarios": usuarios,
	}


def crear_usuario_despacho(
	first_name: str,
	last_name: str,
	email: str,
	perfil: str,
	empresas: list[str] | str | None = None,
) -> dict[str, Any]:
	"""Crea un usuario del despacho con su perfil, empresas y enlace único de contraseña."""
	_exigir_administracion()

	nombre = first_name.strip() if isinstance(first_name, str) else ""
	apellido = last_name.strip() if isinstance(last_name, str) else ""
	if not nombre:
		frappe.throw(_("Indique el nombre del usuario."), frappe.ValidationError)

	try:
		correo = normalizar_correo(email)
		roles_de_perfil(perfil)
		empresas_lista = _parsear_lista_empresas(empresas)
		empresas_validadas = validar_empresas_para_perfil(perfil, empresas_lista)
	except ErrorUsuarioDespacho as exc:
		frappe.throw(_(str(exc)), frappe.ValidationError)

	if frappe.db.exists("User", correo):
		frappe.throw(_("Ya existe un usuario con el correo «{0}».").format(correo), frappe.ValidationError)

	_validar_empresas_existen(empresas_validadas)
	_asegurar_perfil_existe(perfil)

	user = frappe.new_doc("User")
	user.update(
		{
			"email": correo,
			"first_name": nombre,
			"last_name": apellido,
			"enabled": 1,
			"user_type": "System User",
			"send_welcome_email": 0,
		}
	)
	user.append("role_profiles", {"role_profile": perfil})
	user.insert()

	if empresas_validadas:
		_sincronizar_user_permissions(user.name, empresas_validadas, [])

	enlace, correo_enviado = _generar_enlace_contrasena(user, intentar_correo=True)

	frappe.logger("kontaflow_sv").info(
		"Usuario '%s' creado por '%s' con perfil '%s' y empresas %s.",
		user.name,
		frappe.session.user,
		perfil,
		empresas_validadas,
	)

	return {
		"usuario": user.name,
		"full_name": user.full_name,
		"perfil": perfil,
		"empresas": empresas_validadas,
		"enlace_contrasena": enlace,
		"correo_enviado": correo_enviado,
	}


def cambiar_perfil_usuario(
	usuario: str,
	perfil: str,
	empresas: list[str] | str | None = None,
) -> dict[str, Any]:
	"""Cambia el perfil de rol de un usuario del despacho y ajusta sus ``User Permission`` de empresa."""
	_exigir_administracion()

	user = _obtener_usuario_despacho(usuario)
	perfil_actual = _perfil_actual_de_doc(user)
	empresas_actuales = _empresas_asignadas_usuario(user.name)
	empresas_param = _parsear_lista_empresas(empresas)
	empresas_objetivo = empresas_actuales if empresas_param is None else empresas_param

	try:
		roles_de_perfil(perfil)
		validar_no_auto_perdida_admin(user.name, frappe.session.user, perfil_actual, perfil)
		perdera_admin = perfil_actual == PERFIL_ADMIN and perfil != PERFIL_ADMIN
		validar_queda_otro_admin_activo(user.name, _admins_activos(), perdera_admin)
		a_crear, a_borrar = planificar_permisos_empresa(perfil, empresas_actuales, empresas_objetivo)
	except ErrorUsuarioDespacho as exc:
		frappe.throw(_(str(exc)), frappe.ValidationError)

	_validar_empresas_existen(a_crear)
	_asegurar_perfil_existe(perfil)

	user.set("role_profiles", [{"role_profile": perfil}])
	user.save()

	_sincronizar_user_permissions(user.name, a_crear, a_borrar)
	empresas_finales = _empresas_asignadas_usuario(user.name)

	frappe.logger("kontaflow_sv").info(
		"Perfil de '%s' cambiado por '%s': '%s' -> '%s' (empresas: %s).",
		user.name,
		frappe.session.user,
		perfil_actual,
		perfil,
		empresas_finales,
	)

	return {
		"usuario": user.name,
		"perfil": perfil,
		"empresas": empresas_finales,
	}


def asignar_empresa_usuario(
	usuario: str,
	company: str,
	asignar: int | bool,
) -> dict[str, Any]:
	"""Asigna o quita una empresa de la matriz para un usuario con perfil Contador o Auxiliar."""
	_exigir_administracion()

	user = _obtener_usuario_despacho(usuario)
	perfil_actual = _perfil_actual_de_doc(user)
	if not perfil_actual or perfil_actual not in PERFILES_DESPACHO:
		frappe.throw(
			_("El usuario «{0}» no tiene un perfil del despacho asignado. Asígnele uno primero.").format(
				user.name
			),
			frappe.ValidationError,
		)

	empresas_actuales = _empresas_asignadas_usuario(user.name)

	try:
		asignar_bool = parsear_booleano(asignar)
		a_crear, a_borrar = planificar_cambio_una_empresa(
			perfil_actual,
			empresas_actuales,
			company,
			asignar_bool,
		)
	except ErrorUsuarioDespacho as exc:
		frappe.throw(_(str(exc)), frappe.ValidationError)

	if not frappe.db.exists("Company", company.strip()):
		frappe.throw(_("La empresa «{0}» no existe.").format(company), frappe.ValidationError)

	_sincronizar_user_permissions(user.name, a_crear, a_borrar)
	empresas_finales = _empresas_asignadas_usuario(user.name)

	frappe.logger("kontaflow_sv").info(
		"Empresa '%s' %s a '%s' por '%s'.",
		company.strip(),
		"asignada" if asignar_bool else "quitada",
		user.name,
		frappe.session.user,
	)

	return {
		"usuario": user.name,
		"company": company.strip(),
		"asignada": asignar_bool,
		"empresas": normalizar_empresas(empresas_finales),
	}


def cambiar_estado_usuario(usuario: str, enabled: int | bool) -> dict[str, Any]:
	"""Activa o desactiva un usuario del despacho sin borrarlo."""
	_exigir_administracion()

	user = _obtener_usuario_despacho(usuario)

	try:
		nuevo_enabled = parsear_booleano(enabled)
		validar_no_auto_desactivacion(user.name, frappe.session.user, nuevo_enabled)
		if not nuevo_enabled:
			validar_queda_otro_admin_activo(user.name, _admins_activos(), True)
	except ErrorUsuarioDespacho as exc:
		frappe.throw(_(str(exc)), frappe.ValidationError)

	user.enabled = 1 if nuevo_enabled else 0
	user.save()

	frappe.logger("kontaflow_sv").info(
		"Usuario '%s' %s por '%s'.",
		user.name,
		"reactivado" if nuevo_enabled else "desactivado",
		frappe.session.user,
	)

	return {
		"usuario": user.name,
		"enabled": int(user.enabled),
	}


def generar_enlace_contrasena_usuario(usuario: str) -> dict[str, Any]:
	"""Genera un nuevo enlace único de contraseña para el usuario indicado."""
	_exigir_administracion()

	user = _obtener_usuario_despacho(usuario)
	if not user.enabled:
		frappe.throw(
			_("El usuario «{0}» está inactivo. Reactívelo antes de generar el enlace de contraseña.").format(
				user.name
			),
			frappe.ValidationError,
		)

	enlace, _correo_enviado = _generar_enlace_contrasena(user, intentar_correo=False)

	frappe.logger("kontaflow_sv").info(
		"Enlace de contraseña regenerado para '%s' por '%s'.",
		user.name,
		frappe.session.user,
	)

	return {
		"usuario": user.name,
		"enlace_contrasena": enlace,
	}
