"""Pruebas unitarias puras de la vista previa de partida de compra (KF-10.1)."""

from __future__ import annotations

import unittest
from decimal import Decimal

from kontaflow_sv.partida.reglas import (
	ESTADO_CUADRADA,
	ESTADO_DESCUADRADA,
	ESTADO_INCOMPLETA,
	MENSAJE_GASTO_POR_CLASIFICAR,
	MENSAJE_SIN_PROVEEDOR,
	construir_partida_compra,
	resolver_cuenta_gasto,
)

D = Decimal

CUENTAS_COMPLETAS = {
	"gasto": "5101 - Gastos de operación - EP",
	"iva_credito": "110600 - IVA crédito fiscal - EP",
	"iva_percibido": "110602 - IVA percibido 1 % - EP",
	"proveedores": "2101 - Proveedores locales - EP",
	"retencion_iva_por_pagar": "210301 - Retención IVA 1 % por pagar - EP",
	"retencion_renta_por_pagar": "210302 - Retención renta por pagar - EP",
}


def _por_clave(partida: dict) -> dict[str, dict]:
	return {linea["clave"]: linea for linea in partida["lineas"]}


class TestPartidaCompraReglas(unittest.TestCase):
	def test_ccf_simple_debe_gasto_e_iva_haber_cxp_cuadrada(self):
		"""Mutación que detecta: invertir Debe/Haber, omitir IVA o usar otro importe para gasto/CxP."""
		partida = construir_partida_compra(
			"03",
			{
				"sub_total": D("137.40"),
				"iva": D("17.86"),
				"monto_total_operacion": D("155.26"),
				"total_pagar": D("155.26"),
			},
			[{"codigo": "20", "descripcion": "IVA 13 %", "valor": D("17.86")}],
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertTrue(partida["cuadra"])
		self.assertTrue(partida["completa"])
		self.assertEqual(partida["problemas"], [])
		self.assertEqual(partida["avisos"], [])
		self.assertEqual(partida["total_debe"], D("155.26"))
		self.assertEqual(partida["total_haber"], D("155.26"))

		lineas = _por_clave(partida)
		self.assertEqual(set(lineas), {"gasto", "iva_credito", "proveedores"})
		self.assertEqual(lineas["gasto"]["cuenta"], CUENTAS_COMPLETAS["gasto"])
		self.assertEqual(lineas["gasto"]["debe"], D("137.40"))
		self.assertEqual(lineas["gasto"]["haber"], D("0.00"))
		self.assertEqual(lineas["iva_credito"]["cuenta"], CUENTAS_COMPLETAS["iva_credito"])
		self.assertEqual(lineas["iva_credito"]["debe"], D("17.86"))
		self.assertEqual(lineas["iva_credito"]["haber"], D("0.00"))
		self.assertEqual(lineas["proveedores"]["cuenta"], CUENTAS_COMPLETAS["proveedores"])
		self.assertEqual(lineas["proveedores"]["debe"], D("0.00"))
		self.assertEqual(lineas["proveedores"]["haber"], D("155.26"))

	def test_ccf_con_fovial_cotrans_y_tributo_informativo_excluido(self):
		"""Mutación que detecta: omitir tributos sumables (D1/C8), mandarlos a otra cuenta o incluir tributos informativos."""
		partida = construir_partida_compra(
			"03",
			{
				"sub_total": D("82.50"),
				"iva": D("10.73"),
				"monto_total_operacion": D("96.83"),
				"total_pagar": D("96.83"),
			},
			[
				{"codigo": "20", "descripcion": "IVA 13 %", "valor": D("10.73")},
				{"codigo": "D1", "descripcion": "FOVIAL", "valor": D("2.40")},
				{"codigo": "C8", "descripcion": "COTRANS", "valor": D("1.20")},
				{"codigo": "C5", "descripcion": "Impuesto ad-valorem informativo", "valor": D("5.00")},
			],
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertTrue(partida["cuadra"])
		self.assertEqual(partida["total_debe"], D("96.83"))
		self.assertEqual(partida["total_haber"], D("96.83"))

		lineas = _por_clave(partida)
		self.assertIn("tributo_D1", lineas)
		self.assertIn("tributo_C8", lineas)
		self.assertNotIn("tributo_C5", lineas)
		self.assertNotIn("tributo_20", lineas)

		self.assertEqual(lineas["tributo_D1"]["cuenta"], CUENTAS_COMPLETAS["gasto"])
		self.assertEqual(lineas["tributo_D1"]["debe"], D("2.40"))
		self.assertEqual(lineas["tributo_D1"]["haber"], D("0.00"))
		self.assertIn("FOVIAL", lineas["tributo_D1"]["concepto"])
		self.assertIn("D1", lineas["tributo_D1"]["concepto"])

		self.assertEqual(lineas["tributo_C8"]["cuenta"], CUENTAS_COMPLETAS["gasto"])
		self.assertEqual(lineas["tributo_C8"]["debe"], D("1.20"))
		self.assertEqual(lineas["tributo_C8"]["haber"], D("0.00"))
		self.assertIn("COTRANS", lineas["tributo_C8"]["concepto"])
		self.assertIn("C8", lineas["tributo_C8"]["concepto"])

	def test_ccf_con_percepcion_retencion_iva_y_retencion_renta_v3(self):
		"""Mutación que detecta: poner percepción en Haber o retenciones en Debe, o cruzar sus cuentas."""
		# sub_total 250 + iva 32.50 = monto_total_operacion 282.50
		# total_pagar = 282.50 + 2.50 (percepción) - 3.10 (ret IVA) - 25.00 (ret renta) = 256.90
		# Debe = 250 + 32.50 + 2.50 = 285.00; Haber = 256.90 + 3.10 + 25.00 = 285.00
		partida = construir_partida_compra(
			"03",
			{
				"sub_total": D("250.00"),
				"iva": D("32.50"),
				"iva_percibido": D("2.50"),
				"iva_retenido": D("3.10"),
				"retencion_renta": D("25.00"),
				"monto_total_operacion": D("282.50"),
				"total_pagar": D("256.90"),
			},
			[{"codigo": "20", "descripcion": "IVA 13 %", "valor": D("32.50")}],
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertEqual(partida["total_debe"], D("285.00"))
		self.assertEqual(partida["total_haber"], D("285.00"))

		lineas = _por_clave(partida)
		self.assertEqual(lineas["iva_percibido"]["cuenta"], CUENTAS_COMPLETAS["iva_percibido"])
		self.assertEqual(lineas["iva_percibido"]["debe"], D("2.50"))
		self.assertEqual(lineas["iva_percibido"]["haber"], D("0.00"))

		self.assertEqual(
			lineas["retencion_iva_por_pagar"]["cuenta"], CUENTAS_COMPLETAS["retencion_iva_por_pagar"]
		)
		self.assertEqual(lineas["retencion_iva_por_pagar"]["debe"], D("0.00"))
		self.assertEqual(lineas["retencion_iva_por_pagar"]["haber"], D("3.10"))

		self.assertEqual(
			lineas["retencion_renta_por_pagar"]["cuenta"], CUENTAS_COMPLETAS["retencion_renta_por_pagar"]
		)
		self.assertEqual(lineas["retencion_renta_por_pagar"]["debe"], D("0.00"))
		self.assertEqual(lineas["retencion_renta_por_pagar"]["haber"], D("25.00"))

	def test_total_no_gravado_positivo_va_al_debe_y_negativo_pasa_al_haber(self):
		"""Mutación que detecta: no mover un ``total_no_gravado`` negativo al Haber con valor absoluto."""
		partida_pos = construir_partida_compra(
			"03",
			{
				"sub_total": D("100.00"),
				"iva": D("13.00"),
				"monto_total_operacion": D("113.00"),
				"total_no_gravado": D("7.25"),
				"total_pagar": D("120.25"),
			},
			(),
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)
		self.assertEqual(partida_pos["estado"], ESTADO_CUADRADA)
		lineas_pos = _por_clave(partida_pos)
		self.assertEqual(lineas_pos["no_gravado"]["cuenta"], CUENTAS_COMPLETAS["gasto"])
		self.assertEqual(lineas_pos["no_gravado"]["debe"], D("7.25"))
		self.assertEqual(lineas_pos["no_gravado"]["haber"], D("0.00"))

		partida_neg = construir_partida_compra(
			"03",
			{
				"sub_total": D("100.00"),
				"iva": D("13.00"),
				"monto_total_operacion": D("113.00"),
				"total_no_gravado": D("-4.35"),
				"total_pagar": D("108.65"),
			},
			(),
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)
		self.assertEqual(partida_neg["estado"], ESTADO_CUADRADA)
		self.assertEqual(partida_neg["total_debe"], D("113.00"))
		self.assertEqual(partida_neg["total_haber"], D("113.00"))
		lineas_neg = _por_clave(partida_neg)
		self.assertEqual(lineas_neg["no_gravado"]["cuenta"], CUENTAS_COMPLETAS["gasto"])
		self.assertEqual(lineas_neg["no_gravado"]["debe"], D("0.00"))
		self.assertEqual(lineas_neg["no_gravado"]["haber"], D("4.35"))

	def test_compra_exenta_sin_iva_no_genera_linea_de_iva(self):
		"""Mutación que detecta: emitir líneas con importe cero (p. ej. IVA 0.00)."""
		partida = construir_partida_compra(
			"03",
			{
				"sub_total": D("64.80"),
				"iva": D("0.00"),
				"monto_total_operacion": D("64.80"),
				"total_pagar": D("64.80"),
			},
			(),
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		lineas = _por_clave(partida)
		self.assertNotIn("iva_credito", lineas)
		self.assertEqual(set(lineas), {"gasto", "proveedores"})

	def test_nota_credito_05_invierte_todas_las_lineas_y_cuadra(self):
		"""Mutación que detecta: no aplicar ``signo('05') == -1`` o invertir solo algunas líneas."""
		partida = construir_partida_compra(
			"05",
			{
				"sub_total": D("45.00"),
				"iva": D("5.85"),
				"monto_total_operacion": D("50.85"),
				"total_pagar": D("50.85"),
			},
			(),
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertTrue(partida["cuadra"])
		self.assertEqual(partida["total_debe"], D("50.85"))
		self.assertEqual(partida["total_haber"], D("50.85"))

		lineas = _por_clave(partida)
		self.assertEqual(lineas["proveedores"]["debe"], D("50.85"))
		self.assertEqual(lineas["proveedores"]["haber"], D("0.00"))
		self.assertEqual(lineas["gasto"]["debe"], D("0.00"))
		self.assertEqual(lineas["gasto"]["haber"], D("45.00"))
		self.assertEqual(lineas["iva_credito"]["debe"], D("0.00"))
		self.assertEqual(lineas["iva_credito"]["haber"], D("5.85"))

	def test_nota_debito_06_mantiene_sentido_positivo_como_ccf(self):
		"""Mutación que detecta: invertir la nota de débito (06) como si fuera nota de crédito."""
		partida = construir_partida_compra(
			"06",
			{
				"sub_total": D("31.00"),
				"iva": D("4.03"),
				"monto_total_operacion": D("35.03"),
				"total_pagar": D("35.03"),
			},
			(),
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		lineas = _por_clave(partida)
		self.assertEqual(lineas["gasto"]["debe"], D("31.00"))
		self.assertEqual(lineas["iva_credito"]["debe"], D("4.03"))
		self.assertEqual(lineas["proveedores"]["haber"], D("35.03"))

	def test_fse_14_con_retencion_de_renta_sin_iva(self):
		"""Mutación que detecta: generar línea de IVA en FSE o poner retención de renta en Debe."""
		partida = construir_partida_compra(
			"14",
			{
				"sub_total": D("180.00"),
				"iva": D("0.00"),
				"retencion_renta": D("18.00"),
				"monto_total_operacion": D("180.00"),
				"total_pagar": D("162.00"),
			},
			(),
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertEqual(partida["total_debe"], D("180.00"))
		self.assertEqual(partida["total_haber"], D("180.00"))
		lineas = _por_clave(partida)
		self.assertEqual(set(lineas), {"gasto", "proveedores", "retencion_renta_por_pagar"})
		self.assertEqual(lineas["gasto"]["debe"], D("180.00"))
		self.assertEqual(lineas["proveedores"]["haber"], D("162.00"))
		self.assertEqual(lineas["retencion_renta_por_pagar"]["haber"], D("18.00"))

	def test_descuadre_por_total_pagar_incoherente_informa_cifras_e_identidad(self):
		"""Mutación que detecta: cuadrar automáticamente, omitir la diferencia o no informar la identidad de ``total_pagar``."""
		partida = construir_partida_compra(
			"03",
			{
				"sub_total": D("100.00"),
				"iva": D("13.00"),
				"monto_total_operacion": D("113.00"),
				"total_pagar": D("112.50"),
			},
			(),
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)

		self.assertEqual(partida["estado"], ESTADO_DESCUADRADA)
		self.assertFalse(partida["cuadra"])
		self.assertEqual(partida["total_debe"], D("113.00"))
		self.assertEqual(partida["total_haber"], D("112.50"))
		self.assertEqual(len(partida["problemas"]), 2)
		self.assertIn("113.00", partida["problemas"][0])
		self.assertIn("112.50", partida["problemas"][0])
		self.assertIn("0.50", partida["problemas"][0])
		self.assertIn("total a pagar del DTE (112.50)", partida["problemas"][1])
		self.assertIn("(113.00)", partida["problemas"][1])

	def test_descuadre_por_monto_total_operacion_un_centavo_informa_primera_identidad(self):
		"""Mutación que detecta: tolerar 0.01 en la vista previa o no comprobar la primera identidad."""
		# sub_total + iva = 113.00, pero monto_total_operacion = 113.01 (el parser tolera 0.01)
		# y total_pagar = 113.01 (coincide con monto_total_operacion, así que falla solo la primera identidad).
		partida = construir_partida_compra(
			"03",
			{
				"sub_total": D("100.00"),
				"iva": D("13.00"),
				"monto_total_operacion": D("113.01"),
				"total_pagar": D("113.01"),
			},
			(),
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)

		self.assertEqual(partida["estado"], ESTADO_DESCUADRADA)
		self.assertFalse(partida["cuadra"])
		self.assertEqual(len(partida["problemas"]), 2)
		self.assertIn("0.01", partida["problemas"][0])
		self.assertIn("monto total de la operación del DTE (113.01)", partida["problemas"][1])
		self.assertIn("(113.00)", partida["problemas"][1])

	def test_descuadre_fse_14_informa_identidad_fse(self):
		"""Mutación que detecta: aplicar identidades de CCF en lugar de la identidad de FSE (14)."""
		partida = construir_partida_compra(
			"14",
			{
				"sub_total": D("200.00"),
				"retencion_renta": D("20.00"),
				"monto_total_operacion": D("200.00"),
				"total_pagar": D("180.01"),
			},
			(),
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)

		self.assertEqual(partida["estado"], ESTADO_DESCUADRADA)
		self.assertEqual(len(partida["problemas"]), 2)
		self.assertIn("180.01", partida["problemas"][1])
		self.assertIn("180.00", partida["problemas"][1])

	def test_falta_cuenta_con_importe_marca_incompleta_y_cero_no_genera_problema(self):
		"""Mutación que detecta: exigir cuentas cuyo importe es cero o no marcar incompleta cuando falta una cuenta usada."""
		cuentas_sin_percepcion = {**CUENTAS_COMPLETAS, "iva_percibido": None}

		# Con iva_percibido = 0: no hay problema y queda cuadrada.
		partida_ok = construir_partida_compra(
			"03",
			{
				"sub_total": D("50.00"),
				"iva": D("6.50"),
				"iva_percibido": D("0.00"),
				"monto_total_operacion": D("56.50"),
				"total_pagar": D("56.50"),
			},
			(),
			cuentas_sin_percepcion,
			origen_gasto="proveedor",
		)
		self.assertEqual(partida_ok["estado"], ESTADO_CUADRADA)
		self.assertTrue(partida_ok["completa"])
		self.assertEqual(partida_ok["problemas"], [])

		# Con iva_percibido > 0: queda incompleta y nombra el papel.
		partida_inc = construir_partida_compra(
			"03",
			{
				"sub_total": D("50.00"),
				"iva": D("6.50"),
				"iva_percibido": D("0.50"),
				"monto_total_operacion": D("56.50"),
				"total_pagar": D("57.00"),
			},
			(),
			cuentas_sin_percepcion,
			origen_gasto="proveedor",
		)
		self.assertEqual(partida_inc["estado"], ESTADO_INCOMPLETA)
		self.assertTrue(partida_inc["cuadra"])
		self.assertFalse(partida_inc["completa"])
		self.assertIsNone(_por_clave(partida_inc)["iva_percibido"]["cuenta"])
		self.assertEqual(len(partida_inc["problemas"]), 1)
		self.assertIn("IVA percibido (1 %)", partida_inc["problemas"][0])
		self.assertIn("Cuentas SV", partida_inc["problemas"][0])

	def test_descuadrada_gana_sobre_incompleta_y_conserva_problemas_de_cuentas(self):
		"""Mutación que detecta: devolver ``incompleta`` cuando también falla el cuadre u omitir cuentas faltantes."""
		cuentas_sin_iva = {**CUENTAS_COMPLETAS, "iva_credito": None}
		partida = construir_partida_compra(
			"03",
			{
				"sub_total": D("100.00"),
				"iva": D("13.00"),
				"monto_total_operacion": D("113.00"),
				"total_pagar": D("112.00"),
			},
			(),
			cuentas_sin_iva,
			origen_gasto="proveedor",
		)

		self.assertEqual(partida["estado"], ESTADO_DESCUADRADA)
		self.assertFalse(partida["cuadra"])
		self.assertFalse(partida["completa"])
		self.assertTrue(any("IVA crédito fiscal" in p for p in partida["problemas"]))

	def test_redondeo_round_half_up_antes_de_sumar(self):
		"""Mutación que detecta: usar ROUND_HALF_EVEN o sumar antes de redondear a 2 decimales."""
		# 10.005 -> 10.01 con ROUND_HALF_UP (con ROUND_HALF_EVEN sería 10.00)
		# 1.305 -> 1.31 con ROUND_HALF_UP (con ROUND_HALF_EVEN sería 1.30)
		# Suma antes de redondear sería 11.31; redondeando antes es 10.01 + 1.31 = 11.32.
		partida = construir_partida_compra(
			"03",
			{
				"sub_total": D("10.005"),
				"iva": D("1.305"),
				"monto_total_operacion": D("11.32"),
				"total_pagar": D("11.32"),
			},
			(),
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertEqual(partida["total_debe"], D("11.32"))
		self.assertEqual(partida["total_haber"], D("11.32"))
		lineas = _por_clave(partida)
		self.assertEqual(lineas["gasto"]["debe"], D("10.01"))
		self.assertEqual(lineas["iva_credito"]["debe"], D("1.31"))

	def test_avisos_sin_proveedor_gastos_por_clasificar_y_tributo_desconocido(self):
		"""Mutación que detecta: omitir alguno de los tres avisos o clasificarlos como problemas."""
		# Caso 1: proveedor sin cuenta -> aviso «Gastos por clasificar»
		p_clasificar = construir_partida_compra(
			"03",
			{
				"sub_total": D("40.00"),
				"iva": D("5.20"),
				"monto_total_operacion": D("45.20"),
				"total_pagar": D("45.20"),
			},
			(),
			CUENTAS_COMPLETAS,
			origen_gasto="por_clasificar",
			tiene_proveedor=True,
		)
		self.assertEqual(p_clasificar["estado"], ESTADO_CUADRADA)
		self.assertEqual(p_clasificar["problemas"], [])
		self.assertEqual(p_clasificar["avisos"], [MENSAJE_GASTO_POR_CLASIFICAR])

		# Caso 2: sin proveedor + tributo con código desconocido
		p_sin_prov = construir_partida_compra(
			"03",
			{
				"sub_total": D("40.00"),
				"iva": D("5.20"),
				"monto_total_operacion": D("46.70"),
				"total_pagar": D("46.70"),
			},
			[{"codigo": "Z9", "descripcion": "Tasa especial", "valor": D("1.50")}],
			CUENTAS_COMPLETAS,
			origen_gasto="por_clasificar",
			tiene_proveedor=False,
		)
		self.assertEqual(p_sin_prov["estado"], ESTADO_CUADRADA)
		self.assertEqual(p_sin_prov["problemas"], [])
		self.assertIn(MENSAJE_SIN_PROVEEDOR, p_sin_prov["avisos"])
		self.assertNotIn(MENSAJE_GASTO_POR_CLASIFICAR, p_sin_prov["avisos"])
		self.assertTrue(any("Z9" in aviso for aviso in p_sin_prov["avisos"]))
		self.assertEqual(_por_clave(p_sin_prov)["tributo_Z9"]["debe"], D("1.50"))

	def test_resolver_cuenta_gasto_punto_de_enganche(self):
		"""Mutación que detecta: ignorar ``tiene_proveedor=False`` o invertir prioridad proveedor/por clasificar."""
		res_prov = resolver_cuenta_gasto("5101 - Gasto A - EP", "5999 - Por clasificar - EP")
		self.assertEqual(res_prov, {"cuenta": "5101 - Gasto A - EP", "origen": "proveedor"})

		res_sin_prov = resolver_cuenta_gasto(
			"5101 - Gasto A - EP",
			"5999 - Por clasificar - EP",
			tiene_proveedor=False,
		)
		self.assertEqual(res_sin_prov, {"cuenta": "5999 - Por clasificar - EP", "origen": "por_clasificar"})

		res_vacio = resolver_cuenta_gasto(None, None)
		self.assertIsNone(res_vacio["cuenta"])
		self.assertIsNone(res_vacio["origen"])

	def test_debe_igual_haber_pero_identidad_dte_falla_marca_descuadrada(self):
		"""Mutación que detecta: comprobar las identidades del DTE solo cuando Debe != Haber."""
		# Escenario: sub_total 100.00 + IVA 13.00 = 113.00, pero monto_total_operacion = 113.01
		# y total_pagar = 113.00. Debe = Haber = 113.00, pero el DTE no coincide al centavo.
		partida = construir_partida_compra(
			"03",
			{
				"sub_total": D("100.00"),
				"iva": D("13.00"),
				"monto_total_operacion": D("113.01"),
				"total_pagar": D("113.00"),
			},
			[{"codigo": "20", "descripcion": "IVA 13 %", "valor": D("13.00")}],
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)

		self.assertEqual(partida["estado"], ESTADO_DESCUADRADA)
		self.assertFalse(partida["cuadra"])
		self.assertEqual(partida["total_debe"], D("113.00"))
		self.assertEqual(partida["total_haber"], D("113.00"))
		self.assertEqual(len(partida["problemas"]), 3)
		self.assertEqual(
			partida["problemas"][0],
			"La partida cuadra, pero no coincide al centavo con el DTE. Revise el DTE antes de contabilizar.",
		)
		self.assertIn("monto total de la operación del DTE (113.01)", partida["problemas"][1])
		self.assertIn("(113.00)", partida["problemas"][1])
		self.assertIn("total a pagar del DTE (113.00)", partida["problemas"][2])
		self.assertIn("(113.01)", partida["problemas"][2])

	def test_fse_14_con_tributos_sumables_cuenta_tributo_en_identidad(self):
		"""Mutación que detecta: no incluir los tributos sumables en la identidad del FSE (14)."""
		tributos_fse = [{"codigo": "D1", "descripcion": "FOVIAL", "valor": D("2.40")}]

		# Cuadrada: sub_total 180.00 + D1 2.40 - retencion_renta 18.00 = total_pagar 164.40.
		partida_ok = construir_partida_compra(
			"14",
			{
				"sub_total": D("180.00"),
				"iva": D("0.00"),
				"retencion_renta": D("18.00"),
				"monto_total_operacion": D("182.40"),
				"total_pagar": D("164.40"),
			},
			tributos_fse,
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)
		self.assertEqual(partida_ok["estado"], ESTADO_CUADRADA)
		self.assertTrue(partida_ok["cuadra"])
		self.assertEqual(partida_ok["problemas"], [])
		self.assertEqual(partida_ok["total_debe"], D("182.40"))
		self.assertEqual(partida_ok["total_haber"], D("182.40"))
		self.assertEqual(_por_clave(partida_ok)["tributo_D1"]["debe"], D("2.40"))

		# Descuadrada: total_pagar omite el tributo (162.00 en vez de 164.40).
		partida_bad = construir_partida_compra(
			"14",
			{
				"sub_total": D("180.00"),
				"iva": D("0.00"),
				"retencion_renta": D("18.00"),
				"monto_total_operacion": D("182.40"),
				"total_pagar": D("162.00"),
			},
			tributos_fse,
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)
		self.assertEqual(partida_bad["estado"], ESTADO_DESCUADRADA)
		self.assertFalse(partida_bad["cuadra"])
		self.assertEqual(len(partida_bad["problemas"]), 2)
		self.assertIn("162.00", partida_bad["problemas"][1])
		self.assertIn("164.40", partida_bad["problemas"][1])

	def test_nota_credito_05_con_tributo_20_en_tabla_emite_una_sola_linea_iva(self):
		"""Mutación que detecta: excluir el tributo 20 solo en el tipo 03 y duplicar el IVA en notas de crédito."""
		partida = construir_partida_compra(
			"05",
			{
				"sub_total": D("45.00"),
				"iva": D("5.85"),
				"monto_total_operacion": D("50.85"),
				"total_pagar": D("50.85"),
			},
			[{"codigo": "20", "descripcion": "IVA 13 %", "valor": D("5.85")}],
			CUENTAS_COMPLETAS,
			origen_gasto="proveedor",
		)

		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertTrue(partida["cuadra"])
		self.assertEqual(partida["total_debe"], D("50.85"))
		self.assertEqual(partida["total_haber"], D("50.85"))

		lineas = _por_clave(partida)
		self.assertEqual(set(lineas), {"gasto", "iva_credito", "proveedores"})
		self.assertNotIn("tributo_20", lineas)
		self.assertEqual(lineas["proveedores"]["debe"], D("50.85"))
		self.assertEqual(lineas["proveedores"]["haber"], D("0.00"))
		self.assertEqual(lineas["gasto"]["debe"], D("0.00"))
		self.assertEqual(lineas["gasto"]["haber"], D("45.00"))
		self.assertEqual(lineas["iva_credito"]["debe"], D("0.00"))
		self.assertEqual(lineas["iva_credito"]["haber"], D("5.85"))

	def test_construir_partida_sin_cuentas_usa_none_por_defecto(self):
		"""Mutación que detecta: fallar al omitir ``cuentas`` o al pasar ``cuentas=None`` explícitamente."""
		importes = {
			"sub_total": D("10.00"),
			"iva": D("1.30"),
			"monto_total_operacion": D("11.30"),
			"total_pagar": D("11.30"),
		}
		for partida in (
			construir_partida_compra("03", importes),
			construir_partida_compra("03", importes, cuentas=None),
		):
			self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)
			self.assertTrue(partida["cuadra"])
			self.assertFalse(partida["completa"])
			self.assertEqual(len(partida["problemas"]), 3)
