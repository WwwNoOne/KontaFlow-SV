"""Pruebas unitarias puras (sin base de datos) para factura de compra desde DTE (KF-10.2)."""

from __future__ import annotations

import unittest
from decimal import Decimal

from frappe.utils.html_utils import clean_html

from kontaflow_sv.configuracion.registro_campos import CAMPOS_KF_VIGENTES
from kontaflow_sv.factura_compra.reglas import (
	MENSAJE_IMPORTE_NEGATIVO_NO_ADMITIDO,
	MENSAJE_PIE_NO_CONTABILIZO,
	ErrorMapeoFactura,
	comparar_factura_con_partida,
	formatear_lista_problemas_html,
	formatear_mensaje_rechazo_contabilizacion,
	mapear_partida_a_factura,
	resolver_posting_date,
	validar_campos_factura_dte,
	verificar_cuadre_gl,
	verificar_cxp_en_gl,
)
from kontaflow_sv.partida.reglas import construir_partida_compra

CUENTAS_COMPLETAS = {
	"gasto": "5101 - Compras - TEST",
	"proveedores": "2101 - Proveedores - TEST",
	"iva_credito": "1105 - IVA Credito - TEST",
	"iva_percibido": "1106 - IVA Percibido - TEST",
	"retencion_iva_por_pagar": "2107 - Retencion IVA - TEST",
	"retencion_renta_por_pagar": "2108 - Retencion Renta - TEST",
}


def _partida_ccf_simple():
	return construir_partida_compra(
		"03",
		{
			"sub_total": Decimal("100.00"),
			"iva": Decimal("13.00"),
			"monto_total_operacion": Decimal("113.00"),
			"total_pagar": Decimal("113.00"),
		},
		cuentas=CUENTAS_COMPLETAS,
	)


