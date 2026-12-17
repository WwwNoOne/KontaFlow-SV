"""Pruebas unitarias puras de la Parte 1 de KF-13.1c: configuración, reglas de costo, devolución 05 y servicio."""

from __future__ import annotations

import json
import unittest
from datetime import time, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from kontaflow_sv.bandeja.reglas import (
	ACCION_DEVOLUCION_DESMARCADA,
	ACCION_DEVOLUCION_MARCADA,
	ESTADO_APROBADO,
	ESTADO_CONTABILIZADO,
	ESTADO_DESCARTADO,
	ESTADO_EN_REVISION,
	ESTADO_RECIBIDO,
	ErrorPermisoDTE,
	ErrorTransicionDTE,
	validar_marca_devolucion_venta,
)
from kontaflow_sv.configuracion.alta_empresa import planificar_creacion_empresa
from kontaflow_sv.configuracion.inventario import (
	CAMPO_ALMACEN_VENTAS,
	ETIQUETAS_CORTAS_METODO_VALUACION,
	ETIQUETAS_METODO_VALUACION,
	etiqueta_corta_metodo_valuacion,
	etiqueta_metodo_valuacion,
	listar_metodos_valuacion,
	validar_almacen_ventas,
)
from kontaflow_sv.configuracion.registro_campos import CAMPOS_KF_VIGENTES
from kontaflow_sv.factura_venta.reglas import (
	normalizar_posting_time,
	resolver_posting_date_y_time,
)
from kontaflow_sv.partida import servicio_venta
from kontaflow_sv.partida.venta import (
	CONCEPTO_COSTO_VENTA_ESTIMADO,
	ESTADO_CUADRADA,
	ESTADO_INCOMPLETA,
	MENSAJE_FEX_SIN_TIPO_ITEM_EXPOR,
	MENSAJE_SIN_ALMACEN_VENTAS,
	construir_item_code,
	construir_partida_venta,
	dte_mueve_inventario,
	es_linea_producto,
	evaluar_devolucion_inventario,
	evaluar_productos_inventario,
	extraer_tipo_item_exportacion,
	resolver_codigo_venta_original,
)

D = Decimal

CUENTAS_COMPLETAS = {
	"clientes": "1102 - Clientes locales - CAR",
	"ventas": "5101 - Ventas gravadas - CAR",
	"iva_debito_consumidor": "210301 - IVA débito consumidor final - CAR",
	"iva_debito_contribuyentes": "210302 - IVA débito contribuyentes - CAR",
	"iva_percibido_por_pagar": "210303 - IVA percibido por pagar 1 % - CAR",
	"iva_retenido": "110603 - IVA retenido a favor 1 % - CAR",
	"renta_retenida_a_favor": "110604 - Renta retenida a favor - CAR",
	"tributos_especiales_por_pagar": "210304 - Tributos especiales por pagar - CAR",
	"costo_venta": "4101 - Costo de venta - CAR",
	"inventario": "1104 - Inventario - CAR",
}

IMPORTES_CCF = {
	"sub_total": D("100.00"),
	"iva": D("13.00"),
	"monto_total_operacion": D("113.00"),
	"total_pagar": D("113.00"),
}

IMPORTES_FE = {
	"sub_total": D("113.00"),
	"iva": D("13.00"),
	"monto_total_operacion": D("113.00"),
	"total_pagar": D("113.00"),
}

IMPORTES_FEX = {
	"sub_total": D("100.00"),
	"flete": D("0.00"),
	"seguro": D("0.00"),
	"monto_total_operacion": D("100.00"),
	"total_pagar": D("100.00"),
}

ITEM_OK = [{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("3"), "uni_medida": 59}]

CODIGO_ORIGINAL_DEMO = "11111111-2222-3333-4444-555555555555"
RELACIONADO_ELECTRONICO_OK = [
	{
		"tipo_documento": "03",
		"tipo_generacion": 2,
		"numero_documento": CODIGO_ORIGINAL_DEMO,
	}
]


def _producto_valido(
	item_code: str = "CAR-001",
	*,
	item_name: str = "Lomo de res",
	stock_uom: str = "Nos",
	disabled: int = 0,
	is_stock_item: int = 1,
	has_serial_no: int = 0,
	has_batch_no: int = 0,
	valuation_method: str = "",
) -> dict:
	return {
		"name": item_code,
		"item_name": item_name,
		"stock_uom": stock_uom,
		"disabled": disabled,
		"is_stock_item": is_stock_item,
		"has_serial_no": has_serial_no,
		"has_batch_no": has_batch_no,
		"valuation_method": valuation_method,
	}


def _inv_ok(tipo_dte: str = "03", *, tipo_item_expor: int | None = None) -> dict:
	return evaluar_productos_inventario(
		tipo_dte,
		ITEM_OK,
		abbr="CAR",
		company="Carnitas",
		almacen_ventas="Productos terminados - CAR",
		metodo_valuacion_empresa="FIFO",
		productos_info={"CAR-001": _producto_valido("CAR-001")},
		existencias_por_item={"CAR-001": D("10")},
		tasas_por_item={"CAR-001": D("7.00")},
		tipo_item_expor=tipo_item_expor,
	)


def _por_clave(partida: dict) -> dict[str, dict]:
	return {linea["clave"]: linea for linea in partida["lineas"]}


class _FakeDoc(dict):
	"""Objeto ligero estilo Frappe Document (acceso por atributo y ``.get``)."""

	def __getattr__(self, name: str):
		try:
			return self[name]
		except KeyError as exc:
			raise AttributeError(name) from exc


class TestConfiguracionInventario(unittest.TestCase):
	def test_mapeo_metodo_valuacion_a_etiquetas(self):
		"""Mutación que detecta: alterar las etiquetas largas PEPS/UEPS/Promedio ponderado o borrar una opción."""
		self.assertEqual(
			ETIQUETAS_METODO_VALUACION,
			{
				"FIFO": "PEPS (primero en entrar, primero en salir)",
				"LIFO": "UEPS (último en entrar, primero en salir)",
				"Moving Average": "Promedio ponderado",
			},
		)
		self.assertEqual(etiqueta_metodo_valuacion("FIFO"), "PEPS (primero en entrar, primero en salir)")
		self.assertEqual(etiqueta_metodo_valuacion("LIFO"), "UEPS (último en entrar, primero en salir)")
		self.assertEqual(etiqueta_metodo_valuacion("Moving Average"), "Promedio ponderado")
		self.assertEqual(etiqueta_metodo_valuacion(""), "")
		self.assertEqual(len(listar_metodos_valuacion()), 3)

	def test_mapeo_etiquetas_cortas_metodo_valuacion(self):
		"""Mutación que detecta: alterar o eliminar el mapeo corto PEPS/UEPS/Promedio ponderado."""
		self.assertEqual(
			ETIQUETAS_CORTAS_METODO_VALUACION,
			{
				"FIFO": "PEPS",
				"LIFO": "UEPS",
				"Moving Average": "Promedio ponderado",
			},
		)
		self.assertEqual(etiqueta_corta_metodo_valuacion("FIFO"), "PEPS")
		self.assertEqual(etiqueta_corta_metodo_valuacion("LIFO"), "UEPS")
		self.assertEqual(etiqueta_corta_metodo_valuacion("Moving Average"), "Promedio ponderado")
		self.assertEqual(etiqueta_corta_metodo_valuacion(""), "")

	def test_campo_almacen_ventas_registrado_en_vigentes(self):
		"""Mutación que detecta: olvidar registrar ``kf_almacen_ventas`` en ``CAMPOS_KF_VIGENTES``."""
		self.assertIn(CAMPO_ALMACEN_VENTAS, CAMPOS_KF_VIGENTES["Company"])

	def test_validar_almacen_ventas_reglas(self):
		"""Mutación que detecta: aceptar un almacén de otra empresa, de grupo o inexistente."""
		self.assertEqual(validar_almacen_ventas("Carnitas", "", None), [])
		self.assertEqual(
			validar_almacen_ventas(
				"Carnitas",
				"Productos terminados - CAR",
				{"name": "Productos terminados - CAR", "company": "Carnitas", "is_group": 0},
			),
			[],
		)
		err_inexistente = validar_almacen_ventas("Carnitas", "No Existe - CAR", None)
		self.assertEqual(len(err_inexistente), 1)
		self.assertIn("no existe", err_inexistente[0])

		err_otra = validar_almacen_ventas(
			"Carnitas",
			"Almacen - OTRA",
			{"name": "Almacen - OTRA", "company": "Otra Empresa", "is_group": 0},
		)
		self.assertEqual(len(err_otra), 1)
		self.assertIn("Otra Empresa", err_otra[0])

		err_grupo = validar_almacen_ventas(
			"Carnitas",
			"Todos los almacenes - CAR",
			{"name": "Todos los almacenes - CAR", "company": "Carnitas", "is_group": 1},
		)
		self.assertEqual(len(err_grupo), 1)
		self.assertIn("grupo", err_grupo[0])

	def test_planificar_creacion_empresa_metodo_valuacion(self):
		"""Mutación que detecta: omitir la obligatoriedad de ``valuation_method`` con inventario, aceptar opción inválida o incluirlo sin inventario."""
		base = {
			"company_name": "Carnitas de Prueba",
			"abbr": "CAR",
		}

		sin_metodo = planificar_creacion_empresa(
			{**base, "lleva_inventario": 1},
			setup_complete=True,
			moneda_sitio="USD",
			empresa_existe=False,
			abbr_en_uso=False,
			buscar_catalogo=lambda _n: None,
		)
		self.assertFalse(sin_metodo["valido"])
		self.assertTrue(any("método de valuación" in e.lower() for e in sin_metodo["errores"]))
		self.assertNotIn("valuation_method", sin_metodo["datos"])

		invalido = planificar_creacion_empresa(
			{**base, "lleva_inventario": 1, "valuation_method": "Standard Cost"},
			setup_complete=True,
			moneda_sitio="USD",
			empresa_existe=False,
			abbr_en_uso=False,
			buscar_catalogo=lambda _n: None,
		)
		self.assertFalse(invalido["valido"])
		self.assertTrue(any("no válido" in e.lower() for e in invalido["errores"]))
		self.assertNotIn("valuation_method", invalido["datos"])

		valido = planificar_creacion_empresa(
			{**base, "lleva_inventario": 1, "valuation_method": "FIFO"},
			setup_complete=True,
			moneda_sitio="USD",
			empresa_existe=False,
			abbr_en_uso=False,
			buscar_catalogo=lambda _n: None,
		)
		self.assertTrue(valido["valido"])
		self.assertEqual(valido["datos"]["valuation_method"], "FIFO")
		self.assertEqual(valido["datos"]["enable_perpetual_inventory"], 1)

		sin_inv = planificar_creacion_empresa(
			{**base, "lleva_inventario": 0, "valuation_method": "FIFO"},
			setup_complete=True,
			moneda_sitio="USD",
			empresa_existe=False,
			abbr_en_uso=False,
			buscar_catalogo=lambda _n: None,
		)
		self.assertTrue(sin_inv["valido"])
		self.assertNotIn("valuation_method", sin_inv["datos"])
		self.assertEqual(sin_inv["datos"]["enable_perpetual_inventory"], 0)

	def test_normalizar_posting_time_timedelta_y_formatos(self):
		"""Mutación que detecta: no rellenar con cero inicial un ``timedelta`` o cadena de hora de Frappe."""
		self.assertEqual(normalizar_posting_time(timedelta(hours=8, minutes=30)), "08:30:00")
		self.assertEqual(normalizar_posting_time("8:5:9"), "08:05:09")
		self.assertEqual(normalizar_posting_time("08:30:15.123456"), "08:30:15")
		self.assertEqual(normalizar_posting_time(time(9, 4, 2)), "09:04:02")
		self.assertEqual(normalizar_posting_time(None), "23:59:59")
		self.assertEqual(normalizar_posting_time(""), "23:59:59")

	def test_resolver_posting_date_y_time_unificado(self):
		"""Mutación que detecta: divergir el formato de fecha/hora resuelta entre vista previa y factura."""
		fecha, hora = resolver_posting_date_y_time("2026-09-10", timedelta(hours=8, minutes=5), 2026, 9)
		self.assertEqual(fecha, "2026-09-10")
		self.assertEqual(hora, "08:05:00")


