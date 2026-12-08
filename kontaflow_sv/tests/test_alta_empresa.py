"""Pruebas unitarias puras (sin base de datos) de alta de empresa SV, estado y cuentas operativas."""

from __future__ import annotations

import sys
import types
import unittest
from unittest.mock import MagicMock, patch

from kontaflow_sv.configuracion.alta_empresa import (
	CAMPO_MARCA_CATALOGO,
	MENSAJE_SIN_CUENTA_REDONDEO,
	MENSAJE_SITIO_NO_CONFIGURADO,
	crear_empresa_sv,
	evaluar_estado_alta_empresa,
	generar_abreviatura,
	planificar_creacion_empresa,
	planificar_cuentas_operativas,
)
from kontaflow_sv.configuracion.cuentas_enlace import validar_cuentas_enlace
from kontaflow_sv.configuracion.impuestos_sv import planificar_impuestos_sv
from kontaflow_sv.configuracion.registro_campos import CAMPOS_KF_VIGENTES, nombres_kf_obsoletos


def _cuentas_base(company: str = "Empresa SV", abbr: str = "ES") -> tuple[dict[str, str], dict[str, dict]]:
	asignaciones = {
		"proveedores": f"2101 - PROVEEDORES - {abbr}",
		"clientes": f"1102 - CLIENTES - {abbr}",
		"banco": f"110102 - BANCO - {abbr}",
		"caja_chica": f"110101 - CAJA CHICA - {abbr}",
		"ventas": f"5101 - VENTAS - {abbr}",
		"iva_credito": f"110600 - IVA CREDITO FISCAL - {abbr}",
		"iva_debito_contribuyentes": f"210301 - IVA DEBITO CONTRIB - {abbr}",
		"iva_debito_consumidor": f"210302 - IVA DEBITO CONS - {abbr}",
		"gastos_por_clasificar": f"4199 - GASTOS POR CLASIFICAR - {abbr}",
	}
	cuentas_info = {
		asignaciones["proveedores"]: {
			"name": asignaciones["proveedores"],
			"company": company,
			"is_group": 0,
			"disabled": 0,
			"root_type": "Liability",
			"account_type": "Payable",
		},
		asignaciones["clientes"]: {
			"name": asignaciones["clientes"],
			"company": company,
			"is_group": 0,
			"disabled": 0,
			"root_type": "Asset",
			"account_type": "Receivable",
		},
		asignaciones["banco"]: {
			"name": asignaciones["banco"],
			"company": company,
			"is_group": 0,
			"disabled": 0,
			"root_type": "Asset",
			"account_type": "Bank",
		},
		asignaciones["caja_chica"]: {
			"name": asignaciones["caja_chica"],
			"company": company,
			"is_group": 0,
			"disabled": 0,
			"root_type": "Asset",
			"account_type": "Cash",
		},
		asignaciones["ventas"]: {
			"name": asignaciones["ventas"],
			"company": company,
			"is_group": 0,
			"disabled": 0,
			"root_type": "Income",
			"account_type": "Income Account",
		},
		asignaciones["iva_credito"]: {
			"name": asignaciones["iva_credito"],
			"company": company,
			"is_group": 0,
			"disabled": 0,
			"root_type": "Asset",
			"account_type": "Tax",
		},
		asignaciones["iva_debito_contribuyentes"]: {
			"name": asignaciones["iva_debito_contribuyentes"],
			"company": company,
			"is_group": 0,
			"disabled": 0,
			"root_type": "Liability",
			"account_type": "Tax",
		},
		asignaciones["iva_debito_consumidor"]: {
			"name": asignaciones["iva_debito_consumidor"],
			"company": company,
			"is_group": 0,
			"disabled": 0,
			"root_type": "Liability",
			"account_type": "Tax",
		},
		asignaciones["gastos_por_clasificar"]: {
			"name": asignaciones["gastos_por_clasificar"],
			"company": company,
			"is_group": 0,
			"disabled": 0,
			"root_type": "Expense",
			"account_type": "",
		},
		f"4198 - REDONDEO PROPIO - {abbr}": {
			"name": f"4198 - REDONDEO PROPIO - {abbr}",
			"company": company,
			"is_group": 0,
			"disabled": 0,
			"root_type": "Expense",
			"account_type": "Round Off",
		},
		f"4100 - GASTOS GRUPO - {abbr}": {
			"name": f"4100 - GASTOS GRUPO - {abbr}",
			"company": company,
			"is_group": 1,
			"disabled": 0,
			"root_type": "Expense",
			"account_type": "",
		},
		f"4197 - REDONDEO INACTIVA - {abbr}": {
			"name": f"4197 - REDONDEO INACTIVA - {abbr}",
			"company": company,
			"is_group": 0,
			"disabled": 1,
			"root_type": "Expense",
			"account_type": "",
		},
		"4199 - GASTOS OTRA - OTRA": {
			"name": "4199 - GASTOS OTRA - OTRA",
			"company": "Otra Empresa",
			"is_group": 0,
			"disabled": 0,
			"root_type": "Expense",
			"account_type": "",
		},
	}
	return asignaciones, cuentas_info


