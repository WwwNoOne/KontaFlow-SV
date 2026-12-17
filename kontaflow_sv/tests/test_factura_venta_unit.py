"""Pruebas unitarias puras (sin base de datos) para factura de venta desde DTE (KF-13.1b parte 2)."""

from __future__ import annotations

import json
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from frappe.utils import flt

from kontaflow_sv.configuracion.registro_campos import CAMPOS_KF_VIGENTES
from kontaflow_sv.factura_venta import servicio as servicio_factura_venta
from kontaflow_sv.factura_venta.reglas import (
	CONCEPTO_AJUSTE_VENTAS,
	MENSAJE_IMPORTE_NEGATIVO_VENTA_NO_ADMITIDO,
	MENSAJE_SIN_PERMISO_ITEM_INVENTARIO,
	ErrorMapeoFactura,
	comparar_factura_venta_con_partida,
	mapear_partida_a_factura_venta,
	repartir_ingreso_productos,
	validar_campos_factura_venta_dte,
	validar_filas_producto_factura_venta,
	verificar_costo_venta_en_gl_y_sle,
	verificar_cuadre_gl,
	verificar_cxc_en_gl,
)
from kontaflow_sv.partida.venta import (
	construir_partida_venta,
	evaluar_devolucion_inventario,
	evaluar_productos_inventario,
)

D = Decimal

RAIZ_APP = Path(__file__).resolve().parent.parent
JSON_DTE_VENTA = RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_dte_venta" / "kontaflow_dte_venta.json"
JS_DTE_VENTA = RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_dte_venta" / "kontaflow_dte_venta.js"
JS_DTE_VENTA_LISTA = RAIZ_APP / "public" / "js" / "kontaflow_dte_venta_list.js"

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


def _partida_ccf_simple():
	return construir_partida_venta(
		"03",
		{
			"sub_total": D("100.00"),
			"iva": D("13.00"),
			"monto_total_operacion": D("113.00"),
			"total_pagar": D("113.00"),
		},
		cuentas=CUENTAS_COMPLETAS,
	)


class TestMapeoPartidaAFacturaVenta(unittest.TestCase):
	def test_fe_01_mapea_base_sin_iva_e_iva_consumidor(self):
		"""Mutación que detecta: omitir ``income_account``, ``debit_to`` o ``uom`` en FE 01, o mandar IVA a otra cuenta."""
		partida = construir_partida_venta(
			"01",
			{
				"sub_total": D("113.00"),
				"iva": D("13.00"),
				"monto_total_operacion": D("113.00"),
				"total_pagar": D("113.00"),
			},
			cuentas=CUENTAS_COMPLETAS,
		)
		mapeo = mapear_partida_a_factura_venta(partida, "01", "DTE-01-M001P001-000000000000001")

		self.assertEqual(mapeo["is_return"], 0)
		self.assertEqual(mapeo["debit_to"], CUENTAS_COMPLETAS["clientes"])
		self.assertEqual(len(mapeo["items"]), 1)
		item = mapeo["items"][0]
		self.assertEqual(item["qty"], 1)
		self.assertEqual(item["rate"], 100.0)
		self.assertEqual(item["income_account"], CUENTAS_COMPLETAS["ventas"])
		self.assertEqual(item["uom"], "Nos")
		self.assertIn("DTE-01-M001P001-000000000000001", item["description"])
		self.assertNotIn("item_code", item)

		self.assertEqual(len(mapeo["taxes"]), 1)
		tax = mapeo["taxes"][0]
		self.assertEqual(tax["charge_type"], "Actual")
		self.assertEqual(tax["account_head"], CUENTAS_COMPLETAS["iva_debito_consumidor"])
		self.assertEqual(tax["tax_amount"], 13.0)

	def test_ccf_03_con_percepcion_y_retenciones_en_negativo(self):
		"""Mutación que detecta: poner ``iva_retenido`` o ``renta_retenida_a_favor`` en positivo o ``iva_percibido_por_pagar`` en negativo."""
		partida = construir_partida_venta(
			"03",
			{
				"sub_total": D("200.00"),
				"iva": D("26.00"),
				"iva_percibido": D("2.00"),
				"iva_retenido": D("2.00"),
				"retencion_renta": D("20.00"),
				"monto_total_operacion": D("226.00"),
				"total_pagar": D("206.00"),
			},
			cuentas=CUENTAS_COMPLETAS,
		)
		mapeo = mapear_partida_a_factura_venta(partida, "03", "DTE-03-CTRL-2")

		self.assertEqual(mapeo["is_return"], 0)
		self.assertEqual(len(mapeo["items"]), 1)
		self.assertEqual(mapeo["items"][0]["rate"], 200.0)

		por_cuenta = {t["account_head"]: t for t in mapeo["taxes"]}
		self.assertEqual(len(por_cuenta), 4)
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["iva_debito_contribuyentes"]]["tax_amount"], 26.0)
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["iva_percibido_por_pagar"]]["tax_amount"], 2.0)
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["iva_retenido"]]["tax_amount"], -2.0)
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["renta_retenida_a_favor"]]["tax_amount"], -20.0)

	def test_nc_05_is_return_qty_menos_uno_y_signos_impuestos_invertidos(self):
		"""Mutación que detecta: no marcar ``is_return=1``, no poner ``qty=-1`` o no invertir el signo de impuestos en la 05."""
		partida = construir_partida_venta(
			"05",
			{
				"sub_total": D("100.00"),
				"iva": D("13.00"),
				"iva_percibido": D("1.00"),
				"iva_retenido": D("1.00"),
				"retencion_renta": D("10.00"),
				"monto_total_operacion": D("113.00"),
				"total_pagar": D("103.00"),
			},
			cuentas=CUENTAS_COMPLETAS,
		)
		mapeo = mapear_partida_a_factura_venta(partida, "05", "DTE-05-CTRL-3")

		self.assertEqual(mapeo["is_return"], 1)
		self.assertEqual(mapeo["debit_to"], CUENTAS_COMPLETAS["clientes"])
		self.assertEqual(len(mapeo["items"]), 1)
		self.assertEqual(mapeo["items"][0]["qty"], -1)
		self.assertEqual(mapeo["items"][0]["rate"], 100.0)

		por_cuenta = {t["account_head"]: t for t in mapeo["taxes"]}
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["iva_debito_contribuyentes"]]["tax_amount"], -13.0)
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["iva_percibido_por_pagar"]]["tax_amount"], -1.0)
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["iva_retenido"]]["tax_amount"], 1.0)
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["renta_retenida_a_favor"]]["tax_amount"], 10.0)

	def test_nd_06_mantiene_signo_positivo(self):
		"""Mutación que detecta: tratar la nota de débito 06 como devolución o con impuestos negativos."""
		partida = construir_partida_venta(
			"06",
			{
				"sub_total": D("50.00"),
				"iva": D("6.50"),
				"monto_total_operacion": D("56.50"),
				"total_pagar": D("56.50"),
			},
			cuentas=CUENTAS_COMPLETAS,
		)
		mapeo = mapear_partida_a_factura_venta(partida, "06", "DTE-06-CTRL-4")

		self.assertEqual(mapeo["is_return"], 0)
		self.assertEqual(mapeo["items"][0]["qty"], 1)
		self.assertEqual(mapeo["items"][0]["rate"], 50.0)
		self.assertEqual(mapeo["taxes"][0]["tax_amount"], 6.5)

	def test_fex_11_mapea_ventas_flete_y_seguro_como_items_sin_taxes(self):
		"""Mutación que detecta: omitir ``flete`` o ``seguro`` en ``items`` para 11 o enviarlos a ``taxes``."""
		partida = construir_partida_venta(
			"11",
			{
				"sub_total": D("200.00"),
				"flete": D("50.00"),
				"seguro": D("25.00"),
				"monto_total_operacion": D("275.00"),
				"total_pagar": D("275.00"),
			},
			cuentas=CUENTAS_COMPLETAS,
		)
		mapeo = mapear_partida_a_factura_venta(partida, "11", "DTE-11-CTRL-5")

		self.assertEqual(mapeo["is_return"], 0)
		self.assertEqual([i["rate"] for i in mapeo["items"]], [200.0, 50.0, 25.0])
		self.assertTrue(all(i["income_account"] == CUENTAS_COMPLETAS["ventas"] for i in mapeo["items"]))
		self.assertEqual(mapeo["taxes"], [])

	def test_fovial_y_cotrans_van_a_taxes_en_positivo(self):
		"""Mutación que detecta: mandar FOVIAL/COTRANS a ``items`` en vez de ``taxes`` en ventas."""
		partida = construir_partida_venta(
			"01",
			{
				"sub_total": D("45.20"),
				"iva": D("5.20"),
				"monto_total_operacion": D("48.20"),
				"total_pagar": D("48.20"),
			},
			[
				{"codigo": "D1", "descripcion": "FOVIAL", "valor": D("2.00")},
				{"codigo": "C8", "descripcion": "COTRANS", "valor": D("1.00")},
			],
			CUENTAS_COMPLETAS,
		)
		mapeo = mapear_partida_a_factura_venta(partida, "01", "DTE-01-GAS-6")

		self.assertEqual(len(mapeo["items"]), 1)
		self.assertEqual(mapeo["items"][0]["rate"], 40.0)
		self.assertEqual(len(mapeo["taxes"]), 3)
		montos_tributos = [
			t["tax_amount"]
			for t in mapeo["taxes"]
			if t["account_head"] == CUENTAS_COMPLETAS["tributos_especiales_por_pagar"]
		]
		self.assertEqual(montos_tributos, [2.0, 1.0])

	def test_linea_en_lado_contrario_lanza_error_de_mapeo(self):
		"""Mutación que detecta: admitir una línea de ingreso o impuesto en el lado contrario al natural."""
		partida = construir_partida_venta(
			"03",
			{
				"sub_total": D("100.00"),
				"iva": D("13.00"),
				"monto_total_operacion": D("113.00"),
				"total_no_gravado": D("-5.00"),
				"total_pagar": D("108.00"),
			},
			cuentas=CUENTAS_COMPLETAS,
		)
		self.assertEqual(partida["estado"], "cuadrada")

		with self.assertRaises(ErrorMapeoFactura) as ctx:
			mapear_partida_a_factura_venta(partida, "03", "DTE-03-NEG")
		self.assertEqual(str(ctx.exception), MENSAJE_IMPORTE_NEGATIVO_VENTA_NO_ADMITIDO)


