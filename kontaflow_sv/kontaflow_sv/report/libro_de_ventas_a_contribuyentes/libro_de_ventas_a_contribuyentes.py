"""Reporte en pantalla del Libro de Ventas a Contribuyentes (tipos 03, 05 y 06) y Resumen de operaciones."""

from __future__ import annotations

from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import escape_html

from kontaflow_sv.bandeja.reglas import ESTADO_APROBADO, ESTADO_EN_REVISION, ESTADO_RECIBIDO
from kontaflow_sv.libro_ventas.consulta import (
	DOCTYPE,
	MODO_BORRADOR,
	MODO_DEFINITIVO,
	TIPOS_CONTRIBUYENTES,
)
from kontaflow_sv.libro_ventas.contribuyentes import COLUMNAS_MONETARIAS_CONTRIBUYENTES
from kontaflow_sv.libro_ventas.vista_previa import vista_previa_contribuyentes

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
				"tipo_dte": ["in", list(TIPOS_CONTRIBUYENTES)],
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


def _formatear_celda_resumen(valor: Decimal | None) -> str:
	if valor is None:
		return "—"
	return f"{valor.quantize(_CENTAVO):,.2f}"


def _html_resumen_operaciones(resumen: list[dict]) -> str:
	filas_html = []
	for fila in resumen:
		clase = ' class="font-weight-bold"' if fila["es_total"] else ""
		filas_html.append(
			f"<tr{clase}>"
			f"<td>{escape_html(_(fila['concepto']))}</td>"
			f'<td class="text-right">{_formatear_celda_resumen(fila["valor_neto"])}</td>'
			f'<td class="text-right">{_formatear_celda_resumen(fila["debito_fiscal"])}</td>'
			f'<td class="text-right">{_formatear_celda_resumen(fila["iva_retenido"])}</td>'
			f'<td class="text-right">{_formatear_celda_resumen(fila["iva_percibido"])}</td>'
			"</tr>"
		)
	cuerpo = "".join(filas_html)
	titulo = escape_html(_("Resumen de operaciones"))
	return (
		'<div class="kf-resumen-operaciones" style="max-width: 780px; margin-top: 12px;">'
		f'<h6 style="margin-bottom: 8px;">{titulo}</h6>'
		'<table class="table table-bordered table-sm" style="margin-bottom: 0;">'
		"<thead><tr>"
		f"<th>{escape_html(_('Concepto'))}</th>"
		f'<th class="text-right">{escape_html(_("Valor neto"))}</th>'
		f'<th class="text-right">{escape_html(_("Débito fiscal"))}</th>'
		f'<th class="text-right">{escape_html(_("IVA retenido"))}</th>'
		f'<th class="text-right">{escape_html(_("IVA percibido"))}</th>'
		"</tr></thead>"
		f"<tbody>{cuerpo}</tbody>"
		"</table></div>"
	)


def _tarjetas_resumen(resumen: list[dict], moneda: str | None) -> list[dict]:
	total = next(fila for fila in resumen if fila["clave"] == "total_operaciones")
	# report_summary de Frappe exige un número: float solo para mostrar, con el valor ya cuantizado a centavos.
	return [
		{
			"value": float(total["valor_neto"].quantize(_CENTAVO)),
			"label": _("Total de operaciones del período"),
			"datatype": "Currency",
			"currency": moneda,
			"indicator": "Blue",
		},
		{
			"value": float(total["debito_fiscal"].quantize(_CENTAVO)),
			"label": _("Débito fiscal"),
			"datatype": "Currency",
			"currency": moneda,
			"indicator": "Orange",
		},
		{
			"value": float(total["iva_retenido"].quantize(_CENTAVO)),
			"label": _("IVA retenido"),
			"datatype": "Currency",
			"currency": moneda,
		},
		{
			"value": float(total["iva_percibido"].quantize(_CENTAVO)),
			"label": _("IVA percibido"),
			"datatype": "Currency",
			"currency": moneda,
		},
	]


def _importes(fila: dict, moneda: str | None) -> dict:
	return {
		"currency": moneda,
		**{campo: fila[campo].quantize(_CENTAVO) for campo in COLUMNAS_MONETARIAS_CONTRIBUYENTES},
	}


def _columnas() -> list[dict]:
	definiciones = (
		("correlativo", _("Núm. correlativo"), "Int", 95),
		("fecha_emision", _("Fecha de emisión"), "Data", 115),
		("codigo_generacion", _("Código de generación"), "Data", 285),
		("sello_recibido", _("Sello de recepción"), "Data", 275),
		("numero_control", _("Número de control"), "Data", 245),
		("receptor_nrc", _("NRC del cliente"), "Data", 120),
		("receptor_nombre", _("Nombre del cliente"), "Data", 240),
		("dui", _("DUI"), "Data", 115),
		("nit", _("NIT"), "Data", 145),
		("ventas_no_sujetas", _("Ventas no sujetas"), "Currency", 145),
		("ventas_exentas", _("Ventas exentas"), "Currency", 140),
		("ventas_gravadas", _("Ventas gravadas"), "Currency", 145),
		("total_ventas", _("Total de ventas"), "Currency", 145),
		("debito_fiscal", _("Débito fiscal (IVA)"), "Currency", 155),
		("subtotal", _("Subtotal"), "Currency", 135),
		("iva_retenido", _("IVA retenido (1 %)"), "Currency", 150),
		("iva_percibido", _("IVA percibido (1 %)"), "Currency", 150),
		("monto_total", _("Monto total"), "Currency", 145),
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

	resultado = vista_previa_contribuyentes(company, periodo, modo)
	columnas = _columnas()
	moneda = frappe.get_cached_value("Company", company, "default_currency")
	avisos = _avisos_estado_libro(company, periodo, modo)
	tarjetas = _tarjetas_resumen(resultado["resumen"], moneda)
	html_resumen = _html_resumen_operaciones(resultado["resumen"])

	if not resultado["filas"]:
		vacio = (
			_(
				"No hay borradores del Libro de Ventas a Contribuyentes para la empresa y el período indicados."
			)
			if modo == MODO_BORRADOR
			else _(
				"No hay DTE contabilizados del Libro de Ventas a Contribuyentes para la empresa y el período indicados."
			)
		)
		texto_avisos = " · ".join([vacio, *avisos])
		mensaje = f"<div>{escape_html(texto_avisos)}</div>{html_resumen}"
		return columnas, [], mensaje, None, tarjetas

	filas = []
	fuera_de_periodo = 0
	for fila in resultado["filas"]:
		if fila.get("fuera_de_periodo"):
			fuera_de_periodo += 1
		filas.append(fila | _importes(fila, moneda))

	filas.append({"receptor_nombre": _("Total del mes"), **_importes(resultado["totales"], moneda)})

	if fuera_de_periodo:
		avisos.insert(0, _("{0} DTE fuera de período").format(fuera_de_periodo))

	bloque_avisos = f"<div>{escape_html(' · '.join(avisos))}</div>" if avisos else ""
	mensaje = f"{bloque_avisos}{html_resumen}"
	return columnas, filas, mensaje, None, tarjetas
