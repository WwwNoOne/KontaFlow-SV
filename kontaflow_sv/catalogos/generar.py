"""Generador de ``kontaflow_sv/catalogos/hacienda.json`` desde el libro oficial de Hacienda."""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from kontaflow_sv.catalogos.nombres import CATALOGOS_SOPORTADOS, nombre_registro_catalogo

RUTA_JSON_POR_DEFECTO = Path(__file__).with_name("hacienda.json")

_RE_TITULO_CATALOGO = re.compile(r"^(CAT-\d{3})\b")
_RE_SECCION_CAT015 = re.compile(r"^(\d+)\s*-\s*.+")
_RE_NOTA_PIE_CAT014 = re.compile(r"^\d+\s*:")
_RE_REF_NOTAS_CAT014 = re.compile(r"\s+(\d+(?:\s*,\s*\d+)*)$")

_CATALOGOS_2_DIGITOS = frozenset({"CAT-002", "CAT-008", "CAT-012", "CAT-013", "CAT-014", "CAT-022"})
_ENCABEZADOS_VALOR = frozenset({"VALORES", "ACTIVIDADES ECONOMICAS"})

# Cantidad oficial de distritos por departamento en CAT-008: 262 antiguos municipios
# repartidos en 14 bloques consecutivos en el orden de CAT-012 (01 Ahuachapán … 14 La Unión).
# Origen: libro oficial Catalogos-Facturacion-Electronica-Hacienda.xlsx, hoja Hoja1, filas 57 a 322.
DISTRITOS_POR_DEPARTAMENTO_CAT008: tuple[tuple[str, int], ...] = (
	("01", 12),
	("02", 13),
	("03", 16),
	("04", 33),
	("05", 22),
	("06", 19),
	("07", 16),
	("08", 22),
	("09", 9),
	("10", 13),
	("11", 23),
	("12", 20),
	("13", 26),
	("14", 18),
)
TOTAL_DISTRITOS_CAT008: int = sum(cantidad for _, cantidad in DISTRITOS_POR_DEPARTAMENTO_CAT008)


def _texto_celda(valor: Any) -> str:
	if valor is None:
		return ""
	if isinstance(valor, bool):
		raise ValueError(f"Valor booleano inesperado en celda de catálogo: {valor!r}")
	if isinstance(valor, int):
		return str(valor)
	if isinstance(valor, float):
		if valor.is_integer():
			return str(int(valor))
		return str(valor).strip()
	return str(valor).strip()


def _normalizar_texto(texto: str) -> str:
	"""Quita tildes/diacríticos, pasa a mayúsculas y normaliza espacios."""
	descompuesto = unicodedata.normalize("NFD", texto)
	sin_marcas = "".join(ch for ch in descompuesto if unicodedata.category(ch) != "Mn")
	return " ".join(sin_marcas.upper().split())


def _normalizar_codigo(catalogo: str, codigo_raw: str, num_fila: int) -> str:
	texto = codigo_raw.strip()
	if not texto:
		raise ValueError(f"Fila {num_fila} ({catalogo}): código vacío.")
	if catalogo in _CATALOGOS_2_DIGITOS:
		if not texto.isdigit() or len(texto) > 2:
			raise ValueError(
				f"Fila {num_fila} ({catalogo}): se esperaba código numérico de 1 a 2 dígitos, llegó {codigo_raw!r}."
			)
		return texto.zfill(2)
	if catalogo == "CAT-019":
		if not texto.isdigit() or len(texto) > 5:
			raise ValueError(
				f"Fila {num_fila} (CAT-019): se esperaba código numérico de hasta 5 dígitos, llegó {codigo_raw!r}."
			)
		return texto.zfill(5)
	if catalogo == "CAT-015":
		mayus = texto.upper()
		if mayus.isdigit():
			if len(mayus) > 2:
				raise ValueError(
					f"Fila {num_fila} (CAT-015): código numérico mayor a 2 dígitos: {codigo_raw!r}."
				)
			return mayus.zfill(2)
		if len(mayus) != 2 or not mayus.isalnum():
			raise ValueError(
				f"Fila {num_fila} (CAT-015): se esperaba código alfanumérico de 2 caracteres, llegó {codigo_raw!r}."
			)
		return mayus
	raise ValueError(f"Catálogo no soportado: {catalogo!r}")


