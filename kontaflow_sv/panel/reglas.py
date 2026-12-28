"""Reglas puras del panel del despacho (sin acceso a base de datos)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from kontaflow_sv.anexos_f07.resumen import (
	ESTADO_ANEXO_CON_ERRORES,
	ESTADO_ANEXO_DESCARGADO,
	ESTADO_ANEXO_VACIO,
	ESTADO_ANEXO_VALIDO,
)
from kontaflow_sv.bandeja.reglas import (
	ESTADO_CONTABILIZADO,
	ESTADO_DESCARTADO,
)
from kontaflow_sv.periodo.reglas import (
	ESTADO_ABIERTO,
	ESTADO_DECLARADO,
	ESTADO_EN_REVISION,
	MESES_ES,
	ErrorTransicion,
	validar_anio_mes,
)

TEXTO_SIN_MOVIMIENTOS = "Sin movimientos en el mes"
TEXTO_AL_DIA = "Al día"
TEXTO_FALTA_REMANENTE = "Falta remanente"
TEXTO_FALTA_EXCEDENTE = "Falta excedente"
TEXTO_GUION = "—"

ESTADOS_ATRASADOS_SIN_DECLARAR: frozenset[str] = frozenset({ESTADO_ABIERTO, ESTADO_EN_REVISION})
ESTADOS_ATRASADOS_SIN_CERRAR: frozenset[str] = frozenset({ESTADO_DECLARADO})
ESTADOS_ATRASADOS: frozenset[str] = ESTADOS_ATRASADOS_SIN_DECLARAR | ESTADOS_ATRASADOS_SIN_CERRAR
ESTADOS_EXCLUIDOS_ADVERTENCIAS: frozenset[str] = frozenset({ESTADO_CONTABILIZADO, ESTADO_DESCARTADO})

_PATRON_MES = re.compile(r"^(\d{4})-(\d{1,2})$")
_CERO = Decimal("0.00")


def mes_por_defecto(hoy: date | None = None) -> tuple[int, int]:
	"""Devuelve ``(anio, mes)`` del mes anterior al actual."""
	referencia = hoy or date.today()
	if referencia.month == 1:
		return referencia.year - 1, 12
	return referencia.year, referencia.month - 1


def formatear_mes(anio: int, mes: int) -> str:
	"""Formatea ``(anio, mes)`` como ``AAAA-MM``."""
	anio_int, mes_int = validar_anio_mes(anio, mes)
	return f"{anio_int:04d}-{mes_int:02d}"


def titulo_mes(anio: int, mes: int) -> str:
	"""Devuelve el título legible en español del mes, por ejemplo ``Noviembre 2026``."""
	anio_int, mes_int = validar_anio_mes(anio, mes)
	return f"{MESES_ES[mes_int - 1]} {anio_int}"


def parsear_mes(mes: str | None, *, hoy: date | None = None) -> tuple[int, int]:
	"""Normaliza ``mes`` (``AAAA-MM``) a ``(anio, mes)`` o devuelve el mes por defecto si viene vacío."""
	if mes is None:
		return mes_por_defecto(hoy)
	if not isinstance(mes, str):
		raise ValueError("Indique un mes válido en formato AAAA-MM.")
	texto = mes.strip()
	if not texto:
		return mes_por_defecto(hoy)
	coincidencia = _PATRON_MES.match(texto)
	if not coincidencia:
		raise ValueError("Indique un mes válido en formato AAAA-MM.")
	try:
		return validar_anio_mes(coincidencia.group(1), coincidencia.group(2))
	except ErrorTransicion as exc:
		raise ValueError(str(exc)) from exc


def evaluar_meses_atrasados(
	periodos_empresa: Iterable[Mapping[str, Any]],
	anio_elegido: int,
	mes_elegido: int,
) -> dict[str, Any]:
	"""Evalúa los períodos atrasados de una empresa respecto al mes elegido.

	Regla centralizada en una sola función pura: cuenta los períodos estrictamente
	anteriores a ``(anio_elegido, mes_elegido)`` que siguen sin declarar («Abierto»
	o «En revisión») o declarados sin cerrar («Declarado»). Es informativa y no
	supone un orden de cierre.
	"""
	anio_ref, mes_ref = validar_anio_mes(anio_elegido, mes_elegido)
	sin_declarar = 0
	sin_cerrar = 0

	for periodo in periodos_empresa or ():
		try:
			anio_p = int(periodo["anio"])
			mes_p = int(periodo["mes"])
		except KeyError, TypeError, ValueError:
			continue
		if (anio_p, mes_p) >= (anio_ref, mes_ref):
			continue
		estado = periodo.get("estado")
		if estado in ESTADOS_ATRASADOS_SIN_DECLARAR:
			sin_declarar += 1
		elif estado in ESTADOS_ATRASADOS_SIN_CERRAR:
			sin_cerrar += 1

	total = sin_declarar + sin_cerrar
	if total == 0:
		texto = TEXTO_AL_DIA
	else:
		partes: list[str] = []
		if sin_declarar > 0:
			partes.append(f"{sin_declarar} sin declarar")
		if sin_cerrar > 0:
			partes.append(f"{sin_cerrar} sin cerrar")
		texto = " · ".join(partes)

	return {
		"sin_declarar": sin_declarar,
		"sin_cerrar": sin_cerrar,
		"total": total,
		"al_dia": total == 0,
		"texto": texto,
	}


def _a_decimal(valor: Any) -> Decimal | None:
	if valor is None or valor == "":
		return None
	try:
		return Decimal(str(valor))
	except InvalidOperation, ValueError:
		return None


def formatear_iva_mes(estado_impuestos: Mapping[str, Any] | None) -> dict[str, str]:
	"""Formatea la celda «IVA del mes» a partir de la respuesta de ``estado_impuestos_periodo``."""
	if not estado_impuestos:
		return {"texto": TEXTO_GUION, "nivel": "neutro"}

	remanente = estado_impuestos.get("remanente") or {}
	excedente = estado_impuestos.get("excedente") or {}
	resumen = estado_impuestos.get("resumen") or {}

	if remanente.get("falta_indicar") or resumen.get("iva_mes") is None:
		return {"texto": TEXTO_FALTA_REMANENTE, "nivel": "bloqueo"}

	if excedente.get("falta_indicar") or resumen.get("iva_a_pagar") is None:
		return {"texto": TEXTO_FALTA_EXCEDENTE, "nivel": "bloqueo"}

	total_a_pagar = _a_decimal(resumen.get("total_a_pagar"))
	if total_a_pagar is None:
		total_a_pagar = _a_decimal(resumen.get("iva_a_pagar")) or _CERO
	remanente_siguiente = _a_decimal(resumen.get("remanente_siguiente")) or _CERO
	excedente_siguiente = _a_decimal(resumen.get("excedente_siguiente")) or _CERO

	if total_a_pagar > _CERO:
		return {"texto": f"A pagar ${total_a_pagar:,.2f}", "nivel": "normal"}
	if remanente_siguiente > _CERO and excedente_siguiente > _CERO:
		return {
			"texto": f"Remanente ${remanente_siguiente:,.2f} · Excedente ${excedente_siguiente:,.2f}",
			"nivel": "normal",
		}
	if remanente_siguiente > _CERO:
		return {"texto": f"Remanente ${remanente_siguiente:,.2f}", "nivel": "normal"}
	if excedente_siguiente > _CERO:
		return {"texto": f"Excedente ${excedente_siguiente:,.2f}", "nivel": "normal"}
	return {"texto": "A pagar $0.00", "nivel": "normal"}


def _pluralizar(cantidad: int, singular: str, plural: str) -> str:
	return f"{cantidad} {singular if cantidad == 1 else plural}"


def formatear_resumen_anexos(anexos: Iterable[Mapping[str, Any]] | None) -> dict[str, Any]:
	"""Resume el estado de los anexos 1, 2, 3 y 5 del F-07 priorizando los errores."""
	lista = list(anexos or ())
	if not lista:
		return {
			"texto": TEXTO_GUION,
			"nivel": "neutro",
			"primer_anexo_con_errores": None,
		}

	con_errores = 0
	descargados = 0
	validos = 0
	vacios = 0
	primer_anexo_con_errores: str | None = None

	for item in lista:
		estado = item.get("estado")
		if estado == ESTADO_ANEXO_CON_ERRORES:
			con_errores += 1
			if primer_anexo_con_errores is None and item.get("anexo"):
				primer_anexo_con_errores = str(item["anexo"])
		elif estado == ESTADO_ANEXO_DESCARGADO:
			descargados += 1
		elif estado == ESTADO_ANEXO_VALIDO:
			validos += 1
		elif estado == ESTADO_ANEXO_VACIO:
			vacios += 1

	if con_errores > 0:
		return {
			"texto": f"{con_errores} con errores",
			"nivel": "bloqueo",
			"primer_anexo_con_errores": primer_anexo_con_errores,
		}

	partes: list[str] = []
	if descargados > 0:
		partes.append(_pluralizar(descargados, "descargado", "descargados"))
	if validos > 0:
		partes.append(_pluralizar(validos, "por descargar", "por descargar"))
	if vacios > 0:
		partes.append(_pluralizar(vacios, "vacío", "vacíos"))

	if not partes:
		return {
			"texto": TEXTO_GUION,
			"nivel": "neutro",
			"primer_anexo_con_errores": None,
		}

	return {
		"texto": " · ".join(partes),
		"nivel": "normal",
		"primer_anexo_con_errores": None,
	}


def tiene_pendientes_fila(fila: Mapping[str, Any]) -> bool:
	"""Indica si la fila de una empresa tiene bloqueos, meses atrasados o DTE pendientes."""
	if fila.get("tiene_bloqueo"):
		return True
	if fila.get("iva_nivel") == "bloqueo" or fila.get("anexos_nivel") == "bloqueo":
		return True

	atrasados = fila.get("meses_atrasados")
	if isinstance(atrasados, Mapping) and int(atrasados.get("total") or 0) > 0:
		return True

	for clave in (
		"compras_por_revisar",
		"compras_por_contabilizar",
		"ventas_por_revisar",
		"ventas_por_contabilizar",
		"con_advertencias",
	):
		if int(fila.get(clave) or 0) > 0:
			return True

	return False


def ordenar_filas_panel(filas: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
	"""Ordena las empresas: primero las que tienen algo pendiente y luego por nombre."""
	return sorted(
		(dict(fila) for fila in filas),
		key=lambda fila: (
			0 if tiene_pendientes_fila(fila) else 1,
			str(fila.get("company_name") or fila.get("company") or "").casefold(),
		),
	)
