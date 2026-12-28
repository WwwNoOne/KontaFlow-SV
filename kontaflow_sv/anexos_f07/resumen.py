"""Cálculo puro del resumen del F-07, estado de anexos y consulta por período (KF-14.1 parte 2a)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import frappe
from frappe import _

from kontaflow_sv.anexos_f07.formato import CERO, redondear_importe
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.libro_compras.consulta import (
	DOCTYPE_PERIODO,
	MODO_DEFINITIVO,
	_leer_dte_libro_sin_permisos,
)
from kontaflow_sv.libro_compras.vista_previa import (
	CAMPOS_IMPORTES_RESUMEN,
	resumen_dte_libro,
)
from kontaflow_sv.libro_compras.vista_previa import (
	_importes_exactos as _importes_exactos_compra,
)
from kontaflow_sv.libro_ventas.consulta import (
	TIPOS_VENTA,
	_leer_dte_libro_ventas_sin_permisos,
)
from kontaflow_sv.libro_ventas.consumidor import (
	CAMPOS_IMPORTES_CONSUMIDOR,
	construir_libro_consumidor,
)
from kontaflow_sv.libro_ventas.contribuyentes import (
	CAMPOS_IMPORTES_CONTRIBUYENTES,
	construir_libro_contribuyentes,
)
from kontaflow_sv.libro_ventas.vista_previa import _importes_exactos_venta
from kontaflow_sv.periodo.reglas import ESTADO_CERRADO
from kontaflow_sv.usuarios.espacio import verificar_empresa_trabajo

ORIGEN_REMANENTE_PERIODO_ANTERIOR = "Período anterior"
ORIGEN_REMANENTE_MANUAL = "Indicado por el contador"

ESTADO_ANEXO_VACIO = "Vacío"
ESTADO_ANEXO_CON_ERRORES = "Con errores"
ESTADO_ANEXO_DESCARGADO = "Descargado"
ESTADO_ANEXO_VALIDO = "Válido"

NOTA_INFORMATIVO_F07 = "Informativo: no se resta ni se suma hasta confirmarlo con el auditor"
TEXTO_FALTA_INDICAR = "Falta indicar"
TEXTO_NO_CALCULADO = "—"

_CAMPOS_IMPORTES_VENTA_RESUMEN: tuple[str, ...] = tuple(
	dict.fromkeys((*CAMPOS_IMPORTES_CONTRIBUYENTES, *CAMPOS_IMPORTES_CONSUMIDOR))
)


def _construir_informativos(
	*,
	ret_a_favor: Decimal,
	perc_a_favor: Decimal,
	perc_por_pagar: Decimal,
	ret_por_pagar: Decimal,
) -> list[dict[str, Any]]:
	return [
		{
			"clave": "iva_retenido_a_favor",
			"etiqueta": "IVA retenido al declarante por sus clientes",
			"casilla": "162",
			"monto": ret_a_favor,
			"nota": NOTA_INFORMATIVO_F07,
		},
		{
			"clave": "iva_percibido_a_favor",
			"etiqueta": "IVA percibido al declarante por sus proveedores",
			"casilla": "163",
			"monto": perc_a_favor,
			"nota": NOTA_INFORMATIVO_F07,
		},
		{
			"clave": "iva_percibido_por_pagar",
			"etiqueta": "IVA percibido por el declarante a sus clientes",
			"casilla": "169",
			"monto": perc_por_pagar,
			"nota": NOTA_INFORMATIVO_F07,
		},
		{
			"clave": "iva_retenido_por_pagar",
			"etiqueta": "IVA retenido por el declarante a sus proveedores",
			"casilla": "170",
			"monto": ret_por_pagar,
			"nota": NOTA_INFORMATIVO_F07,
		},
	]


def _es_cerrado_con_f07_congelado(doc) -> bool:
	"""Indica si ``doc`` está «Cerrado» con resumen/anexos congelados (tiene acuse registrado)."""
	return doc.get("estado") == ESTADO_CERRADO and bool((doc.get("acuse_f07") or "").strip())


def _decimal_desde_campo(valor: Any) -> Decimal:
	"""Convierte un campo numérico de Frappe a ``Decimal`` redondeado sin usar ``or`` sobre importes."""
	if valor is None or valor == "":
		return CERO
	return redondear_importe(Decimal(str(valor)))


def _resumen_desde_campos_congelados(doc, remanente_info: dict[str, Any]) -> dict[str, Any]:
	"""Construye el resumen del F-07 leyendo directamente los campos congelados ``f07_*``."""
	deb_contrib = _decimal_desde_campo(doc.get("f07_debito_contribuyentes"))
	deb_cons = _decimal_desde_campo(doc.get("f07_debito_consumidor"))
	deb_total = _decimal_desde_campo(doc.get("f07_debito_total"))
	cred = _decimal_desde_campo(doc.get("f07_credito_fiscal"))
	rem_ant = _decimal_desde_campo(doc.get("f07_remanente_anterior"))
	iva_mes = _decimal_desde_campo(doc.get("f07_iva_mes"))
	iva_a_pagar = _decimal_desde_campo(doc.get("f07_iva_a_pagar"))
	rem_sig = _decimal_desde_campo(doc.get("f07_remanente_siguiente"))
	ret_a_favor = _decimal_desde_campo(doc.get("f07_iva_retenido_a_favor"))
	perc_a_favor = _decimal_desde_campo(doc.get("f07_iva_percibido_a_favor"))
	perc_por_pagar = _decimal_desde_campo(doc.get("f07_iva_percibido_por_pagar"))
	ret_por_pagar = _decimal_desde_campo(doc.get("f07_iva_retenido_por_pagar"))

	return {
		"debito_contribuyentes": deb_contrib,
		"debito_consumidor": deb_cons,
		"debito_total": deb_total,
		"credito_fiscal": cred,
		"remanente_anterior": rem_ant,
		"remanente_anterior_texto": f"{rem_ant:.2f}",
		"iva_mes": iva_mes,
		"iva_mes_texto": f"{iva_mes:.2f}",
		"iva_a_pagar": iva_a_pagar,
		"remanente_siguiente": rem_sig,
		"iva_retenido_a_favor": ret_a_favor,
		"iva_percibido_a_favor": perc_a_favor,
		"iva_percibido_por_pagar": perc_por_pagar,
		"iva_retenido_por_pagar": ret_por_pagar,
		"informativos": _construir_informativos(
			ret_a_favor=ret_a_favor,
			perc_a_favor=perc_a_favor,
			perc_por_pagar=perc_por_pagar,
			ret_por_pagar=ret_por_pagar,
		),
		"remanente_origen": remanente_info["origen"],
		"remanente_nota": remanente_info["nota"],
		"remanente_falta_indicar": remanente_info["falta_indicar"],
		"periodo_anterior": remanente_info["periodo_anterior"],
	}


def periodo_anterior_anio_mes(anio: int, mes: int) -> tuple[int, int]:
	"""Devuelve ``(anio_anterior, mes_anterior)`` para el mes calendario previo."""
	if mes == 1:
		return anio - 1, 12
	return anio, mes - 1


def calcular_resumen_f07(
	*,
	debito_contribuyentes: Decimal,
	debito_consumidor: Decimal,
	credito_fiscal: Decimal,
	remanente_anterior: Decimal | None = None,
	iva_retenido_a_favor: Decimal = CERO,
	iva_percibido_a_favor: Decimal = CERO,
	iva_percibido_por_pagar: Decimal = CERO,
	iva_retenido_por_pagar: Decimal = CERO,
) -> dict[str, Any]:
	"""Calcula el resumen del F-07 en ``Decimal`` a dos decimales.

	Función pura: no accede a la base de datos. Las retenciones y percepciones se reportan
	como líneas informativas y nunca modifican el IVA del mes, el IVA a pagar ni el remanente.
	"""
	deb_contrib = redondear_importe(debito_contribuyentes)
	deb_cons = redondear_importe(debito_consumidor)
	deb_total = redondear_importe(deb_contrib + deb_cons)
	cred = redondear_importe(credito_fiscal)

	ret_a_favor = redondear_importe(iva_retenido_a_favor)
	perc_a_favor = redondear_importe(iva_percibido_a_favor)
	perc_por_pagar = redondear_importe(iva_percibido_por_pagar)
	ret_por_pagar = redondear_importe(iva_retenido_por_pagar)

	if remanente_anterior is None:
		rem_ant: Decimal | None = None
		iva_mes: Decimal | None = None
		iva_a_pagar: Decimal | None = None
		rem_sig: Decimal | None = None
		iva_mes_texto = TEXTO_NO_CALCULADO
		remanente_anterior_texto = TEXTO_FALTA_INDICAR
	else:
		rem_ant = redondear_importe(remanente_anterior)
		iva_mes = redondear_importe(deb_total - cred - rem_ant)
		if iva_mes > CERO:
			iva_a_pagar = iva_mes
			rem_sig = CERO
		elif iva_mes < CERO:
			iva_a_pagar = CERO
			rem_sig = redondear_importe(abs(iva_mes))
		else:
			iva_a_pagar = CERO
			rem_sig = CERO
		iva_mes_texto = f"{iva_mes:.2f}"
		remanente_anterior_texto = f"{rem_ant:.2f}"

	informativos = _construir_informativos(
		ret_a_favor=ret_a_favor,
		perc_a_favor=perc_a_favor,
		perc_por_pagar=perc_por_pagar,
		ret_por_pagar=ret_por_pagar,
	)

	return {
		"debito_contribuyentes": deb_contrib,
		"debito_consumidor": deb_cons,
		"debito_total": deb_total,
		"credito_fiscal": cred,
		"remanente_anterior": rem_ant,
		"remanente_anterior_texto": remanente_anterior_texto,
		"iva_mes": iva_mes,
		"iva_mes_texto": iva_mes_texto,
		"iva_a_pagar": iva_a_pagar,
		"remanente_siguiente": rem_sig,
		"iva_retenido_a_favor": ret_a_favor,
		"iva_percibido_a_favor": perc_a_favor,
		"iva_percibido_por_pagar": perc_por_pagar,
		"iva_retenido_por_pagar": ret_por_pagar,
		"informativos": informativos,
	}


def estado_anexo(
	*,
	filas: int,
	errores: int,
	sha256_actual: str | None = None,
	ultima_descarga_sha256: str | None = None,
	ultima_descarga_fecha: str | None = None,
) -> dict[str, Any]:
	"""Determina el estado calculado de un anexo F-07 y su nota de cambio desde la última descarga.

	Función pura: no accede a la base de datos.
	"""
	if errores > 0:
		return {"estado": ESTADO_ANEXO_CON_ERRORES, "nota": "", "cambio_desde_descarga": False}
	if filas == 0:
		return {"estado": ESTADO_ANEXO_VACIO, "nota": "", "cambio_desde_descarga": False}
	if ultima_descarga_sha256:
		if sha256_actual and ultima_descarga_sha256 == sha256_actual:
			return {"estado": ESTADO_ANEXO_DESCARGADO, "nota": "", "cambio_desde_descarga": False}
		fecha_txt = str(ultima_descarga_fecha or "").strip()
		nota = (
			f"Cambió desde la última descarga ({fecha_txt})"
			if fecha_txt
			else "Cambió desde la última descarga"
		)
		return {"estado": ESTADO_ANEXO_VALIDO, "nota": nota, "cambio_desde_descarga": True}
	return {"estado": ESTADO_ANEXO_VALIDO, "nota": "", "cambio_desde_descarga": False}


def obtener_periodo_anterior_cerrado(company: str, anio: int, mes: int) -> dict | None:
	"""Devuelve el período del mes anterior de ``company`` si existe y está «Cerrado»."""
	anio_ant, mes_ant = periodo_anterior_anio_mes(int(anio), int(mes))
	anterior = frappe.db.get_value(
		DOCTYPE_PERIODO,
		{"company": company, "anio": anio_ant, "mes": mes_ant},
		["name", "titulo", "estado", "f07_remanente_siguiente"],
		as_dict=True,
	)
	if anterior and anterior.get("estado") == ESTADO_CERRADO:
		return dict(anterior)
	return None


def resolver_remanente_periodo(doc) -> dict[str, Any]:
	"""Resuelve el remanente del mes anterior de ``doc`` según §9.2."""
	anterior_cerrado = obtener_periodo_anterior_cerrado(doc.company, int(doc.anio), int(doc.mes))
	remanente_manual: Decimal | None = None
	if doc.get("remanente_anterior_origen") == ORIGEN_REMANENTE_MANUAL:
		remanente_manual = _decimal_desde_campo(doc.get("remanente_anterior"))

	if _es_cerrado_con_f07_congelado(doc):
		monto_congelado = _decimal_desde_campo(doc.get("f07_remanente_anterior"))
		origen_congelado = (doc.get("f07_remanente_origen") or "").strip() or (
			doc.get("remanente_anterior_origen") or ""
		)
		nota_congelada = (
			(doc.get("remanente_anterior_nota") or "") if origen_congelado == ORIGEN_REMANENTE_MANUAL else ""
		)
		return {
			"monto": monto_congelado,
			"origen": origen_congelado,
			"nota": nota_congelada,
			"falta_indicar": False,
			"periodo_anterior": (
				{"name": anterior_cerrado["name"], "titulo": anterior_cerrado["titulo"]}
				if anterior_cerrado is not None
				else None
			),
			"remanente_manual_previo": remanente_manual,
			"remanente_periodo_anterior_cerrado": (
				_decimal_desde_campo(anterior_cerrado.get("f07_remanente_siguiente"))
				if anterior_cerrado is not None
				else None
			),
		}

	if anterior_cerrado is not None:
		monto_ant = _decimal_desde_campo(anterior_cerrado.get("f07_remanente_siguiente"))
		return {
			"monto": monto_ant,
			"origen": ORIGEN_REMANENTE_PERIODO_ANTERIOR,
			"nota": "",
			"falta_indicar": False,
			"periodo_anterior": {
				"name": anterior_cerrado["name"],
				"titulo": anterior_cerrado["titulo"],
			},
			"remanente_manual_previo": remanente_manual,
			"remanente_periodo_anterior_cerrado": monto_ant,
		}

	if remanente_manual is not None:
		return {
			"monto": remanente_manual,
			"origen": ORIGEN_REMANENTE_MANUAL,
			"nota": doc.get("remanente_anterior_nota") or "",
			"falta_indicar": False,
			"periodo_anterior": None,
			"remanente_manual_previo": remanente_manual,
			"remanente_periodo_anterior_cerrado": None,
		}

	return {
		"monto": None,
		"origen": "",
		"nota": "",
		"falta_indicar": True,
		"periodo_anterior": None,
		"remanente_manual_previo": None,
		"remanente_periodo_anterior_cerrado": None,
	}


def resumen_f07_periodo(periodo: str, *, verificar_permisos: bool = True) -> dict[str, Any]:
	"""Calcula el resumen del F-07 de ``periodo`` (o lee los campos congelados si está «Cerrado» con acuse)."""
	if not periodo or not isinstance(periodo, str):
		frappe.throw(_("Indique el período contable."), title=_("Período obligatorio"))

	if verificar_permisos:
		company = frappe.db.get_value(DOCTYPE_PERIODO, periodo, "company")
		if not company or not _tiene_acceso(company):
			frappe.throw(_("No tiene acceso al período indicado."), frappe.PermissionError)
		verificar_empresa_trabajo(company)
		frappe.has_permission(DOCTYPE_PERIODO, "read", throw=True)

	doc = frappe.get_doc(DOCTYPE_PERIODO, periodo)
	remanente_info = resolver_remanente_periodo(doc)
	if _es_cerrado_con_f07_congelado(doc):
		return _resumen_desde_campos_congelados(doc, remanente_info)

	registros_venta = _leer_dte_libro_ventas_sin_permisos(
		doc.company, doc.name, MODO_DEFINITIVO, tipos=TIPOS_VENTA
	)
	importes_venta = _importes_exactos_venta(
		[r["name"] for r in registros_venta],
		campos=_CAMPOS_IMPORTES_VENTA_RESUMEN,
	)
	libro_contrib = construir_libro_contribuyentes(registros_venta, importes_venta)
	libro_cons = construir_libro_consumidor(registros_venta, importes_venta)

	registros_compra = _leer_dte_libro_sin_permisos(doc.company, doc.name, MODO_DEFINITIVO)
	importes_compra = _importes_exactos_compra(
		[r["name"] for r in registros_compra],
		campos=CAMPOS_IMPORTES_RESUMEN,
	)
	resumen_compras = resumen_dte_libro(registros_compra, importes_compra)

	resumen = calcular_resumen_f07(
		debito_contribuyentes=libro_contrib["totales"]["debito_fiscal"],
		debito_consumidor=libro_cons["iva_01"],
		credito_fiscal=resumen_compras["iva_credito"],
		remanente_anterior=remanente_info["monto"],
		iva_retenido_a_favor=libro_contrib["totales"]["iva_retenido"] + libro_cons["iva_retenido_01"],
		iva_percibido_a_favor=resumen_compras["iva_percibido"],
		iva_percibido_por_pagar=libro_contrib["totales"]["iva_percibido"],
		iva_retenido_por_pagar=resumen_compras["iva_retenido"],
	)
	resumen["remanente_origen"] = remanente_info["origen"]
	resumen["remanente_nota"] = remanente_info["nota"]
	resumen["remanente_falta_indicar"] = remanente_info["falta_indicar"]
	resumen["periodo_anterior"] = remanente_info["periodo_anterior"]
	return resumen


def serializar_resumen_f07(resumen: dict[str, Any]) -> dict[str, Any]:
	"""Serializa ``resumen`` con importes ``Decimal`` como cadenas de dos decimales para la API."""

	def _fmt(valor: Decimal | None) -> str | None:
		if valor is None:
			return None
		return f"{valor:.2f}"

	return {
		"debito_contribuyentes": _fmt(resumen["debito_contribuyentes"]),
		"debito_consumidor": _fmt(resumen["debito_consumidor"]),
		"debito_total": _fmt(resumen["debito_total"]),
		"credito_fiscal": _fmt(resumen["credito_fiscal"]),
		"remanente_anterior": _fmt(resumen["remanente_anterior"]),
		"remanente_anterior_texto": resumen["remanente_anterior_texto"],
		"iva_mes": _fmt(resumen["iva_mes"]),
		"iva_mes_texto": resumen["iva_mes_texto"],
		"iva_a_pagar": _fmt(resumen["iva_a_pagar"]),
		"remanente_siguiente": _fmt(resumen["remanente_siguiente"]),
		"iva_retenido_a_favor": _fmt(resumen["iva_retenido_a_favor"]),
		"iva_percibido_a_favor": _fmt(resumen["iva_percibido_a_favor"]),
		"iva_percibido_por_pagar": _fmt(resumen["iva_percibido_por_pagar"]),
		"iva_retenido_por_pagar": _fmt(resumen["iva_retenido_por_pagar"]),
		"informativos": [
			{
				"clave": item["clave"],
				"etiqueta": item["etiqueta"],
				"casilla": item["casilla"],
				"monto": _fmt(item["monto"]),
				"nota": item["nota"],
			}
			for item in resumen["informativos"]
		],
	}
