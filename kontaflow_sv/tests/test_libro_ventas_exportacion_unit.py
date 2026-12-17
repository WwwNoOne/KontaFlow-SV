"""Pruebas unitarias puras (sin MariaDB) de los Excel de ventas y su interfaz (KF-13.2 parte 2)."""

from __future__ import annotations

import unittest
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook
from openpyxl.utils.cell import get_column_letter

from kontaflow_sv.libro_compras.consulta import MODO_BORRADOR, MODO_DEFINITIVO
from kontaflow_sv.libro_compras.exportacion import encabezado_libro_compras
from kontaflow_sv.libro_ventas.consumidor import construir_libro_consumidor
from kontaflow_sv.libro_ventas.contribuyentes import (
	construir_libro_contribuyentes,
	construir_resumen_operaciones,
)
from kontaflow_sv.libro_ventas.exportacion import (
	COLUMNAS_CONSUMIDOR,
	COLUMNAS_CONTRIBUYENTES,
	FORMATO_ENTERO,
	FORMATO_MONEDA,
	FORMATO_MONEDA_CONTROL,
	LIBRO_CONSUMIDOR,
	LIBRO_CONTRIBUYENTES,
	MENSAJE_HUELLA_CONGELADO,
	MENSAJE_SIN_LIBRO_VENTAS_CONGELADO,
	TITULO_CONSUMIDOR,
	TITULO_CONTRIBUYENTES,
	_leer_libro_ventas_congelado,
	_nombre_archivo_ventas,
	crear_xlsx_consumidor,
	crear_xlsx_contribuyentes,
	encabezado_libro_ventas,
)
from kontaflow_sv.periodo.reglas import (
	ESTADO_ABIERTO,
	ESTADO_CERRADO,
	ESTADO_DECLARADO,
	ESTADO_EN_REVISION,
	es_nombre_libro_congelado,
)

D = Decimal
RAIZ_APP = Path(__file__).resolve().parents[1]


def _cabecera(
	libro: str, *, modo: str = MODO_DEFINITIVO, estado: str = ESTADO_CERRADO, congelado: bool = False
):
	return {
		"encabezado_modo": encabezado_libro_ventas(modo, estado, congelado=congelado),
		"titulo": TITULO_CONTRIBUYENTES if libro == LIBRO_CONTRIBUYENTES else TITULO_CONSUMIDOR,
		"empresa": "Comercial Ejemplo, S.A. de C.V.",
		"nit": "0614-120390-101-2",
		"nrc": "123456-7",
		"giro": "Venta al por menor de productos alimenticios",
		"periodo": "Noviembre 2026",
	}


def _datos_contribuyentes():
	registros = [
		{
			"name": "V-01",
			"tipo_dte": "03",
			"fecha_emision": "2026-11-05",
			"hora_emision": "09:15:00",
			"codigo_generacion": "UUID-CCF-01",
			"sello_recibido": "SELLO-CCF-01",
			"numero_control": "DTE-03-M001P001-000000000000001",
			"receptor_nrc": "300003",
			"receptor_nombre": "=Cliente Formula",
			"receptor_tipo_documento": "36",
			"receptor_documento": "00000000000004",
			"total_no_suj": D("10.00"),
			"total_exenta": D("20.00"),
			"total_gravada": D("200.00"),
			"descu_no_suj": D("0.00"),
			"descu_exenta": D("0.00"),
			"descu_gravada": D("0.00"),
			"iva": D("26.00"),
			"iva_retenido": D("2.00"),
			"iva_percibido": D("1.50"),
		},
		{
			"name": "V-02",
			"tipo_dte": "05",
			"fecha_emision": "2026-11-10",
			"hora_emision": "14:00:00",
			"codigo_generacion": "UUID-NC-02",
			"sello_recibido": "SELLO-NC-02",
			"numero_control": "DTE-05-M001P001-000000000000002",
			"receptor_nrc": "300004",
			"receptor_nombre": "Cliente DUI, S.A.",
			"receptor_tipo_documento": "13",
			"receptor_documento": "00000004-5",
			"total_no_suj": D("0.00"),
			"total_exenta": D("0.00"),
			"total_gravada": D("50.00"),
			"descu_no_suj": D("0.00"),
			"descu_exenta": D("0.00"),
			"descu_gravada": D("0.00"),
			"iva": D("6.50"),
			"iva_retenido": D("0.00"),
			"iva_percibido": D("0.00"),
		},
	]
	libro_c = construir_libro_contribuyentes(registros)
	libro_f = _datos_consumidor()
	resumen = construir_resumen_operaciones(
		libro_c["totales"],
		libro_f["totales"],
		iva_consumidor=libro_f["iva_01"],
		iva_retenido_consumidor=libro_f["iva_retenido_01"],
	)
	return libro_c, resumen


