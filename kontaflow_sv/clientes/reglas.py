"""Reglas puras (sin base de datos) para clientes desde DTE de venta (KF-13.1a)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from typing import Any

from kontaflow_sv.ingesta.dte_venta import TIPO_CCF, TIPO_FE, TIPO_FEX, TIPO_NC, TIPO_ND
from kontaflow_sv.proveedores.reglas import (
	MAX_LARGO_NOMBRE_SUPPLIER,
	_nombres_esperados_proveedor,
	_normalizar_nrc_silencioso,
	_sanear_nombre_frappe,
	normalizar_documento_proveedor,
)

DOCTYPE_CLIENTE = "Customer"
CLAVE_CONSUMIDOR_FINAL = "CONSUMIDOR-FINAL"
NOMBRE_CONSUMIDOR_FINAL = "Consumidor final"
MAX_LARGO_NOMBRE_CUSTOMER = MAX_LARGO_NOMBRE_SUPPLIER

_RE_NO_ALFANUM = re.compile(r"[^A-Za-z0-9]+")

CAMPOS_CLIENTE: dict[str, list[dict[str, Any]]] = {
	DOCTYPE_CLIENTE: [
		{
			"fieldname": "kf_documento_normalizado",
			"label": "Documento normalizado",
			"fieldtype": "Data",
			"read_only": 1,
			"unique": 1,
			"no_copy": 1,
			"insert_after": "kf_distrito",
		},
	],
}


def _texto(valor: Any) -> str:
	if valor is None or not isinstance(valor, str):
		return ""
	return valor.strip()


def normalizar_clave_extranjero(cod_pais: Any, num_documento: Any) -> str | None:
	"""Construye la clave ``EXT-{codPais}-{numDocumento}`` en mayúsculas y solo letras/dígitos."""
	pais = _RE_NO_ALFANUM.sub("", _texto(str(cod_pais) if cod_pais is not None else "")).upper()
	doc = _RE_NO_ALFANUM.sub("", _texto(str(num_documento) if num_documento is not None else "")).upper()
	if not pais or not doc:
		return None
	return f"EXT-{pais}-{doc}"


def clave_emparejamiento_cliente(
	tipo_dte: str,
	receptor: Mapping[str, Any] | None,
) -> tuple[str | None, bool]:
	"""Calcula ``(clave_normalizada, es_consumidor_final)`` para un DTE de venta.

	- ``03``: NIT del receptor (9 o 14 dígitos).
	- ``05`` y ``06``: ``numDocumento`` del receptor (NIT o DUI).
	- ``01``: ``numDocumento`` si ``tipoDocumento`` es ``36`` (NIT) o ``13`` (DUI) y normaliza a 9 o 14
	  dígitos; si no (o sin receptor), ``CONSUMIDOR-FINAL``.
	- ``11``: ``EXT-{codPais}-{numDocumento}`` en mayúsculas y solo letras y dígitos.
	"""
	datos = receptor if isinstance(receptor, Mapping) else {}

	if tipo_dte == TIPO_CCF:
		doc = normalizar_documento_proveedor(datos.get("nit") or datos.get("num_documento"))
		return doc, False

	if tipo_dte in (TIPO_NC, TIPO_ND):
		doc = normalizar_documento_proveedor(datos.get("num_documento") or datos.get("nit"))
		return doc, False

	if tipo_dte == TIPO_FE:
		if _texto(datos.get("tipo_documento")) in ("36", "13"):
			doc = normalizar_documento_proveedor(datos.get("num_documento") or datos.get("nit"))
			if doc:
				return doc, False
		return CLAVE_CONSUMIDOR_FINAL, True

	if tipo_dte == TIPO_FEX:
		clave = normalizar_clave_extranjero(datos.get("cod_pais"), datos.get("num_documento"))
		return clave, False

	return None, False


def extraer_datos_adicionales_receptor(
	dte_original: str | Mapping[str, Any] | None,
) -> dict[str, Any]:
	"""Lee ``codActividad`` y ``direccion`` del ``receptor`` desde ``dte_original``."""
	vacio = {
		"cod_actividad": None,
		"departamento": None,
		"municipio": None,
		"distrito": None,
		"complemento": None,
	}
	if not dte_original:
		return vacio

	if isinstance(dte_original, Mapping):
		raiz: Any = dte_original
	elif isinstance(dte_original, str):
		try:
			raiz = json.loads(dte_original.lstrip("\ufeff"))
		except ValueError, TypeError:
			return vacio
	else:
		return vacio

	if not isinstance(raiz, Mapping):
		return vacio

	dte = raiz["dteJson"] if "dteJson" in raiz and isinstance(raiz.get("dteJson"), Mapping) else raiz
	parte = dte.get("receptor")
	if not isinstance(parte, Mapping):
		return vacio

	direccion = parte.get("direccion")
	if not isinstance(direccion, Mapping):
		direccion = {}

	return {
		"cod_actividad": _texto(parte.get("codActividad")) or None,
		"departamento": _texto(direccion.get("departamento")) or None,
		"municipio": _texto(direccion.get("municipio")) or None,
		"distrito": _texto(direccion.get("distrito")) or None,
		"complemento": _texto(direccion.get("complemento") or parte.get("complemento")) or None,
	}


def resolver_documento_normalizado_cliente(
	documento_actual: Any,
	tax_id: Any,
	buscar_otro_por_documento: Callable[[str], str | None],
) -> tuple[str | None, str | None]:
	"""Calcula ``kf_documento_normalizado`` desde ``tax_id`` en ``Customer.validate``.

	Devuelve ``(documento_normalizado, mensaje_error)``.
	"""
	actual = _texto(documento_actual) or None
	if actual:
		existente = buscar_otro_por_documento(actual)
		if existente:
			return None, (
				f"Ya existe el cliente «{existente}» con el documento {actual}; use ese registro. "
				"Corrija el NIT o el documento del cliente duplicado, o deshabilite uno de los dos, "
				"y vuelva a intentarlo."
			)
		return actual, None

	doc_norm = normalizar_documento_proveedor(tax_id)
	if not doc_norm:
		return None, None

	existente = buscar_otro_por_documento(doc_norm)
	if existente:
		return None, (
			f"Ya existe el cliente «{existente}» con el documento {doc_norm}; use ese registro. "
			"Corrija el NIT o el documento del cliente duplicado, o deshabilite uno de los dos, "
			"y vuelva a intentarlo."
		)
	return doc_norm, None


def advertencias_diferencias_cliente(
	cliente_existente: Mapping[str, Any],
	nombre_dte: str | None,
	nrc_dte: str | None,
	documento_normalizado: str | None = None,
	max_largo: int = MAX_LARGO_NOMBRE_CUSTOMER,
) -> list[str]:
	"""Genera advertencias en «usted» si el nombre o el NRC del DTE difieren del cliente guardado."""
	advertencias: list[str] = []

	nombre_guardado = _texto(cliente_existente.get("customer_name"))
	nombre_nuevo = _texto(nombre_dte)
	doc_norm = documento_normalizado or cliente_existente.get("kf_documento_normalizado")
	if nombre_nuevo and nombre_guardado:
		esperados = _nombres_esperados_proveedor(nombre_nuevo, doc_norm, max_largo=max_largo)
		if _sanear_nombre_frappe(nombre_guardado) not in esperados:
			advertencias.append(
				f"El nombre del cliente en el DTE («{nombre_nuevo}») difiere del guardado "
				f"(«{nombre_guardado}»). Verifique los datos del cliente; no se modificó automáticamente."
			)

	nrc_nuevo = _normalizar_nrc_silencioso(nrc_dte)
	nrc_guardado = _normalizar_nrc_silencioso(cliente_existente.get("kf_nrc"))
	if nrc_nuevo and nrc_guardado != nrc_nuevo:
		if nrc_guardado:
			advertencias.append(
				f"El NRC del cliente en el DTE ({nrc_nuevo}) difiere del guardado ({nrc_guardado}). "
				"Verifique los datos del cliente; no se modificó automáticamente."
			)
		else:
			advertencias.append(
				f"El DTE indica el NRC {nrc_nuevo}, pero el cliente no tiene NRC guardado. "
				"Verifique los datos del cliente; no se modificó automáticamente."
			)

	return advertencias
