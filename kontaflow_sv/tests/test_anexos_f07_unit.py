"""Pruebas unitarias puras (sin MariaDB ni sitio Frappe) de los anexos 1, 2, 3 y 5 del F-07."""

from __future__ import annotations

import json
import re
import unittest
from decimal import Decimal
from io import BytesIO

from openpyxl import load_workbook

from kontaflow_sv.anexos_f07 import anexo1, anexo2, anexo3, anexo5
from kontaflow_sv.anexos_f07.formato import (
	NIVEL_AVISO,
	NIVEL_ERROR,
	es_area_centroamericana,
	formatear_codigo_generacion,
	formatear_fecha_csv,
	formatear_importe_csv,
	formatear_numero_control,
	formatear_sello_recepcion,
	limpiar_identificador,
	limpiar_texto_csv,
	separar_nit_nrc_dui,
	serializar_csv,
	tiene_errores,
	validar_fecha_mismo_mes,
	validar_fecha_periodo_compra,
	validar_fecha_periodo_venta,
	validar_windows_1252,
)
from kontaflow_sv.anexos_f07.renta import (
	MENSAJE_EMPRESA_SIN_TIPO_INGRESO,
	codigo_tipo_ingreso_renta,
	tipo_ingreso_venta,
	tipo_operacion_venta,
	validar_tipo_ingreso_empresa,
)
from kontaflow_sv.anexos_f07.servicio import (
	MENSAJE_CUADRA_LIBRO,
	MENSAJE_NO_CUADRA_LIBRO,
	MENSAJE_SIN_OPERACIONES,
	MENSAJE_SIN_PROBLEMAS,
	calcular_control_por_tipo,
	calcular_totales_anexo,
	crear_xlsx_anexo,
	nombre_archivo_anexo,
)
from kontaflow_sv.ingesta.dte_venta import ADVERTENCIA_VENTA_TERCERO

D = Decimal
_CERO = D("0.00")
_CIEN = D("100.00")
_IVA_13 = D("13.00")
_FE_28_25 = D("28.25")

CLASIF_GASTO = {
	"clasif_tipo_operacion": "1 - Gravada",
	"clasif_clasificacion": "2 - Gasto",
	"clasif_sector": "2 - Comercio",
	"clasif_tipo_costo_gasto": "2 - Gastos de administración sin donación",
}

CLASIF_VACIA = {
	"clasif_tipo_operacion": "",
	"clasif_clasificacion": "",
	"clasif_sector": "",
	"clasif_tipo_costo_gasto": "",
}

TIPO_ING_COMERCIAL = "3 - Actividades Comerciales"


def _dte_venta_contrib(
	*,
	tipo_dte: str = "03",
	fecha: str = "2026-09-10",
	hora: str = "10:00:00",
	numero_control: str = "DTE-03-M001P001-000000000000001",
	codigo_generacion: str = "00000000-0000-0000-0000-000000000001",
	sello: str = "SELLO0001",
	receptor_tipo_documento: str = "36",
	receptor_documento: str = "0614-010190-101-1",
	receptor_nrc: str = "12345-6",
	receptor_nombre: str = "CLIENTE PRUEBA, S.A. DE C.V.",
	total_gravada: Decimal = _CIEN,
	total_exenta: Decimal = _CERO,
	total_no_suj: Decimal = _CERO,
	descu_gravada: Decimal = _CERO,
	descu_exenta: Decimal = _CERO,
	descu_no_suj: Decimal = _CERO,
	iva: Decimal = _IVA_13,
	advertencias: str = "",
) -> dict:
	return {
		"name": f"V-{numero_control or 'SIN'}",
		"tipo_dte": tipo_dte,
		"fecha_emision": fecha,
		"hora_emision": hora,
		"numero_control": numero_control,
		"codigo_generacion": codigo_generacion,
		"sello_recibido": sello,
		"receptor_tipo_documento": receptor_tipo_documento,
		"receptor_documento": receptor_documento,
		"receptor_nrc": receptor_nrc,
		"receptor_nombre": receptor_nombre,
		"total_gravada": total_gravada,
		"total_exenta": total_exenta,
		"total_no_suj": total_no_suj,
		"descu_gravada": descu_gravada,
		"descu_exenta": descu_exenta,
		"descu_no_suj": descu_no_suj,
		"iva": iva,
		"advertencias": advertencias,
	}


def _dte_venta_consumidor(
	*,
	tipo_dte: str = "01",
	fecha: str = "2026-09-10",
	hora: str = "10:00:00",
	numero_control: str = "DTE-01-M001P001-000000000000001",
	codigo_generacion: str = "00000000-0000-0000-0000-000000000010",
	total_gravada: Decimal = _FE_28_25,
	total_exenta: Decimal = _CERO,
	total_no_suj: Decimal = _CERO,
	descu_gravada: Decimal = _CERO,
	descu_exenta: Decimal = _CERO,
	descu_no_suj: Decimal = _CERO,
	monto_total_operacion: Decimal = _FE_28_25,
	receptor_nombre_pais: str | None = None,
	tipo_item_expor: int | None = None,
	dte_original: str | None = None,
) -> dict:
	return {
		"name": f"VC-{numero_control}",
		"tipo_dte": tipo_dte,
		"fecha_emision": fecha,
		"hora_emision": hora,
		"numero_control": numero_control,
		"codigo_generacion": codigo_generacion,
		"total_gravada": total_gravada,
		"total_exenta": total_exenta,
		"total_no_suj": total_no_suj,
		"descu_gravada": descu_gravada,
		"descu_exenta": descu_exenta,
		"descu_no_suj": descu_no_suj,
		"monto_total_operacion": monto_total_operacion,
		"receptor_nombre_pais": receptor_nombre_pais,
		"tipo_item_expor": tipo_item_expor,
		"dte_original": dte_original,
	}


def _dte_compra(
	*,
	tipo_dte: str = "03",
	fecha: str = "2026-09-10",
	hora: str = "09:00:00",
	numero_control: str = "DTE-03-M001P001-000000000000001",
	codigo_generacion: str = "00000000-0000-0000-0000-000000000101",
	sello: str = "SELLOC001",
	emisor_tipo_documento: str = "36",
	emisor_nit: str = "0614-120380-102-2",
	emisor_nrc: str = "200002",
	emisor_nombre: str = "PROVEEDOR PRUEBA, S.A. DE C.V.",
	total_gravada: Decimal = _CIEN,
	total_exenta: Decimal = _CERO,
	total_no_suj: Decimal = _CERO,
	descu_gravada: Decimal = _CERO,
	descu_exenta: Decimal = _CERO,
	descu_no_suj: Decimal = _CERO,
	iva: Decimal = _IVA_13,
	total_compra: Decimal = _CERO,
	sub_total: Decimal | None = None,
	clasif: dict | None = None,
) -> dict:
	datos_clasif = CLASIF_GASTO if clasif is None else clasif
	return {
		"name": f"C-{numero_control}",
		"tipo_dte": tipo_dte,
		"fecha_emision": fecha,
		"hora_emision": hora,
		"numero_control": numero_control,
		"codigo_generacion": codigo_generacion,
		"sello_recibido": sello,
		"emisor_tipo_documento": emisor_tipo_documento,
		"emisor_nit": emisor_nit,
		"emisor_nrc": emisor_nrc,
		"emisor_nombre": emisor_nombre,
		"total_gravada": total_gravada,
		"total_exenta": total_exenta,
		"total_no_suj": total_no_suj,
		"descu_gravada": descu_gravada,
		"descu_exenta": descu_exenta,
		"descu_no_suj": descu_no_suj,
		"iva": iva,
		"total_compra": total_compra,
		"sub_total": total_compra if sub_total is None else sub_total,
		**datos_clasif,
	}


