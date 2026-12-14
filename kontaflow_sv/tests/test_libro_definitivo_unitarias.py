"""Pruebas unitarias puras (sin MariaDB) para KF-04.4.1: verificación, confirmación, encabezados y Excel Q-T."""

from __future__ import annotations

import unittest
from copy import copy
from decimal import Decimal
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from kontaflow_sv.libro_compras.consulta import MODO_BORRADOR, MODO_DEFINITIVO
from kontaflow_sv.libro_compras.exportacion import (
	_crear_xlsx,
	_nombre_archivo,
	encabezado_libro_compras,
	sufijo_archivo_libro,
)
from kontaflow_sv.libro_compras.vista_previa import resumen_dte_libro
from kontaflow_sv.periodo.reglas import (
	ESTADO_ABIERTO,
	ESTADO_CERRADO,
	ESTADO_DECLARADO,
	ESTADO_EN_REVISION,
	confirmacion_coincide,
	es_nombre_libro_congelado,
	evaluar_verificacion_periodo,
	serializar_resumen_verificacion,
)

D = Decimal
RAIZ_APP = Path(__file__).resolve().parents[1]


class TestVerificacionPeriodoReglas(unittest.TestCase):
	def test_otro_estado_devuelve_listas_vacias(self):
		"""Mutación que detecta: evaluar bloqueos o avisos al pasar a Abierto o En revisión."""
		for estado in (ESTADO_ABIERTO, ESTADO_EN_REVISION):
			with self.subTest(estado=estado):
				bloqueos, avisos = evaluar_verificacion_periodo(
					estado,
					recibidos=2,
					contabilizados_sin_clasificar=1,
					contabilizados_sin_factura_valida=1,
					fuera_de_periodo=1,
					descartados=1,
					cantidad_dte_libro=0,
				)
				self.assertEqual(bloqueos, [])
				self.assertEqual(avisos, [])

	def test_bloqueo_sin_contabilizar_singular_y_plural_declarar_y_cerrar(self):
		"""Mutación que detecta: omitir el bloqueo de DTE sin contabilizar, incluir estados con 0 o mezclar verbo."""
		bloqueos_decl_1, _ = evaluar_verificacion_periodo(
			ESTADO_DECLARADO,
			recibidos=1,
			cantidad_dte_libro=1,
		)
		self.assertEqual(
			bloqueos_decl_1,
			[
				"Hay 1 DTE sin contabilizar en el período (1 recibido). "
				"Contabilícelo o descártelo antes de declarar el período."
			],
		)

		bloqueos_cerr_1, _ = evaluar_verificacion_periodo(
			ESTADO_CERRADO,
			aprobados=1,
			cantidad_dte_libro=1,
		)
		self.assertEqual(
			bloqueos_cerr_1,
			[
				"Hay 1 DTE sin contabilizar en el período (1 aprobado). "
				"Contabilícelo o descártelo antes de cerrar el período."
			],
		)

		bloqueos_decl_varios, _ = evaluar_verificacion_periodo(
			ESTADO_DECLARADO,
			recibidos=2,
			en_revision=1,
			aprobados=3,
			cantidad_dte_libro=1,
		)
		self.assertEqual(
			bloqueos_decl_varios,
			[
				"Hay 6 DTE sin contabilizar en el período (2 recibidos, 1 en revisión, 3 aprobados). "
				"Contabilícelos o descártelos antes de declarar el período."
			],
		)

		bloqueos_cerr_parcial, _ = evaluar_verificacion_periodo(
			ESTADO_CERRADO,
			en_revision=2,
			cantidad_dte_libro=1,
		)
		self.assertEqual(
			bloqueos_cerr_parcial,
			[
				"Hay 2 DTE sin contabilizar en el período (2 en revisión). "
				"Contabilícelos o descártelos antes de cerrar el período."
			],
		)

	def test_bloqueo_contabilizados_sin_clasificar_singular_y_plural(self):
		"""Mutación que detecta: omitir el bloqueo de contabilizados sin clasificar para los anexos."""
		b_decl_1, _ = evaluar_verificacion_periodo(
			ESTADO_DECLARADO,
			contabilizados_sin_clasificar=1,
			cantidad_dte_libro=1,
		)
		self.assertEqual(
			b_decl_1,
			[
				"Hay 1 DTE contabilizado sin clasificar para los anexos. "
				"Clasifíquelo antes de declarar el período."
			],
		)

		b_cerr_3, _ = evaluar_verificacion_periodo(
			ESTADO_CERRADO,
			contabilizados_sin_clasificar=3,
			cantidad_dte_libro=3,
		)
		self.assertEqual(
			b_cerr_3,
			[
				"Hay 3 DTE contabilizados sin clasificar para los anexos. "
				"Clasifíquelos antes de cerrar el período."
			],
		)

	def test_bloqueo_contabilizados_sin_factura_valida_singular_y_plural(self):
		"""Mutación que detecta: omitir el bloqueo de coherencia con Purchase Invoice docstatus=1."""
		b_decl_1, _ = evaluar_verificacion_periodo(
			ESTADO_DECLARADO,
			contabilizados_sin_factura_valida=1,
			cantidad_dte_libro=1,
		)
		self.assertEqual(
			b_decl_1,
			[
				"Hay 1 DTE contabilizado sin factura de compra validada; "
				"revíselo antes de declarar el período."
			],
		)

		b_cerr_2, _ = evaluar_verificacion_periodo(
			ESTADO_CERRADO,
			contabilizados_sin_factura_valida=2,
			cantidad_dte_libro=2,
		)
		self.assertEqual(
			b_cerr_2,
			[
				"Hay 2 DTE contabilizados sin factura de compra validada; "
				"revíselos antes de cerrar el período."
			],
		)

	def test_bloqueo_cuadre_solo_al_cerrar(self):
		"""Mutación que detecta: omitir el bloqueo de cuadre al cerrar o aplicarlo indebidamente al declarar."""
		b_decl, _ = evaluar_verificacion_periodo(
			ESTADO_DECLARADO,
			cantidad_dte_libro=2,
			iva_credito_libro=D("26.00"),
			cantidad_dte_periodo=3,
			iva_credito_periodo=D("39.00"),
		)
		self.assertEqual(b_decl, [])

		b_cerr, _ = evaluar_verificacion_periodo(
			ESTADO_CERRADO,
			cantidad_dte_libro=2,
			iva_credito_libro=D("26.00"),
			cantidad_dte_periodo=3,
			iva_credito_periodo=D("39.00"),
		)
		self.assertEqual(
			b_cerr,
			[
				"El libro de compras (2 DTE, IVA 26.00) no coincide con los totales del período "
				"(3 DTE, IVA 39.00). No se puede cerrar."
			],
		)

	def test_sin_bloqueos_y_avisos_completos(self):
		"""Mutación que detecta: emitir bloqueos cuando todo cuadra o omitir alguno de los tres avisos."""
		bloqueos, avisos = evaluar_verificacion_periodo(
			ESTADO_CERRADO,
			fuera_de_periodo=2,
			descartados=1,
			cantidad_dte_libro=0,
			iva_credito_libro=D("0.00"),
			cantidad_dte_periodo=0,
			iva_credito_periodo=D("0.00"),
		)
		self.assertEqual(bloqueos, [])
		self.assertEqual(
			avisos,
			[
				"2 DTE fuera de período",
				"1 DTE descartado no aparece en el libro",
				"El libro de compras del período está vacío",
			],
		)

		bloqueos_ok, avisos_plural = evaluar_verificacion_periodo(
			ESTADO_DECLARADO,
			descartados=3,
			cantidad_dte_libro=4,
		)
		self.assertEqual(bloqueos_ok, [])
		self.assertEqual(avisos_plural, ["3 DTE descartados no aparecen en el libro"])


