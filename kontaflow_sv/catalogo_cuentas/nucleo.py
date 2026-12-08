"""Funciones puras (sin base de datos) para leer, validar y construir un catálogo de cuentas SV."""

from __future__ import annotations

import math
import re
import zipfile
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from io import BytesIO
from typing import Any

import openpyxl
import xlrd

MAPA_CLASES_POR_DEFECTO: dict[str, str] = {
	"1": "Asset",
	"2": "Liability",
	"3": "Equity",
	"4": "Expense",
	"5": "Income",
}

TIPOS_RAIZ_VALIDOS: tuple[str, ...] = ("Asset", "Liability", "Equity", "Expense", "Income")
EXTENSIONES_ADMITIDAS: tuple[str, ...] = ("xls", "xlsx")
COLUMNAS_OBLIGATORIAS: tuple[str, ...] = ("id_cuenta", "nombre_cuenta")
LIMITE_MUESTRA = 20

_RE_ENTERO_DECIMAL = re.compile(r"^\d+\.0+$")

MENSAJE_ARCHIVO_ILEGIBLE = (
	"No se pudo leer el archivo: verifique que sea un Excel (.xls o .xlsx) válido y que no esté protegido."
)


class CatalogoInvalido(ValueError):
	"""Error de lectura o validación del catálogo de cuentas."""

	def __init__(self, errores: Sequence[str], *, detalle_tecnico: str | None = None):
		self.errores = list(errores)
		self.detalle_tecnico = detalle_tecnico
		super().__init__("\n".join(self.errores))


@dataclass(frozen=True)
class FilaCruda:
	"""Fila leída del Excel con su número de fila real (base 1)."""

	fila: int
	codigo: Any
	nombre: Any
	extras: dict[str, Any]


@dataclass(frozen=True)
class CuentaNormalizada:
	"""Cuenta validada con jerarquía y tipo raíz resueltos."""

	fila: int
	codigo: str
	nombre: str
	clase: str
	madre: str | None
	es_grupo: bool
	tipo_raiz: str | None
	nivel: int
	extras: dict[str, Any]


@dataclass(frozen=True)
class ResultadoCatalogo:
	"""Resultado completo de analizar un catálogo de cuentas."""

	valido: bool
	cuentas: list[CuentaNormalizada]
	arbol: dict[str, Any]
	resumen: dict[str, Any]
	errores: list[str]
	muestra: list[dict[str, Any]]
	detalle_tecnico: str | None = None


def normalizar_encabezado(valor: Any) -> str:
	"""Normaliza un nombre de columna tolerando mayúsculas y espacios."""
	if valor is None:
		return ""
	return re.sub(r"\s+", "_", str(valor).strip().lower())


def normalizar_codigo(valor: Any) -> str:
	"""Convierte un código leído de Excel a texto de dígitos sin sufijo ``.0``."""
	if valor is None:
		return ""
	if isinstance(valor, bool):
		return str(valor)
	if isinstance(valor, int):
		return str(valor)
	if isinstance(valor, float):
		if math.isnan(valor) or math.isinf(valor):
			return str(valor)
		if valor.is_integer():
			return str(int(valor))
		return str(valor)
	texto = str(valor).strip()
	if _RE_ENTERO_DECIMAL.fullmatch(texto):
		return texto.split(".", 1)[0]
	return texto


def normalizar_nombre(valor: Any) -> str:
	"""Conserva el nombre tal cual, quitando únicamente los espacios de los extremos."""
	if valor is None:
		return ""
	return str(valor).strip()


def _fila_vacia(celdas: Sequence[Any]) -> bool:
	return not any(c is not None and str(c).strip() != "" for c in celdas)


# Límites para que un archivo enorme o un .xlsx que se infla al descomprimir no cuelgue el worker.
# Un catálogo real tiene cientos de cuentas (los más grandes vistos, ~750).
MAX_BYTES_ARCHIVO = 5 * 1024 * 1024
MAX_BYTES_DESCOMPRIMIDO_XLSX = 50 * 1024 * 1024
MAX_FILAS = 20_000


def _error_demasiadas_filas() -> CatalogoInvalido:
	return CatalogoInvalido([f"El archivo tiene más de {MAX_FILAS} filas; no parece un catálogo de cuentas."])


