"""Servicio de la bandeja de DTE de compra: transiciones, traslado de período y descarga del original."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import now_datetime

from kontaflow_sv.bandeja.reglas import (
	ACCION_CAMBIO_PERIODO,
	ESTADOS_DTE_TRASLADABLES,
	ROLES_REVISION,
	ErrorPermisoDTE,
	ErrorTransicionDTE,
	en_plazo_traslado,
	es_fuera_de_periodo,
	validar_periodo_editable,
	validar_transicion_dte,
	validar_traslado_periodo,
)
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.periodo.reglas import ESTADOS_ADMITEN_DTE, ESTADOS_BLOQUEAN_DTE
from kontaflow_sv.periodo.servicio import mensaje_conflicto_concurrente

DOCTYPE_DTE_COMPRA = "KontaFlow DTE Compra"
DOCTYPE_PERIODO = "KontaFlow Periodo"


def _cargar_dte_autorizado(dte: str, *, for_update: bool = False):
	if not dte or not isinstance(dte, str):
		frappe.throw(_("Indique el DTE de compra."), title=_("DTE obligatorio"))
	company = frappe.db.get_value(DOCTYPE_DTE_COMPRA, dte, "company")
	if not company or not _tiene_acceso(company):
		frappe.throw(_("No tiene acceso al DTE indicado."), frappe.PermissionError)
	frappe.has_permission(DOCTYPE_DTE_COMPRA, "read", throw=True)
	return frappe.get_doc(DOCTYPE_DTE_COMPRA, dte, for_update=for_update)


def _leer_cabecera_dte_autorizado(dte: str) -> frappe._dict:
	"""Lee ``company`` y ``periodo`` del DTE sin bloqueo tras validar acceso y lectura."""
	if not dte or not isinstance(dte, str):
		frappe.throw(_("Indique el DTE de compra."), title=_("DTE obligatorio"))
	previo = frappe.db.get_value(DOCTYPE_DTE_COMPRA, dte, ["company", "periodo"], as_dict=True)
	if not previo or not _tiene_acceso(previo.company):
		frappe.throw(_("No tiene acceso al DTE indicado."), frappe.PermissionError)
	frappe.has_permission(DOCTYPE_DTE_COMPRA, "read", throw=True)
	return previo


def _bloquear_periodos(nombres: list[str | None]) -> dict[str, frappe._dict]:
	"""Bloquea los períodos implicados en orden ascendente por ``name`` con lectura bloqueante.

	Orden único de bloqueo en todo el sistema: períodos (por ``name`` ascendente) → DTE.
	Tanto la ingesta (``asignar_periodo_para_dte``), la bandeja (``cambiar_estado_dte``,
	``mover_dte_de_periodo``) como el cierre (``cambiar_estado_periodo``) respetan este mismo
	orden, evitando interbloqueos circulares entre traslados simultáneos o entre la ingesta,
	la bandeja y el cierre del período.

	La lectura bloqueante (``FOR UPDATE``) es necesaria en ``REPEATABLE READ`` para esperar a
	cualquier transacción en curso y leer los datos recién confirmados en lugar de la instantánea
	anterior. Con ``innodb_snapshot_isolation = ON`` (MariaDB >= 11.6), si una fila bloqueada
	cambió después de abrir la instantánea puede producirse el error 1020
	(``QueryDeadlockError``); es aceptable porque la operación falla entera.
	"""
	bloqueados: dict[str, frappe._dict] = {}
	for nombre in sorted({n for n in nombres if n}):
		filas = frappe.db.sql(
			f"SELECT `name`, `company`, `anio`, `mes`, `titulo`, `estado` "
			f"FROM `tab{DOCTYPE_PERIODO}` "
			"WHERE `name` = %(name)s "
			"FOR UPDATE",
			{"name": nombre},
			as_dict=True,
		)
		if filas:
			bloqueados[nombre] = filas[0]
	return bloqueados


def _cargar_dte_bloqueado_coherente(dte: str, periodo_previo: str | None):
	"""Bloquea el DTE con ``FOR UPDATE`` y verifica que su período no cambió antes del bloqueo."""
	doc = frappe.get_doc(DOCTYPE_DTE_COMPRA, dte, for_update=True)
	if (doc.periodo or "") != (periodo_previo or ""):
		frappe.throw(
			_("El DTE cambió mientras se procesaba. Intente de nuevo."),
			title=_("DTE modificado"),
		)
	return doc


def _leer_estado_periodo(periodo: str | None) -> dict | None:
	if not periodo:
		return None
	return frappe.db.get_value(DOCTYPE_PERIODO, periodo, ["name", "titulo", "estado"], as_dict=True)


def cambiar_estado_dte(dte: str, nuevo_estado: str, motivo: str = "") -> dict:
	"""Ejecuta una transición de estado del DTE con bloqueo en orden período → DTE y bitácora."""
	try:
		previo = _leer_cabecera_dte_autorizado(dte)
		periodos = _bloquear_periodos([previo.periodo])
		doc = _cargar_dte_bloqueado_coherente(dte, previo.periodo)

		estado_anterior = doc.estado
		usuario = frappe.session.user
		es_admin = usuario == "Administrator"
		roles = frappe.get_roles(usuario)

		info_periodo = periodos.get(doc.periodo) if doc.periodo else None
		try:
			accion, motivo_limpio = validar_transicion_dte(
				estado_anterior,
				nuevo_estado,
				roles,
				es_admin=es_admin,
				motivo=motivo,
			)
			if info_periodo:
				validar_periodo_editable(info_periodo.name, info_periodo.estado, info_periodo.titulo)
		except ErrorPermisoDTE as exc:
			frappe.throw(str(exc), frappe.PermissionError)
		except ErrorTransicionDTE as exc:
			frappe.throw(str(exc), title=_("Transición no permitida"))

		ahora = now_datetime()
		doc.estado = nuevo_estado
		doc.append(
			"bitacora",
			{
				"fecha": ahora,
				"usuario": usuario,
				"accion": accion,
				"estado_anterior": estado_anterior,
				"estado_nuevo": nuevo_estado,
				"motivo": motivo_limpio,
			},
		)
		doc.flags.cambio_flujo_autorizado = True
		doc.save(ignore_permissions=True)
	except frappe.QueryDeadlockError:
		frappe.db.rollback()
		frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))

	return {
		"name": doc.name,
		"company": doc.company,
		"estado_anterior": estado_anterior,
		"estado": doc.estado,
	}


def mover_dte_de_periodo(dte: str, periodo_destino: str, motivo: str) -> dict:
	"""Traslada un DTE a otro período existente de la misma empresa dentro del plazo legal."""
	try:
		previo = _leer_cabecera_dte_autorizado(dte)
		usuario = frappe.session.user
		es_admin = usuario == "Administrator"
		roles = frappe.get_roles(usuario)

		if not es_admin and not (ROLES_REVISION & set(roles)):
			frappe.throw(
				_("Su rol no tiene permiso para trasladar el DTE de período."), frappe.PermissionError
			)

		if not periodo_destino or not isinstance(periodo_destino, str):
			frappe.throw(_("Indique el período destino."), title=_("Período obligatorio"))

		periodos = _bloquear_periodos([previo.periodo, periodo_destino])
		doc = _cargar_dte_bloqueado_coherente(dte, previo.periodo)

		destino = periodos.get(periodo_destino)
		if not destino or destino.company != doc.company:
			frappe.throw(
				_("El período destino no corresponde a la empresa del DTE."),
				title=_("Traslado no permitido"),
			)

		info_actual = periodos.get(doc.periodo) if doc.periodo else None
		periodo_anterior = doc.periodo or ""
		estado_actual_periodo = info_actual.estado if info_actual else ""
		titulo_actual_periodo = info_actual.titulo if info_actual else None

		try:
			motivo_limpio, fuera_de_periodo = validar_traslado_periodo(
				estado_dte=doc.estado,
				fecha_emision=doc.fecha_emision,
				periodo_actual=periodo_anterior,
				estado_periodo_actual=estado_actual_periodo,
				titulo_periodo_actual=titulo_actual_periodo,
				periodo_destino=destino.name,
				estado_periodo_destino=destino.estado,
				titulo_periodo_destino=destino.titulo,
				anio_destino=int(destino.anio),
				mes_destino=int(destino.mes),
				roles_usuario=roles,
				es_admin=es_admin,
				motivo=motivo,
			)
		except ErrorPermisoDTE as exc:
			frappe.throw(str(exc), frappe.PermissionError)
		except ErrorTransicionDTE as exc:
			frappe.throw(str(exc), title=_("Traslado no permitido"))

		ahora = now_datetime()
		doc.periodo = destino.name
		doc.fuera_de_periodo = 1 if fuera_de_periodo else 0
		doc.append(
			"bitacora",
			{
				"fecha": ahora,
				"usuario": usuario,
				"accion": ACCION_CAMBIO_PERIODO,
				"periodo_anterior": periodo_anterior,
				"periodo_nuevo": destino.name,
				"motivo": motivo_limpio,
			},
		)
		doc.flags.cambio_flujo_autorizado = True
		doc.save(ignore_permissions=True)
	except frappe.QueryDeadlockError:
		frappe.db.rollback()
		frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))

	return {
		"name": doc.name,
		"company": doc.company,
		"periodo_anterior": periodo_anterior,
		"periodo": doc.periodo,
		"fuera_de_periodo": int(doc.fuera_de_periodo),
	}


def periodos_destino_dte(dte: str) -> list[dict]:
	"""Devuelve los períodos existentes válidos a los que puede trasladarse el DTE indicado."""
	doc = _cargar_dte_autorizado(dte, for_update=False)
	if doc.estado not in ESTADOS_DTE_TRASLADABLES:
		return []
	info_actual = _leer_estado_periodo(doc.periodo)
	if info_actual and info_actual.estado in ESTADOS_BLOQUEAN_DTE:
		return []

	candidatos = frappe.get_all(
		DOCTYPE_PERIODO,
		filters={
			"company": doc.company,
			"estado": ["in", list(ESTADOS_ADMITEN_DTE)],
			"name": ["!=", doc.periodo or ""],
		},
		fields=["name", "titulo", "anio", "mes", "estado"],
		order_by="anio asc, mes asc",
		limit=0,
	)

	validos: list[dict] = []
	for p in candidatos:
		anio = int(p.anio)
		mes = int(p.mes)
		if not en_plazo_traslado(doc.fecha_emision, anio, mes):
			continue
		validos.append(
			{
				"name": p.name,
				"titulo": p.titulo,
				"anio": anio,
				"mes": mes,
				"estado": p.estado,
				"fuera_de_periodo": 1 if es_fuera_de_periodo(doc.fecha_emision, anio, mes) else 0,
			}
		)
	return validos


def obtener_dte_original(dte: str) -> tuple[str, bytes]:
	"""Devuelve ``(nombre_archivo, bytes_exactos)`` del JSON original guardado del DTE."""
	if not dte or not isinstance(dte, str):
		frappe.throw(_("Indique el DTE de compra."), title=_("DTE obligatorio"))
	registro = frappe.db.get_value(
		DOCTYPE_DTE_COMPRA,
		dte,
		["company", "codigo_generacion", "dte_original"],
		as_dict=True,
	)
	if not registro or not _tiene_acceso(registro.company):
		frappe.throw(_("No tiene acceso al DTE indicado."), frappe.PermissionError)
	frappe.has_permission(DOCTYPE_DTE_COMPRA, "read", throw=True)

	contenido = (registro.dte_original or "").encode("utf-8")
	nombre = f"{registro.codigo_generacion}.json"
	return nombre, contenido
