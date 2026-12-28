"""Ingesta por lote de archivos JSON de DTE de compra o venta (hasta 10 archivos por petición)."""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Callable

import frappe
from frappe import _

from kontaflow_sv.ingesta.dte_compra import DTEInvalido
from kontaflow_sv.ingesta.servicio import DOCTYPE, _tiene_acceso, ingestar_dte_compra
from kontaflow_sv.ingesta.servicio_venta import DOCTYPE as DOCTYPE_VENTA
from kontaflow_sv.ingesta.servicio_venta import ingestar_dte_venta
from kontaflow_sv.usuarios.espacio import verificar_empresa_trabajo
from kontaflow_sv.util_lote import limpiar_message_log
from kontaflow_sv.util_lote import texto_plano as _texto_plano

DOCTYPE_PERIODO = "KontaFlow Periodo"
MAX_ARCHIVOS_POR_TANDA = 10

MOTIVO_EXTENSION_INVALIDA = "Solo se admiten archivos con extensión .json."
MOTIVO_ERROR_INESPERADO = "Error inesperado al procesar el archivo; quedó registrado para revisión."


def _limpiar_message_log(indice_inicial: int) -> None:
	"""Elimina los mensajes agregados a ``frappe.local.message_log`` durante un archivo fallido."""
	limpiar_message_log(indice_inicial, frappe)


def _validar_y_decodificar_lote(archivos: list | str) -> list[tuple[str, bytes]]:
	"""Valida la estructura de la petición y decodifica los bytes originales de cada archivo."""
	if isinstance(archivos, str):
		try:
			archivos = json.loads(archivos)
		except json.JSONDecodeError:
			frappe.throw(_("La lista de archivos no es válida."), title=_("Lote inválido"))

	if not isinstance(archivos, list):
		frappe.throw(_("Debe enviar una lista de archivos."), title=_("Lote inválido"))

	if len(archivos) > MAX_ARCHIVOS_POR_TANDA:
		frappe.throw(
			_("Cada envío admite hasta {0} archivos.").format(MAX_ARCHIVOS_POR_TANDA),
			title=_("Lote inválido"),
		)

	decodificados: list[tuple[str, bytes]] = []
	for idx, elemento in enumerate(archivos, start=1):
		if not isinstance(elemento, dict):
			frappe.throw(
				_("El elemento {0} del lote no tiene un formato válido.").format(idx),
				title=_("Lote inválido"),
			)

		nombre = elemento.get("nombre")
		if not isinstance(nombre, str) or not nombre.strip():
			frappe.throw(
				_("El archivo {0} del lote no indica su nombre.").format(idx),
				title=_("Lote inválido"),
			)
		nombre_limpio = nombre.strip()

		contenido_b64 = elemento.get("contenido_base64")
		if not isinstance(contenido_b64, str):
			frappe.throw(
				_("El archivo «{0}» no incluye su contenido.").format(nombre_limpio),
				title=_("Lote inválido"),
			)

		try:
			contenido = base64.b64decode(contenido_b64, validate=True)
		except binascii.Error, ValueError:
			frappe.throw(
				_("El contenido del archivo «{0}» no tiene un formato base64 válido.").format(nombre_limpio),
				title=_("Lote inválido"),
			)

		decodificados.append((nombre_limpio, contenido))

	return decodificados


def _leer_detalle_dte(nombre_dte: str, cache_periodos: dict[str, str | None], doctype: str = DOCTYPE) -> dict:
	campos = [
		"name",
		"codigo_generacion",
		"tipo_dte",
		"fecha_emision",
		"periodo",
		"fuera_de_periodo",
		"advertencias",
	]
	registro = frappe.db.get_value(doctype, nombre_dte, campos, as_dict=True) or {}
	periodo = registro.get("periodo")
	periodo_titulo = None
	if periodo:
		if periodo not in cache_periodos:
			cache_periodos[periodo] = frappe.db.get_value(DOCTYPE_PERIODO, periodo, "titulo")
		periodo_titulo = cache_periodos[periodo]

	advertencias_raw = registro.get("advertencias") or ""
	advertencias = [linea.strip() for linea in str(advertencias_raw).splitlines() if linea.strip()]
	fecha_emision = registro.get("fecha_emision")

	return {
		"dte": registro.get("name") or nombre_dte,
		"codigo_generacion": registro.get("codigo_generacion"),
		"tipo_dte": registro.get("tipo_dte"),
		"fecha_emision": str(fecha_emision) if fecha_emision else None,
		"periodo": periodo,
		"periodo_titulo": periodo_titulo,
		"fuera_de_periodo": bool(registro.get("fuera_de_periodo")),
		"advertencias": advertencias,
	}