def _coincide_departamento(nombre_municipio_norm: str, nombre_depto_norm: str) -> bool:
	return nombre_municipio_norm == nombre_depto_norm or nombre_municipio_norm.startswith(
		f"{nombre_depto_norm} "
	)


def _construir_registro(
	catalogo: str,
	codigo: str,
	descripcion: str,
	*,
	departamento: str = "",
	seccion: str = "",
	notas: str = "",
) -> dict[str, str]:
	return {
		"name": nombre_registro_catalogo(catalogo, codigo, departamento),
		"catalogo": catalogo,
		"codigo": codigo,
		"descripcion": descripcion,
		"departamento": departamento,
		"seccion": seccion,
		"notas": notas,
	}


def _procesar_simple(catalogo: str, filas: list[tuple[int, str, str]]) -> list[dict[str, str]]:
	registros: list[dict[str, str]] = []
	vistos: set[str] = set()
	for num_fila, texto_a, texto_b in filas:
		if not texto_a or not texto_b:
			raise ValueError(
				f"Fila {num_fila} ({catalogo}): fila incompleta (código={texto_a!r}, valor={texto_b!r})."
			)
		codigo = _normalizar_codigo(catalogo, texto_a, num_fila)
		if codigo in vistos:
			raise ValueError(f"Fila {num_fila} ({catalogo}): código duplicado {codigo!r}.")
		vistos.add(codigo)
		registros.append(_construir_registro(catalogo, codigo, texto_b))
	return registros


def _procesar_cat008(
	filas: list[tuple[int, str, str]],
	departamentos_cat012: list[dict[str, str]],
) -> list[dict[str, str]]:
	departamentos_esperados = [depto for depto, _ in DISTRITOS_POR_DEPARTAMENTO_CAT008]
	codigos_cat012 = [
		reg["codigo"]
		for reg in sorted(departamentos_cat012, key=lambda r: r["codigo"])
		if reg["codigo"] != "00"
	]
	if codigos_cat012 != departamentos_esperados:
		raise ValueError(
			"CAT-008 requiere los 14 departamentos (01 a 14) de CAT-012 para asignar cada bloque "
			f"(encontrados: {codigos_cat012})."
		)

	fila_extranjero: tuple[int, str] | None = None
	bloques: list[list[tuple[int, str, str]]] = []

	for num_fila, texto_a, texto_b in filas:
		if not texto_a or not texto_b:
			raise ValueError(
				f"Fila {num_fila} (CAT-008): fila incompleta (código={texto_a!r}, valor={texto_b!r})."
			)
		codigo = _normalizar_codigo("CAT-008", texto_a, num_fila)
		if codigo == "00":
			if fila_extranjero is not None:
				raise ValueError(f"Fila {num_fila} (CAT-008): código '00' duplicado.")
			fila_extranjero = (num_fila, texto_b)
			continue

		num_codigo = int(codigo)
		if num_codigo == 1:
			bloques.append([(num_fila, codigo, texto_b)])
			continue

		if not bloques:
			raise ValueError(
				f"Fila {num_fila} (CAT-008): el primer bloque debe iniciar con código '01', llegó {codigo!r}."
			)
		esperado = len(bloques[-1]) + 1
		if num_codigo != esperado:
			raise ValueError(
				f"Fila {num_fila} (CAT-008): en el bloque {len(bloques)} se esperaba el código "
				f"{esperado:02d}, llegó {codigo!r}."
			)
		bloques[-1].append((num_fila, codigo, texto_b))

	if fila_extranjero is None:
		raise ValueError("CAT-008: falta la fila '00' (Otro (Para extranjeros)).")

	if len(bloques) != len(DISTRITOS_POR_DEPARTAMENTO_CAT008):
		raise ValueError(
			f"CAT-008: se esperaban {len(DISTRITOS_POR_DEPARTAMENTO_CAT008)} bloques "
			f"(departamentos 01 a 14), se encontraron {len(bloques)}."
		)

	for (depto, cantidad_esperada), bloque in zip(DISTRITOS_POR_DEPARTAMENTO_CAT008, bloques, strict=True):
		if len(bloque) != cantidad_esperada:
			raise ValueError(
				f"CAT-008: el departamento {depto} esperaba {cantidad_esperada} distritos, "
				f"pero el bloque tiene {len(bloque)}."
			)

	total_distritos = sum(len(bloque) for bloque in bloques)
	if total_distritos != TOTAL_DISTRITOS_CAT008:
		raise ValueError(
			f"CAT-008: se esperaban {TOTAL_DISTRITOS_CAT008} distritos en total, "
			f"se encontraron {total_distritos}."
		)

	registros: list[dict[str, str]] = [
		_construir_registro("CAT-008", "00", fila_extranjero[1], departamento="")
	]
	for (depto, _), bloque in zip(DISTRITOS_POR_DEPARTAMENTO_CAT008, bloques, strict=True):
		for _num_fila, codigo, descripcion in bloque:
			registros.append(_construir_registro("CAT-008", codigo, descripcion, departamento=depto))

	return registros


