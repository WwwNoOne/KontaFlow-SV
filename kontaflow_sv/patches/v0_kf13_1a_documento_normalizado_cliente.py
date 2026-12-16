"""Rellena ``kf_documento_normalizado`` en Customer existentes desde ``tax_id`` sin crear duplicados (KF-13.1a)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

import frappe

from kontaflow_sv.clientes.reglas import DOCTYPE_CLIENTE
from kontaflow_sv.clientes.servicio import instalar_campos_cliente
from kontaflow_sv.configuracion.campos_fiscales import instalar_campos_fiscales
from kontaflow_sv.proveedores.reglas import normalizar_documento_proveedor

TAMANO_LOTE = 100


def planificar_relleno_documentos_cliente(
	clientes: Iterable[Mapping[str, Any]],
) -> tuple[list[tuple[str, str]], dict[str, list[str]]]:
	"""Clasifica los clientes pendientes de ``kf_documento_normalizado`` en seguros y duplicados.

	Si dos o más clientes compartirían el mismo documento normalizado (entre pendientes o frente a
	uno que ya lo tiene), no se rellena ninguno de los pendientes y se devuelve el grupo en
	``duplicados``.
	"""
	ya_asignados: dict[str, list[str]] = {}
	candidatos: dict[str, list[str]] = {}

	for fila in clientes:
		nombre = str(fila.get("name") or "").strip()
		if not nombre:
			continue
		actual = str(fila.get("kf_documento_normalizado") or "").strip()
		if actual:
			ya_asignados.setdefault(actual, []).append(nombre)
			continue
		doc_norm = normalizar_documento_proveedor(fila.get("tax_id"))
		if not doc_norm:
			continue
		candidatos.setdefault(doc_norm, []).append(nombre)

	actualizar: list[tuple[str, str]] = []
	duplicados: dict[str, list[str]] = {}

	for doc_norm, nombres in candidatos.items():
		ocupantes = ya_asignados.get(doc_norm, [])
		if ocupantes or len(nombres) > 1:
			duplicados[doc_norm] = [*ocupantes, *nombres]
			continue
		actualizar.append((nombres[0], doc_norm))

	return actualizar, duplicados


def execute() -> None:
	"""Rellena ``kf_documento_normalizado`` en clientes sin duplicados y registra los conflictos."""
	instalar_campos_fiscales()
	instalar_campos_cliente()

	clientes = frappe.get_all(
		DOCTYPE_CLIENTE,
		fields=["name", "tax_id", "kf_documento_normalizado"],
		limit_page_length=0,
	)
	actualizar, duplicados = planificar_relleno_documentos_cliente(clientes)

	for doc_norm, nombres in duplicados.items():
		frappe.log_error(
			title=f"KF-13.1a: documento duplicado en Customer ({doc_norm})"[:140],
			message=(
				f"No se rellenó kf_documento_normalizado para el documento {doc_norm} porque "
				f"coincide en varios clientes: {', '.join(nombres)}."
			),
		)

	pendientes_commit = 0
	for nombre, doc_norm in actualizar:
		frappe.db.set_value(
			DOCTYPE_CLIENTE,
			nombre,
			"kf_documento_normalizado",
			doc_norm,
			update_modified=False,
		)
		pendientes_commit += 1
		if pendientes_commit >= TAMANO_LOTE:
			frappe.db.commit()
			pendientes_commit = 0

	if pendientes_commit:
		frappe.db.commit()
