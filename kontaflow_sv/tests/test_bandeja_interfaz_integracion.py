"""Pruebas de integración de los cambios de esquema de KF-27.2 (sin commit, sin restos).

Se ejecutan contra MariaDB vía ``bench --site kf.localhost run-tests`` tras ``bench migrate``.
"""

from __future__ import annotations

from decimal import Decimal

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv.ingesta import servicio as ingesta_servicio
from kontaflow_sv.tests.fixtures import FixturesDePrueba, ccf_con_importes
from kontaflow_sv.tests.limpieza import borrar_accounting_periods, borrar_dte, borrar_periodos
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A

DOCTYPE_DTE = "KontaFlow DTE Compra"
DOCTYPE_DTE_ITEM = "KontaFlow DTE Compra Item"
DOCTYPE_PERIODO = "KontaFlow Periodo"
D = Decimal

CAMPOS_IMPORTE_ITEM: tuple[str, ...] = (
	"precio_uni",
	"monto_descu",
	"venta_no_suj",
	"venta_exenta",
	"venta_gravada",
	"no_gravado",
)


class TestBandejaInterfazIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		a = cls.fx.empresa("BI", NIT_EMPRESA_A)
		cls.empresa_a = a.name

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		cls.fx.limpiar()

	def setUp(self):
		frappe.set_user("Administrator")
		empresas = self.fx.nombres_de_empresas()
		borrar_dte(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	def tearDown(self):
		frappe.set_user("Administrator")

	def test_columnas_item_conservan_decimal_21_8_y_sus_decimales(self):
		"""Mutación que detecta: perder precisión decimal al cambiar Float por Currency en ítems."""
		meta = frappe.get_meta(DOCTYPE_DTE_ITEM)
		for campo in CAMPOS_IMPORTE_ITEM:
			with self.subTest(campo=campo):
				self.assertEqual(meta.get_field(campo).fieldtype, "Currency")
		self.assertEqual(meta.get_field("cantidad").fieldtype, "Float")

		columnas_db = {
			fila["Field"]: str(fila["Type"]).lower()
			for fila in frappe.db.sql(f"DESCRIBE `tab{DOCTYPE_DTE_ITEM}`", as_dict=True)
		}
		for campo in (*CAMPOS_IMPORTE_ITEM, "cantidad"):
			with self.subTest(columna=campo):
				self.assertEqual(columnas_db.get(campo), "decimal(21,8)")

		esperados = {
			"precio_uni": D("33.33333333"),
			"monto_descu": D("0.12345678"),
			"venta_no_suj": D("0.98765432"),
			"venta_exenta": D("1.23456789"),
			"venta_gravada": D("99.87654321"),
			"no_gravado": D("2.34567891"),
		}
		texto_dte = ccf_con_importes(
			1,
			"2025-05-10",
			gravada="99.88",
			exenta="1.23",
			no_suj="0.99",
			receptor_nit=NIT_EMPRESA_A,
			**{
				"cuerpoDocumento.0.cantidad": D("3"),
				"cuerpoDocumento.0.precioUni": esperados["precio_uni"],
				"cuerpoDocumento.0.montoDescu": esperados["monto_descu"],
				"cuerpoDocumento.0.ventaNoSuj": esperados["venta_no_suj"],
				"cuerpoDocumento.0.ventaExenta": esperados["venta_exenta"],
				"cuerpoDocumento.0.ventaGravada": esperados["venta_gravada"],
				"cuerpoDocumento.0.noGravado": esperados["no_gravado"],
			},
		)
		resultado = ingesta_servicio.ingestar_dte_compra(self.empresa_a, texto_dte)
		doc = frappe.get_doc(DOCTYPE_DTE, resultado["name"])
		self.assertEqual(len(doc.items), 1)
		item = doc.items[0]

		filas_sql = frappe.db.sql(
			f"SELECT CAST(`precio_uni` AS CHAR) AS `precio_uni`, "
			f"CAST(`monto_descu` AS CHAR) AS `monto_descu`, "
			f"CAST(`venta_no_suj` AS CHAR) AS `venta_no_suj`, "
			f"CAST(`venta_exenta` AS CHAR) AS `venta_exenta`, "
			f"CAST(`venta_gravada` AS CHAR) AS `venta_gravada`, "
			f"CAST(`no_gravado` AS CHAR) AS `no_gravado` "
			f"FROM `tab{DOCTYPE_DTE_ITEM}` WHERE `name` = %(name)s",
			{"name": item.name},
			as_dict=True,
		)
		self.assertEqual(len(filas_sql), 1)
		fila_sql = filas_sql[0]

		for campo, esperado in esperados.items():
			with self.subTest(campo=campo):
				self.assertEqual(D(fila_sql[campo]), esperado)
				self.assertAlmostEqual(float(getattr(item, campo)), float(esperado), places=8)

	def test_periodo_tiene_show_title_field_in_link_activo_en_meta(self):
		"""Mutación que detecta: no migrar show_title_field_in_link en KontaFlow Periodo."""
		meta = frappe.get_meta(DOCTYPE_PERIODO)
		self.assertEqual(meta.title_field, "titulo")
		self.assertEqual(int(meta.show_title_field_in_link or 0), 1)