def _procesar_cat013(
	filas: list[tuple[int, str, str]],
	departamentos_cat012: list[dict[str, str]],
) -> list[dict[str, str]]:
	departamentos = [
		(reg["codigo"], _normalizar_texto(reg["descripcion"]))
		for reg in sorted(departamentos_cat012, key=lambda r: r["codigo"])
		if reg["codigo"] != "00"
	]
	if not departamentos:
		raise ValueError("CAT-013 requiere los departamentos de CAT-012 para deducir y validar cada grupo.")

	registros: list[dict[str, str]] = []
	vistos: set[tuple[str, str]] = set()
	idx_depto = 0

	for num_fila, texto_a, texto_b in filas:
		if not texto_a or not texto_b:
			raise ValueError(
				f"Fila {num_fila} (CAT-013): fila incompleta (código={texto_a!r}, valor={texto_b!r})."
			)
		codigo = _normalizar_codigo("CAT-013", texto_a, num_fila)
		if codigo == "00":
			depto = ""
		else:
			nombre_norm = _normalizar_texto(texto_b)
			codigo_actual, depto_actual = departamentos[idx_depto]
			if _coincide_departamento(nombre_norm, depto_actual):
				depto = codigo_actual
			elif idx_depto + 1 < len(departamentos) and _coincide_departamento(
				nombre_norm, departamentos[idx_depto + 1][1]
			):
				idx_depto += 1
				depto = departamentos[idx_depto][0]
			else:
				esperado = depto_actual
				if idx_depto + 1 < len(departamentos):
					esperado = f"{esperado} o {departamentos[idx_depto + 1][1]}"
				raise ValueError(
					f"Fila {num_fila} (CAT-013): el municipio {texto_b!r} no coincide con el departamento esperado ({esperado})."
				)

		clave = (depto, codigo)
		if clave in vistos:
			raise ValueError(
				f"Fila {num_fila} (CAT-013): código duplicado {codigo!r} en departamento {depto!r}."
			)
		vistos.add(clave)
		registros.append(_construir_registro("CAT-013", codigo, texto_b, departamento=depto))

	return registros


