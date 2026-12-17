"""Reglas puras para construir y validar la partida contable propuesta de un DTE de venta (KF-13.1b / 13.1c).

No accede a la base de datos: recibe importes ``Decimal`` y cuentas ya resueltas para que tanto la
vista previa como la creación de la factura de venta en borrador reutilicen las mismas reglas.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from decimal import Decimal, InvalidOperation
from typing import Any

from kontaflow_sv.configuracion.cuentas_enlace import PAPELES_POR_CLAVE
from kontaflow_sv.configuracion.inventario import etiqueta_corta_metodo_valuacion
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
	"CONCEPTO_COSTO_VENTA_ESTIMADO",
	"ESTADO_CUADRADA",
	"ESTADO_DESCUADRADA",
	"ESTADO_INCOMPLETA",
	"MENSAJE_FEX_SIN_TIPO_ITEM_EXPOR",
	"MENSAJE_NO_GRAVADO",
	"MENSAJE_SIN_ALMACEN_VENTAS",
	"MENSAJE_SIN_CLIENTE",
	"NOMBRES_TRIBUTOS_RESUMEN",
	"TIPOS_ITEM_PRODUCTO",
	"asignar_filas_venta_original",
	"construir_item_code",
	"construir_partida_venta",
	"dte_mueve_inventario",
	"es_linea_producto",
	"evaluar_devolucion_inventario",
	"evaluar_productos_inventario",
	"extraer_tipo_item_exportacion",
	"resolver_codigo_venta_original",
	"resumir_sles_venta_original",
	"signo_venta",
]

SIGNOS_VENTA: dict[str, int] = {
	TIPO_FE: 1,
	TIPO_CCF: 1,
	TIPO_NC: -1,
	TIPO_ND: 1,
	TIPO_FEX: 1,
}

TIPOS_DTE_SALIDA_INVENTARIO: frozenset[str] = frozenset({TIPO_FE, TIPO_CCF, TIPO_FEX})
TIPOS_ITEM_PRODUCTO: frozenset[int] = frozenset({1, 3})

CONCEPTO_COSTO_VENTA_ESTIMADO = "Costo de venta (estimado)"

MENSAJE_SIN_CLIENTE = (
	"El DTE no tiene cliente enlazado. Se usa la cuenta de clientes por defecto de la empresa."
)
MENSAJE_NO_GRAVADO = "Lo no gravado se registra en la cuenta de ventas; verifique si corresponde."
MENSAJE_SIN_ALMACEN_VENTAS = "Configure el almacén de ventas de la empresa."
MENSAJE_FEX_SIN_TIPO_ITEM_EXPOR = (
	"El DTE de exportación no indica si vende bienes o servicios (tipoItemExpor): "
	"no se puede calcular el costo de venta."
)
TIPO_GENERACION_ELECTRONICO = 2
_ESTADO_DTE_CONTABILIZADO = "Contabilizado"


def signo_venta(tipo_dte: str) -> int:
	"""Devuelve ``+1`` para 01, 03, 06 y 11, y ``-1`` para 05 (nota de crédito)."""
	try:
		return SIGNOS_VENTA[tipo_dte]
	except KeyError as exc:
		raise ValueError(f"Tipo de DTE de venta sin signo definido: {tipo_dte!r}") from exc


def dte_mueve_inventario(
	tipo_dte: str,
	*,
	lleva_inventario: bool,
	devolucion_producto: bool = False,
) -> bool:
	"""Indica si el DTE debe descontar o revertir inventario y registrar costo de venta."""
	if not lleva_inventario:
		return False
	if tipo_dte in TIPOS_DTE_SALIDA_INVENTARIO:
		return True
	if tipo_dte == TIPO_NC:
		return bool(devolucion_producto)
	return False


def extraer_tipo_item_exportacion(dte_original: str | Mapping[str, Any] | None) -> int | None:
	"""Extrae ``emisor.tipoItemExpor`` del JSON original de una FEX (tipo 11)."""
	if not dte_original:
		return None
	if isinstance(dte_original, str):
		try:
			datos = json.loads(dte_original)
		except ValueError, TypeError:
			return None
	elif isinstance(dte_original, Mapping):
		datos = dte_original
	else:
		return None

	if not isinstance(datos, Mapping):
		return None
	emisor = datos.get("emisor")
	if not isinstance(emisor, Mapping):
		return None
	return _entero_opcional(emisor.get("tipoItemExpor"))


def _entero_opcional(valor: Any) -> int | None:
	if valor is None or isinstance(valor, bool):
		return None
	if isinstance(valor, int):
		return valor
	texto = _texto_limpio(valor)
	if not texto:
		return None
	try:
		return int(texto)
	except ValueError:
		return None


def _decimal_exacto(valor: Any) -> Decimal:
	if valor is None or valor == "":
		return Decimal("0")
	if isinstance(valor, Decimal):
		return valor
	try:
		return Decimal(str(valor))
	except InvalidOperation, ValueError:
		return Decimal("0")


def _formatear_cantidad(valor: Decimal) -> str:
	normalizado = valor.normalize()
	texto = format(normalizado, "f")
	if "." in texto:
		texto = texto.rstrip("0").rstrip(".")
	return texto or "0"


def es_linea_producto(
	tipo_dte: str,
	tipo_item: Any,
	*,
	tipo_item_expor: Any = None,
) -> bool:
	"""Indica si una línea del DTE corresponde a un bien de inventario (tipos 1 y 3).

	En la FEX (tipo 11) las líneas no traen ``tipoItem``: usa ``emisor.tipoItemExpor``.
	"""
	valor = tipo_item_expor if tipo_dte == TIPO_FEX else tipo_item
	codigo_tipo = _entero_opcional(valor)
	return codigo_tipo in TIPOS_ITEM_PRODUCTO


def construir_item_code(abbr: str, codigo: Any) -> str:
	"""Construye ``<abreviatura>-<código>`` quitando espacios al inicio y al final del código."""
	codigo_limpio = _texto_limpio(codigo)
	if not codigo_limpio:
		return ""
	prefijo = _texto_limpio(abbr)
	return f"{prefijo}-{codigo_limpio}" if prefijo else codigo_limpio


def _agregar_problema_unico(problemas: list[str], mensaje: str) -> None:
	if mensaje and mensaje not in problemas:
		problemas.append(mensaje)


def _validar_producto_base(
	*,
	num_item: int,
	codigo_limpio: str,
	item_code: str,
	company: str,
	vm_empresa: str,
	info: Mapping[str, Any] | None,
) -> str | None:
	"""Valida reglas comunes de un ítem de inventario (código, existencia, estado y valuación)."""
	if not codigo_limpio:
		return f"La línea {num_item} es un bien sin código: no se puede buscar en el inventario."
	if info is None:
		return f"El producto {codigo_limpio} no existe en el inventario de {company} (se buscó {item_code})."
	if int(bool(info.get("disabled"))):
		return f"El producto {item_code} está deshabilitado."
	if not int(bool(info.get("is_stock_item"))):
		return f"El producto {item_code} no es de existencias."
	if int(bool(info.get("has_serial_no"))) or int(bool(info.get("has_batch_no"))):
		return f"El producto {item_code} usa series o lotes y no se admite todavía."
	vm_item = _texto_limpio(info.get("valuation_method"))
	if vm_item and vm_item != vm_empresa:
		etiqueta_item = etiqueta_corta_metodo_valuacion(vm_item)
		etiqueta_emp = etiqueta_corta_metodo_valuacion(vm_empresa) or "sin definir"
		return (
			f"El producto {item_code} tiene su propio método de valuación ({etiqueta_item}), "
			f"distinto del de la empresa ({etiqueta_emp}). Déjelo vacío en el producto."
		)
	return None


def _extraer_filas_producto(
	tipo_dte: str,
	items: Iterable[Mapping[str, Any]],
	*,
	abbr: str,
	tipo_item_expor: Any = None,
) -> list[dict[str, Any]]:
	filas_producto: list[dict[str, Any]] = []
	for indice, fila in enumerate(items or (), start=1):
		if not es_linea_producto(tipo_dte, fila.get("tipo_item"), tipo_item_expor=tipo_item_expor):
			continue
		num_item = _entero_opcional(fila.get("num_item")) or indice
		codigo_limpio = _texto_limpio(fila.get("codigo"))
		cantidad = _decimal_exacto(fila.get("cantidad"))
		filas_producto.append(
			{
				"num_item": num_item,
				"codigo": codigo_limpio,
				"item_code": construir_item_code(abbr, codigo_limpio),
				"cantidad": cantidad,
				"uni_medida": fila.get("uni_medida"),
				"uni_medida_nombre": _texto_limpio(fila.get("uni_medida_nombre")) or None,
				"rate": fila.get("rate"),
			}
		)
	return filas_producto


def resolver_codigo_venta_original(
	documentos_relacionados: Iterable[Mapping[str, Any]] | None,
) -> tuple[str | None, str | None]:
	"""Devuelve ``(codigo_generacion, None)`` del único relacionado electrónico o ``(None, problema)``."""
	electronicos: list[Mapping[str, Any]] = [
		fila
		for fila in (documentos_relacionados or ())
		if _entero_opcional(fila.get("tipo_generacion")) == TIPO_GENERACION_ELECTRONICO
	]
	if not electronicos:
		return (
			None,
			"La nota de crédito con devolución no tiene un documento relacionado electrónico.",
		)
	if len(electronicos) > 1:
		return (
			None,
			"La nota de crédito con devolución tiene varios documentos relacionados electrónicos; solo se admite uno.",
		)
	codigo = _texto_limpio(electronicos[0].get("numero_documento"))
	if not codigo:
		return (
			None,
			"El documento relacionado electrónico de la nota de crédito no indica el código de generación.",
		)
	return codigo, None


def resumir_sles_venta_original(
	sles: Iterable[Mapping[str, Any]] | None,
) -> dict[str, dict[str, Decimal]]:
	"""Agrupa los ``Stock Ledger Entry`` de la factura original por ``item_code``."""
	acumulado: dict[str, dict[str, Decimal]] = {}
	for sle in sles or ():
		item_code = _texto_limpio(sle.get("item_code"))
		if not item_code:
			continue
		entrada = acumulado.setdefault(
			item_code,
			{"cantidad": Decimal("0"), "costo_total": Decimal("0")},
		)
		entrada["cantidad"] += abs(_decimal_exacto(sle.get("actual_qty")))
		entrada["costo_total"] += abs(_decimal_exacto(sle.get("stock_value_difference")))

	for entrada in acumulado.values():
		qty = entrada["cantidad"]
		entrada["costo_unitario"] = entrada["costo_total"] / qty if qty > 0 else Decimal("0")
	return acumulado


def _resumir_sles_por_fila(
	sles: Iterable[Mapping[str, Any]] | None,
) -> dict[str, Decimal]:
	"""Calcula ``|stock_value_difference / actual_qty|`` por ``voucher_detail_no``."""
	acumulado: dict[str, dict[str, Decimal]] = {}
	for sle in sles or ():
		detalle = _texto_limpio(sle.get("voucher_detail_no"))
		if not detalle:
			continue
		entrada = acumulado.setdefault(
			detalle,
			{"cantidad": Decimal("0"), "costo_total": Decimal("0")},
		)
		entrada["cantidad"] += abs(_decimal_exacto(sle.get("actual_qty")))
		entrada["costo_total"] += abs(_decimal_exacto(sle.get("stock_value_difference")))

	resultado: dict[str, Decimal] = {}
	for detalle, entrada in acumulado.items():
		qty = entrada["cantidad"]
		if qty > Decimal("0"):
			resultado[detalle] = entrada["costo_total"] / qty
	return resultado


def _construir_saldos_venta_original(
	filas_factura_original: Iterable[Mapping[str, Any]] | None,
	*,
	devuelto_previo_por_item: Mapping[str, Any] | None = None,
	devuelto_previo_por_fila: Mapping[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
	"""Construye el saldo disponible por fila original (ordenado por ``idx``) restando devoluciones previas."""
	mapa_devuelto_previo = devuelto_previo_por_item or {}
	mapa_devuelto_fila = devuelto_previo_por_fila or {}
	saldos_por_item: dict[str, list[dict[str, Any]]] = {}
	ordenadas = sorted(
		filas_factura_original or (),
		key=lambda r: (int(r.get("idx") or 0), _texto_limpio(r.get("name"))),
	)
	devuelto_en_filas_por_item: dict[str, Decimal] = {}
	for orig_fila in ordenadas:
		code = _texto_limpio(orig_fila.get("item_code"))
		row_name = _texto_limpio(orig_fila.get("name"))
		if not code or not row_name:
			continue
		qty_orig = abs(_decimal_exacto(orig_fila.get("qty")))
		dev_fila = abs(_decimal_exacto(mapa_devuelto_fila.get(row_name)))
		devuelto_en_filas_por_item[code] = devuelto_en_filas_por_item.get(code, Decimal("0")) + dev_fila
		saldos_por_item.setdefault(code, []).append(
			{
				"name": row_name,
				"qty": qty_orig,
				"disponible": max(Decimal("0"), qty_orig - dev_fila),
				"rate": _decimal_exacto(orig_fila.get("rate")),
			}
		)
	for code, filas_orig in saldos_por_item.items():
		dev_total = abs(_decimal_exacto(mapa_devuelto_previo.get(code)))
		excedente = dev_total - devuelto_en_filas_por_item.get(code, Decimal("0"))
		for orig_row in filas_orig:
			if excedente <= Decimal("0"):
				break
			if orig_row["disponible"] <= Decimal("0"):
				continue
			descontar = min(excedente, orig_row["disponible"])
			orig_row["disponible"] -= descontar
			excedente -= descontar
	return saldos_por_item


def _asignar_desde_saldos(
	saldos_item: list[dict[str, Any]],
	cantidad: Decimal,
) -> list[dict[str, Any]]:
	"""Consume ``cantidad`` de ``saldos_item`` en orden y devuelve las asignaciones."""
	restante = cantidad
	asignaciones: list[dict[str, Any]] = []
	for orig_row in saldos_item:
		if restante <= Decimal("0"):
			break
		if orig_row["disponible"] <= Decimal("0"):
			continue
		tomar = min(restante, orig_row["disponible"])
		orig_row["disponible"] -= tomar
		restante -= tomar
		asignaciones.append(
			{
				"sales_invoice_item": orig_row["name"],
				"cantidad": tomar,
				"rate_original": orig_row["rate"],
			}
		)
	return asignaciones


def asignar_filas_venta_original(
	items: Iterable[Mapping[str, Any]],
	*,
	abbr: str,
	filas_factura_original: Iterable[Mapping[str, Any]] | None,
	devuelto_previo_por_item: Mapping[str, Any] | None = None,
	devuelto_previo_por_fila: Mapping[str, Any] | None = None,
) -> dict[int, list[dict[str, Any]]]:
	"""Calcula las asignaciones por ``num_item`` de una 05 contra las filas de la factura original."""
	if not filas_factura_original:
		return {}
	saldos_por_item = _construir_saldos_venta_original(
		filas_factura_original,
		devuelto_previo_por_item=devuelto_previo_por_item,
		devuelto_previo_por_fila=devuelto_previo_por_fila,
	)
	filas_producto = _extraer_filas_producto(TIPO_NC, items, abbr=abbr)
	resultado: dict[int, list[dict[str, Any]]] = {}
	for fila in filas_producto:
		item_code = fila["item_code"]
		if not item_code or item_code not in saldos_por_item:
			continue
		asigs = _asignar_desde_saldos(saldos_por_item[item_code], fila["cantidad"])
		if asigs:
			resultado[fila["num_item"]] = asigs
	return resultado


def evaluar_devolucion_inventario(
	items: Iterable[Mapping[str, Any]],
	*,
	abbr: str,
	company: str,
	almacen_ventas: str | None,
	metodo_valuacion_empresa: str | None,
	documentos_relacionados: Iterable[Mapping[str, Any]] | None = None,
	venta_original: Mapping[str, Any] | None = None,
	sles_venta_original: Iterable[Mapping[str, Any]] | None = None,
	devuelto_previo_por_item: Mapping[str, Any] | None = None,
	productos_info: Mapping[str, Mapping[str, Any]] | None = None,
	filas_factura_original: Iterable[Mapping[str, Any]] | None = None,
	devuelto_previo_por_fila: Mapping[str, Any] | None = None,
	tasas_promedio_por_item: Mapping[str, Any] | None = None,
	rates_devolucion_por_linea: Mapping[int, Any] | None = None,
	formatear_importe: Callable[[Decimal], str] | None = None,
) -> dict[str, Any]:
	"""Evalúa de forma pura la devolución de inventario de una nota de crédito (05) según el §7.

	En PEPS/UEPS el costo unitario se toma de los ``Stock Ledger Entry`` de la factura original
	(``stock_value_difference / actual_qty`` en valor absoluto). En ``Moving Average`` se usa la
	tasa vigente de ``tasas_promedio_por_item`` con respaldo al costo original si es 0.
	Si recibe ``filas_factura_original``, reparte la cantidad devuelta por orden (``idx``) restando
	lo ya devuelto por fila y valida (salvo en ``Moving Average``) que el precio devuelto no supere
	el de la fila original.
	"""
	fmt = formatear_importe or _formatear_por_defecto
	filas_producto = _extraer_filas_producto(TIPO_NC, items, abbr=abbr)
	if not filas_producto:
		return {
			"tiene_productos": False,
			"productos": [],
			"costo_total": CERO,
			"problemas": [],
			"factura_venta_original": None,
		}

	mapa_productos = productos_info or {}
	mapa_devuelto_previo = devuelto_previo_por_item or {}
	mapa_devuelto_fila = devuelto_previo_por_fila or {}
	mapa_tasas_promedio = tasas_promedio_por_item or {}
	mapa_rates_devolucion = rates_devolucion_por_linea or {}
	almacen_limpio = _texto_limpio(almacen_ventas)
	vm_empresa = _texto_limpio(metodo_valuacion_empresa)

	problemas: list[str] = []
	if not almacen_limpio:
		_agregar_problema_unico(problemas, MENSAJE_SIN_ALMACEN_VENTAS)

	codigo_original, problema_original = resolver_codigo_venta_original(documentos_relacionados)
	if problema_original is None:
		if venta_original is None:
			problema_original = (
				f"No se encontró la venta original ({codigo_original}) en la empresa {company}."
			)
		else:
			nombre_orig = _texto_limpio(venta_original.get("name")) or codigo_original
			tipo_orig = _texto_limpio(venta_original.get("tipo_dte"))
			if tipo_orig not in TIPOS_DTE_SALIDA_INVENTARIO:
				problema_original = (
					f"El documento relacionado {nombre_orig} es de tipo {tipo_orig or 'desconocido'}; "
					"la devolución solo admite ventas de tipo 01, 03 o 11."
				)
			elif _texto_limpio(
				venta_original.get("estado")
			) != _ESTADO_DTE_CONTABILIZADO or not _texto_limpio(venta_original.get("factura_venta")):
				problema_original = f"La venta original {nombre_orig} no está contabilizada."
			elif not int(bool(venta_original.get("factura_update_stock"))):
				problema_original = f"La venta original {nombre_orig} no movió inventario."

	if problema_original:
		_agregar_problema_unico(problemas, problema_original)

	factura_venta_original = (
		_texto_limpio(venta_original.get("factura_venta")) or None
		if problema_original is None and venta_original is not None
		else None
	)
	orig_por_item = resumir_sles_venta_original(sles_venta_original) if problema_original is None else {}
	costo_por_fila = _resumir_sles_por_fila(sles_venta_original) if problema_original is None else {}

	usar_filas_original = filas_factura_original is not None and problema_original is None
	saldos_por_item: dict[str, list[dict[str, Any]]] = (
		_construir_saldos_venta_original(
			filas_factura_original,
			devuelto_previo_por_item=mapa_devuelto_previo,
			devuelto_previo_por_fila=mapa_devuelto_fila,
		)
		if usar_filas_original
		else {}
	)

	cantidades_por_item: dict[str, Decimal] = {}
	for fila in filas_producto:
		item_code = fila["item_code"]
		if not item_code or item_code not in mapa_productos:
			continue
		cantidades_por_item[item_code] = cantidades_por_item.get(item_code, Decimal("0")) + fila["cantidad"]

	productos_salida: list[dict[str, Any]] = []
	costo_total = CERO

	for fila in filas_producto:
		num_item = fila["num_item"]
		codigo_limpio = fila["codigo"]
		item_code = fila["item_code"]
		cantidad = fila["cantidad"]
		info = mapa_productos.get(item_code) if item_code else None

		problema_fila = _validar_producto_base(
			num_item=num_item,
			codigo_limpio=codigo_limpio,
			item_code=item_code,
			company=company,
			vm_empresa=vm_empresa,
			info=info,
		)
		costo_unitario: Decimal | None = None
		costo_linea: Decimal | None = None
		asignaciones_original: list[dict[str, Any]] = []

		if problema_fila is None and not almacen_limpio:
			problema_fila = MENSAJE_SIN_ALMACEN_VENTAS
		elif problema_fila is None and problema_original is not None:
			problema_fila = problema_original
		elif problema_fila is None:
			datos_orig = orig_por_item.get(item_code)
			if not datos_orig or datos_orig["cantidad"] <= Decimal("0"):
				problema_fila = f"El producto {item_code} no estaba en la venta original."
			else:
				vendido = datos_orig["cantidad"]
				ya_devuelto = abs(_decimal_exacto(mapa_devuelto_previo.get(item_code)))
				disponible = max(Decimal("0"), vendido - ya_devuelto)
				cantidad_acumulada = cantidades_por_item.get(item_code, cantidad)
				if cantidad_acumulada > disponible:
					if ya_devuelto > Decimal("0"):
						problema_fila = (
							f"La cantidad devuelta de {item_code} ({_formatear_cantidad(cantidad_acumulada)}) "
							"supera el saldo pendiente de devolver de la venta original "
							f"({_formatear_cantidad(disponible)}; se vendieron {_formatear_cantidad(vendido)} "
							f"y ya se devolvieron {_formatear_cantidad(ya_devuelto)})."
						)
					else:
						problema_fila = (
							f"La cantidad devuelta de {item_code} ({_formatear_cantidad(cantidad_acumulada)}) "
							f"supera la vendida en la venta original ({_formatear_cantidad(vendido)})."
						)
				else:
					if usar_filas_original:
						asignaciones_original = _asignar_desde_saldos(
							saldos_por_item.get(item_code, []),
							cantidad,
						)
						rate_dev_raw = (
							mapa_rates_devolucion[num_item]
							if num_item in mapa_rates_devolucion
							else fila.get("rate")
						)
						if vm_empresa != "Moving Average" and rate_dev_raw is not None:
							rate_dev = _decimal_exacto(rate_dev_raw)
							for asig in asignaciones_original:
								rate_orig = asig["rate_original"]
								if rate_orig > Decimal("0") and rate_dev > rate_orig:
									problema_fila = (
										f"El precio devuelto de {item_code} ({fmt(rate_dev)}) "
										f"supera el de la venta original ({fmt(rate_orig)})."
									)
									break

					if problema_fila is None:
						if vm_empresa == "Moving Average":
							tasa_ma = _decimal_exacto(mapa_tasas_promedio.get(item_code))
							costo_unitario = (
								tasa_ma if tasa_ma > Decimal("0") else datos_orig["costo_unitario"]
							)
							costo_linea = redondear_importe(costo_unitario * cantidad)
						elif asignaciones_original:
							costo_asignaciones = Decimal("0")
							cantidad_asignada = Decimal("0")
							for asig in asignaciones_original:
								tasa_fila = costo_por_fila.get(
									asig["sales_invoice_item"],
									datos_orig["costo_unitario"],
								)
								costo_asignaciones += tasa_fila * asig["cantidad"]
								cantidad_asignada += asig["cantidad"]
							if cantidad > cantidad_asignada:
								costo_asignaciones += (cantidad - cantidad_asignada) * datos_orig[
									"costo_unitario"
								]
							costo_linea = redondear_importe(costo_asignaciones)
							costo_unitario = (
								costo_asignaciones / cantidad if cantidad > Decimal("0") else Decimal("0")
							)
						else:
							costo_unitario = datos_orig["costo_unitario"]
							costo_linea = redondear_importe(costo_unitario * cantidad)
						if costo_linea <= CERO:
							problema_fila = (
								f"El producto {item_code} no tiene costo registrado en el inventario."
							)
						else:
							costo_total += costo_linea

		if problema_fila:
			_agregar_problema_unico(problemas, problema_fila)

		salida_prod: dict[str, Any] = {
			"num_item": num_item,
			"codigo": codigo_limpio,
			"item_code": item_code or None,
			"item_name": _texto_limpio(info.get("item_name")) if info else None,
			"cantidad": cantidad,
			"uni_medida": fila["uni_medida"],
			"uni_medida_nombre": fila["uni_medida_nombre"],
			"stock_uom": _texto_limpio(info.get("stock_uom")) if info else None,
			"existencias": None,
			"costo_unitario": costo_unitario,
			"costo_total": costo_linea,
			"problema": problema_fila,
		}
		if asignaciones_original:
			salida_prod["asignaciones_original"] = asignaciones_original
		productos_salida.append(salida_prod)

	return {
		"tiene_productos": True,
		"productos": productos_salida,
		"costo_total": redondear_importe(costo_total),
		"problemas": problemas,
		"factura_venta_original": factura_venta_original,
	}


def evaluar_productos_inventario(
	tipo_dte: str,
	items: Iterable[Mapping[str, Any]],
	*,
	abbr: str,
	company: str,
	almacen_ventas: str | None,
	metodo_valuacion_empresa: str | None,
	productos_info: Mapping[str, Mapping[str, Any]] | None = None,
	existencias_por_item: Mapping[str, Any] | None = None,
	tasas_por_item: Mapping[str, Any] | None = None,
	tipo_item_expor: Any = None,
	comprobar_existencias: bool = True,
) -> dict[str, Any]:
	"""Evalúa de forma pura las líneas de producto, existencias y costo estimado de un DTE de venta."""
	if tipo_dte == TIPO_FEX and _entero_opcional(tipo_item_expor) is None:
		return {
			"tiene_productos": False,
			"productos": [],
			"costo_total": CERO,
			"problemas": [MENSAJE_FEX_SIN_TIPO_ITEM_EXPOR],
		}

	filas_producto = _extraer_filas_producto(
		tipo_dte,
		items,
		abbr=abbr,
		tipo_item_expor=tipo_item_expor,
	)

	if not filas_producto:
		return {
			"tiene_productos": False,
			"productos": [],
			"costo_total": CERO,
			"problemas": [],
		}

	mapa_productos = productos_info or {}
	mapa_existencias = existencias_por_item or {}
	mapa_tasas = tasas_por_item or {}
	almacen_limpio = _texto_limpio(almacen_ventas)
	vm_empresa = _texto_limpio(metodo_valuacion_empresa)

	problemas: list[str] = []
	if not almacen_limpio:
		_agregar_problema_unico(problemas, MENSAJE_SIN_ALMACEN_VENTAS)

	# Primera pasada: sumar cantidades por producto válido para comprobar existencias acumuladas.
	cantidades_por_item: dict[str, Decimal] = {}
	for fila in filas_producto:
		item_code = fila["item_code"]
		if not item_code:
			continue
		info = mapa_productos.get(item_code)
		if info is None:
			continue
		cantidades_por_item[item_code] = cantidades_por_item.get(item_code, Decimal("0")) + fila["cantidad"]

	productos_salida: list[dict[str, Any]] = []
	costo_total = CERO

	for fila in filas_producto:
		num_item = fila["num_item"]
		codigo_limpio = fila["codigo"]
		item_code = fila["item_code"]
		cantidad = fila["cantidad"]
		info = mapa_productos.get(item_code) if item_code else None

		problema_fila = _validar_producto_base(
			num_item=num_item,
			codigo_limpio=codigo_limpio,
			item_code=item_code,
			company=company,
			vm_empresa=vm_empresa,
			info=info,
		)
		existencias: Decimal | None = None
		costo_unitario: Decimal | None = None
		costo_linea: Decimal | None = None

		if problema_fila is None and almacen_limpio:
			existencias = _decimal_exacto(mapa_existencias.get(item_code))
			cantidad_acumulada = cantidades_por_item.get(item_code, cantidad)
			if comprobar_existencias and existencias < cantidad_acumulada:
				problema_fila = (
					f"Existencias insuficientes de {item_code}: hay {_formatear_cantidad(existencias)}, "
					f"se venden {_formatear_cantidad(cantidad_acumulada)}."
				)
			else:
				tasa_cruda = mapa_tasas.get(item_code)
				costo_unitario = _decimal_exacto(tasa_cruda)
				costo_linea = redondear_importe(costo_unitario * cantidad)
				if costo_linea <= CERO:
					problema_fila = f"El producto {item_code} no tiene costo registrado en el inventario."
				else:
					costo_total += costo_linea
		elif problema_fila is None and not almacen_limpio:
			problema_fila = MENSAJE_SIN_ALMACEN_VENTAS

		if problema_fila:
			_agregar_problema_unico(problemas, problema_fila)

		productos_salida.append(
			{
				"num_item": num_item,
				"codigo": codigo_limpio,
				"item_code": item_code or None,
				"item_name": _texto_limpio(info.get("item_name")) if info else None,
				"cantidad": cantidad,
				"uni_medida": fila["uni_medida"],
				"uni_medida_nombre": fila["uni_medida_nombre"],
				"stock_uom": _texto_limpio(info.get("stock_uom")) if info else None,
				"existencias": existencias,
				"costo_unitario": costo_unitario,
				"costo_total": costo_linea,
				"problema": problema_fila,
			}
		)

	return {
		"tiene_productos": True,
		"productos": productos_salida,
		"costo_total": redondear_importe(costo_total),
		"problemas": problemas,
	}


def construir_partida_venta(
	tipo_dte: str,
	importes: Mapping[str, Any],
	tributos: Iterable[Mapping[str, Any]] = (),
	cuentas: Mapping[str, str | None] | None = None,
	*,
	tiene_cliente: bool = True,
	formatear_importe: Callable[[Decimal], str] | None = None,
	inventario: Mapping[str, Any] | None = None,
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
	  ``tributos_especiales_por_pagar``, y opcionalmente ``costo_venta`` e ``inventario``.
	- ``tiene_cliente``: ``False`` si el DTE no tiene ``Customer`` enlazado.
	- ``formatear_importe``: función opcional para dar formato a las cifras en los mensajes.
	- ``inventario``: resultado de ``evaluar_productos_inventario`` (con clave opcional
	  ``estimado``) cuando el DTE mueve inventario.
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

	problemas_inventario: list[str] = list(inventario.get("problemas") or ()) if inventario else []
	productos_inventario: list[dict[str, Any]] = []
	if inventario and inventario.get("tiene_productos"):
		productos_inventario = list(inventario.get("productos") or ())
		cuenta_costo_venta = _texto_limpio(mapa_cuentas.get("costo_venta")) or None
		cuenta_inventario = _texto_limpio(mapa_cuentas.get("inventario")) or None

		if cuenta_costo_venta is None and "costo_venta" not in papeles_faltantes:
			papeles_faltantes.append("costo_venta")
		if cuenta_inventario is None and "inventario" not in papeles_faltantes:
			papeles_faltantes.append("inventario")

		costo_total = redondear_importe(inventario.get("costo_total"))
		if costo_total > CERO and not problemas_inventario:
			es_estimado = bool(inventario.get("estimado", True))
			concepto_costo = (
				CONCEPTO_COSTO_VENTA_ESTIMADO if es_estimado else PAPELES_POR_CLAVE["costo_venta"].etiqueta
			)
			_agregar_linea(
				lineas,
				papeles_faltantes,
				clave="costo_venta",
				concepto=concepto_costo,
				cuenta=cuenta_costo_venta,
				papel_faltante="costo_venta",
				importe_con_signo=costo_total * factor,
				lado_natural="debe",
			)
			_agregar_linea(
				lineas,
				papeles_faltantes,
				clave="inventario",
				concepto=PAPELES_POR_CLAVE["inventario"].etiqueta,
				cuenta=cuenta_inventario,
				papel_faltante="inventario",
				importe_con_signo=costo_total * factor,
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
	completa = not papeles_faltantes and not problemas_inventario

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

	for problema_inv in problemas_inventario:
		_agregar_problema_unico(problemas, problema_inv)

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
		"productos": productos_inventario,
		"factura_venta_original": (
			_texto_limpio(inventario.get("factura_venta_original")) or None if inventario else None
		),
	}
