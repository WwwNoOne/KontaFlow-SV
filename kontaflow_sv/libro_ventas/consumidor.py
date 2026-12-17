"""Reglas puras del Libro de Ventas a Consumidor Final (tipos 01 y 11), agrupado por día."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from kontaflow_sv.ingesta.dte_venta import ADVERTENCIA_VENTA_TERCERO, TIPO_FE, TIPO_FEX
from kontaflow_sv.libro_compras.signos import importes_netos
from kontaflow_sv.libro_ventas._comun import (
	CERO,
	clave_fecha_iso,
	extraer_importes,
	formatear_fecha_dmy,
	observacion_fuera_de_periodo,
)
from kontaflow_sv.libro_ventas.signos import aplicar_signo_venta

TIPOS_CONSUMIDOR: tuple[str, ...] = (TIPO_FE, TIPO_FEX)

CODIGO_CAJA_IRREGULAR = "—"

CAMPOS_IMPORTES_CONSUMIDOR: tuple[str, ...] = (
	"total_no_suj",
	"total_exenta",
	"total_gravada",
	"descu_no_suj",
	"descu_exenta",
	"descu_gravada",
	"iva",
	"iva_retenido",
	"monto_total_operacion",
)

COLUMNAS_MONETARIAS_CONSUMIDOR: tuple[str, ...] = (
	"ventas_no_sujetas",
	"ventas_exentas",
	"ventas_gravadas",
	"exportaciones",
	"total_ventas_propias",
	"ventas_terceros",
)


def parsear_numero_control(numero_control: str | None) -> tuple[str, int] | None:
	"""Extrae ``(codigo_estable_pv, correlativo_numerico)`` o ``None`` si es irregular."""
	if not isinstance(numero_control, str):
		return None
	partes = numero_control.strip().split("-")
	if len(partes) != 4:
		return None
	codigo_caja = partes[2].strip()
	correlativo_txt = partes[3].strip()
	if (
		not codigo_caja
		or not correlativo_txt
		or not (correlativo_txt.isascii() and correlativo_txt.isdigit())
	):
		return None
	return codigo_caja, int(correlativo_txt)


def _tiene_venta_a_terceros(advertencias: str | list[str] | None) -> bool:
	if not advertencias:
		return False
	if isinstance(advertencias, str):
		lineas = advertencias.splitlines()
	else:
		lineas = list(advertencias)
	return any(ADVERTENCIA_VENTA_TERCERO in linea for linea in lineas)


def construir_libro_consumidor(
	registros: Iterable[dict],
	importes: dict[str, dict[str, Decimal]] | None = None,
) -> dict:
	"""Agrupa los DTE 01 y 11 por día, tipo y código de establecimiento/punto de venta.

	Función pura: no accede a la base de datos. Si ``importes`` es ``None``, toma los importes
	directamente de cada diccionario en ``registros``.
	"""
	grupos: dict[tuple, dict] = {}
	irregulares = 0
	con_venta_terceros = 0
	iva_01 = CERO
	iva_retenido_01 = CERO

	for idx, r in enumerate(registros):
		tipo = r.get("tipo_dte")
		if tipo not in TIPOS_CONSUMIDOR:
			continue

		if _tiene_venta_a_terceros(r.get("advertencias")):
			con_venta_terceros += 1

		fecha_raw = r.get("fecha_emision")
		fecha_iso = clave_fecha_iso(fecha_raw)
		numero_control = (r.get("numero_control") or "").strip()
		parseado = parsear_numero_control(numero_control)

		if parseado is not None:
			codigo_caja, correlativo_num = parseado
			clave = (fecha_iso, tipo, 0, codigo_caja, "")
		else:
			irregulares += 1
			codigo_caja = CODIGO_CAJA_IRREGULAR
			correlativo_num = None
			clave = (fecha_iso, tipo, 1, numero_control, f"{idx:09d}")

		brutos = extraer_importes(r, CAMPOS_IMPORTES_CONSUMIDOR, importes)
		montos = aplicar_signo_venta(tipo, importes_netos(brutos))

		if tipo == TIPO_FE:
			no_suj = montos["total_no_suj"]
			exenta = montos["total_exenta"]
			gravada = montos["total_gravada"]
			exportaciones = CERO
			iva_01 += montos["iva"]
			iva_retenido_01 += montos["iva_retenido"]
		else:
			no_suj = CERO
			exenta = CERO
			gravada = CERO
			exportaciones = montos["monto_total_operacion"]

		fuera = 1 if r.get("fuera_de_periodo") else 0

		grupo = grupos.get(clave)
		if grupo is None:
			grupo = {
				"fecha_raw": fecha_raw,
				"fecha": formatear_fecha_dmy(fecha_raw),
				"tipo_dte": tipo,
				"caja_sistema": codigo_caja,
				"min_correlativo": correlativo_num,
				"max_correlativo": correlativo_num,
				"del_no": numero_control,
				"al_no": numero_control,
				"cantidad_documentos": 0,
				"ventas_no_sujetas": CERO,
				"ventas_exentas": CERO,
				"ventas_gravadas": CERO,
				"exportaciones": CERO,
				"ventas_terceros": CERO,
				"fuera_de_periodo": 0,
			}
			grupos[clave] = grupo
		elif correlativo_num is not None:
			if grupo["min_correlativo"] is None or correlativo_num < grupo["min_correlativo"]:
				grupo["min_correlativo"] = correlativo_num
				grupo["del_no"] = numero_control
			if grupo["max_correlativo"] is None or correlativo_num > grupo["max_correlativo"]:
				grupo["max_correlativo"] = correlativo_num
				grupo["al_no"] = numero_control

		grupo["cantidad_documentos"] += 1
		grupo["ventas_no_sujetas"] += no_suj
		grupo["ventas_exentas"] += exenta
		grupo["ventas_gravadas"] += gravada
		grupo["exportaciones"] += exportaciones
		if fuera:
			grupo["fuera_de_periodo"] = 1

	filas: list[dict] = []
	totales: dict[str, int | Decimal] = {
		"cantidad_documentos": 0,
		**dict.fromkeys(COLUMNAS_MONETARIAS_CONSUMIDOR, CERO),
	}

	for clave in sorted(grupos):
		g = grupos[clave]
		total_propias = (
			g["ventas_no_sujetas"] + g["ventas_exentas"] + g["ventas_gravadas"] + g["exportaciones"]
		)
		fila = {
			"fecha": g["fecha"],
			"tipo_dte": g["tipo_dte"],
			"del_no": g["del_no"],
			"al_no": g["al_no"],
			"caja_sistema": g["caja_sistema"],
			"cantidad_documentos": g["cantidad_documentos"],
			"ventas_no_sujetas": g["ventas_no_sujetas"],
			"ventas_exentas": g["ventas_exentas"],
			"ventas_gravadas": g["ventas_gravadas"],
			"exportaciones": g["exportaciones"],
			"total_ventas_propias": total_propias,
			"ventas_terceros": g["ventas_terceros"],
			"fuera_de_periodo": g["fuera_de_periodo"],
			"observacion": observacion_fuera_de_periodo(g["fecha_raw"], g["fuera_de_periodo"]),
		}
		totales["cantidad_documentos"] += fila["cantidad_documentos"]
		for col in COLUMNAS_MONETARIAS_CONSUMIDOR:
			totales[col] += fila[col]
		filas.append(fila)

	avisos: list[str] = []
	if irregulares == 1:
		avisos.append("1 documento tiene un número de control irregular y se muestra en su propia fila.")
	elif irregulares > 1:
		avisos.append(
			f"{irregulares} documentos tienen un número de control irregular y se muestran en su propia fila."
		)
	if con_venta_terceros == 1:
		avisos.append("1 documento trae venta a cuenta de terceros; revíselo.")
	elif con_venta_terceros > 1:
		avisos.append(f"{con_venta_terceros} documentos traen venta a cuenta de terceros; revíselos.")

	return {
		"filas": filas,
		"totales": totales,
		"iva_01": iva_01,
		"iva_retenido_01": iva_retenido_01,
		"avisos": avisos,
		"irregulares": irregulares,
		"con_venta_terceros": con_venta_terceros,
	}
