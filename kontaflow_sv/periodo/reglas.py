"""Reglas puras de períodos contables por empresa y mes (sin acceso a base de datos)."""

from __future__ import annotations

import calendar
import re
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from kontaflow_sv.libro_compras.signos import aplicar_signo, importes_netos
from kontaflow_sv.util_traduccion import _

ESTADO_ABIERTO = "Abierto"
ESTADO_EN_REVISION = "En revisión"
ESTADO_DECLARADO = "Declarado"
ESTADO_CERRADO = "Cerrado"

ESTADOS_VALIDOS: tuple[str, ...] = (
	ESTADO_ABIERTO,
	ESTADO_EN_REVISION,
	ESTADO_DECLARADO,
	ESTADO_CERRADO,
)
ESTADOS_ADMITEN_DTE: frozenset[str] = frozenset({ESTADO_ABIERTO, ESTADO_EN_REVISION})
ESTADOS_BLOQUEAN_DTE: frozenset[str] = frozenset({ESTADO_DECLARADO, ESTADO_CERRADO})

ROLES_REVISION: frozenset[str] = frozenset({"Accounts User", "Accounts Manager", "System Manager"})
ROLES_GESTION: frozenset[str] = frozenset({"Accounts Manager", "System Manager"})

MESES_ES: tuple[str, ...] = (
	"Enero",
	"Febrero",
	"Marzo",
	"Abril",
	"Mayo",
	"Junio",
	"Julio",
	"Agosto",
	"Septiembre",
	"Octubre",
	"Noviembre",
	"Diciembre",
)

CAMPOS_IMPORTES_CONGELADOS: tuple[str, ...] = (
	"total_gravada",
	"descu_gravada",
	"total_exenta",
	"descu_exenta",
	"total_no_suj",
	"descu_no_suj",
	"iva",
	"iva_percibido",
	"iva_retenido",
	"monto_total_operacion",
)

_CERO = Decimal("0.00")


class ErrorTransicion(ValueError):
	"""La transición o regla de período solicitada no es válida."""


class ErrorPermisoTransicion(PermissionError):
	"""El rol del usuario no tiene permiso para ejecutar la transición solicitada."""


@dataclass(frozen=True)
class ReglaTransicion:
	roles: frozenset[str]
	requiere_mes_terminado: bool = False
	requiere_motivo: bool = False


TRANSICIONES: dict[tuple[str, str], ReglaTransicion] = {
	(ESTADO_ABIERTO, ESTADO_EN_REVISION): ReglaTransicion(roles=ROLES_REVISION),
	(ESTADO_EN_REVISION, ESTADO_ABIERTO): ReglaTransicion(roles=ROLES_REVISION),
	(ESTADO_EN_REVISION, ESTADO_DECLARADO): ReglaTransicion(
		roles=ROLES_GESTION,
		requiere_mes_terminado=True,
	),
	(ESTADO_DECLARADO, ESTADO_CERRADO): ReglaTransicion(
		roles=ROLES_GESTION,
		requiere_mes_terminado=True,
	),
	(ESTADO_DECLARADO, ESTADO_EN_REVISION): ReglaTransicion(
		roles=ROLES_GESTION,
		requiere_motivo=True,
	),
	(ESTADO_CERRADO, ESTADO_EN_REVISION): ReglaTransicion(
		roles=ROLES_GESTION,
		requiere_motivo=True,
	),
}


def validar_anio_mes(anio: int | str, mes: int | str) -> tuple[int, int]:
	"""Valida y normaliza ``(anio, mes)`` como enteros dentro de rango."""
	if isinstance(anio, bool) or isinstance(mes, bool):
		raise ErrorTransicion("Indique un año y un mes válidos.")
	try:
		anio_int = int(anio)
		mes_int = int(mes)
	except (TypeError, ValueError) as exc:
		raise ErrorTransicion("Indique un año y un mes válidos.") from exc
	if not 1900 <= anio_int <= 9999:
		raise ErrorTransicion("El año indicado está fuera del rango admitido.")
	if not 1 <= mes_int <= 12:
		raise ErrorTransicion("El mes debe estar entre 1 y 12.")
	return anio_int, mes_int


