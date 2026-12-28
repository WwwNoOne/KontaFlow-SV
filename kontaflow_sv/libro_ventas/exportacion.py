"""Genera los Excel de los Libros de IVA de Ventas (Contribuyentes y Consumidor final)."""

from __future__ import annotations

import hashlib
import re
from decimal import Decimal
from io import BytesIO
from unicodedata import normalize

import frappe
from frappe import _
from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils.cell import get_column_letter

from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.libro_compras.consulta import (
	DOCTYPE_PERIODO,
	MODO_BORRADOR,
	MODO_DEFINITIVO,
	_verificar_periodo_de_empresa,
	validar_modo_libro,
)
from kontaflow_sv.libro_compras.exportacion import sufijo_archivo_libro
from kontaflow_sv.libro_ventas._comun import CERO
from kontaflow_sv.libro_ventas.consulta import (
	DOCTYPE,
	TIPOS_CONSUMIDOR,
	TIPOS_VENTA,
	_leer_dte_libro_ventas_sin_permisos,
	consultar_dte_libro_ventas,
)
from kontaflow_sv.libro_ventas.consumidor import (
	CAMPOS_IMPORTES_CONSUMIDOR,
	construir_libro_consumidor,
)
from kontaflow_sv.libro_ventas.contribuyentes import (
	construir_libro_contribuyentes,
	construir_resumen_operaciones,
)
from kontaflow_sv.libro_ventas.vista_previa import _importes_exactos_venta
from kontaflow_sv.periodo.reglas import ESTADO_CERRADO, MESES_ES
from kontaflow_sv.usuarios.espacio import verificar_empresa_trabajo

LIBRO_CONTRIBUYENTES = "Contribuyentes"
LIBRO_CONSUMIDOR = "Consumidor final"
LIBROS_VENTAS_VALIDOS: frozenset[str] = frozenset({LIBRO_CONTRIBUYENTES, LIBRO_CONSUMIDOR})

TITULO_CONTRIBUYENTES = "Libro de Ventas a Contribuyentes"
TITULO_CONSUMIDOR = "Libro o Registro de Operaciones de Ventas a Consumidores (art. 141 CT y art. 83 RCT)"

MENSAJE_HUELLA_CONGELADO = (
	"El libro de ventas congelado del período no coincide con su huella; "
	"avise a la administración del despacho."
)
MENSAJE_SIN_LIBRO_VENTAS_CONGELADO = (
	"Este período se cerró antes de que KontaFlow guardara los libros de ventas. "
	"Para obtenerlo, reabra el período y vuelva a cerrarlo; mientras tanto, "
	"puede descargarlo en modo Borrador."
)

FORMATO_MONEDA = "#,##0.00;[Red]-#,##0.00;0.00"
FORMATO_MONEDA_CONTROL = "#,##0.00;-#,##0.00;0.00"
FORMATO_ENTERO = "#,##0"
_TOLERANCIA_CONTROL = "0.005"
_PRIMER_DETALLE = 8

_CAMPOS_CONGELADO_POR_LIBRO: dict[str, tuple[str, str, str]] = {
	LIBRO_CONTRIBUYENTES: (
		"libro_ventas_contrib_archivo",
		"libro_ventas_contrib_sha256",
		"libro_ventas_contrib_filas",
	),
	LIBRO_CONSUMIDOR: (
		"libro_ventas_consumidor_archivo",
		"libro_ventas_consumidor_sha256",
		"libro_ventas_consumidor_filas",
	),
}

_CLAVE_ARCHIVO_POR_LIBRO: dict[str, str] = {
	LIBRO_CONTRIBUYENTES: "contribuyentes",
	LIBRO_CONSUMIDOR: "consumidor_final",
}

