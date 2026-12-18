"""Servicio de factura de venta en borrador y control antes de contabilizar (KF-13.1b)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import frappe
from frappe import _
from frappe.utils import flt, fmt_money, now_datetime

from kontaflow_sv.bandeja.reglas import (
	ACCION_CONTABILIZACION,
	ACCION_FACTURA_CANCELADA,
	ACCION_FACTURA_CREADA,
	ACCION_FACTURA_ELIMINADA,
	ESTADO_APROBADO,
	ESTADO_CONTABILIZADO,
	ESTADO_EN_REVISION,
	ESTADOS_POR_REVISAR,
	ROLES_CONTABILIZACION,
	ErrorTransicionDTE,
	validar_periodo_editable,
)
from kontaflow_sv.bandeja.servicio import (
	DOCTYPE_PERIODO,
	_bloquear_periodos,
	_cargar_dte_bloqueado_coherente,
	_leer_cabecera_dte_autorizado,
)
from kontaflow_sv.configuracion.cuentas_enlace import PAPELES_POR_CLAVE
from kontaflow_sv.configuracion.inventario import CAMPO_ALMACEN_VENTAS
from kontaflow_sv.factura_venta.reglas import (
	CAMPOS_FACTURA_VENTA,
	DOCTYPE_DTE_VENTA,
	DOCTYPE_FACTURA_VENTA,
	MENSAJE_ENLACE_MANUAL,
	MENSAJE_SIN_CLIENTE_FACTURA,
	MENSAJE_SIN_PERMISO_ITEM_INVENTARIO,
	TITULO_FACTURA_NO_COINCIDE,
	ErrorMapeoFactura,
	comparar_factura_venta_con_partida,
	formatear_lista_problemas_html,
	formatear_mensaje_rechazo_contabilizacion,
	mapear_partida_a_factura_venta,
	partida_tiene_costo_inventario,
	resolver_posting_date_y_time,
	validar_campos_factura_venta_dte,
	validar_filas_producto_factura_venta,
	validar_return_against_factura_venta,
	verificar_costo_venta_en_gl_y_sle,
	verificar_cuadre_gl,
	verificar_cxc_en_gl,
)
from kontaflow_sv.ingesta.dte_venta import TIPO_FEX
from kontaflow_sv.partida.reglas import ESTADO_CUADRADA
from kontaflow_sv.partida.servicio_venta import (
	_resolver_cuenta_inventario,
	calcular_partida_dte_venta,
	precision_y_redondeo_factura_venta,
)
from kontaflow_sv.partida.venta import (
	extraer_tipo_item_exportacion,
	signo_venta,
)
from kontaflow_sv.periodo.servicio import mensaje_conflicto_concurrente


def instalar_campos_factura_venta() -> None:
	"""Crea o actualiza el campo personalizado ``kf_dte_venta`` en ``Sales Invoice`` de forma idempotente."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(CAMPOS_FACTURA_VENTA, update=True)


def _formateador_moneda(moneda: str):
	def _formatear(valor: Decimal) -> str:
		return fmt_money(str(valor), precision=2, currency=moneda)

	return _formatear


def _bloquear_dte_venta_con_periodo(dte_name: str):
	"""Bloquea período → DTE de venta y devuelve ``(dte_doc, info_periodo)`` o ``(None, None)``."""
	periodo_previo = frappe.db.get_value(DOCTYPE_DTE_VENTA, dte_name, "periodo")
	if periodo_previo is None and not frappe.db.exists(DOCTYPE_DTE_VENTA, dte_name):
		return None, None

	periodos = _bloquear_periodos([periodo_previo])
	dte_doc = _cargar_dte_bloqueado_coherente(dte_name, periodo_previo, doctype=DOCTYPE_DTE_VENTA)
	info_periodo = periodos.get(dte_doc.periodo) if dte_doc.periodo else None
	return dte_doc, info_periodo


def _validar_periodo_info_editable(info_periodo: Any) -> None:
	if info_periodo:
		try:
			validar_periodo_editable(info_periodo.name, info_periodo.estado, info_periodo.titulo)
		except ErrorTransicionDTE as exc:
			frappe.throw(str(exc), title=_("Período no editable"))


