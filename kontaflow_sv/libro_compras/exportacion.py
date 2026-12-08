"""Genera el Libro de Compras de los borradores autorizados, sin modificar el sitio."""

import re
from copy import copy
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from unicodedata import normalize

import frappe
from frappe import _
from openpyxl import load_workbook
from openpyxl.formatting.rule import FormulaRule, Rule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.utils.cell import column_index_from_string
from openpyxl.worksheet.cell_range import CellRange

from kontaflow_sv.ingesta.dte_compra import TIPO_FSE
from kontaflow_sv.libro_compras.consulta import DOCTYPE, DOCTYPE_PERIODO, consultar_borradores
from kontaflow_sv.libro_compras.signos import aplicar_signo, importes_netos
from kontaflow_sv.libro_compras.vista_previa import CAMPOS_IMPORTES, _documentos_relacionados

_PLANTILLA = Path(__file__).with_name("plantilla_libro_compras.xlsx")
_PRIMER_DETALLE = 8
_FILA_TOTAL_PLANTILLA = 44
_FILAS_EJEMPLO = _FILA_TOTAL_PLANTILLA - _PRIMER_DETALLE
_MESES = (
	"ENERO",
	"FEBRERO",
	"MARZO",
	"ABRIL",
	"MAYO",
	"JUNIO",
	"JULIO",
	"AGOSTO",
	"SEPTIEMBRE",
	"OCTUBRE",
	"NOVIEMBRE",
	"DICIEMBRE",
)
_TRIBUTOS = {"D1": "fovial", "C8": "cotrans"}
_CERO = Decimal(0)

# Columnas de A a AE. None identifica las celdas sin dato para estos tipos de DTE.
COLUMNAS = (
	"correlativo",  # A
	"fecha_emision",  # B
	"codigo_generacion",  # C
	"emisor_nrc",  # D
	"emisor_nit",  # E
	"emisor_nombre",  # F
	"exentas_y_no_sujetas",  # G
	None,  # H
	None,  # I
	"total_gravada",  # J
	None,  # K
	None,  # L
	None,  # M
	"iva",  # N
	"total_compras",  # O
	"iva_retenido",  # P
	"compras_sujetos_excluidos",  # Q
	"nit_proveedor",  # R
	"tipo_dte",  # S
	"version",  # T
	"numero_control",  # U
	"sello_recibido",  # V
	None,  # W
	None,  # X
	"iva_percibido",  # Y
	"fovial",  # Z
	"cotrans",  # AA
	"retencion_renta",  # AB
	"monto_total_operacion",  # AC
	"documento_relacionado",  # AD
	"emisor_tipo_documento",  # AE
)
IMPORTES_DTE = (
	*CAMPOS_IMPORTES,
	"iva_percibido",
	"iva_retenido",
	"monto_total_operacion",
)
_COLUMNAS_TOTALES = (*"GHIJKLMNOPQ", "Y", "Z", "AA", "AB")
_TOLERANCIA_CONTROL = "0.005"


def generar_libro_compras(company: str, periodo: str) -> tuple[str, bytes]:
	borradores = consultar_borradores(company, periodo)
	frappe.has_permission(DOCTYPE, "export", throw=True)
	if not borradores:
		frappe.throw(_("No hay borradores del Libro de Compras para la empresa y el período indicados"))

	importes, nrc = _leer_importes([borrador.name for borrador in borradores])
	relacionados = _documentos_relacionados([b.name for b in borradores if b.tipo_dte in ("05", "06")])
	filas = []
	for borrador in borradores:
		montos = aplicar_signo(borrador.tipo_dte, importes_netos(importes[borrador.name]))
		nit = str(borrador.emisor_nit) if borrador.emisor_nit is not None else None
		fila = {**borrador, "emisor_nit": nit}
		if borrador.tipo_dte == TIPO_FSE:
			fila.update(
				compras_sujetos_excluidos=montos["sub_total"],
				retencion_renta=montos["retencion_renta"],
				monto_total_operacion=montos["sub_total"],
			)
		else:
			fila.update(
				montos,
				nit_proveedor=nit,
				exentas_y_no_sujetas=montos["total_exenta"] + montos["total_no_suj"],
				documento_relacionado="; ".join(relacionados.get(borrador.name, ())) or None,
			)
		filas.append(fila)

	anio, mes_num = frappe.db.get_value(DOCTYPE_PERIODO, periodo, ["anio", "mes"])
	anio_int, mes_int = int(anio), int(mes_num)
	mes_codigo = f"{anio_int:04d}-{mes_int:02d}"
	nombre_empresa, nit = frappe.db.get_value("Company", company, ["company_name", "tax_id"])
	cabecera = {
		"C2": nombre_empresa,
		"B3": _MESES[mes_int - 1],
		"E3": anio_int,
		"B4": nit,
		"E4": nrc,
	}
	return _nombre_archivo(company, mes_codigo), _crear_xlsx(cabecera, filas)


