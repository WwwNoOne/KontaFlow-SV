"""Reglas puras del Anexo 5 del F-07: Compras a sujetos excluidos (DTE 14, casilla 66)."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from kontaflow_sv.anexos_f07.formato import (
	CERO,
	NIVEL_ERROR,
	a_decimal,
	clave_fecha_iso,
	clave_hora_hms,
	formatear_codigo_generacion,
	formatear_fecha_csv,
	formatear_importe_csv,
	formatear_sello_recepcion,
	limpiar_identificador,
	limpiar_texto_csv,
	problema,
	redondear_importe,
	requiere_renta_compras,
	validar_fecha_mismo_mes,
	validar_windows_1252,
)
from kontaflow_sv.clasificacion.reglas import clasificacion_completa, codigo_clasificacion
from kontaflow_sv.ingesta.dte_compra import TIPO_FSE

NUMERO_ANEXO = "5"
TITULO_ANEXO = "Compras a sujetos excluidos"
TIPOS_ANEXO_5: tuple[str, ...] = (TIPO_FSE,)

CAMPOS_IMPORTES: tuple[str, ...] = ("sub_total",)

# (letra, clave, encabezado_excel, tipo)
COLUMNAS: tuple[tuple[str, str, str, str], ...] = (
	("A", "tipo_documento", "Tipo de documento", "text"),
	("B", "numero_documento_sujeto", "Número de NIT, DUI u otro documento", "text"),
	("C", "nombre_sujeto", "Nombre del sujeto excluido", "text"),
	("D", "fecha_emision", "Fecha de emisión", "text"),
	("E", "serie_documento", "Número de serie del documento", "text"),
	("F", "numero_documento", "Número de documento", "text"),
	("G", "monto_operacion", "Monto de la operación", "money"),
	("H", "retencion_iva", "Monto de la retención IVA 13 %", "money"),
	("I", "tipo_operacion", "Tipo de operación (Renta)", "text"),
	("J", "clasificacion", "Clasificación (Renta)", "text"),
	("K", "sector", "Sector (Renta)", "text"),
	("L", "tipo_costo_gasto", "Tipo de costo / gasto (Renta)", "text"),
	("M", "numero_anexo", "Número de anexo", "text"),
)


def _extraer_importes(
	registro: dict, importes_por_nombre: dict[str, dict[str, Decimal]] | None
) -> dict[str, Decimal]:
	if importes_por_nombre is not None:
		origen = importes_por_nombre[registro["name"]]
		return {c: a_decimal(origen.get(c, CERO)) for c in CAMPOS_IMPORTES}
	return {c: a_decimal(registro.get(c, CERO)) for c in CAMPOS_IMPORTES}


def tipo_documento_sujeto_excluido(emisor_tipo_documento: str | None) -> str:
	"""Traduce CAT-022 al código del Anexo 5: ``36`` → ``1`` (NIT), ``13`` → ``2`` (DUI), otro → ``3``."""
	tipo = str(emisor_tipo_documento or "").strip()
	if tipo == "36":
		return "1"
	if tipo == "13":
		return "2"
	return "3"


def _validar_documento_sujeto(tipo_anexo: str, numero: str) -> str | None:
	if not numero:
		return "Falta el número de documento del sujeto excluido."
	if tipo_anexo == "1" and not (len(numero) == 14 and numero.isdigit()):
		return "El NIT del sujeto excluido debe tener 14 dígitos."
	if tipo_anexo == "2" and not (len(numero) == 9 and numero.isdigit()):
		return "El DUI del sujeto excluido debe tener 9 dígitos."
	if tipo_anexo == "3" and len(numero) > 14:
		return "El número de documento del sujeto excluido supera 14 caracteres."
	return None


def fila_a_csv(fila: dict) -> list[str]:
	"""Convierte una fila del Anexo 5 en la lista de 13 campos de texto para el CSV."""
	return [
		formatear_importe_csv(fila[clave]) if tipo == "money" else str(fila.get(clave) or "")
		for _letra, clave, _enc, tipo in COLUMNAS
	]


def construir_anexo5(
	registros: Iterable[dict],
	*,
	anio_periodo: int,
	mes_periodo: int,
	importes: dict[str, dict[str, Decimal]] | None = None,
) -> tuple[list[dict], list[dict[str, str]]]:
	"""Construye las filas ordenadas y los problemas de validación del Anexo 5 (compras 14 / FSE).

	Función pura: no accede a la base de datos.
	"""
	filtrados = [r for r in registros if r.get("tipo_dte") in TIPOS_ANEXO_5]
	ordenados = sorted(
		filtrados,
		key=lambda r: (
			clave_fecha_iso(r.get("fecha_emision")),
			clave_hora_hms(r.get("hora_emision")),
			r.get("numero_control") or "",
			r.get("name") or "",
		),
	)

	filas: list[dict] = []
	problemas: list[dict[str, str]] = []
	aplica_renta = requiere_renta_compras(anio_periodo, mes_periodo)

	for r in ordenados:
		ref_doc = str(r.get("numero_control") or r.get("codigo_generacion") or r.get("name") or "")

		error_fecha = validar_fecha_mismo_mes(r.get("fecha_emision"), anio_periodo, mes_periodo)
		if error_fecha:
			problemas.append(problema(NIVEL_ERROR, error_fecha, ref_doc))

		sello = formatear_sello_recepcion(r.get("sello_recibido"))
		if not sello:
			problemas.append(problema(NIVEL_ERROR, "Falta el sello de recepción del documento.", ref_doc))

		cod_gen = formatear_codigo_generacion(r.get("codigo_generacion"))
		if not cod_gen:
			problemas.append(problema(NIVEL_ERROR, "Falta el código de generación del documento.", ref_doc))

		tipo_doc = tipo_documento_sujeto_excluido(r.get("emisor_tipo_documento"))
		num_doc = limpiar_identificador(r.get("emisor_nit"))
		error_doc = _validar_documento_sujeto(tipo_doc, num_doc)
		if error_doc:
			problemas.append(problema(NIVEL_ERROR, error_doc, ref_doc))

		if aplica_renta:
			q_raw = r.get("clasif_tipo_operacion")
			r_raw = r.get("clasif_clasificacion")
			s_raw = r.get("clasif_sector")
			t_raw = r.get("clasif_tipo_costo_gasto")
			if not clasificacion_completa(q_raw, r_raw, s_raw, t_raw):
				problemas.append(
					problema(
						NIVEL_ERROR,
						f"El documento {ref_doc} no tiene completa la clasificación de compras para los anexos.",
						ref_doc,
					)
				)
			col_i = codigo_clasificacion(q_raw) or ""
			col_j = codigo_clasificacion(r_raw) or ""
			col_k = codigo_clasificacion(s_raw) or ""
			col_l = codigo_clasificacion(t_raw) or ""
		else:
			col_i = "0"
			col_j = "0"
			col_k = "0"
			col_l = "0"

		montos = _extraer_importes(r, importes)
		monto = redondear_importe(abs(montos["sub_total"]))

		fila = {
			"tipo_documento": tipo_doc,
			"numero_documento_sujeto": num_doc,
			"nombre_sujeto": limpiar_texto_csv(r.get("emisor_nombre")),
			"fecha_emision": formatear_fecha_csv(r.get("fecha_emision")),
			"serie_documento": sello,
			"numero_documento": cod_gen,
			"monto_operacion": monto,
			"retencion_iva": CERO,
			"tipo_operacion": col_i,
			"clasificacion": col_j,
			"sector": col_k,
			"tipo_costo_gasto": col_l,
			"numero_anexo": NUMERO_ANEXO,
		}

		error_cp1252 = validar_windows_1252(fila_a_csv(fila))
		if error_cp1252:
			problemas.append(problema(NIVEL_ERROR, error_cp1252, ref_doc))

		filas.append(fila)

	return filas, problemas
