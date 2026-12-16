"""Reglas puras para construir y validar la partida contable propuesta de un DTE de venta (KF-13.1b).

No accede a la base de datos: recibe importes ``Decimal`` y cuentas ya resueltas para que tanto la
vista previa como la creación de la factura de venta en borrador reutilicen las mismas reglas.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from decimal import Decimal
from typing import Any

from kontaflow_sv.configuracion.cuentas_enlace import PAPELES_POR_CLAVE
from kontaflow_sv.ingesta.catalogos import TRIBUTOS_INFORMATIVOS, TRIBUTOS_RESUMEN
from kontaflow_sv.ingesta.dte_venta import TIPO_CCF, TIPO_FE, TIPO_FEX, TIPO_NC, TIPO_ND
from kontaflow_sv.partida.reglas import (
	CERO,
	ESTADO_CUADRADA,
	ESTADO_DESCUADRADA,
	ESTADO_INCOMPLETA,
	NOMBRES_TRIBUTOS_RESUMEN,
	_agregar_linea,
	_concepto_tributo,
	_formatear_por_defecto,
	_mensaje_cuenta_faltante,
	_texto_limpio,
	redondear_importe,
)

__all__ = [
	"CERO",
	"ESTADO_CUADRADA",
	"ESTADO_DESCUADRADA",
	"ESTADO_INCOMPLETA",
	"MENSAJE_NO_GRAVADO",
	"MENSAJE_SIN_CLIENTE",
	"NOMBRES_TRIBUTOS_RESUMEN",
	"construir_partida_venta",
	"signo_venta",
]

SIGNOS_VENTA: dict[str, int] = {
	TIPO_FE: 1,
	TIPO_CCF: 1,
	TIPO_NC: -1,
	TIPO_ND: 1,
	TIPO_FEX: 1,
}

MENSAJE_SIN_CLIENTE = (
	"El DTE no tiene cliente enlazado. Se usa la cuenta de clientes por defecto de la empresa."
)
MENSAJE_NO_GRAVADO = "Lo no gravado se registra en la cuenta de ventas; verifique si corresponde."


def signo_venta(tipo_dte: str) -> int:
	"""Devuelve ``+1`` para 01, 03, 06 y 11, y ``-1`` para 05 (nota de crédito)."""
	try:
		return SIGNOS_VENTA[tipo_dte]
	except KeyError as exc:
		raise ValueError(f"Tipo de DTE de venta sin signo definido: {tipo_dte!r}") from exc


def construir_partida_venta(
	tipo_dte: str,
	importes: Mapping[str, Any],
	tributos: Iterable[Mapping[str, Any]] = (),
	cuentas: Mapping[str, str | None] | None = None,
	*,
	tiene_cliente: bool = True,
	formatear_importe: Callable[[Decimal], str] | None = None,
) -> dict[str, Any]:
	"""Construye la partida propuesta y su diagnóstico para un DTE de venta.

	Parámetros:
	- ``tipo_dte``: ``"01"``, ``"03"``, ``"05"``, ``"06"`` o ``"11"``.
	- ``importes``: diccionario con los importes del resumen del DTE (``sub_total``, ``iva``,
	  ``iva_percibido``, ``iva_retenido``, ``retencion_renta``, ``flete``, ``seguro``,
	  ``monto_total_operacion``, ``total_no_gravado``, ``total_pagar``).
	- ``tributos``: filas de la tabla ``tributos`` (``codigo``, ``descripcion``, ``valor``).
	- ``cuentas``: diccionario con las cuentas ya resueltas por clave de papel: ``clientes``,
	  ``ventas``, ``iva_debito_consumidor``, ``iva_debito_contribuyentes``,
	  ``iva_percibido_por_pagar``, ``iva_retenido``, ``renta_retenida_a_favor``,
	  ``tributos_especiales_por_pagar``.
	- ``tiene_cliente``: ``False`` si el DTE no tiene ``Customer`` enlazado.
	- ``formatear_importe``: función opcional para dar formato a las cifras en los mensajes.
	"""
	factor = signo_venta(tipo_dte)
	fmt = formatear_importe or _formatear_por_defecto
	mapa_cuentas = dict(cuentas) if cuentas is not None else {}

	sub_total = redondear_importe(importes.get("sub_total"))
	iva = redondear_importe(importes.get("iva"))
	iva_percibido = redondear_importe(importes.get("iva_percibido"))
	iva_retenido = redondear_importe(importes.get("iva_retenido"))
	retencion_renta = redondear_importe(importes.get("retencion_renta"))
	flete = redondear_importe(importes.get("flete")) if tipo_dte == TIPO_FEX else CERO
	seguro = redondear_importe(importes.get("seguro")) if tipo_dte == TIPO_FEX else CERO
	monto_total_operacion = redondear_importe(importes.get("monto_total_operacion"))
	total_no_gravado = redondear_importe(importes.get("total_no_gravado"))
	total_pagar = redondear_importe(importes.get("total_pagar"))

	tributos_sumables: list[tuple[str, str, Decimal]] = []
	codigos_desconocidos: set[str] = set()
	for fila in tributos or ():
		codigo = _texto_limpio(fila.get("codigo"))
		if not codigo:
			continue
		if codigo in TRIBUTOS_INFORMATIVOS:
			continue
		if codigo not in TRIBUTOS_RESUMEN:
			codigos_desconocidos.add(codigo)
		if codigo == "20":
			continue
		valor = redondear_importe(fila.get("valor"))
		tributos_sumables.append((codigo, _concepto_tributo(codigo, fila.get("descripcion")), valor))

	base_ventas = sub_total - iva if tipo_dte == TIPO_FE else sub_total
	papel_iva = "iva_debito_consumidor" if tipo_dte == TIPO_FE else "iva_debito_contribuyentes"

	cuenta_ventas = mapa_cuentas.get("ventas")
	lineas: list[dict[str, Any]] = []
	papeles_faltantes: list[str] = []

	_agregar_linea(
		lineas,
		papeles_faltantes,
		clave="clientes",
		concepto=PAPELES_POR_CLAVE["clientes"].etiqueta,
		cuenta=mapa_cuentas.get("clientes"),
		papel_faltante="clientes",
		importe_con_signo=total_pagar * factor,
		lado_natural="debe",
	)

	_agregar_linea(
		lineas,
		papeles_faltantes,
		clave="iva_retenido",
		concepto=PAPELES_POR_CLAVE["iva_retenido"].etiqueta,
		cuenta=mapa_cuentas.get("iva_retenido"),
		papel_faltante="iva_retenido",
		importe_con_signo=iva_retenido * factor,
		lado_natural="debe",
	)

	_agregar_linea(
		lineas,
		papeles_faltantes,
		clave="renta_retenida_a_favor",
		concepto=PAPELES_POR_CLAVE["renta_retenida_a_favor"].etiqueta,
		cuenta=mapa_cuentas.get("renta_retenida_a_favor"),
		papel_faltante="renta_retenida_a_favor",
		importe_con_signo=retencion_renta * factor,
		lado_natural="debe",
	)

	_agregar_linea(
		lineas,
		papeles_faltantes,
		clave="ventas",
		concepto=PAPELES_POR_CLAVE["ventas"].etiqueta,
		cuenta=cuenta_ventas,
		papel_faltante="ventas",
		importe_con_signo=base_ventas * factor,
		lado_natural="haber",
	)

	if tipo_dte == TIPO_FEX:
		_agregar_linea(
			lineas,
			papeles_faltantes,
			clave="flete",
			concepto="Flete",
			cuenta=cuenta_ventas,
			papel_faltante="ventas",
			importe_con_signo=flete * factor,
			lado_natural="haber",
		)
		_agregar_linea(
			lineas,
			papeles_faltantes,
			clave="seguro",
			concepto="Seguro",
			cuenta=cuenta_ventas,
			papel_faltante="ventas",
			importe_con_signo=seguro * factor,
			lado_natural="haber",
		)

	_agregar_linea(
		lineas,
		papeles_faltantes,
		clave="no_gravado",
		concepto="No gravado",
		cuenta=cuenta_ventas,
		papel_faltante="ventas",
		importe_con_signo=total_no_gravado * factor,
		lado_natural="haber",
	)

	_agregar_linea(
		lineas,
		papeles_faltantes,
		clave="iva_debito",
		concepto=PAPELES_POR_CLAVE[papel_iva].etiqueta,
		cuenta=mapa_cuentas.get(papel_iva),
		papel_faltante=papel_iva,
		importe_con_signo=iva * factor,
		lado_natural="haber",
	)

	_agregar_linea(
		lineas,
		papeles_faltantes,
		clave="iva_percibido_por_pagar",
		concepto=PAPELES_POR_CLAVE["iva_percibido_por_pagar"].etiqueta,
		cuenta=mapa_cuentas.get("iva_percibido_por_pagar"),
		papel_faltante="iva_percibido_por_pagar",
		importe_con_signo=iva_percibido * factor,
		lado_natural="haber",
	)

	for codigo, concepto, valor in tributos_sumables:
		_agregar_linea(
			lineas,
			papeles_faltantes,
			clave=f"tributo_{codigo}",
			concepto=concepto,
			cuenta=mapa_cuentas.get("tributos_especiales_por_pagar"),
			papel_faltante="tributos_especiales_por_pagar",
			importe_con_signo=valor * factor,
			lado_natural="haber",
		)

	total_debe = sum((linea["debe"] for linea in lineas), CERO)
	total_haber = sum((linea["haber"] for linea in lineas), CERO)

	problemas_identidad: list[str] = []
	suma_otros_tributos = sum((valor for _, _, valor in tributos_sumables), CERO)
	if tipo_dte == TIPO_FE:
		esperado_monto = sub_total + suma_otros_tributos
		if monto_total_operacion != esperado_monto:
			problemas_identidad.append(
				f"El monto total de la operación del DTE ({fmt(monto_total_operacion)}) no coincide con "
				f"el subtotal más los demás tributos ({fmt(esperado_monto)})."
			)
		esperado_pagar = monto_total_operacion - iva_retenido - retencion_renta + total_no_gravado
		if total_pagar != esperado_pagar:
			problemas_identidad.append(
				f"El total a pagar del DTE ({fmt(total_pagar)}) no coincide con el monto total de la "
				f"operación menos las retenciones y más lo no gravado ({fmt(esperado_pagar)})."
			)
	elif tipo_dte == TIPO_FEX:
		esperado_monto = sub_total + flete + seguro + suma_otros_tributos
		if monto_total_operacion != esperado_monto:
			problemas_identidad.append(
				f"El monto total de la operación del DTE ({fmt(monto_total_operacion)}) no coincide con "
				f"el subtotal más flete, seguro y los demás tributos ({fmt(esperado_monto)})."
			)
		esperado_pagar = monto_total_operacion + total_no_gravado
		if total_pagar != esperado_pagar:
			problemas_identidad.append(
				f"El total a pagar del DTE ({fmt(total_pagar)}) no coincide con el monto total de la "
				f"operación más lo no gravado ({fmt(esperado_pagar)})."
			)
	else:
		esperado_monto = sub_total + iva + suma_otros_tributos
		if monto_total_operacion != esperado_monto:
			problemas_identidad.append(
				f"El monto total de la operación del DTE ({fmt(monto_total_operacion)}) no coincide con "
				f"el subtotal más el IVA y los demás tributos ({fmt(esperado_monto)})."
			)
		esperado_pagar = (
			monto_total_operacion + iva_percibido - iva_retenido - retencion_renta + total_no_gravado
		)
		if total_pagar != esperado_pagar:
			problemas_identidad.append(
				f"El total a pagar del DTE ({fmt(total_pagar)}) no coincide con el monto total de la "
				f"operación más la percepción, menos las retenciones y más lo no gravado "
				f"({fmt(esperado_pagar)})."
			)

	debe_igual_haber = total_debe == total_haber
	cuadra = debe_igual_haber and not problemas_identidad
	completa = not papeles_faltantes

	problemas: list[str] = []
	if not debe_igual_haber:
		diferencia = abs(total_debe - total_haber)
		problemas.append(
			f"La partida no cuadra: Debe {fmt(total_debe)} y Haber {fmt(total_haber)} "
			f"(diferencia {fmt(diferencia)}). Revise el DTE antes de contabilizar."
		)
		problemas.extend(problemas_identidad)
	elif problemas_identidad:
		problemas.append(
			"La partida cuadra, pero no coincide al centavo con el DTE. Revise el DTE antes de contabilizar."
		)
		problemas.extend(problemas_identidad)

	for clave_papel in papeles_faltantes:
		problemas.append(_mensaje_cuenta_faltante(clave_papel))

	if not cuadra:
		estado = ESTADO_DESCUADRADA
	elif not completa:
		estado = ESTADO_INCOMPLETA
	else:
		estado = ESTADO_CUADRADA

	avisos: list[str] = []
	if not tiene_cliente:
		avisos.append(MENSAJE_SIN_CLIENTE)
	if total_no_gravado != CERO:
		avisos.append(MENSAJE_NO_GRAVADO)
	if codigos_desconocidos:
		lista_codigos = ", ".join(sorted(codigos_desconocidos))
		avisos.append(
			f"El DTE incluye tributos con código desconocido ({lista_codigos}), sumados a la cuenta de "
			"tributos especiales por pagar. Verifique su clasificación."
		)

	return {
		"lineas": lineas,
		"total_debe": total_debe,
		"total_haber": total_haber,
		"cuadra": cuadra,
		"completa": completa,
		"estado": estado,
		"problemas": problemas,
		"avisos": avisos,
	}
