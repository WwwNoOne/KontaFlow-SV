"""Pruebas unitarias del generador de catálogos de Hacienda y de ``hacienda.json``.

No requieren base de datos.
"""

from __future__ import annotations

import json
import unittest
from collections import Counter

from kontaflow_sv.catalogos.generar import (
	DISTRITOS_POR_DEPARTAMENTO_CAT008,
	RUTA_JSON_POR_DEFECTO,
	generar_desde_filas,
)
from kontaflow_sv.catalogos.nombres import CATALOGOS_SOPORTADOS, nombre_registro_catalogo


def _filas_cat008_validas(
	cantidades: list[tuple[str, int]] | None = None,
	*,
	incluir_cero: bool = True,
) -> list[tuple[object, object]]:
	espec = list(DISTRITOS_POR_DEPARTAMENTO_CAT008 if cantidades is None else cantidades)
	filas: list[tuple[object, object]] = [
		("CAT-012 Departamento", None),
		("Código", "Valores"),
		("00", "Otro (Para extranjeros)"),
	]
	for depto, _ in DISTRITOS_POR_DEPARTAMENTO_CAT008:
		filas.append((depto, f"Departamento {depto}"))
	filas.extend(
		[
			(None, None),
			("CAT-008 Distrito", None),
			("Código", "Valores"),
		]
	)
	if incluir_cero:
		filas.append(("00", "Otro (Para extranjeros)"))
	for depto, total in espec:
		for codigo in range(1, total + 1):
			filas.append((f"{codigo:02d}", f"DISTRITO {depto}-{codigo:02d}"))
	return filas


