"""Servicio de consulta, validación y generación de archivos (CSV y Excel) para los anexos del F-07."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from decimal import Decimal
from io import BytesIO
from typing import Any
from unicodedata import normalize

import frappe
from frappe import _
from frappe.utils import now_datetime
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils.cell import get_column_letter

from kontaflow_sv.anexos_f07 import anexo1, anexo2, anexo3, anexo5
from kontaflow_sv.anexos_f07.formato import (
	CERO,
	NIVEL_AVISO,
	NIVEL_ERROR,
	problema,
	redondear_importe,
	serializar_csv,
	tiene_errores,
)
from kontaflow_sv.anexos_f07.renta import (
	CAMPO_RENTA_TIPO_INGRESO,
	CAMPOS_RENTA_EMPRESA,
	validar_tipo_ingreso_empresa,
)
from kontaflow_sv.anexos_f07.resumen import DOCTYPE_F07_PRESENTADO, estado_anexo, ultima_version_f07
from kontaflow_sv.bandeja.reglas import (
	ESTADO_APROBADO,
	ESTADO_CONTABILIZADO,
	ESTADO_EN_REVISION,
	ESTADO_RECIBIDO,
)
from kontaflow_sv.ingesta.dte_venta import DOCTYPE_DTE_VENTA, TIPO_FEX
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.libro_compras.consulta import (
	DOCTYPE as DOCTYPE_DTE_COMPRA,
)
from kontaflow_sv.libro_compras.consulta import (
	DOCTYPE_PERIODO,
	_verificar_periodo_de_empresa,
)
from kontaflow_sv.libro_compras.vista_previa import (
	CAMPOS_IMPORTES as CAMPOS_IMPORTES_COMPRA_LIBRO,
)
from kontaflow_sv.libro_compras.vista_previa import (
	_importes_exactos as _importes_exactos_compra,
)
from kontaflow_sv.libro_compras.vista_previa import (
	resumen_dte_libro,
)
from kontaflow_sv.libro_ventas.consumidor import (
	CAMPOS_IMPORTES_CONSUMIDOR,
	construir_libro_consumidor,
)
from kontaflow_sv.libro_ventas.contribuyentes import (
	CAMPOS_IMPORTES_CONTRIBUYENTES,
	construir_libro_contribuyentes,
)
from kontaflow_sv.libro_ventas.exportacion import (
	FORMATO_MONEDA,
	_datos_empresa_cabecera,
	_escribir_celda,
)
from kontaflow_sv.libro_ventas.vista_previa import _importes_exactos_venta
from kontaflow_sv.periodo.reglas import ESTADO_CERRADO, MESES_ES
from kontaflow_sv.usuarios.espacio import verificar_empresa_trabajo

DOCTYPE_DESCARGA_ANEXO = "KontaFlow Descarga Anexo"
ANEXOS_VALIDOS: tuple[str, ...] = ("1", "2", "3", "5")
FORMATOS_VALIDOS: tuple[str, ...] = ("csv", "xlsx")

MENSAJE_ANEXO_CON_ERRORES = "El anexo tiene errores; revíselos en la pantalla o en el Excel de revisión."
MENSAJE_HUELLA_ANEXO_CONGELADO = (
	"El anexo congelado del período no coincide con su huella; no se puede descargar."
)
MENSAJE_CUADRA_LIBRO = "Cuadra con el libro"
MENSAJE_NO_CUADRA_LIBRO = "No cuadra con el libro: revise"
MENSAJE_SIN_OPERACIONES = "Sin operaciones en el período"
MENSAJE_SIN_PROBLEMAS = "Sin errores ni avisos"

_ESTADOS_SIN_CONTABILIZAR: tuple[str, ...] = (
	ESTADO_RECIBIDO,
	ESTADO_EN_REVISION,
	ESTADO_APROBADO,
)

_CAMPOS_CONSULTA_VENTA: tuple[str, ...] = (
	"name",
	"company",
	"estado",
	"tipo_dte",
	"codigo_generacion",
	"numero_control",
	"fecha_emision",
	"hora_emision",
	"sello_recibido",
	"receptor_tipo_documento",
	"receptor_documento",
	"receptor_nrc",
	"receptor_nombre",
	"receptor_nombre_pais",
	"advertencias",
)

_CAMPOS_CONSULTA_COMPRA: tuple[str, ...] = (
	"name",
	"company",
	"estado",
	"tipo_dte",
	"codigo_generacion",
	"numero_control",
	"fecha_emision",
	"hora_emision",
	"sello_recibido",
	"emisor_tipo_documento",
	"emisor_nit",
	"emisor_nrc",
	"emisor_nombre",
	"clasif_tipo_operacion",
	"clasif_clasificacion",
	"clasif_sector",
	"clasif_tipo_costo_gasto",
)

_CONFIG_ANEXO: dict[str, dict[str, Any]] = {
	"1": {
		"modulo": anexo1,
		"doctype": DOCTYPE_DTE_VENTA,
		"tipos": anexo1.TIPOS_ANEXO_1,
		"titulo": anexo1.TITULO_ANEXO,
	},
	"2": {
		"modulo": anexo2,
		"doctype": DOCTYPE_DTE_VENTA,
		"tipos": anexo2.TIPOS_ANEXO_2,
		"titulo": anexo2.TITULO_ANEXO,
	},
	"3": {
		"modulo": anexo3,
		"doctype": DOCTYPE_DTE_COMPRA,
		"tipos": anexo3.TIPOS_ANEXO_3,
		"titulo": anexo3.TITULO_ANEXO,
	},
	"5": {
		"modulo": anexo5,
		"doctype": DOCTYPE_DTE_COMPRA,
		"tipos": anexo5.TIPOS_ANEXO_5,
		"titulo": anexo5.TITULO_ANEXO,
	},
}

_BORDE_FINO = Side(border_style="thin", color="FFD0D7DE")
_BORDE_CELDA = Border(left=_BORDE_FINO, right=_BORDE_FINO, top=_BORDE_FINO, bottom=_BORDE_FINO)
_BORDE_TOTAL = Border(
	left=_BORDE_FINO,
	right=_BORDE_FINO,
	top=Side(border_style="thin", color="FF333333"),
	bottom=Side(border_style="double", color="FF333333"),
)
_RELLENO_LETRA = PatternFill(patternType="solid", fgColor="FFD9E2F3")
_RELLENO_ENCABEZADO = PatternFill(patternType="solid", fgColor="FFEAF1FB")
_RELLENO_TOTAL = PatternFill(patternType="solid", fgColor="FFF2F4F7")
_FUENTE_TITULO = Font(name="Arial", size=12, bold=True)
_FUENTE_SUBTITULO = Font(name="Arial", size=11, bold=True)
_FUENTE_ETIQUETA = Font(name="Arial", size=10, bold=True)
_FUENTE_TEXTO = Font(name="Arial", size=10)
_FUENTE_ENCABEZADO = Font(name="Arial", size=10, bold=True)
_FUENTE_TOTAL = Font(name="Arial", size=10, bold=True)


def instalar_campos_anexos_f07() -> None:
	"""Crea o actualiza el campo ``kf_renta_tipo_ingreso`` en ``Company`` de forma idempotente."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(CAMPOS_RENTA_EMPRESA, update=True)


