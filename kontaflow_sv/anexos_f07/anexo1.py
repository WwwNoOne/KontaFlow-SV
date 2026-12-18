"""Reglas puras del Anexo 1 del F-07: Detalle de ventas a contribuyentes (DTE 03, 05 y 06)."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from kontaflow_sv.anexos_f07.formato import (
	CERO,
	CLASE_DOCUMENTO_DTE,
	NIVEL_AVISO,
	NIVEL_ERROR,
	a_decimal,
	clave_fecha_iso,
	clave_hora_hms,
	formatear_codigo_generacion,
	formatear_fecha_csv,
	formatear_importe_csv,
	formatear_numero_control,
	formatear_sello_recepcion,
	limpiar_texto_csv,
	problema,
	redondear_importe,
	requiere_renta_ventas,
	separar_nit_nrc_dui,
	validar_fecha_periodo_venta,
	validar_windows_1252,
)
from kontaflow_sv.anexos_f07.renta import (
	MENSAJE_EMPRESA_SIN_TIPO_INGRESO,
	tipo_ingreso_venta,
	tipo_operacion_venta,
)
from kontaflow_sv.ingesta.dte_venta import ADVERTENCIA_VENTA_TERCERO, TIPO_CCF, TIPO_NC, TIPO_ND
from kontaflow_sv.libro_compras.signos import importes_netos

NUMERO_ANEXO = "1"
TITULO_ANEXO = "Detalle de ventas a contribuyentes"
TIPOS_ANEXO_1: tuple[str, ...] = (TIPO_CCF, TIPO_NC, TIPO_ND)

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
	("D", "numero_resolucion", "Número de resolución", "text"),
	("E", "serie_documento", "Serie del documento", "text"),
	("F", "numero_documento", "Número de documento", "text"),
	("G", "numero_control_interno", "Número de control interno", "text"),
	("H", "nit_nrc_cliente", "NIT o NRC del cliente", "text"),
	("I", "nombre_cliente", "Nombre del cliente", "text"),
	("J", "ventas_exentas", "Ventas exentas", "money"),
	("K", "ventas_no_sujetas", "Ventas no sujetas", "money"),
	("L", "ventas_gravadas_locales", "Ventas gravadas locales", "money"),
	("M", "debito_fiscal", "Débito fiscal", "money"),
	("N", "ventas_terceros", "Ventas a cuenta de terceros no domiciliados", "money"),
	("O", "debito_fiscal_terceros", "Débito fiscal por ventas a cuenta de terceros", "money"),
	("P", "total_ventas", "Total de ventas", "money"),
	("Q", "dui_cliente", "DUI del cliente", "text"),
	("R", "tipo_operacion", "Tipo de operación (Renta)", "text"),
	("S", "tipo_ingreso", "Tipo de ingreso (Renta)", "text"),
	("T", "numero_anexo", "Número de anexo", "text"),
)


def _extraer_importes(
	registro: dict, importes_por_nombre: dict[str, dict[str, Decimal]] | None
) -> dict[str, Decimal]:
	if importes_por_nombre is not None:
		origen = importes_por_nombre[registro["name"]]
		return {c: a_decimal(origen.get(c, CERO)) for c in CAMPOS_IMPORTES}
	return {c: a_decimal(registro.get(c, CERO)) for c in CAMPOS_IMPORTES}


def _tiene_venta_a_terceros(advertencias: str | list[str] | None) -> bool:
	if not advertencias:
		return False
	lineas = advertencias.splitlines() if isinstance(advertencias, str) else list(advertencias)
	return any(ADVERTENCIA_VENTA_TERCERO in linea for linea in lineas)


def fila_a_csv(fila: dict) -> list[str]:
	"""Convierte una fila del Anexo 1 en la lista de 20 campos de texto para el CSV."""
	return [
		formatear_importe_csv(fila[clave]) if tipo == "money" else str(fila.get(clave) or "")
		for _letra, clave, _enc, tipo in COLUMNAS
	]


def construir_anexo1(
	registros: Iterable[dict],
	*,
	anio_periodo: int,
	mes_periodo: int,
	tipo_ingreso_empresa: str | None = None,
	importes: dict[str, dict[str, Decimal]] | None = None,
) -> tuple[list[dict], list[dict[str, str]]]:
	"""Construye las filas ordenadas y los problemas de validación del Anexo 1 (ventas 03, 05 y 06).

	Función pura: no accede a la base de datos.
	"""
	filtrados = [r for r in registros if r.get("tipo_dte") in TIPOS_ANEXO_1]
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
	error_tipo_ingreso_emitido = False
	aplica_renta = requiere_renta_ventas(anio_periodo, mes_periodo)

	for r in ordenados:
		tipo = str(r["tipo_dte"])
		ref_doc = str(r.get("numero_control") or r.get("codigo_generacion") or r.get("name") or "")

		error_fecha = validar_fecha_periodo_venta(r.get("fecha_emision"), anio_periodo, mes_periodo)
		if error_fecha:
			problemas.append(problema(NIVEL_ERROR, error_fecha, ref_doc))

		num_control = formatear_numero_control(r.get("numero_control"))
		if not num_control:
			problemas.append(problema(NIVEL_ERROR, "Falta el número de control del documento.", ref_doc))

		sello = formatear_sello_recepcion(r.get("sello_recibido"))
		if not sello:
			problemas.append(problema(NIVEL_ERROR, "Falta el sello de recepción del documento.", ref_doc))

		cod_gen = formatear_codigo_generacion(r.get("codigo_generacion"))
		if not cod_gen:
			problemas.append(problema(NIVEL_ERROR, "Falta el código de generación del documento.", ref_doc))

		if _tiene_venta_a_terceros(r.get("advertencias")):
			problemas.append(
				problema(
					NIVEL_AVISO,
					f"El documento {ref_doc} incluye ventas a cuenta de terceros; entra como venta propia.",
					ref_doc,
				)
			)

		nit_o_nrc, dui, error_id = separar_nit_nrc_dui(
			r.get("receptor_tipo_documento"),
			r.get("receptor_documento"),
			r.get("receptor_nrc"),
		)
		if error_id:
			problemas.append(problema(NIVEL_ERROR, error_id, ref_doc))

		netos = importes_netos(_extraer_importes(r, importes))
		exenta = redondear_importe(abs(netos["total_exenta"]))
		no_suj = redondear_importe(abs(netos["total_no_suj"]))
		gravada = redondear_importe(abs(netos["total_gravada"]))
		debito = redondear_importe(abs(netos["iva"]))
		terceros = CERO
		debito_terceros = CERO
		total = exenta + no_suj + gravada + terceros

		if aplica_renta:
			tipo_op = tipo_operacion_venta(tipo, gravada, exenta, no_suj)
			tipo_ing, error_ing, aviso_ing = tipo_ingreso_venta(
				tipo,
				tipo_ingreso_empresa,
				numero_control=ref_doc,
			)
			if error_ing:
				if error_ing == MENSAJE_EMPRESA_SIN_TIPO_INGRESO:
					if not error_tipo_ingreso_emitido:
						problemas.append(problema(NIVEL_ERROR, error_ing, ""))
						error_tipo_ingreso_emitido = True
				else:
					problemas.append(problema(NIVEL_ERROR, error_ing, ref_doc))
			if aviso_ing:
				problemas.append(problema(NIVEL_AVISO, aviso_ing, ref_doc))
		else:
			tipo_op = "0"
			tipo_ing = "0"

		fila = {
			"fecha_emision": formatear_fecha_csv(r.get("fecha_emision")),
			"clase_documento": CLASE_DOCUMENTO_DTE,
			"tipo_documento": tipo,
			"numero_resolucion": num_control,
			"serie_documento": sello,
			"numero_documento": cod_gen,
			"numero_control_interno": "",
			"nit_nrc_cliente": nit_o_nrc,
			"nombre_cliente": limpiar_texto_csv(r.get("receptor_nombre")),
			"ventas_exentas": exenta,
			"ventas_no_sujetas": no_suj,
			"ventas_gravadas_locales": gravada,
			"debito_fiscal": debito,
			"ventas_terceros": terceros,
			"debito_fiscal_terceros": debito_terceros,
			"total_ventas": total,
			"dui_cliente": dui,
			"tipo_operacion": tipo_op,
			"tipo_ingreso": tipo_ing or "",
			"numero_anexo": NUMERO_ANEXO,
		}

		error_cp1252 = validar_windows_1252(fila_a_csv(fila))
		if error_cp1252:
			problemas.append(problema(NIVEL_ERROR, error_cp1252, ref_doc))

		filas.append(fila)

	return filas, problemas
