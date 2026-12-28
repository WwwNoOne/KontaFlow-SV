"""Ingesta manual de un DTE de venta (01 v2, 03 v3/v4, 05 v4, 06 v4 o 11 v3) como ``KontaFlow DTE Venta``."""

from __future__ import annotations

import frappe
from frappe import _

from kontaflow_sv.bandeja.reglas import ESTADO_RECIBIDO
from kontaflow_sv.ingesta.dte_compra import DTEInvalido, digitos, hash_contenido
from kontaflow_sv.ingesta.dte_venta import DOCTYPE_DTE_VENTA, parsear_dte_venta
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.usuarios.espacio import verificar_empresa_trabajo

DOCTYPE = DOCTYPE_DTE_VENTA

_CONDICION_OPERACION_ETIQUETAS = {
	1: "1 - Contado",
	2: "2 - Crédito",
	3: "3 - Otro",
}


def ingestar_dte_venta(company: str, crudo) -> dict:
	"""Registra un DTE de venta y devuelve ``{"resultado", "name", "codigo_generacion"}``.

	``resultado`` es ``"creado"`` o ``"existente"``. Reintentar con el mismo contenido devuelve el
	registro existente sin tocarlo. El mismo ``codigoGeneracion`` con contenido distinto se rechaza.
	No crea facturas, partidas ni movimientos de inventario.
	"""
	if not company or not isinstance(company, str):
		frappe.throw(_("Indique la empresa."), title=_("DTE inválido"))
	if not _tiene_acceso(company):
		frappe.throw(_("No tiene acceso a la empresa indicada."), frappe.PermissionError)
	verificar_empresa_trabajo(company, pantalla=True)
	frappe.has_permission(DOCTYPE, "create", throw=True)

	try:
		datos = parsear_dte_venta(crudo)
		nit_empresa = digitos(frappe.get_cached_value("Company", company, "tax_id"))
		if not nit_empresa:
			raise DTEInvalido("La empresa no tiene NIT configurado (campo Tax ID)")
		if datos["emisor"]["nit"] != nit_empresa:
			receptor = datos.get("receptor") or {}
			nit_receptor = digitos(receptor.get("nit") or receptor.get("num_documento"))
			if nit_receptor == nit_empresa:
				raise DTEInvalido(
					"Este DTE fue recibido por la empresa (es una compra). Súbalo en «Subir DTE de compra»."
				)
			raise DTEInvalido("El emisor del DTE no corresponde a la empresa seleccionada.")
	except DTEInvalido as e:
		frappe.throw(str(e), title=_("DTE inválido"))

	ident = datos["identificacion"]
	texto = crudo.decode("utf-8") if isinstance(crudo, (bytes, bytearray)) else crudo
	huella = hash_contenido(texto)
	abreviatura = frappe.get_cached_value("Company", company, "abbr")
	nombre = f"{abreviatura}-{ident['codigo_generacion']}"

	existente = _existente(nombre, huella, version=ident["version"])
	if existente:
		return existente

	# Se asigna y bloquea el período antes de cualquier escritura en la transacción.
	from kontaflow_sv.clientes.servicio import resolver_o_crear_cliente_desde_dte
	from kontaflow_sv.periodo.servicio import asignar_periodo_para_dte

	periodo_nombre, fuera_de_periodo = asignar_periodo_para_dte(company, ident["fecha_emision"])
	cliente_nombre, advertencias_cliente = resolver_o_crear_cliente_desde_dte(datos, texto)
	advertencias = [*datos["advertencias"], *advertencias_cliente]

	receptor = datos.get("receptor") or {}
	resumen = dict(datos["resumen"])
	condicion = resumen.pop("condicion_operacion", None)

	doc = frappe.new_doc(DOCTYPE)
	doc.update(
		{
			"company": company,
			"estado": ESTADO_RECIBIDO,
			"periodo": periodo_nombre,
			"fuera_de_periodo": 1 if fuera_de_periodo else 0,
			"cliente": cliente_nombre,
			"condicion_operacion": _CONDICION_OPERACION_ETIQUETAS.get(condicion) or "",
			**{k: v for k, v in ident.items()},
			"emisor_nit": datos["emisor"]["nit"],
			"emisor_nrc": datos["emisor"]["nrc"],
			"emisor_nombre": datos["emisor"]["nombre"],
			"receptor_tipo_documento": receptor.get("tipo_documento"),
			"receptor_documento": receptor.get("num_documento"),
			"receptor_nrc": receptor.get("nrc"),
			"receptor_nombre": receptor.get("nombre"),
			"receptor_cod_pais": receptor.get("cod_pais"),
			"receptor_nombre_pais": receptor.get("nombre_pais"),
			**resumen,
			"advertencias": "\n".join(advertencias) or None,
			"dte_sha256": huella,
			"dte_original": texto,
		}
	)
	for item in datos["items"]:
		doc.append("items", item)
	for relacionado in datos.get("documentos_relacionados", []):
		doc.append("documentos_relacionados", relacionado)
	for tributo in datos["tributos"]:
		doc.append("tributos", tributo)
	doc.flags.ingesta_validada = True

	try:
		doc.insert()
	except frappe.DuplicateEntryError, frappe.QueryDeadlockError:
		existente = _existente(nombre, huella, version=ident["version"]) or _existente(
			nombre, huella, conexion_propia=True, version=ident["version"]
		)
		if existente:
			return existente
		raise
	return {"resultado": "creado", "name": doc.name, "codigo_generacion": ident["codigo_generacion"]}


def _leer_registro(nombre: str, conexion_propia: bool):
	campos = ["name", "codigo_generacion", "dte_sha256", "version"]
	if not conexion_propia:
		return frappe.db.get_value(DOCTYPE, nombre, campos, as_dict=True)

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
		return db.get_value(DOCTYPE, nombre, campos, as_dict=True)
	finally:
		db.close()


def _existente(
	nombre: str, huella: str, conexion_propia: bool = False, version: int | None = None
) -> dict | None:
	registro = _leer_registro(nombre, conexion_propia)
	if not registro:
		return None
	if registro.dte_sha256 != huella:
		if version is not None and registro.version and registro.version != version:
			mensaje = _(
				"Ya existe un DTE con ese código de generación en la versión {0}, y el recibido es de la "
				"versión {1}. Un mismo documento no puede tener dos versiones; no se sobrescribe el "
				"documento recibido."
			).format(registro.version, version)
		else:
			mensaje = _(
				"Ya existe un DTE con ese código de generación y un contenido distinto. "
				"No se sobrescribe el documento recibido."
			)
		frappe.throw(mensaje, frappe.DuplicateEntryError, title=_("DTE en conflicto"))
	return {"resultado": "existente", "name": registro.name, "codigo_generacion": registro.codigo_generacion}
