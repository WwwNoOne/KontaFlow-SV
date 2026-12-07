"""Plantillas de impuestos de El Salvador por empresa.

Define las categorías de impuesto (``Tax Category``) y las plantillas de artículo,
compra y venta como datos únicos referenciados por papel de KF-08.6
(``kontaflow_sv.configuracion.cuentas_enlace.PAPELES_POR_CLAVE``), nunca por cuentas fijas.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from kontaflow_sv.configuracion.cuentas_enlace import (
	PAPELES_POR_CLAVE,
	_texto,
	_verificar_acceso_empresa,
	extraer_asignaciones_doc,
)

DOCTYPE_CATEGORIA = "Tax Category"
DOCTYPE_ARTICULO = "Item Tax Template"
DOCTYPE_COMPRA = "Purchase Taxes and Charges Template"
DOCTYPE_VENTA = "Sales Taxes and Charges Template"

DOCTYPES_PLANTILLA: tuple[str, ...] = (
	DOCTYPE_ARTICULO,
	DOCTYPE_COMPRA,
	DOCTYPE_VENTA,
)

CAMPO_MARCA_PLANTILLA = "kf_plantilla_kontaflow"
MOTIVO_PLANTILLA_AJENA = "existe una plantilla ajena con el mismo nombre"
MOTIVO_PLANTILLA_DESHABILITADA = "deshabilitada"

CAMPOS_PLANTILLAS_IMPUESTO: dict[str, list[dict[str, Any]]] = {
	doctype: [
		{
			"fieldname": CAMPO_MARCA_PLANTILLA,
			"label": "Plantilla administrada por KontaFlow",
			"fieldtype": "Check",
			"default": "0",
			"hidden": 1,
			"read_only": 1,
			"insert_after": "disabled",
		}
	]
	for doctype in DOCTYPES_PLANTILLA
}

CATEGORIAS_IMPUESTO_SV: tuple[str, ...] = (
	"Gravado",
	"Exento",
	"No sujeto",
	"Exportación",
)


@dataclass(frozen=True)
class FilaImpuestoSV:
	"""Definición única de una fila de impuesto referenciada por papel contable."""

	papel: str
	tasa: float
	descripcion: str = ""
	charge_type: str = "On Net Total"
	add_deduct_tax: str | None = None
	category: str | None = None
	included_in_print_rate: int = 0


@dataclass(frozen=True)
class PlantillaImpuestoSV:
	"""Definición única de una plantilla de impuestos por empresa."""

	doctype: str
	titulo: str
	filas: tuple[FilaImpuestoSV, ...]
	tax_category: str | None = None


PLANTILLAS_IMPUESTO_SV: tuple[PlantillaImpuestoSV, ...] = (
	# --- Plantillas de artículo (Item Tax Template; sin tax_category en ERPNext) ---
	PlantillaImpuestoSV(
		doctype=DOCTYPE_ARTICULO,
		titulo="IVA 13 % gravado",
		filas=(
			FilaImpuestoSV(papel="iva_credito", tasa=13.0),
			FilaImpuestoSV(papel="iva_debito_contribuyentes", tasa=13.0),
			FilaImpuestoSV(papel="iva_debito_consumidor", tasa=13.0),
		),
	),
	PlantillaImpuestoSV(
		doctype=DOCTYPE_ARTICULO,
		titulo="Exento",
		filas=(
			FilaImpuestoSV(papel="iva_credito", tasa=0.0),
			FilaImpuestoSV(papel="iva_debito_contribuyentes", tasa=0.0),
			FilaImpuestoSV(papel="iva_debito_consumidor", tasa=0.0),
		),
	),
	PlantillaImpuestoSV(
		doctype=DOCTYPE_ARTICULO,
		titulo="No sujeto",
		filas=(
			FilaImpuestoSV(papel="iva_credito", tasa=0.0),
			FilaImpuestoSV(papel="iva_debito_contribuyentes", tasa=0.0),
			FilaImpuestoSV(papel="iva_debito_consumidor", tasa=0.0),
		),
	),
	# --- Plantillas de compra (Purchase Taxes and Charges Template) ---
	# tax_category solo donde es unívoca (ERPNext admite una plantilla activa por categoría y empresa).
	PlantillaImpuestoSV(
		doctype=DOCTYPE_COMPRA,
		titulo="Compras gravadas SV",
		filas=(
			FilaImpuestoSV(
				papel="iva_credito",
				tasa=13.0,
				descripcion="IVA crédito fiscal 13 %",
				charge_type="On Net Total",
				add_deduct_tax="Add",
				category="Total",
			),
		),
	),
	PlantillaImpuestoSV(
		doctype=DOCTYPE_COMPRA,
		titulo="Compras gravadas con percepción 1 % SV",
		filas=(
			FilaImpuestoSV(
				papel="iva_credito",
				tasa=13.0,
				descripcion="IVA crédito fiscal 13 %",
				charge_type="On Net Total",
				add_deduct_tax="Add",
				category="Total",
			),
			FilaImpuestoSV(
				papel="iva_percibido",
				tasa=1.0,
				descripcion="IVA percibido 1 %",
				charge_type="On Net Total",
				add_deduct_tax="Add",
				category="Total",
			),
		),
	),
	PlantillaImpuestoSV(
		doctype=DOCTYPE_COMPRA,
		titulo="Compras gravadas con retención 1 % SV",
		filas=(
			FilaImpuestoSV(
				papel="iva_credito",
				tasa=13.0,
				descripcion="IVA crédito fiscal 13 %",
				charge_type="On Net Total",
				add_deduct_tax="Add",
				category="Total",
			),
			FilaImpuestoSV(
				papel="retencion_iva_por_pagar",
				tasa=1.0,
				descripcion="Retención de IVA 1 % por pagar",
				charge_type="On Net Total",
				add_deduct_tax="Deduct",
				category="Total",
			),
		),
	),
	PlantillaImpuestoSV(
		doctype=DOCTYPE_COMPRA,
		titulo="Compras a sujeto excluido SV",
		tax_category="No sujeto",
		filas=(
			FilaImpuestoSV(
				papel="retencion_renta_por_pagar",
				tasa=10.0,
				descripcion="Retención de renta 10 % por pagar",
				charge_type="On Net Total",
				add_deduct_tax="Deduct",
				category="Total",
			),
		),
	),
	# --- Plantillas de venta (Sales Taxes and Charges Template) ---
	PlantillaImpuestoSV(
		doctype=DOCTYPE_VENTA,
		titulo="Ventas a contribuyentes SV",
		filas=(
			FilaImpuestoSV(
				papel="iva_debito_contribuyentes",
				tasa=13.0,
				descripcion="IVA débito fiscal 13 % (contribuyentes)",
				charge_type="On Net Total",
				included_in_print_rate=0,
			),
		),
	),
	PlantillaImpuestoSV(
		doctype=DOCTYPE_VENTA,
		titulo="Ventas a consumidor final SV",
		filas=(
			FilaImpuestoSV(
				papel="iva_debito_consumidor",
				tasa=13.0,
				descripcion="IVA débito fiscal 13 % (consumidor final)",
				charge_type="On Net Total",
				included_in_print_rate=1,
			),
		),
	),
	PlantillaImpuestoSV(
		doctype=DOCTYPE_VENTA,
		titulo="Ventas a contribuyentes con retención 1 % SV",
		filas=(
			FilaImpuestoSV(
				papel="iva_debito_contribuyentes",
				tasa=13.0,
				descripcion="IVA débito fiscal 13 % (contribuyentes)",
				charge_type="On Net Total",
				included_in_print_rate=0,
			),
			FilaImpuestoSV(
				papel="iva_retenido",
				tasa=-1.0,
				descripcion="IVA retenido 1 %",
				charge_type="On Net Total",
				included_in_print_rate=0,
			),
		),
	),
	PlantillaImpuestoSV(
		doctype=DOCTYPE_VENTA,
		titulo="Ventas de exportación SV",
		tax_category="Exportación",
		filas=(),
	),
)


def instalar_campos_plantillas_impuesto() -> None:
	"""Crea o actualiza la marca oculta ``kf_plantilla_kontaflow`` en las plantillas de impuestos."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(CAMPOS_PLANTILLAS_IMPUESTO, update=True)