def fechas_y_titulo_del_mes(anio: int | str, mes: int | str) -> tuple[date, date, str]:
	"""Devuelve ``(fecha_inicio, fecha_fin, titulo)`` en español para ``(anio, mes)``."""
	anio_int, mes_int = validar_anio_mes(anio, mes)
	ultimo_dia = calendar.monthrange(anio_int, mes_int)[1]
	fecha_inicio = date(anio_int, mes_int, 1)
	fecha_fin = date(anio_int, mes_int, ultimo_dia)
	titulo = f"{MESES_ES[mes_int - 1]} {anio_int}"
	return fecha_inicio, fecha_fin, titulo


def nombre_periodo(abreviatura: str, anio: int | str, mes: int | str) -> str:
	"""Identificador único ``<abreviatura>-<AAAA>-<MM>`` del período."""
	anio_int, mes_int = validar_anio_mes(anio, mes)
	return f"{abreviatura}-{anio_int:04d}-{mes_int:02d}"


def nombre_periodo_erpnext(anio: int | str, mes: int | str) -> str:
	"""``period_name`` del ``Accounting Period`` que KontaFlow administra en ERPNext."""
	anio_int, mes_int = validar_anio_mes(anio, mes)
	return f"KontaFlow {anio_int:04d}-{mes_int:02d}"


def mes_terminado(anio: int | str, mes: int | str, hoy: date) -> bool:
	"""``True`` solo si el último día del mes ya pasó respecto a ``hoy``."""
	_, fecha_fin, _ = fechas_y_titulo_del_mes(anio, mes)
	return hoy > fecha_fin


def es_reapertura(estado_actual: str, nuevo_estado: str) -> bool:
	"""Indica si la transición corresponde a reabrir un período declarado o cerrado."""
	return estado_actual in (ESTADO_DECLARADO, ESTADO_CERRADO) and nuevo_estado == ESTADO_EN_REVISION


def validar_transicion(
	estado_actual: str,
	nuevo_estado: str,
	roles_usuario: Collection[str],
	*,
	es_admin: bool = False,
	anio: int,
	mes: int,
	hoy: date,
	motivo: str = "",
) -> str:
	"""Valida una transición de estado y devuelve el motivo limpio.

	Lanza ``ErrorTransicion`` si la transición no existe, el mes no ha terminado o falta motivo;
	lanza ``ErrorPermisoTransicion`` si el usuario no tiene un rol autorizado.
	"""
	regla = TRANSICIONES.get((estado_actual, nuevo_estado))
	if regla is None:
		raise ErrorTransicion(f"No puede cambiar el período del estado «{estado_actual}» a «{nuevo_estado}».")

	if not es_admin and not (regla.roles & set(roles_usuario)):
		raise ErrorPermisoTransicion(
			f"Su rol no tiene permiso para cambiar el período de «{estado_actual}» a «{nuevo_estado}»."
		)

	if regla.requiere_mes_terminado and not mes_terminado(anio, mes, hoy):
		raise ErrorTransicion(f"No puede pasar a «{nuevo_estado}» un período cuyo mes aún no ha terminado.")

	motivo_limpio = motivo.strip() if isinstance(motivo, str) else ""
	if regla.requiere_motivo and not motivo_limpio:
		raise ErrorTransicion("Debe indicar un motivo para reabrir el período.")

	return motivo_limpio


def resolver_periodo_para_fecha(
	fecha_emision: date | str,
	obtener_estado: Callable[[int, int], str | None],
	*,
	max_meses: int = 240,
) -> tuple[int, int, bool]:
	"""Determina ``(anio, mes, fuera_de_periodo)`` para un DTE emitido en ``fecha_emision``.

	Por defecto corresponde al mes de emisión. Si ese período está ``Declarado`` o ``Cerrado``,
	avanza mes a mes hasta el primero que no exista o esté en ``Abierto`` / ``En revisión``
	y marca ``fuera_de_periodo = True``.
	"""
	if isinstance(fecha_emision, str):
		fecha = date.fromisoformat(fecha_emision)
	elif isinstance(fecha_emision, date):
		fecha = fecha_emision
	else:
		raise ErrorTransicion("La fecha de emisión no es válida.")

	anio, mes = fecha.year, fecha.month
	for _i in range(max_meses):
		estado = obtener_estado(anio, mes)
		if estado is None or estado in ESTADOS_ADMITEN_DTE:
			return anio, mes, (anio, mes) != (fecha.year, fecha.month)
		if mes == 12:
			anio, mes = anio + 1, 1
		else:
			mes += 1

	raise ErrorTransicion("No se encontró un período disponible para asignar el documento.")


