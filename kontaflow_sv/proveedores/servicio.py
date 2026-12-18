"""Servicio de proveedores desde DTE y cuentas de gasto por empresa (KF-09)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import frappe
from frappe import _

from kontaflow_sv.configuracion.campos_fiscales import (
	DOCTYPE_CATALOGO,
	ErrorValidacionFiscal,
	normalizar_nrc,
)
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.periodo.servicio import mensaje_conflicto_concurrente
from kontaflow_sv.proveedores.reglas import (
	CAMPOS_PROVEEDOR,
	DOCTYPE_PROVEEDOR,
	DOCTYPE_PROVEEDOR_CUENTA,
	MAX_LARGO_CITY,
	MAX_LARGO_NOMBRE_SUPPLIER,
	advertencias_diferencias_proveedor,
	extraer_datos_adicionales_dte,
	mensaje_proveedores_sin_depurar,
	nombre_proveedor_disponible,
	normalizar_documento_proveedor,
	proveedores_pendientes_con_documento,
	recortar_complemento,
	resolver_catalogos_proveedor,
	resolver_cuenta_gasto_proveedor,
	resolver_documento_normalizado_manual,
	tipo_documento_desde_dte,
	validar_cuentas_gasto_proveedor,
)

PAIS_EL_SALVADOR = "El Salvador"

_CAMPOS_CUENTA_VALIDACION: list[str] = ["name", "company", "is_group", "disabled", "root_type"]
_CAMPOS_FILA_PROVEEDOR_CUENTA: tuple[str, ...] = (
	"company",
	"cuenta_gasto",
	"tipo_operacion",
	"clasificacion",
	"sector",
	"tipo_costo_gasto",
)


def _clave_fila_cuenta_gasto(fila: Any) -> tuple[str, ...]:
	return tuple((fila.get(campo) or "").strip() for campo in _CAMPOS_FILA_PROVEEDOR_CUENTA)


def _validar_permiso_filas_cuentas_gasto(doc: Any) -> None:
	"""Rechaza cambios en filas de ``kf_cuentas_gasto`` de empresas a las que el usuario no tiene acceso."""
	filas_actuales = doc.get("kf_cuentas_gasto") or []
	antes = None if doc.is_new() else doc.get_doc_before_save()
	filas_previas_lista = (antes.get("kf_cuentas_gasto") or []) if antes is not None else []
	if not filas_actuales and not filas_previas_lista:
		return

	usuario = frappe.session.user
	if usuario == "Administrator" or "System Manager" in frappe.get_roles(usuario):
		return

	filas_previas: dict[str, tuple[int, tuple[str, ...]]] = {}
	for idx_previo, fila_previa in enumerate(filas_previas_lista, start=1):
		nombre_previo = fila_previa.get("name")
		if nombre_previo:
			filas_previas[nombre_previo] = (idx_previo, _clave_fila_cuenta_gasto(fila_previa))

	nombres_actuales: set[str] = set()
	for indice, fila in enumerate(filas_actuales, start=1):
		nombre_fila = fila.get("name")
		if nombre_fila:
			nombres_actuales.add(nombre_fila)
		clave_actual = _clave_fila_cuenta_gasto(fila)
		previa = filas_previas.get(nombre_fila) if nombre_fila else None
		if previa is not None and previa[1] == clave_actual:
			continue

		empresa = clave_actual[0]
		if empresa and not _tiene_acceso(empresa):
			frappe.throw(
				_("No tiene acceso a la empresa «{0}» de la fila {1} de cuentas de gasto.").format(
					empresa, indice
				),
				frappe.PermissionError,
			)
		if previa is not None:
			empresa_previa = previa[1][0]
			if empresa_previa and empresa_previa != empresa and not _tiene_acceso(empresa_previa):
				frappe.throw(
					_("No tiene acceso a la empresa «{0}» de la fila {1} de cuentas de gasto.").format(
						empresa_previa, indice
					),
					frappe.PermissionError,
				)

	for nombre_previo, (idx_previo, clave_previa) in filas_previas.items():
		if nombre_previo not in nombres_actuales:
			empresa_previa = clave_previa[0]
			if empresa_previa and not _tiene_acceso(empresa_previa):
				frappe.throw(
					_("No tiene acceso a la empresa «{0}» de la fila {1} de cuentas de gasto.").format(
						empresa_previa, idx_previo
					),
					frappe.PermissionError,
				)


def instalar_campos_proveedor() -> None:
	"""Crea o actualiza los campos personalizados ``kf_*`` de proveedores en ``Supplier`` de forma idempotente."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(CAMPOS_PROVEEDOR, update=True)