def _resultado_exitoso(nombre: str, res_ingesta: dict, detalle: dict) -> dict:
	return {
		"nombre": nombre,
		"resultado": res_ingesta["resultado"],
		"motivo": None,
		"dte": detalle.get("dte") or res_ingesta.get("name"),
		"codigo_generacion": detalle.get("codigo_generacion") or res_ingesta.get("codigo_generacion"),
		"tipo_dte": detalle.get("tipo_dte"),
		"fecha_emision": detalle.get("fecha_emision"),
		"periodo": detalle.get("periodo"),
		"periodo_titulo": detalle.get("periodo_titulo"),
		"fuera_de_periodo": bool(detalle.get("fuera_de_periodo")),
		"advertencias": list(detalle.get("advertencias") or []),
	}


def _resultado_rechazado(nombre: str, motivo: str) -> dict:
	return {
		"nombre": nombre,
		"resultado": "rechazado",
		"motivo": motivo,
		"dte": None,
		"codigo_generacion": None,
		"tipo_dte": None,
		"fecha_emision": None,
		"periodo": None,
		"periodo_titulo": None,
		"fuera_de_periodo": False,
		"advertencias": [],
	}


def ingestar_lote_dte(
	company: str,
	archivos: list | str,
	*,
	doctype: str,
	funcion_ingesta: Callable[[str, bytes], dict],
) -> list[dict]:
	"""Procesa hasta 10 archivos JSON de DTE, cada uno en su propia transacción."""
	if not company or not isinstance(company, str):
		frappe.throw(_("Indique la empresa."), title=_("DTE inválido"))
	if not _tiene_acceso(company):
		frappe.throw(_("No tiene acceso a la empresa indicada."), frappe.PermissionError)
	verificar_empresa_trabajo(company, pantalla=True)
	frappe.has_permission(doctype, "create", throw=True)

	lote = _validar_y_decodificar_lote(archivos)
	cache_periodos: dict[str, str | None] = {}
	resultados: list[dict] = []

	for nombre, contenido in lote:
		if not nombre.lower().endswith(".json"):
			resultados.append(_resultado_rechazado(nombre, MOTIVO_EXTENSION_INVALIDA))
			continue

		local = getattr(frappe, "local", None)
		log_actual = getattr(local, "message_log", None)
		mensajes_antes = len(log_actual) if isinstance(log_actual, list) else 0

		try:
			res_ingesta = funcion_ingesta(company, contenido)
			detalle = _leer_detalle_dte(res_ingesta["name"], cache_periodos, doctype=doctype)
			frappe.db.commit()
		except frappe.PermissionError:
			frappe.db.rollback()
			raise
		except (frappe.ValidationError, frappe.DuplicateEntryError, DTEInvalido) as exc:
			frappe.db.rollback()
			_limpiar_message_log(mensajes_antes)
			resultados.append(_resultado_rechazado(nombre, _texto_plano(exc)))
		except Exception:
			frappe.db.rollback()
			_limpiar_message_log(mensajes_antes)
			frappe.log_error(
				title=f"Error inesperado al ingestar DTE ({nombre})"[:140],
				message=frappe.get_traceback(),
			)
			frappe.db.commit()
			resultados.append(_resultado_rechazado(nombre, MOTIVO_ERROR_INESPERADO))
		else:
			resultados.append(_resultado_exitoso(nombre, res_ingesta, detalle))

	return resultados


def ingestar_lote_dte_compra(company: str, archivos: list | str) -> list[dict]:
	"""Procesa hasta 10 archivos JSON de DTE de compra, cada uno en su propia transacción."""
	return ingestar_lote_dte(
		company,
		archivos,
		doctype=DOCTYPE,
		funcion_ingesta=ingestar_dte_compra,
	)


def ingestar_lote_dte_venta(company: str, archivos: list | str) -> list[dict]:
	"""Procesa hasta 10 archivos JSON de DTE de venta, cada uno en su propia transacción."""
	return ingestar_lote_dte(
		company,
		archivos,
		doctype=DOCTYPE_VENTA,
		funcion_ingesta=ingestar_dte_venta,
	)