class TestConfirmacionYNombreCongelado(unittest.TestCase):
	def test_confirmacion_coincide_sin_distinguir_mayusculas_ni_espacios(self):
		"""Mutación que detecta: exigir coincidencia sensible a mayúsculas/espacios o aceptar texto distinto."""
		self.assertTrue(confirmacion_coincide("Diciembre 2026", "Diciembre 2026"))
		self.assertTrue(confirmacion_coincide("  diciembre 2026  ", "Diciembre 2026"))
		self.assertTrue(confirmacion_coincide("DICIEMBRE 2026", "Diciembre 2026"))
		self.assertFalse(confirmacion_coincide("Noviembre 2026", "Diciembre 2026"))
		self.assertFalse(confirmacion_coincide("", "Diciembre 2026"))
		self.assertFalse(confirmacion_coincide("   ", "Diciembre 2026"))
		self.assertFalse(confirmacion_coincide(None, "Diciembre 2026"))

	def test_es_nombre_libro_congelado(self):
		"""Mutación que detecta: no reconocer _definitivo.xlsx con o sin sufijo de Frappe, o bloquear borradores."""
		self.assertTrue(es_nombre_libro_congelado("EMP_Libro de compras_2025-03_definitivo.xlsx"))
		self.assertTrue(es_nombre_libro_congelado("EMP_Libro de compras_2025-03_definitivo1a2b3c.xlsx"))
		self.assertFalse(es_nombre_libro_congelado("EMP_Libro de compras_2025-03_borradores.xlsx"))
		self.assertFalse(es_nombre_libro_congelado("EMP_Libro de compras_2025-03_preliminar.xlsx"))
		self.assertFalse(es_nombre_libro_congelado(""))
		self.assertFalse(es_nombre_libro_congelado(None))


