"""Pruebas de integración (con MariaDB, sin commit propio) para KF-04.4.1:
libro de compras definitivo, columnas Q-T, verificación, confirmación y congelado al cierre.
"""

from __future__ import annotations

import hashlib
import json
import os
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

import frappe
from frappe.desk.query_report import run as run_report
from frappe.tests import IntegrationTestCase
from openpyxl import load_workbook

from kontaflow_sv import api
from kontaflow_sv.bandeja import servicio as bandeja_servicio
from kontaflow_sv.clasificacion.reglas import ORIGEN_SIN_CLASIFICAR
from kontaflow_sv.ingesta import servicio as ingesta_servicio
from kontaflow_sv.libro_compras import consulta, exportacion
from kontaflow_sv.libro_compras.consulta import MODO_BORRADOR, MODO_DEFINITIVO
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.tests.fixtures import (
	FixturesDePrueba,
	ccf_con_importes,
	forzar_estado_periodo,
	fse_con_importes,
	marcar_dte_contabilizado_para_prueba,
)
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte,
	borrar_facturas_compra,
	borrar_periodos,
)
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B
from kontaflow_sv.tests.utilidades_periodo import indicar_remanente_cero, registrar_acuse_prueba

DOCTYPE_DTE = "KontaFlow DTE Compra"
DOCTYPE_PERIODO = "KontaFlow Periodo"
REPORTE = "Vista previa del Libro de Compras"
D = Decimal

CLASIF_GASTO = (
	"1 - Gravada",
	"2 - Gasto",
	"2 - Comercio",
	"2 - Gastos de administración sin donación",
)


class TestLibroDefinitivoIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		a = cls.fx.empresa("LD", NIT_EMPRESA_A)
		b = cls.fx.empresa("LB", NIT_EMPRESA_B)
		cls.empresa_a, cls.abbr_a = a.name, a.abbr
		cls.empresa_b, cls.abbr_b = b.name, b.abbr
		cls.fx.asegurar_anio_fiscal(2025, cls.empresa_a)
		cls.manager_a = cls.fx.usuario("ldm", cls.empresa_a, "Accounts Manager")
		cls.manager_b = cls.fx.usuario("lbm", cls.empresa_b, "Accounts Manager")

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		cls.fx.limpiar()

	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		empresas = self.fx.nombres_de_empresas()
		borrar_facturas_compra(empresas)
		borrar_dte(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	def _ingestar(self, n: int, fecha: str = "2025-03-10", **importes) -> str:
		texto = ccf_con_importes(n, fecha, receptor_nit=NIT_EMPRESA_A, **importes)
		return ingesta_servicio.ingestar_dte_compra(self.empresa_a, texto)["name"]

	# 1. Consulta por modo
	def test_consulta_por_modo_definitivo_borrador_y_modo_invalido(self):
		"""Mutación que detecta: quitar el filtro estado='Contabilizado' en Definitivo o aceptar modo inválido."""
		dte_cont = self._ingestar(1, "2025-03-05", gravada="100.00")
		dte_rev = self._ingestar(2, "2025-03-06", gravada="50.00")
		dte_desc = self._ingestar(3, "2025-03-07", gravada="25.00")
		marzo = f"{self.abbr_a}-2025-03"

		marcar_dte_contabilizado_para_prueba(dte_cont, clasificacion=CLASIF_GASTO)
		bandeja_servicio.cambiar_estado_dte(dte_rev, "En revisión")
		bandeja_servicio.cambiar_estado_dte(dte_desc, "Descartado", motivo="No aplica")

		definitivos = consulta.consultar_dte_libro(self.empresa_a, marzo, MODO_DEFINITIVO)
		borradores = consulta.consultar_dte_libro(self.empresa_a, marzo, MODO_BORRADOR)
		self.assertEqual([f.name for f in definitivos], [dte_cont])
		self.assertEqual([f.name for f in borradores], [dte_cont, dte_rev])

		with self.assertRaises(frappe.ValidationError) as ctx:
			consulta.consultar_dte_libro(self.empresa_a, marzo, "Otro")
		self.assertIn("Indique un modo válido: Definitivo o Borrador.", str(ctx.exception))

	# 2. Excel con columnas AF a AI (códigos enteros, sin clasificar vacío, fuera de totales)
	def test_excel_columnas_af_a_ai_y_sin_clasificar_vacio(self):
		"""Mutación que detecta: escribir texto en lugar de int en AF-AI, llenar sin clasificar o sumarlos en totales."""
		dte_clasif = self._ingestar(10, "2025-03-05", gravada="100.00")
		self._ingestar(11, "2025-03-06", gravada="50.00")  # queda sin clasificar
		marzo = f"{self.abbr_a}-2025-03"
		api.clasificar_dte_compra(dte_clasif, *CLASIF_GASTO)

		nombre, contenido = exportacion.generar_libro_compras(self.empresa_a, marzo, MODO_BORRADOR)
		self.assertTrue(nombre.endswith("_borradores.xlsx"))
		hoja = load_workbook(BytesIO(contenido))["LibroCompras"]
		self.assertEqual(hoja.max_column, 35)
		self.assertEqual(
			hoja["A1"].value,
			"LIBRO DE COMPRAS — BORRADOR (incluye DTE sin contabilizar; no válido para declarar)",
		)
		fila_titulo = 7 if hoja["AE7"].value is not None else 6
		self.assertEqual(hoja[f"AF{fila_titulo}"].value, "Tipo de operación (Q)")
		self.assertEqual(hoja[f"AG{fila_titulo}"].value, "Clasificación (R)")
		self.assertEqual(hoja[f"AH{fila_titulo}"].value, "Sector (S)")
		self.assertEqual(hoja[f"AI{fila_titulo}"].value, "Tipo de costo o gasto (T)")

		# Fila 8 clasificada: enteros 1, 2, 2, 2
		self.assertEqual((hoja["AF8"].value, hoja["AF8"].data_type), (1, "n"))
		self.assertEqual((hoja["AG8"].value, hoja["AG8"].data_type), (2, "n"))
		self.assertEqual((hoja["AH8"].value, hoja["AH8"].data_type), (2, "n"))
		self.assertEqual((hoja["AI8"].value, hoja["AI8"].data_type), (2, "n"))

		# Fila 9 sin clasificar: vacía; fila 10 (total) y fila 11 (control): vacías
		for letra in ("AF", "AG", "AH", "AI"):
			self.assertIsNone(hoja[f"{letra}9"].value)
			self.assertIsNone(hoja[f"{letra}10"].value)
			self.assertIsNone(hoja[f"{letra}11"].value)

	# 3. Reporte con filtro Modo por defecto Definitivo, columnas Q-T y mensajes
	def test_reporte_filtro_modo_columnas_qt_y_mensajes(self):
		"""Mutación que detecta: no filtrar por Definitivo por defecto, omitir Q-T o el aviso de sin contabilizar."""
		dte_cont = self._ingestar(20, "2025-03-05", gravada="100.00")
		self._ingestar(21, "2025-03-06", gravada="50.00")
		marzo = f"{self.abbr_a}-2025-03"
		marcar_dte_contabilizado_para_prueba(dte_cont, clasificacion=CLASIF_GASTO)

		# Sin pasar modo -> Definitivo por defecto
		res_def = run_report(REPORTE, filters=json.dumps({"company": self.empresa_a, "periodo": marzo}))
		filas_def = [f for f in res_def["result"] if f.get("name")]
		self.assertEqual([f["name"] for f in filas_def], [dte_cont])
		self.assertEqual(filas_def[0]["clasif_clasificacion"], "2 - Gasto")
		self.assertEqual(filas_def[0]["clasif_tipo_operacion"], "1 - Gravada")
		self.assertIn("1 DTE del período sin contabilizar no aparece en este libro.", res_def["message"])

		# Modo Borrador -> ambos
		res_bor = run_report(
			REPORTE,
			filters=json.dumps({"company": self.empresa_a, "periodo": marzo, "modo": MODO_BORRADOR}),
		)
		filas_bor = [f for f in res_bor["result"] if f.get("name")]
		self.assertEqual(len(filas_bor), 2)

	# 4a. Bloqueo al declarar por DTE sin contabilizar
	def test_bloqueo_al_declarar_dte_pendiente(self):
		"""Mutación que detecta: quitar el bloqueo de DTE sin contabilizar al declarar en cambiar_estado_periodo."""
		self._ingestar(30, "2025-03-05", gravada="100.00")
		marzo = f"{self.abbr_a}-2025-03"
		periodo_servicio.cambiar_estado_periodo(marzo, "En revisión")

		with self.assertRaises(frappe.ValidationError) as ctx_pend:
			periodo_servicio.cambiar_estado_periodo(marzo, "Declarado", confirmacion="Marzo 2025")
		self.assertIn(
			"Hay 1 DTE sin contabilizar en el período (1 recibido). "
			"Contabilícelo o descártelo antes de declarar el período.",
			str(ctx_pend.exception),
		)
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, marzo, "estado"), "En revisión")

	# 4b. Bloqueo al declarar por DTE contabilizado sin clasificar
	def test_bloqueo_al_declarar_contabilizado_sin_clasificar(self):
		"""Mutación que detecta: quitar el bloqueo de DTE contabilizados sin clasificar al declarar."""
		dte = self._ingestar(31, "2025-03-06", gravada="100.00")
		marzo = f"{self.abbr_a}-2025-03"
		periodo_servicio.cambiar_estado_periodo(marzo, "En revisión")
		marcar_dte_contabilizado_para_prueba(dte, clasificacion=CLASIF_GASTO)
		frappe.db.set_value(
			DOCTYPE_DTE,
			dte,
			{
				"clasif_origen": ORIGEN_SIN_CLASIFICAR,
				"clasif_tipo_operacion": "",
				"clasif_clasificacion": "",
				"clasif_sector": "",
				"clasif_tipo_costo_gasto": "",
			},
			update_modified=False,
		)

		with self.assertRaises(frappe.ValidationError) as ctx_clasif:
			periodo_servicio.cambiar_estado_periodo(marzo, "Declarado", confirmacion="Marzo 2025")
		self.assertIn(
			"Hay 1 DTE contabilizado sin clasificar para los anexos. "
			"Clasifíquelo antes de declarar el período.",
			str(ctx_clasif.exception),
		)
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, marzo, "estado"), "En revisión")

	# 4c. Bloqueo al declarar por DTE contabilizado con factura cancelada
	def test_bloqueo_al_declarar_contabilizado_con_factura_cancelada(self):
		"""Mutación que detecta: quitar el bloqueo de DTE contabilizados sin factura validada al declarar."""
		dte = self._ingestar(32, "2025-03-07", gravada="100.00")
		marzo = f"{self.abbr_a}-2025-03"
		periodo_servicio.cambiar_estado_periodo(marzo, "En revisión")
		pi_name = marcar_dte_contabilizado_para_prueba(dte, clasificacion=CLASIF_GASTO)
		frappe.get_doc("Purchase Invoice", pi_name).cancel()

		with self.assertRaises(frappe.ValidationError) as ctx_fact:
			periodo_servicio.cambiar_estado_periodo(marzo, "Declarado", confirmacion="Marzo 2025")
		self.assertIn(
			"Hay 1 DTE contabilizado sin factura de compra validada; revíselo antes de declarar el período.",
			str(ctx_fact.exception),
		)
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, marzo, "estado"), "En revisión")

	# 5. Confirmación escrita
	def test_confirmacion_escrita_al_declarar_y_cerrar(self):
		"""Mutación que detecta: omitir la comprobación de confirmacion en cambiar_estado_periodo."""
		marzo = periodo_servicio.periodo_de(self.empresa_a, 2025, 3)["name"]
		indicar_remanente_cero(marzo)
		periodo_servicio.cambiar_estado_periodo(marzo, "En revisión")

		for mala in ("", "Abril 2025", "Marzo"):
			with self.subTest(confirmacion=mala):
				with self.assertRaises(frappe.ValidationError) as ctx:
					api.cambiar_estado_periodo(marzo, "Declarado", confirmacion=mala)
				self.assertIn(
					"Para declarar el período escriba su nombre exacto: «Marzo 2025».", str(ctx.exception)
				)

		# Con mayúsculas/espacios sí declara
		api.cambiar_estado_periodo(marzo, "Declarado", confirmacion="  marzo 2025  ")
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, marzo, "estado"), "Declarado")
		registrar_acuse_prueba(marzo)

		# Al cerrar sin confirmación falla
		with self.assertRaises(frappe.ValidationError) as ctx_cerr:
			api.cambiar_estado_periodo(marzo, "Cerrado", confirmacion="Otro texto")
		self.assertIn(
			"Para cerrar el período escriba su nombre exacto: «Marzo 2025».", str(ctx_cerr.exception)
		)
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, marzo, "estado"), "Declarado")

	# 6. Cierre congela libro, descarga no regenera y detecta alteración en disco
	def test_cierre_congela_libro_descarga_no_regenera_y_detecta_alteracion(self):
		"""Mutación que detecta: regenerar el libro al descargar un período cerrado o omitir la verificación SHA-256."""
		dte = self._ingestar(40, "2025-03-10", gravada="100.00")
		marzo = f"{self.abbr_a}-2025-03"
		marcar_dte_contabilizado_para_prueba(dte, clasificacion=CLASIF_GASTO)

		indicar_remanente_cero(marzo)
		periodo_servicio.cambiar_estado_periodo(marzo, "En revisión")
		periodo_servicio.cambiar_estado_periodo(marzo, "Declarado", confirmacion="Marzo 2025")
		registrar_acuse_prueba(marzo)
		periodo_servicio.cambiar_estado_periodo(marzo, "Cerrado", confirmacion="Marzo 2025")

		doc = frappe.get_doc(DOCTYPE_PERIODO, marzo)
		self.assertTrue(doc.libro_compras_archivo)
		self.assertTrue(doc.libro_compras_sha256)
		self.assertIsNotNone(doc.libro_compras_congelado_en)
		self.assertEqual(doc.libro_compras_filas, 1)

		archivo_name = frappe.db.get_value(
			"File",
			{
				"file_url": doc.libro_compras_archivo,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": marzo,
			},
			"name",
		)
		self.assertTrue(archivo_name)
		archivo_doc = frappe.get_doc("File", archivo_name)
		self.assertEqual(int(archivo_doc.is_private), 1)
		self.assertTrue(archivo_doc.file_name.endswith("_definitivo.xlsx"))

		bytes_congelados = archivo_doc.get_content()
		self.assertEqual(hashlib.sha256(bytes_congelados).hexdigest(), doc.libro_compras_sha256)
		hoja = load_workbook(BytesIO(bytes_congelados))["LibroCompras"]
		self.assertEqual(hoja["A1"].value, "LIBRO DE COMPRAS")

		# Reporte en período cerrado incluye fecha y primeros 12 de SHA-256
		res_rep = run_report(REPORTE, filters=json.dumps({"company": self.empresa_a, "periodo": marzo}))
		self.assertIn(f"SHA-256 {doc.libro_compras_sha256[:12]}.", res_rep["message"])

		# Mutar el DTE directo en BD: la descarga Definitivo NO debe regenerar
		frappe.db.set_value(DOCTYPE_DTE, dte, "total_gravada", 999.99, update_modified=False)
		nombre_desc, bytes_desc = exportacion.generar_libro_compras(self.empresa_a, marzo, MODO_DEFINITIVO)
		self.assertEqual(nombre_desc, archivo_doc.file_name)
		self.assertEqual(bytes_desc, bytes_congelados)

		# Alterar el archivo real en disco: debe existir y fallar por huella
		ruta = archivo_doc.get_full_path()
		self.assertTrue(os.path.isfile(ruta), f"El archivo congelado no existe en disco: {ruta}")
		with open(ruta, "rb") as f:
			original = f.read()
		try:
			with open(ruta, "wb") as f:
				f.write(b"archivo alterado en disco")
			with self.assertRaises(frappe.ValidationError) as ctx_huella:
				exportacion.generar_libro_compras(self.empresa_a, marzo, MODO_DEFINITIVO)
			self.assertIn(exportacion.MENSAJE_HUELLA_CONGELADO, str(ctx_huella.exception))
		finally:
			with open(ruta, "wb") as f:
				f.write(original)

	# 7. Reapertura vacía campos, conserva File histórico y segundo cierre crea segundo File
	def test_reapertura_y_segundo_cierre_conservan_historico_y_crean_segundo_file(self):
		"""Mutación que detecta: borrar File al reabrir, no vaciar los 4 campos o chocar al volver a cerrar."""
		dte = self._ingestar(50, "2025-04-10", gravada="80.00")
		abril = f"{self.abbr_a}-2025-04"
		marcar_dte_contabilizado_para_prueba(dte, clasificacion=CLASIF_GASTO)

		indicar_remanente_cero(abril)
		periodo_servicio.cambiar_estado_periodo(abril, "En revisión")
		periodo_servicio.cambiar_estado_periodo(abril, "Declarado", confirmacion="Abril 2025")
		registrar_acuse_prueba(abril)
		periodo_servicio.cambiar_estado_periodo(abril, "Cerrado", confirmacion="Abril 2025")

		cerrado1 = frappe.get_doc(DOCTYPE_PERIODO, abril)
		url_1 = cerrado1.libro_compras_archivo
		sha_1 = cerrado1.libro_compras_sha256
		file_1 = frappe.db.get_value(
			"File",
			{"file_url": url_1, "attached_to_doctype": DOCTYPE_PERIODO, "attached_to_name": abril},
			["name", "file_name"],
			as_dict=True,
		)
		sha_contrib_1 = cerrado1.libro_ventas_contrib_sha256
		file_contrib_1 = frappe.db.get_value(
			"File",
			{
				"file_url": cerrado1.libro_ventas_contrib_archivo,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": abril,
			},
			["name", "file_name"],
			as_dict=True,
		)
		sha_cons_1 = cerrado1.libro_ventas_consumidor_sha256
		file_cons_1 = frappe.db.get_value(
			"File",
			{
				"file_url": cerrado1.libro_ventas_consumidor_archivo,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": abril,
			},
			["name", "file_name"],
			as_dict=True,
		)
		sha_anexo3_1 = cerrado1.anexo3_sha256
		sha_acuse_1 = cerrado1.acuse_f07_sha256
		file_acuse_1 = frappe.db.get_value(
			"File",
			{
				"file_url": cerrado1.acuse_f07,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": abril,
			},
			["name", "file_name"],
			as_dict=True,
		)

		periodo_servicio.cambiar_estado_periodo(abril, "En revisión", motivo="Corrección solicitada")
		reabierto = frappe.get_doc(DOCTYPE_PERIODO, abril)
		self.assertFalse(reabierto.libro_compras_archivo)
		self.assertFalse(reabierto.libro_compras_sha256)
		self.assertIsNone(reabierto.libro_compras_congelado_en)
		self.assertEqual(reabierto.libro_compras_filas or 0, 0)
		self.assertTrue(frappe.db.exists("File", file_1.name))
		self.assertEqual(reabierto.anexo3_archivo, cerrado1.anexo3_archivo)
		self.assertEqual(reabierto.anexo3_sha256, sha_anexo3_1)
		self.assertEqual(
			reabierto.bitacora[-1].motivo,
			f"Corrección solicitada · Libro congelado anterior: {file_1.file_name} (SHA-256 {sha_1[:12]})"
			f" · Libro de ventas a contribuyentes anterior: {file_contrib_1.file_name} (SHA-256 {sha_contrib_1[:12]})"
			f" · Libro de ventas a consumidor final anterior: {file_cons_1.file_name} (SHA-256 {sha_cons_1[:12]})"
			" · Se conserva el F-07 presentado, versión 1 (Original): "
			f"acuse {file_acuse_1.file_name} (SHA-256 {sha_acuse_1[:12]})",
		)

		# Volver a cerrar genera un segundo File sin chocar
		periodo_servicio.cambiar_estado_periodo(abril, "Declarado", confirmacion="Abril 2025")
		registrar_acuse_prueba(
			abril,
			nombre_archivo=f"acuse_{abril}_2.pdf",
			titulo_pdf="Acuse F-07 segundo cierre",
			motivo="Se presentó otra vez",
		)
		periodo_servicio.cambiar_estado_periodo(abril, "Cerrado", confirmacion="Abril 2025")
		archivos = frappe.get_all(
			"File",
			filters={
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": abril,
				"attached_to_field": "libro_compras_archivo",
			},
			pluck="name",
		)
		self.assertEqual(len(archivos), 2)

	# 8. Protección on_trash
	def test_proteccion_on_trash_impide_eliminar_file_congelado_incluso_administrator(self):
		"""Mutación que detecta: quitar el hook on_trash de File en hooks.py o permitirlo a Administrator."""
		mayo = periodo_servicio.periodo_de(self.empresa_a, 2025, 5)["name"]
		indicar_remanente_cero(mayo)
		periodo_servicio.cambiar_estado_periodo(mayo, "En revisión")
		periodo_servicio.cambiar_estado_periodo(mayo, "Declarado", confirmacion="Mayo 2025")
		registrar_acuse_prueba(mayo)
		periodo_servicio.cambiar_estado_periodo(mayo, "Cerrado", confirmacion="Mayo 2025")

		url = frappe.db.get_value(DOCTYPE_PERIODO, mayo, "libro_compras_archivo")
		archivo_name = frappe.db.get_value(
			"File",
			{"file_url": url, "attached_to_doctype": DOCTYPE_PERIODO, "attached_to_name": mayo},
			"name",
		)

		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError) as ctx_cerrado:
			frappe.delete_doc("File", archivo_name, force=True)
		self.assertIn(
			"El libro de compras congelado de un período no se puede eliminar.", str(ctx_cerrado.exception)
		)
		self.assertTrue(frappe.db.exists("File", archivo_name))

		# Incluso tras reabrir (cuando el Attach ya no apunta al File), tampoco se puede borrar sin force
		periodo_servicio.cambiar_estado_periodo(mayo, "En revisión", motivo="Prueba protección")
		with self.assertRaises(frappe.ValidationError) as ctx_hist:
			frappe.delete_doc("File", archivo_name)
		self.assertIn(
			"El libro de compras congelado de un período no se puede eliminar.", str(ctx_hist.exception)
		)
		self.assertTrue(frappe.db.exists("File", archivo_name))

	# 9. Período vacío se cierra, congela y descarga
	def test_periodo_vacio_se_cierra_congela_y_descarga(self):
		"""Mutación que detecta: impedir el cierre de un período sin DTE o fallar al generar Excel vacío."""
		junio = periodo_servicio.periodo_de(self.empresa_a, 2025, 6)["name"]
		indicar_remanente_cero(junio)
		verif = periodo_servicio.verificar_periodo(junio, "Declarado")
		self.assertEqual(verif["bloqueos"], [])
		self.assertIn("El libro de compras del período está vacío", verif["avisos"])

		periodo_servicio.cambiar_estado_periodo(junio, "En revisión")
		periodo_servicio.cambiar_estado_periodo(junio, "Declarado", confirmacion="Junio 2025")
		registrar_acuse_prueba(junio)
		periodo_servicio.cambiar_estado_periodo(junio, "Cerrado", confirmacion="Junio 2025")

		doc = frappe.get_doc(DOCTYPE_PERIODO, junio)
		self.assertEqual(doc.estado, "Cerrado")
		self.assertEqual(doc.libro_compras_filas, 0)
		self.assertTrue(doc.libro_compras_archivo)
		self.assertTrue(doc.libro_compras_sha256)

		nombre, contenido = exportacion.generar_libro_compras(self.empresa_a, junio, MODO_DEFINITIVO)
		self.assertTrue(nombre.endswith("_definitivo.xlsx"))
		self.assertEqual(hashlib.sha256(contenido).hexdigest(), doc.libro_compras_sha256)

	# 10. Protección de los 4 campos nuevos en KontaFlowPeriodo
	def test_campos_libro_congelado_no_se_pueden_editar_manualmente(self):
		"""Mutación que detecta: omitir la protección de los cuatro campos libro_compras_* en KontaFlowPeriodo."""
		julio = periodo_servicio.periodo_de(self.empresa_a, 2025, 7)["name"]
		for campo, valor in (
			("libro_compras_archivo", "/private/files/falso.xlsx"),
			("libro_compras_sha256", "a" * 64),
			("libro_compras_congelado_en", "2025-08-01 10:00:00"),
			("libro_compras_filas", 5),
		):
			with self.subTest(campo=campo):
				doc = frappe.get_doc(DOCTYPE_PERIODO, julio)
				setattr(doc, campo, valor)
				with self.assertRaises(frappe.ValidationError) as ctx:
					doc.save()
				self.assertIn(
					"No puede modificar manualmente los totales congelados, la fecha de congelación "
					"ni el libro de compras congelado del período.",
					str(ctx.exception),
				)

	# 11. Bloqueo de cuadre al cerrar
	def test_bloqueo_cuadre_al_cerrar_si_totales_difieren(self):
		"""Mutación que detecta: no comparar el resumen del libro contra _calcular_totales_periodo al cerrar."""
		agosto = periodo_servicio.periodo_de(self.empresa_a, 2025, 8)["name"]
		indicar_remanente_cero(agosto)
		periodo_servicio.cambiar_estado_periodo(agosto, "En revisión")
		periodo_servicio.cambiar_estado_periodo(agosto, "Declarado", confirmacion="Agosto 2025")
		registrar_acuse_prueba(agosto)

		totales_alterados = {
			"cantidad_dte": 2,
			"total_gravado": D("100.00"),
			"total_exento": D("0.00"),
			"total_no_sujeto": D("0.00"),
			"iva_credito": D("13.00"),
			"iva_percibido": D("0.00"),
			"iva_retenido": D("0.00"),
			"monto_total_operacion": D("113.00"),
		}
		with (
			patch.object(periodo_servicio, "_calcular_totales_periodo", return_value=totales_alterados),
			self.assertRaises(frappe.ValidationError) as ctx,
		):
			periodo_servicio.cambiar_estado_periodo(agosto, "Cerrado", confirmacion="Agosto 2025")
		self.assertIn(
			"El libro de compras (0 DTE, IVA 0.00) no coincide con los totales del período (2 DTE, IVA 13.00).",
			str(ctx.exception),
		)

	# 12. El cierre no depende de get_list / User Permissions ni del permiso export
	def test_cierre_congela_todas_las_filas_aunque_get_list_devuelva_vacio(self):
		"""Mutación que detecta: usar consultar_dte_libro (get_list) en lugar de _leer_dte_libro_sin_permisos (get_all) al cerrar."""
		dte_1 = self._ingestar(60, "2025-09-05", gravada="100.00")
		dte_2 = self._ingestar(61, "2025-09-10", gravada="50.00")
		septiembre = f"{self.abbr_a}-2025-09"
		marcar_dte_contabilizado_para_prueba(dte_1, clasificacion=CLASIF_GASTO)
		marcar_dte_contabilizado_para_prueba(dte_2, clasificacion=CLASIF_GASTO)

		indicar_remanente_cero(septiembre)
		periodo_servicio.cambiar_estado_periodo(septiembre, "En revisión")
		periodo_servicio.cambiar_estado_periodo(septiembre, "Declarado", confirmacion="Septiembre 2025")
		registrar_acuse_prueba(septiembre)

		frappe.set_user(self.manager_a)
		get_list_original = frappe.get_list

		def get_list_sin_dte_visibles(doctype, *args, **kwargs):
			# Simula User Permissions que ocultan los DTE: solo vacía las lecturas CON permisos
			# sobre DTE. frappe.get_all delega en get_list con ignore_permissions=True y no se toca.
			if doctype == "KontaFlow DTE Compra" and not kwargs.get("ignore_permissions"):
				return []
			return get_list_original(doctype, *args, **kwargs)

		with patch.object(frappe, "get_list", side_effect=get_list_sin_dte_visibles):
			periodo_servicio.cambiar_estado_periodo(septiembre, "Cerrado", confirmacion="Septiembre 2025")

		doc = frappe.get_doc(DOCTYPE_PERIODO, septiembre)
		self.assertEqual(doc.estado, "Cerrado")
		self.assertEqual(doc.libro_compras_filas, 2)

		_, contenido = exportacion.generar_libro_compras(self.empresa_a, septiembre, MODO_DEFINITIVO)
		hoja = load_workbook(BytesIO(contenido))["LibroCompras"]
		self.assertEqual(hoja["A1"].value, "LIBRO DE COMPRAS")
		self.assertTrue(hoja["C8"].value)
		self.assertTrue(hoja["C9"].value)

	# 13. Bloqueo de DTE sin contabilizar también impide Cerrado con mensaje «cerrar»
	def test_bloqueo_sin_contabilizar_tambien_impide_cerrar(self):
		"""Mutación que detecta: omitir la verificación de DTE sin contabilizar al pasar a Cerrado o usar el verbo «declarar»."""
		self._ingestar(70, "2025-10-05", gravada="100.00")
		octubre = f"{self.abbr_a}-2025-10"
		forzar_estado_periodo(octubre, "Declarado")

		with self.assertRaises(frappe.ValidationError) as ctx:
			periodo_servicio.cambiar_estado_periodo(octubre, "Cerrado", confirmacion="Octubre 2025")
		self.assertIn(
			"Hay 1 DTE sin contabilizar en el período (1 recibido). "
			"Contabilícelo o descártelo antes de cerrar el período.",
			str(ctx.exception),
		)
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, octubre, "estado"), "Declarado")

	# 14. Usuario sin acceso a la empresa no puede descargar el libro congelado
	def test_usuario_sin_acceso_a_empresa_no_puede_descargar_libro_congelado(self):
		"""Mutación que detecta: omitir _tiene_acceso(company) antes de _leer_libro_congelado en generar_libro_compras."""
		dte = self._ingestar(80, "2025-11-10", gravada="100.00")
		noviembre = f"{self.abbr_a}-2025-11"
		marcar_dte_contabilizado_para_prueba(dte, clasificacion=CLASIF_GASTO)

		indicar_remanente_cero(noviembre)
		periodo_servicio.cambiar_estado_periodo(noviembre, "En revisión")
		periodo_servicio.cambiar_estado_periodo(noviembre, "Declarado", confirmacion="Noviembre 2025")
		registrar_acuse_prueba(noviembre)
		periodo_servicio.cambiar_estado_periodo(noviembre, "Cerrado", confirmacion="Noviembre 2025")

		frappe.set_user(self.manager_b)
		with self.assertRaises(frappe.PermissionError) as ctx:
			exportacion.generar_libro_compras(self.empresa_a, noviembre, MODO_DEFINITIVO)
		self.assertIn("No tiene acceso a la empresa indicada.", str(ctx.exception))

	# 15. Si las filas escritas en el Excel difieren de totales["cantidad_dte"], el cierre falla
	def test_cierre_falla_si_filas_libro_generado_difieren_de_totales(self):
		"""Mutación que detecta: omitir la comprobación entre filas escritas en el Excel y totales['cantidad_dte'] al cerrar."""
		dte = self._ingestar(90, "2025-12-10", gravada="100.00")
		diciembre = f"{self.abbr_a}-2025-12"
		marcar_dte_contabilizado_para_prueba(dte, clasificacion=CLASIF_GASTO)

		indicar_remanente_cero(diciembre)
		periodo_servicio.cambiar_estado_periodo(diciembre, "En revisión")
		periodo_servicio.cambiar_estado_periodo(diciembre, "Declarado", confirmacion="Diciembre 2025")
		registrar_acuse_prueba(diciembre)

		with (
			patch.object(
				periodo_servicio,
				"generar_libro_compras",
				return_value=("falso_definitivo.xlsx", b"xlsx", 0),
			),
			self.assertRaises(frappe.ValidationError) as ctx,
		):
			periodo_servicio.cambiar_estado_periodo(diciembre, "Cerrado", confirmacion="Diciembre 2025")
		self.assertIn(
			"El libro de compras generado (0 filas) no coincide con los totales del período (1 DTE). "
			"No se puede cerrar.",
			str(ctx.exception),
		)
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, diciembre, "estado"), "Declarado")

	# 16. Cuadre real sin parchear _calcular_totales_periodo (DTE con company incoherente)
	def test_bloqueo_cuadre_real_al_cerrar_dte_de_otra_empresa_en_periodo(self):
		"""Mutación que detecta: omitir el cuadre real entre libro generado (filtrado por empresa) y totales del período."""
		dte = self._ingestar(95, "2025-08-10", gravada="100.00")
		agosto = f"{self.abbr_a}-2025-08"
		marcar_dte_contabilizado_para_prueba(dte, clasificacion=CLASIF_GASTO)

		indicar_remanente_cero(agosto)
		periodo_servicio.cambiar_estado_periodo(agosto, "En revisión")
		periodo_servicio.cambiar_estado_periodo(agosto, "Declarado", confirmacion="Agosto 2025")
		registrar_acuse_prueba(agosto)

		# Simula un dato incoherente en BD: el DTE pertenece al período de A, pero su company apunta a B.
		frappe.db.set_value(DOCTYPE_DTE, dte, "company", self.empresa_b, update_modified=False)

		with self.assertRaises(frappe.ValidationError) as ctx:
			# El dato incoherente también cambia el F-07 presentado; con motivo se llega al cuadre del libro.
			periodo_servicio.cambiar_estado_periodo(
				agosto, "Cerrado", motivo="Diferencia explicada", confirmacion="Agosto 2025"
			)
		self.assertIn(
			"El libro de compras generado (0 filas) no coincide con los totales del período (1 DTE). "
			"No se puede cerrar.",
			str(ctx.exception),
		)
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, agosto, "estado"), "Declarado")

	# 17. Permiso de lectura sobre el File privado del libro congelado por /private/files/
	def test_usuario_empresa_b_no_tiene_permiso_lectura_sobre_file_congelado_empresa_a(self):
		"""Mutación que detecta: guardar el libro congelado como público o sin adjuntarlo al período protegido por empresa."""
		dte = self._ingestar(96, "2025-11-15", gravada="100.00")
		noviembre = f"{self.abbr_a}-2025-11"
		marcar_dte_contabilizado_para_prueba(dte, clasificacion=CLASIF_GASTO)

		indicar_remanente_cero(noviembre)
		periodo_servicio.cambiar_estado_periodo(noviembre, "En revisión")
		periodo_servicio.cambiar_estado_periodo(noviembre, "Declarado", confirmacion="Noviembre 2025")
		registrar_acuse_prueba(noviembre)
		periodo_servicio.cambiar_estado_periodo(noviembre, "Cerrado", confirmacion="Noviembre 2025")

		url = frappe.db.get_value(DOCTYPE_PERIODO, noviembre, "libro_compras_archivo")
		archivo_name = frappe.db.get_value(
			"File",
			{"file_url": url, "attached_to_doctype": DOCTYPE_PERIODO, "attached_to_name": noviembre},
			"name",
		)
		self.assertTrue(archivo_name)
		archivo_doc = frappe.get_doc("File", archivo_name)
		self.assertEqual(int(archivo_doc.is_private), 1)

		self.assertTrue(frappe.has_permission("File", "read", doc=archivo_doc, user=self.manager_a))
		self.assertFalse(frappe.has_permission("File", "read", doc=archivo_doc, user=self.manager_b))
		frappe.set_user(self.manager_b)
		self.assertFalse(archivo_doc.is_downloadable())

	# 18. API verificar_periodo: importes como texto exacto, por_tipo, resumen vacío y permiso
	def test_api_verificar_periodo_importes_texto_por_tipo_vacio_y_permisos(self):
		"""Mutación que detecta: devolver float en api.verificar_periodo, omitir por_tipo, llenar resumen en otros estados o no exigir acceso."""
		self.assertIn(api.verificar_periodo, frappe.whitelisted)

		dte_ccf = self._ingestar(97, "2025-07-05", gravada="100.00")
		self.fx.registrar_documentos_proveedor("970000981")
		fse_json = fse_con_importes(
			98,
			emisor_nit=NIT_EMPRESA_A,
			fecha="2025-07-10",
			compra="50.00",
			descuento_item="0.00",
			descu="0.00",
			renta="5.00",
			tipo_documento="13",
			num_documento="97000098-1",
			sello="2025ABCDEF0123456789ABCDEF0123456789ABCD",
		)
		dte_fse = ingesta_servicio.ingestar_dte_compra(self.empresa_a, fse_json)["name"]
		julio = f"{self.abbr_a}-2025-07"
		marcar_dte_contabilizado_para_prueba(dte_ccf, clasificacion=CLASIF_GASTO)
		marcar_dte_contabilizado_para_prueba(dte_fse, clasificacion=CLASIF_GASTO)
		indicar_remanente_cero(julio)
		api.exportar_anexo_f07(self.empresa_a, julio, "3", "csv")
		api.exportar_anexo_f07(self.empresa_a, julio, "5", "csv")

		res = api.verificar_periodo(julio, "Declarado")
		self.assertEqual(res["bloqueos"], [])
		self.assertEqual(res["avisos"], [])
		resumen = res["resumen"]
		self.assertEqual(resumen["cantidad_dte"], 2)
		self.assertIsInstance(resumen["cantidad_dte"], int)
		self.assertEqual(resumen["por_tipo"], {"03": 1, "14": 1})

		esperados_texto = {
			"total_gravado": "100.00",
			"total_exento": "0.00",
			"total_no_sujeto": "0.00",
			"iva_credito": "13.00",
			"compras_sujetos_excluidos": "50.00",
			"iva_percibido": "0.00",
			"iva_retenido": "0.00",
			"total_compras": "113.00",
		}
		for clave, esperado in esperados_texto.items():
			self.assertIsInstance(resumen[clave], str, f"{clave} debe ser str, no float")
			self.assertNotIsInstance(resumen[clave], float)
			self.assertEqual(resumen[clave], esperado)

		for otro_estado in ("Abierto", "En revisión"):
			with self.subTest(estado=otro_estado):
				res_otro = api.verificar_periodo(julio, otro_estado)
				self.assertEqual(
					res_otro,
					{
						"bloqueos": [],
						"avisos": [],
						"resumen": {},
						"requiere_motivo": False,
						"diferencias": [],
					},
				)

		frappe.set_user(self.manager_b)
		with self.assertRaises(frappe.PermissionError) as ctx:
			api.verificar_periodo(julio, "Declarado")
		self.assertIn("No tiene acceso al período indicado.", str(ctx.exception))

	# 19. Lista de comprobación: 4 puntos en bloquea con cantidad > 0 y ok con 0, incluida factura cancelada
	def test_checklist_cuatro_puntos_bloquea_con_pendientes_y_ok_en_cero(self):
		"""Mutación que detecta: dejar en aviso un punto bloqueante o devolver siempre ok en el verificador de factura validada."""
		junio = periodo_servicio.periodo_de(self.empresa_a, 2025, 6)["name"]
		claves_bloqueantes = (
			"dte_por_revisar",
			"dte_aprobados_sin_contabilizar",
			"dte_sin_clasificar",
			"dte_contabilizados_sin_factura_valida",
		)

		items_cero = {item["clave"]: item for item in api.checklist_periodo(junio)}
		for clave in claves_bloqueantes:
			with self.subTest(fase="cero", clave=clave):
				self.assertEqual(items_cero[clave]["valor"], 0)
				self.assertEqual(items_cero[clave]["estado"], "ok")

		# 1) Recibido y sin clasificar -> dispara dte_por_revisar y dte_sin_clasificar
		self._ingestar(99, "2025-06-05", gravada="100.00")

		# 2) Aprobado y clasificado -> dispara dte_aprobados_sin_contabilizar
		dte_aprob = self._ingestar(100, "2025-06-06", gravada="80.00")
		api.clasificar_dte_compra(dte_aprob, *CLASIF_GASTO)
		frappe.db.set_value(DOCTYPE_DTE, dte_aprob, "estado", "Aprobado", update_modified=False)

		# 3) Contabilizado clasificado con factura cancelada -> dispara dte_contabilizados_sin_factura_valida
		dte_cancel = self._ingestar(101, "2025-06-07", gravada="60.00")
		pi_name = marcar_dte_contabilizado_para_prueba(dte_cancel, clasificacion=CLASIF_GASTO)
		frappe.get_doc("Purchase Invoice", pi_name).cancel()

		items_bloquea = {item["clave"]: item for item in api.checklist_periodo(junio)}
		self.assertEqual(
			items_bloquea["dte_contabilizados_sin_factura_valida"]["etiqueta"],
			"DTE contabilizados sin factura de compra validada",
		)
		for clave in claves_bloqueantes:
			with self.subTest(fase="con_pendientes", clave=clave):
				self.assertEqual(items_bloquea[clave]["valor"], 1)
				self.assertEqual(items_bloquea[clave]["estado"], "bloquea")
