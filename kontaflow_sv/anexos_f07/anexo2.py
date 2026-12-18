"""Reglas puras del Anexo 2 del F-07: Detalle de ventas a consumidor final (DTE 01 y 11)."""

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
	es_area_centroamericana,
	formatear_codigo_generacion,
	formatear_fecha_csv,
	formatear_importe_csv,
	problema,
	redondear_importe,
	requiere_renta_ventas,
	validar_fecha_periodo_venta,
	validar_windows_1252,
)
from kontaflow_sv.anexos_f07.renta import (
	MENSAJE_EMPRESA_SIN_TIPO_INGRESO,
	tipo_ingreso_venta,
	tipo_operacion_venta,
)
from kontaflow_sv.ingesta.dte_venta import ADVERTENCIA_VENTA_TERCERO, TIPO_FE, TIPO_FEX
from kontaflow_sv.libro_compras.signos import importes_netos
from kontaflow_sv.partida.venta import extraer_tipo_item_exportacion

NUMERO_ANEXO = "2"
TITULO_ANEXO = "Detalle de ventas a consumidor final"
TIPOS_ANEXO_2: tuple[str, ...] = (TIPO_FE, TIPO_FEX)

CAMPOS_IMPORTES: tuple[str, ...] = (
	"total_no_suj",
	"total_exenta",
	"total_gravada",
	"descu_no_suj",
	"descu_exenta",
	"descu_gravada",
	"monto_total_operacion",
)

