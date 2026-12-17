"""Utilidades internas de formato y orden para los libros de IVA de ventas."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from kontaflow_sv.periodo.reglas import MESES_ES

CERO = Decimal("0.00")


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
	"""Clave ordenable ``AAAA-MM-DD`` para una fecha de emisión."""
	if valor is None or valor == "":
		return ""
	return a_fecha(valor).isoformat()


def formatear_fecha_dmy(valor: date | datetime | str | None) -> str:
	"""Formatea una fecha como ``dd-mm-aaaa``."""
	if valor is None or valor == "":
		return ""
	f = a_fecha(valor)
	return f"{f.day:02d}-{f.month:02d}-{f.year:04d}"


def clave_hora_hms(valor: time | timedelta | str | None) -> str:
	"""Normaliza ``hora_emision`` (``timedelta`` de MariaDB, ``time`` o ``str``) a ``HH:MM:SS``."""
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


def observacion_fuera_de_periodo(fecha_emision: date | datetime | str | None, fuera_de_periodo) -> str:
	"""Texto de observación para un DTE marcado ``fuera_de_periodo``."""
	if not fuera_de_periodo or not fecha_emision:
		return ""
	f = a_fecha(fecha_emision)
	mes = MESES_ES[f.month - 1].lower()
	return f"Emitido en {mes} {f.year}: fuera de período"


def extraer_importes(
	registro: dict, campos: tuple[str, ...], importes_por_nombre: dict | None
) -> dict[str, Decimal]:
	"""Obtiene los importes ``Decimal`` del mapa exacto o directamente del diccionario del registro."""
	if importes_por_nombre is not None:
		origen = importes_por_nombre[registro["name"]]
		return {c: Decimal(str(origen.get(c, CERO))) for c in campos}
	return {c: Decimal(str(registro.get(c) if registro.get(c) is not None else CERO)) for c in campos}