def _leer_celdas_excel(contenido: bytes | bytearray, extension: str) -> list[tuple[int, list[Any]]]:
	ext = extension.lower().lstrip(".")
	if ext not in EXTENSIONES_ADMITIDAS:
		raise CatalogoInvalido([f"Formato no admitido («.{ext}»). Solo se admiten archivos .xls y .xlsx."])

	datos = bytes(contenido)
	if len(datos) > MAX_BYTES_ARCHIVO:
		raise CatalogoInvalido([f"El archivo supera el máximo de {MAX_BYTES_ARCHIVO // (1024 * 1024)} MB."])
	filas: list[tuple[int, list[Any]]] = []

	if ext == "xls":
		try:
			libro = xlrd.open_workbook(file_contents=datos)
			if libro.nsheets == 0:
				return []
			hoja = libro.sheet_by_index(0)
			if hoja.nrows > MAX_FILAS + 1:
				raise _error_demasiadas_filas()
			for idx in range(hoja.nrows):
				celdas = [hoja.cell_value(idx, col) for col in range(hoja.ncols)]
				if not _fila_vacia(celdas):
					filas.append((idx + 1, celdas))
			return filas
		except CatalogoInvalido:
			raise
		except Exception as exc:
			raise CatalogoInvalido(
				[MENSAJE_ARCHIVO_ILEGIBLE],
				detalle_tecnico=f"Error al leer .xls: {type(exc).__name__}: {exc}",
			) from exc

	try:
		with zipfile.ZipFile(BytesIO(datos)) as zf:
			descomprimido = sum(info.file_size for info in zf.infolist())
	except zipfile.BadZipFile as exc:
		raise CatalogoInvalido(
			[MENSAJE_ARCHIVO_ILEGIBLE],
			detalle_tecnico=f"Error al abrir .xlsx como zip: {type(exc).__name__}: {exc}",
		) from exc
	if descomprimido > MAX_BYTES_DESCOMPRIMIDO_XLSX:
		raise CatalogoInvalido(
			["El archivo .xlsx es demasiado grande al descomprimirlo; no parece un catálogo de cuentas."]
		)

	try:
		libro = openpyxl.load_workbook(BytesIO(datos), read_only=True, data_only=True)
	except Exception as exc:
		raise CatalogoInvalido(
			[MENSAJE_ARCHIVO_ILEGIBLE],
			detalle_tecnico=f"Error al leer .xlsx: {type(exc).__name__}: {exc}",
		) from exc
	try:
		if not libro.worksheets:
			return []
		hoja = libro.worksheets[0]
		for idx, fila in enumerate(hoja.iter_rows(values_only=True), start=1):
			if idx > MAX_FILAS + 1:
				raise _error_demasiadas_filas()
			celdas = list(fila)
			if not _fila_vacia(celdas):
				filas.append((idx, celdas))
		return filas
	except CatalogoInvalido:
		raise
	except Exception as exc:
		raise CatalogoInvalido(
			[MENSAJE_ARCHIVO_ILEGIBLE],
			detalle_tecnico=f"Error al recorrer .xlsx: {type(exc).__name__}: {exc}",
		) from exc
	finally:
		libro.close()


def _leer_tabla_excel(contenido: bytes | bytearray, extension: str) -> list[FilaCruda]:
	filas_crudas = _leer_celdas_excel(contenido, extension)
	if not filas_crudas:
		raise CatalogoInvalido(["El archivo está vacío (no contiene filas)."])

	_, encabezados_crudos = filas_crudas[0]
	encabezados = [normalizar_encabezado(c) for c in encabezados_crudos]

	indices: dict[str, int] = {}
	for pos, nombre in enumerate(encabezados):
		if nombre and nombre not in indices:
			indices[nombre] = pos

	errores_columnas = [
		f"Falta la columna obligatoria «{col}» en los encabezados."
		for col in COLUMNAS_OBLIGATORIAS
		if col not in indices
	]
	if errores_columnas:
		raise CatalogoInvalido(errores_columnas)

	idx_codigo = indices["id_cuenta"]
	idx_nombre = indices["nombre_cuenta"]
	cols_extra = [
		(pos, nombre)
		for pos, nombre in enumerate(encabezados)
		if nombre and nombre not in COLUMNAS_OBLIGATORIAS
	]

	resultado: list[FilaCruda] = []
	for num_fila, celdas in filas_crudas[1:]:
		codigo = celdas[idx_codigo] if idx_codigo < len(celdas) else None
		nombre = celdas[idx_nombre] if idx_nombre < len(celdas) else None
		extras = {col_nombre: (celdas[pos] if pos < len(celdas) else None) for pos, col_nombre in cols_extra}
		resultado.append(FilaCruda(fila=num_fila, codigo=codigo, nombre=nombre, extras=extras))
	return resultado