class TestGeneradorCatalogosHacienda(unittest.TestCase):
	def test_normaliza_codigos_numericos_y_texto_e_ignora_fuera_de_alcance(self):
		filas = [
			("CAT-001 Ambiente de destino", None),
			("Código", "Valores"),
			("00", "Modo prueba"),
			(None, None),
			("CAT-002 Tipo de Documento / Evento", None),
			("Código", "Valores"),
			("03", "Comprobante de crédito fiscal"),
			(14, "Factura de sujeto excluido"),
			(None, None),
			("CAT-009 Tipo de establecimiento", None),
			("Código", "Valores"),
			("01", "No debe incluirse"),
			("CAT-022 Tipo de documento de identificación ", None),
			("Código", "Valores"),
			(36, "NIT"),
			(13, "DUI"),
			("03", "Pasaporte"),
		]
		registros = generar_desde_filas(filas)
		por_nombre = {r["name"]: r for r in registros}
		self.assertEqual(
			set(por_nombre),
			{"CAT-002-03", "CAT-002-14", "CAT-022-03", "CAT-022-13", "CAT-022-36"},
		)
		self.assertEqual(por_nombre["CAT-002-03"]["descripcion"], "Comprobante de crédito fiscal")
		self.assertEqual(por_nombre["CAT-002-14"]["codigo"], "14")
		self.assertEqual(por_nombre["CAT-022-36"]["descripcion"], "NIT")

	def test_cat013_deduce_departamentos_con_codigos_repetidos_y_cero_sin_depto(self):
		filas = [
			("CAT-012 Departamento", None),
			("Código", "Valores"),
			("00", "Otro (Para extranjeros)"),
			("01", "Ahuachapán"),
			("02", "Santa Ana"),
			("09", "Cabañas"),
			(14, "La Unión"),
			(None, None),
			("CAT-013 Municipio", None),
			("Código", "Valores"),
			("00", "Otro (Para extranjeros)"),
			(13, "AHUACHAPAN NORTE"),
			(14, "AHUACHAPAN CENTRO"),
			(14, "SANTA ANA NORTE"),
			(10, "CABAÑAS ESTE"),
			(19, "LA UNION NORTE"),
		]
		registros = generar_desde_filas(filas)
		muni = {r["name"]: r for r in registros if r["catalogo"] == "CAT-013"}
		self.assertEqual(
			set(muni),
			{
				"CAT-013-00",
				"CAT-013-01-13",
				"CAT-013-01-14",
				"CAT-013-02-14",
				"CAT-013-09-10",
				"CAT-013-14-19",
			},
		)
		self.assertEqual(muni["CAT-013-00"]["departamento"], "")
		self.assertEqual(muni["CAT-013-01-14"]["descripcion"], "AHUACHAPAN CENTRO")
		self.assertEqual(muni["CAT-013-02-14"]["descripcion"], "SANTA ANA NORTE")
		self.assertEqual(muni["CAT-013-09-10"]["departamento"], "09")
		self.assertEqual(muni["CAT-013-14-19"]["departamento"], "14")

	def test_cat013_falla_si_municipio_no_coincide_con_departamento(self):
		filas = [
			("CAT-012 Departamento", None),
			("Código", "Valores"),
			("01", "Ahuachapán"),
			("02", "Santa Ana"),
			("CAT-013 Municipio", None),
			("Código", "Valores"),
			(13, "AHUACHAPAN NORTE"),
			(14, "MUNICIPIO INVENTADO"),
		]
		with self.assertRaises(ValueError) as cm:
			generar_desde_filas(filas)
		self.assertIn("MUNICIPIO INVENTADO", str(cm.exception))

	def test_cat015_guarda_secciones_y_une_codigos_repetidos_con_misma_descripcion(self):
		filas = [
			("CAT-015 Tributos", None),
			("Código", "Valores"),
			("1- TRIBUTOS APLICADOS POR ÍTEMS REFLEJADOS EN EL RESUMEN DEL DTE", None),
			(20, "Impuesto al Valor Agregado 13%"),
			("D4", "Otros impuestos casos especiales"),
			("2- TRIBUTOS APLICADOS POR ÍTEMS REFLEJADOS EN EL CUERPO DEL DOCUMENTO", None),
			("D4", "Otros impuestos casos especiales"),
			("3- IMPUESTOS AD-VALOREM APLICADOS POR ÍTEM", None),
			("C5", " Impuesto ad- valorem bebidas (8%) "),
		]
		registros = generar_desde_filas(filas)
		por_nombre = {r["name"]: r for r in registros}
		self.assertEqual(len(por_nombre), 3)
		self.assertEqual(por_nombre["CAT-015-20"]["seccion"], "1")
		self.assertEqual(por_nombre["CAT-015-D4"]["seccion"], "1,2")
		self.assertEqual(por_nombre["CAT-015-C5"]["seccion"], "3")
		self.assertEqual(por_nombre["CAT-015-C5"]["descripcion"], "Impuesto ad- valorem bebidas (8%)")

	def test_cat015_falla_si_codigo_se_repite_con_distinta_descripcion(self):
		filas = [
			("CAT-015 Tributos", None),
			("Código", "Valores"),
			("1- SECCIÓN UNO", None),
			("D4", "Descripción original"),
			("2- SECCIÓN DOS", None),
			("D4", "Descripción distinta"),
		]
		with self.assertRaises(ValueError) as cm:
			generar_desde_filas(filas)
		self.assertIn("D4", str(cm.exception))

	def test_cat019_guarda_ultimo_grupo_en_seccion_y_rechaza_codigo_duplicado(self):
		filas = [
			("CAT-019 Código de Actividad Económica", None),
			("CÓDIGO", "ACTIVIDADES ECONÓMICAS"),
			(None, "AGRICULTURA, GANADERÍA, SILVICULTURA Y PESCA"),
			(None, "PRODUCCIÓN AGRÍCOLA"),
			("01111", "Cultivo de cereales"),
			(10001, "Empleados"),
		]
		registros = generar_desde_filas(filas)
		por_nombre = {r["name"]: r for r in registros}
		self.assertEqual(set(por_nombre), {"CAT-019-01111", "CAT-019-10001"})
		self.assertEqual(por_nombre["CAT-019-01111"]["seccion"], "PRODUCCIÓN AGRÍCOLA")
		self.assertEqual(por_nombre["CAT-019-10001"]["codigo"], "10001")

		filas_duplicadas = [
			*filas,
			("01111", "Otra descripción"),
		]
		with self.assertRaises(ValueError) as cm:
			generar_desde_filas(filas_duplicadas)
		self.assertIn("01111", str(cm.exception))

	def test_cat014_extrae_notas_al_pie_e_ignora_leyendas(self):
		filas = [
			("CAT-014 Unidad de Medida", None),
			("Código", "Valores"),
			(2, "Yarda 1"),
			(22, "Galón 1, 4"),
			(23, "Litro"),
			(37, "Onza troy 5"),
			(43, "Kilowatt"),
			(59, "Unidad"),
			(None, None),
			("1: Unidad según RTS.", None),
			("4: Se refiere al Galón USA.", None),
			("5: Medida aplica solo para oro.", None),
		]
		registros = generar_desde_filas(filas)
		por_nombre = {r["name"]: r for r in registros}
		self.assertEqual(len(por_nombre), 6)
		self.assertEqual(por_nombre["CAT-014-02"]["descripcion"], "Yarda")
		self.assertEqual(por_nombre["CAT-014-02"]["notas"], "1")
		self.assertEqual(por_nombre["CAT-014-22"]["descripcion"], "Galón")
		self.assertEqual(por_nombre["CAT-014-22"]["notas"], "1,4")
		self.assertEqual(por_nombre["CAT-014-37"]["descripcion"], "Onza troy")
		self.assertEqual(por_nombre["CAT-014-37"]["notas"], "5")
		for nombre, esperado in (
			("CAT-014-23", "Litro"),
			("CAT-014-43", "Kilowatt"),
			("CAT-014-59", "Unidad"),
		):
			self.assertEqual(por_nombre[nombre]["descripcion"], esperado)
			self.assertEqual(por_nombre[nombre]["notas"], "")

	def test_cat008_asigna_departamentos_por_bloque_nombres_y_cero_sin_depto(self):
		registros = generar_desde_filas(_filas_cat008_validas())
		distritos = {r["name"]: r for r in registros if r["catalogo"] == "CAT-008"}
		self.assertEqual(len(distritos), 263)
		self.assertEqual(distritos["CAT-008-00"]["departamento"], "")
		self.assertEqual(distritos["CAT-008-00"]["descripcion"], "Otro (Para extranjeros)")
		self.assertEqual(distritos["CAT-008-01-01"]["departamento"], "01")
		self.assertEqual(distritos["CAT-008-06-14"]["departamento"], "06")
		self.assertEqual(distritos["CAT-008-14-18"]["departamento"], "14")

		por_depto = Counter(r["departamento"] for r in distritos.values() if r["departamento"])
		self.assertEqual(dict(por_depto), dict(DISTRITOS_POR_DEPARTAMENTO_CAT008))

	def test_cat008_falla_si_falta_un_bloque(self):
		filas = _filas_cat008_validas(list(DISTRITOS_POR_DEPARTAMENTO_CAT008[:-1]))
		with self.assertRaisesRegex(ValueError, "14 bloques"):
			generar_desde_filas(filas)

	def test_cat008_falla_si_bloques_estan_desordenados(self):
		desordenados = list(DISTRITOS_POR_DEPARTAMENTO_CAT008)
		desordenados[0], desordenados[1] = desordenados[1], desordenados[0]
		filas = _filas_cat008_validas(desordenados)
		with self.assertRaisesRegex(ValueError, "departamento 01"):
			generar_desde_filas(filas)

	def test_cat008_falla_si_codigo_se_salta_en_un_bloque(self):
		filas = _filas_cat008_validas()
		idx_segundo = next(i for i, f in enumerate(filas) if f == ("02", "DISTRITO 01-02"))
		filas[idx_segundo] = ("03", "DISTRITO 01-02")
		with self.assertRaisesRegex(ValueError, "se esperaba el código 02"):
			generar_desde_filas(filas)

	def test_cat008_falla_si_total_no_es_262(self):
		con_sobrante = list(DISTRITOS_POR_DEPARTAMENTO_CAT008)
		depto_ult, cant_ult = con_sobrante[-1]
		con_sobrante[-1] = (depto_ult, cant_ult + 1)
		filas = _filas_cat008_validas(con_sobrante)
		with self.assertRaisesRegex(ValueError, "departamento 14"):
			generar_desde_filas(filas)

	def test_cat008_falla_si_falta_fila_cero_cero(self):
		filas = _filas_cat008_validas(incluir_cero=False)
		with self.assertRaisesRegex(ValueError, "falta la fila '00'"):
			generar_desde_filas(filas)

	def test_nombre_registro_catalogo(self):
		self.assertEqual(nombre_registro_catalogo("CAT-008", "14", "06"), "CAT-008-06-14")
		self.assertEqual(nombre_registro_catalogo("CAT-008", "00", ""), "CAT-008-00")
		self.assertEqual(nombre_registro_catalogo("CAT-013", "26", "05"), "CAT-013-05-26")
		self.assertEqual(nombre_registro_catalogo("CAT-013", "00", ""), "CAT-013-00")
		self.assertEqual(nombre_registro_catalogo("CAT-022", "36"), "CAT-022-36")