def validar_renta_company_doc(doc: Any, method: str | None = None) -> None:
	"""Hook ``validate`` de ``Company``: valida ``kf_renta_tipo_ingreso`` si está informado."""
	errores = validar_tipo_ingreso_empresa(doc.get(CAMPO_RENTA_TIPO_INGRESO))
	if errores:
		frappe.throw("\n".join(errores), exc=frappe.ValidationError)


def normalizar_anexo(anexo: str | int | None) -> str:
	"""Normaliza el selector de anexo («1», 1 o «1 - Ventas a contribuyentes») a ``"1"``, ``"2"``, ``"3"`` o ``"5"``."""
	if anexo is None or isinstance(anexo, bool):
		frappe.throw(_("Indique un anexo válido: 1, 2, 3 o 5."), title=_("Anexo inválido"))
	texto = str(anexo).strip()
	codigo = texto.split(" - ", 1)[0].strip()
	if codigo not in ANEXOS_VALIDOS:
		frappe.throw(_("Indique un anexo válido: 1, 2, 3 o 5."), title=_("Anexo inválido"))
	return codigo


def normalizar_formato(formato: str | None) -> str:
	"""Valida que ``formato`` sea ``"csv"`` o ``"xlsx"``."""
	if not isinstance(formato, str):
		frappe.throw(_("Indique un formato válido: csv o xlsx."), title=_("Formato inválido"))
	limpio = formato.strip().lower()
	if limpio not in FORMATOS_VALIDOS:
		frappe.throw(_("Indique un formato válido: csv o xlsx."), title=_("Formato inválido"))
	return limpio


def nombre_archivo_anexo(company: str, mes_codigo: str, anexo: str, formato: str) -> str:
	"""Construye el nombre ASCII del archivo del anexo (CSV corto para el portal o Excel de revisión)."""
	if formato == "csv":
		aaaamm = re.sub(r"\D", "", mes_codigo)
		return f"F07_A{anexo}_{aaaamm}.csv"
	empresa = normalize("NFKD", company).encode("ascii", "ignore").decode("ascii")
	empresa = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", empresa).strip(" .") or "Empresa"
	return f"F07_anexo{anexo}_{empresa}_{mes_codigo}_revision.xlsx"


def calcular_totales_anexo(
	filas: Sequence[dict],
	columnas: tuple[tuple[str, str, str, str], ...],
) -> dict[str, Decimal]:
	"""Suma las columnas monetarias usando importes ya redondeados a dos decimales."""
	monetarias = [clave for _letra, clave, _enc, tipo in columnas if tipo == "money"]
	totales = dict.fromkeys(monetarias, CERO)
	for fila in filas:
		for clave in monetarias:
			totales[clave] += redondear_importe(fila.get(clave, CERO))
	return totales