def crear_factura_venta(dte: str) -> dict[str, Any]:
	"""Crea una ``Sales Invoice`` en borrador desde un DTE de venta y pasa el DTE a «Aprobado»."""
	try:
		previo = _leer_cabecera_dte_autorizado(dte, doctype=DOCTYPE_DTE_VENTA)
		periodos = _bloquear_periodos([previo.periodo])
		doc = _cargar_dte_bloqueado_coherente(dte, previo.periodo, doctype=DOCTYPE_DTE_VENTA)

		usuario = frappe.session.user
		es_admin = usuario == "Administrator"
		roles = frappe.get_roles(usuario)
		if not es_admin and not (ROLES_CONTABILIZACION & set(roles)):
			frappe.throw(
				_("Su rol no tiene permiso para crear la factura de venta desde el DTE."),
				frappe.PermissionError,
			)

		if doc.factura_venta:
			frappe.throw(
				_("El DTE ya tiene la factura de venta «{0}» enlazada.").format(doc.factura_venta),
				title=_("Factura ya creada"),
			)

		if doc.estado not in ESTADOS_POR_REVISAR:
			frappe.throw(
				_(
					"No puede crear la factura de venta de un DTE en estado «{0}»; "
					"solo se admiten DTE en «Recibido» o «En revisión»."
				).format(doc.estado),
				title=_("Estado no permitido"),
			)

		info_periodo = periodos.get(doc.periodo) if doc.periodo else None
		if info_periodo:
			try:
				validar_periodo_editable(info_periodo.name, info_periodo.estado, info_periodo.titulo)
			except ErrorTransicionDTE as exc:
				frappe.throw(str(exc), title=_("Período no editable"))

		cliente = (doc.cliente or "").strip()
		if not cliente:
			frappe.throw(_(MENSAJE_SIN_CLIENTE_FACTURA), title=_("Cliente obligatorio"))

		partida, moneda = calcular_partida_dte_venta(doc)
		if partida["estado"] != ESTADO_CUADRADA:
			problemas_partida = partida["problemas"] or [_("La partida del DTE no está cuadrada.")]
			detalle = formatear_lista_problemas_html(problemas_partida)
			frappe.throw(detalle, title=_("Partida no válida"))

		con_inventario = partida_tiene_costo_inventario(partida)
		if con_inventario and not frappe.has_permission("Item", "read"):
			frappe.throw(_(MENSAJE_SIN_PERMISO_ITEM_INVENTARIO), frappe.PermissionError)

		company_info = (
			frappe.db.get_value(
				"Company",
				doc.company,
				["cost_center", CAMPO_ALMACEN_VENTAS],
				as_dict=True,
			)
			or {}
		)
		cost_center = company_info.get("cost_center") or None
		almacen_ventas = (company_info.get(CAMPO_ALMACEN_VENTAS) or "").strip() or None
		tipo_item_expor = (
			extraer_tipo_item_exportacion(doc.get("dte_original")) if doc.tipo_dte == TIPO_FEX else None
		)
		items_dte = [
			{
				"num_item": fila.get("num_item"),
				"tipo_item": fila.get("tipo_item"),
				"codigo": fila.get("codigo"),
				"descripcion": fila.get("descripcion"),
				"cantidad": fila.get("cantidad"),
				"venta_gravada": fila.get("venta_gravada"),
				"venta_exenta": fila.get("venta_exenta"),
				"venta_no_suj": fila.get("venta_no_suj"),
			}
			for fila in (doc.get("items") or [])
		]

		precision_importe, rounding_method = (
			precision_y_redondeo_factura_venta(moneda) if con_inventario else (2, None)
		)
		try:
			mapeo = mapear_partida_a_factura_venta(
				partida,
				doc.tipo_dte,
				doc.numero_control or "",
				items_dte=items_dte,
				almacen_ventas=almacen_ventas,
				tipo_item_expor=tipo_item_expor,
				precision_importe=precision_importe,
				rounding_method=rounding_method,
			)
			posting_date, posting_time = resolver_posting_date_y_time(
				doc.fecha_emision,
				doc.get("hora_emision"),
				int(info_periodo.anio) if info_periodo else None,
				int(info_periodo.mes) if info_periodo else None,
			)
		except ErrorMapeoFactura as exc:
			frappe.throw(str(exc), title=_("Factura no admitida"))

		items = []
		for fila in mapeo["items"]:
			item_fila = dict(fila)
			if cost_center and not item_fila.get("cost_center"):
				item_fila["cost_center"] = cost_center
			items.append(item_fila)

		taxes = []
		for fila in mapeo["taxes"]:
			tax_fila = dict(fila)
			if cost_center and not tax_fila.get("cost_center"):
				tax_fila["cost_center"] = cost_center
			taxes.append(tax_fila)

		datos_factura: dict[str, Any] = {
			"doctype": DOCTYPE_FACTURA_VENTA,
			"company": doc.company,
			"customer": cliente,
			"kf_dte_venta": doc.name,
			"posting_date": posting_date,
			"posting_time": posting_time,
			"set_posting_time": 1,
			"due_date": posting_date,
			"debit_to": mapeo["debit_to"],
			"is_return": mapeo["is_return"],
			"disable_rounded_total": 1,
			"taxes_and_charges": "",
			"apply_tds": 0,
			"update_stock": mapeo["update_stock"],
			"is_pos": 0,
			"ignore_pricing_rule": 1,
			"items": items,
			"taxes": taxes,
		}
		if mapeo.get("return_against"):
			datos_factura["return_against"] = mapeo["return_against"]
			datos_factura["update_outstanding_for_self"] = mapeo.get("update_outstanding_for_self", 0)
		if cost_center:
			datos_factura["cost_center"] = cost_center

		factura = frappe.get_doc(datos_factura)
		factura.flags.kf_desde_dte = True
		factura.insert()

		estado_anterior = doc.estado
		doc.estado = ESTADO_APROBADO
		doc.factura_venta = factura.name
		doc.append(
			"bitacora",
			{
				"fecha": now_datetime(),
				"usuario": usuario,
				"accion": ACCION_FACTURA_CREADA,
				"estado_anterior": estado_anterior,
				"estado_nuevo": ESTADO_APROBADO,
				"motivo": factura.name,
			},
		)
		doc.flags.cambio_flujo_autorizado = True
		doc.save(ignore_permissions=True)
	except frappe.QueryDeadlockError:
		frappe.db.rollback()
		frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))

	return {
		"dte": doc.name,
		"factura": factura.name,
		"estado": doc.estado,
	}


