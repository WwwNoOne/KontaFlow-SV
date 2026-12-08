"""Pruebas unitarias (sin base de datos) del importador de catálogo de cuentas SV."""

from __future__ import annotations

import unittest
from io import BytesIO
from pathlib import Path

import openpyxl

from kontaflow_sv.catalogo_cuentas.nucleo import (
	MENSAJE_ARCHIVO_ILEGIBLE,
	CatalogoInvalido,
	buscar_madre,
	leer_filas_excel,
	normalizar_codigo,
	normalizar_nombre,
	procesar_excel,
)

RUTA_XLS_MINIMO = Path(__file__).resolve().parent / "datos" / "catalogo_minimo.xls"


def _crear_xlsx(filas: list[list[object]]) -> bytes:
	libro = openpyxl.Workbook()
	hoja = libro.active
	for fila in filas:
		hoja.append(fila)
	salida = BytesIO()
	libro.save(salida)
	libro.close()
	return salida.getvalue()


class TestCatalogoCuentasUnitarias(unittest.TestCase):
	def test_lectura_xls_minimo_y_normalizacion(self):
		self.assertTrue(RUTA_XLS_MINIMO.is_file(), f"Falta el archivo de prueba {RUTA_XLS_MINIMO}")
		contenido = RUTA_XLS_MINIMO.read_bytes()

		filas = leer_filas_excel(contenido, "xls")
		self.assertEqual(len(filas), 15)
		# xlrd lee los códigos numéricos como float (1101.0)
		self.assertEqual(filas[2][0], 1101.0)

		resultado = procesar_excel(contenido, "xls", moneda="USD")
		self.assertTrue(resultado.valido, resultado.errores)
		self.assertEqual(resultado.errores, [])

		por_codigo = {c.codigo: c for c in resultado.cuentas}
		self.assertIn("1101", por_codigo)
		self.assertEqual(por_codigo["1101"].madre, "11")
		self.assertEqual(por_codigo["110101"].madre, "1101")
		self.assertEqual(por_codigo["11010301"].madre, "110103")
		# Conserva el dígito 0 en PROVEED0RES y quita solo espacios de los extremos
		self.assertEqual(por_codigo["2101"].nombre, "PROVEED0RES LOCALES")

		# Verifica estructura del árbol compatible con create_charts(..., from_coa_importer=True)
		nodo_activo = resultado.arbol["1 - ACTIVO"]
		self.assertEqual(nodo_activo["account_name"], "ACTIVO")
		self.assertEqual(nodo_activo["account_number"], "1")
		self.assertEqual(nodo_activo["root_type"], "Asset")
		self.assertEqual(nodo_activo["is_group"], 1)
		self.assertEqual(nodo_activo["account_currency"], "USD")
		nodo_caja = nodo_activo["11 - CORRIENTE"]["1101 - EFECTIVO Y EQUIVALENTES"]["110101 - CAJA GENERAL"]
		self.assertEqual(nodo_caja["account_name"], "CAJA GENERAL")
		self.assertEqual(nodo_caja["account_number"], "110101")
		self.assertEqual(nodo_caja["is_group"], 0)
		self.assertEqual(nodo_caja["account_currency"], "USD")
		self.assertNotIn("root_type", nodo_caja)

	def test_codigo_leido_como_numero_float_y_texto_decimal(self):
		self.assertEqual(normalizar_codigo(1101.0), "1101")
		self.assertEqual(normalizar_codigo("1101.0"), "1101")
		self.assertEqual(normalizar_codigo(2105020101.0), "2105020101")
		self.assertEqual(normalizar_nombre("  PROVEED0RES  "), "PROVEED0RES")

		contenido = _crear_xlsx(
			[
				["id_cuenta", "nombre_cuenta"],
				[1.0, "ACTIVO"],
				[11.0, "CORRIENTE"],
				[1101.0, "EFECTIVO"],
			]
		)
		resultado = procesar_excel(contenido, "xlsx")
		self.assertTrue(resultado.valido, resultado.errores)
		self.assertEqual([c.codigo for c in resultado.cuentas], ["1", "11", "1101"])
		self.assertEqual(resultado.cuentas[2].madre, "11")

	def test_jerarquia_formato_a_con_niveles_saltados(self):
		contenido = _crear_xlsx(
			[
				["id_cuenta", "nombre_cuenta"],
				["1", "ACTIVO"],
				["11", "CORRIENTE"],
				["1101", "EFECTIVO Y EQUIVALENTES"],
				["110101", "CAJA GENERAL"],
				["110103", "EFECTIVO EN BANCOS"],
				["11010301", "CUENTA CORRIENTE"],
				["2", "PASIVO"],
				["21", "CORRIENTE"],
				["2105020101", "CUOTAS PATRONALES ISSS"],
			]
		)
		resultado = procesar_excel(contenido, "xlsx")
		self.assertTrue(resultado.valido, resultado.errores)

		por_codigo = {c.codigo: c for c in resultado.cuentas}
		self.assertIsNone(por_codigo["1"].madre)
		self.assertEqual(por_codigo["11"].madre, "1")
		self.assertEqual(por_codigo["1101"].madre, "11")
		self.assertEqual(por_codigo["110101"].madre, "1101")
		self.assertEqual(por_codigo["110103"].madre, "1101")
		self.assertEqual(por_codigo["11010301"].madre, "110103")
		# Nivel saltado: 2105020101 cuelga del prefijo propio más largo existente (21)
		self.assertEqual(por_codigo["2105020101"].madre, "21")
		self.assertEqual(por_codigo["2105020101"].nivel, 3)

	def test_jerarquia_formato_b_con_relleno_de_ceros_y_nombres_repetidos(self):
		contenido = _crear_xlsx(
			[
				["id_cuenta", "nombre_cuenta", "categoria", "nivel", "tipo_nivel", "naturaleza"],
				["1", "ACTIVO", 1, 1, "Elemento", "+"],
				["11", "ACTIVO CORRIENTE", 1, 2, "Rubro", "+"],
				["1100", "EFECTIVO", 1, 3, "Agrupación", "+"],
				["110000", "CAJA", 1, 4, "Cuenta", "+"],
				["11000000", "CAJA GENERAL", 1, 5, "Subcuenta", "+"],
				["1100000000", "CAJA GENERAL", 1, 6, "Subsubcuenta", "+"],
				["11000001", "CAJA CHICA", 1, 5, "Subcuenta", "+"],
				["1100000100", "CAJA CHICA", 1, 6, "Subsubcuenta", "+"],
			]
		)
		resultado = procesar_excel(contenido, "xlsx")
		self.assertTrue(resultado.valido, resultado.errores)
		self.assertEqual(len(resultado.cuentas), 8)

		por_codigo = {c.codigo: c for c in resultado.cuentas}
		self.assertEqual(por_codigo["1100"].madre, "11")
		self.assertEqual(por_codigo["110000"].madre, "1100")
		self.assertEqual(por_codigo["11000000"].madre, "110000")
		self.assertEqual(por_codigo["1100000000"].madre, "11000000")
		self.assertEqual(por_codigo["11000001"].madre, "110000")
		self.assertEqual(por_codigo["1100000100"].madre, "11000001")

		# Dos cuentas con el mismo nombre y distinto código coexisten en el árbol
		nodo_caja = resultado.arbol["1 - ACTIVO"]["11 - ACTIVO CORRIENTE"]["1100 - EFECTIVO"]["110000 - CAJA"]
		nodo_sub = nodo_caja["11000000 - CAJA GENERAL"]
		nodo_subsub = nodo_sub["1100000000 - CAJA GENERAL"]
		self.assertEqual(nodo_sub["is_group"], 1)
		self.assertEqual(nodo_subsub["is_group"], 0)
		self.assertEqual(nodo_sub["account_name"], "CAJA GENERAL")
		self.assertEqual(nodo_subsub["account_name"], "CAJA GENERAL")

	def test_grupo_y_detalle_y_resumen(self):
		contenido = _crear_xlsx(
			[
				["id_cuenta", "nombre_cuenta"],
				["1", "ACTIVO"],
				["11", "CORRIENTE"],
				["1101", "EFECTIVO"],
				["110101", "CAJA GENERAL"],
				["110102", "CAJA CHICA"],
			]
		)
		resultado = procesar_excel(contenido, "xlsx")
		self.assertTrue(resultado.valido, resultado.errores)

		por_codigo = {c.codigo: c for c in resultado.cuentas}
		self.assertTrue(por_codigo["1"].es_grupo)
		self.assertTrue(por_codigo["11"].es_grupo)
		self.assertTrue(por_codigo["1101"].es_grupo)
		self.assertFalse(por_codigo["110101"].es_grupo)
		self.assertFalse(por_codigo["110102"].es_grupo)

		self.assertEqual(resultado.resumen["total_cuentas"], 5)
		self.assertEqual(resultado.resumen["grupos"], 3)
		self.assertEqual(resultado.resumen["detalle"], 2)
		self.assertEqual(resultado.resumen["por_nivel"], {1: 1, 2: 1, 3: 1, 4: 2})
		self.assertEqual(
			resultado.resumen["clases"],
			[{"clase": "1", "nombre": "ACTIVO", "tipo_raiz": "Asset", "total_cuentas": 5}],
		)

	def test_codigo_repetido_falla_solo_por_duplicado(self):
		contenido = _crear_xlsx(
			[
				["id_cuenta", "nombre_cuenta"],
				["1", "ACTIVO"],
				["11", "CORRIENTE"],
				["11", "CORRIENTE DUPLICADA"],
			]
		)
		resultado = procesar_excel(contenido, "xlsx")
		self.assertFalse(resultado.valido)
		self.assertEqual(len(resultado.errores), 1)
		self.assertIn("Fila 4", resultado.errores[0])
		self.assertIn("repetido", resultado.errores[0])
		self.assertEqual(resultado.arbol, {})

	def test_codigo_con_letras_falla_solo_por_digitos(self):
		contenido = _crear_xlsx(
			[
				["id_cuenta", "nombre_cuenta"],
				["1", "ACTIVO"],
				["11A", "CORRIENTE INVALIDA"],
			]
		)
		resultado = procesar_excel(contenido, "xlsx")
		self.assertFalse(resultado.valido)
		self.assertEqual(len(resultado.errores), 1)
		self.assertIn("Fila 3", resultado.errores[0])
		self.assertIn("solo dígitos", resultado.errores[0])

	def test_cuenta_huerfana_falla_solo_por_falta_de_madre(self):
		# 1201 sin 1 ni 12: no existe ningún prefijo propio en el catálogo
		contenido = _crear_xlsx(
			[
				["id_cuenta", "nombre_cuenta"],
				["2", "PASIVO"],
				["1201", "CUENTA HUERFANA"],
			]
		)
		resultado = procesar_excel(contenido, "xlsx")
		self.assertFalse(resultado.valido)
		self.assertEqual(len(resultado.errores), 1)
		self.assertIn("Fila 3", resultado.errores[0])
		self.assertIn("1201", resultado.errores[0])
		self.assertIn("madre", resultado.errores[0])

	def test_columna_ausente_falla_solo_por_columna_faltante(self):
		contenido = _crear_xlsx(
			[
				["id_cuenta", "descripcion"],
				["1", "ACTIVO"],
			]
		)
		resultado = procesar_excel(contenido, "xlsx")
		self.assertFalse(resultado.valido)
		self.assertEqual(len(resultado.errores), 1)
		self.assertIn("nombre_cuenta", resultado.errores[0])

		with self.assertRaises(CatalogoInvalido):
			leer_filas_excel(contenido, "xlsx")

	def test_encabezados_con_mayusculas_y_espacios(self):
		contenido = _crear_xlsx(
			[
				["  ID_CUENTA  ", "  Nombre_Cuenta "],
				["1", "ACTIVO"],
				["11", "CORRIENTE"],
			]
		)
		resultado = procesar_excel(contenido, "xlsx")
		self.assertTrue(resultado.valido, resultado.errores)
		self.assertEqual(len(resultado.cuentas), 2)

	def test_clase_6_sin_mapa_falla_mapeada_pasa_y_excluida_se_informa(self):
		contenido = _crear_xlsx(
			[
				["id_cuenta", "nombre_cuenta"],
				["1", "ACTIVO"],
				["11", "CORRIENTE"],
				["6", "LIQUIDADORA DE RESULTADOS"],
				["61", "CUENTA DE CIERRE"],
				["6101", "PERDIDAS O GANANCIAS"],
			]
		)

		# Sin mapa: falla solo por clase 6 sin tipo raíz
		sin_mapa = procesar_excel(contenido, "xlsx")
		self.assertFalse(sin_mapa.valido)
		self.assertEqual(len(sin_mapa.errores), 1)
		self.assertIn("Fila 4", sin_mapa.errores[0])
		self.assertIn("«6»", sin_mapa.errores[0])

		# Mapeada a Equity: pasa y asigna root_type = Equity
		mapeada = procesar_excel(contenido, "xlsx", mapa_clases={"6": "Equity"})
		self.assertTrue(mapeada.valido, mapeada.errores)
		self.assertEqual(mapeada.arbol["6 - LIQUIDADORA DE RESULTADOS"]["root_type"], "Equity")
		self.assertEqual(len(mapeada.cuentas), 5)

		# Excluida: no aparece en cuentas ni en árbol, y se informa en resumen
		excluida = procesar_excel(contenido, "xlsx", excluir_clases=["6"])
		self.assertTrue(excluida.valido, excluida.errores)
		self.assertEqual([c.codigo for c in excluida.cuentas], ["1", "11"])
		self.assertNotIn("6 - LIQUIDADORA DE RESULTADOS", excluida.arbol)
		self.assertEqual(
			excluida.resumen["clases_excluidas"],
			[{"clase": "6", "total_cuentas": 3}],
		)

	def test_archivo_vacio_falla_solo_por_vacio(self):
		vacio_total = _crear_xlsx([])
		res_total = procesar_excel(vacio_total, "xlsx")
		self.assertFalse(res_total.valido)
		self.assertEqual(len(res_total.errores), 1)
		self.assertIn("vacío", res_total.errores[0])

		solo_encabezados = _crear_xlsx([["id_cuenta", "nombre_cuenta"]])
		res_sin_filas = procesar_excel(solo_encabezados, "xlsx")
		self.assertFalse(res_sin_filas.valido)
		self.assertEqual(len(res_sin_filas.errores), 1)
		self.assertIn("no contiene filas", res_sin_filas.errores[0])

	def test_varios_errores_informados_juntos(self):
		contenido = _crear_xlsx(
			[
				["id_cuenta", "nombre_cuenta"],
				["1", "ACTIVO"],
				["11", "CORRIENTE"],
				["11", "DUPLICADA"],
				["11B", "CON LETRAS"],
				["1101", ""],
				["6", "LIQUIDADORA"],
				["2101", "HUERFANA"],
			]
		)
		resultado = procesar_excel(contenido, "xlsx")
		self.assertFalse(resultado.valido)
		self.assertEqual(len(resultado.errores), 5)
		texto = "\n".join(resultado.errores)
		self.assertIn("Fila 4", texto)
		self.assertIn("Fila 5", texto)
		self.assertIn("Fila 6", texto)
		self.assertIn("Fila 7", texto)
		self.assertIn("Fila 8", texto)

	def test_codigo_vacio_y_nombre_vacio_fallan_por_su_regla(self):
		sin_codigo = _crear_xlsx(
			[
				["id_cuenta", "nombre_cuenta"],
				["1", "ACTIVO"],
				["", "SIN CODIGO"],
			]
		)
		res_cod = procesar_excel(sin_codigo, "xlsx")
		self.assertFalse(res_cod.valido)
		self.assertEqual(len(res_cod.errores), 1)
		self.assertIn("Fila 3", res_cod.errores[0])
		self.assertIn("código de cuenta está vacío", res_cod.errores[0])

		sin_nombre = _crear_xlsx(
			[
				["id_cuenta", "nombre_cuenta"],
				["1", "ACTIVO"],
				["11", "   "],
			]
		)
		res_nom = procesar_excel(sin_nombre, "xlsx")
		self.assertFalse(res_nom.valido)
		self.assertEqual(len(res_nom.errores), 1)
		self.assertIn("Fila 3", res_nom.errores[0])
		self.assertIn("nombre de cuenta está vacío", res_nom.errores[0])

	def test_excluir_clases_6_y_7_y_limite_muestra_20(self):
		filas: list[list[object]] = [
			["id_cuenta", "nombre_cuenta"],
			["1", "ACTIVO"],
			["11", "CORRIENTE"],
		]
		for i in range(1, 25):
			filas.append([f"11{i:02d}", f"CUENTA {i:02d}"])
		filas.extend(
			[
				["6", "CUENTAS CONTINGENTES Y DE ORDEN"],
				["61", "CONTINGENTES"],
				["7", "CUENTAS DE ORDEN POR CONTRA"],
				["71", "ORDEN POR CONTRA"],
			]
		)
		resultado = procesar_excel(_crear_xlsx(filas), "xlsx", excluir_clases=["6", "7"])
		self.assertTrue(resultado.valido, resultado.errores)
		self.assertEqual(len(resultado.cuentas), 26)
		self.assertEqual(len(resultado.muestra), 20)
		self.assertEqual(
			resultado.resumen["clases_excluidas"],
			[
				{"clase": "6", "total_cuentas": 2},
				{"clase": "7", "total_cuentas": 2},
			],
		)

	def test_buscar_madre_prefijo_mas_largo(self):
		existentes = {"1", "11", "1100", "110000", "11000000"}
		self.assertEqual(buscar_madre("11000001", existentes), "110000")
		self.assertEqual(buscar_madre("1100000000", existentes), "11000000")
		self.assertIsNone(buscar_madre("1", existentes))

	def test_clases_encontradas_en_resumen_incluye_sin_mapa_y_excluidas(self):
		filas: list[list[object]] = [
			["id_cuenta", "nombre_cuenta"],
			["1", "ACTIVO"],
			["11", "ACTIVO CORRIENTE"],
			["6", "CUENTAS DE ORDEN"],
			["61", "ORDEN DEUDORAS"],
			["7", "CUENTAS DE ORDEN POR CONTRA"],
			["71", "ORDEN ACREEDORAS"],
		]
		# Clase 6 sin mapa y clase 7 excluida: ambas aparecen en clases_encontradas.
		res = procesar_excel(_crear_xlsx(filas), "xlsx", excluir_clases=["7"])
		self.assertFalse(res.valido)
		self.assertEqual(
			res.resumen["clases_encontradas"],
			[
				{
					"clase": "1",
					"nombre": "ACTIVO",
					"tipo_raiz": "Asset",
					"excluida": False,
					"tiene_mapa": True,
					"total_cuentas": 2,
				},
				{
					"clase": "6",
					"nombre": "CUENTAS DE ORDEN",
					"tipo_raiz": None,
					"excluida": False,
					"tiene_mapa": False,
					"total_cuentas": 2,
				},
				{
					"clase": "7",
					"nombre": "CUENTAS DE ORDEN POR CONTRA",
					"tipo_raiz": None,
					"excluida": True,
					"tiene_mapa": False,
					"total_cuentas": 2,
				},
			],
		)

		# Cuando todas las clases se excluyen, clases_encontradas conserva nombres y conteo.
		res_todas_excl = procesar_excel(_crear_xlsx(filas), "xlsx", excluir_clases=["1", "6", "7"])
		self.assertFalse(res_todas_excl.valido)
		self.assertEqual(
			res_todas_excl.resumen["clases_encontradas"],
			[
				{
					"clase": "1",
					"nombre": "ACTIVO",
					"tipo_raiz": None,
					"excluida": True,
					"tiene_mapa": False,
					"total_cuentas": 2,
				},
				{
					"clase": "6",
					"nombre": "CUENTAS DE ORDEN",
					"tipo_raiz": None,
					"excluida": True,
					"tiene_mapa": False,
					"total_cuentas": 2,
				},
				{
					"clase": "7",
					"nombre": "CUENTAS DE ORDEN POR CONTRA",
					"tipo_raiz": None,
					"excluida": True,
					"tiene_mapa": False,
					"total_cuentas": 2,
				},
			],
		)