class TestMapeoPartidaAFactura(unittest.TestCase):
	def test_ccf_simple(self):
		"""Mutación que detecta: omitir ``items``/``taxes``/``credit_to`` o usar ``uom``/``qty`` incorrectos en CCF."""
		partida = _partida_ccf_simple()
		mapeo = mapear_partida_a_factura(partida, "03", "DTE-03-M001P001-000000000000001")

		self.assertEqual(mapeo["is_return"], 0)
		self.assertEqual(mapeo["credit_to"], CUENTAS_COMPLETAS["proveedores"])
		self.assertEqual(len(mapeo["items"]), 1)
		item = mapeo["items"][0]
		self.assertEqual(item["qty"], 1)
		self.assertEqual(item["rate"], 100.0)
		self.assertEqual(item["expense_account"], CUENTAS_COMPLETAS["gasto"])
		self.assertEqual(item["uom"], "Nos")
		self.assertIn("Compra", item["item_name"])
		self.assertIn("DTE-03-M001P001-000000000000001", item["description"])
		self.assertNotIn("item_code", item)

		self.assertEqual(len(mapeo["taxes"]), 1)
		tax = mapeo["taxes"][0]
		self.assertEqual(tax["charge_type"], "Actual")
		self.assertEqual(tax["category"], "Total")
		self.assertEqual(tax["add_deduct_tax"], "Add")
		self.assertEqual(tax["account_head"], CUENTAS_COMPLETAS["iva_credito"])
		self.assertEqual(tax["tax_amount"], 13.0)

	def test_ccf_con_fovial_percepcion_y_retenciones(self):
		"""Mutación que detecta: enviar FOVIAL a impuestos o invertir ``Add``/``Deduct`` en percepción o retenciones."""
		partida = construir_partida_compra(
			"03",
			{
				"sub_total": Decimal("200.00"),
				"iva": Decimal("26.00"),
				"iva_percibido": Decimal("2.00"),
				"iva_retenido": Decimal("2.00"),
				"retencion_renta": Decimal("20.00"),
				"monto_total_operacion": Decimal("231.50"),
				"total_no_gravado": Decimal("3.50"),
				"total_pagar": Decimal("215.00"),
			},
			tributos=[{"codigo": "D1", "descripcion": "FOVIAL", "valor": Decimal("5.50")}],
			cuentas=CUENTAS_COMPLETAS,
		)
		self.assertEqual(partida["estado"], "cuadrada")

		mapeo = mapear_partida_a_factura(partida, "03", "DTE-03-CTRL-2")
		self.assertEqual(mapeo["is_return"], 0)
		self.assertEqual(len(mapeo["items"]), 3)
		self.assertEqual([i["rate"] for i in mapeo["items"]], [200.0, 5.5, 3.5])
		self.assertTrue(all(i["expense_account"] == CUENTAS_COMPLETAS["gasto"] for i in mapeo["items"]))
		self.assertIn("FOVIAL", mapeo["items"][1]["description"])

		por_cuenta = {t["account_head"]: t for t in mapeo["taxes"]}
		self.assertEqual(len(por_cuenta), 4)
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["iva_credito"]]["add_deduct_tax"], "Add")
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["iva_credito"]]["tax_amount"], 26.0)
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["iva_percibido"]]["add_deduct_tax"], "Add")
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["iva_percibido"]]["tax_amount"], 2.0)
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["retencion_iva_por_pagar"]]["add_deduct_tax"], "Deduct")
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["retencion_iva_por_pagar"]]["tax_amount"], 2.0)
		self.assertEqual(
			por_cuenta[CUENTAS_COMPLETAS["retencion_renta_por_pagar"]]["add_deduct_tax"], "Deduct"
		)
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["retencion_renta_por_pagar"]]["tax_amount"], 20.0)

	def test_nota_credito_05_qty_menos_uno_e_impuestos_negativos(self):
		"""Mutación que detecta: no poner ``is_return=1``, ``qty=-1`` o ``tax_amount`` negativo en la 05."""
		partida = construir_partida_compra(
			"05",
			{
				"sub_total": Decimal("80.00"),
				"iva": Decimal("10.40"),
				"iva_retenido": Decimal("0.80"),
				"monto_total_operacion": Decimal("90.40"),
				"total_pagar": Decimal("89.60"),
			},
			cuentas=CUENTAS_COMPLETAS,
		)
		self.assertEqual(partida["estado"], "cuadrada")

		mapeo = mapear_partida_a_factura(partida, "05", "DTE-05-CTRL-3")
		self.assertEqual(mapeo["is_return"], 1)
		self.assertEqual(mapeo["credit_to"], CUENTAS_COMPLETAS["proveedores"])
		self.assertEqual(len(mapeo["items"]), 1)
		self.assertEqual(mapeo["items"][0]["qty"], -1)
		self.assertEqual(mapeo["items"][0]["rate"], 80.0)

		por_cuenta = {t["account_head"]: t for t in mapeo["taxes"]}
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["iva_credito"]]["add_deduct_tax"], "Add")
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["iva_credito"]]["tax_amount"], -10.4)
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["retencion_iva_por_pagar"]]["add_deduct_tax"], "Deduct")
		self.assertEqual(por_cuenta[CUENTAS_COMPLETAS["retencion_iva_por_pagar"]]["tax_amount"], -0.8)

	def test_fse_14_con_retencion_renta(self):
		"""Mutación que detecta: exigir IVA en FSE o no enviar retención de renta como ``Deduct``."""
		partida = construir_partida_compra(
			"14",
			{
				"sub_total": Decimal("150.00"),
				"retencion_renta": Decimal("15.00"),
				"total_pagar": Decimal("135.00"),
			},
			cuentas=CUENTAS_COMPLETAS,
		)
		self.assertEqual(partida["estado"], "cuadrada")

		mapeo = mapear_partida_a_factura(partida, "14", "DTE-14-CTRL-4")
		self.assertEqual(mapeo["is_return"], 0)
		self.assertEqual(len(mapeo["items"]), 1)
		self.assertEqual(mapeo["items"][0]["qty"], 1)
		self.assertEqual(mapeo["items"][0]["rate"], 150.0)
		self.assertEqual(len(mapeo["taxes"]), 1)
		self.assertEqual(mapeo["taxes"][0]["account_head"], CUENTAS_COMPLETAS["retencion_renta_por_pagar"])
		self.assertEqual(mapeo["taxes"][0]["add_deduct_tax"], "Deduct")
		self.assertEqual(mapeo["taxes"][0]["tax_amount"], 15.0)

	def test_linea_negativa_no_expresable_se_rechaza(self):
		"""Mutación que detecta: admitir ``no_gravado`` negativo en vez de rechazar con el mensaje exigido."""
		partida = construir_partida_compra(
			"03",
			{
				"sub_total": Decimal("100.00"),
				"iva": Decimal("13.00"),
				"monto_total_operacion": Decimal("113.00"),
				"total_no_gravado": Decimal("-5.00"),
				"total_pagar": Decimal("108.00"),
			},
			cuentas=CUENTAS_COMPLETAS,
		)
		self.assertEqual(partida["estado"], "cuadrada")

		with self.assertRaises(ErrorMapeoFactura) as ctx:
			mapear_partida_a_factura(partida, "03", "DTE-03-NEG")
		self.assertEqual(str(ctx.exception), MENSAJE_IMPORTE_NEGATIVO_NO_ADMITIDO)


