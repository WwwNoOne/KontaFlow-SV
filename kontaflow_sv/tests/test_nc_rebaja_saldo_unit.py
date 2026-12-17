"""Pruebas unitarias puras (sin MariaDB) para rebaja de saldo en notas de crédito de venta (KF-M5)."""

from __future__ import annotations

import unittest
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from kontaflow_sv.bandeja.reglas import ESTADO_APROBADO, ESTADO_CONTABILIZADO, ESTADO_RECIBIDO
from kontaflow_sv.factura_venta import servicio as factura_servicio
from kontaflow_sv.factura_venta.reglas import (
	mapear_partida_a_factura_venta,
	motivo_no_elegible_venta,
	validar_return_against_factura_venta,
)
from kontaflow_sv.partida.reglas import ESTADO_CUADRADA, ESTADO_INCOMPLETA
from kontaflow_sv.partida.venta import (
	construir_partida_venta,
	evaluar_devolucion_inventario,
	evaluar_venta_original_nota_credito,
	resolver_codigo_venta_original,
)

D = Decimal

CODIGO_ORIG = "11111111-1111-4111-8111-111111111111"

REL_OK = [
	{
		"tipo_documento": "03",
		"tipo_generacion": 2,
		"numero_documento": CODIGO_ORIG,
	}
]

CUENTAS_BASE = {
	"clientes": "1103 - Clientes - EP",
	"ventas": "4101 - Ventas - EP",
	"iva_debito_consumidor": "2106 - IVA Consumidor - EP",
	"iva_debito_contribuyentes": "2106 - IVA Contribuyentes - EP",
	"iva_percibido_por_pagar": "2106 - IVA Percibido - EP",
	"iva_retenido": "1105 - IVA Retenido - EP",
	"renta_retenida_a_favor": "1105 - Renta Retenida - EP",
	"tributos_especiales_por_pagar": "2106 - Tributos Especiales - EP",
	"costo_venta": "5101 - Costo de venta - EP",
	"inventario": "1104 - Inventario - EP",
}

IMPORTES_NC = {
	"sub_total": D("10.00"),
	"iva": D("1.30"),
	"monto_total_operacion": D("11.30"),
	"total_pagar": D("11.30"),
}

ITEM_NC_PROD = [{"num_item": 1, "tipo_item": 1, "codigo": "001", "cantidad": D("1"), "uni_medida": 59}]

PRODUCTO_001 = {
	"name": "EP-001",
	"item_name": "Lomo de res",
	"stock_uom": "Nos",
	"disabled": 0,
	"is_stock_item": 1,
	"has_serial_no": 0,
	"has_batch_no": 0,
	"valuation_method": "",
}


def _venta_original_valida(**overrides):
	base = {
		"name": "DTEV-ORIG-001",
		"numero_control": "DTE-03-M001P001-000000000000001",
		"tipo_dte": "03",
		"codigo_generacion": CODIGO_ORIG,
		"estado": ESTADO_CONTABILIZADO,
		"factura_venta": "ACC-SINV-2026-00001",
		"factura_docstatus": 1,
		"factura_customer": "Cliente Uno",
		"factura_posting_date": date(2026, 9, 10),
		"factura_posting_time": timedelta(hours=10, minutes=0),
		"factura_outstanding_amount": D("113.00"),
		"factura_update_stock": 1,
		"factura_is_return": 0,
	}
	base.update(overrides)
	return base


