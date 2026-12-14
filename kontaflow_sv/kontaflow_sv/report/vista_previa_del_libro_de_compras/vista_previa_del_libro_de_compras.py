"""Reporte de solo lectura del Libro de Compras (en modo Definitivo o Borrador)."""

from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import format_datetime

from kontaflow_sv.bandeja.reglas import ESTADO_APROBADO, ESTADO_EN_REVISION, ESTADO_RECIBIDO
from kontaflow_sv.libro_compras.consulta import (
	DOCTYPE,
	DOCTYPE_PERIODO,
	MODO_BORRADOR,
	MODO_DEFINITIVO,
	TIPOS_DTE,
)
from kontaflow_sv.libro_compras.vista_previa import COLUMNAS, COLUMNAS_MONETARIAS, vista_previa
from kontaflow_sv.periodo.reglas import ESTADO_CERRADO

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
				"tipo_dte": ["in", list(TIPOS_DTE)],
				"estado": ["in", list(_ESTADOS_SIN_CONTABILIZAR)],
			},
		)
		if sin_contabilizar == 1:
			avisos.append(_("1 DTE del período sin contabilizar no aparece en este libro."))
		elif sin_contabilizar > 1:
			avisos.append(
				_("{0} DTE del período sin contabilizar no aparecen en este libro.").format(sin_contabilizar)
			)

	datos_periodo = frappe.db.get_value(
		DOCTYPE_PERIODO,
		periodo,
		["estado", "libro_compras_congelado_en", "libro_compras_sha256"],
		as_dict=True,
	)
	if (
		datos_periodo
		and datos_periodo.estado == ESTADO_CERRADO
		and datos_periodo.libro_compras_congelado_en
		and datos_periodo.libro_compras_sha256
	):
		avisos.append(
			_("Libro congelado el {0} · SHA-256 {1}.").format(
				format_datetime(datos_periodo.libro_compras_congelado_en),
				datos_periodo.libro_compras_sha256[:12],
			)
		)
	return avisos


def execute(filters=None):
	filtros = filters or {}
	company = filtros.get("company")
	periodo = filtros.get("periodo")
	modo = filtros.get("modo") or MODO_DEFINITIVO
	# La vista previa valida los filtros y permisos antes de leer cualquier importe.
	resultado = vista_previa(company, periodo, modo)
	columnas = _columnas()
	avisos_libro = _avisos_estado_libro(company, periodo, modo)

	if not resultado["filas"]:
		vacio = (
			_("No hay borradores del Libro de Compras para la empresa y el período indicados")
			if modo == MODO_BORRADOR
			else _("No hay DTE contabilizados del Libro de Compras para la empresa y el período indicados.")
		)
		return columnas, [], " · ".join([vacio, *avisos_libro])

	moneda = frappe.get_cached_value("Company", company, "default_currency")
	filas = []
	con_advertencias = 0
	fuera_de_periodo = 0
	for fila in resultado["filas"]:
		advertencias = fila["advertencias"]
		if advertencias:
			con_advertencias += 1
		if fila.get("fuera_de_periodo"):
			fuera_de_periodo += 1
		filas.append(fila | _importes(fila, moneda) | {"advertencias": "; ".join(advertencias)})

	filas.append({"emisor_nombre": _("Total"), **_importes(resultado["totales"], moneda)})
	avisos = []
	if con_advertencias == 1:
		avisos.append(_("1 borrador tiene advertencias"))
	elif con_advertencias > 1:
		avisos.append(_("{0} borradores tienen advertencias").format(con_advertencias))
	if fuera_de_periodo:
		avisos.append(_("{0} DTE fuera de período").format(fuera_de_periodo))
	avisos.extend(avisos_libro)
	mensaje = " · ".join(avisos) if avisos else None
	return columnas, filas, mensaje


def _importes(fila, moneda):
	return {
		"currency": moneda,
		**{campo: fila[campo].quantize(_CENTAVO) for campo in COLUMNAS_MONETARIAS},
	}


def _columnas():
	etiquetas = {
		"name": (_("DTE"), 180),
		"fecha_emision": (_("Fecha de emisión"), 120),
		"fuera_de_periodo": (_("Fuera de período"), 125),
		"tipo_dte": (_("Tipo"), 75),
		"codigo_generacion": (_("Código de generación"), 285),
		"numero_control": (_("Número de control"), 250),
		"documento_relacionado": (_("Documento relacionado"), 305),
		"sello_recibido": (_("Sello de recepción"), 275),
		"emisor_nombre": (_("Proveedor"), 240),
		"emisor_nit": (_("NIT o DUI del proveedor"), 135),
		"emisor_nrc": (_("NRC del proveedor"), 125),
		"total_gravada": (_("Gravadas (netas)"), 145),
		"total_exenta": (_("Exentas (netas)"), 145),
		"total_no_suj": (_("No sujetas (netas)"), 145),
		"iva": (_("IVA del DTE con signo"), 165),
		"compras_sujetos_excluidos": (_("Compras a sujetos excluidos"), 225),
		"retencion_renta": (_("Retención de renta"), 165),
		"clasif_tipo_operacion": (_("Tipo de operación (Q)"), 190),
		"clasif_clasificacion": (_("Clasificación (R)"), 155),
		"clasif_sector": (_("Sector (S)"), 165),
		"clasif_tipo_costo_gasto": (_("Tipo de costo o gasto (T)"), 240),
		"advertencias": (_("Advertencias"), 440),
	}
	tipos = {
		"name": {"fieldtype": "Link", "options": DOCTYPE},
		"fecha_emision": {"fieldtype": "Date"},
		"fuera_de_periodo": {"fieldtype": "Check"},
		**{
			campo: {"fieldtype": "Currency", "options": "currency", "precision": 2}
			for campo in COLUMNAS_MONETARIAS
		},
	}
	return [
		{
			"fieldname": campo,
			"label": etiquetas[campo][0],
			"width": etiquetas[campo][1],
			**tipos.get(campo, {"fieldtype": "Data"}),
		}
		for campo in COLUMNAS
	]
