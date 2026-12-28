"""Pruebas unitarias puras (sin MariaDB) para la sala de impuestos del período (KF-14.1 parte 2a)."""

from __future__ import annotations

import json
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from kontaflow_sv.anexos_f07.resumen import (
	ESTADO_ANEXO_CON_ERRORES,
	ESTADO_ANEXO_DESCARGADO,
	ESTADO_ANEXO_VACIO,
	ESTADO_ANEXO_VALIDO,
	LINEAS_F07,
	REGLA_F07_ACTUAL,
	TEXTO_FALTA_INDICAR,
	TEXTO_NO_CALCULADO,
	calcular_resumen_f07,
	comparar_anexos_f07,
	comparar_resumen_f07,
	estado_anexo,
	periodo_anterior_anio_mes,
)
from kontaflow_sv.periodo.reglas import (
	ESTADO_CERRADO,
	ESTADO_DECLARADO,
	evaluar_verificacion_periodo,
)

D = Decimal
RAIZ_APP = Path(__file__).resolve().parent.parent
RUTA_DT_PERIODO = RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_periodo" / "kontaflow_periodo.json"
RUTA_DT_PRESENTADO = (
	RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_f07_presentado" / "kontaflow_f07_presentado.json"
)
RUTA_DT_DESCARGA = (
	RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_descarga_anexo" / "kontaflow_descarga_anexo.json"
)


