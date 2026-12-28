"""Reglas puras para el espacio de trabajo por empresa, paleta de colores y contexto (KF-29.2)."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

CLAVE_DEFAULT_EMPRESA = "kf_empresa_trabajo"
# Reservada para una etapa posterior; no se escribe en la 29.2.
CLAVE_DEFAULT_PERIODO = "kf_periodo_trabajo"
CLAVE_DEFAULT_COMPANY_ERPNEXT = "company"

EVENTO_CONTEXTO_TRABAJO = "kf_contexto_trabajo"
CAMPO_COLOR_EMPRESA = "kf_color"

# Identificador que genera cada pestaña para reconocer sus propios cambios en el evento.
_PATRON_ORIGEN = re.compile(r"[A-Za-z0-9]{1,40}")

DOCTYPES_ESPACIO: tuple[str, ...] = (
	"KontaFlow DTE Compra",
	"KontaFlow DTE Venta",
	"KontaFlow Periodo",
	"KontaFlow Descarga Anexo",
	"KontaFlow F07 Presentado",
)

# Paleta fija de 8 colores con contraste WCAG AA (>= 4,5:1) verificado por pruebas unitarias.
# Se envía al cliente desde el servidor para no repetir colores en JS.
PALETA_EMPRESAS: dict[str, dict[str, str]] = {
	"Azul": {"fondo": "#1D4ED8", "texto": "#FFFFFF"},
	"Verde": {"fondo": "#15803D", "texto": "#FFFFFF"},
	"Morado": {"fondo": "#6D28D9", "texto": "#FFFFFF"},
	"Terracota": {"fondo": "#B45309", "texto": "#FFFFFF"},
	"Carmesí": {"fondo": "#BE123C", "texto": "#FFFFFF"},
	"Petróleo": {"fondo": "#0F766E", "texto": "#FFFFFF"},
	"Índigo": {"fondo": "#3730A3", "texto": "#FFFFFF"},
	"Pizarra": {"fondo": "#334155", "texto": "#FFFFFF"},
}

CLAVES_PALETA: tuple[str, ...] = tuple(PALETA_EMPRESAS.keys())

CAMPOS_COLOR_EMPRESA: dict[str, list[dict[str, Any]]] = {
	"Company": [
		{
			"fieldname": CAMPO_COLOR_EMPRESA,
			"label": "Color en la franja",
			"fieldtype": "Select",
			"options": "\n".join(("", *CLAVES_PALETA)),
			"insert_after": "kf_distrito",
		}
	]
}


def origen_valido(origen: Any) -> bool:
	"""Indica si ``origen`` es un identificador de pestaña: de 1 a 40 letras sin tilde o dígitos."""
	return isinstance(origen, str) and _PATRON_ORIGEN.fullmatch(origen) is not None


def _canal_lineal(valor_255: int) -> float:
	c = valor_255 / 255.0
	if c <= 0.03928:
		return c / 12.92
	return ((c + 0.055) / 1.055) ** 2.4


def luminancia_relativa(color_hex: str) -> float:
	"""Calcula la luminancia relativa WCAG 2.1 de un color hexadecimal ``#RRGGBB``."""
	limpio = color_hex.strip().lstrip("#")
	if len(limpio) != 6:
		raise ValueError(f"Color hexadecimal inválido: {color_hex!r}")
	r = int(limpio[0:2], 16)
	g = int(limpio[2:4], 16)
	b = int(limpio[4:6], 16)
	return 0.2126 * _canal_lineal(r) + 0.7152 * _canal_lineal(g) + 0.0722 * _canal_lineal(b)


def contraste_wcag(fondo_hex: str, texto_hex: str) -> float:
	"""Devuelve la relación de contraste WCAG 2.1 entre dos colores ``#RRGGBB``."""
	l1 = luminancia_relativa(fondo_hex)
	l2 = luminancia_relativa(texto_hex)
	mas_claro = max(l1, l2)
	mas_oscuro = min(l1, l2)
	return (mas_claro + 0.05) / (mas_oscuro + 0.05)


def elegir_color_libre(colores_en_uso: Iterable[str | None]) -> str:
	"""Elige el primer color libre de la paleta; si todos están usados, el menos usado (desempate por orden)."""
	conteo: dict[str, int] = dict.fromkeys(CLAVES_PALETA, 0)
	for color in colores_en_uso:
		if isinstance(color, str):
			limpio = color.strip()
			if limpio in conteo:
				conteo[limpio] += 1

	for clave in CLAVES_PALETA:
		if conteo[clave] == 0:
			return clave

	return min(CLAVES_PALETA, key=lambda clave: conteo[clave])


def construir_contexto_trabajo(
	usuario: str | None,
	empresa_guardada: str | None,
	empresas_accesibles: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
	"""Construye el diccionario de contexto de trabajo a partir de usuario, default y empresas accesibles.

	Reglas (§6):
	- ``Administrator`` (o ``Guest`` / vacío) no tiene empresa de trabajo ni requiere elección.
	- ``periodo`` queda reservado y siempre vale ``None``.
	- Si ``empresa_guardada`` está en ``empresas_accesibles``, se conserva.
	- Si ``empresa_guardada`` ya no está entre las accesibles, se trata como vacía antes de decidir:
	  si entonces queda una sola empresa accesible, se fija esa; si quedan varias, ``requiere_eleccion`` es ``True``.
	"""
	empresas_norm: list[dict[str, str | None]] = []
	vistos: set[str] = set()
	for entrada in empresas_accesibles:
		nombre = str(entrada.get("company") or "").strip()
		if not nombre or nombre in vistos:
			continue
		vistos.add(nombre)
		color_crudo = entrada.get("color")
		color_valido = (
			color_crudo.strip()
			if isinstance(color_crudo, str) and color_crudo.strip() in PALETA_EMPRESAS
			else None
		)
		empresas_norm.append({"company": nombre, "color": color_valido})

	if not usuario or usuario in ("Administrator", "Guest"):
		return {
			"company": None,
			"color": None,
			"periodo": None,
			"requiere_eleccion": False,
			"empresas": empresas_norm,
		}

	por_empresa = {item["company"]: item["color"] for item in empresas_norm}
	guardada = empresa_guardada.strip() if isinstance(empresa_guardada, str) else ""
	if guardada and guardada not in por_empresa:
		guardada = ""

	if guardada:
		return {
			"company": guardada,
			"color": por_empresa[guardada],
			"periodo": None,
			"requiere_eleccion": False,
			"empresas": empresas_norm,
		}

	if len(empresas_norm) == 1:
		unica = empresas_norm[0]
		return {
			"company": unica["company"],
			"color": unica["color"],
			"periodo": None,
			"requiere_eleccion": False,
			"empresas": empresas_norm,
		}

	return {
		"company": None,
		"color": None,
		"periodo": None,
		"requiere_eleccion": len(empresas_norm) > 1,
		"empresas": empresas_norm,
	}


def condicion_permiso_empresa(
	doctype: str,
	company: str | None,
	escapar: Callable[[str], str],
) -> str:
	"""Construye la cláusula SQL de ``permission_query_conditions`` para ``doctype`` y ``company``."""
	if not company or not isinstance(company, str):
		return ""
	if doctype not in DOCTYPES_ESPACIO:
		return ""
	return f"`tab{doctype}`.`company` = {escapar(company)}"
