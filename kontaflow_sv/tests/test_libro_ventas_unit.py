"""Pruebas unitarias puras de los libros de ventas a contribuyentes y a consumidor final (KF-13.2 parte 1)."""

from __future__ import annotations

import unittest
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

import frappe

from kontaflow_sv.ingesta.dte_venta import ADVERTENCIA_VENTA_TERCERO
from kontaflow_sv.libro_ventas.consulta import validar_modo_libro
from kontaflow_sv.libro_ventas.consumidor import (
	CODIGO_CAJA_IRREGULAR,
	construir_libro_consumidor,
)
from kontaflow_sv.libro_ventas.contribuyentes import (
	construir_libro_contribuyentes,
	construir_resumen_operaciones,
)
from kontaflow_sv.libro_ventas.signos import aplicar_signo_venta, signo_venta

D = Decimal


def _reg_contrib(
	*,
	name: str = "DTE-V-1",
	tipo_dte: str = "03",
	fecha: str | date = "2026-09-05",
	hora: str | timedelta = "10:00:00",
	numero_control: str = "DTE-03-M001P001-000000000000001",
	codigo_generacion: str = "00000000-0000-4000-8000-000000000001",
	sello_recibido: str = "SELLO-001",
	receptor_nrc: str = "300003",
	receptor_nombre: str = "CLIENTE PRUEBA, S.A. DE C.V.",
	receptor_tipo_documento: str = "36",
	receptor_documento: str = "00000000000004",
	total_no_suj: str = "0.00",
	total_exenta: str = "0.00",
	total_gravada: str = "100.00",
	descu_no_suj: str = "0.00",
	descu_exenta: str = "0.00",
	descu_gravada: str = "0.00",
	iva: str = "13.00",
	iva_retenido: str = "0.00",
	iva_percibido: str = "0.00",
	fuera_de_periodo: int = 0,
) -> dict:
	return {
		"name": name,
		"tipo_dte": tipo_dte,
		"fecha_emision": fecha,
		"hora_emision": hora,
		"numero_control": numero_control,
		"codigo_generacion": codigo_generacion,
		"sello_recibido": sello_recibido,
		"receptor_nrc": receptor_nrc,
		"receptor_nombre": receptor_nombre,
		"receptor_tipo_documento": receptor_tipo_documento,
		"receptor_documento": receptor_documento,
		"total_no_suj": D(total_no_suj),
		"total_exenta": D(total_exenta),
		"total_gravada": D(total_gravada),
		"descu_no_suj": D(descu_no_suj),
		"descu_exenta": D(descu_exenta),
		"descu_gravada": D(descu_gravada),
		"iva": D(iva),
		"iva_retenido": D(iva_retenido),
		"iva_percibido": D(iva_percibido),
		"fuera_de_periodo": fuera_de_periodo,
	}


def _reg_cons(
	*,
	name: str = "DTE-FE-1",
	tipo_dte: str = "01",
	fecha: str | date = "2026-09-05",
	numero_control: str = "DTE-01-M001P001-000000000000001",
	total_no_suj: str = "0.00",
	total_exenta: str = "0.00",
	total_gravada: str = "28.25",
	descu_no_suj: str = "0.00",
	descu_exenta: str = "0.00",
	descu_gravada: str = "0.00",
	iva: str = "3.25",
	iva_retenido: str = "0.00",
	monto_total_operacion: str = "28.25",
	fuera_de_periodo: int = 0,
	advertencias: str = "",
) -> dict:
	return {
		"name": name,
		"tipo_dte": tipo_dte,
		"fecha_emision": fecha,
		"numero_control": numero_control,
		"total_no_suj": D(total_no_suj),
		"total_exenta": D(total_exenta),
		"total_gravada": D(total_gravada),
		"descu_no_suj": D(descu_no_suj),
		"descu_exenta": D(descu_exenta),
		"descu_gravada": D(descu_gravada),
		"iva": D(iva),
		"iva_retenido": D(iva_retenido),
		"monto_total_operacion": D(monto_total_operacion),
		"fuera_de_periodo": fuera_de_periodo,
		"advertencias": advertencias,
	}


