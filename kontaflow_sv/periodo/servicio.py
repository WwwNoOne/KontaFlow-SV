"""Servicio de períodos contables: creación concurrente, transiciones, totales, ERPNext y checklist."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import frappe
from frappe import _
from frappe.utils import getdate, now_datetime, nowdate

from kontaflow_sv.anexos_f07.formato import CERO as CERO_F07
from kontaflow_sv.anexos_f07.formato import redondear_importe
from kontaflow_sv.anexos_f07.resumen import (
	ESTADO_ANEXO_CON_ERRORES,
	ESTADO_ANEXO_VALIDO,
	ORIGEN_REMANENTE_MANUAL,
	ORIGEN_REMANENTE_PERIODO_ANTERIOR,
	REGLA_F07_ACTUAL,
	obtener_periodo_anterior_cerrado,
	resolver_excedente_periodo,
	resolver_remanente_periodo,
	resumen_f07_periodo,
	serializar_resumen_f07,
)
from kontaflow_sv.anexos_f07.servicio import (
	ANEXOS_VALIDOS,
	evaluar_anexos_periodo,
	evaluar_un_anexo_periodo,
	generar_anexo_f07,
)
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
	ROLES_GESTION,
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
from kontaflow_sv.usuarios.espacio import verificar_empresa_trabajo

DOCTYPE_PERIODO = "KontaFlow Periodo"
DOCTYPE_DTE_COMPRA = "KontaFlow DTE Compra"
DOCTYPE_ACCOUNTING_PERIOD = "Accounting Period"
MAX_INTENTOS_ASIGNACION_PERIODO = 12
MAX_BYTES_ACUSE_PDF = 10 * 1024 * 1024
MAX_REMANENTE_ANTERIOR = Decimal("999999999999.99")
_CAMPOS_ANEXO_ARCHIVO: frozenset[str] = frozenset(f"anexo{n}_archivo" for n in ANEXOS_VALIDOS)
_CAMPOS_F07_RESUMEN: tuple[str, ...] = (
	"f07_debito_contribuyentes",
	"f07_debito_consumidor",
	"f07_debito_total",
	"f07_credito_fiscal",
	"f07_remanente_anterior",
	"f07_iva_mes",
	"f07_impuesto_determinado",
	"f07_remanente_siguiente",
	"f07_iva_retenido_a_favor",
	"f07_iva_percibido_a_favor",
	"f07_excedente_anterior",
	"f07_total_a_favor",
	"f07_iva_a_pagar",
	"f07_excedente_siguiente",
	"f07_iva_percibido_por_pagar",
	"f07_iva_retenido_por_pagar",
	"f07_total_a_pagar",
)


def mensaje_conflicto_concurrente() -> str:
	"""Devuelve el mensaje traducible para conflictos concurrentes entre período y DTE."""
	return _("Otro usuario modificó el período o sus DTE mientras se procesaba. Intente de nuevo.")


def _verificar_acceso_empresa(company: str) -> None:
	if not company or not isinstance(company, str):
		frappe.throw(_("Indique la empresa."), title=_("Empresa obligatoria"))
	if not _tiene_acceso(company):
		frappe.throw(_("No tiene acceso a la empresa indicada."), frappe.PermissionError)
	verificar_empresa_trabajo(company)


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


def _cargar_periodo_autorizado(
	periodo: str,
	*,
	for_update: bool = False,
	verificar_espacio: bool = True,
):
	if not periodo or not isinstance(periodo, str):
		frappe.throw(_("Indique el período contable."), title=_("Período obligatorio"))
	company = frappe.db.get_value(DOCTYPE_PERIODO, periodo, "company")
	if not company or not _tiene_acceso(company):
		frappe.throw(_("No tiene acceso al período indicado."), frappe.PermissionError)
	if verificar_espacio:
		verificar_empresa_trabajo(company)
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

	anexos_info = evaluar_anexos_periodo(doc)
	anexos_con_errores = [a["anexo"] for a in anexos_info if a["estado"] == ESTADO_ANEXO_CON_ERRORES]
	anexos_pendientes_descarga = [
		a["anexo"] for a in anexos_info if a["filas"] > 0 and a["estado"] == ESTADO_ANEXO_VALIDO
	]
	remanente_info = resolver_remanente_periodo(doc)
	excedente_info = resolver_excedente_periodo(doc)
	falta_acuse = not bool(doc.get("acuse_f07") and doc.get("acuse_f07_sha256"))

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
		anexos_con_errores=anexos_con_errores,
		falta_remanente=remanente_info["falta_indicar"],
		falta_excedente=excedente_info["falta_indicar"],
		anexos_pendientes_descarga=anexos_pendientes_descarga,
		falta_acuse=falta_acuse,
		remanente_indicado=remanente_info["remanente_manual_previo"],
		remanente_periodo_anterior_cerrado=remanente_info["remanente_periodo_anterior_cerrado"],
		excedente_indicado=excedente_info["excedente_manual_previo"],
		excedente_periodo_anterior_cerrado=excedente_info["excedente_periodo_anterior_cerrado"],
	)
	return {"bloqueos": bloqueos, "avisos": avisos, "resumen": resumen}


def verificar_periodo(periodo: str, nuevo_estado: str) -> dict:
	"""Verifica bloqueos, avisos y resumen del libro definitivo antes de declarar o cerrar el período."""
	doc = _cargar_periodo_autorizado(periodo)
	return _verificar_periodo_interno(doc, nuevo_estado, bloquear_dte=False)


def proteger_libro_congelado_al_eliminar(doc, method: str | None = None) -> None:
	"""Impide eliminar los libros, anexos congelados y acuse F-07 de un período cerrado (incluye Administrator)."""
	if doc.get("attached_to_doctype") != DOCTYPE_PERIODO:
		return
	campo = doc.get("attached_to_field") or ""
	if campo in _CAMPOS_ANEXO_ARCHIVO:
		frappe.throw(
			_("El anexo congelado de un período no se puede eliminar."),
			title=_("Eliminación no permitida"),
		)
	periodo_nombre = doc.get("attached_to_name")
	file_url = (doc.get("file_url") or "").strip()
	if periodo_nombre and file_url:
		datos_periodo = frappe.db.get_value(
			DOCTYPE_PERIODO,
			periodo_nombre,
			["estado", "acuse_f07"],
			as_dict=True,
		)
		if (
			datos_periodo
			and datos_periodo.get("estado") == ESTADO_CERRADO
			and (datos_periodo.get("acuse_f07") or "").strip() == file_url
		):
			frappe.throw(
				_("El acuse de presentación del F-07 de un período cerrado no se puede eliminar."),
				title=_("Eliminación no permitida"),
			)
	if es_nombre_libro_congelado(doc.get("file_name")):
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

			for num_anexo in ANEXOS_VALIDOS:
				nombre_anexo, contenido_csv, filas_anexo = generar_anexo_f07(
					doc.company,
					doc.name,
					num_anexo,
					"csv",
					congelado=True,
					incluir_conteo=True,
				)
				if filas_anexo > 0:
					setattr(doc, f"anexo{num_anexo}_sha256", hashlib.sha256(contenido_csv).hexdigest())
					setattr(doc, f"anexo{num_anexo}_filas", filas_anexo)
					archivos_por_crear.append((f"anexo{num_anexo}_archivo", nombre_anexo, contenido_csv))
				else:
					setattr(doc, f"anexo{num_anexo}_archivo", None)
					setattr(doc, f"anexo{num_anexo}_sha256", None)
					setattr(doc, f"anexo{num_anexo}_filas", 0)

			resumen_f07 = resumen_f07_periodo(doc.name, verificar_permisos=False)
			rem_ant = resumen_f07["remanente_anterior"]
			iva_mes = resumen_f07["iva_mes"]
			imp_det = resumen_f07["impuesto_determinado"]
			rem_sig = resumen_f07["remanente_siguiente"]
			exc_ant = resumen_f07["excedente_anterior"]
			tot_favor = resumen_f07["total_a_favor"]
			iva_a_pagar = resumen_f07["iva_a_pagar"]
			exc_sig = resumen_f07["excedente_siguiente"]
			tot_pagar = resumen_f07["total_a_pagar"]
			doc.f07_regla = REGLA_F07_ACTUAL
			doc.f07_debito_contribuyentes = resumen_f07["debito_contribuyentes"]
			doc.f07_debito_consumidor = resumen_f07["debito_consumidor"]
			doc.f07_debito_total = resumen_f07["debito_total"]
			doc.f07_credito_fiscal = resumen_f07["credito_fiscal"]
			doc.f07_remanente_anterior = rem_ant if rem_ant is not None else CERO_F07
			doc.f07_remanente_origen = resumen_f07.get("remanente_origen") or ""
			doc.f07_iva_mes = iva_mes if iva_mes is not None else CERO_F07
			doc.f07_impuesto_determinado = imp_det if imp_det is not None else CERO_F07
			doc.f07_remanente_siguiente = rem_sig if rem_sig is not None else CERO_F07
			doc.f07_iva_retenido_a_favor = resumen_f07["iva_retenido_a_favor"]
			doc.f07_iva_percibido_a_favor = resumen_f07["iva_percibido_a_favor"]
			doc.f07_excedente_anterior = exc_ant if exc_ant is not None else CERO_F07
			doc.f07_excedente_origen = resumen_f07.get("excedente_origen") or ""
			doc.f07_total_a_favor = tot_favor if tot_favor is not None else CERO_F07
			doc.f07_iva_a_pagar = iva_a_pagar if iva_a_pagar is not None else CERO_F07
			doc.f07_excedente_siguiente = exc_sig if exc_sig is not None else CERO_F07
			doc.f07_iva_percibido_por_pagar = resumen_f07["iva_percibido_por_pagar"]
			doc.f07_iva_retenido_por_pagar = resumen_f07["iva_retenido_por_pagar"]
			doc.f07_total_a_pagar = tot_pagar if tot_pagar is not None else CERO_F07
			if (
				resumen_f07.get("remanente_origen") == ORIGEN_REMANENTE_PERIODO_ANTERIOR
				and not doc.remanente_anterior_origen
			):
				doc.remanente_anterior = rem_ant if rem_ant is not None else CERO_F07
				doc.remanente_anterior_origen = ORIGEN_REMANENTE_PERIODO_ANTERIOR
			if (
				resumen_f07.get("excedente_origen") == ORIGEN_REMANENTE_PERIODO_ANTERIOR
				and not doc.excedente_anterior_origen
			):
				doc.excedente_anterior = exc_ant if exc_ant is not None else CERO_F07
				doc.excedente_anterior_origen = ORIGEN_REMANENTE_PERIODO_ANTERIOR
		elif estado_anterior in (ESTADO_CERRADO, ESTADO_DECLARADO) and nuevo_estado == ESTADO_EN_REVISION:
			partes_motivo = [motivo_limpio]
			if estado_anterior == ESTADO_CERRADO:
				_desactivar_bloqueo_erpnext(doc)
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

			for num_anexo in ANEXOS_VALIDOS:
				url_anexo = doc.get(f"anexo{num_anexo}_archivo")
				sha_anexo = doc.get(f"anexo{num_anexo}_sha256")
				if url_anexo and sha_anexo:
					nombre_anexo_ant = _nombre_archivo_congelado_anterior(doc.name, url_anexo)
					partes_motivo.append(
						_("Anexo {0} anterior: {1} (SHA-256 {2})").format(
							num_anexo,
							nombre_anexo_ant,
							sha_anexo[:12],
						)
					)
				setattr(doc, f"anexo{num_anexo}_archivo", None)
				setattr(doc, f"anexo{num_anexo}_sha256", None)
				setattr(doc, f"anexo{num_anexo}_filas", 0)

			for campo_f07 in _CAMPOS_F07_RESUMEN:
				setattr(doc, campo_f07, CERO_F07)
			doc.f07_regla = 0
			doc.f07_remanente_origen = ""
			doc.f07_excedente_origen = ""

			if doc.acuse_f07 and doc.acuse_f07_sha256:
				nombre_acuse_ant = _nombre_archivo_congelado_anterior(doc.name, doc.acuse_f07)
				partes_motivo.append(
					_("Acuse del F-07 anterior: {0} (SHA-256 {1})").format(
						nombre_acuse_ant,
						doc.acuse_f07_sha256[:12],
					)
				)
			doc.acuse_f07 = None
			doc.acuse_f07_sha256 = None
			doc.acuse_f07_subido_por = None
			doc.acuse_f07_subido_en = None
			if doc.remanente_anterior_origen == ORIGEN_REMANENTE_PERIODO_ANTERIOR:
				doc.remanente_anterior = CERO_F07
				doc.remanente_anterior_origen = ""
			if doc.excedente_anterior_origen == ORIGEN_REMANENTE_PERIODO_ANTERIOR:
				doc.excedente_anterior = CERO_F07
				doc.excedente_anterior_origen = ""
			motivo_bitacora = " · ".join(partes_motivo)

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
# Sala de impuestos del período: remanente, acuse y estado consolidado (§9.2-§9.4)
# ---------------------------------------------------------------------------


def _exigir_rol_gestion(mensaje_permiso: str) -> str:
	usuario = frappe.session.user
	if usuario == "Administrator":
		return usuario
	if not (ROLES_GESTION & set(frappe.get_roles(usuario))):
		frappe.throw(mensaje_permiso, frappe.PermissionError)
	return usuario


def _parsear_monto_saldo(
	monto: str | float | int | Decimal,
	*,
	es_excedente: bool = False,
) -> Decimal:
	if monto is None or isinstance(monto, bool):
		if es_excedente:
			frappe.throw(_("Indique un monto numérico válido para el excedente."), title=_("Monto inválido"))
		frappe.throw(_("Indique un monto numérico válido para el remanente."), title=_("Monto inválido"))
	try:
		valor = Decimal(str(monto).strip())
	except InvalidOperation, ValueError:
		if es_excedente:
			frappe.throw(_("Indique un monto numérico válido para el excedente."), title=_("Monto inválido"))
		frappe.throw(_("Indique un monto numérico válido para el remanente."), title=_("Monto inválido"))
	if not valor.is_finite():
		if es_excedente:
			frappe.throw(_("Indique un monto numérico válido para el excedente."), title=_("Monto inválido"))
		frappe.throw(_("Indique un monto numérico válido para el remanente."), title=_("Monto inválido"))
	if valor < CERO_F07:
		if es_excedente:
			frappe.throw(_("El excedente del mes anterior no puede ser negativo."), title=_("Monto inválido"))
		frappe.throw(_("El remanente del mes anterior no puede ser negativo."), title=_("Monto inválido"))
	if valor > MAX_REMANENTE_ANTERIOR:
		if es_excedente:
			frappe.throw(
				_("El excedente del mes anterior excede el monto máximo permitido."),
				title=_("Monto inválido"),
			)
		frappe.throw(
			_("El remanente del mes anterior excede el monto máximo permitido."),
			title=_("Monto inválido"),
		)
	redondeado = redondear_importe(valor)
	if valor != redondeado:
		if es_excedente:
			frappe.throw(
				_("El excedente del mes anterior debe tener como máximo dos decimales."),
				title=_("Monto inválido"),
			)
		frappe.throw(
			_("El remanente del mes anterior debe tener como máximo dos decimales."),
			title=_("Monto inválido"),
		)
	return redondeado


def _parsear_monto_remanente(monto: str | float | int | Decimal) -> Decimal:
	return _parsear_monto_saldo(monto, es_excedente=False)


def _valor_saldo_proporcionado(valor: str | float | int | Decimal | None) -> bool:
	if valor is None:
		return False
	if isinstance(valor, str) and not valor.strip():
		return False
	return True


def indicar_remanente_anterior(
	periodo: str,
	monto: str | float | int | Decimal | None = None,
	nota: str = "",
	excedente: str | float | int | Decimal | None = None,
) -> dict:
	"""Indica manualmente el remanente de crédito fiscal y/o el excedente del mes anterior."""
	doc = _cargar_periodo_autorizado(periodo, for_update=True)
	usuario = _exigir_rol_gestion(
		_("Su rol no tiene permiso para indicar el remanente o el excedente del período.")
	)

	if doc.estado not in ESTADOS_ADMITEN_DTE:
		frappe.throw(
			_(
				"Solo puede indicar el remanente o el excedente cuando el período está "
				"«Abierto» o «En revisión»."
			),
			title=_("Estado no permitido"),
		)

	hay_remanente = _valor_saldo_proporcionado(monto)
	hay_excedente = _valor_saldo_proporcionado(excedente)
	if not hay_remanente and not hay_excedente:
		frappe.throw(
			_("Indique al menos el remanente o el excedente del mes anterior."),
			title=_("Monto inválido"),
		)

	anterior_cerrado = obtener_periodo_anterior_cerrado(doc.company, int(doc.anio), int(doc.mes))
	if hay_remanente and anterior_cerrado is not None:
		frappe.throw(
			_("El remanente se toma del período anterior cerrado ({0}); no se indica a mano.").format(
				anterior_cerrado["titulo"]
			),
			title=_("Remanente del período anterior"),
		)
	if hay_excedente and anterior_cerrado is not None:
		if int(anterior_cerrado.get("f07_regla") or 0) >= REGLA_F07_ACTUAL:
			frappe.throw(
				_("El excedente se toma del período anterior cerrado ({0}); no se indica a mano.").format(
					anterior_cerrado["titulo"]
				),
				title=_("Excedente del período anterior"),
			)

	monto_final = _parsear_monto_saldo(monto, es_excedente=False) if hay_remanente else None
	excedente_final = _parsear_monto_saldo(excedente, es_excedente=True) if hay_excedente else None
	nota_limpia = nota.strip() if isinstance(nota, str) else ""
	ahora = now_datetime()

	if monto_final is not None:
		doc.remanente_anterior = monto_final
		doc.remanente_anterior_origen = ORIGEN_REMANENTE_MANUAL
		doc.remanente_anterior_nota = nota_limpia
	if excedente_final is not None:
		doc.excedente_anterior = excedente_final
		doc.excedente_anterior_origen = ORIGEN_REMANENTE_MANUAL
		doc.excedente_anterior_nota = nota_limpia

	def _monto_decimal(valor) -> Decimal:
		if valor is None or valor == "":
			return CERO_F07
		return redondear_importe(Decimal(str(valor)))

	if monto_final is not None:
		parte_remanente = f"Remanente del mes anterior indicado: {monto_final:.2f}"
	elif anterior_cerrado is not None:
		rem_cerrado = _monto_decimal(anterior_cerrado.get("f07_remanente_siguiente"))
		parte_remanente = (
			f"Remanente del período anterior cerrado ({anterior_cerrado['titulo']}): {rem_cerrado:.2f}"
		)
	elif doc.remanente_anterior_origen == ORIGEN_REMANENTE_MANUAL:
		rem_vigente = _monto_decimal(doc.remanente_anterior)
		parte_remanente = f"Remanente del mes anterior: {rem_vigente:.2f} (sin cambio)"
	else:
		parte_remanente = "Remanente del mes anterior: sin indicar"

	if excedente_final is not None:
		parte_excedente = f"excedente del mes anterior indicado: {excedente_final:.2f}"
	elif anterior_cerrado is not None and int(anterior_cerrado.get("f07_regla") or 0) >= REGLA_F07_ACTUAL:
		exc_cerrado = _monto_decimal(anterior_cerrado.get("f07_excedente_siguiente"))
		parte_excedente = (
			f"excedente del período anterior cerrado ({anterior_cerrado['titulo']}): {exc_cerrado:.2f}"
		)
	elif doc.excedente_anterior_origen == ORIGEN_REMANENTE_MANUAL:
		exc_vigente = _monto_decimal(doc.excedente_anterior)
		parte_excedente = f"excedente del mes anterior: {exc_vigente:.2f} (sin cambio)"
	else:
		parte_excedente = "excedente del mes anterior: sin indicar"

	prefijo = f"{parte_remanente}; {parte_excedente}."
	motivo_bitacora = f"{prefijo} {nota_limpia}" if nota_limpia else prefijo

	doc.append(
		"bitacora",
		{
			"fecha": ahora,
			"usuario": usuario,
			"estado_anterior": doc.estado,
			"estado_nuevo": doc.estado,
			"motivo": motivo_bitacora,
		},
	)
	doc.flags.transicion_autorizada = True
	doc.save(ignore_permissions=True)

	rem_actual = (
		f"{_monto_decimal(doc.remanente_anterior):.2f}"
		if doc.remanente_anterior_origen == ORIGEN_REMANENTE_MANUAL
		else None
	)
	exc_actual = (
		f"{_monto_decimal(doc.excedente_anterior):.2f}"
		if doc.excedente_anterior_origen == ORIGEN_REMANENTE_MANUAL
		else None
	)
	return {
		"periodo": doc.name,
		"remanente_anterior": rem_actual,
		"origen": doc.remanente_anterior_origen or "",
		"nota": doc.remanente_anterior_nota or "",
		"excedente_anterior": exc_actual,
		"excedente_origen": doc.excedente_anterior_origen or "",
		"excedente_nota": doc.excedente_anterior_nota or "",
	}


def registrar_acuse_f07(periodo: str, file_url: str) -> dict:
	"""Valida y registra el PDF del acuse de presentación del F-07 para un período en «Declarado»."""
	doc = _cargar_periodo_autorizado(periodo, for_update=True)
	usuario = _exigir_rol_gestion(_("Su rol no tiene permiso para registrar el acuse del F-07."))

	if doc.estado != ESTADO_DECLARADO:
		frappe.throw(
			_("Suba el acuse cuando el período esté declarado."),
			title=_("Estado no permitido"),
		)

	url_limpia = file_url.strip() if isinstance(file_url, str) else ""
	if not url_limpia:
		frappe.throw(_("Indique el archivo del acuse."), title=_("Archivo obligatorio"))

	archivo_nombre = frappe.db.get_value(
		"File",
		{
			"file_url": url_limpia,
			"attached_to_doctype": DOCTYPE_PERIODO,
			"attached_to_name": doc.name,
			"is_private": 1,
		},
		"name",
	)
	if not archivo_nombre:
		frappe.throw(
			_("El archivo del acuse debe existir, ser privado y estar adjunto a este período."),
			title=_("Archivo inválido"),
		)

	archivo_doc = frappe.get_doc("File", archivo_nombre)
	nombre_archivo = (archivo_doc.file_name or Path(url_limpia).name or "").strip()
	if not nombre_archivo.lower().endswith(".pdf"):
		frappe.throw(
			_("El acuse debe ser un archivo PDF de hasta 10 MB."),
			title=_("Archivo inválido"),
		)

	tamano_registrado = int(archivo_doc.file_size or 0)
	if tamano_registrado > MAX_BYTES_ACUSE_PDF:
		frappe.throw(
			_("El acuse debe ser un archivo PDF de hasta 10 MB."),
			title=_("Archivo inválido"),
		)

	try:
		contenido = archivo_doc.get_content(encodings=())
	except Exception:
		frappe.throw(
			_("No se pudo leer el archivo del acuse."),
			title=_("Archivo inválido"),
		)

	if not isinstance(contenido, (bytes, bytearray)):
		frappe.throw(
			_("No se pudo leer el archivo del acuse."),
			title=_("Archivo inválido"),
		)
	contenido_bytes = bytes(contenido)

	if len(contenido_bytes) > MAX_BYTES_ACUSE_PDF or not contenido_bytes.startswith(b"%PDF"):
		frappe.throw(
			_("El acuse debe ser un archivo PDF de hasta 10 MB."),
			title=_("Archivo inválido"),
		)

	sha256 = hashlib.sha256(contenido_bytes).hexdigest()
	ahora = now_datetime()
	partes_motivo = [f"Acuse del F-07 registrado: {nombre_archivo} (SHA-256 {sha256[:12]})"]
	if doc.acuse_f07 and doc.acuse_f07_sha256:
		nombre_anterior = _nombre_archivo_congelado_anterior(doc.name, doc.acuse_f07)
		partes_motivo.append(
			f"Acuse del F-07 anterior: {nombre_anterior} (SHA-256 {doc.acuse_f07_sha256[:12]})"
		)

	doc.acuse_f07 = archivo_doc.file_url
	doc.acuse_f07_sha256 = sha256
	doc.acuse_f07_subido_por = usuario
	doc.acuse_f07_subido_en = ahora
	doc.append(
		"bitacora",
		{
			"fecha": ahora,
			"usuario": usuario,
			"estado_anterior": doc.estado,
			"estado_nuevo": doc.estado,
			"motivo": " · ".join(partes_motivo),
		},
	)
	doc.flags.transicion_autorizada = True
	doc.save(ignore_permissions=True)

	return {
		"periodo": doc.name,
		"acuse_f07": doc.acuse_f07,
		"nombre_archivo": nombre_archivo,
		"sha256": sha256,
		"subido_por": usuario,
		"subido_en": str(ahora),
	}


def estado_impuestos_periodo(periodo: str, *, verificar_espacio: bool = True) -> dict:
	"""Devuelve el estado consolidado de la sala de impuestos (F-07) del período."""
	doc = _cargar_periodo_autorizado(periodo, verificar_espacio=verificar_espacio)
	resumen = resumen_f07_periodo(doc.name, verificar_permisos=False)
	remanente_info = resolver_remanente_periodo(doc)
	excedente_info = resolver_excedente_periodo(doc)
	anexos = evaluar_anexos_periodo(doc)

	nombre_acuse = ""
	if doc.acuse_f07:
		nombre_acuse = _nombre_archivo_congelado_anterior(doc.name, doc.acuse_f07)

	return {
		"periodo": doc.name,
		"company": doc.company,
		"titulo": doc.titulo,
		"anio": int(doc.anio),
		"mes": int(doc.mes),
		"estado": doc.estado,
		"resumen": serializar_resumen_f07(resumen),
		"remanente": {
			"monto": f"{remanente_info['monto']:.2f}" if remanente_info["monto"] is not None else None,
			"origen": remanente_info["origen"],
			"nota": remanente_info["nota"],
			"falta_indicar": remanente_info["falta_indicar"],
			"periodo_anterior": remanente_info["periodo_anterior"],
			"puede_indicar_manual": (
				doc.estado in ESTADOS_ADMITEN_DTE and remanente_info["periodo_anterior"] is None
			),
		},
		"excedente": {
			"monto": f"{excedente_info['monto']:.2f}" if excedente_info["monto"] is not None else None,
			"origen": excedente_info["origen"],
			"nota": excedente_info["nota"],
			"falta_indicar": excedente_info["falta_indicar"],
			"periodo_anterior": excedente_info["periodo_anterior"],
			"puede_indicar_manual": (
				doc.estado in ESTADOS_ADMITEN_DTE and excedente_info["periodo_anterior"] is None
			),
		},
		"anexos": anexos,
		"acuse": {
			"archivo": doc.acuse_f07 or "",
			"nombre_archivo": nombre_acuse,
			"sha256": doc.acuse_f07_sha256 or "",
			"subido_por": doc.acuse_f07_subido_por or "",
			"subido_en": str(doc.acuse_f07_subido_en) if doc.acuse_f07_subido_en else None,
			"cargado": bool(doc.acuse_f07 and doc.acuse_f07_sha256),
		},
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


def _verificar_anexo_checklist(periodo: str, numero: str, etiqueta: str) -> dict:
	doc = frappe.get_doc(DOCTYPE_PERIODO, periodo)
	anexo_info = evaluar_un_anexo_periodo(doc, numero)
	estado_calc = anexo_info["estado"]
	if estado_calc == ESTADO_ANEXO_CON_ERRORES:
		estado_item = "bloquea"
	elif estado_calc == ESTADO_ANEXO_VALIDO:
		estado_item = "aviso"
	else:
		estado_item = "ok"
	return {
		"clave": f"anexo_f07_{numero}",
		"etiqueta": etiqueta,
		"valor": estado_calc,
		"estado": estado_item,
	}


def _verificar_anexo_1(periodo: str) -> dict:
	return _verificar_anexo_checklist(periodo, "1", "Anexo 1 del F-07 (ventas a contribuyentes)")


def _verificar_anexo_2(periodo: str) -> dict:
	return _verificar_anexo_checklist(periodo, "2", "Anexo 2 del F-07 (ventas a consumidor final)")


def _verificar_anexo_3(periodo: str) -> dict:
	return _verificar_anexo_checklist(periodo, "3", "Anexo 3 del F-07 (compras)")


def _verificar_anexo_5(periodo: str) -> dict:
	return _verificar_anexo_checklist(periodo, "5", "Anexo 5 del F-07 (sujetos excluidos)")


def _verificar_acuse_f07(periodo: str) -> dict:
	datos = (
		frappe.db.get_value(
			DOCTYPE_PERIODO,
			periodo,
			["estado", "acuse_f07", "acuse_f07_sha256"],
			as_dict=True,
		)
		or {}
	)
	cargado = bool(datos.get("acuse_f07") and datos.get("acuse_f07_sha256"))
	if cargado:
		estado_item = "ok"
	elif datos.get("estado") == ESTADO_DECLARADO:
		estado_item = "bloquea"
	else:
		estado_item = "pendiente"
	return {
		"clave": "acuse_f07",
		"etiqueta": "Acuse de presentación del F-07",
		"valor": "Cargado" if cargado else "Pendiente",
		"estado": estado_item,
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
	_verificar_anexo_1,
	_verificar_anexo_2,
	_verificar_anexo_3,
	_verificar_anexo_5,
	_verificar_acuse_f07,
]


def checklist_periodo(periodo: str) -> list[dict]:
	"""Calcula el checklist del período ejecutando todos los verificadores registrados."""
	doc = _cargar_periodo_autorizado(periodo)
	return [verificador(doc.name) for verificador in VERIFICADORES_CHECKLIST]
