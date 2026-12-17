"""Pruebas de integración de la Parte 1 de KF-13.1c: configuración de inventario, vista previa con costo y devolución en 05.

Se ejecutan contra MariaDB vía ``bench --site kf.localhost run-tests``.
Cada clase limpia todo lo creado (incluidos productos y movimientos de inventario) y termina con
``frappe.db.commit()``.
"""

from __future__ import annotations

from decimal import Decimal

import frappe
from frappe import _
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.bandeja.reglas import (
	ACCION_DEVOLUCION_DESMARCADA,
	ACCION_DEVOLUCION_MARCADA,
	ESTADO_DESCARTADO,
	ESTADO_EN_REVISION,
)
from kontaflow_sv.configuracion.alta_empresa import crear_empresa_sv
from kontaflow_sv.configuracion.cuentas_enlace import PAPELES_POR_CLAVE
from kontaflow_sv.configuracion.inventario import CAMPO_ALMACEN_VENTAS
from kontaflow_sv.factura_venta.reglas import (
	CONCEPTO_AJUSTE_VENTAS,
	DOCTYPE_FACTURA_VENTA,
	MENSAJE_PIE_NO_CONTABILIZO,
	MENSAJE_SIN_PERMISO_ITEM_INVENTARIO,
	RESULTADO_CONTABILIZADO,
	RESULTADO_OMITIDO,
	RESULTADO_RECHAZADO,
	normalizar_posting_time,
)
from kontaflow_sv.factura_venta.servicio import instalar_campos_factura_venta
from kontaflow_sv.ingesta import servicio_venta as ingesta_venta
from kontaflow_sv.partida.venta import CONCEPTO_COSTO_VENTA_ESTIMADO, ESTADO_CUADRADA, ESTADO_INCOMPLETA
from kontaflow_sv.tests.fixtures import FixturesDePrueba, forzar_estado_periodo
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte_venta,
	borrar_facturas_venta,
	borrar_inventario_prueba,
	borrar_periodos,
)
from kontaflow_sv.tests.test_factura_venta_integracion import _resumen_gl_por_cuenta
from kontaflow_sv.tests.test_venta_bandeja_integracion import (
	_asignar_cuentas_enlace_venta,
	_crear_cuenta_hoja,
)
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B, codigo
from kontaflow_sv.tests.utilidades_venta import (
	CLAVES_CLIENTES_PRUEBA,
	construir_ccf_venta,
	construir_fe_v2,
	construir_nc_venta,
)

DOCTYPE_DTE_VENTA = "KontaFlow DTE Venta"
D = Decimal


def _habilitar_inventario_empresa(company: str, abbr: str, metodo: str = "FIFO") -> str:
	"""Configura inventario perpetuo, cuentas de costo/inventario y almacén de ventas en una empresa de prueba."""
	costo_venta = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Expense", "account_type": "Cost of Goods Sold", "is_group": 0},
		"name",
	) or _crear_cuenta_hoja(company, f"Costo de Venta {abbr}", "Expense", "Cost of Goods Sold")

	inventario = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Asset", "account_type": "Stock", "is_group": 0},
		"name",
	) or _crear_cuenta_hoja(company, f"Inventario {abbr}", "Asset", "Stock")

	ajuste_stock = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Expense", "account_type": "Stock Adjustment", "is_group": 0},
		"name",
	) or _crear_cuenta_hoja(company, f"Ajuste Inventario {abbr}", "Expense", "Stock Adjustment")

	almacen = frappe.db.get_value(
		"Warehouse",
		{"company": company, "warehouse_name": _("Finished Goods"), "is_group": 0},
		"name",
	) or frappe.db.get_value(
		"Warehouse",
		{"company": company, "is_group": 0},
		"name",
	)
	if not almacen:
		raise AssertionError(f"La empresa {company} no tiene almacén hoja.")

	frappe.db.set_value(
		"Company",
		company,
		{
			"enable_perpetual_inventory": 1,
			"valuation_method": metodo,
			CAMPO_ALMACEN_VENTAS: almacen,
			PAPELES_POR_CLAVE["costo_venta"].campo: costo_venta,
			PAPELES_POR_CLAVE["inventario"].campo: inventario,
			"stock_adjustment_account": ajuste_stock,
		},
		update_modified=False,
	)
	frappe.clear_cache(doctype="Company")
	return almacen


def _crear_producto_prueba(item_code: str, item_name: str, *, is_stock_item: int = 1) -> str:
	item_group = frappe.db.get_value("Item Group", {"is_group": 0}, "name") or "All Item Groups"
	doc = frappe.get_doc(
		{
			"doctype": "Item",
			"item_code": item_code,
			"item_name": item_name,
			"item_group": item_group,
			"stock_uom": "Nos",
			"is_stock_item": is_stock_item,
		}
	).insert(ignore_permissions=True)
	return doc.name


def _ingresar_existencias(
	company: str,
	warehouse: str,
	item_code: str,
	qty: float,
	rate: float,
	*,
	posting_date: str = "2026-09-01",
	posting_time: str = "08:00:00",
) -> str:
	se = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": "Material Receipt",
			"company": company,
			"posting_date": posting_date,
			"posting_time": posting_time,
			"set_posting_time": 1,
			"items": [
				{
					"item_code": item_code,
					"t_warehouse": warehouse,
					"qty": qty,
					"basic_rate": rate,
					"uom": "Nos",
					"stock_uom": "Nos",
					"conversion_factor": 1,
				}
			],
		}
	)
	se.insert(ignore_permissions=True)
	se.submit()
	return se.name


def _fe_ejemplo_3_lomos(n: int = 101) -> str:
	return construir_fe_v2(
		n=n,
		emisor_nit=NIT_EMPRESA_A,
		fecha="2026-09-10",
		**{
			"cuerpoDocumento": [
				{
					"numItem": 1,
					"tipoItem": 1,
					"numeroDocumento": None,
					"cantidad": D("3"),
					"codigo": "001",
					"codTributo": None,
					"uniMedida": 59,
					"descripcion": "Lomo de res",
					"precioUni": D("11.30"),
					"montoDescu": D("0"),
					"ventaNoSuj": D("0"),
					"ventaExenta": D("0"),
					"ventaGravada": D("33.90"),
					"tributos": None,
					"psv": D("0"),
					"noGravado": D("0"),
					"ivaItem": D("3.90"),
				}
			],
			"resumen.totalGravada": D("33.90"),
			"resumen.subTotalVentas": D("33.90"),
			"resumen.subTotal": D("33.90"),
			"resumen.montoTotalOperacion": D("33.90"),
			"resumen.totalPagar": D("33.90"),
			"resumen.totalIva": D("3.90"),
		},
	)