class TestArchivoHaciendaJson(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		cls.registros = json.loads(RUTA_JSON_POR_DEFECTO.read_text(encoding="utf-8"))
		cls.por_nombre = {r["name"]: r for r in cls.registros}

	def test_sin_nombres_repetidos_y_ordenado(self):
		nombres = [r["name"] for r in self.registros]
		self.assertEqual(len(nombres), len(set(nombres)))
		claves_orden = [(r["catalogo"], r["departamento"], r["codigo"]) for r in self.registros]
		self.assertEqual(claves_orden, sorted(claves_orden))
		self.assertEqual({r["catalogo"] for r in self.registros}, set(CATALOGOS_SOPORTADOS))

	def test_recuentos_esperados(self):
		conteos = Counter(r["catalogo"] for r in self.registros)
		self.assertEqual(len(self.registros), 939 + 263)
		self.assertEqual(conteos["CAT-002"], 13)
		self.assertEqual(conteos["CAT-008"], 263)
		self.assertEqual(conteos["CAT-012"], 15)
		self.assertEqual(conteos["CAT-013"], 45)
		self.assertEqual(conteos["CAT-014"], 40)
		self.assertEqual(conteos["CAT-015"], 47)
		self.assertEqual(conteos["CAT-019"], 774)
		self.assertEqual(conteos["CAT-022"], 5)

	def test_cat008_tiene_262_distritos_con_departamento_y_uno_sin_el(self):
		cat008 = [r for r in self.registros if r["catalogo"] == "CAT-008"]
		con_depto = [r for r in cat008 if r["departamento"]]
		sin_depto = [r for r in cat008 if not r["departamento"]]
		self.assertEqual(len(con_depto), 262)
		self.assertEqual([r["name"] for r in sin_depto], ["CAT-008-00"])
		self.assertEqual(len({r["name"] for r in cat008}), 263)
		por_depto = Counter(r["departamento"] for r in con_depto)
		self.assertEqual(dict(por_depto), dict(DISTRITOS_POR_DEPARTAMENTO_CAT008))

	def test_registros_clave_del_libro(self):
		esperados = {
			"CAT-008-00": ("Otro (Para extranjeros)", ""),
			"CAT-008-01-01": ("AHUACHAPÁN", "01"),
			"CAT-008-06-14": ("SAN SALVADOR", "06"),
			"CAT-008-14-18": ("YUCUAIQUÍN", "14"),
			"CAT-013-00": ("Otro (Para extranjeros)", ""),
			"CAT-013-05-26": ("LA LIBERTAD ESTE", "05"),
			"CAT-013-04-36": ("CHALATENANGO SUR", "04"),
			"CAT-013-06-23": ("SAN SALVADOR CENTRO", "06"),
			"CAT-013-08-23": ("LA PAZ OESTE", "08"),
			"CAT-022-36": ("NIT", ""),
			"CAT-022-13": ("DUI", ""),
			"CAT-002-03": ("Comprobante de crédito fiscal", ""),
		}
		for nombre, (descripcion, departamento) in esperados.items():
			self.assertIn(nombre, self.por_nombre)
			self.assertEqual(self.por_nombre[nombre]["descripcion"], descripcion)
			self.assertEqual(self.por_nombre[nombre]["departamento"], departamento)

		self.assertEqual(self.por_nombre["CAT-015-20"]["seccion"], "1")
		self.assertEqual(self.por_nombre["CAT-015-D4"]["seccion"], "1,2")
		self.assertEqual(self.por_nombre["CAT-014-22"]["descripcion"], "Galón")
		self.assertEqual(self.por_nombre["CAT-014-22"]["notas"], "1,4")
		for nombre, desc in (
			("CAT-014-23", "Litro"),
			("CAT-014-43", "Kilowatt"),
			("CAT-014-59", "Unidad"),
		):
			self.assertEqual(self.por_nombre[nombre]["descripcion"], desc)
			self.assertEqual(self.por_nombre[nombre]["notas"], "")


class TestHooksSincronizacionCatalogos(unittest.TestCase):
	def test_hooks_de_sincronizacion_registrados_en_after_install_y_after_migrate(self):
		from kontaflow_sv import hooks

		ruta_hook = "kontaflow_sv.catalogos.sincronizar.sincronizar_catalogos"
		self.assertIn(ruta_hook, hooks.after_install)
		self.assertIn(ruta_hook, hooks.after_migrate)