def _bandera(valor: Any) -> int:
	if isinstance(valor, bool):
		return int(valor)
	if valor is None:
		return 0
	try:
		return 1 if int(float(valor)) else 0
	except TypeError, ValueError:
		return 0


def _numero(valor: Any) -> float:
	if valor is None or valor == "":
		return 0.0
	return round(float(valor), 6)


def nombre_plantilla(titulo: str, abbr: str) -> str:
	"""Devuelve el nombre de documento ERPNext para una plantilla: ``<título> - <abreviatura>``."""
	return f"{titulo} - {abbr}"


def _normalizar_fila_comparacion(
	doctype: str,
	fila: Mapping[str, Any],
	*,
	incluir_cost_center: bool,
) -> dict[str, Any]:
	if doctype == DOCTYPE_ARTICULO:
		return {
			"tax_type": _texto(fila.get("tax_type")),
			"tax_rate": _numero(fila.get("tax_rate")),
		}
	if doctype == DOCTYPE_COMPRA:
		dato: dict[str, Any] = {
			"charge_type": _texto(fila.get("charge_type")),
			"account_head": _texto(fila.get("account_head")),
			"description": _texto(fila.get("description")),
			"rate": _numero(fila.get("rate")),
			"add_deduct_tax": _texto(fila.get("add_deduct_tax")),
			"category": _texto(fila.get("category")),
			"included_in_print_rate": _bandera(fila.get("included_in_print_rate")),
		}
		if incluir_cost_center:
			dato["cost_center"] = _texto(fila.get("cost_center"))
		return dato
	if doctype == DOCTYPE_VENTA:
		dato = {
			"charge_type": _texto(fila.get("charge_type")),
			"account_head": _texto(fila.get("account_head")),
			"description": _texto(fila.get("description")),
			"rate": _numero(fila.get("rate")),
			"included_in_print_rate": _bandera(fila.get("included_in_print_rate")),
		}
		if incluir_cost_center:
			dato["cost_center"] = _texto(fila.get("cost_center"))
		return dato
	raise ValueError(f"DocType de plantilla no soportado: {doctype}")


