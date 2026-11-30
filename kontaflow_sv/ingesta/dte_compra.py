"""Lectura y validación de CCF v3/v4, notas de crédito y débito v4 y facturas de sujeto excluido v2.

Este módulo no depende de Frappe: recibe el JSON tal como llegó y devuelve un diccionario ya
validado o lanza ``DTEInvalido``. Todos los importes se leen como ``Decimal`` directamente del texto
del JSON, sin pasar por ``float``, para no perder exactitud.

Reglas (contrastadas con 71 CCF v3 reales; los datos reales no forman parte del repositorio):

* Se rechaza lo estructuralmente inválido: tipo o versión distintos, campos obligatorios ausentes,
  importes negativos, no numéricos o con más decimales de los que se pueden guardar, fechas
  inválidas, ``codigoGeneracion`` o ``numeroControl`` mal formados.
* Se rechazan los cuadres aritméticos que se cumplen en todos los documentos reales:
  totales del resumen frente a la suma de los ítems, y monto total frente a subtotal más tributos
  (tolerancia de 0.01, la del propio redondeo del DTE). Los tributos informativos de la sección 3
  de CAT-015 (C5, C6, C7, 19, ...) no se suman.
* Los importes no pueden ser negativos, salvo ``noGravado`` y ``totalNoGravado`` (abonos).
* Límites: 2000 ítems (``maxItems`` del esquema de CCF v3) y 2 MB por documento (límite provisional
  de KontaFlow, no del esquema fiscal).
* Los cuadres que fallan en documentos reales (IVA al 13 %) no se rechazan: quedan como
  advertencias en el registro.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
from dataclasses import dataclass, replace
from decimal import Decimal

from kontaflow_sv.ingesta.catalogos import TRIBUTOS_INFORMATIVOS, TRIBUTOS_RESUMEN

TIPO_DTE = "03"
TIPO_FSE = "14"

TOLERANCIA = Decimal("0.01")
LIMITE_IMPORTE = Decimal("1e10")
LIMITE_FSE = Decimal("1e11")
DECIMALES_RESUMEN = 2
DECIMALES_ITEM = 8
MAX_BYTES = 2_000_000

_RE_CODIGO_GENERACION = re.compile(r"^[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}$")
_RE_FECHA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_RE_HORA = re.compile(r"^\d{2}:\d{2}:\d{2}$")


@dataclass(frozen=True)
class PerfilVersion:
	"""Validaciones y nombres de campos que dependen del tipo y versión del DTE.

	El resto del parser es común: importes, cuadres, tributos y normalización no dependen de la versión.
	"""

	version: int
	re_numero_control: re.Pattern
	formato_numero_control: str
	max_nombre: dict  # largo máximo de ``nombre`` por parte
	max_descripcion_item: int
	max_descripcion_tributo: int
	# Clave del JSON de cada campo del resumen que cambió de nombre; ``None`` si la versión ya no lo trae
	clave_iva_percibido: str | None
	clave_iva_retenido: str | None
	clave_retencion_renta: str | None
	monto_total_positivo: bool  # v3: exclusiveMinimum 0; v4: minimum 0
	# v4: los importes del resumen que el esquema marca como obligatorios deben venir presentes y ser
	# numéricos (no ``null``). Si se tolerara su ausencia valdrían 0 en silencio: un v4 con los nombres
	# de v3 (``ivaRete1``) perdería la retención. v3 conserva su tolerancia histórica (valen 0).
	resumen_importes_obligatorios: bool
	tipo_dte: str = TIPO_DTE


PERFIL_V3 = PerfilVersion(
	version=3,
	re_numero_control=re.compile(r"^DTE-03-[A-Z0-9]{8}-[0-9]{15}$"),
	formato_numero_control="DTE-03-XXXXXXXX-###############",
	max_nombre={"emisor": 200, "receptor": 250},
	max_descripcion_item=1000,
	max_descripcion_tributo=150,
	clave_iva_percibido="ivaPerci1",
	clave_iva_retenido="ivaRete1",
	clave_retencion_renta="reteRenta",
	monto_total_positivo=True,
	resumen_importes_obligatorios=False,
)
PERFIL_V4 = PerfilVersion(
	version=4,
	re_numero_control=re.compile(r"^DTE-03-[MBSP][0-9]{3}P[0-9]{3}-[0-9]{15}$"),
	formato_numero_control="DTE-03-(M|B|S|P)###P###-###############",
	max_nombre={"emisor": 250, "receptor": 250},
	max_descripcion_item=1500,
	max_descripcion_tributo=300,
	clave_iva_percibido="ivaPerci",
	clave_iva_retenido="ivaRete",
	clave_retencion_renta=None,  # v4 eliminó reteRenta del resumen
	monto_total_positivo=False,
	resumen_importes_obligatorios=True,
)
PERFILES = {perfil.version: perfil for perfil in (PERFIL_V3, PERFIL_V4)}


def _perfil_con_tipo(tipo: str) -> PerfilVersion:
	return replace(
		PERFIL_V4,
		tipo_dte=tipo,
		re_numero_control=re.compile(rf"^DTE-{tipo}-[MBSP][0-9]{{3}}P[0-9]{{3}}-[0-9]{{15}}$"),
		formato_numero_control=f"DTE-{tipo}-(M|B|S|P)###P###-###############",
	)


_PERFILES_POR_TIPO = {
	TIPO_DTE: PERFILES,
	"05": {4: _perfil_con_tipo("05")},
	"06": {4: _perfil_con_tipo("06")},
	TIPO_FSE: {2: replace(_perfil_con_tipo(TIPO_FSE), version=2)},
}


# Nombres con los que el sello de recepción llega en el JSON recibido. Solo se acepta como dato
# opcional cuando es texto; el resto de variantes (objetos de respuesta de Hacienda) se ignoran.
_CLAVES_SELLO = ("selloRecibido", "selloRecepcion", "SelloRecepcion")
_ADVERTENCIA_SOBRE_DTE_JSON = "El DTE venía dentro de un sobre dteJson; se procesó el documento interior."


_CAMPOS_RAIZ_FSE = {
	"identificacion",
	"emisor",
	"receptor",
	"cuerpoDocumento",
	"resumen",
	"apendice",
	*_CLAVES_SELLO,
}
_CAMPOS_IDENTIFICACION_FSE = {
	"version",
	"ambiente",
	"tipoDte",
	"numeroControl",
	"codigoGeneracion",
	"tipoModelo",
	"tipoOperacion",
	"tipoContingencia",
	"motivoContin",
	"fecEmi",
	"horEmi",
	"tipoMoneda",
}
_CAMPOS_EMISOR_FSE = {
	"nit",
	"nrc",
	"nombre",
	"codActividad",
	"descActividad",
	"direccion",
	"telefono",
	"codEstable",
	"codPuntoVenta",
	"correo",
}
_CAMPOS_PROVEEDOR_FSE = {
	"tipoDocumento",
	"numDocumento",
	"nombre",
	"codActividad",
	"descActividad",
	"direccion",
	"telefono",
	"correo",
}
_CAMPOS_ITEM_FSE = {
	"numItem",
	"tipoItem",
	"cantidad",
	"codigo",
	"uniMedida",
	"descripcion",
	"precioUni",
	"montoDescu",
	"compra",
}
_CAMPOS_RESUMEN_FSE = {
	"totalCompra",
	"descu",
	"totalDescu",
	"subTotal",
	"reteRenta",
	"totalPagar",
	"totalLetras",
	"condicionOperacion",
	"pagos",
	"observaciones",
}


class DTEInvalido(ValueError):
	"""El documento no cumple las reglas de ingesta. El mensaje indica el campo y el motivo."""


def digitos(valor) -> str:
	"""Solo los dígitos de un NIT/DUI, para comparar sin importar guiones ni espacios."""
	return re.sub(r"\D", "", str(valor or ""))


def normalizar_codigo_generacion(valor) -> str:
	return str(valor or "").strip().upper()


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------


def _rechazar_constante(nombre):
	raise DTEInvalido(f"El JSON contiene un valor no permitido: {nombre}")


def leer_json(crudo) -> dict:
	"""Decodifica el JSON con importes decimales exactos. ``crudo`` es ``str`` o ``bytes``."""
	if isinstance(crudo, (bytes, bytearray, str)) and len(crudo) > MAX_BYTES:
		raise DTEInvalido(f"El DTE supera el tamaño máximo de {MAX_BYTES // 1_000_000} MB")
	if isinstance(crudo, (bytes, bytearray)):
		try:
			texto = bytes(crudo).decode("utf-8-sig")
		except UnicodeDecodeError as e:
			raise DTEInvalido("El archivo no está codificado en UTF-8") from e
	elif isinstance(crudo, str):
		texto = crudo.lstrip("﻿")
	else:
		raise DTEInvalido("El contenido del DTE debe ser texto o bytes")

	try:
		datos = json.loads(texto, parse_float=Decimal, parse_constant=_rechazar_constante)
	except json.JSONDecodeError as e:
		raise DTEInvalido(f"JSON inválido: {e.msg} (línea {e.lineno}, columna {e.colno})") from e
	except RecursionError as e:
		raise DTEInvalido("JSON inválido: anidamiento excesivo") from e

	if not isinstance(datos, dict):
		raise DTEInvalido("El JSON debe ser un objeto")
	return datos


def _leer_sello(origen: dict) -> str | None:
	for clave in _CLAVES_SELLO:
		valor = origen.get(clave)
		if isinstance(valor, str) and valor.strip():
			return valor.strip()[:100]
	return None


def _desenvolver(datos: dict) -> tuple[dict, dict | None]:
	"""Si el DTE llegó dentro de un sobre ``{"dteJson": {...}}``, devuelve ``(dte, sobre)``."""
	if "dteJson" not in datos:
		return datos, None
	if "identificacion" in datos:
		raise DTEInvalido("El JSON es ambiguo: no puede incluir identificacion y dteJson a la vez")
	interior = datos["dteJson"]
	if not isinstance(interior, dict):
		raise DTEInvalido("dteJson debe ser un objeto")
	return interior, datos


def hash_contenido(crudo) -> str:
	"""SHA-256 del contenido recibido, para distinguir un reenvío idéntico de uno distinto."""
	if isinstance(crudo, str):
		crudo = crudo.encode("utf-8")
	return hashlib.sha256(bytes(crudo)).hexdigest()


# ---------------------------------------------------------------------------
# Campos
# ---------------------------------------------------------------------------


def _objeto(padre: dict, clave: str, ruta: str) -> dict:
	valor = padre.get(clave)
	if not isinstance(valor, dict):
		raise DTEInvalido(f"Falta {ruta}{clave} o no es un objeto")
	return valor


def _texto(padre: dict, clave: str, ruta: str, *, obligatorio=True, max_largo=140) -> str | None:
	valor = padre.get(clave)
	if valor is None:
		if obligatorio:
			raise DTEInvalido(f"Falta {ruta}{clave}")
		return None
	if not isinstance(valor, str):
		raise DTEInvalido(f"{ruta}{clave} debe ser texto")
	valor = valor.strip()
	if obligatorio and not valor:
		raise DTEInvalido(f"{ruta}{clave} está vacío")
	if len(valor) > max_largo:
		raise DTEInvalido(f"{ruta}{clave} supera {max_largo} caracteres")
	return valor or None


def _entero(padre: dict, clave: str, ruta: str, *, obligatorio=True) -> int | None:
	valor = padre.get(clave)
	if valor is None:
		if obligatorio:
			raise DTEInvalido(f"Falta {ruta}{clave}")
		return None
	if isinstance(valor, bool) or not isinstance(valor, int):
		raise DTEInvalido(f"{ruta}{clave} debe ser un entero")
	return valor


def _escala(valor: Decimal) -> int:
	"""Cantidad de decimales **efectivos**: ``0.7500`` tiene escala 2, no 4.

	Los ceros finales no cambian el valor (``0.7500`` es múltiplo de 0.01, como pide el esquema), así que no
	cuentan. No se usa ``normalize()``: redondearía a la precisión del contexto y ocultaría dígitos de más.
	"""
	if valor == 0:
		return 0
	_, digitos_, exponente = valor.as_tuple()
	digitos_ = list(digitos_)
	while exponente < 0 and digitos_ and digitos_[-1] == 0:
		digitos_.pop()
		exponente += 1
	return max(0, -exponente)


def _importe(
	padre: dict,
	clave: str,
	ruta: str,
	*,
	decimales: int,
	obligatorio=False,
	positivo=False,
	permitir_negativo=False,
	limite=LIMITE_IMPORTE,
) -> Decimal:
	"""Importe exacto. Si falta y no es obligatorio vale 0. Nunca redondea: lo que no cabe se rechaza.

	``permitir_negativo`` es solo para los campos en que Hacienda admite el signo (abonos no gravados).
	"""
	valor = padre.get(clave)
	if valor is None:
		if obligatorio:
			raise DTEInvalido(f"Falta {ruta}{clave}")
		return Decimal(0)
	if isinstance(valor, bool) or not isinstance(valor, (int, Decimal)):
		raise DTEInvalido(f"{ruta}{clave} debe ser un número")
	valor = Decimal(valor)
	if valor < 0 and not permitir_negativo:
		raise DTEInvalido(f"{ruta}{clave} no puede ser negativo")
	if positivo and valor == 0:
		raise DTEInvalido(f"{ruta}{clave} debe ser mayor que cero")
	if abs(valor) >= limite:
		raise DTEInvalido(f"{ruta}{clave} excede el máximo permitido")
	if _escala(valor) > decimales:
		raise DTEInvalido(f"{ruta}{clave} tiene más de {decimales} decimales")
	# Frappe guarda los importes a través de float. Si el valor no sobrevive exactamente a esa ida y
	# vuelta (demasiados dígitos significativos), el campo guardaría un valor distinto del recibido.
	if Decimal(repr(float(valor))) != valor:
		raise DTEInvalido(f"{ruta}{clave} tiene demasiados dígitos para guardarse con exactitud")
	return valor


def _fecha(valor: str, ruta: str) -> datetime.date:
	if not _RE_FECHA.match(valor):
		raise DTEInvalido(f"{ruta} debe tener formato AAAA-MM-DD")
	try:
		return datetime.date.fromisoformat(valor)
	except ValueError as e:
		raise DTEInvalido(f"{ruta} no es una fecha válida") from e


def _hora(valor: str, ruta: str) -> str:
	if not _RE_HORA.match(valor):
		raise DTEInvalido(f"{ruta} debe tener formato HH:MM:SS")
	try:
		datetime.time.fromisoformat(valor)
	except ValueError as e:
		raise DTEInvalido(f"{ruta} no es una hora válida") from e
	return valor


def _parte(padre: dict, clave: str, perfil: PerfilVersion, *, clave_nit="nit") -> dict:
	"""Emisor o receptor: se conservan solo los datos fiscales necesarios para el borrador."""
	ruta = f"{clave}."
	obj = _objeto(padre, clave, "")
	if clave_nit == "numDocumento":
		_texto(obj, "tipoDocumento", ruta)
	nit = _texto(obj, clave_nit, ruta, max_largo=20)
	if len(digitos(nit)) not in (9, 14):
		raise DTEInvalido(f"{ruta}{clave_nit} debe tener 9 (DUI) o 14 dígitos")
	return {
		"nit": digitos(nit),
		"nrc": _texto(obj, "nrc", ruta, obligatorio=False, max_largo=20),
		"nombre": _texto(obj, "nombre", ruta, max_largo=perfil.max_nombre[clave]),
	}


# ---------------------------------------------------------------------------
# Documento completo
# ---------------------------------------------------------------------------


def _solo_campos(datos: dict, permitidos: set[str], ruta: str) -> None:
	sobrantes = sorted(datos.keys() - permitidos)
	if sobrantes:
		raise DTEInvalido(f"{ruta}{sobrantes[0]} no se admite en el DTE 14")


def _proveedor_fse(datos: dict, perfil: PerfilVersion) -> dict:
	proveedor = _objeto(datos, "receptor", "")
	_solo_campos(proveedor, _CAMPOS_PROVEEDOR_FSE, "receptor.")
	tipo_documento = _texto(proveedor, "tipoDocumento", "receptor.", max_largo=2)
	if tipo_documento not in ("13", "36"):
		raise DTEInvalido("receptor.tipoDocumento debe ser 13 (DUI) o 36 (NIT)")
	return {
		"nit": _texto(proveedor, "numDocumento", "receptor.", max_largo=20),
		"nombre": _texto(proveedor, "nombre", "receptor.", max_largo=perfil.max_nombre["receptor"]),
		"nrc": None,
		"tipo_documento": tipo_documento,
	}


# No se usa digitos(): descartaría letras y guiones de más y ocultaría el error de formato.
_FORMATO_DOCUMENTO_FSE = {
	"13": ("DUI", 9, re.compile(r"^(?:[0-9]{9}|[0-9]{8}-[0-9])$")),
	"36": ("NIT", 14, re.compile(r"^(?:[0-9]{14}|[0-9]{4}-[0-9]{6}-[0-9]{3}-[0-9])$")),
}


def _advertencias_fse(proveedor: dict, items: list[dict]) -> list[str]:
	advertencias = []
	for item in items:
		esperado = item["cantidad"] * item["precio_uni"] - item["monto_descu"]
		if abs(item["compra"] - esperado) > TOLERANCIA:
			advertencias.append(
				f"cuerpoDocumento[{item['num_item']}].compra ({item['compra']}) "
				f"no cuadra con cantidad * precioUni - montoDescu ({esperado})"
			)
	etiqueta, largo, patron = _FORMATO_DOCUMENTO_FSE[proveedor["tipo_documento"]]
	num_doc = proveedor["nit"]
	if not re.fullmatch(patron, num_doc):
		advertencias.append(
			f"receptor.numDocumento ({num_doc}) no tiene el formato de un {etiqueta} ({largo} dígitos)"
		)
	return advertencias


def _resumen_fse(res: dict, items: list[dict]) -> tuple[dict, list[str]]:
	_solo_campos(res, _CAMPOS_RESUMEN_FSE, "resumen.")

	def imp(clave):
		return _importe(
			res, clave, "resumen.", decimales=DECIMALES_RESUMEN, obligatorio=True, limite=LIMITE_FSE
		)

	compra = imp("totalCompra")
	descuento = imp("descu")
	descuentos = imp("totalDescu")
	subtotal = imp("subTotal")
	renta = imp("reteRenta")
	pagar = imp("totalPagar")
	cero = Decimal(0)
	for campo, valor, esperado in (
		("totalCompra", compra, sum((item["compra"] for item in items), cero)),
		("subTotal", subtotal, compra - descuento),
		("totalPagar", pagar, subtotal - renta),
	):
		if abs(valor - esperado) > TOLERANCIA:
			raise DTEInvalido(f"resumen.{campo} ({valor}) no cuadra con el importe esperado ({esperado})")

	advertencias = []
	descuentos_esperados = descuento + sum((item["monto_descu"] for item in items), cero)
	if abs(descuentos - descuentos_esperados) > TOLERANCIA:
		advertencias.append(
			f"resumen.totalDescu ({descuentos}) no cuadra con el importe esperado ({descuentos_esperados})"
		)
	resumen = {
		"total_compra": compra,
		"total_descuentos": descuentos,
		"descu_gravada": cero,
		"descu_exenta": cero,
		"descu_no_suj": cero,
		"sub_total": subtotal,
		"retencion_renta": renta,
		"total_pagar": pagar,
		"monto_total_operacion": subtotal,
		"total_gravada": cero,
		"total_exenta": cero,
		"total_no_suj": cero,
		"iva": cero,
	}
	return resumen, advertencias


def _documentos_relacionados(datos: dict) -> list[dict]:
	referencias = datos.get("documentoRelacionado")
	if not isinstance(referencias, list) or not 1 <= len(referencias) <= 50:
		raise DTEInvalido("documentoRelacionado debe ser una lista con 1 a 50 documentos")

	resultado = []
	for posicion, referencia in enumerate(referencias, start=1):
		ruta = f"documentoRelacionado[{posicion}]."
		if not isinstance(referencia, dict):
			raise DTEInvalido(f"documentoRelacionado[{posicion}] no es un objeto")
		normalizada = {
			"tipo_documento": _texto(referencia, "tipoDocumento", ruta),
			"tipo_generacion": _entero(referencia, "tipoGeneracion", ruta),
			"numero_documento": _texto(referencia, "numeroDocumento", ruta, max_largo=36),
			"fecha_emision": _fecha(_texto(referencia, "fechaEmision", ruta), f"{ruta}fechaEmision"),
		}
		# Una referencia repetida (tras recortar espacios) se guarda una sola vez.
		if normalizada not in resultado:
			resultado.append(normalizada)
	return resultado


def _parsear(datos: dict, perfil: PerfilVersion) -> dict:
	"""Valida el DTE ya decodificado según su perfil y devuelve sus datos normalizados.

	Devuelve un diccionario con: ``identificacion``, ``emisor``, ``receptor``, ``resumen``,
	``items``, ``tributos`` y ``advertencias``. Lanza ``DTEInvalido`` si algo no cumple.
	"""
	ident = _objeto(datos, "identificacion", "")
	tipo = ident.get("tipoDte")
	if tipo != perfil.tipo_dte:
		raise DTEInvalido(f"Solo se admite el tipo de DTE {perfil.tipo_dte} (recibido: {tipo!r})")
	version = ident.get("version")
	if isinstance(version, bool) or version != perfil.version or not isinstance(version, int):
		raise DTEInvalido(
			f"Solo se admite la versión {perfil.version} del DTE {perfil.tipo_dte} (recibida: {version!r})"
		)
	es_fse = tipo == TIPO_FSE
	es_nota = tipo in ("05", "06")
	if es_fse:
		_solo_campos(datos, _CAMPOS_RAIZ_FSE, "")
		_solo_campos(ident, _CAMPOS_IDENTIFICACION_FSE, "identificacion.")
		_solo_campos(_objeto(datos, "emisor", ""), _CAMPOS_EMISOR_FSE, "emisor.")

	codigo = normalizar_codigo_generacion(_texto(ident, "codigoGeneracion", "identificacion."))
	if not _RE_CODIGO_GENERACION.match(codigo):
		raise DTEInvalido("identificacion.codigoGeneracion no es un UUID válido")
	numero_control = _texto(ident, "numeroControl", "identificacion.", max_largo=31)
	if not perfil.re_numero_control.match(numero_control):
		raise DTEInvalido(f"identificacion.numeroControl no tiene el formato {perfil.formato_numero_control}")
	fecha = _fecha(_texto(ident, "fecEmi", "identificacion."), "identificacion.fecEmi")
	hora = _hora(_texto(ident, "horEmi", "identificacion."), "identificacion.horEmi")
	moneda = _texto(ident, "tipoMoneda", "identificacion.", max_largo=3)
	if moneda != "USD":
		raise DTEInvalido(f"Solo se admite moneda USD (recibida: {moneda!r})")
	ambiente = _texto(ident, "ambiente", "identificacion.", max_largo=2)
	if ambiente not in ("00", "01"):
		raise DTEInvalido(f"identificacion.ambiente debe ser 00 o 01 (recibido: {ambiente!r})")

	sello = _leer_sello(datos)

	emisor = _parte(datos, "emisor", perfil)
	if es_fse:
		emisor, receptor = _proveedor_fse(datos, perfil), emisor
		if digitos(emisor["nit"]) == receptor["nit"]:
			raise DTEInvalido("El proveedor del DTE 14 no puede ser la propia empresa emisora")
	else:
		receptor = _parte(datos, "receptor", perfil, clave_nit="numDocumento" if es_nota else "nit")
	relacionados = _documentos_relacionados(datos) if es_nota else []
	# Se compara el valor original (sin recortar): "00017 " no equivale a "00017".
	numeros_relacionados = (
		{ref["numeroDocumento"] for ref in datos["documentoRelacionado"]} if es_nota else set()
	)

	# --- Ítems
	cuerpo = datos.get("cuerpoDocumento")
	if not isinstance(cuerpo, list) or not cuerpo:
		raise DTEInvalido("cuerpoDocumento debe ser una lista con al menos un ítem")
	if len(cuerpo) > 2000:
		raise DTEInvalido("cuerpoDocumento supera el máximo de 2000 ítems")

	items = []
	limite_item = LIMITE_FSE if es_fse else LIMITE_IMPORTE
	for pos, it in enumerate(cuerpo, start=1):
		ruta = f"cuerpoDocumento[{pos}]."
		if not isinstance(it, dict):
			raise DTEInvalido(f"cuerpoDocumento[{pos}] no es un objeto")
		if es_fse:
			_solo_campos(it, _CAMPOS_ITEM_FSE, ruta)
		tributos_item = it.get("tributos")
		if tributos_item is not None and (
			not isinstance(tributos_item, list) or not all(isinstance(t, str) for t in tributos_item)
		):
			raise DTEInvalido(f"{ruta}tributos debe ser una lista de códigos")
		notas_item = {}
		num_item = _entero(it, "numItem", ruta)
		if es_nota:
			numero_documento = _texto(it, "numeroDocumento", ruta, max_largo=36)
			if it["numeroDocumento"] not in numeros_relacionados:
				raise DTEInvalido(
					f"El ítem {num_item} tiene numeroDocumento {it['numeroDocumento']!r} "
					"que no figura en documentoRelacionado"
				)
			notas_item["numero_documento"] = numero_documento
			for campo, clave in (
				("iva", "totalIva"),
				("iva_percibido", "ivaPerci"),
				("iva_retenido", "ivaRete"),
			):
				notas_item[campo] = _importe(it, clave, ruta, decimales=DECIMALES_ITEM, obligatorio=True)
		item = {
			"num_item": num_item,
			"tipo_item": _entero(it, "tipoItem", ruta),
			"codigo": _texto(it, "codigo", ruta, obligatorio=False, max_largo=25 if es_fse else 140),
			"descripcion": _texto(it, "descripcion", ruta, max_largo=perfil.max_descripcion_item),
			"uni_medida": _entero(it, "uniMedida", ruta),
			"cantidad": _importe(
				it,
				"cantidad",
				ruta,
				decimales=DECIMALES_ITEM,
				obligatorio=True,
				positivo=True,
				limite=limite_item,
			),
			"precio_uni": _importe(
				it, "precioUni", ruta, decimales=DECIMALES_ITEM, obligatorio=True, limite=limite_item
			),
			"monto_descu": _importe(
				it,
				"montoDescu",
				ruta,
				decimales=DECIMALES_ITEM,
				obligatorio=es_nota or es_fse,
				limite=limite_item,
			),
		}
		if es_fse:
			item["compra"] = _importe(
				it, "compra", ruta, decimales=DECIMALES_ITEM, obligatorio=True, limite=LIMITE_FSE
			)
			if not 1 <= num_item <= 2000 or item["uni_medida"] < 1:
				raise DTEInvalido(f"{ruta}numItem o uniMedida fuera de rango")
			items.append(item)
			continue
		item.update(
			{
				"venta_no_suj": _importe(
					it, "ventaNoSuj", ruta, decimales=DECIMALES_ITEM, obligatorio=es_nota
				),
				"venta_exenta": _importe(
					it, "ventaExenta", ruta, decimales=DECIMALES_ITEM, obligatorio=es_nota
				),
				"venta_gravada": _importe(
					it, "ventaGravada", ruta, decimales=DECIMALES_ITEM, obligatorio=es_nota
				),
				"no_gravado": _importe(
					it,
					"noGravado",
					ruta,
					decimales=DECIMALES_ITEM,
					permitir_negativo=True,
					obligatorio=es_nota,
				),
				"tributos": ",".join(tributos_item or []),
				**notas_item,
			}
		)
		items.append(item)
	numeros = [i["num_item"] for i in items]
	if len(set(numeros)) != len(numeros):
		raise DTEInvalido("cuerpoDocumento tiene números de ítem repetidos")

	res = _objeto(datos, "resumen", "")
	if es_fse:
		resumen, advertencias = _resumen_fse(res, items)
		advertencias.extend(_advertencias_fse(emisor, items))
		tributos = []
	else:
		resumen, tributos, advertencias = _resumen_fiscal(res, items, perfil)

	return {
		"identificacion": {
			"codigo_generacion": codigo,
			"numero_control": numero_control,
			"sello_recibido": sello,
			"fecha_emision": fecha,
			"hora_emision": hora,
			"tipo_dte": perfil.tipo_dte,
			"version": perfil.version,
			"moneda": moneda,
			"ambiente": ambiente,
		},
		"emisor": emisor,
		"receptor": receptor,
		"resumen": resumen,
		"items": items,
		"tributos": tributos,
		"advertencias": advertencias,
		**({"documentos_relacionados": relacionados} if es_nota else {}),
	}


def _resumen_fiscal(res: dict, items: list[dict], perfil: PerfilVersion) -> tuple[dict, list, list]:
	tipo = perfil.tipo_dte
	es_nota = tipo != TIPO_DTE

	def imp(clave, **kw):
		if clave is None:  # campo que esta versión ya no trae
			return Decimal(0)
		kw.setdefault("obligatorio", perfil.resumen_importes_obligatorios)
		return _importe(res, clave, "resumen.", decimales=DECIMALES_RESUMEN, **kw)

	resumen = {
		"total_no_suj": imp("totalNoSuj"),
		"total_exenta": imp("totalExenta"),
		"total_gravada": imp("totalGravada", obligatorio=True),
		"sub_total_ventas": imp("subTotalVentas"),
		"total_descuentos": imp("totalDescu"),
		"descu_gravada": imp(None if es_nota else "descuGravada"),
		"descu_exenta": imp(None if es_nota else "descuExenta"),
		"descu_no_suj": imp(None if es_nota else "descuNoSuj"),
		"sub_total": imp(None if es_nota else "subTotal", obligatorio=True),
		"iva_percibido": imp(perfil.clave_iva_percibido),
		"iva_retenido": imp(perfil.clave_iva_retenido),
		"retencion_renta": imp(perfil.clave_retencion_renta),
		"monto_total_operacion": imp(
			"montoTotalOperacion", obligatorio=True, positivo=perfil.monto_total_positivo
		),
		"total_no_gravado": imp("totalNoGravado", permitir_negativo=True),
		"total_pagar": imp("totalPagar", obligatorio=True),
	}
	if tipo == "06":
		if "numPagoElectronico" not in res:
			raise DTEInvalido("Falta resumen.numPagoElectronico")
		resumen["num_pago_electronico"] = _texto(
			res, "numPagoElectronico", "resumen.", obligatorio=False, max_largo=100
		)

	lista_tributos = res.get("tributos")
	if lista_tributos is None:
		lista_tributos = []
	if not isinstance(lista_tributos, list):
		raise DTEInvalido("resumen.tributos debe ser una lista")
	tributos = []
	for pos, t in enumerate(lista_tributos, start=1):
		ruta = f"resumen.tributos[{pos}]."
		if not isinstance(t, dict):
			raise DTEInvalido(f"resumen.tributos[{pos}] no es un objeto")
		tributos.append(
			{
				"codigo": _texto(t, "codigo", ruta, max_largo=10),
				"descripcion": _texto(
					t, "descripcion", ruta, obligatorio=False, max_largo=perfil.max_descripcion_tributo
				),
				"valor": _importe(t, "valor", ruta, decimales=DECIMALES_RESUMEN, obligatorio=True),
			}
		)

	# --- Cuadres que se cumplen en todos los documentos reales: se rechazan
	for campo_item, campo_resumen, etiqueta in (
		("venta_gravada", "total_gravada", "totalGravada"),
		("venta_exenta", "total_exenta", "totalExenta"),
		("venta_no_suj", "total_no_suj", "totalNoSuj"),
	):
		suma = sum((i[campo_item] for i in items), Decimal(0))
		if abs(suma - resumen[campo_resumen]) > TOLERANCIA:
			raise DTEInvalido(
				f"resumen.{etiqueta} ({resumen[campo_resumen]}) no cuadra con la suma de los ítems ({suma})"
			)
	if es_nota:
		suma_ventas = resumen["total_no_suj"] + resumen["total_exenta"] + resumen["total_gravada"]
		subtotal_ventas = resumen["sub_total_ventas"]
		if abs(subtotal_ventas - suma_ventas) > TOLERANCIA:
			raise DTEInvalido(
				f"resumen.subTotalVentas ({subtotal_ventas}) no cuadra con la suma de "
				f"totalNoSuj, totalExenta y totalGravada ({suma_ventas})"
			)
		resumen["sub_total"] = subtotal_ventas - resumen["total_descuentos"]
	iva_tributos = sum((t["valor"] for t in tributos if t["codigo"] == "20"), Decimal(0))
	iva = imp("totalIva") if es_nota else iva_tributos
	suma_tributos = sum(
		(
			t["valor"]
			for t in tributos
			if t["codigo"] not in TRIBUTOS_INFORMATIVOS and (not es_nota or t["codigo"] != "20")
		),
		Decimal(0),
	)
	# En las notas totalIva es la fuente del IVA, incluso si el tributo 20 no está en la lista.
	esperado = resumen["sub_total"] + suma_tributos + (iva if es_nota else Decimal(0))
	if abs(esperado - resumen["monto_total_operacion"]) > TOLERANCIA:
		raise DTEInvalido(
			f"resumen.montoTotalOperacion ({resumen['monto_total_operacion']}) no cuadra con "
			f"subTotal más tributos ({esperado})"
		)

	# --- Cuadres que fallan en documentos reales: advertencias, no rechazo
	advertencias = []
	if not es_nota:
		for campo_descu, campo_total, etiqueta_descu, etiqueta_total in (
			("descu_gravada", "total_gravada", "descuGravada", "totalGravada"),
			("descu_exenta", "total_exenta", "descuExenta", "totalExenta"),
			("descu_no_suj", "total_no_suj", "descuNoSuj", "totalNoSuj"),
		):
			if resumen[campo_descu] > resumen[campo_total]:
				advertencias.append(
					f"resumen.{etiqueta_descu} ({resumen[campo_descu]}) supera "
					f"resumen.{etiqueta_total} ({resumen[campo_total]}); la base neta queda negativa."
				)
	iva_esperado = (resumen["total_gravada"] - resumen["descu_gravada"]) * Decimal("0.13")
	if not es_nota or not resumen["total_descuentos"]:
		# Las notas no desglosan el descuento gravado. Con descuento no se puede deducir esa base.
		if abs(iva_esperado - iva) > TOLERANCIA:
			origen_iva = "totalIva" if es_nota else "tributo 20"
			advertencias.append(
				f"El IVA ({origen_iva}) es {iva} y el 13 % de la venta gravada neta sería {iva_esperado:.4f}."
			)
	if es_nota and abs(sum((item["iva"] for item in items), Decimal(0)) - iva) > TOLERANCIA:
		advertencias.append("El IVA de resumen.totalIva no cuadra con la suma del IVA de los ítems.")
	if es_nota and any(t["codigo"] == "20" for t in tributos) and abs(iva_tributos - iva) > TOLERANCIA:
		advertencias.append("El IVA de resumen.totalIva no coincide con el tributo 20.")
	desconocidos = sorted({t["codigo"] for t in tributos} - TRIBUTOS_RESUMEN - TRIBUTOS_INFORMATIVOS)
	if desconocidos:
		advertencias.append(
			"Código(s) de tributo fuera de las secciones 1 y 3 de CAT-015, tratados como tributo que se suma: "
			+ ", ".join(desconocidos)
			+ "."
		)
	resumen["iva"] = iva
	return resumen, tributos, advertencias


def parsear_ccf_v3(crudo) -> dict:
	"""Valida un CCF v3 (``identificacion.version`` = 3)."""
	return _parsear(leer_json(crudo), PERFIL_V3)


def parsear_ccf_v4(crudo) -> dict:
	"""Valida un CCF v4 (``identificacion.version`` = 4)."""
	return _parsear(leer_json(crudo), PERFIL_V4)


def parsear_dte_compra(crudo) -> dict:
	"""Valida una sola lectura del JSON según el tipo de DTE y su versión."""
	datos, sobre = _desenvolver(leer_json(crudo))
	ident = _objeto(datos, "identificacion", "")
	tipo = ident.get("tipoDte")
	perfiles = _PERFILES_POR_TIPO.get(tipo) if isinstance(tipo, str) else None
	if perfiles is None:
		raise DTEInvalido(f"Solo se admite el tipo de DTE 03, 05, 06 o 14 (recibido: {tipo!r})")
	version = ident.get("version")
	perfil = perfiles.get(version) if type(version) is int else None
	if perfil is None:
		admitidas = ", ".join(str(v) for v in sorted(perfiles))
		raise DTEInvalido(
			f"La versión {version!r} del DTE {tipo} no está soportada (se admiten: {admitidas})"
		)
	resultado = _parsear(datos, perfil)
	if sobre is not None:
		if resultado["identificacion"]["sello_recibido"] is None:
			resultado["identificacion"]["sello_recibido"] = _leer_sello(sobre)
		resultado["advertencias"].append(_ADVERTENCIA_SOBRE_DTE_JSON)
	return resultado
