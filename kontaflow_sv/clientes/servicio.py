"""Servicio de clientes desde DTE de venta (KF-13.1a)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import frappe
from frappe import _

from kontaflow_sv.clientes.reglas import (
	CAMPOS_CLIENTE,
	DOCTYPE_CLIENTE,
	NOMBRE_CONSUMIDOR_FINAL,
	advertencias_diferencias_cliente,
	clave_emparejamiento_cliente,
	extraer_datos_adicionales_receptor,
	resolver_documento_normalizado_cliente,
)
from kontaflow_sv.ingesta.dte_venta import TIPO_FEX
from kontaflow_sv.periodo.servicio import mensaje_conflicto_concurrente
from kontaflow_sv.proveedores.reglas import (
	nombre_proveedor_disponible,
	resolver_catalogos_proveedor,
	tipo_documento_desde_dte,
)
from kontaflow_sv.proveedores.servicio import (
	_buscar_catalogo,
	_normalizar_nrc_para_crear,
)


def instalar_campos_cliente() -> None:
	"""Crea o actualiza el campo ``kf_documento_normalizado`` en ``Customer`` de forma idempotente."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(CAMPOS_CLIENTE, update=True)


def validar_cliente_doc(doc: Any, method: str | None = None) -> None:
	"""Hook ``validate`` de ``Customer``: rellena ``kf_documento_normalizado`` y rechaza duplicados."""
	doc_actual = doc.get("kf_documento_normalizado")
	if isinstance(doc_actual, str) and not doc_actual.strip():
		doc.kf_documento_normalizado = None
		doc_actual = None

	def _buscar_otro_cliente(doc_norm: str) -> str | None:
		filtros: dict[str, Any] = {"kf_documento_normalizado": doc_norm}
		if doc.name and not doc.is_new():
			filtros["name"] = ["!=", doc.name]
		return frappe.db.get_value(DOCTYPE_CLIENTE, filtros, "name")

	doc_norm, error_doc = resolver_documento_normalizado_cliente(
		doc_actual,
		doc.get("tax_id"),
		_buscar_otro_cliente,
	)
	if error_doc:
		frappe.throw(error_doc, exc=frappe.ValidationError)
	if doc_norm != doc_actual:
		doc.kf_documento_normalizado = doc_norm


def _es_hoja(doctype: str, nombre: str | None) -> bool:
	return bool(nombre and frappe.db.exists(doctype, {"name": nombre, "is_group": 0}))


def _resolver_customer_group(customer_type: str = "Individual") -> str:
	grupo = frappe.db.get_single_value("Selling Settings", "customer_group")
	if _es_hoja("Customer Group", grupo):
		return grupo
	preferido = "Commercial" if customer_type == "Company" else "Individual"
	if _es_hoja("Customer Group", preferido):
		return preferido
	hoja = frappe.db.get_value("Customer Group", {"is_group": 0}, "name", order_by="name asc")
	if hoja:
		return hoja
	frappe.throw(
		_(
			"No hay ningún grupo de clientes disponible. Cree uno en Grupos de clientes y vuelva a intentarlo."
		),
		exc=frappe.ValidationError,
	)


def _resolver_territory(tipo_dte: str | None = None) -> str | None:
	territorio = frappe.db.get_single_value("Selling Settings", "territory")
	if _es_hoja("Territory", territorio):
		return territorio
	preferido = "Rest Of The World" if tipo_dte == TIPO_FEX else "El Salvador"
	if _es_hoja("Territory", preferido):
		return preferido
	hoja = frappe.db.get_value("Territory", {"is_group": 0}, "name", order_by="name asc")
	if hoja:
		return hoja
	if frappe.db.exists("Territory", "All Territories"):
		return "All Territories"
	return frappe.db.get_value("Territory", {}, "name")


def _existe_nombre_customer(candidato: str) -> bool:
	return bool(
		frappe.db.exists(DOCTYPE_CLIENTE, candidato)
		or frappe.db.exists(DOCTYPE_CLIENTE, {"customer_name": candidato})
	)


def resolver_o_crear_cliente_desde_dte(
	datos: Mapping[str, Any],
	dte_original: str,
) -> tuple[str | None, list[str]]:
	"""Resuelve o crea el ``Customer`` correspondiente al DTE de venta durante la ingesta.

	Debe ejecutarse después de asignar y bloquear el período y antes de insertar el DTE.
	"""
	tipo_dte = datos["identificacion"]["tipo_dte"]
	receptor = datos.get("receptor")
	clave, es_consumidor_final = clave_emparejamiento_cliente(tipo_dte, receptor)
	if not clave:
		return None, [_("No se pudo enlazar el cliente porque su documento no es válido.")]

	existente = frappe.db.get_value(
		DOCTYPE_CLIENTE,
		{"kf_documento_normalizado": clave},
		["name", "customer_name", "kf_nrc", "kf_documento_normalizado"],
		as_dict=True,
	)
	if existente:
		if es_consumidor_final:
			return existente.name, []
		datos_rec = receptor if isinstance(receptor, Mapping) else {}
		advertencias = advertencias_diferencias_cliente(
			existente,
			datos_rec.get("nombre"),
			datos_rec.get("nrc"),
			documento_normalizado=clave,
		)
		return existente.name, advertencias

	if es_consumidor_final:
		nombre_final = nombre_proveedor_disponible(
			NOMBRE_CONSUMIDOR_FINAL,
			clave,
			_existe_nombre_customer,
		)
		doc = frappe.new_doc(DOCTYPE_CLIENTE)
		doc.update(
			{
				"customer_name": nombre_final,
				"customer_type": "Individual",
				"customer_group": _resolver_customer_group("Individual"),
				"territory": _resolver_territory(tipo_dte),
				"kf_documento_normalizado": clave,
			}
		)
	else:
		datos_rec = receptor if isinstance(receptor, Mapping) else {}
		nrc_dte = datos_rec.get("nrc")
		nombre_dte = datos_rec.get("nombre")
		adicionales = extraer_datos_adicionales_receptor(dte_original)
		tipo_doc = (
			None if tipo_dte == TIPO_FEX else tipo_documento_desde_dte(datos_rec.get("tipo_documento"), clave)
		)
		catalogos = resolver_catalogos_proveedor(adicionales, tipo_doc, _buscar_catalogo)
		nombre_final = nombre_proveedor_disponible(
			nombre_dte or clave,
			clave,
			_existe_nombre_customer,
		)
		customer_type = "Company" if nrc_dte else "Individual"
		tax_id = datos_rec.get("num_documento") if tipo_dte == TIPO_FEX else clave
		doc = frappe.new_doc(DOCTYPE_CLIENTE)
		doc.update(
			{
				"customer_name": nombre_final,
				"customer_type": customer_type,
				"customer_group": _resolver_customer_group(customer_type),
				"territory": _resolver_territory(tipo_dte),
				"tax_id": tax_id,
				"kf_documento_normalizado": clave,
				"kf_tipo_documento": catalogos["kf_tipo_documento"],
				"kf_nrc": _normalizar_nrc_para_crear(nrc_dte),
				"kf_actividad_economica": catalogos["kf_actividad_economica"],
				"kf_departamento": catalogos["kf_departamento"],
				"kf_municipio": catalogos["kf_municipio"],
				"kf_distrito": catalogos["kf_distrito"],
			}
		)

	try:
		doc.insert(ignore_permissions=True)
	except frappe.DuplicateEntryError, frappe.UniqueValidationError, frappe.QueryDeadlockError:
		frappe.db.rollback()
		frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))

	return doc.name, []
