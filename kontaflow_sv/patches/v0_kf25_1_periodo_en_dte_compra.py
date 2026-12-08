"""Asigna el período contable a los DTE de compra existentes que aún no lo tienen (KF-25.1)."""

from __future__ import annotations

from datetime import date

import frappe

from kontaflow_sv.ingesta.servicio import DOCTYPE
from kontaflow_sv.periodo.servicio import obtener_o_crear_periodo


def execute() -> None:
	"""Crea los períodos faltantes (mes de emisión), confirma y asigna ``periodo`` sin pasar por ``validate``."""
	pendientes = frappe.db.sql(
		f"SELECT `name`, `company`, `fecha_emision` FROM `tab{DOCTYPE}` WHERE IFNULL(`periodo`, '') = ''",
		as_dict=True,
	)
	asignaciones: list[tuple[str, tuple[str, int, int]]] = []
	claves_periodos: dict[tuple[str, int, int], None] = {}
	for dte in pendientes:
		if not dte.company or not dte.fecha_emision:
			continue
		fecha = (
			date.fromisoformat(dte.fecha_emision) if isinstance(dte.fecha_emision, str) else dte.fecha_emision
		)
		clave = (dte.company, fecha.year, fecha.month)
		asignaciones.append((dte.name, clave))
		claves_periodos.setdefault(clave, None)

	if not asignaciones:
		return

	cache_periodos: dict[tuple[str, int, int], str] = {}
	for company, anio, mes in claves_periodos:
		periodo = obtener_o_crear_periodo(company, anio, mes)
		cache_periodos[(company, anio, mes)] = periodo["name"]
	frappe.db.commit()

	for nombre_dte, clave in asignaciones:
		frappe.db.set_value(
			DOCTYPE,
			nombre_dte,
			{"periodo": cache_periodos[clave], "fuera_de_periodo": 0},
			update_modified=False,
		)