class TestResolverPostingDate(unittest.TestCase):
	def test_mismo_mes_usa_fecha_emision_y_traslado_usa_primer_dia(self):
		"""Mutación que detecta: usar siempre ``fecha_emision`` o siempre día 1 sin mirar si hubo traslado."""
		self.assertEqual(resolver_posting_date("2026-10-15", 2026, 10), "2026-10-15")
		self.assertEqual(resolver_posting_date("2026-10-15", 2026, 11), "2026-11-01")
		self.assertEqual(resolver_posting_date("2026-12-20", 2027, 1), "2027-01-01")


class TestCompararFacturaConPartida(unittest.TestCase):
	def _factura_ccf_valida(self):
		return {
			"grand_total": 113.00,
			"credit_to": CUENTAS_COMPLETAS["proveedores"],
			"net_total": 100.00,
			"taxes": [
				{
					"account_head": CUENTAS_COMPLETAS["iva_credito"],
					"add_deduct_tax": "Add",
					"category": "Total",
					"tax_amount": 13.00,
				}
			],
		}

	def test_sin_diferencias_devuelve_lista_vacia(self):
		"""Mutación que detecta: falso positivo cuando la factura coincide exactamente con la partida."""
		partida = _partida_ccf_simple()
		self.assertEqual(comparar_factura_con_partida(partida, self._factura_ccf_valida()), [])

	def test_cambiar_solo_cuenta_de_gasto_en_items_no_es_problema(self):
		"""Mutación que detecta: exigir que ``expense_account`` de los ítems coincida con la cuenta original del DTE."""
		partida = _partida_ccf_simple()
		factura = self._factura_ccf_valida()
		factura["items"] = [
			{"expense_account": "5201 - Otra Cuenta Gasto - TEST", "amount": 100.00},
		]
		self.assertEqual(comparar_factura_con_partida(partida, factura), [])

	def test_diferencia_un_centavo_en_grand_total(self):
		"""Mutación que detecta: tolerar diferencias de 0.01 en ``grand_total``."""
		partida = _partida_ccf_simple()
		factura = self._factura_ccf_valida()
		factura["grand_total"] = 113.01
		problemas = comparar_factura_con_partida(partida, factura)
		self.assertEqual(len(problemas), 1)
		self.assertIn("113.01", problemas[0])
		self.assertIn("113.00", problemas[0])

	def test_cuenta_credit_to_distinta(self):
		"""Mutación que detecta: no comprobar que ``credit_to`` coincida con la cuenta de ``proveedores``."""
		partida = _partida_ccf_simple()
		factura = self._factura_ccf_valida()
		factura["credit_to"] = "2109 - Otros Proveedores - TEST"
		problemas = comparar_factura_con_partida(partida, factura)
		self.assertEqual(len(problemas), 1)
		self.assertIn("2109 - Otros Proveedores - TEST", problemas[0])
		self.assertIn(CUENTAS_COMPLETAS["proveedores"], problemas[0])

	def test_diferencia_un_centavo_en_net_total(self):
		"""Mutación que detecta: no comprobar la suma de ``items`` (``net_total``) al centavo."""
		partida = _partida_ccf_simple()
		factura = self._factura_ccf_valida()
		factura["net_total"] = 99.99
		problemas = comparar_factura_con_partida(partida, factura)
		self.assertEqual(len(problemas), 1)
		self.assertIn("99.99", problemas[0])
		self.assertIn("100.00", problemas[0])

	def test_diferencia_un_centavo_en_impuesto(self):
		"""Mutación que detecta: no comprobar el importe de cada papel de impuesto al centavo."""
		partida = _partida_ccf_simple()
		factura = self._factura_ccf_valida()
		factura["taxes"][0]["tax_amount"] = 13.01
		problemas = comparar_factura_con_partida(partida, factura)
		self.assertEqual(len(problemas), 1)
		self.assertIn("13.01", problemas[0])
		self.assertIn("13.00", problemas[0])

	def test_impuesto_no_esperado_en_taxes(self):
		"""Mutación que detecta: ignorar filas ``taxes`` cuya cuenta no pertenece a ningún papel del DTE."""
		partida = _partida_ccf_simple()
		factura = self._factura_ccf_valida()
		factura["taxes"].append(
			{
				"account_head": "2199 - Impuesto Ajeno - TEST",
				"add_deduct_tax": "Add",
				"category": "Total",
				"tax_amount": 1.00,
			}
		)
		problemas = comparar_factura_con_partida(partida, factura)
		self.assertEqual(len(problemas), 1)
		self.assertIn("impuesto no esperado", problemas[0].lower())
		self.assertIn("2199 - Impuesto Ajeno - TEST", problemas[0])

	def test_nota_credito_sin_diferencias(self):
		"""Mutación que detecta: comparar con signos positivos una nota de crédito (05) cuyos totales son negativos."""
		partida = construir_partida_compra(
			"05",
			{
				"sub_total": Decimal("50.00"),
				"iva": Decimal("6.50"),
				"monto_total_operacion": Decimal("56.50"),
				"total_pagar": Decimal("56.50"),
			},
			cuentas=CUENTAS_COMPLETAS,
		)
		factura = {
			"grand_total": -56.50,
			"credit_to": CUENTAS_COMPLETAS["proveedores"],
			"net_total": -50.00,
			"taxes": [
				{
					"account_head": CUENTAS_COMPLETAS["iva_credito"],
					"add_deduct_tax": "Add",
					"category": "Total",
					"tax_amount": -6.50,
				}
			],
		}
		self.assertEqual(comparar_factura_con_partida(partida, factura), [])

		# Mismos importes en positivo (mismo valor absoluto, signo contrario): debe rechazarse
		factura_signo_invertido = {
			"grand_total": 56.50,
			"credit_to": CUENTAS_COMPLETAS["proveedores"],
			"net_total": 50.00,
			"taxes": [
				{
					"account_head": CUENTAS_COMPLETAS["iva_credito"],
					"add_deduct_tax": "Add",
					"category": "Total",
					"tax_amount": 6.50,
				}
			],
		}
		problemas_signo = comparar_factura_con_partida(partida, factura_signo_invertido)
		self.assertEqual(len(problemas_signo), 3)
		self.assertIn("56.50", problemas_signo[0])
		self.assertIn("-56.50", problemas_signo[0])
		self.assertIn("50.00", problemas_signo[1])
		self.assertIn("-50.00", problemas_signo[1])
		self.assertIn("6.50", problemas_signo[2])
		self.assertIn("-6.50", problemas_signo[2])


