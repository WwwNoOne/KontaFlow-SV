"""Reglas puras del Libro de Ventas a Contribuyentes (tipos 03, 05 y 06) y del Resumen de operaciones."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from kontaflow_sv.ingesta.dte_compra import digitos
from kontaflow_sv.ingesta.dte_venta import TIPO_CCF, TIPO_NC, TIPO_ND
from kontaflow_sv.libro_compras.signos import importes_netos
from kontaflow_sv.libro_ventas._comun import (
	CERO,
	clave_fecha_iso,
	clave_hora_hms,
	extraer_importes,
	formatear_fecha_dmy,
	observacion_fuera_de_periodo,
)
from kontaflow_sv.libro_ventas.signos import aplicar_signo_venta

TIPOS_CONTRIBUYENTES: tuple[str, ...] = (TIPO_CCF, TIPO_NC, TIPO_ND)

CAMPOS_IMPORTES_CONTRIBUYENTES: tuple[str, ...] = (
	"total_no_suj",
	"total_exenta",
	"total_gravada",
	"descu_no_suj",
	"descu_exenta",
	"descu_gravada",
	"iva",
	"iva_retenido",
	"iva_percibido",
)

COLUMNAS_MONETARIAS_CONTRIBUYENTES: tuple[str, ...] = (
	"ventas_no_sujetas",
	"ventas_exentas",
	"ventas_gravadas",
	"total_ventas",
	"debito_fiscal",
	"subtotal",
	"iva_retenido",
	"iva_percibido",
	"monto_total",
)


def _separar_dui_nit(tipo_documento: str | None, documento: str | None) -> tuple[str, str]:
	"""Clasifica ``receptor_documento`` en ``(dui, nit)`` según tipo 13 o longitud de 9 dígitos."""
	doc = (documento or "").strip()
	if not doc:
		return "", ""
	tipo = (tipo_documento or "").strip()
	if tipo == "13" or len(digitos(doc)) == 9:
		return doc, ""
	return "", doc


def construir_libro_contribuyentes(
	registros: Iterable[dict],
	importes: dict[str, dict[str, Decimal]] | None = None,
) -> dict:
	"""Construye las filas ordenadas y totales del Libro de Ventas a Contribuyentes (03, 05 y 06).

	Función pura: no accede a la base de datos. Si ``importes`` es ``None``, toma los importes
	directamente de cada diccionario en ``registros``.
	"""
	filtrados = [r for r in registros if r.get("tipo_dte") in TIPOS_CONTRIBUYENTES]
	ordenados = sorted(
		filtrados,
		key=lambda r: (
			clave_fecha_iso(r.get("fecha_emision")),
			clave_hora_hms(r.get("hora_emision")),
			r.get("numero_control") or "",
			r.get("name") or "",
		),
	)

	filas: list[dict] = []
	totales: dict[str, Decimal] = dict.fromkeys(COLUMNAS_MONETARIAS_CONTRIBUYENTES, CERO)

	for correlativo, r in enumerate(ordenados, start=1):
		brutos = extraer_importes(r, CAMPOS_IMPORTES_CONTRIBUYENTES, importes)
		montos = aplicar_signo_venta(r["tipo_dte"], importes_netos(brutos))

		ventas_no_sujetas = montos["total_no_suj"]
		ventas_exentas = montos["total_exenta"]
		ventas_gravadas = montos["total_gravada"]
		total_ventas = ventas_no_sujetas + ventas_exentas + ventas_gravadas
		debito_fiscal = montos["iva"]
		subtotal = total_ventas + debito_fiscal
		iva_retenido = montos["iva_retenido"]
		iva_percibido = montos["iva_percibido"]
		monto_total = subtotal - iva_retenido + iva_percibido

		dui, nit = _separar_dui_nit(r.get("receptor_tipo_documento"), r.get("receptor_documento"))
		fuera = 1 if r.get("fuera_de_periodo") else 0

		fila = {
			"name": r.get("name") or "",
			"tipo_dte": r["tipo_dte"],
			"correlativo": correlativo,
			"fecha_emision": formatear_fecha_dmy(r.get("fecha_emision")),
			"codigo_generacion": r.get("codigo_generacion") or "",
			"sello_recibido": r.get("sello_recibido") or "",
			"numero_control": r.get("numero_control") or "",
			"receptor_nrc": r.get("receptor_nrc") or "",
			"receptor_nombre": r.get("receptor_nombre") or "",
			"dui": dui,
			"nit": nit,
			"ventas_no_sujetas": ventas_no_sujetas,
			"ventas_exentas": ventas_exentas,
			"ventas_gravadas": ventas_gravadas,
			"total_ventas": total_ventas,
			"debito_fiscal": debito_fiscal,
			"subtotal": subtotal,
			"iva_retenido": iva_retenido,
			"iva_percibido": iva_percibido,
			"monto_total": monto_total,
			"fuera_de_periodo": fuera,
			"observacion": observacion_fuera_de_periodo(r.get("fecha_emision"), fuera),
		}
		for col in COLUMNAS_MONETARIAS_CONTRIBUYENTES:
			totales[col] += fila[col]
		filas.append(fila)

	return {"filas": filas, "totales": totales}


def construir_resumen_operaciones(
	totales_contribuyentes: dict[str, Decimal],
	totales_consumidor: dict[str, Decimal],
	*,
	iva_consumidor: Decimal,
	iva_retenido_consumidor: Decimal,
) -> list[dict]:
	"""Construye las 9 filas del Resumen de operaciones a partir de ambos libros del mismo período y modo.

	El IVA de los 01 (``iva_consumidor``) se toma del campo ``iva`` de los DTE, nunca recalculado
	dividiendo entre 1.13; el valor neto gravado a consumidores es la diferencia.
	"""
	grav_contrib = totales_contribuyentes.get("ventas_gravadas", CERO)
	deb_contrib = totales_contribuyentes.get("debito_fiscal", CERO)
	ret_contrib = totales_contribuyentes.get("iva_retenido", CERO)
	perc_contrib = totales_contribuyentes.get("iva_percibido", CERO)

	grav_cons_con_iva = totales_consumidor.get("ventas_gravadas", CERO)
	grav_cons_neto = grav_cons_con_iva - iva_consumidor

	tot_grav_neto = grav_contrib + grav_cons_neto
	tot_debito = deb_contrib + iva_consumidor
	tot_retenido = ret_contrib + iva_retenido_consumidor
	tot_percibido = perc_contrib

	ex_contrib = totales_contribuyentes.get("ventas_exentas", CERO)
	ex_cons = totales_consumidor.get("ventas_exentas", CERO)
	tot_exentas = ex_contrib + ex_cons

	no_sujetas = totales_contribuyentes.get("ventas_no_sujetas", CERO) + totales_consumidor.get(
		"ventas_no_sujetas", CERO
	)
	exportaciones = totales_consumidor.get("exportaciones", CERO)
	tot_operaciones = tot_grav_neto + tot_exentas + no_sujetas + exportaciones

	return [
		{
			"clave": "gravadas_contribuyentes",
			"concepto": "Ventas internas gravadas a contribuyentes",
			"es_total": False,
			"valor_neto": grav_contrib,
			"debito_fiscal": deb_contrib,
			"iva_retenido": ret_contrib,
			"iva_percibido": perc_contrib,
		},
		{
			"clave": "gravadas_consumidores",
			"concepto": "Ventas internas gravadas a consumidores",
			"es_total": False,
			"valor_neto": grav_cons_neto,
			"debito_fiscal": iva_consumidor,
			"iva_retenido": iva_retenido_consumidor,
			"iva_percibido": None,
		},
		{
			"clave": "total_gravadas",
			"concepto": "Total de operaciones internas gravadas",
			"es_total": True,
			"valor_neto": tot_grav_neto,
			"debito_fiscal": tot_debito,
			"iva_retenido": tot_retenido,
			"iva_percibido": tot_percibido,
		},
		{
			"clave": "exentas_contribuyentes",
			"concepto": "Ventas internas exentas a contribuyentes",
			"es_total": False,
			"valor_neto": ex_contrib,
			"debito_fiscal": None,
			"iva_retenido": None,
			"iva_percibido": None,
		},
		{
			"clave": "exentas_consumidores",
			"concepto": "Ventas internas exentas a consumidores",
			"es_total": False,
			"valor_neto": ex_cons,
			"debito_fiscal": None,
			"iva_retenido": None,
			"iva_percibido": None,
		},
		{
			"clave": "total_exentas",
			"concepto": "Total de operaciones internas exentas",
			"es_total": True,
			"valor_neto": tot_exentas,
			"debito_fiscal": None,
			"iva_retenido": None,
			"iva_percibido": None,
		},
		{
			"clave": "no_sujetas",
			"concepto": "Ventas no sujetas",
			"es_total": False,
			"valor_neto": no_sujetas,
			"debito_fiscal": None,
			"iva_retenido": None,
			"iva_percibido": None,
		},
		{
			"clave": "exportaciones",
			"concepto": "Exportaciones",
			"es_total": False,
			"valor_neto": exportaciones,
			"debito_fiscal": None,
			"iva_retenido": None,
			"iva_percibido": None,
		},
		{
			"clave": "total_operaciones",
			"concepto": "Total de operaciones del período",
			"es_total": True,
			"valor_neto": tot_operaciones,
			"debito_fiscal": tot_debito,
			"iva_retenido": tot_retenido,
			"iva_percibido": tot_percibido,
		},
	]
