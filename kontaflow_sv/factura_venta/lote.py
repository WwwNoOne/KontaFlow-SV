"""Aprobación y contabilización en lote de DTE de venta (KF-13.1b)."""

from __future__ import annotations

from typing import Any

import frappe
from frappe import _

from kontaflow_sv.bandeja.reglas import ESTADO_APROBADO, ESTADOS_POR_REVISAR
from kontaflow_sv.bandeja.servicio import DOCTYPE_PERIODO
from kontaflow_sv.factura_venta.reglas import (
	DOCTYPE_DTE_VENTA,
	DOCTYPE_FACTURA_VENTA,
	MAX_DTE_POR_TANDA,
	MENSAJE_SIN_PERMISO_ITEM_INVENTARIO,
	RESULTADO_CONTABILIZADO,
	RESULTADO_ERROR,
	RESULTADO_OMITIDO,
	RESULTADO_RECHAZADO,
	ErrorLoteFactura,
	mensaje_lote_error_inesperado,
	motivo_no_elegible_venta,
	normalizar_lista_dtes_lote,
	ordenar_dtes_lote_cronologico,
	partida_tiene_costo_inventario,
)
from kontaflow_sv.factura_venta.servicio import crear_factura_venta
from kontaflow_sv.partida.servicio_venta import calcular_partida_dte_venta
from kontaflow_sv.periodo.servicio import mensaje_conflicto_concurrente
from kontaflow_sv.util_lote import limpiar_message_log, validar_acceso_tanda_venta_contabilizacion
from kontaflow_sv.util_lote import texto_plano as _texto_plano


def _limpiar_message_log(indice_inicial: int) -> None:
	"""Elimina los mensajes agregados a ``frappe.local.message_log`` durante un DTE fallido."""
	limpiar_message_log(indice_inicial, frappe)


def _resultado_dte(
	dte: str,
	numero_control: str,
	cliente: str,
	resultado: str,
	factura: str | None,
	motivo: str | None,
) -> dict[str, Any]:
	return {
		"dte": dte,
		"numero_control": numero_control,
		"cliente": cliente,
		"resultado": resultado,
		"factura": factura,
		"motivo": motivo,
	}


def _validar_acceso_tanda_venta(dtes_unicos: list[str]) -> dict[str, Any]:
	"""Verifica rol, lectura y acceso a la empresa de todos los DTE de venta antes de tocar ninguno."""
	return validar_acceso_tanda_venta_contabilizacion(
		dtes_unicos,
		mensaje_sin_permiso=_("Su rol no tiene permiso para aprobar y contabilizar DTE de venta."),
	)