class TestFormatoCSV(unittest.TestCase):
	def test_importe_dos_decimales_sin_miles(self):
		"""Mutación que detecta: poner separador de miles o emitir menos de dos decimales."""
		self.assertEqual(formatear_importe_csv(D("1500")), "1500.00")
		self.assertEqual(formatear_importe_csv(D("0")), "0.00")

	def test_importe_negativo_en_positivo_y_rechaza_float(self):
		"""Mutación que detecta: emitir signo negativo en importes o aceptar float."""
		self.assertEqual(formatear_importe_csv(D("-125.5")), "125.50")
		self.assertEqual(formatear_importe_csv(D("-0.00")), "0.00")
		with self.assertRaises(TypeError):
			formatear_importe_csv(12.5)  # type: ignore[arg-type]

	def test_fecha_formato_dmy(self):
		"""Mutación que detecta: formatear fechas en ISO en vez de DD/MM/AAAA."""
		self.assertEqual(formatear_fecha_csv("2026-09-05"), "05/09/2026")

	def test_identificadores_sin_guiones_plecas_ni_espacios(self):
		"""Mutación que detecta: dejar guiones, plecas o minúsculas en NIT, código o número de control."""
		self.assertEqual(limpiar_identificador("0614-010190/101 1"), "06140101901011")
		cod = formatear_codigo_generacion("abcdef01-2345-6789-abcd-ef0123456789")
		self.assertEqual(cod, "ABCDEF0123456789ABCDEF0123456789")
		self.assertEqual(len(cod), 32)
		num = formatear_numero_control("DTE-03-M001P001-000000000000001")
		self.assertEqual(num, "DTE03M001P001000000000000001")
		self.assertEqual(len(num), 28)

	def test_sello_recepcion_mayusculas_sin_espacios(self):
		"""Mutación que detecta: dejar espacios o minúsculas en el sello de recepción."""
		self.assertEqual(formatear_sello_recepcion(" 2026 abcd\tef01 "), "2026ABCDEF01")

	def test_texto_sin_punto_y_coma_ni_espacios_repetidos(self):
		"""Mutación que detecta: dejar punto y coma, saltos de línea o espacios repetidos en textos."""
		self.assertEqual(limpiar_texto_csv("  ACME;   S.A.\nDE C.V.  "), "ACME S.A. DE C.V.")

	def test_texto_tabulador_y_control_cambiados_por_espacio(self):
		"""Mutación que detecta: dejar tabuladores o caracteres de control en nombres de clientes o proveedores."""
		self.assertEqual(limpiar_texto_csv("EMPRESA\tUNO\x07DOS\x1fTRES"), "EMPRESA UNO DOS TRES")

	def test_serializar_csv_vacio_devuelve_cero_bytes(self):
		"""Mutación que detecta: devolver saltos de línea o encabezados cuando el anexo está vacío."""
		self.assertEqual(serializar_csv([]), b"")

	def test_serializar_csv_crlf_y_windows1252(self):
		"""Mutación que detecta: usar LF en vez de CRLF o codificar en UTF-8 en vez de Windows-1252."""
		contenido = serializar_csv([["05/09/2026", "PEÑA & CÍA", "100.00"]])
		self.assertTrue(contenido.endswith(b"\r\n"))
		self.assertNotIn(b"\n\n", contenido)
		self.assertEqual(contenido.decode("cp1252"), "05/09/2026;PEÑA & CÍA;100.00\r\n")

	def test_caracter_no_representable_en_windows1252_da_error(self):
		"""Mutación que detecta: omitir la validación de caracteres fuera de Windows-1252."""
		self.assertIsNone(validar_windows_1252(["COMPAÑÍA ÁÉÍÓÚ", "100.00"]))
		error = validar_windows_1252(["PROVEEDOR ✓ PRUEBA"])
		self.assertIsNotNone(error)
		self.assertIn("Windows-1252", error)

	def test_totales_suman_importes_ya_redondeados(self):
		"""Mutación que detecta: sumar importes con tercer decimal antes de redondear a dos decimales."""
		dte = _dte_venta_contrib(
			total_exenta=D("10.004"),
			total_no_suj=D("10.004"),
			total_gravada=D("10.004"),
			iva=D("1.30"),
		)
		filas, problemas = anexo1.construir_anexo1(
			[dte],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		self.assertEqual(problemas, [])
		# Sin redondear antes daría 30.012 -> 30.01; redondeando cada columna antes da 30.00
		self.assertEqual(filas[0]["total_ventas"], D("30.00"))

		filas_tot = [
			{"ventas_gravadas_locales": D("10.004")},
			{"ventas_gravadas_locales": D("10.004")},
			{"ventas_gravadas_locales": D("10.004")},
		]
		totales = calcular_totales_anexo(filas_tot, anexo1.COLUMNAS)
		self.assertEqual(totales["ventas_gravadas_locales"], D("30.00"))


class TestIdentificacion(unittest.TestCase):
	def test_separar_nit_14_digitos_va_en_columna_nit(self):
		"""Mutación que detecta: colocar el NIT en la columna DUI o conservar guiones."""
		self.assertEqual(
			separar_nit_nrc_dui("36", "0614-010190-101-1", "12345-6"),
			("06140101901011", "", None),
		)

	def test_separar_dui_tipo_13_va_en_columna_dui(self):
		"""Mutación que detecta: mezclar el DUI en la columna NIT o conservar guiones."""
		self.assertEqual(
			separar_nit_nrc_dui("13", "01234567-8", ""),
			("", "012345678", None),
		)

	def test_separar_dui_9_digitos_sin_tipo_va_en_columna_dui(self):
		"""Mutación que detecta: no reconocer un DUI de 9 dígitos cuando falta el tipo de documento."""
		self.assertEqual(
			separar_nit_nrc_dui("", "012345678", ""),
			("", "012345678", None),
		)

	def test_separar_nrc_sin_nit_ni_dui_sin_ceros_antepuestos(self):
		"""Mutación que detecta: anteponer ceros al NRC o ignorarlo cuando no hay NIT ni DUI."""
		self.assertEqual(
			separar_nit_nrc_dui("", "", "12345-6"),
			("123456", "", None),
		)

	def test_separar_nit_nrc_dui_quita_plecas_y_guiones(self):
		"""Mutación que detecta: dejar plecas (/) en NIT, DUI o NRC."""
		self.assertEqual(
			separar_nit_nrc_dui("36", "0614/010190-101/1", ""),
			("06140101901011", "", None),
		)
		self.assertEqual(
			separar_nit_nrc_dui("13", "0123/4567-8", ""),
			("", "012345678", None),
		)
		self.assertEqual(
			separar_nit_nrc_dui("", "", "123/45-6"),
			("123456", "", None),
		)

	def test_separar_sin_nit_nrc_ni_dui_da_error(self):
		"""Mutación que detecta: aceptar una fila sin NIT, NRC ni DUI."""
		nit_nrc, dui, err = separar_nit_nrc_dui("", "", "")
		self.assertEqual((nit_nrc, dui), ("", ""))
		self.assertIsNotNone(err)

	def test_nit_de_13_digitos_da_error(self):
		"""Mutación que detecta: aceptar un NIT con menos de 14 dígitos."""
		_nit, _dui, err = separar_nit_nrc_dui("36", "0614010190101", "")
		self.assertIsNotNone(err)
		self.assertIn("14", err)

	def test_dui_de_8_digitos_da_error(self):
		"""Mutación que detecta: aceptar un DUI con menos de 9 dígitos."""
		_nit, _dui, err = separar_nit_nrc_dui("13", "0123456-7", "")
		self.assertIsNotNone(err)
		self.assertIn("9", err)

	def test_nit_con_letras_da_error(self):
		"""Mutación que detecta: aceptar letras en el NIT."""
		_nit, _dui, err = separar_nit_nrc_dui("36", "0614010190101A", "")
		self.assertIsNotNone(err)
		self.assertIn("dígitos", err)

	def test_nrc_con_letras_da_error(self):
		"""Mutación que detecta: aceptar letras en el NRC."""
		_nit, _dui, err = separar_nit_nrc_dui("", "", "1234A6")
		self.assertIsNotNone(err)
		self.assertIn("dígitos", err)


class TestFechasPeriodo(unittest.TestCase):
	def test_fecha_venta_fuera_del_mes_da_error(self):
		"""Mutación que detecta: admitir en anexos de ventas fechas de un mes anterior o posterior."""
		self.assertIsNone(validar_fecha_periodo_venta("2026-09-15", 2026, 9))
		self.assertIsNotNone(validar_fecha_periodo_venta("2026-08-31", 2026, 9))
		self.assertIsNotNone(validar_fecha_periodo_venta("2026-10-01", 2026, 9))

	def test_fecha_compra_anexo3_admite_hasta_tres_meses_antes(self):
		"""Mutación que detecta: rechazar en anexo 3 compras dentro del plazo de tres meses anteriores."""
		self.assertIsNone(validar_fecha_periodo_compra("2026-09-15", 2026, 9))
		self.assertIsNone(validar_fecha_periodo_compra("2026-08-15", 2026, 9))
		self.assertIsNone(validar_fecha_periodo_compra("2026-07-15", 2026, 9))
		self.assertIsNone(validar_fecha_periodo_compra("2026-06-15", 2026, 9))
		# Cruce de año: febrero 2026 admite noviembre 2025 (3 meses)
		self.assertIsNone(validar_fecha_periodo_compra("2025-11-20", 2026, 2))

	def test_fecha_compra_anexo3_cuatro_meses_o_posterior_da_error(self):
		"""Mutación que detecta: admitir en anexo 3 compras de cuatro meses antes o posteriores al período."""
		self.assertIsNotNone(validar_fecha_periodo_compra("2026-05-31", 2026, 9))
		self.assertIsNotNone(validar_fecha_periodo_compra("2026-10-01", 2026, 9))
		self.assertIsNotNone(validar_fecha_periodo_compra("2025-10-20", 2026, 2))

	def test_fecha_mismo_mes_rechaza_mes_anterior(self):
		"""Mutación que detecta: admitir un mes anterior cuando la regla exige el mes del período."""
		self.assertIsNone(validar_fecha_mismo_mes("2026-09-01", 2026, 9))
		self.assertIsNotNone(validar_fecha_mismo_mes("2026-08-31", 2026, 9))


class TestRentaVentas(unittest.TestCase):
	def test_tipo_operacion_solo_gravada_es_1(self):
		"""Mutación que detecta: devolver un código distinto de 1 para ventas solo gravadas."""
		self.assertEqual(tipo_operacion_venta("03", D("100.00"), D("0"), D("0")), "1")

	def test_tipo_operacion_solo_exenta_o_no_sujeta_es_2(self):
		"""Mutación que detecta: devolver un código distinto de 2 para ventas solo exentas o no sujetas."""
		self.assertEqual(tipo_operacion_venta("03", D("0"), D("50.00"), D("0")), "2")
		self.assertEqual(tipo_operacion_venta("01", D("0"), D("0"), D("30.00")), "2")

	def test_tipo_operacion_mixta_es_4(self):
		"""Mutación que detecta: devolver un código distinto de 4 para ventas gravadas junto con exentas o no sujetas."""
		self.assertEqual(tipo_operacion_venta("03", D("100.00"), D("20.00"), D("0")), "4")
		self.assertEqual(tipo_operacion_venta("01", D("100.00"), D("0"), D("10.00")), "4")

	def test_tipo_operacion_fex_es_1(self):
		"""Mutación que detecta: clasificar la FEX con un tipo de operación distinto de 1."""
		self.assertEqual(tipo_operacion_venta("11", D("0"), D("0"), D("0")), "1")

	def test_tipo_ingreso_de_la_empresa_y_catalogo(self):
		"""Mutación que detecta: extraer mal el código de tipo de ingreso de la empresa o aceptar códigos inválidos."""
		self.assertEqual(codigo_tipo_ingreso_renta(TIPO_ING_COMERCIAL), "3")
		self.assertEqual(validar_tipo_ingreso_empresa(""), [])
		self.assertEqual(validar_tipo_ingreso_empresa(TIPO_ING_COMERCIAL), [])
		self.assertTrue(validar_tipo_ingreso_empresa("11 - Inexistente"))
		self.assertEqual(tipo_ingreso_venta("03", TIPO_ING_COMERCIAL), ("3", None, None))

	def test_empresa_sin_tipo_ingreso_da_error(self):
		"""Mutación que detecta: no exigir el tipo de ingreso configurado en la empresa para ventas locales."""
		cod, err, aviso = tipo_ingreso_venta("03", None)
		self.assertIsNone(cod)
		self.assertEqual(err, MENSAJE_EMPRESA_SIN_TIPO_INGRESO)
		self.assertIsNone(aviso)

	def test_tipo_ingreso_fex_bienes_7_y_servicios_9(self):
		"""Mutación que detecta: asignar mal el tipo de ingreso 7 (bienes) o 9 (servicios) a una FEX."""
		self.assertEqual(tipo_ingreso_venta("11", None, tipo_item_expor=1), ("7", None, None))
		self.assertEqual(tipo_ingreso_venta("11", None, tipo_item_expor=2), ("9", None, None))

	def test_tipo_ingreso_fex_ambos_3_es_7_con_aviso(self):
		"""Mutación que detecta: omitir el aviso o cambiar el código 7 para una FEX con tipoItemExpor 3."""
		cod, err, aviso = tipo_ingreso_venta(
			"11", None, tipo_item_expor=3, numero_control="DTE-11-M001P001-000000000000009"
		)
		self.assertEqual(cod, "7")
		self.assertIsNone(err)
		self.assertEqual(
			aviso,
			"La exportación DTE-11-M001P001-000000000000009 incluye bienes y servicios; "
			"se informa como exportación de bienes.",
		)


class TestAnexo1(unittest.TestCase):
	def test_columnas_d_e_f_g_y_20_campos(self):
		"""Mutación que detecta: dejar guiones en D/F, llenar G, alterar E o cambiar el número de columnas."""
		ccf = _dte_venta_contrib(
			sello=" sello 0001 ",
			receptor_nombre="CLIENTE; CON PUNTO Y COMA",
		)
		filas, problemas = anexo1.construir_anexo1(
			[ccf],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		self.assertEqual(problemas, [])
		csv_row = anexo1.fila_a_csv(filas[0])
		self.assertEqual(len(csv_row), 20)
		self.assertEqual(csv_row[0], "10/09/2026")  # A
		self.assertEqual(csv_row[1], "4")  # B
		self.assertEqual(csv_row[2], "03")  # C
		self.assertEqual(csv_row[3], "DTE03M001P001000000000000001")  # D
		self.assertEqual(csv_row[4], "SELLO0001")  # E mayúsculas sin espacios
		self.assertEqual(csv_row[5], "00000000000000000000000000000001")  # F
		self.assertEqual(csv_row[6], "")  # G vacío
		self.assertEqual(csv_row[7], "06140101901011")  # H
		self.assertEqual(csv_row[8], "CLIENTE CON PUNTO Y COMA")  # I sin ; ni espacios repetidos
		self.assertEqual(csv_row[19], "1")  # T

	def test_columna_p_sin_debito_fiscal(self):
		"""Mutación que detecta: sumar el débito fiscal M (IVA) dentro de la columna P del anexo 1."""
		ccf = _dte_venta_contrib(
			total_gravada=D("100.00"),
			total_exenta=D("0.00"),
			total_no_suj=D("0.00"),
			iva=D("13.00"),
		)
		filas, problemas = anexo1.construir_anexo1(
			[ccf],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		self.assertEqual(problemas, [])
		csv_row = anexo1.fila_a_csv(filas[0])
		self.assertEqual(csv_row[11], "100.00")  # L gravadas
		self.assertEqual(csv_row[12], "13.00")  # M débito fiscal
		self.assertEqual(csv_row[15], "100.00")  # P sin débito fiscal

	def test_nota_credito_05_en_positivo_y_dui_en_q(self):
		"""Mutación que detecta: emitir negativa una nota de crédito 05 o colocar el DUI en la columna H."""
		nc = _dte_venta_contrib(
			tipo_dte="05",
			numero_control="DTE-05-M001P001-000000000000002",
			codigo_generacion="00000000-0000-0000-0000-000000000002",
			receptor_tipo_documento="13",
			receptor_documento="01234567-8",
			receptor_nrc="",
			total_gravada=D("100.00"),
			iva=D("13.00"),
		)
		filas, problemas = anexo1.construir_anexo1(
			[nc],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		self.assertEqual(problemas, [])
		csv_nc = anexo1.fila_a_csv(filas[0])
		self.assertEqual(csv_nc[2], "05")
		self.assertEqual(csv_nc[7], "")  # H vacío
		self.assertEqual(csv_nc[11], "100.00")
		self.assertEqual(csv_nc[12], "13.00")
		self.assertEqual(csv_nc[15], "100.00")  # P sin débito fiscal
		self.assertEqual(csv_nc[16], "012345678")  # Q DUI sin guiones

	def test_columnas_r_y_s_renta(self):
		"""Mutación que detecta: asignar mal R (tipo de operación) o S (tipo de ingreso) en anexo 1."""
		ccf_mixto = _dte_venta_contrib(
			total_gravada=D("200.00"),
			total_exenta=D("50.00"),
			iva=D("26.00"),
		)
		filas, problemas = anexo1.construir_anexo1(
			[ccf_mixto],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		self.assertEqual(problemas, [])
		csv_row = anexo1.fila_a_csv(filas[0])
		self.assertEqual(csv_row[17], "4")  # R mixta
		self.assertEqual(csv_row[18], "3")  # S tipo ingreso empresa

	def test_anexo1_empresa_sin_tipo_ingreso_da_error(self):
		"""Mutación que detecta: permitir anexo 1 desde enero 2025 sin tipo de ingreso en la empresa."""
		_filas, problemas = anexo1.construir_anexo1(
			[_dte_venta_contrib()],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa="",
		)
		errores = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_ERROR]
		self.assertIn(MENSAJE_EMPRESA_SIN_TIPO_INGRESO, errores)

	def test_anexo1_fecha_fuera_del_mes_da_error(self):
		"""Mutación que detecta: aceptar un DTE de otro mes en el anexo 1."""
		_filas, problemas = anexo1.construir_anexo1(
			[_dte_venta_contrib(fecha="2026-08-20")],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		errores = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("fuera del período" in m for m in errores))

	def test_anexo1_caracter_no_cp1252_da_error(self):
		"""Mutación que detecta: permitir caracteres no codificables en Windows-1252 en anexo 1."""
		_filas, problemas = anexo1.construir_anexo1(
			[_dte_venta_contrib(receptor_nombre="CLIENTE ✓")],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		errores = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("Windows-1252" in m for m in errores))

	def test_anexo1_aviso_venta_a_terceros(self):
		"""Mutación que detecta: omitir el aviso cuando un DTE trae venta a cuenta de terceros."""
		_filas, problemas = anexo1.construir_anexo1(
			[_dte_venta_contrib(advertencias=ADVERTENCIA_VENTA_TERCERO)],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		self.assertFalse(tiene_errores(problemas))
		avisos = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_AVISO]
		self.assertEqual(len(avisos), 1)

	def test_anexo1_sello_vacio_da_error(self):
		"""Mutación que detecta: aceptar sello de recepción vacío en el anexo 1."""
		_filas, problemas = anexo1.construir_anexo1(
			[_dte_venta_contrib(sello="")],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		errores = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("sello" in m.lower() for m in errores))

	def test_anexo1_codigo_generacion_vacio_da_error(self):
		"""Mutación que detecta: aceptar código de generación vacío en el anexo 1."""
		_filas, problemas = anexo1.construir_anexo1(
			[_dte_venta_contrib(codigo_generacion="")],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		errores = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("código de generación" in m.lower() for m in errores))

	def test_anexo1_numero_control_vacio_da_error(self):
		"""Mutación que detecta: aceptar número de control vacío en el anexo 1."""
		_filas, problemas = anexo1.construir_anexo1(
			[_dte_venta_contrib(numero_control="")],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		errores = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("número de control" in m.lower() for m in errores))

	def test_anexo1_periodo_anterior_2025_renta_en_cero_sin_exigir_tipo_ingreso(self):
		"""Mutación que detecta: exigir tipo de ingreso o no poner R y S en 0 antes de enero de 2025."""
		filas, problemas = anexo1.construir_anexo1(
			[_dte_venta_contrib(fecha="2024-12-15")],
			anio_periodo=2024,
			mes_periodo=12,
			tipo_ingreso_empresa="",
		)
		self.assertEqual(problemas, [])
		csv_row = anexo1.fila_a_csv(filas[0])
		self.assertEqual(csv_row[17], "0")  # R
		self.assertEqual(csv_row[18], "0")  # S

	def test_anexo1_enero_2025_exige_renta(self):
		"""Mutación que detecta: desplazar PERIODO_INICIO_RENTA_VENTAS a (2025, 2) o posterior en anexo 1."""
		dte = _dte_venta_contrib(fecha="2025-01-15")
		_filas_err, problemas_err = anexo1.construir_anexo1(
			[dte],
			anio_periodo=2025,
			mes_periodo=1,
			tipo_ingreso_empresa="",
		)
		errores = [p["mensaje"] for p in problemas_err if p["nivel"] == NIVEL_ERROR]
		self.assertIn(MENSAJE_EMPRESA_SIN_TIPO_INGRESO, errores)

		filas_ok, problemas_ok = anexo1.construir_anexo1(
			[dte],
			anio_periodo=2025,
			mes_periodo=1,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		self.assertEqual(problemas_ok, [])
		csv_row = anexo1.fila_a_csv(filas_ok[0])
		self.assertNotEqual(csv_row[17], "0")  # R
		self.assertNotEqual(csv_row[18], "0")  # S
		self.assertEqual(csv_row[17], "1")
		self.assertEqual(csv_row[18], "3")

	def test_columna_p_incluye_exenta_j_y_no_sujeta_k_sin_gravada(self):
		"""Mutación que detecta: omitir J (ventas exentas) o K (ventas no sujetas) al calcular P en anexo 1."""
		ccf = _dte_venta_contrib(
			total_gravada=D("0.00"),
			total_exenta=D("40.00"),
			total_no_suj=D("15.00"),
			iva=D("0.00"),
		)
		filas, problemas = anexo1.construir_anexo1(
			[ccf],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		self.assertEqual(problemas, [])
		csv_row = anexo1.fila_a_csv(filas[0])
		self.assertEqual(csv_row[9], "40.00")  # J ventas exentas
		self.assertEqual(csv_row[10], "15.00")  # K ventas no sujetas
		self.assertEqual(csv_row[11], "0.00")  # L ventas gravadas locales
		self.assertEqual(csv_row[15], "55.00")  # P = J + K + L + N

	def test_nota_credito_05_desde_importes_consulta_sale_en_positivo_en_csv(self):
		"""Mutación que detecta: aplicar signo negativo a una nota de crédito 05 en el CSV del anexo 1."""
		nc = _dte_venta_contrib(
			tipo_dte="05",
			numero_control="DTE-05-M001P001-000000000000005",
			codigo_generacion="00000000-0000-0000-0000-000000000005",
			total_gravada=D("0.00"),
			total_exenta=D("0.00"),
			total_no_suj=D("0.00"),
			iva=D("0.00"),
		)
		# _importes_exactos_venta lee tabKontaFlow DTE Venta sin aplicar signo (05 en positivo en BD)
		importes_consulta = {
			nc["name"]: {
				"total_no_suj": D("0.00"),
				"total_exenta": D("20.00"),
				"total_gravada": D("110.00"),
				"descu_no_suj": D("0.00"),
				"descu_exenta": D("0.00"),
				"descu_gravada": D("10.00"),
				"iva": D("13.00"),
				"iva_retenido": D("0.00"),
				"iva_percibido": D("0.00"),
			}
		}
		filas, problemas = anexo1.construir_anexo1(
			[nc],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
			importes=importes_consulta,
		)
		self.assertEqual(problemas, [])
		self.assertEqual(filas[0]["ventas_exentas"], D("20.00"))
		self.assertEqual(filas[0]["ventas_gravadas_locales"], D("100.00"))
		self.assertEqual(filas[0]["debito_fiscal"], D("13.00"))
		self.assertEqual(filas[0]["total_ventas"], D("120.00"))
		csv_row = anexo1.fila_a_csv(filas[0])
		self.assertEqual(csv_row[2], "05")
		self.assertEqual(csv_row[9], "20.00")
		self.assertEqual(csv_row[11], "100.00")
		self.assertEqual(csv_row[12], "13.00")
		self.assertEqual(csv_row[15], "120.00")
		linea_csv = serializar_csv([csv_row]).decode("cp1252")
		self.assertIn(";20.00;0.00;100.00;13.00;0.00;0.00;120.00;", linea_csv)


class TestAnexo2(unittest.TestCase):
	def test_agrupacion_por_dia_del_al_y_n_con_iva_incluido(self):
		"""Mutación que detecta: no agrupar por día, invertir del/al o descontar el IVA de N."""
		fe1 = _dte_venta_consumidor(
			fecha="2026-09-04",
			hora="09:00:00",
			numero_control="DTE-01-M001P001-000000000000001",
			codigo_generacion="00000000-0000-0000-0000-000000000011",
			total_gravada=D("11.30"),
		)
		fe2 = _dte_venta_consumidor(
			fecha="2026-09-04",
			hora="15:00:00",
			numero_control="DTE-01-M001P001-000000000000002",
			codigo_generacion="00000000-0000-0000-0000-000000000012",
			total_gravada=D("22.60"),
		)
		filas, problemas = anexo2.construir_anexo2(
			[fe2, fe1],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		self.assertEqual(problemas, [])
		self.assertEqual(len(filas), 1)

		csv_d1 = anexo2.fila_a_csv(filas[0])
		self.assertEqual(len(csv_d1), 23)
		self.assertEqual(csv_d1[0], "04/09/2026")
		self.assertEqual(csv_d1[2], "01")
		self.assertEqual(csv_d1[3:7], ["N/A", "N/A", "N/A", "N/A"])
		self.assertEqual(csv_d1[7], "00000000000000000000000000000011")  # H primero del día
		self.assertEqual(csv_d1[8], "00000000000000000000000000000012")  # I último del día
		self.assertEqual(csv_d1[9], "")  # J máquina registradora
		self.assertEqual(csv_d1[13], "33.90")  # N con IVA incluido
		self.assertEqual(csv_d1[19], "33.90")  # T total
		self.assertEqual(csv_d1[20], "1")  # U tipo operación
		self.assertEqual(csv_d1[21], "3")  # V tipo ingreso
		self.assertEqual(csv_d1[22], "2")  # W anexo

	def test_dos_dias_dan_dos_filas(self):
		"""Mutación que detecta: mezclar ventas de días distintos en una sola fila del anexo 2."""
		fe_d1 = _dte_venta_consumidor(
			fecha="2026-09-04",
			numero_control="DTE-01-M001P001-000000000000001",
			codigo_generacion="00000000-0000-0000-0000-000000000011",
			total_gravada=D("11.30"),
		)
		fe_d2 = _dte_venta_consumidor(
			fecha="2026-09-05",
			numero_control="DTE-01-M001P001-000000000000002",
			codigo_generacion="00000000-0000-0000-0000-000000000012",
			total_gravada=D("5.65"),
		)
		filas, problemas = anexo2.construir_anexo2(
			[fe_d2, fe_d1],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		self.assertEqual(problemas, [])
		self.assertEqual(len(filas), 2)
		self.assertEqual(filas[0]["fecha"], "04/09/2026")
		self.assertEqual(filas[1]["fecha"], "05/09/2026")

	def test_fex_bienes_guatemala_en_o_y_tipo_ingreso_7(self):
		"""Mutación que detecta: ubicar una FEX de bienes a Guatemala fuera de la columna O o sin ingreso 7."""
		fex_gt = _dte_venta_consumidor(
			tipo_dte="11",
			fecha="2026-09-06",
			numero_control="DTE-11-M001P001-000000000000001",
			codigo_generacion="00000000-0000-0000-0000-000000000021",
			monto_total_operacion=D("300.00"),
			receptor_nombre_pais="Guatemala",
			dte_original=json.dumps({"emisor": {"tipoItemExpor": 1}}),
		)
		filas, problemas = anexo2.construir_anexo2([fex_gt], anio_periodo=2026, mes_periodo=9)
		self.assertEqual(problemas, [])
		self.assertEqual(filas[0]["exportaciones_centroamerica"], D("300.00"))
		self.assertEqual(filas[0]["exportaciones_fuera_centroamerica"], D("0.00"))
		self.assertEqual(filas[0]["tipo_ingreso"], "7")

	def test_fex_bienes_el_salvador_en_o(self):
		"""Mutación que detecta: dejar El Salvador fuera de la lista del área centroamericana."""
		self.assertTrue(es_area_centroamericana("El Salvador"))
		fex_sv = _dte_venta_consumidor(
			tipo_dte="11",
			fecha="2026-09-06",
			numero_control="DTE-11-M001P001-000000000000004",
			codigo_generacion="00000000-0000-0000-0000-000000000024",
			monto_total_operacion=D("250.00"),
			receptor_nombre_pais="EL SALVADOR",
			tipo_item_expor=1,
		)
		filas, problemas = anexo2.construir_anexo2([fex_sv], anio_periodo=2026, mes_periodo=9)
		self.assertEqual(problemas, [])
		self.assertEqual(filas[0]["exportaciones_centroamerica"], D("250.00"))
		self.assertEqual(filas[0]["exportaciones_fuera_centroamerica"], D("0.00"))

	def test_fex_bienes_fuera_centroamerica_en_p(self):
		"""Mutación que detecta: ubicar una FEX de bienes fuera de Centroamérica en O en vez de P."""
		self.assertFalse(es_area_centroamericana("Estados Unidos"))
		fex_us = _dte_venta_consumidor(
			tipo_dte="11",
			fecha="2026-09-06",
			numero_control="DTE-11-M001P001-000000000000002",
			codigo_generacion="00000000-0000-0000-0000-000000000022",
			monto_total_operacion=D("400.00"),
			receptor_nombre_pais="Estados Unidos",
			dte_original=json.dumps({"emisor": {"tipoItemExpor": 1}}),
		)
		filas, problemas = anexo2.construir_anexo2([fex_us], anio_periodo=2026, mes_periodo=9)
		self.assertEqual(problemas, [])
		self.assertEqual(filas[0]["exportaciones_centroamerica"], D("0.00"))
		self.assertEqual(filas[0]["exportaciones_fuera_centroamerica"], D("400.00"))
		self.assertEqual(filas[0]["tipo_ingreso"], "7")

	def test_fex_servicios_en_q_y_tipo_ingreso_9(self):
		"""Mutación que detecta: ubicar una FEX de servicios en exportaciones de bienes o sin ingreso 9."""
		fex_srv = _dte_venta_consumidor(
			tipo_dte="11",
			fecha="2026-09-06",
			numero_control="DTE-11-M001P001-000000000000003",
			codigo_generacion="00000000-0000-0000-0000-000000000023",
			monto_total_operacion=D("500.00"),
			receptor_nombre_pais="España",
			dte_original=json.dumps({"emisor": {"tipoItemExpor": 2}}),
		)
		filas, problemas = anexo2.construir_anexo2([fex_srv], anio_periodo=2026, mes_periodo=9)
		self.assertEqual(problemas, [])
		self.assertEqual(filas[0]["exportaciones_servicios"], D("500.00"))
		self.assertEqual(filas[0]["exportaciones_centroamerica"], D("0.00"))
		self.assertEqual(filas[0]["exportaciones_fuera_centroamerica"], D("0.00"))
		self.assertEqual(filas[0]["tipo_ingreso"], "9")

	def test_fex_tipo_item_3_en_o_con_aviso(self):
		"""Mutación que detecta: no informar una FEX mixta (tipoItemExpor 3) como bienes u omitir su aviso."""
		fex_mix = _dte_venta_consumidor(
			tipo_dte="11",
			fecha="2026-09-06",
			numero_control="DTE-11-M001P001-000000000000005",
			codigo_generacion="00000000-0000-0000-0000-000000000025",
			monto_total_operacion=D("180.00"),
			receptor_nombre_pais="Costa Rica",
			tipo_item_expor=3,
		)
		filas, problemas = anexo2.construir_anexo2([fex_mix], anio_periodo=2026, mes_periodo=9)
		self.assertFalse(tiene_errores(problemas))
		self.assertEqual(filas[0]["exportaciones_centroamerica"], D("180.00"))
		self.assertEqual(filas[0]["tipo_ingreso"], "7")
		avisos = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_AVISO]
		self.assertEqual(len(avisos), 1)
		self.assertIn("bienes y servicios", avisos[0])

	def test_fex_sin_pais_da_error(self):
		"""Mutación que detecta: omitir el error cuando una FEX no indica el país del cliente."""
		fex_sin_pais = _dte_venta_consumidor(
			tipo_dte="11",
			fecha="2026-09-07",
			monto_total_operacion=D("100.00"),
			receptor_nombre_pais="",
			tipo_item_expor=1,
		)
		_filas, problemas = anexo2.construir_anexo2([fex_sin_pais], anio_periodo=2026, mes_periodo=9)
		self.assertTrue(tiene_errores(problemas))
		self.assertTrue(any("país" in p["mensaje"] for p in problemas))

	def test_anexo2_codigo_generacion_vacio_da_error(self):
		"""Mutación que detecta: aceptar código de generación vacío en el anexo 2."""
		fe = _dte_venta_consumidor(codigo_generacion="")
		_filas, problemas = anexo2.construir_anexo2(
			[fe], anio_periodo=2026, mes_periodo=9, tipo_ingreso_empresa=TIPO_ING_COMERCIAL
		)
		errores = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("código de generación" in m.lower() for m in errores))

	def test_anexo2_periodo_anterior_2025_renta_en_cero_sin_exigir_tipo_ingreso(self):
		"""Mutación que detecta: exigir tipo de ingreso o no poner U y V en 0 antes de enero de 2025."""
		fe = _dte_venta_consumidor(fecha="2024-12-20")
		filas, problemas = anexo2.construir_anexo2(
			[fe], anio_periodo=2024, mes_periodo=12, tipo_ingreso_empresa=""
		)
		self.assertEqual(problemas, [])
		csv_row = anexo2.fila_a_csv(filas[0])
		self.assertEqual(csv_row[20], "0")  # U
		self.assertEqual(csv_row[21], "0")  # V

	def test_anexo2_enero_2025_exige_renta(self):
		"""Mutación que detecta: desplazar PERIODO_INICIO_RENTA_VENTAS a (2025, 2) o posterior en anexo 2."""
		fe = _dte_venta_consumidor(fecha="2025-01-20")
		_filas_err, problemas_err = anexo2.construir_anexo2(
			[fe], anio_periodo=2025, mes_periodo=1, tipo_ingreso_empresa=""
		)
		errores = [p["mensaje"] for p in problemas_err if p["nivel"] == NIVEL_ERROR]
		self.assertIn(MENSAJE_EMPRESA_SIN_TIPO_INGRESO, errores)

		filas_ok, problemas_ok = anexo2.construir_anexo2(
			[fe], anio_periodo=2025, mes_periodo=1, tipo_ingreso_empresa=TIPO_ING_COMERCIAL
		)
		self.assertEqual(problemas_ok, [])
		csv_row = anexo2.fila_a_csv(filas_ok[0])
		self.assertNotEqual(csv_row[20], "0")  # U
		self.assertNotEqual(csv_row[21], "0")  # V
		self.assertEqual(csv_row[20], "1")
		self.assertEqual(csv_row[21], "3")

	def test_mismo_dia_fe_01_y_fex_11_dan_dos_filas(self):
		"""Mutación que detecta: omitir tipo_dte de la clave de agrupación diaria del anexo 2.

		La empresa declara el tipo de ingreso 7 (exportaciones de bienes): la FE gravada y la FEX de
		bienes comparten así fecha, tipo de operación (1) y tipo de ingreso (7), y solo el tipo de
		documento las separa.
		"""
		fe = _dte_venta_consumidor(
			tipo_dte="01",
			fecha="2026-09-10",
			hora="09:00:00",
			numero_control="DTE-01-M001P001-000000000000031",
			codigo_generacion="00000000-0000-0000-0000-000000000031",
			total_gravada=D("11.30"),
		)
		fex = _dte_venta_consumidor(
			tipo_dte="11",
			fecha="2026-09-10",
			hora="10:00:00",
			numero_control="DTE-11-M001P001-000000000000032",
			codigo_generacion="00000000-0000-0000-0000-000000000032",
			monto_total_operacion=D("300.00"),
			receptor_nombre_pais="Guatemala",
			tipo_item_expor=1,
		)
		filas, problemas = anexo2.construir_anexo2(
			[fe, fex],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa="7 - Exportaciones de bienes",
		)
		self.assertEqual(problemas, [])
		self.assertEqual(len(filas), 2)
		self.assertEqual([f["tipo_documento"] for f in filas], ["01", "11"])
		self.assertEqual([(f["tipo_operacion"], f["tipo_ingreso"]) for f in filas], [("1", "7"), ("1", "7")])

	def test_mismo_dia_fex_bienes_y_fex_servicios_dan_dos_filas(self):
		"""Mutación que detecta: omitir tipo_ingreso de la clave de agrupación diaria del anexo 2."""
		fex_bienes = _dte_venta_consumidor(
			tipo_dte="11",
			fecha="2026-09-10",
			hora="09:00:00",
			numero_control="DTE-11-M001P001-000000000000033",
			codigo_generacion="00000000-0000-0000-0000-000000000033",
			monto_total_operacion=D("300.00"),
			receptor_nombre_pais="Guatemala",
			tipo_item_expor=1,
		)
		fex_serv = _dte_venta_consumidor(
			tipo_dte="11",
			fecha="2026-09-10",
			hora="11:00:00",
			numero_control="DTE-11-M001P001-000000000000034",
			codigo_generacion="00000000-0000-0000-0000-000000000034",
			monto_total_operacion=D("500.00"),
			receptor_nombre_pais="España",
			tipo_item_expor=2,
		)
		filas, problemas = anexo2.construir_anexo2(
			[fex_bienes, fex_serv],
			anio_periodo=2026,
			mes_periodo=9,
		)
		self.assertEqual(problemas, [])
		self.assertEqual(len(filas), 2)
		self.assertEqual([f["tipo_ingreso"] for f in filas], ["7", "9"])

	def test_mismo_dia_dos_fex_bienes_dan_una_fila_con_suma(self):
		"""Mutación que detecta: no agrupar ni sumar dos FEX de bienes emitidas el mismo día en anexo 2."""
		fex1 = _dte_venta_consumidor(
			tipo_dte="11",
			fecha="2026-09-10",
			hora="09:00:00",
			numero_control="DTE-11-M001P001-000000000000035",
			codigo_generacion="00000000-0000-0000-0000-000000000035",
			monto_total_operacion=D("100.00"),
			receptor_nombre_pais="Guatemala",
			tipo_item_expor=1,
		)
		fex2 = _dte_venta_consumidor(
			tipo_dte="11",
			fecha="2026-09-10",
			hora="14:00:00",
			numero_control="DTE-11-M001P001-000000000000036",
			codigo_generacion="00000000-0000-0000-0000-000000000036",
			monto_total_operacion=D("250.00"),
			receptor_nombre_pais="Estados Unidos",
			tipo_item_expor=1,
		)
		filas, problemas = anexo2.construir_anexo2(
			[fex2, fex1],
			anio_periodo=2026,
			mes_periodo=9,
		)
		self.assertEqual(problemas, [])
		self.assertEqual(len(filas), 1)
		self.assertEqual(filas[0]["tipo_ingreso"], "7")
		self.assertEqual(filas[0]["exportaciones_centroamerica"], D("100.00"))
		self.assertEqual(filas[0]["exportaciones_fuera_centroamerica"], D("250.00"))
		self.assertEqual(filas[0]["total_ventas"], D("350.00"))
		self.assertEqual(filas[0]["numero_documento_del"], "00000000000000000000000000000035")
		self.assertEqual(filas[0]["numero_documento_al"], "00000000000000000000000000000036")

	def test_mismo_dia_fe_gravada_y_fe_exenta_dan_dos_filas(self):
		"""Mutación que detecta: omitir tipo_operacion de la clave de agrupación diaria del anexo 2."""
		fe_gravada = _dte_venta_consumidor(
			tipo_dte="01",
			fecha="2026-09-10",
			hora="09:00:00",
			numero_control="DTE-01-M001P001-000000000000037",
			codigo_generacion="00000000-0000-0000-0000-000000000037",
			total_gravada=D("11.30"),
			total_exenta=D("0.00"),
		)
		fe_exenta = _dte_venta_consumidor(
			tipo_dte="01",
			fecha="2026-09-10",
			hora="12:00:00",
			numero_control="DTE-01-M001P001-000000000000038",
			codigo_generacion="00000000-0000-0000-0000-000000000038",
			total_gravada=D("0.00"),
			total_exenta=D("20.00"),
		)
		filas, problemas = anexo2.construir_anexo2(
			[fe_gravada, fe_exenta],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		self.assertEqual(problemas, [])
		self.assertEqual(len(filas), 2)
		self.assertEqual([f["tipo_operacion"] for f in filas], ["1", "2"])

	def test_fex_tipo_item_desconocido_da_error_en_diciembre_2024(self):
		"""Mutación que detecta: dejar sin error una FEX con tipoItemExpor desconocido antes de enero de 2025."""
		fex = _dte_venta_consumidor(
			tipo_dte="11",
			fecha="2024-12-10",
			numero_control="DTE-11-M001P001-000000000000099",
			monto_total_operacion=D("100.00"),
			receptor_nombre_pais="Guatemala",
			tipo_item_expor=99,
		)
		_filas, problemas = anexo2.construir_anexo2([fex], anio_periodo=2024, mes_periodo=12)
		errores = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_ERROR]
		self.assertEqual(
			errores,
			["La exportación DTE-11-M001P001-000000000000099 no indica si vende bienes o servicios."],
		)

	def test_fex_tipo_item_desconocido_da_un_solo_error_en_enero_2025(self):
		"""Mutación que detecta: omitir o duplicar el error de FEX con tipoItemExpor desconocido desde enero de 2025."""
		fex = _dte_venta_consumidor(
			tipo_dte="11",
			fecha="2025-01-10",
			numero_control="DTE-11-M001P001-000000000000099",
			monto_total_operacion=D("100.00"),
			receptor_nombre_pais="Guatemala",
			tipo_item_expor=99,
		)
		_filas, problemas = anexo2.construir_anexo2([fex], anio_periodo=2025, mes_periodo=1)
		errores = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_ERROR]
		self.assertEqual(
			errores,
			["La exportación DTE-11-M001P001-000000000000099 no indica si vende bienes o servicios."],
		)


class TestAnexo3(unittest.TestCase):
	def test_columna_g_exenta_mas_no_sujeta_y_21_campos(self):
		"""Mutación que detecta: no sumar exenta y no sujeta en G o cambiar el número de columnas."""
		ccf = _dte_compra(
			tipo_dte="03",
			total_exenta=D("25.00"),
			total_no_suj=D("15.00"),
			total_gravada=D("100.00"),
			iva=D("13.00"),
		)
		filas, problemas = anexo3.construir_anexo3([ccf], anio_periodo=2026, mes_periodo=9)
		self.assertEqual(problemas, [])
		csv_ccf = anexo3.fila_a_csv(filas[0])
		self.assertEqual(len(csv_ccf), 21)
		self.assertEqual(csv_ccf[6], "40.00")  # G = exenta + no sujeta
		self.assertEqual(csv_ccf[9], "100.00")  # J = gravada
		self.assertEqual(csv_ccf[13], "13.00")  # N = crédito fiscal
		self.assertEqual(csv_ccf[14], "140.00")  # O = G..M sin N
		self.assertEqual(csv_ccf[20], "3")  # U = anexo

	def test_columna_o_sin_credito_fiscal(self):
		"""Mutación que detecta: incluir el crédito fiscal N (IVA) en la columna O del anexo 3."""
		ccf = _dte_compra(total_gravada=D("100.00"), iva=D("13.00"))
		filas, problemas = anexo3.construir_anexo3([ccf], anio_periodo=2026, mes_periodo=9)
		self.assertEqual(problemas, [])
		csv_ccf = anexo3.fila_a_csv(filas[0])
		self.assertEqual(csv_ccf[13], "13.00")  # N crédito fiscal
		self.assertEqual(csv_ccf[14], "100.00")  # O sin crédito fiscal

	def test_nota_credito_05_en_positivo(self):
		"""Mutación que detecta: emitir en negativo una nota de crédito 05 en el anexo 3."""
		nc = _dte_compra(
			tipo_dte="05",
			numero_control="DTE-05-M001P001-000000000000002",
			codigo_generacion="00000000-0000-0000-0000-000000000102",
			total_gravada=D("50.00"),
			iva=D("6.50"),
		)
		filas, problemas = anexo3.construir_anexo3([nc], anio_periodo=2026, mes_periodo=9)
		self.assertEqual(problemas, [])
		csv_nc = anexo3.fila_a_csv(filas[0])
		self.assertEqual(csv_nc[2], "05")
		self.assertEqual(csv_nc[9], "50.00")
		self.assertEqual(csv_nc[13], "6.50")
		self.assertEqual(csv_nc[14], "50.00")

	def test_columnas_q_a_t_solo_codigo(self):
		"""Mutación que detecta: dejar el texto descriptivo junto al código en las columnas Q a T."""
		ccf = _dte_compra()
		filas, problemas = anexo3.construir_anexo3([ccf], anio_periodo=2026, mes_periodo=9)
		self.assertEqual(problemas, [])
		csv_ccf = anexo3.fila_a_csv(filas[0])
		self.assertEqual(csv_ccf[16:20], ["1", "2", "2", "2"])

	def test_dte_sin_clasificar_da_error(self):
		"""Mutación que detecta: permitir un DTE de compra sin clasificación completa desde febrero de 2024."""
		sin_clasif = _dte_compra(clasif=CLASIF_VACIA)
		_filas, problemas = anexo3.construir_anexo3([sin_clasif], anio_periodo=2026, mes_periodo=9)
		mensajes = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("clasificación" in m for m in mensajes))

	def test_compra_de_4_meses_antes_da_error(self):
		"""Mutación que detecta: permitir una compra de más de tres meses antes del período en el anexo 3."""
		vieja = _dte_compra(fecha="2026-05-15")
		_filas, problemas = anexo3.construir_anexo3([vieja], anio_periodo=2026, mes_periodo=9)
		mensajes = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("tres meses" in m for m in mensajes))

	def test_anexo3_codigo_generacion_vacio_da_error(self):
		"""Mutación que detecta: aceptar código de generación vacío en el anexo 3."""
		_filas, problemas = anexo3.construir_anexo3(
			[_dte_compra(codigo_generacion="")], anio_periodo=2026, mes_periodo=9
		)
		mensajes = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("código de generación" in m.lower() for m in mensajes))

	def test_anexo3_periodo_anterior_febrero_2024_renta_en_cero_sin_clasificar(self):
		"""Mutación que detecta: exigir clasificación o no poner Q a T en 0 antes de febrero de 2024."""
		dte = _dte_compra(fecha="2024-01-15", clasif=CLASIF_VACIA)
		filas, problemas = anexo3.construir_anexo3([dte], anio_periodo=2024, mes_periodo=1)
		self.assertEqual(problemas, [])
		csv_row = anexo3.fila_a_csv(filas[0])
		self.assertEqual(csv_row[16:20], ["0", "0", "0", "0"])

	def test_anexo3_febrero_2024_exige_clasificacion_renta(self):
		"""Mutación que detecta: desplazar PERIODO_INICIO_RENTA_COMPRAS a (2024, 3) o posterior en anexo 3."""
		sin_clasif = _dte_compra(fecha="2024-02-15", clasif=CLASIF_VACIA)
		_filas_err, problemas_err = anexo3.construir_anexo3([sin_clasif], anio_periodo=2024, mes_periodo=2)
		mensajes = [p["mensaje"] for p in problemas_err if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("clasificación" in m for m in mensajes))

		con_clasif = _dte_compra(fecha="2024-02-15")
		filas_ok, problemas_ok = anexo3.construir_anexo3([con_clasif], anio_periodo=2024, mes_periodo=2)
		self.assertEqual(problemas_ok, [])
		csv_row = anexo3.fila_a_csv(filas_ok[0])
		self.assertEqual(csv_row[16:20], ["1", "2", "2", "2"])

	def test_anexo3_admite_compra_de_tres_meses_antes(self):
		"""Mutación que detecta: usar validar_fecha_periodo_venta en anexo 3 en vez de validar_fecha_periodo_compra."""
		compra_3m = _dte_compra(fecha="2026-06-15")
		filas, problemas = anexo3.construir_anexo3([compra_3m], anio_periodo=2026, mes_periodo=9)
		self.assertEqual(problemas, [])
		self.assertEqual(len(filas), 1)
		self.assertEqual(filas[0]["fecha_emision"], "15/06/2026")

	def test_nota_credito_05_desde_importes_consulta_sale_en_positivo_en_csv(self):
		"""Mutación que detecta: aplicar signo negativo a una nota de crédito 05 en el CSV del anexo 3."""
		nc = _dte_compra(
			tipo_dte="05",
			numero_control="DTE-05-M001P001-000000000000105",
			codigo_generacion="00000000-0000-0000-0000-000000000105",
			total_gravada=D("0.00"),
			total_exenta=D("0.00"),
			total_no_suj=D("0.00"),
			iva=D("0.00"),
		)
		# _importes_exactos lee tabKontaFlow DTE Compra sin aplicar signo (05 en positivo en BD)
		importes_consulta = {
			nc["name"]: {
				"total_gravada": D("60.00"),
				"total_exenta": D("10.00"),
				"total_no_suj": D("5.00"),
				"iva": D("6.50"),
				"descu_gravada": D("10.00"),
				"descu_exenta": D("0.00"),
				"descu_no_suj": D("0.00"),
				"sub_total": D("0.00"),
				"retencion_renta": D("0.00"),
			}
		}
		filas, problemas = anexo3.construir_anexo3(
			[nc],
			anio_periodo=2026,
			mes_periodo=9,
			importes=importes_consulta,
		)
		self.assertEqual(problemas, [])
		self.assertEqual(filas[0]["compras_exentas_no_sujetas"], D("15.00"))
		self.assertEqual(filas[0]["compras_gravadas"], D("50.00"))
		self.assertEqual(filas[0]["credito_fiscal"], D("6.50"))
		self.assertEqual(filas[0]["total_compras"], D("65.00"))
		csv_row = anexo3.fila_a_csv(filas[0])
		self.assertEqual(csv_row[2], "05")
		self.assertEqual(csv_row[6], "15.00")
		self.assertEqual(csv_row[9], "50.00")
		self.assertEqual(csv_row[13], "6.50")
		self.assertEqual(csv_row[14], "65.00")
		linea_csv = serializar_csv([csv_row]).decode("cp1252")
		self.assertIn(";15.00;0.00;0.00;50.00;0.00;0.00;0.00;6.50;65.00;", linea_csv)


class TestAnexo5(unittest.TestCase):
	def test_columna_a_segun_tipo_documento_y_13_campos(self):
		"""Mutación que detecta: mapear mal A (36->1, 13->2, otro->3) o cambiar el número de columnas."""
		fse_dui = _dte_compra(
			tipo_dte="14",
			emisor_tipo_documento="13",
			emisor_nit="01234567-8",
			sub_total=D("120.50"),
		)
		fse_nit = _dte_compra(
			tipo_dte="14",
			hora="10:00:00",
			numero_control="DTE-14-M001P001-000000000000002",
			emisor_tipo_documento="36",
			emisor_nit="0614-010190-101-1",
			sub_total=D("200.00"),
		)
		fse_otro = _dte_compra(
			tipo_dte="14",
			hora="11:00:00",
			numero_control="DTE-14-M001P001-000000000000003",
			emisor_tipo_documento="03",
			emisor_nit="P-12345678",
			sub_total=D("75.00"),
		)
		filas, problemas = anexo5.construir_anexo5(
			[fse_dui, fse_nit, fse_otro], anio_periodo=2026, mes_periodo=9
		)
		self.assertEqual(problemas, [])
		self.assertEqual(len(filas), 3)

		csv0 = anexo5.fila_a_csv(filas[0])
		self.assertEqual(len(csv0), 13)
		self.assertEqual(csv0[0], "2")  # A DUI
		self.assertEqual(csv0[1], "012345678")  # B sin guiones
		self.assertEqual(csv0[8:12], ["1", "2", "2", "2"])  # I..L códigos
		self.assertEqual(csv0[12], "5")  # M anexo
		self.assertEqual(anexo5.fila_a_csv(filas[1])[0], "1")
		self.assertEqual(anexo5.fila_a_csv(filas[2])[0], "3")

	def test_columna_g_usa_sub_total_con_descuento(self):
		"""Mutación que detecta: usar total_compra en vez de sub_total en la columna G del anexo 5."""
		fse = _dte_compra(
			tipo_dte="14",
			emisor_tipo_documento="13",
			emisor_nit="01234567-8",
			total_compra=D("150.00"),
			sub_total=D("140.00"),
		)
		filas, problemas = anexo5.construir_anexo5([fse], anio_periodo=2026, mes_periodo=9)
		self.assertEqual(problemas, [])
		csv_row = anexo5.fila_a_csv(filas[0])
		self.assertEqual(csv_row[6], "140.00")

	def test_columna_h_retencion_iva_en_cero(self):
		"""Mutación que detecta: alterar la columna H (retención IVA 13 %) en el anexo 5."""
		fse = _dte_compra(
			tipo_dte="14",
			emisor_tipo_documento="13",
			emisor_nit="01234567-8",
			sub_total=D("100.00"),
		)
		filas, problemas = anexo5.construir_anexo5([fse], anio_periodo=2026, mes_periodo=9)
		self.assertEqual(problemas, [])
		self.assertEqual(anexo5.fila_a_csv(filas[0])[7], "0.00")

	def test_anexo5_sello_vacio_da_error(self):
		"""Mutación que detecta: aceptar sello de recepción vacío en el anexo 5."""
		fse = _dte_compra(
			tipo_dte="14",
			sello="",
			emisor_tipo_documento="13",
			emisor_nit="01234567-8",
			sub_total=D("100.00"),
		)
		_filas, problemas = anexo5.construir_anexo5([fse], anio_periodo=2026, mes_periodo=9)
		mensajes = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("sello" in m.lower() for m in mensajes))

	def test_anexo5_codigo_generacion_vacio_da_error(self):
		"""Mutación que detecta: aceptar código de generación vacío en el anexo 5."""
		fse = _dte_compra(
			tipo_dte="14",
			codigo_generacion="",
			emisor_tipo_documento="13",
			emisor_nit="01234567-8",
			sub_total=D("100.00"),
		)
		_filas, problemas = anexo5.construir_anexo5([fse], anio_periodo=2026, mes_periodo=9)
		mensajes = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("código de generación" in m.lower() for m in mensajes))

	def test_anexo5_fecha_mes_anterior_da_error(self):
		"""Mutación que detecta: aplicar el plazo de 3 meses del anexo 3 al anexo 5 en vez del mes del período."""
		fse = _dte_compra(
			tipo_dte="14",
			fecha="2026-08-15",
			emisor_tipo_documento="13",
			emisor_nit="01234567-8",
			sub_total=D("100.00"),
		)
		_filas, problemas = anexo5.construir_anexo5([fse], anio_periodo=2026, mes_periodo=9)
		mensajes = [p["mensaje"] for p in problemas if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("fuera del período" in m for m in mensajes))

	def test_anexo5_periodo_anterior_febrero_2024_renta_en_cero_sin_clasificar(self):
		"""Mutación que detecta: exigir clasificación o no poner I a L en 0 antes de febrero de 2024."""
		fse = _dte_compra(
			tipo_dte="14",
			fecha="2024-01-20",
			emisor_tipo_documento="13",
			emisor_nit="01234567-8",
			sub_total=D("100.00"),
			clasif=CLASIF_VACIA,
		)
		filas, problemas = anexo5.construir_anexo5([fse], anio_periodo=2024, mes_periodo=1)
		self.assertEqual(problemas, [])
		csv_row = anexo5.fila_a_csv(filas[0])
		self.assertEqual(csv_row[8:12], ["0", "0", "0", "0"])

	def test_anexo5_febrero_2024_exige_clasificacion_renta(self):
		"""Mutación que detecta: desplazar PERIODO_INICIO_RENTA_COMPRAS a (2024, 3) o posterior en anexo 5."""
		fse_sin_clasif = _dte_compra(
			tipo_dte="14",
			fecha="2024-02-20",
			emisor_tipo_documento="13",
			emisor_nit="01234567-8",
			sub_total=D("100.00"),
			clasif=CLASIF_VACIA,
		)
		_filas_err, problemas_err = anexo5.construir_anexo5(
			[fse_sin_clasif], anio_periodo=2024, mes_periodo=2
		)
		mensajes = [p["mensaje"] for p in problemas_err if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("clasificación" in m for m in mensajes))

		fse_ok = _dte_compra(
			tipo_dte="14",
			fecha="2024-02-20",
			emisor_tipo_documento="13",
			emisor_nit="01234567-8",
			sub_total=D("100.00"),
		)
		filas_ok, problemas_ok = anexo5.construir_anexo5([fse_ok], anio_periodo=2024, mes_periodo=2)
		self.assertEqual(problemas_ok, [])
		csv_row = anexo5.fila_a_csv(filas_ok[0])
		self.assertEqual(csv_row[8:12], ["1", "2", "2", "2"])

	def test_anexo5_nit_14_digitos_valido_y_13_error(self):
		"""Mutación que detecta: aceptar en anexo 5 un NIT (tipo 1) con longitud distinta de 14 dígitos."""
		fse_ok = _dte_compra(
			tipo_dte="14",
			emisor_tipo_documento="36",
			emisor_nit="0614-010190-101-1",
			sub_total=D("100.00"),
		)
		filas_ok, problemas_ok = anexo5.construir_anexo5([fse_ok], anio_periodo=2026, mes_periodo=9)
		self.assertEqual(problemas_ok, [])
		self.assertEqual(filas_ok[0]["tipo_documento"], "1")
		self.assertEqual(filas_ok[0]["numero_documento_sujeto"], "06140101901011")

		fse_mal = _dte_compra(
			tipo_dte="14",
			emisor_tipo_documento="36",
			emisor_nit="0614010190101",
			sub_total=D("100.00"),
		)
		_filas_mal, problemas_mal = anexo5.construir_anexo5([fse_mal], anio_periodo=2026, mes_periodo=9)
		mensajes = [p["mensaje"] for p in problemas_mal if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("14 dígitos" in m for m in mensajes))

	def test_anexo5_dui_9_digitos_valido_y_8_error(self):
		"""Mutación que detecta: aceptar en anexo 5 un DUI (tipo 2) con longitud distinta de 9 dígitos."""
		fse_ok = _dte_compra(
			tipo_dte="14",
			emisor_tipo_documento="13",
			emisor_nit="01234567-8",
			sub_total=D("100.00"),
		)
		filas_ok, problemas_ok = anexo5.construir_anexo5([fse_ok], anio_periodo=2026, mes_periodo=9)
		self.assertEqual(problemas_ok, [])
		self.assertEqual(filas_ok[0]["tipo_documento"], "2")
		self.assertEqual(filas_ok[0]["numero_documento_sujeto"], "012345678")

		fse_mal = _dte_compra(
			tipo_dte="14",
			emisor_tipo_documento="13",
			emisor_nit="0123456-7",
			sub_total=D("100.00"),
		)
		_filas_mal, problemas_mal = anexo5.construir_anexo5([fse_mal], anio_periodo=2026, mes_periodo=9)
		mensajes = [p["mensaje"] for p in problemas_mal if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("9 dígitos" in m for m in mensajes))

	def test_anexo5_otro_documento_hasta_14_caracteres_valido_y_15_error(self):
		"""Mutación que detecta: aceptar en anexo 5 otro documento (tipo 3) de más de 14 caracteres."""
		fse_ok = _dte_compra(
			tipo_dte="14",
			emisor_tipo_documento="03",
			emisor_nit="AB123456789012",
			sub_total=D("100.00"),
		)
		filas_ok, problemas_ok = anexo5.construir_anexo5([fse_ok], anio_periodo=2026, mes_periodo=9)
		self.assertEqual(problemas_ok, [])
		self.assertEqual(filas_ok[0]["tipo_documento"], "3")
		self.assertEqual(filas_ok[0]["numero_documento_sujeto"], "AB123456789012")

		fse_mal = _dte_compra(
			tipo_dte="14",
			emisor_tipo_documento="03",
			emisor_nit="AB1234567890123",
			sub_total=D("100.00"),
		)
		_filas_mal, problemas_mal = anexo5.construir_anexo5([fse_mal], anio_periodo=2026, mes_periodo=9)
		mensajes = [p["mensaje"] for p in problemas_mal if p["nivel"] == NIVEL_ERROR]
		self.assertTrue(any("14 caracteres" in m for m in mensajes))