class TestLibroVentasContribuyentesUnit(unittest.TestCase):
	"""Pruebas unitarias puras del Libro de Ventas a Contribuyentes (§2)."""

	def test_orden_y_correlativo_incluyendo_timedelta(self):
		"""Mutación que detecta: no ordenar por fecha, hora (normalizada) y número de control, o numerar mal el correlativo."""
		r1 = _reg_contrib(
			name="D3",
			fecha="2026-09-06",
			hora=timedelta(hours=8, minutes=0),
			numero_control="DTE-03-M001P001-000000000000001",
		)
		r2 = _reg_contrib(
			name="D2",
			fecha="2026-09-05",
			hora="10:00:00",
			numero_control="DTE-03-M001P001-000000000000002",
		)
		r3 = _reg_contrib(
			name="D1",
			fecha="2026-09-05",
			hora=timedelta(hours=9, minutes=5),
			numero_control="DTE-03-M001P001-000000000000009",
		)
		r4 = _reg_contrib(
			name="D2A",
			fecha="2026-09-05",
			hora="10:00:00",
			numero_control="DTE-03-M001P001-000000000000001",
		)

		res = construir_libro_contribuyentes([r1, r2, r3, r4])
		self.assertEqual([f["name"] for f in res["filas"]], ["D1", "D2A", "D2", "D3"])
		self.assertEqual([f["correlativo"] for f in res["filas"]], [1, 2, 3, 4])
		self.assertEqual(res["filas"][0]["fecha_emision"], "05-09-2026")

	def test_clasificacion_dui_y_nit(self):
		"""Mutación que detecta: enviar DUI a columna NIT o viceversa, o ignorar tipo 13 o longitud de 9 dígitos."""
		por_tipo_13 = _reg_contrib(
			name="A",
			receptor_tipo_documento="13",
			receptor_documento="00000004-5",
		)
		por_nueve_digitos = _reg_contrib(
			name="B",
			receptor_tipo_documento="36",
			receptor_documento="012345678",
		)
		por_nit = _reg_contrib(
			name="C",
			receptor_tipo_documento="36",
			receptor_documento="00000000000004",
		)

		filas = {
			f["name"]: f
			for f in construir_libro_contribuyentes([por_tipo_13, por_nueve_digitos, por_nit])["filas"]
		}
		self.assertEqual((filas["A"]["dui"], filas["A"]["nit"]), ("00000004-5", ""))
		self.assertEqual((filas["B"]["dui"], filas["B"]["nit"]), ("012345678", ""))
		self.assertEqual((filas["C"]["dui"], filas["C"]["nit"]), ("", "00000000000004"))

	def test_signo_nc_negativo_y_nd_positivo(self):
		"""Mutación que detecta: tratar la nota de crédito (05) en positivo o la nota de débito (06) en negativo."""
		self.assertEqual(signo_venta("01"), 1)
		self.assertEqual(signo_venta("03"), 1)
		self.assertEqual(signo_venta("05"), -1)
		self.assertEqual(signo_venta("06"), 1)
		self.assertEqual(signo_venta("11"), 1)
		with self.assertRaises(frappe.ValidationError):
			signo_venta("14")

		nc = _reg_contrib(
			name="NC",
			tipo_dte="05",
			total_gravada="100.00",
			iva="13.00",
			iva_retenido="1.00",
			iva_percibido="1.00",
		)
		nd = _reg_contrib(
			name="ND",
			tipo_dte="06",
			total_gravada="50.00",
			iva="6.50",
		)
		filas = {f["name"]: f for f in construir_libro_contribuyentes([nc, nd])["filas"]}
		self.assertEqual(filas["NC"]["ventas_gravadas"], D("-100.00"))
		self.assertEqual(filas["NC"]["debito_fiscal"], D("-13.00"))
		self.assertEqual(filas["NC"]["subtotal"], D("-113.00"))
		self.assertEqual(filas["NC"]["iva_retenido"], D("-1.00"))
		self.assertEqual(filas["NC"]["iva_percibido"], D("-1.00"))
		self.assertEqual(filas["NC"]["monto_total"], D("-113.00"))
		self.assertEqual(filas["ND"]["ventas_gravadas"], D("50.00"))
		self.assertEqual(filas["ND"]["debito_fiscal"], D("6.50"))
		self.assertEqual(filas["ND"]["monto_total"], D("56.50"))

	def test_descuento_global_neteado(self):
		"""Mutación que detecta: omitir ``importes_netos`` y reportar montos brutos sin restar descuentos globales."""
		reg = _reg_contrib(
			total_no_suj="20.00",
			descu_no_suj="5.00",
			total_exenta="30.00",
			descu_exenta="10.00",
			total_gravada="100.00",
			descu_gravada="15.00",
			iva="11.05",
		)
		fila = construir_libro_contribuyentes([reg])["filas"][0]
		self.assertEqual(fila["ventas_no_sujetas"], D("15.00"))
		self.assertEqual(fila["ventas_exentas"], D("20.00"))
		self.assertEqual(fila["ventas_gravadas"], D("85.00"))
		self.assertEqual(fila["total_ventas"], D("120.00"))
		self.assertEqual(fila["subtotal"], D("131.05"))

	def test_columnas_13_15_y_18_con_retencion_y_percepcion(self):
		"""Mutación que detecta: invertir el signo de IVA retenido o percibido en la columna 18 (15 - 16 + 17)."""
		reg = _reg_contrib(
			total_no_suj="10.00",
			total_exenta="20.00",
			total_gravada="200.00",
			iva="26.00",
			iva_retenido="2.00",
			iva_percibido="3.50",
		)
		fila = construir_libro_contribuyentes([reg])["filas"][0]
		self.assertEqual(fila["total_ventas"], D("230.00"))
		self.assertEqual(fila["subtotal"], D("256.00"))
		# 256.00 - 2.00 + 3.50 = 257.50
		self.assertEqual(fila["monto_total"], D("257.50"))

	def test_totales_del_mes_contribuyentes(self):
		"""Mutación que detecta: sumar sin signo o dejar fuera alguna de las columnas 10 a 18 en el total del mes."""
		ccf = _reg_contrib(
			name="CCF",
			tipo_dte="03",
			total_no_suj="10.00",
			total_exenta="20.00",
			total_gravada="200.00",
			iva="26.00",
			iva_retenido="2.00",
			iva_percibido="1.00",
		)
		nc = _reg_contrib(
			name="NC",
			tipo_dte="05",
			total_gravada="50.00",
			iva="6.50",
			iva_retenido="0.50",
		)
		nd = _reg_contrib(
			name="ND",
			tipo_dte="06",
			total_gravada="10.00",
			iva="1.30",
			iva_percibido="0.25",
		)
		tot = construir_libro_contribuyentes([ccf, nc, nd])["totales"]
		self.assertEqual(tot["ventas_no_sujetas"], D("10.00"))
		self.assertEqual(tot["ventas_exentas"], D("20.00"))
		self.assertEqual(tot["ventas_gravadas"], D("160.00"))
		self.assertEqual(tot["total_ventas"], D("190.00"))
		self.assertEqual(tot["debito_fiscal"], D("20.80"))
		self.assertEqual(tot["subtotal"], D("210.80"))
		self.assertEqual(tot["iva_retenido"], D("1.50"))
		self.assertEqual(tot["iva_percibido"], D("1.25"))
		self.assertEqual(tot["monto_total"], D("210.55"))

	def test_aplicar_signo_normaliza_cero_negativo(self):
		"""Mutación que detecta: dejar ``-0.00`` al multiplicar cero por ``-1`` en una nota de crédito."""
		montos = aplicar_signo_venta("05", {"total_exenta": D("0.00"), "total_gravada": D("10.00")})
		self.assertEqual(str(montos["total_exenta"]), "0.00")
		self.assertEqual(montos["total_gravada"], D("-10.00"))


