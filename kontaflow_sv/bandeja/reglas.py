"""Reglas puras de la bandeja de DTE de compra (sin acceso a base de datos)."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date

from kontaflow_sv.periodo.reglas import ESTADOS_ADMITEN_DTE, ESTADOS_BLOQUEAN_DTE, validar_anio_mes
from kontaflow_sv.usuarios.reglas import ROL_AUXILIAR

ESTADO_RECIBIDO = "Recibido"
ESTADO_EN_REVISION = "En revisión"
ESTADO_APROBADO = "Aprobado"
ESTADO_CONTABILIZADO = "Contabilizado"
ESTADO_DESCARTADO = "Descartado"

ESTADOS_VALIDOS: tuple[str, ...] = (
	ESTADO_RECIBIDO,
	ESTADO_EN_REVISION,
	ESTADO_APROBADO,
	ESTADO_CONTABILIZADO,
	ESTADO_DESCARTADO,
)

ESTADOS_POR_REVISAR: frozenset[str] = frozenset({ESTADO_RECIBIDO, ESTADO_EN_REVISION})
ESTADOS_DTE_TRASLADABLES: frozenset[str] = frozenset({ESTADO_RECIBIDO, ESTADO_EN_REVISION})

ACCION_CAMBIO_ESTADO = "Cambio de estado"
ACCION_DESCARTE = "Descarte"
ACCION_RESTAURACION = "Restauración"
ACCION_CAMBIO_PERIODO = "Cambio de período"
ACCION_CLASIFICACION = "Clasificación"
ACCION_FACTURA_CREADA = "Factura creada"
ACCION_CONTABILIZACION = "Contabilización"
ACCION_FACTURA_CANCELADA = "Factura cancelada"
ACCION_FACTURA_ELIMINADA = "Factura eliminada"
ACCION_DEVOLUCION_MARCADA = "Devolución marcada"
ACCION_DEVOLUCION_DESMARCADA = "Devolución desmarcada"

ROLES_REVISION: frozenset[str] = frozenset(
	{ROL_AUXILIAR, "Accounts User", "Accounts Manager", "System Manager"}
)
ROLES_CONTABILIZACION: frozenset[str] = frozenset({"Accounts User", "Accounts Manager", "System Manager"})
ROLES_GESTION: frozenset[str] = frozenset({"Accounts Manager", "System Manager"})

# Plazo máximo en meses desde el mes de emisión; debe confirmarlo el auditor (art. 64 de la Ley de IVA).
PLAZO_MESES_TRASLADO = 3

MENSAJE_CONFLICTO_CONCURRENTE = (
	"Otro usuario modificó el período o sus DTE mientras se procesaba. Intente de nuevo."
)


class ErrorTransicionDTE(ValueError):
	"""La transición de estado o el traslado de período solicitado no es válido."""


class ErrorPermisoDTE(PermissionError):
	"""El rol del usuario no tiene permiso para ejecutar la acción solicitada sobre el DTE."""


@dataclass(frozen=True)
class ReglaTransicionDTE:
	roles: frozenset[str]
	accion: str
	requiere_motivo: bool = False


TRANSICIONES: dict[tuple[str, str], ReglaTransicionDTE] = {
	(ESTADO_RECIBIDO, ESTADO_EN_REVISION): ReglaTransicionDTE(
		roles=ROLES_REVISION,
		accion=ACCION_CAMBIO_ESTADO,
	),
	(ESTADO_EN_REVISION, ESTADO_RECIBIDO): ReglaTransicionDTE(
		roles=ROLES_REVISION,
		accion=ACCION_CAMBIO_ESTADO,
	),
	(ESTADO_RECIBIDO, ESTADO_DESCARTADO): ReglaTransicionDTE(
		roles=ROLES_GESTION,
		accion=ACCION_DESCARTE,
		requiere_motivo=True,
	),
	(ESTADO_EN_REVISION, ESTADO_DESCARTADO): ReglaTransicionDTE(
		roles=ROLES_GESTION,
		accion=ACCION_DESCARTE,
		requiere_motivo=True,
	),
	(ESTADO_DESCARTADO, ESTADO_RECIBIDO): ReglaTransicionDTE(
		roles=ROLES_GESTION,
		accion=ACCION_RESTAURACION,
		requiere_motivo=True,
	),
}


def _etiqueta_periodo(nombre_periodo: str, titulo_periodo: str | None = None) -> str:
	if titulo_periodo:
		return f"{titulo_periodo} ({nombre_periodo})"
	return nombre_periodo


def _extraer_anio_mes_emision(fecha_emision: date | str) -> tuple[int, int]:
	if isinstance(fecha_emision, str):
		try:
			fecha = date.fromisoformat(fecha_emision)
		except ValueError as exc:
			raise ErrorTransicionDTE("La fecha de emisión del DTE no es válida.") from exc
	elif isinstance(fecha_emision, date):
		fecha = fecha_emision
	else:
		raise ErrorTransicionDTE("La fecha de emisión del DTE no es válida.")
	return fecha.year, fecha.month


def validar_periodo_editable(
	nombre_periodo: str, estado_periodo: str, titulo_periodo: str | None = None
) -> None:
	"""Rechaza cualquier cambio sobre un DTE si su período está ``Declarado`` o ``Cerrado``."""
	if estado_periodo in ESTADOS_BLOQUEAN_DTE:
		etiqueta = _etiqueta_periodo(nombre_periodo, titulo_periodo)
		raise ErrorTransicionDTE(
			f"No puede modificar este DTE porque el período {etiqueta} está en estado «{estado_periodo}»."
		)


def validar_transicion_dte(
	estado_actual: str,
	nuevo_estado: str,
	roles_usuario: Collection[str],
	*,
	es_admin: bool = False,
	motivo: str = "",
) -> tuple[str, str]:
	"""Valida una transición de estado del DTE y devuelve ``(accion, motivo_limpio)``.

	Lanza ``ErrorTransicionDTE`` si la transición no existe (incluidos ``Aprobado`` y
	``Contabilizado``) o si falta el motivo obligatorio; lanza ``ErrorPermisoDTE`` si el
	usuario no tiene un rol autorizado.
	"""
	regla = TRANSICIONES.get((estado_actual, nuevo_estado))
	if regla is None:
		raise ErrorTransicionDTE(f"No puede cambiar el DTE del estado «{estado_actual}» a «{nuevo_estado}».")

	if not es_admin and not (regla.roles & set(roles_usuario)):
		raise ErrorPermisoDTE(
			f"Su rol no tiene permiso para cambiar el DTE de «{estado_actual}» a «{nuevo_estado}»."
		)

	motivo_limpio = motivo.strip() if isinstance(motivo, str) else ""
	if regla.requiere_motivo and not motivo_limpio:
		if regla.accion == ACCION_DESCARTE:
			raise ErrorTransicionDTE("Debe indicar un motivo para descartar el DTE.")
		raise ErrorTransicionDTE("Debe indicar un motivo para restaurar el DTE.")

	return regla.accion, motivo_limpio


def diferencia_meses(fecha_emision: date | str, anio_destino: int | str, mes_destino: int | str) -> int:
	"""Cantidad de meses entre el mes de emisión del DTE y ``(anio_destino, mes_destino)``."""
	anio_emi, mes_emi = _extraer_anio_mes_emision(fecha_emision)
	anio_dest, mes_dest = validar_anio_mes(anio_destino, mes_destino)
	return (anio_dest - anio_emi) * 12 + (mes_dest - mes_emi)


def en_plazo_traslado(fecha_emision: date | str, anio_destino: int | str, mes_destino: int | str) -> bool:
	"""``True`` si el mes destino cae entre el mes de emisión y ``PLAZO_MESES_TRASLADO`` meses después."""
	meses = diferencia_meses(fecha_emision, anio_destino, mes_destino)
	return 0 <= meses <= PLAZO_MESES_TRASLADO


def es_fuera_de_periodo(fecha_emision: date | str, anio_destino: int | str, mes_destino: int | str) -> bool:
	"""``True`` si el período destino no corresponde al mes de emisión del DTE."""
	return diferencia_meses(fecha_emision, anio_destino, mes_destino) != 0


def validar_traslado_periodo(
	*,
	estado_dte: str,
	fecha_emision: date | str,
	periodo_actual: str,
	estado_periodo_actual: str,
	titulo_periodo_actual: str | None = None,
	periodo_destino: str,
	estado_periodo_destino: str,
	titulo_periodo_destino: str | None = None,
	anio_destino: int | str,
	mes_destino: int | str,
	roles_usuario: Collection[str],
	es_admin: bool = False,
	motivo: str = "",
) -> tuple[str, bool]:
	"""Valida las reglas puras del traslado de período y devuelve ``(motivo_limpio, fuera_de_periodo)``."""
	if not es_admin and not (ROLES_CONTABILIZACION & set(roles_usuario)):
		raise ErrorPermisoDTE("Su rol no tiene permiso para trasladar el DTE de período.")

	if estado_dte not in ESTADOS_DTE_TRASLADABLES:
		raise ErrorTransicionDTE(
			f"No puede trasladar de período un DTE en estado «{estado_dte}»; "
			"solo se admiten DTE en «Recibido» o «En revisión»."
		)

	validar_periodo_editable(periodo_actual, estado_periodo_actual, titulo_periodo_actual)

	if periodo_destino == periodo_actual:
		raise ErrorTransicionDTE("El período destino debe ser distinto del período actual del DTE.")

	if estado_periodo_destino not in ESTADOS_ADMITEN_DTE:
		etiqueta_dest = _etiqueta_periodo(periodo_destino, titulo_periodo_destino)
		raise ErrorTransicionDTE(
			f"No puede trasladar el DTE al período {etiqueta_dest} porque está en estado «{estado_periodo_destino}»."
		)

	motivo_limpio = motivo.strip() if isinstance(motivo, str) else ""
	if not motivo_limpio:
		raise ErrorTransicionDTE("Debe indicar un motivo para trasladar el DTE de período.")

	meses = diferencia_meses(fecha_emision, anio_destino, mes_destino)
	if meses < 0:
		raise ErrorTransicionDTE("No puede trasladar el DTE a un período anterior a su mes de emisión.")
	if meses > PLAZO_MESES_TRASLADO:
		raise ErrorTransicionDTE(
			f"No puede trasladar el DTE a un período posterior a {PLAZO_MESES_TRASLADO} meses desde su mes de emisión."
		)

	return motivo_limpio, meses != 0


def validar_marca_devolucion_venta(
	*,
	tipo_dte: str,
	lleva_inventario: bool,
	estado_dte: str,
	roles_usuario: Collection[str],
	es_admin: bool = False,
	periodo_actual: str | None = None,
	estado_periodo_actual: str | None = None,
	titulo_periodo_actual: str | None = None,
	nuevo_valor: bool = True,
) -> str:
	"""Valida las reglas puras para marcar o desmarcar la devolución de producto en un DTE de venta."""
	if not es_admin and not (ROLES_REVISION & set(roles_usuario)):
		raise ErrorPermisoDTE(
			"Su rol no tiene permiso para cambiar la marca de devolución de producto del DTE."
		)

	if tipo_dte != "05":
		raise ErrorTransicionDTE(
			"Solo las notas de crédito (tipo 05) admiten la marca de devolución de producto."
		)

	if not lleva_inventario:
		raise ErrorTransicionDTE(
			"La empresa no lleva inventario: no aplica la marca de devolución de producto."
		)

	if estado_dte not in ESTADOS_POR_REVISAR:
		raise ErrorTransicionDTE(
			f"No puede cambiar la devolución de producto de un DTE en estado «{estado_dte}»; "
			"solo se admiten DTE en «Recibido» o «En revisión»."
		)

	if periodo_actual and estado_periodo_actual:
		validar_periodo_editable(periodo_actual, estado_periodo_actual, titulo_periodo_actual)

	return ACCION_DEVOLUCION_MARCADA if nuevo_valor else ACCION_DEVOLUCION_DESMARCADA
