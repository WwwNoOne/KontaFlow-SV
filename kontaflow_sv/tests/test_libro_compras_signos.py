"""Reglas de signo del Libro de Compras, sin conexión a una base de datos."""

from decimal import Decimal

import frappe
from frappe.tests import UnitTestCase

D = Decimal


class TestSignosLibroCompras(UnitTestCase):
	def test_signo_por_tipo(self):
		from kontaflow_sv.libro_compras.signos import signo

		for tipo, esperado in (("03", 1), ("05", -1), ("06", 1), ("14", 1)):
			with self.subTest(tipo=tipo):
				self.assertEqual(signo(tipo), esperado)

	def test_tipos_sin_regla_fallan_explicito(self):
		from kontaflow_sv.libro_compras.signos import aplicar_signo, signo

		for tipo in ("04", "99", None):
			mensaje = rf"No hay una regla de signo para el tipo de DTE {tipo}\."
			with self.subTest(tipo=tipo):
				with self.assertRaisesRegex(frappe.ValidationError, mensaje):
					signo(tipo)
				with self.assertRaisesRegex(frappe.ValidationError, mensaje):
					aplicar_signo(tipo, {})

	def test_aplica_el_signo_a_todo_el_documento_sin_modificar_la_entrada(self):
		from kontaflow_sv.libro_compras.signos import aplicar_signo

		campos = (
			"total_gravada",
			"total_exenta",
			"total_no_suj",
			"iva",
			"fovial",
			"cotrans",
			"iva_percibido",
			"iva_retenido",
			"retencion_renta",
			"monto_total_operacion",
		)
		importes = dict.fromkeys(campos, D("2.10")) | {"cero": D("0.00")}
		original = importes.copy()
		for tipo, esperado in (("03", D("2.10")), ("05", D("-2.10")), ("06", D("2.10")), ("14", D("2.10"))):
			with self.subTest(tipo=tipo):
				montos = aplicar_signo(tipo, importes)
				self.assertEqual(montos, dict.fromkeys(campos, esperado) | {"cero": D("0.00")})
				self.assertTrue(all(isinstance(valor, Decimal) for valor in montos.values()))
				self.assertFalse(montos["cero"].is_signed())
				self.assertEqual(importes, original)
