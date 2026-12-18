"""Pruebas de integración (con MariaDB) de los anexos 1, 2, 3 y 5 del F-07 (KF-14.1 parte 1).

Se ejecutan vía ``bench --site kf.localhost run-tests --module kontaflow_sv.tests.test_anexos_f07_integracion``.
Usa ``FixturesDePrueba`` con token propio y limpia únicamente lo que crea.
"""

from __future__ import annotations

import json
from decimal import Decimal
from io import BytesIO

import frappe
from frappe.desk.query_report import run as ejecutar_reporte
from frappe.tests import IntegrationTestCase
from openpyxl import load_workbook

from kontaflow_sv import api
from kontaflow_sv.anexos_f07.formato import NIVEL_AVISO
from kontaflow_sv.anexos_f07.renta import CAMPO_RENTA_TIPO_INGRESO
from kontaflow_sv.anexos_f07.servicio import (
	MENSAJE_ANEXO_CON_ERRORES,
	MENSAJE_CUADRA_LIBRO,
	consultar_anexo_f07,
	generar_anexo_f07,
)
from kontaflow_sv.bandeja.reglas import ESTADO_CONTABILIZADO, ESTADO_EN_REVISION
from kontaflow_sv.ingesta import servicio as ingesta_compra
from kontaflow_sv.ingesta import servicio_venta as ingesta_venta
from kontaflow_sv.ingesta.dte_venta import DOCTYPE_DTE_VENTA
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.tests.fixtures import (
	FixturesDePrueba,
	ccf_con_importes,
	fse_con_importes,
	marcar_dte_contabilizado_para_prueba,
	nc_con_importes,
	nd_con_importes,
)
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte,
	borrar_dte_venta,
	borrar_facturas_compra,
	borrar_periodos,
)
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B, NIT_PROVEEDOR
from kontaflow_sv.tests.utilidades_venta import (
	CLAVES_CLIENTES_PRUEBA,
	construir_ccf_venta,
	construir_fe_v2,
	construir_fex_v3,
	construir_nc_venta,
	construir_nd_venta,
)

D = Decimal

CLASIF_GASTO = (
	"1 - Gravada",
	"2 - Gasto",
	"2 - Comercio",
	"2 - Gastos de administración sin donación",
)
TIPO_ING_COMERCIAL = "3 - Actividades Comerciales"