# (clave_dict, titulo_columna, ancho, tipo)
# tipo: "int", "text", "money", "formula_money"
COLUMNAS_CONTRIBUYENTES: tuple[tuple[str, str, float, str], ...] = (
	("correlativo", "Núm. correlativo", 10, "int"),
	("fecha_emision", "Fecha de emisión", 14, "text"),
	("codigo_generacion", "Código de generación", 38, "text"),
	("sello_recibido", "Sello de recepción", 42, "text"),
	("numero_control", "Número de control", 32, "text"),
	("receptor_nrc", "NRC del cliente", 14, "text"),
	("receptor_nombre", "Nombre del cliente", 32, "text"),
	("dui", "DUI", 14, "text"),
	("nit", "NIT", 18, "text"),
	("ventas_no_sujetas", "Ventas no sujetas", 16, "money"),
	("ventas_exentas", "Ventas exentas", 16, "money"),
	("ventas_gravadas", "Ventas gravadas", 16, "money"),
	("total_ventas", "Total de ventas", 16, "formula_money"),
	("debito_fiscal", "Débito fiscal (IVA)", 16, "money"),
	("subtotal", "Subtotal", 16, "formula_money"),
	("iva_retenido", "IVA retenido (1 %)", 16, "money"),
	("iva_percibido", "IVA percibido (1 %)", 16, "money"),
	("monto_total", "Monto total", 16, "formula_money"),
)

COLUMNAS_CONSUMIDOR: tuple[tuple[str, str, float, str], ...] = (
	("fecha", "Fecha", 14, "text"),
	("del_no", "Del No.", 32, "text"),
	("al_no", "Al No.", 32, "text"),
	("caja_sistema", "Caja o sistema computarizado", 22, "text"),
	("cantidad_documentos", "Cantidad de documentos", 16, "int"),
	("ventas_no_sujetas", "Ventas no sujetas", 16, "money"),
	("ventas_exentas", "Ventas exentas", 16, "money"),
	("ventas_gravadas", "Ventas gravadas", 16, "money"),
	("exportaciones", "Exportaciones", 16, "money"),
	("total_ventas_propias", "Total de ventas diarias propias", 18, "formula_money"),
	("ventas_terceros", "Ventas a cuenta de terceros", 18, "money"),
)

_BORDE_FINO = Side(border_style="thin", color="FFD0D7DE")
_BORDE_CELDA = Border(left=_BORDE_FINO, right=_BORDE_FINO, top=_BORDE_FINO, bottom=_BORDE_FINO)
_BORDE_TOTAL = Border(
	left=_BORDE_FINO,
	right=_BORDE_FINO,
	top=Side(border_style="thin", color="FF333333"),
	bottom=Side(border_style="double", color="FF333333"),
)
_BORDE_FIRMA = Border(bottom=Side(border_style="thin", color="FF333333"))
_RELLENO_ENCABEZADO = PatternFill(patternType="solid", fgColor="FFEAF1FB")
_RELLENO_TOTAL = PatternFill(patternType="solid", fgColor="FFF2F4F7")
_FUENTE_TITULO_MODO = Font(name="Arial", size=12, bold=True)
_FUENTE_SUBTITULO = Font(name="Arial", size=11, bold=True)
_FUENTE_ETIQUETA = Font(name="Arial", size=10, bold=True)
_FUENTE_TEXTO = Font(name="Arial", size=10)
_FUENTE_ENCABEZADO = Font(name="Arial", size=10, bold=True)
_FUENTE_TOTAL = Font(name="Arial", size=10, bold=True)
_FUENTE_CONTROL = Font(name="Arial", size=9, color="FF666666", italic=True)


def validar_tipo_libro_ventas(libro: str) -> str:
	"""Valida que ``libro`` sea «Contribuyentes» o «Consumidor final»."""
	if not isinstance(libro, str) or libro not in LIBROS_VENTAS_VALIDOS:
		frappe.throw(
			_("Indique un libro válido: Contribuyentes o Consumidor final."),
			title=_("Libro inválido"),
		)
	return libro


def encabezado_libro_ventas(
	modo: str,
	estado_periodo: str | None = None,
	*,
	congelado: bool = False,
) -> str:
	"""Texto de la celda A1 del Excel según el modo de generación y el estado del período."""
	if congelado:
		return "LIBRO DE VENTAS"
	if modo == MODO_BORRADOR:
		return "LIBRO DE VENTAS — BORRADOR (incluye DTE sin contabilizar; no válido para declarar)"
	if modo == MODO_DEFINITIVO:
		if estado_periodo == ESTADO_CERRADO:
			return "LIBRO DE VENTAS"
		estado = estado_periodo or ""
		return f"LIBRO DE VENTAS — PRELIMINAR (período «{estado}»; puede cambiar hasta el cierre)"
	raise ValueError(f"Modo de libro no válido: {modo}")