def validar_enlace_dte_en_factura_venta(doc: Any, method: str | None = None) -> None:
	"""Hook ``validate`` de ``Sales Invoice``: impide enmendar facturas de DTE o alterar ``kf_dte_venta``."""
	actual = (doc.get("kf_dte_venta") or "").strip()
	if doc.is_new():
		amended_from = (doc.get("amended_from") or "").strip()
		if amended_from:
			dte_original = (
				frappe.db.get_value(DOCTYPE_FACTURA_VENTA, amended_from, "kf_dte_venta") or ""
			).strip()
			if dte_original:
				frappe.throw(
					_(
						"Esta factura se creó desde el DTE «{0}»; para corregirla, créela de nuevo desde el DTE."
					).format(dte_original),
					title=_("Enmienda no permitida"),
				)
		if actual and not doc.flags.get("kf_desde_dte"):
			frappe.throw(_(MENSAJE_ENLACE_MANUAL), title=_("Enlace no permitido"))
		return

	antes = doc.get_doc_before_save()
	if antes is not None:
		anterior = (antes.get("kf_dte_venta") or "").strip()
	else:
		anterior = (frappe.db.get_value(DOCTYPE_FACTURA_VENTA, doc.name, "kf_dte_venta") or "").strip()

	if actual != anterior:
		frappe.throw(_(MENSAJE_ENLACE_MANUAL), title=_("Enlace no permitido"))