class TestEncabezadoNombreYExcelPuro(unittest.TestCase):
	def test_encabezado_y_nombre_archivo_por_modo_y_estado(self):
		"""Mutación que detecta: devolver encabezado A1 o sufijo de archivo incorrectos según modo/estado."""
		self.assertEqual(
			encabezado_libro_compras(MODO_BORRADOR, ESTADO_ABIERTO),
			"LIBRO DE COMPRAS — BORRADOR (incluye DTE sin contabilizar; no válido para declarar)",
		)
		self.assertEqual(
			encabezado_libro_compras(MODO_DEFINITIVO, ESTADO_EN_REVISION),
			"LIBRO DE COMPRAS — PRELIMINAR (período «En revisión»; puede cambiar hasta el cierre)",
		)
		self.assertEqual(
			encabezado_libro_compras(MODO_DEFINITIVO, ESTADO_DECLARADO, congelado=True),
			"LIBRO DE COMPRAS",
		)
		self.assertEqual(
			encabezado_libro_compras(MODO_DEFINITIVO, ESTADO_CERRADO),
			"LIBRO DE COMPRAS",
		)

		self.assertEqual(sufijo_archivo_libro(MODO_BORRADOR, ESTADO_ABIERTO), "borradores")
		self.assertEqual(sufijo_archivo_libro(MODO_DEFINITIVO, ESTADO_EN_REVISION), "preliminar")
		self.assertEqual(sufijo_archivo_libro(MODO_DEFINITIVO, ESTADO_DECLARADO), "preliminar")
		self.assertEqual(
			sufijo_archivo_libro(MODO_DEFINITIVO, ESTADO_DECLARADO, congelado=True), "definitivo"
		)
		self.assertEqual(sufijo_archivo_libro(MODO_DEFINITIVO, ESTADO_CERRADO), "definitivo")

		self.assertEqual(
			_nombre_archivo("Mi Empresa", "2026-09", MODO_BORRADOR, ESTADO_ABIERTO),
			"Mi Empresa_Libro de compras_2026-09_borradores.xlsx",
		)
		self.assertEqual(
			_nombre_archivo("Mi Empresa", "2026-09", MODO_DEFINITIVO, ESTADO_EN_REVISION),
			"Mi Empresa_Libro de compras_2026-09_preliminar.xlsx",
		)
		self.assertEqual(
			_nombre_archivo("Mi Empresa", "2026-09", MODO_DEFINITIVO, ESTADO_DECLARADO, congelado=True),
			"Mi Empresa_Libro de compras_2026-09_definitivo.xlsx",
		)

	def test_excel_agrega_columnas_af_a_ai_con_estilo_ae_y_sin_totales(self):
		"""Mutación que detecta: omitir encabezados/estilos de AF-AI, escribir texto en lugar de int o sumarlos en totales."""
		filas = [
			{
				"codigo_generacion": "UUID-1",
				"total_gravada": D("100.00"),
				"iva": D("13.00"),
				"clasif_tipo_operacion": 1,
				"clasif_clasificacion": 2,
				"clasif_sector": 2,
				"clasif_tipo_costo_gasto": 2,
			},
			{
				"codigo_generacion": "UUID-2",
				"total_gravada": D("50.00"),
				"iva": D("6.50"),
				"clasif_tipo_operacion": None,
				"clasif_clasificacion": None,
				"clasif_sector": None,
				"clasif_tipo_costo_gasto": None,
			},
		]
		contenido = _crear_xlsx({"A1": "LIBRO DE COMPRAS"}, filas)
		hoja = load_workbook(BytesIO(contenido))["LibroCompras"]
		self.assertEqual(hoja.max_column, 35)
		self.assertEqual(hoja["A1"].value, "LIBRO DE COMPRAS")

		fila_titulo = 7 if hoja["AE7"].value is not None else 6
		esperados_enc = {
			"AF": "Tipo de operación (Q)",
			"AG": "Clasificación (R)",
			"AH": "Sector (S)",
			"AI": "Tipo de costo o gasto (T)",
		}
		for letra, titulo in esperados_enc.items():
			self.assertEqual(hoja[f"{letra}{fila_titulo}"].value, titulo)
			self.assertEqual(hoja.column_dimensions[letra].width, hoja.column_dimensions["AE"].width)
			for fila_num in (6, 7, 8):
				celda = hoja[f"{letra}{fila_num}"]
				modelo = hoja[f"AE{fila_num}"]
				self.assertEqual(copy(celda.font), copy(modelo.font), f"{letra}{fila_num}.font")
				self.assertEqual(copy(celda.fill), copy(modelo.fill), f"{letra}{fila_num}.fill")
				self.assertEqual(copy(celda.border), copy(modelo.border), f"{letra}{fila_num}.border")
				self.assertEqual(
					copy(celda.alignment), copy(modelo.alignment), f"{letra}{fila_num}.alignment"
				)

		# Fila 8 clasificada: enteros
		self.assertEqual((hoja["AF8"].value, hoja["AF8"].data_type), (1, "n"))
		self.assertEqual((hoja["AG8"].value, hoja["AG8"].data_type), (2, "n"))
		self.assertEqual((hoja["AH8"].value, hoja["AH8"].data_type), (2, "n"))
		self.assertEqual((hoja["AI8"].value, hoja["AI8"].data_type), (2, "n"))
		# Fila 9 sin clasificar: vacía
		for letra in ("AF", "AG", "AH", "AI"):
			self.assertIsNone(hoja[f"{letra}9"].value)
			# Fila total (10) y fila control (11): vacías
			self.assertIsNone(hoja[f"{letra}10"].value)
			self.assertIsNone(hoja[f"{letra}11"].value)

	def test_excel_con_cero_filas_no_genera_rangos_invalidos(self):
		"""Mutación que detecta: fallar o generar fórmulas/rangos C8:C7 al congelar un período vacío."""
		contenido = _crear_xlsx({"A1": "LIBRO DE COMPRAS"}, [])
		hoja = load_workbook(BytesIO(contenido))["LibroCompras"]
		self.assertEqual(hoja["A1"].value, "LIBRO DE COMPRAS")
		self.assertEqual(hoja["J8"].value, 0)
		self.assertEqual(hoja["J9"].value, 0)
		self.assertEqual(
			[str(fmt.sqref) for fmt in hoja.conditional_formatting],
			["G8:Q8", "Y8:AB8"],
		)

	def test_resumen_dte_libro_aplica_signo_y_separa_fse(self):
		"""Mutación que detecta: sumar NC en positivo o mezclar FSE en total_gravado/total_compras."""
		registros = [
			{"name": "D1", "tipo_dte": "03"},
			{"name": "D2", "tipo_dte": "05"},
			{"name": "D3", "tipo_dte": "14"},
		]
		importes = {
			"D1": {
				"total_gravada": D("100.00"),
				"descu_gravada": D("0.00"),
				"total_exenta": D("10.00"),
				"descu_exenta": D("0.00"),
				"total_no_suj": D("0.00"),
				"descu_no_suj": D("0.00"),
				"iva": D("13.00"),
				"sub_total": D("110.00"),
				"retencion_renta": D("0.00"),
				"iva_percibido": D("1.00"),
				"iva_retenido": D("0.00"),
			},
			"D2": {
				"total_gravada": D("20.00"),
				"descu_gravada": D("0.00"),
				"total_exenta": D("0.00"),
				"descu_exenta": D("0.00"),
				"total_no_suj": D("0.00"),
				"descu_no_suj": D("0.00"),
				"iva": D("2.60"),
				"sub_total": D("20.00"),
				"retencion_renta": D("0.00"),
				"iva_percibido": D("0.00"),
				"iva_retenido": D("0.50"),
			},
			"D3": {
				"total_gravada": D("0.00"),
				"descu_gravada": D("0.00"),
				"total_exenta": D("0.00"),
				"descu_exenta": D("0.00"),
				"total_no_suj": D("0.00"),
				"descu_no_suj": D("0.00"),
				"iva": D("0.00"),
				"sub_total": D("50.00"),
				"retencion_renta": D("5.00"),
				"iva_percibido": D("0.00"),
				"iva_retenido": D("0.00"),
			},
		}
		res = resumen_dte_libro(registros, importes)
		self.assertEqual(res["cantidad_dte"], 3)
		self.assertEqual(res["por_tipo"], {"03": 1, "05": 1, "14": 1})
		self.assertEqual(res["total_gravado"], D("80.00"))
		self.assertEqual(res["total_exento"], D("10.00"))
		self.assertEqual(res["total_no_sujeto"], D("0.00"))
		self.assertEqual(res["iva_credito"], D("10.40"))
		self.assertEqual(res["compras_sujetos_excluidos"], D("50.00"))
		self.assertEqual(res["iva_percibido"], D("1.00"))
		self.assertEqual(res["iva_retenido"], D("-0.50"))
		self.assertEqual(res["total_compras"], D("100.40"))


