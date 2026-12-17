"""Pruebas de integración de los libros de ventas a contribuyentes y a consumidor final (KF-13.2 parte 1).

Se ejecutan contra MariaDB vía ``bench --site kf.localhost run-tests``.
Usa ``FixturesDePrueba`` con token propio y limpia únicamente lo que crea.
"""

from __future__ import annotations

from decimal import Decimal

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv.bandeja.reglas import (
	ESTADO_APROBADO,
	ESTADO_CONTABILIZADO,
	ESTADO_DESCARTADO,
	ESTADO_EN_REVISION,
)
from kontaflow_sv.ingesta import servicio_venta as ingesta_venta
from kontaflow_sv.kontaflow_sv.report.libro_de_ventas_a_consumidor_final import (
	libro_de_ventas_a_consumidor_final as reporte_consumidor,
)
from kontaflow_sv.kontaflow_sv.report.libro_de_ventas_a_contribuyentes import (
	libro_de_ventas_a_contribuyentes as reporte_contribuyentes,
)
from kontaflow_sv.libro_ventas.consulta import (
	DOCTYPE,
	MODO_BORRADOR,
	MODO_DEFINITIVO,
	consultar_dte_libro_ventas,
)
from kontaflow_sv.libro_ventas.vista_previa import vista_previa_consumidor, vista_previa_contribuyentes
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.tests.fixtures import FixturesDePrueba, forzar_estado_periodo
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte_venta,
	borrar_periodos,
)
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B
from kontaflow_sv.tests.utilidades_venta import (
	CLAVES_CLIENTES_PRUEBA,
	construir_ccf_venta_con_percepcion_y_retenciones,
	construir_fe_v2,
	construir_fex_v3,
	construir_nc_venta,
	construir_nd_venta,
)

D = Decimal


class TestLibroVentasIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		cls.fx.registrar_documentos_cliente(*CLAVES_CLIENTES_PRUEBA)
		a = cls.fx.empresa("LVA", NIT_EMPRESA_A)
		b = cls.fx.empresa("LVB", NIT_EMPRESA_B)
		cls.empresa_a = a.name
		cls.empresa_b = b.name
		cls.gerente_a = cls.fx.usuario("lvga", cls.empresa_a, "Accounts Manager")
		cls.contador_a = cls.fx.usuario("lvca", cls.empresa_a, "Accounts User")
		cls.sistema_a = cls.fx.usuario("lvsa", cls.empresa_a, "System Manager")
		cls.compras_a = cls.fx.usuario("lvpa", cls.empresa_a, "Purchase User")
		cls.gerente_b = cls.fx.usuario("lvgb", cls.empresa_b, "Accounts Manager")

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		cls.fx.limpiar()
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		empresas = self.fx.nombres_de_empresas()
		borrar_dte_venta(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	def tearDown(self):
		frappe.set_user("Administrator")

	def _ingestar(self, texto_json: str, *, empresa: str | None = None, estado: str | None = None) -> str:
		emp = empresa or self.empresa_a
		nombre = ingesta_venta.ingestar_dte_venta(emp, texto_json)["name"]
		if estado is not None:
			frappe.db.set_value(DOCTYPE, nombre, "estado", estado, update_modified=False)
		return nombre

	def _periodo(self, anio: int, mes: int, *, empresa: str | None = None) -> str:
		return periodo_servicio.periodo_de(empresa or self.empresa_a, anio, mes)["name"]

	def test_modo_definitivo_solo_contabilizados_y_borrador_excluye_descartados(self):
		"""Mutación que detecta: incluir DTE no contabilizados en Definitivo o incluir descartados en Borrador."""
		d_rec = self._ingestar(construir_fe_v2(1, NIT_EMPRESA_A, fecha="2026-09-04"))
		d_rev = self._ingestar(
			construir_fe_v2(2, NIT_EMPRESA_A, fecha="2026-09-04"),
			estado=ESTADO_EN_REVISION,
		)
		d_apr = self._ingestar(
			construir_ccf_venta_con_percepcion_y_retenciones(3, NIT_EMPRESA_A, fecha="2026-09-05"),
			estado=ESTADO_APROBADO,
		)
		d_cont = self._ingestar(
			construir_ccf_venta_con_percepcion_y_retenciones(4, NIT_EMPRESA_A, fecha="2026-09-06"),
			estado=ESTADO_CONTABILIZADO,
		)
		d_desc = self._ingestar(
			construir_nd_venta(5, NIT_EMPRESA_A, fecha="2026-09-07"),
			estado=ESTADO_DESCARTADO,
		)

		septiembre = frappe.db.get_value(DOCTYPE, d_cont, "periodo")

		definitivos = [
			r.name for r in consultar_dte_libro_ventas(self.empresa_a, septiembre, MODO_DEFINITIVO)
		]
		borradores = [r.name for r in consultar_dte_libro_ventas(self.empresa_a, septiembre, MODO_BORRADOR)]

		self.assertEqual(definitivos, [d_cont])
		self.assertCountEqual(borradores, [d_rec, d_rev, d_apr, d_cont])
		self.assertNotIn(d_desc, borradores)

	def test_permisos_por_empresa_y_periodo_de_otra_empresa_rechazados(self):
		"""Mutación que detecta: omitir la comprobación de permisos de empresa/DocType o revelar si un período ajeno existe."""
		periodo_a = self._periodo(2026, 9, empresa=self.empresa_a)
		periodo_b = self._periodo(2026, 9, empresa=self.empresa_b)
		inexistente = f"NO-EXISTE-{self.fx.token}"

		# Usuario de empresa B no tiene acceso a empresa A
		frappe.set_user(self.gerente_b)
		with self.assertRaises(frappe.PermissionError):
			consultar_dte_libro_ventas(self.empresa_a, periodo_a, MODO_DEFINITIVO)

		# Usuario sin permiso de lectura en KontaFlow DTE Venta es rechazado
		frappe.set_user(self.compras_a)
		with self.assertRaises(frappe.PermissionError):
			consultar_dte_libro_ventas(self.empresa_a, periodo_a, MODO_DEFINITIVO)

		# Período de otra empresa e inexistente dan exactamente el mismo ValidationError
		mensajes = set()
		for usuario in (self.gerente_a, self.contador_a, self.sistema_a):
			frappe.set_user(usuario)
			for periodo in (periodo_b, inexistente):
				with self.subTest(usuario=usuario, periodo=periodo):
					with self.assertRaises(frappe.ValidationError) as cm:
						consultar_dte_libro_ventas(self.empresa_a, periodo, MODO_DEFINITIVO)
					self.assertNotIsInstance(cm.exception, frappe.PermissionError)
					mensajes.add(str(cm.exception))
		self.assertEqual(mensajes, {"El período indicado no corresponde a la empresa."})

	def test_dte_fuera_de_periodo_entra_en_el_periodo_asignado_con_observacion(self):
		"""Mutación que detecta: filtrar por ``fecha_emision`` en lugar de ``periodo`` o perder la observación fuera de período."""
		agosto = self._periodo(2026, 8)
		forzar_estado_periodo(agosto, "Cerrado")
		dte = self._ingestar(
			construir_ccf_venta_con_percepcion_y_retenciones(10, NIT_EMPRESA_A, fecha="2026-08-20"),
			estado=ESTADO_CONTABILIZADO,
		)
		septiembre = frappe.db.get_value(DOCTYPE, dte, "periodo")
		self.assertEqual(septiembre, self._periodo(2026, 9))

		self.assertEqual(vista_previa_contribuyentes(self.empresa_a, agosto, MODO_DEFINITIVO)["filas"], [])
		vp = vista_previa_contribuyentes(self.empresa_a, septiembre, MODO_DEFINITIVO)
		self.assertEqual(len(vp["filas"]), 1)
		self.assertEqual(vp["filas"][0]["observacion"], "Emitido en agosto 2026: fuera de período")

	def test_reportes_devuelven_columnas_filas_y_resumen_con_todos_los_tipos(self):
		"""Mutación que detecta: romper la salida de los dos Script Reports o desalinear el resumen entre ambos libros."""
		# 01 (FE): gravada 28.25 (IVA incluido 3.25 -> neto 25.00), ivaRete 0
		self._ingestar(
			construir_fe_v2(11, NIT_EMPRESA_A, fecha="2026-09-04"),
			estado=ESTADO_CONTABILIZADO,
		)
		# 03 (CCF): gravada 200.00, iva 26.00, iva_retenido 2.00, iva_percibido 2.00 -> monto_total 226.00
		self._ingestar(
			construir_ccf_venta_con_percepcion_y_retenciones(12, NIT_EMPRESA_A, fecha="2026-09-05"),
			estado=ESTADO_CONTABILIZADO,
		)
		# 05 (NC): gravada -100.00, iva -13.00 -> monto_total -113.00
		self._ingestar(
			construir_nc_venta(13, NIT_EMPRESA_A, fecha="2026-09-06"),
			estado=ESTADO_CONTABILIZADO,
		)
		# 06 (ND): gravada +100.00, iva +13.00 -> monto_total +113.00
		self._ingestar(
			construir_nd_venta(14, NIT_EMPRESA_A, fecha="2026-09-07"),
			estado=ESTADO_CONTABILIZADO,
		)
		# 11 (FEX): monto_total_operacion 275.00 -> exportaciones 275.00
		self._ingestar(
			construir_fex_v3(15, NIT_EMPRESA_A, fecha="2026-09-08"),
			estado=ESTADO_CONTABILIZADO,
		)

		septiembre = self._periodo(2026, 9)
		filtros = {"company": self.empresa_a, "periodo": septiembre, "modo": MODO_DEFINITIVO}

		# Reporte de Contribuyentes (03, 05, 06) + fila Total del mes + resumen de operaciones
		cols_c, filas_c, msg_c, _chart_c, summary_c = reporte_contribuyentes.execute(filtros)
		self.assertEqual(len(cols_c), 19)
		self.assertEqual(len(filas_c), 4)  # 3 DTE + 1 Total del mes
		self.assertEqual(filas_c[-1]["receptor_nombre"], "Total del mes")
		# Signo por fila: la 05 resta y la 06 suma (los totales solos no distinguen un intercambio de signos).
		por_tipo = {f["numero_control"].split("-")[1]: f for f in filas_c[:-1]}
		self.assertEqual(por_tipo["05"]["ventas_gravadas"], D("-100.00"))
		self.assertEqual(por_tipo["05"]["debito_fiscal"], D("-13.00"))
		self.assertEqual(por_tipo["06"]["ventas_gravadas"], D("100.00"))
		self.assertEqual(por_tipo["06"]["debito_fiscal"], D("13.00"))
		# Contribuyentes: gravada 200 - 100 + 100 = 200; débito 26 - 13 + 13 = 26; retenido 2; percibido 2; monto 226
		self.assertEqual(filas_c[-1]["ventas_gravadas"], D("200.00"))
		self.assertEqual(filas_c[-1]["debito_fiscal"], D("26.00"))
		self.assertEqual(filas_c[-1]["iva_retenido"], D("2.00"))
		self.assertEqual(filas_c[-1]["iva_percibido"], D("2.00"))
		self.assertEqual(filas_c[-1]["monto_total"], D("226.00"))

		# Resumen en el reporte: total operaciones = 200 (contrib) + 25 (cons neto) + 275 (exp) = 500.00
		# Débito fiscal total = 26.00 + 3.25 = 29.25
		self.assertIn("Resumen de operaciones", msg_c)
		self.assertIn("500.00", msg_c)
		self.assertIn("29.25", msg_c)
		por_etiqueta = {item["label"]: item["value"] for item in summary_c}
		self.assertEqual(por_etiqueta["Total de operaciones del período"], 500.0)
		self.assertEqual(por_etiqueta["Débito fiscal"], 29.25)
		self.assertEqual(por_etiqueta["IVA retenido"], 2.0)
		self.assertEqual(por_etiqueta["IVA percibido"], 2.0)

		# Reporte de Consumidor Final (01 y 11) + fila Total del mes
		cols_f, filas_f, _msg_f = reporte_consumidor.execute(filtros)
		self.assertEqual(len(cols_f), 12)
		self.assertEqual(len(filas_f), 3)  # 1 grupo FE + 1 grupo FEX + 1 Total del mes
		self.assertEqual(filas_f[-1]["caja_sistema"], "Total del mes")
		self.assertEqual(filas_f[-1]["cantidad_documentos"], 2)
		self.assertEqual(filas_f[-1]["ventas_gravadas"], D("28.25"))
		self.assertEqual(filas_f[-1]["exportaciones"], D("275.00"))
		self.assertEqual(filas_f[-1]["total_ventas_propias"], D("303.25"))
		self.assertEqual(filas_f[-1]["ventas_terceros"], D("0.00"))

		# Consistencia con la vista previa de consumidor
		vp_cons = vista_previa_consumidor(self.empresa_a, septiembre, MODO_DEFINITIVO)
		self.assertEqual(vp_cons["iva_01"], D("3.25"))