def validar_proveedor_doc(doc: Any, method: str | None = None) -> None:
	"""Hook ``validate`` de ``Supplier``: rellena ``kf_documento_normalizado`` y valida ``kf_cuentas_gasto``."""
	# En MariaDB un índice UNIQUE permite varios NULL pero no varias cadenas vacías.
	doc_actual = doc.get("kf_documento_normalizado")
	if isinstance(doc_actual, str) and not doc_actual.strip():
		doc.kf_documento_normalizado = None
		doc_actual = None

	def _buscar_otro_proveedor(doc_norm: str) -> str | None:
		filtros: dict[str, Any] = {"kf_documento_normalizado": doc_norm}
		if doc.name and not doc.is_new():
			filtros["name"] = ["!=", doc.name]
		return frappe.db.get_value(DOCTYPE_PROVEEDOR, filtros, "name")

	doc_norm, error_doc = resolver_documento_normalizado_manual(
		doc_actual,
		doc.get("tax_id"),
		_buscar_otro_proveedor,
	)
	if error_doc:
		frappe.throw(error_doc, exc=frappe.ValidationError)
	if doc_norm != doc_actual:
		doc.kf_documento_normalizado = doc_norm

	_validar_permiso_filas_cuentas_gasto(doc)

	filas = [
		{
			"company": fila.get("company"),
			"cuenta_gasto": fila.get("cuenta_gasto"),
			"tipo_operacion": fila.get("tipo_operacion"),
			"clasificacion": fila.get("clasificacion"),
			"sector": fila.get("sector"),
			"tipo_costo_gasto": fila.get("tipo_costo_gasto"),
		}
		for fila in (doc.get("kf_cuentas_gasto") or [])
	]
	if not filas:
		return

	def buscar_cuenta(nombre: str) -> dict[str, Any] | None:
		return frappe.db.get_value("Account", nombre, _CAMPOS_CUENTA_VALIDACION, as_dict=True)

	errores = validar_cuentas_gasto_proveedor(filas, buscar_cuenta)
	if errores:
		frappe.throw("\n".join(errores), exc=frappe.ValidationError)


def _buscar_catalogo(nombre: str) -> dict[str, Any] | None:
	return frappe.db.get_value(
		DOCTYPE_CATALOGO,
		nombre,
		["name", "catalogo", "codigo", "departamento", "descripcion", "activo"],
		as_dict=True,
	)


def _resolver_supplier_group() -> str | None:
	grupo = frappe.db.get_single_value("Buying Settings", "supplier_group")
	if grupo and frappe.db.exists("Supplier Group", {"name": grupo, "is_group": 0}):
		return grupo
	if frappe.db.exists("Supplier Group", {"name": "All Supplier Groups", "is_group": 0}):
		return "All Supplier Groups"
	return frappe.db.get_value("Supplier Group", {"is_group": 0}, "name")


def _existe_nombre_supplier(candidato: str) -> bool:
	return bool(
		frappe.db.exists(DOCTYPE_PROVEEDOR, candidato)
		or frappe.db.exists(DOCTYPE_PROVEEDOR, {"supplier_name": candidato})
	)


