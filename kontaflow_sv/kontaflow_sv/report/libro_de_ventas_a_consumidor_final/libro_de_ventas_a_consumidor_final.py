"""Reporte en pantalla del Libro de Ventas a Consumidor Final (tipos 01 y 11), agrupado por día."""

from __future__ import annotations

from decimal import Decimal

import frappe
from frappe import _

from kontaflow_sv.bandeja.reglas import ESTADO_APROBADO, ESTADO_EN_REVISION, ESTADO_RECIBIDO
from kontaflow_sv.libro_ventas.consulta import (
	DOCTYPE,
	MODO_BORRADOR,
	MODO_DEFINITIVO,
	TIPOS_CONSUMIDOR,
)
from kontaflow_sv.libro_ventas.consumidor import COLUMNAS_MONETARIAS_CONSUMIDOR
from kontaflow_sv.libro_ventas.vista_previa import vista_previa_consumidor

_CENTAVO = Decimal("0.01")
_ESTADOS_SIN_CONTABILIZAR = (ESTADO_RECIBIDO, ESTADO_EN_REVISION, ESTADO_APROBADO)


def _avisos_estado_libro(company: str, periodo: str, modo: str) -> list[str]:
	avisos: list[str] = []
	if modo == MODO_DEFINITIVO:
		sin_contabilizar = frappe.db.count(
			DOCTYPE,
			{
				"company": company,
				"periodo": periodo,
				"tipo_dte": ["in", list(TIPOS_CONSUMIDOR)],
				"estado": ["in", list(_ESTADOS_SIN_CONTABILIZAR)],
			},
		)
		if sin_contabilizar == 1:
			avisos.append(_("1 DTE de venta del período sin contabilizar no aparece en este libro."))
		elif sin_contabilizar > 1:
			avisos.append(
				_("{0} DTE de venta del período sin contabilizar no aparecen en este libro.").format(
					sin_contabilizar
				)
			)
	return avisos


def _importes(fila: dict, moneda: str | None) -> dict:
	return {
		"currency": moneda,
		**{campo: fila[campo].quantize(_CENTAVO) for campo in COLUMNAS_MONETARIAS_CONSUMIDOR},
	}


def _columnas() -> list[dict]:
	definiciones = (
		("fecha", _("Fecha"), "Data", 115),
		("del_no", _("Del No."), "Data", 245),
		("al_no", _("Al No."), "Data", 245),
		("caja_sistema", _("Caja o sistema computarizado"), "Data", 205),
		("cantidad_documentos", _("Cantidad de documentos"), "Int", 170),
		("ventas_no_sujetas", _("Ventas no sujetas"), "Currency", 145),
		("ventas_exentas", _("Ventas exentas"), "Currency", 140),
		("ventas_gravadas", _("Ventas gravadas"), "Currency", 145),
		("exportaciones", _("Exportaciones"), "Currency", 140),
		("total_ventas_propias", _("Total de ventas diarias propias"), "Currency", 210),
		("ventas_terceros", _("Ventas a cuenta de terceros"), "Currency", 190),
		("observacion", _("Observación"), "Data", 260),
	)
	columnas = []
	for fieldname, label, fieldtype, width in definiciones:
		col = {
			"fieldname": fieldname,
			"label": label,
			"fieldtype": fieldtype,
			"width": width,
		}
		if fieldtype == "Currency":
			col["options"] = "currency"
			col["precision"] = 2
		columnas.append(col)
	return columnas


def execute(filters=None):
	filtros = filters or {}
	company = filtros.get("company")
	periodo = filtros.get("periodo")
	modo = filtros.get("modo") or MODO_DEFINITIVO

	resultado = vista_previa_consumidor(company, periodo, modo)
	columnas = _columnas()
	avisos_libro = _avisos_estado_libro(company, periodo, modo)

	if not resultado["filas"]:
		vacio = (
			_(
				"No hay borradores del Libro de Ventas a Consumidor Final para la empresa y el período indicados."
			)
			if modo == MODO_BORRADOR
			else _(
				"No hay DTE contabilizados del Libro de Ventas a Consumidor Final para la empresa y el período indicados."
			)
		)
		return columnas, [], " · ".join([vacio, *avisos_libro])

	moneda = frappe.get_cached_value("Company", company, "default_currency")
	filas = []
	grupos_fuera = 0
	for fila in resultado["filas"]:
		if fila.get("fuera_de_periodo"):
			grupos_fuera += 1
		filas.append(fila | _importes(fila, moneda))

	filas.append(
		{
			"caja_sistema": _("Total del mes"),
			"cantidad_documentos": resultado["totales"]["cantidad_documentos"],
			**_importes(resultado["totales"], moneda),
		}
	)

	avisos = list(resultado["avisos"])
	if grupos_fuera == 1:
		avisos.append(_("1 grupo incluye DTE fuera de período."))
	elif grupos_fuera > 1:
		avisos.append(_("{0} grupos incluyen DTE fuera de período.").format(grupos_fuera))
	avisos.extend(avisos_libro)

	mensaje = " · ".join(avisos) if avisos else None
	return columnas, filas, mensaje
