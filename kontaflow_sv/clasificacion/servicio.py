"""Servicio de clasificación F-07 (columnas Q, R, S y T): campos en Company, propuesta y acción en DTE."""

from __future__ import annotations

from typing import Any

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from kontaflow_sv.bandeja.reglas import (
	ACCION_CLASIFICACION,
	ESTADO_DESCARTADO,
	ROLES_CONTABILIZACION,
	ROLES_REVISION,
)
from kontaflow_sv.bandeja.servicio import (
	_bloquear_periodos,
	_cargar_dte_bloqueado_coherente,
	_leer_cabecera_dte_autorizado,
)
from kontaflow_sv.clasificacion.reglas import (
	CAMPOS_CLASIFICACION_EMPRESA,
	CAMPOS_EMPRESA_CLASIFICACION,
	MENSAJE_CLASIFICACION_MANUAL_NO_SUSTITUYE,
	MENSAJE_CLASIFICACION_VACIA_ACCION,
	MENSAJE_CLASIFICAR_DESCARTADO,
	MENSAJE_SIN_CLASIFICACION_POR_DEFECTO,
	ORIGEN_MANUAL,
	ORIGEN_SIN_CLASIFICAR,
	_texto,
	formatear_motivo_clasificacion,
	motivo_no_clasificable,
	resolver_clasificacion,
	validar_clasificacion,
)
from kontaflow_sv.factura_compra.reglas import formatear_lista_problemas_html
from kontaflow_sv.periodo.servicio import mensaje_conflicto_concurrente
from kontaflow_sv.proveedores.reglas import DOCTYPE_PROVEEDOR, DOCTYPE_PROVEEDOR_CUENTA


class ErrorSinClasificacionPorDefecto(frappe.ValidationError):
	"""Ni el proveedor ni la empresa tienen clasificación por defecto para proponer al DTE."""


