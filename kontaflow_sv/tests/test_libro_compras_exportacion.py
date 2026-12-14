"""Pruebas del archivo y de la descarga de KF-05 con datos ficticios."""

import json
from collections import Counter
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from xml.etree import ElementTree
from zipfile import ZipFile

import frappe
from frappe.handler import execute_cmd
from frappe.tests import IntegrationTestCase, UnitTestCase
from frappe.utils.response import build_response
from openpyxl import load_workbook
from openpyxl.formula.translate import Translator
from openpyxl.utils.cell import get_column_letter
from werkzeug.wrappers import Request

from kontaflow_sv.ingesta.dte_compra import parsear_dte_compra
from kontaflow_sv.ingesta.servicio import ingestar_dte_compra
from kontaflow_sv.libro_compras import consulta, exportacion
from kontaflow_sv.libro_compras.consulta import DOCTYPE, DOCTYPE_PERIODO
from kontaflow_sv.libro_compras.vista_previa import CAMPOS_IMPORTES, vista_previa
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.tests.fixtures import (
	FixturesDePrueba,
	ccf_con_importes,
	forzar_estado_periodo,
	fse_con_importes,
	nc_con_importes,
	nd_con_importes,
)
from kontaflow_sv.tests.formulas_libro_compras import diferencia, evaluar
from kontaflow_sv.tests.limpieza import borrar_accounting_periods, borrar_dte, borrar_periodos
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B, a_json, codigo

D = Decimal
MES = "2026-09"
API = "kontaflow_sv.api.exportar_libro_compras"
XML = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
PLANTILLA = Path(__file__).resolve().parents[2] / "docs" / "formato-libros-contables.xlsx"
COLUMNAS_TOTAL = (*"GHIJKLMNOPQ", "Y", "Z", "AA", "AB")
CUADRA = "Cuadra con la exportación"
EDITADO = "Editado a mano: revise los totales"


def _celda_xml(contenido: bytes, ref: str):
	with ZipFile(BytesIO(contenido)) as archivo:
		xml = ElementTree.fromstring(archivo.read("xl/worksheets/sheet1.xml"))
	return xml.find(f".//x:c[@r='{ref}']", XML)


def _documentos():
	ccf = ccf_con_importes(
		1,
		"2026-09-01",
		gravada="10.11",
		exenta="1.02",
		no_suj="2.10",
		iva="1.31",
		**{"resumen.reteRenta": D("0.07")},
	)
	nc = nc_con_importes(
		2,
		fecha="2026-09-10",
		gravada="30.22",
		exenta="4.03",
		no_suj="3.10",
		iva="3.92",
		fovial="0.21",
		cotrans="0.32",
		percibido="1.20",
		retenido="0.80",
	)
	nd = json.loads(
		nd_con_importes(
			3,
			fecha="2026-09-30",
			gravada="5.33",
			exenta="0.10",
			iva="0.69",
			fovial="0.11",
			cotrans="0.12",
			percibido="0.30",
			retenido="0.20",
		),
		parse_float=D,
	)
	nd["documentoRelacionado"].append(
		{
			"tipoDocumento": "03",
			"tipoGeneracion": 1,
			"numeroDocumento": "00017",
			"fechaEmision": "2026-09-02",
		}
	)
	return ccf, nc, a_json(nd)


FSE = fse_con_importes(4, fecha="2026-09-30", sello="SELLO FICTICIO")