class TestInterfazYSerializacionKF0442(unittest.TestCase):
	"""Pruebas unitarias y estructurales de KF-04.4.2 (serialización API y contrato JS)."""

	def test_serializar_resumen_verificacion_convierte_importes_a_texto_y_respeta_vacio(self):
		"""Mutación que detecta: devolver float en api.verificar_periodo o no devolver {} con resumen vacío."""
		self.assertEqual(serializar_resumen_verificacion({}), {})

		resumen = {
			"cantidad_dte": 2,
			"por_tipo": {"03": 1, "14": 1},
			"total_gravado": D("100"),
			"total_exento": D("0"),
			"total_no_sujeto": D("0.00"),
			"iva_credito": D("13"),
			"compras_sujetos_excluidos": D("50.5"),
			"iva_percibido": D("0.00"),
			"iva_retenido": D("-0.5"),
			"total_compras": D("113.00"),
		}
		salida = serializar_resumen_verificacion(resumen)
		self.assertEqual(salida["cantidad_dte"], 2)
		self.assertIsInstance(salida["cantidad_dte"], int)
		self.assertEqual(salida["por_tipo"], {"03": 1, "14": 1})
		esperados = {
			"total_gravado": "100.00",
			"total_exento": "0.00",
			"total_no_sujeto": "0.00",
			"iva_credito": "13.00",
			"compras_sujetos_excluidos": "50.50",
			"iva_percibido": "0.00",
			"iva_retenido": "-0.50",
			"total_compras": "113.00",
		}
		for clave, esperado in esperados.items():
			self.assertIsInstance(salida[clave], str, f"{clave} debe serializarse como str, no float")
			self.assertNotIsInstance(salida[clave], float)
			self.assertEqual(salida[clave], esperado)

	def test_libro_compras_js_en_app_include_js_y_reporte_usa_funcion_compartida(self):
		"""Mutación que detecta: omitir libro_compras.js en app_include_js o dejar que el reporte haga fetch directo."""
		hooks: dict = {}
		exec((RAIZ_APP / "hooks.py").read_text(encoding="utf-8"), hooks)
		incluidos = hooks["app_include_js"]
		self.assertIn("/assets/kontaflow_sv/js/libro_compras.js", incluidos)

		compartido = (RAIZ_APP / "public" / "js" / "libro_compras.js").read_text(encoding="utf-8")
		self.assertIn("kontaflow.descargar_libro_compras", compartido)
		self.assertIn("X-Frappe-CSRF-Token", compartido)
		self.assertIn("Content-Disposition", compartido)
		self.assertIn("kontaflow.mostrar_mensajes_servidor", compartido)
		self.assertIn("403", compartido)

		reporte_js = (
			RAIZ_APP
			/ "kontaflow_sv"
			/ "report"
			/ "vista_previa_del_libro_de_compras"
			/ "vista_previa_del_libro_de_compras.js"
		).read_text(encoding="utf-8")
		self.assertIn("kontaflow.descargar_libro_compras(", reporte_js)
		self.assertNotIn("fetch(", reporte_js)

	def test_formulario_periodo_no_llama_ejecutar_transicion_para_declarado_ni_cerrado(self):
		"""Mutación que detecta: llamar ejecutar_transicion directo al declarar/cerrar o quitar el estado bloquea del checklist."""
		form_js = (
			RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_periodo" / "kontaflow_periodo.js"
		).read_text(encoding="utf-8")
		self.assertNotIn('ejecutar_transicion(frm, "Declarado"', form_js)
		self.assertNotIn('ejecutar_transicion(frm, "Cerrado"', form_js)
		self.assertIn('abrir_dialogo_verificacion(frm, "Declarado")', form_js)
		self.assertIn('abrir_dialogo_verificacion(frm, "Cerrado")', form_js)
		self.assertIn("kontaflow_sv.api.verificar_periodo", form_js)
		self.assertIn("kontaflow.descargar_libro_compras", form_js)
		self.assertIn('bloquea: "red"', form_js)
		self.assertIn('bloquea: "Bloquea declarar y cerrar"', form_js)
		self.assertIn(
			"Mientras haya puntos en rojo no se puede declarar ni cerrar el período.",
			form_js,
		)