def instalar_campos_clasificacion() -> None:
	"""Crea o actualiza los campos ``kf_clasif_*`` en ``Company`` de forma idempotente."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(CAMPOS_CLASIFICACION_EMPRESA, update=True)


def validar_clasificacion_company_doc(doc: Any, method: str | None = None) -> None:
	"""Hook ``validate`` de ``Company``: valida la clasificación por defecto para los anexos."""
	errores = validar_clasificacion(
		doc.get("kf_clasif_tipo_operacion"),
		doc.get("kf_clasif_clasificacion"),
		doc.get("kf_clasif_sector"),
		doc.get("kf_clasif_tipo_costo_gasto"),
	)
	if errores:
		frappe.throw("\n".join(errores), exc=frappe.ValidationError)


def proponer_clasificacion_para_dte(
	proveedor: str | None,
	company: str,
) -> tuple[dict[str, str | None], str]:
	"""Lee proveedor y empresa sin bloqueo y resuelve la clasificación propuesta al cargar un DTE."""
	fila_proveedor = None
	if proveedor:
		fila_proveedor = frappe.db.get_value(
			DOCTYPE_PROVEEDOR_CUENTA,
			{"parent": proveedor, "parenttype": DOCTYPE_PROVEEDOR, "company": company},
			["tipo_operacion", "clasificacion", "sector", "tipo_costo_gasto"],
			as_dict=True,
		)

	datos_empresa = frappe.db.get_value(
		"Company",
		company,
		list(CAMPOS_EMPRESA_CLASIFICACION),
		as_dict=True,
	)
	return resolver_clasificacion(fila_proveedor, datos_empresa)


def clasificar_dte_compra(
	dte: str,
	tipo_operacion: str,
	clasificacion: str,
	sector: str,
	tipo_costo_gasto: str,
	guardar_en_proveedor: int = 0,
) -> dict[str, Any]:
	"""Asigna manualmente la clasificación F-07 a un DTE y, opcionalmente, al proveedor en esa empresa."""
	try:
		previo = _leer_cabecera_dte_autorizado(dte)
		usuario = frappe.session.user
		es_admin = usuario == "Administrator"
		roles = frappe.get_roles(usuario)
		if not es_admin and not (ROLES_REVISION & set(roles)):
			frappe.throw(
				_("Su rol no tiene permiso para clasificar el DTE."),
				frappe.PermissionError,
			)

		guardar_prov = bool(cint(guardar_en_proveedor))
		if guardar_prov and not es_admin and not (ROLES_CONTABILIZACION & set(roles)):
			frappe.throw(
				_("Su rol no puede guardar la clasificación como predeterminada del proveedor."),
				frappe.PermissionError,
			)

		periodos = _bloquear_periodos([previo.periodo])
		doc = _cargar_dte_bloqueado_coherente(dte, previo.periodo)

		info_periodo = periodos.get(doc.periodo) if doc.periodo else None
		motivo_bloqueo = motivo_no_clasificable(
			doc.estado,
			info_periodo.name if info_periodo else None,
			info_periodo.estado if info_periodo else None,
			info_periodo.titulo if info_periodo else None,
		)
		if motivo_bloqueo:
			titulo = (
				_("Estado no permitido")
				if doc.estado == ESTADO_DESCARTADO and motivo_bloqueo == MENSAJE_CLASIFICAR_DESCARTADO
				else _("Período no editable")
			)
			frappe.throw(motivo_bloqueo, title=titulo)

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

		proveedor_nombre = (doc.proveedor or "").strip()
		if guardar_prov and not proveedor_nombre:
			frappe.throw(
				_(
					"El DTE no tiene proveedor enlazado; no se puede guardar la clasificación como predeterminada."
				),
				title=_("Proveedor no enlazado"),
			)

		origen_anterior = doc.clasif_origen or ORIGEN_SIN_CLASIFICAR
		anteriores = (
			doc.clasif_tipo_operacion or "",
			doc.clasif_clasificacion or "",
			doc.clasif_sector or "",
			doc.clasif_tipo_costo_gasto or "",
		)
		sin_cambios_dte = anteriores == (vq, vr, vs, vt) and origen_anterior == ORIGEN_MANUAL

		if sin_cambios_dte and not guardar_prov:
			return {
				"name": doc.name,
				"clasif_tipo_operacion": vq,
				"clasif_clasificacion": vr,
				"clasif_sector": vs,
				"clasif_tipo_costo_gasto": vt,
				"origen": ORIGEN_MANUAL,
				"sin_cambios": True,
				"proveedor_actualizado": False,
			}

		punto_guardado = "kf_clasificar_dte"
		frappe.db.savepoint(punto_guardado)
		proveedor_actualizado = False
		try:
			if not sin_cambios_dte:
				motivo = formatear_motivo_clasificacion((vq, vr, vs, vt), anteriores, origen_anterior)
				doc.clasif_tipo_operacion = vq
				doc.clasif_clasificacion = vr
				doc.clasif_sector = vs
				doc.clasif_tipo_costo_gasto = vt
				doc.clasif_origen = ORIGEN_MANUAL
				doc.append(
					"bitacora",
					{
						"fecha": now_datetime(),
						"usuario": usuario,
						"accion": ACCION_CLASIFICACION,
						"estado_anterior": doc.estado,
						"estado_nuevo": doc.estado,
						"motivo": motivo,
					},
				)
				doc.flags.cambio_flujo_autorizado = True
				doc.save(ignore_permissions=True)

			if guardar_prov:
				# Orden de bloqueo: período → DTE → Supplier.
				sup = frappe.get_doc(DOCTYPE_PROVEEDOR, proveedor_nombre, for_update=True)
				fila_existente = next(
					(f for f in (sup.get("kf_cuentas_gasto") or []) if f.company == doc.company),
					None,
				)
				if fila_existente is not None:
					fila_existente.tipo_operacion = vq
					fila_existente.clasificacion = vr
					fila_existente.sector = vs
					fila_existente.tipo_costo_gasto = vt
				else:
					sup.append(
						"kf_cuentas_gasto",
						{
							"company": doc.company,
							"tipo_operacion": vq,
							"clasificacion": vr,
							"sector": vs,
							"tipo_costo_gasto": vt,
						},
					)
				sup.save(ignore_permissions=True)
				proveedor_actualizado = True
		except frappe.QueryDeadlockError, frappe.TimestampMismatchError:
			raise
		except Exception:
			frappe.db.rollback(save_point=punto_guardado)
			raise
	except frappe.QueryDeadlockError, frappe.TimestampMismatchError:
		frappe.db.rollback()
		frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))

	return {
		"name": doc.name,
		"clasif_tipo_operacion": vq,
		"clasif_clasificacion": vr,
		"clasif_sector": vs,
		"clasif_tipo_costo_gasto": vt,
		"origen": ORIGEN_MANUAL,
		"sin_cambios": sin_cambios_dte,
		"proveedor_actualizado": proveedor_actualizado,
	}


def aplicar_clasificacion_por_defecto_dte(dte: str) -> dict[str, Any]:
	"""Aplica al DTE la clasificación por defecto del proveedor en la empresa o de la empresa.

	Respeta el mismo acceso, rol y bloqueo período → DTE que ``clasificar_dte_compra``.
	No sustituye clasificaciones manuales; sí recalcula DTE con origen «Proveedor» o «Empresa».
	"""
	try:
		previo = _leer_cabecera_dte_autorizado(dte)
		usuario = frappe.session.user
		es_admin = usuario == "Administrator"
		roles = frappe.get_roles(usuario)
		if not es_admin and not (ROLES_REVISION & set(roles)):
			frappe.throw(
				_("Su rol no tiene permiso para clasificar el DTE."),
				frappe.PermissionError,
			)

		periodos = _bloquear_periodos([previo.periodo])
		doc = _cargar_dte_bloqueado_coherente(dte, previo.periodo)

		info_periodo = periodos.get(doc.periodo) if doc.periodo else None
		motivo_bloqueo = motivo_no_clasificable(
			doc.estado,
			info_periodo.name if info_periodo else None,
			info_periodo.estado if info_periodo else None,
			info_periodo.titulo if info_periodo else None,
		)
		if motivo_bloqueo:
			titulo = (
				_("Estado no permitido")
				if doc.estado == ESTADO_DESCARTADO and motivo_bloqueo == MENSAJE_CLASIFICAR_DESCARTADO
				else _("Período no editable")
			)
			frappe.throw(motivo_bloqueo, title=titulo)

		origen_anterior = doc.clasif_origen or ORIGEN_SIN_CLASIFICAR
		if origen_anterior == ORIGEN_MANUAL:
			frappe.throw(
				_(MENSAJE_CLASIFICACION_MANUAL_NO_SUSTITUYE),
				title=_("Clasificación manual"),
			)

		propuesta, origen_propuesto = proponer_clasificacion_para_dte(doc.proveedor, doc.company)
		if origen_propuesto == ORIGEN_SIN_CLASIFICAR:
			frappe.throw(
				_(MENSAJE_SIN_CLASIFICACION_POR_DEFECTO),
				exc=ErrorSinClasificacionPorDefecto,
				title=_("Sin clasificación por defecto"),
			)

		vq = _texto(propuesta.get("tipo_operacion"))
		vr = _texto(propuesta.get("clasificacion"))
		vs = _texto(propuesta.get("sector"))
		vt = _texto(propuesta.get("tipo_costo_gasto"))

		anteriores = (
			doc.clasif_tipo_operacion or "",
			doc.clasif_clasificacion or "",
			doc.clasif_sector or "",
			doc.clasif_tipo_costo_gasto or "",
		)
		sin_cambios = anteriores == (vq, vr, vs, vt) and origen_anterior == origen_propuesto
		if sin_cambios:
			return {
				"name": doc.name,
				"clasif_tipo_operacion": vq,
				"clasif_clasificacion": vr,
				"clasif_sector": vs,
				"clasif_tipo_costo_gasto": vt,
				"origen": origen_propuesto,
				"sin_cambios": True,
			}

		motivo = formatear_motivo_clasificacion(
			(vq, vr, vs, vt),
			anteriores,
			origen_anterior,
			origen_nuevo=origen_propuesto,
		)
		doc.clasif_tipo_operacion = vq
		doc.clasif_clasificacion = vr
		doc.clasif_sector = vs
		doc.clasif_tipo_costo_gasto = vt
		doc.clasif_origen = origen_propuesto
		doc.append(
			"bitacora",
			{
				"fecha": now_datetime(),
				"usuario": usuario,
				"accion": ACCION_CLASIFICACION,
				"estado_anterior": doc.estado,
				"estado_nuevo": doc.estado,
				"motivo": motivo,
			},
		)
		doc.flags.cambio_flujo_autorizado = True
		doc.save(ignore_permissions=True)
	except frappe.QueryDeadlockError, frappe.TimestampMismatchError:
		frappe.db.rollback()
		frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))

	return {
		"name": doc.name,
		"clasif_tipo_operacion": vq,
		"clasif_clasificacion": vr,
		"clasif_sector": vs,
		"clasif_tipo_costo_gasto": vt,
		"origen": origen_propuesto,
		"sin_cambios": False,
	}
