"""Pruebas unitarias y de integración de KF-05-5 (descuentos globales por categoría del CCF)."""

from __future__ import annotations

import io
import json
from contextlib import redirect_stdout
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase, UnitTestCase
from openpyxl import load_workbook

from kontaflow_sv.ingesta.dte_compra import DTEInvalido, parsear_ccf_v4, parsear_dte_compra
from kontaflow_sv.ingesta.servicio import DOCTYPE, ingestar_dte_compra
from kontaflow_sv.libro_compras import consulta, exportacion
from kontaflow_sv.libro_compras import vista_previa as vp
from kontaflow_sv.libro_compras.consulta import DOCTYPE_PERIODO
from kontaflow_sv.libro_compras.signos import aplicar_signo, importes_netos
from kontaflow_sv.patches import v0_kf05_5_descuentos_globales as parche
from kontaflow_sv.tests.fixtures import (
	FixturesDePrueba,
	ccf_con_importes,
	fse_con_importes,
	nc_con_importes,
	nd_con_importes,
)
from kontaflow_sv.tests.formulas_libro_compras import evaluar
from kontaflow_sv.tests.limpieza import borrar_accounting_periods, borrar_dte, borrar_periodos
from kontaflow_sv.tests.utilidades import ELIMINAR, NIT_EMPRESA_A, a_json, construir_ccf

D = Decimal
CUADRA = "Cuadra con la exportación"


def _ccf_con_descuentos(
	n=1,
	*,
	version_dte=3,
	fecha="2026-09-05",
	gravada="100.10",
	exenta="20.50",
	no_suj="10.25",
	descu_gravada="0.10",
	descu_exenta="0.50",
	descu_no_suj="0.25",
	iva=None,
	receptor_nit=NIT_EMPRESA_A,
):
	g, e, ns = D(gravada), D(exenta), D(no_suj)
	dg, de, dns = D(descu_gravada), D(descu_exenta), D(descu_no_suj)
	total_descu = dg + de + dns
	sub_total = (g + e + ns) - total_descu
	iva_val = ((g - dg) * D("0.13")).quantize(D("0.01")) if iva is None else D(iva)
	monto = sub_total + iva_val
	return ccf_con_importes(
		n,
		fecha,
		gravada=str(g),
		exenta=str(e),
		no_suj=str(ns),
		iva=str(iva_val),
		receptor_nit=receptor_nit,
		version_dte=version_dte,
		**{
			"resumen.descuGravada": dg,
			"resumen.descuExenta": de,
			"resumen.descuNoSuj": dns,
			"resumen.totalDescu": total_descu,
			"resumen.subTotal": sub_total,
			"resumen.montoTotalOperacion": monto,
			"resumen.totalPagar": monto,
		},
	)