def _leer_importes(nombres: list[str]) -> tuple[dict[str, dict[str, Decimal]], str | None]:
	# Lee como texto los DECIMAL de MariaDB y limita ambas consultas a nombres ya autorizados.
	columnas = ", ".join(f"CAST(`{campo}` AS CHAR) AS `{campo}`" for campo in IMPORTES_DTE)
	parametros = {"nombres": tuple(nombres)}
	filas = frappe.db.sql(
		f"SELECT `name`, `receptor_nrc`, {columnas} FROM `tab{DOCTYPE}` WHERE `name` IN %(nombres)s",
		parametros,
		as_dict=True,
	)
	importes = {fila.name: {campo: Decimal(fila[campo]) for campo in IMPORTES_DTE} for fila in filas}
	faltan = set(nombres) - importes.keys()
	if faltan:
		raise RuntimeError(f"No se pudieron leer los importes de {len(faltan)} DTE de la exportación.")

	for tributo in frappe.db.sql(
		"""
		SELECT `parent`, `codigo`, CAST(`valor` AS CHAR) AS `valor`
		FROM `tabKontaFlow DTE Compra Tributo`
		WHERE `parent` IN %(nombres)s AND `parenttype` = %(doctype)s AND `parentfield` = 'tributos'
		  AND `codigo` IN %(codigos)s
		""",
		parametros | {"doctype": DOCTYPE, "codigos": tuple(_TRIBUTOS)},
		as_dict=True,
	):
		montos = importes[tributo.parent]
		campo = _TRIBUTOS[tributo.codigo]
		montos[campo] = montos.get(campo, _CERO) + Decimal(tributo.valor)

	nrcs = {fila.receptor_nrc for fila in filas if fila.receptor_nrc}
	return importes, nrcs.pop() if len(nrcs) == 1 else None


def _nombre_archivo(company: str, mes: str) -> str:
	# La respuesta estándar de Frappe trata el nombre como ASCII con escapes.
	empresa = normalize("NFKD", company).encode("ascii", "ignore").decode("ascii")
	empresa = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", empresa).strip(" .") or "Empresa"
	return f"{empresa}_Libro de compras_{mes}_borradores.xlsx"


def _escribir_celda(celda, valor) -> None:
	if isinstance(valor, Decimal):
		# openpyxl escribe el lexema directamente como número en el XML, sin redondear a float.
		celda.value = format(valor, ".2f")
		celda.data_type = "n"
	else:
		celda.value = valor
		if isinstance(valor, str):
			celda.data_type = "s"  # Conserva el texto del DTE incluso si empieza con "=".


def _crear_xlsx(cabecera: dict, filas: list[dict]) -> bytes:
	libro = load_workbook(_PLANTILLA)
	libro.calculation.fullCalcOnLoad = True
	hoja = libro["LibroCompras"]
	for coordenada, valor in cabecera.items():
		_escribir_celda(hoja[coordenada], valor)

	numero_total = _PRIMER_DETALLE + len(filas)
	_ajustar_detalle(hoja, len(filas))
	# Colores de la regla duplicateValues de la plantilla anterior.
	estilo_duplicados = DifferentialStyle(font=Font(color="FF9C0006"), fill=PatternFill(bgColor="FFFFC7CE"))
	hoja.conditional_formatting.add(
		f"C{_PRIMER_DETALLE}:C{numero_total - 1}", Rule(type="duplicateValues", dxf=estilo_duplicados)
	)

	for numero, fila in enumerate(filas, start=_PRIMER_DETALLE):
		for columna, campo in enumerate(COLUMNAS, start=1):
			_escribir_celda(hoja.cell(numero, columna), fila.get(campo))
		hoja[f"A{numero}"] = f'=IF(C{numero}="","",COUNTA($C${_PRIMER_DETALLE}:C{numero}))'
		rango_importes = f"G{numero}:N{numero}"
		hoja[f"O{numero}"] = (
			f'=IF(OR(C{numero}="",COUNT({rango_importes})=0),"",ROUND(SUM({rango_importes}),2))'
		)

	_escribir_totales(hoja, numero_total, filas)
	with BytesIO() as salida:
		libro.save(salida)
		return salida.getvalue()