class TestEstadoAltaEmpresa(unittest.TestCase):
	def setUp(self):
		self.company = "Empresa SV"
		self.abbr = "ES"
		self.asignaciones, self.cuentas_info = _cuentas_base(self.company, self.abbr)
		self.centros_costo = {
			f"Main - {self.abbr}": {
				"name": f"Main - {self.abbr}",
				"company": self.company,
				"is_group": 0,
				"disabled": 0,
			}
		}
		self.anios_fiscales = [
			{
				"name": "2026",
				"year_start_date": "2026-01-01",
				"year_end_date": "2026-12-31",
				"disabled": 0,
				"companies": [],
			}
		]
		self.filas_mp = [
			{
				"name": "mp-1",
				"parent": "Banco",
				"company": self.company,
				"default_account": self.asignaciones["banco"],
			},
			{
				"name": "mp-2",
				"parent": "Caja chica",
				"company": self.company,
				"default_account": self.asignaciones["caja_chica"],
			},
		]
		self.plan_impuestos_listo = {
			"categorias_crear": [],
			"crear": [],
			"actualizar": [],
			"sin_cambios": [{"titulo": "Compras gravadas SV"}],
			"omitidas": [],
		}

	def _evaluar(self, **cambios):
		base = {
			"empresa_existe": True,
			"country": "El Salvador",
			"default_currency": "USD",
			"catalogo_importado_en": "2026-12-07 10:00:00",
			"asignaciones": self.asignaciones,
			"round_off_account": self.asignaciones["gastos_por_clasificar"],
			"round_off_cost_center": f"Main - {self.abbr}",
			"cuentas_info": self.cuentas_info,
			"centros_costo_info": self.centros_costo,
			"modos_pago_existentes": ("Banco", "Caja chica"),
			"filas_modos_pago_empresa": self.filas_mp,
			"plan_impuestos": self.plan_impuestos_listo,
			"anios_fiscales": self.anios_fiscales,
			"fecha_hoy": "2026-12-07",
		}
		base.update(cambios)
		return evaluar_estado_alta_empresa(self.company, **base)

	def test_sin_catalogo_deja_catalogo_pendiente_y_siguientes_bloqueados(self):
		res = self._evaluar(catalogo_importado_en=None)
		por_clave = {p["clave"]: p for p in res["pasos"]}

		self.assertFalse(res["completa"])
		self.assertEqual(res["siguiente_paso"], "catalogo")
		self.assertEqual(por_clave["empresa"]["estado"], "hecho")
		self.assertEqual(por_clave["catalogo"]["estado"], "pendiente")
		for clave in ("cuentas_enlace", "iva_credito", "cuentas_operativas", "impuestos"):
			self.assertEqual(por_clave[clave]["estado"], "bloqueado", clave)
		self.assertEqual(por_clave["anio_fiscal"]["estado"], "hecho")

	def test_todo_hecho_marca_completa(self):
		res = self._evaluar()
		self.assertTrue(res["completa"])
		self.assertIsNone(res["siguiente_paso"])
		self.assertEqual(res["advertencias"], [])
		self.assertEqual(
			[p["clave"] for p in res["pasos"]],
			[
				"empresa",
				"catalogo",
				"cuentas_enlace",
				"iva_credito",
				"cuentas_operativas",
				"impuestos",
				"anio_fiscal",
			],
		)
		for paso in res["pasos"]:
			self.assertEqual(paso["estado"], "hecho")
			self.assertTrue(paso["titulo"])
			self.assertTrue(paso["accion"])

	def test_papel_obligatorio_faltante_nombra_etiqueta_sin_nombres_tecnicos(self):
		asignaciones = dict(self.asignaciones)
		asignaciones["proveedores"] = None
		res = self._evaluar(asignaciones=asignaciones)
		por_clave = {p["clave"]: p for p in res["pasos"]}

		self.assertFalse(res["completa"])
		self.assertEqual(res["siguiente_paso"], "cuentas_enlace")
		self.assertEqual(por_clave["cuentas_enlace"]["estado"], "pendiente")
		self.assertIn("Proveedores (CxP)", por_clave["cuentas_enlace"]["detalle"])
		self.assertNotIn("Company.", por_clave["cuentas_enlace"]["detalle"])
		self.assertNotIn("default_payable_account", por_clave["cuentas_enlace"]["detalle"])
		self.assertEqual(por_clave["cuentas_operativas"]["estado"], "bloqueado")
		self.assertEqual(por_clave["impuestos"]["estado"], "bloqueado")

	def test_plantillas_omitidas_por_papel_opcional_van_como_advertencias(self):
		plan_real = planificar_impuestos_sv(
			company=self.company,
			abbr=self.abbr,
			asignaciones=self.asignaciones,
			categorias_existentes=("Gravado", "Exento", "No sujeto", "Exportación"),
			plantillas_existentes={
				"Item Tax Template": {
					"IVA 13 % gravado - ES": {
						"title": "IVA 13 % gravado",
						"disabled": 0,
						"kf_plantilla_kontaflow": 1,
						"taxes": [
							{"tax_type": self.asignaciones["iva_credito"], "tax_rate": 13.0},
							{"tax_type": self.asignaciones["iva_debito_contribuyentes"], "tax_rate": 13.0},
							{"tax_type": self.asignaciones["iva_debito_consumidor"], "tax_rate": 13.0},
						],
					},
					"Exento - ES": {
						"title": "Exento",
						"disabled": 0,
						"kf_plantilla_kontaflow": 1,
						"taxes": [
							{"tax_type": self.asignaciones["iva_credito"], "tax_rate": 0.0},
							{"tax_type": self.asignaciones["iva_debito_contribuyentes"], "tax_rate": 0.0},
							{"tax_type": self.asignaciones["iva_debito_consumidor"], "tax_rate": 0.0},
						],
					},
					"No sujeto - ES": {
						"title": "No sujeto",
						"disabled": 0,
						"kf_plantilla_kontaflow": 1,
						"taxes": [
							{"tax_type": self.asignaciones["iva_credito"], "tax_rate": 0.0},
							{"tax_type": self.asignaciones["iva_debito_contribuyentes"], "tax_rate": 0.0},
							{"tax_type": self.asignaciones["iva_debito_consumidor"], "tax_rate": 0.0},
						],
					},
				},
				"Purchase Taxes and Charges Template": {
					"Compras gravadas SV - ES": {
						"title": "Compras gravadas SV",
						"disabled": 0,
						"kf_plantilla_kontaflow": 1,
						"tax_category": None,
						"is_default": 0,
						"taxes": [
							{
								"charge_type": "On Net Total",
								"account_head": self.asignaciones["iva_credito"],
								"description": "IVA crédito fiscal 13 %",
								"rate": 13.0,
								"add_deduct_tax": "Add",
								"category": "Total",
								"included_in_print_rate": 0,
							}
						],
					},
				},
				"Sales Taxes and Charges Template": {
					"Ventas a contribuyentes SV - ES": {
						"title": "Ventas a contribuyentes SV",
						"disabled": 0,
						"kf_plantilla_kontaflow": 1,
						"tax_category": None,
						"is_default": 0,
						"taxes": [
							{
								"charge_type": "On Net Total",
								"account_head": self.asignaciones["iva_debito_contribuyentes"],
								"description": "IVA débito fiscal 13 % (contribuyentes)",
								"rate": 13.0,
								"included_in_print_rate": 0,
							}
						],
					},
					"Ventas a consumidor final SV - ES": {
						"title": "Ventas a consumidor final SV",
						"disabled": 0,
						"kf_plantilla_kontaflow": 1,
						"tax_category": None,
						"is_default": 0,
						"taxes": [
							{
								"charge_type": "On Net Total",
								"account_head": self.asignaciones["iva_debito_consumidor"],
								"description": "IVA débito fiscal 13 % (consumidor final)",
								"rate": 13.0,
								"included_in_print_rate": 1,
							}
						],
					},
					"Ventas de exportación SV - ES": {
						"title": "Ventas de exportación SV",
						"disabled": 0,
						"kf_plantilla_kontaflow": 1,
						"tax_category": "Exportación",
						"is_default": 0,
						"taxes": [],
					},
				},
			},
			cuentas_info=self.cuentas_info,
		)
		# Faltan papeles opcionales (iva_percibido, retencion_iva_por_pagar, retencion_renta_por_pagar, iva_retenido)
		self.assertEqual(len(plan_real["omitidas"]), 4)
		res = self._evaluar(plan_impuestos=plan_real)
		por_clave = {p["clave"]: p for p in res["pasos"]}

		self.assertEqual(por_clave["impuestos"]["estado"], "hecho")
		self.assertTrue(res["completa"])
		self.assertEqual(len(res["advertencias"]), 4)

	def test_sin_anio_fiscal_vigente_marca_anio_fiscal_pendiente(self):
		res = self._evaluar(
			anios_fiscales=[
				{
					"name": "2025",
					"year_start_date": "2025-01-01",
					"year_end_date": "2025-12-31",
					"disabled": 0,
					"companies": [],
				},
				{
					"name": "2026-OTRA",
					"year_start_date": "2026-01-01",
					"year_end_date": "2026-12-31",
					"disabled": 0,
					"companies": ["Otra Empresa"],
				},
			]
		)
		por_clave = {p["clave"]: p for p in res["pasos"]}
		self.assertFalse(res["completa"])
		self.assertEqual(por_clave["anio_fiscal"]["estado"], "pendiente")
		self.assertEqual(res["siguiente_paso"], "anio_fiscal")


