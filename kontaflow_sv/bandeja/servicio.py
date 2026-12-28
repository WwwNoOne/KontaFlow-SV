"""Servicio de la bandeja de DTE (compra y venta): transiciones, traslado de período y descarga del original."""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

from kontaflow_sv.bandeja.reglas import (
	ACCION_CAMBIO_PERIODO,
	ESTADOS_DTE_TRASLADABLES,
	ROLES_CONTABILIZACION,
	ErrorPermisoDTE,
	ErrorTransicionDTE,
	en_plazo_traslado,
	es_fuera_de_periodo,
	validar_marca_devolucion_venta,
	validar_periodo_editable,
	validar_transicion_dte,
	validar_traslado_periodo,
)
from kontaflow_sv.ingesta.dte_venta import DOCTYPE_DTE_VENTA
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.periodo.reglas import ESTADOS_ADMITEN_DTE, ESTADOS_BLOQUEAN_DTE
from kontaflow_sv.periodo.servicio import mensaje_conflicto_concurrente
from kontaflow_sv.usuarios.espacio import verificar_empresa_trabajo

DOCTYPE_DTE_COMPRA = "KontaFlow DTE Compra"
DOCTYPES_DTE_PERMITIDOS: frozenset[str] = frozenset({DOCTYPE_DTE_COMPRA, DOCTYPE_DTE_VENTA})
DOCTYPE_PERIODO = "KontaFlow Periodo"


def _validar_doctype_dte(doctype: str) -> str:
	if doctype not in DOCTYPES_DTE_PERMITIDOS:
		frappe.throw(_("Tipo de documento DTE no admitido."), frappe.ValidationError)
	return doctype


def _mensaje_dte_obligatorio(doctype: str) -> str:
	if doctype == DOCTYPE_DTE_VENTA:
		return _("Indique el DTE de venta.")
	return _("Indique el DTE de compra.")


def _cargar_dte_autorizado(
	dte: str,
	*,
	for_update: bool = False,
	doctype: str = DOCTYPE_DTE_COMPRA,
):
	_validar_doctype_dte(doctype)
	if not dte or not isinstance(dte, str):
		frappe.throw(_mensaje_dte_obligatorio(doctype), title=_("DTE obligatorio"))
	company = frappe.db.get_value(doctype, dte, "company")
	if not company or not _tiene_acceso(company):
		frappe.throw(_("No tiene acceso al DTE indicado."), frappe.PermissionError)
	verificar_empresa_trabajo(company)
	frappe.has_permission(doctype, "read", throw=True)
	return frappe.get_doc(doctype, dte, for_update=for_update)


def _leer_cabecera_dte_autorizado(dte: str, *, doctype: str = DOCTYPE_DTE_COMPRA) -> frappe._dict:
	"""Lee ``company`` y ``periodo`` del DTE sin bloqueo tras validar acceso y lectura."""
	_validar_doctype_dte(doctype)
	if not dte or not isinstance(dte, str):
		frappe.throw(_mensaje_dte_obligatorio(doctype), title=_("DTE obligatorio"))
	previo = frappe.db.get_value(doctype, dte, ["company", "periodo"], as_dict=True)
	if not previo or not _tiene_acceso(previo.company):
		frappe.throw(_("No tiene acceso al DTE indicado."), frappe.PermissionError)
	verificar_empresa_trabajo(previo.company)
	frappe.has_permission(doctype, "read", throw=True)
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


def _cargar_dte_bloqueado_coherente(
	dte: str,
	periodo_previo: str | None,
	*,
	doctype: str = DOCTYPE_DTE_COMPRA,
):
	"""Bloquea el DTE con ``FOR UPDATE`` y verifica que su período no cambió antes del bloqueo."""
	_validar_doctype_dte(doctype)
	doc = frappe.get_doc(doctype, dte, for_update=True)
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


def cambiar_estado_dte(
	dte: str,
	nuevo_estado: str,
	motivo: str = "",
	doctype: str = DOCTYPE_DTE_COMPRA,
) -> dict:
	"""Ejecuta una transición de estado del DTE con bloqueo en orden período → DTE y bitácora."""
	_validar_doctype_dte(doctype)
	try:
		previo = _leer_cabecera_dte_autorizado(dte, doctype=doctype)
		periodos = _bloquear_periodos([previo.periodo])
		doc = _cargar_dte_bloqueado_coherente(dte, previo.periodo, doctype=doctype)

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


