"""Vista previa de los libros de ventas a contribuyentes y a consumidor final.

Solo lee. Los importes guardados se leen como ``Decimal`` exacto sin pasar por ``float``.
"""

from __future__ import annotations

from decimal import Decimal

import frappe

from kontaflow_sv.libro_ventas.consulta import (
	DOCTYPE,
	MODO_DEFINITIVO,
	TIPOS_CONSUMIDOR,
	TIPOS_VENTA,
	consultar_dte_libro_ventas,
)
from kontaflow_sv.libro_ventas.consumidor import (
	CAMPOS_IMPORTES_CONSUMIDOR,
	construir_libro_consumidor,
)
from kontaflow_sv.libro_ventas.contribuyentes import (
	CAMPOS_IMPORTES_CONTRIBUYENTES,
	construir_libro_contribuyentes,
	construir_resumen_operaciones,
)

CAMPOS_IMPORTES_VENTAS: tuple[str, ...] = tuple(
	dict.fromkeys((*CAMPOS_IMPORTES_CONTRIBUYENTES, *CAMPOS_IMPORTES_CONSUMIDOR))
)


def _importes_exactos_venta(
	nombres: list[str],
	campos: tuple[str, ...] = CAMPOS_IMPORTES_VENTAS,
) -> dict[str, dict[str, Decimal]]:
	"""Lee los importes de ``KontaFlow DTE Venta`` como texto decimal para no pasar por ``float``."""
	if not nombres:
		return {}
	columnas = ", ".join(f"CAST(`{c}` AS CHAR) AS `{c}`" for c in campos)
	filas = frappe.db.sql(
		f"SELECT `name`, {columnas} FROM `tab{DOCTYPE}` WHERE `name` IN %(nombres)s",
		{"nombres": tuple(nombres)},
		as_dict=True,
	)
	importes = {f.name: {c: Decimal(f[c] or "0") for c in campos} for f in filas}
	faltan = set(nombres) - set(importes)
	if faltan:
		raise RuntimeError(f"No se pudieron leer los importes de {len(faltan)} DTE de venta de la consulta.")
	return importes


def vista_previa_contribuyentes(
	company: str,
	periodo: str,
	modo: str = MODO_DEFINITIVO,
) -> dict:
	"""Devuelve ``{"filas", "totales", "resumen"}`` del Libro de Ventas a Contribuyentes.

	El resumen de operaciones (§4) se calcula siempre con ambos libros del mismo período y modo.
	"""
	registros = consultar_dte_libro_ventas(company, periodo, modo, tipos=TIPOS_VENTA)
	importes = _importes_exactos_venta([r.name for r in registros])
	libro_contrib = construir_libro_contribuyentes(registros, importes)
	libro_cons = construir_libro_consumidor(registros, importes)
	resumen = construir_resumen_operaciones(
		libro_contrib["totales"],
		libro_cons["totales"],
		iva_consumidor=libro_cons["iva_01"],
		iva_retenido_consumidor=libro_cons["iva_retenido_01"],
	)
	return {
		"filas": libro_contrib["filas"],
		"totales": libro_contrib["totales"],
		"resumen": resumen,
	}


def vista_previa_consumidor(
	company: str,
	periodo: str,
	modo: str = MODO_DEFINITIVO,
) -> dict:
	"""Devuelve ``{"filas", "totales", "avisos", ...}`` del Libro de Ventas a Consumidor Final."""
	registros = consultar_dte_libro_ventas(company, periodo, modo, tipos=TIPOS_CONSUMIDOR)
	importes = _importes_exactos_venta([r.name for r in registros], campos=CAMPOS_IMPORTES_CONSUMIDOR)
	return construir_libro_consumidor(registros, importes)
