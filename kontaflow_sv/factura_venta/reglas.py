"""Reglas puras (sin base de datos) para factura de venta desde DTE y control antes de contabilizar (KF-13.1b)."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from decimal import ROUND_DOWN, Decimal
from typing import Any

from frappe.utils import flt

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
from kontaflow_sv.partida.venta import (
	_decimal_exacto,
	_formatear_cantidad,
	es_linea_producto,
	signo_venta,
)
from kontaflow_sv.util_traduccion import _

__all__ = [
	"CAMPOS_FACTURA_VENTA",
	"CLAVES_INGRESO_VENTA",
	"CLAVES_INVENTARIO_VENTA",
	"CONCEPTO_AJUSTE_VENTAS",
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
	"MENSAJE_SIN_PERMISO_ITEM_INVENTARIO",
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
	"normalizar_posting_time",
	"ordenar_dtes_lote_cronologico",
	"partida_tiene_costo_inventario",
	"repartir_ingreso_productos",
	"resolver_posting_date",
	"resolver_posting_date_y_time",
	"truncar_a_centavos",
	"validar_campos_factura_venta_dte",
	"validar_filas_producto_factura_venta",
	"validar_return_against_factura_venta",
	"verificar_costo_venta_en_gl_y_sle",
	"verificar_cuadre_gl",
	"verificar_cxc_en_gl",
]

DOCTYPE_FACTURA_VENTA = "Sales Invoice"

CLAVES_INGRESO_VENTA: frozenset[str] = frozenset({"ventas", "flete", "seguro", "no_gravado"})
CLAVES_INVENTARIO_VENTA: frozenset[str] = frozenset({"costo_venta", "inventario"})
CONCEPTO_AJUSTE_VENTAS = "Ventas (servicios y ajuste)"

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
MENSAJE_SIN_PERMISO_ITEM_INVENTARIO = (
	"Para facturar ventas con inventario su usuario necesita permiso para leer productos "
	"(rol «Accounts User» o «Stock User»)."
)
MENSAJE_IMPORTE_NEGATIVO_VENTA_NO_ADMITIDO = (
	"El DTE tiene importes negativos que la factura de venta no admite; regístrelo a mano."
)
MENSAJE_LOTE_APROBADO_SIN_BORRADOR_VENTA = (
	"Está en «Aprobado» pero no tiene una factura de venta en borrador."
)

HORA_CONTABILIZACION_POR_DEFECTO = "23:59:59"


def normalizar_posting_time(hora: Any, *, por_defecto: str = HORA_CONTABILIZACION_POR_DEFECTO) -> str:
	"""Normaliza una hora de emisión (``timedelta``, ``time``, ``datetime`` o ``str``) a ``HH:MM:SS``.

	Un campo ``Time`` de Frappe suele llegar como ``datetime.timedelta`` (cuyo ``str`` es
	``'8:30:00'`` sin cero inicial). Esta función devuelve siempre ``HH:MM:SS`` o ``por_defecto``
	si falta o no es interpretable.
	"""
	if hora is None:
		return por_defecto
	if isinstance(hora, timedelta):
		total_segundos = int(hora.total_seconds())
		if total_segundos < 0:
			return por_defecto
		total_segundos %= 86400
		horas, resto = divmod(total_segundos, 3600)
		minutos, segundos = divmod(resto, 60)
		return f"{horas:02d}:{minutos:02d}:{segundos:02d}"
	if isinstance(hora, datetime | time):
		return f"{hora.hour:02d}:{hora.minute:02d}:{hora.second:02d}"

	texto = _texto_limpio(hora)
	if not texto:
		return por_defecto
	sin_micros = texto.split(".", 1)[0]
	partes = sin_micros.split(":")
	if len(partes) not in (2, 3):
		return por_defecto
	try:
		horas = int(partes[0])
		minutos = int(partes[1])
		segundos = int(partes[2]) if len(partes) == 3 else 0
	except ValueError:
		return por_defecto
	if not (0 <= horas <= 23 and 0 <= minutos <= 59 and 0 <= segundos <= 59):
		return por_defecto
	return f"{horas:02d}:{minutos:02d}:{segundos:02d}"


def resolver_posting_date_y_time(
	fecha_emision: date | str | None,
	hora_emision: Any,
	anio_periodo: int | None = None,
	mes_periodo: int | None = None,
) -> tuple[str, str]:
	"""Resuelve en un único lugar ``(posting_date, posting_time)`` de la factura de venta del DTE."""
	return (
		resolver_posting_date(fecha_emision, anio_periodo, mes_periodo),
		normalizar_posting_time(hora_emision),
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


def truncar_a_centavos(valor: Decimal) -> Decimal:
	"""Trunca un importe ``Decimal`` a dos decimales hacia cero (nunca redondea hacia arriba)."""
	return valor.quantize(Decimal("0.01"), rounding=ROUND_DOWN)


def partida_tiene_costo_inventario(partida: Mapping[str, Any] | None) -> bool:
	"""Indica si la partida incluye líneas activas de ``costo_venta`` e ``inventario``."""
	if not partida:
		return False
	claves_activas: set[str] = set()
	for linea in partida.get("lineas") or ():
		clave = _texto_limpio(linea.get("clave"))
		if clave not in CLAVES_INVENTARIO_VENTA:
			continue
		debe = redondear_importe(linea.get("debe"))
		haber = redondear_importe(linea.get("haber"))
		if debe != CERO or haber != CERO:
			claves_activas.add(clave)
	return claves_activas == CLAVES_INVENTARIO_VENTA


def _redondear_importe_erpnext(
	rate: Decimal,
	cantidad: Decimal,
	*,
	precision: int = 2,
	rounding_method: str | None = None,
) -> Decimal:
	"""Calcula ``rate * cantidad`` con el mismo ``flt`` (precisión y ``rounding_method``) de ERPNext."""
	metodo = rounding_method
	if not metodo:
		try:
			import frappe

			if getattr(getattr(frappe, "local", None), "site", None):
				metodo = frappe.get_system_settings("rounding_method") or None
		except Exception:
			metodo = None
	if not metodo:
		metodo = "Banker's Rounding (legacy)"
	prec = max(0, int(precision))
	valor = flt(float(rate) * float(cantidad), prec, rounding_method=metodo)
	if prec == 0:
		return Decimal(int(valor))
	return _decimal_exacto(f"{valor:.{prec}f}")


def _importe_fila_reparto(
	rate: Decimal,
	cantidad: Decimal,
	asignaciones: Sequence[Mapping[str, Any]],
	*,
	precision_importe: int,
	rounding_method: str | None,
) -> Decimal:
	if asignaciones:
		return sum(
			(
				_redondear_importe_erpnext(
					rate,
					_decimal_exacto(asig.get("cantidad")),
					precision=precision_importe,
					rounding_method=rounding_method,
				)
				for asig in asignaciones
			),
			CERO,
		)
	return _redondear_importe_erpnext(
		rate,
		cantidad,
		precision=precision_importe,
		rounding_method=rounding_method,
	)


def repartir_ingreso_productos(
	base_ventas: Decimal,
	lineas_dte: Sequence[Mapping[str, Any]],
	*,
	precision_importe: int = 2,
	rounding_method: str | None = None,
) -> dict[str, Any]:
	"""Reparte ``base_ventas`` entre las líneas de producto del DTE con ``rate`` truncado a centavos (§5).

	Cada línea aporta ``venta_gravada + venta_exenta + venta_no_suj`` al total de referencia.
	La parte proporcional de cada línea de producto se divide entre su cantidad y se trunca a centavos;
	el importe por fila usa ``frappe.utils.flt`` con la precisión y método de redondeo de ERPNext, y
	el resto (servicios y centavos del truncado) queda en ``importe_ajuste``, siempre ``>= 0.00``.
	"""
	base = redondear_importe(base_ventas)
	if base < CERO:
		raise ErrorMapeoFactura(MENSAJE_IMPORTE_NEGATIVO_VENTA_NO_ADMITIDO)

	lineas_lista = list(lineas_dte or ())
	montos: list[Decimal] = []
	for fila in lineas_lista:
		monto = (
			_decimal_exacto(fila.get("venta_gravada"))
			+ _decimal_exacto(fila.get("venta_exenta"))
			+ _decimal_exacto(fila.get("venta_no_suj"))
		)
		montos.append(monto if monto > Decimal("0") else Decimal("0"))

	monto_total = sum(montos, Decimal("0"))
	filas_producto: list[dict[str, Any]] = []

	for fila, monto_linea in zip(lineas_lista, montos, strict=False):
		if not fila.get("es_producto"):
			continue
		cantidad = _decimal_exacto(fila.get("cantidad"))
		asignaciones = list(fila.get("asignaciones_original") or ())
		if (
			base > CERO
			and monto_total > Decimal("0")
			and monto_linea > Decimal("0")
			and cantidad > Decimal("0")
		):
			neto_linea = (base * monto_linea) / monto_total
			rate = truncar_a_centavos(neto_linea / cantidad)
			if rate < CERO:
				rate = CERO
		else:
			rate = CERO

		importe_fila = _importe_fila_reparto(
			rate,
			cantidad,
			asignaciones,
			precision_importe=precision_importe,
			rounding_method=rounding_method,
		)
		filas_producto.append(
			{
				"num_item": fila.get("num_item"),
				"codigo": _texto_limpio(fila.get("codigo")),
				"item_code": _texto_limpio(fila.get("item_code")),
				"item_name": _texto_limpio(fila.get("item_name")),
				"descripcion": _texto_limpio(fila.get("descripcion")),
				"stock_uom": _texto_limpio(fila.get("stock_uom")) or UOM_POR_DEFECTO,
				"cantidad": cantidad,
				"rate": rate,
				"importe": importe_fila,
				"asignaciones_original": asignaciones,
			}
		)

	# Resguardo para cantidades fraccionarias cuyo redondeo por fila supere la base en algún centavo.
	while sum((f["importe"] for f in filas_producto), CERO) > base:
		candidata = next(
			(f for f in filas_producto if f["rate"] > CERO and f["importe"] > f["rate"] * f["cantidad"]),
			None,
		) or next((f for f in filas_producto if f["rate"] > CERO), None)
		if candidata is None:
			break
		candidata["rate"] = candidata["rate"] - Decimal("0.01")
		candidata["importe"] = _importe_fila_reparto(
			candidata["rate"],
			candidata["cantidad"],
			candidata["asignaciones_original"],
			precision_importe=precision_importe,
			rounding_method=rounding_method,
		)

	suma_productos = sum((f["importe"] for f in filas_producto), CERO)
	importe_ajuste = redondear_importe(base - suma_productos)

	return {
		"filas_producto": filas_producto,
		"importe_ajuste": importe_ajuste,
	}


def mapear_partida_a_factura_venta(
	partida: Mapping[str, Any],
	tipo_dte: str,
	numero_control: str = "",
	*,
	items_dte: Sequence[Mapping[str, Any]] | None = None,
	almacen_ventas: str | None = None,
	tipo_item_expor: Any = None,
	return_against: str | None = None,
	precision_importe: int = 2,
	rounding_method: str | None = None,
) -> dict[str, Any]:
	"""Traduce una partida cuadrada de venta a filas ``items``, ``taxes``, ``debit_to`` y banderas.

	Si la partida incluye ``costo_venta`` e ``inventario``, genera ``update_stock = 1``, una fila por
	cada línea de producto con el ingreso repartido según el §5 y la fila de ajuste si corresponde.
	Lanza ``ErrorMapeoFactura`` si alguna línea quedó en el lado contrario al habitual o si no hay
	líneas de ingreso.
	"""
	factor = signo_venta(tipo_dte)
	es_nota_credito = factor < 0
	control_limpio = _texto_limpio(numero_control)
	con_inventario = partida_tiene_costo_inventario(partida)

	items_otros: list[dict[str, Any]] = []
	taxes: list[dict[str, Any]] = []
	debit_to: str | None = None
	base_ventas: Decimal = CERO
	cuenta_ventas: str | None = None
	cuenta_costo_venta: str | None = None

	for linea in partida.get("lineas") or ():
		clave = _texto_limpio(linea.get("clave"))
		concepto = _texto_limpio(linea.get("concepto"))
		cuenta = _texto_limpio(linea.get("cuenta")) or None
		debe = redondear_importe(linea.get("debe"))
		haber = redondear_importe(linea.get("haber"))

		if debe == CERO and haber == CERO:
			continue

		if clave in CLAVES_INVENTARIO_VENTA:
			lado_natural = "debe" if clave == "costo_venta" else "haber"
			_extraer_importe_venta_en_lado_esperado(
				debe,
				haber,
				lado_natural=lado_natural,
				es_nota_credito=es_nota_credito,
			)
			if clave == "costo_venta":
				cuenta_costo_venta = cuenta
			continue

		if es_clave_ingreso_venta(clave):
			importe = _extraer_importe_venta_en_lado_esperado(
				debe,
				haber,
				lado_natural="haber",
				es_nota_credito=es_nota_credito,
			)
			if con_inventario and clave == "ventas":
				base_ventas += importe
				cuenta_ventas = cuenta
				continue
			descripcion = f"{concepto} - {control_limpio}" if control_limpio else concepto
			items_otros.append(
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

	items: list[dict[str, Any]] = []
	factura_original: str | None = (
		(_texto_limpio(return_against) or _texto_limpio(partida.get("factura_venta_original")) or None)
		if es_nota_credito
		else None
	)

	if con_inventario:
		almacen_limpio = _texto_limpio(almacen_ventas)
		if not almacen_limpio:
			raise ErrorMapeoFactura("Configure el almacén de ventas de la empresa.")
		if not cuenta_costo_venta:
			raise ErrorMapeoFactura("Falta la cuenta de costo de venta para crear la factura con inventario.")

		if es_nota_credito and not factura_original:
			raise ErrorMapeoFactura(
				"La nota de crédito con devolución requiere la factura de venta original contabilizada."
			)

		productos_partida = list(partida.get("productos") or ())
		if not productos_partida:
			raise ErrorMapeoFactura(
				"La partida tiene costo de venta pero no detalla productos de inventario."
			)

		lineas_reparto: list[dict[str, Any]] = []
		if items_dte is not None:
			iter_productos = iter(productos_partida)
			for indice, fila in enumerate(items_dte, start=1):
				es_prod = es_linea_producto(tipo_dte, fila.get("tipo_item"), tipo_item_expor=tipo_item_expor)
				if es_prod:
					try:
						prod = next(iter_productos)
					except StopIteration as exc:
						raise ErrorMapeoFactura(
							"Las líneas de producto del DTE no coinciden con las de la partida."
						) from exc
					lineas_reparto.append(
						{
							"es_producto": True,
							"num_item": prod.get("num_item") or fila.get("num_item") or indice,
							"codigo": prod.get("codigo") or fila.get("codigo"),
							"item_code": prod.get("item_code"),
							"item_name": prod.get("item_name"),
							"stock_uom": prod.get("stock_uom"),
							"descripcion": fila.get("descripcion") or prod.get("item_name"),
							"cantidad": prod.get("cantidad"),
							"venta_gravada": fila.get("venta_gravada"),
							"venta_exenta": fila.get("venta_exenta"),
							"venta_no_suj": fila.get("venta_no_suj"),
							"asignaciones_original": prod.get("asignaciones_original"),
						}
					)
				else:
					lineas_reparto.append(
						{
							"es_producto": False,
							"venta_gravada": fila.get("venta_gravada"),
							"venta_exenta": fila.get("venta_exenta"),
							"venta_no_suj": fila.get("venta_no_suj"),
						}
					)
			if next(iter_productos, None) is not None:
				raise ErrorMapeoFactura("Las líneas de producto del DTE no coinciden con las de la partida.")
		else:
			for prod in productos_partida:
				lineas_reparto.append(
					{
						"es_producto": True,
						"num_item": prod.get("num_item"),
						"codigo": prod.get("codigo"),
						"item_code": prod.get("item_code"),
						"item_name": prod.get("item_name"),
						"stock_uom": prod.get("stock_uom"),
						"descripcion": prod.get("item_name"),
						"cantidad": prod.get("cantidad"),
						"venta_gravada": prod.get("venta_gravada") or Decimal("1"),
						"venta_exenta": prod.get("venta_exenta") or Decimal("0"),
						"venta_no_suj": prod.get("venta_no_suj") or Decimal("0"),
						"asignaciones_original": prod.get("asignaciones_original"),
					}
				)

		reparto = repartir_ingreso_productos(
			base_ventas,
			lineas_reparto,
			precision_importe=precision_importe,
			rounding_method=rounding_method,
		)
		for fp in reparto["filas_producto"]:
			nombre_item = fp["item_name"] or fp["item_code"]
			desc_base = fp["descripcion"] or nombre_item
			descripcion = f"{desc_base} - {control_limpio}" if control_limpio else desc_base
			asignaciones = fp.get("asignaciones_original") if es_nota_credito else None
			if asignaciones:
				for asig in asignaciones:
					qty_asig = _decimal_exacto(asig.get("cantidad"))
					items.append(
						{
							"item_code": fp["item_code"],
							"item_name": nombre_item[:MAX_LARGO_ITEM_NAME],
							"description": descripcion,
							"qty": -float(qty_asig),
							"rate": float(fp["rate"]),
							"uom": fp["stock_uom"] or UOM_POR_DEFECTO,
							"conversion_factor": 1,
							"warehouse": almacen_limpio,
							"income_account": cuenta_ventas,
							"expense_account": cuenta_costo_venta,
							"sales_invoice_item": _texto_limpio(asig.get("sales_invoice_item")),
						}
					)
			else:
				qty_signo = -float(fp["cantidad"]) if es_nota_credito else float(fp["cantidad"])
				items.append(
					{
						"item_code": fp["item_code"],
						"item_name": nombre_item[:MAX_LARGO_ITEM_NAME],
						"description": descripcion,
						"qty": qty_signo,
						"rate": float(fp["rate"]),
						"uom": fp["stock_uom"] or UOM_POR_DEFECTO,
						"conversion_factor": 1,
						"warehouse": almacen_limpio,
						"income_account": cuenta_ventas,
						"expense_account": cuenta_costo_venta,
					}
				)

		if reparto["importe_ajuste"] > CERO:
			desc_ajuste = (
				f"{CONCEPTO_AJUSTE_VENTAS} - {control_limpio}" if control_limpio else CONCEPTO_AJUSTE_VENTAS
			)
			items.append(
				{
					"item_name": CONCEPTO_AJUSTE_VENTAS[:MAX_LARGO_ITEM_NAME],
					"description": desc_ajuste,
					"qty": -1 if es_nota_credito else 1,
					"rate": float(reparto["importe_ajuste"]),
					"income_account": cuenta_ventas,
					"uom": UOM_POR_DEFECTO,
				}
			)

	items.extend(items_otros)

	if not items:
		raise ErrorMapeoFactura("El DTE no tiene líneas de ingreso para crear la factura de venta.")

	resultado: dict[str, Any] = {
		"is_return": 1 if es_nota_credito else 0,
		"update_stock": 1 if con_inventario else 0,
		"debit_to": debit_to,
		"items": items,
		"taxes": taxes,
	}
	if es_nota_credito and factura_original:
		resultado["return_against"] = factura_original
		uofs = partida.get("update_outstanding_for_self")
		resultado["update_outstanding_for_self"] = 1 if (uofs is not None and int(bool(uofs))) else 0
	return resultado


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
	espera_update_stock: bool = False,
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

	update_stock_actual = bool(int(factura.get("update_stock") or 0))
	if espera_update_stock and not update_stock_actual:
		problemas.append("La casilla «Actualizar inventario» (Update Stock) debe estar marcada.")
	elif not espera_update_stock and update_stock_actual:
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


def validar_return_against_factura_venta(
	factura: Mapping[str, Any],
	*,
	return_against_esperado: str | None,
	update_outstanding_for_self_esperado: int = 0,
) -> list[str]:
	"""Valida ``return_against`` y ``update_outstanding_for_self`` antes de contabilizar (KF-M5 §5)."""
	problemas: list[str] = []
	esperado_ra = _texto_limpio(return_against_esperado)
	actual_ra = _texto_limpio(factura.get("return_against"))

	if esperado_ra:
		if actual_ra != esperado_ra:
			problemas.append(
				f"La nota de crédito debe referenciar la factura original «{esperado_ra}» "
				f"(actual: «{actual_ra or 'ninguna'}»)."
			)
		else:
			esperado_uofs = 1 if int(bool(update_outstanding_for_self_esperado)) else 0
			actual_uofs = 1 if int(bool(factura.get("update_outstanding_for_self"))) else 0
			if actual_uofs != esperado_uofs:
				if esperado_uofs == 0:
					problemas.append(
						"La casilla «Actualización pendiente para mí» "
						"debe estar desmarcada para rebajar el saldo de la venta original."
					)
				else:
					problemas.append(
						"La casilla «Actualización pendiente para mí» "
						"debe estar marcada porque el saldo pendiente de la venta original es menor que la nota."
					)
	elif actual_ra:
		problemas.append(
			f"La factura no debe referenciar ninguna factura original (actual: «{actual_ra}»). "
			"Si el saldo de la venta original cambió desde que se creó este borrador, elimínelo "
			"y créelo de nuevo desde el DTE."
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


def validar_filas_producto_factura_venta(
	productos_esperados: Sequence[Mapping[str, Any]],
	items_factura: Sequence[Mapping[str, Any]],
	*,
	almacen_esperado: str | None,
	es_nota_credito: bool = False,
) -> list[str]:
	"""Comprueba que las filas de producto de la factura coincidan en producto, cantidad y almacén con el DTE (§6)."""
	problemas: list[str] = []
	almacen_limpio = _texto_limpio(almacen_esperado)
	esperadas: list[Mapping[str, Any]] = []
	for prod in productos_esperados or ():
		asignaciones = prod.get("asignaciones_original") if es_nota_credito else None
		if asignaciones:
			for asig in asignaciones:
				esperadas.append(
					{
						"item_code": prod.get("item_code"),
						"cantidad": asig.get("cantidad"),
						"sales_invoice_item": asig.get("sales_invoice_item"),
					}
				)
		else:
			esperadas.append(prod)
	actuales = [fila for fila in (items_factura or ()) if _texto_limpio(fila.get("item_code"))]

	if len(actuales) != len(esperadas):
		problemas.append(
			f"La factura tiene {len(actuales)} fila(s) de producto y el DTE tiene {len(esperadas)}."
		)
		return problemas

	for indice, (esp, act) in enumerate(zip(esperadas, actuales, strict=False), start=1):
		esp_code = _texto_limpio(esp.get("item_code"))
		act_code = _texto_limpio(act.get("item_code"))
		if act_code != esp_code:
			problemas.append(f"La fila {indice} de producto tiene «{act_code}» y el DTE indica «{esp_code}».")
			continue

		esp_qty = _decimal_exacto(esp.get("cantidad"))
		if es_nota_credito:
			esp_qty = -esp_qty
		act_qty = _decimal_exacto(act.get("qty"))
		if act_qty != esp_qty:
			problemas.append(
				f"La fila {indice} de «{esp_code}» tiene cantidad {_formatear_cantidad(act_qty)} "
				f"y el DTE indica {_formatear_cantidad(esp_qty)}."
			)

		act_wh = _texto_limpio(act.get("warehouse"))
		if almacen_limpio and act_wh != almacen_limpio:
			problemas.append(
				f"La fila {indice} de «{esp_code}» tiene almacén «{act_wh or '(vacío)'}» "
				f"y debe usar «{almacen_limpio}»."
			)

		esp_sii = _texto_limpio(esp.get("sales_invoice_item")) if es_nota_credito else ""
		if esp_sii:
			act_sii = _texto_limpio(act.get("sales_invoice_item"))
			if act_sii != esp_sii:
				problemas.append(
					f"La fila {indice} de «{esp_code}» referencia la fila original «{act_sii or '(vacía)'}» "
					f"y debe referenciar «{esp_sii}»."
				)

	return problemas


def verificar_costo_venta_en_gl_y_sle(
	gl_entries: Iterable[Mapping[str, Any]],
	sles: Iterable[Mapping[str, Any]],
	*,
	cuenta_costo_venta: str | None,
	cuenta_inventario: str | None,
	es_nota_credito: bool = False,
	formatear_importe: Callable[[Decimal], str] | None = None,
) -> tuple[Decimal, list[str]]:
	"""Comprueba tras contabilizar que el GL de costo de venta e inventario cuadre con los SLE (§6)."""
	fmt = formatear_importe or _formatear_por_defecto
	problemas: list[str] = []
	entradas_gl = list(gl_entries or ())
	entradas_sle = list(sles or ())

	suma_sle = redondear_importe(
		sum((_decimal_exacto(sle.get("stock_value_difference")) for sle in entradas_sle), Decimal("0"))
	)
	total_sle = suma_sle if es_nota_credito else -suma_sle
	if not entradas_sle:
		problemas.append("La factura con actualización de inventario no generó movimientos de existencias.")
		return total_sle, problemas

	cuenta_costo = _texto_limpio(cuenta_costo_venta)
	cuenta_inv = _texto_limpio(cuenta_inventario)
	if not cuenta_costo:
		problemas.append("Falta la cuenta de costo de venta de la empresa para verificar el libro mayor.")
	if not cuenta_inv:
		problemas.append("Falta la cuenta de inventario del almacén de ventas para verificar el libro mayor.")
	if problemas:
		return total_sle, problemas

	monto_costo = CERO
	monto_inventario = CERO
	for entry in entradas_gl:
		cuenta = _texto_limpio(entry.get("account"))
		debe = redondear_importe(entry.get("debit"))
		haber = redondear_importe(entry.get("credit"))
		if cuenta == cuenta_costo:
			monto_costo += (haber - debe) if es_nota_credito else (debe - haber)
		if cuenta == cuenta_inv:
			monto_inventario += (debe - haber) if es_nota_credito else (haber - debe)

	if monto_costo != monto_inventario:
		if es_nota_credito:
			problemas.append(
				f"El Haber de costo de venta ({fmt(monto_costo)}) no coincide con "
				f"el Debe de inventario ({fmt(monto_inventario)})."
			)
		else:
			problemas.append(
				f"El Debe de costo de venta ({fmt(monto_costo)}) no coincide con "
				f"el Haber de inventario ({fmt(monto_inventario)})."
			)

	if monto_costo != total_sle or monto_inventario != total_sle:
		problemas.append(
			f"El costo de venta en el libro mayor ({fmt(monto_costo)}) no coincide con "
			f"el valor de los movimientos de inventario ({fmt(total_sle)})."
		)

	if suma_sle == CERO:
		problemas.append("El valor de los movimientos de inventario de la factura es cero.")
	elif not es_nota_credito and suma_sle > CERO:
		problemas.append(
			"Los movimientos de inventario de la venta tienen signo positivo en lugar de salida de existencias."
		)
	elif es_nota_credito and suma_sle < CERO:
		problemas.append(
			"Los movimientos de inventario de la devolución tienen signo negativo en lugar de entrada de existencias."
		)

	return total_sle, problemas


def ordenar_dtes_lote_cronologico(
	dtes: Sequence[str],
	cabeceras: Mapping[str, Mapping[str, Any]],
	*,
	periodos: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[str]:
	"""Ordena los DTE de venta de una tanda por ``posting_date``/``posting_time`` resueltas y ``numero_control`` (§8)."""
	mapa_periodos = periodos or {}

	def _clave(dte_name: str) -> tuple[str, str, str, str]:
		cab = cabeceras.get(dte_name) or {}
		periodo_nombre = _texto_limpio(cab.get("periodo"))
		per = mapa_periodos.get(periodo_nombre) if periodo_nombre else None
		anio = int(per["anio"]) if per and per.get("anio") is not None else None
		mes = int(per["mes"]) if per and per.get("mes") is not None else None
		try:
			posting_date, posting_time = resolver_posting_date_y_time(
				cab.get("fecha_emision"),
				cab.get("hora_emision"),
				anio,
				mes,
			)
		except ErrorMapeoFactura:
			posting_date = "9999-12-31"
			posting_time = normalizar_posting_time(cab.get("hora_emision"))
		control = _texto_limpio(cab.get("numero_control"))
		return (posting_date, posting_time, control, dte_name)

	return sorted(dtes, key=_clave)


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
