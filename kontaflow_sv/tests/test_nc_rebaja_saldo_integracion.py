"""Pruebas de integración para rebaja de saldo en notas de crédito de venta (KF-M5).

Se ejecutan contra MariaDB vía ``bench --site kf.localhost run-tests``.
Usa ``FixturesDePrueba`` con token propio y limpia únicamente lo que crea (incluyendo ``Payment Entry``).
"""

from __future__ import annotations

from decimal import Decimal

import frappe
from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.factura_venta.reglas import (
	DOCTYPE_DTE_VENTA,
	DOCTYPE_FACTURA_VENTA,
	MENSAJE_PIE_NO_CONTABILIZO,
	RESULTADO_CONTABILIZADO,
)
from kontaflow_sv.factura_venta.servicio import instalar_campos_factura_venta
from kontaflow_sv.ingesta import servicio_venta as ingesta_venta
from kontaflow_sv.partida.reglas import ESTADO_CUADRADA, ESTADO_INCOMPLETA
from kontaflow_sv.tests.fixtures import FixturesDePrueba
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte_venta,
	borrar_facturas_venta,
	borrar_inventario_prueba,
	borrar_pagos,
	borrar_periodos,
)
from kontaflow_sv.tests.test_inventario_venta_integracion import (
	_ccf_venta_producto,
	_crear_producto_prueba,
	_existencias_actuales,
	_habilitar_inventario_empresa,
	_ingresar_existencias,
	_nc_devolucion_producto,
)
from kontaflow_sv.tests.test_venta_bandeja_integracion import _asignar_cuentas_enlace_venta
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B, codigo
from kontaflow_sv.tests.utilidades_venta import (
	CLAVES_CLIENTES_PRUEBA,
	NIT_CLIENTE,
	NIT_CLIENTE_2,
	construir_ccf_venta,
	construir_nc_venta,
)

D = Decimal


def _ccf_venta_con_monto(
	n: int,
	emisor_nit: str,
	*,
	receptor_nit: str = NIT_CLIENTE,
	gravada: Decimal | None = None,
	iva: Decimal | None = None,
	fecha: str = "2026-09-10",
	hora: str = "10:00:00",
) -> str:
	gravada = D("100.00") if gravada is None else gravada
	iva = D("13.00") if iva is None else iva
	total = (gravada + iva).quantize(D("0.01"))
	return construir_ccf_venta(
		n=n,
		emisor_nit=emisor_nit,
		receptor_nit=receptor_nit,
		fecha=fecha,
		**{
			"identificacion.horEmi": hora,
			"cuerpoDocumento": [
				{
					"numItem": 1,
					"tipoItem": 1,
					"numeroDocumento": None,
					"codigo": "A-1",
					"codTributo": None,
					"descripcion": "Artículo gravado de prueba",
					"cantidad": D("1"),
					"uniMedida": 59,
					"precioUni": gravada,
					"montoDescu": D("0"),
					"ventaNoSuj": D("0"),
					"ventaExenta": D("0"),
					"ventaGravada": gravada,
					"tributos": ["20"],
					"psv": D("0"),
					"noGravado": D("0"),
				}
			],
			"resumen.totalNoSuj": D("0"),
			"resumen.totalExenta": D("0"),
			"resumen.totalGravada": gravada,
			"resumen.subTotalVentas": gravada,
			"resumen.subTotal": gravada,
			"resumen.tributos": [
				{"codigo": "20", "descripcion": "Impuesto al Valor Agregado 13%", "valor": iva}
			],
			"resumen.montoTotalOperacion": total,
			"resumen.totalPagar": total,
		},
	)


