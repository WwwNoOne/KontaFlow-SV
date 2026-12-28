"""Consulta de los DTE de venta de una empresa en un período contable (base de los libros de ventas).

Solo lee: no crea, modifica ni borra registros.
"""

from __future__ import annotations

import frappe
from frappe import _

from kontaflow_sv.bandeja.reglas import ESTADO_CONTABILIZADO, ESTADO_DESCARTADO
from kontaflow_sv.ingesta.dte_venta import (
	DOCTYPE_DTE_VENTA,
	TIPO_CCF,
	TIPO_FE,
	TIPO_FEX,
	TIPO_NC,
	TIPO_ND,
	TIPOS_VENTA,
)
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.libro_compras.consulta import (
	DOCTYPE_PERIODO,
	MODO_BORRADOR,
	MODO_DEFINITIVO,
	_verificar_periodo_de_empresa,
	validar_modo_libro,
)
from kontaflow_sv.usuarios.espacio import verificar_empresa_trabajo

DOCTYPE = DOCTYPE_DTE_VENTA

TIPOS_CONTRIBUYENTES: tuple[str, ...] = (TIPO_CCF, TIPO_NC, TIPO_ND)
TIPOS_CONSUMIDOR: tuple[str, ...] = (TIPO_FE, TIPO_FEX)

CAMPOS = (
	"name",
	"company",
	"estado",
	"factura_venta",
	"tipo_dte",
	"version",
	"codigo_generacion",
	"numero_control",
	"fecha_emision",
	"hora_emision",
	"fuera_de_periodo",
	"sello_recibido",
	"receptor_tipo_documento",
	"receptor_documento",
	"receptor_nrc",
	"receptor_nombre",
	"advertencias",
)


def _parametros_consulta_dte_libro_ventas(
	company: str,
	periodo: str,
	modo: str,
	tipos: tuple[str, ...] = TIPOS_VENTA,
) -> dict:
	"""Construye filtros, campos y orden compartidos para leer los DTE de venta de un libro."""
	filtro_estado = (
		["estado", "=", ESTADO_CONTABILIZADO]
		if modo == MODO_DEFINITIVO
		else ["estado", "!=", ESTADO_DESCARTADO]
	)
	return {
		"filters": [
			["company", "=", company],
			filtro_estado,
			["tipo_dte", "in", list(tipos)],
			["periodo", "=", periodo],
		],
		"fields": list(CAMPOS),
		"order_by": "fecha_emision asc, hora_emision asc, numero_control asc, name asc",
		"limit": 0,
	}


def _leer_dte_libro_ventas_sin_permisos(
	company: str,
	periodo: str,
	modo: str,
	tipos: tuple[str, ...] = TIPOS_VENTA,
) -> list[dict]:
	"""Lee los DTE de venta con ``frappe.get_all`` (uso interno desde el cierre del período)."""
	return frappe.get_all(DOCTYPE, **_parametros_consulta_dte_libro_ventas(company, periodo, modo, tipos))


def consultar_dte_libro_ventas(
	company: str,
	periodo: str,
	modo: str,
	*,
	tipos: tuple[str, ...] = TIPOS_VENTA,
) -> list[dict]:
	"""DTE de venta de ``company`` asignados al período ``periodo`` según ``modo``.

	- ``Definitivo``: solo DTE en estado ``Contabilizado``.
	- ``Borrador``: todos los DTE no descartados.

	El DTE pertenece al libro por su campo ``periodo``, también si está marcado ``fuera_de_periodo``.
	Aplica los permisos de empresa y de lectura del DocType, y valida el período igual que compras.
	"""
	if not company or not isinstance(company, str):
		frappe.throw(_("Indique la empresa."), title=_("Empresa obligatoria"))
	if not isinstance(periodo, str) or not periodo.strip():
		frappe.throw(_("Indique el período contable."), title=_("Período obligatorio"))
	validar_modo_libro(modo)
	if not _tiene_acceso(company):
		frappe.throw(_("No tiene acceso a la empresa indicada."), frappe.PermissionError)
	verificar_empresa_trabajo(company, pantalla=True)
	frappe.has_permission(DOCTYPE, "read", throw=True)
	_verificar_periodo_de_empresa(company, periodo)

	return frappe.get_list(DOCTYPE, **_parametros_consulta_dte_libro_ventas(company, periodo, modo, tipos))


__all__ = [
	"CAMPOS",
	"DOCTYPE",
	"DOCTYPE_PERIODO",
	"MODO_BORRADOR",
	"MODO_DEFINITIVO",
	"TIPOS_CONSUMIDOR",
	"TIPOS_CONTRIBUYENTES",
	"TIPOS_VENTA",
	"_leer_dte_libro_ventas_sin_permisos",
	"_verificar_periodo_de_empresa",
	"consultar_dte_libro_ventas",
	"validar_modo_libro",
]