class TestAnexosF07Integracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		cls.fx.registrar_documentos_cliente(*CLAVES_CLIENTES_PRUEBA)
		cls.fx.registrar_documentos_proveedor(NIT_PROVEEDOR, "000000001")
		a = cls.fx.empresa("AF7A", NIT_EMPRESA_A, clasificacion=CLASIF_GASTO)
		b = cls.fx.empresa("AF7B", NIT_EMPRESA_B, clasificacion=CLASIF_GASTO)
		cls.empresa_a = a.name
		cls.empresa_b = b.name
		cls.fx.asegurar_anio_fiscal(2026, cls.empresa_a)
		frappe.db.set_value("Company", cls.empresa_a, CAMPO_RENTA_TIPO_INGRESO, TIPO_ING_COMERCIAL)
		frappe.db.set_value("Company", cls.empresa_b, CAMPO_RENTA_TIPO_INGRESO, TIPO_ING_COMERCIAL)
		cls.gerente_a = cls.fx.usuario("af7ga", cls.empresa_a, "Accounts Manager")
		cls.contador_a = cls.fx.usuario("af7ca", cls.empresa_a, "Accounts User")
		cls.sistema_a = cls.fx.usuario("af7sa", cls.empresa_a, "System Manager")
		cls.compras_a = cls.fx.usuario("af7pa", cls.empresa_a, "Purchase User")
		cls.gerente_b = cls.fx.usuario("af7gb", cls.empresa_b, "Accounts Manager")

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		cls.fx.limpiar()
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(self.fx.registrar_proveedores_de_empresas)
		self.addCleanup(self.fx.registrar_clientes_de_empresas)
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.db.set_value("Company", self.empresa_a, CAMPO_RENTA_TIPO_INGRESO, TIPO_ING_COMERCIAL)
		self.fx.registrar_proveedores_de_empresas()
		self.fx.registrar_clientes_de_empresas()
		empresas = self.fx.nombres_de_empresas()
		borrar_facturas_compra(empresas)
		borrar_dte(empresas)
		borrar_dte_venta(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	def _ingestar_venta(self, texto_json: str, *, estado: str = ESTADO_CONTABILIZADO) -> str:
		nombre = ingesta_venta.ingestar_dte_venta(self.empresa_a, texto_json)["name"]
		if estado:
			frappe.db.set_value(DOCTYPE_DTE_VENTA, nombre, "estado", estado, update_modified=False)
		return nombre

	def _ingestar_compra(self, texto_json: str, *, contabilizar: bool = True) -> str:
		nombre = ingesta_compra.ingestar_dte_compra(self.empresa_a, texto_json)["name"]
		if contabilizar:
			marcar_dte_contabilizado_para_prueba(nombre, clasificacion=CLASIF_GASTO)
		return nombre

	def _periodo(self, anio: int, mes: int, *, empresa: str | None = None) -> str:
		return periodo_servicio.periodo_de(empresa or self.empresa_a, anio, mes)["name"]

	def test_cuatro_anexos_completos_cuadran_con_libros_y_formato_csv(self):
		"""Mutación que detecta: perder filas, desalinear totales con los libros o romper el número de campos del CSV."""
		# Ventas contabilizadas (01, 03, 05, 06, 11)
		fe_json = construir_fe_v2(1, NIT_EMPRESA_A, fecha="2026-09-04")
		ccf_v_json = construir_ccf_venta(2, NIT_EMPRESA_A, fecha="2026-09-05")
		nc_v_json = construir_nc_venta(3, NIT_EMPRESA_A, fecha="2026-09-06")
		nd_v_json = construir_nd_venta(4, NIT_EMPRESA_A, fecha="2026-09-07")
		fex_json = construir_fex_v3(5, NIT_EMPRESA_A, fecha="2026-09-08", nombre_pais="GUATEMALA")

		for txt in (fe_json, ccf_v_json, nc_v_json, nd_v_json, fex_json):
			self._ingestar_venta(txt, estado=ESTADO_CONTABILIZADO)

		# Compras contabilizadas (03, 05, 06, 14) con importes explícitos
		self._ingestar_compra(ccf_con_importes(10, "2026-09-05", gravada="200.00", iva="26.00"))
		self._ingestar_compra(
			nc_con_importes(11, NIT_EMPRESA_A, fecha="2026-09-06", gravada="50.00", iva="6.50")
		)
		self._ingestar_compra(
			nd_con_importes(12, NIT_EMPRESA_A, fecha="2026-09-07", gravada="20.00", iva="2.60")
		)
		self._ingestar_compra(
			fse_con_importes(
				13,
				NIT_EMPRESA_A,
				fecha="2026-09-08",
				compra="150.00",
				descu="10.00",
				renta="14.00",
				sello="2026ABCDEF0123456789ABCDEF0123456789FSE1",
			)
		)

		septiembre = self._periodo(2026, 9)

		# Calcular esperados de ventas desde los propios JSON
		fe_data = json.loads(fe_json, parse_float=D)["resumen"]
		ccf_v_data = json.loads(ccf_v_json, parse_float=D)["resumen"]
		nc_v_data = json.loads(nc_v_json, parse_float=D)["resumen"]
		nd_v_data = json.loads(nd_v_json, parse_float=D)["resumen"]
		fex_data = json.loads(fex_json, parse_float=D)["resumen"]

		# Anexo 1 (03, 05, 06)
		res1 = consultar_anexo_f07(self.empresa_a, septiembre, "1")
		self.assertEqual(len(res1["filas"]), 3)
		self.assertEqual(res1["problemas"], [])
		self.assertTrue(res1["control"]["cuadra"])
		self.assertEqual(res1["control"]["estado_cuadre"], MENSAJE_CUADRA_LIBRO)
		esperado_grav_1_signo = (
			ccf_v_data["totalGravada"] - nc_v_data["totalGravada"] + nd_v_data["totalGravada"]
		)
		self.assertEqual(res1["control"]["total_con_signo"]["ventas_gravadas_locales"], esperado_grav_1_signo)
		self.assertEqual(res1["control"]["total_con_signo"]["total_ventas"], esperado_grav_1_signo)

		# Anexo 2 (01 y 11)
		res2 = consultar_anexo_f07(self.empresa_a, septiembre, "2")
		self.assertEqual(len(res2["filas"]), 2)
		self.assertEqual(res2["problemas"], [])
		self.assertTrue(res2["control"]["cuadra"])
		self.assertEqual(res2["totales"]["ventas_gravadas_locales"], fe_data["totalGravada"])
		self.assertEqual(res2["totales"]["exportaciones_centroamerica"], fex_data["montoTotalOperacion"])

		# Anexo 3 (compras 03, 05, 06)
		res3 = consultar_anexo_f07(self.empresa_a, septiembre, "3")
		self.assertEqual(len(res3["filas"]), 3)
		self.assertEqual(res3["problemas"], [])
		self.assertTrue(res3["control"]["cuadra"])
		# Con signo: 200 - 50 + 20 = 170; IVA: 26 - 6.50 + 2.60 = 22.10; O sin IVA = 170
		self.assertEqual(res3["control"]["total_con_signo"]["compras_gravadas"], D("170.00"))
		self.assertEqual(res3["control"]["total_con_signo"]["credito_fiscal"], D("22.10"))
		self.assertEqual(res3["control"]["total_con_signo"]["total_compras"], D("170.00"))

		# Anexo 5 (compras 14 con descuento: sub_total = 150 - 10 = 140)
		res5 = consultar_anexo_f07(self.empresa_a, septiembre, "5")
		self.assertEqual(len(res5["filas"]), 1)
		self.assertEqual(res5["problemas"], [])
		self.assertTrue(res5["control"]["cuadra"])
		self.assertEqual(res5["control"]["estado_cuadre"], MENSAJE_CUADRA_LIBRO)
		self.assertEqual(res5["totales"]["monto_operacion"], D("140.00"))

		# Descarga CSV: nombre corto <= 25 chars, sin encabezados, CRLF, Windows-1252, 20 / 23 / 21 / 13 campos
		for codigo_anexo, campos_esperados in (("1", 20), ("2", 23), ("3", 21), ("5", 13)):
			nombre_csv, contenido_csv = generar_anexo_f07(self.empresa_a, septiembre, codigo_anexo, "csv")
			self.assertEqual(nombre_csv, f"F07_A{codigo_anexo}_202609.csv")
			self.assertLessEqual(len(nombre_csv), 25)
			self.assertIn(b"\r\n", contenido_csv)
			lineas = contenido_csv.decode("cp1252").split("\r\n")[:-1]
			for linea in lineas:
				self.assertEqual(len(linea.split(";")), campos_esperados)

		# Reporte en pantalla, por la misma vía que la pantalla de Frappe (resuelve el módulo con
		# scrub(«Anexos del F-07») = anexos_del_f_07). Mutación que detecta: carpeta del reporte con
		# otro nombre (en la iteración 1 era anexos_del_f07 y la pantalla no cargaba).
		reporte = ejecutar_reporte(
			"Anexos del F-07",
			filters={
				"company": self.empresa_a,
				"periodo": septiembre,
				"anexo": "1 - Ventas a contribuyentes",
			},
		)
		cols, filas_rep = reporte["columns"], reporte["result"]
		self.assertEqual(len(cols), 20)
		self.assertEqual(len(filas_rep), 4)  # 3 DTE + Total
		self.assertEqual(filas_rep[-1]["fecha_emision"], "Total")

	def test_dte_sin_contabilizar_da_aviso_y_no_entra(self):
		"""Mutación que detecta: incluir DTE sin contabilizar en el anexo u omitir el aviso."""
		self._ingestar_venta(
			construir_ccf_venta(20, NIT_EMPRESA_A, fecha="2026-09-05"), estado=ESTADO_CONTABILIZADO
		)
		self._ingestar_venta(
			construir_ccf_venta(21, NIT_EMPRESA_A, fecha="2026-09-06"), estado=ESTADO_EN_REVISION
		)

		septiembre = self._periodo(2026, 9)
		res = consultar_anexo_f07(self.empresa_a, septiembre, "1")
		self.assertEqual(len(res["filas"]), 1)
		avisos = [p["mensaje"] for p in res["problemas"] if p["nivel"] == NIVEL_AVISO]
		self.assertIn("Hay 1 DTE del período sin contabilizar; no entran en el anexo.", avisos)
		# El aviso NO impide descargar el CSV
		_nombre, contenido = generar_anexo_f07(self.empresa_a, septiembre, "1", "csv")
		self.assertEqual(len(contenido.decode("cp1252").splitlines()), 1)

	def test_con_error_api_rechaza_csv_y_entrega_excel(self):
		"""Mutación que detecta: permitir descargar el CSV con errores o bloquear también el Excel de revisión."""
		frappe.db.set_value("Company", self.empresa_a, CAMPO_RENTA_TIPO_INGRESO, "")
		self._ingestar_venta(
			construir_ccf_venta(30, NIT_EMPRESA_A, fecha="2026-09-05"), estado=ESTADO_CONTABILIZADO
		)
		septiembre = self._periodo(2026, 9)

		with self.assertRaises(frappe.ValidationError) as cm:
			api.exportar_anexo_f07(self.empresa_a, septiembre, "1", "csv")
		self.assertIn(MENSAJE_ANEXO_CON_ERRORES, str(cm.exception))

		api.exportar_anexo_f07(self.empresa_a, septiembre, "1", "xlsx")
		self.assertEqual(frappe.response.get("type"), "download")
		self.assertTrue(str(frappe.response.get("filename")).endswith("_revision.xlsx"))
		wb = load_workbook(BytesIO(frappe.response["filecontent"]))
		self.assertIn("Validación", wb.sheetnames)
		self.assertEqual(wb["Validación"]["A2"].value, "Error")

	def test_permisos_por_empresa_y_periodo_de_otra_empresa_rechazados(self):
		"""Mutación que detecta: omitir permisos por empresa/DocType o revelar si existe un período ajeno."""
		periodo_a = self._periodo(2026, 9, empresa=self.empresa_a)
		periodo_b = self._periodo(2026, 9, empresa=self.empresa_b)
		inexistente = f"NO-EXISTE-{self.fx.token}"

		frappe.set_user(self.gerente_b)
		with self.assertRaises(frappe.PermissionError):
			consultar_anexo_f07(self.empresa_a, periodo_a, "1")

		frappe.set_user(self.compras_a)
		with self.assertRaises(frappe.PermissionError):
			consultar_anexo_f07(self.empresa_a, periodo_a, "1")

		mensajes = set()
		for usuario in (self.gerente_a, self.contador_a, self.sistema_a):
			frappe.set_user(usuario)
			for periodo in (periodo_b, inexistente):
				with self.subTest(usuario=usuario, periodo=periodo):
					with self.assertRaises(frappe.ValidationError) as cm:
						consultar_anexo_f07(self.empresa_a, periodo, "1")
					self.assertNotIsInstance(cm.exception, frappe.PermissionError)
					mensajes.add(str(cm.exception))
		self.assertEqual(mensajes, {"El período indicado no corresponde a la empresa."})