def _datos_consumidor():
	registros = [
		{
			"name": "F-01",
			"tipo_dte": "01",
			"fecha_emision": "2026-11-04",
			"numero_control": "DTE-01-M001P001-000000000000009",
			"total_no_suj": D("5.00"),
			"total_exenta": D("10.00"),
			"total_gravada": D("100.00"),
			"descu_no_suj": D("0.00"),
			"descu_exenta": D("0.00"),
			"descu_gravada": D("0.00"),
			# Difiere en 1 centavo de 100 - 100/1.13 = 11.50 para probar que usa el IVA del DTE
			"iva": D("11.51"),
			"iva_retenido": D("0.50"),
			"monto_total_operacion": D("115.00"),
		},
		{
			"name": "F-02",
			"tipo_dte": "01",
			"fecha_emision": "2026-11-04",
			"numero_control": "DTE-01-M001P001-000000000000010",
			"total_no_suj": D("0.00"),
			"total_exenta": D("0.00"),
			"total_gravada": D("11.30"),
			"descu_no_suj": D("0.00"),
			"descu_exenta": D("0.00"),
			"descu_gravada": D("0.00"),
			"iva": D("1.30"),
			"iva_retenido": D("0.00"),
			"monto_total_operacion": D("11.30"),
		},
		{
			"name": "X-01",
			"tipo_dte": "11",
			"fecha_emision": "2026-11-06",
			"numero_control": "DTE-11-M001P001-000000000000001",
			"total_no_suj": D("0.00"),
			"total_exenta": D("0.00"),
			"total_gravada": D("200.00"),
			"descu_no_suj": D("0.00"),
			"descu_exenta": D("0.00"),
			"descu_gravada": D("0.00"),
			"iva": D("0.00"),
			"iva_retenido": D("0.00"),
			"monto_total_operacion": D("275.00"),
		},
	]
	return construir_libro_consumidor(registros)


