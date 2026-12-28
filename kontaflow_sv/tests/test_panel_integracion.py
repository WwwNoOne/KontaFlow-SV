"""Pruebas de integración (con MariaDB) del Panel del despacho (KF-26).

Se ejecutan vía ``bench --site kf.localhost run-tests --module kontaflow_sv.tests.test_panel_integracion``.
Usa ``FixturesDePrueba`` con token propio y limpia únicamente lo que crea.
"""

from __future__ import annotations

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.anexos_f07.renta import CAMPO_RENTA_TIPO_INGRESO
from kontaflow_sv.bandeja.reglas import (
	ESTADO_APROBADO,
	ESTADO_CONTABILIZADO,
	ESTADO_DESCARTADO,
	ESTADO_EN_REVISION,
	ESTADO_RECIBIDO,
	ESTADOS_POR_REVISAR,
)
from kontaflow_sv.ingesta import servicio as ingesta_compra
from kontaflow_sv.ingesta import servicio_venta as ingesta_venta
from kontaflow_sv.ingesta.dte_venta import DOCTYPE_DTE_VENTA
from kontaflow_sv.panel.reglas import (
	ESTADOS_EXCLUIDOS_ADVERTENCIAS,
	TEXTO_AL_DIA,
	TEXTO_SIN_MOVIMIENTOS,
)
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.periodo.reglas import (
	ESTADO_ABIERTO,
	ESTADO_CERRADO,
	ESTADO_DECLARADO,
)
from kontaflow_sv.periodo.reglas import (
	ESTADO_EN_REVISION as ESTADO_PERIODO_EN_REVISION,
)
from kontaflow_sv.tests.fixtures import (
	FixturesDePrueba,
	ccf_con_importes,
	forzar_estado_periodo,
	marcar_dte_contabilizado_para_prueba,
)
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte,
	borrar_dte_venta,
	borrar_facturas_compra,
	borrar_facturas_venta,
	borrar_periodos,
)
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B, NIT_PROVEEDOR
from kontaflow_sv.tests.utilidades_venta import CLAVES_CLIENTES_PRUEBA, construir_fe_v2

DOCTYPE_DTE_COMPRA = "KontaFlow DTE Compra"
DOCTYPE_PERIODO = "KontaFlow Periodo"
CLASIF_GASTO = (
	"1 - Gravada",
	"2 - Gasto",
	"2 - Comercio",
	"2 - Gastos de administración sin donación",
)
TIPO_ING_COMERCIAL = "3 - Actividades Comerciales"
NIT_EMPRESA_C = "00000000000006"
NIT_EMPRESA_D = "00000000000007"


class TestPanelDespachoIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		cls.fx.registrar_documentos_cliente(*CLAVES_CLIENTES_PRUEBA)
		cls.fx.registrar_documentos_proveedor(NIT_PROVEEDOR, "000000001")

		a = cls.fx.empresa("PNLA", NIT_EMPRESA_A, clasificacion=CLASIF_GASTO)
		b = cls.fx.empresa("PNLB", NIT_EMPRESA_B, clasificacion=CLASIF_GASTO)
		cls.empresa_a = a.name
		cls.empresa_b = b.name
		cls.fx.asegurar_anio_fiscal(2025, cls.empresa_a)
		cls.fx.asegurar_anio_fiscal(2025, cls.empresa_b)
		frappe.db.set_value("Company", cls.empresa_a, CAMPO_RENTA_TIPO_INGRESO, TIPO_ING_COMERCIAL)
		frappe.db.set_value("Company", cls.empresa_b, CAMPO_RENTA_TIPO_INGRESO, TIPO_ING_COMERCIAL)

		cls.contador_a = cls.fx.usuario("pnlca", cls.empresa_a, "Accounts User")
		cls.gerente_b = cls.fx.usuario("pnlgb", cls.empresa_b, "Accounts Manager")

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		cls.fx.limpiar()
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(self.fx.registrar_proveedores_de_empresas)
		self.addCleanup(self.fx.registrar_clientes_de_empresas)
		self.addCleanup(frappe.set_user, "Administrator")
		self.fx.registrar_proveedores_de_empresas()
		self.fx.registrar_clientes_de_empresas()
		empresas = self.fx.nombres_de_empresas()
		borrar_facturas_compra(empresas)
		borrar_facturas_venta(empresas)
		borrar_dte(empresas)
		borrar_dte_venta(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	def _fila_de(self, respuesta: dict, empresa: str) -> dict:
		for fila in respuesta["filas"]:
			if fila["company"] == empresa:
				return fila
		self.fail(f"No se encontró la empresa {empresa} en el panel")

	def test_contadores_coinciden_con_conteo_directo(self):
		# Empresa A en 2025-10: compras en todos los estados + advertencias (activas y en contabilizado/descartado)
		c1 = ingesta_compra.ingestar_dte_compra(
			self.empresa_a,
			ccf_con_importes(101, "2025-10-05", gravada="100.00", receptor_nit=NIT_EMPRESA_A),
		)["name"]
		c2 = ingesta_compra.ingestar_dte_compra(
			self.empresa_a,
			ccf_con_importes(102, "2025-10-06", gravada="100.00", iva="10.00", receptor_nit=NIT_EMPRESA_A),
		)["name"]
		c3 = ingesta_compra.ingestar_dte_compra(
			self.empresa_a,
			ccf_con_importes(103, "2025-10-07", gravada="50.00", receptor_nit=NIT_EMPRESA_A),
		)["name"]
		c4 = ingesta_compra.ingestar_dte_compra(
			self.empresa_a,
			ccf_con_importes(104, "2025-10-08", gravada="80.00", iva="9.00", receptor_nit=NIT_EMPRESA_A),
		)["name"]
		c5 = ingesta_compra.ingestar_dte_compra(
			self.empresa_a,
			ccf_con_importes(105, "2025-10-09", gravada="60.00", iva="5.00", receptor_nit=NIT_EMPRESA_A),
		)["name"]

		frappe.db.set_value(DOCTYPE_DTE_COMPRA, c1, "estado", ESTADO_RECIBIDO, update_modified=False)
		frappe.db.set_value(DOCTYPE_DTE_COMPRA, c2, "estado", ESTADO_EN_REVISION, update_modified=False)
		frappe.db.set_value(DOCTYPE_DTE_COMPRA, c3, "estado", ESTADO_APROBADO, update_modified=False)
		marcar_dte_contabilizado_para_prueba(c4)
		frappe.db.set_value(DOCTYPE_DTE_COMPRA, c5, "estado", ESTADO_DESCARTADO, update_modified=False)

		# Ventas en empresa A: 1 Recibido, 1 Aprobado con advertencia
		v1 = ingesta_venta.ingestar_dte_venta(
			self.empresa_a,
			construir_fe_v2(201, emisor_nit=NIT_EMPRESA_A, fecha="2025-10-10"),
		)["name"]
		v2 = ingesta_venta.ingestar_dte_venta(
			self.empresa_a,
			construir_fe_v2(202, emisor_nit=NIT_EMPRESA_A, fecha="2025-10-11"),
		)["name"]
		frappe.db.set_value(DOCTYPE_DTE_VENTA, v1, "estado", ESTADO_RECIBIDO, update_modified=False)
		frappe.db.set_value(
			DOCTYPE_DTE_VENTA,
			v2,
			{"estado": ESTADO_APROBADO, "advertencias": "Observación de prueba"},
			update_modified=False,
		)

		# Empresa B en 2025-10: 1 compra Recibido, 1 venta En revisión
		ingesta_compra.ingestar_dte_compra(
			self.empresa_b,
			ccf_con_importes(301, "2025-10-12", gravada="40.00", receptor_nit=NIT_EMPRESA_B),
		)
		vb1 = ingesta_venta.ingestar_dte_venta(
			self.empresa_b,
			construir_fe_v2(302, emisor_nit=NIT_EMPRESA_B, fecha="2025-10-13"),
		)["name"]
		frappe.db.set_value(DOCTYPE_DTE_VENTA, vb1, "estado", ESTADO_EN_REVISION, update_modified=False)

		res = api.panel_despacho("2025-10")
		self.assertEqual(res["mes"], "2025-10")

		for empresa in (self.empresa_a, self.empresa_b):
			fila = self._fila_de(res, empresa)
			periodo = fila["periodo"]
			self.assertTrue(fila["tiene_periodo"])

			esperado_c_rev = frappe.db.count(
				DOCTYPE_DTE_COMPRA,
				{"company": empresa, "periodo": periodo, "estado": ["in", list(ESTADOS_POR_REVISAR)]},
			)
			esperado_c_cont = frappe.db.count(
				DOCTYPE_DTE_COMPRA,
				{"company": empresa, "periodo": periodo, "estado": ESTADO_APROBADO},
			)
			esperado_v_rev = frappe.db.count(
				DOCTYPE_DTE_VENTA,
				{"company": empresa, "periodo": periodo, "estado": ["in", list(ESTADOS_POR_REVISAR)]},
			)
			esperado_v_cont = frappe.db.count(
				DOCTYPE_DTE_VENTA,
				{"company": empresa, "periodo": periodo, "estado": ESTADO_APROBADO},
			)
			esperado_adv_c = int(
				frappe.db.sql(
					f"SELECT COUNT(*) FROM `tab{DOCTYPE_DTE_COMPRA}` "
					"WHERE `company` = %s AND `periodo` = %s AND `estado` NOT IN %s "
					"AND TRIM(IFNULL(`advertencias`, '')) != ''",
					(empresa, periodo, tuple(ESTADOS_EXCLUIDOS_ADVERTENCIAS)),
				)[0][0]
			)
			esperado_adv_v = int(
				frappe.db.sql(
					f"SELECT COUNT(*) FROM `tab{DOCTYPE_DTE_VENTA}` "
					"WHERE `company` = %s AND `periodo` = %s AND `estado` NOT IN %s "
					"AND TRIM(IFNULL(`advertencias`, '')) != ''",
					(empresa, periodo, tuple(ESTADOS_EXCLUIDOS_ADVERTENCIAS)),
				)[0][0]
			)

			self.assertEqual(fila["compras_por_revisar"], esperado_c_rev)
			self.assertEqual(fila["compras_por_contabilizar"], esperado_c_cont)
			self.assertEqual(fila["ventas_por_revisar"], esperado_v_rev)
			self.assertEqual(fila["ventas_por_contabilizar"], esperado_v_cont)
			self.assertEqual(fila["advertencias_compra"], esperado_adv_c)
			self.assertEqual(fila["advertencias_venta"], esperado_adv_v)
			self.assertEqual(fila["con_advertencias"], esperado_adv_c + esperado_adv_v)

		fila_a = self._fila_de(res, self.empresa_a)
		self.assertEqual(fila_a["compras_por_revisar"], 2)
		self.assertEqual(fila_a["compras_por_contabilizar"], 1)
		self.assertEqual(fila_a["ventas_por_revisar"], 1)
		self.assertEqual(fila_a["ventas_por_contabilizar"], 1)
		self.assertEqual(fila_a["advertencias_compra"], 1)
		self.assertEqual(fila_a["advertencias_venta"], 1)
		self.assertEqual(fila_a["con_advertencias"], 2)

	def test_empresa_sin_periodo_no_crea_periodo(self):
		res = api.panel_despacho("2025-10")
		fila_a = self._fila_de(res, self.empresa_a)

		self.assertFalse(fila_a["tiene_periodo"])
		self.assertIsNone(fila_a["periodo"])
		self.assertEqual(fila_a["periodo_estado"], TEXTO_SIN_MOVIMIENTOS)
		self.assertEqual(fila_a["compras_por_revisar"], 0)
		self.assertEqual(fila_a["compras_por_contabilizar"], 0)
		self.assertEqual(fila_a["ventas_por_revisar"], 0)
		self.assertEqual(fila_a["ventas_por_contabilizar"], 0)
		self.assertEqual(fila_a["con_advertencias"], 0)
		self.assertEqual(fila_a["meses_atrasados"]["texto"], TEXTO_AL_DIA)

		self.assertFalse(
			frappe.db.exists(DOCTYPE_PERIODO, {"company": self.empresa_a, "anio": 2025, "mes": 10})
		)

	def test_permisos_user_permission_aislan_empresas_y_impuestos(self):
		periodo_a = periodo_servicio.periodo_de(self.empresa_a, 2025, 10)["name"]
		periodo_b = periodo_servicio.periodo_de(self.empresa_b, 2025, 10)["name"]

		frappe.set_user(self.contador_a)
		res = api.panel_despacho("2025-10")
		empresas_visibles = {fila["company"] for fila in res["filas"]}
		self.assertIn(self.empresa_a, empresas_visibles)
		self.assertNotIn(self.empresa_b, empresas_visibles)

		imp_a = api.panel_despacho_impuestos(periodo_a)
		self.assertEqual(imp_a["periodo"], periodo_a)

		with self.assertRaises(frappe.PermissionError):
			api.panel_despacho_impuestos(periodo_b)

	def test_meses_atrasados_solo_cuenta_anteriores_pendientes(self):
		p_jul = periodo_servicio.periodo_de(self.empresa_a, 2025, 7)["name"]
		p_ago = periodo_servicio.periodo_de(self.empresa_a, 2025, 8)["name"]
		p_sep = periodo_servicio.periodo_de(self.empresa_a, 2025, 9)["name"]
		p_oct = periodo_servicio.periodo_de(self.empresa_a, 2025, 10)["name"]
		p_nov = periodo_servicio.periodo_de(self.empresa_a, 2025, 11)["name"]

		forzar_estado_periodo(p_jul, ESTADO_CERRADO)
		forzar_estado_periodo(p_ago, ESTADO_ABIERTO)
		forzar_estado_periodo(p_sep, ESTADO_DECLARADO)
		forzar_estado_periodo(p_oct, ESTADO_PERIODO_EN_REVISION)
		forzar_estado_periodo(p_nov, ESTADO_ABIERTO)

		res = api.panel_despacho("2025-10")
		fila_a = self._fila_de(res, self.empresa_a)
		atrasados = fila_a["meses_atrasados"]
		self.assertEqual(atrasados["sin_declarar"], 1)
		self.assertEqual(atrasados["sin_cerrar"], 1)
		self.assertEqual(atrasados["total"], 2)
		self.assertFalse(atrasados["al_dia"])
		self.assertEqual(atrasados["texto"], "1 sin declarar · 1 sin cerrar")

	def test_panel_despacho_impuestos_coincide_con_estado_impuestos_periodo(self):
		# Caso 1: sin remanente indicado -> bloqueo «Falta remanente»
		dte_c = ingesta_compra.ingestar_dte_compra(
			self.empresa_a,
			ccf_con_importes(401, "2025-10-05", gravada="100.00", receptor_nit=NIT_EMPRESA_A),
		)["name"]
		marcar_dte_contabilizado_para_prueba(dte_c)
		periodo_rem = frappe.db.get_value(DOCTYPE_DTE_COMPRA, dte_c, "periodo")

		frappe.set_user(self.contador_a)
		esperado = api.estado_impuestos_periodo(periodo_rem)
		obtenido = api.panel_despacho_impuestos(periodo_rem)

		self.assertEqual(obtenido["periodo"], esperado["periodo"])
		self.assertEqual(obtenido["company"], esperado["company"])
		self.assertEqual(obtenido["resumen"], esperado["resumen"])
		self.assertEqual(obtenido["remanente"], esperado["remanente"])
		self.assertEqual(obtenido["anexos"], esperado["anexos"])
		self.assertEqual(obtenido["iva_texto"], "Falta remanente")
		self.assertEqual(obtenido["iva_nivel"], "bloqueo")

		# Caso 2: remanente indicado sin excedente -> bloqueo «Falta excedente»; al indicar excedente -> Remanente $18.00
		frappe.set_user("Administrator")
		api.indicar_remanente_anterior(periodo_rem, "5.00")

		frappe.set_user(self.contador_a)
		obtenido_sin_exc = api.panel_despacho_impuestos(periodo_rem)
		self.assertEqual(obtenido_sin_exc["iva_texto"], "Falta excedente")
		self.assertEqual(obtenido_sin_exc["iva_nivel"], "bloqueo")

		frappe.set_user("Administrator")
		api.indicar_remanente_anterior(periodo_rem, excedente="0.00")

		frappe.set_user(self.contador_a)
		esperado_rem = api.estado_impuestos_periodo(periodo_rem)
		obtenido_rem = api.panel_despacho_impuestos(periodo_rem)

		self.assertEqual(obtenido_rem["periodo"], esperado_rem["periodo"])
		self.assertEqual(obtenido_rem["company"], esperado_rem["company"])
		self.assertEqual(obtenido_rem["resumen"], esperado_rem["resumen"])
		self.assertEqual(obtenido_rem["remanente"], esperado_rem["remanente"])
		self.assertEqual(obtenido_rem["excedente"], esperado_rem["excedente"])
		self.assertEqual(obtenido_rem["anexos"], esperado_rem["anexos"])
		self.assertEqual(obtenido_rem["resumen"]["remanente_siguiente"], "18.00")
		self.assertEqual(obtenido_rem["resumen"]["iva_a_pagar"], "0.00")
		self.assertEqual(obtenido_rem["iva_texto"], "Remanente $18.00")
		self.assertEqual(obtenido_rem["iva_nivel"], "normal")

		# Caso 3: remanente y excedente indicados con IVA a pagar positivo (débito $3.25 - remanente $1.00 = $2.25)
		frappe.set_user("Administrator")
		dte_v = ingesta_venta.ingestar_dte_venta(
			self.empresa_a,
			construir_fe_v2(402, emisor_nit=NIT_EMPRESA_A, fecha="2025-11-05"),
		)["name"]
		frappe.db.set_value(DOCTYPE_DTE_VENTA, dte_v, "estado", ESTADO_CONTABILIZADO, update_modified=False)
		periodo_pagar = frappe.db.get_value(DOCTYPE_DTE_VENTA, dte_v, "periodo")
		api.indicar_remanente_anterior(periodo_pagar, "1.00", excedente="0.00")

		frappe.set_user(self.contador_a)
		esperado_pagar = api.estado_impuestos_periodo(periodo_pagar)
		obtenido_pagar = api.panel_despacho_impuestos(periodo_pagar)

		self.assertEqual(obtenido_pagar["periodo"], esperado_pagar["periodo"])
		self.assertEqual(obtenido_pagar["company"], esperado_pagar["company"])
		self.assertEqual(obtenido_pagar["resumen"], esperado_pagar["resumen"])
		self.assertEqual(obtenido_pagar["remanente"], esperado_pagar["remanente"])
		self.assertEqual(obtenido_pagar["excedente"], esperado_pagar["excedente"])
		self.assertEqual(obtenido_pagar["anexos"], esperado_pagar["anexos"])
		self.assertEqual(obtenido_pagar["resumen"]["iva_a_pagar"], "2.25")
		self.assertEqual(obtenido_pagar["resumen"]["remanente_siguiente"], "0.00")
		self.assertEqual(obtenido_pagar["iva_texto"], "A pagar $2.25")
		self.assertEqual(obtenido_pagar["iva_nivel"], "normal")

	def test_consultas_sql_no_crecen_con_numero_de_empresas(self):
		# Primero con las 2 empresas base (con períodos activos en 2025-10)
		periodo_servicio.periodo_de(self.empresa_a, 2025, 10)
		periodo_servicio.periodo_de(self.empresa_b, 2025, 10)

		# Llamada de calentamiento: la primera tras crear empresas llena cachés de Frappe (metadatos y
		# permisos) y no refleja el costo del panel.
		api.panel_despacho("2025-10")
		with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as spy_dos:
			api.panel_despacho("2025-10")
			consultas_2_empresas = spy_dos.call_count

		# Agregamos 2 empresas adicionales (total +2 empresas con períodos) en un fixture aparte
		fx_extra = FixturesDePrueba()
		self.addCleanup(self._limpiar_fixture_extra, fx_extra)
		fx_extra.preparar()
		emp_c = fx_extra.empresa("PNLC", NIT_EMPRESA_C, clasificacion=CLASIF_GASTO).name
		emp_d = fx_extra.empresa("PNLD", NIT_EMPRESA_D, clasificacion=CLASIF_GASTO).name
		periodo_servicio.periodo_de(emp_c, 2025, 10)
		periodo_servicio.periodo_de(emp_d, 2025, 10)

		api.panel_despacho("2025-10")
		with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as spy_cuatro:
			res_4 = api.panel_despacho("2025-10")
			consultas_4_empresas = spy_cuatro.call_count

		empresas_en_panel = {f["company"] for f in res_4["filas"]}
		self.assertTrue({self.empresa_a, self.empresa_b, emp_c, emp_d}.issubset(empresas_en_panel))
		self.assertLessEqual(
			consultas_4_empresas - consultas_2_empresas,
			1,
			f"Las consultas SQL crecieron al pasar de 2 a 4 empresas: "
			f"{consultas_2_empresas} -> {consultas_4_empresas}",
		)

	@staticmethod
	def _limpiar_fixture_extra(fx_extra: FixturesDePrueba) -> None:
		frappe.set_user("Administrator")
		fx_extra.limpiar()
		frappe.db.commit()