def _calcular_diferencias_plantilla(
	definicion: PlantillaImpuestoSV,
	existente: Mapping[str, Any],
	filas_esperadas: list[dict[str, Any]],
) -> dict[str, Any]:
	campos: list[dict[str, Any]] = []
	if "title" in existente and _texto(existente.get("title")) != definicion.titulo:
		campos.append(
			{
				"campo": "title",
				"actual": _texto(existente.get("title")),
				"esperado": definicion.titulo,
			}
		)

	if definicion.doctype != DOCTYPE_ARTICULO:
		actual_cat = _texto(existente.get("tax_category")) or None
		if actual_cat != definicion.tax_category:
			campos.append(
				{
					"campo": "tax_category",
					"actual": actual_cat,
					"esperado": definicion.tax_category,
				}
			)
		actual_def = _bandera(existente.get("is_default"))
		if actual_def != 0:
			campos.append(
				{
					"campo": "is_default",
					"actual": actual_def,
					"esperado": 0,
				}
			)

	filas_actuales = list(existente.get("taxes") or ())
	filas_modificadas: list[dict[str, Any]] = []
	filas_agregar: list[dict[str, Any]] = []
	filas_quitar: list[dict[str, Any]] = []

	comunes = min(len(filas_actuales), len(filas_esperadas))
	for idx in range(comunes):
		esperada = filas_esperadas[idx]
		incluir_cc = "cost_center" in esperada
		actual_norm = _normalizar_fila_comparacion(
			definicion.doctype, filas_actuales[idx], incluir_cost_center=incluir_cc
		)
		esperada_norm = _normalizar_fila_comparacion(
			definicion.doctype, esperada, incluir_cost_center=incluir_cc
		)
		cambios: dict[str, dict[str, Any]] = {}
		for clave, valor_esperado in esperada_norm.items():
			valor_actual = actual_norm.get(clave)
			if valor_actual != valor_esperado:
				cambios[clave] = {"actual": valor_actual, "esperado": valor_esperado}
		if cambios:
			filas_modificadas.append({"indice": idx + 1, "cambios": cambios})

	for idx in range(comunes, len(filas_esperadas)):
		filas_agregar.append({"indice": idx + 1, "fila": dict(filas_esperadas[idx])})

	for idx in range(comunes, len(filas_actuales)):
		filas_quitar.append(
			{
				"indice": idx + 1,
				"fila": _normalizar_fila_comparacion(
					definicion.doctype, filas_actuales[idx], incluir_cost_center=False
				),
			}
		)

	return {
		"campos": campos,
		"filas_modificadas": filas_modificadas,
		"filas_agregar": filas_agregar,
		"filas_quitar": filas_quitar,
	}