class TestCalcularResumenF07(unittest.TestCase):
	"""Pruebas puras de ``calcular_resumen_f07`` (§9.1)."""

	def test_debito_total_es_suma_de_contribuyentes_y_consumidor(self):
		"""Mutación que detecta: omitir el débito de consumidor final o de contribuyentes en el débito total."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("130.00"),
			debito_consumidor=D("26.50"),
			credito_fiscal=D("50.00"),
			remanente_anterior=D("0.00"),
			excedente_anterior=D("0.00"),
		)
		self.assertEqual(res["regla"], REGLA_F07_ACTUAL)
		self.assertEqual(res["debito_contribuyentes"], D("130.00"))
		self.assertEqual(res["debito_consumidor"], D("26.50"))
		self.assertEqual(res["debito_total"], D("156.50"))

	def test_iva_mes_positivo_da_iva_a_pagar_y_remanente_siguiente_cero(self):
		"""Mutación que detecta: invertir el signo de impuesto determinado/IVA a pagar o dejar remanente siguiente distinto de 0.00."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("200.00"),
			debito_consumidor=D("50.00"),
			credito_fiscal=D("100.00"),
			remanente_anterior=D("30.00"),
			excedente_anterior=D("0.00"),
		)
		self.assertEqual(res["iva_mes"], D("120.00"))
		self.assertEqual(res["impuesto_determinado"], D("120.00"))
		self.assertEqual(res["iva_a_pagar"], D("120.00"))
		self.assertEqual(res["remanente_siguiente"], D("0.00"))
		self.assertEqual(res["excedente_siguiente"], D("0.00"))
		self.assertEqual(res["total_a_pagar"], D("120.00"))
		self.assertEqual(res["iva_mes_texto"], "120.00")

	def test_iva_mes_negativo_da_a_pagar_cero_y_remanente_siguiente_valor_absoluto(self):
		"""Mutación que detecta: guardar remanente siguiente en negativo (sin valor absoluto) o cobrar IVA negativo."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("50.00"),
			debito_consumidor=D("10.00"),
			credito_fiscal=D("90.00"),
			remanente_anterior=D("25.50"),
			excedente_anterior=D("0.00"),
		)
		self.assertEqual(res["iva_mes"], D("-55.50"))
		self.assertEqual(res["impuesto_determinado"], D("0.00"))
		self.assertEqual(res["iva_a_pagar"], D("0.00"))
		self.assertEqual(res["remanente_siguiente"], D("55.50"))
		self.assertEqual(res["excedente_siguiente"], D("0.00"))
		self.assertEqual(res["iva_mes_texto"], "-55.50")

	def test_iva_mes_cero_da_a_pagar_y_remanente_siguiente_en_cero(self):
		"""Mutación que detecta: clasificar IVA cero como positivo o negativo."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("80.00"),
			debito_consumidor=D("20.00"),
			credito_fiscal=D("70.00"),
			remanente_anterior=D("30.00"),
			excedente_anterior=D("0.00"),
		)
		self.assertEqual(res["iva_mes"], D("0.00"))
		self.assertEqual(res["impuesto_determinado"], D("0.00"))
		self.assertEqual(res["iva_a_pagar"], D("0.00"))
		self.assertEqual(res["remanente_siguiente"], D("0.00"))
		self.assertEqual(res["excedente_siguiente"], D("0.00"))

	def test_sin_remanente_indicado_no_calcula_iva_del_mes(self):
		"""Mutación que detecta: tratar remanente faltante como 0.00 en vez de dejar en «—» las líneas que dependen de él."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("100.00"),
			debito_consumidor=D("20.00"),
			credito_fiscal=D("40.00"),
			remanente_anterior=None,
			excedente_anterior=D("5.00"),
			iva_retenido_a_favor=D("3.00"),
		)
		self.assertEqual(res["debito_total"], D("120.00"))
		self.assertIsNone(res["remanente_anterior"])
		self.assertEqual(res["remanente_anterior_texto"], TEXTO_FALTA_INDICAR)
		self.assertIsNone(res["iva_mes"])
		self.assertEqual(res["iva_mes_texto"], TEXTO_NO_CALCULADO)
		self.assertIsNone(res["impuesto_determinado"])
		self.assertEqual(res["impuesto_determinado_texto"], TEXTO_NO_CALCULADO)
		self.assertIsNone(res["remanente_siguiente"])
		self.assertEqual(res["remanente_siguiente_texto"], TEXTO_NO_CALCULADO)
		self.assertEqual(res["total_a_favor"], D("8.00"))
		self.assertIsNone(res["iva_a_pagar"])
		self.assertEqual(res["iva_a_pagar_texto"], TEXTO_NO_CALCULADO)
		self.assertIsNone(res["excedente_siguiente"])
		self.assertEqual(res["excedente_siguiente_texto"], TEXTO_NO_CALCULADO)
		self.assertIsNone(res["total_a_pagar"])
		self.assertEqual(res["total_a_pagar_texto"], TEXTO_NO_CALCULADO)

	def test_sin_excedente_indicado_deja_dependientes_en_guion(self):
		"""Mutación que detecta: tratar excedente anterior faltante como 0.00 en vez de mostrar «Falta indicar» y «—»."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("100.00"),
			debito_consumidor=D("20.00"),
			credito_fiscal=D("40.00"),
			remanente_anterior=D("10.00"),
			excedente_anterior=None,
			iva_retenido_a_favor=D("5.00"),
			iva_percibido_por_pagar=D("2.00"),
		)
		# Paso 1 sí se calcula porque solo depende del remanente anterior
		self.assertEqual(res["iva_mes"], D("70.00"))
		self.assertEqual(res["impuesto_determinado"], D("70.00"))
		self.assertEqual(res["remanente_siguiente"], D("0.00"))
		# Paso 2 y total a pagar dependen del excedente anterior -> «—»
		self.assertIsNone(res["excedente_anterior"])
		self.assertEqual(res["excedente_anterior_texto"], TEXTO_FALTA_INDICAR)
		self.assertIsNone(res["total_a_favor"])
		self.assertEqual(res["total_a_favor_texto"], TEXTO_NO_CALCULADO)
		self.assertIsNone(res["iva_a_pagar"])
		self.assertEqual(res["iva_a_pagar_texto"], TEXTO_NO_CALCULADO)
		self.assertIsNone(res["excedente_siguiente"])
		self.assertEqual(res["excedente_siguiente_texto"], TEXTO_NO_CALCULADO)
		self.assertEqual(res["iva_terceros"], D("2.00"))
		self.assertIsNone(res["total_a_pagar"])
		self.assertEqual(res["total_a_pagar_texto"], TEXTO_NO_CALCULADO)

	def test_redondeo_a_dos_decimales(self):
		"""Mutación que detecta: conservar más de dos decimales o usar truncamiento en lugar de redondeo."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("10.005"),
			debito_consumidor=D("20.004"),
			credito_fiscal=D("5.005"),
			remanente_anterior=D("1.004"),
			excedente_anterior=D("2.005"),
			iva_retenido_a_favor=D("0.504"),
		)
		self.assertEqual(res["debito_contribuyentes"], D("10.01"))
		self.assertEqual(res["debito_consumidor"], D("20.00"))
		self.assertEqual(res["debito_total"], D("30.01"))
		self.assertEqual(res["credito_fiscal"], D("5.01"))
		self.assertEqual(res["remanente_anterior"], D("1.00"))
		self.assertEqual(res["iva_mes"], D("24.00"))
		self.assertEqual(res["excedente_anterior"], D("2.01"))
		self.assertEqual(res["iva_retenido_a_favor"], D("0.50"))
		self.assertEqual(res["total_a_favor"], D("2.51"))
		self.assertEqual(res["iva_a_pagar"], D("21.49"))

	def test_impuesto_positivo_mayor_que_total_a_favor_da_iva_a_pagar_y_excedente_cero(self):
		"""Mutación que detecta: no restar retenciones/percepciones/excedente al impuesto determinado o dejar excedente distinto de 0.00."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("200.00"),
			debito_consumidor=D("50.00"),
			credito_fiscal=D("100.00"),
			remanente_anterior=D("20.00"),
			excedente_anterior=D("10.00"),
			iva_retenido_a_favor=D("15.00"),
			iva_percibido_a_favor=D("5.00"),
		)
		# Paso 1: 250 - 100 - 20 = 130.00
		self.assertEqual(res["impuesto_determinado"], D("130.00"))
		self.assertEqual(res["remanente_siguiente"], D("0.00"))
		# Paso 2: total a favor = 15 + 5 + 10 = 30.00 -> IVA a pagar 100.00, excedente 0.00
		self.assertEqual(res["total_a_favor"], D("30.00"))
		self.assertEqual(res["iva_a_pagar"], D("100.00"))
		self.assertEqual(res["excedente_siguiente"], D("0.00"))
		self.assertEqual(res["total_a_pagar"], D("100.00"))
		self.assertNotIn("informativos", res)

	def test_impuesto_positivo_menor_que_total_a_favor_da_iva_a_pagar_cero_y_excedente(self):
		"""Mutación que detecta: cobrar IVA negativo o no arrastrar el sobrante a favor en excedente_siguiente."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("100.00"),
			debito_consumidor=D("0.00"),
			credito_fiscal=D("70.00"),
			remanente_anterior=D("0.00"),
			excedente_anterior=D("25.00"),
			iva_retenido_a_favor=D("12.00"),
			iva_percibido_a_favor=D("8.00"),
		)
		# Paso 1: 100 - 70 = 30.00; Paso 2: total a favor = 45.00 -> IVA a pagar 0.00, excedente 15.00
		self.assertEqual(res["impuesto_determinado"], D("30.00"))
		self.assertEqual(res["remanente_siguiente"], D("0.00"))
		self.assertEqual(res["total_a_favor"], D("45.00"))
		self.assertEqual(res["iva_a_pagar"], D("0.00"))
		self.assertEqual(res["excedente_siguiente"], D("15.00"))
		self.assertEqual(res["total_a_pagar"], D("0.00"))

	def test_impuesto_determinado_igual_a_total_a_favor_da_iva_a_pagar_y_excedente_cero(self):
		"""Mutación que detecta: clasificar un neto paso 2 igual a cero como IVA a pagar o como excedente distinto de 0.00."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("100.00"),
			debito_consumidor=D("0.00"),
			credito_fiscal=D("70.00"),
			remanente_anterior=D("0.00"),
			excedente_anterior=D("15.00"),
			iva_retenido_a_favor=D("10.00"),
			iva_percibido_a_favor=D("5.00"),
		)
		self.assertEqual(res["impuesto_determinado"], D("30.00"))
		self.assertEqual(res["total_a_favor"], D("30.00"))
		self.assertEqual(res["iva_a_pagar"], D("0.00"))
		self.assertEqual(res["excedente_siguiente"], D("0.00"))
		self.assertEqual(res["total_a_pagar"], D("0.00"))

	def test_iva_mes_negativo_con_retenciones_da_remanente_y_excedente_sin_mezclarse(self):
		"""Mutación que detecta: sumar el excedente al remanente o perder las retenciones cuando el IVA del mes es negativo."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("40.00"),
			debito_consumidor=D("10.00"),
			credito_fiscal=D("80.00"),
			remanente_anterior=D("15.00"),
			excedente_anterior=D("5.00"),
			iva_retenido_a_favor=D("7.50"),
			iva_percibido_a_favor=D("2.50"),
		)
		# Paso 1: 50 - 80 - 15 = -45.00 -> imp det 0.00, remanente siguiente 45.00
		# Paso 2: total a favor = 7.50 + 2.50 + 5.00 = 15.00 -> IVA a pagar 0.00, excedente siguiente 15.00
		self.assertEqual(res["iva_mes"], D("-45.00"))
		self.assertEqual(res["impuesto_determinado"], D("0.00"))
		self.assertEqual(res["remanente_siguiente"], D("45.00"))
		self.assertEqual(res["total_a_favor"], D("15.00"))
		self.assertEqual(res["iva_a_pagar"], D("0.00"))
		self.assertEqual(res["excedente_siguiente"], D("15.00"))
		self.assertEqual(res["total_a_pagar"], D("0.00"))

	def test_iva_de_terceros_se_suma_al_total_y_no_usa_excedente(self):
		"""Mutación que detecta: compensar el IVA de terceros (169+170) con remanente o excedente, o restarlo del total."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("50.00"),
			debito_consumidor=D("0.00"),
			credito_fiscal=D("80.00"),
			remanente_anterior=D("0.00"),
			excedente_anterior=D("40.00"),
			iva_retenido_a_favor=D("10.00"),
			iva_percibido_por_pagar=D("12.35"),
			iva_retenido_por_pagar=D("7.65"),
		)
		self.assertEqual(res["remanente_siguiente"], D("30.00"))
		self.assertEqual(res["excedente_siguiente"], D("50.00"))
		self.assertEqual(res["iva_a_pagar"], D("0.00"))
		self.assertEqual(res["iva_terceros"], D("20.00"))
		self.assertEqual(res["total_a_pagar"], D("20.00"))

	def test_encadenar_tres_meses_ficticios_da_saldos_esperados_al_centavo(self):
		"""Mutación que detecta: cruzar remanente con excedente entre meses consecutivos o perder centavos al arrastrar."""
		# Mes 1: IVA del mes negativo (-35.40) con retención/percepción -> remanente 35.40 y excedente 18.75
		m1 = calcular_resumen_f07(
			debito_contribuyentes=D("100.00"),
			debito_consumidor=D("14.60"),
			credito_fiscal=D("150.00"),
			remanente_anterior=D("0.00"),
			excedente_anterior=D("0.00"),
			iva_retenido_a_favor=D("12.25"),
			iva_percibido_a_favor=D("6.50"),
			iva_percibido_por_pagar=D("4.10"),
		)
		self.assertEqual(m1["remanente_siguiente"], D("35.40"))
		self.assertEqual(m1["excedente_siguiente"], D("18.75"))
		self.assertEqual(m1["iva_a_pagar"], D("0.00"))
		self.assertEqual(m1["total_a_pagar"], D("4.10"))

		# Mes 2: débito 160 - crédito 100 - remanente 35.40 = 24.60; total a favor = 18.75 + 10.00 = 28.75 -> excedente 4.15
		m2 = calcular_resumen_f07(
			debito_contribuyentes=D("160.00"),
			debito_consumidor=D("0.00"),
			credito_fiscal=D("100.00"),
			remanente_anterior=m1["remanente_siguiente"],
			excedente_anterior=m1["excedente_siguiente"],
			iva_retenido_a_favor=D("10.00"),
			iva_percibido_a_favor=D("0.00"),
		)
		self.assertEqual(m2["impuesto_determinado"], D("24.60"))
		self.assertEqual(m2["remanente_siguiente"], D("0.00"))
		self.assertEqual(m2["total_a_favor"], D("28.75"))
		self.assertEqual(m2["iva_a_pagar"], D("0.00"))
		self.assertEqual(m2["excedente_siguiente"], D("4.15"))

		# Mes 3: débito 90 - crédito 40 - remanente 0 = 50.00; total a favor = 4.15 + 5.85 = 10.00 -> IVA a pagar 40.00 + terceros 3.20 = 43.20
		m3 = calcular_resumen_f07(
			debito_contribuyentes=D("75.00"),
			debito_consumidor=D("15.00"),
			credito_fiscal=D("40.00"),
			remanente_anterior=m2["remanente_siguiente"],
			excedente_anterior=m2["excedente_siguiente"],
			iva_retenido_a_favor=D("3.85"),
			iva_percibido_a_favor=D("2.00"),
			iva_retenido_por_pagar=D("3.20"),
		)
		self.assertEqual(m3["impuesto_determinado"], D("50.00"))
		self.assertEqual(m3["remanente_siguiente"], D("0.00"))
		self.assertEqual(m3["total_a_favor"], D("10.00"))
		self.assertEqual(m3["iva_a_pagar"], D("40.00"))
		self.assertEqual(m3["excedente_siguiente"], D("0.00"))
		self.assertEqual(m3["total_a_pagar"], D("43.20"))

	def test_identidad_contable_f07_en_varios_escenarios(self):
		"""Mutación que detecta: romper la identidad débito + remanente_sig + excedente_sig = crédito + remanente_ant + retención + percepción + excedente_ant + IVA a pagar."""
		casos = [
			{
				"debito_contribuyentes": D("250.00"),
				"debito_consumidor": D("45.30"),
				"credito_fiscal": D("120.15"),
				"remanente_anterior": D("30.00"),
				"excedente_anterior": D("12.40"),
				"iva_retenido_a_favor": D("18.20"),
				"iva_percibido_a_favor": D("7.10"),
				"iva_percibido_por_pagar": D("9.00"),
				"iva_retenido_por_pagar": D("4.50"),
			},
			{
				"debito_contribuyentes": D("60.00"),
				"debito_consumidor": D("15.00"),
				"credito_fiscal": D("50.00"),
				"remanente_anterior": D("5.00"),
				"excedente_anterior": D("25.00"),
				"iva_retenido_a_favor": D("10.00"),
				"iva_percibido_a_favor": D("5.00"),
			},
			{
				"debito_contribuyentes": D("30.00"),
				"debito_consumidor": D("10.00"),
				"credito_fiscal": D("95.00"),
				"remanente_anterior": D("20.00"),
				"excedente_anterior": D("14.00"),
				"iva_retenido_a_favor": D("8.00"),
				"iva_percibido_a_favor": D("3.00"),
			},
			{
				"debito_contribuyentes": D("100.00"),
				"debito_consumidor": D("0.00"),
				"credito_fiscal": D("100.00"),
				"remanente_anterior": D("0.00"),
				"excedente_anterior": D("0.00"),
			},
		]
		for idx, caso in enumerate(casos):
			with self.subTest(caso=idx):
				res = calcular_resumen_f07(**caso)
				izquierda = res["debito_total"] + res["remanente_siguiente"] + res["excedente_siguiente"]
				derecha = (
					res["credito_fiscal"]
					+ res["remanente_anterior"]
					+ res["iva_retenido_a_favor"]
					+ res["iva_percibido_a_favor"]
					+ res["excedente_anterior"]
					+ res["iva_a_pagar"]
				)
				self.assertEqual(izquierda, derecha)

	def test_periodo_anterior_cambio_de_anio(self):
		"""Mutación que detecta: calcular mes anterior de enero como mes 0 en lugar de diciembre del año previo."""
		self.assertEqual(periodo_anterior_anio_mes(2026, 1), (2025, 12))
		self.assertEqual(periodo_anterior_anio_mes(2026, 11), (2026, 10))