def calcular_control_por_tipo(
	anexo: str,
	filas: Sequence[dict],
	*,
	totales_libro: dict[str, Decimal] | None = None,
) -> dict[str, Any]:
	"""Calcula la tabla de control por tipo de documento con signo (las 05 restan) y el cuadre con el libro.

	Función pura: no accede a la base de datos.
	"""
	if anexo == "1":
		campos = (
			("ventas_exentas", "Ventas exentas"),
			("ventas_no_sujetas", "Ventas no sujetas"),
			("ventas_gravadas_locales", "Ventas gravadas locales"),
			("debito_fiscal", "Débito fiscal"),
			("total_ventas", "Total con signo"),
		)
	elif anexo == "2":
		campos = (
			("ventas_exentas", "Ventas exentas"),
			("ventas_no_sujetas", "Ventas no sujetas"),
			("ventas_gravadas_locales", "Ventas gravadas locales"),
			("exportaciones", "Exportaciones"),
			("total_ventas", "Total con signo"),
		)
	elif anexo == "3":
		campos = (
			("compras_exentas_no_sujetas", "Compras exentas y/o no sujetas"),
			("compras_gravadas", "Compras gravadas"),
			("credito_fiscal", "Crédito fiscal"),
			("total_compras", "Total con signo"),
		)
	else:
		campos = (("monto_operacion", "Monto de la operación"),)

	claves = [clave for clave, _etq in campos]
	por_tipo: dict[str, dict[str, Any]] = {}
	total_con_signo = dict.fromkeys(claves, CERO)

	for fila in filas:
		tipo = str(fila.get("tipo_documento") or "")
		if anexo == "5":
			tipo = "14"
		signo = Decimal("-1") if tipo == "05" else Decimal("1")

		if tipo not in por_tipo:
			por_tipo[tipo] = {"tipo_documento": tipo, "cantidad": 0, **dict.fromkeys(claves, CERO)}
		entrada = por_tipo[tipo]
		entrada["cantidad"] += 1

		for clave in claves:
			if anexo == "2" and clave == "exportaciones":
				valor = (
					redondear_importe(fila.get("exportaciones_centroamerica", CERO))
					+ redondear_importe(fila.get("exportaciones_fuera_centroamerica", CERO))
					+ redondear_importe(fila.get("exportaciones_servicios", CERO))
				)
			else:
				valor = redondear_importe(fila.get(clave, CERO))
			con_signo = valor * signo
			entrada[clave] += con_signo
			total_con_signo[clave] += con_signo

	cuadra: bool | None = None
	estado_cuadre = ""
	if totales_libro is not None:
		if anexo == "1":
			total_libro_sin_iva = totales_libro.get("subtotal", CERO) - totales_libro.get(
				"debito_fiscal", CERO
			)
			cuadra = (
				total_con_signo["ventas_exentas"] == totales_libro.get("ventas_exentas", CERO)
				and total_con_signo["ventas_no_sujetas"] == totales_libro.get("ventas_no_sujetas", CERO)
				and total_con_signo["ventas_gravadas_locales"] == totales_libro.get("ventas_gravadas", CERO)
				and total_con_signo["debito_fiscal"] == totales_libro.get("debito_fiscal", CERO)
				and total_con_signo["total_ventas"] == total_libro_sin_iva
			)
		elif anexo == "2":
			cuadra = (
				total_con_signo["ventas_exentas"] == totales_libro.get("ventas_exentas", CERO)
				and total_con_signo["ventas_no_sujetas"] == totales_libro.get("ventas_no_sujetas", CERO)
				and total_con_signo["ventas_gravadas_locales"] == totales_libro.get("ventas_gravadas", CERO)
				and total_con_signo["exportaciones"] == totales_libro.get("exportaciones", CERO)
				and total_con_signo["total_ventas"] == totales_libro.get("total_ventas_propias", CERO)
			)
		elif anexo == "3":
			exentas_libro = totales_libro.get("total_exento", CERO) + totales_libro.get(
				"total_no_sujeto", CERO
			)
			total_libro_sin_iva = totales_libro.get("total_compras", CERO) - totales_libro.get(
				"iva_credito", CERO
			)
			cuadra = (
				total_con_signo["compras_exentas_no_sujetas"] == exentas_libro
				and total_con_signo["compras_gravadas"] == totales_libro.get("total_gravado", CERO)
				and total_con_signo["credito_fiscal"] == totales_libro.get("iva_credito", CERO)
				and total_con_signo["total_compras"] == total_libro_sin_iva
			)
		elif anexo == "5":
			cuadra = total_con_signo["monto_operacion"] == totales_libro.get(
				"compras_sujetos_excluidos", CERO
			)
		if cuadra is not None:
			estado_cuadre = MENSAJE_CUADRA_LIBRO if cuadra else MENSAJE_NO_CUADRA_LIBRO

	return {
		"campos": campos,
		"por_tipo": [por_tipo[t] for t in sorted(por_tipo)],
		"total_con_signo": total_con_signo,
		"cuadra": cuadra,
		"estado_cuadre": estado_cuadre,
	}


def _consultar_registros_contabilizados(
	doctype: str,
	company: str,
	periodo: str,
	tipos: tuple[str, ...],
	campos: tuple[str, ...],
	*,
	aplicar_permisos: bool = True,
) -> list[dict]:
	lector = frappe.get_list if aplicar_permisos else frappe.get_all
	return lector(
		doctype,
		filters=[
			["company", "=", company],
			["estado", "=", ESTADO_CONTABILIZADO],
			["tipo_dte", "in", list(tipos)],
			["periodo", "=", periodo],
		],
		fields=list(campos),
		order_by="fecha_emision asc, hora_emision asc, numero_control asc, name asc",
		limit=0,
	)


def _contar_sin_contabilizar(doctype: str, company: str, periodo: str, tipos: tuple[str, ...]) -> int:
	return int(
		frappe.db.count(
			doctype,
			{
				"company": company,
				"periodo": periodo,
				"tipo_dte": ["in", list(tipos)],
				"estado": ["in", list(_ESTADOS_SIN_CONTABILIZAR)],
			},
		)
	)


def _adjuntar_json_fex(registros: list[dict]) -> None:
	nombres_fex = [r["name"] for r in registros if r.get("tipo_dte") == TIPO_FEX]
	if not nombres_fex:
		return
	filas = frappe.get_all(
		DOCTYPE_DTE_VENTA,
		filters={"name": ["in", nombres_fex]},
		fields=["name", "dte_original"],
		limit_page_length=0,
	)
	por_nombre = {f["name"]: f.get("dte_original") for f in filas}
	for r in registros:
		if r.get("tipo_dte") == TIPO_FEX:
			r["dte_original"] = por_nombre.get(r["name"])


