"""Servicio de vista previa de la partida contable de un DTE de venta (KF-13.1b)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import frappe
from erpnext.accounts.party import find_party_account
from frappe import _
from frappe.utils import fmt_money

from kontaflow_sv.bandeja.reglas import ESTADO_DESCARTADO
from kontaflow_sv.configuracion.cuentas_enlace import PAPELES_POR_CLAVE
from kontaflow_sv.ingesta.dte_venta import DOCTYPE_DTE_VENTA
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.partida.servicio import _a_decimal
from kontaflow_sv.partida.venta import construir_partida_venta

_CLAVES_PAPELES_EMPRESA: tuple[str, ...] = (
	"clientes",
	"ventas",
	"iva_debito_consumidor",
	"iva_debito_contribuyentes",
	"iva_percibido_por_pagar",
	"iva_retenido",
	"renta_retenida_a_favor",
	"tributos_especiales_por_pagar",
)

_CAMPOS_IMPORTES_DTE: tuple[str, ...] = (
	"sub_total",
	"iva",
	"iva_percibido",
	"iva_retenido",
	"retencion_renta",
	"flete",
	"seguro",
	"monto_total_operacion",
	"total_no_gravado",
	"total_pagar",
)


def _cuentas_enlace_empresa_venta(company: str) -> dict[str, str | None]:
	"""Lee las cuentas de enlace de ventas de la empresa desde ``PAPELES_POR_CLAVE``."""
	campos = [PAPELES_POR_CLAVE[clave].campo for clave in _CLAVES_PAPELES_EMPRESA]
	valores = frappe.db.get_value("Company", company, campos, as_dict=True) or {}
	return {clave: (valores.get(PAPELES_POR_CLAVE[clave].campo) or None) for clave in _CLAVES_PAPELES_EMPRESA}


def _resolver_cuenta_cxc(cliente: str | None, company: str, cuenta_empresa: str | None) -> str | None:
	if cliente:
		return find_party_account("Customer", cliente, company) or cuenta_empresa or None
	return cuenta_empresa or None


def calcular_partida_dte_venta(doc: Any) -> tuple[dict[str, Any], str]:
	"""Calcula la partida contable propuesta (con ``Decimal``) y la moneda para un DTE de venta ya cargado."""
	cuentas_empresa = _cuentas_enlace_empresa_venta(doc.company)
	cliente = (doc.cliente or "").strip() or None
	cuenta_cxc = _resolver_cuenta_cxc(cliente, doc.company, cuentas_empresa["clientes"])

	cuentas = {
		"clientes": cuenta_cxc,
		"ventas": cuentas_empresa["ventas"],
		"iva_debito_consumidor": cuentas_empresa["iva_debito_consumidor"],
		"iva_debito_contribuyentes": cuentas_empresa["iva_debito_contribuyentes"],
		"iva_percibido_por_pagar": cuentas_empresa["iva_percibido_por_pagar"],
		"iva_retenido": cuentas_empresa["iva_retenido"],
		"renta_retenida_a_favor": cuentas_empresa["renta_retenida_a_favor"],
		"tributos_especiales_por_pagar": cuentas_empresa["tributos_especiales_por_pagar"],
	}

	importes = {campo: _a_decimal(doc.get(campo)) for campo in _CAMPOS_IMPORTES_DTE}
	tributos = [
		{
			"codigo": fila.codigo,
			"descripcion": fila.descripcion,
			"valor": _a_decimal(fila.valor),
		}
		for fila in (doc.get("tributos") or [])
	]

	moneda = frappe.get_cached_value("Company", doc.company, "default_currency") or doc.moneda or "USD"

	def _formatear(valor: Decimal) -> str:
		return fmt_money(str(valor), precision=2, currency=moneda)

	resultado = construir_partida_venta(
		doc.tipo_dte,
		importes,
		tributos,
		cuentas,
		tiene_cliente=bool(cliente),
		formatear_importe=_formatear,
	)
	return resultado, moneda


def vista_previa_partida_venta(dte: str) -> dict[str, Any]:
	"""Calcula al vuelo la vista previa de la partida contable para un DTE de venta (solo lectura)."""
	if not dte or not isinstance(dte, str):
		frappe.throw(_("Indique el DTE de venta."), title=_("DTE obligatorio"))
	if not frappe.db.exists(DOCTYPE_DTE_VENTA, dte):
		frappe.throw(_("El DTE de venta indicado no existe."), frappe.DoesNotExistError)

	doc = frappe.get_doc(DOCTYPE_DTE_VENTA, dte)
	frappe.has_permission(DOCTYPE_DTE_VENTA, "read", doc=doc, throw=True)
	if not _tiene_acceso(doc.company):
		frappe.throw(_("No tiene acceso a la empresa del DTE indicado."), frappe.PermissionError)

	if doc.estado == ESTADO_DESCARTADO:
		frappe.throw(_("El DTE está descartado: no tiene partida."), frappe.ValidationError)

	resultado, moneda = calcular_partida_dte_venta(doc)

	return {
		"dte": doc.name,
		"company": doc.company,
		"tipo_dte": doc.tipo_dte,
		"moneda": moneda,
		"estado": resultado["estado"],
		"cuadra": resultado["cuadra"],
		"completa": resultado["completa"],
		"total_debe": f"{resultado['total_debe']:.2f}",
		"total_haber": f"{resultado['total_haber']:.2f}",
		"lineas": [
			{
				"clave": linea["clave"],
				"concepto": linea["concepto"],
				"cuenta": linea["cuenta"],
				"debe": f"{linea['debe']:.2f}",
				"haber": f"{linea['haber']:.2f}",
			}
			for linea in resultado["lineas"]
		],
		"problemas": resultado["problemas"],
		"avisos": resultado["avisos"],
	}