class TestInventarioVentaParte1Integracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.items_creados: list[str] = []
		cls.empresas_extra: list[str] = []
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		cls.fx.registrar_documentos_cliente(*CLAVES_CLIENTES_PRUEBA)

		a = cls.fx.empresa("IV", NIT_EMPRESA_A)
		b = cls.fx.empresa("SI", NIT_EMPRESA_B)
		cls.empresa_inv, cls.abbr_inv = a.name, a.abbr
		cls.empresa_sin, cls.abbr_sin = b.name, b.abbr

		_asignar_cuentas_enlace_venta(cls.empresa_inv, cls.abbr_inv)
		_asignar_cuentas_enlace_venta(cls.empresa_sin, cls.abbr_sin)
		cls.almacen_inv = _habilitar_inventario_empresa(cls.empresa_inv, cls.abbr_inv, metodo="FIFO")
		frappe.db.set_value(
			"Company", cls.empresa_sin, "enable_perpetual_inventory", 0, update_modified=False
		)

		cls.fx.asegurar_anio_fiscal(2026, cls.empresa_inv)
		cls.fx.asegurar_anio_fiscal(2026, cls.empresa_sin)

		cls.manager_inv = cls.fx.usuario("ivm", cls.empresa_inv, "Accounts Manager")
		cls.user_inv = cls.fx.usuario("ivu", cls.empresa_inv, "Accounts User")
		cls.solo_contable_inv = cls.fx.usuario(
			"ivc", cls.empresa_inv, "Accounts Manager", roles_adicionales=("Accounts User",)
		)
		cls.manager_sin = cls.fx.usuario("sim", cls.empresa_sin, "Accounts Manager")

		cls.item_001 = _crear_producto_prueba(f"{cls.abbr_inv}-001", "Lomo de res")
		cls.item_002 = _crear_producto_prueba(f"{cls.abbr_inv}-002", "Costilla de cerdo")
		cls.items_creados.extend([cls.item_001, cls.item_002])

		_ingresar_existencias(cls.empresa_inv, cls.almacen_inv, cls.item_001, qty=10, rate=7.0)
		_ingresar_existencias(cls.empresa_inv, cls.almacen_inv, cls.item_002, qty=2, rate=5.0)
		frappe.db.commit()

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		empresas = cls.fx.nombres_de_empresas() + list(cls.empresas_extra)
		if empresas:
			borrar_dte_venta(empresas)
			borrar_periodos(empresas)
			borrar_accounting_periods(empresas)
			borrar_inventario_prueba(empresas, items=cls.items_creados)
		for extra in cls.empresas_extra:
			if frappe.db.exists("Company", extra):
				frappe.delete_doc("Company", extra, force=True, ignore_permissions=True)
		cls.fx.limpiar()
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		empresas = self.fx.nombres_de_empresas()
		borrar_dte_venta(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	def _crear_nc_inv(self, n: int = 104) -> str:
		dte_nc = construir_nc_venta(
			n=n,
			emisor_nit=NIT_EMPRESA_A,
			fecha="2026-09-10",
			**{
				"cuerpoDocumento.0.codigo": "001",
				"cuerpoDocumento.0.cantidad": D("1"),
			},
		)
		return ingesta_venta.ingestar_dte_venta(self.empresa_inv, dte_nc)["name"]

	def test_vista_previa_estima_costo_ejemplo_3_a_7_da_21(self):
		"""Mutación que detecta: no calcular el costo estimado vía ERPNext o no añadir las líneas ``costo_venta`` e ``inventario``."""
		dte_name = ingesta_venta.ingestar_dte_venta(self.empresa_inv, _fe_ejemplo_3_lomos(101))["name"]

		frappe.set_user(self.user_inv)
		vp = api.vista_previa_partida_venta(dte_name)

		self.assertEqual(vp["estado"], ESTADO_CUADRADA)
		self.assertTrue(vp["cuadra"])
		self.assertTrue(vp["completa"])
		self.assertEqual(vp["problemas"], [])

		por_clave = {linea["clave"]: linea for linea in vp["lineas"]}
		self.assertIn("costo_venta", por_clave)
		self.assertIn("inventario", por_clave)
		self.assertEqual(por_clave["costo_venta"]["concepto"], CONCEPTO_COSTO_VENTA_ESTIMADO)
		self.assertEqual(por_clave["costo_venta"]["debe"], "21.00")
		self.assertEqual(por_clave["costo_venta"]["haber"], "0.00")
		self.assertEqual(por_clave["inventario"]["debe"], "0.00")
		self.assertEqual(por_clave["inventario"]["haber"], "21.00")

		self.assertEqual(len(vp["productos"]), 1)
		prod = vp["productos"][0]
		self.assertEqual(prod["item_code"], self.item_001)
		self.assertEqual(prod["cantidad"], "3")
		self.assertEqual(prod["existencias"], "10")
		self.assertEqual(prod["costo_unitario"], "7.00")
		self.assertEqual(prod["costo_total"], "21.00")
		self.assertIsNone(prod["problema"])

	def test_vista_previa_solo_accounts_manager_y_user_estima_21_sin_permission_error(self):
		"""Mutación que detecta: usar ``get_stock_balance`` (que exige permiso ``read`` sobre ``Item``) en vez de ``get_previous_sle``."""
		dte_name = ingesta_venta.ingestar_dte_venta(self.empresa_inv, _fe_ejemplo_3_lomos(111))["name"]

		frappe.set_user(self.solo_contable_inv)
		roles_asignados = set(frappe.get_roles(self.solo_contable_inv)) - {"All", "Guest", "Desk User"}
		self.assertEqual(roles_asignados, {"Accounts Manager", "Accounts User"})

		vp = api.vista_previa_partida_venta(dte_name)
		self.assertEqual(vp["estado"], ESTADO_CUADRADA)
		por_clave = {linea["clave"]: linea for linea in vp["lineas"]}
		self.assertEqual(por_clave["costo_venta"]["debe"], "21.00")
		self.assertEqual(por_clave["inventario"]["haber"], "21.00")

	def test_producto_inexistente_deja_vista_previa_incompleta(self):
		"""Mutación que detecta: no marcar incompleta la vista previa cuando el producto del DTE no existe en ``Item``."""
		dte_inexistente = construir_ccf_venta(
			n=102,
			emisor_nit=NIT_EMPRESA_A,
			fecha="2026-09-10",
			**{"cuerpoDocumento.0.codigo": "999"},
		)
		name_inex = ingesta_venta.ingestar_dte_venta(self.empresa_inv, dte_inexistente)["name"]

		frappe.set_user(self.user_inv)
		vp_inex = api.vista_previa_partida_venta(name_inex)
		self.assertEqual(vp_inex["estado"], ESTADO_INCOMPLETA)
		self.assertTrue(any("999" in p and f"{self.abbr_inv}-999" in p for p in vp_inex["problemas"]))

	def test_existencias_insuficientes_dejan_vista_previa_incompleta(self):
		"""Mutación que detecta: no marcar incompleta la vista previa cuando el almacén tiene menos existencias que la venta."""
		dte_insuf = construir_ccf_venta(
			n=103,
			emisor_nit=NIT_EMPRESA_A,
			fecha="2026-09-10",
			**{
				"cuerpoDocumento.0.codigo": "002",
				"cuerpoDocumento.0.cantidad": D("5"),
			},
		)
		name_insuf = ingesta_venta.ingestar_dte_venta(self.empresa_inv, dte_insuf)["name"]

		frappe.set_user(self.user_inv)
		vp_insuf = api.vista_previa_partida_venta(name_insuf)
		self.assertEqual(vp_insuf["estado"], ESTADO_INCOMPLETA)
		self.assertTrue(
			any(
				f"Existencias insuficientes de {self.item_002}: hay 2, se venden 5." in p
				for p in vp_insuf["problemas"]
			)
		)

	def test_alta_empresa_con_inventario_asigna_metodo_y_almacen_ventas(self):
		"""Mutación que detecta: no guardar ``valuation_method`` o no asignar ``kf_almacen_ventas`` en el alta."""
		frappe.set_user("Administrator")
		nombre = f"KF Prueba Inv Alta {self.fx.token}"
		abbr = f"IA{self.fx.token[:3]}"
		self.empresas_extra.append(nombre)

		res = crear_empresa_sv(
			{
				"company_name": nombre,
				"abbr": abbr,
				"lleva_inventario": 1,
				"valuation_method": "LIFO",
			},
			confirmar=1,
		)
		self.assertTrue(res["creada"])
		self.assertEqual(res["datos"]["valuation_method"], "LIFO")

		doc = frappe.get_doc("Company", nombre)
		self.assertEqual(doc.valuation_method, "LIFO")
		self.assertEqual(int(doc.enable_perpetual_inventory), 1)
		esperado_almacen = frappe.db.get_value(
			"Warehouse",
			{"company": nombre, "warehouse_name": _("Finished Goods"), "is_group": 0},
			"name",
		)
		self.assertEqual(doc.get(CAMPO_ALMACEN_VENTAS), esperado_almacen)

	def test_guardar_empresa_rechaza_almacen_ventas_de_grupo(self):
		"""Mutación que detecta: permitir guardar un almacén de grupo en ``kf_almacen_ventas``."""
		frappe.set_user("Administrator")
		almacen_grupo = frappe.db.get_value("Warehouse", {"company": self.empresa_inv, "is_group": 1}, "name")
		doc = frappe.get_doc("Company", self.empresa_inv)
		doc.set(CAMPO_ALMACEN_VENTAS, almacen_grupo)
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_guardar_empresa_rechaza_almacen_ventas_de_otra_empresa(self):
		"""Mutación que detecta: permitir guardar en ``kf_almacen_ventas`` un almacén de otra empresa."""
		frappe.set_user("Administrator")
		almacen_otra = frappe.db.get_value("Warehouse", {"company": self.empresa_sin, "is_group": 0}, "name")
		doc = frappe.get_doc("Company", self.empresa_inv)
		doc.set(CAMPO_ALMACEN_VENTAS, almacen_otra)
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_nc_05_sin_marca_no_mueve_inventario(self):
		"""Mutación que detecta: agregar costo de venta o tabla de productos a una 05 sin marca de devolución."""
		name_nc = self._crear_nc_inv(104)
		frappe.set_user(self.user_inv)
		vp_sin = api.vista_previa_partida_venta(name_nc)
		self.assertNotIn("costo_venta", {linea["clave"] for linea in vp_sin["lineas"]})
		self.assertNotIn("productos", vp_sin)

	def test_marcar_y_desmarcar_devolucion_05_actualiza_campo_y_bitacora(self):
		"""Mutación que detecta: no actualizar ``devolucion_producto``, no registrar bitácora o estimar con ``_get_incoming_rate`` sin venta original."""
		name_nc = self._crear_nc_inv(105)
		frappe.set_user(self.user_inv)

		res_marcar = api.marcar_devolucion_dte_venta(name_nc, 1)
		self.assertEqual(res_marcar["devolucion_producto"], 1)
		self.assertEqual(res_marcar["accion"], ACCION_DEVOLUCION_MARCADA)

		vp_con = api.vista_previa_partida_venta(name_nc)
		self.assertEqual(vp_con["estado"], ESTADO_INCOMPLETA)
		self.assertIn("productos", vp_con)
		self.assertTrue(any("venta original" in p.lower() for p in vp_con["problemas"]))

		api.cambiar_estado_dte_venta(name_nc, ESTADO_EN_REVISION)
		res_desmarcar = api.marcar_devolucion_dte_venta(name_nc, 0)
		self.assertEqual(res_desmarcar["devolucion_producto"], 0)
		self.assertEqual(res_desmarcar["accion"], ACCION_DEVOLUCION_DESMARCADA)

		doc = frappe.get_doc(DOCTYPE_DTE_VENTA, name_nc)
		acciones = [fila.accion for fila in doc.bitacora]
		self.assertIn(ACCION_DEVOLUCION_MARCADA, acciones)
		self.assertIn(ACCION_DEVOLUCION_DESMARCADA, acciones)

	def test_marcar_devolucion_05_rechaza_usuario_de_otra_empresa(self):
		"""Mutación que detecta: omitir la comprobación de permisos por empresa en ``marcar_devolucion_dte_venta``."""
		name_nc = self._crear_nc_inv(106)
		frappe.set_user(self.manager_sin)
		with self.assertRaises(frappe.PermissionError):
			api.marcar_devolucion_dte_venta(name_nc, 1)

	def test_marcar_devolucion_05_rechaza_periodo_cerrado(self):
		"""Mutación que detecta: permitir marcar devolución cuando el período está cerrado."""
		name_nc = self._crear_nc_inv(107)
		periodo = frappe.db.get_value(DOCTYPE_DTE_VENTA, name_nc, "periodo")
		forzar_estado_periodo(periodo, "Cerrado")

		frappe.set_user(self.manager_inv)
		with self.assertRaises(frappe.ValidationError):
			api.marcar_devolucion_dte_venta(name_nc, 1)

	def test_marcar_devolucion_05_rechaza_dte_descartado(self):
		"""Mutación que detecta: permitir marcar devolución sobre un DTE descartado."""
		name_nc = self._crear_nc_inv(108)
		frappe.set_user(self.manager_inv)
		api.cambiar_estado_dte_venta(name_nc, ESTADO_DESCARTADO, motivo="Descarte de prueba")
		with self.assertRaises(frappe.ValidationError):
			api.marcar_devolucion_dte_venta(name_nc, 1)

	def test_marcar_devolucion_05_rechaza_empresa_sin_inventario(self):
		"""Mutación que detecta: permitir marcar devolución en una 05 de una empresa sin inventario."""
		dte_nc_sin = construir_nc_venta(n=109, emisor_nit=NIT_EMPRESA_B, fecha="2026-09-10")
		name_nc_sin = ingesta_venta.ingestar_dte_venta(self.empresa_sin, dte_nc_sin)["name"]
		frappe.set_user(self.manager_sin)
		with self.assertRaises(frappe.ValidationError):
			api.marcar_devolucion_dte_venta(name_nc_sin, 1)


NIT_EMPRESA_C = "00000000000006"


def _ccf_venta_producto(
	n: int,
	emisor_nit: str,
	*,
	codigo_prod: str = "001",
	cantidad: Decimal | None = None,
	precio_uni: Decimal | None = None,
	fecha: str = "2026-09-10",
	hora: str = "10:00:00",
) -> str:
	qty = D("3") if cantidad is None else cantidad
	precio = D("10.00") if precio_uni is None else precio_uni
	sub_total = (qty * precio).quantize(D("0.01"))
	iva = (sub_total * D("0.13")).quantize(D("0.01"))
	total = (sub_total + iva).quantize(D("0.01"))
	return construir_ccf_venta(
		n=n,
		emisor_nit=emisor_nit,
		fecha=fecha,
		**{
			"identificacion.horEmi": hora,
			"cuerpoDocumento": [
				{
					"numItem": 1,
					"tipoItem": 1,
					"numeroDocumento": None,
					"codigo": codigo_prod,
					"codTributo": None,
					"descripcion": "Lomo de res",
					"cantidad": qty,
					"uniMedida": 59,
					"precioUni": precio,
					"montoDescu": D("0"),
					"ventaNoSuj": D("0"),
					"ventaExenta": D("0"),
					"ventaGravada": sub_total,
					"tributos": ["20"],
					"psv": D("0"),
					"noGravado": D("0"),
				}
			],
			"resumen.totalNoSuj": D("0"),
			"resumen.totalExenta": D("0"),
			"resumen.totalGravada": sub_total,
			"resumen.subTotalVentas": sub_total,
			"resumen.subTotal": sub_total,
			"resumen.tributos": [
				{"codigo": "20", "descripcion": "Impuesto al Valor Agregado 13%", "valor": iva}
			],
			"resumen.montoTotalOperacion": total,
			"resumen.totalPagar": total,
		},
	)


def _nc_devolucion_producto(
	n: int,
	emisor_nit: str,
	*,
	codigo_original: str,
	codigo_prod: str = "001",
	cantidad: Decimal | None = None,
	precio_uni: Decimal | None = None,
	fecha: str = "2026-09-11",
	hora: str = "11:00:00",
) -> str:
	qty = D("2") if cantidad is None else cantidad
	precio = D("10.00") if precio_uni is None else precio_uni
	sub_total = (qty * precio).quantize(D("0.01"))
	iva = (sub_total * D("0.13")).quantize(D("0.01"))
	total = (sub_total + iva).quantize(D("0.01"))
	return construir_nc_venta(
		n=n,
		emisor_nit=emisor_nit,
		fecha=fecha,
		**{
			"identificacion.horEmi": hora,
			"documentoRelacionado": [
				{
					"tipoDocumento": "03",
					"tipoGeneracion": 2,
					"numeroDocumento": codigo_original,
					"fechaEmision": "2026-09-10",
				}
			],
			"cuerpoDocumento": [
				{
					"numItem": 1,
					"tipoItem": 1,
					"numeroDocumento": codigo_original,
					"codigo": codigo_prod,
					"codTributo": None,
					"descripcion": "Lomo de res",
					"cantidad": qty,
					"uniMedida": 59,
					"precioUni": precio,
					"montoDescu": D("0"),
					"ventaNoSuj": D("0"),
					"ventaExenta": D("0"),
					"ventaGravada": sub_total,
					"tributos": ["20"],
					"noGravado": D("0"),
					"ivaPerci": D("0"),
					"ivaRete": D("0"),
					"totalIva": iva,
				}
			],
			"resumen.totalNoSuj": D("0"),
			"resumen.totalExenta": D("0"),
			"resumen.totalGravada": sub_total,
			"resumen.subTotalVentas": sub_total,
			"resumen.tributos": [
				{"codigo": "20", "descripcion": "Impuesto al Valor Agregado 13%", "valor": iva}
			],
			"resumen.totalIva": iva,
			"resumen.montoTotalOperacion": total,
			"resumen.totalPagar": total,
		},
	)


def _existencias_actuales(item_code: str, warehouse: str) -> Decimal:
	qty = frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty")
	return D(str(qty or 0))


class TestInventarioVentaParte2Integracion(IntegrationTestCase):
	"""Pruebas de integración de la Parte 2 de KF-13.1c: factura con stock, PEPS/UEPS/MA, 05, control y lote."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		instalar_campos_factura_venta()
		cls.fx = FixturesDePrueba()
		cls.items_creados: list[str] = []
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		cls.fx.registrar_documentos_cliente(*CLAVES_CLIENTES_PRUEBA)

		emp_fifo = cls.fx.empresa("VF", NIT_EMPRESA_A)
		emp_lifo = cls.fx.empresa("VL", NIT_EMPRESA_B)
		emp_ma = cls.fx.empresa("VM", NIT_EMPRESA_C)

		cls.emp_fifo, cls.abbr_fifo = emp_fifo.name, emp_fifo.abbr
		cls.emp_lifo, cls.abbr_lifo = emp_lifo.name, emp_lifo.abbr
		cls.emp_ma, cls.abbr_ma = emp_ma.name, emp_ma.abbr

		cls.cuentas_fifo = _asignar_cuentas_enlace_venta(cls.emp_fifo, cls.abbr_fifo)
		cls.cuentas_lifo = _asignar_cuentas_enlace_venta(cls.emp_lifo, cls.abbr_lifo)
		cls.cuentas_ma = _asignar_cuentas_enlace_venta(cls.emp_ma, cls.abbr_ma)

		cls.alm_fifo = _habilitar_inventario_empresa(cls.emp_fifo, cls.abbr_fifo, metodo="FIFO")
		cls.alm_lifo = _habilitar_inventario_empresa(cls.emp_lifo, cls.abbr_lifo, metodo="LIFO")
		cls.alm_ma = _habilitar_inventario_empresa(cls.emp_ma, cls.abbr_ma, metodo="Moving Average")

		for emp in (cls.emp_fifo, cls.emp_lifo, cls.emp_ma):
			cls.fx.asegurar_anio_fiscal(2026, emp)

		cls.manager_fifo = cls.fx.usuario(
			"vfm", cls.emp_fifo, "Accounts Manager", roles_adicionales=("Accounts User",)
		)
		cls.manager_lifo = cls.fx.usuario(
			"vlm", cls.emp_lifo, "Accounts Manager", roles_adicionales=("Accounts User",)
		)
		cls.manager_ma = cls.fx.usuario(
			"vmm", cls.emp_ma, "Accounts Manager", roles_adicionales=("Accounts User",)
		)
		cls.solo_manager_fifo = cls.fx.usuario("vfs", cls.emp_fifo, "Accounts Manager")

		cls.item_fifo_001 = _crear_producto_prueba(f"{cls.abbr_fifo}-001", "Lomo de res")
		cls.item_fifo_002 = _crear_producto_prueba(f"{cls.abbr_fifo}-002", "Costilla de cerdo")
		cls.item_lifo_001 = _crear_producto_prueba(f"{cls.abbr_lifo}-001", "Lomo de res")
		cls.item_ma_001 = _crear_producto_prueba(f"{cls.abbr_ma}-001", "Lomo de res")
		cls.items_creados.extend([cls.item_fifo_001, cls.item_fifo_002, cls.item_lifo_001, cls.item_ma_001])
		frappe.db.commit()

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		empresas = cls.fx.nombres_de_empresas()
		if empresas:
			borrar_facturas_venta(empresas, nombres_eliminados=cls.fx.facturas_eliminadas)
			borrar_dte_venta(empresas)
			borrar_periodos(empresas)
			borrar_accounting_periods(empresas)
			borrar_inventario_prueba(empresas, items=cls.items_creados)
		cls.fx.limpiar()
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		empresas = self.fx.nombres_de_empresas()
		borrar_facturas_venta(empresas, nombres_eliminados=self.fx.facturas_eliminadas)
		borrar_dte_venta(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)
		borrar_inventario_prueba(empresas)

	def tearDown(self):
		frappe.set_user("Administrator")

	def _cuentas_costo_e_inv(self, company: str) -> tuple[str, str]:
		vals = frappe.db.get_value(
			"Company",
			company,
			[PAPELES_POR_CLAVE["costo_venta"].campo, PAPELES_POR_CLAVE["inventario"].campo],
			as_dict=True,
		)
		return (
			vals[PAPELES_POR_CLAVE["costo_venta"].campo],
			vals[PAPELES_POR_CLAVE["inventario"].campo],
		)

	def test_ejemplo_lomo_de_res_gl_exacto_existencias_bitacora_y_posting_time(self):
		"""Mutación que detecta: omitir ``update_stock=1``, no fijar ``posting_time``, no descontar existencias o no cuadrar costo $21 en GL."""
		_ingresar_existencias(
			self.emp_fifo, self.alm_fifo, self.item_fifo_001, qty=10, rate=7.0, posting_date="2026-09-01"
		)
		dte_json = construir_fe_v2(
			n=201,
			emisor_nit=NIT_EMPRESA_A,
			fecha="2026-09-10",
			**{
				"identificacion.horEmi": "09:15:00",
				"cuerpoDocumento": [
					{
						"numItem": 1,
						"tipoItem": 1,
						"numeroDocumento": None,
						"cantidad": D("3"),
						"codigo": "001",
						"codTributo": None,
						"uniMedida": 59,
						"descripcion": "Lomo de res",
						"precioUni": D("11.30"),
						"montoDescu": D("0"),
						"ventaNoSuj": D("0"),
						"ventaExenta": D("0"),
						"ventaGravada": D("33.90"),
						"tributos": None,
						"psv": D("0"),
						"noGravado": D("0"),
						"ivaItem": D("3.90"),
					}
				],
				"resumen.totalGravada": D("33.90"),
				"resumen.subTotalVentas": D("33.90"),
				"resumen.subTotal": D("33.90"),
				"resumen.montoTotalOperacion": D("33.90"),
				"resumen.totalPagar": D("33.90"),
				"resumen.totalIva": D("3.90"),
			},
		)
		dte_name = ingesta_venta.ingestar_dte_venta(self.emp_fifo, dte_json)["name"]

		frappe.set_user(self.manager_fifo)
		creada = api.crear_factura_venta(dte_name)
		inv = frappe.get_doc(DOCTYPE_FACTURA_VENTA, creada["factura"])
		self.assertEqual(int(inv.update_stock), 1)
		self.assertEqual(int(inv.set_posting_time), 1)
		self.assertEqual(normalizar_posting_time(inv.posting_time), "09:15:00")
		inv.submit()

		cuenta_costo, cuenta_inv = self._cuentas_costo_e_inv(self.emp_fifo)
		gl = _resumen_gl_por_cuenta(inv.name)
		self.assertEqual(gl[cuenta_costo], (D("21.00"), D("0.00")))
		self.assertEqual(gl[cuenta_inv], (D("0.00"), D("21.00")))
		self.assertEqual(gl[self.cuentas_fifo["cxc_defecto"]], (D("33.90"), D("0.00")))
		self.assertEqual(gl[self.cuentas_fifo["ventas"]], (D("0.00"), D("30.00")))
		self.assertEqual(gl[self.cuentas_fifo["iva_debito_consumidor"]], (D("0.00"), D("3.90")))
		self.assertEqual(_existencias_actuales(self.item_fifo_001, self.alm_fifo), D("7"))

		dte_doc = frappe.get_doc(DOCTYPE_DTE_VENTA, dte_name)
		self.assertEqual(dte_doc.estado, "Contabilizado")
		self.assertTrue(
			any("Costo de venta contabilizado: $21.00" in (fila.motivo or "") for fila in dte_doc.bitacora)
		)

	def test_peps_ueps_y_promedio_ponderado_en_gl_exacto(self):
		"""Mutación que detecta: no respetar el método de valuación de cada empresa (PEPS $86, UEPS $94, Promedio $90)."""
		escenarios = (
			(
				self.emp_fifo,
				self.alm_fifo,
				self.item_fifo_001,
				NIT_EMPRESA_A,
				self.manager_fifo,
				211,
				D("86.00"),
			),
			(
				self.emp_lifo,
				self.alm_lifo,
				self.item_lifo_001,
				NIT_EMPRESA_B,
				self.manager_lifo,
				212,
				D("94.00"),
			),
			(self.emp_ma, self.alm_ma, self.item_ma_001, NIT_EMPRESA_C, self.manager_ma, 213, D("90.00")),
		)
		for empresa, almacen, item_code, nit, usuario, num_dte, costo_esperado in escenarios:
			with self.subTest(empresa=empresa, costo_esperado=costo_esperado):
				frappe.set_user("Administrator")
				_ingresar_existencias(
					empresa,
					almacen,
					item_code,
					qty=10,
					rate=7.0,
					posting_date="2026-09-01",
					posting_time="08:00:00",
				)
				_ingresar_existencias(
					empresa,
					almacen,
					item_code,
					qty=10,
					rate=8.0,
					posting_date="2026-09-02",
					posting_time="08:00:00",
				)
				dte_json = _ccf_venta_producto(
					num_dte, nit, codigo_prod="001", cantidad=D("12"), precio_uni=D("12.00")
				)
				dte_name = ingesta_venta.ingestar_dte_venta(empresa, dte_json)["name"]

				frappe.set_user(usuario)
				factura_name = api.crear_factura_venta(dte_name)["factura"]
				inv = frappe.get_doc(DOCTYPE_FACTURA_VENTA, factura_name)
				inv.submit()

				cuenta_costo, cuenta_inv = self._cuentas_costo_e_inv(empresa)
				gl = _resumen_gl_por_cuenta(inv.name)
				self.assertEqual(gl[cuenta_costo], (costo_esperado, D("0.00")))
				self.assertEqual(gl[cuenta_inv], (D("0.00"), costo_esperado))
				self.assertEqual(_existencias_actuales(item_code, almacen), D("8"))

	def test_nc_05_con_devolucion_revierte_costo_original_y_segunda_nc_que_supera_se_rechaza(self):
		"""Mutación que detecta: no enviar ``return_against`` en la 05, no revertir costo al original o no restar lo ya devuelto por otra 05."""
		_ingresar_existencias(
			self.emp_fifo, self.alm_fifo, self.item_fifo_001, qty=10, rate=7.0, posting_date="2026-09-01"
		)
		dte_orig = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_ccf_venta_producto(
				220, NIT_EMPRESA_A, codigo_prod="001", cantidad=D("3"), precio_uni=D("10.00")
			),
		)["name"]
		frappe.set_user(self.manager_fifo)
		fac_orig = api.crear_factura_venta(dte_orig)["factura"]
		inv_orig = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_orig)
		inv_orig.submit()
		orig_item_name = inv_orig.items[0].name
		self.assertEqual(_existencias_actuales(self.item_fifo_001, self.alm_fifo), D("7"))

		# Ingresa una capa más cara después de la venta para confirmar que la 05 vuelve al costo original ($7).
		frappe.set_user("Administrator")
		_ingresar_existencias(
			self.emp_fifo,
			self.alm_fifo,
			self.item_fifo_001,
			qty=5,
			rate=10.0,
			posting_date="2026-09-10",
			posting_time="15:00:00",
		)

		dte_nc1 = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_nc_devolucion_producto(
				221,
				NIT_EMPRESA_A,
				codigo_original=codigo(220),
				codigo_prod="001",
				cantidad=D("2"),
				precio_uni=D("10.00"),
				fecha="2026-09-11",
				hora="11:00:00",
			),
		)["name"]
		frappe.set_user(self.manager_fifo)
		api.marcar_devolucion_dte_venta(dte_nc1, 1)
		fac_nc1 = api.crear_factura_venta(dte_nc1)["factura"]
		inv_nc1 = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_nc1)
		self.assertEqual(int(inv_nc1.is_return), 1)
		self.assertEqual(int(inv_nc1.update_stock), 1)
		self.assertEqual(inv_nc1.return_against, fac_orig)
		self.assertEqual(inv_nc1.items[0].sales_invoice_item, orig_item_name)
		inv_nc1.submit()

		cuenta_costo, cuenta_inv = self._cuentas_costo_e_inv(self.emp_fifo)
		gl_nc1 = _resumen_gl_por_cuenta(inv_nc1.name)
		self.assertEqual(gl_nc1[cuenta_inv], (D("14.00"), D("0.00")))
		self.assertEqual(gl_nc1[cuenta_costo], (D("0.00"), D("14.00")))
		self.assertEqual(_existencias_actuales(self.item_fifo_001, self.alm_fifo), D("14"))

		# Segunda NC devolviendo 2 más contra la misma venta original de 3 (2 ya devueltas + 2 = 4 > 3).
		frappe.set_user("Administrator")
		dte_nc2 = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_nc_devolucion_producto(
				222,
				NIT_EMPRESA_A,
				codigo_original=codigo(220),
				codigo_prod="001",
				cantidad=D("2"),
				precio_uni=D("10.00"),
				fecha="2026-09-12",
				hora="11:00:00",
			),
		)["name"]
		frappe.set_user(self.manager_fifo)
		api.marcar_devolucion_dte_venta(dte_nc2, 1)
		vp_nc2 = api.vista_previa_partida_venta(dte_nc2)
		self.assertEqual(vp_nc2["estado"], ESTADO_INCOMPLETA)
		self.assertTrue(any("saldo pendiente" in p for p in vp_nc2["problemas"]))
		with self.assertRaises(frappe.ValidationError):
			api.crear_factura_venta(dte_nc2)

	def test_nc_05_sin_devolucion_no_mueve_existencias(self):
		"""Mutación que detecta: mover inventario en una 05 sin marca ``devolucion_producto``."""
		_ingresar_existencias(
			self.emp_fifo, self.alm_fifo, self.item_fifo_001, qty=10, rate=7.0, posting_date="2026-09-01"
		)
		dte_nc = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_nc_devolucion_producto(225, NIT_EMPRESA_A, codigo_original=codigo(999), cantidad=D("1")),
		)["name"]

		frappe.set_user(self.manager_fifo)
		fac_nc = api.crear_factura_venta(dte_nc)["factura"]
		inv_nc = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_nc)
		self.assertEqual(int(inv_nc.update_stock), 0)
		self.assertFalse(inv_nc.return_against)
		inv_nc.submit()

		sles = frappe.get_all(
			"Stock Ledger Entry",
			filters={"voucher_type": DOCTYPE_FACTURA_VENTA, "voucher_no": inv_nc.name, "is_cancelled": 0},
		)
		self.assertEqual(sles, [])
		self.assertEqual(_existencias_actuales(self.item_fifo_001, self.alm_fifo), D("10"))

	def test_control_rechaza_factura_con_fila_de_producto_alterada_a_mano(self):
		"""Mutación que detecta: permitir contabilizar una factura cuya fila de producto fue alterada manualmente."""
		_ingresar_existencias(
			self.emp_fifo, self.alm_fifo, self.item_fifo_001, qty=10, rate=7.0, posting_date="2026-09-01"
		)
		dte_name = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_ccf_venta_producto(
				230, NIT_EMPRESA_A, codigo_prod="001", cantidad=D("3"), precio_uni=D("10.00")
			),
		)["name"]

		frappe.set_user(self.manager_fifo)
		fac = api.crear_factura_venta(dte_name)["factura"]
		inv = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac)
		inv.items[0].qty = 2
		inv.items[0].rate = 15.0
		inv.save(ignore_permissions=True)

		with self.assertRaisesRegex(frappe.ValidationError, r"tiene cantidad 2") as ctx:
			inv.submit()
		self.assertIn(MENSAJE_PIE_NO_CONTABILIZO, str(ctx.exception))

	def test_cancelar_factura_devuelve_existencias_y_sincroniza_dte(self):
		"""Mutación que detecta: no revertir existencias o no devolver el DTE a «En revisión» al cancelar la factura."""
		_ingresar_existencias(
			self.emp_fifo, self.alm_fifo, self.item_fifo_001, qty=10, rate=7.0, posting_date="2026-09-01"
		)
		dte_name = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_ccf_venta_producto(
				235, NIT_EMPRESA_A, codigo_prod="001", cantidad=D("3"), precio_uni=D("10.00")
			),
		)["name"]

		frappe.set_user(self.manager_fifo)
		fac = api.crear_factura_venta(dte_name)["factura"]
		inv = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac)
		inv.submit()
		self.assertEqual(_existencias_actuales(self.item_fifo_001, self.alm_fifo), D("7"))

		inv.reload()
		inv.cancel()
		self.assertEqual(_existencias_actuales(self.item_fifo_001, self.alm_fifo), D("10"))

		dte_doc = frappe.get_doc(DOCTYPE_DTE_VENTA, dte_name)
		self.assertEqual(dte_doc.estado, ESTADO_EN_REVISION)
		self.assertFalse(dte_doc.factura_venta)

	def test_lote_en_orden_inverso_contabiliza_cronologicamente_y_refleja_peps(self):
		"""Mutación que detecta: procesar el lote en el orden seleccionado en vez de orden cronológico (PEPS)."""
		_ingresar_existencias(
			self.emp_fifo,
			self.alm_fifo,
			self.item_fifo_001,
			qty=10,
			rate=7.0,
			posting_date="2026-09-01",
			posting_time="08:00:00",
		)
		_ingresar_existencias(
			self.emp_fifo,
			self.alm_fifo,
			self.item_fifo_001,
			qty=10,
			rate=8.0,
			posting_date="2026-09-02",
			posting_time="08:00:00",
		)
		dte_temprano = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_ccf_venta_producto(
				240,
				NIT_EMPRESA_A,
				codigo_prod="001",
				cantidad=D("10"),
				precio_uni=D("12.00"),
				fecha="2026-09-10",
				hora="08:00:00",
			),
		)["name"]
		dte_tarde = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_ccf_venta_producto(
				241,
				NIT_EMPRESA_A,
				codigo_prod="001",
				cantidad=D("10"),
				precio_uni=D("12.00"),
				fecha="2026-09-10",
				hora="14:00:00",
			),
		)["name"]
		frappe.db.commit()

		frappe.set_user(self.manager_fifo)
		resultados = api.aprobar_lote_dte_venta([dte_tarde, dte_temprano])
		self.assertEqual([r["dte"] for r in resultados], [dte_temprano, dte_tarde])
		self.assertEqual(
			[r["resultado"] for r in resultados], [RESULTADO_CONTABILIZADO, RESULTADO_CONTABILIZADO]
		)

		cuenta_costo, _cuenta_inv = self._cuentas_costo_e_inv(self.emp_fifo)
		gl_temprano = _resumen_gl_por_cuenta(resultados[0]["factura"])
		gl_tarde = _resumen_gl_por_cuenta(resultados[1]["factura"])
		self.assertEqual(gl_temprano[cuenta_costo], (D("70.00"), D("0.00")))
		self.assertEqual(gl_tarde[cuenta_costo], (D("80.00"), D("0.00")))
		self.assertEqual(_existencias_actuales(self.item_fifo_001, self.alm_fifo), D("0"))

	def test_lote_omite_venta_sin_existencias_con_su_motivo(self):
		"""Mutación que detecta: no omitir en el lote un DTE con partida incompleta por existencias insuficientes."""
		_ingresar_existencias(
			self.emp_fifo, self.alm_fifo, self.item_fifo_002, qty=2, rate=5.0, posting_date="2026-09-01"
		)
		dte_insuf = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_ccf_venta_producto(
				245, NIT_EMPRESA_A, codigo_prod="002", cantidad=D("5"), precio_uni=D("10.00")
			),
		)["name"]
		frappe.db.commit()

		frappe.set_user(self.manager_fifo)
		resultados = api.aprobar_lote_dte_venta([dte_insuf])
		self.assertEqual(len(resultados), 1)
		self.assertEqual(resultados[0]["resultado"], RESULTADO_OMITIDO)
		self.assertIn("Existencias insuficientes", resultados[0]["motivo"])

	def test_usuario_solo_accounts_manager_rechaza_factura_y_lote_con_inventario(self):
		"""Mutación que detecta: no rechazar con mensaje claro a un usuario solo ``Accounts Manager`` (sin permiso ``Item`` ``read``)."""
		_ingresar_existencias(
			self.emp_fifo, self.alm_fifo, self.item_fifo_001, qty=10, rate=7.0, posting_date="2026-09-01"
		)
		dte_name = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_ccf_venta_producto(
				250, NIT_EMPRESA_A, codigo_prod="001", cantidad=D("2"), precio_uni=D("10.00")
			),
		)["name"]
		frappe.db.commit()

		frappe.set_user(self.solo_manager_fifo)
		with self.assertRaises(frappe.PermissionError) as ctx:
			api.crear_factura_venta(dte_name)
		self.assertIn(MENSAJE_SIN_PERMISO_ITEM_INVENTARIO, str(ctx.exception))
		self.assertEqual(
			frappe.db.count(DOCTYPE_FACTURA_VENTA, {"kf_dte_venta": dte_name}),
			0,
		)

		resultados = api.aprobar_lote_dte_venta([dte_name])
		self.assertEqual(len(resultados), 1)
		self.assertEqual(resultados[0]["resultado"], RESULTADO_RECHAZADO)
		self.assertEqual(resultados[0]["motivo"], MENSAJE_SIN_PERMISO_ITEM_INVENTARIO)
		self.assertEqual(
			frappe.db.count(DOCTYPE_FACTURA_VENTA, {"kf_dte_venta": dte_name}),
			0,
		)

	def test_nc_05_con_devolucion_reparte_sales_invoice_item_entre_varias_filas_y_rechaza_precio_mayor(self):
		"""Mutación que detecta: no repartir ``sales_invoice_item`` entre varias filas de la 03 original o no rechazar precio devuelto mayor."""
		_ingresar_existencias(
			self.emp_fifo, self.alm_fifo, self.item_fifo_001, qty=10, rate=7.0, posting_date="2026-09-01"
		)
		dte_orig_json = construir_ccf_venta(
			n=255,
			emisor_nit=NIT_EMPRESA_A,
			fecha="2026-09-10",
			**{
				"identificacion.horEmi": "10:00:00",
				"cuerpoDocumento": [
					{
						"numItem": 1,
						"tipoItem": 1,
						"numeroDocumento": None,
						"codigo": "001",
						"codTributo": None,
						"descripcion": "Lomo de res lote A",
						"cantidad": D("2"),
						"uniMedida": 59,
						"precioUni": D("10.00"),
						"montoDescu": D("0"),
						"ventaNoSuj": D("0"),
						"ventaExenta": D("0"),
						"ventaGravada": D("20.00"),
						"tributos": ["20"],
						"psv": D("0"),
						"noGravado": D("0"),
					},
					{
						"numItem": 2,
						"tipoItem": 1,
						"numeroDocumento": None,
						"codigo": "001",
						"codTributo": None,
						"descripcion": "Lomo de res lote B",
						"cantidad": D("3"),
						"uniMedida": 59,
						"precioUni": D("10.00"),
						"montoDescu": D("0"),
						"ventaNoSuj": D("0"),
						"ventaExenta": D("0"),
						"ventaGravada": D("30.00"),
						"tributos": ["20"],
						"psv": D("0"),
						"noGravado": D("0"),
					},
				],
				"resumen.totalNoSuj": D("0"),
				"resumen.totalExenta": D("0"),
				"resumen.totalGravada": D("50.00"),
				"resumen.subTotalVentas": D("50.00"),
				"resumen.subTotal": D("50.00"),
				"resumen.tributos": [
					{"codigo": "20", "descripcion": "Impuesto al Valor Agregado 13%", "valor": D("6.50")}
				],
				"resumen.montoTotalOperacion": D("56.50"),
				"resumen.totalPagar": D("56.50"),
			},
		)
		dte_orig = ingesta_venta.ingestar_dte_venta(self.emp_fifo, dte_orig_json)["name"]
		frappe.set_user(self.manager_fifo)
		fac_orig = api.crear_factura_venta(dte_orig)["factura"]
		inv_orig = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_orig)
		inv_orig.submit()
		sii_1, sii_2 = inv_orig.items[0].name, inv_orig.items[1].name

		# Devolución de 4 unidades: se reparte 2 a sii_1 y 2 a sii_2
		frappe.set_user("Administrator")
		dte_nc_ok = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_nc_devolucion_producto(
				256,
				NIT_EMPRESA_A,
				codigo_original=codigo(255),
				codigo_prod="001",
				cantidad=D("4"),
				precio_uni=D("10.00"),
				fecha="2026-09-11",
				hora="11:00:00",
			),
		)["name"]
		frappe.set_user(self.manager_fifo)
		api.marcar_devolucion_dte_venta(dte_nc_ok, 1)
		fac_nc_ok = api.crear_factura_venta(dte_nc_ok)["factura"]
		inv_nc_ok = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_nc_ok)
		self.assertEqual(len(inv_nc_ok.items), 2)
		self.assertEqual(inv_nc_ok.items[0].sales_invoice_item, sii_1)
		self.assertEqual(inv_nc_ok.items[0].qty, -2)
		self.assertEqual(inv_nc_ok.items[1].sales_invoice_item, sii_2)
		self.assertEqual(inv_nc_ok.items[1].qty, -2)
		inv_nc_ok.submit()

		cuenta_costo, cuenta_inv = self._cuentas_costo_e_inv(self.emp_fifo)
		gl_nc = _resumen_gl_por_cuenta(inv_nc_ok.name)
		self.assertEqual(gl_nc[cuenta_inv], (D("28.00"), D("0.00")))
		self.assertEqual(gl_nc[cuenta_costo], (D("0.00"), D("28.00")))

		# Segunda NC por la unidad restante pero a precio $12.00 > $10.00 original -> rechazada en la partida
		frappe.set_user("Administrator")
		dte_nc_cara = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_nc_devolucion_producto(
				257,
				NIT_EMPRESA_A,
				codigo_original=codigo(255),
				codigo_prod="001",
				cantidad=D("1"),
				precio_uni=D("12.00"),
				fecha="2026-09-12",
				hora="11:00:00",
			),
		)["name"]
		frappe.set_user(self.manager_fifo)
		api.marcar_devolucion_dte_venta(dte_nc_cara, 1)
		vp_cara = api.vista_previa_partida_venta(dte_nc_cara)
		self.assertEqual(vp_cara["estado"], ESTADO_INCOMPLETA)
		self.assertTrue(
			any(
				f"El precio devuelto de {self.item_fifo_001}" in p and "supera el de la venta original" in p
				for p in vp_cara["problemas"]
			)
		)
		with self.assertRaises(frappe.ValidationError):
			api.crear_factura_venta(dte_nc_cara)

	def test_nc_05_con_devolucion_en_moving_average_coincide_estimado_con_contabilizado(self):
		"""Mutación que detecta: estimar una 05 en Moving Average al costo original en vez del promedio ponderado vigente."""
		_ingresar_existencias(
			self.emp_ma,
			self.alm_ma,
			self.item_ma_001,
			qty=10,
			rate=7.0,
			posting_date="2026-09-01",
			posting_time="08:00:00",
		)
		dte_orig = ingesta_venta.ingestar_dte_venta(
			self.emp_ma,
			_ccf_venta_producto(
				260,
				NIT_EMPRESA_C,
				codigo_prod="001",
				cantidad=D("4"),
				precio_uni=D("12.00"),
				fecha="2026-09-10",
				hora="10:00:00",
			),
		)["name"]
		frappe.set_user(self.manager_ma)
		fac_orig = api.crear_factura_venta(dte_orig)["factura"]
		frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_orig).submit()

		# Quedan 6 unidades a $7.00 ($42); ingresan 6 a $11.00 ($66) -> 12 unidades a promedio $9.00.
		frappe.set_user("Administrator")
		_ingresar_existencias(
			self.emp_ma,
			self.alm_ma,
			self.item_ma_001,
			qty=6,
			rate=11.0,
			posting_date="2026-09-10",
			posting_time="15:00:00",
		)
		dte_nc = ingesta_venta.ingestar_dte_venta(
			self.emp_ma,
			_nc_devolucion_producto(
				261,
				NIT_EMPRESA_C,
				codigo_original=codigo(260),
				codigo_prod="001",
				cantidad=D("2"),
				precio_uni=D("12.00"),
				fecha="2026-09-11",
				hora="11:00:00",
			),
		)["name"]
		frappe.set_user(self.manager_ma)
		api.marcar_devolucion_dte_venta(dte_nc, 1)

		vp = api.vista_previa_partida_venta(dte_nc)
		self.assertEqual(vp["estado"], ESTADO_CUADRADA)
		por_clave = {linea["clave"]: linea for linea in vp["lineas"]}
		costo_estimado = D(por_clave["costo_venta"]["haber"])
		self.assertEqual(costo_estimado, D("18.00"))

		fac_nc = api.crear_factura_venta(dte_nc)["factura"]
		inv_nc = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_nc)
		inv_nc.submit()

		cuenta_costo, cuenta_inv = self._cuentas_costo_e_inv(self.emp_ma)
		gl_nc = _resumen_gl_por_cuenta(inv_nc.name)
		self.assertEqual(gl_nc[cuenta_inv], (costo_estimado, D("0.00")))
		self.assertEqual(gl_nc[cuenta_costo], (D("0.00"), costo_estimado))

	def test_before_submit_rechaza_update_stock_incoherente_en_factura_real(self):
		"""Mutación que detecta: permitir contabilizar una factura real cuyo ``update_stock`` se desmarcó a mano."""
		_ingresar_existencias(
			self.emp_fifo, self.alm_fifo, self.item_fifo_001, qty=10, rate=7.0, posting_date="2026-09-01"
		)
		dte_name = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_ccf_venta_producto(
				265, NIT_EMPRESA_A, codigo_prod="001", cantidad=D("2"), precio_uni=D("10.00")
			),
		)["name"]
		frappe.set_user(self.manager_fifo)
		fac = api.crear_factura_venta(dte_name)["factura"]
		inv = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac)
		inv.update_stock = 0
		inv.save(ignore_permissions=True)

		with self.assertRaisesRegex(frappe.ValidationError, r"Update Stock") as ctx:
			inv.submit()
		self.assertIn(MENSAJE_PIE_NO_CONTABILIZO, str(ctx.exception))

	def test_before_submit_rechaza_return_against_alterado_a_mano(self):
		"""Mutación que detecta: permitir contabilizar una 05 con devolución si se altera ``return_against`` a otra factura."""
		_ingresar_existencias(
			self.emp_fifo, self.alm_fifo, self.item_fifo_001, qty=10, rate=7.0, posting_date="2026-09-01"
		)
		dte_orig_1 = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_ccf_venta_producto(
				270, NIT_EMPRESA_A, codigo_prod="001", cantidad=D("3"), precio_uni=D("10.00")
			),
		)["name"]
		dte_orig_2 = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_ccf_venta_producto(
				271, NIT_EMPRESA_A, codigo_prod="001", cantidad=D("3"), precio_uni=D("10.00")
			),
		)["name"]
		frappe.set_user(self.manager_fifo)
		fac_orig_1 = api.crear_factura_venta(dte_orig_1)["factura"]
		frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_orig_1).submit()
		fac_orig_2 = api.crear_factura_venta(dte_orig_2)["factura"]
		frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_orig_2).submit()

		frappe.set_user("Administrator")
		dte_nc = ingesta_venta.ingestar_dte_venta(
			self.emp_fifo,
			_nc_devolucion_producto(
				272,
				NIT_EMPRESA_A,
				codigo_original=codigo(270),
				codigo_prod="001",
				cantidad=D("1"),
				precio_uni=D("10.00"),
			),
		)["name"]
		frappe.set_user(self.manager_fifo)
		api.marcar_devolucion_dte_venta(dte_nc, 1)
		fac_nc = api.crear_factura_venta(dte_nc)["factura"]
		inv_nc = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_nc)
		inv_nc.return_against = fac_orig_2
		inv_nc.items[0].sales_invoice_item = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac_orig_2).items[0].name
		inv_nc.save(ignore_permissions=True)

		with self.assertRaisesRegex(frappe.ValidationError, fac_orig_1) as ctx:
			inv_nc.submit()
		self.assertIn(MENSAJE_PIE_NO_CONTABILIZO, str(ctx.exception))

	def test_fe_01_varias_lineas_fila_de_ajuste_conserva_suma_exacta_en_factura_real(self):
		"""Mutación que detecta: perder centavos al repartir una FE (01) con varias líneas o no cuadrar ``net_total`` con el DTE."""
		_ingresar_existencias(
			self.emp_fifo, self.alm_fifo, self.item_fifo_001, qty=10, rate=2.0, posting_date="2026-09-01"
		)
		_ingresar_existencias(
			self.emp_fifo, self.alm_fifo, self.item_fifo_002, qty=10, rate=4.0, posting_date="2026-09-01"
		)
		dte_json = construir_fe_v2(
			n=275,
			emisor_nit=NIT_EMPRESA_A,
			fecha="2026-09-10",
			**{
				"identificacion.horEmi": "10:00:00",
				"cuerpoDocumento": [
					{
						"numItem": 1,
						"tipoItem": 1,
						"numeroDocumento": None,
						"cantidad": D("3"),
						"codigo": "001",
						"codTributo": None,
						"uniMedida": 59,
						"descripcion": "Lomo de res",
						"precioUni": D("3.3333"),
						"montoDescu": D("0"),
						"ventaNoSuj": D("0"),
						"ventaExenta": D("0"),
						"ventaGravada": D("10.00"),
						"tributos": None,
						"psv": D("0"),
						"noGravado": D("0"),
						"ivaItem": D("1.15"),
					},
					{
						"numItem": 2,
						"tipoItem": 1,
						"numeroDocumento": None,
						"cantidad": D("3"),
						"codigo": "002",
						"codTributo": None,
						"uniMedida": 59,
						"descripcion": "Costilla de cerdo",
						"precioUni": D("3.6667"),
						"montoDescu": D("0"),
						"ventaNoSuj": D("0"),
						"ventaExenta": D("0"),
						"ventaGravada": D("11.00"),
						"tributos": None,
						"psv": D("0"),
						"noGravado": D("0"),
						"ivaItem": D("1.27"),
					},
				],
				"resumen.totalGravada": D("21.00"),
				"resumen.subTotalVentas": D("21.00"),
				"resumen.subTotal": D("21.00"),
				"resumen.montoTotalOperacion": D("21.00"),
				"resumen.totalPagar": D("21.00"),
				"resumen.totalIva": D("2.42"),
			},
		)
		dte_name = ingesta_venta.ingestar_dte_venta(self.emp_fifo, dte_json)["name"]
		frappe.set_user(self.manager_fifo)
		fac = api.crear_factura_venta(dte_name)["factura"]
		inv = frappe.get_doc(DOCTYPE_FACTURA_VENTA, fac)
		self.assertEqual(len(inv.items), 3)
		self.assertEqual(inv.items[2].item_name, CONCEPTO_AJUSTE_VENTAS)
		self.assertEqual(D(str(inv.items[2].rate)).quantize(D("0.01")), D("0.04"))
		self.assertEqual(D(str(inv.net_total)).quantize(D("0.01")), D("18.58"))
		self.assertEqual(D(str(inv.grand_total)).quantize(D("0.01")), D("21.00"))
		inv.submit()
