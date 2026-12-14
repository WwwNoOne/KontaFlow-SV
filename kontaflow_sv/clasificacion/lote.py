"""Clasificación en lote de DTE de compra para los anexos del F-07 (KF-05-6.2)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import frappe
from frappe import _

from kontaflow_sv.bandeja.servicio import DOCTYPE_PERIODO
from kontaflow_sv.clasificacion.reglas import (
	MENSAJE_CLASIFICACION_MANUAL_NO_SUSTITUYE,
	MENSAJE_CLASIFICACION_VACIA_ACCION,
	ORIGEN_MANUAL,
	ORIGEN_SIN_CLASIFICAR,
	RESULTADO_CLASIFICADO,
	RESULTADO_SIN_CAMBIOS,
	_texto,
	motivo_no_clasificable,
	resumen_codigos_clasificacion,
	validar_clasificacion,
)
from kontaflow_sv.clasificacion.servicio import (
	ErrorSinClasificacionPorDefecto,
	aplicar_clasificacion_por_defecto_dte,
	clasificar_dte_compra,
)
from kontaflow_sv.factura_compra.reglas import (
	DOCTYPE_DTE_COMPRA,
	MAX_DTE_POR_TANDA,
	MENSAJE_LOTE_ERROR_INESPERADO,
	RESULTADO_ERROR,
	RESULTADO_OMITIDO,
	RESULTADO_RECHAZADO,
	ErrorLoteFactura,
	formatear_lista_problemas_html,
	normalizar_lista_dtes_lote,
)
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.periodo.servicio import mensaje_conflicto_concurrente
from kontaflow_sv.util_lote import limpiar_message_log, validar_acceso_tanda
from kontaflow_sv.util_lote import texto_plano as _texto_plano


def _limpiar_message_log(indice_inicial: int) -> None:
	"""Elimina los mensajes agregados a ``frappe.local.message_log`` durante un DTE fallido."""
	limpiar_message_log(indice_inicial, frappe)


def _resultado_dte(
	dte: str,
	numero_control: str,
	proveedor: str,
	resultado: str,
	clasificacion: str,
	origen: str,
	motivo: str | None,
) -> dict[str, Any]:
	return {
		"dte": dte,
		"numero_control": numero_control,
		"proveedor": proveedor,
		"resultado": resultado,
		"clasificacion": clasificacion,
		"origen": origen,
		"motivo": motivo,
	}


def _validar_acceso_tanda(dtes_unicos: list[str]) -> dict[str, Any]:
	return validar_acceso_tanda(
		dtes_unicos,
		mensaje_sin_permiso="Su rol no tiene permiso para clasificar DTE de compra.",
		modulo_frappe=frappe,
		traducir=_,
		tiene_acceso_fn=_tiene_acceso,
	)


def _procesar_lote_clasificacion(
	dtes: list | str,
	*,
	aplicar_servicio: Callable[[str], dict[str, Any]],
	omitir_manual: bool,
	titulo_error_log: str,
) -> list[dict[str, Any]]:
	try:
		dtes_unicos = normalizar_lista_dtes_lote(dtes, max_por_tanda=MAX_DTE_POR_TANDA)
	except ErrorLoteFactura as exc:
		frappe.throw(str(exc), title=_("Lote inválido"))

	cabeceras = _validar_acceso_tanda(dtes_unicos)
	if not dtes_unicos:
		return []

	resultados: list[dict[str, Any]] = []

	for dte_name in dtes_unicos:
		cabecera = cabeceras[dte_name]
		numero_control = (cabecera.get("numero_control") or "").strip()
		proveedor = (cabecera.get("emisor_nombre") or "").strip() or (cabecera.get("proveedor") or "").strip()

		local = getattr(frappe, "local", None)
		log_actual = getattr(local, "message_log", None)
		mensajes_antes = len(log_actual) if isinstance(log_actual, list) else 0

		clasif_actual = ""
		origen_actual = ""

		try:
			datos_dte = frappe.db.get_value(
				DOCTYPE_DTE_COMPRA,
				dte_name,
				[
					"estado",
					"periodo",
					"clasif_origen",
					"clasif_tipo_operacion",
					"clasif_clasificacion",
					"clasif_sector",
					"clasif_tipo_costo_gasto",
				],
				as_dict=True,
			)
			if not datos_dte:
				frappe.throw(
					_("El DTE de compra «{0}» no existe.").format(dte_name),
					title=_("DTE no encontrado"),
				)

			origen_actual = _texto(datos_dte.get("clasif_origen")) or ORIGEN_SIN_CLASIFICAR
			clasif_actual = resumen_codigos_clasificacion(
				datos_dte.get("clasif_tipo_operacion"),
				datos_dte.get("clasif_clasificacion"),
				datos_dte.get("clasif_sector"),
				datos_dte.get("clasif_tipo_costo_gasto"),
			)

			info_periodo = None
			if datos_dte.get("periodo"):
				info_periodo = frappe.db.get_value(
					DOCTYPE_PERIODO,
					datos_dte.get("periodo"),
					["name", "estado", "titulo"],
					as_dict=True,
				)

			motivo = motivo_no_clasificable(
				datos_dte.get("estado") or "",
				info_periodo.name if info_periodo else None,
				info_periodo.estado if info_periodo else None,
				info_periodo.titulo if info_periodo else None,
			)
			if motivo is not None:
				resultados.append(
					_resultado_dte(
						dte_name,
						numero_control,
						proveedor,
						RESULTADO_OMITIDO,
						clasif_actual,
						origen_actual,
						motivo,
					)
				)
				continue

			if omitir_manual and origen_actual == ORIGEN_MANUAL:
				resultados.append(
					_resultado_dte(
						dte_name,
						numero_control,
						proveedor,
						RESULTADO_OMITIDO,
						clasif_actual,
						origen_actual,
						MENSAJE_CLASIFICACION_MANUAL_NO_SUSTITUYE,
					)
				)
				continue

			res = aplicar_servicio(dte_name)
			frappe.db.commit()
		except ErrorSinClasificacionPorDefecto as exc:
			frappe.db.rollback()
			_limpiar_message_log(mensajes_antes)
			resultados.append(
				_resultado_dte(
					dte_name,
					numero_control,
					proveedor,
					RESULTADO_OMITIDO,
					clasif_actual,
					origen_actual,
					_texto_plano(exc),
				)
			)
		except frappe.QueryDeadlockError, frappe.TimestampMismatchError:
			frappe.db.rollback()
			_limpiar_message_log(mensajes_antes)
			resultados.append(
				_resultado_dte(
					dte_name,
					numero_control,
					proveedor,
					RESULTADO_RECHAZADO,
					clasif_actual,
					origen_actual,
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
					proveedor,
					RESULTADO_RECHAZADO,
					clasif_actual,
					origen_actual,
					_texto_plano(exc),
				)
			)
		except Exception:
			frappe.db.rollback()
			_limpiar_message_log(mensajes_antes)
			frappe.log_error(
				title=f"{titulo_error_log} ({dte_name})"[:140],
				message=frappe.get_traceback(),
			)
			frappe.db.commit()
			resultados.append(
				_resultado_dte(
					dte_name,
					numero_control,
					proveedor,
					RESULTADO_ERROR,
					clasif_actual,
					origen_actual,
					MENSAJE_LOTE_ERROR_INESPERADO,
				)
			)
		else:
			clasif_nueva = resumen_codigos_clasificacion(
				res.get("clasif_tipo_operacion"),
				res.get("clasif_clasificacion"),
				res.get("clasif_sector"),
				res.get("clasif_tipo_costo_gasto"),
			)
			origen_nuevo = _texto(res.get("origen")) or origen_actual
			estado_res = RESULTADO_SIN_CAMBIOS if res.get("sin_cambios") else RESULTADO_CLASIFICADO
			resultados.append(
				_resultado_dte(
					dte_name,
					numero_control,
					proveedor,
					estado_res,
					clasif_nueva,
					origen_nuevo,
					None,
				)
			)

	return resultados


def clasificar_lote_dte_compra(
	dtes: list | str,
	tipo_operacion: str,
	clasificacion: str,
	sector: str,
	tipo_costo_gasto: str,
) -> list[dict[str, Any]]:
	"""Asigna manualmente la misma clasificación F-07 a una tanda de hasta 10 DTE, uno por transacción."""
	vq = _texto(tipo_operacion)
	vr = _texto(clasificacion)
	vs = _texto(sector)
	vt = _texto(tipo_costo_gasto)

	if not any((vq, vr, vs, vt)):
		frappe.throw(_(MENSAJE_CLASIFICACION_VACIA_ACCION), title=_("Clasificación incompleta"))

	problemas = validar_clasificacion(vq, vr, vs, vt)
	if problemas:
		frappe.throw(
			formatear_lista_problemas_html(problemas),
			title=_("Clasificación no válida"),
		)

	return _procesar_lote_clasificacion(
		dtes,
		aplicar_servicio=lambda dte_name: clasificar_dte_compra(
			dte_name,
			vq,
			vr,
			vs,
			vt,
			guardar_en_proveedor=0,
		),
		omitir_manual=False,
		titulo_error_log="Error inesperado al clasificar DTE en lote",
	)


def aplicar_clasificacion_por_defecto_lote(dtes: list | str) -> list[dict[str, Any]]:
	"""Aplica la clasificación por defecto (proveedor o empresa) a una tanda de hasta 10 DTE."""
	return _procesar_lote_clasificacion(
		dtes,
		aplicar_servicio=aplicar_clasificacion_por_defecto_dte,
		omitir_manual=True,
		titulo_error_log="Error inesperado al aplicar clasificación por defecto en lote",
	)