def _crear_direccion_principal(
	supplier_doc: Any,
	complemento: str | None,
	nombre_municipio: str | None,
	nombre_departamento: str | None,
) -> str | None:
	from frappe.contacts.doctype.address.address import get_address_display

	linea1 = recortar_complemento(complemento)
	if not linea1:
		return None

	# Address.city es obligatorio en Frappe: si el municipio del DTE no validó en CAT-013 (p. ej. CCF v3
	# previo a la reforma territorial), se respalda con el departamento válido o el país.
	ciudad = (nombre_municipio or nombre_departamento or PAIS_EL_SALVADOR)[:MAX_LARGO_CITY]
	titulo = (supplier_doc.supplier_name or supplier_doc.name)[:MAX_LARGO_NOMBRE_SUPPLIER]

	direccion = frappe.new_doc("Address")
	direccion.update(
		{
			"address_title": titulo,
			"address_type": "Billing",
			"address_line1": linea1,
			"city": ciudad,
			"state": (nombre_departamento or "")[:MAX_LARGO_CITY] or None,
			"country": PAIS_EL_SALVADOR,
			"is_primary_address": 1,
		}
	)
	direccion.append("links", {"link_doctype": DOCTYPE_PROVEEDOR, "link_name": supplier_doc.name})
	direccion.insert(ignore_permissions=True)

	supplier_doc.db_set("supplier_primary_address", direccion.name, update_modified=False)
	supplier_doc.db_set("primary_address", get_address_display(direccion.name), update_modified=False)
	return direccion.name


def _normalizar_nrc_para_crear(nrc: str | None) -> str | None:
	if not nrc:
		return None
	try:
		return normalizar_nrc(nrc) or None
	except ErrorValidacionFiscal:
		return None


def _proveedores_sin_normalizar_con_documento(doc_norm: str) -> list[str]:
	filas = frappe.db.sql(
		f"SELECT `name`, `tax_id` FROM `tab{DOCTYPE_PROVEEDOR}` "
		"WHERE IFNULL(`kf_documento_normalizado`, '') = '' "
		"AND IFNULL(`tax_id`, '') != '' "
		# Prefiltro amplio (quita todo lo que no sea dígito): incluye a cualquier tax_id que la
		# normalización de Python acepte, sin depender de qué espacios reconoce el motor de
		# expresiones de MariaDB; proveedores_pendientes_con_documento descarta los que tienen letras.
		"AND REGEXP_REPLACE(`tax_id`, '[^0-9]', '') = %(doc_norm)s "
		"ORDER BY `name` ASC",
		{"doc_norm": doc_norm},
		as_dict=True,
	)
	return proveedores_pendientes_con_documento(filas, doc_norm)