def controlar_factura_venta_antes_de_contabilizar(doc: Any, method: str | None = None) -> None:
	"""Hook ``before_submit`` de ``Sales Invoice``: valida coherencia con el DTE y cuadre GL exacto."""
	dte_name = (doc.get("kf_dte_venta") or "").strip()
	if not dte_name:
		return

	problemas: list[str] = []
	problemas_comparacion: list[str] = []
	moneda = frappe.get_cached_value("Company", doc.company, "default_currency") or doc.currency or "USD"
	partida: dict[str, Any] | None = None
	periodo_info: Any = None
	espera_update_stock = False
	es_nc_esperado = False

	if not frappe.db.exists(DOCTYPE_DTE_VENTA, dte_name):
		problemas.append(_("El DTE de venta enlazado («{0}») no existe.").format(dte_name))
	else:
		dte_doc = frappe.get_doc(DOCTYPE_DTE_VENTA, dte_name)
		if dte_doc.periodo:
			periodo_info = frappe.db.get_value(
				DOCTYPE_PERIODO,
				dte_doc.periodo,
				["fecha_inicio", "fecha_fin", "titulo"],
				as_dict=True,
			)
		if dte_doc.estado != ESTADO_APROBADO:
			problemas.append(
				_("El DTE «{0}» está en estado «{1}» y debe estar en «Aprobado».").format(
					dte_name, dte_doc.estado
				)
			)
		if (dte_doc.factura_venta or "") != doc.name:
			problemas.append(
				_("El DTE «{0}» no apunta a esta factura (apunta a «{1}»).").format(
					dte_name, dte_doc.factura_venta or _("ninguna")
				)
			)
		if doc.company != dte_doc.company:
			problemas.append(
				_("La empresa de la factura («{0}») no coincide con la del DTE («{1}»).").format(
					doc.company, dte_doc.company
				)
			)
		if (doc.customer or "") != (dte_doc.cliente or ""):
			problemas.append(
				_("El cliente de la factura («{0}») no coincide con el del DTE («{1}»).").format(
					doc.customer or "", dte_doc.cliente or ""
				)
			)
		es_nc_esperado = signo_venta(dte_doc.tipo_dte) < 0
		if bool(doc.is_return) != es_nc_esperado:
			problemas.append(
				_(
					"El indicador de nota de crédito/devolución de la factura no coincide con el tipo de DTE ({0})."
				).format(dte_doc.tipo_dte)
			)

		partida, moneda_partida = calcular_partida_dte_venta(dte_doc)
		moneda = moneda_partida
		fmt = _formateador_moneda(moneda)
		espera_update_stock = partida_tiene_costo_inventario(partida)

		if partida["estado"] != ESTADO_CUADRADA:
			problemas.extend(partida["problemas"])

		factura_datos = {
			"grand_total": doc.grand_total,
			"debit_to": doc.debit_to,
			"net_total": doc.net_total,
			"taxes": [
				{
					"account_head": fila.account_head,
					"tax_amount": (
						fila.tax_amount_after_discount_amount
						if fila.get("tax_amount_after_discount_amount") is not None
						else fila.tax_amount
					),
				}
				for fila in (doc.get("taxes") or [])
			],
		}
		problemas_comparacion = comparar_factura_venta_con_partida(
			partida, factura_datos, formatear_importe=fmt
		)
		problemas.extend(problemas_comparacion)

		if espera_update_stock:
			almacen_ventas = (
				frappe.db.get_value("Company", doc.company, CAMPO_ALMACEN_VENTAS) or ""
			).strip() or None
			items_factura = [
				{
					"item_code": fila.get("item_code"),
					"qty": fila.get("qty"),
					"warehouse": fila.get("warehouse"),
					"sales_invoice_item": fila.get("sales_invoice_item"),
				}
				for fila in (doc.get("items") or [])
			]
			problemas.extend(
				validar_filas_producto_factura_venta(
					partida.get("productos") or [],
					items_factura,
					almacen_esperado=almacen_ventas,
					es_nota_credito=es_nc_esperado,
				)
			)

		return_against_esperado = partida.get("factura_venta_original") if es_nc_esperado else None
		uofs_esperado = (
			int(bool(partida.get("update_outstanding_for_self"))) if return_against_esperado else 0
		)
		problemas.extend(
			validar_return_against_factura_venta(
				{
					"return_against": doc.get("return_against"),
					"update_outstanding_for_self": doc.get("update_outstanding_for_self"),
				},
				return_against_esperado=return_against_esperado,
				update_outstanding_for_self_esperado=uofs_esperado,
			)
		)

	fmt = _formateador_moneda(moneda)
	campos_factura = {
		"disable_rounded_total": doc.get("disable_rounded_total"),
		"rounding_adjustment": doc.get("rounding_adjustment"),
		"is_pos": doc.get("is_pos"),
		"update_stock": doc.get("update_stock"),
		"write_off_amount": doc.get("write_off_amount"),
		"apply_tds": doc.get("apply_tds"),
		"discount_amount": doc.get("discount_amount"),
		"advances": [
			{"allocated_amount": fila.get("allocated_amount")} for fila in (doc.get("advances") or [])
		],
		"posting_date": doc.get("posting_date"),
	}
	problemas_campos = validar_campos_factura_venta_dte(
		campos_factura,
		espera_update_stock=espera_update_stock,
		fecha_inicio_periodo=periodo_info.fecha_inicio if periodo_info else None,
		fecha_fin_periodo=periodo_info.fecha_fin if periodo_info else None,
		titulo_periodo=periodo_info.titulo if periodo_info else None,
		formatear_importe=fmt,
	)
	problemas.extend(problemas_campos)

	gl_entries = doc.get_gl_entries() or []
	gl_redondeadas = [
		{
			"account": entry.get("account"),
			"debit": flt(entry.get("debit"), 2),
			"credit": flt(entry.get("credit"), 2),
		}
		for entry in gl_entries
	]
	error_gl = verificar_cuadre_gl(gl_redondeadas, formatear_importe=fmt)
	if error_gl:
		problemas.append(error_gl)
	if partida is not None and not problemas_comparacion and not problemas_campos:
		problemas.extend(
			verificar_cxc_en_gl(
				partida,
				gl_redondeadas,
				debit_to=doc.debit_to,
				formatear_importe=fmt,
			)
		)

	if problemas:
		frappe.throw(
			formatear_mensaje_rechazo_contabilizacion(problemas),
			title=_(TITULO_FACTURA_NO_COINCIDE),
		)


