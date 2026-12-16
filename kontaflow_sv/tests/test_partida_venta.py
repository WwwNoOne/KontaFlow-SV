"""Pruebas unitarias puras de la partida contable propuesta de un DTE de venta (KF-13.1b)."""

from __future__ import annotations

import unittest
from decimal import Decimal

from kontaflow_sv.partida.venta import (
	ESTADO_CUADRADA,
	ESTADO_DESCUADRADA,
	ESTADO_INCOMPLETA,
	MENSAJE_NO_GRAVADO,
	MENSAJE_SIN_CLIENTE,
	construir_partida_venta,
	signo_venta,
)

D = Decimal

CUENTAS_COMPLETAS = {
	"clientes": "1102 - Clientes locales - EP",
	"ventas": "5101 - Ventas gravadas - EP",
	"iva_debito_consumidor": "210301 - IVA débito consumidor final - EP",
	"iva_debito_contribuyentes": "210302 - IVA débito contribuyentes - EP",
	"iva_percibido_por_pagar": "210303 - IVA percibido por pagar 1 % - EP",
	"iva_retenido": "110603 - IVA retenido a favor 1 % - EP",
	"renta_retenida_a_favor": "110604 - Renta retenida a favor - EP",
	"tributos_especiales_por_pagar": "210304 - Tributos especiales por pagar - EP",
}


def _por_clave(partida: dict) -> dict[str, dict]:
	return {linea["clave"]: linea for linea in partida["lineas"]}