def _ajustar_detalle(hoja, cantidad: int) -> None:
	desplazamiento = cantidad - _FILAS_EJEMPLO
	if not desplazamiento:
		return

	# openpyxl mueve celdas, pero no las combinaciones ni las dimensiones de fila.
	combinaciones = sorted(
		str(rango) for rango in hoja.merged_cells.ranges if rango.min_row >= _FILA_TOTAL_PLANTILLA
	)
	for rango in combinaciones:
		hoja.unmerge_cells(rango)
	dimensiones_pie = {
		fila: hoja.row_dimensions.pop(fila)
		for fila in list(hoja.row_dimensions)
		if fila >= _FILA_TOTAL_PLANTILLA
	}
	if desplazamiento < 0:
		inicio = _PRIMER_DETALLE + cantidad
		for fila in range(inicio, _FILA_TOTAL_PLANTILLA):
			hoja.row_dimensions.pop(fila, None)
		hoja.delete_rows(inicio, -desplazamiento)
	else:
		hoja.insert_rows(_FILA_TOTAL_PLANTILLA, desplazamiento)
		fila_modelo = _FILA_TOTAL_PLANTILLA - 1
		for fila in range(_FILA_TOTAL_PLANTILLA, _FILA_TOTAL_PLANTILLA + desplazamiento):
			dimension = copy(hoja.row_dimensions[fila_modelo])
			dimension.index = fila
			hoja.row_dimensions[fila] = dimension
			for modelo in hoja[fila_modelo]:
				hoja.cell(fila, modelo.column)._style = modelo._style

	for fila, dimension in dimensiones_pie.items():
		dimension.index = fila + desplazamiento
		hoja.row_dimensions[dimension.index] = dimension
	for rango in combinaciones:
		desplazado = CellRange(rango)
		desplazado.shift(row_shift=desplazamiento)
		hoja.merge_cells(str(desplazado))


def _escribir_totales(hoja, numero_total: int, filas: list[dict]) -> None:
	control = numero_total + 1
	hoja.merge_cells(f"A{control}:F{control}")
	hoja.merge_cells(f"R{control}:X{control}")
	hoja[f"A{control}"] = "Total exportado por KontaFlow (control)"
	diferencias = []
	fuente = Font(name="Arial", size=9, color="FF666666", italic=True)
	for columna in _COLUMNAS_TOTALES:
		celda_total = f"{columna}{numero_total}"
		hoja[celda_total] = f"=ROUND(SUM({columna}{_PRIMER_DETALLE}:{columna}{numero_total - 1}),2)"
		columnas = COLUMNAS[6:14] if columna == "O" else (COLUMNAS[column_index_from_string(columna) - 1],)
		total = sum((fila.get(campo, _CERO) for fila in filas for campo in columnas), _CERO)
		celda_control = hoja[f"{columna}{control}"]
		_escribir_celda(celda_control, total)
		celda_control.number_format = hoja[celda_total].number_format.replace("[Red]", "")
		celda_control.font = fuente
		diferencias.append(f"ABS({celda_total}-{celda_control.coordinate})<{_TOLERANCIA_CONTROL}")

	estado = hoja[f"R{control}"]
	estado.value = (
		f'=IF(AND({",".join(diferencias)}),"Cuadra con la exportación","Editado a mano: revise los totales")'
	)
	for celda in (hoja[f"A{control}"], estado):
		celda.font = fuente
		celda.alignment = Alignment(horizontal="left")
	for primera, ultima in (("G", "Q"), ("Y", "AB")):
		hoja.conditional_formatting.add(
			f"{primera}{numero_total}:{ultima}{numero_total}",
			FormulaRule(
				formula=[f"ABS({primera}{numero_total}-{primera}{control})>={_TOLERANCIA_CONTROL}"],
				font=Font(color="FF9C0006"),
				fill=PatternFill(patternType="solid", fgColor="FFFFC7CE", bgColor="FFFFC7CE"),
			),
		)
