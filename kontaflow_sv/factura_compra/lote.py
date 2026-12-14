"""Aprobación y contabilización en lote de DTE de compra (KF-10.3)."""

from __future__ import annotations

from typing import Any

import frappe
from frappe import _

from kontaflow_sv.bandeja.reglas import ESTADO_APROBADO, ESTADOS_POR_REVISAR, ROLES_REVISION
from kontaflow_sv.bandeja.servicio import DOCTYPE_PERIODO
from kontaflow_sv.clasificacion.reglas import esta_clasificada
from kontaflow_sv.factura_compra.reglas import (
	DOCTYPE_DTE_COMPRA,
	DOCTYPE_FACTURA_COMPRA,
	MAX_DTE_POR_TANDA,
	MENSAJE_LOTE_ERROR_INESPERADO,
	RESULTADO_CONTABILIZADO,
	RESULTADO_ERROR,
	RESULTADO_OMITIDO,
	RESULTADO_RECHAZADO,
	ErrorLoteFactura,
	motivo_no_elegible,
	normalizar_lista_dtes_lote,
)
from kontaflow_sv.factura_compra.servicio import crear_factura_compra
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.partida.servicio import calcular_partida_dte
from kontaflow_sv.periodo.servicio import mensaje_conflicto_concurrente
from kontaflow_sv.util_lote import limpiar_message_log
from kontaflow_sv.util_lote import texto_plano as _texto_plano


def _limpiar_message_log(indice_inicial: int) -> None:
	"""Elimina los mensajes agregados a ``frappe.local.message_log`` durante un DTE fallido."""
	limpiar_message_log(indice_inicial, frappe)


def _resultado_dte(
	dte: str,
	numero_control: str,
	proveedor: str,
	resultado: str,
	factura: str | None,
	motivo: str | None,
) -> dict[str, Any]:
	return {
		"dte": dte,
		"numero_control": numero_control,
		"proveedor": proveedor,
		"resultado": resultado,
		"factura": factura,
		"motivo": motivo,
	}


def _validar_acceso_tanda(dtes_unicos: list[str]) -> dict[str, Any]:
	"""Verifica rol, lectura y acceso a la empresa de todos los DTE antes de tocar ninguno."""
	usuario = frappe.session.user
	es_admin = usuario == "Administrator"
	roles = frappe.get_roles(usuario)
	if not es_admin and not (ROLES_REVISION & set(roles)):
		frappe.throw(
			_("Su rol no tiene permiso para aprobar y contabilizar DTE de compra."),
			frappe.PermissionError,
		)

	frappe.has_permission(DOCTYPE_DTE_COMPRA, "read", throw=True)

	cabeceras: dict[str, Any] = {}
	for nombre in dtes_unicos:
		cabecera = frappe.db.get_value(
			DOCTYPE_DTE_COMPRA,
			nombre,
			["name", "company", "numero_control", "emisor_nombre", "proveedor"],
			as_dict=True,
		)
		if not cabecera:
			frappe.throw(
				_("El DTE de compra «{0}» no existe.").format(nombre),
				title=_("DTE no encontrado"),
			)
		if not _tiene_acceso(cabecera.company):
			frappe.throw(
				_("No tiene acceso a la empresa del DTE «{0}».").format(nombre),
				frappe.PermissionError,
			)
		frappe.has_permission(DOCTYPE_DTE_COMPRA, "read", doc=nombre, throw=True)
		cabeceras[nombre] = cabecera

	return cabeceras


def aprobar_lote_dte_compra(dtes: list | str) -> list[dict[str, Any]]:
	"""Crea y valida las facturas de los DTE elegibles de una tanda (máximo 10), uno por transacción."""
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

		try:
			doc = frappe.get_doc(DOCTYPE_DTE_COMPRA, dte_name)
			numero_control = (doc.numero_control or "").strip() or numero_control
			proveedor = (doc.emisor_nombre or "").strip() or (doc.proveedor or "").strip() or proveedor

			info_periodo = None
			if doc.periodo:
				info_periodo = frappe.db.get_value(
					DOCTYPE_PERIODO,
					doc.periodo,
					["name", "estado", "titulo"],
					as_dict=True,
				)

			factura_docstatus: int | None = None
			if doc.estado == ESTADO_APROBADO and doc.factura_compra:
				docstatus_raw = frappe.db.get_value(
					DOCTYPE_FACTURA_COMPRA,
					doc.factura_compra,
					"docstatus",
				)
				if docstatus_raw is not None:
					factura_docstatus = int(docstatus_raw)

			partida: dict[str, Any] | None = None
			if doc.estado in ESTADOS_POR_REVISAR or (
				doc.estado == ESTADO_APROBADO and doc.factura_compra and factura_docstatus == 0
			):
				partida, _moneda = calcular_partida_dte(doc)

			clasificada = esta_clasificada(
				doc.get("clasif_origen"),
				doc.get("clasif_tipo_operacion"),
				doc.get("clasif_clasificacion"),
				doc.get("clasif_sector"),
				doc.get("clasif_tipo_costo_gasto"),
			)

			motivo = motivo_no_elegible(
				estado=doc.estado,
				factura_compra=doc.factura_compra,
				factura_docstatus=factura_docstatus,
				periodo=info_periodo.name if info_periodo else None,
				estado_periodo=info_periodo.estado if info_periodo else None,
				titulo_periodo=info_periodo.titulo if info_periodo else None,
				advertencias=doc.advertencias,
				clasificada=clasificada,
				partida=partida,
			)
			if motivo is not None:
				resultados.append(
					_resultado_dte(
						dte_name,
						numero_control,
						proveedor,
						RESULTADO_OMITIDO,
						None,
						motivo,
					)
				)
				continue

			if doc.estado in ESTADOS_POR_REVISAR:
				creada = crear_factura_compra(dte_name)
				factura_name = creada["factura"]
			else:
				factura_name = doc.factura_compra

			factura = frappe.get_doc(DOCTYPE_FACTURA_COMPRA, factura_name)
			factura.submit()
			frappe.db.commit()
		except frappe.QueryDeadlockError:
			frappe.db.rollback()
			_limpiar_message_log(mensajes_antes)
			resultados.append(
				_resultado_dte(
					dte_name,
					numero_control,
					proveedor,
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
					proveedor,
					RESULTADO_RECHAZADO,
					None,
					_texto_plano(exc),
				)
			)
		except Exception:
			frappe.db.rollback()
			_limpiar_message_log(mensajes_antes)
			frappe.log_error(
				title=f"Error inesperado al aprobar DTE en lote ({dte_name})"[:140],
				message=frappe.get_traceback(),
			)
			frappe.db.commit()
			resultados.append(
				_resultado_dte(
					dte_name,
					numero_control,
					proveedor,
					RESULTADO_ERROR,
					None,
					MENSAJE_LOTE_ERROR_INESPERADO,
				)
			)
		else:
			resultados.append(
				_resultado_dte(
					dte_name,
					numero_control,
					proveedor,
					RESULTADO_CONTABILIZADO,
					factura_name,
					None,
				)
			)

	return resultados