class TestDescuentosGlobalesParser(UnitTestCase):
	def test_ccf_v3_y_v4_devuelven_los_tres_descuentos_exactos(self):
		for version in (3, 4):
			with self.subTest(version=version):
				resumen = parsear_dte_compra(_ccf_con_descuentos(version_dte=version))["resumen"]
				self.assertEqual(resumen["descu_gravada"], D("0.10"))
				self.assertEqual(resumen["descu_exenta"], D("0.50"))
				self.assertEqual(resumen["descu_no_suj"], D("0.25"))
				for campo in ("descu_gravada", "descu_exenta", "descu_no_suj"):
					self.assertIs(type(resumen[campo]), Decimal)

	def test_ccf_sin_descuentos_devuelve_ceros(self):
		for version in (3, 4):
			with self.subTest(version=version):
				resumen = parsear_dte_compra(construir_ccf(version_dte=version))["resumen"]
				self.assertEqual(resumen["descu_gravada"], D(0))
				self.assertEqual(resumen["descu_exenta"], D(0))
				self.assertEqual(resumen["descu_no_suj"], D(0))

	def test_v4_rechaza_ausencia_de_descuentos_obligatorios(self):
		for campo in ("descuGravada", "descuExenta", "descuNoSuj"):
			with self.subTest(campo=campo), self.assertRaisesRegex(DTEInvalido, f"Falta resumen.{campo}"):
				parsear_ccf_v4(construir_ccf(version_dte=4, **{f"resumen.{campo}": ELIMINAR}))

	def test_descuento_mayor_que_su_total_advierte_y_no_rechaza(self):
		casos = (
			("descuGravada", "totalGravada", {"descu_gravada": "110.00", "gravada": "100.00", "iva": "0.00"}),
			("descuExenta", "totalExenta", {"descu_exenta": "25.00", "exenta": "20.00"}),
			("descuNoSuj", "totalNoSuj", {"descu_no_suj": "15.00", "no_suj": "10.00"}),
		)
		for etiqueta_descu, etiqueta_total, opciones in casos:
			with self.subTest(categoria=etiqueta_descu):
				texto = _ccf_con_descuentos(version_dte=4, **opciones)
				resultado = parsear_dte_compra(texto)
				avisos = [a for a in resultado["advertencias"] if etiqueta_descu in a]
				self.assertEqual(len(avisos), 1)
				self.assertIn(etiqueta_total, avisos[0])
				self.assertIn(opciones[next(k for k in opciones if k.startswith("descu_"))], avisos[0])

	def test_notas_y_fse_devuelven_los_tres_descuentos_en_cero(self):
		for tipo, texto in (
			("05", nc_con_importes()),
			("06", nd_con_importes()),
			("14", fse_con_importes()),
		):
			with self.subTest(tipo=tipo):
				resumen = parsear_dte_compra(texto)["resumen"]
				self.assertEqual(resumen["descu_gravada"], D(0))
				self.assertEqual(resumen["descu_exenta"], D(0))
				self.assertEqual(resumen["descu_no_suj"], D(0))


