"""Reglas puras del Anexo 3 del F-07: Detalle de compras (DTE 03, 05 y 06)."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from kontaflow_sv.anexos_f07.formato import (
	CERO,
	CLASE_DOCUMENTO_DTE,
	NIVEL_ERROR,
	a_decimal,
	clave_fecha_iso,
	clave_hora_hms,
	formatear_codigo_generacion,
	formatear_fecha_csv,
	formatear_importe_csv,
	limpiar_texto_csv,
	problema,
	redondear_importe,
	requiere_renta_compras,
	separar_nit_nrc_dui,
	validar_fecha_periodo_compra,
	validar_windows_1252,
)
from kontaflow_sv.clasificacion.reglas import clasificacion_completa, codigo_clasificacion
from kontaflow_sv.libro_compras.signos import importes_netos

NUMERO_ANEXO = "3"
TITULO_ANEXO = "Detalle de compras"
TIPOS_ANEXO_3: tuple[str, ...] = ("03", "05", "06")

CAMPOS_IMPORTES: tuple[str, ...] = (
	"total_no_suj",
	"total_exenta",
	"total_gravada",
	"descu_no_suj",
	"descu_exenta",
	"descu_gravada",
	"iva",
)

# (letra, clave, encabezado_excel, tipo)
COLUMNAS: tuple[tuple[str, str, str, str], ...] = (
	("A", "fecha_emision", "Fecha de emisión", "text"),
	("B", "clase_documento", "Clase de documento", "text"),
	("C", "tipo_documento", "Tipo de documento", "text"),
	("D", "numero_documento", "Número de documento", "text"),
	("E", "nit_nrc_proveedor", "NIT o NRC del proveedor", "text"),
	("F", "nombre_proveedor", "Nombre del proveedor", "text"),
	("G", "compras_exentas_no_sujetas", "Compras internas exentas y/o no sujetas", "money"),
	("H", "internaciones_exentas", "Internaciones exentas y/o no sujetas", "money"),
	("I", "importaciones_exentas", "Importaciones exentas y/o no sujetas", "money"),
	("J", "compras_gravadas", "Compras internas gravadas", "money"),
	("K", "internaciones_gravadas_bienes", "Internaciones gravadas de bienes", "money"),
	("L", "importaciones_gravadas_bienes", "Importaciones gravadas de bienes", "money"),
	("M", "importaciones_gravadas_servicios", "Importaciones gravadas de servicios", "money"),
	("N", "credito_fiscal", "Crédito fiscal", "money"),
	("O", "total_compras", "Total de compras", "money"),
	("P", "dui_proveedor", "DUI del proveedor", "text"),
	("Q", "tipo_operacion", "Tipo de operación (Renta)", "text"),
	("R", "clasificacion", "Clasificación (Renta)", "text"),
	("S", "sector", "Sector (Renta)", "text"),
	("T", "tipo_costo_gasto", "Tipo de costo / gasto (Renta)", "text"),
	("U", "numero_anexo", "Número de anexo", "text"),
)


def _extraer_importes(
	registro: dict, importes_por_nombre: dict[str, dict[str, Decimal]] | None
) -> dict[str, Decimal]:
	if importes_por_nombre is not None:
		origen = importes_por_nombre[registro["name"]]
		return {c: a_decimal(origen.get(c, CERO)) for c in CAMPOS_IMPORTES}
	return {c: a_decimal(registro.get(c, CERO)) for c in CAMPOS_IMPORTES}


def fila_a_csv(fila: dict) -> list[str]:
	"""Convierte una fila del Anexo 3 en la lista de 21 campos de texto para el CSV."""
	return [
		formatear_importe_csv(fila[clave]) if tipo == "money" else str(fila.get(clave) or "")
		for _letra, clave, _enc, tipo in COLUMNAS
	]


def construir_anexo3(
	registros: Iterable[dict],
	*,
	anio_periodo: int,
	mes_periodo: int,
	importes: dict[str, dict[str, Decimal]] | None = None,
) -> tuple[list[dict], list[dict[str, str]]]:
	"""Construye las filas ordenadas y los problemas de validación del Anexo 3 (compras 03, 05 y 06).

	Función pura: no accede a la base de datos.
	"""
	filtrados = [r for r in registros if r.get("tipo_dte") in TIPOS_ANEXO_3]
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
		tipo = str(r["tipo_dte"])
		ref_doc = str(r.get("numero_control") or r.get("codigo_generacion") or r.get("name") or "")

		error_fecha = validar_fecha_periodo_compra(r.get("fecha_emision"), anio_periodo, mes_periodo)
		if error_fecha:
			problemas.append(problema(NIVEL_ERROR, error_fecha, ref_doc))

		cod_gen = formatear_codigo_generacion(r.get("codigo_generacion"))
		if not cod_gen:
			problemas.append(problema(NIVEL_ERROR, "Falta el código de generación del documento.", ref_doc))

		nit_o_nrc, dui, error_id = separar_nit_nrc_dui(
			r.get("emisor_tipo_documento"),
			r.get("emisor_nit"),
			r.get("emisor_nrc"),
		)
		if error_id:
			problemas.append(problema(NIVEL_ERROR, error_id, ref_doc))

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
			col_q = codigo_clasificacion(q_raw) or ""
			col_r = codigo_clasificacion(r_raw) or ""
			col_s = codigo_clasificacion(s_raw) or ""
			col_t = codigo_clasificacion(t_raw) or ""
		else:
			col_q = "0"
			col_r = "0"
			col_s = "0"
			col_t = "0"

		netos = importes_netos(_extraer_importes(r, importes))
		exentas_no_suj = redondear_importe(abs(netos["total_exenta"]) + abs(netos["total_no_suj"]))
		gravadas = redondear_importe(abs(netos["total_gravada"]))
		credito = redondear_importe(abs(netos["iva"]))
		total = exentas_no_suj + gravadas

		fila = {
			"fecha_emision": formatear_fecha_csv(r.get("fecha_emision")),
			"clase_documento": CLASE_DOCUMENTO_DTE,
			"tipo_documento": tipo,
			"numero_documento": cod_gen,
			"nit_nrc_proveedor": nit_o_nrc,
			"nombre_proveedor": limpiar_texto_csv(r.get("emisor_nombre")),
			"compras_exentas_no_sujetas": exentas_no_suj,
			"internaciones_exentas": CERO,
			"importaciones_exentas": CERO,
			"compras_gravadas": gravadas,
			"internaciones_gravadas_bienes": CERO,
			"importaciones_gravadas_bienes": CERO,
			"importaciones_gravadas_servicios": CERO,
			"credito_fiscal": credito,
			"total_compras": total,
			"dui_proveedor": dui,
			"tipo_operacion": col_q,
			"clasificacion": col_r,
			"sector": col_s,
			"tipo_costo_gasto": col_t,
			"numero_anexo": NUMERO_ANEXO,
		}

		error_cp1252 = validar_windows_1252(fila_a_csv(fila))
		if error_cp1252:
			problemas.append(problema(NIVEL_ERROR, error_cp1252, ref_doc))

		filas.append(fila)

	return filas, problemas