def _nombre_archivo_ventas(
	company: str,
	mes: str,
	libro: str,
	modo: str = MODO_DEFINITIVO,
	estado_periodo: str | None = None,
	*,
	congelado: bool = False,
) -> str:
	"""Construye el nombre ASCII del archivo Excel de ventas usando ``sufijo_archivo_libro``."""
	clave_libro = _CLAVE_ARCHIVO_POR_LIBRO[libro]
	empresa = normalize("NFKD", company).encode("ascii", "ignore").decode("ascii")
	empresa = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", empresa).strip(" .") or "Empresa"
	sufijo = sufijo_archivo_libro(modo, estado_periodo, congelado=congelado)
	return f"libro_ventas_{clave_libro}_{empresa}_{mes}_{sufijo}.xlsx"


def _escribir_celda(celda, valor) -> None:
	if isinstance(valor, Decimal):
		celda.value = format(valor, ".2f")
		celda.data_type = "n"
	else:
		celda.value = valor
		if isinstance(valor, str):
			celda.data_type = "s"


def _escribir_cabecera(hoja, cabecera: dict, num_columnas: int) -> None:
	ultima_col = get_column_letter(num_columnas)
	col_der_etiq = 7 if num_columnas >= 11 else max(4, num_columnas - 2)
	col_der_val = col_der_etiq + 1

	hoja.merge_cells(f"A1:{ultima_col}1")
	_escribir_celda(hoja["A1"], cabecera.get("encabezado_modo", ""))
	hoja["A1"].font = _FUENTE_TITULO_MODO
	hoja["A1"].alignment = Alignment(horizontal="left", vertical="center")
	hoja.row_dimensions[1].height = 22

	hoja.merge_cells(f"A2:{ultima_col}2")
	_escribir_celda(hoja["A2"], cabecera.get("titulo", ""))
	hoja["A2"].font = _FUENTE_SUBTITULO
	hoja["A2"].alignment = Alignment(horizontal="left", vertical="center")
	hoja.row_dimensions[2].height = 20

	# Fila 3: Empresa y Período
	hoja["A3"] = "Empresa:"
	hoja["A3"].font = _FUENTE_ETIQUETA
	hoja.merge_cells(start_row=3, start_column=2, end_row=3, end_column=col_der_etiq - 1)
	_escribir_celda(hoja["B3"], cabecera.get("empresa") or "")
	hoja["B3"].font = _FUENTE_TEXTO

	celda_etiq_per = hoja.cell(3, col_der_etiq, "Período:")
	celda_etiq_per.font = _FUENTE_ETIQUETA
	hoja.merge_cells(start_row=3, start_column=col_der_val, end_row=3, end_column=num_columnas)
	celda_val_per = hoja.cell(3, col_der_val)
	_escribir_celda(celda_val_per, cabecera.get("periodo") or "")
	celda_val_per.font = _FUENTE_TEXTO

	# Fila 4: NIT y NRC
	hoja["A4"] = "NIT:"
	hoja["A4"].font = _FUENTE_ETIQUETA
	hoja.merge_cells(start_row=4, start_column=2, end_row=4, end_column=col_der_etiq - 1)
	_escribir_celda(hoja["B4"], cabecera.get("nit") or "")
	hoja["B4"].font = _FUENTE_TEXTO

	celda_etiq_nrc = hoja.cell(4, col_der_etiq, "NRC:")
	celda_etiq_nrc.font = _FUENTE_ETIQUETA
	hoja.merge_cells(start_row=4, start_column=col_der_val, end_row=4, end_column=num_columnas)
	celda_val_nrc = hoja.cell(4, col_der_val)
	_escribir_celda(celda_val_nrc, cabecera.get("nrc") or "")
	celda_val_nrc.font = _FUENTE_TEXTO

	# Fila 5: Giro
	hoja["A5"] = "Giro:"
	hoja["A5"].font = _FUENTE_ETIQUETA
	hoja.merge_cells(start_row=5, start_column=2, end_row=5, end_column=num_columnas)
	_escribir_celda(hoja["B5"], cabecera.get("giro") or "")
	hoja["B5"].font = _FUENTE_TEXTO

	hoja.row_dimensions[6].height = 8


