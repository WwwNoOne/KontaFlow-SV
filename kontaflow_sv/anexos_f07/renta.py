"""Reglas puras de Renta para ventas en los anexos 1 y 2 del F-07 y definición del campo de empresa."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from kontaflow_sv.clasificacion.reglas import codigo_clasificacion
from kontaflow_sv.ingesta.dte_venta import TIPO_FEX
from kontaflow_sv.partida.venta import extraer_tipo_item_exportacion

CAMPO_RENTA_TIPO_INGRESO = "kf_renta_tipo_ingreso"

OPCIONES_TIPO_INGRESO_RENTA: tuple[str, ...] = (
	"",
	"1 - Profesiones, Artes y Oficios",
	"2 - Actividades de Servicios",
	"3 - Actividades Comerciales",
	"4 - Actividades Industriales",
	"5 - Actividades Agropecuarias",
	"6 - Utilidades y Dividendos",
	"7 - Exportaciones de bienes",
	"8 - Servicios Realizados en el Exterior y Utilizados en El Salvador",
	"9 - Exportaciones de servicios",
	"10 - Otras Rentas Gravables",
	"12 - Ingresos que ya fueron sujetos de retención en F910",
	"13 - Sujetos pasivos excluidos (art. 6 LISR) e ingresos que no constituyen hecho generador del ISR",
)

_OPCIONES_VALIDAS_RENTA: frozenset[str] = frozenset(OPCIONES_TIPO_INGRESO_RENTA[1:])

CODIGOS_TIPO_INGRESO_VALIDOS: frozenset[str] = frozenset(
	{"1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "12", "13"}
)

CODIGOS_TIPO_OPERACION_VENTA: frozenset[str] = frozenset({"1", "2", "3", "4", "12", "13"})

MENSAJE_EMPRESA_SIN_TIPO_INGRESO = (
	"Indique el tipo de ingreso de las ventas (Renta) en la configuración de la empresa."
)

CAMPOS_RENTA_EMPRESA: dict[str, list[dict[str, Any]]] = {
	"Company": [
		{
			"fieldname": CAMPO_RENTA_TIPO_INGRESO,
			"label": "Tipo de ingreso de las ventas (Renta)",
			"fieldtype": "Select",
			"options": "\n".join(OPCIONES_TIPO_INGRESO_RENTA),
			"insert_after": "kf_clasif_tipo_costo_gasto",
		},
	],
}


def codigo_tipo_ingreso_renta(valor: Any) -> str | None:
	"""Extrae y valida el código del catálogo de tipo de ingreso (Renta) o devuelve ``None``."""
	codigo = codigo_clasificacion(valor)
	if codigo in CODIGOS_TIPO_INGRESO_VALIDOS:
		return codigo
	return None


def validar_tipo_ingreso_empresa(valor: Any) -> list[str]:
	"""Valida ``kf_renta_tipo_ingreso`` en ``Company``; vacío es válido (sin valor por defecto)."""
	if valor is None:
		return []
	texto = valor.strip() if isinstance(valor, str) else ""
	if not texto:
		return []
	if texto not in _OPCIONES_VALIDAS_RENTA:
		return [
			f"Seleccione una opción válida para el tipo de ingreso de las ventas (Renta); se indicó «{texto}»."
		]
	return []


def tipo_operacion_venta(
	tipo_dte: str,
	gravada_neta: Decimal,
	exenta_neta: Decimal,
	no_suj_neta: Decimal,
) -> str:
	"""Determina el código de tipo de operación (Renta) de una venta según sus importes netos.

	- FEX (11) → ``1``.
	- Solo gravada → ``1``.
	- Solo exenta y/o no sujeta → ``2``.
	- Gravada y además exenta o no sujeta → ``4``.
	"""
	if tipo_dte == TIPO_FEX:
		return "1"
	tiene_gravada = gravada_neta > 0
	tiene_exenta_o_no_suj = (exenta_neta > 0) or (no_suj_neta > 0)
	if tiene_gravada and tiene_exenta_o_no_suj:
		return "4"
	if tiene_exenta_o_no_suj:
		return "2"
	return "1"


def tipo_ingreso_venta(
	tipo_dte: str,
	tipo_ingreso_empresa: str | None,
	*,
	tipo_item_expor: int | None = None,
	dte_original: str | dict[str, Any] | None = None,
	numero_control: str = "",
) -> tuple[str | None, str | None, str | None]:
	"""Determina el código de tipo de ingreso (Renta) para un DTE de venta.

	Devuelve ``(codigo, mensaje_error, mensaje_aviso)``.
	"""
	if tipo_dte == TIPO_FEX:
		tipo_expor = (
			tipo_item_expor if tipo_item_expor is not None else extraer_tipo_item_exportacion(dte_original)
		)
		if tipo_expor == 1:
			return "7", None, None
		if tipo_expor == 2:
			return "9", None, None
		if tipo_expor == 3:
			aviso = (
				f"La exportación {numero_control} incluye bienes y servicios; "
				"se informa como exportación de bienes."
			)
			return "7", None, aviso
		return (
			None,
			f"La exportación {numero_control} no indica si vende bienes o servicios.",
			None,
		)

	codigo = codigo_tipo_ingreso_renta(tipo_ingreso_empresa)
	if not codigo:
		return None, MENSAJE_EMPRESA_SIN_TIPO_INGRESO, None
	return codigo, None, None