class TestVerificarCuadreGL(unittest.TestCase):
	def test_gl_cuadrada_normal_y_nota_credito(self):
		"""Mutación que detecta: rechazar asientos cuadrados o fallar al sumar débitos/créditos negativos de una 05."""
		self.assertIsNone(
			verificar_cuadre_gl(
				[
					{"debit": 100.00, "credit": 0.00},
					{"debit": 13.00, "credit": 0.00},
					{"debit": 0.00, "credit": 113.00},
				]
			)
		)
		self.assertIsNone(
			verificar_cuadre_gl(
				[
					{"debit": -100.00, "credit": 0.00},
					{"debit": -13.00, "credit": 0.00},
					{"debit": 0.00, "credit": -113.00},
				]
			)
		)

	def test_gl_descuadrada_emite_mensaje_redondeo(self):
		"""Mutación que detecta: no detectar diferencias menores a $0.50 antes del redondeo de ERPNext."""
		error = verificar_cuadre_gl(
			[
				{"debit": 100.05, "credit": 0.00},
				{"debit": 13.00, "credit": 0.00},
				{"debit": 0.00, "credit": 113.00},
			]
		)
		self.assertIsNotNone(error)
		self.assertIn("113.05", error)
		self.assertIn("113.00", error)
		self.assertIn("0.05", error)
		self.assertIn("ERPNext la habría llevado a la cuenta de redondeo", error)


