"""Pruebas unitarias puras (sin base de datos) para factura de venta desde DTE (KF-13.1b parte 2)."""

from __future__ import annotations

import json
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from kontaflow_sv.configuracion.registro_campos import CAMPOS_KF_VIGENTES
from kontaflow_sv.factura_venta.reglas import (
	MENSAJE_IMPORTE_NEGATIVO_VENTA_NO_ADMITIDO,
	ErrorMapeoFactura,
	comparar_factura_venta_con_partida,
	mapear_partida_a_factura_venta,
	validar_campos_factura_venta_dte,
	verificar_cuadre_gl,
	verificar_cxc_en_gl,
)
from kontaflow_sv.partida.venta import construir_partida_venta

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
