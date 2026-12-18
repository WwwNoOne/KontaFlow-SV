"""Funciones puras de formato, validación común y serialización CSV para los anexos del F-07.

No accede a Frappe ni a la base de datos. Todos los importes se manejan con ``Decimal``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from unicodedata import normalize

CERO = Decimal("0.00")
_CENTAVO = Decimal("0.01")

CLASE_DOCUMENTO_DTE = "4"

NIVEL_ERROR = "error"
NIVEL_AVISO = "aviso"

PAISES_CENTROAMERICA: frozenset[str] = frozenset(
	{
		"GUATEMALA",
		"HONDURAS",
		"EL SALVADOR",
		"NICARAGUA",
		"COSTA RICA",
	}
)

PERIODO_INICIO_RENTA_VENTAS: tuple[int, int] = (2025, 1)
PERIODO_INICIO_RENTA_COMPRAS: tuple[int, int] = (2024, 2)

_RE_SEPARADORES_ID = re.compile(r"[-/\s]+")
_RE_SOLO_NO_DIGITOS = re.compile(r"\D+")
_RE_CARACTERES_PROHIBIDOS_CSV = re.compile(r"[;\x00-\x1f\x7f-\x9f]")
_RE_ESPACIOS_REPETIDOS = re.compile(r"\s+")
_RE_ESPACIOS_Y_CONTROL = re.compile(r"[\s\x00-\x1f\x7f-\x9f]+")


def requiere_renta_ventas(anio_periodo: int, mes_periodo: int) -> bool:
	"""Indica si el período exige columnas de Renta en anexos de ventas (desde enero de 2025)."""
	return (anio_periodo, mes_periodo) >= PERIODO_INICIO_RENTA_VENTAS


def requiere_renta_compras(anio_periodo: int, mes_periodo: int) -> bool:
	"""Indica si el período exige columnas de Renta en anexos de compras (desde febrero de 2024)."""
	return (anio_periodo, mes_periodo) >= PERIODO_INICIO_RENTA_COMPRAS


def problema(nivel: str, mensaje: str, documento: str = "") -> dict[str, str]:
	"""Crea una entrada uniforme de error o aviso para la validación del anexo."""
	return {
		"nivel": nivel,
		"mensaje": mensaje,
		"documento": documento,
	}


def tiene_errores(problemas: Iterable[dict[str, str]]) -> bool:
	"""Devuelve ``True`` si la lista contiene al menos un problema de nivel error."""
	return any(p.get("nivel") == NIVEL_ERROR for p in problemas)


def a_fecha(valor: date | datetime | str) -> date:
	"""Convierte ``date``, ``datetime`` o texto ISO ``AAAA-MM-DD`` en ``date``."""
	if isinstance(valor, datetime):
		return valor.date()
	if isinstance(valor, date):
		return valor
	if isinstance(valor, str):
		return date.fromisoformat(valor.strip()[:10])
	raise ValueError(f"Fecha de emisión no válida: {valor!r}")


def clave_fecha_iso(valor: date | datetime | str | None) -> str:
	"""Clave ordenable ``AAAA-MM-DD`` para una fecha."""
	if valor is None or valor == "":
		return ""
	return a_fecha(valor).isoformat()


def clave_hora_hms(valor: time | timedelta | str | None) -> str:
	"""Normaliza una hora (``timedelta`` de MariaDB, ``time`` o ``str``) a ``HH:MM:SS``."""
	if valor is None or valor == "":
		return ""
	if isinstance(valor, time):
		return valor.strftime("%H:%M:%S")
	if isinstance(valor, timedelta):
		total = int(valor.total_seconds())
		horas, resto = divmod(total, 3600)
		minutos, segundos = divmod(resto, 60)
		return f"{horas:02d}:{minutos:02d}:{segundos:02d}"
	texto = str(valor).strip()
	partes = texto.split(":")
	if len(partes) >= 2 and all(p.isdigit() for p in partes[:2]):
		horas = int(partes[0])
		minutos = int(partes[1])
		segundos = (
			int(partes[2].split(".")[0]) if len(partes) >= 3 and partes[2].split(".")[0].isdigit() else 0
		)
		return f"{horas:02d}:{minutos:02d}:{segundos:02d}"
	return texto


def formatear_fecha_csv(valor: date | datetime | str | None) -> str:
	"""Formatea una fecha como ``DD/MM/AAAA`` para el CSV de Hacienda."""
	if valor is None or valor == "":
		return ""
	f = a_fecha(valor)
	return f"{f.day:02d}/{f.month:02d}/{f.year:04d}"


def a_decimal(valor: Decimal | int | str | None) -> Decimal:
	"""Convierte un valor numérico o texto en ``Decimal`` exacto; nunca acepta ``float``."""
	if valor is None or valor == "":
		return CERO
	if isinstance(valor, Decimal):
		return valor
	if isinstance(valor, int) and not isinstance(valor, bool):
		return Decimal(valor)
	if isinstance(valor, str):
		return Decimal(valor.strip() or "0")
	raise TypeError(f"Los importes deben ser Decimal, int o str (recibido: {type(valor).__name__}).")


def redondear_importe(valor: Decimal | int | str | None) -> Decimal:
	"""Redondea un importe a dos decimales (``ROUND_HALF_UP``) y normaliza ``-0.00`` a ``0.00``."""
	monto = a_decimal(valor).quantize(_CENTAVO, rounding=ROUND_HALF_UP)
	if monto == 0:
		return CERO
	return monto


def formatear_importe_csv(valor: Decimal | int | str | None) -> str:
	"""Formatea un importe en positivo, con punto decimal, dos decimales y sin separador de miles."""
	monto = redondear_importe(abs(a_decimal(valor)))
	return format(monto, "f")


def limpiar_identificador(valor: str | None) -> str:
	"""Elimina guiones, plecas y espacios de NIT, NRC, DUI, número de control o código de generación."""
	if not valor:
		return ""
	return _RE_SEPARADORES_ID.sub("", str(valor))


def solo_digitos(valor: str | None) -> str:
	"""Conserva únicamente los dígitos de una cadena."""
	if not valor:
		return ""
	return _RE_SOLO_NO_DIGITOS.sub("", str(valor))


def formatear_codigo_generacion(valor: str | None) -> str:
	"""Código de generación sin guiones, plecas ni espacios, en mayúsculas (32 caracteres)."""
	return limpiar_identificador(valor).upper()


def formatear_numero_control(valor: str | None) -> str:
	"""Número de control sin guiones, plecas ni espacios, en mayúsculas (28 caracteres)."""
	return limpiar_identificador(valor).upper()


def formatear_sello_recepcion(valor: str | None) -> str:
	"""Sello de recepción en mayúsculas y sin espacios ni caracteres de control."""
	if not valor:
		return ""
	return _RE_ESPACIOS_Y_CONTROL.sub("", str(valor)).upper()


def limpiar_texto_csv(valor: str | None) -> str:
	"""Sustituye ``;``, saltos de línea, tabuladores y caracteres de control por un espacio,
	colapsa espacios repetidos y recorta espacios al inicio y al final."""
	if not valor:
		return ""
	sin_prohibidos = _RE_CARACTERES_PROHIBIDOS_CSV.sub(" ", str(valor))
	return _RE_ESPACIOS_REPETIDOS.sub(" ", sin_prohibidos).strip()


def normalizar_nombre_pais(valor: str | None) -> str:
	"""Normaliza un nombre de país a mayúsculas sin tildes ni espacios repetidos."""
	if not valor:
		return ""
	sin_tildes = normalize("NFKD", str(valor)).encode("ascii", "ignore").decode("ascii")
	return " ".join(sin_tildes.upper().split())


def es_area_centroamericana(nombre_pais: str | None) -> bool:
	"""Indica si ``nombre_pais`` corresponde a Guatemala, Honduras, El Salvador, Nicaragua o Costa Rica."""
	return normalizar_nombre_pais(nombre_pais) in PAISES_CENTROAMERICA


def separar_nit_nrc_dui(
	tipo_documento: str | None,
	documento: str | None,
	nrc: str | None,
) -> tuple[str, str, str | None]:
	"""Separa la identificación de la contraparte para los anexos 1 y 3.

	Devuelve ``(nit_o_nrc, dui, mensaje_error)``.
	- Si el documento es DUI (tipo ``13`` o 9 dígitos): va en ``dui`` (exactamente 9 dígitos) y ``nit_o_nrc`` queda vacío.
	- Si hay otro documento (NIT): va en ``nit_o_nrc`` sin guiones ni plecas (exactamente 14 dígitos) y ``dui`` queda vacío.
	- Si no hay NIT ni DUI pero hay NRC: va el NRC solo con dígitos y sin ceros antepuestos en ``nit_o_nrc``.
	- Si no hay ninguno, o si no cumple el formato de dígitos/longitud: devuelve error.
	"""
	tipo = str(tipo_documento or "").strip()
	doc = limpiar_identificador(documento)
	nrc_limpio = limpiar_identificador(nrc)

	if doc:
		if tipo == "13":
			if not doc.isdigit() or len(doc) != 9:
				return "", doc, "El DUI de la contraparte debe tener exactamente 9 dígitos."
			return "", doc, None
		if doc.isdigit() and len(doc) == 9:
			return "", doc, None
		if not doc.isdigit():
			return doc, "", "El NIT de la contraparte debe contener solo dígitos."
		if len(doc) != 14:
			return doc, "", "El NIT de la contraparte debe tener exactamente 14 dígitos."
		return doc, "", None

	if nrc_limpio:
		if not nrc_limpio.isdigit():
			return nrc_limpio, "", "El NRC de la contraparte debe contener solo dígitos."
		return nrc_limpio, "", None

	return "", "", "Falta el NIT, el NRC o el DUI de la contraparte."


def validar_fecha_mismo_mes(
	fecha_emision: date | datetime | str | None,
	anio_periodo: int,
	mes_periodo: int,
) -> str | None:
	"""Comprueba que la fecha de emisión pertenezca al mes del período (anexos 1, 2 y 5)."""
	if not fecha_emision:
		return "Falta la fecha de emisión."
	f = a_fecha(fecha_emision)
	if f.year != anio_periodo or f.month != mes_periodo:
		return (
			f"La fecha de emisión ({formatear_fecha_csv(f)}) está fuera del período "
			f"{mes_periodo:02d}/{anio_periodo:04d}."
		)
	return None


def validar_fecha_periodo_venta(
	fecha_emision: date | datetime | str | None,
	anio_periodo: int,
	mes_periodo: int,
) -> str | None:
	"""En anexos de ventas (1 y 2), la fecha de emisión debe pertenecer al mes del período."""
	return validar_fecha_mismo_mes(fecha_emision, anio_periodo, mes_periodo)


def validar_fecha_periodo_compra(
	fecha_emision: date | datetime | str | None,
	anio_periodo: int,
	mes_periodo: int,
) -> str | None:
	"""En el anexo 3 (compras), se admite el mes del período y hasta tres meses antes (art. 63 LIVA)."""
	if not fecha_emision:
		return "Falta la fecha de emisión."
	f = a_fecha(fecha_emision)
	meses_antes = (anio_periodo - f.year) * 12 + (mes_periodo - f.month)
	if meses_antes < 0:
		return (
			f"La fecha de emisión ({formatear_fecha_csv(f)}) es posterior al período "
			f"{mes_periodo:02d}/{anio_periodo:04d}."
		)
	if meses_antes > 3:
		return (
			f"La fecha de emisión ({formatear_fecha_csv(f)}) supera el plazo de tres meses "
			f"anteriores al período {mes_periodo:02d}/{anio_periodo:04d}."
		)
	return None


def validar_windows_1252(valores: Iterable[str]) -> str | None:
	"""Comprueba que todos los textos de una fila puedan codificarse en Windows-1252."""
	for valor in valores:
		if not valor:
			continue
		try:
			str(valor).encode("cp1252")
		except UnicodeEncodeError as exc:
			caracter = str(valor)[exc.start : exc.end]
			return f"El texto contiene un carácter no admitido en Windows-1252 («{caracter}»)."
	return None


def serializar_csv(filas_csv: Sequence[Sequence[str]]) -> bytes:
	"""Serializa las filas del anexo en CSV (separador ``;``, sin encabezados, CRLF, Windows-1252).

	Un anexo sin filas devuelve ``b""`` (0 bytes).
	"""
	if not filas_csv:
		return b""
	lineas = [";".join(str(campo) for campo in fila) for fila in filas_csv]
	texto = "\r\n".join(lineas) + "\r\n"
	return texto.encode("cp1252")
