"""Servicio de vista previa de la partida contable de un DTE de venta (KF-13.1b / 13.1c)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import frappe
from erpnext.accounts.party import find_party_account
from erpnext.stock import get_warehouse_account_map
from erpnext.stock.stock_ledger import get_previous_sle
from erpnext.stock.utils import _get_incoming_rate
from frappe import _
from frappe.utils import fmt_money

from kontaflow_sv.bandeja.reglas import ESTADO_CONTABILIZADO, ESTADO_DESCARTADO
from kontaflow_sv.configuracion.cuentas_enlace import PAPELES_POR_CLAVE
from kontaflow_sv.configuracion.inventario import CAMPO_ALMACEN_VENTAS
from kontaflow_sv.factura_venta.reglas import (
	repartir_ingreso_productos,
	resolver_posting_date_y_time,
)
from kontaflow_sv.ingesta.dte_venta import DOCTYPE_DTE_VENTA, TIPO_FEX, TIPO_NC
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.partida.reglas import CERO, redondear_importe
from kontaflow_sv.partida.servicio import _a_decimal
from kontaflow_sv.partida.venta import (
	TIPOS_DTE_SALIDA_INVENTARIO,
	_decimal_exacto,
	_formatear_cantidad,
	asignar_filas_venta_original,
	construir_item_code,
	construir_partida_venta,
	dte_mueve_inventario,
	es_linea_producto,
	evaluar_devolucion_inventario,
	evaluar_productos_inventario,
	evaluar_venta_original_nota_credito,
	extraer_tipo_item_exportacion,
	resolver_codigo_venta_original,
)
from kontaflow_sv.usuarios.espacio import verificar_empresa_trabajo

_CLAVES_PAPELES_EMPRESA: tuple[str, ...] = (
	"clientes",
	"ventas",
	"iva_debito_consumidor",
	"iva_debito_contribuyentes",
	"iva_percibido_por_pagar",
	"iva_retenido",
	"renta_retenida_a_favor",
	"tributos_especiales_por_pagar",
	"costo_venta",
	"inventario",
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

_CAMPOS_ITEM_INVENTARIO: list[str] = [
	"name",
	"item_name",
	"stock_uom",
	"disabled",
	"is_stock_item",
	"has_serial_no",
	"has_batch_no",
	"valuation_method",
]


def _cuentas_enlace_empresa_venta(company: str) -> dict[str, str | None]:
	"""Lee las cuentas de enlace de ventas de la empresa desde ``PAPELES_POR_CLAVE``."""
	campos = [PAPELES_POR_CLAVE[clave].campo for clave in _CLAVES_PAPELES_EMPRESA]
	valores = frappe.db.get_value("Company", company, campos, as_dict=True) or {}
	return {clave: (valores.get(PAPELES_POR_CLAVE[clave].campo) or None) for clave in _CLAVES_PAPELES_EMPRESA}


def _resolver_cuenta_cxc(cliente: str | None, company: str, cuenta_empresa: str | None) -> str | None:
	if cliente:
		return find_party_account("Customer", cliente, company) or cuenta_empresa or None
	return cuenta_empresa or None


def _resolver_cuenta_inventario(
	company: str,
	almacen_ventas: str | None,
	cuenta_defecto: str | None,
) -> str | None:
	"""Resuelve la cuenta de inventario que usará ERPNext para el almacén de ventas."""
	if almacen_ventas:
		mapa = get_warehouse_account_map(company) or {}
		entrada = mapa.get(almacen_ventas)
		if isinstance(entrada, dict):
			cuenta = entrada.get("account") or None
		else:
			cuenta = getattr(entrada, "account", None) or None
		if cuenta:
			return cuenta
	return cuenta_defecto or None


def _cargar_nombres_unidades(codigos: set[int]) -> dict[int, str]:
	"""Busca los nombres legibles en CAT-014 para los códigos de unidad de medida del DTE."""
	if not codigos:
		return {}
	claves_busqueda = sorted({str(c) for c in codigos} | {f"{c:02d}" for c in codigos})
	filas = frappe.get_all(
		"KontaFlow Catalogo Hacienda",
		filters={"catalogo": "CAT-014", "codigo": ["in", claves_busqueda]},
		fields=["codigo", "descripcion"],
		limit_page_length=0,
	)
	resultado: dict[int, str] = {}
	for fila in filas:
		try:
			num = int(str(fila.get("codigo") or "").strip())
		except ValueError:
			continue
		desc = str(fila.get("descripcion") or "").strip()
		if desc:
			resultado[num] = desc
	return resultado


def precision_y_redondeo_factura_venta(moneda: str | None = None) -> tuple[int, str | None]:
	"""Lee de ERPNext la precisión de ``Sales Invoice Item.amount`` y el ``rounding_method`` del sistema."""
	precision = 2
	rounding_method: str | None = None
	if not getattr(getattr(frappe, "local", None), "site", None):
		return precision, rounding_method
	get_meta = getattr(frappe, "get_meta", None)
	if callable(get_meta):
		meta = get_meta("Sales Invoice Item")
		df = meta.get_field("amount") if meta else None
		if df:
			from frappe.model.meta import get_field_precision

			precision = int(get_field_precision(df, currency=moneda) or 2)
	get_sys = getattr(frappe, "get_system_settings", None)
	if callable(get_sys):
		rounding_method = get_sys("rounding_method") or None
	return precision, rounding_method


def resolver_fecha_hora_factura(doc: Any) -> tuple[str, str]:
	"""Determina ``(posting_date, posting_time)`` normalizados de la factura que se creará para el DTE."""
	anio: int | None = None
	mes: int | None = None
	if doc.get("periodo"):
		periodo_info = frappe.db.get_value("KontaFlow Periodo", doc.periodo, ["anio", "mes"], as_dict=True)
		if periodo_info:
			anio = int(periodo_info.anio)
			mes = int(periodo_info.mes)
	return resolver_posting_date_y_time(doc.fecha_emision, doc.get("hora_emision"), anio, mes)


def _cargar_productos_info(item_codes: list[str]) -> dict[str, dict[str, Any]]:
	unicos = sorted({c for c in item_codes if c})
	if not unicos:
		return {}
	filas = frappe.get_all(
		"Item",
		filters={"name": ["in", unicos]},
		fields=_CAMPOS_ITEM_INVENTARIO,
		limit_page_length=0,
	)
	return {str(fila["name"]): dict(fila) for fila in filas}


def _construir_items_dte(doc: Any) -> list[dict[str, Any]]:
	filas = list(doc.get("items") or [])
	codigos_unidad: set[int] = set()
	for fila in filas:
		uni = fila.get("uni_medida")
		if uni is not None and not isinstance(uni, bool):
			try:
				codigos_unidad.add(int(uni))
			except TypeError, ValueError:
				pass
	nombres_unidad = _cargar_nombres_unidades(codigos_unidad)

	salida: list[dict[str, Any]] = []
	for indice, fila in enumerate(filas, start=1):
		uni = fila.get("uni_medida")
		uni_nombre: str | None = None
		if uni is not None and not isinstance(uni, bool):
			try:
				uni_nombre = nombres_unidad.get(int(uni))
			except TypeError, ValueError:
				uni_nombre = None
		salida.append(
			{
				"num_item": fila.get("num_item") or indice,
				"tipo_item": fila.get("tipo_item"),
				"codigo": fila.get("codigo"),
				"cantidad": _decimal_exacto(fila.get("cantidad")),
				"uni_medida": uni,
				"uni_medida_nombre": uni_nombre,
				"venta_gravada": _decimal_exacto(fila.get("venta_gravada")),
				"venta_exenta": _decimal_exacto(fila.get("venta_exenta")),
				"venta_no_suj": _decimal_exacto(fila.get("venta_no_suj")),
			}
		)
	return salida


def _evaluar_inventario_contabilizado(
	doc: Any,
	items_dte: list[dict[str, Any]],
	*,
	abbr: str,
	tipo_item_expor: int | None,
) -> dict[str, Any]:
	"""Toma el costo real desde los ``Stock Ledger Entry`` de la factura contabilizada."""
	filas_producto = [
		fila
		for fila in items_dte
		if es_linea_producto(doc.tipo_dte, fila.get("tipo_item"), tipo_item_expor=tipo_item_expor)
	]
	if not filas_producto:
		return {
			"tiene_productos": False,
			"productos": [],
			"costo_total": CERO,
			"problemas": [],
			"estimado": False,
		}

	sles = frappe.get_all(
		"Stock Ledger Entry",
		filters={
			"voucher_type": "Sales Invoice",
			"voucher_no": doc.factura_venta,
			"is_cancelled": 0,
		},
		fields=["item_code", "actual_qty", "stock_value_difference", "qty_after_transaction"],
		limit_page_length=0,
	)

	costo_real_total = redondear_importe(
		abs(sum((_decimal_exacto(sle.get("stock_value_difference")) for sle in sles), Decimal("0")))
	)

	acumulado_sle: dict[str, dict[str, Decimal]] = {}
	for sle in sles:
		code = str(sle.get("item_code") or "")
		if not code:
			continue
		entrada = acumulado_sle.setdefault(
			code,
			{
				"qty": Decimal("0"),
				"svd": Decimal("0"),
				"qty_after": _decimal_exacto(sle.get("qty_after_transaction")),
			},
		)
		entrada["qty"] += abs(_decimal_exacto(sle.get("actual_qty")))
		entrada["svd"] += abs(_decimal_exacto(sle.get("stock_value_difference")))
		entrada["qty_after"] = _decimal_exacto(sle.get("qty_after_transaction"))

	item_codes = [construir_item_code(abbr, fila.get("codigo")) for fila in filas_producto]
	productos_info = _cargar_productos_info(item_codes)

	productos_salida: list[dict[str, Any]] = []
	for fila, item_code in zip(filas_producto, item_codes, strict=False):
		info = productos_info.get(item_code) if item_code else None
		sle_info = acumulado_sle.get(item_code) if item_code else None
		cantidad = fila["cantidad"]
		tasa: Decimal | None = None
		costo_linea: Decimal | None = None
		existencias: Decimal | None = None
		if sle_info and sle_info["qty"] > 0:
			tasa = sle_info["svd"] / sle_info["qty"]
			costo_linea = redondear_importe(tasa * cantidad)
			existencias = sle_info["qty_after"]
		productos_salida.append(
			{
				"num_item": fila["num_item"],
				"codigo": str(fila.get("codigo") or "").strip(),
				"item_code": item_code or None,
				"item_name": (info or {}).get("item_name") or None,
				"cantidad": cantidad,
				"uni_medida": fila.get("uni_medida"),
				"uni_medida_nombre": fila.get("uni_medida_nombre"),
				"stock_uom": (info or {}).get("stock_uom") or None,
				"existencias": existencias,
				"costo_unitario": tasa,
				"costo_total": costo_linea,
				"problema": None,
			}
		)

	return {
		"tiene_productos": True,
		"productos": productos_salida,
		"costo_total": costo_real_total,
		"problemas": [],
		"estimado": False,
	}


def _cargar_cabecera_venta_original(company: str, codigo_generacion: str) -> dict[str, Any] | None:
	"""Busca el DTE de venta original de la misma empresa y los datos clave de su factura."""
	original = frappe.db.get_value(
		DOCTYPE_DTE_VENTA,
		{"company": company, "codigo_generacion": codigo_generacion},
		["name", "numero_control", "tipo_dte", "codigo_generacion", "estado", "factura_venta"],
		as_dict=True,
	)
	if not original:
		return None

	datos_original = dict(original)
	factura = (datos_original.get("factura_venta") or "").strip() or None
	datos_original["factura_docstatus"] = None
	datos_original["factura_customer"] = None
	datos_original["factura_posting_date"] = None
	datos_original["factura_posting_time"] = None
	datos_original["factura_outstanding_amount"] = None
	datos_original["factura_update_stock"] = 0
	datos_original["factura_is_return"] = 0

	if factura:
		inv_info = frappe.db.get_value(
			"Sales Invoice",
			factura,
			[
				"docstatus",
				"customer",
				"posting_date",
				"posting_time",
				"outstanding_amount",
				"update_stock",
				"is_return",
			],
			as_dict=True,
		)
		if inv_info:
			datos_original["factura_docstatus"] = int(inv_info.get("docstatus", 0))
			datos_original["factura_customer"] = (inv_info.get("customer") or "").strip() or None
			datos_original["factura_posting_date"] = inv_info.get("posting_date")
			datos_original["factura_posting_time"] = inv_info.get("posting_time")
			datos_original["factura_outstanding_amount"] = inv_info.get("outstanding_amount")
			datos_original["factura_update_stock"] = int(inv_info.get("update_stock") or 0)
			datos_original["factura_is_return"] = int(inv_info.get("is_return") or 0)
		else:
			datos_original["factura_docstatus"] = -1

	return datos_original


def _cargar_venta_original_para_devolucion(
	company: str,
	codigo_generacion: str,
	*,
	factura_actual: str | None = None,
) -> tuple[
	dict[str, Any] | None,
	list[dict[str, Any]],
	dict[str, Decimal],
	list[dict[str, Any]],
	dict[str, Decimal],
]:
	"""Busca el DTE de venta original, sus SLE, sus filas de producto y lo ya devuelto por otras 05."""
	datos_original = _cargar_cabecera_venta_original(company, codigo_generacion)
	if not datos_original:
		return None, [], {}, [], {}

	factura = (datos_original.get("factura_venta") or "").strip() or None
	update_stock = int(datos_original.get("factura_update_stock") or 0)

	if (
		(datos_original.get("tipo_dte") or "").strip() not in TIPOS_DTE_SALIDA_INVENTARIO
		or datos_original.get("estado") != ESTADO_CONTABILIZADO
		or not factura
		or datos_original.get("factura_docstatus") != 1
		or not update_stock
	):
		return datos_original, [], {}, [], {}

	sles = frappe.get_all(
		"Stock Ledger Entry",
		filters={
			"voucher_type": "Sales Invoice",
			"voucher_no": factura,
			"is_cancelled": 0,
		},
		fields=["item_code", "actual_qty", "stock_value_difference", "voucher_detail_no"],
		limit_page_length=0,
	)

	filas_original = frappe.get_all(
		"Sales Invoice Item",
		filters={"parent": factura, "item_code": ["is", "set"]},
		fields=["name", "idx", "item_code", "qty", "rate"],
		limit_page_length=0,
	)

	filtros_dev: dict[str, Any] = {
		"return_against": factura,
		"is_return": 1,
		"docstatus": 1,
	}
	if factura_actual:
		filtros_dev["name"] = ["!=", factura_actual]

	facturas_dev = frappe.get_all(
		"Sales Invoice",
		filters=filtros_dev,
		pluck="name",
		limit_page_length=0,
	)
	devuelto_previo: dict[str, Decimal] = {}
	devuelto_previo_por_fila: dict[str, Decimal] = {}
	if facturas_dev:
		filas_dev = frappe.get_all(
			"Sales Invoice Item",
			filters={"parent": ["in", facturas_dev], "item_code": ["is", "set"]},
			fields=["item_code", "qty", "sales_invoice_item"],
			limit_page_length=0,
		)
		for fila_dev in filas_dev:
			code = str(fila_dev.get("item_code") or "").strip()
			qty_abs = abs(_decimal_exacto(fila_dev.get("qty")))
			if code:
				devuelto_previo[code] = devuelto_previo.get(code, Decimal("0")) + qty_abs
			ref_fila = str(fila_dev.get("sales_invoice_item") or "").strip()
			if ref_fila:
				devuelto_previo_por_fila[ref_fila] = (
					devuelto_previo_por_fila.get(ref_fila, Decimal("0")) + qty_abs
				)

	return (
		datos_original,
		[dict(sle) for sle in sles],
		devuelto_previo,
		[dict(fila) for fila in filas_original],
		devuelto_previo_por_fila,
	)


def _evaluar_venta_original_dte_nc(
	doc: Any,
	*,
	total_nota: Decimal,
) -> dict[str, Any]:
	"""Evalúa la venta original de una 05 sin devolución de inventario (o ya contabilizada)."""
	if doc.estado == ESTADO_CONTABILIZADO and doc.get("factura_venta"):
		inv_nc = (
			frappe.db.get_value(
				"Sales Invoice",
				doc.factura_venta,
				["return_against", "update_outstanding_for_self"],
				as_dict=True,
			)
			or {}
		)
		ra = (inv_nc.get("return_against") or "").strip() or None
		uofs = inv_nc.get("update_outstanding_for_self")
		venta_orig: dict[str, Any] | None = None
		if ra:
			orig_dte = frappe.db.get_value(
				DOCTYPE_DTE_VENTA,
				{"company": doc.company, "factura_venta": ra},
				["name", "numero_control"],
				as_dict=True,
			)
			if orig_dte:
				venta_orig = dict(orig_dte)
		return evaluar_venta_original_nota_credito(
			venta_original=venta_orig,
			company=doc.company,
			ya_contabilizada=True,
			factura_actual_return_against=ra,
			factura_actual_update_outstanding_for_self=int(uofs) if uofs is not None else None,
		)

	relacionados = [
		{
			"tipo_documento": fila.get("tipo_documento"),
			"tipo_generacion": fila.get("tipo_generacion"),
			"numero_documento": fila.get("numero_documento"),
		}
		for fila in (doc.get("documentos_relacionados") or [])
	]
	codigo_original, error_rel = resolver_codigo_venta_original(relacionados)
	venta_original: dict[str, Any] | None = None
	if error_rel is None and codigo_original:
		venta_original = _cargar_cabecera_venta_original(doc.company, codigo_original)

	fecha_hora_nota = resolver_fecha_hora_factura(doc)
	return evaluar_venta_original_nota_credito(
		documentos_relacionados=relacionados,
		venta_original=venta_original,
		company=doc.company,
		cliente_nota=(doc.get("cliente") or "").strip() or None,
		fecha_hora_nota=fecha_hora_nota,
		total_nota=total_nota,
		con_devolucion_inventario=False,
	)


def _evaluar_devolucion_dte_venta(
	doc: Any,
	items_dte: list[dict[str, Any]],
	*,
	abbr: str,
	almacen_ventas: str | None,
	metodo_valuacion_empresa: str | None,
	base_ventas: Decimal | None = None,
	total_nota: Decimal | None = None,
	formatear_importe: Any = None,
	moneda: str | None = None,
) -> dict[str, Any]:
	"""Evalúa una 05 con devolución: SLE originales en PEPS/UEPS y ``_get_incoming_rate`` en Moving Average."""
	filas_producto = [fila for fila in items_dte if es_linea_producto(TIPO_NC, fila.get("tipo_item"))]
	if not filas_producto:
		return {
			"tiene_productos": False,
			"productos": [],
			"costo_total": CERO,
			"problemas": [],
			"estimado": True,
			"factura_venta_original": None,
		}

	relacionados = [
		{
			"tipo_documento": fila.get("tipo_documento"),
			"tipo_generacion": fila.get("tipo_generacion"),
			"numero_documento": fila.get("numero_documento"),
		}
		for fila in (doc.get("documentos_relacionados") or [])
	]
	codigo_original, error_rel = resolver_codigo_venta_original(relacionados)

	venta_original: dict[str, Any] | None = None
	sles_original: list[dict[str, Any]] = []
	devuelto_previo: dict[str, Decimal] = {}
	filas_original: list[dict[str, Any]] = []
	devuelto_previo_por_fila: dict[str, Decimal] = {}
	if error_rel is None and codigo_original:
		factura_actual = (doc.get("factura_venta") or "").strip() or None
		(
			venta_original,
			sles_original,
			devuelto_previo,
			filas_original,
			devuelto_previo_por_fila,
		) = _cargar_venta_original_para_devolucion(
			doc.company,
			codigo_original,
			factura_actual=factura_actual,
		)

	item_codes = [construir_item_code(abbr, fila.get("codigo")) for fila in filas_producto]
	productos_info = _cargar_productos_info(item_codes)

	vm_limpio = (metodo_valuacion_empresa or "").strip()
	venta_original_valida = (
		error_rel is None
		and venta_original is not None
		and (venta_original.get("tipo_dte") or "").strip() in TIPOS_DTE_SALIDA_INVENTARIO
		and venta_original.get("estado") == ESTADO_CONTABILIZADO
		and bool((venta_original.get("factura_venta") or "").strip())
		and venta_original.get("factura_docstatus") == 1
		and bool(int(venta_original.get("factura_update_stock") or 0))
	)

	asignaciones_reparto = (
		asignar_filas_venta_original(
			items_dte,
			abbr=abbr,
			filas_factura_original=filas_original,
			devuelto_previo_por_item=devuelto_previo,
			devuelto_previo_por_fila=devuelto_previo_por_fila,
		)
		if venta_original_valida and filas_original
		else {}
	)
	rates_devolucion_por_linea: dict[int, Decimal] = {}
	if base_ventas is not None and base_ventas >= CERO:
		lineas_reparto = [
			{
				"es_producto": es_linea_producto(TIPO_NC, fila.get("tipo_item")),
				"num_item": fila["num_item"],
				"cantidad": fila["cantidad"],
				"venta_gravada": fila.get("venta_gravada"),
				"venta_exenta": fila.get("venta_exenta"),
				"venta_no_suj": fila.get("venta_no_suj"),
				"asignaciones_original": asignaciones_reparto.get(fila["num_item"]) or [],
			}
			for fila in items_dte
		]
		precision_importe, rounding_method = precision_y_redondeo_factura_venta(moneda)
		reparto = repartir_ingreso_productos(
			base_ventas,
			lineas_reparto,
			precision_importe=precision_importe,
			rounding_method=rounding_method,
		)
		for fp in reparto["filas_producto"]:
			if fp.get("num_item") is not None:
				rates_devolucion_por_linea[int(fp["num_item"])] = fp["rate"]

	tasas_promedio_por_item: dict[str, Decimal] = {}
	if vm_limpio == "Moving Average" and almacen_ventas and venta_original_valida:
		cantidades_por_item: dict[str, Decimal] = {}
		for fila, item_code in zip(filas_producto, item_codes, strict=False):
			if not item_code or item_code not in productos_info:
				continue
			info = productos_info[item_code]
			if (
				int(bool(info.get("disabled")))
				or not int(bool(info.get("is_stock_item")))
				or int(bool(info.get("has_serial_no")))
				or int(bool(info.get("has_batch_no")))
			):
				continue
			cantidades_por_item[item_code] = (
				cantidades_por_item.get(item_code, Decimal("0")) + fila["cantidad"]
			)
		if cantidades_por_item:
			posting_date, posting_time = resolver_fecha_hora_factura(doc)
			for item_code, cantidad_total in cantidades_por_item.items():
				tasa = _get_incoming_rate(
					{
						"item_code": item_code,
						"warehouse": almacen_ventas,
						"posting_date": posting_date,
						"posting_time": posting_time,
						"qty": -float(cantidad_total),
						"company": doc.company,
						"voucher_type": "Sales Invoice",
					},
					raise_error_if_no_rate=False,
					fallbacks=True,
				)
				tasas_promedio_por_item[item_code] = _decimal_exacto(tasa)

	fecha_hora_nota = resolver_fecha_hora_factura(doc)
	evaluacion = evaluar_devolucion_inventario(
		items_dte,
		abbr=abbr,
		company=doc.company,
		almacen_ventas=almacen_ventas,
		metodo_valuacion_empresa=metodo_valuacion_empresa,
		documentos_relacionados=relacionados,
		venta_original=venta_original,
		sles_venta_original=sles_original,
		devuelto_previo_por_item=devuelto_previo,
		productos_info=productos_info,
		filas_factura_original=filas_original or None,
		devuelto_previo_por_fila=devuelto_previo_por_fila,
		tasas_promedio_por_item=tasas_promedio_por_item,
		rates_devolucion_por_linea=rates_devolucion_por_linea,
		formatear_importe=formatear_importe,
		cliente_nota=(doc.get("cliente") or "").strip() or None,
		fecha_hora_nota=fecha_hora_nota,
		total_nota=total_nota,
	)
	return {**evaluacion, "estimado": True}


def _evaluar_inventario_dte_venta(
	doc: Any,
	*,
	abbr: str,
	almacen_ventas: str | None,
	metodo_valuacion_empresa: str | None,
	base_ventas: Decimal | None = None,
	total_nota: Decimal | None = None,
	formatear_importe: Any = None,
	moneda: str | None = None,
) -> dict[str, Any]:
	"""Lee los datos de inventario de ERPNext y evalúa productos, existencias y costo del DTE."""
	tipo_item_expor = (
		extraer_tipo_item_exportacion(doc.get("dte_original")) if doc.tipo_dte == TIPO_FEX else None
	)
	items_dte = _construir_items_dte(doc)

	if doc.estado == ESTADO_CONTABILIZADO and doc.get("factura_venta"):
		return _evaluar_inventario_contabilizado(
			doc,
			items_dte,
			abbr=abbr,
			tipo_item_expor=tipo_item_expor,
		)

	if doc.tipo_dte == TIPO_NC:
		return _evaluar_devolucion_dte_venta(
			doc,
			items_dte,
			abbr=abbr,
			almacen_ventas=almacen_ventas,
			metodo_valuacion_empresa=metodo_valuacion_empresa,
			base_ventas=base_ventas,
			total_nota=total_nota,
			formatear_importe=formatear_importe,
			moneda=moneda,
		)

	if doc.tipo_dte == TIPO_FEX and tipo_item_expor is None:
		evaluacion = evaluar_productos_inventario(
			doc.tipo_dte,
			items_dte,
			abbr=abbr,
			company=doc.company,
			almacen_ventas=almacen_ventas,
			metodo_valuacion_empresa=metodo_valuacion_empresa,
			tipo_item_expor=None,
		)
		return {**evaluacion, "estimado": True}

	filas_producto = [
		fila
		for fila in items_dte
		if es_linea_producto(doc.tipo_dte, fila.get("tipo_item"), tipo_item_expor=tipo_item_expor)
	]
	if not filas_producto:
		return {
			"tiene_productos": False,
			"productos": [],
			"costo_total": CERO,
			"problemas": [],
			"estimado": True,
		}

	item_codes = [construir_item_code(abbr, fila.get("codigo")) for fila in filas_producto]
	productos_info = _cargar_productos_info(item_codes)

	cantidades_por_item: dict[str, Decimal] = {}
	for fila, item_code in zip(filas_producto, item_codes, strict=False):
		if not item_code or item_code not in productos_info:
			continue
		info = productos_info[item_code]
		if (
			int(bool(info.get("disabled")))
			or not int(bool(info.get("is_stock_item")))
			or int(bool(info.get("has_serial_no")))
			or int(bool(info.get("has_batch_no")))
		):
			continue
		cantidades_por_item[item_code] = cantidades_por_item.get(item_code, Decimal("0")) + fila["cantidad"]

	existencias_por_item: dict[str, Decimal] = {}
	tasas_por_item: dict[str, Decimal] = {}

	if almacen_ventas and cantidades_por_item:
		posting_date, posting_time = resolver_fecha_hora_factura(doc)
		for item_code, cantidad_total in cantidades_por_item.items():
			sle_previo = get_previous_sle(
				{
					"item_code": item_code,
					"warehouse": almacen_ventas,
					"posting_date": posting_date,
					"posting_time": posting_time,
				}
			)
			existencias_por_item[item_code] = _decimal_exacto((sle_previo or {}).get("qty_after_transaction"))
			tasa = _get_incoming_rate(
				{
					"item_code": item_code,
					"warehouse": almacen_ventas,
					"posting_date": posting_date,
					"posting_time": posting_time,
					"qty": -float(cantidad_total),
					"company": doc.company,
					"voucher_type": "Sales Invoice",
				},
				raise_error_if_no_rate=False,
			)
			tasas_por_item[item_code] = _decimal_exacto(tasa)

	evaluacion = evaluar_productos_inventario(
		doc.tipo_dte,
		items_dte,
		abbr=abbr,
		company=doc.company,
		almacen_ventas=almacen_ventas,
		metodo_valuacion_empresa=metodo_valuacion_empresa,
		productos_info=productos_info,
		existencias_por_item=existencias_por_item,
		tasas_por_item=tasas_por_item,
		tipo_item_expor=tipo_item_expor,
		comprobar_existencias=True,
	)
	return {**evaluacion, "estimado": True}


def calcular_partida_dte_venta(doc: Any) -> tuple[dict[str, Any], str]:
	"""Calcula la partida contable propuesta (con ``Decimal``) y la moneda para un DTE de venta ya cargado."""
	cuentas_empresa = _cuentas_enlace_empresa_venta(doc.company)
	company_info = (
		frappe.db.get_value(
			"Company",
			doc.company,
			[
				"abbr",
				"default_currency",
				"enable_perpetual_inventory",
				"valuation_method",
				CAMPO_ALMACEN_VENTAS,
			],
			as_dict=True,
		)
		or {}
	)
	cliente = (doc.cliente or "").strip() or None
	cuenta_cxc = _resolver_cuenta_cxc(cliente, doc.company, cuentas_empresa["clientes"])

	lleva_inventario = bool(int(company_info.get("enable_perpetual_inventory") or 0))
	almacen_ventas = (company_info.get(CAMPO_ALMACEN_VENTAS) or "").strip() or None
	devolucion_producto = bool(int(doc.get("devolucion_producto") or 0))

	importes = {campo: _a_decimal(doc.get(campo)) for campo in _CAMPOS_IMPORTES_DTE}
	moneda = company_info.get("default_currency") or doc.moneda or "USD"

	def _formatear(valor: Decimal) -> str:
		return fmt_money(str(valor), precision=2, currency=moneda)

	inventario: dict[str, Any] | None = None
	cuenta_inventario = cuentas_empresa["inventario"]
	total_nota = redondear_importe(importes["total_pagar"])
	if dte_mueve_inventario(
		doc.tipo_dte,
		lleva_inventario=lleva_inventario,
		devolucion_producto=devolucion_producto,
	):
		cuenta_inventario = _resolver_cuenta_inventario(
			doc.company,
			almacen_ventas,
			cuentas_empresa["inventario"],
		)
		inventario = _evaluar_inventario_dte_venta(
			doc,
			abbr=str(company_info.get("abbr") or ""),
			almacen_ventas=almacen_ventas,
			metodo_valuacion_empresa=company_info.get("valuation_method"),
			base_ventas=redondear_importe(importes["sub_total"]),
			total_nota=total_nota,
			formatear_importe=_formatear,
			moneda=moneda,
		)

	venta_original_nc: dict[str, Any] | None = None
	if doc.tipo_dte == TIPO_NC:
		evaluado_en_devolucion = (
			doc.estado != ESTADO_CONTABILIZADO
			and inventario is not None
			and bool(inventario.get("tiene_productos"))
		)
		if not evaluado_en_devolucion:
			venta_original_nc = _evaluar_venta_original_dte_nc(doc, total_nota=total_nota)

	cuentas = {
		"clientes": cuenta_cxc,
		"ventas": cuentas_empresa["ventas"],
		"iva_debito_consumidor": cuentas_empresa["iva_debito_consumidor"],
		"iva_debito_contribuyentes": cuentas_empresa["iva_debito_contribuyentes"],
		"iva_percibido_por_pagar": cuentas_empresa["iva_percibido_por_pagar"],
		"iva_retenido": cuentas_empresa["iva_retenido"],
		"renta_retenida_a_favor": cuentas_empresa["renta_retenida_a_favor"],
		"tributos_especiales_por_pagar": cuentas_empresa["tributos_especiales_por_pagar"],
		"costo_venta": cuentas_empresa["costo_venta"],
		"inventario": cuenta_inventario,
	}

	tributos = [
		{
			"codigo": fila.codigo,
			"descripcion": fila.descripcion,
			"valor": _a_decimal(fila.valor),
		}
		for fila in (doc.get("tributos") or [])
	]

	resultado = construir_partida_venta(
		doc.tipo_dte,
		importes,
		tributos,
		cuentas,
		tiene_cliente=bool(cliente),
		formatear_importe=_formatear,
		inventario=inventario,
		venta_original_nc=venta_original_nc,
	)
	return resultado, moneda


def _formatear_costo_unitario(valor: Decimal) -> str:
	"""Formatea un costo unitario con entre 2 y 4 decimales significativos."""
	redondeado = valor.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
	texto = f"{redondeado:.4f}".rstrip("0")
	if texto.endswith("."):
		return f"{texto}00"
	parte_dec = texto.split(".", 1)[1]
	if len(parte_dec) < 2:
		return f"{texto}{'0' * (2 - len(parte_dec))}"
	return texto


def _serializar_producto(producto: dict[str, Any]) -> dict[str, Any]:
	return {
		"num_item": producto["num_item"],
		"codigo": producto["codigo"],
		"item_code": producto["item_code"],
		"item_name": producto["item_name"],
		"cantidad": _formatear_cantidad(producto["cantidad"]),
		"uni_medida": producto["uni_medida"],
		"uni_medida_nombre": producto["uni_medida_nombre"],
		"stock_uom": producto["stock_uom"],
		"existencias": (
			_formatear_cantidad(producto["existencias"]) if producto["existencias"] is not None else None
		),
		"costo_unitario": (
			_formatear_costo_unitario(producto["costo_unitario"])
			if producto["costo_unitario"] is not None
			else None
		),
		"costo_total": (
			f"{redondear_importe(producto['costo_total']):.2f}"
			if producto["costo_total"] is not None
			else None
		),
		"problema": producto["problema"],
	}


def vista_previa_partida_venta(dte: str) -> dict[str, Any]:
	"""Calcula al vuelo la vista previa de la partida contable para un DTE de venta (solo lectura)."""
	if not dte or not isinstance(dte, str):
		frappe.throw(_("Indique el DTE de venta."), title=_("DTE obligatorio"))
	if not frappe.db.exists(DOCTYPE_DTE_VENTA, dte):
		frappe.throw(_("El DTE de venta indicado no existe."), frappe.DoesNotExistError)

	doc = frappe.get_doc(DOCTYPE_DTE_VENTA, dte)
	if not _tiene_acceso(doc.company):
		frappe.throw(_("No tiene acceso a la empresa del DTE indicado."), frappe.PermissionError)
	verificar_empresa_trabajo(doc.company)
	frappe.has_permission(DOCTYPE_DTE_VENTA, "read", doc=doc, throw=True)

	if doc.estado == ESTADO_DESCARTADO:
		frappe.throw(_("El DTE está descartado: no tiene partida."), frappe.ValidationError)

	resultado, moneda = calcular_partida_dte_venta(doc)

	respuesta: dict[str, Any] = {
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
		"info": resultado.get("info") or [],
	}
	productos = resultado.get("productos") or []
	if productos:
		respuesta["productos"] = [_serializar_producto(p) for p in productos]
	return respuesta