def _tiene_diferencias(diferencias: Mapping[str, Any]) -> bool:
	return any(
		bool(diferencias.get(clave))
		for clave in ("campos", "filas_modificadas", "filas_agregar", "filas_quitar")
	)


def _construir_filas_plantilla(
	definicion: PlantillaImpuestoSV,
	asignaciones: Mapping[str, Any],
	cost_center: str | None = None,
) -> list[dict[str, Any]]:
	filas_resueltas: list[dict[str, Any]] = []
	cuentas_item_vistas: set[str] = set()

	for fila in definicion.filas:
		cuenta = _texto(asignaciones.get(fila.papel))
		if definicion.doctype == DOCTYPE_ARTICULO:
			# Si IVA débito a contribuyentes y a consumidor comparten cuenta, ERPNext exige no repetir tax_type.
			if cuenta in cuentas_item_vistas:
				continue
			cuentas_item_vistas.add(cuenta)
			filas_resueltas.append(
				{
					"tax_type": cuenta,
					"tax_rate": fila.tasa,
				}
			)
		elif definicion.doctype == DOCTYPE_COMPRA:
			dato: dict[str, Any] = {
				"charge_type": fila.charge_type,
				"account_head": cuenta,
				"description": fila.descripcion,
				"rate": fila.tasa,
				"add_deduct_tax": fila.add_deduct_tax,
				"category": fila.category,
				"included_in_print_rate": fila.included_in_print_rate,
			}
			if cost_center:
				dato["cost_center"] = cost_center
			filas_resueltas.append(dato)
		elif definicion.doctype == DOCTYPE_VENTA:
			dato = {
				"charge_type": fila.charge_type,
				"account_head": cuenta,
				"description": fila.descripcion,
				"rate": fila.tasa,
				"included_in_print_rate": fila.included_in_print_rate,
			}
			if cost_center:
				dato["cost_center"] = cost_center
			filas_resueltas.append(dato)
		else:
			raise ValueError(f"DocType de plantilla no soportado: {definicion.doctype}")

	return filas_resueltas