def calcular_totales_dte(filas: Iterable[dict]) -> dict[str, int | Decimal]:
	"""Calcula los totales congelados del período aplicando ``importes_netos`` y ``aplicar_signo``."""
	cantidad = 0
	totales = {
		"total_gravado": _CERO,
		"total_exento": _CERO,
		"total_no_sujeto": _CERO,
		"iva_credito": _CERO,
		"iva_percibido": _CERO,
		"iva_retenido": _CERO,
		"monto_total_operacion": _CERO,
	}
	for fila in filas:
		cantidad += 1
		brutos = {campo: Decimal(str(fila.get(campo) or "0")) for campo in CAMPOS_IMPORTES_CONGELADOS}
		montos = aplicar_signo(fila.get("tipo_dte"), importes_netos(brutos))
		totales["total_gravado"] += montos["total_gravada"]
		totales["total_exento"] += montos["total_exenta"]
		totales["total_no_sujeto"] += montos["total_no_suj"]
		totales["iva_credito"] += montos["iva"]
		totales["iva_percibido"] += montos["iva_percibido"]
		totales["iva_retenido"] += montos["iva_retenido"]
		totales["monto_total_operacion"] += montos["monto_total_operacion"]
	return {"cantidad_dte": cantidad, **totales}


_PATRON_LIBRO_DEFINITIVO = re.compile(r"_definitivo(?:[a-f0-9]+)?\.xlsx$", re.IGNORECASE)


def es_nombre_libro_congelado(file_name: str | None) -> bool:
	"""``True`` si el nombre corresponde a un libro de compras definitivo congelado."""
	if not isinstance(file_name, str) or not file_name.strip():
		return False
	return bool(_PATRON_LIBRO_DEFINITIVO.search(file_name.strip()))


def confirmacion_coincide(confirmacion: str | None, titulo: str) -> bool:
	"""Compara la confirmación escrita con el título del período (sin mayúsculas ni espacios extremos)."""
	if not isinstance(confirmacion, str) or not isinstance(titulo, str):
		return False
	titulo_limpio = titulo.strip()
	if not titulo_limpio:
		return False
	return confirmacion.strip().casefold() == titulo_limpio.casefold()


def _mensaje_saldo_distinto(
	saldo: str,
	indicado: Decimal,
	anterior: Decimal,
	titulo_f07_anterior: str | None,
) -> str:
	montos = (f"{indicado:.2f}", f"{anterior:.2f}")
	if titulo_f07_anterior:
		if saldo == "excedente":
			mensaje = _("El excedente indicado ({0}) no coincide con el F-07 presentado de {1} ({2}).")
		else:
			mensaje = _("El remanente indicado ({0}) no coincide con el F-07 presentado de {1} ({2}).")
		return mensaje.format(montos[0], titulo_f07_anterior, montos[1])
	if saldo == "excedente":
		mensaje = _("El excedente indicado ({0}) no coincide con el del período anterior cerrado ({1}).")
	else:
		mensaje = _("El remanente indicado ({0}) no coincide con el del período anterior cerrado ({1}).")
	return mensaje.format(*montos)