def _registrar_transicion_dte_venta_factura(
	dte_doc: Any,
	*,
	nuevo_estado: str,
	accion: str,
	motivo: str,
	limpiar_factura: bool = False,
) -> None:
	"""Actualiza el estado del DTE de venta, agrega la fila a su bitácora y guarda con flujo autorizado."""
	estado_anterior = dte_doc.estado
	dte_doc.estado = nuevo_estado
	if limpiar_factura:
		dte_doc.factura_venta = None
	dte_doc.append(
		"bitacora",
		{
			"fecha": now_datetime(),
			"usuario": frappe.session.user,
			"accion": accion,
			"estado_anterior": estado_anterior,
			"estado_nuevo": nuevo_estado,
			"motivo": motivo,
		},
	)
	dte_doc.flags.cambio_flujo_autorizado = True
	dte_doc.save(ignore_permissions=True)


def sincronizar_dte_venta_al_contabilizar(doc: Any, method: str | None = None) -> None:
	"""Hook ``on_submit`` de ``Sales Invoice``: pasa el DTE enlazado de «Aprobado» a «Contabilizado»."""
	dte_name = (doc.get("kf_dte_venta") or "").strip()
	if not dte_name:
		return

	try:
		dte_doc, info_periodo = _bloquear_dte_venta_con_periodo(dte_name)
		if dte_doc is None:
			frappe.throw(
				_("El DTE de venta enlazado («{0}») no existe.").format(dte_name),
				title=_(TITULO_FACTURA_NO_COINCIDE),
			)
		if dte_doc.estado != ESTADO_APROBADO or (dte_doc.factura_venta or "") != doc.name:
			frappe.throw(
				_("El DTE «{0}» cambió mientras se contabilizaba (estado «{1}», factura «{2}»).").format(
					dte_name, dte_doc.estado, dte_doc.factura_venta or _("ninguna")
				),
				title=_(TITULO_FACTURA_NO_COINCIDE),
			)
		_validar_periodo_info_editable(info_periodo)
		motivo_bitacora = doc.name
		if int(doc.get("update_stock") or 0) == 1:
			company_info = (
				frappe.db.get_value(
					"Company",
					doc.company,
					[
						PAPELES_POR_CLAVE["costo_venta"].campo,
						PAPELES_POR_CLAVE["inventario"].campo,
						CAMPO_ALMACEN_VENTAS,
						"default_currency",
					],
					as_dict=True,
				)
				or {}
			)
			moneda = company_info.get("default_currency") or doc.currency or "USD"
			fmt = _formateador_moneda(moneda)
			almacen_ventas = (company_info.get(CAMPO_ALMACEN_VENTAS) or "").strip() or None
			cuenta_costo_venta = company_info.get(PAPELES_POR_CLAVE["costo_venta"].campo) or None
			cuenta_inventario = _resolver_cuenta_inventario(
				doc.company,
				almacen_ventas,
				company_info.get(PAPELES_POR_CLAVE["inventario"].campo) or None,
			)
			gl_entries = frappe.get_all(
				"GL Entry",
				filters={
					"voucher_type": DOCTYPE_FACTURA_VENTA,
					"voucher_no": doc.name,
					"is_cancelled": 0,
				},
				fields=["account", "debit", "credit"],
				limit_page_length=0,
			)
			sles = frappe.get_all(
				"Stock Ledger Entry",
				filters={
					"voucher_type": DOCTYPE_FACTURA_VENTA,
					"voucher_no": doc.name,
					"is_cancelled": 0,
				},
				fields=["stock_value_difference"],
				limit_page_length=0,
			)
			costo_contabilizado, problemas_costo = verificar_costo_venta_en_gl_y_sle(
				gl_entries,
				sles,
				cuenta_costo_venta=cuenta_costo_venta,
				cuenta_inventario=cuenta_inventario,
				es_nota_credito=bool(int(doc.get("is_return") or 0)),
				formatear_importe=fmt,
			)
			if problemas_costo:
				frappe.throw(
					formatear_mensaje_rechazo_contabilizacion(problemas_costo),
					title=_(TITULO_FACTURA_NO_COINCIDE),
				)
			importe_texto = f"${costo_contabilizado:.2f}" if moneda == "USD" else fmt(costo_contabilizado)
			motivo_bitacora = f"{doc.name} · Costo de venta contabilizado: {importe_texto}"

		return_against = (doc.get("return_against") or "").strip()
		if (
			int(doc.get("is_return") or 0) == 1
			and return_against
			and int(doc.get("update_outstanding_for_self") or 0) == 0
		):
			motivo_bitacora = f"{motivo_bitacora} · Rebaja el saldo de la factura {return_against}"

		_registrar_transicion_dte_venta_factura(
			dte_doc,
			nuevo_estado=ESTADO_CONTABILIZADO,
			accion=ACCION_CONTABILIZACION,
			motivo=motivo_bitacora,
		)
	except frappe.QueryDeadlockError:
		frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))


