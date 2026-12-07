"""Pruebas unitarias puras (sin base de datos) de plantillas de impuestos SV."""

from __future__ import annotations

import sys
import types
import unittest
from unittest.mock import patch

from kontaflow_sv.configuracion.cuentas_enlace import PAPELES_POR_CLAVE
from kontaflow_sv.configuracion.impuestos_sv import (
	CAMPO_MARCA_PLANTILLA,
	CAMPOS_PLANTILLAS_IMPUESTO,
	CATEGORIAS_IMPUESTO_SV,
	DOCTYPE_ARTICULO,
	DOCTYPE_CATEGORIA,
	DOCTYPE_COMPRA,
	DOCTYPE_VENTA,
	DOCTYPES_PLANTILLA,
	MOTIVO_PLANTILLA_AJENA,
	MOTIVO_PLANTILLA_DESHABILITADA,
	PLANTILLAS_IMPUESTO_SV,
	instalar_impuestos_sv,
	nombre_plantilla,
	planificar_impuestos_sv,
)
from kontaflow_sv.configuracion.registro_campos import CAMPOS_KF_VIGENTES, nombres_kf_obsoletos


def _asignaciones_completas(prefijo: str = "EMP") -> dict[str, str]:
	return {
		"iva_credito": f"110600 - IVA CREDITO FISCAL - {prefijo}",
		"iva_debito_contribuyentes": f"210301 - IVA DEBITO CONTRIBUYENTES - {prefijo}",
		"iva_debito_consumidor": f"210302 - IVA DEBITO CONSUMIDOR - {prefijo}",
		"iva_percibido": f"110603 - IVA PERCIBIDO 1% - {prefijo}",
		"iva_retenido": f"110604 - IVA RETENIDO 1% - {prefijo}",
		"retencion_iva_por_pagar": f"210401 - RETENCION IVA 1% POR PAGAR - {prefijo}",
		"retencion_renta_por_pagar": f"210402 - RETENCION RENTA 10% POR PAGAR - {prefijo}",
	}


class TestDefinicionesImpuestosSV(unittest.TestCase):
	def test_categorias_globales_esperadas(self):
		self.assertEqual(
			CATEGORIAS_IMPUESTO_SV,
			("Gravado", "Exento", "No sujeto", "Exportación"),
		)

	def test_cada_papel_existe_en_kf_08_6(self):
		for plantilla in PLANTILLAS_IMPUESTO_SV:
			for fila in plantilla.filas:
				self.assertIn(
					fila.papel,
					PAPELES_POR_CLAVE,
					f"La plantilla «{plantilla.titulo}» referencia un papel inexistente: {fila.papel}",
				)

	def test_titulos_unicos_y_tax_category_coherente(self):
		titulos = [p.titulo for p in PLANTILLAS_IMPUESTO_SV]
		self.assertEqual(len(titulos), len(set(titulos)))
		self.assertEqual(len(PLANTILLAS_IMPUESTO_SV), 11)

		categorias_por_dt: dict[str, set[str]] = {}
		for plantilla in PLANTILLAS_IMPUESTO_SV:
			if plantilla.doctype == DOCTYPE_ARTICULO:
				self.assertIsNone(
					plantilla.tax_category,
					f"Item Tax Template «{plantilla.titulo}» no debe llevar tax_category",
				)
			if plantilla.tax_category is not None:
				self.assertIn(plantilla.tax_category, CATEGORIAS_IMPUESTO_SV)
				usadas = categorias_por_dt.setdefault(plantilla.doctype, set())
				self.assertNotIn(
					plantilla.tax_category,
					usadas,
					f"Categoría duplicada «{plantilla.tax_category}» en {plantilla.doctype}",
				)
				usadas.add(plantilla.tax_category)

		self.assertEqual(categorias_por_dt.get(DOCTYPE_COMPRA), {"No sujeto"})
		self.assertEqual(categorias_por_dt.get(DOCTYPE_VENTA), {"Exportación"})

	def test_campo_marca_origen_definido_y_registrado_en_campos_vigentes(self):
		self.assertEqual(set(CAMPOS_PLANTILLAS_IMPUESTO.keys()), set(DOCTYPES_PLANTILLA))
		for dt in DOCTYPES_PLANTILLA:
			campos = CAMPOS_PLANTILLAS_IMPUESTO[dt]
			self.assertEqual(len(campos), 1)
			campo = campos[0]
			self.assertEqual(campo["fieldname"], CAMPO_MARCA_PLANTILLA)
			self.assertEqual(campo["fieldtype"], "Check")
			self.assertEqual(campo["hidden"], 1)
			self.assertEqual(campo["read_only"], 1)
			self.assertIn(CAMPO_MARCA_PLANTILLA, CAMPOS_KF_VIGENTES[dt])
			self.assertEqual(
				nombres_kf_obsoletos(
					dt, [{"name": f"{dt}-{CAMPO_MARCA_PLANTILLA}", "fieldname": CAMPO_MARCA_PLANTILLA}]
				),
				[],
			)


