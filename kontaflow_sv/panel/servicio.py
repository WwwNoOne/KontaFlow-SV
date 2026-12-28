"""Servicio del panel del despacho: consultas agrupadas por empresa y carga de impuestos."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

import frappe
from frappe import _
from frappe.utils import getdate, nowdate

from kontaflow_sv.bandeja.reglas import (
	ESTADO_APROBADO,
	ESTADOS_POR_REVISAR,
)
from kontaflow_sv.ingesta.dte_venta import DOCTYPE_DTE_VENTA
from kontaflow_sv.panel.reglas import (
	ESTADOS_ATRASADOS,
	ESTADOS_EXCLUIDOS_ADVERTENCIAS,
	TEXTO_SIN_MOVIMIENTOS,
	evaluar_meses_atrasados,
	formatear_iva_mes,
	formatear_mes,
	formatear_resumen_anexos,
	ordenar_filas_panel,
	parsear_mes,
	titulo_mes,
)
from kontaflow_sv.periodo.servicio import (
	DOCTYPE_DTE_COMPRA,
	DOCTYPE_PERIODO,
	estado_impuestos_periodo,
)


def _verificar_acceso_panel() -> None:
	from kontaflow_sv.api import ROLES_ACCESO_APP

	if getattr(frappe.session, "user", None) == "Administrator":
		return
	if not ROLES_ACCESO_APP.intersection(frappe.get_roles()):
		frappe.throw(_("No tiene permiso para ver el panel del despacho."), frappe.PermissionError)


def _contar_dte_por_estado(
	doctype: str,
	empresas: tuple[str, ...],
	periodos: tuple[str, ...],
) -> dict[str, dict[str, int]]:
	"""Cuenta los DTE por empresa y estado en una sola consulta agrupada."""
	if not empresas or not periodos:
		return {}
	filas = frappe.db.sql(
		f"""
		SELECT `company`, `estado`, COUNT(*) AS `cantidad`
		FROM `tab{doctype}`
		WHERE `company` IN %(empresas)s
			AND `periodo` IN %(periodos)s
		GROUP BY `company`, `estado`
		""",
		{"empresas": empresas, "periodos": periodos},
		as_dict=True,
	)
	conteos: dict[str, dict[str, int]] = defaultdict(dict)
	for fila in filas:
		conteos[fila["company"]][fila["estado"]] = int(fila["cantidad"] or 0)
	return conteos


def _contar_dte_con_advertencias(
	doctype: str,
	empresas: tuple[str, ...],
	periodos: tuple[str, ...],
) -> dict[str, int]:
	"""Cuenta los DTE con advertencias (sin Contabilizado ni Descartado) en una sola consulta."""
	if not empresas or not periodos:
		return {}
	filas = frappe.db.sql(
		f"""
		SELECT `company`, COUNT(*) AS `cantidad`
		FROM `tab{doctype}`
		WHERE `company` IN %(empresas)s
			AND `periodo` IN %(periodos)s
			AND `estado` NOT IN %(excluidos)s
			AND TRIM(IFNULL(`advertencias`, '')) != ''
		GROUP BY `company`
		""",
		{
			"empresas": empresas,
			"periodos": periodos,
			"excluidos": tuple(sorted(ESTADOS_EXCLUIDOS_ADVERTENCIAS)),
		},
		as_dict=True,
	)
	return {fila["company"]: int(fila["cantidad"] or 0) for fila in filas}


def _leer_periodos_del_mes(
	empresas: tuple[str, ...],
	anio: int,
	mes: int,
) -> dict[str, dict[str, Any]]:
	"""Lee los períodos existentes del mes elegido para las empresas permitidas (sin crearlos)."""
	if not empresas:
		return {}
	filas = frappe.db.sql(
		f"""
		SELECT `name`, `company`, `estado`, `titulo`
		FROM `tab{DOCTYPE_PERIODO}`
		WHERE `company` IN %(empresas)s
			AND `anio` = %(anio)s
			AND `mes` = %(mes)s
		""",
		{"empresas": empresas, "anio": anio, "mes": mes},
		as_dict=True,
	)
	return {fila["company"]: dict(fila) for fila in filas}


def _leer_periodos_atrasados(
	empresas: tuple[str, ...],
	anio: int,
	mes: int,
) -> dict[str, list[dict[str, Any]]]:
	"""Lee en una sola consulta los períodos anteriores al mes elegido con estados pendientes."""
	if not empresas:
		return {}
	filas = frappe.db.sql(
		f"""
		SELECT `company`, `anio`, `mes`, `estado`
		FROM `tab{DOCTYPE_PERIODO}`
		WHERE `company` IN %(empresas)s
			AND (`anio` < %(anio)s OR (`anio` = %(anio)s AND `mes` < %(mes)s))
			AND `estado` IN %(estados)s
		""",
		{
			"empresas": empresas,
			"anio": anio,
			"mes": mes,
			"estados": tuple(sorted(ESTADOS_ATRASADOS)),
		},
		as_dict=True,
	)
	por_empresa: dict[str, list[dict[str, Any]]] = defaultdict(list)
	for fila in filas:
		por_empresa[fila["company"]].append(dict(fila))
	return por_empresa


def panel_despacho(mes: str | None = None) -> dict[str, Any]:
	"""Devuelve las filas del panel del despacho para las empresas que el usuario puede leer."""
	_verificar_acceso_panel()

	hoy = getdate(nowdate())
	try:
		anio, mes_int = parsear_mes(mes, hoy=hoy)
	except ValueError as exc:
		frappe.throw(str(exc), title=_("Mes inválido"))

	empresas_docs = frappe.get_list(
		"Company",
		fields=["name", "company_name"],
		order_by="company_name asc",
		limit_page_length=0,
	)
	respuesta_base: dict[str, Any] = {
		"mes": formatear_mes(anio, mes_int),
		"anio": anio,
		"mes_numero": mes_int,
		"titulo_mes": titulo_mes(anio, mes_int),
		"fecha_inicio_mes": f"{anio:04d}-{mes_int:02d}-01",
		"filas": [],
	}
	if not empresas_docs:
		return respuesta_base

	empresas = tuple(doc["name"] for doc in empresas_docs)
	periodos_mes = _leer_periodos_del_mes(empresas, anio, mes_int)
	periodos_atrasados = _leer_periodos_atrasados(empresas, anio, mes_int)
	nombres_periodos = tuple(p["name"] for p in periodos_mes.values())

	compras_por_estado = _contar_dte_por_estado(DOCTYPE_DTE_COMPRA, empresas, nombres_periodos)
	compras_advertencias = _contar_dte_con_advertencias(DOCTYPE_DTE_COMPRA, empresas, nombres_periodos)
	ventas_por_estado = _contar_dte_por_estado(DOCTYPE_DTE_VENTA, empresas, nombres_periodos)
	ventas_advertencias = _contar_dte_con_advertencias(DOCTYPE_DTE_VENTA, empresas, nombres_periodos)

	filas: list[dict[str, Any]] = []
	for doc in empresas_docs:
		empresa = doc["name"]
		nombre_empresa = doc.get("company_name") or empresa
		periodo_info = periodos_mes.get(empresa)

		estados_c = compras_por_estado.get(empresa, {})
		estados_v = ventas_por_estado.get(empresa, {})
		adv_c = compras_advertencias.get(empresa, 0)
		adv_v = ventas_advertencias.get(empresa, 0)
		atrasados = evaluar_meses_atrasados(periodos_atrasados.get(empresa, ()), anio, mes_int)

		filas.append(
			{
				"company": empresa,
				"company_name": nombre_empresa,
				"periodo": periodo_info["name"] if periodo_info else None,
				"periodo_titulo": periodo_info["titulo"] if periodo_info else None,
				"periodo_estado": periodo_info["estado"] if periodo_info else TEXTO_SIN_MOVIMIENTOS,
				"tiene_periodo": bool(periodo_info),
				"compras_por_revisar": sum(estados_c.get(e, 0) for e in ESTADOS_POR_REVISAR),
				"compras_por_contabilizar": estados_c.get(ESTADO_APROBADO, 0),
				"ventas_por_revisar": sum(estados_v.get(e, 0) for e in ESTADOS_POR_REVISAR),
				"ventas_por_contabilizar": estados_v.get(ESTADO_APROBADO, 0),
				"advertencias_compra": adv_c,
				"advertencias_venta": adv_v,
				"con_advertencias": adv_c + adv_v,
				"meses_atrasados": atrasados,
			}
		)

	respuesta_base["filas"] = ordenar_filas_panel(filas)
	return respuesta_base


def panel_despacho_impuestos(periodo: str) -> dict[str, Any]:
	"""Devuelve IVA del mes y resumen de anexos de un período a partir de ``estado_impuestos_periodo``."""
	_verificar_acceso_panel()
	estado = estado_impuestos_periodo(periodo, verificar_espacio=False)
	iva = formatear_iva_mes(estado)
	anexos = formatear_resumen_anexos(estado.get("anexos"))
	return {
		"periodo": estado["periodo"],
		"company": estado["company"],
		"iva_texto": iva["texto"],
		"iva_nivel": iva["nivel"],
		"anexos_texto": anexos["texto"],
		"anexos_nivel": anexos["nivel"],
		"primer_anexo_con_errores": anexos["primer_anexo_con_errores"],
		"resumen": estado["resumen"],
		"remanente": estado["remanente"],
		"excedente": estado["excedente"],
		"anexos": estado["anexos"],
	}