def _escribir_encabezados_tabla(hoja, columnas: tuple[tuple[str, str, float, str], ...]) -> None:
	hoja.row_dimensions[7].height = 28
	for col_idx, (_clave, titulo, ancho, _tipo) in enumerate(columnas, start=1):
		letra = get_column_letter(col_idx)
		hoja.column_dimensions[letra].width = ancho
		celda = hoja.cell(7, col_idx)
		_escribir_celda(celda, titulo)
		celda.font = _FUENTE_ENCABEZADO
		celda.fill = _RELLENO_ENCABEZADO
		celda.border = _BORDE_CELDA
		celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
	hoja.freeze_panes = "A8"


def _escribir_totales_y_control(
	hoja,
	fila_total: int,
	cant_filas: int,
	totales: dict,
	*,
	col_fin_etiqueta: int,
	cols_totales: tuple[tuple[int, str, str], ...],
	col_estado_inicio: int,
	col_estado_fin: int,
) -> int:
	"""Escribe la fila «Total del mes» y la fila de control. Devuelve el número de la fila de control."""
	fila_control = fila_total + 1

	hoja.merge_cells(start_row=fila_total, start_column=1, end_row=fila_total, end_column=col_fin_etiqueta)
	celda_etiq = hoja.cell(fila_total, 1, "Total del mes")
	celda_etiq.font = _FUENTE_TOTAL
	celda_etiq.alignment = Alignment(horizontal="right", vertical="center")
	for c in range(1, col_fin_etiqueta + 1):
		hoja.cell(fila_total, c).fill = _RELLENO_TOTAL
		hoja.cell(fila_total, c).border = _BORDE_TOTAL

	hoja.merge_cells(
		start_row=fila_control, start_column=1, end_row=fila_control, end_column=col_fin_etiqueta
	)
	celda_etiq_ctrl = hoja.cell(fila_control, 1, "Total exportado por KontaFlow (control)")
	celda_etiq_ctrl.font = _FUENTE_CONTROL
	celda_etiq_ctrl.alignment = Alignment(horizontal="left", vertical="center")

	diferencias: list[str] = []
	for col_idx, clave, tipo in cols_totales:
		letra = get_column_letter(col_idx)
		celda_tot = hoja.cell(fila_total, col_idx)
		celda_ctrl = hoja.cell(fila_control, col_idx)
		if cant_filas > 0:
			if tipo == "int":
				celda_tot.value = f"=SUM({letra}{_PRIMER_DETALLE}:{letra}{fila_total - 1})"
			else:
				celda_tot.value = f"=ROUND(SUM({letra}{_PRIMER_DETALLE}:{letra}{fila_total - 1}),2)"
		else:
			_escribir_celda(celda_tot, 0 if tipo == "int" else CERO)

		celda_tot.font = _FUENTE_TOTAL
		celda_tot.fill = _RELLENO_TOTAL
		celda_tot.border = _BORDE_TOTAL
		celda_tot.number_format = FORMATO_ENTERO if tipo == "int" else FORMATO_MONEDA
		celda_tot.alignment = Alignment(horizontal="right", vertical="center")

		valor_ctrl = totales.get(clave, 0 if tipo == "int" else CERO)
		_escribir_celda(celda_ctrl, valor_ctrl)
		celda_ctrl.font = _FUENTE_CONTROL
		celda_ctrl.number_format = FORMATO_ENTERO if tipo == "int" else FORMATO_MONEDA_CONTROL
		celda_ctrl.alignment = Alignment(horizontal="right", vertical="center")

		diferencias.append(f"ABS({letra}{fila_total}-{letra}{fila_control})<{_TOLERANCIA_CONTROL}")

	fila_estado = fila_control + 1
	hoja.merge_cells(
		start_row=fila_estado,
		start_column=col_estado_inicio,
		end_row=fila_estado,
		end_column=col_estado_fin,
	)
	celda_estado = hoja.cell(fila_estado, col_estado_inicio)
	celda_estado.value = (
		f'=IF(AND({",".join(diferencias)}),"Cuadra con la exportación","Editado a mano: revise los totales")'
	)
	celda_estado.font = _FUENTE_CONTROL
	celda_estado.alignment = Alignment(horizontal="left", vertical="center")

	primera_letra = get_column_letter(cols_totales[0][0])
	ultima_letra = get_column_letter(cols_totales[-1][0])
	hoja.conditional_formatting.add(
		f"{primera_letra}{fila_total}:{ultima_letra}{fila_total}",
		FormulaRule(
			formula=[
				f"ABS({primera_letra}{fila_total}-{primera_letra}{fila_control})>={_TOLERANCIA_CONTROL}"
			],
			font=Font(color="FF9C0006"),
			fill=PatternFill(patternType="solid", fgColor="FFFFC7CE", bgColor="FFFFC7CE"),
		),
	)
	return fila_estado