class TestPlanificarCuentasOperativas(unittest.TestCase):
	def setUp(self):
		self.company = "Empresa SV"
		self.abbr = "ES"
		self.asignaciones, self.cuentas_info = _cuentas_base(self.company, self.abbr)
		self.centros_costo = {
			f"Main - {self.abbr}": {
				"name": f"Main - {self.abbr}",
				"company": self.company,
				"is_group": 0,
				"disabled": 0,
			},
			f"Sucursal - {self.abbr}": {
				"name": f"Sucursal - {self.abbr}",
				"company": self.company,
				"is_group": 0,
				"disabled": 0,
			},
		}

	def _planificar(self, **cambios):
		base = {
			"round_off_account_actual": None,
			"round_off_cost_center_actual": f"Main - {self.abbr}",
			"cost_center_empresa": f"Main - {self.abbr}",
			"asignaciones": self.asignaciones,
			"cuentas_info": self.cuentas_info,
			"centros_costo_info": self.centros_costo,
			"modos_pago_existentes": ("Banco", "Caja chica"),
			"filas_modos_pago_empresa": (),
			"cuenta_redondeo": None,
		}
		base.update(cambios)
		return planificar_cuentas_operativas(self.company, **base)

	def test_orden_eleccion_cuenta_redondeo(self):
		# 3. Por defecto usa gastos_por_clasificar cuando no hay indicada ni actual
		plan_gastos = self._planificar()
		self.assertTrue(plan_gastos["valido"])
		self.assertEqual(
			plan_gastos["round_off_account"]["nuevo"],
			self.asignaciones["gastos_por_clasificar"],
		)
		self.assertEqual(plan_gastos["round_off_account"]["origen"], "gastos_por_clasificar")

		# 2. Conserva actual válida sobre gastos_por_clasificar
		propia = f"4198 - REDONDEO PROPIO - {self.abbr}"
		plan_actual = self._planificar(round_off_account_actual=propia)
		self.assertTrue(plan_actual["valido"])
		self.assertEqual(plan_actual["round_off_account"]["nuevo"], propia)
		self.assertEqual(plan_actual["round_off_account"]["origen"], "actual")
		self.assertEqual(plan_actual["round_off_account"]["accion"], "sin cambios")

		# 1. Indicada explícita tiene prioridad sobre actual y sobre gastos_por_clasificar
		plan_indicada = self._planificar(
			round_off_account_actual=self.asignaciones["gastos_por_clasificar"],
			cuenta_redondeo=propia,
		)
		self.assertTrue(plan_indicada["valido"])
		self.assertEqual(plan_indicada["round_off_account"]["nuevo"], propia)
		self.assertEqual(plan_indicada["round_off_account"]["origen"], "indicada")
		self.assertEqual(plan_indicada["round_off_account"]["accion"], "actualizar")

	def test_rechaza_cuenta_redondeo_otra_empresa_grupo_o_deshabilitada(self):
		for cuenta, fragmento in (
			("4199 - GASTOS OTRA - OTRA", "pertenece a"),
			(f"4100 - GASTOS GRUPO - {self.abbr}", "es de grupo"),
			(f"4197 - REDONDEO INACTIVA - {self.abbr}", "deshabilitada"),
		):
			plan = self._planificar(cuenta_redondeo=cuenta)
			self.assertFalse(plan["valido"], cuenta)
			self.assertEqual(plan["estado"], "bloqueado")
			self.assertIn(fragmento, " ".join(plan["errores"]))

	def test_bloquea_sin_gastos_por_clasificar_ni_cuenta_indicada(self):
		asignaciones = dict(self.asignaciones)
		asignaciones["gastos_por_clasificar"] = None
		plan = self._planificar(asignaciones=asignaciones)
		self.assertFalse(plan["valido"])
		self.assertEqual(plan["estado"], "bloqueado")
		self.assertIn(MENSAJE_SIN_CUENTA_REDONDEO, plan["errores"])

	def test_round_off_cost_center_usa_company_cost_center_si_falta(self):
		plan = self._planificar(round_off_cost_center_actual=None)
		self.assertTrue(plan["valido"])
		self.assertEqual(plan["round_off_cost_center"]["accion"], "actualizar")
		self.assertEqual(plan["round_off_cost_center"]["nuevo"], f"Main - {self.abbr}")

		# Conserva el actual si es válido aunque sea distinto de Company.cost_center
		plan_conserva = self._planificar(round_off_cost_center_actual=f"Sucursal - {self.abbr}")
		self.assertEqual(plan_conserva["round_off_cost_center"]["accion"], "sin cambios")
		self.assertEqual(plan_conserva["round_off_cost_center"]["nuevo"], f"Sucursal - {self.abbr}")

	def test_modos_pago_y_fila_colgante_eliminada(self):
		plan = self._planificar(
			filas_modos_pago_empresa=[
				{
					"name": "row-cash-colgante",
					"parent": "Cash",
					"company": self.company,
					"default_account": f"Cash - {self.abbr}",
				},
			]
		)
		self.assertTrue(plan["valido"])
		por_mp = {m["mode_of_payment"]: m for m in plan["modos_pago"]}
		self.assertEqual(por_mp["Banco"]["accion"], "crear")
		self.assertEqual(por_mp["Banco"]["nuevo"], self.asignaciones["banco"])
		self.assertEqual(por_mp["Caja chica"]["accion"], "crear")
		self.assertEqual(por_mp["Caja chica"]["nuevo"], self.asignaciones["caja_chica"])
		self.assertEqual(len(plan["filas_colgantes"]), 1)
		self.assertEqual(plan["filas_colgantes"][0]["name"], "row-cash-colgante")
		self.assertEqual(plan["filas_colgantes"][0]["mode_of_payment"], "Cash")
		self.assertEqual(plan["filas_colgantes"][0]["accion"], "eliminar")

	def test_omite_modo_pago_si_falta_papel(self):
		asignaciones = dict(self.asignaciones)
		asignaciones["banco"] = None
		plan = self._planificar(asignaciones=asignaciones)
		self.assertTrue(plan["valido"])
		por_mp = {m["mode_of_payment"]: m for m in plan["modos_pago"]}
		self.assertEqual(por_mp["Banco"]["accion"], "omitir")
		self.assertEqual(por_mp["Banco"]["papel"], "banco")
		self.assertIn("Banco", por_mp["Banco"]["motivo"])
		self.assertNotIn("Company.", por_mp["Banco"]["motivo"])
		self.assertNotIn("default_bank_account", por_mp["Banco"]["motivo"])
		self.assertEqual(por_mp["Caja chica"]["accion"], "crear")