class TestEstadoAnexo(unittest.TestCase):
	"""Pruebas puras de ``estado_anexo`` (§9.3)."""

	def test_vacio_sin_filas_ni_errores(self):
		"""Mutación que detecta: devolver «Válido» cuando no hay filas ni errores."""
		res = estado_anexo(filas=0, errores=0, sha256_actual="abc")
		self.assertEqual(res["estado"], ESTADO_ANEXO_VACIO)
		self.assertEqual(res["nota"], "")
		self.assertFalse(res["cambio_desde_descarga"])

	def test_con_errores_prevalece_sobre_vacio_y_descarga(self):
		"""Mutación que detecta: ocultar errores cuando hay 0 filas o una descarga previa."""
		res = estado_anexo(
			filas=0,
			errores=2,
			sha256_actual=None,
			ultima_descarga_sha256="abc",
			ultima_descarga_fecha="2026-11-30 10:00:00",
		)
		self.assertEqual(res["estado"], ESTADO_ANEXO_CON_ERRORES)
		self.assertFalse(res["cambio_desde_descarga"])

	def test_valido_nunca_descargado(self):
		"""Mutación que detecta: marcar «Descargado» o agregar nota de cambio cuando nunca se descargó."""
		res = estado_anexo(filas=3, errores=0, sha256_actual="hash1")
		self.assertEqual(res["estado"], ESTADO_ANEXO_VALIDO)
		self.assertEqual(res["nota"], "")
		self.assertFalse(res["cambio_desde_descarga"])

	def test_descargado_con_misma_huella(self):
		"""Mutación que detecta: no reconocer la coincidencia exacta de SHA-256."""
		res = estado_anexo(
			filas=3,
			errores=0,
			sha256_actual="hash1",
			ultima_descarga_sha256="hash1",
			ultima_descarga_fecha="2026-11-30 10:00:00",
		)
		self.assertEqual(res["estado"], ESTADO_ANEXO_DESCARGADO)
		self.assertEqual(res["nota"], "")
		self.assertFalse(res["cambio_desde_descarga"])

	def test_valido_con_nota_cuando_cambio_desde_ultima_descarga(self):
		"""Mutación que detecta: dejar «Descargado» cuando la huella SHA-256 cambió u omitir la nota con fecha."""
		res = estado_anexo(
			filas=4,
			errores=0,
			sha256_actual="hash2",
			ultima_descarga_sha256="hash1",
			ultima_descarga_fecha="2026-11-30 10:15:00",
		)
		self.assertEqual(res["estado"], ESTADO_ANEXO_VALIDO)
		self.assertEqual(res["nota"], "Cambió desde la última descarga (2026-11-30 10:15:00)")
		self.assertTrue(res["cambio_desde_descarga"])