def planificar_impuestos_sv(
	company: str,
	abbr: str,
	asignaciones: Mapping[str, Any],
	*,
	categorias_existentes: Iterable[str] = (),
	plantillas_existentes: Mapping[str, Mapping[str, Mapping[str, Any]]] | None = None,
	cuentas_info: Mapping[str, Mapping[str, Any]] | None = None,
	cost_center: str | None = None,
) -> dict[str, Any]:
	"""Construye el plan puro (sin base de datos) de categorías y plantillas de impuestos SV.

	- Categorías globales faltantes -> ``categorias_crear``.
	- Plantilla existente sin marca ``kf_plantilla_kontaflow`` -> ``omitidas`` (ajena).
	- Plantilla existente marcada y deshabilitada -> ``omitidas`` (no se reactiva).
	- Plantilla con papeles faltantes, cuentas inválidas o ``tax_category`` ocupada -> ``omitidas``.
	- Plantilla existente marcada y activa sin diferencias -> ``sin_cambios`` (no se guarda).
	- Plantilla existente marcada y activa con diferencias -> ``actualizar`` (lista ``diferencias``).
	- Plantilla nueva válida -> ``crear``.
	"""
	cats_set = set(categorias_existentes)
	categorias_crear = [cat for cat in CATEGORIAS_IMPUESTO_SV if cat not in cats_set]
	categorias_ya_existen = [cat for cat in CATEGORIAS_IMPUESTO_SV if cat in cats_set]

	existentes_por_dt: dict[str, dict[str, Mapping[str, Any]]] = {
		dt: dict((plantillas_existentes or {}).get(dt, {})) for dt in DOCTYPES_PLANTILLA
	}

	crear: list[dict[str, Any]] = []
	actualizar: list[dict[str, Any]] = []
	sin_cambios: list[dict[str, Any]] = []
	omitidas: list[dict[str, Any]] = []

	for definicion in PLANTILLAS_IMPUESTO_SV:
		nombre = nombre_plantilla(definicion.titulo, abbr)
		existentes_dt = existentes_por_dt.get(definicion.doctype, {})
		existente = existentes_dt.get(nombre)

		if existente is not None:
			if not _bandera(existente.get(CAMPO_MARCA_PLANTILLA)):
				omitidas.append(
					{
						"doctype": definicion.doctype,
						"titulo": definicion.titulo,
						"name": nombre,
						"accion": "omitir",
						"motivo": MOTIVO_PLANTILLA_AJENA,
					}
				)
				continue
			if _bandera(existente.get("disabled")):
				omitidas.append(
					{
						"doctype": definicion.doctype,
						"titulo": definicion.titulo,
						"name": nombre,
						"accion": "omitir",
						"motivo": MOTIVO_PLANTILLA_DESHABILITADA,
					}
				)
				continue

		faltantes: list[dict[str, str]] = []
		vistos_faltantes: set[str] = set()
		for fila in definicion.filas:
			papel_def = PAPELES_POR_CLAVE[fila.papel]
			if not _texto(asignaciones.get(fila.papel)) and fila.papel not in vistos_faltantes:
				vistos_faltantes.add(fila.papel)
				faltantes.append(
					{
						"papel": papel_def.clave,
						"campo": papel_def.campo,
						"etiqueta": papel_def.etiqueta,
					}
				)

		if faltantes:
			detalle = ", ".join(f["etiqueta"] for f in faltantes)
			omitidas.append(
				{
					"doctype": definicion.doctype,
					"titulo": definicion.titulo,
					"name": nombre,
					"accion": "omitir",
					"motivo": f"Faltan cuentas de enlace para: {detalle}.",
					"faltantes": faltantes,
				}
			)
			continue

		if cuentas_info is not None:
			cuentas_invalidas: list[dict[str, str]] = []
			vistos_cuentas: set[str] = set()
			for fila in definicion.filas:
				if fila.papel in vistos_cuentas:
					continue
				vistos_cuentas.add(fila.papel)
				papel_def = PAPELES_POR_CLAVE[fila.papel]
				cuenta = _texto(asignaciones.get(fila.papel))
				info = cuentas_info.get(cuenta)
				problemas: list[str] = []
				if info is None:
					problemas.append("no existe")
				else:
					if _texto(info.get("company")) != company:
						problemas.append("no pertenece a la empresa")
					if _bandera(info.get("is_group")):
						problemas.append("es una cuenta de grupo")
					if _bandera(info.get("disabled")):
						problemas.append("está deshabilitada")
				if problemas:
					cuentas_invalidas.append(
						{
							"papel": papel_def.clave,
							"campo": papel_def.campo,
							"etiqueta": papel_def.etiqueta,
							"cuenta": cuenta,
							"problema": ", ".join(problemas),
						}
					)
			if cuentas_invalidas:
				detalle = "; ".join(
					f"{c['etiqueta']} ({c['cuenta']}: {c['problema']})" for c in cuentas_invalidas
				)
				omitidas.append(
					{
						"doctype": definicion.doctype,
						"titulo": definicion.titulo,
						"name": nombre,
						"accion": "omitir",
						"motivo": f"Cuentas inválidas para la plantilla: {detalle}.",
						"cuentas_invalidas": cuentas_invalidas,
					}
				)
				continue

		if definicion.doctype != DOCTYPE_ARTICULO and definicion.tax_category:
			conflicto = next(
				(
					otro_nombre
					for otro_nombre, otro_doc in existentes_dt.items()
					if otro_nombre != nombre
					and not _bandera(otro_doc.get("disabled"))
					and _texto(otro_doc.get("tax_category")) == definicion.tax_category
				),
				None,
			)
			if conflicto is not None:
				omitidas.append(
					{
						"doctype": definicion.doctype,
						"titulo": definicion.titulo,
						"name": nombre,
						"accion": "omitir",
						"motivo": (
							f"Otra plantilla activa de la empresa («{conflicto}») ya usa "
							f"la categoría de impuesto «{definicion.tax_category}»."
						),
						"conflicto_tax_category": {
							"tax_category": definicion.tax_category,
							"plantilla_existente": conflicto,
						},
					}
				)
				continue

		filas_resueltas = _construir_filas_plantilla(definicion, asignaciones, cost_center=cost_center)
		if existente is not None:
			diferencias = _calcular_diferencias_plantilla(definicion, existente, filas_resueltas)
			if not _tiene_diferencias(diferencias):
				sin_cambios.append(
					{
						"doctype": definicion.doctype,
						"titulo": definicion.titulo,
						"name": nombre,
						"tax_category": definicion.tax_category,
						"is_default": 0,
						"accion": "sin cambios",
						"filas": filas_resueltas,
					}
				)
			else:
				actualizar.append(
					{
						"doctype": definicion.doctype,
						"titulo": definicion.titulo,
						"name": nombre,
						"tax_category": definicion.tax_category,
						"is_default": 0,
						"accion": "actualizar",
						"filas": filas_resueltas,
						"diferencias": diferencias,
					}
				)
		else:
			crear.append(
				{
					"doctype": definicion.doctype,
					"titulo": definicion.titulo,
					"name": nombre,
					"tax_category": definicion.tax_category,
					"is_default": 0,
					"accion": "crear",
					"filas": filas_resueltas,
				}
			)

	return {
		"company": company,
		"abbr": abbr,
		"categorias_crear": categorias_crear,
		"categorias_existentes": categorias_ya_existen,
		"crear": crear,
		"actualizar": actualizar,
		"sin_cambios": sin_cambios,
		"omitidas": omitidas,
	}