class TestNeteoDescuentos(UnitTestCase):
	def test_importes_netos_resta_quita_claves_y_no_muta(self):
		entrada = {
			"total_gravada": D("100.10"),
			"total_exenta": D("20.50"),
			"total_no_suj": D("10.25"),
			"descu_gravada": D("0.10"),
			"descu_exenta": D("0.50"),
			"descu_no_suj": D("0.25"),
			"iva": D("13.00"),
		}
		copia_original = entrada.copy()
		netos = importes_netos(entrada)
		self.assertEqual(entrada, copia_original)
		self.assertEqual(
			netos,
			{
				"total_gravada": D("100.00"),
				"total_exenta": D("20.00"),
				"total_no_suj": D("10.00"),
				"iva": D("13.00"),
			},
		)
		for clave in ("descu_gravada", "descu_exenta", "descu_no_suj"):
			self.assertNotIn(clave, netos)
		self.assertTrue(all(isinstance(v, Decimal) for v in netos.values()))

	def test_neteo_antes_de_signo_en_vista_previa_y_exportacion_puras(self):
		ccf = _ccf_con_descuentos(
			1,
			gravada="100.10",
			exenta="20.50",
			no_suj="10.25",
			descu_gravada="0.10",
			descu_exenta="0.50",
			descu_no_suj="0.25",
			iva="13.00",
		)
		nc = nc_con_importes(2, fecha="2026-09-10", gravada="30.00", exenta="4.00", no_suj="1.00", iva="3.90")
		borradores, importes, relacionados = [], [], []
		for n, texto in enumerate((ccf, nc), start=1):
			datos = parsear_dte_compra(texto)
			nombre = f"BORRADOR-{n}"
			borradores.append(
				frappe._dict(
					datos["identificacion"]
					| {"name": nombre, "company": "Empresa ficticia", "advertencias": ""}
					| {"emisor_tipo_documento": None}
					| {f"emisor_{c}": datos["emisor"][c] for c in ("nit", "nrc", "nombre")}
				)
			)
			# Simula descuento en NC para verificar que el neteo ocurra antes del signo y no rompa el signo.
			if n == 2:
				datos["resumen"]["descu_gravada"] = D("5.00")
			importes.append(
				frappe._dict(
					{k: str(v) for k, v in datos["resumen"].items()}
					| {"name": nombre, "receptor_nrc": datos["receptor"]["nrc"]}
				)
			)
			relacionados.extend(
				frappe._dict(parent=nombre, numero_documento=r["numero_documento"])
				for r in datos.get("documentos_relacionados", ())
			)

		def sql(consulta_sql, parametros, *, as_dict):
			if "CAST(`valor` AS CHAR)" in consulta_sql:
				return []
			if "numero_documento" in consulta_sql:
				return relacionados
			return [
				frappe._dict(
					{
						c: m.get(c, "0")
						for c in ("name", "receptor_nrc", *vp.CAMPOS_IMPORTES, *exportacion.IMPORTES_DTE)
					}
				)
				for m in importes
				if m.name in parametros["nombres"]
			]

		def get_value(doctype, name, fieldname, *, as_dict=False):
			if doctype == DOCTYPE_PERIODO:
				if as_dict:
					return frappe._dict(company="Empresa ficticia", anio=2026, mes=9)
				return (2026, 9)
			return ("Empresa ficticia", NIT_EMPRESA_A)

		db = SimpleNamespace(sql=sql, get_value=get_value)
		llamadas_signo = []

		def rastrear_signo(tipo, montos):
			llamadas_signo.append((tipo, dict(montos)))
			return aplicar_signo(tipo, montos)

		with (
			patch.object(frappe, "db", db),
			patch.object(frappe, "has_permission"),
			patch.object(consulta, "_tiene_acceso", return_value=True),
			patch.object(exportacion, "_tiene_acceso", return_value=True),
			patch.object(frappe, "get_list", return_value=borradores),
			patch.object(vp, "aplicar_signo", side_effect=rastrear_signo),
			patch.object(exportacion, "aplicar_signo", side_effect=rastrear_signo),
		):
			previa = vp.vista_previa("Empresa ficticia", "EF-2026-09")
			_, contenido = exportacion.generar_libro_compras("Empresa ficticia", "EF-2026-09")

		# aplicar_signo debe recibir siempre importes ya neteados (sin claves descu_*)
		self.assertEqual(len(llamadas_signo), 4)
		for _, montos_recibidos in llamadas_signo:
			for clave in ("descu_gravada", "descu_exenta", "descu_no_suj"):
				self.assertNotIn(clave, montos_recibidos)

		fila_ccf, fila_nc = previa["filas"]
		self.assertEqual(fila_ccf["total_gravada"], D("100.00"))
		self.assertEqual(fila_ccf["total_exenta"], D("20.00"))
		self.assertEqual(fila_ccf["total_no_suj"], D("10.00"))
		self.assertEqual(fila_nc["total_gravada"], D("-25.00"))
		self.assertEqual(previa["totales"]["total_gravada"], D("75.00"))
		self.assertEqual(previa["totales"]["total_exenta"], D("16.00"))
		self.assertEqual(previa["totales"]["total_no_suj"], D("9.00"))

		hoja = load_workbook(BytesIO(contenido)).active
		self.assertEqual(D(str(hoja["J8"].value)), D("100.00"))
		self.assertEqual(D(str(hoja["G8"].value)), D("30.00"))
		self.assertEqual(D(str(hoja["J9"].value)), D("-25.00"))
		self.assertEqual(D(str(hoja["G9"].value)), D("-5.00"))
		self.assertEqual(evaluar(hoja, "J10"), D("75.00"))
		self.assertEqual(evaluar(hoja, "G10"), D("25.00"))
		self.assertEqual(evaluar(hoja, "R11"), CUADRA)