class TestResolucionVentaOriginalNotaCredito(unittest.TestCase):
	def test_mensajes_neutros_en_resolver_codigo_venta_original(self):
		"""Mutación que detecta: dejar 'con devolución' en los mensajes de ``resolver_codigo_venta_original``."""
		codigo_sin, err_sin = resolver_codigo_venta_original([])
		self.assertIsNone(codigo_sin)
		self.assertEqual(err_sin, "La nota de crédito no tiene un documento relacionado electrónico.")

		codigo_var, err_var = resolver_codigo_venta_original(
			[
				{"tipo_generacion": 2, "numero_documento": "UUID-1"},
				{"tipo_generacion": 2, "numero_documento": "UUID-2"},
			]
		)
		self.assertIsNone(codigo_var)
		self.assertEqual(
			err_var,
			"La nota de crédito tiene varios documentos relacionados electrónicos; solo se admite uno.",
		)

		codigo_vacio, err_vacio = resolver_codigo_venta_original(
			[{"tipo_generacion": 2, "numero_documento": "  "}]
		)
		self.assertIsNone(codigo_vacio)
		self.assertIn("código de generación", err_vacio)

	def test_caso_a_sin_devolucion_rebaja_saldo_y_agrega_info(self):
		"""Mutación que detecta: no devolver ``factura_venta_original`` o poner ``update_outstanding_for_self=1`` en Caso A sin devolución."""
		res = evaluar_venta_original_nota_credito(
			documentos_relacionados=REL_OK,
			venta_original=_venta_original_valida(factura_update_stock=0),
			company="Empresa Prueba",
			cliente_nota="Cliente Uno",
			fecha_hora_nota=("2026-09-10", "11:00:00"),
			total_nota=D("11.30"),
			con_devolucion_inventario=False,
		)
		self.assertEqual(res["caso"], "A")
		self.assertEqual(res["factura_venta_original"], "ACC-SINV-2026-00001")
		self.assertEqual(res["update_outstanding_for_self"], 0)
		self.assertEqual(res["problemas"], [])
		self.assertEqual(res["avisos"], [])
		self.assertEqual(
			res["info"],
			["Rebaja el saldo de la venta DTE-03-M001P001-000000000000001 (factura ACC-SINV-2026-00001)."],
		)

		partida = construir_partida_venta("05", IMPORTES_NC, (), CUENTAS_BASE, venta_original_nc=res)
		self.assertEqual(partida["estado"], ESTADO_CUADRADA)
		self.assertEqual(partida["factura_venta_original"], "ACC-SINV-2026-00001")
		self.assertEqual(partida["update_outstanding_for_self"], 0)
		self.assertEqual(partida["info"], res["info"])

	def test_caso_b_original_no_contabilizada_o_factura_no_validada_deja_incompleta(self):
		"""Mutación que detecta: aceptar en Caso B una venta original no contabilizada o con factura en borrador."""
		for con_dev in (False, True):
			for kwargs, etiqueta in (
				({"estado": ESTADO_RECIBIDO, "factura_venta": None, "factura_docstatus": None}, "recibido"),
				({"estado": ESTADO_APROBADO, "factura_docstatus": 0}, "borrador"),
				({"estado": ESTADO_CONTABILIZADO, "factura_docstatus": 0}, "docstatus_0"),
			):
				with self.subTest(con_dev=con_dev, caso=etiqueta):
					res = evaluar_venta_original_nota_credito(
						documentos_relacionados=REL_OK,
						venta_original=_venta_original_valida(**kwargs),
						company="Empresa Prueba",
						cliente_nota="Cliente Uno",
						fecha_hora_nota=("2026-09-10", "11:00:00"),
						total_nota=D("11.30"),
						con_devolucion_inventario=con_dev,
					)
					self.assertEqual(res["caso"], "B")
					self.assertIsNone(res["factura_venta_original"])
					self.assertEqual(
						res["problemas"],
						["Contabilice primero la venta original DTE-03-M001P001-000000000000001."],
					)
					partida = construir_partida_venta(
						"05", IMPORTES_NC, (), CUENTAS_BASE, venta_original_nc=res
					)
					self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)

	def test_caso_c_cliente_distinto_deja_incompleta_con_y_sin_devolucion(self):
		"""Mutación que detecta: aceptar una 05 cuyo cliente difiere del cliente de la factura original."""
		for con_dev in (False, True):
			with self.subTest(con_dev=con_dev):
				res = evaluar_venta_original_nota_credito(
					documentos_relacionados=REL_OK,
					venta_original=_venta_original_valida(factura_customer="Cliente Original"),
					company="Empresa Prueba",
					cliente_nota="Cliente Otro",
					fecha_hora_nota=("2026-09-10", "11:00:00"),
					total_nota=D("11.30"),
					con_devolucion_inventario=con_dev,
				)
				self.assertEqual(res["caso"], "C")
				self.assertIsNone(res["factura_venta_original"])
				self.assertEqual(
					res["problemas"],
					[
						"El cliente de la nota de crédito (Cliente Otro) no es el de la venta original (Cliente Original)."
					],
				)
				partida = construir_partida_venta("05", IMPORTES_NC, (), CUENTAS_BASE, venta_original_nc=res)
				self.assertEqual(partida["estado"], ESTADO_INCOMPLETA)

	def test_caso_d_fecha_hora_anterior_deja_incompleta_y_misma_hora_se_admite(self):
		"""Mutación que detecta: permitir una 05 con fecha/hora anteriores a la original o rechazar la misma fecha/hora."""
		for con_dev in (False, True):
			with self.subTest(con_dev=con_dev):
				res_antes = evaluar_venta_original_nota_credito(
					documentos_relacionados=REL_OK,
					venta_original=_venta_original_valida(
						factura_posting_date="2026-09-10",
						factura_posting_time=timedelta(hours=14, minutes=30),
					),
					company="Empresa Prueba",
					cliente_nota="Cliente Uno",
					fecha_hora_nota=("2026-09-10", "10:00:00"),
					total_nota=D("11.30"),
					con_devolucion_inventario=con_dev,
				)
				self.assertEqual(res_antes["caso"], "D")
				self.assertIsNone(res_antes["factura_venta_original"])
				self.assertEqual(
					res_antes["problemas"],
					["La nota de crédito es anterior a su venta original (2026-09-10 14:30:00)."],
				)

				res_igual = evaluar_venta_original_nota_credito(
					documentos_relacionados=REL_OK,
					venta_original=_venta_original_valida(
						factura_posting_date="2026-09-10",
						factura_posting_time="14:30:00",
					),
					company="Empresa Prueba",
					cliente_nota="Cliente Uno",
					fecha_hora_nota=("2026-09-10", "14:30:00"),
					total_nota=D("11.30"),
					con_devolucion_inventario=con_dev,
				)
				self.assertEqual(res_igual["caso"], "A")
				self.assertEqual(res_igual["problemas"], [])

	def test_caso_e_sin_devolucion_deja_partida_completa_con_aviso_y_con_devolucion_incompleta(self):
		"""Mutación que detecta: tratar el Caso E como incompleto sin devolución o como completo con devolución."""
		escenarios = (
			("sin_relacionado", [], None),
			(
				"varios_relacionados",
				[
					{"tipo_generacion": 2, "numero_documento": "UUID-1"},
					{"tipo_generacion": 2, "numero_documento": "UUID-2"},
				],
				None,
			),
			("no_en_kontaflow", REL_OK, None),
		)
		for nombre, rels, orig in escenarios:
			with self.subTest(escenario=nombre):
				res_sin = evaluar_venta_original_nota_credito(
					documentos_relacionados=rels,
					venta_original=orig,
					company="Empresa Prueba",
					cliente_nota="Cliente Uno",
					fecha_hora_nota=("2026-09-10", "11:00:00"),
					total_nota=D("11.30"),
					con_devolucion_inventario=False,
				)
				self.assertEqual(res_sin["caso"], "E")
				self.assertIsNone(res_sin["factura_venta_original"])
				self.assertEqual(res_sin["problemas"], [])
				self.assertEqual(len(res_sin["avisos"]), 1)
				self.assertIn(
					"Esta nota de crédito no rebaja el saldo de ninguna venta:", res_sin["avisos"][0]
				)
				self.assertIn("Quedará como saldo a favor del cliente.", res_sin["avisos"][0])

				partida_sin = construir_partida_venta(
					"05", IMPORTES_NC, (), CUENTAS_BASE, venta_original_nc=res_sin
				)
				self.assertEqual(partida_sin["estado"], ESTADO_CUADRADA)
				self.assertIsNone(partida_sin["factura_venta_original"])
				self.assertEqual(partida_sin["avisos"], res_sin["avisos"])
				# Revisión por excepción (13.1b): el lote omite el DTE con su aviso; se aprueba uno por uno.
				self.assertEqual(
					motivo_no_elegible_venta(estado=ESTADO_RECIBIDO, partida=partida_sin),
					" ".join(res_sin["avisos"]),
				)

				res_con = evaluar_venta_original_nota_credito(
					documentos_relacionados=rels,
					venta_original=orig,
					company="Empresa Prueba",
					cliente_nota="Cliente Uno",
					fecha_hora_nota=("2026-09-10", "11:00:00"),
					total_nota=D("11.30"),
					con_devolucion_inventario=True,
				)
				self.assertEqual(res_con["caso"], "E")
				self.assertIsNone(res_con["factura_venta_original"])
				self.assertEqual(len(res_con["problemas"]), 1)
				self.assertEqual(res_con["avisos"], [])

	def test_saldo_pendiente_insuficiente_sin_y_con_inventario(self):
		"""Mutación que detecta: no quitar ``return_against`` sin inventario o no marcar ``update_outstanding_for_self=1`` con inventario en §3."""
		orig_saldo_bajo = _venta_original_valida(factura_outstanding_amount=D("5.00"))

		# Sin inventario: sin return_against y con aviso
		res_sin = evaluar_venta_original_nota_credito(
			documentos_relacionados=REL_OK,
			venta_original=orig_saldo_bajo,
			company="Empresa Prueba",
			cliente_nota="Cliente Uno",
			fecha_hora_nota=("2026-09-10", "11:00:00"),
			total_nota=D("11.30"),
			con_devolucion_inventario=False,
		)
		self.assertEqual(res_sin["caso"], "A_SALDO_INSUFICIENTE")
		self.assertIsNone(res_sin["factura_venta_original"])
		self.assertEqual(res_sin["update_outstanding_for_self"], 1)
		self.assertEqual(res_sin["problemas"], [])
		self.assertEqual(res_sin["info"], [])
		self.assertEqual(
			res_sin["avisos"],
			[
				"La venta original DTE-03-M001P001-000000000000001 tiene un saldo pendiente de $5.00, "
				"menor que la nota ($11.30). La nota quedará como saldo a favor del cliente."
			],
		)

		# Con devolución e inventario: mantiene return_against pero con update_outstanding_for_self=1 y el mismo aviso
		inv_con = evaluar_devolucion_inventario(
			ITEM_NC_PROD,
			abbr="EP",
			company="Empresa Prueba",
			almacen_ventas="Productos terminados - EP",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=REL_OK,
			venta_original=orig_saldo_bajo,
			sles_venta_original=[{"item_code": "EP-001", "actual_qty": -3, "stock_value_difference": -21}],
			productos_info={"EP-001": PRODUCTO_001},
			cliente_nota="Cliente Uno",
			fecha_hora_nota=("2026-09-10", "11:00:00"),
			total_nota=D("11.30"),
		)
		self.assertEqual(inv_con["problemas"], [])
		self.assertEqual(inv_con["factura_venta_original"], "ACC-SINV-2026-00001")
		self.assertEqual(inv_con["update_outstanding_for_self"], 1)
		self.assertEqual(inv_con["avisos"], res_sin["avisos"])
		self.assertEqual(inv_con["info"], [])

		partida_con = construir_partida_venta("05", IMPORTES_NC, (), CUENTAS_BASE, inventario=inv_con)
		self.assertEqual(partida_con["estado"], ESTADO_CUADRADA)
		self.assertEqual(partida_con["factura_venta_original"], "ACC-SINV-2026-00001")
		self.assertEqual(partida_con["update_outstanding_for_self"], 1)
		self.assertEqual(partida_con["avisos"], res_sin["avisos"])


