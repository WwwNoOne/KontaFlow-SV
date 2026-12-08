"""Reglas puras de períodos contables por empresa y mes (sin acceso a base de datos)."""

from __future__ import annotations

import calendar
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from kontaflow_sv.libro_compras.signos import aplicar_signo, importes_netos

ESTADO_ABIERTO = "Abierto"
ESTADO_EN_REVISION = "En revisión"
ESTADO_DECLARADO = "Declarado"
ESTADO_CERRADO = "Cerrado"

ESTADOS_VALIDOS: tuple[str, ...] = (
	ESTADO_ABIERTO,
	ESTADO_EN_REVISION,
	ESTADO_DECLARADO,
	ESTADO_CERRADO,
)
ESTADOS_ADMITEN_DTE: frozenset[str] = frozenset({ESTADO_ABIERTO, ESTADO_EN_REVISION})
ESTADOS_BLOQUEAN_DTE: frozenset[str] = frozenset({ESTADO_DECLARADO, ESTADO_CERRADO})

ROLES_REVISION: frozenset[str] = frozenset({"Accounts User", "Accounts Manager", "System Manager"})
ROLES_GESTION: frozenset[str] = frozenset({"Accounts Manager", "System Manager"})

MESES_ES: tuple[str, ...] = (
	"Enero",
	"Febrero",
	"Marzo",
	"Abril",
	"Mayo",
	"Junio",
	"Julio",
	"Agosto",
	"Septiembre",
	"Octubre",
	"Noviembre",
	"Diciembre",
)

CAMPOS_IMPORTES_CONGELADOS: tuple[str, ...] = (
	"total_gravada",
	"descu_gravada",
	"total_exenta",
	"descu_exenta",
	"total_no_suj",
	"descu_no_suj",
	"iva",
	"iva_percibido",
	"iva_retenido",
	"monto_total_operacion",
)

_CERO = Decimal("0.00")


class ErrorTransicion(ValueError):
	"""La transición o regla de período solicitada no es válida."""


class ErrorPermisoTransicion(PermissionError):
	"""El rol del usuario no tiene permiso para ejecutar la transición solicitada."""


@dataclass(frozen=True)
class ReglaTransicion:
	roles: frozenset[str]
	requiere_mes_terminado: bool = False
	requiere_motivo: bool = False


TRANSICIONES: dict[tuple[str, str], ReglaTransicion] = {
	(ESTADO_ABIERTO, ESTADO_EN_REVISION): ReglaTransicion(roles=ROLES_REVISION),
	(ESTADO_EN_REVISION, ESTADO_ABIERTO): ReglaTransicion(roles=ROLES_REVISION),
	(ESTADO_EN_REVISION, ESTADO_DECLARADO): ReglaTransicion(
		roles=ROLES_GESTION,
		requiere_mes_terminado=True,
	),
	(ESTADO_DECLARADO, ESTADO_CERRADO): ReglaTransicion(
		roles=ROLES_GESTION,
		requiere_mes_terminado=True,
	),
	(ESTADO_DECLARADO, ESTADO_EN_REVISION): ReglaTransicion(
		roles=ROLES_GESTION,
		requiere_motivo=True,
	),
	(ESTADO_CERRADO, ESTADO_EN_REVISION): ReglaTransicion(
		roles=ROLES_GESTION,
		requiere_motivo=True,
	),
}


def validar_anio_mes(anio: int | str, mes: int | str) -> tuple[int, int]:
	"""Valida y normaliza ``(anio, mes)`` como enteros dentro de rango."""
	if isinstance(anio, bool) or isinstance(mes, bool):
		raise ErrorTransicion("Indique un año y un mes válidos.")
	try:
		anio_int = int(anio)
		mes_int = int(mes)
	except (TypeError, ValueError) as exc:
		raise ErrorTransicion("Indique un año y un mes válidos.") from exc
	if not 1900 <= anio_int <= 9999:
		raise ErrorTransicion("El año indicado está fuera del rango admitido.")
	if not 1 <= mes_int <= 12:
		raise ErrorTransicion("El mes debe estar entre 1 y 12.")
	return anio_int, mes_int


def fechas_y_titulo_del_mes(anio: int | str, mes: int | str) -> tuple[date, date, str]:
	"""Devuelve ``(fecha_inicio, fecha_fin, titulo)`` en español para ``(anio, mes)``."""
	anio_int, mes_int = validar_anio_mes(anio, mes)
	ultimo_dia = calendar.monthrange(anio_int, mes_int)[1]
	fecha_inicio = date(anio_int, mes_int, 1)
	fecha_fin = date(anio_int, mes_int, ultimo_dia)
	titulo = f"{MESES_ES[mes_int - 1]} {anio_int}"
	return fecha_inicio, fecha_fin, titulo


def nombre_periodo(abreviatura: str, anio: int | str, mes: int | str) -> str:
	"""Identificador único ``<abreviatura>-<AAAA>-<MM>`` del período."""
	anio_int, mes_int = validar_anio_mes(anio, mes)
	return f"{abreviatura}-{anio_int:04d}-{mes_int:02d}"