def _procesar_cat014(filas: list[tuple[int, str, str]]) -> list[dict[str, str]]:
	registros: list[dict[str, str]] = []
	vistos: set[str] = set()
	for num_fila, texto_a, texto_b in filas:
		if not texto_b and _RE_NOTA_PIE_CAT014.match(texto_a):
			continue
		if not texto_a or not texto_b:
			raise ValueError(
				f"Fila {num_fila} (CAT-014): fila incompleta (código={texto_a!r}, valor={texto_b!r})."
			)
		codigo = _normalizar_codigo("CAT-014", texto_a, num_fila)
		if codigo in vistos:
			raise ValueError(f"Fila {num_fila} (CAT-014): código duplicado {codigo!r}.")
		vistos.add(codigo)

		coincidencia = _RE_REF_NOTAS_CAT014.search(texto_b)
		if coincidencia:
			descripcion = texto_b[: coincidencia.start()].rstrip()
			notas = ",".join(parte.strip() for parte in coincidencia.group(1).split(","))
		else:
			descripcion = texto_b
			notas = ""

		registros.append(_construir_registro("CAT-014", codigo, descripcion, notas=notas))
	return registros


def _procesar_cat015(filas: list[tuple[int, str, str]]) -> list[dict[str, str]]:
	seccion_actual = ""
	por_codigo: dict[str, dict[str, str]] = {}

	for num_fila, texto_a, texto_b in filas:
		if not texto_b:
			coincidencia = _RE_SECCION_CAT015.match(texto_a)
			if coincidencia:
				seccion_actual = coincidencia.group(1)
				continue
			raise ValueError(f"Fila {num_fila} (CAT-015): fila sin descripción inesperada: {texto_a!r}.")
		if not texto_a:
			raise ValueError(f"Fila {num_fila} (CAT-015): fila sin código con descripción {texto_b!r}.")

		codigo = _normalizar_codigo("CAT-015", texto_a, num_fila)
		if codigo in por_codigo:
			existente = por_codigo[codigo]
			if existente["descripcion"] != texto_b:
				raise ValueError(
					f"Fila {num_fila} (CAT-015): código {codigo!r} repetido con descripción distinta "
					f"({existente['descripcion']!r} vs {texto_b!r})."
				)
			secciones = [s for s in existente["seccion"].split(",") if s]
			if seccion_actual and seccion_actual not in secciones:
				secciones.append(seccion_actual)
				existente["seccion"] = ",".join(secciones)
		else:
			por_codigo[codigo] = _construir_registro("CAT-015", codigo, texto_b, seccion=seccion_actual)

	return list(por_codigo.values())


def _procesar_cat019(filas: list[tuple[int, str, str]]) -> list[dict[str, str]]:
	grupo_actual = ""
	registros: list[dict[str, str]] = []
	vistos: set[str] = set()

	for num_fila, texto_a, texto_b in filas:
		if not texto_a and texto_b:
			grupo_actual = texto_b
			continue
		if not texto_a or not texto_b:
			raise ValueError(
				f"Fila {num_fila} (CAT-019): fila incompleta (código={texto_a!r}, valor={texto_b!r})."
			)
		codigo = _normalizar_codigo("CAT-019", texto_a, num_fila)
		if codigo in vistos:
			raise ValueError(f"Fila {num_fila} (CAT-019): código duplicado {codigo!r}.")
		vistos.add(codigo)
		registros.append(_construir_registro("CAT-019", codigo, texto_b, seccion=grupo_actual))

	return registros