class TestParcheDescuentosPuro(UnitTestCase):
	def test_parche_rellena_los_tres_campos_y_omite_invalidos(self):
		ccf_valido = _ccf_con_descuentos(
			1,
			descu_gravada="1.10",
			descu_exenta="2.20",
			descu_no_suj="3.30",
		)
		borradores = [
			frappe._dict(name="A-VALIDO", dte_original=ccf_valido),
			frappe._dict(name="A-INVALIDO", dte_original="{no es json"),
		]
		escrituras = []
		errores = []

		def set_value(doctype, name, valores, *, update_modified):
			escrituras.append((doctype, name, dict(valores), update_modified))

		def log_error(*, title, message):
			errores.append((title, message))

		salida = io.StringIO()
		with (
			patch.object(frappe, "get_all", return_value=borradores) as get_all_mock,
			patch.object(frappe, "db", SimpleNamespace(set_value=set_value)),
			patch.object(frappe, "log_error", side_effect=log_error),
			patch.object(frappe, "get_traceback", return_value="traceback-ficticio"),
			redirect_stdout(salida),
		):
			parche.execute()

		get_all_mock.assert_called_once_with(
			DOCTYPE, filters={"tipo_dte": "03"}, fields=["name", "dte_original"]
		)
		self.assertEqual(
			escrituras,
			[
				(
					DOCTYPE,
					"A-VALIDO",
					{
						"descu_gravada": D("1.10"),
						"descu_exenta": D("2.20"),
						"descu_no_suj": D("3.30"),
					},
					False,
				)
			],
		)
		self.assertEqual(len(errores), 1)
		self.assertIn("A-INVALIDO", errores[0][0])
		self.assertIn("A-INVALIDO", salida.getvalue())

	def test_parche_rellena_descuentos_de_ccf_con_sobre_dte_json(self):
		ccf_con_sobre = a_json(
			{
				"dteJson": json.loads(
					_ccf_con_descuentos(
						2,
						descu_gravada="0.40",
						descu_exenta="0.80",
						descu_no_suj="1.20",
					),
					parse_float=D,
				),
				"firma": "FIRMA-FICTICIA",
			}
		)
		borradores = [frappe._dict(name="A-SOBRE", dte_original=ccf_con_sobre)]
		escrituras = []

		def set_value(doctype, name, valores, *, update_modified):
			escrituras.append((doctype, name, dict(valores), update_modified))

		with (
			patch.object(frappe, "get_all", return_value=borradores),
			patch.object(frappe, "db", SimpleNamespace(set_value=set_value)),
			patch.object(frappe, "log_error") as log_error_mock,
		):
			parche.execute()

		log_error_mock.assert_not_called()
		self.assertEqual(
			escrituras,
			[
				(
					DOCTYPE,
					"A-SOBRE",
					{
						"descu_gravada": D("0.40"),
						"descu_exenta": D("0.80"),
						"descu_no_suj": D("1.20"),
					},
					False,
				)
			],
		)


class TestDescuentosGlobalesIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls.fx.limpiar)
		cls.fx.preparar()
		cls.empresa_a = cls.fx.empresa("A", NIT_EMPRESA_A).name

	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		empresas = self.fx.nombres_de_empresas()
		borrar_dte(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	def test_ccf_con_descuentos_y_nc_en_vista_previa_y_xlsx(self):
		ccf = _ccf_con_descuentos(
			1,
			version_dte=4,
			fecha="2026-09-05",
			gravada="100.10",
			exenta="20.50",
			no_suj="10.25",
			descu_gravada="0.10",
			descu_exenta="0.50",
			descu_no_suj="0.25",
			iva="13.00",
		)
		nc = nc_con_importes(2, fecha="2026-09-10", gravada="30.00", exenta="4.00", no_suj="1.00", iva="3.90")
		nombre_ccf = ingestar_dte_compra(self.empresa_a, ccf)["name"]
		nombre_nc = ingestar_dte_compra(self.empresa_a, nc)["name"]

		doc_ccf = frappe.get_doc(DOCTYPE, nombre_ccf)
		self.assertEqual(D(str(doc_ccf.descu_gravada)), D("0.10"))
		self.assertEqual(D(str(doc_ccf.descu_exenta)), D("0.50"))
		self.assertEqual(D(str(doc_ccf.descu_no_suj)), D("0.25"))
		doc_nc = frappe.get_doc(DOCTYPE, nombre_nc)
		self.assertEqual(D(str(doc_nc.descu_gravada)), D("0"))
		self.assertEqual(D(str(doc_nc.descu_exenta)), D("0"))
		self.assertEqual(D(str(doc_nc.descu_no_suj)), D("0"))

		periodo = doc_ccf.periodo
		previa = vp.vista_previa(self.empresa_a, periodo)
		fila_ccf, fila_nc = previa["filas"]
		self.assertEqual(fila_ccf["total_gravada"], D("100.00"))
		self.assertEqual(fila_ccf["total_exenta"], D("20.00"))
		self.assertEqual(fila_ccf["total_no_suj"], D("10.00"))
		self.assertEqual(fila_ccf["iva"], D("13.00"))
		self.assertEqual(fila_nc["total_gravada"], D("-30.00"))
		self.assertEqual(fila_nc["total_exenta"], D("-4.00"))
		self.assertEqual(fila_nc["total_no_suj"], D("-1.00"))
		self.assertEqual(fila_nc["iva"], D("-3.90"))
		self.assertEqual(previa["totales"]["total_gravada"], D("70.00"))
		self.assertEqual(previa["totales"]["total_exenta"], D("16.00"))
		self.assertEqual(previa["totales"]["total_no_suj"], D("9.00"))
		self.assertEqual(previa["totales"]["iva"], D("9.10"))

		_, contenido = exportacion.generar_libro_compras(self.empresa_a, periodo)
		hoja = load_workbook(BytesIO(contenido)).active
		self.assertEqual(D(str(hoja["J8"].value)), D("100.00"))
		self.assertEqual(D(str(hoja["G8"].value)), D("30.00"))
		self.assertEqual(D(str(hoja["N8"].value)), D("13.00"))
		self.assertEqual(D(str(hoja["J9"].value)), D("-30.00"))
		self.assertEqual(D(str(hoja["G9"].value)), D("-5.00"))
		self.assertEqual(D(str(hoja["N9"].value)), D("-3.90"))
		self.assertEqual(evaluar(hoja, "J10"), D("70.00"))
		self.assertEqual(evaluar(hoja, "G10"), D("25.00"))
		self.assertEqual(evaluar(hoja, "N10"), D("9.10"))
		self.assertEqual(evaluar(hoja, "O10"), D("104.10"))
		self.assertEqual(evaluar(hoja, "R11"), CUADRA)

	def test_parche_rellena_borrador_03_es_idempotente_y_tolera_dte_invalido(self):
		ccf = _ccf_con_descuentos(
			1,
			descu_gravada="1.15",
			descu_exenta="2.25",
			descu_no_suj="3.35",
		)
		ccf_roto = _ccf_con_descuentos(2, descu_gravada="4.00", descu_exenta="0.00", descu_no_suj="0.00")
		nombre_ok = ingestar_dte_compra(self.empresa_a, ccf)["name"]
		nombre_roto = ingestar_dte_compra(self.empresa_a, ccf_roto)["name"]

		# Simula estado previo a KF-05-5 (descuentos en cero) y un dte_original corrupto.
		frappe.db.set_value(
			DOCTYPE,
			nombre_ok,
			{"descu_gravada": 0, "descu_exenta": 0, "descu_no_suj": 0},
			update_modified=False,
		)
		frappe.db.set_value(
			DOCTYPE,
			nombre_roto,
			{"descu_gravada": 0, "descu_exenta": 0, "descu_no_suj": 0, "dte_original": "{invalido"},
			update_modified=False,
		)
		intocables = ["modified", "advertencias", "dte_sha256", "dte_original"]
		antes_ok = frappe.db.get_value(DOCTYPE, nombre_ok, intocables)

		salida = io.StringIO()
		with (
			patch.object(frappe, "log_error") as log_error_mock,
			redirect_stdout(salida),
		):
			parche.execute()

		self.assertEqual(log_error_mock.call_count, 1)
		self.assertIn(nombre_roto, salida.getvalue())
		self.assertEqual(frappe.db.get_value(DOCTYPE, nombre_ok, intocables), antes_ok)
		despues_ok = frappe.db.get_value(
			DOCTYPE, nombre_ok, ["descu_gravada", "descu_exenta", "descu_no_suj"]
		)
		self.assertEqual(tuple(D(str(v)) for v in despues_ok), (D("1.15"), D("2.25"), D("3.35")))
		despues_roto = frappe.db.get_value(
			DOCTYPE, nombre_roto, ["descu_gravada", "descu_exenta", "descu_no_suj"]
		)
		self.assertEqual(tuple(D(str(v)) for v in despues_roto), (D("0"), D("0"), D("0")))

		# Segunda ejecución: idempotente.
		with patch.object(frappe, "log_error"), redirect_stdout(io.StringIO()):
			parche.execute()
		self.assertEqual(frappe.db.get_value(DOCTYPE, nombre_ok, intocables), antes_ok)
		self.assertEqual(
			tuple(
				D(str(v))
				for v in frappe.db.get_value(
					DOCTYPE, nombre_ok, ["descu_gravada", "descu_exenta", "descu_no_suj"]
				)
			),
			(D("1.15"), D("2.25"), D("3.35")),
		)