def _buscar_o_crear_proveedor(
	*,
	tipo_dte: str,
	documento_crudo: str | None,
	nombre_dte: str | None,
	nrc_dte: str | None,
	tipo_documento_dte: str | None,
	dte_original: str | Mapping[str, Any] | None,
	en_ingesta: bool,
) -> tuple[str | None, list[str]]:
	doc_norm = normalizar_documento_proveedor(documento_crudo)
	if not doc_norm:
		return None, [_("No se pudo enlazar el proveedor porque su documento no tiene 9 o 14 dígitos.")]

	existente = frappe.db.get_value(
		DOCTYPE_PROVEEDOR,
		{"kf_documento_normalizado": doc_norm},
		["name", "supplier_name", "kf_nrc", "kf_documento_normalizado"],
		as_dict=True,
	)
	if existente:
		advertencias = advertencias_diferencias_proveedor(
			existente, nombre_dte, nrc_dte, documento_normalizado=doc_norm
		)
		return existente.name, advertencias

	sin_depurar = _proveedores_sin_normalizar_con_documento(doc_norm)
	if sin_depurar:
		return None, [mensaje_proveedores_sin_depurar(doc_norm, sin_depurar)]

	adicionales = extraer_datos_adicionales_dte(dte_original, tipo_dte)
	tipo_doc = tipo_documento_desde_dte(tipo_documento_dte, doc_norm)
	catalogos = resolver_catalogos_proveedor(adicionales, tipo_doc, _buscar_catalogo)
	nombre_final = nombre_proveedor_disponible(
		nombre_dte or doc_norm,
		doc_norm,
		_existe_nombre_supplier,
	)

	doc = frappe.new_doc(DOCTYPE_PROVEEDOR)
	doc.update(
		{
			"supplier_name": nombre_final,
			"tax_id": doc_norm,
			"country": PAIS_EL_SALVADOR,
			"supplier_group": _resolver_supplier_group(),
			"kf_documento_normalizado": doc_norm,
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
		if not en_ingesta:
			raise
		# No se relee con conexión propia ni se reinicia la instantánea como en el período porque en este
		# punto de la ingesta ya existen escrituras y bloqueos previos en la transacción (asignación y
		# FOR UPDATE del período): revertir todo y pedir reintento evita perder trabajo en silencio.
		frappe.db.rollback()
		frappe.throw(mensaje_conflicto_concurrente(), title=_("Conflicto concurrente"))

	_crear_direccion_principal(
		doc,
		adicionales.get("complemento"),
		catalogos.get("nombre_municipio"),
		catalogos.get("nombre_departamento"),
	)
	return doc.name, []


def resolver_o_crear_proveedor_desde_dte(
	datos: Mapping[str, Any],
	dte_original: str,
) -> tuple[str | None, list[str]]:
	"""Resuelve o crea el ``Supplier`` correspondiente al DTE en curso durante la ingesta.

	Debe ejecutarse después de asignar y bloquear el período y antes de insertar el DTE.
	"""
	emisor = datos["emisor"]
	tipo_dte = datos["identificacion"]["tipo_dte"]
	return _buscar_o_crear_proveedor(
		tipo_dte=tipo_dte,
		documento_crudo=emisor.get("nit"),
		nombre_dte=emisor.get("nombre"),
		nrc_dte=emisor.get("nrc"),
		tipo_documento_dte=emisor.get("tipo_documento"),
		dte_original=dte_original,
		en_ingesta=True,
	)


def resolver_o_crear_proveedor_para_parche(
	*,
	tipo_dte: str,
	documento_crudo: str | None,
	nombre_dte: str | None,
	nrc_dte: str | None,
	tipo_documento_dte: str | None,
	dte_original: str | None,
) -> tuple[str | None, list[str]]:
	"""Resuelve o crea el ``Supplier`` para un DTE existente desde el parche de migración."""
	return _buscar_o_crear_proveedor(
		tipo_dte=tipo_dte,
		documento_crudo=documento_crudo,
		nombre_dte=nombre_dte,
		nrc_dte=nrc_dte,
		tipo_documento_dte=tipo_documento_dte,
		dte_original=dte_original,
		en_ingesta=False,
	)


def cuenta_gasto_proveedor(proveedor: str, company: str) -> dict[str, Any]:
	"""Devuelve la cuenta de gasto por defecto de un proveedor en una empresa (solo lectura)."""
	if not company or not isinstance(company, str):
		frappe.throw(_("Indique la empresa."), title=_("Empresa obligatoria"))
	if not _tiene_acceso(company):
		frappe.throw(_("No tiene acceso a la empresa indicada."), frappe.PermissionError)
	if not proveedor or not isinstance(proveedor, str):
		frappe.throw(_("Indique el proveedor."), title=_("Proveedor obligatorio"))
	if not frappe.db.exists(DOCTYPE_PROVEEDOR, proveedor) or not frappe.has_permission(
		DOCTYPE_PROVEEDOR, "read", doc=proveedor
	):
		frappe.throw(_("No tiene acceso al proveedor indicado."), frappe.PermissionError)

	cuenta_propia = frappe.db.get_value(
		DOCTYPE_PROVEEDOR_CUENTA,
		{"parent": proveedor, "parenttype": DOCTYPE_PROVEEDOR, "company": company},
		"cuenta_gasto",
	)
	cuenta_por_clasificar = frappe.db.get_value("Company", company, "kf_cuenta_gastos_por_clasificar")
	return resolver_cuenta_gasto_proveedor(cuenta_propia, cuenta_por_clasificar)


def _verificar_acceso_cuenta_gasto(supplier: str, company: str) -> tuple[str, str]:
	frappe.only_for(("Accounts Manager", "System Manager"))
	if not isinstance(company, str) or not company.strip():
		frappe.throw(_("Indique la empresa."), title=_("Empresa obligatoria"))
	empresa = company.strip()
	if not _tiene_acceso(empresa):
		frappe.throw(_("No tiene acceso a la empresa indicada."), frappe.PermissionError)
	if not isinstance(supplier, str) or not supplier.strip():
		frappe.throw(_("Indique el proveedor."), title=_("Proveedor obligatorio"))
	proveedor = supplier.strip()
	if not frappe.db.exists(DOCTYPE_PROVEEDOR, proveedor) or not frappe.has_permission(
		DOCTYPE_PROVEEDOR, "read", doc=proveedor
	):
		frappe.throw(_("No tiene acceso al proveedor indicado."), frappe.PermissionError)
	return proveedor, empresa


def asignar_cuenta_gasto_proveedor(supplier: str, company: str, cuenta_gasto: str) -> dict[str, Any]:
	"""Asigna la cuenta de gasto por defecto de ``supplier`` para ``company`` sin otorgar escritura sobre ``Supplier``."""
	proveedor, empresa = _verificar_acceso_cuenta_gasto(supplier, company)
	cuenta = cuenta_gasto.strip() if isinstance(cuenta_gasto, str) else ""
	if not cuenta:
		frappe.throw(_("Indique la cuenta de gasto."), title=_("Cuenta obligatoria"))

	def buscar_cuenta(nombre: str) -> dict[str, Any] | None:
		return frappe.db.get_value("Account", nombre, _CAMPOS_CUENTA_VALIDACION, as_dict=True)

	errores = validar_cuentas_gasto_proveedor(
		[{"company": empresa, "cuenta_gasto": cuenta}],
		buscar_cuenta,
	)
	if errores:
		frappe.throw("\n".join(errores), exc=frappe.ValidationError)

	doc = frappe.get_doc(DOCTYPE_PROVEEDOR, proveedor, for_update=True)
	fila_existente = next(
		(f for f in (doc.get("kf_cuentas_gasto") or []) if f.company == empresa),
		None,
	)
	if fila_existente is not None:
		fila_existente.cuenta_gasto = cuenta
	else:
		doc.append("kf_cuentas_gasto", {"company": empresa, "cuenta_gasto": cuenta})
	doc.save(ignore_permissions=True)

	frappe.logger("kontaflow_sv").info(
		"Cuenta de gasto '%s' asignada al proveedor '%s' en '%s' por '%s'.",
		cuenta,
		proveedor,
		empresa,
		frappe.session.user,
	)
	return {
		"supplier": proveedor,
		"company": empresa,
		"cuenta_gasto": cuenta,
	}


def quitar_cuenta_gasto_proveedor(supplier: str, company: str) -> dict[str, Any]:
	"""Quita la cuenta de gasto por defecto de ``supplier`` para ``company``, preservando su clasificación F-07."""
	proveedor, empresa = _verificar_acceso_cuenta_gasto(supplier, company)

	doc = frappe.get_doc(DOCTYPE_PROVEEDOR, proveedor, for_update=True)
	fila_existente = next(
		(f for f in (doc.get("kf_cuentas_gasto") or []) if f.company == empresa),
		None,
	)
	if fila_existente is None:
		return {
			"supplier": proveedor,
			"company": empresa,
			"cuenta_gasto": None,
			"modificada": False,
		}

	tiene_clasificacion = any(
		(fila_existente.get(campo) or "").strip()
		for campo in ("tipo_operacion", "clasificacion", "sector", "tipo_costo_gasto")
	)
	if tiene_clasificacion:
		fila_existente.cuenta_gasto = None
	else:
		doc.remove(fila_existente)
	doc.save(ignore_permissions=True)

	frappe.logger("kontaflow_sv").info(
		"Cuenta de gasto quitada al proveedor '%s' en '%s' por '%s'.",
		proveedor,
		empresa,
		frappe.session.user,
	)
	return {
		"supplier": proveedor,
		"company": empresa,
		"cuenta_gasto": None,
		"modificada": True,
	}