class TestMapeoYControlReturnAgainstVenta(unittest.TestCase):
	def test_mapeo_caso_a_sin_inventario_pone_return_against_y_update_outstanding_for_self_0(self):
		"""Mutación que detecta: omitir ``return_against`` o dejar ``update_outstanding_for_self=1`` en el mapeo del Caso A sin inventario."""
		eval_a = evaluar_venta_original_nota_credito(
			documentos_relacionados=REL_OK,
			venta_original=_venta_original_valida(factura_update_stock=0),
			company="Empresa Prueba",
			cliente_nota="Cliente Uno",
			fecha_hora_nota=("2026-09-10", "11:00:00"),
			total_nota=D("11.30"),
			con_devolucion_inventario=False,
		)
		partida = construir_partida_venta("05", IMPORTES_NC, (), CUENTAS_BASE, venta_original_nc=eval_a)
		mapeo = mapear_partida_a_factura_venta(partida, "05", "DTE-05-001")

		self.assertEqual(mapeo["is_return"], 1)
		self.assertEqual(mapeo["update_stock"], 0)
		self.assertEqual(mapeo["return_against"], "ACC-SINV-2026-00001")
		self.assertEqual(mapeo["update_outstanding_for_self"], 0)

	def test_mapeo_caso_e_y_saldo_insuficiente_sin_inventario_no_ponen_return_against(self):
		"""Mutación que detecta: poner ``return_against`` cuando no corresponde (Caso E o §3 sin inventario)."""
		eval_e = evaluar_venta_original_nota_credito(
			documentos_relacionados=REL_OK,
			venta_original=None,
			company="Empresa Prueba",
			con_devolucion_inventario=False,
		)
		partida_e = construir_partida_venta("05", IMPORTES_NC, (), CUENTAS_BASE, venta_original_nc=eval_e)
		mapeo_e = mapear_partida_a_factura_venta(partida_e, "05", "DTE-05-002")
		self.assertNotIn("return_against", mapeo_e)
		self.assertNotIn("update_outstanding_for_self", mapeo_e)

		eval_s3 = evaluar_venta_original_nota_credito(
			documentos_relacionados=REL_OK,
			venta_original=_venta_original_valida(factura_outstanding_amount=D("5.00")),
			company="Empresa Prueba",
			cliente_nota="Cliente Uno",
			fecha_hora_nota=("2026-09-10", "11:00:00"),
			total_nota=D("11.30"),
			con_devolucion_inventario=False,
		)
		partida_s3 = construir_partida_venta("05", IMPORTES_NC, (), CUENTAS_BASE, venta_original_nc=eval_s3)
		mapeo_s3 = mapear_partida_a_factura_venta(partida_s3, "05", "DTE-05-003")
		self.assertNotIn("return_against", mapeo_s3)

	def test_mapeo_saldo_insuficiente_con_inventario_pone_return_against_y_uofs_1(self):
		"""Mutación que detecta: no propagar ``update_outstanding_for_self=1`` al mapeo en §3 con inventario."""
		inv_con = evaluar_devolucion_inventario(
			ITEM_NC_PROD,
			abbr="EP",
			company="Empresa Prueba",
			almacen_ventas="Productos terminados - EP",
			metodo_valuacion_empresa="FIFO",
			documentos_relacionados=REL_OK,
			venta_original=_venta_original_valida(factura_outstanding_amount=D("5.00")),
			sles_venta_original=[{"item_code": "EP-001", "actual_qty": -3, "stock_value_difference": -21}],
			productos_info={"EP-001": PRODUCTO_001},
			cliente_nota="Cliente Uno",
			fecha_hora_nota=("2026-09-10", "11:00:00"),
			total_nota=D("11.30"),
		)
		partida = construir_partida_venta("05", IMPORTES_NC, (), CUENTAS_BASE, inventario=inv_con)
		mapeo = mapear_partida_a_factura_venta(
			partida,
			"05",
			"DTE-05-004",
			items_dte=[
				{
					"num_item": 1,
					"tipo_item": 1,
					"codigo": "001",
					"descripcion": "Lomo de res",
					"cantidad": D("1"),
					"venta_gravada": D("10.00"),
					"venta_exenta": D("0"),
					"venta_no_suj": D("0"),
				}
			],
			almacen_ventas="Productos terminados - EP",
		)
		self.assertEqual(mapeo["return_against"], "ACC-SINV-2026-00001")
		self.assertEqual(mapeo["update_outstanding_for_self"], 1)

	def test_control_rechaza_return_against_alterado_quitado_anadido_y_marca_incorrecta(self):
		"""Mutación que detecta: no validar ``return_against`` ni ``update_outstanding_for_self`` en el control previo."""
		# Caso A correcto
		self.assertEqual(
			validar_return_against_factura_venta(
				{"return_against": "SINV-ORIG-1", "update_outstanding_for_self": 0},
				return_against_esperado="SINV-ORIG-1",
				update_outstanding_for_self_esperado=0,
			),
			[],
		)
		# Alterado
		probs_alt = validar_return_against_factura_venta(
			{"return_against": "SINV-OTRA", "update_outstanding_for_self": 0},
			return_against_esperado="SINV-ORIG-1",
			update_outstanding_for_self_esperado=0,
		)
		self.assertEqual(len(probs_alt), 1)
		self.assertIn("SINV-ORIG-1", probs_alt[0])

		# Quitado
		probs_quit = validar_return_against_factura_venta(
			{"return_against": "", "update_outstanding_for_self": 0},
			return_against_esperado="SINV-ORIG-1",
			update_outstanding_for_self_esperado=0,
		)
		self.assertEqual(len(probs_quit), 1)
		self.assertIn("ninguna", probs_quit[0])

		# Añadido cuando se esperaba vacío
		probs_ana = validar_return_against_factura_venta(
			{"return_against": "SINV-MANUAL", "update_outstanding_for_self": 0},
			return_against_esperado=None,
			update_outstanding_for_self_esperado=0,
		)
		self.assertEqual(len(probs_ana), 1)
		self.assertIn("no debe referenciar", probs_ana[0])

		# Marca a 1 en Caso A (se esperaba 0)
		probs_uofs_1 = validar_return_against_factura_venta(
			{"return_against": "SINV-ORIG-1", "update_outstanding_for_self": 1},
			return_against_esperado="SINV-ORIG-1",
			update_outstanding_for_self_esperado=0,
		)
		self.assertEqual(len(probs_uofs_1), 1)
		self.assertIn("desmarcada", probs_uofs_1[0])

		# Marca a 0 en §3 con inventario (se esperaba 1)
		probs_uofs_0 = validar_return_against_factura_venta(
			{"return_against": "SINV-ORIG-1", "update_outstanding_for_self": 0},
			return_against_esperado="SINV-ORIG-1",
			update_outstanding_for_self_esperado=1,
		)
		self.assertEqual(len(probs_uofs_0), 1)
		self.assertIn("debe estar marcada", probs_uofs_0[0])

	def test_crear_factura_venta_pasa_return_against_y_update_outstanding_for_self_0(self):
		"""Mutación que detecta: no pasar ``update_outstanding_for_self=0`` al crear la ``Sales Invoice`` en ``crear_factura_venta``."""
		dte_doc = SimpleNamespace(
			name="DTEV-NC-1",
			company="Empresa Prueba",
			cliente="Cliente Uno",
			tipo_dte="05",
			numero_control="DTE-05-001",
			estado="Recibido",
			factura_venta=None,
			periodo="PER-2026-09",
			fecha_emision="2026-09-10",
			hora_emision="11:00:00",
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
			return SimpleNamespace(name="ACC-SINV-NC-1", flags=SimpleNamespace(), insert=MagicMock())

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
		eval_a = evaluar_venta_original_nota_credito(
			documentos_relacionados=REL_OK,
			venta_original=_venta_original_valida(factura_update_stock=0),
			company="Empresa Prueba",
			cliente_nota="Cliente Uno",
			fecha_hora_nota=("2026-09-10", "11:00:00"),
			total_nota=D("11.30"),
			con_devolucion_inventario=False,
		)
		partida = construir_partida_venta("05", IMPORTES_NC, (), CUENTAS_BASE, venta_original_nc=eval_a)

		with (
			patch.object(factura_servicio, "frappe", fake_frappe),
			patch.object(
				factura_servicio,
				"_leer_cabecera_dte_autorizado",
				return_value=SimpleNamespace(periodo="PER-2026-09"),
			),
			patch.object(
				factura_servicio,
				"_bloquear_periodos",
				return_value={"PER-2026-09": info_periodo},
			),
			patch.object(factura_servicio, "_cargar_dte_bloqueado_coherente", return_value=dte_doc),
			patch.object(factura_servicio, "calcular_partida_dte_venta", return_value=(partida, "USD")),
			patch.object(factura_servicio, "now_datetime", return_value="2026-09-10 11:00:00"),
		):
			factura_servicio.crear_factura_venta("DTEV-NC-1")

		self.assertEqual(capturado["return_against"], "ACC-SINV-2026-00001")
		self.assertEqual(capturado["update_outstanding_for_self"], 0)


if __name__ == "__main__":
	unittest.main()