def avisos_saldos_distintos(
	*,
	remanente_indicado: Decimal | None,
	remanente_anterior: Decimal | None,
	excedente_indicado: Decimal | None,
	excedente_anterior: Decimal | None,
	titulo_f07_anterior: str | None = None,
) -> list[str]:
	"""Avisa cuando un saldo indicado por el contador no coincide con el que dejó el mes anterior.

	``titulo_f07_anterior`` es el título del mes anterior si ese mes tiene un F-07 presentado; sin él, el
	saldo viene de un período cerrado antes de guardar versiones.
	"""
	return [
		_mensaje_saldo_distinto(saldo, indicado, anterior, titulo_f07_anterior)
		for saldo, indicado, anterior in (
			("remanente", remanente_indicado, remanente_anterior),
			("excedente", excedente_indicado, excedente_anterior),
		)
		if indicado is not None and anterior is not None and indicado != anterior
	]


def evaluar_verificacion_periodo(
	nuevo_estado: str,
	*,
	recibidos: int = 0,
	en_revision: int = 0,
	aprobados: int = 0,
	contabilizados_sin_clasificar: int = 0,
	contabilizados_sin_factura_valida: int = 0,
	fuera_de_periodo: int = 0,
	descartados: int = 0,
	cantidad_dte_libro: int = 0,
	iva_credito_libro: Decimal = _CERO,
	cantidad_dte_periodo: int | None = None,
	iva_credito_periodo: Decimal | None = None,
	ventas_recibidos: int = 0,
	ventas_en_revision: int = 0,
	ventas_aprobados: int = 0,
	ventas_contabilizados_sin_factura_valida: int = 0,
	ventas_fuera_de_periodo: int = 0,
	ventas_descartados: int = 0,
	anexos_con_errores: Iterable[str] = (),
	falta_remanente: bool = False,
	falta_excedente: bool = False,
	anexos_pendientes_descarga: Iterable[str] = (),
	falta_acuse: bool = False,
	remanente_indicado: Decimal | None = None,
	remanente_periodo_anterior_cerrado: Decimal | None = None,
	excedente_indicado: Decimal | None = None,
	excedente_periodo_anterior_cerrado: Decimal | None = None,
	titulo_f07_anterior: str | None = None,
) -> tuple[list[str], list[str]]:
	"""Evalúa las reglas puras de bloqueos y avisos para declarar o cerrar un período."""
	if nuevo_estado not in (ESTADO_DECLARADO, ESTADO_CERRADO):
		return [], []

	es_cierre = nuevo_estado == ESTADO_CERRADO
	bloqueos: list[str] = []
	avisos: list[str] = []

	sin_contabilizar = recibidos + en_revision + aprobados
	if sin_contabilizar > 0:
		partes: list[str] = []
		if recibidos == 1:
			partes.append(_("1 recibido"))
		elif recibidos > 1:
			partes.append(_("{0} recibidos").format(recibidos))
		if en_revision == 1:
			partes.append(_("1 en revisión"))
		elif en_revision > 1:
			partes.append(_("{0} en revisión").format(en_revision))
		if aprobados == 1:
			partes.append(_("1 aprobado"))
		elif aprobados > 1:
			partes.append(_("{0} aprobados").format(aprobados))
		detalle = ", ".join(partes)
		if sin_contabilizar == 1:
			if es_cierre:
				bloqueos.append(
					_(
						"Hay 1 DTE sin contabilizar en el período ({0}). "
						"Contabilícelo o descártelo antes de cerrar el período."
					).format(detalle)
				)
			else:
				bloqueos.append(
					_(
						"Hay 1 DTE sin contabilizar en el período ({0}). "
						"Contabilícelo o descártelo antes de declarar el período."
					).format(detalle)
				)
		else:
			if es_cierre:
				bloqueos.append(
					_(
						"Hay {0} DTE sin contabilizar en el período ({1}). "
						"Contabilícelos o descártelos antes de cerrar el período."
					).format(sin_contabilizar, detalle)
				)
			else:
				bloqueos.append(
					_(
						"Hay {0} DTE sin contabilizar en el período ({1}). "
						"Contabilícelos o descártelos antes de declarar el período."
					).format(sin_contabilizar, detalle)
				)

	if contabilizados_sin_clasificar == 1:
		if es_cierre:
			bloqueos.append(
				_(
					"Hay 1 DTE contabilizado sin clasificar para los anexos. "
					"Clasifíquelo antes de cerrar el período."
				)
			)
		else:
			bloqueos.append(
				_(
					"Hay 1 DTE contabilizado sin clasificar para los anexos. "
					"Clasifíquelo antes de declarar el período."
				)
			)
	elif contabilizados_sin_clasificar > 1:
		if es_cierre:
			bloqueos.append(
				_(
					"Hay {0} DTE contabilizados sin clasificar para los anexos. "
					"Clasifíquelos antes de cerrar el período."
				).format(contabilizados_sin_clasificar)
			)
		else:
			bloqueos.append(
				_(
					"Hay {0} DTE contabilizados sin clasificar para los anexos. "
					"Clasifíquelos antes de declarar el período."
				).format(contabilizados_sin_clasificar)
			)

	if contabilizados_sin_factura_valida == 1:
		if es_cierre:
			bloqueos.append(
				_(
					"Hay 1 DTE contabilizado sin factura de compra validada; "
					"revíselo antes de cerrar el período."
				)
			)
		else:
			bloqueos.append(
				_(
					"Hay 1 DTE contabilizado sin factura de compra validada; "
					"revíselo antes de declarar el período."
				)
			)
	elif contabilizados_sin_factura_valida > 1:
		if es_cierre:
			bloqueos.append(
				_(
					"Hay {0} DTE contabilizados sin factura de compra validada; "
					"revíselos antes de cerrar el período."
				).format(contabilizados_sin_factura_valida)
			)
		else:
			bloqueos.append(
				_(
					"Hay {0} DTE contabilizados sin factura de compra validada; "
					"revíselos antes de declarar el período."
				).format(contabilizados_sin_factura_valida)
			)

	if es_cierre and cantidad_dte_periodo is not None and iva_credito_periodo is not None:
		if cantidad_dte_libro != cantidad_dte_periodo or iva_credito_libro != iva_credito_periodo:
			bloqueos.append(
				_(
					"El libro de compras ({0} DTE, IVA {1}) no coincide con los totales del período "
					"({2} DTE, IVA {3}). No se puede cerrar."
				).format(
					cantidad_dte_libro,
					f"{iva_credito_libro:.2f}",
					cantidad_dte_periodo,
					f"{iva_credito_periodo:.2f}",
				)
			)

	if fuera_de_periodo > 0:
		avisos.append(_("{0} DTE fuera de período").format(fuera_de_periodo))

	if descartados == 1:
		avisos.append(_("1 DTE descartado no aparece en el libro"))
	elif descartados > 1:
		avisos.append(_("{0} DTE descartados no aparecen en el libro").format(descartados))

	if cantidad_dte_libro == 0:
		avisos.append(_("El libro de compras del período está vacío"))

	ventas_sin_contabilizar = ventas_recibidos + ventas_en_revision + ventas_aprobados
	if ventas_sin_contabilizar > 0:
		partes_ventas: list[str] = []
		if ventas_recibidos == 1:
			partes_ventas.append(_("1 recibido"))
		elif ventas_recibidos > 1:
			partes_ventas.append(_("{0} recibidos").format(ventas_recibidos))
		if ventas_en_revision == 1:
			partes_ventas.append(_("1 en revisión"))
		elif ventas_en_revision > 1:
			partes_ventas.append(_("{0} en revisión").format(ventas_en_revision))
		if ventas_aprobados == 1:
			partes_ventas.append(_("1 aprobado"))
		elif ventas_aprobados > 1:
			partes_ventas.append(_("{0} aprobados").format(ventas_aprobados))
		detalle_ventas = ", ".join(partes_ventas)
		if ventas_sin_contabilizar == 1:
			if es_cierre:
				bloqueos.append(
					_(
						"Hay 1 DTE de venta sin contabilizar en el período ({0}). "
						"Contabilícelo o descártelo antes de cerrar el período."
					).format(detalle_ventas)
				)
			else:
				bloqueos.append(
					_(
						"Hay 1 DTE de venta sin contabilizar en el período ({0}). "
						"Contabilícelo o descártelo antes de declarar el período."
					).format(detalle_ventas)
				)
		else:
			if es_cierre:
				bloqueos.append(
					_(
						"Hay {0} DTE de venta sin contabilizar en el período ({1}). "
						"Contabilícelos o descártelos antes de cerrar el período."
					).format(ventas_sin_contabilizar, detalle_ventas)
				)
			else:
				bloqueos.append(
					_(
						"Hay {0} DTE de venta sin contabilizar en el período ({1}). "
						"Contabilícelos o descártelos antes de declarar el período."
					).format(ventas_sin_contabilizar, detalle_ventas)
				)

	if ventas_contabilizados_sin_factura_valida == 1:
		if es_cierre:
			bloqueos.append(
				_(
					"Hay 1 DTE de venta contabilizado sin factura de venta validada; "
					"revíselo antes de cerrar el período."
				)
			)
		else:
			bloqueos.append(
				_(
					"Hay 1 DTE de venta contabilizado sin factura de venta validada; "
					"revíselo antes de declarar el período."
				)
			)
	elif ventas_contabilizados_sin_factura_valida > 1:
		if es_cierre:
			bloqueos.append(
				_(
					"Hay {0} DTE de venta contabilizados sin factura de venta validada; "
					"revíselos antes de cerrar el período."
				).format(ventas_contabilizados_sin_factura_valida)
			)
		else:
			bloqueos.append(
				_(
					"Hay {0} DTE de venta contabilizados sin factura de venta validada; "
					"revíselos antes de declarar el período."
				).format(ventas_contabilizados_sin_factura_valida)
			)

	if ventas_fuera_de_periodo > 0:
		avisos.append(_("{0} DTE de venta fuera de período").format(ventas_fuera_de_periodo))

	if ventas_descartados == 1:
		avisos.append(_("1 DTE de venta descartado"))
	elif ventas_descartados > 1:
		avisos.append(_("{0} DTE de venta descartados").format(ventas_descartados))

	for num_anexo in anexos_con_errores:
		if es_cierre:
			bloqueos.append(
				_("El anexo {0} del F-07 tiene errores; corríjalos antes de cerrar.").format(num_anexo)
			)
		else:
			bloqueos.append(
				_("El anexo {0} del F-07 tiene errores; corríjalos antes de declarar.").format(num_anexo)
			)

	if falta_remanente:
		bloqueos.append(
			_(
				"Indique el remanente de crédito fiscal del mes anterior (0.00 si no tiene) "
				"o cierre antes el período anterior."
			)
		)

	if falta_excedente:
		bloqueos.append(
			_("Indique el excedente de retenciones y percepciones del mes anterior (0.00 si no tiene).")
		)

	if not es_cierre:
		for num_anexo in anexos_pendientes_descarga:
			avisos.append(
				_(
					"El anexo {0} no se ha descargado desde su último cambio; "
					"verifique que subió al portal el archivo correcto."
				).format(num_anexo)
			)

	if es_cierre and falta_acuse:
		bloqueos.append(_("Registre el acuse del F-07 antes de cerrar el período."))

	# Con un F-07 presentado el aviso sale también al declarar: aún se puede corregir antes de presentar.
	if es_cierre or titulo_f07_anterior:
		avisos.extend(
			avisos_saldos_distintos(
				remanente_indicado=remanente_indicado,
				remanente_anterior=remanente_periodo_anterior_cerrado,
				excedente_indicado=excedente_indicado,
				excedente_anterior=excedente_periodo_anterior_cerrado,
				titulo_f07_anterior=titulo_f07_anterior,
			)
		)

	return bloqueos, avisos


def serializar_resumen_verificacion(resumen: dict) -> dict:
	"""Convierte el resumen del libro definitivo para la API: importes como texto decimal de 2 decimales."""
	if not resumen:
		return {}
	salida: dict = {}
	for clave, valor in resumen.items():
		if clave == "cantidad_dte":
			salida[clave] = int(valor)
		elif clave == "por_tipo":
			salida[clave] = {str(tipo): int(cantidad) for tipo, cantidad in (valor or {}).items()}
		elif isinstance(valor, Decimal):
			salida[clave] = f"{valor:.2f}"
		else:
			salida[clave] = valor
	return salida