def leer_filas_excel(contenido: bytes | bytearray, extension: str) -> list[tuple[Any, Any, dict[str, Any]]]:
	"""Lee filas de un archivo ``.xls`` o ``.xlsx`` como tuplas ``(codigo, nombre, extras)``."""
	return [(f.codigo, f.nombre, f.extras) for f in _leer_tabla_excel(contenido, extension)]


def buscar_madre(codigo: str, codigos_existentes: set[str]) -> str | None:
	"""Devuelve el código existente más largo que sea prefijo propio de ``codigo``."""
	if len(codigo) <= 1:
		return None
	for largo in range(len(codigo) - 1, 0, -1):
		prefijo = codigo[:largo]
		if prefijo in codigos_existentes:
			return prefijo
	return None


def _preparar_mapa_clases(mapa_clases: Mapping[Any, Any] | None) -> tuple[dict[str, str], list[str]]:
	mapa = dict(MAPA_CLASES_POR_DEFECTO)
	errores: list[str] = []
	if not mapa_clases:
		return mapa, errores
	for clave, valor in mapa_clases.items():
		clase = normalizar_codigo(clave)
		tipo = str(valor).strip() if valor is not None else ""
		if not clase or not clase.isascii() or not clase.isdigit() or len(clase) != 1:
			errores.append(f"La clase «{clave}» del mapa de clases debe ser un solo dígito.")
			continue
		if tipo not in TIPOS_RAIZ_VALIDOS:
			validos = ", ".join(TIPOS_RAIZ_VALIDOS)
			errores.append(
				f"El tipo raíz «{tipo}» para la clase «{clase}» no es válido (use uno de: {validos})."
			)
			continue
		mapa[clase] = tipo
	return mapa, errores


def _preparar_excluidas(excluir_clases: Iterable[Any] | None) -> set[str]:
	if not excluir_clases:
		return set()
	return {normalizar_codigo(c) for c in excluir_clases if normalizar_codigo(c)}


def _resumen_vacio() -> dict[str, Any]:
	return {
		"total_cuentas": 0,
		"grupos": 0,
		"detalle": 0,
		"por_nivel": {},
		"clases": [],
		"clases_excluidas": [],
		"clases_encontradas": [],
	}


def construir_arbol(cuentas: Sequence[CuentaNormalizada], moneda: str = "USD") -> dict[str, Any]:
	"""Construye el diccionario jerárquico esperado por ``create_charts(..., from_coa_importer=True)``."""
	hijos_por_madre: dict[str | None, list[CuentaNormalizada]] = defaultdict(list)
	for cuenta in cuentas:
		hijos_por_madre[cuenta.madre].append(cuenta)

	def _construir_nodo(cuenta: CuentaNormalizada) -> dict[str, Any]:
		nodo: dict[str, Any] = {
			"account_name": cuenta.nombre,
			"account_number": cuenta.codigo,
			"is_group": 1 if cuenta.es_grupo else 0,
			"account_currency": moneda,
		}
		if cuenta.madre is None and cuenta.tipo_raiz:
			nodo["root_type"] = cuenta.tipo_raiz
		for hijo in hijos_por_madre.get(cuenta.codigo, ()):
			nodo[f"{hijo.codigo} - {hijo.nombre}"] = _construir_nodo(hijo)
		return nodo

	arbol: dict[str, Any] = {}
	for raiz in hijos_por_madre.get(None, ()):
		arbol[f"{raiz.codigo} - {raiz.nombre}"] = _construir_nodo(raiz)
	return arbol