if __name__ == "__main__":
	unittest.main()


class TestLimitesDelArchivo(unittest.TestCase):
	"""Un archivo enorme o un .xlsx que se infla al descomprimir no debe colgar el worker."""

	def test_archivo_mayor_que_el_maximo_se_rechaza_sin_leerlo(self):
		from kontaflow_sv.catalogo_cuentas import nucleo

		resultado = procesar_excel(b"0" * (nucleo.MAX_BYTES_ARCHIVO + 1), "xlsx")
		self.assertFalse(resultado.valido)
		self.assertIn("máximo", resultado.errores[0])

	def test_demasiadas_filas_se_rechaza(self):
		from unittest import mock

		from kontaflow_sv.catalogo_cuentas import nucleo

		filas = [["id_cuenta", "nombre_cuenta"]] + [[1, "ACTIVO"]] * 6
		with mock.patch.object(nucleo, "MAX_FILAS", 5):
			resultado = procesar_excel(_crear_xlsx(filas), "xlsx")
		self.assertFalse(resultado.valido)
		self.assertIn("más de 5 filas", resultado.errores[0])

	def test_xlsx_que_se_infla_al_descomprimir_se_rechaza(self):
		import zipfile

		from kontaflow_sv.catalogo_cuentas import nucleo

		salida = BytesIO()
		with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as zf:
			zf.writestr("xl/relleno.xml", b"\0" * (nucleo.MAX_BYTES_DESCOMPRIMIDO_XLSX + 1))
		contenido = salida.getvalue()
		self.assertLess(len(contenido), nucleo.MAX_BYTES_ARCHIVO)
		resultado = procesar_excel(contenido, "xlsx")
		self.assertFalse(resultado.valido)
		self.assertIn("descomprimirlo", resultado.errores[0])

	def test_xlsx_que_no_es_zip_se_rechaza_con_mensaje_claro(self):
		resultado = procesar_excel(b"esto no es un excel", "xlsx")
		self.assertFalse(resultado.valido)
		self.assertEqual(resultado.errores, [MENSAJE_ARCHIVO_ILEGIBLE])
		self.assertIsNotNone(resultado.detalle_tecnico)
		self.assertIn("BadZipFile", resultado.detalle_tecnico)

	def test_xls_corrupto_oculta_error_de_xlrd_y_conserva_detalle_tecnico(self):
		resultado = procesar_excel(b"esto no es un xls valido", "xls")
		self.assertFalse(resultado.valido)
		self.assertEqual(resultado.errores, [MENSAJE_ARCHIVO_ILEGIBLE])
		self.assertNotIn("Unsupported format", resultado.errores[0])
		self.assertIsNotNone(resultado.detalle_tecnico)
		self.assertIn(".xls", resultado.detalle_tecnico)

	def test_xlsx_con_error_de_openpyxl_oculta_detalle_interno(self):
		from unittest import mock

		from kontaflow_sv.catalogo_cuentas import nucleo

		contenido = _crear_xlsx([["id_cuenta", "nombre_cuenta"], [1, "ACTIVO"]])
		with mock.patch.object(
			nucleo.openpyxl,
			"load_workbook",
			side_effect=RuntimeError("Workbook is encrypted"),
		):
			resultado = procesar_excel(contenido, "xlsx")

		self.assertFalse(resultado.valido)
		self.assertEqual(resultado.errores, [MENSAJE_ARCHIVO_ILEGIBLE])
		self.assertNotIn("Workbook is encrypted", resultado.errores[0])
		self.assertIsNotNone(resultado.detalle_tecnico)
		self.assertIn("Workbook is encrypted", resultado.detalle_tecnico)