class _ComprobacionesXlsx:
	def _comprobar_cabecera(self, hoja, empresa, nrc, *, encabezado=None):
		referencia = load_workbook(PLANTILLA)["LibroCompras"]
		encabezado_esperado = (
			encabezado if encabezado is not None else exportacion.encabezado_libro_compras("Borrador")
		)
		cabecera = {
			"A1": encabezado_esperado,
			"C2": empresa,
			"B3": "SEPTIEMBRE",
			"E3": 2026,
			"B4": NIT_EMPRESA_A,
			"E4": nrc,
		}
		self.assertEqual(hoja.max_column, 35)
		self.assertEqual(hoja.freeze_panes, "A8")
		self.assertEqual(hoja["A1"].value, encabezado_esperado)
		for fila in referencia.iter_rows(max_row=7):
			for celda in fila:
				actual = hoja[celda.coordinate]
				self.assertEqual(actual.value, cabecera.get(celda.coordinate, celda.value), celda.coordinate)
				self.assertEqual(actual._style, celda._style, celda.coordinate)
		for letra, dimension in referencia.column_dimensions.items():
			self.assertEqual(hoja.column_dimensions[letra].width, dimension.width)

	def _comprobar_pie(self, hoja, fila_total, sumas):
		control = fila_total + 1
		modelo = load_workbook(PLANTILLA)["LibroCompras"]
		# Las combinaciones de cabecera se conservan y las del pie se trasladan juntas.
		cabecera = {str(r) for r in modelo.merged_cells.ranges if r.min_row < 44}
		pie = {
			f"A{fila_total}:F{fila_total}",
			f"A{control}:F{control}",
			f"R{control}:X{control}",
			f"A{fila_total + 2}:F{fila_total + 2}",
			f"G{fila_total + 2}:Q{fila_total + 2}",
			f"A{fila_total + 3}:F{fila_total + 3}",
		}
		self.assertEqual(set(map(str, hoja.merged_cells.ranges)), cabecera | pie)
		self.assertEqual(hoja[f"A{fila_total}"].value, modelo["A44"].value)
		self.assertEqual(hoja[f"A{control}"].value, "Total exportado por KontaFlow (control)")
		for desfase in (0, 2, 3, 4):
			self.assertEqual(
				hoja.row_dimensions[fila_total + desfase].height,
				modelo.row_dimensions[44 + desfase].height,
			)
			self.assertEqual(
				[c._style for c in hoja[fila_total + desfase][:31]],
				[c._style for c in modelo[44 + desfase]],
			)
		for letra, desfase in (("A", 2), ("G", 2), ("A", 3)):
			self.assertEqual(
				hoja[f"{letra}{fila_total + desfase}"].value, modelo[f"{letra}{44 + desfase}"].value
			)
		for col in range(2, 32):
			letra = get_column_letter(col)
			celda = hoja.cell(fila_total, col)
			if letra in COLUMNAS_TOTAL:
				self.assertEqual(celda.data_type, "f", celda.coordinate)
				self.assertEqual(celda.value, f"=ROUND(SUM({letra}8:{letra}{fila_total - 1}),2)")
				esperado = D(sumas.get(letra, "0"))
				self.assertEqual(evaluar(hoja, celda.coordinate), esperado, celda.coordinate)
				fijo = hoja[f"{letra}{control}"]
				self.assertEqual(fijo.data_type, "n")
				self.assertEqual(D(str(fijo.value)), esperado, fijo.coordinate)
				self.assertTrue(fijo.font.italic)
				self.assertEqual(fijo.font.color.rgb, "FF666666")
				self.assertNotIn("[Red]", fijo.number_format)
			else:
				self.assertIsNone(celda.value, celda.coordinate)
				if letra != "R":
					self.assertIsNone(hoja.cell(control, col).value)
		self.assertEqual(hoja[f"R{control}"].data_type, "f")
		self.assertEqual(evaluar(hoja, f"R{control}"), CUADRA)
		self.assertFalse(
			any(c.value is not None for fila in hoja.iter_rows(min_row=fila_total + 4) for c in fila)
		)

	def _comprobar_documentos(self, contenido, renta_nc="0.00"):
		libro = load_workbook(BytesIO(contenido))
		hoja = libro.active
		self.assertEqual(libro.sheetnames, ["LibroCompras"])
		self.assertTrue(libro.calculation.fullCalcOnLoad)
		montos = (
			("3.12", "10.11", "1.31", "14.54", "0.00", "0.00", None, None, "0.07", "14.54"),
			("-7.13", "-30.22", "-3.92", "-41.27", "-0.80", "-1.20", "-0.21", "-0.32", renta_nc, "-41.80"),
			("0.10", "5.33", "0.69", "6.12", "0.20", "0.30", "0.11", "0.12", "0.00", "6.35"),
		)
		for n, (tipo, dia, importes, relacionado) in enumerate(
			zip(
				("03", "05", "06"),
				(1, 10, 30),
				montos,
				(None, codigo(500), f"{codigo(500)}; 00017"),
				strict=True,
			),
			start=1,
		):
			fila = 7 + n
			sello = "2026ABCDEF0123456789ABCDEF0123456789ABCD" if tipo == "03" else None
			valores = {
				"A": n,
				"B": datetime(2026, 9, dia),
				"C": codigo(n),
				"D": "100001",
				"E": "00000000000001",
				"F": "PROVEEDOR DE PRUEBA, S.A. DE C.V.",
				"R": "00000000000001",
				"S": tipo,
				"T": 3 if tipo == "03" else 4,
				"U": f"DTE-{tipo}-M001P001-{n:015d}",
				"V": sello,
				"AD": relacionado,
			}
			for col in range(1, 32):
				letra = get_column_letter(col)
				if letra not in ("G", "J", "N", "O", "P", "Y", "Z", "AA", "AB", "AC"):
					self.assertEqual(evaluar(hoja, f"{letra}{fila}"), valores.get(letra), f"{letra}{fila}")
			for letra, importe in zip(
				("G", "J", "N", "O", "P", "Y", "Z", "AA", "AB", "AC"), importes, strict=True
			):
				ref = f"{letra}{fila}"
				if letra == "O":
					self.assertEqual(evaluar(hoja, ref), D(importe))
				elif importe is None:
					self.assertIsNone(hoja[ref].value, ref)
				else:
					celda = _celda_xml(contenido, ref)
					self.assertEqual(celda.get("t"), "n", ref)
					self.assertEqual(celda.findtext("x:v", namespaces=XML), importe, ref)
			self.assertEqual(hoja[f"A{fila}"].value, f'=IF(C{fila}="","",COUNTA($C$8:C{fila}))')
			rango = f"G{fila}:N{fila}"
			self.assertEqual(
				hoja[f"O{fila}"].value, f'=IF(OR(C{fila}="",COUNT({rango})=0),"",ROUND(SUM({rango}),2))'
			)
			for letra in ("R", "S", "U"):
				self.assertEqual(hoja[f"{letra}{fila}"].data_type, "s")
			self.assertEqual(hoja[f"T{fila}"].data_type, "n")
			self.assertEqual(hoja[f"B{fila}"].data_type, "d")
		self._comprobar_fse(contenido, hoja, 11)
		self._comprobar_pie(
			hoja,
			12,
			{
				"G": "-3.91",
				"J": "-14.78",
				"N": "-1.92",
				"O": "-20.61",
				"P": "-0.60",
				"Y": "-0.90",
				"Z": "-0.10",
				"AA": "-0.20",
				"Q": "99.11",
				"AB": str(D("9.98") + D(renta_nc)),
			},
		)
		return hoja

	def _comprobar_fse(self, contenido, hoja, fila, tipo_documento="13"):
		esperados = {
			"C": codigo(4),
			"E": "00000000-1" if tipo_documento == "13" else "00000000000001",
			"F": "PROVEEDOR EXCLUIDO DE PRUEBA",
			"S": "14",
			"T": 2,
			"U": "DTE-14-M001P001-000000000000004",
			"V": "SELLO FICTICIO" if tipo_documento == "13" else None,
			"AE": tipo_documento,
		}
		for letra, valor in esperados.items():
			self.assertEqual(hoja[f"{letra}{fila}"].value, valor)
		for letra in ("C", "E", "S", "AE"):
			self.assertEqual(hoja[f"{letra}{fila}"].data_type, "s")
		for letra in (*"DGHIJKLMNPRWXYZ", "AA", "AD"):
			self.assertIsNone(hoja[f"{letra}{fila}"].value, letra)
		self.assertEqual(evaluar(hoja, f"O{fila}"), "")
		for letra, importe in (("Q", "99.11"), ("AB", "9.91"), ("AC", "99.11")):
			celda = _celda_xml(contenido, f"{letra}{fila}")
			self.assertEqual(celda.get("t"), "n")
			self.assertEqual(celda.findtext("x:v", namespaces=XML), importe)