class TestPlanificarImpuestosSV(unittest.TestCase):
	def test_plan_completo_crea_todas_las_plantillas_y_categorias(self):
		asig = _asignaciones_completas("E1")
		plan = planificar_impuestos_sv("Empresa Uno", "E1", asig)

		self.assertEqual(plan["company"], "Empresa Uno")
		self.assertEqual(plan["abbr"], "E1")
		self.assertEqual(plan["categorias_crear"], list(CATEGORIAS_IMPUESTO_SV))
		self.assertEqual(plan["categorias_existentes"], [])
		self.assertEqual(len(plan["crear"]), 11)
		self.assertEqual(plan["actualizar"], [])
		self.assertEqual(plan["sin_cambios"], [])
		self.assertEqual(plan["omitidas"], [])

		for entrada in plan["crear"]:
			self.assertEqual(entrada["is_default"], 0)
			self.assertEqual(entrada["accion"], "crear")
			self.assertEqual(entrada["name"], nombre_plantilla(entrada["titulo"], "E1"))

	def test_plan_respeta_existentes_marca_diferencias_sin_cambios_y_ajenas(self):
		asig = _asignaciones_completas("E1")
		plan_base = planificar_impuestos_sv("Empresa Uno", "E1", asig)
		por_titulo = {e["titulo"]: e for e in plan_base["crear"]}

		plan = planificar_impuestos_sv(
			"Empresa Uno",
			"E1",
			asig,
			categorias_existentes=["Gravado", "Exportación"],
			plantillas_existentes={
				DOCTYPE_ARTICULO: {
					"IVA 13 % gravado - E1": {
						"name": "IVA 13 % gravado - E1",
						"title": "IVA 13 % gravado",
						"disabled": 0,
						CAMPO_MARCA_PLANTILLA: 1,
						"taxes": por_titulo["IVA 13 % gravado"]["filas"],
					},
					"Otra Ajena - E1": {
						"name": "Otra Ajena - E1",
						"title": "Otra Ajena",
						"disabled": 0,
						CAMPO_MARCA_PLANTILLA: 0,
						"taxes": [],
					},
				},
				DOCTYPE_COMPRA: {
					"Compras gravadas SV - E1": {
						"name": "Compras gravadas SV - E1",
						"title": "Compras gravadas SV",
						"disabled": 0,
						"is_default": 0,
						"tax_category": None,
						CAMPO_MARCA_PLANTILLA: 1,
						"taxes": [
							{
								**por_titulo["Compras gravadas SV"]["filas"][0],
								"rate": 99.0,
							}
						],
					},
					"Mi Plantilla Externa - E1": {
						"name": "Mi Plantilla Externa - E1",
						"title": "Mi Plantilla Externa",
						"disabled": 0,
						"tax_category": None,
						CAMPO_MARCA_PLANTILLA: 0,
						"taxes": [],
					},
				},
				DOCTYPE_VENTA: {
					"Ventas de exportación SV - E1": {
						"name": "Ventas de exportación SV - E1",
						"title": "Ventas de exportación SV",
						"disabled": 0,
						"is_default": 0,
						"tax_category": "Exportación",
						CAMPO_MARCA_PLANTILLA: 1,
						"taxes": [],
					},
					"Especial Externa - E1": {
						"name": "Especial Externa - E1",
						"title": "Especial Externa",
						"disabled": 0,
						"tax_category": None,
						CAMPO_MARCA_PLANTILLA: 0,
						"taxes": [],
					},
				},
			},
		)

		self.assertEqual(plan["categorias_crear"], ["Exento", "No sujeto"])
		self.assertEqual(plan["categorias_existentes"], ["Gravado", "Exportación"])
		self.assertEqual(len(plan["actualizar"]), 1)
		self.assertEqual(plan["actualizar"][0]["name"], "Compras gravadas SV - E1")
		self.assertEqual(len(plan["sin_cambios"]), 2)
		self.assertEqual(
			{e["name"] for e in plan["sin_cambios"]},
			{"IVA 13 % gravado - E1", "Ventas de exportación SV - E1"},
		)
		self.assertEqual(len(plan["crear"]), 8)
		self.assertEqual(plan["omitidas"], [])

		nombres_plan = {e["name"] for e in plan["crear"] + plan["actualizar"] + plan["sin_cambios"]}
		self.assertNotIn("Otra Ajena - E1", nombres_plan)
		self.assertNotIn("Mi Plantilla Externa - E1", nombres_plan)
		self.assertNotIn("Especial Externa - E1", nombres_plan)

	def test_plantilla_ajena_con_mismo_nombre_se_omite_sin_tocar(self):
		asig = _asignaciones_completas("E1")
		plan = planificar_impuestos_sv(
			"Empresa Uno",
			"E1",
			asig,
			plantillas_existentes={
				DOCTYPE_COMPRA: {
					"Compras gravadas SV - E1": {
						"name": "Compras gravadas SV - E1",
						"title": "Compras gravadas SV",
						"disabled": 0,
						CAMPO_MARCA_PLANTILLA: 0,
						"taxes": [],
					}
				}
			},
		)

		self.assertEqual(len(plan["crear"]), 10)
		self.assertEqual(plan["actualizar"], [])
		self.assertEqual(len(plan["omitidas"]), 1)
		omitida = plan["omitidas"][0]
		self.assertEqual(omitida["name"], "Compras gravadas SV - E1")
		self.assertEqual(omitida["motivo"], MOTIVO_PLANTILLA_AJENA)

	def test_plantilla_marcada_deshabilitada_se_omite_y_no_se_reactiva(self):
		asig = _asignaciones_completas("E1")
		plan = planificar_impuestos_sv(
			"Empresa Uno",
			"E1",
			asig,
			plantillas_existentes={
				DOCTYPE_VENTA: {
					"Ventas a contribuyentes SV - E1": {
						"name": "Ventas a contribuyentes SV - E1",
						"title": "Ventas a contribuyentes SV",
						"disabled": 1,
						CAMPO_MARCA_PLANTILLA: 1,
						"taxes": [],
					}
				}
			},
		)

		self.assertEqual(len(plan["crear"]), 10)
		self.assertEqual(plan["actualizar"], [])
		self.assertEqual(len(plan["omitidas"]), 1)
		omitida = plan["omitidas"][0]
		self.assertEqual(omitida["name"], "Ventas a contribuyentes SV - E1")
		self.assertEqual(omitida["motivo"], MOTIVO_PLANTILLA_DESHABILITADA)

	def test_diferencias_detectan_cambios_de_fila_fila_extra_y_tax_category(self):
		asig = _asignaciones_completas("E1")
		plan = planificar_impuestos_sv(
			"Empresa Uno",
			"E1",
			asig,
			plantillas_existentes={
				DOCTYPE_COMPRA: {
					"Compras a sujeto excluido SV - E1": {
						"name": "Compras a sujeto excluido SV - E1",
						"title": "Compras a sujeto excluido SV",
						"disabled": 0,
						"is_default": 0,
						"tax_category": "Gravado",
						CAMPO_MARCA_PLANTILLA: 1,
						"taxes": [
							{
								"charge_type": "On Net Total",
								"account_head": asig["iva_credito"],
								"description": "Retención de renta 10 % por pagar",
								"rate": 5.0,
								"add_deduct_tax": "Add",
								"category": "Total",
								"included_in_print_rate": 0,
							},
							{
								"charge_type": "On Net Total",
								"account_head": asig["iva_percibido"],
								"description": "Fila manual extra",
								"rate": 2.0,
								"add_deduct_tax": "Add",
								"category": "Total",
								"included_in_print_rate": 0,
							},
						],
					}
				}
			},
		)

		self.assertEqual(len(plan["actualizar"]), 1)
		entrada = plan["actualizar"][0]
		self.assertEqual(entrada["name"], "Compras a sujeto excluido SV - E1")
		dif = entrada["diferencias"]
		self.assertEqual(
			dif["campos"],
			[{"campo": "tax_category", "actual": "Gravado", "esperado": "No sujeto"}],
		)
		self.assertEqual(len(dif["filas_modificadas"]), 1)
		cambios_f1 = dif["filas_modificadas"][0]["cambios"]
		self.assertIn("account_head", cambios_f1)
		self.assertIn("rate", cambios_f1)
		self.assertIn("add_deduct_tax", cambios_f1)
		self.assertEqual(cambios_f1["add_deduct_tax"], {"actual": "Add", "esperado": "Deduct"})
		self.assertEqual(len(dif["filas_quitar"]), 1)
		self.assertEqual(dif["filas_quitar"][0]["indice"], 2)
		self.assertEqual(dif["filas_quitar"][0]["fila"]["description"], "Fila manual extra")

	def test_tax_category_ocupada_por_otra_plantilla_activa_se_omite(self):
		asig = _asignaciones_completas("E1")
		plan = planificar_impuestos_sv(
			"Empresa Uno",
			"E1",
			asig,
			plantillas_existentes={
				DOCTYPE_VENTA: {
					"Exportación Ajena - E1": {
						"name": "Exportación Ajena - E1",
						"title": "Exportación Ajena",
						"disabled": 0,
						"tax_category": "Exportación",
						CAMPO_MARCA_PLANTILLA: 0,
						"taxes": [],
					}
				},
				DOCTYPE_COMPRA: {
					"No Sujeto Deshabilitada - E1": {
						"name": "No Sujeto Deshabilitada - E1",
						"title": "No Sujeto Deshabilitada",
						"disabled": 1,
						"tax_category": "No sujeto",
						CAMPO_MARCA_PLANTILLA: 0,
						"taxes": [],
					}
				},
			},
		)

		self.assertEqual(len(plan["omitidas"]), 1)
		omitida = plan["omitidas"][0]
		self.assertEqual(omitida["titulo"], "Ventas de exportación SV")
		self.assertIn("Exportación Ajena - E1", omitida["motivo"])
		self.assertIn("Exportación", omitida["motivo"])
		# La deshabilitada en compras NO bloquea Compras a sujeto excluido SV
		creadas = {e["titulo"] for e in plan["crear"]}
		self.assertIn("Compras a sujeto excluido SV", creadas)

	def test_cuentas_invalidas_se_omiten_con_motivo(self):
		asig = _asignaciones_completas("E1")
		cuentas_info = {
			cta: {"name": cta, "company": "Empresa Uno", "is_group": 0, "disabled": 0}
			for cta in asig.values()
		}
		# 1) No existe: iva_percibido
		cuentas_info.pop(asig["iva_percibido"])
		# 2) Otra empresa: retencion_renta_por_pagar
		cuentas_info[asig["retencion_renta_por_pagar"]]["company"] = "Otra Empresa"
		# 3) Grupo: retencion_iva_por_pagar
		cuentas_info[asig["retencion_iva_por_pagar"]]["is_group"] = 1
		# 4) Deshabilitada: iva_retenido
		cuentas_info[asig["iva_retenido"]]["disabled"] = 1

		plan = planificar_impuestos_sv("Empresa Uno", "E1", asig, cuentas_info=cuentas_info)
		omitidas_por_titulo = {e["titulo"]: e for e in plan["omitidas"]}

		self.assertEqual(
			set(omitidas_por_titulo.keys()),
			{
				"Compras gravadas con percepción 1 % SV",
				"Compras a sujeto excluido SV",
				"Compras gravadas con retención 1 % SV",
				"Ventas a contribuyentes con retención 1 % SV",
			},
		)
		self.assertIn("no existe", omitidas_por_titulo["Compras gravadas con percepción 1 % SV"]["motivo"])
		self.assertIn(
			"no pertenece a la empresa", omitidas_por_titulo["Compras a sujeto excluido SV"]["motivo"]
		)
		self.assertIn(
			"es una cuenta de grupo", omitidas_por_titulo["Compras gravadas con retención 1 % SV"]["motivo"]
		)
		self.assertIn(
			"está deshabilitada",
			omitidas_por_titulo["Ventas a contribuyentes con retención 1 % SV"]["motivo"],
		)

	def test_papel_faltante_omite_solo_plantillas_afectadas_y_nombra_campo(self):
		asig = _asignaciones_completas("E1")
		asig["iva_percibido"] = None

		plan = planificar_impuestos_sv("Empresa Uno", "E1", asig)

		self.assertEqual(len(plan["crear"]), 10)
		self.assertEqual(len(plan["omitidas"]), 1)

		omitida = plan["omitidas"][0]
		self.assertEqual(omitida["doctype"], DOCTYPE_COMPRA)
		self.assertEqual(omitida["titulo"], "Compras gravadas con percepción 1 % SV")
		self.assertEqual(omitida["accion"], "omitir")
		self.assertEqual(len(omitida["faltantes"]), 1)
		self.assertEqual(omitida["faltantes"][0]["papel"], "iva_percibido")
		self.assertEqual(omitida["faltantes"][0]["campo"], "kf_cuenta_iva_percibido")
		self.assertIn("IVA percibido (1 %)", omitida["motivo"])
		self.assertNotIn("Company.", omitida["motivo"])
		self.assertNotIn("kf_cuenta_iva_percibido", omitida["motivo"])

	def test_sin_iva_credito_omite_seis_y_crea_cinco(self):
		asig = _asignaciones_completas("E1")
		asig["iva_credito"] = ""

		plan = planificar_impuestos_sv("Empresa Uno", "E1", asig)

		omitidas_titulos = {e["titulo"] for e in plan["omitidas"]}
		creadas_titulos = {e["titulo"] for e in plan["crear"]}

		self.assertEqual(
			omitidas_titulos,
			{
				"IVA 13 % gravado",
				"Exento",
				"No sujeto",
				"Compras gravadas SV",
				"Compras gravadas con percepción 1 % SV",
				"Compras gravadas con retención 1 % SV",
			},
		)
		self.assertEqual(
			creadas_titulos,
			{
				"Compras a sujeto excluido SV",
				"Ventas a contribuyentes SV",
				"Ventas a consumidor final SV",
				"Ventas a contribuyentes con retención 1 % SV",
				"Ventas de exportación SV",
			},
		)

	def test_sin_ningun_papel_solo_crea_exportacion(self):
		plan = planificar_impuestos_sv("Empresa Vacía", "EV", {})
		self.assertEqual(len(plan["crear"]), 1)
		self.assertEqual(plan["crear"][0]["titulo"], "Ventas de exportación SV")
		self.assertEqual(plan["crear"][0]["filas"], [])
		self.assertEqual(len(plan["omitidas"]), 10)

	def test_filas_llevan_cuenta_del_papel_tasa_tipo_y_signo_correctos(self):
		asig = _asignaciones_completas("CUSTOM99")
		plan = planificar_impuestos_sv(
			"Empresa Custom",
			"CUSTOM99",
			asig,
			cost_center="Principal - CUSTOM99",
		)
		por_titulo = {e["titulo"]: e for e in plan["crear"]}

		# 1. Item Tax Templates
		item_grav = por_titulo["IVA 13 % gravado"]["filas"]
		self.assertEqual(
			item_grav,
			[
				{"tax_type": asig["iva_credito"], "tax_rate": 13.0},
				{"tax_type": asig["iva_debito_contribuyentes"], "tax_rate": 13.0},
				{"tax_type": asig["iva_debito_consumidor"], "tax_rate": 13.0},
			],
		)
		for titulo_cero in ("Exento", "No sujeto"):
			self.assertEqual(
				por_titulo[titulo_cero]["filas"],
				[
					{"tax_type": asig["iva_credito"], "tax_rate": 0.0},
					{"tax_type": asig["iva_debito_contribuyentes"], "tax_rate": 0.0},
					{"tax_type": asig["iva_debito_consumidor"], "tax_rate": 0.0},
				],
			)

		# 2. Compras gravadas SV
		c_grav = por_titulo["Compras gravadas SV"]
		self.assertIsNone(c_grav["tax_category"])
		self.assertEqual(len(c_grav["filas"]), 1)
		f0 = c_grav["filas"][0]
		self.assertEqual(f0["account_head"], asig["iva_credito"])
		self.assertEqual(f0["charge_type"], "On Net Total")
		self.assertEqual(f0["add_deduct_tax"], "Add")
		self.assertEqual(f0["category"], "Total")
		self.assertEqual(f0["rate"], 13.0)
		self.assertEqual(f0["cost_center"], "Principal - CUSTOM99")

		# 3. Compras gravadas con percepción 1 % SV
		c_perc = por_titulo["Compras gravadas con percepción 1 % SV"]["filas"]
		self.assertEqual(len(c_perc), 2)
		self.assertEqual(c_perc[0]["account_head"], asig["iva_credito"])
		self.assertEqual(c_perc[0]["add_deduct_tax"], "Add")
		self.assertEqual(c_perc[1]["account_head"], asig["iva_percibido"])
		self.assertEqual(c_perc[1]["rate"], 1.0)
		self.assertEqual(c_perc[1]["add_deduct_tax"], "Add")
		self.assertEqual(c_perc[1]["category"], "Total")

		# 4. Compras gravadas con retención 1 % SV
		c_ret = por_titulo["Compras gravadas con retención 1 % SV"]["filas"]
		self.assertEqual(len(c_ret), 2)
		self.assertEqual(c_ret[0]["account_head"], asig["iva_credito"])
		self.assertEqual(c_ret[0]["add_deduct_tax"], "Add")
		self.assertEqual(c_ret[1]["account_head"], asig["retencion_iva_por_pagar"])
		self.assertEqual(c_ret[1]["rate"], 1.0)
		self.assertEqual(c_ret[1]["add_deduct_tax"], "Deduct")
		self.assertEqual(c_ret[1]["category"], "Total")

		# 5. Compras a sujeto excluido SV
		c_fse = por_titulo["Compras a sujeto excluido SV"]
		self.assertEqual(c_fse["tax_category"], "No sujeto")
		self.assertEqual(len(c_fse["filas"]), 1)
		self.assertEqual(c_fse["filas"][0]["account_head"], asig["retencion_renta_por_pagar"])
		self.assertEqual(c_fse["filas"][0]["rate"], 10.0)
		self.assertEqual(c_fse["filas"][0]["add_deduct_tax"], "Deduct")
		self.assertEqual(c_fse["filas"][0]["category"], "Total")

		# 6. Ventas a contribuyentes SV
		v_ccf = por_titulo["Ventas a contribuyentes SV"]
		self.assertIsNone(v_ccf["tax_category"])
		self.assertEqual(len(v_ccf["filas"]), 1)
		self.assertEqual(v_ccf["filas"][0]["account_head"], asig["iva_debito_contribuyentes"])
		self.assertEqual(v_ccf["filas"][0]["rate"], 13.0)
		self.assertEqual(v_ccf["filas"][0]["included_in_print_rate"], 0)
		self.assertNotIn("add_deduct_tax", v_ccf["filas"][0])

		# 7. Ventas a consumidor final SV
		v_cf = por_titulo["Ventas a consumidor final SV"]
		self.assertIsNone(v_cf["tax_category"])
		self.assertEqual(len(v_cf["filas"]), 1)
		self.assertEqual(v_cf["filas"][0]["account_head"], asig["iva_debito_consumidor"])
		self.assertEqual(v_cf["filas"][0]["rate"], 13.0)
		self.assertEqual(v_cf["filas"][0]["included_in_print_rate"], 1)

		# 8. Ventas a contribuyentes con retención 1 % SV
		v_ret = por_titulo["Ventas a contribuyentes con retención 1 % SV"]
		self.assertIsNone(v_ret["tax_category"])
		self.assertEqual(len(v_ret["filas"]), 2)
		self.assertEqual(v_ret["filas"][0]["account_head"], asig["iva_debito_contribuyentes"])
		self.assertEqual(v_ret["filas"][0]["rate"], 13.0)
		self.assertEqual(v_ret["filas"][1]["account_head"], asig["iva_retenido"])
		self.assertEqual(v_ret["filas"][1]["charge_type"], "On Net Total")
		self.assertEqual(v_ret["filas"][1]["rate"], -1.0)
		self.assertEqual(v_ret["filas"][1]["included_in_print_rate"], 0)

		# 9. Ventas de exportación SV
		v_exp = por_titulo["Ventas de exportación SV"]
		self.assertEqual(v_exp["tax_category"], "Exportación")
		self.assertEqual(v_exp["filas"], [])

	def test_cuenta_compartida_iva_debito_deduplica_item_tax_template(self):
		asig = _asignaciones_completas("E2")
		cuenta_compartida = "210300 - IVA DEBITO GENERAL - E2"
		asig["iva_debito_contribuyentes"] = cuenta_compartida
		asig["iva_debito_consumidor"] = cuenta_compartida

		plan = planificar_impuestos_sv("Empresa Dos", "E2", asig)
		por_titulo = {e["titulo"]: e for e in plan["crear"]}

		for titulo, tasa in (("IVA 13 % gravado", 13.0), ("Exento", 0.0), ("No sujeto", 0.0)):
			self.assertEqual(
				por_titulo[titulo]["filas"],
				[
					{"tax_type": asig["iva_credito"], "tax_rate": tasa},
					{"tax_type": cuenta_compartida, "tax_rate": tasa},
				],
			)