def nombre_periodo_erpnext(anio: int | str, mes: int | str) -> str:
	"""``period_name`` del ``Accounting Period`` que KontaFlow administra en ERPNext."""
	anio_int, mes_int = validar_anio_mes(anio, mes)
	return f"KontaFlow {anio_int:04d}-{mes_int:02d}"


def mes_terminado(anio: int | str, mes: int | str, hoy: date) -> bool:
	"""``True`` solo si el último día del mes ya pasó respecto a ``hoy``."""
	_, fecha_fin, _ = fechas_y_titulo_del_mes(anio, mes)
	return hoy > fecha_fin


def es_reapertura(estado_actual: str, nuevo_estado: str) -> bool:
	"""Indica si la transición corresponde a reabrir un período declarado o cerrado."""
	return estado_actual in (ESTADO_DECLARADO, ESTADO_CERRADO) and nuevo_estado == ESTADO_EN_REVISION


def validar_transicion(
	estado_actual: str,
	nuevo_estado: str,
	roles_usuario: Collection[str],
	*,
	es_admin: bool = False,
	anio: int,
	mes: int,
	hoy: date,
	motivo: str = "",
) -> str:
	"""Valida una transición de estado y devuelve el motivo limpio.

	Lanza ``ErrorTransicion`` si la transición no existe, el mes no ha terminado o falta motivo;
	lanza ``ErrorPermisoTransicion`` si el usuario no tiene un rol autorizado.
	"""
	regla = TRANSICIONES.get((estado_actual, nuevo_estado))
	if regla is None:
		raise ErrorTransicion(f"No puede cambiar el período del estado «{estado_actual}» a «{nuevo_estado}».")

	if not es_admin and not (regla.roles & set(roles_usuario)):
		raise ErrorPermisoTransicion(
			f"Su rol no tiene permiso para cambiar el período de «{estado_actual}» a «{nuevo_estado}»."
		)

	if regla.requiere_mes_terminado and not mes_terminado(anio, mes, hoy):
		raise ErrorTransicion(f"No puede pasar a «{nuevo_estado}» un período cuyo mes aún no ha terminado.")

	motivo_limpio = motivo.strip() if isinstance(motivo, str) else ""
	if regla.requiere_motivo and not motivo_limpio:
		raise ErrorTransicion("Debe indicar un motivo para reabrir el período.")

	return motivo_limpio


def resolver_periodo_para_fecha(
	fecha_emision: date | str,
	obtener_estado: Callable[[int, int], str | None],
	*,
	max_meses: int = 240,
) -> tuple[int, int, bool]:
	"""Determina ``(anio, mes, fuera_de_periodo)`` para un DTE emitido en ``fecha_emision``.

	Por defecto corresponde al mes de emisión. Si ese período está ``Declarado`` o ``Cerrado``,
	avanza mes a mes hasta el primero que no exista o esté en ``Abierto`` / ``En revisión``
	y marca ``fuera_de_periodo = True``.
	"""
	if isinstance(fecha_emision, str):
		fecha = date.fromisoformat(fecha_emision)
	elif isinstance(fecha_emision, date):
		fecha = fecha_emision
	else:
		raise ErrorTransicion("La fecha de emisión no es válida.")

	anio, mes = fecha.year, fecha.month
	for _ in range(max_meses):
		estado = obtener_estado(anio, mes)
		if estado is None or estado in ESTADOS_ADMITEN_DTE:
			return anio, mes, (anio, mes) != (fecha.year, fecha.month)
		if mes == 12:
			anio, mes = anio + 1, 1
		else:
			mes += 1

	raise ErrorTransicion("No se encontró un período disponible para asignar el documento.")


def calcular_totales_dte(filas: Iterable[dict]) -> dict[str, int | Decimal]:
	"""Calcula los totales congelados del período aplicando ``importes_netos`` y ``aplicar_signo``."""
	cantidad = 0
	totales = {
		"total_gravado": _CERO,
		"total_exento": _CERO,
		"total_no_sujeto": _CERO,
		"iva_credito": _CERO,
		"iva_percibido": _CERO,
		"iva_retenido": _CERO,
		"monto_total_operacion": _CERO,
	}
	for fila in filas:
		cantidad += 1
		brutos = {campo: Decimal(str(fila.get(campo) or "0")) for campo in CAMPOS_IMPORTES_CONGELADOS}
		montos = aplicar_signo(fila.get("tipo_dte"), importes_netos(brutos))
		totales["total_gravado"] += montos["total_gravada"]
		totales["total_exento"] += montos["total_exenta"]
		totales["total_no_sujeto"] += montos["total_no_suj"]
		totales["iva_credito"] += montos["iva"]
		totales["iva_percibido"] += montos["iva_percibido"]
		totales["iva_retenido"] += montos["iva_retenido"]
		totales["monto_total_operacion"] += montos["monto_total_operacion"]
	return {"cantidad_dte": cantidad, **totales}