class TestVerificacionPeriodoF07(unittest.TestCase):
	"""Pruebas puras de las reglas nuevas de ``evaluar_verificacion_periodo`` (§9.5)."""

	def test_anexo_con_errores_bloquea_declarar_y_cerrar(self):
		"""Mutación que detecta: no bloquear declarar o cerrar cuando un anexo tiene errores."""
		bloqueos_dec, _ = evaluar_verificacion_periodo(
			ESTADO_DECLARADO, cantidad_dte_libro=1, anexos_con_errores=("1",)
		)
		self.assertIn(
			"El anexo 1 del F-07 tiene errores; corríjalos antes de declarar.",
			bloqueos_dec,
		)

		bloqueos_cer, _ = evaluar_verificacion_periodo(
			ESTADO_CERRADO, cantidad_dte_libro=1, anexos_con_errores=("3",)
		)
		self.assertIn(
			"El anexo 3 del F-07 tiene errores; corríjalos antes de cerrar.",
			bloqueos_cer,
		)

	def test_falta_remanente_bloquea_declarar_y_cerrar(self):
		"""Mutación que detecta: permitir declarar o cerrar sin remanente del mes anterior."""
		esperado = (
			"Indique el remanente de crédito fiscal del mes anterior (0.00 si no tiene) "
			"o cierre antes el período anterior."
		)
		for estado in (ESTADO_DECLARADO, ESTADO_CERRADO):
			with self.subTest(estado=estado):
				bloqueos, _ = evaluar_verificacion_periodo(estado, cantidad_dte_libro=1, falta_remanente=True)
				self.assertIn(esperado, bloqueos)

	def test_falta_excedente_bloquea_declarar_y_cerrar(self):
		"""Mutación que detecta: permitir declarar o cerrar sin excedente de retenciones y percepciones del mes anterior."""
		esperado = "Indique el excedente de retenciones y percepciones del mes anterior (0.00 si no tiene)."
		for estado in (ESTADO_DECLARADO, ESTADO_CERRADO):
			with self.subTest(estado=estado):
				bloqueos, _ = evaluar_verificacion_periodo(estado, cantidad_dte_libro=1, falta_excedente=True)
				self.assertIn(esperado, bloqueos)

	def test_anexo_pendiente_descarga_da_aviso_solo_en_declarar(self):
		"""Mutación que detecta: bloquear en lugar de avisar, omitir aviso en declarar o emitirlo en cerrar."""
		bloqueos_dec, avisos_dec = evaluar_verificacion_periodo(
			ESTADO_DECLARADO,
			cantidad_dte_libro=1,
			anexos_pendientes_descarga=("2",),
		)
		self.assertEqual(bloqueos_dec, [])
		self.assertIn(
			"El anexo 2 no se ha descargado desde su último cambio; "
			"verifique que subió al portal el archivo correcto.",
			avisos_dec,
		)

		bloqueos_cer, avisos_cer = evaluar_verificacion_periodo(
			ESTADO_CERRADO,
			cantidad_dte_libro=1,
			anexos_pendientes_descarga=("2",),
		)
		self.assertEqual(bloqueos_cer, [])
		self.assertEqual(avisos_cer, [])

	def test_falta_acuse_bloquea_solo_en_cerrar(self):
		"""Mutación que detecta: exigir acuse para declarar o permitir cerrar sin acuse."""
		bloqueos_dec, _ = evaluar_verificacion_periodo(
			ESTADO_DECLARADO, cantidad_dte_libro=1, falta_acuse=True
		)
		self.assertEqual(bloqueos_dec, [])

		bloqueos_cer, _ = evaluar_verificacion_periodo(ESTADO_CERRADO, cantidad_dte_libro=1, falta_acuse=True)
		self.assertIn("Registre el acuse del F-07 antes de cerrar el período.", bloqueos_cer)

	def test_remanente_divergente_da_aviso_solo_en_cerrar(self):
		"""Mutación que detecta: omitir el aviso de divergencia en cerrar o emitirlo cuando coinciden."""
		_, avisos_dec = evaluar_verificacion_periodo(
			ESTADO_DECLARADO,
			cantidad_dte_libro=1,
			remanente_indicado=D("10.00"),
			remanente_periodo_anterior_cerrado=D("25.00"),
		)
		self.assertEqual(avisos_dec, [])

		bloqueos_cer, avisos_cer = evaluar_verificacion_periodo(
			ESTADO_CERRADO,
			cantidad_dte_libro=1,
			remanente_indicado=D("10.00"),
			remanente_periodo_anterior_cerrado=D("25.00"),
		)
		self.assertEqual(bloqueos_cer, [])
		self.assertIn(
			"El remanente indicado (10.00) no coincide con el del período anterior cerrado (25.00).",
			avisos_cer,
		)

		_, avisos_igual = evaluar_verificacion_periodo(
			ESTADO_CERRADO,
			cantidad_dte_libro=1,
			remanente_indicado=D("25.00"),
			remanente_periodo_anterior_cerrado=D("25.00"),
		)
		self.assertEqual(avisos_igual, [])

	def test_excedente_divergente_da_aviso_solo_en_cerrar(self):
		"""Mutación que detecta: omitir el aviso de excedente divergente al cerrar o emitirlo al declarar."""
		_, avisos_dec = evaluar_verificacion_periodo(
			ESTADO_DECLARADO,
			cantidad_dte_libro=1,
			excedente_indicado=D("5.00"),
			excedente_periodo_anterior_cerrado=D("12.00"),
		)
		self.assertEqual(avisos_dec, [])

		bloqueos_cer, avisos_cer = evaluar_verificacion_periodo(
			ESTADO_CERRADO,
			cantidad_dte_libro=1,
			excedente_indicado=D("5.00"),
			excedente_periodo_anterior_cerrado=D("12.00"),
		)
		self.assertEqual(bloqueos_cer, [])
		self.assertIn(
			"El excedente indicado (5.00) no coincide con el del período anterior cerrado (12.00).",
			avisos_cer,
		)

		_, avisos_igual = evaluar_verificacion_periodo(
			ESTADO_CERRADO,
			cantidad_dte_libro=1,
			excedente_indicado=D("12.00"),
			excedente_periodo_anterior_cerrado=D("12.00"),
		)
		self.assertEqual(avisos_igual, [])

	def test_saldo_distinto_del_f07_presentado_avisa_al_declarar_y_al_cerrar(self):
		"""Mutación que detecta: avisar solo al cerrar, omitir el mes o confundir remanente con excedente."""
		esperados = [
			"El remanente indicado (10.00) no coincide con el F-07 presentado de Marzo 2025 (25.00).",
			"El excedente indicado (5.00) no coincide con el F-07 presentado de Marzo 2025 (12.00).",
		]
		for estado in (ESTADO_DECLARADO, ESTADO_CERRADO):
			with self.subTest(estado=estado):
				bloqueos, avisos = evaluar_verificacion_periodo(
					estado,
					cantidad_dte_libro=1,
					remanente_indicado=D("10.00"),
					remanente_periodo_anterior_cerrado=D("25.00"),
					excedente_indicado=D("5.00"),
					excedente_periodo_anterior_cerrado=D("12.00"),
					titulo_f07_anterior="Marzo 2025",
				)
				self.assertEqual(bloqueos, [])
				self.assertEqual(avisos, esperados)

	def test_parametros_nuevos_por_defecto_no_cambian_resultado_existente(self):
		"""Mutación que detecta: cambiar los valores por defecto de ``evaluar_verificacion_periodo`` rompiendo llamadores previos."""
		bloqueos_dec, avisos_dec = evaluar_verificacion_periodo(ESTADO_DECLARADO, cantidad_dte_libro=2)
		self.assertEqual(bloqueos_dec, [])
		self.assertEqual(avisos_dec, [])

		bloqueos_cer, avisos_cer = evaluar_verificacion_periodo(
			ESTADO_CERRADO,
			cantidad_dte_libro=2,
			iva_credito_libro=D("13.00"),
			cantidad_dte_periodo=2,
			iva_credito_periodo=D("13.00"),
		)
		self.assertEqual(bloqueos_cer, [])
		self.assertEqual(avisos_cer, [])