def mover_dte_de_periodo(
	dte: str,
	periodo_destino: str,
	motivo: str,
	doctype: str = DOCTYPE_DTE_COMPRA,
) -> dict:
	"""Traslada un DTE a otro período existente de la misma empresa dentro del plazo legal."""
	_validar_doctype_dte(doctype)
	try:
		previo = _leer_cabecera_dte_autorizado(dte, doctype=doctype)
		usuario = frappe.session.user
		es_admin = usuario == "Administrator"
		roles = frappe.get_roles(usuario)

		if not es_admin and not (ROLES_CONTABILIZACION & set(roles)):
			frappe.throw(
				_("Su rol no tiene permiso para trasladar el DTE de período."), frappe.PermissionError
			)

		if not periodo_destino or not isinstance(periodo_destino, str):
			frappe.throw(_("Indique el período destino."), title=_("Período obligatorio"))

		periodos = _bloquear_periodos([previo.periodo, periodo_destino])
		doc = _cargar_dte_bloqueado_coherente(dte, previo.periodo, doctype=doctype)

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


def periodos_destino_dte(dte: str, doctype: str = DOCTYPE_DTE_COMPRA) -> list[dict]:
	"""Devuelve los períodos existentes válidos a los que puede trasladarse el DTE indicado."""
	_validar_doctype_dte(doctype)
	doc = _cargar_dte_autorizado(dte, for_update=False, doctype=doctype)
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


def obtener_dte_original(dte: str, doctype: str = DOCTYPE_DTE_COMPRA) -> tuple[str, bytes]:
	"""Devuelve ``(nombre_archivo, bytes_exactos)`` del JSON original guardado del DTE."""
	_validar_doctype_dte(doctype)
	if not dte or not isinstance(dte, str):
		frappe.throw(_mensaje_dte_obligatorio(doctype), title=_("DTE obligatorio"))
	registro = frappe.db.get_value(
		doctype,
		dte,
		["company", "codigo_generacion", "dte_original"],
		as_dict=True,
	)
	if not registro or not _tiene_acceso(registro.company):
		frappe.throw(_("No tiene acceso al DTE indicado."), frappe.PermissionError)
	verificar_empresa_trabajo(registro.company)
	frappe.has_permission(doctype, "read", throw=True)

	contenido = (registro.dte_original or "").encode("utf-8")
	nombre = f"{registro.codigo_generacion}.json"
	return nombre, contenido


def marcar_devolucion_dte_venta(dte: str, valor: int | bool) -> dict:
	"""Marca o desmarca ``devolucion_producto`` en una nota de crédito (05) de una empresa con inventario."""
	nuevo_valor = 1 if cint(valor) else 0
	try:
		previo = _leer_cabecera_dte_autorizado(dte, doctype=DOCTYPE_DTE_VENTA)
		periodos = _bloquear_periodos([previo.periodo])
		doc = _cargar_dte_bloqueado_coherente(dte, previo.periodo, doctype=DOCTYPE_DTE_VENTA)

		usuario = frappe.session.user
		es_admin = usuario == "Administrator"
		roles = frappe.get_roles(usuario)
		lleva_inventario = bool(
			int(frappe.db.get_value("Company", doc.company, "enable_perpetual_inventory") or 0)
		)
		info_periodo = periodos.get(doc.periodo) if doc.periodo else None

		try:
			accion = validar_marca_devolucion_venta(
				tipo_dte=doc.tipo_dte,
				lleva_inventario=lleva_inventario,
				estado_dte=doc.estado,
				roles_usuario=roles,
				es_admin=es_admin,
				periodo_actual=info_periodo.name if info_periodo else None,
				estado_periodo_actual=info_periodo.estado if info_periodo else None,
				titulo_periodo_actual=info_periodo.titulo if info_periodo else None,
				nuevo_valor=bool(nuevo_valor),
			)
		except ErrorPermisoDTE as exc:
			frappe.throw(str(exc), frappe.PermissionError)
		except ErrorTransicionDTE as exc:
			frappe.throw(str(exc), title=_("Devolución no permitida"))

		valor_anterior = 1 if cint(doc.get("devolucion_producto")) else 0
		if valor_anterior == nuevo_valor:
			return {
				"name": doc.name,
				"company": doc.company,
				"devolucion_producto": nuevo_valor,
				"sin_cambios": True,
			}

		doc.devolucion_producto = nuevo_valor
		doc.append(
			"bitacora",
			{
				"fecha": now_datetime(),
				"usuario": usuario,
				"accion": accion,
				"estado_anterior": doc.estado,
				"estado_nuevo": doc.estado,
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
		"devolucion_producto": int(doc.devolucion_producto),
		"accion": accion,
	}