# (letra, clave, encabezado_excel, tipo)
COLUMNAS: tuple[tuple[str, str, str, str], ...] = (
	("A", "fecha", "Fecha", "text"),
	("B", "clase_documento", "Clase de documento", "text"),
	("C", "tipo_documento", "Tipo de documento", "text"),
	("D", "numero_resolucion", "Número de resolución", "text"),
	("E", "serie_documento", "Serie del documento", "text"),
	("F", "numero_control_interno_del", "Número de control interno (del)", "text"),
	("G", "numero_control_interno_al", "Número de control interno (al)", "text"),
	("H", "numero_documento_del", "Número de documento (del)", "text"),
	("I", "numero_documento_al", "Número de documento (al)", "text"),
	("J", "num_maquina_registradora", "N.º de máquina registradora", "text"),
	("K", "ventas_exentas", "Ventas exentas", "money"),
	(
		"L",
		"ventas_exentas_no_sujetas_prop",
		"Ventas internas exentas no sujetas a proporcionalidad",
		"money",
	),
	("M", "ventas_no_sujetas", "Ventas no sujetas", "money"),
	("N", "ventas_gravadas_locales", "Ventas gravadas locales", "money"),
	("O", "exportaciones_centroamerica", "Exportaciones dentro del área centroamericana", "money"),
	("P", "exportaciones_fuera_centroamerica", "Exportaciones fuera del área centroamericana", "money"),
	("Q", "exportaciones_servicios", "Exportaciones de servicios", "money"),
	("R", "ventas_zonas_francas", "Ventas a zonas francas y DPA (tasa cero)", "money"),
	("S", "ventas_terceros", "Ventas a cuenta de terceros no domiciliados", "money"),
	("T", "total_ventas", "Total de ventas", "money"),
	("U", "tipo_operacion", "Tipo de operación (Renta)", "text"),
	("V", "tipo_ingreso", "Tipo de ingreso (Renta)", "text"),
	("W", "numero_anexo", "Número de anexo", "text"),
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
	"""Convierte una fila del Anexo 2 en la lista de 23 campos de texto para el CSV."""
	return [
		formatear_importe_csv(fila[clave]) if tipo == "money" else str(fila.get(clave) or "")
		for _letra, clave, _enc, tipo in COLUMNAS
	]


def construir_anexo2(
	registros: Iterable[dict],
	*,
	anio_periodo: int,
	mes_periodo: int,
	tipo_ingreso_empresa: str | None = None,
	importes: dict[str, dict[str, Decimal]] | None = None,
) -> tuple[list[dict], list[dict[str, str]]]:
	"""Construye las filas agrupadas por día y los problemas de validación del Anexo 2 (ventas 01 y 11).

	Agrupa por ``(fecha, tipo_dte, tipo_operacion, tipo_ingreso)``. Dentro de cada grupo ordena por
	hora, número de control y nombre para tomar el primer y el último código de generación.
	Función pura: no accede a la base de datos.
	"""
	filtrados = [r for r in registros if r.get("tipo_dte") in TIPOS_ANEXO_2]
	ordenados = sorted(
		filtrados,
		key=lambda r: (
			clave_fecha_iso(r.get("fecha_emision")),
			str(r.get("tipo_dte") or ""),
			clave_hora_hms(r.get("hora_emision")),
			r.get("numero_control") or "",
			r.get("name") or "",
		),
	)

	grupos: dict[tuple[str, str, str, str], dict] = {}
	problemas: list[dict[str, str]] = []
	error_tipo_ingreso_emitido = False
	aplica_renta = requiere_renta_ventas(anio_periodo, mes_periodo)

	for r in ordenados:
		tipo = str(r["tipo_dte"])
		ref_doc = str(r.get("numero_control") or r.get("codigo_generacion") or r.get("name") or "")

		error_fecha = validar_fecha_periodo_venta(r.get("fecha_emision"), anio_periodo, mes_periodo)
		if error_fecha:
			problemas.append(problema(NIVEL_ERROR, error_fecha, ref_doc))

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

		netos = importes_netos(_extraer_importes(r, importes))

		exenta = CERO
		no_suj = CERO
		gravada = CERO
		exp_ca = CERO
		exp_fuera_ca = CERO
		exp_serv = CERO
		tipo_item_expor: int | None = None

		if tipo == TIPO_FE:
			exenta = abs(netos["total_exenta"])
			no_suj = abs(netos["total_no_suj"])
			gravada = abs(netos["total_gravada"])
		else:
			tipo_item_expor = (
				r.get("tipo_item_expor")
				if r.get("tipo_item_expor") is not None
				else extraer_tipo_item_exportacion(r.get("dte_original"))
			)
			pais = (r.get("receptor_nombre_pais") or "").strip()
			if not pais:
				problemas.append(
					problema(
						NIVEL_ERROR,
						f"La exportación {ref_doc} no indica el país del cliente.",
						ref_doc,
					)
				)
			monto_fex = abs(netos["monto_total_operacion"])
			if tipo_item_expor == 2:
				exp_serv = monto_fex
			elif tipo_item_expor in (1, 3):
				if pais and es_area_centroamericana(pais):
					exp_ca = monto_fex
				else:
					exp_fuera_ca = monto_fex

		if aplica_renta:
			tipo_op = tipo_operacion_venta(tipo, gravada, exenta, no_suj)
			tipo_ing, error_ing, aviso_ing = tipo_ingreso_venta(
				tipo,
				tipo_ingreso_empresa,
				tipo_item_expor=tipo_item_expor,
				dte_original=r.get("dte_original"),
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
			if tipo == TIPO_FEX:
				if tipo_item_expor == 3:
					problemas.append(
						problema(
							NIVEL_AVISO,
							f"La exportación {ref_doc} incluye bienes y servicios; "
							"se informa como exportación de bienes.",
							ref_doc,
						)
					)
				elif tipo_item_expor not in (1, 2):
					problemas.append(
						problema(
							NIVEL_ERROR,
							f"La exportación {ref_doc} no indica si vende bienes o servicios.",
							ref_doc,
						)
					)

		fecha_iso = clave_fecha_iso(r.get("fecha_emision"))
		clave_grupo = (fecha_iso, tipo, tipo_op, tipo_ing or "")

		grupo = grupos.get(clave_grupo)
		if grupo is None:
			grupo = {
				"fecha": formatear_fecha_csv(r.get("fecha_emision")),
				"tipo_documento": tipo,
				"tipo_operacion": tipo_op,
				"tipo_ingreso": tipo_ing or "",
				"documentos": [],
				"ventas_exentas": CERO,
				"ventas_no_sujetas": CERO,
				"ventas_gravadas_locales": CERO,
				"exportaciones_centroamerica": CERO,
				"exportaciones_fuera_centroamerica": CERO,
				"exportaciones_servicios": CERO,
			}
			grupos[clave_grupo] = grupo

		grupo["documentos"].append(
			(
				clave_hora_hms(r.get("hora_emision")),
				r.get("numero_control") or "",
				r.get("name") or "",
				cod_gen,
			)
		)
		grupo["ventas_exentas"] += exenta
		grupo["ventas_no_sujetas"] += no_suj
		grupo["ventas_gravadas_locales"] += gravada
		grupo["exportaciones_centroamerica"] += exp_ca
		grupo["exportaciones_fuera_centroamerica"] += exp_fuera_ca
		grupo["exportaciones_servicios"] += exp_serv

	filas: list[dict] = []
	for clave_grupo in sorted(grupos):
		g = grupos[clave_grupo]
		docs_ordenados = sorted(g["documentos"])
		del_doc = docs_ordenados[0][3]
		al_doc = docs_ordenados[-1][3]

		exentas = redondear_importe(g["ventas_exentas"])
		exentas_no_prop = CERO
		no_suj = redondear_importe(g["ventas_no_sujetas"])
		gravadas = redondear_importe(g["ventas_gravadas_locales"])
		exp_ca = redondear_importe(g["exportaciones_centroamerica"])
		exp_fuera_ca = redondear_importe(g["exportaciones_fuera_centroamerica"])
		exp_serv = redondear_importe(g["exportaciones_servicios"])
		zonas_francas = CERO
		terceros = CERO
		total = (
			exentas
			+ exentas_no_prop
			+ no_suj
			+ gravadas
			+ exp_ca
			+ exp_fuera_ca
			+ exp_serv
			+ zonas_francas
			+ terceros
		)

		fila = {
			"fecha": g["fecha"],
			"clase_documento": CLASE_DOCUMENTO_DTE,
			"tipo_documento": g["tipo_documento"],
			"numero_resolucion": "N/A",
			"serie_documento": "N/A",
			"numero_control_interno_del": "N/A",
			"numero_control_interno_al": "N/A",
			"numero_documento_del": del_doc,
			"numero_documento_al": al_doc,
			"num_maquina_registradora": "",
			"ventas_exentas": exentas,
			"ventas_exentas_no_sujetas_prop": exentas_no_prop,
			"ventas_no_sujetas": no_suj,
			"ventas_gravadas_locales": gravadas,
			"exportaciones_centroamerica": exp_ca,
			"exportaciones_fuera_centroamerica": exp_fuera_ca,
			"exportaciones_servicios": exp_serv,
			"ventas_zonas_francas": zonas_francas,
			"ventas_terceros": terceros,
			"total_ventas": total,
			"tipo_operacion": g["tipo_operacion"],
			"tipo_ingreso": g["tipo_ingreso"],
			"numero_anexo": NUMERO_ANEXO,
		}

		error_cp1252 = validar_windows_1252(fila_a_csv(fila))
		if error_cp1252:
			problemas.append(problema(NIVEL_ERROR, error_cp1252, f"{g['fecha']} ({g['tipo_documento']})"))

		filas.append(fila)

	return filas, problemas