class TestLibroVentasConsumidorUnit(unittest.TestCase):
	"""Pruebas unitarias puras del Libro de Ventas a Consumidor Final (§3)."""

	def test_agrupacion_por_dia_tipo_y_punto_de_venta(self):
		"""Mutación que detecta: no agrupar por día/tipo/punto de venta o mezclar días distintos."""
		d1 = _reg_cons(
			name="F1",
			fecha="2026-09-04",
			numero_control="DTE-01-M001P001-000000000000001",
			total_gravada="22.60",
			iva="2.60",
		)
		d2 = _reg_cons(
			name="F2",
			fecha="2026-09-04",
			numero_control="DTE-01-M001P001-000000000000002",
			total_gravada="11.30",
			total_exenta="5.00",
			total_no_suj="2.00",
			iva="1.30",
		)
		d3 = _reg_cons(
			name="F3",
			fecha="2026-09-05",
			numero_control="DTE-01-M001P001-000000000000003",
			total_gravada="5.65",
			iva="0.65",
		)
		res = construir_libro_consumidor([d3, d2, d1])
		self.assertEqual(len(res["filas"]), 2)
		f_dia1 = res["filas"][0]
		self.assertEqual(f_dia1["fecha"], "04-09-2026")
		self.assertEqual(f_dia1["caja_sistema"], "M001P001")
		self.assertEqual(f_dia1["cantidad_documentos"], 2)
		self.assertEqual(f_dia1["ventas_no_sujetas"], D("2.00"))
		self.assertEqual(f_dia1["ventas_exentas"], D("5.00"))
		self.assertEqual(f_dia1["ventas_gravadas"], D("33.90"))
		self.assertEqual(f_dia1["exportaciones"], D("0.00"))
		self.assertEqual(f_dia1["total_ventas_propias"], D("40.90"))
		self.assertEqual(f_dia1["ventas_terceros"], D("0.00"))

	def test_del_no_y_al_no_por_correlativo_numerico(self):
		"""Mutación que detecta: comparar «Del No.» y «Al No.» por orden alfabético en lugar del correlativo numérico."""
		# Con dígitos sin igual longitud, en orden textual "10" < "9" y "000000000000010" > "000000000000009";
		# probamos ambos casos para garantizar comparación entera del último segmento.
		r_10 = _reg_cons(name="F10", numero_control="DTE-01-M001P001-000000000000010")
		r_9 = _reg_cons(name="F9", numero_control="DTE-01-M001P001-000000000000009")
		res_padded = construir_libro_consumidor([r_10, r_9])
		self.assertEqual(res_padded["filas"][0]["del_no"], "DTE-01-M001P001-000000000000009")
		self.assertEqual(res_padded["filas"][0]["al_no"], "DTE-01-M001P001-000000000000010")

		r_short_10 = _reg_cons(name="S10", numero_control="DTE-01-M001P002-10")
		r_short_9 = _reg_cons(name="S9", numero_control="DTE-01-M001P002-9")
		res_short = construir_libro_consumidor([r_short_10, r_short_9])
		self.assertEqual(res_short["filas"][0]["del_no"], "DTE-01-M001P002-9")
		self.assertEqual(res_short["filas"][0]["al_no"], "DTE-01-M001P002-10")

	def test_dos_puntos_de_venta_mismo_dia_dan_dos_filas(self):
		"""Mutación que detecta: agrupar solo por fecha y tipo ignorando el código de establecimiento y punto de venta."""
		p1 = _reg_cons(name="P1", fecha="2026-09-04", numero_control="DTE-01-M001P001-000000000000001")
		p2 = _reg_cons(name="P2", fecha="2026-09-04", numero_control="DTE-01-M001P002-000000000000001")
		res = construir_libro_consumidor([p2, p1])
		self.assertEqual(len(res["filas"]), 2)
		self.assertEqual([f["caja_sistema"] for f in res["filas"]], ["M001P001", "M001P002"])

	def test_fex_tipo_11_va_en_exportaciones(self):
		"""Mutación que detecta: sumar el tipo 11 en ventas gravadas o usar ``total_gravada`` en vez de ``monto_total_operacion``."""
		fex = _reg_cons(
			name="EXP1",
			tipo_dte="11",
			fecha="2026-09-04",
			numero_control="DTE-11-M001P001-000000000000001",
			total_gravada="200.00",
			iva="0.00",
			monto_total_operacion="275.00",
		)
		res = construir_libro_consumidor([fex])
		fila = res["filas"][0]
		self.assertEqual(fila["ventas_no_sujetas"], D("0.00"))
		self.assertEqual(fila["ventas_exentas"], D("0.00"))
		self.assertEqual(fila["ventas_gravadas"], D("0.00"))
		self.assertEqual(fila["exportaciones"], D("275.00"))
		self.assertEqual(fila["total_ventas_propias"], D("275.00"))

	def test_numero_control_irregular_va_en_su_propia_fila_con_aviso(self):
		"""Mutación que detecta: agrupar números de control irregulares o no emitir aviso en la vista previa."""
		reg_ok = _reg_cons(
			name="OK", numero_control="DTE-01-M001P001-000000000000001", total_gravada="11.30", iva="1.30"
		)
		irreg_1 = _reg_cons(name="IR1", numero_control="DTE-01-SINSEGMENTO", total_gravada="5.65", iva="0.65")
		irreg_2 = _reg_cons(
			name="IR2", numero_control="DTE-01-M001P001-ABC", total_gravada="5.65", iva="0.65"
		)

		res = construir_libro_consumidor([reg_ok, irreg_1, irreg_2])
		self.assertEqual(len(res["filas"]), 3)
		cajas = [f["caja_sistema"] for f in res["filas"]]
		self.assertEqual(cajas, ["M001P001", CODIGO_CAJA_IRREGULAR, CODIGO_CAJA_IRREGULAR])
		self.assertEqual(res["irregulares"], 2)
		self.assertTrue(any("número de control irregular" in a for a in res["avisos"]))

	def test_venta_a_cuenta_de_terceros_entra_como_propia_con_aviso(self):
		"""Mutación que detecta: omitir el aviso de venta a cuenta de terceros o mover el monto fuera de ventas propias."""
		d1 = _reg_cons(
			name="T1",
			numero_control="DTE-01-M001P001-000000000000001",
			total_gravada="11.30",
			iva="1.30",
			advertencias=ADVERTENCIA_VENTA_TERCERO,
		)
		d2 = _reg_cons(
			name="T2",
			numero_control="DTE-01-M001P001-000000000000002",
			total_gravada="11.30",
			iva="1.30",
			advertencias=ADVERTENCIA_VENTA_TERCERO,
		)
		res = construir_libro_consumidor([d1, d2])
		self.assertEqual(res["filas"][0]["ventas_gravadas"], D("22.60"))
		self.assertEqual(res["filas"][0]["ventas_terceros"], D("0.00"))
		self.assertIn("2 documentos traen venta a cuenta de terceros; revíselos.", res["avisos"])

	def test_totales_del_mes_consumidor(self):
		"""Mutación que detecta: sumar mal cantidad de documentos o columnas monetarias 6 a 11."""
		fe = _reg_cons(
			name="FE1",
			fecha="2026-09-04",
			numero_control="DTE-01-M001P001-000000000000001",
			total_no_suj="1.50",
			total_exenta="3.00",
			total_gravada="22.60",
			iva="2.60",
		)
		fex = _reg_cons(
			name="FEX1",
			tipo_dte="11",
			fecha="2026-09-04",
			numero_control="DTE-11-M001P001-000000000000001",
			monto_total_operacion="150.00",
		)
		tot = construir_libro_consumidor([fe, fex])["totales"]
		self.assertEqual(tot["cantidad_documentos"], 2)
		self.assertEqual(tot["ventas_no_sujetas"], D("1.50"))
		self.assertEqual(tot["ventas_exentas"], D("3.00"))
		self.assertEqual(tot["ventas_gravadas"], D("22.60"))
		self.assertEqual(tot["exportaciones"], D("150.00"))
		self.assertEqual(tot["total_ventas_propias"], D("177.10"))
		self.assertEqual(tot["ventas_terceros"], D("0.00"))