class TestCompararF07Presentado(unittest.TestCase):
	"""Pruebas puras de la comparación entre lo calculado al presentar y los datos actuales (KF-14.3 §7)."""

	def _resumen(self, **cambios) -> dict:
		datos = {
			"debito_contribuyentes": D("130.00"),
			"debito_consumidor": D("0.00"),
			"credito_fiscal": D("50.00"),
			"remanente_anterior": D("0.00"),
			"excedente_anterior": D("0.00"),
		}
		return calcular_resumen_f07(**{**datos, **cambios})

	def test_sin_cambios_no_hay_diferencias_y_cada_linea_cuenta(self):
		"""Mutación que detecta: dejar alguna línea del F-07 fuera de la comparación o marcar diferencias inexistentes."""
		resumen = self._resumen()
		self.assertEqual(comparar_resumen_f07(resumen, dict(resumen), regla=2), [])
		for linea, etiqueta in LINEAS_F07:
			with self.subTest(linea=linea):
				actual = {**resumen, linea: resumen[linea] + D("0.01")}
				(diferencia,) = comparar_resumen_f07(resumen, actual, regla=2)
				self.assertEqual((diferencia["linea"], diferencia["etiqueta"]), (linea, etiqueta))
				self.assertEqual(diferencia["presentado"], f"{resumen[linea]:.2f}")

	def test_importe_actual_desconocido_es_diferencia_y_no_cero(self):
		"""Mutación que detecta: tratar un saldo actual desconocido (``None``) como 0.00."""
		diferencias = comparar_resumen_f07(self._resumen(), self._resumen(excedente_anterior=None), regla=2)
		self.assertIn("excedente_anterior", {d["linea"] for d in diferencias})

	def test_regla_anterior_no_compara_lineas_que_no_existian(self):
		"""Mutación que detecta: exigir motivo a un mes migrado por líneas que la regla anterior no calculaba."""
		presentado = self._resumen()
		actual = self._resumen(excedente_anterior=D("7.00"), iva_retenido_a_favor=D("0.00"))
		self.assertEqual(comparar_resumen_f07(presentado, actual, regla=0), [])
		self.assertNotEqual(comparar_resumen_f07(presentado, actual, regla=2), [])
		otro_credito = self._resumen(credito_fiscal=D("51.00"))
		lineas = {d["linea"] for d in comparar_resumen_f07(presentado, otro_credito, regla=0)}
		self.assertEqual(lineas, {"credito_fiscal", "iva_mes"})

	def test_anexos_se_comparan_por_huella_y_un_anexo_con_errores_cuenta_como_cambio(self):
		"""Mutación que detecta: comparar solo la cantidad de filas, ignorar errores o marcar distinto un anexo vacío."""
		presentados = {
			"1": {"filas": 2, "sha256": "a" * 64},
			"3": {"filas": 0, "sha256": None},
		}
		igual = [
			{"anexo": "1", "filas": 2, "sha256": "a" * 64, "errores": 0},
			{"anexo": "3", "filas": 0, "sha256": "", "errores": 0},
		]
		self.assertEqual(comparar_anexos_f07(presentados, igual), [])
		casos = {
			"otra huella": {**igual[0], "sha256": "b" * 64},
			"con errores": {**igual[0], "errores": 1},
			"quedó vacío": {**igual[0], "filas": 0, "sha256": ""},
		}
		for caso, actual in casos.items():
			with self.subTest(caso=caso):
				self.assertEqual(
					[d["linea"] for d in comparar_anexos_f07(presentados, [actual, igual[1]])], ["anexo1"]
				)
		con_filas = {**igual[1], "filas": 1, "sha256": "c" * 64}
		self.assertEqual(
			[d["linea"] for d in comparar_anexos_f07(presentados, [igual[0], con_filas])], ["anexo3"]
		)


