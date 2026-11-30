"""Pruebas unitarias del sobre ``dteJson`` en ``parsear_dte_compra`` (KF-03-1). Datos ficticios."""

from __future__ import annotations

import json
from decimal import Decimal

from frappe.tests import UnitTestCase

from kontaflow_sv.ingesta.dte_compra import DTEInvalido, parsear_dte_compra
from kontaflow_sv.tests.fixtures import fse_con_importes, nc_con_importes, nd_con_importes
from kontaflow_sv.tests.utilidades import a_json, construir_ccf

D = Decimal
ADVERTENCIA_SOBRE = "El DTE venía dentro de un sobre dteJson; se procesó el documento interior."


def _envolver(texto: str, **extra) -> str:
	return a_json({"dteJson": json.loads(texto, parse_float=D), **extra})


class TestSobreDteJson(UnitTestCase):
	def test_todos_los_tipos_con_sobre_dan_mismo_resultado_mas_advertencia(self):
		casos = {
			"CCF v3": construir_ccf(1, version_dte=3),
			"CCF v4": construir_ccf(2, version_dte=4),
			"NC v4": nc_con_importes(3),
			"ND v4": nd_con_importes(4),
			"FSE v2": fse_con_importes(5),
		}
		for etiqueta, texto in casos.items():
			with self.subTest(tipo=etiqueta):
				sin_sobre = parsear_dte_compra(texto)
				con_sobre = parsear_dte_compra(
					_envolver(
						texto,
						firma="FIRMA-FICTICIA",
						respuestaHacienda={"estado": "PROCESADO", "selloRecibido": "NO-USAR"},
					)
				)
				esperado = {
					**sin_sobre,
					"advertencias": [*sin_sobre["advertencias"], ADVERTENCIA_SOBRE],
				}
				self.assertEqual(con_sobre, esperado)
				self.assertNotIn(ADVERTENCIA_SOBRE, sin_sobre["advertencias"])

	def test_advertencia_de_sobre_va_despues_de_las_demas(self):
		texto = construir_ccf(
			1,
			**{
				"resumen.tributos": [{"codigo": "20", "descripcion": "IVA", "valor": D("3.00")}],
				"resumen.montoTotalOperacion": D("18.68"),
				"resumen.totalPagar": D("18.68"),
			},
		)
		resultado = parsear_dte_compra(_envolver(texto))
		self.assertEqual(len(resultado["advertencias"]), 2)
		self.assertIn("IVA", resultado["advertencias"][0])
		self.assertEqual(resultado["advertencias"][-1], ADVERTENCIA_SOBRE)

	def test_sello_solo_dentro_solo_en_sobre_en_ambos_y_en_ninguno(self):
		dte_con_sello = json.loads(construir_ccf(1), parse_float=D)
		dte_con_sello["selloRecibido"] = "SELLO-INTERIOR"
		dte_sin_sello = {k: v for k, v in dte_con_sello.items() if k != "selloRecibido"}

		# Solo dentro
		r_interior = parsear_dte_compra(a_json({"dteJson": dte_con_sello}))
		self.assertEqual(r_interior["identificacion"]["sello_recibido"], "SELLO-INTERIOR")

		# Solo en la raíz del sobre (con cada variante de clave)
		for clave in ("selloRecibido", "selloRecepcion", "SelloRecepcion"):
			with self.subTest(clave=clave):
				r_sobre = parsear_dte_compra(a_json({"dteJson": dte_sin_sello, clave: "SELLO-SOBRE"}))
				self.assertEqual(r_sobre["identificacion"]["sello_recibido"], "SELLO-SOBRE")

		# En ambos: gana el interior
		r_ambos = parsear_dte_compra(a_json({"dteJson": dte_con_sello, "selloRecibido": "SELLO-SOBRE"}))
		self.assertEqual(r_ambos["identificacion"]["sello_recibido"], "SELLO-INTERIOR")

		# En ninguno (ni siquiera si hay un subobjeto respuestaHacienda con selloRecibido)
		r_ninguno = parsear_dte_compra(
			a_json(
				{
					"dteJson": dte_sin_sello,
					"respuestaHacienda": {"selloRecibido": "SELLO-ANIDADO-NO-VALIDO"},
				}
			)
		)
		self.assertIsNone(r_ninguno["identificacion"]["sello_recibido"])

	def test_rechaza_dte_json_que_no_es_objeto(self):
		ccf_texto = construir_ccf(1)
		for etiqueta, valor in (
			("texto plano", "no es objeto"),
			("json anidado como texto", ccf_texto),
			("lista", [json.loads(ccf_texto, parse_float=D)]),
			("null", None),
		):
			with self.subTest(caso=etiqueta), self.assertRaises(DTEInvalido) as cm:
				parsear_dte_compra(a_json({"dteJson": valor}))
			self.assertEqual(str(cm.exception), "dteJson debe ser un objeto")

	def test_rechaza_raiz_ambigua_con_identificacion_y_dte_json(self):
		dte = json.loads(construir_ccf(1), parse_float=D)
		ambiguo = {**dte, "dteJson": dte}
		with self.assertRaises(DTEInvalido) as cm:
			parsear_dte_compra(a_json(ambiguo))
		self.assertIn("ambiguo", str(cm.exception).lower())

	def test_rechaza_doble_sobre_dte_json(self):
		dte = json.loads(construir_ccf(1), parse_float=D)
		with self.assertRaises(DTEInvalido) as cm:
			parsear_dte_compra(a_json({"dteJson": {"dteJson": dte}}))
		self.assertIn("Falta identificacion o no es un objeto", str(cm.exception))

	def test_sin_identificacion_ni_dte_json_mantiene_error_actual(self):
		for payload in ({}, {"otroSobre": json.loads(construir_ccf(1), parse_float=D)}):
			with self.subTest(claves=list(payload)), self.assertRaises(DTEInvalido) as cm:
				parsear_dte_compra(a_json(payload))
			self.assertEqual(str(cm.exception), "Falta identificacion o no es un objeto")

	def test_sello_del_sobre_no_textual_o_vacio_se_ignora(self):
		dte = {k: v for k, v in json.loads(construir_ccf(1), parse_float=D).items() if k != "selloRecibido"}
		for valor in (123, None, "", "   ", {"valor": "SELLO"}, ["SELLO"]):
			with self.subTest(valor=valor):
				resultado = parsear_dte_compra(a_json({"dteJson": dte, "selloRecibido": valor}))
				self.assertIsNone(resultado["identificacion"]["sello_recibido"])

	def test_dte_json_vacio_da_el_error_normal(self):
		with self.assertRaises(DTEInvalido) as cm:
			parsear_dte_compra(a_json({"dteJson": {}}))
		self.assertIn("Falta identificacion o no es un objeto", str(cm.exception))
