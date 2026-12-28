"""Guarda como versión 1 («Original») el F-07 de los períodos ya cerrados con acuse (KF-14.3b)."""

from __future__ import annotations

from typing import Any

import frappe

from kontaflow_sv.anexos_f07.resumen import (
	DOCTYPE_F07_PRESENTADO,
	LINEAS_F07,
	REGLA_F07_ACTUAL,
	ultima_version_f07,
)
from kontaflow_sv.anexos_f07.servicio import ANEXOS_VALIDOS
from kontaflow_sv.kontaflow_sv.doctype.kontaflow_f07_presentado.kontaflow_f07_presentado import (
	nombre_version_f07,
)
from kontaflow_sv.periodo.f07_presentado import DOCTYPE_PERIODO, TIPO_ORIGINAL, adjuntar_copia
from kontaflow_sv.periodo.reglas import ESTADO_CERRADO


def datos_version_desde_periodo(periodo: Any) -> dict[str, Any]:
	"""Arma la versión 1 con los campos congelados de un período cerrado, sin recalcular nada.

	Con la regla anterior a KF-14.3a el excedente presentado no se conoce: se deja marcado como
	desconocido para que el mes siguiente lo pida en lugar de tomar 0.00.
	"""
	regla = int(periodo.get("f07_regla") or 0)
	excedente_conocido = regla >= REGLA_F07_ACTUAL
	datos: dict[str, Any] = {
		"doctype": DOCTYPE_F07_PRESENTADO,
		"periodo": periodo.name,
		"company": periodo.company,
		"version": 1,
		"tipo": TIPO_ORIGINAL,
		"usuario": periodo.get("acuse_f07_subido_por") or periodo.get("modified_by"),
		"registrado_en": (
			periodo.get("acuse_f07_subido_en") or periodo.get("congelado_en") or periodo.get("modified")
		),
		"acuse_f07": periodo.get("acuse_f07"),
		"acuse_f07_sha256": periodo.get("acuse_f07_sha256"),
		"regla": regla,
		"remanente_origen": periodo.get("f07_remanente_origen") or "",
		"excedente_origen": periodo.get("f07_excedente_origen") or "",
		"remanente_siguiente_presentado": periodo.get("f07_remanente_siguiente"),
		"excedente_presentado_conocido": 1 if excedente_conocido else 0,
		"excedente_siguiente_presentado": (
			periodo.get("f07_excedente_siguiente") if excedente_conocido else None
		),
		"iva_a_pagar_presentado": periodo.get("f07_iva_a_pagar"),
		**{linea: periodo.get(f"f07_{linea}") for linea, _etiqueta in LINEAS_F07},
	}
	for codigo in ANEXOS_VALIDOS:
		for sufijo in ("archivo", "sha256", "filas"):
			campo = f"anexo{codigo}_{sufijo}"
			datos[campo] = periodo.get(campo)
	return datos


def _copiar_adjuntos(periodo: Any, nombre_version: str) -> str:
	"""Adjunta a la versión los archivos que ya guarda el período y devuelve el nombre del acuse."""
	nombre_acuse = ""
	for campo in ("acuse_f07", *(f"anexo{codigo}_archivo" for codigo in ANEXOS_VALIDOS)):
		url = (periodo.get(campo) or "").strip()
		if not url:
			continue
		nombre = frappe.db.get_value(
			"File",
			{"file_url": url, "attached_to_doctype": DOCTYPE_PERIODO, "attached_to_name": periodo.name},
			"name",
		)
		archivo = frappe.get_doc("File", nombre) if nombre else None
		if archivo is None or not archivo.exists_on_disk():
			# No se inventa el archivo: la descarga de esa versión avisará que falta.
			frappe.log_error(
				title=f"KF-14.3b: falta un archivo del F-07 de {periodo.name}"[:140],
				message=f"{campo}: {url}",
			)
			continue
		adjuntar_copia(archivo, DOCTYPE_F07_PRESENTADO, nombre_version, campo)
		if campo == "acuse_f07":
			nombre_acuse = archivo.file_name or ""
	return nombre_acuse


def execute() -> None:
	"""Crea la versión que falte y enlaza ``f07_vigente``; se puede repetir sin duplicar nada.

	No toca ``modified`` de los períodos ni crea versión para los cerrados sin acuse, cuyo F-07 nunca se
	guardó, ni para los declarados con un acuse anterior, que no tienen importes ni anexos guardados.
	"""
	for fila in frappe.get_all(
		DOCTYPE_PERIODO,
		filters={"acuse_f07": ["is", "set"]},
		fields=["name", "estado", "acuse_f07_sha256", "f07_vigente"],
		order_by="company asc, anio asc, mes asc",
		limit_page_length=0,
	):
		existente = ultima_version_f07(fila.name)
		if existente is None:
			if fila.estado != ESTADO_CERRADO or not (fila.acuse_f07_sha256 or "").strip():
				continue
			periodo = frappe.get_doc(DOCTYPE_PERIODO, fila.name)
			datos = datos_version_desde_periodo(periodo)
			datos["acuse_f07_nombre"] = _copiar_adjuntos(periodo, nombre_version_f07(fila.name, 1))
			version = frappe.get_doc(datos)
			version.flags.registro_autorizado = True
			# Quien subió el acuse pudo haberse eliminado; la versión lo conserva igual.
			version.flags.ignore_links = True
			version.insert(ignore_permissions=True)
			vigente = version.name
		else:
			vigente = existente["name"]
		if fila.f07_vigente != vigente:
			frappe.db.set_value(DOCTYPE_PERIODO, fila.name, "f07_vigente", vigente, update_modified=False)