def consultar_anexo_f07(
	company: str,
	periodo: str,
	anexo: str | int,
	*,
	para_exportar: bool = False,
	verificar_permisos: bool = True,
) -> dict[str, Any]:
	"""Consulta los DTE contabilizados del período y construye filas, totales, control y validación."""
	if not company or not isinstance(company, str):
		frappe.throw(_("Indique la empresa."), title=_("Empresa obligatoria"))
	if not isinstance(periodo, str) or not periodo.strip():
		frappe.throw(_("Indique el período contable."), title=_("Período obligatorio"))

	codigo_anexo = normalizar_anexo(anexo)
	cfg = _CONFIG_ANEXO[codigo_anexo]
	doctype = cfg["doctype"]
	tipos = cfg["tipos"]
	modulo = cfg["modulo"]

	if verificar_permisos:
		if not _tiene_acceso(company):
			frappe.throw(_("No tiene acceso a la empresa indicada."), frappe.PermissionError)
		verificar_empresa_trabajo(company, pantalla=True)
		frappe.has_permission(doctype, "read", throw=True)
		if para_exportar:
			frappe.has_permission(doctype, "export", throw=True)

	datos_periodo = _verificar_periodo_de_empresa(company, periodo)
	anio_int = int(datos_periodo.anio)
	mes_int = int(datos_periodo.mes)

	sin_contabilizar = _contar_sin_contabilizar(doctype, company, periodo, tipos)
	problemas_previos: list[dict[str, str]] = []
	if sin_contabilizar > 0:
		problemas_previos.append(
			problema(
				NIVEL_AVISO,
				f"Hay {sin_contabilizar} DTE del período sin contabilizar; no entran en el anexo.",
			)
		)

	totales_libro: dict[str, Decimal] | None = None

	if codigo_anexo == "1":
		registros = _consultar_registros_contabilizados(
			doctype,
			company,
			periodo,
			tipos,
			_CAMPOS_CONSULTA_VENTA,
			aplicar_permisos=verificar_permisos,
		)
		nombres = [r["name"] for r in registros]
		importes = _importes_exactos_venta(nombres, campos=CAMPOS_IMPORTES_CONTRIBUYENTES)
		tipo_ing_emp = frappe.db.get_value("Company", company, CAMPO_RENTA_TIPO_INGRESO)
		filas, problemas = anexo1.construir_anexo1(
			registros,
			anio_periodo=anio_int,
			mes_periodo=mes_int,
			tipo_ingreso_empresa=tipo_ing_emp,
			importes=importes,
		)
		totales_libro = construir_libro_contribuyentes(registros, importes)["totales"]
	elif codigo_anexo == "2":
		registros = _consultar_registros_contabilizados(
			doctype,
			company,
			periodo,
			tipos,
			_CAMPOS_CONSULTA_VENTA,
			aplicar_permisos=verificar_permisos,
		)
		_adjuntar_json_fex(registros)
		nombres = [r["name"] for r in registros]
		importes = _importes_exactos_venta(nombres, campos=CAMPOS_IMPORTES_CONSUMIDOR)
		tipo_ing_emp = frappe.db.get_value("Company", company, CAMPO_RENTA_TIPO_INGRESO)
		filas, problemas = anexo2.construir_anexo2(
			registros,
			anio_periodo=anio_int,
			mes_periodo=mes_int,
			tipo_ingreso_empresa=tipo_ing_emp,
			importes=importes,
		)
		totales_libro = construir_libro_consumidor(registros, importes)["totales"]
	elif codigo_anexo == "3":
		registros = _consultar_registros_contabilizados(
			doctype,
			company,
			periodo,
			tipos,
			_CAMPOS_CONSULTA_COMPRA,
			aplicar_permisos=verificar_permisos,
		)
		nombres = [r["name"] for r in registros]
		importes = _importes_exactos_compra(nombres, campos=CAMPOS_IMPORTES_COMPRA_LIBRO)
		filas, problemas = anexo3.construir_anexo3(
			registros,
			anio_periodo=anio_int,
			mes_periodo=mes_int,
			importes=importes,
		)
		totales_libro = resumen_dte_libro(registros, importes)
	else:
		registros = _consultar_registros_contabilizados(
			doctype,
			company,
			periodo,
			tipos,
			_CAMPOS_CONSULTA_COMPRA,
			aplicar_permisos=verificar_permisos,
		)
		nombres = [r["name"] for r in registros]
		importes = _importes_exactos_compra(nombres, campos=anexo5.CAMPOS_IMPORTES)
		filas, problemas = anexo5.construir_anexo5(
			registros,
			anio_periodo=anio_int,
			mes_periodo=mes_int,
			importes=importes,
		)
		totales_libro = resumen_dte_libro(registros, importes)

	todos_problemas = [*problemas_previos, *problemas]
	totales = calcular_totales_anexo(filas, modulo.COLUMNAS)
	control = calcular_control_por_tipo(codigo_anexo, filas, totales_libro=totales_libro)

	return {
		"anexo": codigo_anexo,
		"titulo": cfg["titulo"],
		"columnas": modulo.COLUMNAS,
		"filas": filas,
		"totales": totales,
		"control": control,
		"problemas": todos_problemas,
		"anio": anio_int,
		"mes": mes_int,
		"fila_a_csv": modulo.fila_a_csv,
	}


def _ancho_columna(tipo: str, encabezado: str) -> float:
	if tipo == "money":
		return 17.0
	return max(14.0, min(36.0, len(encabezado) + 4.0))


