"""Reglas puras (sin base de datos) para factura de venta desde DTE y control antes de contabilizar (KF-13.1b)."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from kontaflow_sv.bandeja.reglas import (
	ESTADO_APROBADO,
	ESTADO_CONTABILIZADO,
	ESTADO_DESCARTADO,
	ESTADOS_POR_REVISAR,
	ErrorTransicionDTE,
	validar_periodo_editable,
)
from kontaflow_sv.factura_compra.reglas import (
	MAX_DTE_POR_TANDA,
	MAX_LARGO_ITEM_NAME,
	MENSAJE_ENLACE_MANUAL,
	MENSAJE_LOTE_CON_ADVERTENCIAS,
	MENSAJE_LOTE_DESCARTADO,
	MENSAJE_LOTE_ERROR_INESPERADO,
	MENSAJE_LOTE_YA_CONTABILIZADO,
	MENSAJE_PIE_NO_CONTABILIZO,
	PREFIJO_CLAVE_TRIBUTO,
	RESULTADO_CONTABILIZADO,
	RESULTADO_ERROR,
	RESULTADO_OMITIDO,
	RESULTADO_RECHAZADO,
	TITULO_FACTURA_NO_COINCIDE,
	UOM_POR_DEFECTO,
	ErrorLoteFactura,
	ErrorMapeoFactura,
	_como_fecha,
	_formatear_por_defecto,
	_texto_limpio,
	_tiene_advertencias,
	formatear_lista_problemas_html,
	formatear_mensaje_rechazo_contabilizacion,
	mensaje_lote_error_inesperado,
	normalizar_lista_dtes_lote,
	resolver_posting_date,
	verificar_cuadre_gl,
)
from kontaflow_sv.ingesta.dte_venta import DOCTYPE_DTE_VENTA
from kontaflow_sv.partida.reglas import CERO, ESTADO_CUADRADA, redondear_importe
from kontaflow_sv.partida.venta import signo_venta
from kontaflow_sv.util_traduccion import _

__all__ = [
	"CAMPOS_FACTURA_VENTA",
	"CLAVES_INGRESO_VENTA",
	"DOCTYPE_DTE_VENTA",
	"DOCTYPE_FACTURA_VENTA",
	"MAX_DTE_POR_TANDA",
	"MENSAJE_ENLACE_MANUAL",
	"MENSAJE_IMPORTE_NEGATIVO_VENTA_NO_ADMITIDO",
	"MENSAJE_LOTE_APROBADO_SIN_BORRADOR_VENTA",
	"MENSAJE_LOTE_CON_ADVERTENCIAS",
	"MENSAJE_LOTE_DESCARTADO",
	"MENSAJE_LOTE_ERROR_INESPERADO",
	"MENSAJE_LOTE_YA_CONTABILIZADO",
	"MENSAJE_PIE_NO_CONTABILIZO",
	"MENSAJE_SIN_CLIENTE_FACTURA",
	"RESULTADO_CONTABILIZADO",
	"RESULTADO_ERROR",
	"RESULTADO_OMITIDO",
	"RESULTADO_RECHAZADO",
	"SIGNO_IMPUESTOS_VENTA",
	"TITULO_FACTURA_NO_COINCIDE",
	"ErrorLoteFactura",
	"ErrorMapeoFactura",
	"comparar_factura_venta_con_partida",
	"es_clave_impuesto_venta",
	"es_clave_ingreso_venta",
	"formatear_lista_problemas_html",
	"formatear_mensaje_rechazo_contabilizacion",
	"mapear_partida_a_factura_venta",
	"mensaje_lote_error_inesperado",
	"motivo_no_elegible_venta",
	"normalizar_lista_dtes_lote",
	"resolver_posting_date",
	"validar_campos_factura_venta_dte",
	"verificar_cuadre_gl",
	"verificar_cxc_en_gl",
]

DOCTYPE_FACTURA_VENTA = "Sales Invoice"

CLAVES_INGRESO_VENTA: frozenset[str] = frozenset({"ventas", "flete", "seguro", "no_gravado"})

# Signo en ``Sales Taxes and Charges`` para venta normal (+1 queda en Haber, -1 queda en Debe).
# En nota de crédito (tipo 05) se invierten ambos signos.
SIGNO_IMPUESTOS_VENTA: dict[str, int] = {
	"iva_debito": 1,
	"iva_percibido_por_pagar": 1,
	"iva_retenido": -1,
	"renta_retenida_a_favor": -1,
}

CAMPOS_FACTURA_VENTA: dict[str, list[dict[str, Any]]] = {
	DOCTYPE_FACTURA_VENTA: [
		{
			"fieldname": "kf_dte_venta",
			"label": "DTE de venta (KontaFlow)",
			"fieldtype": "Link",
			"options": DOCTYPE_DTE_VENTA,
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "due_date",
		},
	],
}

MENSAJE_SIN_CLIENTE_FACTURA = "Enlace el cliente del DTE antes de crear la factura."
MENSAJE_IMPORTE_NEGATIVO_VENTA_NO_ADMITIDO = (
	"El DTE tiene importes negativos que la factura de venta no admite; regístrelo a mano."
)
MENSAJE_LOTE_APROBADO_SIN_BORRADOR_VENTA = (
	"Está en «Aprobado» pero no tiene una factura de venta en borrador."
)


def es_clave_ingreso_venta(clave: str) -> bool:
	"""Indica si una línea de partida de venta corresponde a una fila de ``items`` en la factura."""
	return clave in CLAVES_INGRESO_VENTA


def es_clave_impuesto_venta(clave: str) -> bool:
	"""Indica si una línea de partida de venta corresponde a una fila de ``taxes`` en la factura."""
	return clave in SIGNO_IMPUESTOS_VENTA or clave.startswith(PREFIJO_CLAVE_TRIBUTO)


def _extraer_importe_venta_en_lado_esperado(
	debe: Decimal,
	haber: Decimal,
	*,
	lado_natural: str,
	es_nota_credito: bool,
) -> Decimal:
	"""Devuelve el importe positivo de la línea si está en su lado esperado (tras considerar la 05)."""
	lado_esperado = lado_natural
	if es_nota_credito:
		lado_esperado = "haber" if lado_natural == "debe" else "debe"

	if lado_esperado == "debe":
		if debe > CERO and haber == CERO:
			return debe
		raise ErrorMapeoFactura(MENSAJE_IMPORTE_NEGATIVO_VENTA_NO_ADMITIDO)

	if haber > CERO and debe == CERO:
		return haber
	raise ErrorMapeoFactura(MENSAJE_IMPORTE_NEGATIVO_VENTA_NO_ADMITIDO)


def mapear_partida_a_factura_venta(
	partida: Mapping[str, Any],
	tipo_dte: str,
	numero_control: str = "",
) -> dict[str, Any]:
	"""Traduce una partida cuadrada de venta a filas ``items``, ``taxes`` y ``debit_to``.

	Lanza ``ErrorMapeoFactura`` si alguna línea quedó en el lado contrario al habitual o si no hay
	líneas de ingreso.
	"""
	factor = signo_venta(tipo_dte)
	es_nota_credito = factor < 0
	control_limpio = _texto_limpio(numero_control)

	items: list[dict[str, Any]] = []
	taxes: list[dict[str, Any]] = []
	debit_to: str | None = None

	for linea in partida.get("lineas") or ():
		clave = _texto_limpio(linea.get("clave"))
		concepto = _texto_limpio(linea.get("concepto"))
		cuenta = _texto_limpio(linea.get("cuenta")) or None
		debe = redondear_importe(linea.get("debe"))
		haber = redondear_importe(linea.get("haber"))

		if debe == CERO and haber == CERO:
			continue

		if es_clave_ingreso_venta(clave):
			importe = _extraer_importe_venta_en_lado_esperado(
				debe,
				haber,
				lado_natural="haber",
				es_nota_credito=es_nota_credito,
			)
			descripcion = f"{concepto} - {control_limpio}" if control_limpio else concepto
			items.append(
				{
					"item_name": descripcion[:MAX_LARGO_ITEM_NAME],
					"description": descripcion,
					"qty": -1 if es_nota_credito else 1,
					"rate": float(importe),
					"income_account": cuenta,
					"uom": UOM_POR_DEFECTO,
				}
			)
		elif es_clave_impuesto_venta(clave):
			signo_base = SIGNO_IMPUESTOS_VENTA.get(clave, 1)
			lado_natural = "haber" if signo_base > 0 else "debe"
			importe = _extraer_importe_venta_en_lado_esperado(
				debe,
				haber,
				lado_natural=lado_natural,
				es_nota_credito=es_nota_credito,
			)
			signo_efectivo = -signo_base if es_nota_credito else signo_base
			tax_amount = importe * signo_efectivo
			taxes.append(
				{
					"charge_type": "Actual",
					"account_head": cuenta,
					"description": concepto,
					"tax_amount": float(tax_amount),
				}
			)
		elif clave == "clientes":
			_extraer_importe_venta_en_lado_esperado(
				debe,
				haber,
				lado_natural="debe",
				es_nota_credito=es_nota_credito,
			)
			debit_to = cuenta
		else:
			raise ErrorMapeoFactura(f"La partida contiene una línea no admitida en factura ({clave}).")

	if not items:
		raise ErrorMapeoFactura("El DTE no tiene líneas de ingreso para crear la factura de venta.")

	return {
		"is_return": 1 if es_nota_credito else 0,
		"debit_to": debit_to,
		"items": items,
		"taxes": taxes,
	}


def comparar_factura_venta_con_partida(
	partida: Mapping[str, Any],
	factura: Mapping[str, Any],
	*,
	formatear_importe: Callable[[Decimal], str] | None = None,
) -> list[str]:
	"""Compara los importes y cuentas de una ``Sales Invoice`` contra la partida de venta.

	Exige igualdad al centavo en ``grand_total``, ``net_total``, ``debit_to`` y en cada cuenta de
	impuesto/tributo, y rechaza cualquier fila ``taxes`` cuya cuenta no corresponda a esos papeles.
	"""
	fmt = formatear_importe or _formatear_por_defecto
	problemas: list[str] = []

	lineas = list(partida.get("lineas") or ())
	esperado_grand_total = CERO
	cuenta_clientes: str | None = None
	esperado_net_total = CERO
	impuestos_por_cuenta: dict[str, dict[str, Any]] = {}

	for linea in lineas:
		clave = _texto_limpio(linea.get("clave"))
		cuenta = _texto_limpio(linea.get("cuenta")) or None
		concepto = _texto_limpio(linea.get("concepto")) or clave
		debe = redondear_importe(linea.get("debe"))
		haber = redondear_importe(linea.get("haber"))

		if clave == "clientes":
			esperado_grand_total += debe - haber
			if cuenta:
				cuenta_clientes = cuenta
		elif es_clave_ingreso_venta(clave):
			esperado_net_total += haber - debe
		elif es_clave_impuesto_venta(clave) and cuenta:
			if cuenta not in impuestos_por_cuenta:
				impuestos_por_cuenta[cuenta] = {
					"conceptos": [],
					"monto": CERO,
				}
			if concepto not in impuestos_por_cuenta[cuenta]["conceptos"]:
				impuestos_por_cuenta[cuenta]["conceptos"].append(concepto)
			impuestos_por_cuenta[cuenta]["monto"] += haber - debe

	grand_total_actual = redondear_importe(factura.get("grand_total"))
	if grand_total_actual != esperado_grand_total:
		problemas.append(
			f"El total de la factura ({fmt(grand_total_actual)}) no coincide con el importe de "
			f"Clientes del DTE ({fmt(esperado_grand_total)})."
		)

	debit_to_actual = _texto_limpio(factura.get("debit_to")) or None
	if cuenta_clientes and debit_to_actual != cuenta_clientes:
		problemas.append(
			f"La cuenta de Clientes de la factura («{debit_to_actual or '(sin cuenta)'}») "
			f"no coincide con la cuenta del DTE («{cuenta_clientes}»)."
		)

	net_total_actual = redondear_importe(factura.get("net_total"))
	if net_total_actual != esperado_net_total:
		problemas.append(
			f"La suma de los ítems de la factura ({fmt(net_total_actual)}) no coincide con "
			f"la suma de ingresos del DTE ({fmt(esperado_net_total)})."
		)

	filas_taxes = list(factura.get("taxes") or ())
	totales_por_cuenta: dict[str, Decimal] = {}
	for fila in filas_taxes:
		cuenta_fila = _texto_limpio(fila.get("account_head")) or None
		monto_fila = redondear_importe(fila.get("tax_amount"))
		if not cuenta_fila or cuenta_fila not in impuestos_por_cuenta:
			problemas.append(
				f"Impuesto no esperado en la factura: cuenta «{cuenta_fila or '(sin cuenta)'}» "
				f"por {fmt(monto_fila)}."
			)
			continue
		totales_por_cuenta[cuenta_fila] = totales_por_cuenta.get(cuenta_fila, CERO) + monto_fila

	for cuenta, info in impuestos_por_cuenta.items():
		actual = totales_por_cuenta.get(cuenta, CERO)
		if actual != info["monto"]:
			conceptos_texto = ", ".join(info["conceptos"])
			problemas.append(
				f"El importe de «{conceptos_texto}» en la factura ({fmt(actual)}) no coincide con "
				f"el del DTE ({fmt(info['monto'])})."
			)

	return problemas


def validar_campos_factura_venta_dte(
	factura: Mapping[str, Any],
	*,
	fecha_inicio_periodo: date | str | None = None,
	fecha_fin_periodo: date | str | None = None,
	titulo_periodo: str | None = None,
	formatear_importe: Callable[[Decimal], str] | None = None,
) -> list[str]:
	"""Valida los campos de control de una factura de venta enlazada a un DTE antes de contabilizar."""
	fmt = formatear_importe or _formatear_por_defecto
	problemas: list[str] = []

	disable_rounded_total = int(factura.get("disable_rounded_total") or 0)
	rounding_adjustment = redondear_importe(factura.get("rounding_adjustment"))
	if not disable_rounded_total:
		problemas.append(
			"La casilla «Deshabilitar total redondeado» (Disable Rounded Total) debe permanecer marcada "
			f"y el «Ajuste por redondeo» (Rounding Adjustment) debe ser {fmt(CERO)} "
			f"(actual: {fmt(rounding_adjustment)})."
		)
	elif rounding_adjustment != CERO:
		problemas.append(
			f"El «Ajuste por redondeo» (Rounding Adjustment) debe ser {fmt(CERO)} "
			f"(actual: {fmt(rounding_adjustment)})."
		)

	if int(factura.get("is_pos") or 0):
		problemas.append(
			"La casilla «Punto de venta» (Is POS) debe estar desmarcada; registre el cobro en un asiento aparte."
		)

	if int(factura.get("update_stock") or 0):
		problemas.append("La casilla «Actualizar inventario» (Update Stock) debe estar desmarcada.")

	write_off = redondear_importe(factura.get("write_off_amount"))
	if write_off != CERO:
		problemas.append(
			f"El «Monto de cancelación» (Write Off Amount) debe ser {fmt(CERO)} (actual: {fmt(write_off)})."
		)

	if int(factura.get("apply_tds") or 0):
		problemas.append(
			"La casilla «Aplicar retención de impuestos» (Apply Tax Withholding) debe estar desmarcada."
		)

	descuento = redondear_importe(factura.get("discount_amount"))
	if descuento != CERO:
		problemas.append(
			f"El «Descuento adicional» (Additional Discount Amount) debe ser {fmt(CERO)} "
			f"(actual: {fmt(descuento)})."
		)

	anticipos = sum(
		(redondear_importe(fila.get("allocated_amount")) for fila in (factura.get("advances") or ())),
		CERO,
	)
	if anticipos != CERO:
		problemas.append(
			f"Los «Anticipos» (Advances) asignados deben sumar {fmt(CERO)} (actual: {fmt(anticipos)})."
		)

	fecha_post = _como_fecha(factura.get("posting_date"))
	fecha_ini = _como_fecha(fecha_inicio_periodo)
	fecha_fin = _como_fecha(fecha_fin_periodo)
	if fecha_post and fecha_ini and fecha_fin and (fecha_post < fecha_ini or fecha_post > fecha_fin):
		etiqueta_periodo = titulo_periodo or f"{fecha_ini.isoformat()} a {fecha_fin.isoformat()}"
		problemas.append(
			f"La «Fecha de contabilización» (Posting Date, {fecha_post.isoformat()}) está fuera del "
			f"período «{etiqueta_periodo}» ({fecha_ini.isoformat()} a {fecha_fin.isoformat()})."
		)

	return problemas


def verificar_cxc_en_gl(
	partida: Mapping[str, Any],
	gl_entries: Iterable[Mapping[str, Any]],
	debit_to: str | None = None,
	*,
	formatear_importe: Callable[[Decimal], str] | None = None,
) -> list[str]:
	"""Comprueba en el GL propuesto el cargo neto a Clientes y la suma neta de cada cuenta de impuesto."""
	fmt = formatear_importe or _formatear_por_defecto
	problemas: list[str] = []
	entradas = list(gl_entries or ())
	lineas = list(partida.get("lineas") or ())

	esperado_clientes = CERO
	cuenta_clientes_partida: str | None = None
	impuestos_por_cuenta: dict[str, dict[str, Any]] = {}

	for linea in lineas:
		clave = _texto_limpio(linea.get("clave"))
		cuenta = _texto_limpio(linea.get("cuenta")) or None
		concepto = _texto_limpio(linea.get("concepto")) or clave
		debe = redondear_importe(linea.get("debe"))
		haber = redondear_importe(linea.get("haber"))

		if clave == "clientes":
			esperado_clientes += debe - haber
			if cuenta:
				cuenta_clientes_partida = cuenta
		elif es_clave_impuesto_venta(clave) and cuenta:
			if cuenta not in impuestos_por_cuenta:
				impuestos_por_cuenta[cuenta] = {
					"conceptos": [],
					"neto_haber": CERO,
				}
			if concepto not in impuestos_por_cuenta[cuenta]["conceptos"]:
				impuestos_por_cuenta[cuenta]["conceptos"].append(concepto)
			impuestos_por_cuenta[cuenta]["neto_haber"] += haber - debe

	cuenta_cxc = _texto_limpio(debit_to) or cuenta_clientes_partida
	if cuenta_cxc:
		cargo_gl = CERO
		for entry in entradas:
			if _texto_limpio(entry.get("account")) == cuenta_cxc:
				debe_gl = redondear_importe(entry.get("debit"))
				haber_gl = redondear_importe(entry.get("credit"))
				cargo_gl += debe_gl - haber_gl
		if cargo_gl != esperado_clientes:
			problemas.append(
				f"La factura carga a Clientes {fmt(cargo_gl)} y el DTE dice {fmt(esperado_clientes)}."
			)

	for cuenta, info in impuestos_por_cuenta.items():
		neto_gl = CERO
		for entry in entradas:
			if _texto_limpio(entry.get("account")) == cuenta:
				debe_gl = redondear_importe(entry.get("debit"))
				haber_gl = redondear_importe(entry.get("credit"))
				neto_gl += haber_gl - debe_gl
		if neto_gl != info["neto_haber"]:
			conceptos_texto = ", ".join(info["conceptos"])
			problemas.append(
				f"La factura registra {fmt(neto_gl)} en «{conceptos_texto}» ({cuenta}) y el DTE dice "
				f"{fmt(info['neto_haber'])}."
			)

	return problemas


def motivo_no_elegible_venta(
	*,
	estado: str,
	factura_venta: str | None = None,
	factura_docstatus: int | None = None,
	periodo: str | None = None,
	estado_periodo: str | None = None,
	titulo_periodo: str | None = None,
	advertencias: str | Sequence[str] | None = None,
	partida: Mapping[str, Any] | None = None,
) -> str | None:
	"""Evalúa si un DTE de venta es elegible para aprobación en lote y devuelve ``None`` o el motivo.

	Orden de comprobaciones (la primera que falle da el motivo):
	1. Estado del DTE (y factura en borrador si está en «Aprobado»).
	2. Período editable (mensaje de ``validar_periodo_editable``).
	3. Advertencias del DTE.
	4. Partida de venta (debe estar ``cuadrada`` y sin ``avisos``).
	"""
	estado_limpio = _texto_limpio(estado)
	if estado_limpio == ESTADO_CONTABILIZADO:
		return _("Ya está contabilizado.")
	if estado_limpio == ESTADO_DESCARTADO:
		return _("Está descartado.")
	if estado_limpio == ESTADO_APROBADO:
		if not _texto_limpio(factura_venta) or factura_docstatus != 0:
			return _("Está en «Aprobado» pero no tiene una factura de venta en borrador.")
	elif estado_limpio not in ESTADOS_POR_REVISAR:
		return _("El estado «{0}» no es elegible para aprobar en lote.").format(estado_limpio)

	if periodo and estado_periodo:
		try:
			validar_periodo_editable(periodo, estado_periodo, titulo_periodo)
		except ErrorTransicionDTE as exc:
			return str(exc)

	if _tiene_advertencias(advertencias):
		return _("Tiene advertencias; revíselo y apruébelo de uno en uno.")

	if partida is None:
		return _("No se pudo calcular la partida del DTE.")

	if partida.get("estado") != ESTADO_CUADRADA:
		problemas = [_texto_limpio(p) for p in (partida.get("problemas") or ()) if _texto_limpio(p)]
		if problemas:
			return " ".join(problemas)
		return _("La partida del DTE no está cuadrada.")

	avisos = [_texto_limpio(a) for a in (partida.get("avisos") or ()) if _texto_limpio(a)]
	if avisos:
		return " ".join(avisos)

	return None
