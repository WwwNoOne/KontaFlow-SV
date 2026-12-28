"""Pruebas de integración del Excel y congelado de los libros de ventas (KF-13.2 parte 2).

Se ejecutan contra MariaDB vía ``bench --site kf.localhost run-tests``.
Usa ``FixturesDePrueba`` con token propio y limpia únicamente lo que crea.
"""

from __future__ import annotations

import hashlib
import os
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

import frappe
from frappe.core.doctype.file.file import File as FileDoc
from frappe.tests import IntegrationTestCase
from openpyxl import load_workbook

from kontaflow_sv import api
from kontaflow_sv.ingesta import servicio_venta as ingesta_venta
from kontaflow_sv.kontaflow_sv.doctype.kontaflow_periodo.kontaflow_periodo import KontaFlowPeriodo
from kontaflow_sv.libro_compras.consulta import MODO_BORRADOR, MODO_DEFINITIVO
from kontaflow_sv.libro_ventas import exportacion as exportacion_ventas
from kontaflow_sv.libro_ventas.exportacion import (
	LIBRO_CONSUMIDOR,
	LIBRO_CONTRIBUYENTES,
	MENSAJE_HUELLA_CONGELADO,
	MENSAJE_SIN_LIBRO_VENTAS_CONGELADO,
)
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.tests.fixtures import FixturesDePrueba
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte,
	borrar_dte_venta,
	borrar_facturas_compra,
	borrar_facturas_venta,
	borrar_periodos,
)
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B
from kontaflow_sv.tests.utilidades_periodo import (
	fijar_tipo_ingreso_empresa,
	indicar_remanente_cero,
	registrar_acuse_prueba,
	restaurar_tipo_ingreso_empresa,
)
from kontaflow_sv.tests.utilidades_venta import (
	CLAVES_CLIENTES_PRUEBA,
	construir_ccf_venta_con_percepcion_y_retenciones,
	construir_fe_v2,
	construir_fex_v3,
)

DOCTYPE_VENTA = "KontaFlow DTE Venta"
DOCTYPE_PERIODO = "KontaFlow Periodo"
D = Decimal


def _marcar_dte_venta_contabilizado_para_prueba(dte_name: str) -> str:
	"""Crea una ``Sales Invoice`` validada y enlaza el DTE de venta como «Contabilizado» (solo pruebas)."""
	dte = frappe.db.get_value(
		DOCTYPE_VENTA,
		dte_name,
		["company", "cliente", "fecha_emision"],
		as_dict=True,
	)
	company = dte.company
	debit_to = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Asset", "account_type": "Receivable", "is_group": 0},
		"name",
	)
	income_account = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Income", "is_group": 0},
		"name",
	)
	cost_center = frappe.db.get_value("Company", company, "cost_center") or frappe.db.get_value(
		"Cost Center", {"company": company, "is_group": 0}, "name"
	)
	si = frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"company": company,
			"customer": dte.cliente,
			"posting_date": dte.fecha_emision,
			"set_posting_time": 1,
			"debit_to": debit_to,
			"update_stock": 0,
			"ignore_pricing_rule": 1,
			"items": [
				{
					"item_name": "Venta de prueba",
					"uom": "Nos",
					"qty": 1,
					"rate": 10,
					"income_account": income_account,
					"cost_center": cost_center,
				}
			],
		}
	)
	si.insert(ignore_permissions=True)
	si.submit()
	frappe.db.set_value(
		DOCTYPE_VENTA,
		dte_name,
		{"estado": "Contabilizado", "factura_venta": si.name},
		update_modified=False,
	)
	return si.name


class TestLibroVentasCongeladoIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		cls.fx.registrar_documentos_cliente(*CLAVES_CLIENTES_PRUEBA)
		a = cls.fx.empresa("LVC", NIT_EMPRESA_A)
		b = cls.fx.empresa("LVD", NIT_EMPRESA_B)
		cls.empresa_a, cls.abbr_a = a.name, a.abbr
		cls.empresa_b, cls.abbr_b = b.name, b.abbr
		cls.fx.asegurar_anio_fiscal(2025, cls.empresa_a)
		cls.manager_a = cls.fx.usuario("lvcm", cls.empresa_a, "Accounts Manager")
		cls.manager_b = cls.fx.usuario("lvdm", cls.empresa_b, "Accounts Manager")

		# Datos fiscales de empresa A para comprobar cabecera del Excel (NRC y giro desde catálogo)
		actividad = frappe.db.get_value(
			"KontaFlow Catalogo Hacienda",
			{"catalogo": "CAT-019", "activo": 1},
			["name", "descripcion"],
			as_dict=True,
		)
		cls.giro_esperado = actividad.descripcion if actividad else ""
		valores_emp = {"kf_nrc": "123456"}
		if actividad:
			valores_emp["kf_actividad_economica"] = actividad.name
		frappe.db.set_value("Company", cls.empresa_a, valores_emp, update_modified=False)
		cls._tipo_ingreso_a_anterior = fijar_tipo_ingreso_empresa(cls.empresa_a)

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		restaurar_tipo_ingreso_empresa(cls.empresa_a, cls._tipo_ingreso_a_anterior)
		cls.fx.limpiar()
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		empresas = self.fx.nombres_de_empresas()
		borrar_facturas_compra(empresas)
		borrar_facturas_venta(empresas)
		borrar_dte(empresas)
		borrar_dte_venta(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	def _ingestar_y_contabilizar(self, texto_json: str) -> str:
		nombre = ingesta_venta.ingestar_dte_venta(self.empresa_a, texto_json)["name"]
		_marcar_dte_venta_contabilizado_para_prueba(nombre)
		return nombre

	def _cerrar_periodo(self, periodo: str, confirmacion: str) -> None:
		indicar_remanente_cero(periodo)
		periodo_servicio.cambiar_estado_periodo(periodo, "En revisión")
		periodo_servicio.cambiar_estado_periodo(periodo, "Declarado", confirmacion=confirmacion)
		registrar_acuse_prueba(periodo)
		periodo_servicio.cambiar_estado_periodo(periodo, "Cerrado", confirmacion=confirmacion)

	def test_cierre_congela_compras_y_dos_libros_ventas_con_huellas_y_entrega_archivo_guardado(self):
		"""Mutación que detecta: no congelar ambos libros de ventas al cerrar, regenerar al descargar cerrado o no validar empresa."""
		dte_ccf = self._ingestar_y_contabilizar(
			construir_ccf_venta_con_percepcion_y_retenciones(1, NIT_EMPRESA_A, fecha="2025-03-05")
		)
		dte_fe = self._ingestar_y_contabilizar(construir_fe_v2(2, NIT_EMPRESA_A, fecha="2025-03-06"))
		self._ingestar_y_contabilizar(construir_fex_v3(3, NIT_EMPRESA_A, fecha="2025-03-07"))
		marzo = f"{self.abbr_a}-2025-03"

		self._cerrar_periodo(marzo, "Marzo 2025")

		doc = frappe.get_doc(DOCTYPE_PERIODO, marzo)
		self.assertEqual(doc.estado, "Cerrado")
		# Compras también se congeló
		self.assertTrue(doc.libro_compras_archivo)
		self.assertTrue(doc.libro_compras_sha256)
		# Ventas contribuyentes
		self.assertTrue(doc.libro_ventas_contrib_archivo)
		self.assertTrue(doc.libro_ventas_contrib_sha256)
		self.assertEqual(doc.libro_ventas_contrib_filas, 1)
		# Ventas consumidor final (1 grupo FE + 1 grupo FEX)
		self.assertTrue(doc.libro_ventas_consumidor_archivo)
		self.assertTrue(doc.libro_ventas_consumidor_sha256)
		self.assertEqual(doc.libro_ventas_consumidor_filas, 2)

		for libro, url, sha, filas_esp, hoja_nombre in (
			(
				LIBRO_CONTRIBUYENTES,
				doc.libro_ventas_contrib_archivo,
				doc.libro_ventas_contrib_sha256,
				1,
				"VentasContribuyentes",
			),
			(
				LIBRO_CONSUMIDOR,
				doc.libro_ventas_consumidor_archivo,
				doc.libro_ventas_consumidor_sha256,
				2,
				"VentasConsumidor",
			),
		):
			with self.subTest(libro=libro):
				archivo_name = frappe.db.get_value(
					"File",
					{
						"file_url": url,
						"attached_to_doctype": DOCTYPE_PERIODO,
						"attached_to_name": marzo,
					},
					"name",
				)
				self.assertTrue(archivo_name)
				archivo_doc = frappe.get_doc("File", archivo_name)
				self.assertEqual(int(archivo_doc.is_private), 1)
				self.assertTrue(archivo_doc.file_name.endswith("_definitivo.xlsx"))
				bytes_guardados = archivo_doc.get_content()
				self.assertEqual(hashlib.sha256(bytes_guardados).hexdigest(), sha)

				hoja = load_workbook(BytesIO(bytes_guardados))[hoja_nombre]
				self.assertEqual(hoja["A1"].value, "LIBRO DE VENTAS")
				self.assertEqual(hoja["B4"].value, NIT_EMPRESA_A)
				self.assertEqual(hoja["H4"].value, "123456")
				self.assertEqual(hoja["B5"].value, self.giro_esperado)
				self.assertEqual(hoja["H3"].value, "Marzo 2025")

				# Mutar DTE en BD: la descarga en Definitivo debe entregar el archivo guardado sin regenerar
				frappe.db.set_value(DOCTYPE_VENTA, dte_ccf, "total_gravada", 999.99, update_modified=False)
				frappe.db.set_value(DOCTYPE_VENTA, dte_fe, "total_gravada", 888.88, update_modified=False)
				nombre_desc, bytes_desc, filas_desc = exportacion_ventas.generar_libro_ventas(
					self.empresa_a, marzo, MODO_DEFINITIVO, libro
				)
				self.assertEqual(nombre_desc, archivo_doc.file_name)
				self.assertEqual(bytes_desc, bytes_guardados)
				self.assertEqual(filas_desc, filas_esp)

				# API whitelisted funciona y configura frappe.response
				self.assertIn(api.exportar_libro_ventas, frappe.whitelisted)
				api.exportar_libro_ventas(self.empresa_a, marzo, MODO_DEFINITIVO, libro)
				self.assertEqual(frappe.response["filename"], archivo_doc.file_name)
				self.assertEqual(frappe.response["filecontent"], bytes_guardados)

		# Usuario de otra empresa no puede descargar el congelado
		frappe.set_user(self.manager_b)
		with self.assertRaises(frappe.PermissionError):
			exportacion_ventas.generar_libro_ventas(
				self.empresa_a, marzo, MODO_DEFINITIVO, LIBRO_CONTRIBUYENTES
			)

	def test_huella_alterada_en_disco_da_error_en_ambos_libros(self):
		"""Mutación que detecta: omitir la comprobación SHA-256 al descargar un libro de ventas congelado."""
		self._ingestar_y_contabilizar(
			construir_ccf_venta_con_percepcion_y_retenciones(10, NIT_EMPRESA_A, fecha="2025-04-05")
		)
		self._ingestar_y_contabilizar(construir_fe_v2(11, NIT_EMPRESA_A, fecha="2025-04-06"))
		abril = f"{self.abbr_a}-2025-04"
		self._cerrar_periodo(abril, "Abril 2025")
		doc = frappe.get_doc(DOCTYPE_PERIODO, abril)

		for libro, url in (
			(LIBRO_CONTRIBUYENTES, doc.libro_ventas_contrib_archivo),
			(LIBRO_CONSUMIDOR, doc.libro_ventas_consumidor_archivo),
		):
			with self.subTest(libro=libro):
				archivo_name = frappe.db.get_value(
					"File",
					{
						"file_url": url,
						"attached_to_doctype": DOCTYPE_PERIODO,
						"attached_to_name": abril,
					},
					"name",
				)
				archivo_doc = frappe.get_doc("File", archivo_name)
				ruta = archivo_doc.get_full_path()
				self.assertTrue(os.path.isfile(ruta))
				with open(ruta, "rb") as f:
					original = f.read()
				try:
					with open(ruta, "wb") as f:
						f.write(b"archivo alterado en disco")
					with self.assertRaises(frappe.ValidationError) as ctx:
						exportacion_ventas.generar_libro_ventas(self.empresa_a, abril, MODO_DEFINITIVO, libro)
					self.assertIn(MENSAJE_HUELLA_CONGELADO, str(ctx.exception))
				finally:
					with open(ruta, "wb") as f:
						f.write(original)

	def test_reabrir_limpia_campos_ventas_protege_files_y_segundo_cierre_no_choca(self):
		"""Mutación que detecta: no limpiar los 6 campos de ventas al reabrir o permitir eliminar los File congelados."""
		self._ingestar_y_contabilizar(
			construir_ccf_venta_con_percepcion_y_retenciones(20, NIT_EMPRESA_A, fecha="2025-05-05")
		)
		mayo = f"{self.abbr_a}-2025-05"
		self._cerrar_periodo(mayo, "Mayo 2025")

		cerrado1 = frappe.get_doc(DOCTYPE_PERIODO, mayo)
		file_contrib_1 = frappe.db.get_value(
			"File",
			{
				"file_url": cerrado1.libro_ventas_contrib_archivo,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": mayo,
			},
			"name",
		)
		file_cons_1 = frappe.db.get_value(
			"File",
			{
				"file_url": cerrado1.libro_ventas_consumidor_archivo,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": mayo,
			},
			"name",
		)

		# Protección on_trash incluso para Administrator
		for nombre_file in (file_contrib_1, file_cons_1):
			with self.assertRaises(frappe.ValidationError) as ctx:
				frappe.delete_doc("File", nombre_file, force=True)
			self.assertIn(
				"El libro de ventas congelado de un período no se puede eliminar.", str(ctx.exception)
			)

		# Reabrir limpia los 6 campos de ventas y conserva los File históricos
		periodo_servicio.cambiar_estado_periodo(mayo, "En revisión", motivo="Ajuste de ventas")
		reabierto = frappe.get_doc(DOCTYPE_PERIODO, mayo)
		self.assertFalse(reabierto.libro_ventas_contrib_archivo)
		self.assertFalse(reabierto.libro_ventas_contrib_sha256)
		self.assertEqual(reabierto.libro_ventas_contrib_filas or 0, 0)
		self.assertFalse(reabierto.libro_ventas_consumidor_archivo)
		self.assertFalse(reabierto.libro_ventas_consumidor_sha256)
		self.assertEqual(reabierto.libro_ventas_consumidor_filas or 0, 0)
		self.assertTrue(frappe.db.exists("File", file_contrib_1))
		self.assertTrue(frappe.db.exists("File", file_cons_1))

		# Segundo cierre crea nuevos File sin chocar
		periodo_servicio.cambiar_estado_periodo(mayo, "Declarado", confirmacion="Mayo 2025")
		registrar_acuse_prueba(
			mayo,
			nombre_archivo=f"acuse_{mayo}_2.pdf",
			titulo_pdf="Acuse F-07 segundo cierre",
			motivo="Se presentó otra vez",
		)
		periodo_servicio.cambiar_estado_periodo(mayo, "Cerrado", confirmacion="Mayo 2025")
		for campo in ("libro_ventas_contrib_archivo", "libro_ventas_consumidor_archivo"):
			cantidad = frappe.db.count(
				"File",
				{
					"attached_to_doctype": DOCTYPE_PERIODO,
					"attached_to_name": mayo,
					"attached_to_field": campo,
				},
			)
			self.assertEqual(cantidad, 2, campo)

	def test_campos_libros_ventas_congelados_no_se_editan_manualmente(self):
		"""Mutación que detecta: omitir la protección de alguno de los 6 campos libro_ventas_* en KontaFlowPeriodo."""
		junio = periodo_servicio.periodo_de(self.empresa_a, 2025, 6)["name"]
		for campo, valor in (
			("libro_ventas_contrib_archivo", "/private/files/falso1.xlsx"),
			("libro_ventas_contrib_sha256", "a" * 64),
			("libro_ventas_contrib_filas", 3),
			("libro_ventas_consumidor_archivo", "/private/files/falso2.xlsx"),
			("libro_ventas_consumidor_sha256", "b" * 64),
			("libro_ventas_consumidor_filas", 2),
		):
			with self.subTest(campo=campo):
				doc = frappe.get_doc(DOCTYPE_PERIODO, junio)
				setattr(doc, campo, valor)
				with self.assertRaises(frappe.ValidationError) as ctx:
					doc.save()
				self.assertIn(
					"No puede modificar manualmente los libros de ventas congelados del período.",
					str(ctx.exception),
				)

	def test_fallo_al_guardar_segundo_libro_ventas_es_atomico_sin_huerfanos(self):
		"""Mutación que detecta: dejar File huérfanos (en BD o disco) o el período cerrado si falla el tercer archivo."""
		self._ingestar_y_contabilizar(
			construir_ccf_venta_con_percepcion_y_retenciones(30, NIT_EMPRESA_A, fecha="2025-07-05")
		)
		self._ingestar_y_contabilizar(construir_fe_v2(31, NIT_EMPRESA_A, fecha="2025-07-06"))
		julio = f"{self.abbr_a}-2025-07"
		indicar_remanente_cero(julio)
		periodo_servicio.cambiar_estado_periodo(julio, "En revisión")
		periodo_servicio.cambiar_estado_periodo(julio, "Declarado", confirmacion="Julio 2025")
		registrar_acuse_prueba(julio)
		# El acuse y los anexos del F-07 ya estaban guardados al presentar: el fallo al cerrar no los toca.
		archivos_presentados = set(self._archivos_del_periodo(julio))

		rutas_creadas: list[str] = []
		insert_original = FileDoc.insert

		def insert_fallando_en_consumidor(self_file, *args, **kwargs):
			if (
				self_file.attached_to_doctype == DOCTYPE_PERIODO
				and self_file.attached_to_name == julio
				and self_file.attached_to_field == "libro_ventas_consumidor_archivo"
			):
				raise RuntimeError("Fallo simulado al guardar el segundo libro de ventas")
			resultado = insert_original(self_file, *args, **kwargs)
			if self_file.attached_to_doctype == DOCTYPE_PERIODO and self_file.attached_to_name == julio:
				rutas_creadas.append(self_file.get_full_path())
			return resultado

		with (
			patch.object(FileDoc, "insert", insert_fallando_en_consumidor),
			self.assertRaisesRegex(RuntimeError, "Fallo simulado al guardar el segundo libro de ventas"),
		):
			periodo_servicio.cambiar_estado_periodo(julio, "Cerrado", confirmacion="Julio 2025")

		# Se habían insertado 2 archivos previos (compras y ventas contribuyentes)
		self.assertEqual(len(rutas_creadas), 2)
		# Ninguno debe quedar en disco
		for ruta in rutas_creadas:
			self.assertFalse(os.path.exists(ruta), f"Quedó archivo huérfano en disco: {ruta}")

		# Ningún File debe quedar en BD para este período (salvo los del F-07 presentado)
		archivos_bd = self._archivos_del_periodo(julio)
		self.assertEqual(set(archivos_bd), archivos_presentados)

		# El período no quedó cerrado ni con campos de libros llenos
		doc = frappe.get_doc(DOCTYPE_PERIODO, julio)
		self.assertEqual(doc.estado, "Declarado")
		self.assertFalse(doc.libro_compras_archivo)
		self.assertFalse(doc.libro_ventas_contrib_archivo)
		self.assertFalse(doc.libro_ventas_consumidor_archivo)

	def test_exportar_en_borrador_en_periodo_abierto_funciona(self):
		"""Mutación que detecta: impedir exportar en modo Borrador cuando el período sigue Abierto."""
		ingesta_venta.ingestar_dte_venta(
			self.empresa_a,
			construir_fe_v2(40, NIT_EMPRESA_A, fecha="2025-08-05"),
		)
		agosto = f"{self.abbr_a}-2025-08"
		nombre, contenido, filas = exportacion_ventas.generar_libro_ventas(
			self.empresa_a, agosto, MODO_BORRADOR, LIBRO_CONSUMIDOR
		)
		self.assertTrue(nombre.endswith("_borradores.xlsx"))
		self.assertEqual(filas, 1)
		hoja = load_workbook(BytesIO(contenido))["VentasConsumidor"]
		self.assertIn("BORRADOR", hoja["A1"].value)

	def test_periodo_cerrado_en_modo_borrador_genera_al_vuelo_sin_tocar_congelados(self):
		"""Mutación que detecta: devolver el archivo congelado al pedir modo Borrador en período cerrado, alterar sus campos o crear un File nuevo."""
		self._ingestar_y_contabilizar(
			construir_ccf_venta_con_percepcion_y_retenciones(50, NIT_EMPRESA_A, fecha="2025-09-05")
		)
		self._ingestar_y_contabilizar(construir_fe_v2(51, NIT_EMPRESA_A, fecha="2025-09-06"))
		septiembre = f"{self.abbr_a}-2025-09"
		self._cerrar_periodo(septiembre, "Septiembre 2025")

		doc_antes = frappe.get_doc(DOCTYPE_PERIODO, septiembre)
		congelados_antes = (
			doc_antes.libro_ventas_contrib_archivo,
			doc_antes.libro_ventas_contrib_sha256,
			doc_antes.libro_ventas_contrib_filas,
			doc_antes.libro_ventas_consumidor_archivo,
			doc_antes.libro_ventas_consumidor_sha256,
			doc_antes.libro_ventas_consumidor_filas,
		)
		files_antes = sorted(
			frappe.get_all(
				"File",
				filters={"attached_to_doctype": DOCTYPE_PERIODO, "attached_to_name": septiembre},
				pluck="name",
			)
		)

		for libro, hoja_nombre in (
			(LIBRO_CONTRIBUYENTES, "VentasContribuyentes"),
			(LIBRO_CONSUMIDOR, "VentasConsumidor"),
		):
			with self.subTest(libro=libro):
				nombre, contenido, filas = exportacion_ventas.generar_libro_ventas(
					self.empresa_a, septiembre, MODO_BORRADOR, libro
				)
				self.assertTrue(nombre.endswith("_borradores.xlsx"))
				self.assertEqual(filas, 1)
				hoja = load_workbook(BytesIO(contenido))[hoja_nombre]
				self.assertEqual(
					hoja["A1"].value,
					"LIBRO DE VENTAS — BORRADOR (incluye DTE sin contabilizar; no válido para declarar)",
				)

		doc_despues = frappe.get_doc(DOCTYPE_PERIODO, septiembre)
		congelados_despues = (
			doc_despues.libro_ventas_contrib_archivo,
			doc_despues.libro_ventas_contrib_sha256,
			doc_despues.libro_ventas_contrib_filas,
			doc_despues.libro_ventas_consumidor_archivo,
			doc_despues.libro_ventas_consumidor_sha256,
			doc_despues.libro_ventas_consumidor_filas,
		)
		files_despues = sorted(
			frappe.get_all(
				"File",
				filters={"attached_to_doctype": DOCTYPE_PERIODO, "attached_to_name": septiembre},
				pluck="name",
			)
		)
		self.assertEqual(congelados_despues, congelados_antes)
		self.assertEqual(files_despues, files_antes)

	def test_periodo_cerrado_sin_libro_ventas_congelado_vs_solo_huella_vacia(self):
		"""Mutación que detecta: lanzar MENSAJE_HUELLA_CONGELADO cuando archivo y huella faltan juntos (cierre previo) o confundirlo con falta de huella sola."""
		self._ingestar_y_contabilizar(
			construir_ccf_venta_con_percepcion_y_retenciones(60, NIT_EMPRESA_A, fecha="2025-10-05")
		)
		self._ingestar_y_contabilizar(construir_fe_v2(61, NIT_EMPRESA_A, fecha="2025-10-06"))
		octubre = f"{self.abbr_a}-2025-10"
		self._cerrar_periodo(octubre, "Octubre 2025")

		# Simula un período cerrado antes de esta versión: archivo y huella vacíos a la vez
		frappe.db.set_value(
			DOCTYPE_PERIODO,
			octubre,
			{
				"libro_ventas_contrib_archivo": None,
				"libro_ventas_contrib_sha256": None,
			},
			update_modified=False,
		)
		with self.assertRaises(frappe.ValidationError) as ctx_sin_congelado:
			exportacion_ventas.generar_libro_ventas(
				self.empresa_a, octubre, MODO_DEFINITIVO, LIBRO_CONTRIBUYENTES
			)
		self.assertIn(MENSAJE_SIN_LIBRO_VENTAS_CONGELADO, str(ctx_sin_congelado.exception))
		self.assertNotIn(MENSAJE_HUELLA_CONGELADO, str(ctx_sin_congelado.exception))

		# Si solo se vacía la huella (con archivo presente), sigue siendo error de integridad
		frappe.db.set_value(
			DOCTYPE_PERIODO,
			octubre,
			"libro_ventas_consumidor_sha256",
			None,
			update_modified=False,
		)
		with self.assertRaises(frappe.ValidationError) as ctx_huella:
			exportacion_ventas.generar_libro_ventas(
				self.empresa_a, octubre, MODO_DEFINITIVO, LIBRO_CONSUMIDOR
			)
		self.assertIn(MENSAJE_HUELLA_CONGELADO, str(ctx_huella.exception))

	def _archivos_del_periodo(self, periodo: str) -> list[str]:
		return frappe.get_all(
			"File",
			filters={"attached_to_doctype": DOCTYPE_PERIODO, "attached_to_name": periodo},
			pluck="name",
			limit_page_length=0,
		)

	def test_fallo_al_guardar_periodo_tras_tres_files_no_deja_huerfanos_ni_cierra(self):
		"""Mutación que detecta: dejar alguno de los 3 File en BD o en disco, o el período cerrado, si falla doc.save() tras insertarlos."""
		self._ingestar_y_contabilizar(
			construir_ccf_venta_con_percepcion_y_retenciones(70, NIT_EMPRESA_A, fecha="2025-11-05")
		)
		self._ingestar_y_contabilizar(construir_fe_v2(71, NIT_EMPRESA_A, fecha="2025-11-06"))
		noviembre = f"{self.abbr_a}-2025-11"
		indicar_remanente_cero(noviembre)
		periodo_servicio.cambiar_estado_periodo(noviembre, "En revisión")
		periodo_servicio.cambiar_estado_periodo(noviembre, "Declarado", confirmacion="Noviembre 2025")
		registrar_acuse_prueba(noviembre)
		# El acuse y los anexos del F-07 ya estaban guardados al presentar: el fallo al cerrar no los toca.
		archivos_presentados = set(self._archivos_del_periodo(noviembre))

		rutas_creadas: list[str] = []
		insert_original = FileDoc.insert
		save_original = KontaFlowPeriodo.save
		fallo_lanzado = [False]

		def observar_insert(self_file, *args, **kwargs):
			resultado = insert_original(self_file, *args, **kwargs)
			if self_file.attached_to_doctype == DOCTYPE_PERIODO and self_file.attached_to_name == noviembre:
				rutas_creadas.append(self_file.get_full_path())
			return resultado

		def save_fallando_una_vez(self_doc, *args, **kwargs):
			if self_doc.name == noviembre and self_doc.estado == "Cerrado" and not fallo_lanzado[0]:
				fallo_lanzado[0] = True
				raise RuntimeError("Fallo simulado al guardar el período tras insertar los 3 File")
			return save_original(self_doc, *args, **kwargs)

		with (
			patch.object(FileDoc, "insert", observar_insert),
			patch.object(KontaFlowPeriodo, "save", save_fallando_una_vez),
			self.assertRaisesRegex(
				RuntimeError, "Fallo simulado al guardar el período tras insertar los 3 File"
			),
		):
			periodo_servicio.cambiar_estado_periodo(noviembre, "Cerrado", confirmacion="Noviembre 2025")

		# Los tres libros: cerrar ya no genera anexos (KF-14.3 §7)
		self.assertEqual(len(rutas_creadas), 3)
		for ruta in rutas_creadas:
			self.assertFalse(os.path.exists(ruta), f"Quedó archivo huérfano en disco: {ruta}")

		archivos_bd = self._archivos_del_periodo(noviembre)
		self.assertEqual(set(archivos_bd), archivos_presentados)

		doc = frappe.get_doc(DOCTYPE_PERIODO, noviembre)
		self.assertEqual(doc.estado, "Declarado")
		self.assertFalse(doc.libro_compras_archivo)
		self.assertFalse(doc.libro_compras_sha256)
		self.assertFalse(doc.libro_ventas_contrib_archivo)
		self.assertFalse(doc.libro_ventas_contrib_sha256)
		self.assertFalse(doc.libro_ventas_consumidor_archivo)
		self.assertFalse(doc.libro_ventas_consumidor_sha256)

	def test_reapertura_anota_en_bitacora_los_dos_libros_de_ventas_con_huella(self):
		"""Mutación que detecta: omitir los libros de ventas o sus huellas SHA-256 en la bitácora al reabrir un período cerrado."""
		self._ingestar_y_contabilizar(
			construir_ccf_venta_con_percepcion_y_retenciones(80, NIT_EMPRESA_A, fecha="2025-12-05")
		)
		self._ingestar_y_contabilizar(construir_fe_v2(81, NIT_EMPRESA_A, fecha="2025-12-06"))
		diciembre = f"{self.abbr_a}-2025-12"
		self._cerrar_periodo(diciembre, "Diciembre 2025")

		cerrado = frappe.get_doc(DOCTYPE_PERIODO, diciembre)
		file_compras = frappe.db.get_value(
			"File",
			{
				"file_url": cerrado.libro_compras_archivo,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": diciembre,
			},
			"file_name",
		)
		file_contrib = frappe.db.get_value(
			"File",
			{
				"file_url": cerrado.libro_ventas_contrib_archivo,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": diciembre,
			},
			"file_name",
		)
		file_cons = frappe.db.get_value(
			"File",
			{
				"file_url": cerrado.libro_ventas_consumidor_archivo,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": diciembre,
			},
			"file_name",
		)
		file_acuse = frappe.db.get_value(
			"File",
			{
				"file_url": cerrado.acuse_f07,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": diciembre,
			},
			"file_name",
		)
		sha_compras = cerrado.libro_compras_sha256
		sha_contrib = cerrado.libro_ventas_contrib_sha256
		sha_cons = cerrado.libro_ventas_consumidor_sha256
		sha_anexo1 = cerrado.anexo1_sha256
		sha_anexo2 = cerrado.anexo2_sha256
		sha_acuse = cerrado.acuse_f07_sha256

		periodo_servicio.cambiar_estado_periodo(diciembre, "En revisión", motivo="Corrección de ventas")
		reabierto = frappe.get_doc(DOCTYPE_PERIODO, diciembre)
		self.assertEqual(reabierto.anexo1_sha256, sha_anexo1)
		self.assertEqual(reabierto.anexo2_sha256, sha_anexo2)
		self.assertEqual(reabierto.anexo1_archivo, cerrado.anexo1_archivo)
		self.assertEqual(reabierto.anexo2_archivo, cerrado.anexo2_archivo)
		self.assertEqual(
			reabierto.bitacora[-1].motivo,
			f"Corrección de ventas"
			f" · Libro congelado anterior: {file_compras} (SHA-256 {sha_compras[:12]})"
			f" · Libro de ventas a contribuyentes anterior: {file_contrib} (SHA-256 {sha_contrib[:12]})"
			f" · Libro de ventas a consumidor final anterior: {file_cons} (SHA-256 {sha_cons[:12]})"
			" · Se conserva el F-07 presentado, versión 1 (Original): "
			f"acuse {file_acuse} (SHA-256 {sha_acuse[:12]})",
		)
