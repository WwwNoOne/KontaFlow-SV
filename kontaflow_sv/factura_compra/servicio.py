"""Servicio de factura de compra en borrador y control antes de contabilizar (KF-10.2)."""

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
	ROLES_REVISION,
	ErrorTransicionDTE,
	validar_periodo_editable,
)
from kontaflow_sv.bandeja.servicio import (
	DOCTYPE_PERIODO,
	_bloquear_periodos,
	_cargar_dte_bloqueado_coherente,
	_leer_cabecera_dte_autorizado,
)
from kontaflow_sv.clasificacion.reglas import (
	MENSAJE_SIN_CLASIFICAR_APROBAR,
	MENSAJE_SIN_CLASIFICAR_CONTABILIZAR,
	esta_clasificada,
)
from kontaflow_sv.factura_compra.reglas import (
	CAMPOS_FACTURA_COMPRA,
	DOCTYPE_DTE_COMPRA,
	DOCTYPE_FACTURA_COMPRA,
	MENSAJE_ENLACE_MANUAL,
	MENSAJE_SIN_PROVEEDOR_FACTURA,
	TITULO_FACTURA_NO_COINCIDE,
	ErrorMapeoFactura,
	comparar_factura_con_partida,
	formatear_lista_problemas_html,
	formatear_mensaje_rechazo_contabilizacion,
	mapear_partida_a_factura,
	resolver_posting_date,
	validar_campos_factura_dte,
	verificar_cuadre_gl,
	verificar_cxp_en_gl,
)
from kontaflow_sv.libro_compras.signos import signo
from kontaflow_sv.partida.reglas import ESTADO_CUADRADA
from kontaflow_sv.partida.servicio import calcular_partida_dte
from kontaflow_sv.periodo.servicio import mensaje_conflicto_concurrente