def _escribir_resumen_operaciones(hoja, fila_inicio: int, resumen: list[dict]) -> int:
	"""Escribe la tabla del Resumen de operaciones (§4) y devuelve la última fila escrita."""
	hoja.merge_cells(start_row=fila_inicio, start_column=1, end_row=fila_inicio, end_column=11)
	titulo = hoja.cell(fila_inicio, 1, "Resumen de operaciones")
	titulo.font = _FUENTE_SUBTITULO
	titulo.alignment = Alignment(horizontal="left", vertical="center")

	fila_enc = fila_inicio + 1
	hoja.merge_cells(start_row=fila_enc, start_column=1, end_row=fila_enc, end_column=7)
	enc_concepto = hoja.cell(fila_enc, 1, "Concepto")
	enc_concepto.font = _FUENTE_ENCABEZADO
	enc_concepto.alignment = Alignment(horizontal="left", vertical="center")
	for c in range(1, 8):
		hoja.cell(fila_enc, c).fill = _RELLENO_ENCABEZADO
		hoja.cell(fila_enc, c).border = _BORDE_CELDA

	columnas_resumen = (
		(8, "valor_neto", "Valor neto"),
		(9, "debito_fiscal", "Débito fiscal"),
		(10, "iva_retenido", "IVA retenido"),
		(11, "iva_percibido", "IVA percibido"),
	)
	for col_idx, _clave, etiqueta in columnas_resumen:
		celda = hoja.cell(fila_enc, col_idx, etiqueta)
		celda.font = _FUENTE_ENCABEZADO
		celda.fill = _RELLENO_ENCABEZADO
		celda.border = _BORDE_CELDA
		celda.alignment = Alignment(horizontal="right", vertical="center")

	fila_actual = fila_enc
	for item in resumen:
		fila_actual += 1
		es_total = bool(item.get("es_total"))
		fuente = _FUENTE_TOTAL if es_total else _FUENTE_TEXTO
		borde = _BORDE_TOTAL if es_total else _BORDE_CELDA

		hoja.merge_cells(start_row=fila_actual, start_column=1, end_row=fila_actual, end_column=7)
		c_concepto = hoja.cell(fila_actual, 1)
		_escribir_celda(c_concepto, item.get("concepto") or "")
		c_concepto.font = fuente
		c_concepto.alignment = Alignment(horizontal="left", vertical="center")
		for c in range(1, 8):
			if es_total:
				hoja.cell(fila_actual, c).fill = _RELLENO_TOTAL
			hoja.cell(fila_actual, c).border = borde

		for col_idx, clave, _etiqueta in columnas_resumen:
			celda = hoja.cell(fila_actual, col_idx)
			valor = item.get(clave)
			if valor is None:
				_escribir_celda(celda, "—")
				celda.alignment = Alignment(horizontal="center", vertical="center")
			else:
				_escribir_celda(celda, valor)
				celda.number_format = FORMATO_MONEDA
				celda.alignment = Alignment(horizontal="right", vertical="center")
			celda.font = fuente
			if es_total:
				celda.fill = _RELLENO_TOTAL
			celda.border = borde

	return fila_actual


def _escribir_linea_firma(hoja, fila_inicio: int) -> int:
	"""Escribe la línea de firma del contador o contribuyente con espacio para firmar."""
	fila_firma = fila_inicio + 2
	hoja.merge_cells(start_row=fila_firma, start_column=1, end_row=fila_firma, end_column=5)
	celda = hoja.cell(fila_firma, 1, "Nombre y firma del contador o contribuyente:")
	celda.font = _FUENTE_ETIQUETA
	celda.alignment = Alignment(horizontal="left", vertical="bottom")
	hoja.row_dimensions[fila_firma].height = 24
	for col_idx in range(6, 11):
		hoja.cell(fila_firma, col_idx).border = _BORDE_FIRMA
	return fila_firma


