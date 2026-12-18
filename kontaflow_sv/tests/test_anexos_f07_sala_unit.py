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
	NOTA_INFORMATIVO_F07,
	TEXTO_FALTA_INDICAR,
	TEXTO_NO_CALCULADO,
	calcular_resumen_f07,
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
		)
		self.assertEqual(res["debito_contribuyentes"], D("130.00"))
		self.assertEqual(res["debito_consumidor"], D("26.50"))
		self.assertEqual(res["debito_total"], D("156.50"))

	def test_iva_mes_positivo_da_iva_a_pagar_y_remanente_siguiente_cero(self):
		"""Mutación que detecta: invertir el signo de IVA a pagar o dejar remanente siguiente distinto de 0.00."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("200.00"),
			debito_consumidor=D("50.00"),
			credito_fiscal=D("100.00"),
			remanente_anterior=D("30.00"),
		)
		self.assertEqual(res["iva_mes"], D("120.00"))
		self.assertEqual(res["iva_a_pagar"], D("120.00"))
		self.assertEqual(res["remanente_siguiente"], D("0.00"))
		self.assertEqual(res["iva_mes_texto"], "120.00")

	def test_iva_mes_negativo_da_a_pagar_cero_y_remanente_siguiente_valor_absoluto(self):
		"""Mutación que detecta: guardar remanente siguiente en negativo (sin valor absoluto) o cobrar IVA negativo."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("50.00"),
			debito_consumidor=D("10.00"),
			credito_fiscal=D("90.00"),
			remanente_anterior=D("25.50"),
		)
		self.assertEqual(res["iva_mes"], D("-55.50"))
		self.assertEqual(res["iva_a_pagar"], D("0.00"))
		self.assertEqual(res["remanente_siguiente"], D("55.50"))
		self.assertEqual(res["iva_mes_texto"], "-55.50")

	def test_iva_mes_cero_da_a_pagar_y_remanente_siguiente_en_cero(self):
		"""Mutación que detecta: clasificar IVA cero como positivo o negativo."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("80.00"),
			debito_consumidor=D("20.00"),
			credito_fiscal=D("70.00"),
			remanente_anterior=D("30.00"),
		)
		self.assertEqual(res["iva_mes"], D("0.00"))
		self.assertEqual(res["iva_a_pagar"], D("0.00"))
		self.assertEqual(res["remanente_siguiente"], D("0.00"))

	def test_sin_remanente_indicado_no_calcula_iva_del_mes(self):
		"""Mutación que detecta: tratar remanente faltante como 0.00 en vez de dejar el IVA del mes en «—»."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("100.00"),
			debito_consumidor=D("20.00"),
			credito_fiscal=D("40.00"),
			remanente_anterior=None,
		)
		self.assertEqual(res["debito_total"], D("120.00"))
		self.assertIsNone(res["remanente_anterior"])
		self.assertEqual(res["remanente_anterior_texto"], TEXTO_FALTA_INDICAR)
		self.assertIsNone(res["iva_mes"])
		self.assertEqual(res["iva_mes_texto"], TEXTO_NO_CALCULADO)
		self.assertIsNone(res["iva_a_pagar"])
		self.assertIsNone(res["remanente_siguiente"])

	def test_redondeo_a_dos_decimales(self):
		"""Mutación que detecta: conservar más de dos decimales o usar truncamiento en lugar de redondeo."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("10.005"),
			debito_consumidor=D("20.004"),
			credito_fiscal=D("5.005"),
			remanente_anterior=D("1.004"),
		)
		self.assertEqual(res["debito_contribuyentes"], D("10.01"))
		self.assertEqual(res["debito_consumidor"], D("20.00"))
		self.assertEqual(res["debito_total"], D("30.01"))
		self.assertEqual(res["credito_fiscal"], D("5.01"))
		self.assertEqual(res["remanente_anterior"], D("1.00"))
		self.assertEqual(res["iva_mes"], D("24.00"))

	def test_informativos_no_cambian_iva_del_mes_ni_iva_a_pagar(self):
		"""Mutación que detecta: restar o sumar retenciones o percepciones en el IVA del mes o en el IVA a pagar."""
		res = calcular_resumen_f07(
			debito_contribuyentes=D("100.00"),
			debito_consumidor=D("0.00"),
			credito_fiscal=D("40.00"),
			remanente_anterior=D("10.00"),
			iva_retenido_a_favor=D("15.00"),
			iva_percibido_a_favor=D("8.00"),
			iva_percibido_por_pagar=D("12.00"),
			iva_retenido_por_pagar=D("6.00"),
		)
		self.assertEqual(res["iva_mes"], D("50.00"))
		self.assertEqual(res["iva_a_pagar"], D("50.00"))
		self.assertEqual(res["remanente_siguiente"], D("0.00"))
		self.assertEqual(res["iva_retenido_a_favor"], D("15.00"))
		self.assertEqual(res["iva_percibido_a_favor"], D("8.00"))
		self.assertEqual(res["iva_percibido_por_pagar"], D("12.00"))
		self.assertEqual(res["iva_retenido_por_pagar"], D("6.00"))
		self.assertEqual(len(res["informativos"]), 4)
		self.assertEqual([i["casilla"] for i in res["informativos"]], ["162", "163", "169", "170"])
		for item in res["informativos"]:
			self.assertEqual(item["nota"], NOTA_INFORMATIVO_F07)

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
		self.assertIn("Suba el acuse de la declaración del F-07 antes de cerrar el período.", bloqueos_cer)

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
			"acuse_f07",
			"acuse_f07_sha256",
			"acuse_f07_subido_por",
			"acuse_f07_subido_en",
			"f07_debito_contribuyentes",
			"f07_debito_consumidor",
			"f07_debito_total",
			"f07_credito_fiscal",
			"f07_remanente_anterior",
			"f07_remanente_origen",
			"f07_iva_mes",
			"f07_iva_a_pagar",
			"f07_remanente_siguiente",
			"f07_iva_retenido_a_favor",
			"f07_iva_percibido_a_favor",
			"f07_iva_percibido_por_pagar",
			"f07_iva_retenido_por_pagar",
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


if __name__ == "__main__":
	unittest.main()
