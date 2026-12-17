"""Configuración de inventario por empresa (KF-13.1c): método de valuación y almacén de ventas.

Usa el campo nativo ``Company.valuation_method`` de ERPNext (``FIFO``, ``LIFO`` y
``Moving Average``) y añade el campo personalizado ``kf_almacen_ventas`` en ``Company``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

CAMPO_ALMACEN_VENTAS = "kf_almacen_ventas"

METODOS_VALUACION: tuple[tuple[str, str], ...] = (
	("FIFO", "PEPS (primero en entrar, primero en salir)"),
	("LIFO", "UEPS (último en entrar, primero en salir)"),
	("Moving Average", "Promedio ponderado"),
)

ETIQUETAS_METODO_VALUACION: dict[str, str] = dict(METODOS_VALUACION)
ETIQUETAS_CORTAS_METODO_VALUACION: dict[str, str] = {
	"FIFO": "PEPS",
	"LIFO": "UEPS",
	"Moving Average": "Promedio ponderado",
}
METODOS_VALUACION_VALIDOS: frozenset[str] = frozenset(ETIQUETAS_METODO_VALUACION)

_FILTROS_ALMACEN_VENTAS_JSON = json.dumps(
	[
		["Warehouse", "company", "=", "eval:doc.name"],
		["Warehouse", "is_group", "=", 0],
	],
	ensure_ascii=False,
)

CAMPOS_INVENTARIO_EMPRESA: dict[str, list[dict[str, Any]]] = {
	"Company": [
		{
			"fieldname": CAMPO_ALMACEN_VENTAS,
			"label": "Almacén de ventas",
			"fieldtype": "Link",
			"options": "Warehouse",
			"insert_after": "kf_cuenta_gastos_por_clasificar",
			"depends_on": "eval:doc.enable_perpetual_inventory",
			"link_filters": _FILTROS_ALMACEN_VENTAS_JSON,
		},
	],
}


def _texto(valor: Any) -> str:
	if valor is None:
		return ""
	return str(valor).strip()


def etiqueta_metodo_valuacion(valor: Any) -> str:
	"""Devuelve la etiqueta en español de un método de valuación de ERPNext."""
	limpio = _texto(valor)
	if not limpio:
		return ""
	return ETIQUETAS_METODO_VALUACION.get(limpio, limpio)


def etiqueta_corta_metodo_valuacion(valor: Any) -> str:
	"""Devuelve la etiqueta corta (PEPS, UEPS, Promedio ponderado) de un método de valuación."""
	limpio = _texto(valor)
	if not limpio:
		return ""
	return ETIQUETAS_CORTAS_METODO_VALUACION.get(limpio, limpio)


def listar_metodos_valuacion() -> list[dict[str, str]]:
	"""Devuelve la lista ordenada de métodos de valuación válidos y sus etiquetas."""
	return [{"valor": valor, "etiqueta": etiqueta} for valor, etiqueta in METODOS_VALUACION]


def instalar_campos_inventario() -> None:
	"""Crea o actualiza el campo ``kf_almacen_ventas`` en ``Company`` de forma idempotente."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(CAMPOS_INVENTARIO_EMPRESA, update=True)


def validar_almacen_ventas(
	company: str,
	almacen: Any,
	almacen_info: Mapping[str, Any] | None,
) -> list[str]:
	"""Valida de forma pura que el almacén de ventas pertenezca a la empresa y no sea de grupo."""
	nombre_almacen = _texto(almacen)
	if not nombre_almacen:
		return []

	if almacen_info is None:
		return [f"Almacén de ventas: el almacén «{nombre_almacen}» no existe."]

	errores: list[str] = []
	empresa_almacen = _texto(almacen_info.get("company"))
	if empresa_almacen != company:
		errores.append(
			f"Almacén de ventas: el almacén «{nombre_almacen}» pertenece a la empresa "
			f"«{empresa_almacen or '(sin empresa)'}», no a «{company}»."
		)
	if int(bool(almacen_info.get("is_group"))):
		errores.append(
			f"Almacén de ventas: el almacén «{nombre_almacen}» es de grupo; seleccione un almacén hoja."
		)
	return errores


def validar_inventario_company_doc(doc: Any, method: str | None = None) -> None:
	"""Hook ``validate`` de ``Company``: valida ``kf_almacen_ventas`` al guardar la empresa."""
	import frappe

	almacen = _texto(doc.get(CAMPO_ALMACEN_VENTAS))
	if not almacen:
		return

	almacen_info = frappe.db.get_value(
		"Warehouse",
		almacen,
		["name", "company", "is_group"],
		as_dict=True,
	)
	errores = validar_almacen_ventas(doc.name, almacen, almacen_info)
	if errores:
		frappe.throw("\n".join(errores), exc=frappe.ValidationError)