class TestResumenOperacionesYReglasUnit(unittest.TestCase):
	"""Pruebas unitarias del resumen de operaciones (§4), fuera de período (§5) y modo (§1)."""

	def test_iva_de_los_01_tomado_del_dte_no_dividido_entre_1_13(self):
		"""Mutación que detecta: recalcular el IVA de los 01 dividiendo entre 1.13 en vez de usar el campo ``iva`` del DTE."""
		# 10.00 / 1.13 = 8.8495... -> 8.85 (IVA 1.15); el DTE reporta iva = 1.16 (difiere en 1 centavo).
		fe = _reg_cons(total_gravada="10.00", iva="1.16", iva_retenido="0.09")
		cons = construir_libro_consumidor([fe])
		contrib = construir_libro_contribuyentes([])
		resumen = {
			f["clave"]: f
			for f in construir_resumen_operaciones(
				contrib["totales"],
				cons["totales"],
				iva_consumidor=cons["iva_01"],
				iva_retenido_consumidor=cons["iva_retenido_01"],
			)
		}
		fila_cons = resumen["gravadas_consumidores"]
		self.assertEqual(fila_cons["debito_fiscal"], D("1.16"))
		self.assertEqual(fila_cons["valor_neto"], D("8.84"))
		self.assertEqual(fila_cons["iva_retenido"], D("0.09"))
		self.assertIsNone(fila_cons["iva_percibido"])

	def test_resumen_operaciones_todas_las_filas(self):
		"""Mutación que detecta: alterar cualquier suma o mapeo de columna en las 9 filas del resumen (§4)."""
		ccf = _reg_contrib(
			total_no_suj="10.00",
			total_exenta="20.00",
			total_gravada="200.00",
			iva="26.00",
			iva_retenido="2.00",
			iva_percibido="1.50",
		)
		fe = _reg_cons(
			name="FE1",
			total_no_suj="5.00",
			total_exenta="15.00",
			total_gravada="113.00",
			iva="13.00",
			iva_retenido="1.00",
		)
		fex = _reg_cons(
			name="FEX1",
			tipo_dte="11",
			numero_control="DTE-11-M001P001-000000000000001",
			monto_total_operacion="300.00",
		)
		contrib = construir_libro_contribuyentes([ccf])
		cons = construir_libro_consumidor([fe, fex])
		filas = construir_resumen_operaciones(
			contrib["totales"],
			cons["totales"],
			iva_consumidor=cons["iva_01"],
			iva_retenido_consumidor=cons["iva_retenido_01"],
		)
		self.assertEqual(len(filas), 9)
		por_clave = {f["clave"]: f for f in filas}

		self.assertEqual(
			(
				por_clave["gravadas_contribuyentes"]["valor_neto"],
				por_clave["gravadas_contribuyentes"]["debito_fiscal"],
				por_clave["gravadas_contribuyentes"]["iva_retenido"],
				por_clave["gravadas_contribuyentes"]["iva_percibido"],
			),
			(D("200.00"), D("26.00"), D("2.00"), D("1.50")),
		)
		self.assertEqual(
			(
				por_clave["gravadas_consumidores"]["valor_neto"],
				por_clave["gravadas_consumidores"]["debito_fiscal"],
				por_clave["gravadas_consumidores"]["iva_retenido"],
				por_clave["gravadas_consumidores"]["iva_percibido"],
			),
			(D("100.00"), D("13.00"), D("1.00"), None),
		)
		self.assertEqual(
			(
				por_clave["total_gravadas"]["valor_neto"],
				por_clave["total_gravadas"]["debito_fiscal"],
				por_clave["total_gravadas"]["iva_retenido"],
				por_clave["total_gravadas"]["iva_percibido"],
			),
			(D("300.00"), D("39.00"), D("3.00"), D("1.50")),
		)
		self.assertEqual(por_clave["exentas_contribuyentes"]["valor_neto"], D("20.00"))
		self.assertEqual(por_clave["exentas_consumidores"]["valor_neto"], D("15.00"))
		self.assertEqual(por_clave["total_exentas"]["valor_neto"], D("35.00"))
		self.assertEqual(por_clave["no_sujetas"]["valor_neto"], D("15.00"))
		self.assertEqual(por_clave["exportaciones"]["valor_neto"], D("300.00"))
		self.assertEqual(
			(
				por_clave["total_operaciones"]["valor_neto"],
				por_clave["total_operaciones"]["debito_fiscal"],
				por_clave["total_operaciones"]["iva_retenido"],
				por_clave["total_operaciones"]["iva_percibido"],
			),
			(D("650.00"), D("39.00"), D("3.00"), D("1.50")),
		)

	def test_fuera_de_periodo_observacion_en_ambos_libros(self):
		"""Mutación que detecta: omitir o formatear mal la observación «Emitido en {mes año}: fuera de período»."""
		ccf_fuera = _reg_contrib(fecha="2026-08-18", fuera_de_periodo=1)
		ccf_normal = _reg_contrib(name="N", fecha="2026-09-05", fuera_de_periodo=0)
		filas_c = {f["name"]: f for f in construir_libro_contribuyentes([ccf_fuera, ccf_normal])["filas"]}
		self.assertEqual(filas_c["DTE-V-1"]["observacion"], "Emitido en agosto 2026: fuera de período")
		self.assertEqual(filas_c["N"]["observacion"], "")

		fe_fuera = _reg_cons(
			name="F1",
			fecha="2026-08-18",
			numero_control="DTE-01-M001P001-000000000000001",
			fuera_de_periodo=1,
		)
		fe_mismo_dia = _reg_cons(
			name="F2",
			fecha="2026-08-18",
			numero_control="DTE-01-M001P001-000000000000002",
			fuera_de_periodo=0,
		)
		res_cons = construir_libro_consumidor([fe_fuera, fe_mismo_dia])
		self.assertEqual(res_cons["filas"][0]["observacion"], "Emitido en agosto 2026: fuera de período")

	def test_modo_desconocido_rechazado_con_mensaje_de_compras(self):
		"""Mutación que detecta: aceptar un modo inválido o duplicar un mensaje distinto al de compras."""

		def _throw_sin_sitio(msg, exc=frappe.ValidationError, **_kw):
			raise exc(msg)

		with (
			patch("kontaflow_sv.libro_compras.consulta._", side_effect=lambda s: s),
			patch("kontaflow_sv.libro_compras.consulta.frappe.throw", side_effect=_throw_sin_sitio),
		):
			for modo_invalido in ("", "Preliminar", "definitivo", None, 123):
				with self.subTest(modo=modo_invalido):
					with self.assertRaises(frappe.ValidationError) as cm:
						validar_modo_libro(modo_invalido)
					self.assertEqual(str(cm.exception), "Indique un modo válido: Definitivo o Borrador.")


if __name__ == "__main__":
	unittest.main()