class TestEncabezadoYNombreVentas(unittest.TestCase):
	def test_encabezado_y_nombre_archivo_segun_modo_y_estado(self):
		"""Mutación que detecta: devolver encabezado A1 o nombre de archivo incorrectos según modo/estado o alterar compras."""
		self.assertEqual(
			encabezado_libro_ventas(MODO_BORRADOR, ESTADO_ABIERTO),
			"LIBRO DE VENTAS — BORRADOR (incluye DTE sin contabilizar; no válido para declarar)",
		)
		self.assertEqual(
			encabezado_libro_ventas(MODO_DEFINITIVO, ESTADO_EN_REVISION),
			"LIBRO DE VENTAS — PRELIMINAR (período «En revisión»; puede cambiar hasta el cierre)",
		)
		self.assertEqual(
			encabezado_libro_ventas(MODO_DEFINITIVO, ESTADO_DECLARADO),
			"LIBRO DE VENTAS — PRELIMINAR (período «Declarado»; puede cambiar hasta el cierre)",
		)
		self.assertEqual(
			encabezado_libro_ventas(MODO_DEFINITIVO, ESTADO_DECLARADO, congelado=True),
			"LIBRO DE VENTAS",
		)
		self.assertEqual(
			encabezado_libro_ventas(MODO_DEFINITIVO, ESTADO_CERRADO),
			"LIBRO DE VENTAS",
		)
		with self.assertRaises(ValueError):
			encabezado_libro_ventas("Desconocido", ESTADO_ABIERTO)

		# Compras no debe cambiar
		self.assertEqual(encabezado_libro_compras(MODO_DEFINITIVO, ESTADO_CERRADO), "LIBRO DE COMPRAS")
		self.assertIn("libro de ventas", MENSAJE_HUELLA_CONGELADO)

		nombre_contrib = _nombre_archivo_ventas(
			"Mi Empresa",
			"2026-11",
			LIBRO_CONTRIBUYENTES,
			MODO_DEFINITIVO,
			ESTADO_CERRADO,
		)
		self.assertEqual(nombre_contrib, "libro_ventas_contribuyentes_Mi Empresa_2026-11_definitivo.xlsx")
		self.assertTrue(es_nombre_libro_congelado(nombre_contrib))

		nombre_cons_bor = _nombre_archivo_ventas(
			"Mi Empresa",
			"2026-11",
			LIBRO_CONSUMIDOR,
			MODO_BORRADOR,
			ESTADO_ABIERTO,
		)
		self.assertEqual(nombre_cons_bor, "libro_ventas_consumidor_final_Mi Empresa_2026-11_borradores.xlsx")
		self.assertFalse(es_nombre_libro_congelado(nombre_cons_bor))

		nombre_cons_pre = _nombre_archivo_ventas(
			"Mi Empresa",
			"2026-11",
			LIBRO_CONSUMIDOR,
			MODO_DEFINITIVO,
			ESTADO_EN_REVISION,
		)
		self.assertEqual(nombre_cons_pre, "libro_ventas_consumidor_final_Mi Empresa_2026-11_preliminar.xlsx")

	def test_leer_congelado_distingue_cierre_previo_de_huella_faltante(self):
		"""Mutación que detecta: lanzar MENSAJE_HUELLA_CONGELADO cuando archivo y huella están ambos vacíos o mezclar ambos casos."""

		def _simular_throw(msg, *args, **kwargs):
			raise ValueError(msg)

		with (
			patch("kontaflow_sv.libro_ventas.exportacion._", side_effect=lambda msg: msg),
			patch("kontaflow_sv.libro_ventas.exportacion.frappe.throw", side_effect=_simular_throw),
		):
			for url, sha in ((None, None), ("", ""), ("   ", "")):
				with self.subTest(caso="ambos_vacios", url=url, sha=sha):
					with self.assertRaises(ValueError) as ctx:
						_leer_libro_ventas_congelado("EMP-2025-10", url, sha)
					self.assertEqual(str(ctx.exception), MENSAJE_SIN_LIBRO_VENTAS_CONGELADO)

			for url, sha in (
				("/private/files/libro.xlsx", None),
				("/private/files/libro.xlsx", ""),
				(None, "a" * 64),
				("", "a" * 64),
			):
				with self.subTest(caso="uno_solo_vacio", url=url, sha=sha):
					with self.assertRaises(ValueError) as ctx:
						_leer_libro_ventas_congelado("EMP-2025-10", url, sha)
					self.assertEqual(str(ctx.exception), MENSAJE_HUELLA_CONGELADO)


