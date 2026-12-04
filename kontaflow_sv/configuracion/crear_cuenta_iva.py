"""Creación asistida de la cuenta «IVA crédito fiscal» cuando falta en el catálogo.

El núcleo de este módulo son funciones puras (sin base de datos) que detectan si la
empresa ya tiene la cuenta, calculan las opciones válidas (cuenta de mayor ``1106``/``1107``
o subcuenta bajo «Pagos anticipados» / «Impuestos por recuperar») y validan la elección.
La capa de servicio lee de ``Account`` / ``Company``, crea la cuenta con ``doc.insert()``
sin ``ignore_permissions`` y, opcionalmente, la asigna a ``kf_cuenta_iva_credito`` dentro
de un savepoint atómico.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from kontaflow_sv.catalogo_cuentas.nucleo import buscar_madre
from kontaflow_sv.configuracion.cuentas_enlace import (
	_EXCLUSIONES_IVA_CREDITO,
	_verificar_acceso_empresa,
	aplicar_cuentas_enlace_empresa,
	normalizar_nombre_cuenta,
)

FORMAS_VALIDAS: tuple[str, ...] = ("mayor", "subcuenta")
CODIGOS_BASE_MAYOR: tuple[str, ...] = ("1106", "1107")
NOMBRE_CUENTA_SIN_TILDE = "IVA CREDITO FISCAL"
NOMBRE_CUENTA_CON_TILDE = "IVA CRÉDITO FISCAL"

_MARCADORES_DETECCION_IVA_CREDITO: tuple[str, ...] = ("IVA CREDITO FISCAL", "CREDITO FISCAL")
_MARCADORES_MADRE_SUBCUENTA: tuple[str, ...] = ("PAGOS ANTICIPADOS", "IMPUESTOS POR RECUPERAR")
_RE_CUENTA_11XX = re.compile(r"^11(?!00)\d{2,}$")
_RE_GRUPO_11_CEROS = re.compile(r"^110*$")


@dataclass(frozen=True)
class _NodoCuenta:
	name: str
	codigo: str
	nombre: str
	nombre_normalizado: str
	parent_account: str
	is_group: bool
	root_type: str
	company: str
	disabled: bool


def _texto(valor: Any) -> str:
	if valor is None:
		return ""
	return str(valor).strip()


def _es_solo_digitos(texto: str) -> bool:
	return bool(texto) and texto.isascii() and texto.isdigit()


def _clave_sin_ceros_finales(codigo: str) -> str:
	"""Normaliza un código numérico quitando ceros finales (``110600`` -> ``1106``)."""
	if not _es_solo_digitos(codigo):
		return codigo
	return codigo.rstrip("0") or "0"


def _esta_codigo_ocupado(
	candidato: str,
	codigos_ocupados: set[str],
	codigos_ocupados_sin_ceros: set[str],
) -> bool:
	"""Indica si ``candidato`` coincide con un código existente exacto o tras quitar ceros finales."""
	if candidato in codigos_ocupados:
		return True
	return _clave_sin_ceros_finales(candidato) in codigos_ocupados_sin_ceros


def _longitud_dominante(longitudes: Iterable[int], por_defecto: int = 4) -> int:
	"""Devuelve la longitud más frecuente; en empate, elige la mayor longitud (determinista)."""
	conteo = Counter(longitudes)
	if not conteo:
		return por_defecto
	return max(conteo.items(), key=lambda par: (par[1], par[0]))[0]


def _contiene_alguno(texto: str, marcadores: Iterable[str]) -> bool:
	return any(marcador in texto for marcador in marcadores)


def _catalogo_usa_tildes(nodos: Iterable[_NodoCuenta]) -> bool:
	"""Devuelve ``True`` si alguna cuenta del catálogo usa tilde aguda (á, é, í, ó, ú)."""
	for nodo in nodos:
		if "\u0301" in unicodedata.normalize("NFD", nodo.nombre):
			return True
	return False


def _inferir_abreviatura(nodos: Iterable[_NodoCuenta]) -> str:
	"""Infiere la abreviatura de empresa a partir de los ``name`` de ERPNext."""
	for nodo in nodos:
		if not nodo.name or not nodo.nombre:
			continue
		if nodo.codigo:
			prefijo = f"{nodo.codigo} - {nodo.nombre} - "
			if nodo.name.startswith(prefijo):
				sufijo = nodo.name[len(prefijo) :].strip()
				if sufijo:
					return sufijo
		prefijo_sin_codigo = f"{nodo.nombre} - "
		if nodo.name.startswith(prefijo_sin_codigo):
			sufijo = nodo.name[len(prefijo_sin_codigo) :].strip()
			if sufijo:
				return sufijo
	return ""


def formatear_nombre_cuenta_erpnext(codigo: str, nombre: str, abbr: str = "") -> str:
	"""Reproduce ``get_autoname_with_number`` de ERPNext para predecir ``Account.name``."""
	partes: list[str] = []
	codigo_limpio = _texto(codigo)
	nombre_limpio = _texto(nombre)
	abbr_limpio = _texto(abbr)
	if codigo_limpio:
		partes.append(codigo_limpio)
	if nombre_limpio:
		partes.append(nombre_limpio)
	if abbr_limpio:
		partes.append(abbr_limpio)
	return " - ".join(partes)


def _preparar_nodos(cuentas: Iterable[Mapping[str, Any]]) -> list[_NodoCuenta]:
	nodos: list[_NodoCuenta] = []
	for fila in cuentas:
		codigo = _texto(fila.get("account_number") if "account_number" in fila else fila.get("codigo"))
		nombre = _texto(fila.get("account_name") if "account_name" in fila else fila.get("nombre"))
		parent_account = _texto(fila.get("parent_account") if "parent_account" in fila else fila.get("madre"))
		root_type = _texto(fila.get("root_type") if "root_type" in fila else fila.get("tipo_raiz"))
		company = _texto(fila.get("company"))
		name = _texto(fila.get("name")) or (f"{codigo} - {nombre}" if codigo and nombre else codigo or nombre)
		if not name:
			continue
		nodos.append(
			_NodoCuenta(
				name=name,
				codigo=codigo,
				nombre=nombre,
				nombre_normalizado=normalizar_nombre_cuenta(nombre),
				parent_account=parent_account,
				is_group=bool(int(bool(fila.get("is_group") or fila.get("es_grupo")))),
				root_type=root_type,
				company=company,
				disabled=bool(int(bool(fila.get("disabled")))),
			)
		)
	return nodos


def _resolver_padre(
	nodo: _NodoCuenta,
	nodos_por_name: Mapping[str, _NodoCuenta],
	grupos_por_codigo: Mapping[str, _NodoCuenta],
	codigos_grupos: set[str],
) -> _NodoCuenta | None:
	if nodo.parent_account:
		padre = nodos_por_name.get(nodo.parent_account) or grupos_por_codigo.get(nodo.parent_account)
		if padre is not None:
			return padre
	if nodo.codigo and codigos_grupos:
		codigo_madre = buscar_madre(nodo.codigo, codigos_grupos)
		if codigo_madre is not None:
			return grupos_por_codigo.get(codigo_madre)
	return None


def _detectar_iva_credito_existente(nodos: Iterable[_NodoCuenta]) -> list[_NodoCuenta]:
	"""Detecta cuentas activas de detalle en Asset que ya representan IVA crédito fiscal."""
	existentes: list[_NodoCuenta] = []
	for nodo in nodos:
		if nodo.is_group or nodo.disabled or nodo.root_type != "Asset":
			continue
		if _contiene_alguno(nodo.nombre_normalizado, _EXCLUSIONES_IVA_CREDITO):
			continue
		if _contiene_alguno(nodo.nombre_normalizado, _MARCADORES_DETECCION_IVA_CREDITO):
			existentes.append(nodo)
	return sorted(existentes, key=lambda n: (n.codigo, n.name))


def _detectar_grupos_iva_credito(nodos: Iterable[_NodoCuenta]) -> list[_NodoCuenta]:
	"""Detecta grupos activos en Asset cuyo nombre normalizado corresponde a IVA crédito fiscal."""
	grupos: list[_NodoCuenta] = []
	for nodo in nodos:
		if not nodo.is_group or nodo.disabled or nodo.root_type != "Asset":
			continue
		if _contiene_alguno(nodo.nombre_normalizado, _EXCLUSIONES_IVA_CREDITO):
			continue
		if _contiene_alguno(nodo.nombre_normalizado, _MARCADORES_DETECCION_IVA_CREDITO):
			grupos.append(nodo)
	return sorted(grupos, key=lambda n: (n.codigo, n.name))


def _buscar_madre_activo_corriente(
	nodos: list[_NodoCuenta],
	nodos_por_name: Mapping[str, _NodoCuenta],
	grupos_por_codigo: Mapping[str, _NodoCuenta],
	codigos_grupos: set[str],
) -> _NodoCuenta | None:
	"""Encuentra el grupo del activo corriente: madre común de las cuentas ``11xx``."""
	conteo_madres: Counter[str] = Counter()
	candidatos_por_name: dict[str, _NodoCuenta] = {}

	for nodo in nodos:
		if nodo.disabled or nodo.root_type != "Asset":
			continue
		if not _RE_CUENTA_11XX.match(nodo.codigo):
			continue
		padre = _resolver_padre(nodo, nodos_por_name, grupos_por_codigo, codigos_grupos)
		if padre is None or not padre.is_group or padre.disabled or padre.root_type != "Asset":
			continue
		if _RE_CUENTA_11XX.match(padre.codigo):
			continue
		conteo_madres[padre.name] += 1
		candidatos_por_name[padre.name] = padre

	if conteo_madres:
		# Si hay un grupo con código «11» o «110...» entre las madres de cuentas 11xx, se prioriza;
		# en caso contrario, el que más cuentas 11xx directas agrupa.
		elegido = max(
			candidatos_por_name.values(),
			key=lambda g: (
				1 if _RE_GRUPO_11_CEROS.match(g.codigo) else 0,
				conteo_madres[g.name],
				-len(g.codigo),
			),
		)
		return elegido

	# Respaldo: grupo activo Asset con código «11» (o «1100...») aunque aún no tenga hijas 11xx.
	grupos_11 = [
		n
		for n in nodos
		if n.is_group and not n.disabled and n.root_type == "Asset" and _RE_GRUPO_11_CEROS.match(n.codigo)
	]
	if grupos_11:
		return min(grupos_11, key=lambda g: (len(g.codigo), g.name))

	return None


def _hijos_directos(
	madre: _NodoCuenta,
	nodos: list[_NodoCuenta],
	nodos_por_name: Mapping[str, _NodoCuenta],
	grupos_por_codigo: Mapping[str, _NodoCuenta],
	codigos_grupos: set[str],
) -> list[_NodoCuenta]:
	hijos: list[_NodoCuenta] = []
	for nodo in nodos:
		if nodo.name == madre.name:
			continue
		padre = _resolver_padre(nodo, nodos_por_name, grupos_por_codigo, codigos_grupos)
		if padre is not None and padre.name == madre.name:
			hijos.append(nodo)
	return hijos


def _calcular_opcion_mayor(
	nodos: list[_NodoCuenta],
	nodos_por_name: Mapping[str, _NodoCuenta],
	grupos_por_codigo: Mapping[str, _NodoCuenta],
	codigos_grupos: set[str],
	codigos_ocupados: set[str],
	codigos_ocupados_sin_ceros: set[str],
	nombre_cuenta: str,
	abbr: str,
) -> tuple[dict[str, Any] | None, list[str]]:
	avisos: list[str] = []
	madre = _buscar_madre_activo_corriente(nodos, nodos_por_name, grupos_por_codigo, codigos_grupos)
	if madre is None:
		avisos.append(
			"La forma «mayor» no está disponible: no se encontró el grupo del activo corriente "
			"(madre común de las cuentas 11xx)."
		)
		return None, avisos

	hermanas = _hijos_directos(madre, nodos, nodos_por_name, grupos_por_codigo, codigos_grupos)
	longitudes = [len(h.codigo) for h in hermanas if _es_solo_digitos(h.codigo) and len(h.codigo) >= 4]
	longitud = _longitud_dominante(longitudes, por_defecto=4)

	candidatos = [(base, base.ljust(longitud, "0")) for base in CODIGOS_BASE_MAYOR]
	for _base, codigo in candidatos:
		if not _esta_codigo_ocupado(codigo, codigos_ocupados, codigos_ocupados_sin_ceros):
			return (
				{
					"forma": "mayor",
					"madre": madre.name,
					"codigo": codigo,
					"nombre": nombre_cuenta,
					"nombre_cuenta_erpnext": formatear_nombre_cuenta_erpnext(codigo, nombre_cuenta, abbr),
				},
				avisos,
			)

	codigos_txt = " y ".join(codigo for _, codigo in candidatos)
	avisos.append(f"La forma «mayor» no está disponible: los códigos {codigos_txt} ya están ocupados.")
	return None, avisos


def _ceros_pares_finales(codigo: str) -> int:
	ceros = 0
	pos = len(codigo)
	while pos >= 2 and codigo[pos - 2 : pos] == "00":
		ceros += 2
		pos -= 2
	return ceros


def _prefijo_madre_subcuenta(codigo_madre: str, longitud: int) -> str | None:
	"""Devuelve el prefijo que deben compartir las subcuentas de ``longitud`` dígitos bajo ``codigo_madre``."""
	if not _es_solo_digitos(codigo_madre):
		return None
	if longitud > len(codigo_madre):
		return codigo_madre
	if longitud == len(codigo_madre):
		ceros = _ceros_pares_finales(codigo_madre)
		if ceros > 0:
			return codigo_madre[: len(codigo_madre) - ceros]
	return None


def _candidato_subcuenta_libre(
	candidato: str,
	prefijo: str,
	madre_codigo: str,
	codigos_grupos: set[str],
	codigos_ocupados: set[str],
	codigos_ocupados_sin_ceros: set[str],
) -> bool:
	if _esta_codigo_ocupado(candidato, codigos_ocupados, codigos_ocupados_sin_ceros):
		return False
	madre_estructural = buscar_madre(candidato, codigos_grupos)
	if (
		madre_estructural is not None
		and madre_estructural != madre_codigo
		and len(madre_estructural) >= len(prefijo)
	):
		return False
	return True


def _buscar_codigo_subcuenta_en_rango(
	prefijo: str,
	longitud: int,
	paso: int,
	inicio_preferido: int,
	madre_codigo: str,
	codigos_grupos: set[str],
	codigos_ocupados: set[str],
	codigos_ocupados_sin_ceros: set[str],
) -> str | None:
	inicio_rango = int(prefijo.ljust(longitud, "0")) + paso
	fin_rango = int(prefijo.ljust(longitud, "9"))
	limite_digitos = (10**longitud) - 1

	actual = max(inicio_preferido, inicio_rango)
	while actual <= limite_digitos:
		candidato = str(actual).zfill(longitud)
		if not candidato.startswith(prefijo):
			break
		if _candidato_subcuenta_libre(
			candidato,
			prefijo,
			madre_codigo,
			codigos_grupos,
			codigos_ocupados,
			codigos_ocupados_sin_ceros,
		):
			return candidato
		actual += paso

	tope_hueco = min(inicio_preferido - paso, fin_rango)
	actual = inicio_rango
	while actual <= tope_hueco:
		candidato = str(actual).zfill(longitud)
		if not candidato.startswith(prefijo):
			break
		if _candidato_subcuenta_libre(
			candidato,
			prefijo,
			madre_codigo,
			codigos_grupos,
			codigos_ocupados,
			codigos_ocupados_sin_ceros,
		):
			return candidato
		actual += paso

	return None


def _siguiente_codigo_subcuenta(
	madre: _NodoCuenta,
	nodos: list[_NodoCuenta],
	nodos_por_name: Mapping[str, _NodoCuenta],
	grupos_por_codigo: Mapping[str, _NodoCuenta],
	codigos_grupos: set[str],
	codigos_ocupados: set[str],
	codigos_ocupados_sin_ceros: set[str],
) -> tuple[str | None, str | None]:
	if not _es_solo_digitos(madre.codigo):
		return (
			None,
			f"La forma «subcuenta» bajo «{madre.name}» no está disponible: "
			"la cuenta madre no tiene código numérico.",
		)

	hijas = _hijos_directos(madre, nodos, nodos_por_name, grupos_por_codigo, codigos_grupos)
	codigos_hijas = [h.codigo for h in hijas if _es_solo_digitos(h.codigo)]

	if codigos_hijas:
		longitud = _longitud_dominante(len(c) for c in codigos_hijas)
		prefijo = _prefijo_madre_subcuenta(madre.codigo, longitud)
		if prefijo is None:
			return (
				None,
				f"La forma «subcuenta» bajo «{madre.name}» no está disponible: "
				f"el código «{madre.codigo}» no admite subcuentas de {longitud} dígitos.",
			)
		mismo_largo = [c for c in codigos_hijas if len(c) == longitud]
		ceros_comunes = min(_ceros_pares_finales(c) for c in mismo_largo)
		if longitud <= len(prefijo) + ceros_comunes:
			ceros_comunes = 0
		paso = 10**ceros_comunes
		hijas_en_rango = [c for c in mismo_largo if c.startswith(prefijo)]
		inicio_preferido = (
			max(int(c) for c in hijas_en_rango) + paso
			if hijas_en_rango
			else int(prefijo.ljust(longitud, "0")) + paso
		)
		candidato = _buscar_codigo_subcuenta_en_rango(
			prefijo,
			longitud,
			paso,
			inicio_preferido,
			madre.codigo,
			codigos_grupos,
			codigos_ocupados,
			codigos_ocupados_sin_ceros,
		)
		if candidato is None:
			return (
				None,
				f"La forma «subcuenta» bajo «{madre.name}» no está disponible: "
				f"no hay códigos libres dentro del rango de «{prefijo}».",
			)
		return candidato, None

	# Sin hijas: respetar el patrón de niveles del catálogo usando grupos hermanos con hijas.
	padre_de_madre = _resolver_padre(madre, nodos_por_name, grupos_por_codigo, codigos_grupos)
	longitudes_hijas_hermanas: list[int] = []
	for nodo in nodos:
		if not nodo.is_group or nodo.name == madre.name or not _es_solo_digitos(nodo.codigo):
			continue
		mismo_nivel = len(nodo.codigo) == len(madre.codigo)
		if padre_de_madre is not None:
			padre_nodo = _resolver_padre(nodo, nodos_por_name, grupos_por_codigo, codigos_grupos)
			if padre_nodo is None or padre_nodo.name != padre_de_madre.name:
				continue
		elif not mismo_nivel:
			continue
		hijas_hermana = _hijos_directos(nodo, nodos, nodos_por_name, grupos_por_codigo, codigos_grupos)
		for hija in hijas_hermana:
			if _es_solo_digitos(hija.codigo):
				longitudes_hijas_hermanas.append(len(hija.codigo))

	if longitudes_hijas_hermanas:
		longitud_objetivo = _longitud_dominante(longitudes_hijas_hermanas)
		if longitud_objetivo == len(madre.codigo) and madre.codigo.endswith("00"):
			longitud = longitud_objetivo
		elif longitud_objetivo > len(madre.codigo):
			longitud = longitud_objetivo
		else:
			longitud = len(madre.codigo) + 2
	else:
		longitud = len(madre.codigo) + 2

	prefijo = _prefijo_madre_subcuenta(madre.codigo, longitud)
	if prefijo is None:
		return (
			None,
			f"La forma «subcuenta» bajo «{madre.name}» no está disponible: "
			f"el código «{madre.codigo}» no admite subcuentas de {longitud} dígitos.",
		)
	inicio_preferido = int(prefijo.ljust(longitud, "0")) + 1
	candidato = _buscar_codigo_subcuenta_en_rango(
		prefijo,
		longitud,
		1,
		inicio_preferido,
		madre.codigo,
		codigos_grupos,
		codigos_ocupados,
		codigos_ocupados_sin_ceros,
	)
	if candidato is None:
		return (
			None,
			f"La forma «subcuenta» bajo «{madre.name}» no está disponible: "
			f"no hay códigos libres dentro del rango de «{prefijo}».",
		)
	return candidato, None


def opciones_cuenta_iva_credito(
	cuentas: Iterable[Mapping[str, Any]],
	*,
	abbr: str | None = None,
) -> dict[str, Any]:
	"""Calcula si ya existe «IVA crédito fiscal» y, si falta, las opciones válidas para crearla.

	Función pura (sin base de datos). Nunca elige una opción por su cuenta cuando hay más de una.
	"""
	nodos = _preparar_nodos(cuentas)
	existentes = _detectar_iva_credito_existente(nodos)

	if existentes:
		primera = existentes[0]
		lista_existentes = [
			{
				"name": n.name,
				"codigo": n.codigo,
				"nombre": n.nombre,
				"madre": n.parent_account,
			}
			for n in existentes
		]
		return {
			"ya_existe": True,
			"cuenta_existente": lista_existentes[0],
			"cuentas_existentes": lista_existentes,
			"opciones": [],
			"avisos": [f"La empresa ya tiene la cuenta de IVA crédito fiscal «{primera.name}»."],
		}

	abbr_resuelta = _texto(abbr) or _inferir_abreviatura(nodos)
	nombre_cuenta = NOMBRE_CUENTA_CON_TILDE if _catalogo_usa_tildes(nodos) else NOMBRE_CUENTA_SIN_TILDE
	codigos_ocupados = {n.codigo for n in nodos if n.codigo}
	codigos_ocupados_sin_ceros = {_clave_sin_ceros_finales(c) for c in codigos_ocupados}
	nodos_por_name = {n.name: n for n in nodos}
	grupos_por_codigo = {n.codigo: n for n in nodos if n.is_group and n.codigo and not n.disabled}
	codigos_grupos = set(grupos_por_codigo)

	opciones: list[dict[str, Any]] = []
	avisos: list[str] = []

	for grupo_iva in _detectar_grupos_iva_credito(nodos):
		avisos.append(
			f"Existe el grupo «{grupo_iva.name}», pero es una cuenta de grupo (no de detalle), "
			"por lo que no cuenta como IVA crédito fiscal para el papel."
		)

	opcion_mayor, avisos_mayor = _calcular_opcion_mayor(
		nodos,
		nodos_por_name,
		grupos_por_codigo,
		codigos_grupos,
		codigos_ocupados,
		codigos_ocupados_sin_ceros,
		nombre_cuenta,
		abbr_resuelta,
	)
	if opcion_mayor is not None:
		opciones.append(opcion_mayor)
	avisos.extend(avisos_mayor)

	grupos_subcuenta: list[_NodoCuenta] = []
	detalles_no_grupo: list[_NodoCuenta] = []
	for nodo in nodos:
		if nodo.disabled or nodo.root_type != "Asset":
			continue
		if not _contiene_alguno(nodo.nombre_normalizado, _MARCADORES_MADRE_SUBCUENTA):
			continue
		if nodo.is_group:
			grupos_subcuenta.append(nodo)
		else:
			detalles_no_grupo.append(nodo)

	for grupo in sorted(grupos_subcuenta, key=lambda n: (n.codigo, n.name)):
		codigo_sub, motivo_sub = _siguiente_codigo_subcuenta(
			grupo,
			nodos,
			nodos_por_name,
			grupos_por_codigo,
			codigos_grupos,
			codigos_ocupados,
			codigos_ocupados_sin_ceros,
		)
		if codigo_sub is None:
			avisos.append(
				motivo_sub
				or f"No se pudo determinar un código libre para subcuenta bajo el grupo «{grupo.name}»."
			)
			continue
		opciones.append(
			{
				"forma": "subcuenta",
				"madre": grupo.name,
				"codigo": codigo_sub,
				"nombre": nombre_cuenta,
				"nombre_cuenta_erpnext": formatear_nombre_cuenta_erpnext(
					codigo_sub, nombre_cuenta, abbr_resuelta
				),
			}
		)

	for detalle in sorted(detalles_no_grupo, key=lambda n: (n.codigo, n.name)):
		avisos.append(
			f"La cuenta «{detalle.name}» existe solo como cuenta de detalle (no es grupo): "
			"no es IVA crédito fiscal ni se ofrece como madre ni se convierte en grupo."
		)

	return {
		"ya_existe": False,
		"cuenta_existente": None,
		"cuentas_existentes": [],
		"opciones": opciones,
		"avisos": avisos,
	}


def seleccionar_opcion_cuenta_iva(
	plan: Mapping[str, Any],
	forma: str,
	madre: str | None = None,
) -> dict[str, Any]:
	"""Valida ``forma`` y ``madre`` contra las opciones calculadas por ``opciones_cuenta_iva_credito``.

	Función pura: lanza ``ValueError`` con mensaje en español si la selección no es válida.
	"""
	forma_norm = _texto(forma).lower()
	if forma_norm not in FORMAS_VALIDAS:
		validas = " o ".join(f"«{f}»" for f in FORMAS_VALIDAS)
		raise ValueError(f"La forma «{forma}» no es válida; use {validas}.")

	opciones: list[dict[str, Any]] = list(plan.get("opciones") or [])
	opciones_forma = [op for op in opciones if op.get("forma") == forma_norm]

	if forma_norm == "mayor":
		if not opciones_forma:
			detalle = " ".join(plan.get("avisos") or [])
			mensaje = "La forma «mayor» no está disponible para este catálogo."
			if detalle:
				mensaje = f"{mensaje} {detalle}"
			raise ValueError(mensaje)
		opcion = opciones_forma[0]
		madre_norm = _texto(madre)
		if madre_norm and madre_norm != opcion["madre"]:
			raise ValueError(
				f"La cuenta madre «{madre_norm}» no coincide con la opción «mayor» disponible "
				f"(«{opcion['madre']}»)."
			)
		return opcion

	madre_norm = _texto(madre)
	if not madre_norm:
		raise ValueError(
			"Para la forma «subcuenta» debe indicar la cuenta madre (parámetro madre) "
			"entre las opciones disponibles."
		)

	for opcion in opciones_forma:
		if opcion.get("madre") == madre_norm:
			return opcion

	raise ValueError(
		f"La cuenta madre «{madre_norm}» no está entre las opciones disponibles para la forma «subcuenta»."
	)


def crear_cuenta_iva_credito(
	company: str,
	forma: str,
	madre: str | None = None,
	confirmar: int | bool = 0,
	asignar: int | bool = 1,
) -> dict[str, Any]:
	"""Previsualiza (``confirmar=0``) o crea (``confirmar=1``) la cuenta «IVA crédito fiscal».

	Con ``confirmar=1`` inserta la cuenta con ``doc.insert()`` (sin ``ignore_permissions``)
	y, si ``asignar=1``, la asigna a ``kf_cuenta_iva_credito`` usando
	``aplicar_cuentas_enlace_empresa``. Todo corre dentro de un savepoint atómico.
	"""
	import frappe
	from frappe.utils import cint

	_verificar_acceso_empresa(company)

	forma_norm = _texto(forma).lower()
	if forma_norm not in FORMAS_VALIDAS:
		validas = " o ".join(f"«{f}»" for f in FORMAS_VALIDAS)
		frappe.throw(
			f"La forma «{forma}» no es válida; use {validas}.",
			exc=frappe.ValidationError,
		)

	cuentas_db = frappe.get_all(
		"Account",
		filters={"company": company},
		fields=[
			"name",
			"account_number",
			"account_name",
			"parent_account",
			"is_group",
			"root_type",
			"company",
			"disabled",
		],
		limit_page_length=0,
	)
	abbr = frappe.get_cached_value("Company", company, "abbr") or ""
	plan = opciones_cuenta_iva_credito(cuentas_db, abbr=abbr)

	if plan["ya_existe"]:
		existente = plan["cuenta_existente"]
		kf_actual = frappe.db.get_value("Company", company, "kf_cuenta_iva_credito") or None
		return {
			"creada": False,
			"ya_existe": True,
			"company": company,
			"cuenta": existente["name"],
			"cuenta_existente": existente,
			"kf_cuenta_iva_credito": kf_actual,
			"opcion": None,
			"opciones": [],
			"avisos": plan["avisos"],
			"asignada": False,
			"mensaje": f"La empresa «{company}» ya tiene la cuenta de IVA crédito fiscal «{existente['name']}».",
		}

	try:
		opcion = seleccionar_opcion_cuenta_iva(plan, forma_norm, madre=madre)
	except ValueError as exc:
		frappe.throw(str(exc), exc=frappe.ValidationError)

	if not cint(confirmar):
		return {
			"creada": False,
			"ya_existe": False,
			"company": company,
			"cuenta": opcion["nombre_cuenta_erpnext"],
			"cuenta_existente": None,
			"opcion": opcion,
			"opciones": plan["opciones"],
			"avisos": plan["avisos"],
			"asignada": False,
		}

	moneda = frappe.get_cached_value("Company", company, "default_currency") or "USD"
	savepoint = "kf_crear_cuenta_iva_credito"
	frappe.db.savepoint(savepoint)
	asignada = False
	try:
		cuenta_doc = frappe.get_doc(
			{
				"doctype": "Account",
				"company": company,
				"parent_account": opcion["madre"],
				"account_number": opcion["codigo"],
				"account_name": opcion["nombre"],
				"is_group": 0,
				"root_type": "Asset",
				"account_type": "Tax",
				"account_currency": moneda,
			}
		)
		cuenta_doc.insert()

		if cint(asignar):
			aplicar_cuentas_enlace_empresa(
				company=company,
				cuentas={"iva_credito": cuenta_doc.name},
				confirmar=1,
			)
			asignada = True
	except Exception:
		frappe.db.rollback(save_point=savepoint)
		raise
	else:
		frappe.db.release_savepoint(savepoint)

	return {
		"creada": True,
		"ya_existe": False,
		"company": company,
		"cuenta": cuenta_doc.name,
		"cuenta_existente": None,
		"opcion": opcion,
		"opciones": plan["opciones"],
		"avisos": plan["avisos"],
		"asignada": asignada,
	}