def generar_desde_filas(filas: Iterable[Sequence[Any]]) -> list[dict[str, str]]:
	"""Convierte las filas de la hoja de Hacienda en la lista normalizada de registros."""
	soportados = set(CATALOGOS_SOPORTADOS)
	filas_por_catalogo: dict[str, list[tuple[int, str, str]]] = {}
	catalogo_actual: str | None = None

	for num_fila, fila in enumerate(filas, start=1):
		col_a = fila[0] if len(fila) > 0 else None
		col_b = fila[1] if len(fila) > 1 else None
		texto_a = _texto_celda(col_a)
		texto_b = _texto_celda(col_b)

		if texto_a.startswith("CAT-"):
			coincidencia = _RE_TITULO_CATALOGO.match(texto_a)
			catalogo_actual = coincidencia.group(1) if coincidencia else None
			if catalogo_actual in soportados:
				filas_por_catalogo.setdefault(catalogo_actual, [])
			continue

		if catalogo_actual not in soportados:
			continue

		if not texto_a and not texto_b:
			continue

		if _normalizar_texto(texto_a) == "CODIGO" and _normalizar_texto(texto_b) in _ENCABEZADOS_VALOR:
			continue

		filas_por_catalogo[catalogo_actual].append((num_fila, texto_a, texto_b))

	registros: list[dict[str, str]] = []
	cat012_registros: list[dict[str, str]] = []

	if "CAT-012" in filas_por_catalogo:
		cat012_registros = _procesar_simple("CAT-012", filas_por_catalogo["CAT-012"])
		registros.extend(cat012_registros)

	for catalogo in ("CAT-002", "CAT-022"):
		if catalogo in filas_por_catalogo:
			registros.extend(_procesar_simple(catalogo, filas_por_catalogo[catalogo]))

	if "CAT-008" in filas_por_catalogo:
		registros.extend(_procesar_cat008(filas_por_catalogo["CAT-008"], cat012_registros))

	if "CAT-013" in filas_por_catalogo:
		registros.extend(_procesar_cat013(filas_por_catalogo["CAT-013"], cat012_registros))

	if "CAT-014" in filas_por_catalogo:
		registros.extend(_procesar_cat014(filas_por_catalogo["CAT-014"]))

	if "CAT-015" in filas_por_catalogo:
		registros.extend(_procesar_cat015(filas_por_catalogo["CAT-015"]))

	if "CAT-019" in filas_por_catalogo:
		registros.extend(_procesar_cat019(filas_por_catalogo["CAT-019"]))

	registros.sort(key=lambda r: (r["catalogo"], r["departamento"], r["codigo"]))

	nombres_vistos: set[str] = set()
	for reg in registros:
		if reg["name"] in nombres_vistos:
			raise ValueError(f"Nombre de registro duplicado tras generar catálogos: {reg['name']!r}")
		nombres_vistos.add(reg["name"])

	return registros


def generar_desde_xlsx(ruta_xlsx: str | Path, hoja: str = "Hoja1") -> list[dict[str, str]]:
	"""Lee el libro oficial de Hacienda con ``openpyxl`` y devuelve los registros normalizados."""
	import openpyxl

	wb = openpyxl.load_workbook(ruta_xlsx, read_only=True, data_only=True)
	try:
		if hoja not in wb.sheetnames:
			raise ValueError(f"La hoja {hoja!r} no existe en {ruta_xlsx!s} (disponibles: {wb.sheetnames}).")
		ws = wb[hoja]
		return generar_desde_filas(ws.iter_rows(values_only=True))
	finally:
		wb.close()


def escribir_json(registros: list[dict[str, str]], ruta_salida: str | Path = RUTA_JSON_POR_DEFECTO) -> Path:
	"""Escribe la lista de registros en UTF-8 con ``ensure_ascii=False``."""
	destino = Path(ruta_salida)
	destino.write_text(
		json.dumps(registros, ensure_ascii=False, indent=2) + "\n",
		encoding="utf-8",
	)
	return destino


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(
		description="Genera kontaflow_sv/catalogos/hacienda.json desde el libro oficial de Hacienda."
	)
	parser.add_argument("xlsx", help="Ruta al archivo Catalogos-Facturacion-Electronica-Hacienda.xlsx")
	parser.add_argument(
		"--salida",
		default=str(RUTA_JSON_POR_DEFECTO),
		help="Ruta de salida del JSON (por defecto kontaflow_sv/catalogos/hacienda.json)",
	)
	parser.add_argument("--hoja", default="Hoja1", help="Nombre de la hoja del libro (por defecto Hoja1)")
	args = parser.parse_args(argv)

	registros = generar_desde_xlsx(args.xlsx, hoja=args.hoja)
	destino = escribir_json(registros, args.salida)
	print(f"Escritos {len(registros)} registros en {destino}")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