class TestVerificarCxpEnGL(unittest.TestCase):
	def test_cxp_e_impuestos_coinciden_en_gl(self):
		"""Mutación que detecta: falso positivo en ``verificar_cxp_en_gl`` cuando el GL coincide con la partida."""
		partida = _partida_ccf_simple()
		gl = [
			{"account": CUENTAS_COMPLETAS["gasto"], "debit": 100.00, "credit": 0.00},
			{"account": CUENTAS_COMPLETAS["iva_credito"], "debit": 13.00, "credit": 0.00},
			{"account": CUENTAS_COMPLETAS["proveedores"], "debit": 0.00, "credit": 113.00},
		]
		self.assertEqual(
			verificar_cxp_en_gl(partida, gl, credit_to=CUENTAS_COMPLETAS["proveedores"]),
			[],
		)

	def test_cxp_reducido_por_linea_de_redondeo_en_gl(self):
		"""Mutación que detecta: no comprobar en el GL el abono neto a Proveedores (redondeo en 100.31 + 13.04)."""
		partida = construir_partida_compra(
			"03",
			{
				"sub_total": Decimal("100.31"),
				"iva": Decimal("13.04"),
				"monto_total_operacion": Decimal("113.35"),
				"total_pagar": Decimal("113.35"),
			},
			cuentas=CUENTAS_COMPLETAS,
		)
		gl = [
			{"account": CUENTAS_COMPLETAS["gasto"], "debit": 100.31, "credit": 0.00},
			{"account": CUENTAS_COMPLETAS["iva_credito"], "debit": 13.04, "credit": 0.00},
			{"account": CUENTAS_COMPLETAS["proveedores"], "debit": 0.00, "credit": 113.00},
			{"account": "5999 - Redondeo - TEST", "debit": 0.00, "credit": 0.35},
		]
		problemas = verificar_cxp_en_gl(partida, gl, credit_to=CUENTAS_COMPLETAS["proveedores"])
		self.assertEqual(len(problemas), 1)
		self.assertIn("La factura abona a Proveedores 113.00 y el DTE dice 113.35", problemas[0])

	def test_nota_credito_con_signo_en_gl(self):
		"""Mutación que detecta: comparar Proveedores en valor absoluto o ignorar el signo de la nota de crédito (05)."""
		partida = construir_partida_compra(
			"05",
			{
				"sub_total": Decimal("50.00"),
				"iva": Decimal("6.50"),
				"monto_total_operacion": Decimal("56.50"),
				"total_pagar": Decimal("56.50"),
			},
			cuentas=CUENTAS_COMPLETAS,
		)
		gl_ok = [
			{"account": CUENTAS_COMPLETAS["gasto"], "debit": 0.00, "credit": 50.00},
			{"account": CUENTAS_COMPLETAS["iva_credito"], "debit": 0.00, "credit": 6.50},
			{"account": CUENTAS_COMPLETAS["proveedores"], "debit": 56.50, "credit": 0.00},
		]
		self.assertEqual(
			verificar_cxp_en_gl(partida, gl_ok, credit_to=CUENTAS_COMPLETAS["proveedores"]),
			[],
		)

		gl_mal = [
			{"account": CUENTAS_COMPLETAS["gasto"], "debit": 0.00, "credit": 50.00},
			{"account": CUENTAS_COMPLETAS["iva_credito"], "debit": 0.00, "credit": 6.50},
			{"account": CUENTAS_COMPLETAS["proveedores"], "debit": 56.00, "credit": 0.00},
			{"account": "5999 - Redondeo - TEST", "debit": 0.50, "credit": 0.00},
		]
		problemas = verificar_cxp_en_gl(partida, gl_mal, credit_to=CUENTAS_COMPLETAS["proveedores"])
		self.assertEqual(len(problemas), 1)
		self.assertIn("La factura abona a Proveedores -56.00 y el DTE dice -56.50", problemas[0])

		# Misma magnitud con signo invertido (como si fuera CCF en lugar de NC): fallaría si se comparara con abs()
		gl_signo_invertido = [
			{"account": CUENTAS_COMPLETAS["gasto"], "debit": 50.00, "credit": 0.00},
			{"account": CUENTAS_COMPLETAS["iva_credito"], "debit": 6.50, "credit": 0.00},
			{"account": CUENTAS_COMPLETAS["proveedores"], "debit": 0.00, "credit": 56.50},
		]
		problemas_signo = verificar_cxp_en_gl(
			partida, gl_signo_invertido, credit_to=CUENTAS_COMPLETAS["proveedores"]
		)
		self.assertEqual(len(problemas_signo), 2)
		self.assertIn("La factura abona a Proveedores 56.50 y el DTE dice -56.50.", problemas_signo[0])
		self.assertIn("6.50", problemas_signo[1])
		self.assertIn("-6.50", problemas_signo[1])

	def test_impuesto_en_gl_no_coincide_con_partida(self):
		"""Mutación que detecta: no comprobar en el GL la suma neta de cada papel de impuesto."""
		partida = _partida_ccf_simple()
		gl = [
			{"account": CUENTAS_COMPLETAS["gasto"], "debit": 100.10, "credit": 0.00},
			{"account": CUENTAS_COMPLETAS["iva_credito"], "debit": 12.90, "credit": 0.00},
			{"account": CUENTAS_COMPLETAS["proveedores"], "debit": 0.00, "credit": 113.00},
		]
		problemas = verificar_cxp_en_gl(partida, gl, credit_to=CUENTAS_COMPLETAS["proveedores"])
		self.assertEqual(len(problemas), 1)
		self.assertIn("12.90", problemas[0])
		self.assertIn("13.00", problemas[0])
		self.assertIn(CUENTAS_COMPLETAS["iva_credito"], problemas[0])