class TestControlFacturaVenta(unittest.TestCase):
	def _factura_ccf_valida(self):
		return {
			"grand_total": 113.00,
			"debit_to": CUENTAS_COMPLETAS["clientes"],
			"net_total": 100.00,
			"taxes": [
				{
					"account_head": CUENTAS_COMPLETAS["iva_debito_contribuyentes"],
					"tax_amount": 13.00,
				}
			],
		}

	def test_comparar_sin_diferencias_devuelve_lista_vacia(self):
		"""Mutación que detecta: falso positivo cuando la factura de venta coincide con la partida."""
		self.assertEqual(
			comparar_factura_venta_con_partida(_partida_ccf_simple(), self._factura_ccf_valida()),
			[],
		)

	def test_comparar_agrupa_fovial_y_cotrans_en_misma_cuenta(self):
		"""Mutación que detecta: fallar falsamente cuando FOVIAL y COTRANS comparten ``tributos_especiales_por_pagar``."""
		partida = construir_partida_venta(
			"01",
			{
				"sub_total": D("45.20"),
				"iva": D("5.20"),
				"monto_total_operacion": D("48.20"),
				"total_pagar": D("48.20"),
			},
			[
				{"codigo": "D1", "descripcion": "FOVIAL", "valor": D("2.00")},
				{"codigo": "C8", "descripcion": "COTRANS", "valor": D("1.00")},
			],
			CUENTAS_COMPLETAS,
		)
		factura = {
			"grand_total": 48.20,
			"debit_to": CUENTAS_COMPLETAS["clientes"],
			"net_total": 40.00,
			"taxes": [
				{"account_head": CUENTAS_COMPLETAS["iva_debito_consumidor"], "tax_amount": 5.20},
				{"account_head": CUENTAS_COMPLETAS["tributos_especiales_por_pagar"], "tax_amount": 2.00},
				{"account_head": CUENTAS_COMPLETAS["tributos_especiales_por_pagar"], "tax_amount": 1.00},
			],
		}
		self.assertEqual(comparar_factura_venta_con_partida(partida, factura), [])

	def test_comparar_detecta_grand_total_distinto(self):
		"""Mutación que detecta: omitir la comprobación de ``grand_total`` en ``comparar_factura_venta_con_partida``."""
		f_total = self._factura_ccf_valida()
		f_total["grand_total"] = 113.01
		problemas = comparar_factura_venta_con_partida(_partida_ccf_simple(), f_total)
		self.assertEqual(len(problemas), 1)
		self.assertIn("El total de la factura", problemas[0])

	def test_comparar_detecta_debit_to_distinto(self):
		"""Mutación que detecta: omitir la comprobación de la cuenta ``debit_to`` en ``comparar_factura_venta_con_partida``."""
		f_cxc = self._factura_ccf_valida()
		f_cxc["debit_to"] = "1109 - Otros Clientes - EP"
		problemas = comparar_factura_venta_con_partida(_partida_ccf_simple(), f_cxc)
		self.assertEqual(len(problemas), 1)
		self.assertIn("La cuenta de Clientes de la factura", problemas[0])

	def test_comparar_detecta_net_total_distinto(self):
		"""Mutación que detecta: omitir la comprobación de ``net_total`` en ``comparar_factura_venta_con_partida``."""
		f_neto = self._factura_ccf_valida()
		f_neto["net_total"] = 99.99
		problemas = comparar_factura_venta_con_partida(_partida_ccf_simple(), f_neto)
		self.assertEqual(len(problemas), 1)
		self.assertIn("La suma de los ítems de la factura", problemas[0])

	def test_comparar_detecta_monto_impuesto_distinto(self):
		"""Mutación que detecta: omitir la comprobación del importe por cuenta de impuesto en ``Sales Invoice``."""
		f_tax = self._factura_ccf_valida()
		f_tax["taxes"][0]["tax_amount"] = 12.99
		problemas = comparar_factura_venta_con_partida(_partida_ccf_simple(), f_tax)
		self.assertEqual(len(problemas), 1)
		self.assertIn("no coincide con el del DTE", problemas[0])

	def test_comparar_detecta_impuesto_no_esperado(self):
		"""Mutación que detecta: permitir una fila extra en ``taxes`` cuya cuenta no viene de la partida."""
		f_extra = self._factura_ccf_valida()
		f_extra["taxes"].append({"account_head": "2199 - Impuesto Ajeno - EP", "tax_amount": 1.00})
		problemas = comparar_factura_venta_con_partida(_partida_ccf_simple(), f_extra)
		self.assertEqual(len(problemas), 1)
		self.assertIn("Impuesto no esperado", problemas[0])

	def _campos_factura_validos(self):
		return {
			"disable_rounded_total": 1,
			"rounding_adjustment": 0,
			"is_pos": 0,
			"update_stock": 0,
			"write_off_amount": 0,
			"apply_tds": 0,
			"discount_amount": 0,
			"advances": [],
			"posting_date": "2026-09-10",
		}

	def test_validar_campos_factura_venta_dte_valida_sin_problemas(self):
		"""Mutación que detecta: falso positivo en ``validar_campos_factura_venta_dte`` con campos válidos."""
		self.assertEqual(
			validar_campos_factura_venta_dte(
				self._campos_factura_validos(),
				fecha_inicio_periodo="2026-09-01",
				fecha_fin_periodo="2026-09-30",
				titulo_periodo="Septiembre 2026",
			),
			[],
		)

	def test_validar_campos_factura_venta_dte_rechaza_cada_campo_prohibido(self):
		"""Mutación que detecta: omitir la validación de ``is_pos``, ``update_stock``, redondeo, descuento, anticipos o fecha."""
		base = self._campos_factura_validos()
		for campo, valor, fragmento in (
			("disable_rounded_total", 0, "Deshabilitar total redondeado"),
			("rounding_adjustment", 0.01, "Ajuste por redondeo"),
			("is_pos", 1, "Punto de venta"),
			("update_stock", 1, "Actualizar inventario"),
			("write_off_amount", 0.50, "Monto de cancelación"),
			("apply_tds", 1, "Aplicar retención de impuestos"),
			("discount_amount", 1.00, "Descuento adicional"),
			("advances", [{"allocated_amount": 10.00}], "Anticipos"),
			("posting_date", "2026-10-01", "fuera del período"),
		):
			with self.subTest(campo=campo):
				alterada = dict(base)
				alterada[campo] = valor
				problemas = validar_campos_factura_venta_dte(
					alterada,
					fecha_inicio_periodo="2026-09-01",
					fecha_fin_periodo="2026-09-30",
					titulo_periodo="Septiembre 2026",
				)
				self.assertEqual(len(problemas), 1)
				self.assertIn(fragmento, problemas[0])

	def test_verificar_cxc_en_gl_cuadra_y_detecta_diferencia(self):
		"""Mutación que detecta: invertir el signo de CxC o impuestos en ``verificar_cxc_en_gl``."""
		partida = construir_partida_venta(
			"03",
			{
				"sub_total": D("200.00"),
				"iva": D("26.00"),
				"iva_retenido": D("2.00"),
				"monto_total_operacion": D("226.00"),
				"total_pagar": D("224.00"),
			},
			cuentas=CUENTAS_COMPLETAS,
		)
		gl_ok = [
			{"account": CUENTAS_COMPLETAS["clientes"], "debit": 224.00, "credit": 0.00},
			{"account": CUENTAS_COMPLETAS["ventas"], "debit": 0.00, "credit": 200.00},
			{"account": CUENTAS_COMPLETAS["iva_debito_contribuyentes"], "debit": 0.00, "credit": 26.00},
			# En ERPNext un tax_amount negativo llega como credit negativo antes de voltear.
			{"account": CUENTAS_COMPLETAS["iva_retenido"], "debit": 0.00, "credit": -2.00},
		]
		self.assertIsNone(verificar_cuadre_gl(gl_ok))
		self.assertEqual(verificar_cxc_en_gl(partida, gl_ok, debit_to=CUENTAS_COMPLETAS["clientes"]), [])

		gl_mal_cxc = list(gl_ok)
		gl_mal_cxc[0] = {"account": CUENTAS_COMPLETAS["clientes"], "debit": 223.99, "credit": 0.00}
		self.assertEqual(
			len(verificar_cxc_en_gl(partida, gl_mal_cxc, debit_to=CUENTAS_COMPLETAS["clientes"])),
			1,
		)


