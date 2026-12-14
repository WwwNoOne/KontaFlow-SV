"""Pruebas unitarias puras de KF-25.2 (Libro de Compras por período contable, sin MariaDB)."""

from __future__ import annotations

import datetime
import re
import unittest
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from openpyxl import load_workbook

from kontaflow_sv.kontaflow_sv.report.vista_previa_del_libro_de_compras import (
	vista_previa_del_libro_de_compras as reporte,
)
from kontaflow_sv.libro_compras import consulta, exportacion
from kontaflow_sv.libro_compras import vista_previa as vp

D = Decimal
JS_REPORTE = (
	Path(__file__).resolve().parents[1]
	/ "kontaflow_sv"
	/ "report"
	/ "vista_previa_del_libro_de_compras"
	/ "vista_previa_del_libro_de_compras.js"
)


class TestLibroComprasPeriodoPuro(unittest.TestCase):
	def setUp(self):
		for modulo in (consulta, reporte, exportacion):
			parche = patch.object(modulo, "_", side_effect=lambda texto: texto)
			parche.start()
			self.addCleanup(parche.stop)

		def _throw_falso(msg, exc=frappe.ValidationError, **kwargs):
			raise exc(msg)

		parche_throw = patch.object(frappe, "throw", side_effect=_throw_falso)
		parche_throw.start()
		self.addCleanup(parche_throw.stop)

	def test_periodo_del_mes_fue_eliminado(self):
		self.assertFalse(hasattr(consulta, "periodo_del_mes"))

	def test_consulta_filtra_por_periodo_y_pide_fuera_de_periodo(self):
		capturado = {}

		def get_list(doctype, *, filters, fields, order_by, limit):
			capturado["doctype"] = doctype
			capturado["filters"] = filters
			capturado["fields"] = fields
			capturado["order_by"] = order_by
			capturado["limit"] = limit
			return []

		db = SimpleNamespace(
			get_value=lambda dt, name, campos, *, as_dict=False: frappe._dict(
				company="Empresa A", anio=2025, mes=4
			)
		)
		with (
			patch.object(frappe, "db", db),
			patch.object(frappe, "has_permission"),
			patch.object(consulta, "_tiene_acceso", return_value=True),
			patch.object(frappe, "get_list", side_effect=get_list),
		):
			consulta.consultar_borradores("Empresa A", "EA-2025-04")

		self.assertIn(["periodo", "=", "EA-2025-04"], capturado["filters"])
		self.assertFalse(any(f[0] == "fecha_emision" for f in capturado["filters"]))
		self.assertIn("fuera_de_periodo", capturado["fields"])
		self.assertEqual(capturado["order_by"], "fecha_emision asc, name asc")

	def test_periodo_ajeno_o_inexistente_lanza_el_mismo_error_y_mensaje(self):
		def get_value(dt, name, campos, *, as_dict=False):
			if name == "EB-2025-04":
				return frappe._dict(company="Empresa B", anio=2025, mes=4)
			return None

		db = SimpleNamespace(get_value=get_value)
		mensajes = []
		with (
			patch.object(frappe, "db", db),
			patch.object(frappe, "has_permission"),
			patch.object(consulta, "_tiene_acceso", return_value=True),
		):
			for periodo in ("EB-2025-04", "INEXISTENTE-2025-04"):
				with self.subTest(periodo=periodo):
					with self.assertRaises(frappe.ValidationError) as cm:
						consulta.consultar_borradores("Empresa A", periodo)
					mensajes.append(str(cm.exception))
		self.assertEqual(mensajes[0], mensajes[1])
		self.assertEqual(mensajes[0], "El período indicado no corresponde a la empresa.")

	def test_vista_previa_y_reporte_columna_y_mensaje_fuera_de_periodo(self):
		registros = [
			frappe._dict(
				name="EA-DTE-1",
				company="Empresa A",
				tipo_dte="03",
				version=3,
				codigo_generacion="COD-1",
				numero_control="DTE-03-1",
				fecha_emision=datetime.date(2025, 3, 15),
				fuera_de_periodo=1,
				emisor_nombre="Proveedor 1",
				emisor_nit="00000000000001",
				emisor_nrc="100001",
				emisor_tipo_documento=None,
				sello_recibido="SELLO-1",
				advertencias="IVA distinto al 13 %",
			),
			frappe._dict(
				name="EA-DTE-2",
				company="Empresa A",
				tipo_dte="03",
				version=3,
				codigo_generacion="COD-2",
				numero_control="DTE-03-2",
				fecha_emision=datetime.date(2025, 4, 2),
				fuera_de_periodo=0,
				emisor_nombre="Proveedor 2",
				emisor_nit="00000000000002",
				emisor_nrc="100002",
				emisor_tipo_documento=None,
				sello_recibido="SELLO-2",
				advertencias="",
			),
		]
		importes = {
			"EA-DTE-1": {
				"total_gravada": D("100.00"),
				"total_exenta": D("0.00"),
				"total_no_suj": D("0.00"),
				"iva": D("12.00"),
				"descu_gravada": D("0.00"),
				"descu_exenta": D("0.00"),
				"descu_no_suj": D("0.00"),
				"sub_total": D("100.00"),
				"retencion_renta": D("0.00"),
			},
			"EA-DTE-2": {
				"total_gravada": D("50.00"),
				"total_exenta": D("0.00"),
				"total_no_suj": D("0.00"),
				"iva": D("6.50"),
				"descu_gravada": D("0.00"),
				"descu_exenta": D("0.00"),
				"descu_no_suj": D("0.00"),
				"sub_total": D("50.00"),
				"retencion_renta": D("0.00"),
			},
		}
		with (
			patch.object(vp, "consultar_dte_libro", return_value=registros),
			patch.object(vp, "_importes_exactos", return_value=importes),
			patch.object(vp, "_documentos_relacionados", return_value={}),
			patch.object(frappe, "get_cached_value", return_value="USD"),
		):
			columnas, filas, mensaje = reporte.execute(
				{"company": "Empresa A", "periodo": "EA-2025-04", "modo": "Borrador"}
			)

		self.assertEqual(columnas[1]["fieldname"], "fecha_emision")
		self.assertEqual(columnas[2]["fieldname"], "fuera_de_periodo")
		self.assertEqual(columnas[2]["label"], "Fuera de período")
		self.assertEqual(columnas[2]["fieldtype"], "Check")
		self.assertEqual(filas[0]["fuera_de_periodo"], 1)
		self.assertEqual(filas[1]["fuera_de_periodo"], 0)
		self.assertIn("1 borrador tiene advertencias", mensaje)
		self.assertIn("1 DTE fuera de período", mensaje)

	def test_reporte_periodo_vacio_usa_mensaje_de_periodo(self):
		with patch.object(reporte, "vista_previa", return_value={"filas": [], "totales": {}}):
			_, filas, mensaje = reporte.execute(
				{"company": "Empresa A", "periodo": "EA-2025-04", "modo": "Borrador"}
			)
		self.assertEqual(filas, [])
		self.assertEqual(
			mensaje,
			"No hay borradores del Libro de Compras para la empresa y el período indicados",
		)

	def test_excel_cabecera_y_nombre_salen_del_periodo_no_de_fecha_emision(self):
		borrador = frappe._dict(
			name="EA-DTE-1",
			company="Empresa A",
			tipo_dte="03",
			version=3,
			codigo_generacion="COD-1",
			numero_control="DTE-03-1",
			fecha_emision=datetime.date(2025, 3, 28),
			fuera_de_periodo=1,
			emisor_nombre="Proveedor 1",
			emisor_nit="00000000000001",
			emisor_nrc="100001",
			emisor_tipo_documento=None,
			sello_recibido="SELLO-1",
			advertencias="",
		)
		importes = {
			"EA-DTE-1": {
				"total_gravada": D("100.00"),
				"total_exenta": D("0.00"),
				"total_no_suj": D("0.00"),
				"iva": D("13.00"),
				"descu_gravada": D("0.00"),
				"descu_exenta": D("0.00"),
				"descu_no_suj": D("0.00"),
				"sub_total": D("100.00"),
				"retencion_renta": D("0.00"),
				"iva_percibido": D("0.00"),
				"iva_retenido": D("0.00"),
				"monto_total_operacion": D("113.00"),
			}
		}

		def get_value(dt, name, campos, *, as_dict=False):
			if dt == consulta.DOCTYPE_PERIODO:
				return frappe._dict(company="Empresa A", anio=2025, mes=4, estado="Abierto")
			return ("Empresa A, S.A. de C.V.", "0614-010101-101-1")

		db = SimpleNamespace(get_value=get_value)
		with (
			patch.object(exportacion, "consultar_dte_libro", return_value=[borrador]),
			patch.object(exportacion, "_tiene_acceso", return_value=True),
			patch.object(frappe, "has_permission"),
			patch.object(exportacion, "_leer_importes", return_value=(importes, "200002")),
			patch.object(exportacion, "_documentos_relacionados", return_value={}),
			patch.object(frappe, "db", db),
		):
			nombre, contenido = exportacion.generar_libro_compras("Empresa A", "EA-2025-04")

		self.assertEqual(nombre, "Empresa A_Libro de compras_2025-04_borradores.xlsx")
		hoja = load_workbook(BytesIO(contenido)).active
		self.assertEqual(hoja.max_column, 35)  # A:AE + Q, R, S y T (AF:AI) de KF-04.4
		self.assertEqual(hoja["B3"].value, "ABRIL")
		self.assertEqual(hoja["E3"].value, 2025)
		self.assertEqual(hoja["B8"].value, datetime.datetime(2025, 3, 28))

	def test_js_del_reporte_filtra_por_periodo_y_vacia_al_cambiar_empresa(self):
		script = JS_REPORTE.read_text(encoding="utf-8")
		self.assertRegex(
			script,
			r'fieldname:\s*"periodo"[^}]*label:\s*__\("Período"\)[^}]*fieldtype:\s*"Link"'
			r'[^}]*options:\s*"KontaFlow Periodo"[^}]*reqd:\s*1\b',
		)
		self.assertIn('set_filter_value("periodo", "")', script)
		self.assertIn("get_query()", script)
		self.assertIn("Indique la empresa y el período para exportar el libro de compras.", script)
		# Desde KF-04.4.2 el reporte delega la descarga en kontaflow.descargar_libro_compras.
		self.assertRegex(script, r"kontaflow\.descargar_libro_compras\(\{\s*company,\s*periodo,\s*modo:")
		self.assertIsNone(re.search(r'fieldname:\s*"mes"', script))