class TestValidarCamposFacturaDTE(unittest.TestCase):
	def _factura_base(self):
		return {
			"disable_rounded_total": 1,
			"rounding_adjustment": 0,
			"is_paid": 0,
			"write_off_amount": 0,
			"apply_tds": 0,
			"discount_amount": 0,
			"advances": [],
			"posting_date": "2026-10-15",
		}

	def test_campos_validos_no_generan_problemas(self):
		"""Mutación que detecta: falso positivo en ``validar_campos_factura_dte`` cuando todos los campos cumplen."""
		problemas = validar_campos_factura_dte(
			self._factura_base(),
			fecha_inicio_periodo="2026-10-01",
			fecha_fin_periodo="2026-10-31",
			titulo_periodo="Octubre 2026",
		)
		self.assertEqual(problemas, [])

	def test_rechaza_tds_descuento_y_anticipos(self):
		"""Mutación que detecta: omitir la comprobación de ``apply_tds``, ``discount_amount`` o ``advances``."""
		factura = self._factura_base()
		factura["apply_tds"] = 1
		factura["discount_amount"] = 5.00
		factura["advances"] = [{"allocated_amount": 10.00}]
		problemas = validar_campos_factura_dte(factura)
		texto = "\n".join(problemas)
		self.assertEqual(len(problemas), 3)
		self.assertIn("Apply Tax Withholding", texto)
		self.assertIn("Descuento adicional", texto)
		self.assertIn("Anticipos", texto)