class TestExcelContribuyentesUnit(unittest.TestCase):
	def test_cabecera_completa_y_encabezado_modo(self):
		"""Mutación que detecta: omitir empresa, NIT, NRC, giro, título, período o encabezado de modo en cabecera."""
		libro_c, resumen = _datos_contribuyentes()
		contenido = crear_xlsx_contribuyentes(
			_cabecera(LIBRO_CONTRIBUYENTES, modo=MODO_DEFINITIVO, estado=ESTADO_EN_REVISION),
			libro_c["filas"],
			libro_c["totales"],
			resumen,
		)
		wb = load_workbook(BytesIO(contenido))
		self.assertTrue(wb.calculation.fullCalcOnLoad)
		hoja = wb["VentasContribuyentes"]

		self.assertEqual(
			hoja["A1"].value,
			"LIBRO DE VENTAS — PRELIMINAR (período «En revisión»; puede cambiar hasta el cierre)",
		)
		self.assertEqual(hoja["A2"].value, TITULO_CONTRIBUYENTES)
		self.assertEqual(hoja["B3"].value, "Comercial Ejemplo, S.A. de C.V.")
		self.assertEqual(hoja["H3"].value, "Noviembre 2026")
		self.assertEqual(hoja["B4"].value, "0614-120390-101-2")
		self.assertEqual(hoja["H4"].value, "123456-7")
		self.assertEqual(hoja["B5"].value, "Venta al por menor de productos alimenticios")
		self.assertEqual(hoja.freeze_panes, "A8")

	def test_columnas_orden_formatos_y_formulas_detalle(self):
		"""Mutación que detecta: desordenar columnas de §2, omitir formato negativo en rojo o inyectar fórmulas en texto."""
		libro_c, resumen = _datos_contribuyentes()
		contenido = crear_xlsx_contribuyentes(
			_cabecera(LIBRO_CONTRIBUYENTES),
			libro_c["filas"],
			libro_c["totales"],
			resumen,
		)
		hoja = load_workbook(BytesIO(contenido))["VentasContribuyentes"]

		encabezados = [hoja.cell(7, i).value for i in range(1, len(COLUMNAS_CONTRIBUYENTES) + 1)]
		self.assertEqual(encabezados, [t for _k, t, _a, _tipo in COLUMNAS_CONTRIBUYENTES])

		# Fila 8 (CCF)
		self.assertEqual(hoja["A8"].value, 1)
		self.assertEqual(hoja["B8"].value, "05-11-2026")
		self.assertEqual(hoja["G8"].value, "=Cliente Formula")
		self.assertEqual(hoja["G8"].data_type, "s")
		self.assertIsNone(hoja["H8"].value)
		self.assertEqual(hoja["I8"].value, "00000000000004")
		self.assertEqual((D(str(hoja["L8"].value)), hoja["L8"].data_type), (D("200.00"), "n"))
		self.assertEqual(hoja["M8"].value, "=ROUND(SUM(J8:L8),2)")
		self.assertEqual(hoja["O8"].value, "=ROUND(M8+N8,2)")
		self.assertEqual(hoja["R8"].value, "=ROUND(O8-P8+Q8,2)")

		# Fila 9 (NC en negativo) y formato numérico con negativos en rojo
		self.assertEqual(D(str(hoja["L9"].value)), D("-50.00"))
		self.assertEqual(D(str(hoja["N9"].value)), D("-6.50"))
		self.assertEqual(hoja["H9"].value, "00000004-5")
		for col_idx in range(10, 19):
			celda = hoja.cell(9, col_idx)
			self.assertEqual(celda.number_format, FORMATO_MONEDA)
			self.assertIn("[Red]", celda.number_format)

	def test_fila_total_control_resumen_y_firma(self):
		"""Mutación que detecta: omitir la fila de control, el resumen de §4 (con IVA del DTE) o la línea de firma."""
		libro_c, resumen = _datos_contribuyentes()
		contenido = crear_xlsx_contribuyentes(
			_cabecera(LIBRO_CONTRIBUYENTES),
			libro_c["filas"],
			libro_c["totales"],
			resumen,
		)
		hoja = load_workbook(BytesIO(contenido))["VentasContribuyentes"]

		fila_total = 10  # 2 filas de detalle: 8 y 9
		fila_control = 11
		fila_estado = 12

		self.assertEqual(hoja[f"A{fila_total}"].value, "Total del mes")
		self.assertEqual(hoja[f"A{fila_control}"].value, "Total exportado por KontaFlow (control)")
		self.assertEqual(hoja[f"L{fila_total}"].value, "=ROUND(SUM(L8:L9),2)")
		self.assertEqual(D(str(hoja[f"L{fila_control}"].value)), D("150.00"))
		self.assertEqual(hoja[f"L{fila_control}"].number_format, FORMATO_MONEDA_CONTROL)
		self.assertNotIn("[Red]", hoja[f"L{fila_control}"].number_format)
		self.assertTrue(hoja[f"L{fila_control}"].font.italic)
		self.assertEqual(hoja[f"L{fila_control}"].font.color.rgb, "FF666666")

		formula_estado = hoja[f"A{fila_estado}"].value
		self.assertIn("Cuadra con la exportación", formula_estado)
		self.assertIn("Editado a mano: revise los totales", formula_estado)
		self.assertEqual(
			[str(f.sqref) for f in hoja.conditional_formatting], [f"J{fila_total}:R{fila_total}"]
		)

		# Resumen de operaciones debajo
		fila_titulo_resumen = fila_estado + 2
		self.assertEqual(hoja[f"A{fila_titulo_resumen}"].value, "Resumen de operaciones")
		fila_enc_resumen = fila_titulo_resumen + 1
		self.assertEqual(
			[hoja.cell(fila_enc_resumen, c).value for c in (8, 9, 10, 11)],
			["Valor neto", "Débito fiscal", "IVA retenido", "IVA percibido"],
		)
		filas_resumen_excel = {}
		for offset in range(1, 10):
			r = fila_enc_resumen + offset
			concepto = hoja.cell(r, 1).value
			filas_resumen_excel[concepto] = tuple(hoja.cell(r, c).value for c in (8, 9, 10, 11))

		self.assertEqual(len(filas_resumen_excel), 9)
		# Gravadas consumidores: 111.30 - (11.51 + 1.30) = 98.49 (toma IVA del DTE, no /1.13)
		grav_cons = filas_resumen_excel["Ventas internas gravadas a consumidores"]
		self.assertEqual(D(str(grav_cons[0])), D("98.49"))
		self.assertEqual(D(str(grav_cons[1])), D("12.81"))
		self.assertEqual(D(str(grav_cons[2])), D("0.50"))
		self.assertEqual(grav_cons[3], "—")

		tot_op = filas_resumen_excel["Total de operaciones del período"]
		# 150 + 98.49 (grav) + 20 + 10 (exentas) + 10 + 5 (no suj) + 275 (exp) = 568.49
		self.assertEqual(D(str(tot_op[0])), D("568.49"))
		self.assertEqual(D(str(tot_op[1])), D("32.31"))  # 19.50 + 12.81
		self.assertEqual(D(str(tot_op[2])), D("2.50"))  # 2.00 + 0.50
		self.assertEqual(D(str(tot_op[3])), D("1.50"))

		# Línea de firma al final
		fila_firma = fila_enc_resumen + 9 + 2
		self.assertEqual(hoja[f"A{fila_firma}"].value, "Nombre y firma del contador o contribuyente:")
		self.assertEqual(hoja[f"F{fila_firma}"].border.bottom.style, "thin")

	def test_contribuyentes_vacio_sin_rangos_invalidos(self):
		"""Mutación que detecta: generar fórmulas SUM(J8:J7) al congelar un período sin ventas a contribuyentes."""
		libro_c = construir_libro_contribuyentes([])
		libro_f = construir_libro_consumidor([])
		resumen = construir_resumen_operaciones(
			libro_c["totales"],
			libro_f["totales"],
			iva_consumidor=D("0.00"),
			iva_retenido_consumidor=D("0.00"),
		)
		contenido = crear_xlsx_contribuyentes(
			_cabecera(LIBRO_CONTRIBUYENTES, congelado=True),
			[],
			libro_c["totales"],
			resumen,
		)
		hoja = load_workbook(BytesIO(contenido))["VentasContribuyentes"]
		self.assertEqual(hoja["A1"].value, "LIBRO DE VENTAS")
		self.assertEqual(hoja["A8"].value, "Total del mes")
		self.assertEqual(D(str(hoja["L8"].value)), D("0.00"))
		self.assertEqual(D(str(hoja["L9"].value)), D("0.00"))