def instalar_campos_factura_compra() -> None:
	"""Crea o actualiza el campo personalizado ``kf_dte_compra`` en ``Purchase Invoice`` de forma idempotente."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(CAMPOS_FACTURA_COMPRA, update=True)


def _formateador_moneda(moneda: str):
	def _formatear(valor: Decimal) -> str:
		return fmt_money(str(valor), precision=2, currency=moneda)

	return _formatear


def _bloquear_dte_con_periodo(dte_name: str):
	"""Bloquea período → DTE y devuelve ``(dte_doc, info_periodo)`` o ``(None, None)`` si no existe."""
	periodo_previo = frappe.db.get_value(DOCTYPE_DTE_COMPRA, dte_name, "periodo")
	if periodo_previo is None and not frappe.db.exists(DOCTYPE_DTE_COMPRA, dte_name):
		return None, None

	periodos = _bloquear_periodos([periodo_previo])
	dte_doc = _cargar_dte_bloqueado_coherente(dte_name, periodo_previo)
	info_periodo = periodos.get(dte_doc.periodo) if dte_doc.periodo else None
	return dte_doc, info_periodo


def _validar_periodo_info_editable(info_periodo: Any) -> None:
	if info_periodo:
		try:
			validar_periodo_editable(info_periodo.name, info_periodo.estado, info_periodo.titulo)
		except ErrorTransicionDTE as exc:
			frappe.throw(str(exc), title=_("Período no editable"))


def crear_factura_compra(dte: str) -> dict[str, Any]:
	"""Crea una ``Purchase Invoice`` en borrador desde un DTE de compra y pasa el DTE a «Aprobado»."""
	try:
		previo = _leer_cabecera_dte_autorizado(dte)
		periodos = _bloquear_periodos([previo.periodo])
		doc = _cargar_dte_bloqueado_coherente(dte, previo.periodo)

		usuario = frappe.session.user
		es_admin = usuario == "Administrator"
		roles = frappe.get_roles(usuario)
		if not es_admin and not (ROLES_REVISION & set(roles)):
			frappe.throw(
				_("Su rol no tiene permiso para crear la factura de compra desde el DTE."),
				frappe.PermissionError,
			)

		if doc.factura_compra:
			frappe.throw(
				_("El DTE ya tiene la factura de compra «{0}» enlazada.").format(doc.factura_compra),
				title=_("Factura ya creada"),
			)

		if doc.estado not in ESTADOS_POR_REVISAR:
			frappe.throw(
				_(
					"No puede crear la factura de compra de un DTE en estado «{0}»; "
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

		proveedor = (doc.proveedor or "").strip()
		if not proveedor:
			frappe.throw(_(MENSAJE_SIN_PROVEEDOR_FACTURA), title=_("Proveedor obligatorio"))

		if not esta_clasificada(
			doc.clasif_origen,
			doc.clasif_tipo_operacion,
			doc.clasif_clasificacion,
			doc.clasif_sector,
			doc.clasif_tipo_costo_gasto,
		):
			frappe.throw(_(MENSAJE_SIN_CLASIFICAR_APROBAR), title=_("Compra sin clasificar"))

		partida, _moneda = calcular_partida_dte(doc)
		if partida["estado"] != ESTADO_CUADRADA:
			problemas_partida = partida["problemas"] or [_("La partida del DTE no está cuadrada.")]
			detalle = formatear_lista_problemas_html(problemas_partida)
			frappe.throw(detalle, title=_("Partida no válida"))

		try:
			mapeo = mapear_partida_a_factura(partida, doc.tipo_dte, doc.numero_control or "")
			posting_date = resolver_posting_date(
				doc.fecha_emision,
				int(info_periodo.anio) if info_periodo else None,
				int(info_periodo.mes) if info_periodo else None,
			)
		except ErrorMapeoFactura as exc:
			frappe.throw(str(exc), title=_("Factura no admitida"))

		cost_center = frappe.get_cached_value("Company", doc.company, "cost_center") or None
		items = []
		for fila in mapeo["items"]:
			item_fila = dict(fila)
			if cost_center and not item_fila.get("cost_center"):
				item_fila["cost_center"] = cost_center
			items.append(item_fila)

		datos_factura: dict[str, Any] = {
			"doctype": DOCTYPE_FACTURA_COMPRA,
			"company": doc.company,
			"supplier": proveedor,
			"kf_dte_compra": doc.name,
			"bill_no": doc.numero_control,
			"bill_date": doc.fecha_emision,
			"posting_date": posting_date,
			"set_posting_time": 1,
			"credit_to": mapeo["credit_to"],
			"is_return": mapeo["is_return"],
			"disable_rounded_total": 1,
			"taxes_and_charges": "",
			"apply_tds": 0,
			"update_stock": 0,
			"items": items,
			"taxes": mapeo["taxes"],
		}
		if cost_center:
			datos_factura["cost_center"] = cost_center

		factura = frappe.get_doc(datos_factura)
		factura.flags.kf_desde_dte = True
		factura.insert()

		estado_anterior = doc.estado
		doc.estado = ESTADO_APROBADO
		doc.factura_compra = factura.name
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


def validar_enlace_dte_en_factura(doc: Any, method: str | None = None) -> None:
	"""Hook ``validate`` de ``Purchase Invoice``: impide enmendar facturas de DTE o alterar ``kf_dte_compra``."""
	actual = (doc.get("kf_dte_compra") or "").strip()
	if doc.is_new():
		amended_from = (doc.get("amended_from") or "").strip()
		if amended_from:
			dte_original = (
				frappe.db.get_value(DOCTYPE_FACTURA_COMPRA, amended_from, "kf_dte_compra") or ""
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
		anterior = (antes.get("kf_dte_compra") or "").strip()
	else:
		anterior = (frappe.db.get_value(DOCTYPE_FACTURA_COMPRA, doc.name, "kf_dte_compra") or "").strip()

	if actual != anterior:
		frappe.throw(_(MENSAJE_ENLACE_MANUAL), title=_("Enlace no permitido"))


def controlar_factura_antes_de_contabilizar(doc: Any, method: str | None = None) -> None:
	"""Hook ``before_submit`` de ``Purchase Invoice``: valida coherencia con el DTE y cuadre GL exacto."""
	dte_name = (doc.get("kf_dte_compra") or "").strip()
	if not dte_name:
		return

	problemas: list[str] = []
	problemas_comparacion: list[str] = []
	moneda = frappe.get_cached_value("Company", doc.company, "default_currency") or doc.currency or "USD"
	partida: dict[str, Any] | None = None
	periodo_info: Any = None

	if not frappe.db.exists(DOCTYPE_DTE_COMPRA, dte_name):
		problemas.append(_("El DTE de compra enlazado («{0}») no existe.").format(dte_name))
	else:
		dte_doc = frappe.get_doc(DOCTYPE_DTE_COMPRA, dte_name)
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
		if (dte_doc.factura_compra or "") != doc.name:
			problemas.append(
				_("El DTE «{0}» no apunta a esta factura (apunta a «{1}»).").format(
					dte_name, dte_doc.factura_compra or _("ninguna")
				)
			)
		if doc.company != dte_doc.company:
			problemas.append(
				_("La empresa de la factura («{0}») no coincide con la del DTE («{1}»).").format(
					doc.company, dte_doc.company
				)
			)
		if (doc.supplier or "") != (dte_doc.proveedor or ""):
			problemas.append(
				_("El proveedor de la factura («{0}») no coincide con el del DTE («{1}»).").format(
					doc.supplier or "", dte_doc.proveedor or ""
				)
			)
		es_nc_esperado = signo(dte_doc.tipo_dte) < 0
		if bool(doc.is_return) != es_nc_esperado:
			problemas.append(
				_(
					"El indicador de nota de crédito/devolución de la factura no coincide con el tipo de DTE ({0})."
				).format(dte_doc.tipo_dte)
			)
		if not esta_clasificada(
			dte_doc.clasif_origen,
			dte_doc.clasif_tipo_operacion,
			dte_doc.clasif_clasificacion,
			dte_doc.clasif_sector,
			dte_doc.clasif_tipo_costo_gasto,
		):
			problemas.append(_(MENSAJE_SIN_CLASIFICAR_CONTABILIZAR))

		partida, moneda_partida = calcular_partida_dte(dte_doc)
		moneda = moneda_partida
		fmt = _formateador_moneda(moneda)

		if partida["estado"] != ESTADO_CUADRADA:
			problemas.extend(partida["problemas"])

		factura_datos = {
			"grand_total": doc.grand_total,
			"credit_to": doc.credit_to,
			"net_total": doc.net_total,
			"taxes": [
				{
					"account_head": fila.account_head,
					"add_deduct_tax": fila.add_deduct_tax,
					"category": fila.category,
					"tax_amount": (
						fila.tax_amount_after_discount_amount
						if fila.get("tax_amount_after_discount_amount") is not None
						else fila.tax_amount
					),
				}
				for fila in (doc.get("taxes") or [])
			],
		}
		problemas_comparacion = comparar_factura_con_partida(partida, factura_datos, formatear_importe=fmt)
		problemas.extend(problemas_comparacion)

	fmt = _formateador_moneda(moneda)
	campos_factura = {
		"disable_rounded_total": doc.get("disable_rounded_total"),
		"rounding_adjustment": doc.get("rounding_adjustment"),
		"is_paid": doc.get("is_paid"),
		"write_off_amount": doc.get("write_off_amount"),
		"apply_tds": doc.get("apply_tds"),
		"discount_amount": doc.get("discount_amount"),
		"advances": [
			{"allocated_amount": fila.get("allocated_amount")} for fila in (doc.get("advances") or [])
		],
		"posting_date": doc.get("posting_date"),
	}
	problemas_campos = validar_campos_factura_dte(
		campos_factura,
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
			verificar_cxp_en_gl(
				partida,
				gl_redondeadas,
				credit_to=doc.credit_to,
				formatear_importe=fmt,
			)
		)

	if problemas:
		frappe.throw(
			formatear_mensaje_rechazo_contabilizacion(problemas),
			title=_(TITULO_FACTURA_NO_COINCIDE),
		)


def sincronizar_dte_al_contabilizar(doc: Any, method: str | None = None) -> None:
	"""Hook ``on_submit`` de ``Purchase Invoice``: pasa el DTE enlazado de «Aprobado» a «Contabilizado»."""
	dte_name = (doc.get("kf_dte_compra") or "").strip()
	if not dte_name:
		return

	try:
		dte_doc, info_periodo = _bloquear_dte_con_periodo(dte_name)
		if dte_doc is None:
			frappe.throw(
				_("El DTE de compra enlazado («{0}») no existe.").format(dte_name),
				title=_(TITULO_FACTURA_NO_COINCIDE),
			)
		if dte_doc.estado != ESTADO_APROBADO or (dte_doc.factura_compra or "") != doc.name:
			frappe.throw(
				_("El DTE «{0}» cambió mientras se contabilizaba (estado «{1}», factura «{2}»).").format(
					dte_name, dte_doc.estado, dte_doc.factura_compra or _("ninguna")
				),
				title=_(TITULO_FACTURA_NO_COINCIDE),
			)
		_validar_periodo_info_editable(info_periodo)
		estado_anterior = dte_doc.estado
		dte_doc.estado = ESTADO_CONTABILIZADO
		dte_doc.append(
			"bitacora",
			{
				"fecha": now_datetime(),
				"usuario": frappe.session.user,
				"accion": ACCION_CONTABILIZACION,
				"estado_anterior": estado_anterior,
				"estado_nuevo": ESTADO_CONTABILIZADO,
				"motivo": doc.name,
			},
		)
		dte_doc.flags.cambio_flujo_autorizado = True
		dte_doc.save(ignore_permissions=True)
	except frappe.QueryDeadlockError:
		frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))


def sincronizar_dte_al_cancelar(doc: Any, method: str | None = None) -> None:
	"""Hook ``on_cancel`` de ``Purchase Invoice``: devuelve el DTE a «En revisión» y limpia ``factura_compra``."""
	dte_name = (doc.get("kf_dte_compra") or "").strip()
	if not dte_name:
		return

	try:
		dte_doc, info_periodo = _bloquear_dte_con_periodo(dte_name)
		if dte_doc is None or (dte_doc.factura_compra or "") != doc.name:
			return
		_validar_periodo_info_editable(info_periodo)
		estado_anterior = dte_doc.estado
		dte_doc.estado = ESTADO_EN_REVISION
		dte_doc.factura_compra = None
		dte_doc.append(
			"bitacora",
			{
				"fecha": now_datetime(),
				"usuario": frappe.session.user,
				"accion": ACCION_FACTURA_CANCELADA,
				"estado_anterior": estado_anterior,
				"estado_nuevo": ESTADO_EN_REVISION,
				"motivo": doc.name,
			},
		)
		dte_doc.flags.cambio_flujo_autorizado = True
		dte_doc.save(ignore_permissions=True)
	except frappe.QueryDeadlockError:
		frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))


def sincronizar_dte_al_eliminar(doc: Any, method: str | None = None) -> None:
	"""Hook ``on_trash`` de ``Purchase Invoice`` (solo borradores): devuelve el DTE a «En revisión»."""
	if int(doc.docstatus or 0) != 0:
		return
	dte_name = (doc.get("kf_dte_compra") or "").strip()
	if not dte_name:
		return

	try:
		dte_doc, info_periodo = _bloquear_dte_con_periodo(dte_name)
		if dte_doc is None or (dte_doc.factura_compra or "") != doc.name:
			return
		_validar_periodo_info_editable(info_periodo)
		estado_anterior = dte_doc.estado
		dte_doc.estado = ESTADO_EN_REVISION
		dte_doc.factura_compra = None
		dte_doc.append(
			"bitacora",
			{
				"fecha": now_datetime(),
				"usuario": frappe.session.user,
				"accion": ACCION_FACTURA_ELIMINADA,
				"estado_anterior": estado_anterior,
				"estado_nuevo": ESTADO_EN_REVISION,
				"motivo": doc.name,
			},
		)
		dte_doc.flags.cambio_flujo_autorizado = True
		dte_doc.save(ignore_permissions=True)
	except frappe.QueryDeadlockError:
		frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))
