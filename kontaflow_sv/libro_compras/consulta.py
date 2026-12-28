"""Consulta de los DTE de compra de una empresa en un período contable (base del Libro de Compras).

Solo lee: no crea, modifica ni borra registros.
"""

from __future__ import annotations

import frappe
from frappe import _

from kontaflow_sv.bandeja.reglas import ESTADO_CONTABILIZADO, ESTADO_DESCARTADO
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.usuarios.espacio import verificar_empresa_trabajo

DOCTYPE = "KontaFlow DTE Compra"
DOCTYPE_PERIODO = "KontaFlow Periodo"

MODO_DEFINITIVO = "Definitivo"
MODO_BORRADOR = "Borrador"
MODOS_VALIDOS: frozenset[str] = frozenset({MODO_DEFINITIVO, MODO_BORRADOR})

TIPOS_DTE = ("03", "05", "06", "14")

CAMPOS = (
	"name",
	"company",
	"estado",
	"factura_compra",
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
	"clasif_tipo_operacion",
	"clasif_clasificacion",
	"clasif_sector",
	"clasif_tipo_costo_gasto",
	"clasif_origen",
	"advertencias",
)


def _verificar_periodo_de_empresa(company: str, periodo: str) -> dict:
	"""Valida que ``periodo`` exista y pertenezca a ``company`` con el mismo error en ambos casos."""
	datos = frappe.db.get_value(
		DOCTYPE_PERIODO,
		periodo,
		["company", "anio", "mes", "estado", "libro_compras_archivo", "libro_compras_sha256"],
		as_dict=True,
	)
	if not datos or datos.company != company:
		frappe.throw(
			_("El período indicado no corresponde a la empresa."),
			title=_("Período inválido"),
		)
	return datos


def validar_modo_libro(modo: str) -> str:
	"""Valida que ``modo`` sea ``Definitivo`` o ``Borrador``."""
	if not isinstance(modo, str) or modo not in MODOS_VALIDOS:
		frappe.throw(
			_("Indique un modo válido: Definitivo o Borrador."),
			title=_("Modo inválido"),
		)
	return modo


def _parametros_consulta_dte_libro(company: str, periodo: str, modo: str) -> dict:
	"""Construye filtros, campos y orden compartidos para leer los DTE de un libro."""
	filtro_estado = (
		["estado", "=", ESTADO_CONTABILIZADO]
		if modo == MODO_DEFINITIVO
		else ["estado", "!=", ESTADO_DESCARTADO]
	)
	return {
		"filters": [
			["company", "=", company],
			filtro_estado,
			["tipo_dte", "in", TIPOS_DTE],
			["periodo", "=", periodo],
		],
		"fields": list(CAMPOS),
		"order_by": "fecha_emision asc, name asc",
		"limit": 0,  # todas las filas del período, sin paginar (explícito: versiones previas paginaban a 20)
	}


def _leer_dte_libro_sin_permisos(company: str, periodo: str, modo: str) -> list[dict]:
	"""Lee los DTE del libro con ``frappe.get_all`` (sin User Permissions).

	Uso exclusivamente interno desde el cierre del período (``congelado=True``), donde la
	transición ya fue autorizada y el libro congelado debe coincidir con los totales del período.
	"""
	return frappe.get_all(DOCTYPE, **_parametros_consulta_dte_libro(company, periodo, modo))


def consultar_dte_libro(company: str, periodo: str, modo: str) -> list[dict]:
	"""DTE de compra de ``company`` asignados al período ``periodo`` según ``modo``.

	- ``Definitivo``: solo DTE en estado ``Contabilizado``.
	- ``Borrador``: todos los DTE no descartados.

	Orden estable: fecha de emisión y, a igualdad, nombre del documento. Aplica los permisos del
	usuario: sin acceso a la empresa (o si no existe) se lanza ``frappe.PermissionError`` con el mismo
	mensaje en ambos casos; sin permiso de lectura sobre el DocType, también. Si el período no existe
	o pertenece a otra empresa, lanza el mismo ``frappe.ValidationError`` en ambos casos.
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

	# get_list (no get_all) aplica de nuevo los permisos del usuario sobre cada registro.
	return frappe.get_list(DOCTYPE, **_parametros_consulta_dte_libro(company, periodo, modo))


def consultar_borradores(company: str, periodo: str) -> list[dict]:
	"""Borradores de DTE de compra (no descartados) de ``company`` en ``periodo``."""
	return consultar_dte_libro(company, periodo, MODO_BORRADOR)