def crear_xlsx_contribuyentes(
	cabecera: dict,
	filas: list[dict],
	totales: dict[str, Decimal],
	resumen: list[dict],
) -> bytes:
	"""Arma el archivo Excel (.xlsx) del Libro de Ventas a Contribuyentes sin plantilla binaria."""
	libro = Workbook()
	libro.calculation.fullCalcOnLoad = True
	hoja = libro.active
	hoja.title = "VentasContribuyentes"

	_escribir_cabecera(hoja, cabecera, len(COLUMNAS_CONTRIBUYENTES))
	_escribir_encabezados_tabla(hoja, COLUMNAS_CONTRIBUYENTES)

	for num_fila, fila in enumerate(filas, start=_PRIMER_DETALLE):
		for col_idx, (clave, _titulo, _ancho, tipo) in enumerate(COLUMNAS_CONTRIBUYENTES, start=1):
			celda = hoja.cell(num_fila, col_idx)
			if clave == "total_ventas":
				celda.value = f"=ROUND(SUM(J{num_fila}:L{num_fila}),2)"
			elif clave == "subtotal":
				celda.value = f"=ROUND(M{num_fila}+N{num_fila},2)"
			elif clave == "monto_total":
				celda.value = f"=ROUND(O{num_fila}-P{num_fila}+Q{num_fila},2)"
			else:
				_escribir_celda(celda, fila.get(clave))

			celda.font = _FUENTE_TEXTO
			celda.border = _BORDE_CELDA
			if tipo in ("money", "formula_money"):
				celda.number_format = FORMATO_MONEDA
				celda.alignment = Alignment(horizontal="right", vertical="center")
			elif tipo == "int":
				celda.number_format = FORMATO_ENTERO
				celda.alignment = Alignment(horizontal="center", vertical="center")
			else:
				celda.alignment = Alignment(horizontal="left", vertical="center")

	fila_total = _PRIMER_DETALLE + len(filas)
	cols_totales = tuple(
		(idx, clave, "money")
		for idx, (clave, _t, _a, tipo) in enumerate(COLUMNAS_CONTRIBUYENTES, start=1)
		if tipo in ("money", "formula_money")
	)
	fila_fin_control = _escribir_totales_y_control(
		hoja,
		fila_total,
		len(filas),
		totales,
		col_fin_etiqueta=9,
		cols_totales=cols_totales,
		col_estado_inicio=1,
		col_estado_fin=9,
	)
	fila_fin_resumen = _escribir_resumen_operaciones(hoja, fila_fin_control + 2, resumen)
	_escribir_linea_firma(hoja, fila_fin_resumen)

	with BytesIO() as salida:
		libro.save(salida)
		return salida.getvalue()


def crear_xlsx_consumidor(
	cabecera: dict,
	filas: list[dict],
	totales: dict[str, int | Decimal],
) -> bytes:
	"""Arma el archivo Excel (.xlsx) del Libro de Ventas a Consumidor Final sin plantilla binaria."""
	libro = Workbook()
	libro.calculation.fullCalcOnLoad = True
	hoja = libro.active
	hoja.title = "VentasConsumidor"

	_escribir_cabecera(hoja, cabecera, len(COLUMNAS_CONSUMIDOR))
	_escribir_encabezados_tabla(hoja, COLUMNAS_CONSUMIDOR)

	for num_fila, fila in enumerate(filas, start=_PRIMER_DETALLE):
		for col_idx, (clave, _titulo, _ancho, tipo) in enumerate(COLUMNAS_CONSUMIDOR, start=1):
			celda = hoja.cell(num_fila, col_idx)
			if clave == "total_ventas_propias":
				celda.value = f"=ROUND(SUM(F{num_fila}:I{num_fila}),2)"
			else:
				_escribir_celda(celda, fila.get(clave))

			celda.font = _FUENTE_TEXTO
			celda.border = _BORDE_CELDA
			if tipo in ("money", "formula_money"):
				celda.number_format = FORMATO_MONEDA
				celda.alignment = Alignment(horizontal="right", vertical="center")
			elif tipo == "int":
				celda.number_format = FORMATO_ENTERO
				celda.alignment = Alignment(horizontal="right", vertical="center")
			else:
				celda.alignment = Alignment(horizontal="left", vertical="center")

	fila_total = _PRIMER_DETALLE + len(filas)
	cols_totales = (
		(5, "cantidad_documentos", "int"),
		(6, "ventas_no_sujetas", "money"),
		(7, "ventas_exentas", "money"),
		(8, "ventas_gravadas", "money"),
		(9, "exportaciones", "money"),
		(10, "total_ventas_propias", "money"),
		(11, "ventas_terceros", "money"),
	)
	fila_fin_control = _escribir_totales_y_control(
		hoja,
		fila_total,
		len(filas),
		totales,
		col_fin_etiqueta=4,
		cols_totales=cols_totales,
		col_estado_inicio=1,
		col_estado_fin=6,
	)
	_escribir_linea_firma(hoja, fila_fin_control)

	with BytesIO() as salida:
		libro.save(salida)
		return salida.getvalue()