class TestSavepointYOrquestacionUnitaria(unittest.TestCase):
	def _construir_frappe_falso(self, asig: dict[str, str]):
		estado: dict[str, list[str]] = {"categorias": [], "plantillas": []}
		snapshots: dict[str, dict[str, list[str]]] = {}
		eventos_sp: list[tuple[str, str]] = []

		class _FakeDB:
			def savepoint(self, nombre: str) -> None:
				eventos_sp.append(("savepoint", nombre))
				snapshots[nombre] = {
					"categorias": list(estado["categorias"]),
					"plantillas": list(estado["plantillas"]),
				}

			def rollback(self, *, save_point: str | None = None) -> None:
				eventos_sp.append(("rollback", save_point or ""))
				if save_point and save_point in snapshots:
					estado["categorias"] = list(snapshots[save_point]["categorias"])
					estado["plantillas"] = list(snapshots[save_point]["plantillas"])

			def release_savepoint(self, nombre: str) -> None:
				eventos_sp.append(("release", nombre))

			def exists(self, doctype: str, name: str) -> bool:
				if doctype == DOCTYPE_CATEGORIA:
					return name in estado["categorias"]
				return False

		class _FakeDoc:
			def __init__(self, payload: dict[str, object]):
				self.payload = payload

			def insert(self, ignore_permissions: bool = False) -> None:
				if self.payload.get("doctype") == DOCTYPE_CATEGORIA:
					estado["categorias"].append(str(self.payload["title"]))

		company_data: dict[str, object] = {
			"name": "Empresa SP",
			"abbr": "SP",
			"cost_center": "Principal - SP",
		}
		for clave, cuenta in asig.items():
			company_data[PAPELES_POR_CLAVE[clave].campo] = cuenta

		fake_frappe = types.ModuleType("frappe")
		fake_frappe.db = _FakeDB()
		fake_frappe.get_doc = lambda *args, **kwargs: (
			company_data if args == ("Company", "Empresa SP") else _FakeDoc(args[0])
		)
		fake_frappe.get_all = lambda *args, **kwargs: []

		fake_utils = types.ModuleType("frappe.utils")
		fake_utils.cint = lambda v: int(v or 0)
		fake_frappe.utils = fake_utils

		return fake_frappe, fake_utils, estado, eventos_sp

	def test_savepoint_revierte_categorias_y_primera_plantilla_si_falla_segunda(self):
		asig = _asignaciones_completas("SP")
		fake_frappe, fake_utils, estado, eventos_sp = self._construir_frappe_falso(asig)
		cuentas_info = {
			cta: {"name": cta, "company": "Empresa SP", "is_group": 0, "disabled": 0} for cta in asig.values()
		}
		llamadas = {"n": 0}

		def _aplicar_con_fallo(_company: str, entrada: dict[str, object]) -> None:
			llamadas["n"] += 1
			if llamadas["n"] == 1:
				estado["plantillas"].append(str(entrada["name"]))
				return
			raise RuntimeError("Fallo simulado en segunda plantilla")

		with (
			patch.dict(sys.modules, {"frappe": fake_frappe, "frappe.utils": fake_utils}),
			patch("kontaflow_sv.configuracion.impuestos_sv._verificar_acceso_empresa"),
			patch(
				"kontaflow_sv.configuracion.impuestos_sv._cargar_plantillas_existentes",
				return_value={dt: {} for dt in DOCTYPES_PLANTILLA},
			),
			patch(
				"kontaflow_sv.configuracion.impuestos_sv._cargar_info_cuentas",
				return_value=cuentas_info,
			),
			patch(
				"kontaflow_sv.configuracion.impuestos_sv._aplicar_plantilla",
				side_effect=_aplicar_con_fallo,
			),
		):
			with self.assertRaisesRegex(RuntimeError, "Fallo simulado"):
				instalar_impuestos_sv("Empresa SP", confirmar=1)

		self.assertEqual(llamadas["n"], 2)
		self.assertEqual(
			eventos_sp,
			[
				("savepoint", "kf_instalar_impuestos_sv"),
				("rollback", "kf_instalar_impuestos_sv"),
			],
		)
		self.assertEqual(estado["categorias"], [])
		self.assertEqual(estado["plantillas"], [])

	def test_sin_cambios_no_invoca_aplicar_plantilla(self):
		asig = _asignaciones_completas("SP")
		fake_frappe, fake_utils, _estado, eventos_sp = self._construir_frappe_falso(asig)
		plan_base = planificar_impuestos_sv("Empresa SP", "SP", asig, cost_center="Principal - SP")
		existentes: dict[str, dict[str, dict[str, object]]] = {dt: {} for dt in DOCTYPES_PLANTILLA}
		for entrada in plan_base["crear"]:
			existentes[entrada["doctype"]][entrada["name"]] = {
				"name": entrada["name"],
				"title": entrada["titulo"],
				"disabled": 0,
				"is_default": 0,
				"tax_category": entrada["tax_category"],
				CAMPO_MARCA_PLANTILLA: 1,
				"taxes": entrada["filas"],
			}
		cuentas_info = {
			cta: {"name": cta, "company": "Empresa SP", "is_group": 0, "disabled": 0} for cta in asig.values()
		}

		with (
			patch.dict(sys.modules, {"frappe": fake_frappe, "frappe.utils": fake_utils}),
			patch("kontaflow_sv.configuracion.impuestos_sv._verificar_acceso_empresa"),
			patch(
				"kontaflow_sv.configuracion.impuestos_sv._cargar_plantillas_existentes",
				return_value=existentes,
			),
			patch(
				"kontaflow_sv.configuracion.impuestos_sv._cargar_info_cuentas",
				return_value=cuentas_info,
			),
			patch("kontaflow_sv.configuracion.impuestos_sv._aplicar_plantilla") as mock_aplicar,
		):
			res = instalar_impuestos_sv("Empresa SP", confirmar=1)

		self.assertTrue(res["aplicado"])
		self.assertEqual(res["crear"], [])
		self.assertEqual(res["actualizar"], [])
		self.assertEqual(len(res["sin_cambios"]), 11)
		mock_aplicar.assert_not_called()
		self.assertEqual(
			eventos_sp,
			[
				("savepoint", "kf_instalar_impuestos_sv"),
				("release", "kf_instalar_impuestos_sv"),
			],
		)


if __name__ == "__main__":
	unittest.main()
