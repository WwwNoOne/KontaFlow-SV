"""Sincronización idempotente de los catálogos de Hacienda hacia Frappe."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import frappe

from kontaflow_sv.catalogos.nombres import CATALOGOS_SOPORTADOS, nombre_registro_catalogo

DOCTYPE_CATALOGO = "KontaFlow Catalogo Hacienda"
RUTA_CATALOGOS_JSON = Path(__file__).with_name("hacienda.json")

_CAMPOS_SINCRONIZABLES = ("descripcion", "departamento", "seccion", "notas")


def cargar_catalogos_json(ruta: str | Path = RUTA_CATALOGOS_JSON) -> list[dict[str, str]]:
	"""Lee el archivo JSON versionado con los registros de los catálogos de Hacienda."""
	contenido = Path(ruta).read_text(encoding="utf-8")
	datos = json.loads(contenido)
	if not isinstance(datos, list):
		raise ValueError("El archivo de catálogos de Hacienda debe contener una lista JSON.")
	return datos


def sincronizar_catalogos(registros: list[dict[str, Any]] | None = None) -> dict[str, int]:
	"""Sincroniza ``KontaFlow Catalogo Hacienda`` desde ``hacienda.json`` de forma idempotente.

	- Inserta los registros que faltan con ``activo = 1``.
	- Actualiza ``descripcion``, ``departamento``, ``seccion``, ``notas`` y ``activo`` si cambiaron.
	- Reactiva (``activo = 1``) cualquier código presente en el JSON aunque haya sido desactivado a
	  mano, porque ``hacienda.json`` es la fuente de verdad.
	- Marca ``activo = 0`` los registros de los siete catálogos soportados que ya no están en el JSON
	  (sin borrarlos).
	"""
	fuente = cargar_catalogos_json() if registros is None else registros

	existentes_filas = frappe.get_all(
		DOCTYPE_CATALOGO,
		filters={"catalogo": ["in", list(CATALOGOS_SOPORTADOS)]},
		fields=["name", "catalogo", "codigo", "descripcion", "departamento", "seccion", "notas", "activo"],
		limit_page_length=0,
	)
	existentes: dict[str, dict[str, Any]] = {fila["name"]: fila for fila in existentes_filas}

	esperados: set[str] = set()
	creados = 0
	actualizados = 0
	desactivados = 0

	for reg in fuente:
		catalogo = (reg.get("catalogo") or "").strip()
		codigo = (reg.get("codigo") or "").strip()
		departamento = (reg.get("departamento") or "").strip()
		nombre = reg.get("name") or nombre_registro_catalogo(catalogo, codigo, departamento)
		esperados.add(nombre)

		actual = existentes.get(nombre)
		if actual is None:
			doc = frappe.get_doc(
				{
					"doctype": DOCTYPE_CATALOGO,
					"catalogo": catalogo,
					"codigo": codigo,
					"descripcion": reg.get("descripcion") or "",
					"departamento": departamento,
					"seccion": reg.get("seccion") or "",
					"notas": reg.get("notas") or "",
					"activo": 1,
				}
			)
			doc.insert(ignore_permissions=True)
			creados += 1
			continue

		cambios: dict[str, Any] = {}
		for campo in _CAMPOS_SINCRONIZABLES:
			valor_nuevo = reg.get(campo) or ""
			valor_actual = actual.get(campo) or ""
			if valor_actual != valor_nuevo:
				cambios[campo] = valor_nuevo
		if int(bool(actual.get("activo"))) != 1:
			cambios["activo"] = 1

		if cambios:
			frappe.db.set_value(DOCTYPE_CATALOGO, nombre, cambios)
			actualizados += 1

	for nombre, actual in existentes.items():
		if nombre not in esperados and int(bool(actual.get("activo"))) != 0:
			frappe.db.set_value(DOCTYPE_CATALOGO, nombre, "activo", 0)
			desactivados += 1

	return {
		"creados": creados,
		"actualizados": actualizados,
		"desactivados": desactivados,
	}