def _coercionar_filas(
	filas: Sequence[FilaCruda | tuple[Any, Any, dict[str, Any]]],
) -> list[FilaCruda]:
	salida: list[FilaCruda] = []
	for idx, item in enumerate(filas, start=2):
		if isinstance(item, FilaCruda):
			salida.append(item)
		else:
			codigo, nombre, extras = item
			salida.append(FilaCruda(fila=idx, codigo=codigo, nombre=nombre, extras=dict(extras or {})))
	return salida


def _calcular_nivel(codigo: str, madres: Mapping[str, str | None], cache: dict[str, int]) -> int:
	if codigo in cache:
		return cache[codigo]
	madre = madres.get(codigo)
	if madre is None:
		cache[codigo] = 1
		return 1
	nivel = _calcular_nivel(madre, madres, cache) + 1
	cache[codigo] = nivel
	return nivel


def procesar_filas(
	filas: Sequence[FilaCruda | tuple[Any, Any, dict[str, Any]]],
	*,
	moneda: str = "USD",
	mapa_clases: Mapping[Any, Any] | None = None,
	excluir_clases: Iterable[Any] | None = None,
) -> ResultadoCatalogo:
	"""Normaliza, valida, resume y construye el árbol a partir de filas ya leídas."""
	errores: list[str] = []
	mapa, errores_mapa = _preparar_mapa_clases(mapa_clases)
	errores.extend(errores_mapa)
	excluidas = _preparar_excluidas(excluir_clases)

	filas_norm = _coercionar_filas(filas)
	if not filas_norm:
		errores.append("El archivo no contiene filas de cuentas.")
		return ResultadoCatalogo(
			valido=False,
			cuentas=[],
			arbol={},
			resumen=_resumen_vacio(),
			errores=errores,
			muestra=[],
		)

	vistos: dict[str, int] = {}
	excluidas_conteo: Counter[str] = Counter()
	nombres_raiz_excluidas: dict[str, str] = {}
	activas: list[tuple[int, str, str, dict[str, Any]]] = []

	for item in filas_norm:
		codigo = normalizar_codigo(item.codigo)
		nombre = normalizar_nombre(item.nombre)

		codigo_valido = True
		if not codigo:
			errores.append(f"Fila {item.fila}: el código de cuenta está vacío.")
			codigo_valido = False
		elif not codigo.isascii() or not codigo.isdigit():
			errores.append(f"Fila {item.fila}: el código «{codigo}» debe contener solo dígitos.")
			codigo_valido = False

		if codigo_valido and codigo[0] in excluidas:
			excluidas_conteo[codigo[0]] += 1
			if len(codigo) == 1 and codigo not in nombres_raiz_excluidas and nombre:
				nombres_raiz_excluidas[codigo] = nombre
			continue

		if not nombre:
			errores.append(f"Fila {item.fila}: el nombre de cuenta está vacío.")

		if not codigo_valido:
			continue

		if codigo in vistos:
			errores.append(
				f"Fila {item.fila}: el código «{codigo}» está repetido (primera aparición en fila {vistos[codigo]})."
			)
			continue

		vistos[codigo] = item.fila
		activas.append((item.fila, codigo, nombre, item.extras))

	if not activas:
		if excluidas_conteo:
			errores.append("No quedaron cuentas por importar tras excluir las clases indicadas.")
		resumen = _resumen_vacio()
		resumen["clases_excluidas"] = [
			{"clase": clase, "total_cuentas": excluidas_conteo[clase]} for clase in sorted(excluidas_conteo)
		]
		resumen["clases_encontradas"] = [
			{
				"clase": clase,
				"nombre": nombres_raiz_excluidas.get(clase, ""),
				"tipo_raiz": None,
				"excluida": True,
				"tiene_mapa": False,
				"total_cuentas": excluidas_conteo[clase],
			}
			for clase in sorted(excluidas_conteo)
		]
		return ResultadoCatalogo(
			valido=False,
			cuentas=[],
			arbol={},
			resumen=resumen,
			errores=errores,
			muestra=[],
		)

	codigos_existentes = {codigo for _, codigo, _, _ in activas}
	madres: dict[str, str | None] = {}
	for fila_num, codigo, nombre, _ in activas:
		madre = buscar_madre(codigo, codigos_existentes)
		madres[codigo] = madre
		if len(codigo) > 1 and madre is None:
			etiqueta = f"{codigo} - {nombre}" if nombre else codigo
			errores.append(f"Fila {fila_num}: la cuenta «{etiqueta}» no tiene cuenta madre.")

	padres = {madre for madre in madres.values() if madre is not None}
	cache_niveles: dict[str, int] = {}

	cuentas: list[CuentaNormalizada] = []
	for fila_num, codigo, nombre, extras in activas:
		madre = madres[codigo]
		clase = codigo[0]
		tipo_raiz = mapa.get(clase)
		if len(codigo) == 1 and not tipo_raiz:
			errores.append(
				f"Fila {fila_num}: la clase «{codigo}» ({nombre}) no tiene tipo raíz configurado; "
				"asígnele un tipo raíz o exclúyala de la importación."
			)
		es_grupo = madre is None or codigo in padres
		nivel = _calcular_nivel(codigo, madres, cache_niveles)
		cuentas.append(
			CuentaNormalizada(
				fila=fila_num,
				codigo=codigo,
				nombre=nombre,
				clase=clase,
				madre=madre,
				es_grupo=es_grupo,
				tipo_raiz=tipo_raiz,
				nivel=nivel,
				extras=extras,
			)
		)

	por_nivel_conteo = Counter(c.nivel for c in cuentas)
	por_clase_conteo = Counter(c.clase for c in cuentas)
	nombres_raiz = {c.codigo: c.nombre for c in cuentas if len(c.codigo) == 1}
	todas_clases = sorted(set(por_clase_conteo) | set(excluidas_conteo))

	resumen = {
		"total_cuentas": len(cuentas),
		"grupos": sum(1 for c in cuentas if c.es_grupo),
		"detalle": sum(1 for c in cuentas if not c.es_grupo),
		"por_nivel": {nivel: por_nivel_conteo[nivel] for nivel in sorted(por_nivel_conteo)},
		"clases": [
			{
				"clase": clase,
				"nombre": nombres_raiz.get(clase, ""),
				"tipo_raiz": mapa.get(clase),
				"total_cuentas": por_clase_conteo[clase],
			}
			for clase in sorted(por_clase_conteo)
		],
		"clases_excluidas": [
			{"clase": clase, "total_cuentas": excluidas_conteo[clase]} for clase in sorted(excluidas_conteo)
		],
		"clases_encontradas": [
			{
				"clase": clase,
				"nombre": nombres_raiz.get(clase) or nombres_raiz_excluidas.get(clase, ""),
				"tipo_raiz": None if clase in excluidas else mapa.get(clase),
				"excluida": clase in excluidas,
				"tiene_mapa": False if clase in excluidas else (mapa.get(clase) is not None),
				"total_cuentas": por_clase_conteo.get(clase, 0) + excluidas_conteo.get(clase, 0),
			}
			for clase in todas_clases
		],
	}

	muestra = [
		{
			"codigo": c.codigo,
			"nombre": c.nombre,
			"madre": c.madre,
			"es_grupo": c.es_grupo,
			"tipo_raiz": c.tipo_raiz,
			"nivel": c.nivel,
		}
		for c in cuentas[:LIMITE_MUESTRA]
	]

	valido = len(errores) == 0
	arbol = construir_arbol(cuentas, moneda=moneda) if valido else {}

	return ResultadoCatalogo(
		valido=valido,
		cuentas=cuentas,
		arbol=arbol,
		resumen=resumen,
		errores=errores,
		muestra=muestra,
	)


def procesar_excel(
	contenido: bytes | bytearray,
	extension: str,
	*,
	moneda: str = "USD",
	mapa_clases: Mapping[Any, Any] | None = None,
	excluir_clases: Iterable[Any] | None = None,
) -> ResultadoCatalogo:
	"""Lee, normaliza, valida, resume y construye el árbol desde los bytes de un Excel."""
	try:
		filas = _leer_tabla_excel(contenido, extension)
	except CatalogoInvalido as exc:
		return ResultadoCatalogo(
			valido=False,
			cuentas=[],
			arbol={},
			resumen=_resumen_vacio(),
			errores=exc.errores,
			muestra=[],
			detalle_tecnico=exc.detalle_tecnico,
		)
	return procesar_filas(
		filas,
		moneda=moneda,
		mapa_clases=mapa_clases,
		excluir_clases=excluir_clases,
	)
