"""Reglas puras (sin base de datos) para proveedores desde DTE y cuentas de gasto por empresa (KF-09)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from kontaflow_sv.catalogos.nombres import nombre_registro_catalogo
from kontaflow_sv.clasificacion.reglas import validar_clasificacion
from kontaflow_sv.configuracion.campos_fiscales import (
	CATALOGO_ACTIVIDAD_ECONOMICA,
	CATALOGO_DEPARTAMENTO,
	CATALOGO_DISTRITO,
	CATALOGO_MUNICIPIO,
	CATALOGO_TIPO_DOCUMENTO,
	CODIGO_TIPO_DOC_DUI,
	CODIGO_TIPO_DOC_NIT,
	ErrorValidacionFiscal,
	normalizar_nrc,
)
from kontaflow_sv.ingesta.dte_compra import TIPO_FSE

DOCTYPE_PROVEEDOR = "Supplier"
DOCTYPE_PROVEEDOR_CUENTA = "KontaFlow Proveedor Cuenta"

MAX_LARGO_NOMBRE_SUPPLIER = 140
MAX_LARGO_ADDRESS_LINE1 = 240
MAX_LARGO_CITY = 140

CAMPOS_PROVEEDOR: dict[str, list[dict[str, Any]]] = {
	DOCTYPE_PROVEEDOR: [
		{
			"fieldname": "kf_documento_normalizado",
			"label": "Documento normalizado",
			"fieldtype": "Data",
			"read_only": 1,
			"unique": 1,
			"no_copy": 1,
			# Ancla propia al final de la pestaña fiscal: «kf_nrc» ya cuelga de «kf_tipo_documento» y dos
			# campos con la misma ancla quedan en un orden que Frappe no garantiza.
			"insert_after": "kf_distrito",
		},
		{
			"fieldname": "kf_seccion_cuentas_gasto",
			"label": "Cuentas y clasificación por empresa (KontaFlow)",
			"fieldtype": "Section Break",
			"insert_after": "accounts",
		},
		{
			"fieldname": "kf_cuentas_gasto",
			"label": "Cuenta de gasto y clasificación por empresa",
			"fieldtype": "Table",
			"options": DOCTYPE_PROVEEDOR_CUENTA,
			"insert_after": "kf_seccion_cuentas_gasto",
		},
	],
}

# Solo dígitos ASCII: 9 (DUI) o 14 (NIT).
_RE_SEPARADORES_DOC = re.compile(r"[\s-]+")
_RE_DOC_NORMALIZADO = re.compile(r"^(?:[0-9]{9}|[0-9]{14})$")

MENSAJE_FALTA_GASTOS_POR_CLASIFICAR = (
	"Falta configurar la cuenta «Gastos por clasificar» en el alta de la empresa. "
	"Asígnela para poder proponer la partida."
)


def _texto(valor: Any) -> str:
	if valor is None or not isinstance(valor, str):
		return ""
	return valor.strip()


def normalizar_documento_proveedor(valor: Any) -> str | None:
	"""Extrae los 9 (DUI) o 14 (NIT) dígitos ASCII del documento; devuelve ``None`` si no es válido.

	Solo admite dígitos ASCII con guiones o espacios opcionales; cualquier letra o longitud
	distinta de 9 o 14 devuelve ``None``.
	"""
	if valor is None:
		return None
	crudo = str(valor).strip()
	if not crudo:
		return None
	limpio = _RE_SEPARADORES_DOC.sub("", crudo)
	if not _RE_DOC_NORMALIZADO.fullmatch(limpio):
		return None
	return limpio


def tipo_documento_desde_dte(
	tipo_documento_dte: str | None,
	documento_normalizado: str | None,
) -> str | None:
	"""Determina el código CAT-022 (``"36"`` NIT o ``"13"`` DUI) del proveedor."""
	tipo = _texto(tipo_documento_dte)
	if tipo in (CODIGO_TIPO_DOC_DUI, CODIGO_TIPO_DOC_NIT):
		return tipo
	if not documento_normalizado:
		return None
	if len(documento_normalizado) == 14:
		return CODIGO_TIPO_DOC_NIT
	if len(documento_normalizado) == 9:
		return CODIGO_TIPO_DOC_DUI
	return None


def extraer_datos_adicionales_dte(
	dte_original: str | Mapping[str, Any] | None, tipo_dte: str
) -> dict[str, Any]:
	"""Lee ``codActividad`` y ``direccion`` del proveedor desde ``dte_original``.

	En el DTE 14 (FSE) el proveedor está en ``receptor``; en 03, 05 y 06 está en ``emisor``.
	Desenvuelve el sobre ``dteJson`` si el documento vino envuelto.
	"""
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

	if "dteJson" in raiz and isinstance(raiz.get("dteJson"), Mapping):
		dte = raiz["dteJson"]
	else:
		dte = raiz

	clave_parte = "receptor" if tipo_dte == TIPO_FSE else "emisor"
	parte = dte.get(clave_parte)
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
		"complemento": _texto(direccion.get("complemento")) or None,
	}


def _registro_activo(registro: Mapping[str, Any] | None, catalogo_esperado: str) -> bool:
	if not registro:
		return False
	catalogo_real = str(registro.get("catalogo") or "").strip()
	if catalogo_real != catalogo_esperado:
		return False
	return bool(int(bool(registro.get("activo"))))


def resolver_catalogos_proveedor(
	datos_adicionales: Mapping[str, Any],
	tipo_documento: str | None,
	buscar_catalogo: Callable[[str], Mapping[str, Any] | None],
) -> dict[str, str | None]:
	"""Valida contra el catálogo los códigos fiscales y de dirección del proveedor.

	Cada campo se asigna solo si existe y está activo en ``KontaFlow Catalogo Hacienda``.
	``kf_municipio`` y ``kf_distrito`` exigen además que ``kf_departamento`` sea válido y coherente
	con ellos (los CCF v3 pueden traer códigos anteriores a la reforma: se dejan vacíos).
	"""
	resultado: dict[str, str | None] = {
		"kf_tipo_documento": None,
		"kf_actividad_economica": None,
		"kf_departamento": None,
		"kf_municipio": None,
		"kf_distrito": None,
		"nombre_departamento": None,
		"nombre_municipio": None,
	}

	if tipo_documento in (CODIGO_TIPO_DOC_DUI, CODIGO_TIPO_DOC_NIT):
		nombre_tipo = nombre_registro_catalogo(CATALOGO_TIPO_DOCUMENTO, tipo_documento)
		if _registro_activo(buscar_catalogo(nombre_tipo), CATALOGO_TIPO_DOCUMENTO):
			resultado["kf_tipo_documento"] = nombre_tipo

	cod_actividad = _texto(datos_adicionales.get("cod_actividad"))
	if cod_actividad:
		nombre_act = nombre_registro_catalogo(CATALOGO_ACTIVIDAD_ECONOMICA, cod_actividad)
		if _registro_activo(buscar_catalogo(nombre_act), CATALOGO_ACTIVIDAD_ECONOMICA):
			resultado["kf_actividad_economica"] = nombre_act

	cod_depto = _texto(datos_adicionales.get("departamento"))
	if not cod_depto:
		return resultado

	nombre_depto = nombre_registro_catalogo(CATALOGO_DEPARTAMENTO, cod_depto)
	reg_depto = buscar_catalogo(nombre_depto)
	if not _registro_activo(reg_depto, CATALOGO_DEPARTAMENTO):
		return resultado

	codigo_depto_real = str(reg_depto.get("codigo") or cod_depto).strip()
	resultado["kf_departamento"] = nombre_depto
	resultado["nombre_departamento"] = _texto(reg_depto.get("descripcion")) or None

	cod_muni = _texto(datos_adicionales.get("municipio"))
	if cod_muni:
		es_extranjero = codigo_depto_real == "00" and cod_muni == "00"
		nombre_muni = nombre_registro_catalogo(
			CATALOGO_MUNICIPIO, cod_muni, "" if es_extranjero else codigo_depto_real
		)
		reg_muni = buscar_catalogo(nombre_muni)
		if _registro_activo(reg_muni, CATALOGO_MUNICIPIO):
			depto_muni = str(reg_muni.get("departamento") or "").strip()
			coherente = (es_extranjero and not depto_muni) or (
				not es_extranjero and depto_muni == codigo_depto_real
			)
			if coherente:
				resultado["kf_municipio"] = nombre_muni
				resultado["nombre_municipio"] = _texto(reg_muni.get("descripcion")) or None

	cod_distrito = _texto(datos_adicionales.get("distrito"))
	if cod_distrito:
		es_extranjero = codigo_depto_real == "00" and cod_distrito == "00"
		nombre_dist = nombre_registro_catalogo(
			CATALOGO_DISTRITO, cod_distrito, "" if es_extranjero else codigo_depto_real
		)
		reg_dist = buscar_catalogo(nombre_dist)
		if _registro_activo(reg_dist, CATALOGO_DISTRITO):
			depto_dist = str(reg_dist.get("departamento") or "").strip()
			coherente = (es_extranjero and not depto_dist) or (
				not es_extranjero and depto_dist == codigo_depto_real
			)
			if coherente:
				resultado["kf_distrito"] = nombre_dist

	return resultado


def recortar_complemento(complemento: str | None, max_largo: int = MAX_LARGO_ADDRESS_LINE1) -> str | None:
	"""Recorta el complemento de dirección al largo admitido por ``Address.address_line1``."""
	limpio = _texto(complemento)
	if not limpio:
		return None
	return limpio[:max_largo].strip() or None


def nombre_proveedor_disponible(
	nombre_dte: str,
	documento_normalizado: str,
	existe_nombre: Callable[[str], bool],
	max_largo: int = MAX_LARGO_NOMBRE_SUPPLIER,
) -> str:
	"""Devuelve el nombre del proveedor nuevo; si ya existe otro con ese nombre, agrega ``(<documento>)``."""
	base = _texto(nombre_dte) or documento_normalizado
	candidato = base[:max_largo].strip()
	if not existe_nombre(candidato):
		return candidato
	sufijo = f" ({documento_normalizado})"
	largo_base = max(1, max_largo - len(sufijo))
	return f"{base[:largo_base].rstrip()}{sufijo}"


def _normalizar_nrc_silencioso(valor: Any) -> str:
	if valor is None:
		return ""
	crudo = str(valor).strip()
	if not crudo:
		return ""
	try:
		return normalizar_nrc(crudo)
	except ErrorValidacionFiscal:
		return re.sub(r"[\s-]+", "", crudo)


def _sanear_nombre_frappe(valor: str) -> str:
	"""Aplica el mismo saneamiento que ``Document._sanitize_content`` (``frappe/model/document.py``)
	sobre campos ``Data``: ``frappe.utils.html_utils.sanitize_html(valor, linkify=False)`` cuando
	el texto contiene ``<`` o ``>``.
	"""
	texto = _texto(valor)
	if not texto or ("<" not in texto and ">" not in texto):
		return texto
	from frappe.utils.html_utils import sanitize_html

	return _texto(sanitize_html(texto, linkify=False))


def _nombres_esperados_proveedor(
	nombre_dte: str,
	documento_normalizado: str | None = None,
	max_largo: int = MAX_LARGO_NOMBRE_SUPPLIER,
) -> set[str]:
	"""Devuelve los ``supplier_name`` (saneados) que la creación habría guardado para ``nombre_dte``."""
	base = _texto(nombre_dte)
	if not base:
		return set()
	recortado = base[:max_largo].strip()
	esperados = {_sanear_nombre_frappe(recortado)}
	doc_norm = normalizar_documento_proveedor(documento_normalizado)
	if doc_norm:
		sufijo = f" ({doc_norm})"
		largo_base = max(1, max_largo - len(sufijo))
		con_sufijo = f"{base[:largo_base].rstrip()}{sufijo}"
		esperados.add(_sanear_nombre_frappe(con_sufijo))
	return {nombre for nombre in esperados if nombre}


def resolver_documento_normalizado_manual(
	documento_actual: Any,
	tax_id: Any,
	buscar_otro_por_documento: Callable[[str], str | None],
) -> tuple[str | None, str | None]:
	"""Calcula ``kf_documento_normalizado`` desde ``tax_id`` cuando está vacío en ``Supplier.validate``.

	Devuelve ``(documento_normalizado, mensaje_error)``:
	- si ``documento_actual`` ya tiene valor, se conserva sin error;
	- si está vacío y ``tax_id`` no normaliza a 9 o 14 dígitos, queda vacío (``None``) sin error;
	- si normaliza y otro proveedor ya usa ese valor, devuelve error en «usted» nombrando al existente.
	"""
	actual = _texto(documento_actual) or None
	if actual:
		return actual, None

	doc_norm = normalizar_documento_proveedor(tax_id)
	if not doc_norm:
		return None, None

	existente = buscar_otro_por_documento(doc_norm)
	if existente:
		return None, (
			f"Ya existe el proveedor «{existente}» con el documento {doc_norm}; use ese registro. "
			"Corrija el NIT o el documento del proveedor duplicado, o deshabilite uno de los dos, "
			"y vuelva a intentarlo."
		)
	return doc_norm, None


def proveedores_pendientes_con_documento(
	proveedores: Iterable[Mapping[str, Any]],
	documento_normalizado: str,
) -> list[str]:
	"""Filtra proveedores sin ``kf_documento_normalizado`` cuyo ``tax_id`` normaliza a ``documento_normalizado``."""
	coinciden: list[str] = []
	for fila in proveedores or ():
		if _texto(fila.get("kf_documento_normalizado")):
			continue
		if normalizar_documento_proveedor(fila.get("tax_id")) == documento_normalizado:
			nombre = _texto(fila.get("name"))
			if nombre:
				coinciden.append(nombre)
	return coinciden


def mensaje_proveedores_sin_depurar(documento_normalizado: str, nombres: Iterable[str]) -> str:
	"""Advertencia en «usted» cuando existen proveedores sin depurar para el mismo documento."""
	lista = [nombre for nombre in nombres if nombre]
	detalle = ", ".join(lista)
	if len(lista) == 1:
		return (
			f"Hay 1 proveedor con el documento {documento_normalizado} sin depurar ({detalle}). "
			"Depúrelo para enlazar este DTE."
		)
	return (
		f"Hay {len(lista)} proveedores con el documento {documento_normalizado} sin depurar "
		f"({detalle}). Depúrelos para enlazar este DTE."
	)


def advertencias_diferencias_proveedor(
	proveedor_existente: Mapping[str, Any],
	nombre_dte: str | None,
	nrc_dte: str | None,
	documento_normalizado: str | None = None,
	max_largo: int = MAX_LARGO_NOMBRE_SUPPLIER,
) -> list[str]:
	"""Genera advertencias en «usted» si el nombre o el NRC del DTE difieren del proveedor guardado."""
	advertencias: list[str] = []

	nombre_guardado = _texto(proveedor_existente.get("supplier_name"))
	nombre_nuevo = _texto(nombre_dte)
	doc_norm = documento_normalizado or proveedor_existente.get("kf_documento_normalizado")
	if nombre_nuevo and nombre_guardado:
		esperados = _nombres_esperados_proveedor(nombre_nuevo, doc_norm, max_largo=max_largo)
		if _sanear_nombre_frappe(nombre_guardado) not in esperados:
			advertencias.append(
				f"El nombre del proveedor en el DTE («{nombre_nuevo}») difiere del guardado "
				f"(«{nombre_guardado}»). Verifique los datos del proveedor; no se modificó automáticamente."
			)

	nrc_nuevo = _normalizar_nrc_silencioso(nrc_dte)
	nrc_guardado = _normalizar_nrc_silencioso(proveedor_existente.get("kf_nrc"))
	if nrc_nuevo and nrc_guardado != nrc_nuevo:
		if nrc_guardado:
			advertencias.append(
				f"El NRC del proveedor en el DTE ({nrc_nuevo}) difiere del guardado ({nrc_guardado}). "
				"Verifique los datos del proveedor; no se modificó automáticamente."
			)
		else:
			advertencias.append(
				f"El DTE indica el NRC {nrc_nuevo}, pero el proveedor no tiene NRC guardado. "
				"Verifique los datos del proveedor; no se modificó automáticamente."
			)

	return advertencias


def validar_cuentas_gasto_proveedor(
	filas: Iterable[Mapping[str, Any]],
	buscar_cuenta: Callable[[str], Mapping[str, Any] | None],
) -> list[str]:
	"""Valida las filas de ``kf_cuentas_gasto`` del proveedor sin depender de la base de datos.

	Reglas:
	- una sola fila por empresa;
	- la cuenta existe, pertenece a esa empresa, no es de grupo, está habilitada y es de Gastos.
	"""
	errores: list[str] = []
	empresas_vistas: set[str] = set()

	for indice, fila in enumerate(filas or (), start=1):
		empresa = _texto(fila.get("company"))
		cuenta_nombre = _texto(fila.get("cuenta_gasto"))
		tipo_operacion = _texto(fila.get("tipo_operacion"))
		clasificacion = _texto(fila.get("clasificacion"))
		sector = _texto(fila.get("sector"))
		tipo_costo_gasto = _texto(fila.get("tipo_costo_gasto"))
		tiene_clasificacion = any((tipo_operacion, clasificacion, sector, tipo_costo_gasto))

		if not empresa:
			errores.append(f"Fila {indice} de cuentas por empresa: indique la empresa.")
			continue
		if empresa in empresas_vistas:
			errores.append(
				f"La empresa «{empresa}» tiene más de una cuenta de gasto asignada. "
				"Deje una sola fila por empresa."
			)
			continue
		empresas_vistas.add(empresa)

		if not cuenta_nombre and not tiene_clasificacion:
			errores.append(
				f"La fila de «{empresa}» no tiene cuenta de gasto ni clasificación; complete una o elimine la fila."
			)
			continue

		if cuenta_nombre:
			cuenta = buscar_cuenta(cuenta_nombre)
			if cuenta is None:
				errores.append(f"La cuenta «{cuenta_nombre}» indicada para «{empresa}» no existe.")
			else:
				empresa_cuenta = _texto(cuenta.get("company"))
				if empresa_cuenta != empresa:
					errores.append(
						f"La cuenta «{cuenta_nombre}» pertenece a la empresa «{empresa_cuenta or '(sin empresa)'}», "
						f"no a «{empresa}». Seleccione una cuenta de esa empresa."
					)

				if int(bool(cuenta.get("is_group"))):
					errores.append(
						f"La cuenta «{cuenta_nombre}» es de grupo; seleccione una cuenta de detalle para «{empresa}»."
					)

				if int(bool(cuenta.get("disabled"))):
					errores.append(
						f"La cuenta «{cuenta_nombre}» está deshabilitada; seleccione una cuenta activa para «{empresa}»."
					)

				tipo_raiz = _texto(cuenta.get("root_type"))
				if tipo_raiz != "Expense":
					errores.append(
						f"La cuenta «{cuenta_nombre}» debe ser de tipo Gastos para usarse como cuenta de gasto "
						f"en «{empresa}»."
					)

		if tiene_clasificacion:
			for err_clasif in validar_clasificacion(tipo_operacion, clasificacion, sector, tipo_costo_gasto):
				errores.append(f"«{empresa}»: {err_clasif}")

	return errores


def resolver_cuenta_gasto_proveedor(
	cuenta_proveedor: str | None,
	cuenta_por_clasificar: str | None,
) -> dict[str, Any]:
	"""Resuelve la cuenta de gasto por defecto para un proveedor en una empresa."""
	propia = _texto(cuenta_proveedor)
	if propia:
		return {"cuenta": propia, "origen": "proveedor"}

	respaldo = _texto(cuenta_por_clasificar)
	if respaldo:
		return {"cuenta": respaldo, "origen": "por_clasificar"}

	return {
		"cuenta": None,
		"origen": None,
		"mensaje": MENSAJE_FALTA_GASTOS_POR_CLASIFICAR,
	}
