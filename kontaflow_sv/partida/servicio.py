"""Servicio de vista previa de la partida contable de un DTE de compra (KF-10.1)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import frappe
from erpnext.accounts.party import find_party_account
from frappe import _
from frappe.utils import fmt_money

from kontaflow_sv.bandeja.reglas import ESTADO_DESCARTADO
from kontaflow_sv.configuracion.cuentas_enlace import PAPELES_POR_CLAVE
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.partida.reglas import construir_partida_compra, resolver_cuenta_gasto
from kontaflow_sv.proveedores.reglas import DOCTYPE_PROVEEDOR, DOCTYPE_PROVEEDOR_CUENTA
from kontaflow_sv.usuarios.espacio import verificar_empresa_trabajo

DOCTYPE_DTE_COMPRA = "KontaFlow DTE Compra"

_CLAVES_PAPELES_EMPRESA: tuple[str, ...] = (
	"proveedores",
	"iva_credito",
	"iva_percibido",
	"retencion_iva_por_pagar",
	"retencion_renta_por_pagar",
	"gastos_por_clasificar",
)

_CAMPOS_IMPORTES_DTE: tuple[str, ...] = (
	"sub_total",
	"iva",
	"iva_percibido",
	"iva_retenido",
	"retencion_renta",
	"monto_total_operacion",
	"total_no_gravado",
	"total_pagar",
)


def _a_decimal(valor: Any) -> Decimal:
	if valor is None or valor == "":
		return Decimal("0")
	if isinstance(valor, Decimal):
		return valor
	return Decimal(str(valor))


def _cuentas_enlace_empresa(company: str) -> dict[str, str | None]:
	"""Lee las cuentas de enlace de la empresa usando los campos definidos en ``PAPELES_POR_CLAVE``."""
	campos = [PAPELES_POR_CLAVE[clave].campo for clave in _CLAVES_PAPELES_EMPRESA]
	valores = frappe.db.get_value("Company", company, campos, as_dict=True) or {}
	return {clave: (valores.get(PAPELES_POR_CLAVE[clave].campo) or None) for clave in _CLAVES_PAPELES_EMPRESA}


def resolver_cuenta_gasto_dte(
	proveedor: str | None,
	company: str,
	cuenta_por_clasificar: str | None,
) -> dict[str, Any]:
	"""Punto de enganche a nivel de servicio para resolver la cuenta de gasto de un DTE de compra.

	No exige permiso de lectura sobre ``Supplier`` (la vista previa se rige por el permiso del DTE).
	Delega en ``resolver_cuenta_gasto`` (KF-09 hoy; precedentes KF-22 e IA después).
	"""
	cuenta_propia: str | None = None
	if proveedor:
		cuenta_propia = frappe.db.get_value(
			DOCTYPE_PROVEEDOR_CUENTA,
			{"parent": proveedor, "parenttype": DOCTYPE_PROVEEDOR, "company": company},
			"cuenta_gasto",
		)
	return resolver_cuenta_gasto(
		cuenta_propia,
		cuenta_por_clasificar,
		tiene_proveedor=bool(proveedor),
	)


def _resolver_cuenta_cxp(proveedor: str | None, company: str, cuenta_empresa: str | None) -> str | None:
	if proveedor:
		return find_party_account("Supplier", proveedor, company) or None
	return cuenta_empresa or None


def calcular_partida_dte(doc: Any) -> tuple[dict[str, Any], str]:
	"""Calcula la partida contable propuesta (con ``Decimal``) y la moneda para un DTE ya cargado."""
	cuentas_empresa = _cuentas_enlace_empresa(doc.company)
	proveedor = (doc.proveedor or "").strip() or None
	res_gasto = resolver_cuenta_gasto_dte(
		proveedor,
		doc.company,
		cuentas_empresa["gastos_por_clasificar"],
	)
	cuenta_cxp = _resolver_cuenta_cxp(proveedor, doc.company, cuentas_empresa["proveedores"])

	cuentas = {
		"gasto": res_gasto["cuenta"],
		"proveedores": cuenta_cxp,
		"iva_credito": cuentas_empresa["iva_credito"],
		"iva_percibido": cuentas_empresa["iva_percibido"],
		"retencion_iva_por_pagar": cuentas_empresa["retencion_iva_por_pagar"],
		"retencion_renta_por_pagar": cuentas_empresa["retencion_renta_por_pagar"],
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

	resultado = construir_partida_compra(
		doc.tipo_dte,
		importes,
		tributos,
		cuentas,
		origen_gasto=res_gasto["origen"],
		tiene_proveedor=bool(proveedor),
		formatear_importe=_formatear,
	)
	return resultado, moneda


def vista_previa_partida_compra(dte: str) -> dict[str, Any]:
	"""Calcula al vuelo la vista previa de la partida contable para un DTE de compra (solo lectura)."""
	if not dte or not isinstance(dte, str):
		frappe.throw(_("Indique el DTE de compra."), title=_("DTE obligatorio"))
	if not frappe.db.exists(DOCTYPE_DTE_COMPRA, dte):
		frappe.throw(_("El DTE de compra indicado no existe."), frappe.DoesNotExistError)

	doc = frappe.get_doc(DOCTYPE_DTE_COMPRA, dte)
	if not _tiene_acceso(doc.company):
		frappe.throw(_("No tiene acceso a la empresa del DTE indicado."), frappe.PermissionError)
	verificar_empresa_trabajo(doc.company)
	frappe.has_permission(DOCTYPE_DTE_COMPRA, "read", doc=doc, throw=True)

	if doc.estado == ESTADO_DESCARTADO:
		frappe.throw(_("El DTE está descartado: no tiene partida."), frappe.ValidationError)

	resultado, moneda = calcular_partida_dte(doc)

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