class TestExportacionPura(_ComprobacionesXlsx, UnitTestCase):
	def test_nombre_sanea_caracteres_reservados(self):
		nombre = exportacion._nombre_archivo("Compañía: A/B*", MES)
		self.assertEqual(nombre, "Compania_ A_B__Libro de compras_2026-09_borradores.xlsx")

	def test_plantilla_del_paquete_coincide_con_docs(self):
		paquete = load_workbook(exportacion._PLANTILLA)
		self.assertEqual(paquete.sheetnames, ["LibroCompras"])
		referencia = load_workbook(PLANTILLA)["LibroCompras"]
		hoja = paquete.active
		self.assertEqual(hoja.dimensions, "A1:AE48")
		self.assertEqual(hoja.merged_cells.ranges, referencia.merged_cells.ranges)
		self.assertEqual(hoja.freeze_panes, referencia.freeze_panes)
		for fila in referencia.iter_rows(min_row=6, max_row=43):
			for modelo in fila:
				celda = hoja[modelo.coordinate]
				self.assertEqual((celda.value, celda._style), (modelo.value, modelo._style), celda.coordinate)
		for fila in range(8, 44):
			self.assertEqual(hoja.row_dimensions[fila].height, referencia.row_dimensions[fila].height)
			self.assertEqual((hoja[f"A{fila}"].data_type, hoja[f"O{fila}"].data_type), ("f", "f"))

	def test_importe_con_mas_digitos_que_la_precision_de_float(self):
		archivo = exportacion._crear_xlsx({}, [{"total_gravada": D("123456789012345.68")}])
		for ref in ("J8", "J10", "O10"):
			celda = _celda_xml(archivo, ref)
			self.assertEqual(celda.get("t"), "n")
			self.assertEqual(celda.findtext("x:v", namespaces=XML), "123456789012345.68")

	def _exportar_y_previsualizar(self, documentos):
		borradores, importes, tributos, relacionados = [], [], [], []
		for n, texto in enumerate(documentos, start=1):
			datos = parsear_dte_compra(texto)
			nombre = f"BORRADOR-{n}"
			borradores.append(
				frappe._dict(
					datos["identificacion"]
					| {"name": nombre, "company": "Empresa ficticia"}
					| {"emisor_tipo_documento": datos["emisor"].get("tipo_documento")}
					| {f"emisor_{campo}": datos["emisor"][campo] for campo in ("nit", "nrc", "nombre")}
				)
			)
			# Simula renta guardada para ejercitar el signo de AB incluso en una nota v4.
			if n == 2:
				datos["resumen"]["retencion_renta"] = D("0.23")
			importes.append(
				frappe._dict(
					{name: str(valor) for name, valor in datos["resumen"].items()}
					| {"name": nombre, "receptor_nrc": datos["receptor"]["nrc"]}
				)
			)
			tributos.extend(
				frappe._dict(parent=nombre, codigo=t["codigo"], valor=str(t["valor"]))
				for t in datos["tributos"]
				if t["codigo"] in ("D1", "C8")
			)
			relacionados.extend(
				frappe._dict(parent=nombre, numero_documento=r["numero_documento"])
				for r in datos.get("documentos_relacionados", ())
			)

		def sql(consulta, parametros, *, as_dict):
			self.assertTrue(as_dict)
			if "CAST(`valor` AS CHAR)" in consulta:
				return [t for t in tributos if t.parent in parametros["nombres"]]
			if "numero_documento" in consulta:
				self.assertEqual(parametros["nombres"], ("BORRADOR-2", "BORRADOR-3"))
				return relacionados
			return [
				frappe._dict(
					{
						campo: monto.get(campo, "0")
						for campo in ("name", "receptor_nrc", *CAMPOS_IMPORTES, *exportacion.IMPORTES_DTE)
					}
				)
				for monto in importes
				if monto.name in parametros["nombres"]
			]

		def get_value(doctype, name, fieldname, *, as_dict=False):
			if doctype == DOCTYPE_PERIODO:
				if as_dict:
					return frappe._dict(company="Empresa ficticia", anio=2026, mes=9)
				return (2026, 9)
			return ("Empresa ficticia", NIT_EMPRESA_A)

		db = SimpleNamespace(sql=sql, get_value=get_value)

		def listar(doctype, *, filters, **kwargs):
			self.assertEqual(doctype, DOCTYPE)
			[tipos] = [valor for campo, op, valor in filters if (campo, op) == ("tipo_dte", "in")]
			return [b for b in borradores if b.tipo_dte in tipos]

		with (
			patch.object(frappe, "db", db),
			patch.object(frappe, "has_permission"),
			patch.object(consulta, "_tiene_acceso", return_value=True),
			patch.object(exportacion, "_tiene_acceso", return_value=True),
			patch.object(frappe, "get_list", side_effect=listar),
		):
			_, contenido = exportacion.generar_libro_compras("Empresa ficticia", "EF-2026-09")
			previa = vista_previa("Empresa ficticia", "EF-2026-09")
		return contenido, previa

	def test_mapea_y_firma_importes_de_los_cuatro_tipos(self):
		contenido, previa = self._exportar_y_previsualizar((*_documentos(), FSE))
		hoja = self._comprobar_documentos(contenido, renta_nc="-0.23")
		self._comprobar_cabecera(hoja, "Empresa ficticia", "200002")
		self.assertEqual([fila["tipo_dte"] for fila in previa["filas"]], ["03", "05", "06", "14"])
		fse = previa["filas"][-1]
		self.assertEqual(fse["compras_sujetos_excluidos"], D("99.11"))
		self.assertEqual(fse["retencion_renta"], D("9.91"))
		for campo in ("total_gravada", "total_exenta", "total_no_suj", "iva"):
			self.assertEqual(fse[campo], D(0), campo)
		self.assertEqual(evaluar(hoja, "Q12"), previa["totales"]["compras_sujetos_excluidos"])
		self.assertEqual(evaluar(hoja, "AB12"), previa["totales"]["retencion_renta"])

	def test_periodo_con_solo_fse_con_nit(self):
		contenido, _ = self._exportar_y_previsualizar([fse_con_importes(4, tipo_documento="36")])
		hoja = load_workbook(BytesIO(contenido)).active
		self._comprobar_cabecera(hoja, "Empresa ficticia", "200002")
		self._comprobar_fse(contenido, hoja, 8, tipo_documento="36")
		self._comprobar_pie(hoja, 9, {"Q": "99.11", "AB": "9.91"})

	def test_total_de_q_conserva_centavos_en_xml(self):
		filas = [
			{"codigo_generacion": codigo(n), "compras_sujetos_excluidos": importe}
			for n, importe in enumerate((D("100000000000000"), D("0.01")), start=1)
		]
		contenido = exportacion._crear_xlsx({}, filas)
		celda = _celda_xml(contenido, "Q11")
		self.assertEqual(celda.get("t"), "n")
		self.assertEqual(celda.findtext("x:v", namespaces=XML), "100000000000000.01")

	def test_extiende_la_plantilla_con_38_borradores_de_los_cuatro_tipos(self):
		documentos = (*_documentos(), FSE, *(fse_con_importes(n) for n in range(5, 39)))
		contenido, previa = self._exportar_y_previsualizar(documentos)
		hoja = load_workbook(BytesIO(contenido)).active
		self.assertEqual(len(previa["filas"]), 38)
		self.assertEqual(evaluar(hoja, "A45"), 38)
		self.assertEqual(hoja["S45"].value, "14")
		self.assertIsNone(hoja["J45"].value)
		self.assertEqual(evaluar(hoja, "O45"), "")
		self.assertEqual(evaluar(hoja, "O46"), D("-20.61"))
		self.assertEqual(evaluar(hoja, "Q46"), D("3468.85"))
		self.assertEqual(evaluar(hoja, "AB46"), D("346.69"))
		self.assertEqual(evaluar(hoja, "R47"), CUADRA)

	def test_pie_y_duplicados_siguen_el_detalle(self):
		filas = [{"codigo_generacion": codigo(n), "total_gravada": D("0.10")} for n in range(1, 41)]
		for cantidad, rango in ((1, "C8"), (35, "C8:C42"), (36, "C8:C43"), (37, "C8:C44"), (40, "C8:C47")):
			for repetir in (False, True) if cantidad > 1 else (False,):
				with self.subTest(cantidad=cantidad, repetir=repetir):
					detalle = filas[:cantidad]
					if repetir:
						detalle[-1] = detalle[-1] | {"codigo_generacion": codigo(1)}
					archivo = exportacion._crear_xlsx({}, detalle)
					hoja = load_workbook(BytesIO(archivo)).active
					fila_total = 8 + cantidad
					total = str(D("0.10") * cantidad)
					self._comprobar_pie(hoja, fila_total, {"J": total, "O": total})
					self.assertEqual(hoja.freeze_panes, "A8")
					self.assertEqual(
						[hoja.row_dimensions[f].height for f in range(8, fila_total)], [16] * cantidad
					)
					self.assertEqual(evaluar(hoja, f"A{fila_total - 1}"), cantidad)
					formatos = hoja.conditional_formatting
					self.assertEqual(
						[str(formato.sqref) for formato in formatos],
						[
							rango,
							f"G{fila_total}:Q{fila_total}",
							f"Y{fila_total}:AB{fila_total}",
						],
					)
					[regla] = formatos[rango]
					self.assertEqual(regla.type, "duplicateValues")
					self.assertEqual(regla.dxf.font.color.rgb, "FF9C0006")
					self.assertEqual(regla.dxf.fill.bgColor.rgb, "FFFFC7CE")
					conteos = Counter(
						celda.value for fila in hoja[rango if cantidad > 1 else "C8:C8"] for celda in fila
					)
					self.assertEqual(
						[valor for valor, conteo in conteos.items() if conteo > 1],
						[codigo(1)] if repetir else [],
					)

	def test_estado_y_resaltado_cambian_al_editar_un_importe(self):
		archivo = exportacion._crear_xlsx({}, [{"codigo_generacion": codigo(1), "total_gravada": D("0.10")}])
		hoja = load_workbook(BytesIO(archivo)).active
		(formato,) = hoja.conditional_formatting["G9:Q9"]
		(formato_documental,) = hoja.conditional_formatting["Y9:AB9"]
		self.assertEqual(formato.type, "expression")
		self.assertEqual(formato.dxf.font.color.rgb, "FF9C0006")
		self.assertEqual(formato.dxf.fill.bgColor.rgb, "FFFFC7CE")
		self.assertEqual(formato.dxf.fill.fgColor.rgb, "FFFFC7CE")
		self.assertEqual(formato.formula, ["ABS(G9-G10)>=0.005"])
		self.assertEqual(formato_documental.formula, ["ABS(Y9-Y10)>=0.005"])
		formula_j = Translator("=" + formato.formula[0], origin="G9").translate_formula("J9")[1:]
		formula_n = Translator("=" + formato.formula[0], origin="G9").translate_formula("N9")[1:]
		self.assertEqual(evaluar(hoja, "R10"), CUADRA)
		self.assertFalse(diferencia(hoja, formula_j))
		hoja["J10"] = D("0.104")
		self.assertEqual(evaluar(hoja, "R10"), CUADRA)
		self.assertFalse(diferencia(hoja, formula_j))
		hoja["J10"] = D("0.105")
		self.assertEqual(evaluar(hoja, "R10"), EDITADO)
		self.assertTrue(diferencia(hoja, formula_j))
		hoja["J10"] = D("0.10")
		# Una edición de Excel deja un valor numérico en la celda.
		hoja["J8"] = D("0.11")
		self.assertEqual(evaluar(hoja, "J9"), D("0.11"))
		self.assertEqual(evaluar(hoja, "O9"), D("0.11"))
		self.assertEqual(evaluar(hoja, "R10"), EDITADO)
		self.assertTrue(diferencia(hoja, formula_j))
		self.assertFalse(diferencia(hoja, formula_n))

	def test_el_estado_compara_cada_columna_de_control(self):
		archivo, _ = self._exportar_y_previsualizar((*_documentos(), FSE))
		for columna in COLUMNAS_TOTAL:
			with self.subTest(columna=columna):
				hoja = load_workbook(BytesIO(archivo)).active
				self.assertEqual(evaluar(hoja, "R13"), CUADRA)
				if columna in ("Q", "AB"):
					self.assertGreater(evaluar(hoja, f"{columna}12"), D(0))
				# Un control distinto del total de esa columna debe delatar la edición.
				hoja[f"{columna}13"] = D("5.00")
				self.assertEqual(evaluar(hoja, "R13"), EDITADO)
				rango = "G12:Q12" if columna in "GHIJKLMNOPQ" else "Y12:AB12"
				[regla] = hoja.conditional_formatting[rango]
				origen = rango.split(":")[0]
				formula = Translator("=" + regla.formula[0], origin=origen)
				self.assertTrue(diferencia(hoja, formula.translate_formula(f"{columna}12")[1:]))


