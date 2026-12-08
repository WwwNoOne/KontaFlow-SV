"""Campos fiscales de El Salvador en Company, Supplier y Customer, y su validación.

Los campos se crean por código mediante ``create_custom_fields`` en ``after_install`` y
``after_migrate`` (idempotente), enlazados al DocType ``KontaFlow Catalogo Hacienda``.
El número de NIT o DUI sigue viviendo en el campo estándar ``tax_id`` de ERPNext.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from typing import Any

from kontaflow_sv.configuracion.formatos_sv import PATRON_NRC, es_dui_valido, es_nit_valido

DOCTYPE_CATALOGO = "KontaFlow Catalogo Hacienda"
DOCTYPES_FISCALES: tuple[str, ...] = ("Company", "Supplier", "Customer")

# Pendiente de confirmación final por el auditor; mantener en constante única.
OPCIONES_TIPO_CONTRIBUYENTE: tuple[str, ...] = (
	"",
	"Gran contribuyente",
	"Mediano contribuyente",
	"Otro contribuyente",
)

CATALOGO_TIPO_DOCUMENTO = "CAT-022"
CATALOGO_ACTIVIDAD_ECONOMICA = "CAT-019"
CATALOGO_DEPARTAMENTO = "CAT-012"
CATALOGO_MUNICIPIO = "CAT-013"
CATALOGO_DISTRITO = "CAT-008"

CODIGO_TIPO_DOC_DUI = "13"
CODIGO_TIPO_DOC_NIT = "36"

CAMPOS_ENLACE_CATALOGO: dict[str, tuple[str, str]] = {
	"kf_tipo_documento": (CATALOGO_TIPO_DOCUMENTO, "Tipo de documento de identificación"),
	"kf_actividad_economica": (CATALOGO_ACTIVIDAD_ECONOMICA, "Actividad económica"),
	"kf_departamento": (CATALOGO_DEPARTAMENTO, "Departamento"),
	"kf_municipio": (CATALOGO_MUNICIPIO, "Municipio"),
	"kf_distrito": (CATALOGO_DISTRITO, "Distrito"),
}

_CAMPOS_KF: tuple[str, ...] = (
	"kf_tipo_documento",
	"kf_nrc",
	"kf_actividad_economica",
	"kf_tipo_contribuyente",
	"kf_departamento",
	"kf_municipio",
	"kf_distrito",
)

# Ubicación de «Datos fiscales SV» en cada DocType estándar:
# - Company: Section Break colapsable al final de la primera sección de la pestaña Detalles
#   (donde está tax_id), tras reporting_currency y antes de section_break_soma.
# - Supplier y Customer: Tab Break propio inmediatamente tras la pestaña Impuesto (tax_tab).
#   Un Section Break tras el último campo de tax_tab saltaría el Tab Break de items_tab en
#   Meta.sort_fields() y terminaría dentro de Productos; un Tab Break se inserta justo antes
#   del siguiente Tab Break.
_CABECERA_FISCAL: dict[str, dict[str, Any]] = {
	"Company": {
		"fieldname": "kf_seccion_fiscal",
		"label": "Datos fiscales SV",
		"fieldtype": "Section Break",
		"collapsible": 1,
		"insert_after": "reporting_currency",
	},
	"Supplier": {
		"fieldname": "kf_pestana_fiscal",
		"label": "Datos fiscales SV",
		"fieldtype": "Tab Break",
		"insert_after": "tax_withholding_group",
	},
	"Customer": {
		"fieldname": "kf_pestana_fiscal",
		"label": "Datos fiscales SV",
		"fieldtype": "Tab Break",
		"insert_after": "tax_withholding_category",
	},
}

# En KontaFlow Catalogo Hacienda, el campo ``departamento`` de CAT-013 y CAT-008 guarda el código
# de dos dígitos (p. ej. ``06``), o vacío para ``CAT-013-00`` / ``CAT-008-00`` (extranjeros),
# mientras que el enlace ``kf_departamento`` guarda el nombre del registro (``CAT-012-06`` o
# ``CAT-012-00``).
CODIGO_DEPARTAMENTO_EXTRANJERO = f"{CATALOGO_DEPARTAMENTO}-00"
PREFIJO_REGISTRO_DEPARTAMENTO = f"{CATALOGO_DEPARTAMENTO}-"
_EVAL_DEPARTAMENTO_DEPENDIENTE = (
	f"eval:doc.kf_departamento === '{CODIGO_DEPARTAMENTO_EXTRANJERO}' "
	f"? '' : (doc.kf_departamento || '').replace(/^{PREFIJO_REGISTRO_DEPARTAMENTO}/, '')"
)


def _filtros_json(filtros: list[list[Any]]) -> str:
	return json.dumps(filtros, ensure_ascii=False)


def _definicion_campos_para(doctype: str) -> list[dict[str, Any]]:
	cabecera = dict(_CABECERA_FISCAL[doctype])
	return [
		cabecera,
		{
			"fieldname": "kf_tipo_documento",
			"label": "Tipo de documento de identificación",
			"fieldtype": "Link",
			"options": DOCTYPE_CATALOGO,
			"insert_after": cabecera["fieldname"],
			"link_filters": _filtros_json(
				[
					[DOCTYPE_CATALOGO, "catalogo", "=", CATALOGO_TIPO_DOCUMENTO],
					[DOCTYPE_CATALOGO, "activo", "=", 1],
				]
			),
		},
		{
			"fieldname": "kf_nrc",
			"label": "NRC",
			"fieldtype": "Data",
			"insert_after": "kf_tipo_documento",
		},
		{
			"fieldname": "kf_actividad_economica",
			"label": "Actividad económica",
			"fieldtype": "Link",
			"options": DOCTYPE_CATALOGO,
			"insert_after": "kf_nrc",
			"link_filters": _filtros_json(
				[
					[DOCTYPE_CATALOGO, "catalogo", "=", CATALOGO_ACTIVIDAD_ECONOMICA],
					[DOCTYPE_CATALOGO, "activo", "=", 1],
				]
			),
		},
		{
			"fieldname": "kf_tipo_contribuyente",
			"label": "Tipo de contribuyente",
			"fieldtype": "Select",
			"options": "\n".join(OPCIONES_TIPO_CONTRIBUYENTE),
			"insert_after": "kf_actividad_economica",
		},
		{
			"fieldname": "kf_departamento",
			"label": "Departamento",
			"fieldtype": "Link",
			"options": DOCTYPE_CATALOGO,
			"insert_after": "kf_tipo_contribuyente",
			"link_filters": _filtros_json(
				[
					[DOCTYPE_CATALOGO, "catalogo", "=", CATALOGO_DEPARTAMENTO],
					[DOCTYPE_CATALOGO, "activo", "=", 1],
				]
			),
		},
		{
			"fieldname": "kf_municipio",
			"label": "Municipio",
			"fieldtype": "Link",
			"options": DOCTYPE_CATALOGO,
			"insert_after": "kf_departamento",
			"depends_on": "kf_departamento",
			"link_filters": _filtros_json(
				[
					[DOCTYPE_CATALOGO, "catalogo", "=", CATALOGO_MUNICIPIO],
					[DOCTYPE_CATALOGO, "activo", "=", 1],
					[DOCTYPE_CATALOGO, "departamento", "=", _EVAL_DEPARTAMENTO_DEPENDIENTE],
				]
			),
		},
		{
			"fieldname": "kf_distrito",
			"label": "Distrito",
			"fieldtype": "Link",
			"options": DOCTYPE_CATALOGO,
			"insert_after": "kf_municipio",
			"depends_on": "kf_departamento",
			"link_filters": _filtros_json(
				[
					[DOCTYPE_CATALOGO, "catalogo", "=", CATALOGO_DISTRITO],
					[DOCTYPE_CATALOGO, "activo", "=", 1],
					[DOCTYPE_CATALOGO, "departamento", "=", _EVAL_DEPARTAMENTO_DEPENDIENTE],
				]
			),
		},
	]


CAMPOS_FISCALES: dict[str, list[dict[str, Any]]] = {
	doctype: _definicion_campos_para(doctype) for doctype in DOCTYPES_FISCALES
}


def listar_definicion_campos_fiscales() -> list[dict[str, Any]]:
	"""Devuelve la definición de los campos fiscales SV (tipo, opciones, catálogo y filtros).

	Permite que la interfaz arme el diálogo «Nueva empresa» desde ``campos_fiscales.py``
	sin repetir códigos de catálogo, opciones ni reglas de filtrado en el JS.
	"""
	salida: list[dict[str, Any]] = []
	for definicion in CAMPOS_FISCALES["Company"]:
		fieldname = definicion["fieldname"]
		if fieldname not in _CAMPOS_KF:
			continue

		fieldtype = definicion["fieldtype"]
		catalogo = CAMPOS_ENLACE_CATALOGO[fieldname][0] if fieldname in CAMPOS_ENLACE_CATALOGO else None

		if fieldtype == "Select":
			options: Any = list(OPCIONES_TIPO_CONTRIBUYENTE)
		elif fieldtype == "Link":
			options = definicion["options"]
		else:
			options = None

		filtros: dict[str, Any] | None = None
		filtro_dependiente: dict[str, Any] | None = None
		if "link_filters" in definicion:
			filtros = {}
			for _dt, campo_filtro, _op, valor in json.loads(definicion["link_filters"]):
				if isinstance(valor, str) and valor.startswith("eval:"):
					filtro_dependiente = {
						"campo_origen": definicion.get("depends_on") or "kf_departamento",
						"campo_filtro": campo_filtro,
						"valor_vacio": CODIGO_DEPARTAMENTO_EXTRANJERO,
						"prefijo_a_quitar": PREFIJO_REGISTRO_DEPARTAMENTO,
					}
				else:
					filtros[campo_filtro] = valor

		salida.append(
			{
				"fieldname": fieldname,
				"label": definicion["label"],
				"fieldtype": fieldtype,
				"options": options,
				"catalogo": catalogo,
				"depends_on": definicion.get("depends_on"),
				"filtros": filtros,
				"filtro_dependiente": filtro_dependiente,
			}
		)
	return salida


class ErrorValidacionFiscal(ValueError):
	"""Error de validación de campos fiscales SV (convertido a ValidationError en el hook)."""


def _nombres_kf_obsoletos(doctype: str, campos_existentes: list[Mapping[str, Any]]) -> list[str]:
	"""Devuelve los ``name`` de Custom Field ``kf_*`` en ``doctype`` que ya no están en el registro vigente."""
	from kontaflow_sv.configuracion.registro_campos import nombres_kf_obsoletos

	return nombres_kf_obsoletos(doctype, campos_existentes)


def instalar_campos_fiscales() -> None:
	"""Crea o actualiza los campos fiscales SV en Company, Supplier y Customer de forma idempotente.

	Elimina previamente cualquier Custom Field ``kf_*`` de estos DocTypes que ya no figure en el
	registro único de campos vigentes (``CAMPOS_KF_VIGENTES``), conservando los campos de otras
	tareas como cuentas de enlace en ``Company``.
	"""
	import frappe
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	for doctype in DOCTYPES_FISCALES:
		existentes = frappe.get_all(
			"Custom Field",
			filters={"dt": doctype},
			fields=["name", "fieldname"],
			limit_page_length=0,
		)
		for nombre in _nombres_kf_obsoletos(doctype, existentes):
			frappe.delete_doc("Custom Field", nombre, force=True, ignore_permissions=True)

	create_custom_fields(CAMPOS_FISCALES, update=True)


def normalizar_nrc(valor: Any) -> str:
	"""Elimina guiones y espacios del NRC y valida el patrón ``^[0-9]{1,8}$``."""
	if valor is None:
		return ""
	texto = str(valor).strip()
	if not texto:
		return ""
	limpio = re.sub(r"[\s-]+", "", texto)
	if not PATRON_NRC.fullmatch(limpio):
		raise ErrorValidacionFiscal(f"El NRC «{texto}» no es válido: debe tener entre 1 y 8 dígitos.")
	return limpio


def _valor_texto(datos: Mapping[str, Any], clave: str) -> str:
	valor = datos.get(clave)
	if valor is None:
		return ""
	return str(valor).strip()


def validar_campos_fiscales(
	datos: Mapping[str, Any],
	buscar_catalogo: Callable[[str], Mapping[str, Any] | None],
) -> dict[str, str]:
	"""Valida los campos fiscales SV de un documento sin depender de la base de datos.

	Devuelve un diccionario con los valores normalizados (``{"kf_nrc": ...}``). Si ningún campo
	``kf_*`` tiene valor, pasa sin validar ``tax_id`` para no romper registros existentes.
	"""
	if not any(_valor_texto(datos, campo) for campo in _CAMPOS_KF):
		return {"kf_nrc": ""}

	tipo_contribuyente = _valor_texto(datos, "kf_tipo_contribuyente")
	if tipo_contribuyente and tipo_contribuyente not in OPCIONES_TIPO_CONTRIBUYENTE:
		raise ErrorValidacionFiscal(f"Tipo de contribuyente «{tipo_contribuyente}» no es una opción válida.")

	registros: dict[str, Mapping[str, Any]] = {}
	for campo, (catalogo_esperado, etiqueta) in CAMPOS_ENLACE_CATALOGO.items():
		valor = _valor_texto(datos, campo)
		if not valor:
			continue
		registro = buscar_catalogo(valor)
		if registro is None:
			raise ErrorValidacionFiscal(f"{etiqueta}: el registro «{valor}» no existe en {DOCTYPE_CATALOGO}.")
		catalogo_real = str(registro.get("catalogo") or "").strip()
		if catalogo_real != catalogo_esperado:
			raise ErrorValidacionFiscal(
				f"{etiqueta}: «{valor}» pertenece a {catalogo_real or 'otro catálogo'}, "
				f"se esperaba {catalogo_esperado}."
			)
		if not int(bool(registro.get("activo"))):
			raise ErrorValidacionFiscal(
				f"{etiqueta}: el registro «{valor}» está inactivo en {DOCTYPE_CATALOGO}."
			)
		registros[campo] = registro

	municipio = _valor_texto(datos, "kf_municipio")
	distrito = _valor_texto(datos, "kf_distrito")
	departamento = _valor_texto(datos, "kf_departamento")
	if municipio:
		if not departamento:
			raise ErrorValidacionFiscal("Municipio requiere seleccionar primero un Departamento.")
		codigo_depto = str(registros["kf_departamento"].get("codigo") or "").strip()
		depto_muni = str(registros["kf_municipio"].get("departamento") or "").strip()
		codigo_muni = str(registros["kf_municipio"].get("codigo") or "").strip()
		es_extranjero = codigo_depto == "00" and codigo_muni == "00" and not depto_muni
		if not es_extranjero and (not depto_muni or depto_muni != codigo_depto):
			raise ErrorValidacionFiscal(
				f"El municipio «{municipio}» no pertenece al departamento «{departamento}» "
				f"(código {codigo_depto})."
			)

	if distrito:
		if not departamento:
			raise ErrorValidacionFiscal("Para indicar un distrito, seleccione primero un Departamento.")
		codigo_depto = str(registros["kf_departamento"].get("codigo") or "").strip()
		depto_dist = str(registros["kf_distrito"].get("departamento") or "").strip()
		codigo_dist = str(registros["kf_distrito"].get("codigo") or "").strip()
		es_extranjero = codigo_depto == "00" and codigo_dist == "00" and not depto_dist
		if not es_extranjero and (not depto_dist or depto_dist != codigo_depto):
			raise ErrorValidacionFiscal(
				f"El distrito «{distrito}» no pertenece al departamento «{departamento}» "
				f"(código {codigo_depto}). Seleccione un distrito de ese departamento."
			)

	nrc_normalizado = normalizar_nrc(datos.get("kf_nrc"))

	tax_id = _valor_texto(datos, "tax_id")
	if tax_id and "kf_tipo_documento" in registros:
		codigo_tipo = str(registros["kf_tipo_documento"].get("codigo") or "").strip()
		if codigo_tipo == CODIGO_TIPO_DOC_NIT and not es_nit_valido(tax_id):
			raise ErrorValidacionFiscal(
				f"El NIT «{tax_id}» en Tax ID no es válido: debe tener 14 dígitos "
				"(con o sin guiones) o 9 dígitos."
			)
		if codigo_tipo == CODIGO_TIPO_DOC_DUI and not es_dui_valido(tax_id):
			raise ErrorValidacionFiscal(
				f"El DUI «{tax_id}» en Tax ID no es válido: debe tener 9 dígitos (con o sin guion)."
			)

	return {"kf_nrc": nrc_normalizado}


def validar_campos_fiscales_doc(doc: Any, method: str | None = None) -> None:
	"""Hook ``validate`` de Company, Supplier y Customer."""
	import frappe

	datos = {
		"tax_id": doc.get("tax_id"),
		"kf_tipo_documento": doc.get("kf_tipo_documento"),
		"kf_nrc": doc.get("kf_nrc"),
		"kf_actividad_economica": doc.get("kf_actividad_economica"),
		"kf_tipo_contribuyente": doc.get("kf_tipo_contribuyente"),
		"kf_departamento": doc.get("kf_departamento"),
		"kf_municipio": doc.get("kf_municipio"),
		"kf_distrito": doc.get("kf_distrito"),
	}

	def buscar_catalogo(nombre: str) -> dict[str, Any] | None:
		return frappe.db.get_value(
			DOCTYPE_CATALOGO,
			nombre,
			["name", "catalogo", "codigo", "departamento", "activo"],
			as_dict=True,
		)

	try:
		normalizados = validar_campos_fiscales(datos, buscar_catalogo)
	except ErrorValidacionFiscal as exc:
		frappe.throw(str(exc), exc=frappe.ValidationError)

	if doc.get("kf_nrc") is not None and normalizados["kf_nrc"] != str(doc.get("kf_nrc")):
		doc.kf_nrc = normalizados["kf_nrc"]