class TestPlanificarCreacionEmpresa(unittest.TestCase):
	def setUp(self):
		self.catalogo = {
			"CAT-022-36": {"name": "CAT-022-36", "catalogo": "CAT-022", "codigo": "36", "activo": 1},
			"CAT-019-62020": {"name": "CAT-019-62020", "catalogo": "CAT-019", "codigo": "62020", "activo": 1},
			"CAT-012-06": {"name": "CAT-012-06", "catalogo": "CAT-012", "codigo": "06", "activo": 1},
			"CAT-013-0614": {
				"name": "CAT-013-0614",
				"catalogo": "CAT-013",
				"codigo": "14",
				"departamento": "06",
				"activo": 1,
			},
			"CAT-008-06-14": {
				"name": "CAT-008-06-14",
				"catalogo": "CAT-008",
				"codigo": "14",
				"departamento": "06",
				"activo": 1,
			},
		}

	def _buscar(self, nombre: str):
		return self.catalogo.get(nombre)

	def test_rechaza_sitio_sin_configurar(self):
		plan = planificar_creacion_empresa(
			{"company_name": "Comercial Norte SV"},
			setup_complete=False,
			moneda_sitio="USD",
			empresa_existe=False,
			abbr_en_uso=False,
			buscar_catalogo=self._buscar,
		)
		self.assertFalse(plan["sitio_configurado"])
		self.assertFalse(plan["valido"])
		self.assertIn("configuración SV del sitio", " ".join(plan["errores"]))

		plan_moneda = planificar_creacion_empresa(
			{"company_name": "Comercial Norte SV"},
			setup_complete=True,
			moneda_sitio="INR",
			empresa_existe=False,
			abbr_en_uso=False,
			buscar_catalogo=self._buscar,
		)
		self.assertFalse(plan_moneda["sitio_configurado"])
		self.assertEqual(plan_moneda["errores"][0], MENSAJE_SITIO_NO_CONFIGURADO)

	def test_valores_fijos_y_validacion_datos_fiscales(self):
		plan = planificar_creacion_empresa(
			{
				"company_name": "Servicios El Roble",
				"tax_id": "0614-120190-101-5",
				"kf_tipo_documento": "CAT-022-36",
				"kf_nrc": "123456-7",
				"kf_actividad_economica": "CAT-019-62020",
				"kf_tipo_contribuyente": "Mediano contribuyente",
				"kf_departamento": "CAT-012-06",
				"kf_municipio": "CAT-013-0614",
				"kf_distrito": "CAT-008-06-14",
			},
			setup_complete=True,
			moneda_sitio="USD",
			empresa_existe=False,
			abbr_en_uso=False,
			buscar_catalogo=self._buscar,
		)
		self.assertTrue(plan["valido"])
		self.assertEqual(plan["datos"]["abbr"], generar_abreviatura("Servicios El Roble"))
		self.assertEqual(plan["datos"]["country"], "El Salvador")
		self.assertEqual(plan["datos"]["default_currency"], "USD")
		self.assertEqual(plan["datos"]["create_chart_of_accounts_based_on"], "Standard Template")
		self.assertEqual(plan["datos"]["chart_of_accounts"], "Standard")
		self.assertEqual(plan["datos"]["enable_perpetual_inventory"], 0)
		self.assertEqual(plan["datos"]["kf_nrc"], "1234567")
		self.assertEqual(plan["datos"]["kf_distrito"], "CAT-008-06-14")

	def test_rechaza_nombre_o_abbr_repetidos_y_nit_invalido(self):
		plan = planificar_creacion_empresa(
			{
				"company_name": "Empresa Repetida",
				"abbr": "ER",
				"tax_id": "123",
				"kf_tipo_documento": "CAT-022-36",
			},
			setup_complete=True,
			moneda_sitio="USD",
			empresa_existe=True,
			abbr_en_uso=True,
			buscar_catalogo=self._buscar,
		)
		self.assertFalse(plan["valido"])
		texto_errores = " ".join(plan["errores"])
		self.assertIn("Ya existe una empresa", texto_errores)
		self.assertIn("abreviatura", texto_errores)
		self.assertIn("NIT", texto_errores)

	def test_crear_empresa_sv_confirmar_cero_no_inserta(self):
		frappe_falso = types.ModuleType("frappe")
		frappe_falso._ = lambda s: s
		frappe_falso.ValidationError = ValueError
		frappe_falso.only_for = MagicMock()
		frappe_falso.is_setup_complete = MagicMock(return_value=True)
		frappe_falso.get_doc = MagicMock()
		frappe_falso.throw = MagicMock(side_effect=ValueError)
		frappe_falso.db = types.SimpleNamespace(
			get_single_value=MagicMock(return_value="USD"),
			exists=MagicMock(return_value=False),
			get_value=MagicMock(return_value=None),
			savepoint=MagicMock(),
		)

		utils_falso = types.ModuleType("frappe.utils")
		utils_falso.cint = lambda v: int(v or 0)

		with patch.dict(sys.modules, {"frappe": frappe_falso, "frappe.utils": utils_falso}):
			res = crear_empresa_sv({"company_name": "Demo Vista Previa", "abbr": "DVP"}, confirmar=0)

		self.assertFalse(res["aplicado"])
		self.assertFalse(res["creada"])
		self.assertTrue(res["valido"])
		frappe_falso.get_doc.assert_not_called()
		frappe_falso.db.savepoint.assert_not_called()

	def test_filas_otras_empresas_intactas_al_aplicar_modos_pago(self):
		from kontaflow_sv.configuracion.alta_empresa import aplicar_cuentas_operativas

		asignaciones, cuentas_info = _cuentas_base("Empresa SV", "ES")
		fila_otra = types.SimpleNamespace(company="Otra Empresa", default_account="1101 - BANCO - OTRA")

		class _MpDoc:
			def __init__(self, filas):
				self.accounts = list(filas)
				self.guardado = False

			def append(self, _tabla, fila):
				self.accounts.append(types.SimpleNamespace(**fila))

			def save(self, ignore_permissions=False):
				self.guardado = True

		mp_banco = _MpDoc([fila_otra])
		mp_caja = _MpDoc([fila_otra])

		company_doc = MagicMock()
		company_doc.name = "Empresa SV"
		campos_doc = {
			"default_payable_account": asignaciones["proveedores"],
			"default_receivable_account": asignaciones["clientes"],
			"default_bank_account": asignaciones["banco"],
			"default_cash_account": asignaciones["caja_chica"],
			"default_income_account": asignaciones["ventas"],
			"kf_cuenta_iva_credito": asignaciones["iva_credito"],
			"kf_cuenta_iva_debito_contribuyentes": asignaciones["iva_debito_contribuyentes"],
			"kf_cuenta_iva_debito_consumidor": asignaciones["iva_debito_consumidor"],
			"kf_cuenta_gastos_por_clasificar": asignaciones["gastos_por_clasificar"],
			"round_off_account": None,
			"round_off_cost_center": "Main - ES",
			"cost_center": "Main - ES",
		}
		company_doc.get.side_effect = lambda k, d=None: campos_doc.get(k, d)

		def _get_doc(dt, name):
			if dt == "Company":
				return company_doc
			if dt == "Mode of Payment" and name == "Banco":
				return mp_banco
			if dt == "Mode of Payment" and name == "Caja chica":
				return mp_caja
			raise KeyError((dt, name))

		def _get_all(dt, **kwargs):
			if dt == "Mode of Payment Account":
				return []
			if dt == "Mode of Payment":
				return ["Banco", "Caja chica"]
			if dt == "Account":
				return list(cuentas_info.values())
			if dt == "Cost Center":
				return [{"name": "Main - ES", "company": "Empresa SV", "is_group": 0, "disabled": 0}]
			return []

		frappe_falso = types.ModuleType("frappe")
		frappe_falso._ = lambda s: s
		frappe_falso.ValidationError = ValueError
		frappe_falso.DoesNotExistError = KeyError
		frappe_falso.only_for = MagicMock()
		frappe_falso.has_permission = MagicMock()
		frappe_falso.get_doc = MagicMock(side_effect=_get_doc)
		frappe_falso.get_all = MagicMock(side_effect=_get_all)
		frappe_falso.throw = MagicMock(side_effect=ValueError)
		frappe_falso.db = types.SimpleNamespace(
			exists=MagicMock(return_value=True),
			savepoint=MagicMock(),
			rollback=MagicMock(),
			release_savepoint=MagicMock(),
			delete=MagicMock(),
		)

		utils_falso = types.ModuleType("frappe.utils")
		utils_falso.cint = lambda v: int(v or 0)

		with patch.dict(sys.modules, {"frappe": frappe_falso, "frappe.utils": utils_falso}):
			res = aplicar_cuentas_operativas("Empresa SV", confirmar=1)

		self.assertTrue(res["aplicado"])
		self.assertEqual(len(mp_banco.accounts), 2)
		self.assertIs(mp_banco.accounts[0], fila_otra)
		self.assertEqual(mp_banco.accounts[0].default_account, "1101 - BANCO - OTRA")
		self.assertEqual(mp_banco.accounts[1].company, "Empresa SV")
		self.assertEqual(mp_banco.accounts[1].default_account, asignaciones["banco"])
		self.assertIs(mp_caja.accounts[0], fila_otra)
		self.assertEqual(mp_caja.accounts[1].default_account, asignaciones["caja_chica"])


