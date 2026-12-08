"""Consulta de los borradores de DTE de compra de una empresa en un período contable (base de la
vista previa del Libro de Compras). Solo lee: no crea, modifica ni borra registros."""

from __future__ import annotations

import frappe
from frappe import _

from kontaflow_sv.bandeja.reglas import ESTADO_DESCARTADO
from kontaflow_sv.ingesta.servicio import _tiene_acceso

DOCTYPE = "KontaFlow DTE Compra"
DOCTYPE_PERIODO = "KontaFlow Periodo"

TIPOS_DTE = ("03", "05", "06", "14")

CAMPOS = (
	"name",
	"company",
	"tipo_dte",
	"version",
	"codigo_generacion",
	"numero_control",
	"fecha_emision",
	"fuera_de_periodo",
	"emisor_nombre",
	"emisor_nit",
	"emisor_nrc",
	"emisor_tipo_documento",
	"sello_recibido",
	"advertencias",
)


def _verificar_periodo_de_empresa(company: str, periodo: str) -> dict:
	"""Valida que ``periodo`` exista y pertenezca a ``company`` con el mismo error en ambos casos."""
	datos = frappe.db.get_value(DOCTYPE_PERIODO, periodo, ["company", "anio", "mes"], as_dict=True)
	if not datos or datos.company != company:
		frappe.throw(
			_("El período indicado no corresponde a la empresa."),
			title=_("Período inválido"),
		)
	return datos


def consultar_borradores(company: str, periodo: str) -> list[dict]:
	"""Borradores de DTE de compra de ``company`` asignados al período contable ``periodo``.

	Orden estable: fecha de emisión y, a igualdad, nombre del documento. Aplica los permisos del
	usuario: sin acceso a la empresa (o si no existe) se lanza ``frappe.PermissionError`` con el mismo
	mensaje en ambos casos; sin permiso de lectura sobre el DocType, también. Si el período no existe
	o pertenece a otra empresa, lanza el mismo ``frappe.ValidationError`` en ambos casos.
	"""
	if not company or not isinstance(company, str):
		frappe.throw(_("Indique la empresa."), title=_("Empresa obligatoria"))
	if not isinstance(periodo, str) or not periodo.strip():
		frappe.throw(_("Indique el período contable."), title=_("Período obligatorio"))
	if not _tiene_acceso(company):
		frappe.throw(_("No tiene acceso a la empresa indicada."), frappe.PermissionError)
	frappe.has_permission(DOCTYPE, "read", throw=True)
	_verificar_periodo_de_empresa(company, periodo)

	# get_list (no get_all) aplica de nuevo los permisos del usuario sobre cada registro.
	return frappe.get_list(
		DOCTYPE,
		filters=[
			["company", "=", company],
			["estado", "!=", ESTADO_DESCARTADO],
			["tipo_dte", "in", TIPOS_DTE],
			["periodo", "=", periodo],
		],
		fields=list(CAMPOS),
		order_by="fecha_emision asc, name asc",
		limit=0,  # todas las filas del período, sin paginar (explícito: versiones previas paginaban a 20)
	)