def _cargar_plantillas_existentes(company: str) -> dict[str, dict[str, dict[str, Any]]]:
	import frappe

	resultado: dict[str, dict[str, dict[str, Any]]] = {dt: {} for dt in DOCTYPES_PLANTILLA}
	for dt in DOCTYPES_PLANTILLA:
		campos = ["name", "title", "disabled", CAMPO_MARCA_PLANTILLA]
		if dt != DOCTYPE_ARTICULO:
			campos.extend(["tax_category", "is_default"])
		registros = frappe.get_all(
			dt,
			filters={"company": company},
			fields=campos,
			limit_page_length=0,
		)
		for reg in registros:
			nombre = str(reg["name"])
			datos = dict(reg)
			if _bandera(datos.get(CAMPO_MARCA_PLANTILLA)) and not _bandera(datos.get("disabled")):
				doc = frappe.get_doc(dt, nombre)
				datos["taxes"] = [fila.as_dict() for fila in doc.get("taxes")]
			else:
				datos["taxes"] = []
			resultado[dt][nombre] = datos
	return resultado


def _cargar_info_cuentas(asignaciones: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
	import frappe

	cuentas_asignadas = sorted({_texto(valor) for valor in asignaciones.values() if _texto(valor)})
	if not cuentas_asignadas:
		return {}
	filas = frappe.get_all(
		"Account",
		filters={"name": ["in", cuentas_asignadas]},
		fields=["name", "company", "is_group", "disabled"],
		limit_page_length=0,
	)
	return {str(fila["name"]): dict(fila) for fila in filas}


def _aplicar_plantilla(company: str, entrada: Mapping[str, Any]) -> None:
	import frappe

	doctype = str(entrada["doctype"])
	nombre = str(entrada["name"])
	filas = list(entrada["filas"])

	if entrada["accion"] == "actualizar":
		doc = frappe.get_doc(doctype, nombre)
		doc.title = entrada["titulo"]
		doc.set(CAMPO_MARCA_PLANTILLA, 1)
		if doctype != DOCTYPE_ARTICULO:
			doc.is_default = 0
			doc.tax_category = entrada["tax_category"]
		doc.set("taxes", [])
		for fila in filas:
			doc.append("taxes", dict(fila))
		doc.save(ignore_permissions=True)
		return

	payload: dict[str, Any] = {
		"doctype": doctype,
		"title": entrada["titulo"],
		"company": company,
		"disabled": 0,
		CAMPO_MARCA_PLANTILLA: 1,
		"taxes": [dict(fila) for fila in filas],
	}
	if doctype != DOCTYPE_ARTICULO:
		payload["is_default"] = 0
		if entrada["tax_category"]:
			payload["tax_category"] = entrada["tax_category"]

	doc = frappe.get_doc(payload)
	doc.insert(ignore_permissions=True)


def instalar_impuestos_sv(company: str, confirmar: int | bool = 0) -> dict[str, Any]:
	"""Previsualiza (``confirmar=0``) o instala/actualiza (``confirmar=1``) las plantillas de impuestos SV de una empresa.

	Exige rol ``Accounts Manager`` y permiso de escritura sobre ``Company``.
	Tras verificar el acceso, crea y actualiza categorías y plantillas con ``ignore_permissions=True``
	(como ``taxes_setup.py`` de ERPNext) dentro de un savepoint atómico.
	"""
	import frappe
	from frappe.utils import cint

	_verificar_acceso_empresa(company)

	company_doc = frappe.get_doc("Company", company)
	abbr = _texto(company_doc.get("abbr"))
	cost_center = _texto(company_doc.get("cost_center")) or None
	asignaciones = extraer_asignaciones_doc(company_doc)

	categorias_existentes = frappe.get_all(
		DOCTYPE_CATEGORIA,
		filters={"name": ["in", list(CATEGORIAS_IMPUESTO_SV)]},
		pluck="name",
	)
	plantillas_existentes = _cargar_plantillas_existentes(company)
	cuentas_info = _cargar_info_cuentas(asignaciones)

	plan = planificar_impuestos_sv(
		company=company,
		abbr=abbr,
		asignaciones=asignaciones,
		categorias_existentes=categorias_existentes,
		plantillas_existentes=plantillas_existentes,
		cuentas_info=cuentas_info,
		cost_center=cost_center,
	)

	if not cint(confirmar):
		return {"aplicado": False, **plan}

	savepoint = "kf_instalar_impuestos_sv"
	frappe.db.savepoint(savepoint)
	try:
		for categoria in plan["categorias_crear"]:
			if not frappe.db.exists(DOCTYPE_CATEGORIA, categoria):
				frappe.get_doc({"doctype": DOCTYPE_CATEGORIA, "title": categoria}).insert(
					ignore_permissions=True
				)

		for entrada in plan["crear"]:
			_aplicar_plantilla(company, entrada)

		for entrada in plan["actualizar"]:
			_aplicar_plantilla(company, entrada)
	except Exception:
		frappe.db.rollback(save_point=savepoint)
		raise
	else:
		frappe.db.release_savepoint(savepoint)

	return {"aplicado": True, **plan}
