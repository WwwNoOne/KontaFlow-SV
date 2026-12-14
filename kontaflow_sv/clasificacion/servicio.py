"""Servicio de clasificación F-07 (columnas Q, R, S y T): campos en Company, propuesta y acción en DTE."""

from __future__ import annotations

from typing import Any

import frappe
from frappe import _
from frappe.utils import now_datetime

from kontaflow_sv.bandeja.reglas import (
	ACCION_CLASIFICACION,
	ESTADO_DESCARTADO,
	ROLES_REVISION,
	ErrorTransicionDTE,
	validar_periodo_editable,
)
from kontaflow_sv.bandeja.servicio import (
	_bloquear_periodos,
	_cargar_dte_bloqueado_coherente,
	_leer_cabecera_dte_autorizado,
)
from kontaflow_sv.clasificacion.reglas import (
	CAMPOS_CLASIFICACION_EMPRESA,
	CAMPOS_EMPRESA_CLASIFICACION,
	MENSAJE_CLASIFICACION_VACIA_ACCION,
	ORIGEN_MANUAL,
	ORIGEN_SIN_CLASIFICAR,
	_texto,
	formatear_motivo_clasificacion,
	resolver_clasificacion,
	validar_clasificacion,
)
from kontaflow_sv.factura_compra.reglas import formatear_lista_problemas_html
from kontaflow_sv.periodo.servicio import mensaje_conflicto_concurrente
from kontaflow_sv.proveedores.reglas import DOCTYPE_PROVEEDOR, DOCTYPE_PROVEEDOR_CUENTA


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

		periodos = _bloquear_periodos([previo.periodo])
		doc = _cargar_dte_bloqueado_coherente(dte, previo.periodo)

		info_periodo = periodos.get(doc.periodo) if doc.periodo else None
		if info_periodo:
			try:
				validar_periodo_editable(info_periodo.name, info_periodo.estado, info_periodo.titulo)
			except ErrorTransicionDTE as exc:
				frappe.throw(str(exc), title=_("Período no editable"))

		if doc.estado == ESTADO_DESCARTADO:
			frappe.throw(
				_("No puede clasificar un DTE descartado; restáurelo primero."),
				title=_("Estado no permitido"),
			)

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

		guardar_prov = bool(int(guardar_en_proveedor or 0))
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
