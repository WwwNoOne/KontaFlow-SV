"""Pruebas unitarias puras (sin MariaDB) del parser de DTE de venta (KF-13.1a)."""

from __future__ import annotations

import json
import unittest
from decimal import Decimal

from kontaflow_sv.ingesta.dte_compra import DTEInvalido
from kontaflow_sv.ingesta.dte_venta import (
	ADVERTENCIA_VENTA_TERCERO,
	MENSAJE_FSE_EN_VENTAS,
	parsear_dte_venta,
)
from kontaflow_sv.tests.fixtures import fse_con_importes
from kontaflow_sv.tests.utilidades import ELIMINAR, a_json, codigo
from kontaflow_sv.tests.utilidades_venta import (
	DOC_EXTRANJERO,
	DUI_CLIENTE,
	NIT_CLIENTE,
	construir_ccf_venta,
	construir_fe_v2,
	construir_fex_v3,
	construir_nc_venta,
	construir_nd_venta,
)

D = Decimal


class TestParserDTEVenta(unittest.TestCase):
	"""Pruebas unitarias del parser ``parsear_dte_venta``."""

	def test_acepta_un_caso_valido_por_tipo_y_version(self):
		"""Mutación: quitar cualquier perfil de ``_PERFILES_VENTA`` hace fallar el subtest de ese tipo/versión."""
		casos = [
			("01", 2, construir_fe_v2(1)),
			("03", 3, construir_ccf_venta(2, version_dte=3)),
			("03", 4, construir_ccf_venta(3, version_dte=4)),
			("05", 4, construir_nc_venta(4)),
			("06", 4, construir_nd_venta(5)),
			("11", 3, construir_fex_v3(6)),
		]
		for tipo, version, texto in casos:
			with self.subTest(tipo=tipo, version=version):
				res = parsear_dte_venta(texto)
				self.assertEqual(res["identificacion"]["tipo_dte"], tipo)
				self.assertEqual(res["identificacion"]["version"], version)
				for clave in (
					"identificacion",
					"emisor",
					"receptor",
					"items",
					"resumen",
					"tributos",
					"documentos_relacionados",
					"advertencias",
				):
					self.assertIn(clave, res)
				self.assertEqual(res["advertencias"], [])

	def test_rechaza_tipo_o_version_no_admitidos(self):
		"""Mutación: cambiar el mensaje de tipo/versión no admitidos o aceptar versión 1 en 01 hace fallar esta prueba."""
		for texto, esperado in (
			(
				construir_fe_v2(**{"identificacion.version": 1}),
				"Tipo de DTE no admitido en ventas: 01 versión 1.",
			),
			(
				construir_ccf_venta(version_dte=4, **{"identificacion.tipoDte": "04"}),
				"Tipo de DTE no admitido en ventas: 04 versión 4.",
			),
			(
				construir_fex_v3(**{"identificacion.version": 1}),
				"Tipo de DTE no admitido en ventas: 11 versión 1.",
			),
		):
			with self.subTest(esperado=esperado):
				with self.assertRaises(DTEInvalido) as ctx:
					parsear_dte_venta(texto)
				self.assertEqual(str(ctx.exception), esperado)

	def test_rechaza_evento_como_json_que_no_es_dte(self):
		"""Mutación: quitar la comprobación de ``tipoDte is None`` haría devolver «Tipo de DTE no admitido: None»."""
		evento_invalidacion = json.dumps(
			{
				"identificacion": {
					"version": 2,
					"ambiente": "00",
					"codigoGeneracion": codigo(99),
					"fecAnula": "2026-09-04",
					"horAnula": "11:00:00",
				},
				"emisor": {"nit": "00000000000002"},
				"documento": {"tipoDte": "01", "codigoGeneracion": codigo(1)},
				"motivo": {"tipoAnulacion": 2},
			}
		)
		for crudo in (evento_invalidacion, "{}"):
			with self.assertRaises(DTEInvalido) as ctx:
				parsear_dte_venta(crudo)
			self.assertEqual(str(ctx.exception), "Falta identificacion o no es un objeto")

	def test_rechaza_fse_con_mensaje_de_compra(self):
		"""Mutación: quitar la rama ``tipo == TIPO_FSE`` haría responder «Tipo de DTE no admitido» en lugar del aviso de compra."""
		with self.assertRaises(DTEInvalido) as ctx:
			parsear_dte_venta(fse_con_importes(10))
		self.assertEqual(str(ctx.exception), MENSAJE_FSE_EN_VENTAS)

	def test_fe_01_rechaza_total_iva_distinto_de_suma_iva_item(self):
		"""Mutación: omitir la comparación ``sum(iva_item)`` vs ``resumen.totalIva`` en ``_resumen_fe`` hace pasar el descuadre."""
		texto = construir_fe_v2(**{"resumen.totalIva": D("9.99")})
		with self.assertRaises(DTEInvalido) as ctx:
			parsear_dte_venta(texto)
		self.assertIn("totalIva", str(ctx.exception))
		self.assertIn("ivaItem", str(ctx.exception))

	def test_fe_01_rechaza_total_gravada_distinto_de_suma_items(self):
		"""Mutación: omitir el cuadre de ``resumen.totalGravada`` contra la suma de ``ventaGravada`` en ``_resumen_fe`` hace pasar el descuadre."""
		texto = construir_fe_v2(**{"resumen.totalGravada": D("99.99")})
		with self.assertRaises(DTEInvalido) as ctx:
			parsear_dte_venta(texto)
		self.assertIn("totalGravada", str(ctx.exception))

	def test_fe_01_rechaza_total_exenta_distinto_de_suma_items(self):
		"""Mutación: omitir el cuadre de ``resumen.totalExenta`` contra la suma de ``ventaExenta`` en ``_resumen_fe`` hace pasar el descuadre."""
		texto = construir_fe_v2(**{"resumen.totalExenta": D("10.00")})
		with self.assertRaises(DTEInvalido) as ctx:
			parsear_dte_venta(texto)
		self.assertIn("totalExenta", str(ctx.exception))

	def test_fe_01_rechaza_total_no_suj_distinto_de_suma_items(self):
		"""Mutación: omitir el cuadre de ``resumen.totalNoSuj`` contra la suma de ``ventaNoSuj`` en ``_resumen_fe`` hace pasar el descuadre."""
		texto = construir_fe_v2(**{"resumen.totalNoSuj": D("10.00")})
		with self.assertRaises(DTEInvalido) as ctx:
			parsear_dte_venta(texto)
		self.assertIn("totalNoSuj", str(ctx.exception))

	def test_fe_01_rechaza_monto_total_operacion_distinto_de_subtotal_mas_tributos(self):
		"""Mutación: omitir el cuadre de ``resumen.montoTotalOperacion`` contra ``subTotal + tributos`` en ``_resumen_fe`` hace pasar el descuadre."""
		texto = construir_fe_v2(**{"resumen.montoTotalOperacion": D("99.99")})
		with self.assertRaises(DTEInvalido) as ctx:
			parsear_dte_venta(texto)
		self.assertIn("montoTotalOperacion", str(ctx.exception))

	def test_fex_11_rechaza_total_gravada_distinto_de_suma_items(self):
		"""Mutación: omitir el cuadre de ``resumen.totalGravada`` contra la suma de ``ventaGravada`` en ``_resumen_fex`` hace pasar el descuadre."""
		texto = construir_fex_v3(**{"resumen.totalGravada": D("150.00")})
		with self.assertRaises(DTEInvalido) as ctx:
			parsear_dte_venta(texto)
		self.assertIn("totalGravada", str(ctx.exception))

	def test_nc_05_rechaza_item_con_numero_documento_no_relacionado(self):
		"""Mutación: omitir la comprobación de ``item.numeroDocumento in numeros_relacionados`` para tipo 05 hace pasar un ítem huérfano."""
		texto = construir_nc_venta(**{"cuerpoDocumento.0.numeroDocumento": codigo(999)})
		with self.assertRaises(DTEInvalido) as ctx:
			parsear_dte_venta(texto)
		self.assertIn("documentoRelacionado", str(ctx.exception))

	def test_nd_06_rechaza_item_con_numero_documento_no_relacionado(self):
		"""Mutación: omitir la comprobación de ``item.numeroDocumento in numeros_relacionados`` para tipo 06 hace pasar un ítem huérfano."""
		texto = construir_nd_venta(**{"cuerpoDocumento.0.numeroDocumento": codigo(999)})
		with self.assertRaises(DTEInvalido) as ctx:
			parsear_dte_venta(texto)
		self.assertIn("documentoRelacionado", str(ctx.exception))

	def test_fe_01_acepta_receptor_null(self):
		"""Mutación: exigir que ``receptor`` sea objeto en tipo 01 hace fallar esta prueba."""
		res = parsear_dte_venta(construir_fe_v2(receptor=None))
		self.assertIsNone(res["receptor"])
		self.assertEqual(res["resumen"]["iva"], D("3.25"))
		self.assertEqual(res["items"][0]["iva_item"], D("2.60"))

	def test_ccf_03_iva_tributo_20_descuadrado(self):
		"""Mutación: dejar de validar el tributo 20 contra ``montoTotalOperacion`` o contra el 13 % hace fallar esta prueba."""
		# 1. Tributo 20 no cuadra con montoTotalOperacion -> rechazo
		texto_rechazo = construir_ccf_venta(
			version_dte=4,
			**{
				"resumen.tributos": [{"codigo": "20", "descripcion": "IVA 13%", "valor": D("5.00")}],
			},
		)
		with self.assertRaises(DTEInvalido) as ctx:
			parsear_dte_venta(texto_rechazo)
		self.assertIn("montoTotalOperacion", str(ctx.exception))

		# 2. Tributo 20 cuadra con montoTotalOperacion pero difiere del 13 % -> advertencia
		texto_adv = construir_ccf_venta(
			version_dte=4,
			**{
				"resumen.tributos": [{"codigo": "20", "descripcion": "IVA 13%", "valor": D("3.00")}],
				"resumen.montoTotalOperacion": D("18.68"),
				"resumen.totalPagar": D("18.68"),
			},
		)
		res = parsear_dte_venta(texto_adv)
		self.assertEqual(len(res["advertencias"]), 1)
		self.assertIn("IVA", res["advertencias"][0])

	def test_nc_05_y_nd_06_rechazan_sin_documento_relacionado(self):
		"""Mutación: no exigir ``documentoRelacionado`` en 05 o 06 hace fallar esta prueba."""
		for nombre, texto in (
			("05 sin documentoRelacionado", construir_nc_venta(documentoRelacionado=None)),
			("05 lista vacía", construir_nc_venta(documentoRelacionado=[])),
			("06 sin documentoRelacionado", construir_nd_venta(documentoRelacionado=ELIMINAR)),
		):
			with self.subTest(nombre=nombre):
				with self.assertRaises(DTEInvalido) as ctx:
					parsear_dte_venta(texto)
				self.assertIn("documentoRelacionado", str(ctx.exception))

	def test_fex_11_sin_iva_y_con_flete_y_seguro(self):
		"""Mutación: exigir IVA en 11 o no leer ``flete``, ``seguro`` o datos del receptor extranjero hace fallar esta prueba."""
		res = parsear_dte_venta(construir_fex_v3(flete=D("40.50"), seguro=D("12.25")))
		self.assertEqual(res["resumen"]["iva"], D(0))
		self.assertEqual(res["resumen"]["flete"], D("40.50"))
		self.assertEqual(res["resumen"]["seguro"], D("12.25"))
		self.assertEqual(res["receptor"]["cod_pais"], "9450")
		self.assertEqual(res["receptor"]["nombre_pais"], "ESTADOS UNIDOS")
		self.assertEqual(res["receptor"]["num_documento"], DOC_EXTRANJERO)
		self.assertEqual(res["receptor"]["tipo_persona"], 2)

	def test_advertencia_de_venta_por_cuenta_de_terceros(self):
		"""Mutación: quitar la comprobación de ``ventaTercero`` en ``_parsear_venta`` hace fallar esta prueba."""
		texto = construir_fe_v2(
			ventaTercero={"nit": NIT_CLIENTE, "nombre": "TERCERO DE PRUEBA"},
		)
		res = parsear_dte_venta(texto)
		self.assertIn(ADVERTENCIA_VENTA_TERCERO, res["advertencias"])

	def test_codigo_y_cantidad_conservados_tal_cual(self):
		"""Mutación: recortar ``codigo`` con ``strip()``, alterar mayúsculas o pasar ``cantidad`` por ``float`` hace fallar esta prueba."""
		codigo_exacto = "  AbC-001/xYz  "
		cantidad_exacta = D("2.12500001")
		precio_exacto = D("10.00")
		venta_gravada = D("21.2500001")
		iva_item = D("2.44469028")
		texto = construir_fe_v2(
			**{
				"cuerpoDocumento.1": ELIMINAR,
				"cuerpoDocumento.0.codigo": codigo_exacto,
				"cuerpoDocumento.0.cantidad": cantidad_exacta,
				"cuerpoDocumento.0.precioUni": precio_exacto,
				"cuerpoDocumento.0.ventaGravada": venta_gravada,
				"cuerpoDocumento.0.ivaItem": iva_item,
				"resumen.totalGravada": D("21.25"),
				"resumen.subTotalVentas": D("21.25"),
				"resumen.subTotal": D("21.25"),
				"resumen.montoTotalOperacion": D("21.25"),
				"resumen.totalPagar": D("21.25"),
				"resumen.totalIva": D("2.44"),
			}
		)
		res = parsear_dte_venta(texto)
		self.assertEqual(res["items"][0]["codigo"], codigo_exacto)
		self.assertIs(type(res["items"][0]["cantidad"]), Decimal)
		self.assertEqual(res["items"][0]["cantidad"], cantidad_exacta)

	def test_sobre_dte_json_se_desenvuelve_con_advertencia(self):
		"""Mutación: quitar ``_desenvolver`` en ``parsear_dte_venta`` rechazaría DTE envueltos en ``dteJson``."""
		interior = json.loads(construir_fe_v2(), parse_float=D)
		envuelto = a_json({"dteJson": interior, "selloRecibido": "SELLO-EXTERNO"})
		res = parsear_dte_venta(envuelto)
		self.assertEqual(res["receptor"]["num_documento"], DUI_CLIENTE)
		self.assertTrue(any("dteJson" in adv for adv in res["advertencias"]))


if __name__ == "__main__":
	unittest.main()