class TestDocTypesSalaImpuestos(unittest.TestCase):
	"""Verifica la definición JSON del DocType nuevo y los campos nuevos del período."""

	def test_descarga_anexo_json_fechas_y_permisos(self):
		"""Mutación que detecta: quitar Auxiliar KontaFlow, omitir read/report/export/print o dar create/write/delete a roles no autorizados en Descarga Anexo."""
		hoy = date.today()
		data = json.loads(RUTA_DT_DESCARGA.read_text(encoding="utf-8"))
		for campo in ("creation", "modified"):
			fecha = datetime.strptime(data[campo], "%Y-%m-%d %H:%M:%S.%f").date()
			self.assertLessEqual(fecha, hoy)

		permisos = {p["role"]: p for p in data["permissions"]}
		self.assertEqual(
			set(permisos),
			{"Accounts User", "Auxiliar KontaFlow", "Accounts Manager", "System Manager"},
		)
		for rol, p in permisos.items():
			self.assertEqual(p.get("read"), 1)
			self.assertEqual(p.get("report"), 1)
			self.assertEqual(p.get("export"), 1)
			self.assertEqual(p.get("print"), 1)
			self.assertFalse(p.get("create"), f"{rol} no debe crear registros manualmente")
			self.assertFalse(p.get("write"), f"{rol} no debe editar registros")
			if rol == "System Manager":
				self.assertEqual(p.get("delete"), 1)
			else:
				self.assertFalse(p.get("delete"), f"{rol} no debe borrar registros")

	def test_f07_presentado_json_permisos_y_lineas(self):
		"""Mutación que detecta: dar create/write a algún rol, delete a otro que no sea System Manager, permitir renombrar u omitir una línea del F-07."""
		data = json.loads(RUTA_DT_PRESENTADO.read_text(encoding="utf-8"))
		for campo in ("creation", "modified"):
			fecha = datetime.strptime(data[campo], "%Y-%m-%d %H:%M:%S.%f").date()
			self.assertLessEqual(fecha, date.today())
		self.assertFalse(data.get("allow_rename"))
		permisos = {p["role"]: p for p in data["permissions"]}
		self.assertEqual(
			set(permisos), {"Accounts User", "Auxiliar KontaFlow", "Accounts Manager", "System Manager"}
		)
		for rol, p in permisos.items():
			with self.subTest(rol=rol):
				self.assertEqual(p.get("read"), 1)
				for accion in ("create", "write", "submit", "cancel", "amend", "share", "import"):
					self.assertFalse(p.get(accion), accion)
				self.assertEqual(bool(p.get("delete")), rol == "System Manager")
		campos = {f["fieldname"]: f for f in data["fields"]}
		periodo = {f["fieldname"] for f in json.loads(RUTA_DT_PERIODO.read_text(encoding="utf-8"))["fields"]}
		for linea, _etiqueta in LINEAS_F07:
			self.assertIn(linea, campos)
			self.assertIn(f"f07_{linea}", periodo)
		self.assertIn("excedente_presentado_conocido", campos)

	def test_periodo_json_contiene_campos_nuevos_y_fecha_no_futura(self):
		"""Mutación que detecta: olvidar alguno de los campos del F-07, remanente, acuse o anexos congelados."""
		hoy = date.today()
		data = json.loads(RUTA_DT_PERIODO.read_text(encoding="utf-8"))
		fecha_mod = datetime.strptime(data["modified"], "%Y-%m-%d %H:%M:%S.%f").date()
		self.assertLessEqual(fecha_mod, hoy)

		campos = {f["fieldname"] for f in data["fields"]}
		esperados = {
			"remanente_anterior",
			"remanente_anterior_origen",
			"remanente_anterior_nota",
			"excedente_anterior",
			"excedente_anterior_origen",
			"excedente_anterior_nota",
			"acuse_f07",
			"acuse_f07_sha256",
			"acuse_f07_subido_por",
			"acuse_f07_subido_en",
			"f07_regla",
			"f07_debito_contribuyentes",
			"f07_debito_consumidor",
			"f07_debito_total",
			"f07_credito_fiscal",
			"f07_remanente_anterior",
			"f07_remanente_origen",
			"f07_iva_mes",
			"f07_impuesto_determinado",
			"f07_remanente_siguiente",
			"f07_iva_retenido_a_favor",
			"f07_iva_percibido_a_favor",
			"f07_excedente_anterior",
			"f07_excedente_origen",
			"f07_total_a_favor",
			"f07_iva_a_pagar",
			"f07_excedente_siguiente",
			"f07_iva_percibido_por_pagar",
			"f07_iva_retenido_por_pagar",
			"f07_total_a_pagar",
			"anexo1_archivo",
			"anexo1_sha256",
			"anexo1_filas",
			"anexo2_archivo",
			"anexo2_sha256",
			"anexo2_filas",
			"anexo3_archivo",
			"anexo3_sha256",
			"anexo3_filas",
			"anexo5_archivo",
			"anexo5_sha256",
			"anexo5_filas",
		}
		self.assertTrue(esperados.issubset(campos), f"Faltan campos: {esperados - campos}")

	def test_pdf_minimo_valido_legible_por_pypdf_y_distintos(self):
		"""Mutación que detecta: generar un PDF inválido para pypdf o idéntico con metadatos distintos."""
		from io import BytesIO

		from pypdf import PdfReader

		from kontaflow_sv.tests.utilidades_periodo import pdf_minimo_valido

		pdf1 = pdf_minimo_valido("Acuse 1")
		pdf2 = pdf_minimo_valido("Acuse 2")
		self.assertTrue(pdf1.startswith(b"%PDF"))
		self.assertTrue(pdf2.startswith(b"%PDF"))
		self.assertNotEqual(pdf1, pdf2)
		self.assertEqual(len(PdfReader(BytesIO(pdf1)).pages), 1)
		self.assertEqual(len(PdfReader(BytesIO(pdf2)).pages), 1)

	def test_parsear_monto_remanente_acota_maximo_del_campo_currency(self):
		"""Mutación que detecta: quitar o relajar la cota máxima en ``_parsear_monto_remanente`` dejando pasar montos que desbordan ``decimal(21,9)``."""
		from unittest.mock import patch

		import frappe

		from kontaflow_sv.periodo.servicio import MAX_REMANENTE_ANTERIOR, _parsear_monto_remanente

		def _fake_throw(msg, *args, **kwargs):
			raise frappe.ValidationError(msg)

		self.assertEqual(_parsear_monto_remanente("999999999999.99"), MAX_REMANENTE_ANTERIOR)
		with (
			patch("kontaflow_sv.periodo.servicio._", side_effect=lambda texto: texto),
			patch("kontaflow_sv.periodo.servicio.frappe.throw", side_effect=_fake_throw),
		):
			for monto_invalido in (1e20, "1e20", "1000000000000.00", "1e30"):
				with self.subTest(monto=monto_invalido):
					with self.assertRaises(frappe.ValidationError) as cm:
						_parsear_monto_remanente(monto_invalido)
					self.assertIn("excede el monto máximo permitido", str(cm.exception))

	def test_parsear_monto_excedente_aplica_mismas_validaciones_que_remanente(self):
		"""Mutación que detecta: relajar las validaciones de negativo, decimales o tope para el excedente."""
		from unittest.mock import patch

		import frappe

		from kontaflow_sv.periodo.servicio import MAX_REMANENTE_ANTERIOR, _parsear_monto_saldo

		def _fake_throw(msg, *args, **kwargs):
			raise frappe.ValidationError(msg)

		self.assertEqual(_parsear_monto_saldo("0.00", es_excedente=True), D("0.00"))
		self.assertEqual(_parsear_monto_saldo("999999999999.99", es_excedente=True), MAX_REMANENTE_ANTERIOR)
		with (
			patch("kontaflow_sv.periodo.servicio._", side_effect=lambda texto: texto),
			patch("kontaflow_sv.periodo.servicio.frappe.throw", side_effect=_fake_throw),
		):
			for valor, fragmento in (
				("-0.01", "no puede ser negativo"),
				("12.345", "como máximo dos decimales"),
				("1000000000000.00", "excede el monto máximo permitido"),
				("abc", "monto numérico válido"),
			):
				with self.subTest(valor=valor):
					with self.assertRaises(frappe.ValidationError) as cm:
						_parsear_monto_saldo(valor, es_excedente=True)
					self.assertIn(fragmento, str(cm.exception))


if __name__ == "__main__":
	unittest.main()