def _nc_venta_contra_original(
	n: int,
	emisor_nit: str,
	*,
	codigo_original: str,
	receptor_nit: str = NIT_CLIENTE,
	gravada: Decimal | None = None,
	iva: Decimal | None = None,
	fecha: str = "2026-09-10",
	hora: str = "12:00:00",
) -> str:
	gravada = D("10.00") if gravada is None else gravada
	iva = D("1.30") if iva is None else iva
	total = gravada + iva
	return construir_nc_venta(
		n=n,
		emisor_nit=emisor_nit,
		receptor_nit=receptor_nit,
		fecha=fecha,
		**{
			"identificacion.horEmi": hora,
			"documentoRelacionado": [
				{
					"tipoDocumento": "03",
					"tipoGeneracion": 2,
					"numeroDocumento": codigo_original,
					"fechaEmision": fecha,
				}
			],
			"cuerpoDocumento": [
				{
					"numItem": 1,
					"tipoItem": 2,
					"numeroDocumento": codigo_original,
					"cantidad": D("1"),
					"codigo": "ADJ-01",
					"codTributo": None,
					"uniMedida": 59,
					"descripcion": "Descuento posterior de prueba",
					"precioUni": gravada,
					"montoDescu": D("0"),
					"ventaNoSuj": D("0"),
					"ventaExenta": D("0"),
					"ventaGravada": gravada,
					"tributos": ["20"],
					"noGravado": D("0"),
					"ivaPerci": D("0"),
					"ivaRete": D("0"),
					"totalIva": iva,
				}
			],
			"resumen.totalNoSuj": D("0"),
			"resumen.totalExenta": D("0"),
			"resumen.totalGravada": gravada,
			"resumen.subTotalVentas": gravada,
			"resumen.tributos": [
				{"codigo": "20", "descripcion": "Impuesto al Valor Agregado 13%", "valor": iva}
			],
			"resumen.totalIva": iva,
			"resumen.montoTotalOperacion": total,
			"resumen.totalPagar": total,
		},
	)


def _mensaje_erpnext_en_log() -> bool:
	log = getattr(getattr(frappe, "local", None), "message_log", None) or []
	texto = " ".join(str(m) for m in log).lower()
	return (
		"update outstanding for self" in texto
		or "actualización pendiente para mí" in texto
		or "actualizacion pendiente para mi" in texto
	)


class TestNotaCreditoRebajaSaldoIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		instalar_campos_factura_venta()
		cls.fx = FixturesDePrueba()
		cls.items_creados: list[str] = []
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		cls.fx.registrar_documentos_cliente(*CLAVES_CLIENTES_PRUEBA)

		# Empresa A: sin inventario
		emp_sin = cls.fx.empresa("NCS", NIT_EMPRESA_A)
		cls.emp_sin, cls.abbr_sin = emp_sin.name, emp_sin.abbr
		cls.cuentas_sin = _asignar_cuentas_enlace_venta(cls.emp_sin, cls.abbr_sin)
		cls.fx.asegurar_anio_fiscal(2026, cls.emp_sin)
		cls.manager_sin = cls.fx.usuario("ncms", cls.emp_sin, "Accounts Manager")

		# Empresa B: con inventario perpetuo (FIFO)
		emp_inv = cls.fx.empresa("NCI", NIT_EMPRESA_B)
		cls.emp_inv, cls.abbr_inv = emp_inv.name, emp_inv.abbr
		cls.cuentas_inv = _asignar_cuentas_enlace_venta(cls.emp_inv, cls.abbr_inv)
		cls.alm_inv = _habilitar_inventario_empresa(cls.emp_inv, cls.abbr_inv, "FIFO")
		cls.fx.asegurar_anio_fiscal(2026, cls.emp_inv)
		cls.item_inv_001 = _crear_producto_prueba(f"{cls.abbr_inv}-001", "Lomo de res M5")
		cls.items_creados.append(cls.item_inv_001)
		cls.manager_inv = cls.fx.usuario(
			"ncmi", cls.emp_inv, "Accounts Manager", roles_adicionales=("Stock User",)
		)
		frappe.db.commit()

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		empresas = cls.fx.nombres_de_empresas()
		if empresas:
			borrar_pagos(empresas)
			borrar_inventario_prueba(empresas, items=cls.items_creados)
		cls.fx.limpiar()
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		empresas = self.fx.nombres_de_empresas()
		borrar_pagos(empresas)
		borrar_inventario_prueba(empresas)
		borrar_facturas_venta(empresas, nombres_eliminados=self.fx.facturas_eliminadas)
		borrar_dte_venta(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)
		if hasattr(frappe.local, "message_log"):
			frappe.local.message_log = []

	def tearDown(self):
		frappe.set_user("Administrator")

	def _registrar_cobro_parcial(self, company: str, factura_name: str, monto: float, fecha: str) -> str:
		frappe.set_user("Administrator")
		cuenta_banco = frappe.db.get_value(
			"Account",
			{"company": company, "account_type": "Bank", "is_group": 0},
			"name",
		) or frappe.db.get_value(
			"Account",
			{"company": company, "account_type": "Cash", "is_group": 0},
			"name",
		)
		pe = get_payment_entry(DOCTYPE_FACTURA_VENTA, factura_name, party_amount=monto)
		pe.posting_date = fecha
		pe.paid_to = cuenta_banco
		pe.paid_amount = monto
		pe.received_amount = monto
		pe.references[0].allocated_amount = monto
		pe.reference_no = "COBRO-M5-01"
		pe.reference_date = fecha
		pe.set_amounts()
		pe.insert(ignore_permissions=True)
		pe.submit()
		return pe.name

	def test_05_sin_devolucion_rebaja_saldo_de_03_sin_aviso_erpnext_y_registra_bitacora(self):
		"""Mutación que detecta: poner ``update_outstanding_for_self=1`` u omitir ``return_against`` en el Caso A sin inventario."""
		dte_03 = ingesta_venta.ingestar_dte_venta(
			self.emp_sin,
			_ccf_venta_con_monto(
				301,
				NIT_EMPRESA_A,
				gravada=D("100.00"),
				iva=D("13.00"),
				fecha="2026-09-10",
				hora="10:00:00",
			),
		)["name"]
		frappe.set_user(self.manager_sin)
		fac_03 = api.crear_factura_venta(dte_03)["factura"]
		inv_03 = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_03)
		inv_03.submit()
		self.assertEqual(D(str(inv_03.outstanding_amount)).quantize(D("0.01")), D("113.00"))
		control_03 = frappe.db.get_value(DOCTYPE_DTE_VENTA, dte_03, "numero_control")

		frappe.set_user("Administrator")
		dte_05 = ingesta_venta.ingestar_dte_venta(
			self.emp_sin,
			_nc_venta_contra_original(
				302,
				NIT_EMPRESA_A,
				codigo_original=codigo(301),
				gravada=D("10.00"),
				iva=D("1.30"),
				fecha="2026-09-10",
				hora="12:00:00",
			),
		)["name"]

		frappe.set_user(self.manager_sin)
		vp = api.vista_previa_partida_venta(dte_05)
		self.assertEqual(vp["estado"], ESTADO_CUADRADA)
		self.assertEqual(vp["avisos"], [])
		self.assertIn(f"Rebaja el saldo de la venta {control_03} (factura {fac_03}).", vp["info"])

		frappe.local.message_log = []
		fac_05 = api.crear_factura_venta(dte_05)["factura"]
		inv_05 = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_05)
		self.assertEqual(inv_05.return_against, fac_03)
		self.assertEqual(int(inv_05.update_outstanding_for_self), 0)
		inv_05.submit()

		self.assertFalse(_mensaje_erpnext_en_log())

		inv_03.reload()
		self.assertEqual(D(str(inv_03.outstanding_amount)).quantize(D("0.01")), D("101.70"))

		gl_cxc = frappe.get_all(
			"GL Entry",
			filters={
				"voucher_type": DOCTYPE_FACTURA_VENTA,
				"voucher_no": fac_05,
				"account": inv_05.debit_to,
				"is_cancelled": 0,
			},
			fields=["against_voucher", "credit"],
		)
		self.assertEqual(len(gl_cxc), 1)
		self.assertEqual(gl_cxc[0]["against_voucher"], fac_03)

		dte_05_doc = frappe.get_doc(DOCTYPE_DTE_VENTA, dte_05)
		self.assertTrue(
			any(
				f"Rebaja el saldo de la factura {fac_03}" in (fila.motivo or "")
				for fila in dte_05_doc.bitacora
			)
		)

		# Tras contabilizar, la vista previa sigue cuadrada y sin falsos avisos.
		vp_post = api.vista_previa_partida_venta(dte_05)
		self.assertEqual(vp_post["estado"], ESTADO_CUADRADA)
		self.assertEqual(vp_post["avisos"], [])

	def test_05_con_original_fuera_de_kontaflow_contabiliza_con_saldo_propio_y_aviso(self):
		"""Mutación que detecta: tratar el Caso E como incompleto o rechazar la 05 cuando la original no existe en KontaFlow."""
		dte_05 = ingesta_venta.ingestar_dte_venta(
			self.emp_sin,
			_nc_venta_contra_original(
				305,
				NIT_EMPRESA_A,
				codigo_original=codigo(9999),
				gravada=D("10.00"),
				iva=D("1.30"),
				fecha="2026-09-10",
				hora="12:00:00",
			),
		)["name"]

		frappe.set_user(self.manager_sin)
		vp = api.vista_previa_partida_venta(dte_05)
		self.assertEqual(vp["estado"], ESTADO_CUADRADA)
		self.assertTrue(
			any(
				"Esta nota de crédito no rebaja el saldo de ninguna venta:" in a
				and "Quedará como saldo a favor del cliente." in a
				for a in vp["avisos"]
			)
		)

		fac_05 = api.crear_factura_venta(dte_05)["factura"]
		inv_05 = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_05)
		self.assertFalse(inv_05.return_against)
		inv_05.submit()
		inv_05.reload()
		self.assertEqual(D(str(inv_05.outstanding_amount)).quantize(D("0.01")), D("-11.30"))

	def test_casos_b_c_d_dejan_partida_incompleta_y_bloquean_factura(self):
		"""Mutación que detecta: aceptar 05 con original sin contabilizar (B), cliente distinto (C) o fecha/hora anterior (D)."""
		# Caso B: original sin contabilizar
		dte_03_b = ingesta_venta.ingestar_dte_venta(
			self.emp_sin,
			construir_ccf_venta(
				310, NIT_EMPRESA_A, fecha="2026-09-10", **{"identificacion.horEmi": "10:00:00"}
			),
		)["name"]
		control_b = frappe.db.get_value(DOCTYPE_DTE_VENTA, dte_03_b, "numero_control")
		dte_05_b = ingesta_venta.ingestar_dte_venta(
			self.emp_sin,
			_nc_venta_contra_original(
				311, NIT_EMPRESA_A, codigo_original=codigo(310), fecha="2026-09-10", hora="12:00:00"
			),
		)["name"]
		frappe.set_user(self.manager_sin)
		vp_b = api.vista_previa_partida_venta(dte_05_b)
		self.assertEqual(vp_b["estado"], ESTADO_INCOMPLETA)
		self.assertIn(f"Contabilice primero la venta original {control_b}.", vp_b["problemas"])
		with self.assertRaises(frappe.ValidationError):
			api.crear_factura_venta(dte_05_b)

		# Contabilizar 03 para probar casos C y D
		fac_03 = api.crear_factura_venta(dte_03_b)["factura"]
		frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_03).submit()

		# Caso C: cliente distinto
		frappe.set_user("Administrator")
		dte_05_c = ingesta_venta.ingestar_dte_venta(
			self.emp_sin,
			_nc_venta_contra_original(
				312,
				NIT_EMPRESA_A,
				codigo_original=codigo(310),
				receptor_nit=NIT_CLIENTE_2,
				fecha="2026-09-10",
				hora="12:00:00",
			),
		)["name"]
		frappe.set_user(self.manager_sin)
		vp_c = api.vista_previa_partida_venta(dte_05_c)
		self.assertEqual(vp_c["estado"], ESTADO_INCOMPLETA)
		self.assertTrue(any("no es el de la venta original" in p for p in vp_c["problemas"]))
		with self.assertRaises(frappe.ValidationError):
			api.crear_factura_venta(dte_05_c)

		# Caso D: fecha/hora anterior a la original (10:00:00)
		frappe.set_user("Administrator")
		dte_05_d = ingesta_venta.ingestar_dte_venta(
			self.emp_sin,
			_nc_venta_contra_original(
				313,
				NIT_EMPRESA_A,
				codigo_original=codigo(310),
				fecha="2026-09-10",
				hora="08:30:00",
			),
		)["name"]
		frappe.set_user(self.manager_sin)
		vp_d = api.vista_previa_partida_venta(dte_05_d)
		self.assertEqual(vp_d["estado"], ESTADO_INCOMPLETA)
		self.assertTrue(
			any("La nota de crédito es anterior a su venta original" in p for p in vp_d["problemas"])
		)
		with self.assertRaises(frappe.ValidationError):
			api.crear_factura_venta(dte_05_d)

	def test_control_antes_de_contabilizar_rechaza_marca_o_return_against_alterado_sin_inventario(self):
		"""Mutación que detecta: no comprobar ``update_outstanding_for_self`` ni ``return_against`` en ``before_submit`` sin inventario."""
		dte_03 = ingesta_venta.ingestar_dte_venta(
			self.emp_sin,
			construir_ccf_venta(
				315, NIT_EMPRESA_A, fecha="2026-09-10", **{"identificacion.horEmi": "10:00:00"}
			),
		)["name"]
		frappe.set_user(self.manager_sin)
		fac_03 = api.crear_factura_venta(dte_03)["factura"]
		frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_03).submit()

		frappe.set_user("Administrator")
		dte_05 = ingesta_venta.ingestar_dte_venta(
			self.emp_sin,
			_nc_venta_contra_original(
				316, NIT_EMPRESA_A, codigo_original=codigo(315), fecha="2026-09-10", hora="12:00:00"
			),
		)["name"]
		frappe.set_user(self.manager_sin)
		fac_05 = api.crear_factura_venta(dte_05)["factura"]
		inv_05 = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_05)
		inv_05.update_outstanding_for_self = 1
		inv_05.save(ignore_permissions=True)
		with self.assertRaisesRegex(frappe.ValidationError, r"Actualización pendiente para mí") as ctx:
			inv_05.submit()
		self.assertIn(MENSAJE_PIE_NO_CONTABILIZO, str(ctx.exception))

		inv_05.reload()
		inv_05.return_against = None
		inv_05.update_outstanding_for_self = 0
		inv_05.save(ignore_permissions=True)
		with self.assertRaisesRegex(frappe.ValidationError, fac_03) as ctx2:
			inv_05.submit()
		self.assertIn(MENSAJE_PIE_NO_CONTABILIZO, str(ctx2.exception))

	def test_05_con_devolucion_en_empresa_con_inventario_revierte_costo_y_baja_saldo_original(self):
		"""Mutación que detecta: no rebajar el saldo de la venta original en una 05 con devolución e inventario."""
		_ingresar_existencias(
			self.emp_inv, self.alm_inv, self.item_inv_001, qty=10, rate=7.0, posting_date="2026-09-01"
		)
		dte_03 = ingesta_venta.ingestar_dte_venta(
			self.emp_inv,
			_ccf_venta_producto(
				320,
				NIT_EMPRESA_B,
				codigo_prod="001",
				cantidad=D("3"),
				precio_uni=D("10.00"),
				fecha="2026-09-10",
				hora="10:00:00",
			),
		)["name"]
		frappe.set_user(self.manager_inv)
		fac_03 = api.crear_factura_venta(dte_03)["factura"]
		inv_03 = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_03)
		inv_03.submit()
		self.assertEqual(D(str(inv_03.outstanding_amount)).quantize(D("0.01")), D("33.90"))
		self.assertEqual(_existencias_actuales(self.item_inv_001, self.alm_inv), D("7"))

		frappe.set_user("Administrator")
		dte_05 = ingesta_venta.ingestar_dte_venta(
			self.emp_inv,
			_nc_devolucion_producto(
				321,
				NIT_EMPRESA_B,
				codigo_original=codigo(320),
				codigo_prod="001",
				cantidad=D("1"),
				precio_uni=D("10.00"),
				fecha="2026-09-11",
				hora="11:00:00",
			),
		)["name"]
		frappe.set_user(self.manager_inv)
		api.marcar_devolucion_dte_venta(dte_05, 1)

		frappe.local.message_log = []
		fac_05 = api.crear_factura_venta(dte_05)["factura"]
		inv_05 = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_05)
		self.assertEqual(inv_05.return_against, fac_03)
		self.assertEqual(int(inv_05.update_outstanding_for_self), 0)
		self.assertEqual(int(inv_05.update_stock), 1)
		inv_05.submit()

		self.assertFalse(_mensaje_erpnext_en_log())
		self.assertEqual(_existencias_actuales(self.item_inv_001, self.alm_inv), D("8"))
		inv_03.reload()
		self.assertEqual(D(str(inv_03.outstanding_amount)).quantize(D("0.01")), D("22.60"))

	def test_05_sin_devolucion_en_empresa_con_inventario_rebaja_saldo_sin_mover_existencias(self):
		"""Mutación que detecta: no poner ``return_against`` (o poner ``update_stock``) en una 05 sin devolución contra un 03 que movió inventario."""
		_ingresar_existencias(
			self.emp_inv, self.alm_inv, self.item_inv_001, qty=10, rate=7.0, posting_date="2026-09-01"
		)
		dte_03 = ingesta_venta.ingestar_dte_venta(
			self.emp_inv,
			_ccf_venta_producto(
				330,
				NIT_EMPRESA_B,
				codigo_prod="001",
				cantidad=D("3"),
				precio_uni=D("10.00"),
				fecha="2026-09-10",
				hora="10:00:00",
			),
		)["name"]
		frappe.set_user(self.manager_inv)
		fac_03 = api.crear_factura_venta(dte_03)["factura"]
		inv_03 = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_03)
		inv_03.submit()
		self.assertEqual(int(inv_03.update_stock), 1)
		self.assertEqual(_existencias_actuales(self.item_inv_001, self.alm_inv), D("7"))

		frappe.set_user("Administrator")
		dte_05 = ingesta_venta.ingestar_dte_venta(
			self.emp_inv,
			_nc_devolucion_producto(
				331,
				NIT_EMPRESA_B,
				codigo_original=codigo(330),
				codigo_prod="001",
				cantidad=D("1"),
				precio_uni=D("10.00"),
				fecha="2026-09-11",
				hora="11:00:00",
			),
		)["name"]
		frappe.set_user(self.manager_inv)
		# Sin marcar la devolución: la 05 solo rebaja ingreso e IVA, pero sí rebaja el saldo de la venta original.
		frappe.local.message_log = []
		fac_05 = api.crear_factura_venta(dte_05)["factura"]
		inv_05 = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_05)
		self.assertEqual(inv_05.return_against, fac_03)
		self.assertEqual(int(inv_05.update_outstanding_for_self), 0)
		self.assertEqual(int(inv_05.update_stock), 0)
		inv_05.submit()

		self.assertFalse(_mensaje_erpnext_en_log())
		self.assertEqual(_existencias_actuales(self.item_inv_001, self.alm_inv), D("7"))
		inv_03.reload()
		self.assertEqual(D(str(inv_03.outstanding_amount)).quantize(D("0.01")), D("22.60"))

	def test_saldo_pendiente_insuficiente_tras_cobro_parcial_sin_inventario(self):
		"""Mutación que detecta: poner ``return_against`` en §3 sin inventario cuando un ``Payment Entry`` redujo el saldo original."""
		dte_03 = ingesta_venta.ingestar_dte_venta(
			self.emp_sin,
			_ccf_venta_con_monto(
				325,
				NIT_EMPRESA_A,
				gravada=D("100.00"),
				iva=D("13.00"),
				fecha="2026-09-10",
				hora="10:00:00",
			),
		)["name"]
		frappe.set_user(self.manager_sin)
		fac_03 = api.crear_factura_venta(dte_03)["factura"]
		inv_03 = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_03)
		inv_03.submit()

		self._registrar_cobro_parcial(self.emp_sin, fac_03, 100.0, "2026-09-10")
		inv_03.reload()
		self.assertEqual(D(str(inv_03.outstanding_amount)).quantize(D("0.01")), D("13.00"))

		dte_05 = ingesta_venta.ingestar_dte_venta(
			self.emp_sin,
			_nc_venta_contra_original(
				326,
				NIT_EMPRESA_A,
				codigo_original=codigo(325),
				gravada=D("20.00"),
				iva=D("2.60"),
				fecha="2026-09-10",
				hora="12:00:00",
			),
		)["name"]

		frappe.set_user(self.manager_sin)
		vp = api.vista_previa_partida_venta(dte_05)
		self.assertEqual(vp["estado"], ESTADO_CUADRADA)
		self.assertTrue(any("$13.00" in a and "$22.60" in a for a in vp["avisos"]))

		fac_05 = api.crear_factura_venta(dte_05)["factura"]
		inv_05 = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_05)
		self.assertFalse(inv_05.return_against)
		inv_05.submit()

		inv_03.reload()
		inv_05.reload()
		self.assertEqual(D(str(inv_03.outstanding_amount)).quantize(D("0.01")), D("13.00"))
		self.assertEqual(D(str(inv_05.outstanding_amount)).quantize(D("0.01")), D("-22.60"))

	def test_lote_con_03_y_05_en_orden_inverso_contabiliza_ambos_y_baja_saldo(self):
		"""Mutación que detecta: procesar la 05 antes que la 03 en el lote u omitirla al seleccionarlos en orden inverso."""
		dte_03 = ingesta_venta.ingestar_dte_venta(
			self.emp_sin,
			_ccf_venta_con_monto(
				330,
				NIT_EMPRESA_A,
				gravada=D("100.00"),
				iva=D("13.00"),
				fecha="2026-09-10",
				hora="10:00:00",
			),
		)["name"]
		dte_05 = ingesta_venta.ingestar_dte_venta(
			self.emp_sin,
			_nc_venta_contra_original(
				331,
				NIT_EMPRESA_A,
				codigo_original=codigo(330),
				gravada=D("10.00"),
				iva=D("1.30"),
				fecha="2026-09-10",
				hora="12:00:00",
			),
		)["name"]
		frappe.db.commit()

		frappe.set_user(self.manager_sin)
		resultados = api.aprobar_lote_dte_venta([dte_05, dte_03])
		self.assertEqual([r["dte"] for r in resultados], [dte_03, dte_05])
		self.assertEqual(
			[r["resultado"] for r in resultados],
			[RESULTADO_CONTABILIZADO, RESULTADO_CONTABILIZADO],
		)

		fac_03 = resultados[0]["factura"]
		fac_05 = resultados[1]["factura"]
		inv_03 = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_03)
		inv_05 = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_05)
		self.assertEqual(inv_05.return_against, fac_03)
		self.assertEqual(int(inv_05.update_outstanding_for_self), 0)
		self.assertEqual(D(str(inv_03.outstanding_amount)).quantize(D("0.01")), D("101.70"))
