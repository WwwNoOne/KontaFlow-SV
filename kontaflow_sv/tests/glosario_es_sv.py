"""Utilidades de prueba de KF-21: leen el glosario (docs/) y el CSV desde el checkout del repositorio.

No forman parte del código de producción: en una instalación sin ``docs/`` no se usan.
"""

from __future__ import annotations

import csv
from pathlib import Path

from kontaflow_sv.configuracion.idioma_es_sv import CODIGO_IDIOMA

_ENCABEZADO_CUBIERTOS = "## Términos cubiertos"
_ENCABEZADO_MICROTEXTO = "## Microtexto de interfaz"
_SECCIONES_CSV: tuple[str, ...] = (_ENCABEZADO_CUBIERTOS, _ENCABEZADO_MICROTEXTO)


def ruta_raiz_repo() -> Path:
	"""Devuelve la raíz del repositorio ``kontaflow_sv``."""
	return Path(__file__).resolve().parents[2]


def ruta_glosario_es_sv() -> Path:
	"""Devuelve la ruta de ``docs/glosario-es-SV.md``."""
	return ruta_raiz_repo() / "docs" / "glosario-es-SV.md"


def ruta_csv_es_sv() -> Path:
	"""Devuelve la ruta de ``kontaflow_sv/translations/es-SV.csv``."""
	return ruta_raiz_repo() / "kontaflow_sv" / "translations" / f"{CODIGO_IDIOMA}.csv"


def _es_separador_markdown(celdas: list[str]) -> bool:
	return bool(celdas) and all(
		set(celda.replace(" ", "")) <= {"-", ":"} and "-" in celda for celda in celdas
	)


def leer_seccion_glosario(encabezado: str, ruta: Path | None = None) -> list[tuple[str, str]]:
	"""Lee una tabla de sección del glosario y devuelve pares ``(msgid, es_sv)``."""
	ruta_archivo = ruta or ruta_glosario_es_sv()
	lineas = ruta_archivo.read_text(encoding="utf-8").splitlines()

	en_seccion = False
	encabezado_visto = False
	separador_visto = False
	terminos: list[tuple[str, str]] = []

	for linea in lineas:
		texto = linea.strip()
		if texto.startswith("## "):
			if texto.startswith(encabezado):
				en_seccion = True
				continue
			if en_seccion:
				break
		if not en_seccion or not texto.startswith("|"):
			continue

		celdas = [c.strip() for c in texto.strip("|").split("|")]
		if not encabezado_visto:
			encabezado_visto = True
			continue
		if not separador_visto and _es_separador_markdown(celdas):
			separador_visto = True
			continue
		if len(celdas) < 3:
			raise ValueError(f"Fila inválida en la tabla del glosario: {linea!r}")

		terminos.append((celdas[0], celdas[2]))

	return terminos


def leer_terminos_glosario(ruta: Path | None = None) -> list[tuple[str, str]]:
	"""Lee «Términos cubiertos» más «Microtexto de interfaz» del glosario en ese orden."""
	terminos: list[tuple[str, str]] = []
	for encabezado in _SECCIONES_CSV:
		terminos.extend(leer_seccion_glosario(encabezado, ruta))
	return terminos


def leer_csv_traducciones(ruta: Path | None = None) -> list[list[str]]:
	"""Lee el archivo CSV de traducciones con el mismo lector UTF-8 que usa Frappe."""
	ruta_archivo = ruta or ruta_csv_es_sv()
	with ruta_archivo.open(encoding="utf-8", newline="") as archivo:
		return [list(fila) for fila in csv.reader(archivo)]
