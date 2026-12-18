"""Reporte en pantalla de los Anexos 1, 2, 3 y 5 del F-07 con validación y totales."""

from __future__ import annotations

from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import escape_html

from kontaflow_sv.anexos_f07.formato import NIVEL_ERROR
from kontaflow_sv.anexos_f07.servicio import MENSAJE_SIN_OPERACIONES, consultar_anexo_f07

_CENTAVO = Decimal("0.01")


def _columnas_reporte(definiciones: tuple[tuple[str, str, str, str], ...]) -> list[dict]:
	columnas = []
	for letra, clave, encabezado, tipo in definiciones:
		col = {
			"fieldname": clave,
			"label": f"{letra}. {_(encabezado)}",
			"fieldtype": "Currency" if tipo == "money" else "Data",
			"width": 145 if tipo == "money" else max(110, min(260, len(encabezado) * 8 + 20)),
		}
		if tipo == "money":
			col["options"] = "currency"
			col["precision"] = 2
		columnas.append(col)
	return columnas


def _html_problemas(problemas: list[dict[str, str]], sin_filas: bool) -> str | None:
	partes: list[str] = []
	if sin_filas:
		partes.append(f"<div>{escape_html(_(MENSAJE_SIN_OPERACIONES))}</div>")

	errores = [p for p in problemas if p.get("nivel") == NIVEL_ERROR]
	avisos = [p for p in problemas if p.get("nivel") != NIVEL_ERROR]

	if errores:
		items = "".join(f"<li>{escape_html(_formatear_problema(p))}</li>" for p in errores)
		partes.append(
			'<div class="text-danger" style="margin-top: 6px;">'
			f"<strong>{escape_html(_('Errores ({0})').format(len(errores)))}</strong>"
			f'<ul style="margin-bottom: 4px;">{items}</ul></div>'
		)
	if avisos:
		items = "".join(f"<li>{escape_html(_formatear_problema(p))}</li>" for p in avisos)
		partes.append(
			'<div class="text-warning" style="margin-top: 6px;">'
			f"<strong>{escape_html(_('Avisos ({0})').format(len(avisos)))}</strong>"
			f'<ul style="margin-bottom: 4px;">{items}</ul></div>'
		)

	return "".join(partes) or None


def _formatear_problema(item: dict[str, str]) -> str:
	doc = (item.get("documento") or "").strip()
	msg = item.get("mensaje") or ""
	if doc:
		return f"{doc}: {msg}"
	return msg


def _fila_reporte(
	fila: dict, definiciones: tuple[tuple[str, str, str, str], ...], moneda: str | None
) -> dict:
	salida = {"currency": moneda}
	for _letra, clave, _enc, tipo in definiciones:
		if tipo == "money":
			salida[clave] = fila[clave].quantize(_CENTAVO)
		else:
			salida[clave] = fila.get(clave) or ""
	return salida


def execute(filters=None):
	filtros = filters or {}
	company = filtros.get("company")
	periodo = filtros.get("periodo")
	anexo = filtros.get("anexo") or "1"

	resultado = consultar_anexo_f07(company, periodo, anexo)
	definiciones = resultado["columnas"]
	columnas = _columnas_reporte(definiciones)
	moneda = frappe.get_cached_value("Company", company, "default_currency")
	problemas = resultado["problemas"]

	if not resultado["filas"]:
		mensaje = _html_problemas(problemas, sin_filas=True)
		return columnas, [], mensaje

	filas = [_fila_reporte(f, definiciones, moneda) for f in resultado["filas"]]

	primera_clave_texto = definiciones[0][1]
	fila_total = {
		primera_clave_texto: _("Total"),
		"currency": moneda,
		**{
			clave: resultado["totales"][clave].quantize(_CENTAVO)
			for _letra, clave, _enc, tipo in definiciones
			if tipo == "money"
		},
	}
	filas.append(fila_total)

	mensaje = _html_problemas(problemas, sin_filas=False)
	return columnas, filas, mensaje