class TestControlYExcelRevision(unittest.TestCase):
	def test_control_anexo1_con_signo_sin_iva_cuadra_con_libro(self):
		"""Mutación que detecta: no restar las 05 o comparar P contra subtotal con IVA en vez de sin IVA."""
		ccf = _dte_venta_contrib(tipo_dte="03", total_gravada=D("200.00"), iva=D("26.00"))
		nc = _dte_venta_contrib(
			tipo_dte="05",
			hora="12:00:00",
			numero_control="DTE-05-M001P001-000000000000002",
			total_gravada=D("50.00"),
			iva=D("6.50"),
		)
		filas, _probs = anexo1.construir_anexo1(
			[ccf, nc], anio_periodo=2026, mes_periodo=9, tipo_ingreso_empresa=TIPO_ING_COMERCIAL
		)
		totales_libro_ok = {
			"ventas_exentas": D("0.00"),
			"ventas_no_sujetas": D("0.00"),
			"ventas_gravadas": D("150.00"),
			"debito_fiscal": D("19.50"),
			"subtotal": D("169.50"),
		}
		ctrl = calcular_control_por_tipo("1", filas, totales_libro=totales_libro_ok)
		self.assertTrue(ctrl["cuadra"])
		self.assertEqual(ctrl["estado_cuadre"], MENSAJE_CUADRA_LIBRO)
		self.assertEqual(ctrl["total_con_signo"]["total_ventas"], D("150.00"))

	def test_control_anexo1_avisa_cuando_no_cuadra(self):
		"""Mutación que detecta: no informar el mensaje de descuadre cuando difiere el libro."""
		ccf = _dte_venta_contrib(tipo_dte="03", total_gravada=D("200.00"), iva=D("26.00"))
		filas, _probs = anexo1.construir_anexo1(
			[ccf], anio_periodo=2026, mes_periodo=9, tipo_ingreso_empresa=TIPO_ING_COMERCIAL
		)
		totales_mal = {
			"ventas_exentas": D("0.00"),
			"ventas_no_sujetas": D("0.00"),
			"ventas_gravadas": D("199.00"),
			"debito_fiscal": D("26.00"),
			"subtotal": D("225.00"),
		}
		ctrl = calcular_control_por_tipo("1", filas, totales_libro=totales_mal)
		self.assertFalse(ctrl["cuadra"])
		self.assertEqual(ctrl["estado_cuadre"], MENSAJE_NO_CUADRA_LIBRO)

	def test_control_anexo2_cuadra_con_libro_consumidor(self):
		"""Mutación que detecta: comparar mal las columnas del anexo 2 contra el libro de consumidor final."""
		fe = _dte_venta_consumidor(
			tipo_dte="01",
			total_gravada=D("113.00"),
			total_exenta=D("20.00"),
			total_no_suj=D("10.00"),
		)
		fex = _dte_venta_consumidor(
			tipo_dte="11",
			hora="11:00:00",
			numero_control="DTE-11-M001P001-000000000000041",
			codigo_generacion="00000000-0000-0000-0000-000000000041",
			monto_total_operacion=D("300.00"),
			receptor_nombre_pais="Guatemala",
			tipo_item_expor=1,
		)
		filas, _probs = anexo2.construir_anexo2(
			[fe, fex],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		totales_libro_ok = {
			"ventas_exentas": D("20.00"),
			"ventas_no_sujetas": D("10.00"),
			"ventas_gravadas": D("113.00"),
			"exportaciones": D("300.00"),
			"total_ventas_propias": D("443.00"),
		}
		ctrl = calcular_control_por_tipo("2", filas, totales_libro=totales_libro_ok)
		self.assertTrue(ctrl["cuadra"])
		self.assertEqual(ctrl["estado_cuadre"], MENSAJE_CUADRA_LIBRO)
		self.assertEqual(ctrl["total_con_signo"]["exportaciones"], D("300.00"))
		self.assertEqual(ctrl["total_con_signo"]["total_ventas"], D("443.00"))

	def test_control_anexo2_avisa_cuando_no_cuadra(self):
		"""Mutación que detecta: no informar descuadre del anexo 2 cuando difiere del libro de consumidor final."""
		fe = _dte_venta_consumidor(
			tipo_dte="01",
			total_gravada=D("113.00"),
		)
		filas, _probs = anexo2.construir_anexo2(
			[fe],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		totales_libro_mal = {
			"ventas_exentas": D("0.00"),
			"ventas_no_sujetas": D("0.00"),
			"ventas_gravadas": D("112.00"),
			"exportaciones": D("0.00"),
			"total_ventas_propias": D("112.00"),
		}
		ctrl = calcular_control_por_tipo("2", filas, totales_libro=totales_libro_mal)
		self.assertFalse(ctrl["cuadra"])
		self.assertEqual(ctrl["estado_cuadre"], MENSAJE_NO_CUADRA_LIBRO)

	def test_control_anexo3_con_signo_sin_iva_cuadra_con_libro(self):
		"""Mutación que detecta: comparar O del anexo 3 contra total_compras con IVA en vez de sin IVA."""
		ccf = _dte_compra(tipo_dte="03", total_gravada=D("200.00"), iva=D("26.00"))
		nc = _dte_compra(
			tipo_dte="05",
			hora="12:00:00",
			numero_control="DTE-05-M001P001-000000000000002",
			total_gravada=D("50.00"),
			iva=D("6.50"),
		)
		filas, _probs = anexo3.construir_anexo3([ccf, nc], anio_periodo=2026, mes_periodo=9)
		totales_libro_ok = {
			"total_exento": D("0.00"),
			"total_no_sujeto": D("0.00"),
			"total_gravado": D("150.00"),
			"iva_credito": D("19.50"),
			"total_compras": D("169.50"),
		}
		ctrl = calcular_control_por_tipo("3", filas, totales_libro=totales_libro_ok)
		self.assertTrue(ctrl["cuadra"])
		self.assertEqual(ctrl["total_con_signo"]["total_compras"], D("150.00"))

	def test_control_anexo5_cuadra_con_sujetos_excluidos_del_libro(self):
		"""Mutación que detecta: omitir el control del anexo 5 contra compras_sujetos_excluidos del libro."""
		fse = _dte_compra(
			tipo_dte="14",
			emisor_tipo_documento="13",
			emisor_nit="01234567-8",
			total_compra=D("150.00"),
			sub_total=D("140.00"),
		)
		filas, _probs = anexo5.construir_anexo5([fse], anio_periodo=2026, mes_periodo=9)
		ctrl_ok = calcular_control_por_tipo(
			"5", filas, totales_libro={"compras_sujetos_excluidos": D("140.00")}
		)
		self.assertTrue(ctrl_ok["cuadra"])
		self.assertEqual(ctrl_ok["estado_cuadre"], MENSAJE_CUADRA_LIBRO)

		ctrl_mal = calcular_control_por_tipo(
			"5", filas, totales_libro={"compras_sujetos_excluidos": D("150.00")}
		)
		self.assertFalse(ctrl_mal["cuadra"])
		self.assertEqual(ctrl_mal["estado_cuadre"], MENSAJE_NO_CUADRA_LIBRO)

	def test_nombre_csv_corto_max_25_caracteres_con_empresa_larga(self):
		"""Mutación que detecta: incluir el nombre de la empresa o superar 25 caracteres en el nombre del CSV."""
		empresa_larga = "Compañía Exportadora de Café y Cacao, S.A. de C.V. — Sucursal Central"
		nombre = nombre_archivo_anexo(empresa_larga, "2026-11", "3", "csv")
		self.assertEqual(nombre, "F07_A3_202611.csv")
		self.assertLessEqual(len(nombre), 25)
		self.assertRegex(nombre, re.compile(r"^[A-Za-z0-9_]+\.csv$"))

	def test_nombre_excel_revision_conserva_empresa(self):
		"""Mutación que detecta: recortar el nombre del Excel de revisión o perder el sufijo _revision.xlsx."""
		self.assertEqual(
			nombre_archivo_anexo("Carnitas El Buen Sabor", "2026-11", "3", "xlsx"),
			"F07_anexo3_Carnitas El Buen Sabor_2026-11_revision.xlsx",
		)

	def test_csv_sin_encabezados_y_numero_de_campos_por_anexo(self):
		"""Mutación que detecta: emitir fila de encabezados o cambiar la cantidad de campos (20/23/21/13)."""
		f1, _ = anexo1.construir_anexo1(
			[_dte_venta_contrib()], anio_periodo=2026, mes_periodo=9, tipo_ingreso_empresa=TIPO_ING_COMERCIAL
		)
		f2, _ = anexo2.construir_anexo2(
			[_dte_venta_consumidor()],
			anio_periodo=2026,
			mes_periodo=9,
			tipo_ingreso_empresa=TIPO_ING_COMERCIAL,
		)
		f3, _ = anexo3.construir_anexo3([_dte_compra()], anio_periodo=2026, mes_periodo=9)
		f5, _ = anexo5.construir_anexo5(
			[
				_dte_compra(
					tipo_dte="14", emisor_tipo_documento="13", emisor_nit="01234567-8", sub_total=D("50")
				)
			],
			anio_periodo=2026,
			mes_periodo=9,
		)

		for modulo, filas, esperados in (
			(anexo1, f1, 20),
			(anexo2, f2, 23),
			(anexo3, f3, 21),
			(anexo5, f5, 13),
		):
			contenido = serializar_csv([modulo.fila_a_csv(fila) for fila in filas]).decode("cp1252")
			lineas = contenido.split("\r\n")[:-1]
			self.assertEqual(len(lineas), 1)
			self.assertEqual(len(lineas[0].split(";")), esperados)

	def test_excel_revision_vacio_muestra_mensaje_y_hoja_validacion(self):
		"""Mutación que detecta: omitir hoja Validación o el mensaje de período sin operaciones."""
		totales_vacios = calcular_totales_anexo([], anexo1.COLUMNAS)
		control_vacio = calcular_control_por_tipo("1", [], totales_libro={})
		xlsx_vacio = crear_xlsx_anexo(
			anexo="1",
			titulo=anexo1.TITULO_ANEXO,
			cabecera={
				"empresa": "Empresa Prueba",
				"nit": "00000000000002",
				"nrc": "200002",
				"periodo": "Septiembre 2026",
			},
			columnas=anexo1.COLUMNAS,
			filas=[],
			totales=totales_vacios,
			control=control_vacio,
			problemas=[],
		)
		wb = load_workbook(BytesIO(xlsx_vacio))
		self.assertEqual(wb.sheetnames, ["Anexo1", "Validación"])
		self.assertEqual(wb["Anexo1"]["A7"].value, MENSAJE_SIN_OPERACIONES)
		self.assertEqual(wb["Validación"]["A1"].value, MENSAJE_SIN_PROBLEMAS)