def aprobar_lote_dte_venta(dtes: list | str) -> list[dict[str, Any]]:
	"""Crea y valida las facturas de venta de los DTE elegibles de una tanda (máximo 10), uno por transacción."""
	try:
		dtes_unicos = normalizar_lista_dtes_lote(dtes, max_por_tanda=MAX_DTE_POR_TANDA)
	except ErrorLoteFactura as exc:
		frappe.throw(str(exc), title=_("Lote inválido"))

	cabeceras = _validar_acceso_tanda_venta(dtes_unicos)
	if not dtes_unicos:
		return []

	nombres_periodos = sorted(
		{
			(cab.get("periodo") or "").strip()
			for cab in cabeceras.values()
			if (cab.get("periodo") or "").strip()
		}
	)
	periodos_por_nombre: dict[str, dict[str, Any]] = {}
	if nombres_periodos:
		filas_periodos = frappe.get_all(
			DOCTYPE_PERIODO,
			filters={"name": ["in", nombres_periodos]},
			fields=["name", "anio", "mes"],
			limit_page_length=0,
		)
		periodos_por_nombre = {str(p["name"]): dict(p) for p in filas_periodos}

	dtes_ordenados = ordenar_dtes_lote_cronologico(
		dtes_unicos,
		cabeceras,
		periodos=periodos_por_nombre,
	)
	resultados: list[dict[str, Any]] = []

	for dte_name in dtes_ordenados:
		cabecera = cabeceras[dte_name]
		numero_control = (cabecera.get("numero_control") or "").strip()
		cliente = (cabecera.get("receptor_nombre") or "").strip() or (cabecera.get("cliente") or "").strip()

		local = getattr(frappe, "local", None)
		log_actual = getattr(local, "message_log", None)
		mensajes_antes = len(log_actual) if isinstance(log_actual, list) else 0

		try:
			doc = frappe.get_doc(DOCTYPE_DTE_VENTA, dte_name)
			numero_control = (doc.numero_control or "").strip() or numero_control
			cliente = (doc.receptor_nombre or "").strip() or (doc.cliente or "").strip() or cliente

			info_periodo = None
			if doc.periodo:
				info_periodo = frappe.db.get_value(
					DOCTYPE_PERIODO,
					doc.periodo,
					["name", "estado", "titulo"],
					as_dict=True,
				)

			factura_docstatus: int | None = None
			if doc.estado == ESTADO_APROBADO and doc.factura_venta:
				docstatus_raw = frappe.db.get_value(
					DOCTYPE_FACTURA_VENTA,
					doc.factura_venta,
					"docstatus",
				)
				if docstatus_raw is not None:
					factura_docstatus = int(docstatus_raw)

			partida: dict[str, Any] | None = None
			if doc.estado in ESTADOS_POR_REVISAR or (
				doc.estado == ESTADO_APROBADO and doc.factura_venta and factura_docstatus == 0
			):
				partida, _moneda = calcular_partida_dte_venta(doc)

			motivo = motivo_no_elegible_venta(
				estado=doc.estado,
				factura_venta=doc.factura_venta,
				factura_docstatus=factura_docstatus,
				periodo=info_periodo.name if info_periodo else None,
				estado_periodo=info_periodo.estado if info_periodo else None,
				titulo_periodo=info_periodo.titulo if info_periodo else None,
				advertencias=doc.advertencias,
				partida=partida,
			)
			if motivo is not None:
				resultados.append(
					_resultado_dte(
						dte_name,
						numero_control,
						cliente,
						RESULTADO_OMITIDO,
						None,
						motivo,
					)
				)
				continue

			if partida_tiene_costo_inventario(partida) and not frappe.has_permission("Item", "read"):
				frappe.throw(_(MENSAJE_SIN_PERMISO_ITEM_INVENTARIO), frappe.PermissionError)

			if doc.estado in ESTADOS_POR_REVISAR:
				creada = crear_factura_venta(dte_name)
				factura_name = creada["factura"]
			else:
				factura_name = doc.factura_venta

			factura = frappe.get_doc(DOCTYPE_FACTURA_VENTA, factura_name)
			factura.submit()
			frappe.db.commit()
		except frappe.QueryDeadlockError:
			frappe.db.rollback()
			_limpiar_message_log(mensajes_antes)
			resultados.append(
				_resultado_dte(
					dte_name,
					numero_control,
					cliente,
					RESULTADO_RECHAZADO,
					None,
					mensaje_conflicto_concurrente(),
				)
			)
		except (frappe.ValidationError, frappe.PermissionError) as exc:
			frappe.db.rollback()
			_limpiar_message_log(mensajes_antes)
			resultados.append(
				_resultado_dte(
					dte_name,
					numero_control,
					cliente,
					RESULTADO_RECHAZADO,
					None,
					_texto_plano(exc),
				)
			)
		except Exception:
			frappe.db.rollback()
			_limpiar_message_log(mensajes_antes)
			frappe.log_error(
				title=f"Error inesperado al aprobar DTE de venta en lote ({dte_name})"[:140],
				message=frappe.get_traceback(),
			)
			frappe.db.commit()
			resultados.append(
				_resultado_dte(
					dte_name,
					numero_control,
					cliente,
					RESULTADO_ERROR,
					None,
					mensaje_lote_error_inesperado(),
				)
			)
		else:
			resultados.append(
				_resultado_dte(
					dte_name,
					numero_control,
					cliente,
					RESULTADO_CONTABILIZADO,
					factura_name,
					None,
				)
			)

	return resultados