class TestExcelConsumidorUnit(unittest.TestCase):
	def test_cabecera_columnas_formatos_control_y_firma(self):
		"""Mutación que detecta: romper cabecera, columnas de §3, fila de control o firma en Consumidor final."""
		libro_f = _datos_consumidor()
		contenido = crear_xlsx_consumidor(
			_cabecera(LIBRO_CONSUMIDOR, modo=MODO_BORRADOR, estado=ESTADO_ABIERTO),
			libro_f["filas"],
			libro_f["totales"],
		)
		wb = load_workbook(BytesIO(contenido))
		self.assertTrue(wb.calculation.fullCalcOnLoad)
		hoja = wb["VentasConsumidor"]

		self.assertEqual(
			hoja["A1"].value,
			"LIBRO DE VENTAS — BORRADOR (incluye DTE sin contabilizar; no válido para declarar)",
		)
		self.assertEqual(hoja["A2"].value, TITULO_CONSUMIDOR)
		self.assertEqual(hoja["B3"].value, "Comercial Ejemplo, S.A. de C.V.")
		self.assertEqual(hoja["H3"].value, "Noviembre 2026")
		self.assertEqual(hoja["B4"].value, "0614-120390-101-2")
		self.assertEqual(hoja["H4"].value, "123456-7")
		self.assertEqual(hoja["B5"].value, "Venta al por menor de productos alimenticios")

		encabezados = [hoja.cell(7, i).value for i in range(1, len(COLUMNAS_CONSUMIDOR) + 1)]
		self.assertEqual(encabezados, [t for _k, t, _a, _tipo in COLUMNAS_CONSUMIDOR])

		# Fila 8: 2 FE del 04-11-2026 (correlativos 9 y 10)
		self.assertEqual(hoja["A8"].value, "04-11-2026")
		self.assertEqual(hoja["B8"].value, "DTE-01-M001P001-000000000000009")
		self.assertEqual(hoja["C8"].value, "DTE-01-M001P001-000000000000010")
		self.assertEqual(hoja["D8"].value, "M001P001")
		self.assertEqual(hoja["E8"].value, 2)
		self.assertEqual(hoja["E8"].number_format, FORMATO_ENTERO)
		self.assertEqual(D(str(hoja["H8"].value)), D("111.30"))
		self.assertEqual(hoja["J8"].value, "=ROUND(SUM(F8:I8),2)")
		for col_idx in range(6, 12):
			self.assertEqual(hoja.cell(8, col_idx).number_format, FORMATO_MONEDA)

		# Fila 9: 1 FEX en exportaciones
		self.assertEqual(D(str(hoja["I9"].value)), D("275.00"))

		# Totales (fila 10) y control (fila 11)
		self.assertEqual(hoja["A10"].value, "Total del mes")
		self.assertEqual(hoja["E10"].value, "=SUM(E8:E9)")
		self.assertEqual(hoja["E11"].value, 3)
		self.assertEqual(hoja["H10"].value, "=ROUND(SUM(H8:H9),2)")
		self.assertEqual(D(str(hoja["H11"].value)), D("111.30"))
		self.assertEqual(D(str(hoja["I11"].value)), D("275.00"))
		self.assertEqual(D(str(hoja["J11"].value)), D("401.30"))
		self.assertIn("Cuadra con la exportación", hoja["A12"].value)
		self.assertIn("Editado a mano: revise los totales", hoja["A12"].value)
		self.assertEqual([str(f.sqref) for f in hoja.conditional_formatting], ["E10:K10"])

		# Firma al final (sin resumen de operaciones en consumidor)
		self.assertEqual(hoja["A14"].value, "Nombre y firma del contador o contribuyente:")
		self.assertEqual(hoja["F14"].border.bottom.style, "thin")

	def test_consumidor_vacio_sin_rangos_invalidos(self):
		"""Mutación que detecta: generar SUM(E8:E7) al congelar un período sin ventas a consumidor."""
		libro_f = construir_libro_consumidor([])
		contenido = crear_xlsx_consumidor(
			_cabecera(LIBRO_CONSUMIDOR, congelado=True),
			[],
			libro_f["totales"],
		)
		hoja = load_workbook(BytesIO(contenido))["VentasConsumidor"]
		self.assertEqual(hoja["A8"].value, "Total del mes")
		self.assertEqual(hoja["E8"].value, 0)
		self.assertEqual(hoja["E9"].value, 0)
		for col_idx in range(6, 12):
			letra = get_column_letter(col_idx)
			self.assertEqual(D(str(hoja[f"{letra}8"].value)), D("0.00"))