class TestReglasCostoPartidaVenta(unittest.TestCase):
	def test_clasificacion_lineas_y_fex_tipo_item_expor(self):
		"""Mutación que detecta: clasificar mal tipos 1/2/3/4 o ignorar ``emisor.tipoItemExpor`` en la 11."""
		self.assertTrue(es_linea_producto("01", 1))
		self.assertFalse(es_linea_producto("01", 2))
		self.assertTrue(es_linea_producto("03", 3))
		self.assertFalse(es_linea_producto("03", 4))
		self.assertFalse(es_linea_producto("03", None))

		dte_fex_bienes = json.dumps({"emisor": {"tipoItemExpor": 1}})
		dte_fex_servicios = json.dumps({"emisor": {"tipoItemExpor": 2}})
		self.assertEqual(extraer_tipo_item_exportacion(dte_fex_bienes), 1)
		self.assertEqual(extraer_tipo_item_exportacion(dte_fex_servicios), 2)
		self.assertTrue(es_linea_producto("11", None, tipo_item_expor=1))
		self.assertTrue(es_linea_producto("11", None, tipo_item_expor=3))
		self.assertFalse(es_linea_producto("11", 1, tipo_item_expor=2))
		self.assertFalse(es_linea_producto("11", None, tipo_item_expor=4))

	def test_construir_item_code_con_prefijo_y_espacios(self):
		"""Mutación que detecta: no recortar espacios del código o no anteponer ``<abbr>-``."""
		self.assertEqual(construir_item_code("CAR", "001"), "CAR-001")
		self.assertEqual(construir_item_code("CAR", "  001  "), "CAR-001")
		self.assertEqual(construir_item_code(" CAR ", "\tLOMO-A \n"), "CAR-LOMO-A")
		self.assertEqual(construir_item_code("CAR", "   "), "")
		self.assertEqual(construir_item_code("CAR", None), "")

	def test_codigo_linea_con_espacios_encuentra_producto(self):
		"""Mutación que detecta: buscar el producto sin recortar espacios del código de línea."""
		inv = evaluar_productos_inventario(
			"03",
			[{"num_item": 1, "tipo_item": 1, "codigo": "  001  ", "cantidad": D("3"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			productos_info={"CAR-001": _producto_valido("CAR-001")},
			existencias_por_item={"CAR-001": D("10")},
			tasas_por_item={"CAR-001": D("7.00")},
		)
		self.assertEqual(inv["problemas"], [])
		self.assertEqual(inv["costo_total"], D("21.00"))
		self.assertEqual(inv["productos"][0]["item_code"], "CAR-001")
		self.assertEqual(inv["productos"][0]["codigo"], "001")

	def test_que_dte_mueven_inventario(self):
		"""Mutación que detecta: mover inventario en 06, en 05 sin marca o sin inventario perpetuo."""
		for tipo in ("01", "03", "11"):
			self.assertTrue(dte_mueve_inventario(tipo, lleva_inventario=True))
			self.assertFalse(dte_mueve_inventario(tipo, lleva_inventario=False))
		self.assertFalse(dte_mueve_inventario("06", lleva_inventario=True))
		self.assertFalse(dte_mueve_inventario("05", lleva_inventario=True, devolucion_producto=False))
		self.assertTrue(dte_mueve_inventario("05", lleva_inventario=True, devolucion_producto=True))
		self.assertFalse(dte_mueve_inventario("05", lleva_inventario=False, devolucion_producto=True))

	def test_partida_01_con_costo_debe_e_inventario_haber(self):
		"""Mutación que detecta: omitir o invertir Debe/Haber del costo de venta en FE (01)."""
		inv = _inv_ok("01")
		partida = construir_partida_venta(
			"01", IMPORTES_FE, (), CUENTAS_COMPLETAS, inventario={**inv, "estimado": True}
		)
		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		lineas = _por_clave(partida)
		self.assertEqual(lineas["costo_venta"]["concepto"], CONCEPTO_COSTO_VENTA_ESTIMADO)
		self.assertEqual(lineas["costo_venta"]["debe"], D("21.00"))
		self.assertEqual(lineas["costo_venta"]["haber"], D("0.00"))
		self.assertEqual(lineas["inventario"]["debe"], D("0.00"))
		self.assertEqual(lineas["inventario"]["haber"], D("21.00"))

	def test_partida_03_con_costo_debe_e_inventario_haber(self):
		"""Mutación que detecta: omitir o invertir Debe/Haber del costo de venta en CCF (03)."""
		inv = _inv_ok("03")
		partida = construir_partida_venta(
			"03", IMPORTES_CCF, (), CUENTAS_COMPLETAS, inventario={**inv, "estimado": True}
		)
		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		lineas = _por_clave(partida)
		self.assertEqual(lineas["costo_venta"]["debe"], D("21.00"))
		self.assertEqual(lineas["inventario"]["haber"], D("21.00"))

	def test_partida_11_con_costo_debe_e_inventario_haber(self):
		"""Mutación que detecta: omitir o invertir Debe/Haber del costo de venta en FEX (11)."""
		inv = _inv_ok("11", tipo_item_expor=1)
		partida = construir_partida_venta(
			"11", IMPORTES_FEX, (), CUENTAS_COMPLETAS, inventario={**inv, "estimado": True}
		)
		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		lineas = _por_clave(partida)
		self.assertEqual(lineas["costo_venta"]["debe"], D("21.00"))
		self.assertEqual(lineas["inventario"]["haber"], D("21.00"))

	def test_partida_05_con_devolucion_invierte_lados_costo_e_inventario(self):
		"""Mutación que detecta: no invertir Debe/Haber del costo e inventario en la 05 con devolución."""
		inv = _inv_ok("03")
		partida_05 = construir_partida_venta(
			"05", IMPORTES_CCF, (), CUENTAS_COMPLETAS, inventario={**inv, "estimado": True}
		)
		self.assertEqual(partida_05["estado"], ESTADO_CUADRADA)
		lineas_05 = _por_clave(partida_05)
		self.assertEqual(lineas_05["costo_venta"]["debe"], D("0.00"))
		self.assertEqual(lineas_05["costo_venta"]["haber"], D("21.00"))
		self.assertEqual(lineas_05["inventario"]["debe"], D("21.00"))
		self.assertEqual(lineas_05["inventario"]["haber"], D("0.00"))

	def test_partida_contabilizada_usa_concepto_costo_sin_estimado(self):
		"""Mutación que detecta: mostrar «(estimado)» en un DTE ya contabilizado."""
		inv = _inv_ok("03")
		partida_real = construir_partida_venta(
			"03", IMPORTES_CCF, (), CUENTAS_COMPLETAS, inventario={**inv, "estimado": False}
		)
		self.assertEqual(_por_clave(partida_real)["costo_venta"]["concepto"], "Costo de venta")

	def test_empresa_sin_inventario_identica_a_13_1b(self):
		"""Mutación que detecta: agregar líneas de costo o tabla de productos cuando no hay inventario."""
		sin_inv = construir_partida_venta("03", IMPORTES_CCF, (), CUENTAS_COMPLETAS)
		self.assertEqual(sin_inv["estado"], ESTADO_CUADRADA)
		self.assertEqual(sin_inv["productos"], [])
		self.assertNotIn("costo_venta", _por_clave(sin_inv))
		self.assertNotIn("inventario", _por_clave(sin_inv))
		self.assertEqual(sin_inv["total_debe"], D("113.00"))
		self.assertEqual(sin_inv["total_haber"], D("113.00"))

	def test_varias_lineas_mismo_producto_suman_cantidad_antes_de_comprobar_existencias(self):
		"""Mutación que detecta: comprobar existencias línea por línea en vez de sumar el mismo producto."""
		inv = evaluar_productos_inventario(
			"01",
			[
				{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("6"), "uni_medida": 59},
				{"num_item": 2, "tipo_item": 1, "codigo": " 001 ", "cantidad": D("6"), "uni_medida": 59},
			],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			productos_info={"CAR-001": _producto_valido("CAR-001")},
			existencias_por_item={"CAR-001": D("10")},
			tasas_por_item={"CAR-001": D("7.00")},
		)
		self.assertEqual(
			inv["problemas"],
			["Existencias insuficientes de CAR-001: hay 10, se venden 12."],
		)
		partida = construir_partida_venta("01", IMPORTES_FE, (), CUENTAS_COMPLETAS, inventario=inv)
		self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)
		self.assertNotIn("costo_venta", _por_clave(partida))

	def test_producto_con_valuation_method_igual_al_de_empresa_no_da_problema(self):
		"""Mutación que detecta: rechazar un producto cuyo ``valuation_method`` coincide con el de la empresa."""
		inv = evaluar_productos_inventario(
			"03",
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			productos_info={"CAR-001": _producto_valido("CAR-001", valuation_method="FIFO")},
			existencias_por_item={"CAR-001": D("10")},
			tasas_por_item={"CAR-001": D("7.00")},
		)
		self.assertEqual(inv["problemas"], [])
		self.assertEqual(inv["costo_total"], D("21.00"))

	def test_sin_almacen_ventas_deja_partida_incompleta(self):
		"""Mutación que detecta: omitir la validación de almacén de ventas faltante."""
		inv = evaluar_productos_inventario(
			"03",
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas=None,
			metodo_valuacion_empresa="FIFO",
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertIn(MENSAJE_SIN_ALMACEN_VENTAS, inv["problemas"])
		partida = construir_partida_venta("03", IMPORTES_CCF, (), CUENTAS_COMPLETAS, inventario=inv)
		self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)

	def test_falta_cuenta_costo_venta_deja_partida_incompleta(self):
		"""Mutación que detecta: permitir partida cuadrada sin cuenta de costo de venta."""
		cuentas = dict(CUENTAS_COMPLETAS)
		cuentas["costo_venta"] = None
		partida = construir_partida_venta("03", IMPORTES_CCF, (), cuentas, inventario=_inv_ok())
		self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)
		self.assertFalse(partida["completa"])

	def test_falta_cuenta_inventario_deja_partida_incompleta(self):
		"""Mutación que detecta: permitir partida cuadrada sin cuenta de inventario."""
		cuentas = dict(CUENTAS_COMPLETAS)
		cuentas["inventario"] = None
		partida = construir_partida_venta("03", IMPORTES_CCF, (), cuentas, inventario=_inv_ok())
		self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)
		self.assertFalse(partida["completa"])

	def test_linea_bien_sin_codigo_deja_partida_incompleta(self):
		"""Mutación que detecta: ignorar una línea de bien sin código."""
		inv = evaluar_productos_inventario(
			"03",
			[{"num_item": 2, "tipo_item": 1, "codigo": "", "cantidad": D("1"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			productos_info={},
		)
		self.assertEqual(
			inv["problemas"],
			["La línea 2 es un bien sin código: no se puede buscar en el inventario."],
		)
		partida = construir_partida_venta("03", IMPORTES_CCF, (), CUENTAS_COMPLETAS, inventario=inv)
		self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)

	def test_producto_inexistente_deja_partida_incompleta(self):
		"""Mutación que detecta: omitir el mensaje de producto inexistente."""
		inv = evaluar_productos_inventario(
			"03",
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			productos_info={},
		)
		self.assertEqual(
			inv["problemas"],
			["El producto 001 no existe en el inventario de Carnitas (se buscó CAR-001)."],
		)
		partida = construir_partida_venta("03", IMPORTES_CCF, (), CUENTAS_COMPLETAS, inventario=inv)
		self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)

	def test_producto_deshabilitado_deja_partida_incompleta(self):
		"""Mutación que detecta: admitir un producto deshabilitado."""
		inv = evaluar_productos_inventario(
			"03",
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			productos_info={"CAR-001": _producto_valido("CAR-001", disabled=1)},
		)
		self.assertEqual(inv["problemas"], ["El producto CAR-001 está deshabilitado."])

	def test_producto_no_de_existencias_deja_partida_incompleta(self):
		"""Mutación que detecta: admitir un producto con ``is_stock_item`` en 0."""
		inv = evaluar_productos_inventario(
			"03",
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			productos_info={"CAR-001": _producto_valido("CAR-001", is_stock_item=0)},
		)
		self.assertEqual(inv["problemas"], ["El producto CAR-001 no es de existencias."])

	def test_producto_con_series_deja_partida_incompleta(self):
		"""Mutación que detecta: admitir un producto con ``has_serial_no`` activo."""
		inv = evaluar_productos_inventario(
			"03",
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			productos_info={"CAR-001": _producto_valido("CAR-001", has_serial_no=1)},
		)
		self.assertIn("series o lotes", inv["problemas"][0])

	def test_producto_con_lotes_deja_partida_incompleta(self):
		"""Mutación que detecta: admitir un producto con ``has_batch_no`` activo."""
		inv = evaluar_productos_inventario(
			"03",
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			productos_info={"CAR-001": _producto_valido("CAR-001", has_batch_no=1)},
		)
		self.assertIn("series o lotes", inv["problemas"][0])

	def test_producto_con_metodo_valuacion_distinto_usa_etiquetas_cortas(self):
		"""Mutación que detecta: aceptar método distinto al de la empresa o usar etiquetas largas en el mensaje."""
		inv = evaluar_productos_inventario(
			"03",
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			productos_info={"CAR-001": _producto_valido("CAR-001", valuation_method="LIFO")},
		)
		self.assertEqual(
			inv["problemas"],
			[
				"El producto CAR-001 tiene su propio método de valuación (UEPS), "
				"distinto del de la empresa (PEPS). Déjelo vacío en el producto."
			],
		)

	def test_existencias_insuficientes_deja_partida_incompleta(self):
		"""Mutación que detecta: no marcar incompleta la partida cuando faltan existencias."""
		inv = evaluar_productos_inventario(
			"03",
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			productos_info={"CAR-001": _producto_valido("CAR-001")},
			existencias_por_item={"CAR-001": D("2")},
			tasas_por_item={"CAR-001": D("7.00")},
		)
		self.assertEqual(inv["problemas"], ["Existencias insuficientes de CAR-001: hay 2, se venden 3."])
		partida = construir_partida_venta("03", IMPORTES_CCF, (), CUENTAS_COMPLETAS, inventario=inv)
		self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)

	def test_fex_sin_tipo_item_expor_deja_partida_incompleta(self):
		"""Mutación que detecta: omitir el problema cuando un 11 no trae ``emisor.tipoItemExpor``."""
		inv = evaluar_productos_inventario(
			"11",
			[{"num_item": 1, "tipo_item": None, "codigo": "001", "cantidad": D("3"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			tipo_item_expor=None,
		)
		self.assertEqual(inv["problemas"], [MENSAJE_FEX_SIN_TIPO_ITEM_EXPOR])
		partida = construir_partida_venta("11", IMPORTES_FEX, (), CUENTAS_COMPLETAS, inventario=inv)
		self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)
		self.assertIn(MENSAJE_FEX_SIN_TIPO_ITEM_EXPOR, partida["problemas"])

	def test_producto_con_costo_cero_deja_partida_incompleta(self):
		"""Mutación que detecta: aceptar un producto con tasa/costo 0 como partida cuadrada."""
		inv = evaluar_productos_inventario(
			"03",
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			productos_info={"CAR-001": _producto_valido("CAR-001")},
			existencias_por_item={"CAR-001": D("10")},
			tasas_por_item={"CAR-001": D("0")},
		)
		self.assertEqual(
			inv["problemas"],
			["El producto CAR-001 no tiene costo registrado en el inventario."],
		)
		partida = construir_partida_venta("03", IMPORTES_CCF, (), CUENTAS_COMPLETAS, inventario=inv)
		self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)
		self.assertNotIn("costo_venta", _por_clave(partida))


class TestReglasDevolucionVenta05(unittest.TestCase):
	def test_devolucion_05_toma_costo_unitario_de_sles_venta_original(self):
		"""Mutación que detecta: calcular el costo de una 05 con devolución sin usar los SLE de la venta original."""
		inv = evaluar_devolucion_inventario(
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("2"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original={
				"name": "DTEV-0001",
				"tipo_dte": "03",
				"codigo_generacion": CODIGO_ORIGINAL_DEMO,
				"estado": ESTADO_CONTABILIZADO,
				"factura_venta": "SINV-0001",
				"factura_update_stock": 1,
			},
			sles_venta_original=[
				{"item_code": "CAR-001", "actual_qty": -3, "stock_value_difference": -21},
			],
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertEqual(inv["problemas"], [])
		self.assertEqual(inv["costo_total"], D("14.00"))
		self.assertEqual(inv["factura_venta_original"], "SINV-0001")
		self.assertEqual(inv["productos"][0]["costo_unitario"], D("7"))
		self.assertIsNone(inv["productos"][0]["existencias"])

		partida = construir_partida_venta(
			"05", IMPORTES_CCF, (), CUENTAS_COMPLETAS, inventario={**inv, "estimado": True}
		)
		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		lineas = _por_clave(partida)
		self.assertEqual(lineas["inventario"]["debe"], D("14.00"))
		self.assertEqual(lineas["costo_venta"]["haber"], D("14.00"))

	def test_devolucion_05_sin_relacionado_electronico_deja_incompleta(self):
		"""Mutación que detecta: permitir devolución 05 sin documento relacionado electrónico (tipo 2)."""
		codigo, err = resolver_codigo_venta_original(
			[{"tipo_documento": "03", "tipo_generacion": 1, "numero_documento": "FISICO-1"}]
		)
		self.assertIsNone(codigo)
		self.assertIsNotNone(err)

		inv = evaluar_devolucion_inventario(
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=[],
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertTrue(any("relacionado electrónico" in p for p in inv["problemas"]))
		partida = construir_partida_venta("05", IMPORTES_CCF, (), CUENTAS_COMPLETAS, inventario=inv)
		self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)

	def test_devolucion_05_con_varios_relacionados_electronicos_deja_incompleta(self):
		"""Mutación que detecta: aceptar una 05 con devolución que referencia más de un DTE electrónico."""
		inv = evaluar_devolucion_inventario(
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=[
				{"tipo_documento": "03", "tipo_generacion": 2, "numero_documento": "UUID-1"},
				{"tipo_documento": "03", "tipo_generacion": 2, "numero_documento": "UUID-2"},
			],
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertTrue(any("varios documentos relacionados electrónicos" in p for p in inv["problemas"]))

	def test_devolucion_05_venta_original_inexistente_deja_incompleta(self):
		"""Mutación que detecta: omitir el error cuando no existe la venta original en la empresa."""
		inv = evaluar_devolucion_inventario(
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original=None,
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertTrue(any(CODIGO_ORIGINAL_DEMO in p for p in inv["problemas"]))

	def test_devolucion_05_venta_original_no_contabilizada_deja_incompleta(self):
		"""Mutación que detecta: aceptar una venta original que aún no está en estado «Contabilizado»."""
		inv = evaluar_devolucion_inventario(
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original={
				"name": "DTEV-0001",
				"tipo_dte": "03",
				"codigo_generacion": CODIGO_ORIGINAL_DEMO,
				"estado": ESTADO_APROBADO,
				"factura_venta": "SINV-0001",
				"factura_update_stock": 1,
			},
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertTrue(any("Contabilice primero la venta original" in p for p in inv["problemas"]))

	def test_devolucion_05_venta_original_sin_inventario_deja_incompleta(self):
		"""Mutación que detecta: aceptar una venta original cuya factura tiene ``update_stock`` en 0."""
		inv = evaluar_devolucion_inventario(
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original={
				"name": "DTEV-0001",
				"tipo_dte": "03",
				"codigo_generacion": CODIGO_ORIGINAL_DEMO,
				"estado": ESTADO_CONTABILIZADO,
				"factura_venta": "SINV-0001",
				"factura_update_stock": 0,
			},
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertTrue(any("no movió inventario" in p for p in inv["problemas"]))

	def test_devolucion_05_producto_no_en_venta_original_deja_incompleta(self):
		"""Mutación que detecta: admitir la devolución de un producto ausente en la venta original."""
		inv = evaluar_devolucion_inventario(
			ITEM_OK,
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original={
				"name": "DTEV-0001",
				"tipo_dte": "03",
				"codigo_generacion": CODIGO_ORIGINAL_DEMO,
				"estado": ESTADO_CONTABILIZADO,
				"factura_venta": "SINV-0001",
				"factura_update_stock": 1,
			},
			sles_venta_original=[
				{"item_code": "CAR-002", "actual_qty": -5, "stock_value_difference": -25},
			],
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertEqual(inv["problemas"], ["El producto CAR-001 no estaba en la venta original."])

	def test_devolucion_05_cantidad_devuelta_mayor_que_vendida_deja_incompleta(self):
		"""Mutación que detecta: permitir devolver más unidades que las vendidas en la venta original."""
		inv = evaluar_devolucion_inventario(
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("4"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original={
				"name": "DTEV-0001",
				"tipo_dte": "03",
				"codigo_generacion": CODIGO_ORIGINAL_DEMO,
				"estado": ESTADO_CONTABILIZADO,
				"factura_venta": "SINV-0001",
				"factura_update_stock": 1,
			},
			sles_venta_original=[
				{"item_code": "CAR-001", "actual_qty": -3, "stock_value_difference": -21},
			],
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertEqual(
			inv["problemas"],
			["La cantidad devuelta de CAR-001 (4) supera la vendida en la venta original (3)."],
		)

	def test_devolucion_05_venta_original_de_tipo_no_admitido_deja_incompleta(self):
		"""Mutación que detecta: permitir que una 05 con devolución apunte a una 05 o 06 en vez de 01/03/11."""
		for tipo_invalido in ("05", "06", ""):
			with self.subTest(tipo_dte=tipo_invalido):
				inv = evaluar_devolucion_inventario(
					ITEM_OK,
					abbr="CAR",
					company="Carnitas",
					almacen_ventas="Productos terminados - CAR",
					metodo_valuacion_empresa="FIFO",
					documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
					venta_original={
						"name": "DTEV-NO-VENTA",
						"tipo_dte": tipo_invalido,
						"codigo_generacion": CODIGO_ORIGINAL_DEMO,
						"estado": ESTADO_CONTABILIZADO,
						"factura_venta": "SINV-NO-VENTA",
						"factura_update_stock": 1,
					},
					sles_venta_original=[
						{"item_code": "CAR-001", "actual_qty": -3, "stock_value_difference": -21},
					],
					productos_info={"CAR-001": _producto_valido("CAR-001")},
				)
				self.assertTrue(
					any("01, 03 o 11" in p for p in inv["problemas"]),
					f"Problemas inesperados: {inv['problemas']}",
				)
				self.assertIsNone(inv["factura_venta_original"])
				partida = construir_partida_venta("05", IMPORTES_CCF, (), CUENTAS_COMPLETAS, inventario=inv)
				self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)

	def test_devolucion_05_resta_ya_devuelto_por_otras_nc_contabilizadas(self):
		"""Mutación que detecta: comparar la cantidad devuelta solo con lo vendido sin restar devoluciones previas."""
		venta_orig = {
			"name": "DTEV-0001",
			"tipo_dte": "03",
			"codigo_generacion": CODIGO_ORIGINAL_DEMO,
			"estado": ESTADO_CONTABILIZADO,
			"factura_venta": "SINV-0001",
			"factura_update_stock": 1,
		}
		sles_orig = [{"item_code": "CAR-001", "actual_qty": -3, "stock_value_difference": -21}]

		inv_excede = evaluar_devolucion_inventario(
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("2"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original=venta_orig,
			sles_venta_original=sles_orig,
			devuelto_previo_por_item={"CAR-001": D("2")},
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertEqual(len(inv_excede["problemas"]), 1)
		self.assertIn("saldo pendiente", inv_excede["problemas"][0])
		self.assertIn("ya se devolvieron 2", inv_excede["problemas"][0])

		inv_cabe = evaluar_devolucion_inventario(
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("1"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original=venta_orig,
			sles_venta_original=sles_orig,
			devuelto_previo_por_item={"CAR-001": D("2")},
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertEqual(inv_cabe["problemas"], [])
		self.assertEqual(inv_cabe["costo_total"], D("7.00"))

	def test_devolucion_05_varias_filas_mismo_producto_en_original_y_en_nc(self):
		"""Mutación que detecta: no acumular filas repetidas del mismo producto en la venta original o en la NC."""
		venta_orig = {
			"name": "DTEV-0001",
			"tipo_dte": "01",
			"codigo_generacion": CODIGO_ORIGINAL_DEMO,
			"estado": ESTADO_CONTABILIZADO,
			"factura_venta": "SINV-0001",
			"factura_update_stock": 1,
		}
		sles_orig = [
			{"item_code": "CAR-001", "actual_qty": -2, "stock_value_difference": -14},
			{"item_code": "CAR-001", "actual_qty": -3, "stock_value_difference": -21},
		]

		inv_ok = evaluar_devolucion_inventario(
			[
				{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("2"), "uni_medida": 59},
				{"num_item": 2, "tipo_item": 1, "codigo": " 001 ", "cantidad": D("3"), "uni_medida": 59},
			],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original=venta_orig,
			sles_venta_original=sles_orig,
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertEqual(inv_ok["problemas"], [])
		self.assertEqual(inv_ok["costo_total"], D("35.00"))

		inv_excede = evaluar_devolucion_inventario(
			[
				{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("3"), "uni_medida": 59},
				{"num_item": 2, "tipo_item": 1, "codigo": "001", "cantidad": D("3"), "uni_medida": 59},
			],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original=venta_orig,
			sles_venta_original=sles_orig,
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertEqual(
			inv_excede["problemas"],
			["La cantidad devuelta de CAR-001 (6) supera la vendida en la venta original (5)."],
		)

	def test_devolucion_05_original_con_capas_costo_distintas_promedia_total_entre_cantidad(self):
		"""Mutación que detecta: tomar solo el primer SLE en vez de promediar ``total / cantidad`` entre capas."""
		inv = evaluar_devolucion_inventario(
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("6"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original={
				"name": "DTEV-0001",
				"tipo_dte": "03",
				"codigo_generacion": CODIGO_ORIGINAL_DEMO,
				"estado": ESTADO_CONTABILIZADO,
				"factura_venta": "SINV-0001",
				"factura_update_stock": 1,
			},
			sles_venta_original=[
				{"item_code": "CAR-001", "actual_qty": -10, "stock_value_difference": -70},
				{"item_code": "CAR-001", "actual_qty": -2, "stock_value_difference": -16},
			],
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertEqual(inv["problemas"], [])
		self.assertEqual(inv["costo_total"], D("43.00"))

	def test_devolucion_05_limite_exacto_devuelto_igual_a_vendido_se_admite(self):
		"""Mutación que detecta: usar ``>=`` en vez de ``>`` al comparar cantidad devuelta contra lo vendido."""
		inv = evaluar_devolucion_inventario(
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("3"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original={
				"name": "DTEV-0001",
				"tipo_dte": "11",
				"codigo_generacion": CODIGO_ORIGINAL_DEMO,
				"estado": ESTADO_CONTABILIZADO,
				"factura_venta": "SINV-0001",
				"factura_update_stock": 1,
			},
			sles_venta_original=[
				{"item_code": "CAR-001", "actual_qty": -3, "stock_value_difference": -21},
			],
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertEqual(inv["problemas"], [])
		self.assertEqual(inv["costo_total"], D("21.00"))

	def test_devolucion_05_con_costo_cero_deja_partida_incompleta(self):
		"""Mutación que detecta: desactivar la validación ``costo_linea <= 0`` en ``evaluar_devolucion_inventario``."""
		inv = evaluar_devolucion_inventario(
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("2"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original={
				"name": "DTEV-0001",
				"tipo_dte": "03",
				"codigo_generacion": CODIGO_ORIGINAL_DEMO,
				"estado": ESTADO_CONTABILIZADO,
				"factura_venta": "SINV-0001",
				"factura_update_stock": 1,
			},
			sles_venta_original=[
				{"item_code": "CAR-001", "actual_qty": -3, "stock_value_difference": 0},
			],
			productos_info={"CAR-001": _producto_valido("CAR-001")},
		)
		self.assertEqual(
			inv["problemas"],
			["El producto CAR-001 no tiene costo registrado en el inventario."],
		)
		partida = construir_partida_venta("05", IMPORTES_CCF, (), CUENTAS_COMPLETAS, inventario=inv)
		self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)
		self.assertNotIn("costo_venta", _por_clave(partida))

	def test_devolucion_05_asigna_sales_invoice_item_una_y_varias_filas_restando_devuelto(self):
		"""Mutación que detecta: no asignar ``sales_invoice_item`` en orden ``idx`` ni restar lo ya devuelto por fila."""
		venta_orig = {
			"name": "DTEV-0001",
			"tipo_dte": "03",
			"codigo_generacion": CODIGO_ORIGINAL_DEMO,
			"estado": ESTADO_CONTABILIZADO,
			"factura_venta": "SINV-0001",
			"factura_update_stock": 1,
		}
		sles_orig = [{"item_code": "CAR-001", "actual_qty": -9, "stock_value_difference": -63}]

		# Una sola fila en la original
		inv_una = evaluar_devolucion_inventario(
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("2"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original=venta_orig,
			sles_venta_original=sles_orig,
			productos_info={"CAR-001": _producto_valido("CAR-001")},
			filas_factura_original=[
				{"name": "SII-UNICA", "idx": 1, "item_code": "CAR-001", "qty": 9, "rate": 10.0},
			],
			rates_devolucion_por_linea={1: D("10.00")},
		)
		self.assertEqual(inv_una["problemas"], [])
		self.assertEqual(
			inv_una["productos"][0]["asignaciones_original"],
			[{"sales_invoice_item": "SII-UNICA", "cantidad": D("2"), "rate_original": D("10.0")}],
		)

		# Varias filas del mismo producto en la original (desordenadas a propósito para probar orden por idx)
		inv_varias = evaluar_devolucion_inventario(
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("5"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original=venta_orig,
			sles_venta_original=sles_orig,
			devuelto_previo_por_item={"CAR-001": D("1")},
			devuelto_previo_por_fila={"SII-1": D("1")},
			productos_info={"CAR-001": _producto_valido("CAR-001")},
			filas_factura_original=[
				{"name": "SII-3", "idx": 3, "item_code": "CAR-001", "qty": 4, "rate": 10.0},
				{"name": "SII-1", "idx": 1, "item_code": "CAR-001", "qty": 2, "rate": 10.0},
				{"name": "SII-2", "idx": 2, "item_code": "CAR-001", "qty": 3, "rate": 10.0},
			],
			rates_devolucion_por_linea={1: D("10.00")},
		)
		self.assertEqual(inv_varias["problemas"], [])
		self.assertEqual(
			inv_varias["productos"][0]["asignaciones_original"],
			[
				{"sales_invoice_item": "SII-1", "cantidad": D("1"), "rate_original": D("10.0")},
				{"sales_invoice_item": "SII-2", "cantidad": D("3"), "rate_original": D("10.0")},
				{"sales_invoice_item": "SII-3", "cantidad": D("1"), "rate_original": D("10.0")},
			],
		)

	def test_devolucion_05_rechaza_precio_mayor_que_original_salvo_moving_average(self):
		"""Mutación que detecta: no rechazar en la partida un precio devuelto mayor al original en PEPS/UEPS o rechazarlo en Moving Average."""
		venta_orig = {
			"name": "DTEV-0001",
			"tipo_dte": "03",
			"codigo_generacion": CODIGO_ORIGINAL_DEMO,
			"estado": ESTADO_CONTABILIZADO,
			"factura_venta": "SINV-0001",
			"factura_update_stock": 1,
		}
		sles_orig = [{"item_code": "CAR-001", "actual_qty": -3, "stock_value_difference": -21}]
		filas_orig = [{"name": "SII-1", "idx": 1, "item_code": "CAR-001", "qty": 3, "rate": 10.0}]

		inv_fifo = evaluar_devolucion_inventario(
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("2"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original=venta_orig,
			sles_venta_original=sles_orig,
			productos_info={"CAR-001": _producto_valido("CAR-001")},
			filas_factura_original=filas_orig,
			rates_devolucion_por_linea={1: D("12.00")},
		)
		self.assertEqual(
			inv_fifo["problemas"],
			["El precio devuelto de CAR-001 (12.00) supera el de la venta original (10.00)."],
		)
		partida_fifo = construir_partida_venta("05", IMPORTES_CCF, (), CUENTAS_COMPLETAS, inventario=inv_fifo)
		self.assertEqual(partida_fifo["estado"], ESTADO_INCOMPLETA)
		self.assertNotIn("costo_venta", _por_clave(partida_fifo))

		inv_ma = evaluar_devolucion_inventario(
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("2"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="Moving Average",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original=venta_orig,
			sles_venta_original=sles_orig,
			productos_info={"CAR-001": _producto_valido("CAR-001")},
			filas_factura_original=filas_orig,
			tasas_promedio_por_item={"CAR-001": D("9.00")},
			rates_devolucion_por_linea={1: D("12.00")},
		)
		self.assertEqual(inv_ma["problemas"], [])
		self.assertEqual(inv_ma["costo_total"], D("18.00"))

	def test_devolucion_05_peps_y_ueps_toman_costo_del_sle_de_la_fila_asignada_y_respaldan_si_falta(self):
		"""Mutación que detecta: valorar la 05 con el promedio del producto en vez del SLE (``voucher_detail_no``) de la fila original asignada."""
		venta_orig = {
			"name": "DTEV-CAPAS-1",
			"tipo_dte": "03",
			"codigo_generacion": CODIGO_ORIGINAL_DEMO,
			"estado": ESTADO_CONTABILIZADO,
			"factura_venta": "SINV-CAPAS-1",
			"factura_update_stock": 1,
		}
		filas_orig = [
			{"name": "SII-1", "idx": 1, "item_code": "CAR-001", "qty": 2, "rate": 15.0},
			{"name": "SII-2", "idx": 2, "item_code": "CAR-001", "qty": 2, "rate": 15.0},
		]
		# Fila 1 a $7/u (-14) y fila 2 a $10/u (-20); el promedio del producto sería $8.50/u ($17 por 2 u).
		sles_orig = [
			{
				"item_code": "CAR-001",
				"actual_qty": -2,
				"stock_value_difference": -14,
				"voucher_detail_no": "SII-1",
			},
			{
				"item_code": "CAR-001",
				"actual_qty": -2,
				"stock_value_difference": -20,
				"voucher_detail_no": "SII-2",
			},
		]
		for metodo in ("FIFO", "LIFO"):
			with self.subTest(metodo=metodo):
				inv = evaluar_devolucion_inventario(
					[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("2"), "uni_medida": 59}],
					abbr="CAR",
					company="Carnitas",
					almacen_ventas="Productos terminados - CAR",
					metodo_valuacion_empresa=metodo,
					documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
					venta_original=venta_orig,
					sles_venta_original=sles_orig,
					devuelto_previo_por_item={"CAR-001": D("2")},
					devuelto_previo_por_fila={"SII-1": D("2")},
					productos_info={"CAR-001": _producto_valido("CAR-001")},
					filas_factura_original=filas_orig,
					rates_devolucion_por_linea={1: D("15.00")},
				)
				self.assertEqual(inv["problemas"], [])
				self.assertEqual(
					inv["productos"][0]["asignaciones_original"],
					[{"sales_invoice_item": "SII-2", "cantidad": D("2"), "rate_original": D("15.0")}],
				)
				self.assertEqual(inv["productos"][0]["costo_unitario"], D("10"))
				self.assertEqual(inv["costo_total"], D("20.00"))

		# Si la fila asignada no tiene SLE propio (sin voucher_detail_no), respalda con el promedio ($8.50 * 2 = $17).
		sles_sin_detalle_2 = [
			{
				"item_code": "CAR-001",
				"actual_qty": -2,
				"stock_value_difference": -14,
				"voucher_detail_no": "SII-1",
			},
			{
				"item_code": "CAR-001",
				"actual_qty": -2,
				"stock_value_difference": -20,
			},
		]
		inv_respaldo = evaluar_devolucion_inventario(
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("2"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original=venta_orig,
			sles_venta_original=sles_sin_detalle_2,
			devuelto_previo_por_item={"CAR-001": D("2")},
			devuelto_previo_por_fila={"SII-1": D("2")},
			productos_info={"CAR-001": _producto_valido("CAR-001")},
			filas_factura_original=filas_orig,
			rates_devolucion_por_linea={1: D("15.00")},
		)
		self.assertEqual(inv_respaldo["problemas"], [])
		self.assertEqual(inv_respaldo["productos"][0]["costo_unitario"], D("8.5"))
		self.assertEqual(inv_respaldo["costo_total"], D("17.00"))

	def test_devolucion_05_resta_devuelto_previo_en_fila_posterior_sii2(self):
		"""Mutación que detecta: ignorar ``devuelto_previo_por_fila`` y descontar siempre desde la primera fila."""
		venta_orig = {
			"name": "DTEV-POST-1",
			"tipo_dte": "03",
			"codigo_generacion": CODIGO_ORIGINAL_DEMO,
			"estado": ESTADO_CONTABILIZADO,
			"factura_venta": "SINV-POST-1",
			"factura_update_stock": 1,
		}
		inv = evaluar_devolucion_inventario(
			[{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("4"), "uni_medida": 59}],
			abbr="CAR",
			company="Carnitas",
			almacen_ventas="Productos terminados - CAR",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=RELACIONADO_ELECTRONICO_OK,
			venta_original=venta_orig,
			sles_venta_original=[
				{"item_code": "CAR-001", "actual_qty": -9, "stock_value_difference": -63},
			],
			devuelto_previo_por_item={"CAR-001": D("2")},
			devuelto_previo_por_fila={"SII-2": D("2")},
			productos_info={"CAR-001": _producto_valido("CAR-001")},
			filas_factura_original=[
				{"name": "SII-1", "idx": 1, "item_code": "CAR-001", "qty": 2, "rate": 10.0},
				{"name": "SII-2", "idx": 2, "item_code": "CAR-001", "qty": 3, "rate": 10.0},
				{"name": "SII-3", "idx": 3, "item_code": "CAR-001", "qty": 4, "rate": 10.0},
			],
			rates_devolucion_por_linea={1: D("10.00")},
		)
		self.assertEqual(inv["problemas"], [])
		self.assertEqual(
			inv["productos"][0]["asignaciones_original"],
			[
				{"sales_invoice_item": "SII-1", "cantidad": D("2"), "rate_original": D("10.0")},
				{"sales_invoice_item": "SII-2", "cantidad": D("1"), "rate_original": D("10.0")},
				{"sales_invoice_item": "SII-3", "cantidad": D("1"), "rate_original": D("10.0")},
			],
		)


class TestReglasMarcaDevolucionVenta(unittest.TestCase):
	def test_marcar_devolucion_05_en_recibido_devuelve_accion_marcada(self):
		"""Mutación que detecta: rechazar una 05 válida en «Recibido» o devolver acción errónea."""
		accion = validar_marca_devolucion_venta(
			tipo_dte="05",
			lleva_inventario=True,
			estado_dte=ESTADO_RECIBIDO,
			roles_usuario=("Accounts User",),
			periodo_actual="PER-1",
			estado_periodo_actual="Abierto",
			nuevo_valor=True,
		)
		self.assertEqual(accion, ACCION_DEVOLUCION_MARCADA)

	def test_desmarcar_devolucion_05_en_en_revision_devuelve_accion_desmarcada(self):
		"""Mutación que detecta: rechazar desmarcar en «En revisión» o devolver acción errónea."""
		accion = validar_marca_devolucion_venta(
			tipo_dte="05",
			lleva_inventario=True,
			estado_dte=ESTADO_EN_REVISION,
			roles_usuario=("Accounts Manager",),
			periodo_actual="PER-1",
			estado_periodo_actual="En revisión",
			nuevo_valor=False,
		)
		self.assertEqual(accion, ACCION_DEVOLUCION_DESMARCADA)

	def test_marcar_devolucion_sin_rol_autorizado_rechaza(self):
		"""Mutación que detecta: permitir marcar devolución a un rol fuera de ``ROLES_REVISION``."""
		with self.assertRaises(ErrorPermisoDTE):
			validar_marca_devolucion_venta(
				tipo_dte="05",
				lleva_inventario=True,
				estado_dte=ESTADO_RECIBIDO,
				roles_usuario=("Sales User",),
			)

	def test_marcar_devolucion_en_dte_distinto_de_05_rechaza(self):
		"""Mutación que detecta: permitir marcar devolución en un DTE que no es nota de crédito (05)."""
		with self.assertRaises(ErrorTransicionDTE):
			validar_marca_devolucion_venta(
				tipo_dte="03",
				lleva_inventario=True,
				estado_dte=ESTADO_RECIBIDO,
				roles_usuario=("Accounts Manager",),
			)

	def test_marcar_devolucion_en_empresa_sin_inventario_rechaza(self):
		"""Mutación que detecta: permitir marcar devolución en una empresa sin inventario perpetuo."""
		with self.assertRaises(ErrorTransicionDTE):
			validar_marca_devolucion_venta(
				tipo_dte="05",
				lleva_inventario=False,
				estado_dte=ESTADO_RECIBIDO,
				roles_usuario=("Accounts Manager",),
			)

	def test_marcar_devolucion_en_estado_bloqueado_rechaza(self):
		"""Mutación que detecta: permitir marcar devolución fuera de «Recibido» o «En revisión»."""
		for estado_bloqueado in (ESTADO_APROBADO, ESTADO_CONTABILIZADO, ESTADO_DESCARTADO):
			with self.assertRaises(ErrorTransicionDTE):
				validar_marca_devolucion_venta(
					tipo_dte="05",
					lleva_inventario=True,
					estado_dte=estado_bloqueado,
					roles_usuario=("Accounts Manager",),
				)

	def test_marcar_devolucion_en_periodo_no_editable_rechaza(self):
		"""Mutación que detecta: permitir marcar devolución con período «Declarado» o «Cerrado»."""
		for estado_per in ("Declarado", "Cerrado"):
			with self.assertRaises(ErrorTransicionDTE):
				validar_marca_devolucion_venta(
					tipo_dte="05",
					lleva_inventario=True,
					estado_dte=ESTADO_RECIBIDO,
					roles_usuario=("Accounts Manager",),
					periodo_actual="PER-1",
					estado_periodo_actual=estado_per,
				)


class TestServicioVentaInventarioMock(unittest.TestCase):
	def test_servicio_salida_llama_get_incoming_rate_con_qty_negativa_y_get_previous_sle(self):
		"""Mutación que detecta: pasar ``qty`` positiva a ``_get_incoming_rate``, no normalizar ``posting_time`` o no usar ``get_previous_sle``."""
		doc = _FakeDoc(
			name="DTEV-0001",
			company="Carnitas",
			tipo_dte="03",
			estado=ESTADO_RECIBIDO,
			periodo="PER-2026-09",
			fecha_emision="2026-09-10",
			hora_emision=timedelta(hours=8, minutes=30),
			factura_venta=None,
			items=[
				_FakeDoc(num_item=1, tipo_item=1, codigo="001", cantidad=3, uni_medida=59),
			],
		)

		def _fake_get_value(doctype, name, fields=None, as_dict=False):
			if doctype == "KontaFlow Periodo":
				return SimpleNamespace(anio=2026, mes=9)
			return None

		def _fake_get_all(doctype, filters=None, fields=None, limit_page_length=0):
			if doctype == "KontaFlow Catalogo Hacienda":
				return [{"codigo": "59", "descripcion": "Unidad"}]
			if doctype == "Item":
				return [_producto_valido("CAR-001")]
			return []

		with (
			patch.object(servicio_venta.frappe, "db", SimpleNamespace(get_value=_fake_get_value)),
			patch.object(servicio_venta.frappe, "get_all", side_effect=_fake_get_all),
			patch.object(
				servicio_venta,
				"get_previous_sle",
				return_value={"qty_after_transaction": 10},
			) as mock_sle,
			patch.object(
				servicio_venta,
				"_get_incoming_rate",
				return_value=7.0,
			) as mock_rate,
		):
			resultado = servicio_venta._evaluar_inventario_dte_venta(
				doc,
				abbr="CAR",
				almacen_ventas="Productos terminados - CAR",
				metodo_valuacion_empresa="FIFO",
			)

		self.assertEqual(resultado["costo_total"], D("21.00"))
		self.assertEqual(resultado["problemas"], [])

		mock_sle.assert_called_once_with(
			{
				"item_code": "CAR-001",
				"warehouse": "Productos terminados - CAR",
				"posting_date": "2026-09-10",
				"posting_time": "08:30:00",
			}
		)
		mock_rate.assert_called_once_with(
			{
				"item_code": "CAR-001",
				"warehouse": "Productos terminados - CAR",
				"posting_date": "2026-09-10",
				"posting_time": "08:30:00",
				"qty": -3.0,
				"company": "Carnitas",
				"voucher_type": "Sales Invoice",
			},
			raise_error_if_no_rate=False,
		)

	def test_servicio_05_con_devolucion_no_llama_get_incoming_rate_ni_get_previous_sle(self):
		"""Mutación que detecta: llamar a ``_get_incoming_rate`` o ``get_previous_sle`` en una 05 con devolución."""
		doc = _FakeDoc(
			name="DTEV-NC-1",
			company="Carnitas",
			tipo_dte="05",
			estado=ESTADO_RECIBIDO,
			periodo="PER-2026-09",
			fecha_emision="2026-09-12",
			hora_emision="10:15:00",
			factura_venta=None,
			devolucion_producto=1,
			items=[
				_FakeDoc(num_item=1, tipo_item=1, codigo="001", cantidad=2, uni_medida=59),
			],
			documentos_relacionados=[
				_FakeDoc(
					tipo_documento="03",
					tipo_generacion=2,
					numero_documento=CODIGO_ORIGINAL_DEMO,
				)
			],
		)

		def _fake_get_value(doctype, filters, fields=None, as_dict=False):
			if doctype == "KontaFlow DTE Venta":
				return {
					"name": "DTEV-ORIG-1",
					"tipo_dte": "03",
					"codigo_generacion": CODIGO_ORIGINAL_DEMO,
					"estado": ESTADO_CONTABILIZADO,
					"factura_venta": "SINV-ORIG-1",
				}
			if doctype == "Sales Invoice":
				return {
					"docstatus": 1,
					"customer": "Cliente Prueba",
					"posting_date": "2026-09-10",
					"posting_time": "10:00:00",
					"outstanding_amount": 100.0,
					"update_stock": 1,
					"is_return": 0,
				}
			return None

		def _fake_get_all(doctype, filters=None, fields=None, pluck=None, limit_page_length=0):
			if doctype == "KontaFlow Catalogo Hacienda":
				return [{"codigo": "59", "descripcion": "Unidad"}]
			if doctype == "Item":
				return [_producto_valido("CAR-001")]
			if doctype == "Stock Ledger Entry":
				return [{"item_code": "CAR-001", "actual_qty": -3, "stock_value_difference": -21}]
			if doctype == "Sales Invoice":
				return []
			return []

		with (
			patch.object(servicio_venta.frappe, "db", SimpleNamespace(get_value=_fake_get_value)),
			patch.object(servicio_venta.frappe, "get_all", side_effect=_fake_get_all),
			patch.object(servicio_venta, "get_previous_sle") as mock_sle,
			patch.object(servicio_venta, "_get_incoming_rate") as mock_rate,
		):
			resultado = servicio_venta._evaluar_inventario_dte_venta(
				doc,
				abbr="CAR",
				almacen_ventas="Productos terminados - CAR",
				metodo_valuacion_empresa="FIFO",
			)

		mock_sle.assert_not_called()
		mock_rate.assert_not_called()
		self.assertEqual(resultado["problemas"], [])
		self.assertEqual(resultado["costo_total"], D("14.00"))

	def test_servicio_05_descuenta_otras_nc_contabilizadas_contra_misma_venta_original(self):
		"""Mutación que detecta: no consultar otras ``Sales Invoice`` con ``return_against`` y ``docstatus=1`` en ``_cargar_venta_original_para_devolucion``."""
		doc = _FakeDoc(
			name="DTEV-NC-2",
			company="Carnitas",
			tipo_dte="05",
			estado=ESTADO_RECIBIDO,
			periodo="PER-2026-09",
			fecha_emision="2026-09-13",
			hora_emision="11:00:00",
			factura_venta=None,
			devolucion_producto=1,
			items=[
				_FakeDoc(num_item=1, tipo_item=1, codigo="001", cantidad=2, uni_medida=59),
			],
			documentos_relacionados=[
				_FakeDoc(
					tipo_documento="03",
					tipo_generacion=2,
					numero_documento=CODIGO_ORIGINAL_DEMO,
				)
			],
		)

		def _fake_get_value(doctype, filters, fields=None, as_dict=False):
			if doctype == "KontaFlow DTE Venta":
				return {
					"name": "DTEV-ORIG-1",
					"tipo_dte": "03",
					"codigo_generacion": CODIGO_ORIGINAL_DEMO,
					"estado": ESTADO_CONTABILIZADO,
					"factura_venta": "SINV-ORIG-1",
				}
			if doctype == "Sales Invoice":
				return {
					"docstatus": 1,
					"customer": "Cliente Prueba",
					"posting_date": "2026-09-10",
					"posting_time": "10:00:00",
					"outstanding_amount": 100.0,
					"update_stock": 1,
					"is_return": 0,
				}
			return None

		def _fake_get_all(doctype, filters=None, fields=None, pluck=None, limit_page_length=0):
			if doctype == "KontaFlow Catalogo Hacienda":
				return [{"codigo": "59", "descripcion": "Unidad"}]
			if doctype == "Item":
				return [_producto_valido("CAR-001")]
			if doctype == "Stock Ledger Entry":
				return [{"item_code": "CAR-001", "actual_qty": -3, "stock_value_difference": -21}]
			if doctype == "Sales Invoice":
				self.assertEqual(filters["return_against"], "SINV-ORIG-1")
				self.assertEqual(filters["docstatus"], 1)
				return ["SINV-NC-1"]
			if doctype == "Sales Invoice Item":
				return [{"item_code": "CAR-001", "qty": -2}]
			return []

		with (
			patch.object(servicio_venta.frappe, "db", SimpleNamespace(get_value=_fake_get_value)),
			patch.object(servicio_venta.frappe, "get_all", side_effect=_fake_get_all),
		):
			resultado = servicio_venta._evaluar_inventario_dte_venta(
				doc,
				abbr="CAR",
				almacen_ventas="Productos terminados - CAR",
				metodo_valuacion_empresa="FIFO",
			)

		self.assertEqual(len(resultado["problemas"]), 1)
		self.assertIn("saldo pendiente", resultado["problemas"][0])
		self.assertIn("ya se devolvieron 2", resultado["problemas"][0])

	def test_servicio_05_moving_average_llama_get_incoming_rate_y_usa_respaldo_si_da_cero(self):
		"""Mutación que detecta: no usar ``_get_incoming_rate`` en Moving Average para la 05 o no caer al costo original si devuelve 0."""
		doc = _FakeDoc(
			name="DTEV-NC-MA",
			company="Carnitas",
			tipo_dte="05",
			estado=ESTADO_RECIBIDO,
			periodo="PER-2026-09",
			fecha_emision="2026-09-12",
			hora_emision="10:15:00",
			factura_venta=None,
			devolucion_producto=1,
			items=[
				_FakeDoc(
					num_item=1,
					tipo_item=1,
					codigo="001",
					cantidad=2,
					uni_medida=59,
					venta_gravada=20,
					venta_exenta=0,
					venta_no_suj=0,
				),
			],
			documentos_relacionados=[
				_FakeDoc(
					tipo_documento="03",
					tipo_generacion=2,
					numero_documento=CODIGO_ORIGINAL_DEMO,
				)
			],
		)

		def _fake_get_value(doctype, filters, fields=None, as_dict=False):
			if doctype == "KontaFlow DTE Venta":
				return {
					"name": "DTEV-ORIG-1",
					"tipo_dte": "03",
					"codigo_generacion": CODIGO_ORIGINAL_DEMO,
					"estado": ESTADO_CONTABILIZADO,
					"factura_venta": "SINV-ORIG-1",
				}
			if doctype == "Sales Invoice":
				return {
					"docstatus": 1,
					"customer": "Cliente Prueba",
					"posting_date": "2026-09-10",
					"posting_time": "10:00:00",
					"outstanding_amount": 100.0,
					"update_stock": 1,
					"is_return": 0,
				}
			if doctype == "KontaFlow Periodo":
				return SimpleNamespace(anio=2026, mes=9)
			return None

		def _fake_get_all(doctype, filters=None, fields=None, pluck=None, limit_page_length=0):
			if doctype == "KontaFlow Catalogo Hacienda":
				return [{"codigo": "59", "descripcion": "Unidad"}]
			if doctype == "Item":
				return [_producto_valido("CAR-001")]
			if doctype == "Stock Ledger Entry":
				return [{"item_code": "CAR-001", "actual_qty": -3, "stock_value_difference": -21}]
			if doctype == "Sales Invoice Item":
				return [{"name": "SII-1", "idx": 1, "item_code": "CAR-001", "qty": 3, "rate": 10.0}]
			return []

		with (
			patch.object(servicio_venta.frappe, "db", SimpleNamespace(get_value=_fake_get_value)),
			patch.object(servicio_venta.frappe, "get_all", side_effect=_fake_get_all),
			patch.object(servicio_venta, "_get_incoming_rate", return_value=9.0) as mock_rate,
			patch.object(servicio_venta, "precision_y_redondeo_factura_venta", return_value=(2, None)),
		):
			res_ma = servicio_venta._evaluar_inventario_dte_venta(
				doc,
				abbr="CAR",
				almacen_ventas="Productos terminados - CAR",
				metodo_valuacion_empresa="Moving Average",
				base_ventas=D("20.00"),
			)

		mock_rate.assert_called_once_with(
			{
				"item_code": "CAR-001",
				"warehouse": "Productos terminados - CAR",
				"posting_date": "2026-09-12",
				"posting_time": "10:15:00",
				"qty": -2.0,
				"company": "Carnitas",
				"voucher_type": "Sales Invoice",
			},
			raise_error_if_no_rate=False,
			fallbacks=True,
		)
		self.assertEqual(res_ma["problemas"], [])
		self.assertEqual(res_ma["costo_total"], D("18.00"))

		# Si _get_incoming_rate devuelve 0, respalda con el costo de los SLE originales ($7 * 2 = $14).
		with (
			patch.object(servicio_venta.frappe, "db", SimpleNamespace(get_value=_fake_get_value)),
			patch.object(servicio_venta.frappe, "get_all", side_effect=_fake_get_all),
			patch.object(servicio_venta, "_get_incoming_rate", return_value=0.0),
			patch.object(servicio_venta, "precision_y_redondeo_factura_venta", return_value=(2, None)),
		):
			res_fallback = servicio_venta._evaluar_inventario_dte_venta(
				doc,
				abbr="CAR",
				almacen_ventas="Productos terminados - CAR",
				metodo_valuacion_empresa="Moving Average",
				base_ventas=D("20.00"),
			)
		self.assertEqual(res_fallback["problemas"], [])
		self.assertEqual(res_fallback["costo_total"], D("14.00"))

	def test_servicio_05_vista_previa_pasa_precision_rounding_asignaciones_y_lee_voucher_detail_no(self):
		"""Mutación que detecta: omitir ``voucher_detail_no`` en SLE o no pasar ``precision_importe``, ``rounding_method`` y ``asignaciones_original`` al reparto de la vista previa."""
		doc = _FakeDoc(
			name="DTEV-NC-PREV",
			company="Carnitas",
			tipo_dte="05",
			estado=ESTADO_RECIBIDO,
			periodo="PER-2026-09",
			fecha_emision="2026-09-12",
			hora_emision="10:15:00",
			factura_venta=None,
			devolucion_producto=1,
			items=[
				_FakeDoc(
					num_item=1,
					tipo_item=1,
					codigo="001",
					cantidad=1,
					uni_medida=59,
					venta_gravada=0.05,
					venta_exenta=0,
					venta_no_suj=0,
				),
			],
			documentos_relacionados=[
				_FakeDoc(
					tipo_documento="03",
					tipo_generacion=2,
					numero_documento=CODIGO_ORIGINAL_DEMO,
				)
			],
		)
		sle_fields_leidos: list[str] = []

		def _fake_get_value(doctype, filters, fields=None, as_dict=False):
			if doctype == "KontaFlow DTE Venta":
				return {
					"name": "DTEV-ORIG-PREV",
					"tipo_dte": "03",
					"codigo_generacion": CODIGO_ORIGINAL_DEMO,
					"estado": ESTADO_CONTABILIZADO,
					"factura_venta": "SINV-ORIG-PREV",
				}
			if doctype == "Sales Invoice":
				return {
					"docstatus": 1,
					"customer": "Cliente Prueba",
					"posting_date": "2026-09-10",
					"posting_time": "10:00:00",
					"outstanding_amount": 100.0,
					"update_stock": 1,
					"is_return": 0,
				}
			return None

		def _fake_get_all(doctype, filters=None, fields=None, pluck=None, limit_page_length=0):
			if doctype == "KontaFlow Catalogo Hacienda":
				return [{"codigo": "59", "descripcion": "Unidad"}]
			if doctype == "Item":
				return [_producto_valido("CAR-001")]
			if doctype == "Stock Ledger Entry":
				sle_fields_leidos.extend(fields or [])
				return [
					{
						"item_code": "CAR-001",
						"actual_qty": -0.5,
						"stock_value_difference": -2.0,
						"voucher_detail_no": "SII-1",
					},
					{
						"item_code": "CAR-001",
						"actual_qty": -0.5,
						"stock_value_difference": -3.0,
						"voucher_detail_no": "SII-2",
					},
				]
			if doctype == "Sales Invoice Item":
				return [
					{"name": "SII-1", "idx": 1, "item_code": "CAR-001", "qty": 0.5, "rate": 0.04},
					{"name": "SII-2", "idx": 2, "item_code": "CAR-001", "qty": 0.5, "rate": 0.04},
				]
			return []

		with (
			patch.object(servicio_venta.frappe, "db", SimpleNamespace(get_value=_fake_get_value)),
			patch.object(servicio_venta.frappe, "get_all", side_effect=_fake_get_all),
			patch.object(
				servicio_venta,
				"precision_y_redondeo_factura_venta",
				return_value=(2, "Commercial Rounding"),
			) as mock_prec,
		):
			resultado = servicio_venta._evaluar_inventario_dte_venta(
				doc,
				abbr="CAR",
				almacen_ventas="Productos terminados - CAR",
				metodo_valuacion_empresa="FIFO",
				base_ventas=D("0.05"),
				moneda="USD",
			)

		mock_prec.assert_called_once_with("USD")
		self.assertIn("voucher_detail_no", sle_fields_leidos)
		# Con Commercial Rounding y las dos asignaciones de 0.5, el rate baja de 0.05 a 0.04
		# (igual que la factura real) y no dispara un falso rechazo contra rate_original=0.04.
		self.assertEqual(resultado["problemas"], [])
		self.assertEqual(resultado["costo_total"], D("5.00"))