CUENTAS_COMPLETAS_INV = {
	**CUENTAS_COMPLETAS,
	"costo_venta": "4101 - Costo de venta - EP",
	"inventario": "1104 - Inventario - EP",
}


class TestInventarioFacturaVentaParte2Unit(unittest.TestCase):
	@staticmethod
	def _prod_info(item_code: str = "EP-001", item_name: str = "Lomo de res") -> dict:
		return {
			"name": item_code,
			"item_name": item_name,
			"stock_uom": "Nos",
			"disabled": 0,
			"is_stock_item": 1,
			"has_serial_no": 0,
			"has_batch_no": 0,
			"valuation_method": "",
		}

	def test_reparto_ingreso_exacto_sin_fila_de_ajuste(self):
		"""Mutación que detecta: crear una fila de ajuste en 0.00 o errar el reparto exacto de una FE 01."""
		reparto = repartir_ingreso_productos(
			D("30.00"),
			[
				{
					"es_producto": True,
					"num_item": 1,
					"codigo": "001",
					"item_code": "EP-001",
					"item_name": "Lomo de res",
					"stock_uom": "Nos",
					"cantidad": D("3"),
					"venta_gravada": D("33.90"),
					"venta_exenta": D("0"),
					"venta_no_suj": D("0"),
				}
			],
		)
		self.assertEqual(len(reparto["filas_producto"]), 1)
		self.assertEqual(reparto["filas_producto"][0]["rate"], D("10.00"))
		self.assertEqual(reparto["filas_producto"][0]["importe"], D("30.00"))
		self.assertEqual(reparto["importe_ajuste"], D("0.00"))

	def test_reparto_ingreso_trunca_rate_a_centavos_y_nunca_redondea_arriba(self):
		"""Mutación que detecta: redondear ``rate`` hacia arriba (p. ej. 3.34) en vez de truncar a centavos (3.33)."""
		reparto = repartir_ingreso_productos(
			D("10.00"),
			[
				{
					"es_producto": True,
					"num_item": 1,
					"codigo": "001",
					"item_code": "EP-001",
					"item_name": "Lomo de res",
					"stock_uom": "Nos",
					"cantidad": D("3"),
					"venta_gravada": D("11.30"),
					"venta_exenta": D("0"),
					"venta_no_suj": D("0"),
				}
			],
		)
		self.assertEqual(reparto["filas_producto"][0]["rate"], D("3.33"))
		self.assertEqual(reparto["filas_producto"][0]["importe"], D("9.99"))
		self.assertEqual(reparto["importe_ajuste"], D("0.01"))
		self.assertEqual(
			reparto["filas_producto"][0]["importe"] + reparto["importe_ajuste"],
			D("10.00"),
		)

	def test_reparto_ingreso_con_servicios_y_cantidades_fraccionarias_nunca_es_negativo(self):
		"""Mutación que detecta: omitir servicios en el denominador o permitir ``importe_ajuste`` negativo."""
		reparto_mixto = repartir_ingreso_productos(
			D("100.00"),
			[
				{
					"es_producto": True,
					"num_item": 1,
					"item_code": "EP-001",
					"cantidad": D("3"),
					"venta_gravada": D("60.00"),
				},
				{
					"es_producto": False,
					"num_item": 2,
					"cantidad": D("1"),
					"venta_gravada": D("40.00"),
				},
			],
		)
		self.assertEqual(reparto_mixto["filas_producto"][0]["rate"], D("20.00"))
		self.assertEqual(reparto_mixto["importe_ajuste"], D("40.00"))

		reparto_frac = repartir_ingreso_productos(
			D("1.01"),
			[
				{
					"es_producto": True,
					"num_item": 1,
					"item_code": "EP-001",
					"cantidad": D("0.5"),
					"venta_gravada": D("0.505"),
				},
				{
					"es_producto": True,
					"num_item": 2,
					"item_code": "EP-002",
					"cantidad": D("0.5"),
					"venta_gravada": D("0.505"),
				},
			],
		)
		self.assertGreaterEqual(reparto_frac["importe_ajuste"], D("0.00"))
		suma = (
			sum((f["importe"] for f in reparto_frac["filas_producto"]), D("0.00"))
			+ reparto_frac["importe_ajuste"]
		)
		self.assertEqual(suma, D("1.01"))

	def test_mapear_fe_01_con_inventario_omite_costo_e_inventario_y_crea_fila_producto(self):
		"""Mutación que detecta: lanzar error por ``costo_venta``/``inventario``, no poner ``update_stock=1`` o no crear fila de ajuste."""
		inv = evaluar_productos_inventario(
			"01",
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("3"), "uni_medida": 59}],
			abbr="EP",
			company="Empresa Prueba",
			almacen_ventas="Productos terminados - EP",
			metodo_valuacion_empresa="FIFO",
			productos_info={"EP-001": self._prod_info("EP-001")},
			existencias_por_item={"EP-001": D("10")},
			tasas_por_item={"EP-001": D("7.00")},
		)
		partida = construir_partida_venta(
			"01",
			{
				"sub_total": D("11.30"),
				"iva": D("1.30"),
				"monto_total_operacion": D("11.30"),
				"total_pagar": D("11.30"),
			},
			cuentas=CUENTAS_COMPLETAS_INV,
			inventario=inv,
		)
		mapeo = mapear_partida_a_factura_venta(
			partida,
			"01",
			"DTE-01-INV-1",
			items_dte=[
				{
					"num_item": 1,
					"tipo_item": 1,
					"codigo": "001",
					"descripcion": "Lomo de res",
					"cantidad": D("3"),
					"venta_gravada": D("11.30"),
					"venta_exenta": D("0"),
					"venta_no_suj": D("0"),
				}
			],
			almacen_ventas="Productos terminados - EP",
		)
		self.assertEqual(mapeo["update_stock"], 1)
		self.assertEqual(mapeo["is_return"], 0)
		self.assertEqual(len(mapeo["items"]), 2)
		prod_row, ajuste_row = mapeo["items"]
		self.assertEqual(prod_row["item_code"], "EP-001")
		self.assertEqual(prod_row["qty"], 3.0)
		self.assertEqual(prod_row["rate"], 3.33)
		self.assertEqual(prod_row["warehouse"], "Productos terminados - EP")
		self.assertEqual(prod_row["income_account"], CUENTAS_COMPLETAS_INV["ventas"])
		self.assertEqual(prod_row["expense_account"], CUENTAS_COMPLETAS_INV["costo_venta"])
		self.assertNotIn("item_code", ajuste_row)
		self.assertEqual(ajuste_row["item_name"], CONCEPTO_AJUSTE_VENTAS)
		self.assertEqual(ajuste_row["qty"], 1)
		self.assertEqual(ajuste_row["rate"], 0.01)

	def test_mapear_nc_05_con_devolucion_incluye_return_against_y_qty_negativa(self):
		"""Mutación que detecta: omitir ``return_against``, poner ``qty`` positiva o no invertir la fila de ajuste en 05."""
		inv = evaluar_devolucion_inventario(
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("3"), "uni_medida": 59}],
			abbr="EP",
			company="Empresa Prueba",
			almacen_ventas="Productos terminados - EP",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=[
				{"tipo_documento": "03", "tipo_generacion": 2, "numero_documento": "UUID-ORIG-1"}
			],
			venta_original={
				"name": "DTEV-ORIG-1",
				"tipo_dte": "03",
				"codigo_generacion": "UUID-ORIG-1",
				"estado": "Contabilizado",
				"factura_venta": "SINV-ORIG-001",
				"factura_update_stock": 1,
			},
			sles_venta_original=[
				{"item_code": "EP-001", "actual_qty": -3, "stock_value_difference": -21},
			],
			productos_info={"EP-001": self._prod_info("EP-001")},
		)
		partida = construir_partida_venta(
			"05",
			{
				"sub_total": D("10.00"),
				"iva": D("1.30"),
				"monto_total_operacion": D("11.30"),
				"total_pagar": D("11.30"),
			},
			cuentas=CUENTAS_COMPLETAS_INV,
			inventario=inv,
		)
		mapeo = mapear_partida_a_factura_venta(
			partida,
			"05",
			"DTE-05-DEV-1",
			items_dte=[
				{
					"num_item": 1,
					"tipo_item": 1,
					"codigo": "001",
					"descripcion": "Lomo de res",
					"cantidad": D("3"),
					"venta_gravada": D("10.00"),
					"venta_exenta": D("0"),
					"venta_no_suj": D("0"),
				}
			],
			almacen_ventas="Productos terminados - EP",
		)
		self.assertEqual(mapeo["is_return"], 1)
		self.assertEqual(mapeo["update_stock"], 1)
		self.assertEqual(mapeo["return_against"], "SINV-ORIG-001")
		self.assertEqual(mapeo["items"][0]["qty"], -3.0)
		self.assertEqual(mapeo["items"][0]["rate"], 3.33)
		self.assertEqual(mapeo["items"][1]["qty"], -1)
		self.assertEqual(mapeo["items"][1]["rate"], 0.01)

	def test_validar_campos_update_stock_obligatorio_cuando_partida_tiene_costo(self):
		"""Mutación que detecta: no exigir ``update_stock=1`` cuando la partida tiene costo o aceptarlo cuando no tiene."""
		base = {
			"disable_rounded_total": 1,
			"rounding_adjustment": 0,
			"is_pos": 0,
			"update_stock": 0,
			"write_off_amount": 0,
			"apply_tds": 0,
			"discount_amount": 0,
			"advances": [],
			"posting_date": "2026-09-10",
		}
		prob_falta = validar_campos_factura_venta_dte(base, espera_update_stock=True)
		self.assertEqual(len(prob_falta), 1)
		self.assertIn("debe estar marcada", prob_falta[0])

		con_stock = {**base, "update_stock": 1}
		self.assertEqual(validar_campos_factura_venta_dte(con_stock, espera_update_stock=True), [])
		prob_sobra = validar_campos_factura_venta_dte(con_stock, espera_update_stock=False)
		self.assertEqual(len(prob_sobra), 1)
		self.assertIn("debe estar desmarcada", prob_sobra[0])

	def test_validar_filas_producto_detecta_producto_cantidad_almacen_o_conteo_alterado(self):
		"""Mutación que detecta: omitir la validación de producto, cantidad, almacén o número de filas en ``before_submit``."""
		esperados = [{"item_code": "EP-001", "cantidad": D("3")}]
		ok = [
			{"item_code": "EP-001", "qty": 3, "warehouse": "Productos terminados - EP"},
			{"item_code": "", "qty": 1, "warehouse": ""},
		]
		self.assertEqual(
			validar_filas_producto_factura_venta(
				esperados, ok, almacen_esperado="Productos terminados - EP", es_nota_credito=False
			),
			[],
		)
		self.assertTrue(
			validar_filas_producto_factura_venta(
				esperados,
				[{"item_code": "EP-002", "qty": 3, "warehouse": "Productos terminados - EP"}],
				almacen_esperado="Productos terminados - EP",
			)
		)
		self.assertTrue(
			validar_filas_producto_factura_venta(
				esperados,
				[{"item_code": "EP-001", "qty": 2, "warehouse": "Productos terminados - EP"}],
				almacen_esperado="Productos terminados - EP",
			)
		)
		self.assertTrue(
			validar_filas_producto_factura_venta(
				esperados,
				[{"item_code": "EP-001", "qty": 3, "warehouse": "Otro Almacen - EP"}],
				almacen_esperado="Productos terminados - EP",
			)
		)
		self.assertEqual(
			validar_filas_producto_factura_venta(
				esperados,
				[{"item_code": "EP-001", "qty": -3, "warehouse": "Productos terminados - EP"}],
				almacen_esperado="Productos terminados - EP",
				es_nota_credito=True,
			),
			[],
		)

	def test_verificar_costo_venta_en_gl_y_sle_cuadra_y_detecta_descuadres(self):
		"""Mutación que detecta: omitir el cuadre entre Debe de costo, Haber de inventario y ``stock_value_difference`` en ``on_submit``."""
		costo_ok, probs_ok = verificar_costo_venta_en_gl_y_sle(
			[
				{"account": CUENTAS_COMPLETAS_INV["costo_venta"], "debit": 21.00, "credit": 0.00},
				{"account": CUENTAS_COMPLETAS_INV["inventario"], "debit": 0.00, "credit": 21.00},
			],
			[{"stock_value_difference": -21.00}],
			cuenta_costo_venta=CUENTAS_COMPLETAS_INV["costo_venta"],
			cuenta_inventario=CUENTAS_COMPLETAS_INV["inventario"],
			es_nota_credito=False,
		)
		self.assertEqual(costo_ok, D("21.00"))
		self.assertEqual(probs_ok, [])

		costo_nc, probs_nc = verificar_costo_venta_en_gl_y_sle(
			[
				{"account": CUENTAS_COMPLETAS_INV["costo_venta"], "debit": 0.00, "credit": 14.00},
				{"account": CUENTAS_COMPLETAS_INV["inventario"], "debit": 14.00, "credit": 0.00},
			],
			[{"stock_value_difference": 14.00}],
			cuenta_costo_venta=CUENTAS_COMPLETAS_INV["costo_venta"],
			cuenta_inventario=CUENTAS_COMPLETAS_INV["inventario"],
			es_nota_credito=True,
		)
		self.assertEqual(costo_nc, D("14.00"))
		self.assertEqual(probs_nc, [])

		_, probs_mal = verificar_costo_venta_en_gl_y_sle(
			[
				{"account": CUENTAS_COMPLETAS_INV["costo_venta"], "debit": 20.00, "credit": 0.00},
				{"account": CUENTAS_COMPLETAS_INV["inventario"], "debit": 0.00, "credit": 21.00},
			],
			[{"stock_value_difference": -21.00}],
			cuenta_costo_venta=CUENTAS_COMPLETAS_INV["costo_venta"],
			cuenta_inventario=CUENTAS_COMPLETAS_INV["inventario"],
		)
		self.assertGreaterEqual(len(probs_mal), 2)

	def test_crear_factura_venta_pasa_set_posting_time_y_posting_time_normalizado(self):
		"""Mutación que detecta: no pasar ``posting_time`` de ``resolver_posting_date_y_time`` al crear la ``Sales Invoice``."""
		dte_doc = SimpleNamespace(
			name="DTEV-TIME-1",
			company="Empresa Prueba",
			cliente="Cliente Prueba",
			tipo_dte="03",
			numero_control="DTE-03-TIME-1",
			estado="Recibido",
			factura_venta=None,
			periodo="PER-2026-09",
			fecha_emision="2026-09-10",
			hora_emision=timedelta(hours=8, minutes=30),
			items=[],
			flags=SimpleNamespace(),
			append=MagicMock(),
			save=MagicMock(),
			get=lambda k, default=None: getattr(dte_doc, k, default),
		)
		info_periodo = SimpleNamespace(
			name="PER-2026-09", estado="Abierto", titulo="Septiembre 2026", anio=2026, mes=9
		)
		capturado: dict = {}

		def _fake_get_doc(datos):
			capturado.update(datos)
			return SimpleNamespace(name="ACC-SINV-TIME-1", flags=SimpleNamespace(), insert=MagicMock())

		fake_frappe = SimpleNamespace(
			session=SimpleNamespace(user="Administrator"),
			get_roles=MagicMock(return_value=["Accounts Manager"]),
			db=SimpleNamespace(
				get_value=MagicMock(return_value={"cost_center": "Main - EP", "kf_almacen_ventas": None}),
				rollback=MagicMock(),
			),
			get_doc=MagicMock(side_effect=_fake_get_doc),
			throw=MagicMock(side_effect=AssertionError("No debió lanzar error")),
			QueryDeadlockError=RuntimeError,
		)

		with (
			patch.object(servicio_factura_venta, "frappe", fake_frappe),
			patch.object(servicio_factura_venta, "now_datetime", return_value=datetime(2026, 9, 10, 8, 30)),
			patch.object(
				servicio_factura_venta,
				"_leer_cabecera_dte_autorizado",
				return_value=SimpleNamespace(periodo="PER-2026-09"),
			),
			patch.object(
				servicio_factura_venta,
				"_bloquear_periodos",
				return_value={"PER-2026-09": info_periodo},
			),
			patch.object(servicio_factura_venta, "_cargar_dte_bloqueado_coherente", return_value=dte_doc),
			patch.object(
				servicio_factura_venta,
				"calcular_partida_dte_venta",
				return_value=(_partida_ccf_simple(), "USD"),
			),
		):
			servicio_factura_venta.crear_factura_venta("DTEV-TIME-1")

		self.assertEqual(capturado["set_posting_time"], 1)
		self.assertEqual(capturado["posting_date"], "2026-09-10")
		self.assertEqual(capturado["posting_time"], "08:30:00")
		self.assertEqual(capturado["update_stock"], 0)

	def test_repartir_ingreso_productos_cantidad_fraccionaria_sigue_flt_y_rounding_method(self):
		"""Mutación que detecta: redondear ``rate * cantidad`` con HALF_UP fijo en vez de ``frappe.utils.flt`` y el ``rounding_method`` del sistema."""
		lineas = [
			{
				"es_producto": True,
				"num_item": 1,
				"codigo": "001",
				"item_code": "EP-001",
				"item_name": "Granel",
				"stock_uom": "Kg",
				"cantidad": D("0.5"),
				"venta_gravada": D("0.029"),
				"venta_exenta": D("0"),
				"venta_no_suj": D("0"),
			},
			{
				"es_producto": False,
				"venta_gravada": D("0.021"),
				"venta_exenta": D("0"),
				"venta_no_suj": D("0"),
			},
		]
		rep_bankers = repartir_ingreso_productos(
			D("0.05"),
			lineas,
			precision_importe=2,
			rounding_method="Banker's Rounding",
		)
		self.assertEqual(rep_bankers["filas_producto"][0]["rate"], D("0.05"))
		self.assertEqual(rep_bankers["filas_producto"][0]["importe"], D("0.02"))
		self.assertEqual(rep_bankers["importe_ajuste"], D("0.03"))
		net_bankers = flt(0.05 * 0.5, 2, "Banker's Rounding") + float(rep_bankers["importe_ajuste"])
		self.assertAlmostEqual(net_bankers, 0.05, places=2)

		rep_comercial = repartir_ingreso_productos(
			D("0.05"),
			lineas,
			precision_importe=2,
			rounding_method="Commercial Rounding",
		)
		self.assertEqual(rep_comercial["filas_producto"][0]["rate"], D("0.05"))
		self.assertEqual(rep_comercial["filas_producto"][0]["importe"], D("0.03"))
		self.assertEqual(rep_comercial["importe_ajuste"], D("0.02"))
		net_comercial = flt(0.05 * 0.5, 2, "Commercial Rounding") + float(rep_comercial["importe_ajuste"])
		self.assertAlmostEqual(net_comercial, 0.05, places=2)

	def test_repartir_ingreso_productos_redondeo_por_asignaciones_difiere_del_total(self):
		"""Mutación que detecta: ignorar ``asignaciones_original`` en ``_importe_fila_reparto`` y redondear solo la cantidad total."""
		lineas = [
			{
				"es_producto": True,
				"num_item": 1,
				"codigo": "001",
				"item_code": "EP-001",
				"item_name": "Granel",
				"stock_uom": "Kg",
				"cantidad": D("1.0"),
				"venta_gravada": D("0.05"),
				"venta_exenta": D("0"),
				"venta_no_suj": D("0"),
				"asignaciones_original": [
					{"sales_invoice_item": "SII-1", "cantidad": D("0.5")},
					{"sales_invoice_item": "SII-2", "cantidad": D("0.5")},
				],
			},
		]
		# Sin asignaciones, 0.05 * 1.0 = 0.05 (cabe). Con dos asignaciones de 0.5 y Commercial Rounding,
		# flt(0.05 * 0.5, 2) + flt(0.05 * 0.5, 2) = 0.03 + 0.03 = 0.06 > 0.05 -> debe bajar rate a 0.04.
		rep = repartir_ingreso_productos(
			D("0.05"),
			lineas,
			precision_importe=2,
			rounding_method="Commercial Rounding",
		)
		self.assertEqual(rep["filas_producto"][0]["rate"], D("0.04"))
		self.assertEqual(rep["filas_producto"][0]["importe"], D("0.04"))
		self.assertEqual(rep["importe_ajuste"], D("0.01"))
		suma_erpnext = (
			flt(0.04 * 0.5, 2, "Commercial Rounding")
			+ flt(0.04 * 0.5, 2, "Commercial Rounding")
			+ float(rep["importe_ajuste"])
		)
		self.assertAlmostEqual(suma_erpnext, 0.05, places=2)

	def test_mapeo_05_llena_sales_invoice_item_en_una_y_varias_filas_y_valida_en_before_submit(self):
		"""Mutación que detecta: omitir ``sales_invoice_item`` en la 05, no repartir entre varias filas originales o rechazar filas partidas en ``before_submit``."""
		inv = evaluar_devolucion_inventario(
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("4"), "uni_medida": 59}],
			abbr="EP",
			company="Empresa Prueba",
			almacen_ventas="Productos terminados - EP",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=[
				{"tipo_documento": "03", "tipo_generacion": 2, "numero_documento": "UUID-ORIG-MULTI"}
			],
			venta_original={
				"name": "DTEV-ORIG-M",
				"tipo_dte": "03",
				"codigo_generacion": "UUID-ORIG-MULTI",
				"estado": "Contabilizado",
				"factura_venta": "SINV-ORIG-M",
				"factura_update_stock": 1,
			},
			sles_venta_original=[
				{"item_code": "EP-001", "actual_qty": -5, "stock_value_difference": -35},
			],
			productos_info={"EP-001": self._prod_info("EP-001")},
			filas_factura_original=[
				{"name": "SII-ROW-1", "idx": 1, "item_code": "EP-001", "qty": 2, "rate": 10.0},
				{"name": "SII-ROW-2", "idx": 2, "item_code": "EP-001", "qty": 3, "rate": 10.0},
			],
			rates_devolucion_por_linea={1: D("10.00")},
		)
		partida = construir_partida_venta(
			"05",
			{
				"sub_total": D("40.00"),
				"iva": D("5.20"),
				"monto_total_operacion": D("45.20"),
				"total_pagar": D("45.20"),
			},
			cuentas=CUENTAS_COMPLETAS_INV,
			inventario=inv,
		)
		mapeo = mapear_partida_a_factura_venta(
			partida,
			"05",
			"DTE-05-MULTI",
			items_dte=[
				{
					"num_item": 1,
					"tipo_item": 1,
					"codigo": "001",
					"descripcion": "Lomo de res",
					"cantidad": D("4"),
					"venta_gravada": D("40.00"),
					"venta_exenta": D("0"),
					"venta_no_suj": D("0"),
				}
			],
			almacen_ventas="Productos terminados - EP",
		)
		self.assertEqual(len(mapeo["items"]), 2)
		self.assertEqual(mapeo["items"][0]["sales_invoice_item"], "SII-ROW-1")
		self.assertEqual(mapeo["items"][0]["qty"], -2.0)
		self.assertEqual(mapeo["items"][0]["rate"], 10.0)
		self.assertEqual(mapeo["items"][1]["sales_invoice_item"], "SII-ROW-2")
		self.assertEqual(mapeo["items"][1]["qty"], -2.0)
		self.assertEqual(mapeo["items"][1]["rate"], 10.0)

		self.assertEqual(
			validar_filas_producto_factura_venta(
				partida["productos"],
				mapeo["items"],
				almacen_esperado="Productos terminados - EP",
				es_nota_credito=True,
			),
			[],
		)
		alterados = [dict(mapeo["items"][0], sales_invoice_item="SII-OTRA"), mapeo["items"][1]]
		probs = validar_filas_producto_factura_venta(
			partida["productos"],
			alterados,
			almacen_esperado="Productos terminados - EP",
			es_nota_credito=True,
		)
		self.assertEqual(len(probs), 1)
		self.assertIn("SII-ROW-1", probs[0])

	def test_verificar_costo_venta_en_gl_y_sle_rechaza_signo_invertido(self):
		"""Mutación que detecta: usar ``abs()`` sobre ``stock_value_difference`` en vez de comprobar el signo esperado."""
		_, probs_venta_pos = verificar_costo_venta_en_gl_y_sle(
			[
				{"account": CUENTAS_COMPLETAS_INV["costo_venta"], "debit": 21.00, "credit": 0.00},
				{"account": CUENTAS_COMPLETAS_INV["inventario"], "debit": 0.00, "credit": 21.00},
			],
			[{"stock_value_difference": 21.00}],
			cuenta_costo_venta=CUENTAS_COMPLETAS_INV["costo_venta"],
			cuenta_inventario=CUENTAS_COMPLETAS_INV["inventario"],
			es_nota_credito=False,
		)
		self.assertTrue(any("signo positivo" in p for p in probs_venta_pos))

		_, probs_nc_neg = verificar_costo_venta_en_gl_y_sle(
			[
				{"account": CUENTAS_COMPLETAS_INV["costo_venta"], "debit": 0.00, "credit": 14.00},
				{"account": CUENTAS_COMPLETAS_INV["inventario"], "debit": 14.00, "credit": 0.00},
			],
			[{"stock_value_difference": -14.00}],
			cuenta_costo_venta=CUENTAS_COMPLETAS_INV["costo_venta"],
			cuenta_inventario=CUENTAS_COMPLETAS_INV["inventario"],
			es_nota_credito=True,
		)
		self.assertTrue(any("signo negativo" in p for p in probs_nc_neg))

	def test_mapeo_fe_01_varias_lineas_fila_ajuste_conserva_suma_exacta(self):
		"""Mutación que detecta: perder centavos del truncado al repartir una FE (01) con varias líneas de producto."""
		inv = evaluar_productos_inventario(
			"01",
			[
				{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("3"), "uni_medida": 59},
				{"num_item": 2, "tipo_item": 1, "codigo": "002", "cantidad": D("3"), "uni_medida": 59},
			],
			abbr="EP",
			company="Empresa Prueba",
			almacen_ventas="Productos terminados - EP",
			metodo_valuacion_empresa="FIFO",
			productos_info={
				"EP-001": self._prod_info("EP-001", "Producto A"),
				"EP-002": self._prod_info("EP-002", "Producto B"),
			},
			existencias_por_item={"EP-001": D("10"), "EP-002": D("10")},
			tasas_por_item={"EP-001": D("2.00"), "EP-002": D("4.00")},
		)
		# FE: sub_total=21.00, iva=2.42 -> base_ventas = 18.58 (reparto trunca a 2.94*3 + 3.24*3 = 18.54, ajuste 0.04)
		partida = construir_partida_venta(
			"01",
			{
				"sub_total": D("21.00"),
				"iva": D("2.42"),
				"monto_total_operacion": D("21.00"),
				"total_pagar": D("21.00"),
			},
			cuentas=CUENTAS_COMPLETAS_INV,
			inventario=inv,
		)
		mapeo = mapear_partida_a_factura_venta(
			partida,
			"01",
			"DTE-01-MULTI",
			items_dte=[
				{
					"num_item": 1,
					"tipo_item": 1,
					"codigo": "001",
					"descripcion": "Producto A",
					"cantidad": D("3"),
					"venta_gravada": D("10.00"),
					"venta_exenta": D("0"),
					"venta_no_suj": D("0"),
				},
				{
					"num_item": 2,
					"tipo_item": 1,
					"codigo": "002",
					"descripcion": "Producto B",
					"cantidad": D("3"),
					"venta_gravada": D("11.00"),
					"venta_exenta": D("0"),
					"venta_no_suj": D("0"),
				},
			],
			almacen_ventas="Productos terminados - EP",
		)
		self.assertEqual(len(mapeo["items"]), 3)
		self.assertEqual(mapeo["items"][2]["item_name"], CONCEPTO_AJUSTE_VENTAS)
		self.assertEqual(mapeo["items"][2]["rate"], 0.04)
		metodo = "Banker's Rounding (legacy)"
		suma_items = sum(D(f"{flt(f['rate'] * f['qty'], 2, metodo):.2f}") for f in mapeo["items"])
		self.assertEqual(suma_items, D("18.58"))

	def test_crear_factura_venta_rechaza_sin_permiso_item_read_si_hay_inventario(self):
		"""Mutación que detecta: no comprobar ``frappe.has_permission('Item', 'read')`` antes de crear factura con inventario."""
		inv = evaluar_productos_inventario(
			"03",
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("3"), "uni_medida": 59}],
			abbr="EP",
			company="Empresa Prueba",
			almacen_ventas="Productos terminados - EP",
			metodo_valuacion_empresa="FIFO",
			productos_info={"EP-001": self._prod_info("EP-001")},
			existencias_por_item={"EP-001": D("10")},
			tasas_por_item={"EP-001": D("7.00")},
		)
		partida_inv = construir_partida_venta(
			"03",
			{
				"sub_total": D("30.00"),
				"iva": D("3.90"),
				"monto_total_operacion": D("33.90"),
				"total_pagar": D("33.90"),
			},
			cuentas=CUENTAS_COMPLETAS_INV,
			inventario=inv,
		)
		dte_doc = SimpleNamespace(
			name="DTEV-PERM-1",
			company="Empresa Prueba",
			cliente="Cliente Prueba",
			tipo_dte="03",
			numero_control="DTE-03-PERM-1",
			estado="Recibido",
			factura_venta=None,
			periodo="PER-2026-09",
			fecha_emision="2026-09-10",
			hora_emision="09:00:00",
			items=[],
			flags=SimpleNamespace(),
			get=lambda k, default=None: getattr(dte_doc, k, default),
		)
		info_periodo = SimpleNamespace(
			name="PER-2026-09", estado="Abierto", titulo="Septiembre 2026", anio=2026, mes=9
		)

		class _PermErr(Exception):
			pass

		def _throw(msg, exc=None, title=None):
			raise (exc or RuntimeError)(str(msg))

		fake_frappe = SimpleNamespace(
			session=SimpleNamespace(user="manager@example.com"),
			get_roles=MagicMock(return_value=["Accounts Manager"]),
			has_permission=MagicMock(return_value=False),
			PermissionError=_PermErr,
			QueryDeadlockError=RuntimeError,
			db=SimpleNamespace(get_value=MagicMock(), rollback=MagicMock()),
			get_doc=MagicMock(),
			throw=_throw,
		)
		with (
			patch.object(servicio_factura_venta, "frappe", fake_frappe),
			patch.object(servicio_factura_venta, "_", side_effect=lambda t: t),
			patch.object(
				servicio_factura_venta,
				"_leer_cabecera_dte_autorizado",
				return_value=SimpleNamespace(periodo="PER-2026-09"),
			),
			patch.object(
				servicio_factura_venta,
				"_bloquear_periodos",
				return_value={"PER-2026-09": info_periodo},
			),
			patch.object(servicio_factura_venta, "_cargar_dte_bloqueado_coherente", return_value=dte_doc),
			patch.object(
				servicio_factura_venta,
				"calcular_partida_dte_venta",
				return_value=(partida_inv, "USD"),
			),
		):
			with self.assertRaises(_PermErr) as ctx:
				servicio_factura_venta.crear_factura_venta("DTEV-PERM-1")

		self.assertEqual(str(ctx.exception), MENSAJE_SIN_PERMISO_ITEM_INVENTARIO)
		fake_frappe.has_permission.assert_called_once_with("Item", "read")
		fake_frappe.get_doc.assert_not_called()