class TestContratoInterfazDescargaVentas(unittest.TestCase):
	def test_js_compartido_en_hooks_y_botones_en_ambos_reportes(self):
		"""Mutación que detecta: omitir libro_ventas.js en hooks.py o quitar el botón «Descargar Excel» de un reporte."""
		hooks: dict = {}
		exec((RAIZ_APP / "hooks.py").read_text(encoding="utf-8"), hooks)
		self.assertIn("/assets/kontaflow_sv/js/libro_ventas.js", hooks["app_include_js"])

		js_compartido = (RAIZ_APP / "public" / "js" / "libro_ventas.js").read_text(encoding="utf-8")
		self.assertIn("kontaflow.descargar_libro_ventas", js_compartido)
		self.assertIn("kontaflow_sv.api.exportar_libro_ventas", js_compartido)
		self.assertIn("X-Frappe-CSRF-Token", js_compartido)
		self.assertIn("Content-Disposition", js_compartido)

		for carpeta, libro_esperado in (
			("libro_de_ventas_a_contribuyentes", LIBRO_CONTRIBUYENTES),
			("libro_de_ventas_a_consumidor_final", LIBRO_CONSUMIDOR),
		):
			ruta_js = RAIZ_APP / "kontaflow_sv" / "report" / carpeta / f"{carpeta}.js"
			contenido = ruta_js.read_text(encoding="utf-8")
			self.assertIn('__("Descargar Excel")', contenido)
			self.assertIn("kontaflow.descargar_libro_ventas(", contenido)
			self.assertIn(f'libro: "{libro_esperado}"', contenido)
			self.assertIn('modo: modo || "Definitivo"', contenido)
