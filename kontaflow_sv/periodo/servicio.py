"""Servicio de períodos contables: creación concurrente, transiciones, totales, ERPNext y checklist."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path

import frappe
from frappe import _
from frappe.utils import getdate, now_datetime, nowdate

from kontaflow_sv.bandeja.reglas import (
	ESTADO_APROBADO,
	ESTADO_CONTABILIZADO,
	ESTADO_DESCARTADO,
	ESTADO_RECIBIDO,
	ESTADOS_POR_REVISAR,
)
from kontaflow_sv.bandeja.reglas import (
	ESTADO_EN_REVISION as ESTADO_DTE_EN_REVISION,
)
from kontaflow_sv.clasificacion.reglas import ORIGEN_SIN_CLASIFICAR, esta_clasificada
from kontaflow_sv.factura_compra.reglas import formatear_lista_problemas_html
from kontaflow_sv.ingesta.dte_venta import DOCTYPE_DTE_VENTA
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.libro_compras.consulta import MODO_DEFINITIVO, TIPOS_DTE
from kontaflow_sv.libro_compras.exportacion import generar_libro_compras
from kontaflow_sv.libro_compras.vista_previa import CAMPOS_IMPORTES_RESUMEN, resumen_dte_libro
from kontaflow_sv.libro_ventas.exportacion import (
	LIBRO_CONSUMIDOR,
	LIBRO_CONTRIBUYENTES,
	generar_libro_ventas,
)
from kontaflow_sv.periodo.reglas import (
	CAMPOS_IMPORTES_CONGELADOS,
	ESTADO_ABIERTO,
	ESTADO_CERRADO,
	ESTADO_DECLARADO,
	ESTADO_EN_REVISION,
	ESTADOS_ADMITEN_DTE,
	ErrorPermisoTransicion,
	ErrorTransicion,
	calcular_totales_dte,
	confirmacion_coincide,
	es_nombre_libro_congelado,
	evaluar_verificacion_periodo,
	nombre_periodo,
	nombre_periodo_erpnext,
	resolver_periodo_para_fecha,
	validar_anio_mes,
	validar_transicion,
)

DOCTYPE_PERIODO = "KontaFlow Periodo"
DOCTYPE_DTE_COMPRA = "KontaFlow DTE Compra"
DOCTYPE_ACCOUNTING_PERIOD = "Accounting Period"
MAX_INTENTOS_ASIGNACION_PERIODO = 12


def mensaje_conflicto_concurrente() -> str:
	"""Devuelve el mensaje traducible para conflictos concurrentes entre período y DTE."""
	return _("Otro usuario modificó el período o sus DTE mientras se procesaba. Intente de nuevo.")


def _verificar_acceso_empresa(company: str) -> None:
	if not company or not isinstance(company, str):
		frappe.throw(_("Indique la empresa."), title=_("Empresa obligatoria"))
	if not _tiene_acceso(company):
		frappe.throw(_("No tiene acceso a la empresa indicada."), frappe.PermissionError)


def _leer_periodo(nombre: str, conexion_propia: bool = False) -> dict | None:
	campos = ["name", "company", "anio", "mes", "titulo", "estado", "fecha_inicio", "fecha_fin"]
	if not conexion_propia:
		return frappe.db.get_value(DOCTYPE_PERIODO, nombre, campos, as_dict=True)

	# Conexión y transacción nuevas: ven lo ya confirmado, sin alterar la transacción del llamador.
	from frappe.database import get_db

	conf = frappe.local.conf
	db = get_db(
		socket=conf.db_socket,
		host=conf.db_host,
		port=conf.db_port,
		user=conf.db_user or conf.db_name,
		password=conf.db_password,
		cur_db_name=conf.db_name,
	)
	db.connect()
	try:
		return db.get_value(DOCTYPE_PERIODO, nombre, campos, as_dict=True)
	finally:
		db.close()


def _estado_periodo_existente(company: str, anio: int, mes: int) -> str | None:
	abreviatura = frappe.get_cached_value("Company", company, "abbr")
	nombre = nombre_periodo(abreviatura, anio, mes)
	registro = _leer_periodo(nombre, conexion_propia=False)
	if registro:
		return registro["estado"]
	return None


def obtener_o_crear_periodo(company: str, anio: int | str, mes: int | str) -> dict:
	"""Devuelve el período de ``(company, anio, mes)`` y lo crea ``Abierto`` si no existe.

	**Importante:** debe llamarse antes de cualquier escritura de la transacción actual.
	Si otra petición crea el mismo período simultáneamente, el choque se resuelve igual que en
	la ingesta de DTE:
	- Con ``innodb_snapshot_isolation = ON`` (por defecto desde MariaDB 11.6): error 1020
	  (``QueryDeadlockError``). El motor revierte la transacción completa, por eso la siguiente
	  lectura en la misma conexión ya ve la fila confirmada y no se pierde trabajo del DTE (aún
	  no se ha insertado).
	- Con ``innodb_snapshot_isolation = OFF``: error 1062 (``DuplicateEntryError``). La
	  transacción conserva su instantánea anterior y no ve la fila recién confirmada; se relee
	  con una conexión nueva (``conexion_propia=True``). Si no había escrituras previas en la
	  transacción, se reinicia la instantánea local (``rollback``) para que la validación de
	  enlaces del DTE posterior vea la fila; si ya existían escrituras previas, no se revierte
	  y se lanza un error para evitar pérdidas silenciosas.
	"""
	try:
		anio_int, mes_int = validar_anio_mes(anio, mes)
	except ErrorTransicion as exc:
		frappe.throw(str(exc), title=_("Período inválido"))

	abreviatura = frappe.get_cached_value("Company", company, "abbr")
	if not abreviatura:
		frappe.throw(_("La empresa indicada no tiene abreviatura configurada."), title=_("Empresa inválida"))
	nombre = nombre_periodo(abreviatura, anio_int, mes_int)

	existente = _leer_periodo(nombre, conexion_propia=False)
	if existente:
		return dict(existente)

	doc = frappe.new_doc(DOCTYPE_PERIODO)
	doc.update(
		{
			"company": company,
			"anio": anio_int,
			"mes": mes_int,
			"estado": ESTADO_ABIERTO,
		}
	)
	# Capturar antes del insert: check_transaction_status incrementa transaction_writes antes de
	# ejecutar el INSERT en MariaDB, por lo que tras un DuplicateEntryError ya habría subido en 1.
	escrituras_previas = getattr(frappe.db, "transaction_writes", 0)
	try:
		doc.insert(ignore_permissions=True)
	except frappe.DuplicateEntryError, frappe.QueryDeadlockError:
		# Choque concurrente al crear el mismo período: ver docstring para ON y OFF.
		existente = _leer_periodo(nombre, conexion_propia=False)
		if existente:
			return dict(existente)
		existente_externo = _leer_periodo(nombre, conexion_propia=True)
		if existente_externo:
			if escrituras_previas > 0:
				frappe.throw(
					_("Otro usuario creó el mismo período al mismo tiempo. Intente de nuevo."),
					title=_("Período en conflicto"),
				)
			# Con innodb_snapshot_isolation=OFF la fila ya existe confirmada en otra conexión,
			# pero la instantánea actual no la ve; sin escrituras previas en esta transacción,
			# reiniciar la instantánea permite que la inserción posterior pase validate_links.
			frappe.db.rollback()
			return dict(existente_externo)
		raise

	return {
		"name": doc.name,
		"company": doc.company,
		"anio": doc.anio,
		"mes": doc.mes,
		"titulo": doc.titulo,
		"estado": doc.estado,
		"fecha_inicio": doc.fecha_inicio,
		"fecha_fin": doc.fecha_fin,
	}


def _bloquear_periodo_para_ingesta(nombre: str) -> dict | None:
	"""Bloquea la fila del período con ``FOR UPDATE`` y devuelve su ``name`` y ``estado`` actuales.

	Respeta el orden único de bloqueo del sistema: períodos (por ``name`` ascendente) → DTE,
	ejecutándose siempre antes de insertar el DTE.
	"""
	filas = frappe.db.sql(
		f"SELECT `name`, `estado` FROM `tab{DOCTYPE_PERIODO}` WHERE `name` = %(name)s FOR UPDATE",
		{"name": nombre},
		as_dict=True,
	)
	return dict(filas[0]) if filas else None


def asignar_periodo_para_dte(
	company: str,
	fecha_emision: date | str,
	*,
	max_intentos: int = MAX_INTENTOS_ASIGNACION_PERIODO,
) -> tuple[str, bool]:
	"""Resuelve, asegura y bloquea (``FOR UPDATE``) el período que corresponde a un DTE de compra.

	Debe ejecutarse antes de cualquier escritura de la transacción (restricción de
	``obtener_o_crear_periodo``) y antes de insertar el DTE, manteniendo el orden de bloqueo
	períodos (por ``name`` ascendente) → DTE.

	Devuelve ``(nombre_periodo, fuera_de_periodo)``.
	"""
	estados_bloqueados: dict[tuple[int, int], str] = {}

	def _estado_para_resolucion(anio: int, mes: int) -> str | None:
		if (anio, mes) in estados_bloqueados:
			return estados_bloqueados[(anio, mes)]
		return _estado_periodo_existente(company, anio, mes)

	for _intento in range(max_intentos):
		try:
			anio, mes, fuera_de_periodo = resolver_periodo_para_fecha(
				fecha_emision,
				_estado_para_resolucion,
			)
		except ErrorTransicion as exc:
			frappe.throw(str(exc), title=_("Período no disponible"))

		try:
			periodo = obtener_o_crear_periodo(company, anio, mes)
			bloqueado = _bloquear_periodo_para_ingesta(periodo["name"])
		except frappe.QueryDeadlockError:
			frappe.db.rollback()
			frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))

		if not bloqueado:
			frappe.db.rollback()
			frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))

		estado_actual = bloqueado["estado"]
		if estado_actual in ESTADOS_ADMITEN_DTE:
			return bloqueado["name"], fuera_de_periodo

		# El período se declaró o cerró antes de adquirir el bloqueo: se registra el estado real
		# leído con FOR UPDATE (visible aunque la instantánea REPEATABLE READ sea anterior) y se
		# vuelve a resolver hacia el siguiente período disponible.
		estados_bloqueados[(anio, mes)] = estado_actual

	frappe.throw(
		_(
			"No se pudo reservar un período abierto para el documento porque los períodos "
			"disponibles cambiaron mientras se procesaba. Intente de nuevo."
		),
		title=_("Período no disponible"),
	)


def periodo_de(company: str, anio: int | str, mes: int | str) -> dict:
	"""API de consulta/alta: devuelve el período de ``(company, anio, mes)`` (creándolo si falta)."""
	_verificar_acceso_empresa(company)
	frappe.has_permission(DOCTYPE_PERIODO, "read", throw=True)
	return obtener_o_crear_periodo(company, anio, mes)


def _cargar_periodo_autorizado(periodo: str, *, for_update: bool = False):
	if not periodo or not isinstance(periodo, str):
		frappe.throw(_("Indique el período contable."), title=_("Período obligatorio"))
	company = frappe.db.get_value(DOCTYPE_PERIODO, periodo, "company")
	if not company or not _tiene_acceso(company):
		frappe.throw(_("No tiene acceso al período indicado."), frappe.PermissionError)
	frappe.has_permission(DOCTYPE_PERIODO, "read", throw=True)
	return frappe.get_doc(DOCTYPE_PERIODO, periodo, for_update=for_update)


def _calcular_totales_periodo(periodo: str) -> dict:
	# Lectura bloqueante (FOR UPDATE): garantiza que en REPEATABLE READ se lean los estados y
	# períodos recién confirmados y se espere a cualquier operación de la bandeja en curso.
	# El orden de bloqueo queda alineado con la bandeja: período (ya bloqueado con for_update
	# en cambiar_estado_periodo) → DTE, lo que evita interbloqueos circulares.
	# Con innodb_snapshot_isolation = ON (MariaDB >= 11.6), un choque con un DTE recién confirmado
	# puede lanzar el error 1020 (QueryDeadlockError); es aceptable porque el cierre falla entero.
	columnas = ", ".join(f"CAST(`{campo}` AS CHAR) AS `{campo}`" for campo in CAMPOS_IMPORTES_CONGELADOS)
	filas = frappe.db.sql(
		f"SELECT `tipo_dte`, {columnas} FROM `tab{DOCTYPE_DTE_COMPRA}` "
		"WHERE `periodo` = %(periodo)s AND `estado` = %(contabilizado)s "
		"ORDER BY `name` ASC "
		"FOR UPDATE",
		{"periodo": periodo, "contabilizado": ESTADO_CONTABILIZADO},
		as_dict=True,
	)
	return calcular_totales_dte(filas)


def _contar_contabilizados_sin_factura_valida(
	contabilizados: list[dict],
	*,
	campo: str = "factura_compra",
	doctype_factura: str = "Purchase Invoice",
) -> int:
	"""Cuenta los DTE «Contabilizado» sin factura enlazada o cuya factura no tiene ``docstatus = 1``."""
	facturas_enlazadas = sorted({fila.get(campo) for fila in contabilizados if fila.get(campo)})
	facturas_validadas: set[str] = set()
	if facturas_enlazadas:
		facturas_validadas = set(
			frappe.get_all(
				doctype_factura,
				filters={"name": ["in", facturas_enlazadas], "docstatus": 1},
				pluck="name",
				limit_page_length=0,
			)
		)
	return sum(
		1 for fila in contabilizados if not fila.get(campo) or fila.get(campo) not in facturas_validadas
	)


def _verificar_periodo_interno(doc, nuevo_estado: str, *, bloquear_dte: bool = False) -> dict:
	"""Ejecuta las comprobaciones previas a «Declarado» o «Cerrado» y arma el resumen definitivo."""
	if nuevo_estado not in (ESTADO_DECLARADO, ESTADO_CERRADO):
		return {"bloqueos": [], "avisos": [], "resumen": {}}

	columnas_importes = ", ".join(
		f"CAST(`{campo}` AS CHAR) AS `{campo}`" for campo in CAMPOS_IMPORTES_RESUMEN
	)
	clausula_bloqueo = " FOR UPDATE" if bloquear_dte else ""
	filas = frappe.db.sql(
		f"""
		SELECT
			`name`,
			`estado`,
			`tipo_dte`,
			`fuera_de_periodo`,
			`factura_compra`,
			`clasif_origen`,
			`clasif_tipo_operacion`,
			`clasif_clasificacion`,
			`clasif_sector`,
			`clasif_tipo_costo_gasto`,
			{columnas_importes}
		FROM `tab{DOCTYPE_DTE_COMPRA}`
		WHERE `periodo` = %(periodo)s
		ORDER BY `name` ASC{clausula_bloqueo}
		""",
		{"periodo": doc.name},
		as_dict=True,
	)

	recibidos = 0
	en_revision = 0
	aprobados = 0
	descartados = 0
	fuera_de_periodo = 0
	contabilizados = []
	for fila in filas:
		estado = fila.estado
		if estado == ESTADO_RECIBIDO:
			recibidos += 1
		elif estado == ESTADO_DTE_EN_REVISION:
			en_revision += 1
		elif estado == ESTADO_APROBADO:
			aprobados += 1
		elif estado == ESTADO_DESCARTADO:
			descartados += 1
		elif estado == ESTADO_CONTABILIZADO:
			contabilizados.append(fila)
		if estado != ESTADO_DESCARTADO and fila.fuera_de_periodo:
			fuera_de_periodo += 1

	contabilizados_sin_clasificar = sum(
		1
		for fila in contabilizados
		if not esta_clasificada(
			fila.clasif_origen,
			fila.clasif_tipo_operacion,
			fila.clasif_clasificacion,
			fila.clasif_sector,
			fila.clasif_tipo_costo_gasto,
		)
	)

	contabilizados_sin_factura_valida = _contar_contabilizados_sin_factura_valida(contabilizados)

	contabilizados_libro = [fila for fila in contabilizados if fila.tipo_dte in TIPOS_DTE]
	importes_libro = {
		fila.name: {campo: Decimal(fila[campo]) for campo in CAMPOS_IMPORTES_RESUMEN}
		for fila in contabilizados_libro
	}
	resumen = resumen_dte_libro(contabilizados_libro, importes_libro)

	cantidad_dte_periodo = None
	iva_credito_periodo = None
	if nuevo_estado == ESTADO_CERRADO:
		totales_periodo = _calcular_totales_periodo(doc.name)
		cantidad_dte_periodo = totales_periodo["cantidad_dte"]
		iva_credito_periodo = totales_periodo["iva_credito"]

	filas_venta = frappe.db.sql(
		f"""
		SELECT `name`, `estado`, `fuera_de_periodo`, `factura_venta`
		FROM `tab{DOCTYPE_DTE_VENTA}`
		WHERE `periodo` = %(periodo)s
		ORDER BY `name` ASC{clausula_bloqueo}
		""",
		{"periodo": doc.name},
		as_dict=True,
	)
	ventas_recibidos = 0
	ventas_en_revision = 0
	ventas_aprobados = 0
	ventas_descartados = 0
	ventas_fuera_de_periodo = 0
	ventas_contabilizados = []
	for fila_v in filas_venta:
		estado_v = fila_v.estado
		if estado_v == ESTADO_RECIBIDO:
			ventas_recibidos += 1
		elif estado_v == ESTADO_DTE_EN_REVISION:
			ventas_en_revision += 1
		elif estado_v == ESTADO_APROBADO:
			ventas_aprobados += 1
		elif estado_v == ESTADO_DESCARTADO:
			ventas_descartados += 1
		elif estado_v == ESTADO_CONTABILIZADO:
			ventas_contabilizados.append(fila_v)
		if estado_v != ESTADO_DESCARTADO and fila_v.fuera_de_periodo:
			ventas_fuera_de_periodo += 1

	ventas_contabilizados_sin_factura_valida = _contar_contabilizados_sin_factura_valida(
		ventas_contabilizados,
		campo="factura_venta",
		doctype_factura="Sales Invoice",
	)

	bloqueos, avisos = evaluar_verificacion_periodo(
		nuevo_estado,
		recibidos=recibidos,
		en_revision=en_revision,
		aprobados=aprobados,
		contabilizados_sin_clasificar=contabilizados_sin_clasificar,
		contabilizados_sin_factura_valida=contabilizados_sin_factura_valida,
		fuera_de_periodo=fuera_de_periodo,
		descartados=descartados,
		cantidad_dte_libro=resumen["cantidad_dte"],
		iva_credito_libro=resumen["iva_credito"],
		cantidad_dte_periodo=cantidad_dte_periodo,
		iva_credito_periodo=iva_credito_periodo,
		ventas_recibidos=ventas_recibidos,
		ventas_en_revision=ventas_en_revision,
		ventas_aprobados=ventas_aprobados,
		ventas_contabilizados_sin_factura_valida=ventas_contabilizados_sin_factura_valida,
		ventas_fuera_de_periodo=ventas_fuera_de_periodo,
		ventas_descartados=ventas_descartados,
	)
	return {"bloqueos": bloqueos, "avisos": avisos, "resumen": resumen}


def verificar_periodo(periodo: str, nuevo_estado: str) -> dict:
	"""Verifica bloqueos, avisos y resumen del libro definitivo antes de declarar o cerrar el período."""
	doc = _cargar_periodo_autorizado(periodo)
	return _verificar_periodo_interno(doc, nuevo_estado, bloquear_dte=False)


def proteger_libro_congelado_al_eliminar(doc, method: str | None = None) -> None:
	"""Impide eliminar los libros congelados adjuntos a un período (incluye Administrator)."""
	if doc.get("attached_to_doctype") == DOCTYPE_PERIODO and es_nombre_libro_congelado(doc.get("file_name")):
		campo = doc.get("attached_to_field") or ""
		nombre = (doc.get("file_name") or "").lower()
		if campo in ("libro_ventas_contrib_archivo", "libro_ventas_consumidor_archivo") or nombre.startswith(
			"libro_ventas_"
		):
			frappe.throw(
				_("El libro de ventas congelado de un período no se puede eliminar."),
				title=_("Eliminación no permitida"),
			)
		frappe.throw(
			_("El libro de compras congelado de un período no se puede eliminar."),
			title=_("Eliminación no permitida"),
		)


def _nombre_ap_erpnext(company: str, anio: int, mes: int) -> tuple[str, str]:
	period_name = nombre_periodo_erpnext(anio, mes)
	abbr = frappe.get_cached_value("Company", company, "abbr")
	return period_name, f"{period_name} - {abbr}"


def _buscar_accounting_period_ajeno(
	company: str, fecha_inicio: date | str, fecha_fin: date | str, nombre_propio: str
) -> str | None:
	ap = frappe.qb.DocType(DOCTYPE_ACCOUNTING_PERIOD)
	filas = (
		frappe.qb.from_(ap)
		.select(ap.name)
		.where(ap.company == company)
		.where(ap.start_date <= fecha_fin)
		.where(ap.end_date >= fecha_inicio)
		.where(ap.name != nombre_propio)
		.limit(1)
	).run(as_dict=True)
	return filas[0]["name"] if filas else None


def _activar_bloqueo_erpnext(doc) -> str:
	period_name, nombre_propio = _nombre_ap_erpnext(doc.company, int(doc.anio), int(doc.mes))
	ajeno = _buscar_accounting_period_ajeno(doc.company, doc.fecha_inicio, doc.fecha_fin, nombre_propio)
	if ajeno:
		frappe.throw(
			_(
				"No puede cerrar el período porque ya existe otro período contable en ERPNext "
				"que se superpone: {0}."
			).format(ajeno),
			title=_("Período superpuesto"),
		)

	if frappe.db.exists(DOCTYPE_ACCOUNTING_PERIOD, nombre_propio):
		ap = frappe.get_doc(DOCTYPE_ACCOUNTING_PERIOD, nombre_propio)
		ap.start_date = doc.fecha_inicio
		ap.end_date = doc.fecha_fin
		ap.disabled = 0
		if not ap.closed_documents:
			for fila in ap.get_doctypes_for_closing():
				ap.append(
					"closed_documents",
					{"document_type": fila["document_type"], "closed": fila["closed"]},
				)
		ap.save(ignore_permissions=True)
		return ap.name

	ap = frappe.new_doc(DOCTYPE_ACCOUNTING_PERIOD)
	ap.company = doc.company
	ap.period_name = period_name
	ap.start_date = doc.fecha_inicio
	ap.end_date = doc.fecha_fin
	ap.disabled = 0
	# Se pueblan los documentos por defecto de ERPNext antes de insertar para evitar un fallo
	# en bootstrap_doctypes_for_closing() cuando get_doctypes_for_closing() devuelve dict planos.
	for fila in ap.get_doctypes_for_closing():
		ap.append(
			"closed_documents",
			{"document_type": fila["document_type"], "closed": fila["closed"]},
		)
	ap.insert(ignore_permissions=True)
	return ap.name


def _desactivar_bloqueo_erpnext(doc) -> None:
	_, nombre_propio = _nombre_ap_erpnext(doc.company, int(doc.anio), int(doc.mes))
	if frappe.db.exists(DOCTYPE_ACCOUNTING_PERIOD, nombre_propio):
		ap = frappe.get_doc(DOCTYPE_ACCOUNTING_PERIOD, nombre_propio)
		if not ap.disabled:
			ap.disabled = 1
			ap.save(ignore_permissions=True)


def _nombre_archivo_congelado_anterior(periodo: str, file_url: str) -> str:
	return (
		frappe.db.get_value(
			"File",
			{
				"file_url": file_url,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": periodo,
			},
			"file_name",
		)
		or Path(file_url).name
	)


def _eliminar_archivo_huerfano(ruta: str | None, file_url: str | None, periodo: str) -> None:
	"""Borra en disco el archivo recién creado si la transición falla tras insertarlo.

	Nunca oculta la excepción original; si el archivo sigue referenciado por otro ``File``
	en la base (tras el rollback), no se elimina.
	"""
	if not ruta:
		return
	try:
		if file_url and frappe.db.exists("File", {"file_url": file_url}):
			return
		path = Path(ruta)
		if path.is_file():
			path.unlink()
	except Exception:
		try:
			frappe.log_error(
				title=f"Error al eliminar archivo huérfano de período ({periodo})"[:140],
				message=frappe.get_traceback(),
			)
		except Exception:
			pass


def cambiar_estado_periodo(
	periodo: str,
	nuevo_estado: str,
	motivo: str = "",
	confirmacion: str = "",
) -> dict:
	"""Ejecuta una transición de estado del período, registra la bitácora y sincroniza ERPNext."""
	try:
		doc = _cargar_periodo_autorizado(periodo, for_update=True)
	except frappe.QueryDeadlockError:
		frappe.db.rollback()
		frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))
	estado_anterior = doc.estado
	usuario = frappe.session.user
	es_admin = usuario == "Administrator"
	roles = frappe.get_roles(usuario)
	hoy = getdate(nowdate())

	try:
		motivo_limpio = validar_transicion(
			estado_anterior,
			nuevo_estado,
			roles,
			es_admin=es_admin,
			anio=int(doc.anio),
			mes=int(doc.mes),
			hoy=hoy,
			motivo=motivo,
		)
	except ErrorPermisoTransicion as exc:
		frappe.throw(str(exc), frappe.PermissionError)
	except ErrorTransicion as exc:
		frappe.throw(str(exc), title=_("Transición no permitida"))

	if nuevo_estado in (ESTADO_DECLARADO, ESTADO_CERRADO):
		try:
			verificacion = _verificar_periodo_interno(doc, nuevo_estado, bloquear_dte=True)
		except frappe.QueryDeadlockError:
			frappe.db.rollback()
			frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))
		if verificacion["bloqueos"]:
			titulo_bloqueo = (
				_("No se puede cerrar el período")
				if nuevo_estado == ESTADO_CERRADO
				else _("No se puede declarar el período")
			)
			frappe.throw(
				formatear_lista_problemas_html(verificacion["bloqueos"]),
				title=titulo_bloqueo,
			)
		if not confirmacion_coincide(confirmacion, doc.titulo):
			if nuevo_estado == ESTADO_CERRADO:
				frappe.throw(
					_("Para cerrar el período escriba su nombre exacto: «{0}».").format(doc.titulo),
					title=_("Confirmación requerida"),
				)
			frappe.throw(
				_("Para declarar el período escriba su nombre exacto: «{0}».").format(doc.titulo),
				title=_("Confirmación requerida"),
			)

	ahora = now_datetime()
	motivo_bitacora = motivo_limpio
	punto_guardado = "kf_periodo_transicion"
	archivos_creados: list[tuple[str | None, str | None]] = []
	frappe.db.savepoint(punto_guardado)
	try:
		archivos_por_crear: list[tuple[str, str, bytes]] = []
		if nuevo_estado == ESTADO_CERRADO:
			totales = _calcular_totales_periodo(doc.name)
			doc.update(totales)
			doc.congelado_en = ahora
			_activar_bloqueo_erpnext(doc)
			nombre_archivo, contenido_xlsx, filas_libro = generar_libro_compras(
				doc.company,
				doc.name,
				MODO_DEFINITIVO,
				permitir_vacio=True,
				congelado=True,
				incluir_conteo=True,
			)
			cantidad_totales = int(totales["cantidad_dte"])
			if filas_libro != cantidad_totales:
				frappe.throw(
					_(
						"El libro de compras generado ({0} filas) no coincide con los totales del período "
						"({1} DTE). No se puede cerrar."
					).format(filas_libro, cantidad_totales),
					title=_("No se puede cerrar el período"),
				)
			sha256 = hashlib.sha256(contenido_xlsx).hexdigest()
			doc.libro_compras_sha256 = sha256
			doc.libro_compras_congelado_en = ahora
			doc.libro_compras_filas = filas_libro

			nombre_contrib, xlsx_contrib, filas_contrib = generar_libro_ventas(
				doc.company,
				doc.name,
				MODO_DEFINITIVO,
				LIBRO_CONTRIBUYENTES,
				permitir_vacio=True,
				congelado=True,
			)
			doc.libro_ventas_contrib_sha256 = hashlib.sha256(xlsx_contrib).hexdigest()
			doc.libro_ventas_contrib_filas = filas_contrib

			nombre_cons, xlsx_cons, filas_cons = generar_libro_ventas(
				doc.company,
				doc.name,
				MODO_DEFINITIVO,
				LIBRO_CONSUMIDOR,
				permitir_vacio=True,
				congelado=True,
			)
			doc.libro_ventas_consumidor_sha256 = hashlib.sha256(xlsx_cons).hexdigest()
			doc.libro_ventas_consumidor_filas = filas_cons

			archivos_por_crear = [
				("libro_compras_archivo", nombre_archivo, contenido_xlsx),
				("libro_ventas_contrib_archivo", nombre_contrib, xlsx_contrib),
				("libro_ventas_consumidor_archivo", nombre_cons, xlsx_cons),
			]
		elif estado_anterior == ESTADO_CERRADO and nuevo_estado == ESTADO_EN_REVISION:
			_desactivar_bloqueo_erpnext(doc)
			partes_motivo = [motivo_limpio]
			if doc.libro_compras_archivo and doc.libro_compras_sha256:
				nombre_anterior = _nombre_archivo_congelado_anterior(doc.name, doc.libro_compras_archivo)
				partes_motivo.append(
					_("Libro congelado anterior: {0} (SHA-256 {1})").format(
						nombre_anterior,
						doc.libro_compras_sha256[:12],
					)
				)
			if doc.libro_ventas_contrib_archivo and doc.libro_ventas_contrib_sha256:
				nombre_contrib_ant = _nombre_archivo_congelado_anterior(
					doc.name, doc.libro_ventas_contrib_archivo
				)
				partes_motivo.append(
					_("Libro de ventas a contribuyentes anterior: {0} (SHA-256 {1})").format(
						nombre_contrib_ant,
						doc.libro_ventas_contrib_sha256[:12],
					)
				)
			if doc.libro_ventas_consumidor_archivo and doc.libro_ventas_consumidor_sha256:
				nombre_cons_ant = _nombre_archivo_congelado_anterior(
					doc.name, doc.libro_ventas_consumidor_archivo
				)
				partes_motivo.append(
					_("Libro de ventas a consumidor final anterior: {0} (SHA-256 {1})").format(
						nombre_cons_ant,
						doc.libro_ventas_consumidor_sha256[:12],
					)
				)
			motivo_bitacora = " · ".join(partes_motivo)
			doc.libro_compras_archivo = None
			doc.libro_compras_sha256 = None
			doc.libro_compras_congelado_en = None
			doc.libro_compras_filas = 0
			doc.libro_ventas_contrib_archivo = None
			doc.libro_ventas_contrib_sha256 = None
			doc.libro_ventas_contrib_filas = 0
			doc.libro_ventas_consumidor_archivo = None
			doc.libro_ventas_consumidor_sha256 = None
			doc.libro_ventas_consumidor_filas = 0

		doc.estado = nuevo_estado
		doc.append(
			"bitacora",
			{
				"fecha": ahora,
				"usuario": usuario,
				"estado_anterior": estado_anterior,
				"estado_nuevo": nuevo_estado,
				"motivo": motivo_bitacora,
			},
		)
		for campo_archivo, nombre_archivo, contenido_xlsx in archivos_por_crear:
			archivo = frappe.get_doc(
				{
					"doctype": "File",
					"file_name": nombre_archivo,
					"attached_to_doctype": DOCTYPE_PERIODO,
					"attached_to_name": doc.name,
					"attached_to_field": campo_archivo,
					"is_private": 1,
					"content": contenido_xlsx,
				}
			)
			archivo.flags.ignore_duplicate_entry_error = True
			archivo.insert(ignore_permissions=True)
			archivos_creados.append((archivo.get_full_path(), archivo.file_url))
			setattr(doc, campo_archivo, archivo.file_url)
		doc.flags.transicion_autorizada = True
		doc.save(ignore_permissions=True)
	except frappe.QueryDeadlockError:
		# Con innodb_snapshot_isolation = ON (error 1020) o interbloqueo (1213), el motor ya
		# revirtió toda la transacción (savepoint incluido); no se intenta rollback al savepoint.
		frappe.db.rollback()
		for ruta_creada, url_creada in archivos_creados:
			_eliminar_archivo_huerfano(ruta_creada, url_creada, doc.name)
		frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))
	except Exception:
		try:
			frappe.db.rollback(save_point=punto_guardado)
		except Exception:
			frappe.log_error(
				title=f"Error al revertir savepoint de período ({doc.name})"[:140],
				message=frappe.get_traceback(),
			)
		for ruta_creada, url_creada in archivos_creados:
			_eliminar_archivo_huerfano(ruta_creada, url_creada, doc.name)
		raise

	return {
		"name": doc.name,
		"company": doc.company,
		"estado_anterior": estado_anterior,
		"estado": doc.estado,
		"congelado_en": str(doc.congelado_en) if doc.congelado_en else None,
	}


# ---------------------------------------------------------------------------
# Checklist calculado (registro extensible por etapas futuras)
# ---------------------------------------------------------------------------


def _verificar_dte_compra_cargados(periodo: str) -> dict:
	cantidad = frappe.db.count(
		DOCTYPE_DTE_COMPRA,
		{"periodo": periodo, "estado": ["!=", ESTADO_DESCARTADO]},
	)
	return {
		"clave": "dte_compra_cargados",
		"etiqueta": "DTE de compra cargados",
		"valor": cantidad,
		"estado": "ok" if cantidad > 0 else "pendiente",
	}


def _verificar_dte_por_revisar(periodo: str) -> dict:
	cantidad = frappe.db.count(
		DOCTYPE_DTE_COMPRA,
		{"periodo": periodo, "estado": ["in", list(ESTADOS_POR_REVISAR)]},
	)
	return {
		"clave": "dte_por_revisar",
		"etiqueta": "DTE por revisar",
		"valor": cantidad,
		"estado": "bloquea" if cantidad > 0 else "ok",
	}


def _verificar_dte_aprobados_sin_contabilizar(periodo: str) -> dict:
	cantidad = frappe.db.count(
		DOCTYPE_DTE_COMPRA,
		{"periodo": periodo, "estado": ESTADO_APROBADO},
	)
	return {
		"clave": "dte_aprobados_sin_contabilizar",
		"etiqueta": "DTE aprobados sin contabilizar",
		"valor": cantidad,
		"estado": "bloquea" if cantidad > 0 else "ok",
	}


def _verificar_dte_con_advertencias(periodo: str) -> dict:
	cantidad = frappe.db.sql(
		f"SELECT COUNT(*) FROM `tab{DOCTYPE_DTE_COMPRA}` "
		"WHERE `periodo` = %(periodo)s AND `estado` != %(descartado)s AND IFNULL(`advertencias`, '') != ''",
		{"periodo": periodo, "descartado": ESTADO_DESCARTADO},
	)[0][0]
	return {
		"clave": "dte_con_advertencias",
		"etiqueta": "DTE con advertencias",
		"valor": int(cantidad),
		"estado": "aviso" if cantidad > 0 else "ok",
	}


def _verificar_dte_sin_clasificar(periodo: str) -> dict:
	cantidad = frappe.db.sql(
		f"SELECT COUNT(*) FROM `tab{DOCTYPE_DTE_COMPRA}` "
		"WHERE `periodo` = %(periodo)s AND `estado` != %(descartado)s "
		"AND IFNULL(`clasif_origen`, '') IN ('', %(sin_clasificar)s)",
		{
			"periodo": periodo,
			"descartado": ESTADO_DESCARTADO,
			"sin_clasificar": ORIGEN_SIN_CLASIFICAR,
		},
	)[0][0]
	return {
		"clave": "dte_sin_clasificar",
		"etiqueta": "DTE sin clasificar para los anexos",
		"valor": int(cantidad),
		"estado": "bloquea" if cantidad > 0 else "ok",
	}


def _verificar_dte_contabilizados_sin_factura_valida(periodo: str) -> dict:
	contabilizados = frappe.get_all(
		DOCTYPE_DTE_COMPRA,
		filters={"periodo": periodo, "estado": ESTADO_CONTABILIZADO},
		fields=["factura_compra"],
		limit_page_length=0,
	)
	cantidad = _contar_contabilizados_sin_factura_valida(contabilizados)
	return {
		"clave": "dte_contabilizados_sin_factura_valida",
		"etiqueta": "DTE contabilizados sin factura de compra validada",
		"valor": cantidad,
		"estado": "bloquea" if cantidad > 0 else "ok",
	}


def _verificar_dte_fuera_de_periodo(periodo: str) -> dict:
	cantidad = frappe.db.count(
		DOCTYPE_DTE_COMPRA,
		{"periodo": periodo, "fuera_de_periodo": 1, "estado": ["!=", ESTADO_DESCARTADO]},
	)
	return {
		"clave": "dte_fuera_de_periodo",
		"etiqueta": "DTE fuera de período",
		"valor": cantidad,
		"estado": "aviso" if cantidad > 0 else "ok",
	}


def _verificar_dte_descartados(periodo: str) -> dict:
	cantidad = frappe.db.count(
		DOCTYPE_DTE_COMPRA,
		{"periodo": periodo, "estado": ESTADO_DESCARTADO},
	)
	return {
		"clave": "dte_descartados",
		"etiqueta": "DTE descartados",
		"valor": cantidad,
		"estado": "ok",
	}


def _verificar_dte_venta_cargados(periodo: str) -> dict:
	cantidad = frappe.db.count(
		DOCTYPE_DTE_VENTA,
		{"periodo": periodo, "estado": ["!=", ESTADO_DESCARTADO]},
	)
	return {
		"clave": "dte_venta_cargados",
		"etiqueta": "DTE de venta cargados",
		"valor": cantidad,
		"estado": "ok",
	}


def _verificar_dte_venta_por_revisar(periodo: str) -> dict:
	cantidad = frappe.db.count(
		DOCTYPE_DTE_VENTA,
		{"periodo": periodo, "estado": ["in", list(ESTADOS_POR_REVISAR)]},
	)
	return {
		"clave": "dte_venta_por_revisar",
		"etiqueta": "DTE de venta por revisar",
		"valor": cantidad,
		"estado": "bloquea" if cantidad > 0 else "ok",
	}


def _verificar_dte_venta_aprobados_sin_contabilizar(periodo: str) -> dict:
	cantidad = frappe.db.count(
		DOCTYPE_DTE_VENTA,
		{"periodo": periodo, "estado": ESTADO_APROBADO},
	)
	return {
		"clave": "dte_venta_aprobados_sin_contabilizar",
		"etiqueta": "DTE de venta aprobados sin contabilizar",
		"valor": cantidad,
		"estado": "bloquea" if cantidad > 0 else "ok",
	}


def _verificar_dte_venta_contabilizados_sin_factura_valida(periodo: str) -> dict:
	contabilizados = frappe.get_all(
		DOCTYPE_DTE_VENTA,
		filters={"periodo": periodo, "estado": ESTADO_CONTABILIZADO},
		fields=["factura_venta"],
		limit_page_length=0,
	)
	cantidad = _contar_contabilizados_sin_factura_valida(
		contabilizados,
		campo="factura_venta",
		doctype_factura="Sales Invoice",
	)
	return {
		"clave": "dte_venta_contabilizados_sin_factura_valida",
		"etiqueta": "DTE de venta contabilizados sin factura de venta validada",
		"valor": cantidad,
		"estado": "bloquea" if cantidad > 0 else "ok",
	}


def _verificar_dte_venta_con_advertencias(periodo: str) -> dict:
	cantidad = frappe.db.sql(
		f"SELECT COUNT(*) FROM `tab{DOCTYPE_DTE_VENTA}` "
		"WHERE `periodo` = %(periodo)s AND `estado` != %(descartado)s AND IFNULL(`advertencias`, '') != ''",
		{"periodo": periodo, "descartado": ESTADO_DESCARTADO},
	)[0][0]
	return {
		"clave": "dte_venta_con_advertencias",
		"etiqueta": "DTE de venta con advertencias",
		"valor": int(cantidad),
		"estado": "aviso" if cantidad > 0 else "ok",
	}


def _verificar_dte_venta_fuera_de_periodo(periodo: str) -> dict:
	cantidad = frappe.db.count(
		DOCTYPE_DTE_VENTA,
		{"periodo": periodo, "fuera_de_periodo": 1, "estado": ["!=", ESTADO_DESCARTADO]},
	)
	return {
		"clave": "dte_venta_fuera_de_periodo",
		"etiqueta": "DTE de venta fuera de período",
		"valor": cantidad,
		"estado": "aviso" if cantidad > 0 else "ok",
	}


def _verificar_dte_venta_descartados(periodo: str) -> dict:
	cantidad = frappe.db.count(
		DOCTYPE_DTE_VENTA,
		{"periodo": periodo, "estado": ESTADO_DESCARTADO},
	)
	return {
		"clave": "dte_venta_descartados",
		"etiqueta": "DTE de venta descartados",
		"valor": cantidad,
		"estado": "ok",
	}


VERIFICADORES_CHECKLIST: list[Callable[[str], dict]] = [
	_verificar_dte_compra_cargados,
	_verificar_dte_por_revisar,
	_verificar_dte_aprobados_sin_contabilizar,
	_verificar_dte_con_advertencias,
	_verificar_dte_sin_clasificar,
	_verificar_dte_contabilizados_sin_factura_valida,
	_verificar_dte_fuera_de_periodo,
	_verificar_dte_descartados,
	_verificar_dte_venta_cargados,
	_verificar_dte_venta_por_revisar,
	_verificar_dte_venta_aprobados_sin_contabilizar,
	_verificar_dte_venta_contabilizados_sin_factura_valida,
	_verificar_dte_venta_con_advertencias,
	_verificar_dte_venta_fuera_de_periodo,
	_verificar_dte_venta_descartados,
]


def checklist_periodo(periodo: str) -> list[dict]:
	"""Calcula el checklist del período ejecutando todos los verificadores registrados."""
	doc = _cargar_periodo_autorizado(periodo)
	return [verificador(doc.name) for verificador in VERIFICADORES_CHECKLIST]