def crear_xlsx_anexo(
	*,
	anexo: str,
	titulo: str,
	cabecera: dict[str, str],
	columnas: tuple[tuple[str, str, str, str], ...],
	filas: Sequence[dict],
	totales: dict[str, Decimal],
	control: dict[str, Any],
	problemas: Sequence[dict[str, str]],
) -> bytes:
	"""Arma el Excel de revisión del anexo (openpyxl, sin plantilla) con hoja de detalle y hoja Validación."""
	libro = Workbook()
	libro.calculation.fullCalcOnLoad = True
	hoja = libro.active
	hoja.title = f"Anexo{anexo}"

	num_cols = len(columnas)
	ultima_col = get_column_letter(num_cols)
	col_der_etiq = max(5, min(8, num_cols - 3))
	col_der_val = col_der_etiq + 1

	# Fila 1: Título
	hoja.merge_cells(f"A1:{ultima_col}1")
	_escribir_celda(hoja["A1"], f"Anexo {anexo} del F-07: {titulo}")
	hoja["A1"].font = _FUENTE_TITULO
	hoja["A1"].alignment = Alignment(horizontal="left", vertical="center")
	hoja.row_dimensions[1].height = 22

	# Fila 2: Empresa y Período
	hoja["A2"] = "Empresa:"
	hoja["A2"].font = _FUENTE_ETIQUETA
	hoja.merge_cells(start_row=2, start_column=2, end_row=2, end_column=col_der_etiq - 1)
	_escribir_celda(hoja["B2"], cabecera.get("empresa") or "")
	hoja["B2"].font = _FUENTE_TEXTO

	c_etiq_per = hoja.cell(2, col_der_etiq, "Período:")
	c_etiq_per.font = _FUENTE_ETIQUETA
	hoja.merge_cells(start_row=2, start_column=col_der_val, end_row=2, end_column=num_cols)
	c_val_per = hoja.cell(2, col_der_val)
	_escribir_celda(c_val_per, cabecera.get("periodo") or "")
	c_val_per.font = _FUENTE_TEXTO

	# Fila 3: NIT y NRC
	hoja["A3"] = "NIT:"
	hoja["A3"].font = _FUENTE_ETIQUETA
	hoja.merge_cells(start_row=3, start_column=2, end_row=3, end_column=col_der_etiq - 1)
	_escribir_celda(hoja["B3"], cabecera.get("nit") or "")
	hoja["B3"].font = _FUENTE_TEXTO

	c_etiq_nrc = hoja.cell(3, col_der_etiq, "NRC:")
	c_etiq_nrc.font = _FUENTE_ETIQUETA
	hoja.merge_cells(start_row=3, start_column=col_der_val, end_row=3, end_column=num_cols)
	c_val_nrc = hoja.cell(3, col_der_val)
	_escribir_celda(c_val_nrc, cabecera.get("nrc") or "")
	c_val_nrc.font = _FUENTE_TEXTO

	hoja.row_dimensions[4].height = 8

	# Fila 5: letras de columna; Fila 6: encabezados
	hoja.row_dimensions[5].height = 18
	hoja.row_dimensions[6].height = 30
	for col_idx, (letra_col, _clave, encabezado, tipo) in enumerate(columnas, start=1):
		letra_excel = get_column_letter(col_idx)
		hoja.column_dimensions[letra_excel].width = _ancho_columna(tipo, encabezado)

		c_letra = hoja.cell(5, col_idx)
		_escribir_celda(c_letra, letra_col)
		c_letra.font = _FUENTE_ENCABEZADO
		c_letra.fill = _RELLENO_LETRA
		c_letra.border = _BORDE_CELDA
		c_letra.alignment = Alignment(horizontal="center", vertical="center")

		c_enc = hoja.cell(6, col_idx)
		_escribir_celda(c_enc, encabezado)
		c_enc.font = _FUENTE_ENCABEZADO
		c_enc.fill = _RELLENO_ENCABEZADO
		c_enc.border = _BORDE_CELDA
		c_enc.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

	hoja.freeze_panes = "A7"

	fila_actual = 7
	if not filas:
		hoja.merge_cells(f"A{fila_actual}:{ultima_col}{fila_actual}")
		c_vacio = hoja.cell(fila_actual, 1)
		_escribir_celda(c_vacio, MENSAJE_SIN_OPERACIONES)
		c_vacio.font = _FUENTE_TEXTO
		c_vacio.alignment = Alignment(horizontal="left", vertical="center")
		fila_actual += 1
	else:
		for fila in filas:
			for col_idx, (_letra, clave, _enc, tipo) in enumerate(columnas, start=1):
				celda = hoja.cell(fila_actual, col_idx)
				_escribir_celda(celda, fila.get(clave))
				celda.font = _FUENTE_TEXTO
				celda.border = _BORDE_CELDA
				if tipo == "money":
					celda.number_format = FORMATO_MONEDA
					celda.alignment = Alignment(horizontal="right", vertical="center")
				else:
					celda.alignment = Alignment(horizontal="left", vertical="center")
			fila_actual += 1

	# Fila Total
	primera_money = next(
		(idx for idx, (_l, _c, _e, t) in enumerate(columnas, start=1) if t == "money"),
		1,
	)
	if primera_money > 1:
		hoja.merge_cells(
			start_row=fila_actual,
			start_column=1,
			end_row=fila_actual,
			end_column=primera_money - 1,
		)
	c_tot_etiq = hoja.cell(fila_actual, 1, "Total")
	c_tot_etiq.font = _FUENTE_TOTAL
	c_tot_etiq.alignment = Alignment(horizontal="right", vertical="center")
	for col_idx, (_letra, clave, _enc, tipo) in enumerate(columnas, start=1):
		celda = hoja.cell(fila_actual, col_idx)
		celda.fill = _RELLENO_TOTAL
		celda.border = _BORDE_TOTAL
		celda.font = _FUENTE_TOTAL
		if tipo == "money":
			_escribir_celda(celda, totales.get(clave, CERO))
			celda.number_format = FORMATO_MONEDA
			celda.alignment = Alignment(horizontal="right", vertical="center")

	# Bloque de control por tipo de documento (totales con signo)
	fila_ctrl = fila_actual + 2
	campos_ctrl = control.get("campos") or ()
	cols_ctrl = 2 + len(campos_ctrl)
	hoja.merge_cells(start_row=fila_ctrl, start_column=1, end_row=fila_ctrl, end_column=max(4, cols_ctrl))
	c_ctrl_tit = hoja.cell(fila_ctrl, 1, "Control por tipo de documento (totales con signo)")
	c_ctrl_tit.font = _FUENTE_SUBTITULO
	c_ctrl_tit.alignment = Alignment(horizontal="left", vertical="center")

	fila_ctrl += 1
	encabezados_ctrl = ["Tipo de documento", "Cantidad", *(etq for _clave, etq in campos_ctrl)]
	for idx, texto in enumerate(encabezados_ctrl, start=1):
		celda = hoja.cell(fila_ctrl, idx)
		_escribir_celda(celda, texto)
		celda.font = _FUENTE_ENCABEZADO
		celda.fill = _RELLENO_ENCABEZADO
		celda.border = _BORDE_CELDA
		celda.alignment = Alignment(horizontal="right" if idx >= 2 else "left", vertical="center")

	for item in control.get("por_tipo") or ():
		fila_ctrl += 1
		c_tipo = hoja.cell(fila_ctrl, 1)
		_escribir_celda(c_tipo, item["tipo_documento"])
		c_tipo.font = _FUENTE_TEXTO
		c_tipo.border = _BORDE_CELDA

		c_cant = hoja.cell(fila_ctrl, 2)
		_escribir_celda(c_cant, item["cantidad"])
		c_cant.font = _FUENTE_TEXTO
		c_cant.border = _BORDE_CELDA
		c_cant.alignment = Alignment(horizontal="right", vertical="center")

		for idx, (clave, _etq) in enumerate(campos_ctrl, start=3):
			celda = hoja.cell(fila_ctrl, idx)
			_escribir_celda(celda, item.get(clave, CERO))
			celda.font = _FUENTE_TEXTO
			celda.border = _BORDE_CELDA
			celda.number_format = FORMATO_MONEDA
			celda.alignment = Alignment(horizontal="right", vertical="center")

	fila_ctrl += 1
	c_tot_ctrl = hoja.cell(fila_ctrl, 1, "Total con signo")
	c_tot_ctrl.font = _FUENTE_TOTAL
	c_tot_ctrl.fill = _RELLENO_TOTAL
	c_tot_ctrl.border = _BORDE_TOTAL

	c_cant_tot = hoja.cell(fila_ctrl, 2)
	_escribir_celda(c_cant_tot, sum(item["cantidad"] for item in (control.get("por_tipo") or ())))
	c_cant_tot.font = _FUENTE_TOTAL
	c_cant_tot.fill = _RELLENO_TOTAL
	c_cant_tot.border = _BORDE_TOTAL
	c_cant_tot.alignment = Alignment(horizontal="right", vertical="center")

	total_con_signo = control.get("total_con_signo") or {}
	for idx, (clave, _etq) in enumerate(campos_ctrl, start=3):
		celda = hoja.cell(fila_ctrl, idx)
		_escribir_celda(celda, total_con_signo.get(clave, CERO))
		celda.font = _FUENTE_TOTAL
		celda.fill = _RELLENO_TOTAL
		celda.border = _BORDE_TOTAL
		celda.number_format = FORMATO_MONEDA
		celda.alignment = Alignment(horizontal="right", vertical="center")

	estado_cuadre = control.get("estado_cuadre") or ""
	if estado_cuadre:
		fila_ctrl += 1
		hoja.merge_cells(start_row=fila_ctrl, start_column=1, end_row=fila_ctrl, end_column=max(4, cols_ctrl))
		c_estado = hoja.cell(fila_ctrl, 1)
		_escribir_celda(c_estado, estado_cuadre)
		c_estado.font = _FUENTE_TOTAL if not control.get("cuadra") else _FUENTE_TEXTO
		c_estado.alignment = Alignment(horizontal="left", vertical="center")

	# Hoja Validación
	hoja_val = libro.create_sheet("Validación")
	hoja_val.column_dimensions["A"].width = 14
	hoja_val.column_dimensions["B"].width = 34
	hoja_val.column_dimensions["C"].width = 80
	if not problemas:
		_escribir_celda(hoja_val["A1"], MENSAJE_SIN_PROBLEMAS)
		hoja_val["A1"].font = _FUENTE_TEXTO
	else:
		for col_idx, titulo_col in enumerate(("Nivel", "Documento", "Detalle"), start=1):
			celda = hoja_val.cell(1, col_idx)
			_escribir_celda(celda, titulo_col)
			celda.font = _FUENTE_ENCABEZADO
			celda.fill = _RELLENO_ENCABEZADO
			celda.border = _BORDE_CELDA

		ordenados = sorted(problemas, key=lambda p: 0 if p.get("nivel") == NIVEL_ERROR else 1)
		for row_idx, item in enumerate(ordenados, start=2):
			etiqueta_nivel = "Error" if item.get("nivel") == NIVEL_ERROR else "Aviso"
			for col_idx, valor in enumerate(
				(etiqueta_nivel, item.get("documento") or "", item.get("mensaje") or ""),
				start=1,
			):
				celda = hoja_val.cell(row_idx, col_idx)
				_escribir_celda(celda, valor)
				celda.font = _FUENTE_TEXTO
				celda.border = _BORDE_CELDA

	with BytesIO() as salida:
		libro.save(salida)
		return salida.getvalue()