class TestFormatearMensajeRechazoHTML(unittest.TestCase):
	def test_formato_rechazo_contabilizacion_escapa_html_y_agrega_pie(self):
		"""Mutación que detecta: devolver texto con ``\\n`` en vez de ``<ul>/<li>/<p>`` o no escapar HTML."""
		resultado = formatear_mensaje_rechazo_contabilizacion(["Primer problema", "Cuenta <b>& Proveedor"])
		self.assertIn("<ul>", resultado)
		self.assertIn("</ul>", resultado)
		self.assertEqual(resultado.count("<li>"), 2)
		self.assertIn("<li>Primer problema</li>", resultado)
		self.assertIn("<li>Cuenta &lt;b&gt;&amp; Proveedor</li>", resultado)
		self.assertNotIn("<b>&", resultado)
		self.assertTrue(resultado.endswith(f"<p>{MENSAJE_PIE_NO_CONTABILIZO}</p>"))

	def test_formato_lista_problemas_sin_pie_escapa_html(self):
		"""Mutación que detecta: no escapar HTML o añadir ``<p>`` vacío al formatear problemas de partida."""
		resultado = formatear_lista_problemas_html(["Falta cuenta <b>& IVA", "Partida descuadrada"])
		self.assertEqual(
			resultado,
			"<ul><li>Falta cuenta &lt;b&gt;&amp; IVA</li><li>Partida descuadrada</li></ul>",
		)
		self.assertNotIn("<p>", resultado)

	def test_mensaje_rechazo_conserva_lista_despues_de_clean_html(self):
		"""Mutación que detecta: emitir HTML que frappe.utils.html_utils.clean_html elimine o deforme."""
		resultado = formatear_mensaje_rechazo_contabilizacion(
			["El total de la factura (113.01) no coincide con el DTE (113.00).", "Cuenta <script>x</script>"]
		)
		limpio = clean_html(resultado)
		self.assertIn("<ul>", limpio)
		self.assertIn("</ul>", limpio)
		self.assertEqual(limpio.count("<li>"), 2)
		self.assertIn("<li>El total de la factura (113.01) no coincide con el DTE (113.00).</li>", limpio)
		self.assertIn(f"<p>{MENSAJE_PIE_NO_CONTABILIZO}</p>", limpio)
		self.assertNotIn("<script>", limpio)


class TestRegistroCamposFacturaCompra(unittest.TestCase):
	def test_kf_dte_compra_registrado_en_vigentes(self):
		"""Mutación que detecta: olvidar registrar ``CAMPOS_FACTURA_COMPRA`` en ``registro_campos.py``."""
		self.assertIn("kf_dte_compra", CAMPOS_KF_VIGENTES.get("Purchase Invoice", frozenset()))


if __name__ == "__main__":
	unittest.main()
