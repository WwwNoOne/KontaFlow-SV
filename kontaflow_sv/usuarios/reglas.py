"""Reglas puras para perfiles, roles y usuarios del despacho (sin acceso a base de datos)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

ROL_AUXILIAR = "Auxiliar KontaFlow"

PERFIL_ADMIN = "Administración del despacho"
PERFIL_CONTADOR = "Contador"
PERFIL_AUXILIAR = "Auxiliar"

PERFILES_DESPACHO: dict[str, tuple[str, ...]] = {
	PERFIL_ADMIN: ("System Manager", "Accounts Manager", "Accounts User"),
	PERFIL_CONTADOR: ("Accounts Manager", "Accounts User"),
	PERFIL_AUXILIAR: (ROL_AUXILIAR,),
}

PERFILES_ORDENADOS: tuple[str, ...] = (
	PERFIL_ADMIN,
	PERFIL_CONTADOR,
	PERFIL_AUXILIAR,
)

# DocTypes de ERPNext a los que el rol «Auxiliar KontaFlow» recibe solo lectura vía Custom DocPerm.
# Nunca se otorga permiso de escritura, creación, eliminación ni validación sobre DocTypes de ERPNext.
DOCTYPES_SOLO_LECTURA_AUXILIAR: tuple[tuple[str, str], ...] = (
	("Company", "Enlaces de empresa en DTE, períodos, filtros de reportes y panel del despacho."),
	("Supplier", "Enlace de proveedor en DTE de compra y vista previa de partida."),
	("Customer", "Enlace de cliente en DTE de venta y vista previa de partida."),
	("Account", "Enlace de cuentas contables en vista previa de partida y libros."),
	("Fiscal Year", "Consulta de año fiscal en filtros y reportes."),
	("Currency", "Formato de moneda en formularios y reportes."),
	("Cost Center", "Enlace de centro de costo en empresa y vista previa."),
	("Item", "Enlace de productos en DTE de venta con inventario."),
	("UOM", "Unidad de medida en líneas de productos."),
	("Warehouse", "Almacén de ventas en empresa y vista previa de DTE de venta."),
	("Purchase Invoice", "Enlace de solo lectura a la factura de compra desde el DTE."),
	("Sales Invoice", "Enlace de solo lectura a la factura de venta desde el DTE."),
)

MENSAJE_EMPRESA_OBLIGATORIA = "Asigne al menos una empresa."
MENSAJE_NO_AUTO_QUITAR_ADMIN = "No puede quitarse a usted mismo el perfil de Administración del despacho."
MENSAJE_NO_AUTO_DESACTIVAR = "No puede desactivar su propio usuario."
MENSAJE_ULTIMO_ADMIN = "Debe quedar al menos un usuario activo con el perfil «Administración del despacho»."
MENSAJE_ADMIN_TODAS_EMPRESAS = "El perfil «Administración del despacho» tiene acceso a todas las empresas y no usa restricciones por empresa."

_RE_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ErrorUsuarioDespacho(ValueError):
	"""Error de validación en las reglas de usuarios y perfiles del despacho."""


def roles_de_perfil(perfil: str) -> tuple[str, ...]:
	"""Devuelve la tupla de roles que corresponden a un perfil del despacho."""
	if not isinstance(perfil, str) or perfil not in PERFILES_DESPACHO:
		raise ErrorUsuarioDespacho(
			"El perfil indicado no es válido. Seleccione Administración del despacho, Contador o Auxiliar."
		)
	return PERFILES_DESPACHO[perfil]


def perfil_requiere_empresas(perfil: str) -> bool:
	"""Indica si el perfil requiere al menos una empresa asignada por ``User Permission``."""
	roles_de_perfil(perfil)
	return perfil != PERFIL_ADMIN


def normalizar_correo(correo: str) -> str:
	"""Valida y normaliza un correo electrónico en minúsculas."""
	if not isinstance(correo, str) or not correo.strip():
		raise ErrorUsuarioDespacho("Indique el correo electrónico del usuario.")
	limpio = correo.strip().lower()
	if not _RE_CORREO.fullmatch(limpio):
		raise ErrorUsuarioDespacho("Indique un correo electrónico válido.")
	return limpio


def normalizar_empresas(empresas: Iterable[str] | None) -> list[str]:
	"""Elimina espacios, vacíos y duplicados preservando el orden."""
	if not empresas:
		return []
	resultado: list[str] = []
	vistas: set[str] = set()
	for empresa in empresas:
		if not isinstance(empresa, str):
			continue
		limpia = empresa.strip()
		if limpia and limpia not in vistas:
			vistas.add(limpia)
			resultado.append(limpia)
	return resultado


def validar_empresas_para_perfil(perfil: str, empresas: Iterable[str] | None) -> list[str]:
	"""Valida y normaliza las empresas según el perfil elegido."""
	if not perfil_requiere_empresas(perfil):
		return []
	limpias = normalizar_empresas(empresas)
	if not limpias:
		raise ErrorUsuarioDespacho(MENSAJE_EMPRESA_OBLIGATORIA)
	return limpias


def validar_no_auto_perdida_admin(
	usuario_objetivo: str,
	usuario_actual: str,
	perfil_actual: str | None,
	nuevo_perfil: str,
) -> None:
	"""Impide que el usuario en sesión se quite a sí mismo el perfil Administración del despacho."""
	if usuario_objetivo == usuario_actual and perfil_actual == PERFIL_ADMIN and nuevo_perfil != PERFIL_ADMIN:
		raise ErrorUsuarioDespacho(MENSAJE_NO_AUTO_QUITAR_ADMIN)


def validar_no_auto_desactivacion(
	usuario_objetivo: str,
	usuario_actual: str,
	nuevo_enabled: bool,
) -> None:
	"""Impide que el usuario en sesión se desactive a sí mismo."""
	if usuario_objetivo == usuario_actual and not nuevo_enabled:
		raise ErrorUsuarioDespacho(MENSAJE_NO_AUTO_DESACTIVAR)


def validar_queda_otro_admin_activo(
	usuario_objetivo: str,
	admins_activos: Iterable[str],
	perdera_admin_o_activo: bool,
) -> None:
	"""Exige que permanezca al menos un usuario activo con Administración (sin contar Administrator)."""
	if not perdera_admin_o_activo:
		return
	conjunto = {u for u in admins_activos if isinstance(u, str) and u and u != "Administrator"}
	if usuario_objetivo in conjunto and len(conjunto - {usuario_objetivo}) == 0:
		raise ErrorUsuarioDespacho(MENSAJE_ULTIMO_ADMIN)


def planificar_permisos_empresa(
	perfil_nuevo: str,
	empresas_actuales: Iterable[str],
	empresas_nuevas: Iterable[str] | None,
) -> tuple[list[str], list[str]]:
	"""Calcula ``(a_crear, a_borrar)`` de ``User Permission`` de ``Company`` al cambiar perfil o empresas."""
	actuales = set(normalizar_empresas(empresas_actuales))
	if not perfil_requiere_empresas(perfil_nuevo):
		return [], sorted(actuales)

	validadas = set(validar_empresas_para_perfil(perfil_nuevo, empresas_nuevas))
	a_crear = sorted(validadas - actuales)
	a_borrar = sorted(actuales - validadas)
	return a_crear, a_borrar


def planificar_cambio_una_empresa(
	perfil: str,
	empresas_actuales: Iterable[str],
	company: str,
	asignar: bool,
) -> tuple[list[str], list[str]]:
	"""Calcula ``(a_crear, a_borrar)`` al marcar o desmarcar una empresa en la matriz."""
	if not perfil_requiere_empresas(perfil):
		raise ErrorUsuarioDespacho(MENSAJE_ADMIN_TODAS_EMPRESAS)
	empresa_limpia = company.strip() if isinstance(company, str) else ""
	if not empresa_limpia:
		raise ErrorUsuarioDespacho("Indique la empresa.")

	actuales = normalizar_empresas(empresas_actuales)
	if asignar:
		nuevas = [*actuales, empresa_limpia]
	else:
		nuevas = [e for e in actuales if e != empresa_limpia]

	return planificar_permisos_empresa(perfil, actuales, nuevas)


def roles_difieren(roles_actuales: Iterable[str], roles_esperados: Iterable[str]) -> bool:
	"""Indica si el conjunto actual de roles de un perfil difiere del definido por el despacho."""
	return set(roles_actuales) != set(roles_esperados)


def parsear_booleano(valor: Any) -> bool:
	"""Convierte un valor booleano explícito (bool, 0/1 o 'true'/'false'/'1'/'0') o lanza error."""
	if isinstance(valor, bool):
		return valor
	if isinstance(valor, int) and valor in (0, 1):
		return bool(valor)
	if isinstance(valor, str):
		limpio = valor.strip().lower()
		if limpio in ("1", "true"):
			return True
		if limpio in ("0", "false"):
			return False
	raise ErrorUsuarioDespacho("El valor booleano indicado no es válido.")