def _lanzar_error_huella_anexo() -> None:
	frappe.throw(
		_(MENSAJE_HUELLA_ANEXO_CONGELADO),
		title=_("Integridad del anexo congelado"),
	)


def _leer_anexo_congelado(
	periodo: str,
	nombre_por_defecto: str,
	file_url: str | None,
	sha256_esperado: str | None,
	filas: int | None,
	*,
	doctype_adjunto: str = DOCTYPE_PERIODO,
) -> tuple[str, bytes, int]:
	"""Lee el CSV guardado de un anexo (del período o de una versión presentada) y verifica su huella SHA-256."""
	url_limpia = file_url.strip() if isinstance(file_url, str) else file_url
	sha_limpio = sha256_esperado.strip() if isinstance(sha256_esperado, str) else sha256_esperado
	filas_int = int(filas or 0)

	if not url_limpia and not sha_limpio and filas_int == 0:
		return nombre_por_defecto, b"", 0
	if not url_limpia or not sha_limpio:
		_lanzar_error_huella_anexo()

	archivo_nombre = frappe.db.get_value(
		"File",
		{
			"file_url": url_limpia,
			"attached_to_doctype": doctype_adjunto,
			"attached_to_name": periodo,
		},
		"name",
	)
	if not archivo_nombre:
		_lanzar_error_huella_anexo()

	try:
		archivo_doc = frappe.get_doc("File", archivo_nombre)
		contenido = archivo_doc.get_content(encodings=())
	except Exception:
		_lanzar_error_huella_anexo()

	if not isinstance(contenido, (bytes, bytearray)):
		_lanzar_error_huella_anexo()

	contenido_bytes = bytes(contenido)
	if hashlib.sha256(contenido_bytes).hexdigest() != sha_limpio:
		_lanzar_error_huella_anexo()

	return archivo_doc.file_name or nombre_por_defecto, contenido_bytes, filas_int


def normalizar_version_f07(version: int | str | None) -> int | None:
	"""Valida el número de versión pedido; ``None`` (o vacío) significa el anexo del período, sin versión."""
	if version is None or (isinstance(version, str) and not version.strip()):
		return None
	texto = str(version).strip()
	if isinstance(version, bool) or not texto.isdecimal() or int(texto) < 1:
		frappe.throw(_("Indique un número de versión válido del F-07."), title=_("Versión inválida"))
	return int(texto)