def _lanzar_error_huella() -> None:
	frappe.throw(
		_(
			"El libro de ventas congelado del período no coincide con su huella; "
			"avise a la administración del despacho."
		),
		title=_("Integridad del libro congelado"),
	)


def _leer_libro_ventas_congelado(
	periodo: str,
	file_url: str | None,
	sha256_esperado: str | None,
) -> tuple[str, bytes]:
	"""Lee el archivo congelado del período y verifica su huella SHA-256."""
	url_limpia = file_url.strip() if isinstance(file_url, str) else file_url
	sha_limpio = sha256_esperado.strip() if isinstance(sha256_esperado, str) else sha256_esperado
	if not url_limpia and not sha_limpio:
		frappe.throw(
			_(
				"Este período se cerró antes de que KontaFlow guardara los libros de ventas. "
				"Para obtenerlo, reabra el período y vuelva a cerrarlo; mientras tanto, "
				"puede descargarlo en modo Borrador."
			),
			title=_("Libro de ventas no congelado"),
		)
	if not url_limpia or not sha_limpio:
		_lanzar_error_huella()

	archivo_nombre = frappe.db.get_value(
		"File",
		{
			"file_url": file_url,
			"attached_to_doctype": DOCTYPE_PERIODO,
			"attached_to_name": periodo,
		},
		"name",
	)
	if not archivo_nombre:
		_lanzar_error_huella()

	try:
		archivo_doc = frappe.get_doc("File", archivo_nombre)
		contenido = archivo_doc.get_content()
	except Exception:
		_lanzar_error_huella()

	if isinstance(contenido, str):
		contenido = contenido.encode("utf-8")
	if not isinstance(contenido, (bytes, bytearray)):
		_lanzar_error_huella()

	contenido_bytes = bytes(contenido)
	if hashlib.sha256(contenido_bytes).hexdigest() != sha256_esperado:
		_lanzar_error_huella()

	return archivo_doc.file_name, contenido_bytes


def _datos_empresa_cabecera(company: str) -> dict[str, str]:
	empresa = frappe.db.get_value(
		"Company",
		company,
		["company_name", "tax_id", "kf_nrc", "kf_actividad_economica"],
		as_dict=True,
	)
	if not empresa:
		return {"empresa": company, "nit": "", "nrc": "", "giro": ""}
	giro = ""
	if empresa.get("kf_actividad_economica"):
		giro = (
			frappe.db.get_value(
				"KontaFlow Catalogo Hacienda",
				empresa["kf_actividad_economica"],
				"descripcion",
			)
			or ""
		)
	return {
		"empresa": empresa.get("company_name") or company,
		"nit": empresa.get("tax_id") or "",
		"nrc": empresa.get("kf_nrc") or "",
		"giro": giro,
	}