class TestDescargaLibroCompras(_ComprobacionesXlsx, IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls.fx.limpiar)
		cls.fx.preparar()
		cls.empresa_a = cls.fx.empresa("A", NIT_EMPRESA_A).name
		cls.empresa_b = cls.fx.empresa("B", NIT_EMPRESA_B).name
		cls.contador = cls.fx.usuario("contador", cls.empresa_a, "Accounts User")
		cls.compras = cls.fx.usuario("compras", cls.empresa_a, "Purchase User")

	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		empresas = self.fx.nombres_de_empresas()
		borrar_dte(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)
		self.periodo = periodo_servicio.periodo_de(self.empresa_a, 2026, 9)["name"]
		self.filtros = {"company": self.empresa_a, "periodo": self.periodo, "modo": "Borrador"}

	def _cerrar_periodo(self, periodo_nombre: str) -> None:
		forzar_estado_periodo(periodo_nombre, "Cerrado")

	def _ingestar(self, n, fecha="2026-09-15", *, empresa=None, **importes):
		empresa = empresa or self.empresa_a
		nit = NIT_EMPRESA_A if empresa == self.empresa_a else NIT_EMPRESA_B
		return ingestar_dte_compra(empresa, ccf_con_importes(n, fecha, receptor_nit=nit, **importes))

	def _descargar(self, filtros=None):
		filtros = self.filtros if filtros is None else filtros
		with (
			patch.object(frappe.local, "request", Request.from_values(method="POST"), create=True),
			patch.object(frappe.local, "form_dict", frappe._dict(filtros)),
			patch.object(frappe.local, "response", frappe._dict()),
		):
			execute_cmd(API)
			return build_response()

	def _hoja(self, contenido=None):
		libro = load_workbook(BytesIO(self._descargar().data if contenido is None else contenido))
		self.assertEqual(libro.sheetnames, ["LibroCompras"])
		return libro.active

	def test_columnas_plantilla_mapeo_y_descarga(self):
		for texto in (*_documentos(), FSE):
			ingestar_dte_compra(self.empresa_a, texto)
		ingestar_dte_compra(self.empresa_a, fse_con_importes(5, fecha="2026-10-01"))
		respuesta = self._descargar()
		self.assertEqual(
			respuesta.mimetype, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
		)
		self.assertIn(
			f"{self.empresa_a}_Libro de compras_{MES}_borradores.xlsx",
			respuesta.headers["Content-Disposition"],
		)
		hoja = self._comprobar_documentos(respuesta.data)
		self._comprobar_cabecera(hoja, self.empresa_a, "200002")

	def test_los_cuatro_tipos_cuadran_con_la_vista_previa(self):
		_, nc, _, fse = [
			ingestar_dte_compra(self.empresa_a, texto)["name"] for texto in (*_documentos(), FSE)
		]
		campos = ["modified", "total_exenta", "total_gravada", "iva", "monto_total_operacion"]
		antes = frappe.db.get_value(DOCTYPE, nc, campos)
		antes_fse = frappe.db.get_value(DOCTYPE, fse, campos)
		frappe.set_user(self.contador)
		hoja = self._hoja()
		previa = vista_previa(self.empresa_a, self.periodo)
		self.assertEqual(
			tuple(D(str(valor)) for valor in antes[1:]), tuple(map(D, ("4.03", "30.22", "3.92", "41.80")))
		)
		self.assertEqual(frappe.db.get_value(DOCTYPE, nc, campos), antes)
		self.assertEqual(frappe.db.get_value(DOCTYPE, fse, campos), antes_fse)
		self.assertEqual([fila["tipo_dte"] for fila in previa["filas"]], ["03", "05", "06", "14"])
		fila_fse = previa["filas"][-1]
		for campo in ("total_gravada", "total_exenta", "total_no_suj", "iva"):
			self.assertEqual(fila_fse[campo], D(0), campo)
		totales = previa["totales"]
		self.assertEqual(evaluar(hoja, "J12"), totales["total_gravada"])
		self.assertEqual(evaluar(hoja, "G12"), totales["total_exenta"] + totales["total_no_suj"])
		self.assertEqual(evaluar(hoja, "N12"), totales["iva"])
		self.assertEqual(evaluar(hoja, "Q12"), totales["compras_sujetos_excluidos"])
		self.assertEqual(evaluar(hoja, "AB12"), totales["retencion_renta"])
		self.assertEqual(
			evaluar(hoja, "O12"),
			sum(totales[c] for c in ("total_gravada", "total_exenta", "total_no_suj", "iva")),
		)

	def test_mas_de_36_borradores_y_nrc_no_unico(self):
		for n in range(38, 0, -1):
			cabecera = {"receptor.nrc": "200003"} if n == 38 else {}
			if n in (1, 2):
				crear_nota = nc_con_importes if n == 1 else nd_con_importes
				ingestar_dte_compra(
					self.empresa_a, crear_nota(n, fecha="2026-09-15", gravada="1.00", iva="0.13")
				)
			elif n == 3:
				ingestar_dte_compra(self.empresa_a, fse_con_importes(n))
			else:
				self._ingestar(n, gravada="1.00", **cabecera)
		hoja = self._hoja()
		self.assertIsNone(hoja["E4"].value)
		self.assertEqual([evaluar(hoja, f"A{fila}") for fila in range(8, 46)], list(range(1, 39)))
		self.assertEqual([hoja[f"C{fila}"].value for fila in range(8, 46)], [codigo(n) for n in range(1, 39)])
		self.assertEqual([hoja[f"J{fila}"].value for fila in (8, 9)], [-1, 1])
		self.assertEqual(
			[str(formato.sqref) for formato in hoja.conditional_formatting],
			["C8:C45", "G46:Q46", "Y46:AB46"],
		)
		self._comprobar_pie(hoja, 46, {"J": "35", "N": "4.55", "O": "39.55", "Q": "99.11", "AB": "9.91"})

	def test_exporta_solo_los_registros_visibles_de_la_empresa(self):
		self._ingestar(1, gravada="10")
		self._ingestar(2, gravada="20")
		frappe.set_user(self.contador)
		get_list = frappe.get_list

		def restringir_registros(doctype, *args, **kwargs):
			filas = get_list(doctype, *args, **kwargs)
			if doctype == DOCTYPE and not kwargs.get("ignore_permissions"):
				return [fila for fila in filas if fila.codigo_generacion == codigo(1)]
			return filas

		with patch.object(frappe, "get_list", side_effect=restringir_registros):
			hoja = self._hoja()
		self.assertEqual(hoja["C8"].value, codigo(1))
		self._comprobar_pie(hoja, 9, {"J": "10", "N": "1.30", "O": "11.30"})

	def test_diez_importes_fraccionarios_en_el_xml(self):
		for n in range(1, 11):
			self._ingestar(n, gravada="0.10", version_dte=4)
		contenido = self._descargar().data
		self.assertEqual(_celda_xml(contenido, "J8").findtext("x:v", namespaces=XML), "0.10")
		self.assertEqual(_celda_xml(contenido, "AB8").findtext("x:v", namespaces=XML), "0.00")
		self.assertEqual(_celda_xml(contenido, "J19").findtext("x:v", namespaces=XML), "1.00")

	def test_total_grande_en_el_xml(self):
		self._ingestar(1, gravada="7654321098.76")
		self._ingestar(2, gravada="7654321098.76")
		self._ingestar(3, gravada="0.01")
		self.assertEqual(
			_celda_xml(self._descargar().data, "J12").findtext("x:v", namespaces=XML), "15308642197.53"
		)

	def test_filtros_y_periodo_vacio(self):
		self._ingestar(1, "2026-08-31", gravada="5")
		periodo_b = periodo_servicio.periodo_de(self.empresa_b, 2026, 9)["name"]
		for filtros, mensaje in (
			({"periodo": self.periodo}, "Indique la empresa"),
			({"company": self.empresa_a}, "Indique el período"),
			(
				self.filtros | {"periodo": f"INEXISTENTE-{self.fx.token}"},
				"El período indicado no corresponde a la empresa.",
			),
			(
				self.filtros | {"periodo": periodo_b},
				"El período indicado no corresponde a la empresa.",
			),
			(self.filtros, "No hay borradores del Libro de Compras para la empresa y el período indicados"),
		):
			with self.subTest(filtros=filtros), self.assertRaisesRegex(frappe.ValidationError, mensaje):
				self._descargar(filtros)

	def test_dte_fuera_de_periodo_se_exporta_en_periodo_siguiente_con_cabecera_y_nombre_del_periodo(self):
		marzo = periodo_servicio.periodo_de(self.empresa_a, 2025, 3)["name"]
		self._cerrar_periodo(marzo)
		creado = self._ingestar(1, fecha="2025-03-15", gravada="50.00")
		abril = frappe.db.get_value(DOCTYPE, creado["name"], "periodo")
		self.assertEqual(abril, periodo_servicio.periodo_de(self.empresa_a, 2025, 4)["name"])

		with self.assertRaisesRegex(
			frappe.ValidationError,
			"No hay borradores del Libro de Compras para la empresa y el período indicados",
		):
			self._descargar({"company": self.empresa_a, "periodo": marzo, "modo": "Borrador"})

		respuesta = self._descargar({"company": self.empresa_a, "periodo": abril, "modo": "Borrador"})
		self.assertIn(
			f"{self.empresa_a}_Libro de compras_2025-04_borradores.xlsx",
			respuesta.headers["Content-Disposition"],
		)
		hoja = load_workbook(BytesIO(respuesta.data)).active
		self.assertEqual(hoja.max_column, 35)
		self.assertEqual(hoja["B3"].value, "ABRIL")
		self.assertEqual(hoja["E3"].value, 2025)
		self.assertEqual(hoja["B8"].value, datetime(2025, 3, 15))
		self.assertEqual(hoja["C8"].value, codigo(1))
		self.assertEqual(D(str(hoja["J8"].value)), D("50.00"))

	def test_aislamiento_y_permiso_de_lectura(self):
		self._ingestar(1, gravada="10")
		self._ingestar(2, empresa=self.empresa_b, gravada="20")
		frappe.set_user(self.contador)
		hoja = self._hoja()
		self.assertEqual(hoja["C8"].value, codigo(1))
		self.assertIsNone(hoja["C9"].value)
		mensajes = []
		for empresa in (self.empresa_b, f"Inexistente {self.fx.token}"):
			with self.assertRaises(frappe.PermissionError) as rechazo:
				self._descargar(self.filtros | {"company": empresa})
			mensajes.append(str(rechazo.exception))
		self.assertEqual(*mensajes)

	def test_usuario_sin_rol_es_rechazado(self):
		self._ingestar(1, gravada="10")
		frappe.set_user(self.compras)
		self.assertTrue(frappe.has_permission("Company", "read", self.empresa_a))
		with self.assertRaises(frappe.PermissionError):
			self._descargar()

	def test_usuario_con_lectura_y_sin_permiso_de_exportacion(self):
		self._ingestar(1, gravada="10")
		frappe.set_user(self.contador)
		permiso_real = frappe.permissions.has_permission
		self.assertTrue(frappe.has_permission(DOCTYPE, "read"))

		def permiso(doctype, ptype="read", *args, **kwargs):
			if doctype == DOCTYPE and ptype == "export":
				return False
			return permiso_real(doctype, ptype, *args, **kwargs)

		with (
			patch.object(frappe.permissions, "has_permission", side_effect=permiso),
			self.assertRaises(frappe.PermissionError),
		):
			self._descargar()

	def test_solo_lectura_y_texto_literal(self):
		self._ingestar(1, gravada="10", **{"emisor.nombre": "=1+1"})
		filtros = {"company": self.empresa_a}
		antes = frappe.get_all(DOCTYPE, filters=filtros, fields=["name", "modified"])
		archivo = self._descargar().data
		self.assertEqual(frappe.get_all(DOCTYPE, filters=filtros, fields=["name", "modified"]), antes)
		proveedor = load_workbook(BytesIO(archivo)).active["F8"]
		self.assertEqual(proveedor.value, "=1+1")
		self.assertEqual(proveedor.data_type, "s")