def _leer_anexo_de_version(
	periodo: str,
	codigo_anexo: str,
	nombre_por_defecto: str,
	*,
	version: int | None = None,
	copia_periodo: dict[str, Any] | None = None,
) -> tuple[str, bytes, int]:
	"""Lee el CSV de un anexo tal como se presentó en ``version`` (por defecto, la vigente).

	Con ``copia_periodo`` exige además que la copia guardada en el período coincida con la versión: si no
	coincide, alguna de las dos se alteró y no se entrega ninguna.
	"""
	filtros: dict[str, Any] = {"periodo": periodo}
	if version is None:
		ultima = ultima_version_f07(periodo)
		filtros["name"] = ultima["name"] if ultima else ""
	else:
		filtros["version"] = version
	campos = [f"anexo{codigo_anexo}_{sufijo}" for sufijo in ("archivo", "sha256", "filas")]
	datos = frappe.db.get_value(DOCTYPE_F07_PRESENTADO, filtros, ["name", *campos], as_dict=True)
	if not datos:
		frappe.throw(
			_("El período no tiene la versión {0} del F-07 presentado.").format(version or 1),
			title=_("Versión inválida"),
		)
	archivo, sha256, filas = (datos.get(campo) for campo in campos)
	if copia_periodo is not None and (
		(copia_periodo.get(campos[0]) or "") != (archivo or "")
		or (copia_periodo.get(campos[1]) or "") != (sha256 or "")
	):
		_lanzar_error_huella_anexo()
	return _leer_anexo_congelado(
		datos["name"],
		nombre_por_defecto,
		archivo,
		sha256,
		filas,
		doctype_adjunto=DOCTYPE_F07_PRESENTADO,
	)


def registrar_descarga_anexo(
	*,
	periodo: str,
	company: str,
	anexo: str,
	contenido: bytes,
	filas: int,
	version_f07: int | None = None,
) -> dict[str, Any]:
	"""Registra una descarga CSV exitosa en ``KontaFlow Descarga Anexo``.

	``version_f07`` se indica solo cuando se pidió una versión presentada concreta.
	"""
	codigo_anexo = normalizar_anexo(anexo)
	sha256 = hashlib.sha256(contenido).hexdigest()
	ahora = now_datetime()
	usuario = frappe.session.user
	doc = frappe.get_doc(
		{
			"doctype": DOCTYPE_DESCARGA_ANEXO,
			"periodo": periodo,
			"company": company,
			"anexo": codigo_anexo,
			"version_f07": int(version_f07 or 0),
			"usuario": usuario,
			"fecha": ahora,
			"sha256": sha256,
			"filas": int(filas),
		}
	)
	doc.insert(ignore_permissions=True)
	return {
		"name": doc.name,
		"periodo": periodo,
		"company": company,
		"anexo": codigo_anexo,
		"usuario": usuario,
		"fecha": str(ahora),
		"sha256": sha256,
		"filas": int(filas),
	}


def obtener_ultima_descarga_anexo(periodo: str, anexo: str) -> dict[str, Any] | None:
	"""Devuelve la última descarga CSV registrada para ``(periodo, anexo)`` o ``None``.

	No cuenta las descargas de una versión presentada pedida expresamente: consultar una versión antigua
	no dice nada sobre el anexo actual.
	"""
	codigo_anexo = normalizar_anexo(anexo)
	filas = frappe.get_all(
		DOCTYPE_DESCARGA_ANEXO,
		filters={"periodo": periodo, "anexo": codigo_anexo, "version_f07": 0},
		fields=["usuario", "fecha", "sha256", "filas"],
		order_by="fecha desc, creation desc",
		limit_page_length=1,
	)
	if not filas:
		return None
	fila = filas[0]
	return {
		"usuario": fila.get("usuario") or "",
		"fecha": str(fila.get("fecha")) if fila.get("fecha") else "",
		"sha256": fila.get("sha256") or "",
		"filas": int(fila.get("filas") or 0),
	}


def evaluar_un_anexo_periodo(doc, anexo: str) -> dict[str, Any]:
	"""Evalúa un solo anexo (1, 2, 3 o 5) de ``doc`` para la sala de impuestos, verificación y checklist."""
	codigo = normalizar_anexo(anexo)
	esta_cerrado_congelado = doc.estado == ESTADO_CERRADO and bool((doc.get("acuse_f07") or "").strip())
	consulta = consultar_anexo_f07(
		doc.company,
		doc.name,
		codigo,
		para_exportar=False,
		verificar_permisos=False,
	)
	problemas = consulta["problemas"]
	errores = sum(1 for p in problemas if p.get("nivel") == NIVEL_ERROR)
	avisos = sum(1 for p in problemas if p.get("nivel") == NIVEL_AVISO)
	filas_count = len(consulta["filas"])

	sha256_actual: str | None = None
	if errores == 0:
		fila_a_csv = consulta["fila_a_csv"]
		contenido_csv = serializar_csv([fila_a_csv(f) for f in consulta["filas"]])
		sha256_actual = hashlib.sha256(contenido_csv).hexdigest()

	ultima = obtener_ultima_descarga_anexo(doc.name, codigo)
	info_estado = estado_anexo(
		filas=filas_count,
		errores=errores,
		sha256_actual=sha256_actual,
		ultima_descarga_sha256=ultima["sha256"] if ultima else None,
		ultima_descarga_fecha=ultima["fecha"] if ultima else None,
	)

	archivo_congelado = (doc.get(f"anexo{codigo}_archivo") or "") if esta_cerrado_congelado else ""
	sha256_congelado = (doc.get(f"anexo{codigo}_sha256") or "") if esta_cerrado_congelado else ""
	filas_congelado = int(doc.get(f"anexo{codigo}_filas") or 0) if esta_cerrado_congelado else filas_count

	return {
		"anexo": codigo,
		"titulo": consulta["titulo"],
		"estado": info_estado["estado"],
		"nota": info_estado["nota"],
		"cambio_desde_descarga": info_estado["cambio_desde_descarga"],
		"filas": filas_congelado if esta_cerrado_congelado else filas_count,
		"errores": errores,
		"avisos": avisos,
		"ultima_descarga": ultima,
		"congelado": esta_cerrado_congelado,
		"archivo_congelado": archivo_congelado,
		"sha256_congelado": sha256_congelado,
		"filas_actuales": filas_count,
		"sha256_actual": sha256_actual,
	}