class TestRegistroYRedondeoCompartido(unittest.TestCase):
	def test_marca_catalogo_esta_en_registro_vigentes(self):
		self.assertIn(CAMPO_MARCA_CATALOGO, CAMPOS_KF_VIGENTES["Company"])
		obsoletos = nombres_kf_obsoletos(
			"Company",
			[{"name": f"Company-{CAMPO_MARCA_CATALOGO}", "fieldname": CAMPO_MARCA_CATALOGO}],
		)
		self.assertEqual(obsoletos, [])

	def test_redondeo_puede_compartir_cuenta_con_gastos_por_clasificar(self):
		asignaciones, cuentas_info = _cuentas_base("Empresa SV", "ES")
		asignaciones["redondeo"] = asignaciones["gastos_por_clasificar"]
		errores = validar_cuentas_enlace("Empresa SV", asignaciones, cuentas_info.get)
		self.assertEqual(errores, [])

	def test_redondeo_compartido_con_un_tercer_papel_se_rechaza(self):
		asignaciones, cuentas_info = _cuentas_base("Empresa SV", "ES")
		asignaciones["redondeo"] = asignaciones["gastos_por_clasificar"]
		asignaciones["costo_venta"] = asignaciones["gastos_por_clasificar"]
		errores = validar_cuentas_enlace("Empresa SV", asignaciones, cuentas_info.get)
		self.assertTrue(any("más de un papel" in e for e in errores), errores)

	def test_redondeo_compartido_con_otro_papel_se_rechaza(self):
		asignaciones, cuentas_info = _cuentas_base("Empresa SV", "ES")
		asignaciones["redondeo"] = asignaciones["ventas"]
		errores = validar_cuentas_enlace("Empresa SV", asignaciones, cuentas_info.get)
		self.assertTrue(any("más de un papel" in e for e in errores), errores)


if __name__ == "__main__":
	unittest.main()