def sincronizar_dte_venta_al_cancelar(doc: Any, method: str | None = None) -> None:
	"""Hook ``on_cancel`` de ``Sales Invoice``: devuelve el DTE a «En revisión» y limpia ``factura_venta``."""
	dte_name = (doc.get("kf_dte_venta") or "").strip()
	if not dte_name:
		return

	try:
		dte_doc, info_periodo = _bloquear_dte_venta_con_periodo(dte_name)
		if dte_doc is None or (dte_doc.factura_venta or "") != doc.name:
			return
		_validar_periodo_info_editable(info_periodo)
		_registrar_transicion_dte_venta_factura(
			dte_doc,
			nuevo_estado=ESTADO_EN_REVISION,
			accion=ACCION_FACTURA_CANCELADA,
			motivo=doc.name,
			limpiar_factura=True,
		)
	except frappe.QueryDeadlockError:
		frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))


def sincronizar_dte_venta_al_eliminar(doc: Any, method: str | None = None) -> None:
	"""Hook ``on_trash`` de ``Sales Invoice`` (solo borradores): devuelve el DTE a «En revisión»."""
	if int(doc.docstatus or 0) != 0:
		return
	dte_name = (doc.get("kf_dte_venta") or "").strip()
	if not dte_name:
		return

	try:
		dte_doc, info_periodo = _bloquear_dte_venta_con_periodo(dte_name)
		if dte_doc is None or (dte_doc.factura_venta or "") != doc.name:
			return
		_validar_periodo_info_editable(info_periodo)
		_registrar_transicion_dte_venta_factura(
			dte_doc,
			nuevo_estado=ESTADO_EN_REVISION,
			accion=ACCION_FACTURA_ELIMINADA,
			motivo=doc.name,
			limpiar_factura=True,
		)
	except frappe.QueryDeadlockError:
		frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))