def evaluar_anexos_periodo(doc) -> list[dict[str, Any]]:
	"""Evalúa los cuatro anexos (1, 2, 3 y 5) de ``doc`` para la sala de impuestos y la verificación."""
	return [evaluar_un_anexo_periodo(doc, codigo) for codigo in ANEXOS_VALIDOS]


def _leer_anexo_guardado(
	company: str,
	periodo: str,
	codigo_anexo: str,
	datos_periodo: Any,
	*,
	numero_version: int | None,
) -> tuple[str, bytes, int] | None:
	"""Devuelve el CSV guardado que corresponde entregar, o ``None`` si hay que generarlo con los datos actuales."""
	mes_codigo = f"{int(datos_periodo.anio):04d}-{int(datos_periodo.mes):02d}"
	nombre_defecto = nombre_archivo_anexo(company, mes_codigo, codigo_anexo, "csv")
	if numero_version is not None:
		return _leer_anexo_de_version(periodo, codigo_anexo, nombre_defecto, version=numero_version)

	campos = [f"anexo{codigo_anexo}_{sufijo}" for sufijo in ("archivo", "sha256", "filas")]
	copia = frappe.db.get_value(DOCTYPE_PERIODO, periodo, ["acuse_f07", *campos], as_dict=True) or {}
	esta_cerrado = datos_periodo.get("estado") == ESTADO_CERRADO
	vigente = ultima_version_f07(periodo)
	if vigente is not None:
		if not esta_cerrado:
			# Sin permisos de usuario: la huella presentada es la del anexo completo del período.
			actual = consultar_anexo_f07(company, periodo, codigo_anexo, verificar_permisos=False)
			if tiene_errores(actual["problemas"]):
				return None
			contenido_actual = (
				serializar_csv([actual["fila_a_csv"](f) for f in actual["filas"]]) if actual["filas"] else b""
			)
			sha_actual = hashlib.sha256(contenido_actual).hexdigest() if actual["filas"] else ""
			sha_presentado = frappe.db.get_value(DOCTYPE_F07_PRESENTADO, vigente["name"], campos[1]) or ""
			if sha_actual != sha_presentado:
				return None
		return _leer_anexo_de_version(periodo, codigo_anexo, nombre_defecto, copia_periodo=copia)

	if esta_cerrado and (copia.get("acuse_f07") or "").strip():
		# Cerrado antes de guardar versiones del F-07 y todavía sin migrar.
		return _leer_anexo_congelado(periodo, nombre_defecto, *(copia.get(campo) for campo in campos))
	return None


def generar_anexo_f07(
	company: str,
	periodo: str,
	anexo: str | int,
	formato: str = "csv",
	*,
	congelado: bool = False,
	incluir_conteo: bool = False,
	version: int | str | None = None,
) -> tuple[str, bytes] | tuple[str, bytes, int]:
	"""Genera el archivo CSV (para el portal de Hacienda) o el Excel de revisión del anexo indicado.

	Con un F-07 presentado y ``formato="csv"``, entrega el archivo guardado después de verificar su huella
	SHA-256; si el período se reabrió y los datos del anexo cambiaron, genera un CSV nuevo para preparar la
	modificatoria. ``version`` pide el CSV de una versión presentada concreta.
	``congelado=True`` es de uso interno al registrar el F-07.
	"""
	fmt = normalizar_formato(formato)
	codigo_anexo = normalizar_anexo(anexo)
	numero_version = normalizar_version_f07(version)
	if numero_version is not None and fmt != "csv":
		frappe.throw(
			_("De una versión presentada solo se descarga el archivo CSV."),
			title=_("Formato inválido"),
		)

	if not congelado and fmt == "csv":
		if not company or not isinstance(company, str):
			frappe.throw(_("Indique la empresa."), title=_("Empresa obligatoria"))
		if not isinstance(periodo, str) or not periodo.strip():
			frappe.throw(_("Indique el período contable."), title=_("Período obligatorio"))
		doctype = _CONFIG_ANEXO[codigo_anexo]["doctype"]
		if not _tiene_acceso(company):
			frappe.throw(_("No tiene acceso a la empresa indicada."), frappe.PermissionError)
		verificar_empresa_trabajo(company, pantalla=True)
		frappe.has_permission(doctype, "read", throw=True)
		frappe.has_permission(doctype, "export", throw=True)
		datos_periodo = _verificar_periodo_de_empresa(company, periodo)
		entregado = _leer_anexo_guardado(
			company, periodo, codigo_anexo, datos_periodo, numero_version=numero_version
		)
		if entregado is not None:
			return entregado if incluir_conteo else entregado[:2]

	resultado = consultar_anexo_f07(
		company,
		periodo,
		codigo_anexo,
		para_exportar=not congelado,
		verificar_permisos=not congelado,
	)

	mes_codigo = f"{resultado['anio']:04d}-{resultado['mes']:02d}"
	nombre = nombre_archivo_anexo(company, mes_codigo, codigo_anexo, fmt)
	num_filas = len(resultado["filas"])

	if fmt == "csv":
		if tiene_errores(resultado["problemas"]):
			frappe.throw(_(MENSAJE_ANEXO_CON_ERRORES), title=_("Anexo con errores"))
		fila_a_csv = resultado["fila_a_csv"]
		filas_csv = [fila_a_csv(f) for f in resultado["filas"]]
		contenido_csv = serializar_csv(filas_csv)
		if incluir_conteo:
			return nombre, contenido_csv, num_filas
		return nombre, contenido_csv

	datos_empresa = _datos_empresa_cabecera(company)
	cabecera = {
		"empresa": datos_empresa["empresa"],
		"nit": datos_empresa["nit"],
		"nrc": datos_empresa["nrc"],
		"periodo": f"{MESES_ES[resultado['mes'] - 1]} {resultado['anio']}",
	}
	contenido = crear_xlsx_anexo(
		anexo=codigo_anexo,
		titulo=resultado["titulo"],
		cabecera=cabecera,
		columnas=resultado["columnas"],
		filas=resultado["filas"],
		totales=resultado["totales"],
		control=resultado["control"],
		problemas=resultado["problemas"],
	)
	if incluir_conteo:
		return nombre, contenido, num_filas
	return nombre, contenido