class TestRegistroYUiFacturaVenta(unittest.TestCase):
	def test_campo_kf_dte_venta_registrado_en_vigentes(self):
		"""Mutación que detecta: olvidar registrar ``CAMPOS_FACTURA_VENTA`` en ``CAMPOS_KF_VIGENTES``."""
		self.assertIn("kf_dte_venta", CAMPOS_KF_VIGENTES["Sales Invoice"])

	def test_doctype_y_js_venta_tienen_factura_venta_y_lote(self):
		"""Mutación que detecta: omitir ``factura_venta`` en el JSON o los botones de factura y lote en los JS."""
		data = json.loads(JSON_DTE_VENTA.read_text(encoding="utf-8"))
		campos = {c["fieldname"]: c for c in data["fields"]}
		self.assertIn("factura_venta", campos)
		self.assertEqual(campos["factura_venta"]["fieldtype"], "Link")
		self.assertEqual(campos["factura_venta"]["options"], "Sales Invoice")
		self.assertEqual(campos["factura_venta"]["read_only"], 1)
		self.assertIn("factura_venta", data["field_order"])
		modificado = datetime.strptime(data["modified"], "%Y-%m-%d %H:%M:%S.%f").date()
		self.assertLessEqual(modificado, date.today())

		js_form = JS_DTE_VENTA.read_text(encoding="utf-8")
		self.assertIn("kontaflow_sv.api.crear_factura_venta", js_form)
		self.assertIn('__("Crear factura de venta")', js_form)
		self.assertIn('__("Ver factura de venta")', js_form)

		js_lista = JS_DTE_VENTA_LISTA.read_text(encoding="utf-8")
		self.assertIn("kontaflow_sv.api.aprobar_lote_dte_venta", js_lista)
		self.assertIn('__("Aprobar en lote")', js_lista)


if __name__ == "__main__":
	unittest.main()
