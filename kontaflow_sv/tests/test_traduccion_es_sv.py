"""Pruebas unitarias de la traducción al español salvadoreño (KF-21)."""

from __future__ import annotations

import unittest

from kontaflow_sv import hooks
from kontaflow_sv.configuracion.idioma_es_sv import CODIGO_IDIOMA, IDIOMA_BASE, NOMBRE_IDIOMA
from kontaflow_sv.tests.glosario_es_sv import (
	leer_csv_traducciones,
	leer_seccion_glosario,
	leer_terminos_glosario,
	ruta_csv_es_sv,
	ruta_glosario_es_sv,
)

TERMINOS_PENDIENTES: tuple[str, ...] = (
	"Tax Id",
	"Item",
	"Stock",
	"Warehouse",
	"Submit",
	"Submitted",
	"Posting Date",
	"Cost Center",
	"Fiscal Year",
	"Voucher Type",
	"Account Head",
	"Root Type",
	"Accounts Manager",
	"Accounts User",
)


class TestTraduccionEsSv(unittest.TestCase):
	def test_constantes_idioma(self):
		self.assertEqual(CODIGO_IDIOMA, "es-SV")
		self.assertEqual(NOMBRE_IDIOMA, "Español (El Salvador)")
		self.assertEqual(IDIOMA_BASE, "es")

	def test_csv_existe_y_esta_bien_formado(self):
		ruta_csv = ruta_csv_es_sv()
		self.assertTrue(ruta_csv.is_file(), f"No existe {ruta_csv}")

		filas = leer_csv_traducciones(ruta_csv)
		self.assertGreater(len(filas), 0, "El CSV de traducciones no puede estar vacío")

		vistos: set[str] = set()
		for indice, fila in enumerate(filas, start=1):
			self.assertEqual(
				len(fila),
				2,
				f"La fila {indice} debe tener exactamente 2 columnas (sin contexto): {fila!r}",
			)
			origen, traduccion = fila
			self.assertTrue(origen.strip(), f"Celda de texto original vacía en fila {indice}")
			self.assertTrue(traduccion.strip(), f"Celda de traducción vacía en fila {indice}")
			self.assertEqual(origen, origen.strip(), f"Espacios sobrantes en origen en fila {indice}")
			self.assertEqual(
				traduccion,
				traduccion.strip(),
				f"Espacios sobrantes en traducción en fila {indice}",
			)
			self.assertNotIn(origen, vistos, f"Texto original duplicado en fila {indice}: {origen!r}")
			vistos.add(origen)

	def test_csv_coincide_fila_por_fila_con_glosario(self):
		ruta_glosario = ruta_glosario_es_sv()
		self.assertTrue(ruta_glosario.is_file(), f"No existe {ruta_glosario}")

		terminos_glosario = leer_terminos_glosario(ruta_glosario)
		self.assertGreater(len(terminos_glosario), 0, "La tabla «Términos cubiertos» del glosario está vacía")

		filas_csv = leer_csv_traducciones()
		pares_csv = [(fila[0], fila[1]) for fila in filas_csv]

		self.assertEqual(
			pares_csv,
			terminos_glosario,
			"kontaflow_sv/translations/es-SV.csv debe coincidir fila por fila con "
			"«Términos cubiertos» más «Microtexto de interfaz» de docs/glosario-es-SV.md",
		)

	def test_lector_glosario_combina_terminos_cubiertos_y_microtexto(self):
		ruta_glosario = ruta_glosario_es_sv()
		cubiertos = leer_seccion_glosario("## Términos cubiertos", ruta_glosario)
		microtexto = leer_seccion_glosario("## Microtexto de interfaz", ruta_glosario)

		self.assertGreater(len(cubiertos), 0, "«Términos cubiertos» no debe estar vacío")
		self.assertGreater(len(microtexto), 0, "«Microtexto de interfaz» no debe estar vacío")
		self.assertEqual(leer_terminos_glosario(ruta_glosario), cubiertos + microtexto)

	def test_tipos_raiz_y_microtexto_en_csv(self):
		mapa = dict(leer_csv_traducciones())
		self.assertEqual(mapa.get("Asset"), "Activo")
		self.assertEqual(mapa.get("Liability"), "Pasivo")
		self.assertEqual(mapa.get("Equity"), "Patrimonio")
		self.assertEqual(mapa.get("Expense"), "Gastos")
		self.assertEqual(mapa.get("Income"), "Ingresos")
		self.assertEqual(
			mapa.get("A legal entity with its own books, like your business or a subsidiary."),
			"Entidad legal con contabilidad propia, como su negocio o una subsidiaria.",
		)
		self.assertEqual(mapa.get("No {0} created"), "No hay registros de {0}")
		self.assertEqual(mapa.get("No {0} found"), "No se encontraron registros de {0}")
		self.assertEqual(mapa.get("List View"), "Vista de lista")

	def test_terminos_pendientes_no_se_traducen_en_csv(self):
		origenes_csv = {fila[0] for fila in leer_csv_traducciones()}
		for termino in TERMINOS_PENDIENTES:
			self.assertNotIn(
				termino,
				origenes_csv,
				f"El término pendiente {termino!r} no debe traducirse en es-SV.csv",
			)

	def test_hooks_registra_instalacion_idioma(self):
		funcion = "kontaflow_sv.configuracion.idioma_es_sv.instalar_idioma_es_sv"
		self.assertIn(funcion, hooks.after_install)
		self.assertIn(funcion, hooks.after_migrate)