def generar_libro_ventas(
	company: str,
	periodo: str,
	modo: str = MODO_DEFINITIVO,
	libro: str = LIBRO_CONTRIBUYENTES,
	*,
	permitir_vacio: bool = False,
	congelado: bool = False,
) -> tuple[str, bytes, int]:
	"""Genera el Excel del Libro de Ventas indicado o devuelve el congelado si el período está cerrado.

	``libro`` debe ser ``"Contribuyentes"`` o ``"Consumidor final"``.
	Devuelve ``(nombre_archivo, contenido_xlsx, filas)``.
	``congelado=True`` es de uso exclusivo interno desde ``periodo.servicio.cambiar_estado_periodo``.
	"""
	if not company or not isinstance(company, str):
		frappe.throw(_("Indique la empresa."), title=_("Empresa obligatoria"))
	if not isinstance(periodo, str) or not periodo.strip():
		frappe.throw(_("Indique el período contable."), title=_("Período obligatorio"))
	validar_modo_libro(modo)
	validar_tipo_libro_ventas(libro)

	if not congelado:
		if not _tiene_acceso(company):
			frappe.throw(_("No tiene acceso a la empresa indicada."), frappe.PermissionError)
		verificar_empresa_trabajo(company, pantalla=True)
		frappe.has_permission(DOCTYPE, "read", throw=True)
		frappe.has_permission(DOCTYPE, "export", throw=True)

	datos_periodo = _verificar_periodo_de_empresa(company, periodo)
	estado_periodo = datos_periodo.get("estado")

	if not congelado and modo == MODO_DEFINITIVO and estado_periodo == ESTADO_CERRADO:
		campo_archivo, campo_sha, campo_filas = _CAMPOS_CONGELADO_POR_LIBRO[libro]
		congelado_datos = (
			frappe.db.get_value(
				DOCTYPE_PERIODO,
				periodo,
				[campo_archivo, campo_sha, campo_filas],
				as_dict=True,
			)
			or {}
		)
		nombre_archivo, contenido_bytes = _leer_libro_ventas_congelado(
			periodo,
			congelado_datos.get(campo_archivo),
			congelado_datos.get(campo_sha),
		)
		return nombre_archivo, contenido_bytes, int(congelado_datos.get(campo_filas) or 0)

	tipos = TIPOS_VENTA if libro == LIBRO_CONTRIBUYENTES else TIPOS_CONSUMIDOR
	if congelado:
		registros = _leer_dte_libro_ventas_sin_permisos(company, periodo, modo, tipos=tipos)
	else:
		registros = consultar_dte_libro_ventas(company, periodo, modo, tipos=tipos)

	anio_int, mes_int = int(datos_periodo.anio), int(datos_periodo.mes)
	mes_codigo = f"{anio_int:04d}-{mes_int:02d}"
	datos_empresa = _datos_empresa_cabecera(company)
	cabecera = {
		"encabezado_modo": encabezado_libro_ventas(modo, estado_periodo, congelado=congelado),
		"titulo": TITULO_CONTRIBUYENTES if libro == LIBRO_CONTRIBUYENTES else TITULO_CONSUMIDOR,
		"periodo": f"{MESES_ES[mes_int - 1]} {anio_int}",
		**datos_empresa,
	}

	if libro == LIBRO_CONTRIBUYENTES:
		importes = _importes_exactos_venta([r.name for r in registros])
		libro_contrib = construir_libro_contribuyentes(registros, importes)
		libro_cons = construir_libro_consumidor(registros, importes)
		filas = libro_contrib["filas"]
		if not filas and not permitir_vacio:
			if modo == MODO_BORRADOR:
				frappe.throw(
					_(
						"No hay documentos del Libro de Ventas a Contribuyentes "
						"para la empresa y el período indicados."
					)
				)
			frappe.throw(
				_(
					"No hay DTE contabilizados del Libro de Ventas a Contribuyentes "
					"para la empresa y el período indicados."
				)
			)
		resumen = construir_resumen_operaciones(
			libro_contrib["totales"],
			libro_cons["totales"],
			iva_consumidor=libro_cons["iva_01"],
			iva_retenido_consumidor=libro_cons["iva_retenido_01"],
		)
		contenido = crear_xlsx_contribuyentes(cabecera, filas, libro_contrib["totales"], resumen)
	else:
		importes = _importes_exactos_venta(
			[r.name for r in registros],
			campos=CAMPOS_IMPORTES_CONSUMIDOR,
		)
		libro_cons = construir_libro_consumidor(registros, importes)
		filas = libro_cons["filas"]
		if not filas and not permitir_vacio:
			if modo == MODO_BORRADOR:
				frappe.throw(
					_(
						"No hay documentos del Libro de Ventas a Consumidor Final "
						"para la empresa y el período indicados."
					)
				)
			frappe.throw(
				_(
					"No hay DTE contabilizados del Libro de Ventas a Consumidor Final "
					"para la empresa y el período indicados."
				)
			)
		contenido = crear_xlsx_consumidor(cabecera, filas, libro_cons["totales"])

	nombre = _nombre_archivo_ventas(
		company,
		mes_codigo,
		libro,
		modo,
		estado_periodo,
		congelado=congelado,
	)
	return nombre, contenido, len(filas)