class TestPartidaVentaReglas(unittest.TestCase):
	def test_signo_venta_por_tipo_y_rechazo_desconocido(self):
		"""Mutación que detecta: cambiar el signo de la 05 a +1, invertir 01/03/06/11 o aceptar un tipo inválido."""
		self.assertEqual(signo_venta("01"), 1)
		self.assertEqual(signo_venta("03"), 1)
		self.assertEqual(signo_venta("05"), -1)
		self.assertEqual(signo_venta("06"), 1)
		self.assertEqual(signo_venta("11"), 1)
		with self.assertRaises(ValueError):
			signo_venta("14")

	def test_fe_01_base_sin_iva_e_iva_a_consumidor(self):
		"""Mutación que detecta: usar ``sub_total`` sin restar IVA como base en 01 o mandar el IVA a contribuyentes."""
		# 01: sub_total = 113.00 (incluye IVA 13.00) -> ventas = 100.00, iva_debito = 13.00, clientes = 113.00
		partida = construir_partida_venta(
			"01",
			{
				"sub_total": D("113.00"),
				"iva": D("13.00"),
				"monto_total_operacion": D("113.00"),
				"total_pagar": D("113.00"),
			},
			(),
			CUENTAS_COMPLETAS,
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertTrue(partida["cuadra"])
		self.assertTrue(partida["completa"])
		self.assertEqual(partida["problemas"], [])
		self.assertEqual(partida["avisos"], [])
		self.assertEqual(partida["total_debe"], D("113.00"))
		self.assertEqual(partida["total_haber"], D("113.00"))

		lineas = _por_clave(partida)
		self.assertEqual(set(lineas), {"clientes", "ventas", "iva_debito"})
		self.assertEqual(lineas["clientes"]["cuenta"], CUENTAS_COMPLETAS["clientes"])
		self.assertEqual(lineas["clientes"]["debe"], D("113.00"))
		self.assertEqual(lineas["clientes"]["haber"], D("0.00"))
		self.assertEqual(lineas["ventas"]["cuenta"], CUENTAS_COMPLETAS["ventas"])
		self.assertEqual(lineas["ventas"]["debe"], D("0.00"))
		self.assertEqual(lineas["ventas"]["haber"], D("100.00"))
		self.assertEqual(lineas["iva_debito"]["cuenta"], CUENTAS_COMPLETAS["iva_debito_consumidor"])
		self.assertEqual(lineas["iva_debito"]["debe"], D("0.00"))
		self.assertEqual(lineas["iva_debito"]["haber"], D("13.00"))

	def test_ccf_03_con_percepcion(self):
		"""Mutación que detecta: poner ``iva_percibido`` en Debe, restarlo de ``total_pagar`` o usar otra cuenta en 03."""
		# sub_total 200.00 + iva 26.00 = monto 226.00; total_pagar = 226.00 + 2.00 = 228.00
		partida = construir_partida_venta(
			"03",
			{
				"sub_total": D("200.00"),
				"iva": D("26.00"),
				"iva_percibido": D("2.00"),
				"monto_total_operacion": D("226.00"),
				"total_pagar": D("228.00"),
			},
			[{"codigo": "20", "descripcion": "IVA 13 %", "valor": D("26.00")}],
			CUENTAS_COMPLETAS,
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertEqual(partida["total_debe"], D("228.00"))
		self.assertEqual(partida["total_haber"], D("228.00"))
		self.assertEqual(partida["problemas"], [])
		self.assertEqual(partida["avisos"], [])

		lineas = _por_clave(partida)
		self.assertEqual(set(lineas), {"clientes", "ventas", "iva_debito", "iva_percibido_por_pagar"})
		self.assertEqual(lineas["clientes"]["debe"], D("228.00"))
		self.assertEqual(lineas["ventas"]["haber"], D("200.00"))
		self.assertEqual(lineas["iva_debito"]["cuenta"], CUENTAS_COMPLETAS["iva_debito_contribuyentes"])
		self.assertEqual(lineas["iva_debito"]["haber"], D("26.00"))
		self.assertEqual(
			lineas["iva_percibido_por_pagar"]["cuenta"], CUENTAS_COMPLETAS["iva_percibido_por_pagar"]
		)
		self.assertEqual(lineas["iva_percibido_por_pagar"]["debe"], D("0.00"))
		self.assertEqual(lineas["iva_percibido_por_pagar"]["haber"], D("2.00"))

	def test_ccf_03_con_retencion_iva(self):
		"""Mutación que detecta: poner ``iva_retenido`` en Haber, sumarlo a ``total_pagar`` o cruzar su cuenta en 03."""
		# sub_total 200.00 + iva 26.00 = monto 226.00; total_pagar = 226.00 - 2.00 = 224.00
		partida = construir_partida_venta(
			"03",
			{
				"sub_total": D("200.00"),
				"iva": D("26.00"),
				"iva_retenido": D("2.00"),
				"monto_total_operacion": D("226.00"),
				"total_pagar": D("224.00"),
			},
			[{"codigo": "20", "descripcion": "IVA 13 %", "valor": D("26.00")}],
			CUENTAS_COMPLETAS,
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertEqual(partida["total_debe"], D("226.00"))
		self.assertEqual(partida["total_haber"], D("226.00"))
		self.assertEqual(partida["problemas"], [])

		lineas = _por_clave(partida)
		self.assertEqual(set(lineas), {"clientes", "iva_retenido", "ventas", "iva_debito"})
		self.assertEqual(lineas["clientes"]["debe"], D("224.00"))
		self.assertEqual(lineas["iva_retenido"]["cuenta"], CUENTAS_COMPLETAS["iva_retenido"])
		self.assertEqual(lineas["iva_retenido"]["debe"], D("2.00"))
		self.assertEqual(lineas["iva_retenido"]["haber"], D("0.00"))

	def test_ccf_03_con_renta_retenida(self):
		"""Mutación que detecta: poner ``retencion_renta`` en Haber, sumarla a ``total_pagar`` o cruzar su cuenta en 03."""
		# sub_total 200.00 + iva 26.00 = monto 226.00; total_pagar = 226.00 - 20.00 = 206.00
		partida = construir_partida_venta(
			"03",
			{
				"sub_total": D("200.00"),
				"iva": D("26.00"),
				"retencion_renta": D("20.00"),
				"monto_total_operacion": D("226.00"),
				"total_pagar": D("206.00"),
			},
			[{"codigo": "20", "descripcion": "IVA 13 %", "valor": D("26.00")}],
			CUENTAS_COMPLETAS,
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertEqual(partida["total_debe"], D("226.00"))
		self.assertEqual(partida["total_haber"], D("226.00"))
		self.assertEqual(partida["problemas"], [])

		lineas = _por_clave(partida)
		self.assertEqual(set(lineas), {"clientes", "renta_retenida_a_favor", "ventas", "iva_debito"})
		self.assertEqual(lineas["clientes"]["debe"], D("206.00"))
		self.assertEqual(
			lineas["renta_retenida_a_favor"]["cuenta"], CUENTAS_COMPLETAS["renta_retenida_a_favor"]
		)
		self.assertEqual(lineas["renta_retenida_a_favor"]["debe"], D("20.00"))
		self.assertEqual(lineas["renta_retenida_a_favor"]["haber"], D("0.00"))

	def test_nc_05_invierte_todos_los_lados(self):
		"""Mutación que detecta: no aplicar signo ``-1`` a la nota de crédito 05."""
		partida = construir_partida_venta(
			"05",
			{
				"sub_total": D("100.00"),
				"iva": D("13.00"),
				"iva_percibido": D("1.00"),
				"iva_retenido": D("1.00"),
				"monto_total_operacion": D("113.00"),
				"total_pagar": D("113.00"),
			},
			[{"codigo": "20", "descripcion": "IVA 13 %", "valor": D("13.00")}],
			CUENTAS_COMPLETAS,
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertEqual(partida["total_debe"], D("114.00"))
		self.assertEqual(partida["total_haber"], D("114.00"))

		lineas = _por_clave(partida)
		self.assertEqual(lineas["ventas"]["debe"], D("100.00"))
		self.assertEqual(lineas["ventas"]["haber"], D("0.00"))
		self.assertEqual(lineas["iva_debito"]["cuenta"], CUENTAS_COMPLETAS["iva_debito_contribuyentes"])
		self.assertEqual(lineas["iva_debito"]["debe"], D("13.00"))
		self.assertEqual(lineas["iva_debito"]["haber"], D("0.00"))
		self.assertEqual(lineas["iva_percibido_por_pagar"]["debe"], D("1.00"))
		self.assertEqual(lineas["iva_percibido_por_pagar"]["haber"], D("0.00"))
		self.assertEqual(lineas["clientes"]["debe"], D("0.00"))
		self.assertEqual(lineas["clientes"]["haber"], D("113.00"))
		self.assertEqual(lineas["iva_retenido"]["debe"], D("0.00"))
		self.assertEqual(lineas["iva_retenido"]["haber"], D("1.00"))

	def test_nd_06_mantiene_lados_naturales(self):
		"""Mutación que detecta: tratar la nota de débito 06 con signo negativo."""
		partida = construir_partida_venta(
			"06",
			{
				"sub_total": D("50.00"),
				"iva": D("6.50"),
				"monto_total_operacion": D("56.50"),
				"total_pagar": D("56.50"),
			},
			[{"codigo": "20", "descripcion": "IVA 13 %", "valor": D("6.50")}],
			CUENTAS_COMPLETAS,
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertEqual(partida["total_debe"], D("56.50"))
		self.assertEqual(partida["total_haber"], D("56.50"))
		lineas = _por_clave(partida)
		self.assertEqual(lineas["clientes"]["debe"], D("56.50"))
		self.assertEqual(lineas["ventas"]["haber"], D("50.00"))
		self.assertEqual(lineas["iva_debito"]["cuenta"], CUENTAS_COMPLETAS["iva_debito_contribuyentes"])
		self.assertEqual(lineas["iva_debito"]["haber"], D("6.50"))

	def test_fex_11_con_flete_y_seguro_en_cuenta_ventas(self):
		"""Mutación que detecta: omitir flete o seguro en 11, ponerlos en Debe o mandarlos a otra cuenta."""
		partida = construir_partida_venta(
			"11",
			{
				"sub_total": D("200.00"),
				"flete": D("50.00"),
				"seguro": D("25.00"),
				"monto_total_operacion": D("275.00"),
				"total_pagar": D("275.00"),
			},
			(),
			CUENTAS_COMPLETAS,
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertEqual(partida["total_debe"], D("275.00"))
		self.assertEqual(partida["total_haber"], D("275.00"))
		lineas = _por_clave(partida)
		self.assertEqual(set(lineas), {"clientes", "ventas", "flete", "seguro"})
		self.assertEqual(lineas["clientes"]["debe"], D("275.00"))
		self.assertEqual(lineas["ventas"]["haber"], D("200.00"))
		self.assertEqual(lineas["flete"]["cuenta"], CUENTAS_COMPLETAS["ventas"])
		self.assertEqual(lineas["flete"]["haber"], D("50.00"))
		self.assertEqual(lineas["seguro"]["cuenta"], CUENTAS_COMPLETAS["ventas"])
		self.assertEqual(lineas["seguro"]["haber"], D("25.00"))

	def test_fovial_y_cotrans_a_tributos_especiales_e_ignora_20_e_informativos(self):
		"""Mutación que detecta: mandar FOVIAL/COTRANS a ventas, omitirlos o incluir tributo 20 o informativos."""
		# 01 (gasolinera): sub_total = 45.20 (incluye IVA 5.20), FOVIAL D1 = 2.00, COTRANS C8 = 1.00
		# monto_total_operacion = 45.20 + 2.00 + 1.00 = 48.20; total_pagar = 48.20
		# Debe = 48.20; Haber = 40.00 (ventas) + 5.20 (iva) + 2.00 (D1) + 1.00 (C8) = 48.20
		partida = construir_partida_venta(
			"01",
			{
				"sub_total": D("45.20"),
				"iva": D("5.20"),
				"monto_total_operacion": D("48.20"),
				"total_pagar": D("48.20"),
			},
			[
				{"codigo": "20", "descripcion": "IVA 13 %", "valor": D("5.20")},
				{"codigo": "D1", "descripcion": "FOVIAL", "valor": D("2.00")},
				{"codigo": "C8", "descripcion": "COTRANS", "valor": D("1.00")},
				{"codigo": "C5", "descripcion": "Ad-valorem informativo", "valor": D("9.99")},
			],
			CUENTAS_COMPLETAS,
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertEqual(partida["total_debe"], D("48.20"))
		self.assertEqual(partida["total_haber"], D("48.20"))
		self.assertEqual(partida["avisos"], [])

		lineas = _por_clave(partida)
		self.assertIn("tributo_D1", lineas)
		self.assertIn("tributo_C8", lineas)
		self.assertNotIn("tributo_20", lineas)
		self.assertNotIn("tributo_C5", lineas)
		self.assertEqual(lineas["tributo_D1"]["cuenta"], CUENTAS_COMPLETAS["tributos_especiales_por_pagar"])
		self.assertEqual(lineas["tributo_D1"]["haber"], D("2.00"))
		self.assertEqual(lineas["tributo_D1"]["debe"], D("0.00"))
		self.assertEqual(lineas["tributo_C8"]["cuenta"], CUENTAS_COMPLETAS["tributos_especiales_por_pagar"])
		self.assertEqual(lineas["tributo_C8"]["haber"], D("1.00"))

	def test_tributo_desconocido_se_suma_con_aviso(self):
		"""Mutación que detecta: descartar un código de tributo desconocido u omitir el aviso que lo nombra."""
		partida = construir_partida_venta(
			"03",
			{
				"sub_total": D("100.00"),
				"iva": D("13.00"),
				"monto_total_operacion": D("118.00"),
				"total_pagar": D("118.00"),
			},
			[{"codigo": "Z9", "descripcion": "Tributo nuevo", "valor": D("5.00")}],
			CUENTAS_COMPLETAS,
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		lineas = _por_clave(partida)
		self.assertEqual(lineas["tributo_Z9"]["haber"], D("5.00"))
		self.assertEqual(lineas["tributo_Z9"]["cuenta"], CUENTAS_COMPLETAS["tributos_especiales_por_pagar"])
		self.assertEqual(len(partida["avisos"]), 1)
		self.assertIn("Z9", partida["avisos"][0])

	def test_identidades_incumplidas_por_tipo_marcan_descuadrada(self):
		"""Mutación que detecta: omitir la comprobación de ``monto_total_operacion`` o ``total_pagar`` en 01, 03/05/06 o 11."""
		casos = [
			(
				"03_monto_mal",
				"03",
				{
					"sub_total": D("100.00"),
					"iva": D("13.00"),
					"monto_total_operacion": D("114.00"),
					"total_pagar": D("114.00"),
				},
			),
			(
				"03_pagar_mal",
				"03",
				{
					"sub_total": D("100.00"),
					"iva": D("13.00"),
					"monto_total_operacion": D("113.00"),
					"total_pagar": D("112.00"),
				},
			),
			(
				"05_monto_mal",
				"05",
				{
					"sub_total": D("100.00"),
					"iva": D("13.00"),
					"monto_total_operacion": D("112.00"),
					"total_pagar": D("112.00"),
				},
			),
			(
				"06_pagar_mal",
				"06",
				{
					"sub_total": D("100.00"),
					"iva": D("13.00"),
					"monto_total_operacion": D("113.00"),
					"total_pagar": D("115.00"),
				},
			),
			(
				"01_monto_mal",
				"01",
				{
					"sub_total": D("113.00"),
					"iva": D("13.00"),
					"monto_total_operacion": D("114.00"),
					"total_pagar": D("114.00"),
				},
			),
			(
				"01_pagar_mal_o_saldo_favor",
				"01",
				{
					"sub_total": D("113.00"),
					"iva": D("13.00"),
					"monto_total_operacion": D("113.00"),
					"total_pagar": D("110.00"),
				},
			),
			(
				"11_monto_mal",
				"11",
				{
					"sub_total": D("200.00"),
					"flete": D("50.00"),
					"seguro": D("25.00"),
					"monto_total_operacion": D("270.00"),
					"total_pagar": D("270.00"),
				},
			),
			(
				"11_pagar_mal",
				"11",
				{
					"sub_total": D("200.00"),
					"flete": D("50.00"),
					"seguro": D("25.00"),
					"monto_total_operacion": D("275.00"),
					"total_pagar": D("280.00"),
				},
			),
		]
		for nombre, tipo, importes in casos:
			with self.subTest(caso=nombre):
				partida = construir_partida_venta(tipo, importes, (), CUENTAS_COMPLETAS)
				self.assertEqual(partida["estado"], ESTADO_DESCUADRADA)
				self.assertFalse(partida["cuadra"])
				self.assertTrue(len(partida["problemas"]) >= 2)

	def test_cada_papel_faltante_deja_partida_incompleta(self):
		"""Mutación que detecta: no marcar «incompleta» ni avisar la cuenta faltante cuando falta cualquier papel usado."""
		escenarios = [
			(
				"clientes",
				"03",
				{
					"sub_total": D("100.00"),
					"iva": D("13.00"),
					"monto_total_operacion": D("113.00"),
					"total_pagar": D("113.00"),
				},
				(),
			),
			(
				"ventas",
				"03",
				{
					"sub_total": D("100.00"),
					"iva": D("13.00"),
					"monto_total_operacion": D("113.00"),
					"total_pagar": D("113.00"),
				},
				(),
			),
			(
				"iva_debito_consumidor",
				"01",
				{
					"sub_total": D("113.00"),
					"iva": D("13.00"),
					"monto_total_operacion": D("113.00"),
					"total_pagar": D("113.00"),
				},
				(),
			),
			(
				"iva_debito_contribuyentes",
				"03",
				{
					"sub_total": D("100.00"),
					"iva": D("13.00"),
					"monto_total_operacion": D("113.00"),
					"total_pagar": D("113.00"),
				},
				(),
			),
			(
				"iva_percibido_por_pagar",
				"03",
				{
					"sub_total": D("100.00"),
					"iva": D("13.00"),
					"iva_percibido": D("1.00"),
					"monto_total_operacion": D("113.00"),
					"total_pagar": D("114.00"),
				},
				(),
			),
			(
				"iva_retenido",
				"03",
				{
					"sub_total": D("100.00"),
					"iva": D("13.00"),
					"iva_retenido": D("1.00"),
					"monto_total_operacion": D("113.00"),
					"total_pagar": D("112.00"),
				},
				(),
			),
			(
				"renta_retenida_a_favor",
				"03",
				{
					"sub_total": D("100.00"),
					"iva": D("13.00"),
					"retencion_renta": D("10.00"),
					"monto_total_operacion": D("113.00"),
					"total_pagar": D("103.00"),
				},
				(),
			),
			(
				"tributos_especiales_por_pagar",
				"01",
				{
					"sub_total": D("113.00"),
					"iva": D("13.00"),
					"monto_total_operacion": D("115.00"),
					"total_pagar": D("115.00"),
				},
				[{"codigo": "D1", "descripcion": "FOVIAL", "valor": D("2.00")}],
			),
		]
		for papel, tipo, importes, tributos in escenarios:
			with self.subTest(papel=papel):
				cuentas = dict(CUENTAS_COMPLETAS)
				cuentas[papel] = None
				partida = construir_partida_venta(tipo, importes, tributos, cuentas)
				self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)
				self.assertTrue(partida["cuadra"])
				self.assertFalse(partida["completa"])
				self.assertEqual(len(partida["problemas"]), 1)
				self.assertIn("Falta la cuenta", partida["problemas"][0])

	def test_aviso_no_gravado_y_sin_cliente_no_cambian_estado(self):
		"""Mutación que detecta: omitir los avisos de ``total_no_gravado`` o sin cliente, o dejar que cambien el estado."""
		partida = construir_partida_venta(
			"01",
			{
				"sub_total": D("113.00"),
				"iva": D("13.00"),
				"monto_total_operacion": D("113.00"),
				"total_no_gravado": D("5.00"),
				"total_pagar": D("118.00"),
			},
			(),
			CUENTAS_COMPLETAS,
			tiene_cliente=False,
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertEqual(partida["problemas"], [])
		self.assertIn(MENSAJE_SIN_CLIENTE, partida["avisos"])
		self.assertIn(MENSAJE_NO_GRAVADO, partida["avisos"])
		lineas = _por_clave(partida)
		self.assertEqual(lineas["no_gravado"]["cuenta"], CUENTAS_COMPLETAS["ventas"])
		self.assertEqual(lineas["no_gravado"]["haber"], D("5.00"))


if __name__ == "__main__":
	unittest.main()
