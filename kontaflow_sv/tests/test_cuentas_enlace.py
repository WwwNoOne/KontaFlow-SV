"""Pruebas unitarias de cuentas de enlace por empresa (sin base de datos)."""

from __future__ import annotations

import json
import unittest
from typing import Any

from kontaflow_sv.configuracion.campos_fiscales import (
	CAMPOS_FISCALES,
	DOCTYPES_FISCALES,
	_nombres_kf_obsoletos,
)
from kontaflow_sv.configuracion.cuentas_enlace import (
	CAMPOS_CUENTAS_ENLACE,
	INSERT_AFTER_SECCION,
	PAPELES_CUENTA,
	PAPELES_POR_CLAVE,
	SECCION_CUENTAS_ENLACE,
	_validar_doc_con_buscador,
	asignar_tipos_cuenta_doc,
	normalizar_nombre_cuenta,
	papeles_obligatorios_faltantes,
	proponer_cuentas_enlace,
	validar_cuentas_enlace,
)
from kontaflow_sv.configuracion.registro_campos import CAMPOS_KF_VIGENTES, nombres_kf_obsoletos


def _catalogo_formato_a_ficticio() -> list[dict[str, Any]]:
	"""Catálogo ficticio estilo formato A: PROVEED0RES, débito separado, dos bancos, sin 110600."""
	return [
		{
			"name": "1 - ACTIVO - EMP",
			"account_number": "1",
			"account_name": "ACTIVO",
			"root_type": "Asset",
			"is_group": 1,
		},
		{
			"name": "110101 - CAJA CHICA - EMP",
			"account_number": "110101",
			"account_name": "CAJA CHICA",
			"root_type": "Asset",
			"is_group": 0,
		},
		{
			"name": "11010201 - BANCO AGRICOLA CUENTA CORRIENTE - EMP",
			"account_number": "11010201",
			"account_name": "BANCO AGRICOLA CUENTA CORRIENTE",
			"root_type": "Asset",
			"is_group": 0,
		},
		{
			"name": "11010202 - CUENTA DE AHORRO CUSCATLAN - EMP",
			"account_number": "11010202",
			"account_name": "CUENTA DE AHORRO CUSCATLAN",
			"root_type": "Asset",
			"is_group": 0,
		},
		{
			"name": "110201 - CLIENTES LOCALES - EMP",
			"account_number": "110201",
			"account_name": "CLIENTES LOCALES",
			"root_type": "Asset",
			"is_group": 0,
		},
		{
			"name": "110401 - INVENTARIO DE MERCADERIA - EMP",
			"account_number": "110401",
			"account_name": "INVENTARIO DE MERCADERIA",
			"root_type": "Asset",
			"is_group": 0,
		},
		{
			"name": "110501 - IVA CRÉDITO FISCAL - EMP",
			"account_number": "110501",
			"account_name": "IVA CRÉDITO FISCAL",
			"root_type": "Asset",
			"is_group": 0,
		},
		{
			"name": "210101 - PROVEED0RES LOCALES - EMP",
			"account_number": "210101",
			"account_name": "PROVEED0RES LOCALES",
			"root_type": "Liability",
			"is_group": 0,
		},
		{
			"name": "210301 - IVA DÉBITO FISCAL CONTRIBUYENTES - EMP",
			"account_number": "210301",
			"account_name": "IVA DÉBITO FISCAL CONTRIBUYENTES",
			"root_type": "Liability",
			"is_group": 0,
		},
		{
			"name": "210302 - IVA DÉBITO FISCAL CONSUMIDOR FINAL - EMP",
			"account_number": "210302",
			"account_name": "IVA DÉBITO FISCAL CONSUMIDOR FINAL",
			"root_type": "Liability",
			"is_group": 0,
		},
		{
			"name": "210401 - RETENCIÓN DE RENTA POR PAGAR - EMP",
			"account_number": "210401",
			"account_name": "RETENCIÓN DE RENTA POR PAGAR",
			"root_type": "Liability",
			"is_group": 0,
		},
		{
			"name": "210501 - PAGO A CUENTA POR PAGAR - EMP",
			"account_number": "210501",
			"account_name": "PAGO A CUENTA POR PAGAR",
			"root_type": "Liability",
			"is_group": 0,
		},
		{
			"name": "410101 - COSTO DE VENTA - EMP",
			"account_number": "410101",
			"account_name": "COSTO DE VENTA",
			"root_type": "Expense",
			"is_group": 0,
		},
		{
			"name": "429901 - GASTOS POR CLASIFICAR - EMP",
			"account_number": "429901",
			"account_name": "GASTOS POR CLASIFICAR",
			"root_type": "Expense",
			"is_group": 0,
		},
		{
			"name": "510101 - VENTAS GRAVADAS - EMP",
			"account_number": "510101",
			"account_name": "VENTAS GRAVADAS",
			"root_type": "Income",
			"is_group": 0,
		},
	]


def _cuentas_en_memoria() -> dict[str, dict[str, Any]]:
	return {
		"2101 - PROVEEDORES - EMP": {
			"name": "2101 - PROVEEDORES - EMP",
			"company": "Empresa Prueba",
			"is_group": 0,
			"root_type": "Liability",
			"account_type": "",
		},
		"1102 - CLIENTES - EMP": {
			"name": "1102 - CLIENTES - EMP",
			"company": "Empresa Prueba",
			"is_group": 0,
			"root_type": "Asset",
			"account_type": "Receivable",
		},
		"1101 - BANCO - EMP": {
			"name": "1101 - BANCO - EMP",
			"company": "Empresa Prueba",
			"is_group": 0,
			"root_type": "Asset",
			"account_type": "",
		},
		"110600 - IVA CREDITO - EMP": {
			"name": "110600 - IVA CREDITO - EMP",
			"company": "Empresa Prueba",
			"is_group": 0,
			"root_type": "Asset",
			"account_type": "",
		},
		"2103 - IVA DEBITO - EMP": {
			"name": "2103 - IVA DEBITO - EMP",
			"company": "Empresa Prueba",
			"is_group": 0,
			"root_type": "Liability",
			"account_type": "Tax",
		},
		"4901 - REDONDEO GASTO - EMP": {
			"name": "4901 - REDONDEO GASTO - EMP",
			"company": "Empresa Prueba",
			"is_group": 0,
			"root_type": "Expense",
			"account_type": "",
		},
		"5901 - REDONDEO INGRESO - EMP": {
			"name": "5901 - REDONDEO INGRESO - EMP",
			"company": "Empresa Prueba",
			"is_group": 0,
			"root_type": "Income",
			"account_type": "Round Off",
		},
		"4299 - POR CLASIFICAR - EMP": {
			"name": "4299 - POR CLASIFICAR - EMP",
			"company": "Empresa Prueba",
			"is_group": 0,
			"root_type": "Expense",
			"account_type": "Chargeable",
		},
		"21 - GRUPO PASIVO - EMP": {
			"name": "21 - GRUPO PASIVO - EMP",
			"company": "Empresa Prueba",
			"is_group": 1,
			"root_type": "Liability",
			"account_type": "",
		},
		"2101 - PROVEEDORES - OTRA": {
			"name": "2101 - PROVEEDORES - OTRA",
			"company": "Otra Empresa",
			"is_group": 0,
			"root_type": "Liability",
			"account_type": "",
		},
		"1199 - CONFLICTO TIPO - EMP": {
			"name": "1199 - CONFLICTO TIPO - EMP",
			"company": "Empresa Prueba",
			"is_group": 0,
			"root_type": "Asset",
			"account_type": "Cash",
		},
		"2109 - PROVEEDORES DESHABILITADA - EMP": {
			"name": "2109 - PROVEEDORES DESHABILITADA - EMP",
			"company": "Empresa Prueba",
			"is_group": 0,
			"disabled": 1,
			"root_type": "Liability",
			"account_type": "",
		},
	}


class _FakeCompanyDoc:
	def __init__(
		self,
		name: str,
		valores: dict[str, Any],
		cambiados: set[str] | None = None,
		nuevo: bool = False,
	):
		self.name = name
		self._valores = dict(valores)
		self._cambiados = set(cambiados or ())
		self._nuevo = nuevo

	def get(self, campo: str) -> Any:
		return self._valores.get(campo)

	def is_new(self) -> bool:
		return self._nuevo

	def has_value_changed(self, campo: str) -> bool:
		return campo in self._cambiados


class _FakeAccountDoc:
	def __init__(self, name: str, company: str, is_group: int = 0, account_type: str = ""):
		self.name = name
		self.company = company
		self.is_group = is_group
		self.account_type = account_type
		self.guardados = 0

	def save(self) -> None:
		self.guardados += 1


class TestDefinicionCuentasEnlace(unittest.TestCase):
	def test_tabla_unica_y_campos_kf_en_company(self):
		self.assertEqual(len(PAPELES_CUENTA), 23)
		campos_kf = [p for p in PAPELES_CUENTA if p.es_campo_kf]
		campos_erpnext = [p for p in PAPELES_CUENTA if not p.es_campo_kf]
		obligatorios = [p for p in PAPELES_CUENTA if p.obligatorio]

		self.assertEqual(len(campos_kf), 15)
		self.assertEqual(len(campos_erpnext), 8)
		self.assertEqual(len(obligatorios), 8)

		self.assertEqual(PAPELES_POR_CLAVE["iva_percibido"].etiqueta, "IVA percibido (1 %)")

		for clave, etiqueta, campo, tipo_raiz in (
			("iva_por_pagar", "IVA por pagar", "kf_cuenta_iva_por_pagar", "Liability"),
			("remanente_iva", "Remanente de IVA", "kf_cuenta_remanente_iva", "Asset"),
			(
				"iva_pendiente_aplicar",
				"IVA pendiente por aplicar",
				"kf_cuenta_iva_pendiente_aplicar",
				"Asset",
			),
			(
				"iva_percibido_por_pagar",
				"IVA percibido por pagar (1 %)",
				"kf_cuenta_iva_percibido_por_pagar",
				"Liability",
			),
			(
				"renta_retenida_a_favor",
				"Renta retenida a favor",
				"kf_cuenta_renta_retenida_a_favor",
				"Asset",
			),
			(
				"tributos_especiales_por_pagar",
				"Tributos especiales por pagar",
				"kf_cuenta_tributos_especiales_por_pagar",
				"Liability",
			),
		):
			papel = PAPELES_POR_CLAVE[clave]
			self.assertEqual(papel.etiqueta, etiqueta)
			self.assertEqual(papel.campo, campo)
			self.assertEqual(papel.tipos_raiz, (tipo_raiz,))
			self.assertEqual(papel.account_type, "Tax")
			self.assertFalse(papel.obligatorio)

		definiciones = CAMPOS_CUENTAS_ENLACE["Company"]
		self.assertEqual(len(definiciones), 16)
		cabecera = definiciones[0]
		self.assertEqual(cabecera["fieldname"], SECCION_CUENTAS_ENLACE)
		self.assertEqual(cabecera["label"], "Cuentas SV (KontaFlow)")
		self.assertEqual(cabecera["fieldtype"], "Section Break")
		self.assertEqual(cabecera["collapsible"], 1)
		self.assertEqual(cabecera["insert_after"], INSERT_AFTER_SECCION)

		anterior = SECCION_CUENTAS_ENLACE
		for definicion, papel in zip(definiciones[1:], campos_kf, strict=True):
			self.assertEqual(definicion["fieldname"], papel.campo)
			self.assertEqual(definicion["fieldtype"], "Link")
			self.assertEqual(definicion["options"], "Account")
			self.assertEqual(definicion["insert_after"], anterior)
			self.assertNotIn("reqd", definicion)

			filtros = json.loads(definicion["link_filters"])
			self.assertIn(["Account", "company", "=", "eval:doc.name"], filtros)
			self.assertIn(["Account", "is_group", "=", 0], filtros)
			self.assertIn(["Account", "root_type", "=", papel.tipos_raiz[0]], filtros)
			anterior = papel.campo


class TestRegistroUnicoCamposKf(unittest.TestCase):
	def test_registro_contiene_campos_fiscales_y_cuentas_enlace_y_no_marca_nuevos_obsoletos(self):
		for doctype in DOCTYPES_FISCALES:
			esperados_fiscales = {c["fieldname"] for c in CAMPOS_FISCALES[doctype]}
			self.assertTrue(esperados_fiscales.issubset(CAMPOS_KF_VIGENTES[doctype]))

		esperados_enlace = {c["fieldname"] for c in CAMPOS_CUENTAS_ENLACE["Company"]}
		self.assertTrue(esperados_enlace.issubset(CAMPOS_KF_VIGENTES["Company"]))
		self.assertTrue(
			{
				"kf_cuenta_iva_por_pagar",
				"kf_cuenta_remanente_iva",
				"kf_cuenta_iva_pendiente_aplicar",
				"kf_cuenta_iva_percibido_por_pagar",
				"kf_cuenta_renta_retenida_a_favor",
				"kf_cuenta_tributos_especiales_por_pagar",
			}.issubset(CAMPOS_KF_VIGENTES["Company"])
		)

		existentes_company = [
			{"name": f"Company-{c['fieldname']}", "fieldname": c["fieldname"]}
			for c in CAMPOS_CUENTAS_ENLACE["Company"]
		] + [
			{"name": "Company-kf_seccion_fiscal", "fieldname": "kf_seccion_fiscal"},
			{"name": "Company-kf_nrc", "fieldname": "kf_nrc"},
			{"name": "Company-kf_campo_viejo", "fieldname": "kf_campo_viejo"},
			{"name": "Company-custom_otro", "fieldname": "custom_otro"},
		]

		# Tanto nombres_kf_obsoletos como _nombres_kf_obsoletos (usado por instalar_campos_fiscales)
		# deben respetar el registro único y marcar solo el campo realmente obsoleto.
		self.assertEqual(
			nombres_kf_obsoletos("Company", existentes_company),
			["Company-kf_campo_viejo"],
		)
		self.assertEqual(
			_nombres_kf_obsoletos("Company", existentes_company),
			["Company-kf_campo_viejo"],
		)


class TestPropuestaCuentasEnlace(unittest.TestCase):
	def test_normalizar_nombre_cuenta(self):
		self.assertEqual(normalizar_nombre_cuenta("  PR0VEED0RES   lócales "), "PROVEEDORES LOCALES")
		self.assertEqual(normalizar_nombre_cuenta("IVA, CRÉDITO FISCAL 13%"), "IVA, CREDITO FISCAL 13%")
		self.assertEqual(normalizar_nombre_cuenta("110600"), "110600")

	def test_propuesta_catalogo_formato_a_ficticio(self):
		prop = proponer_cuentas_enlace(_catalogo_formato_a_ficticio())

		self.assertEqual(set(prop.keys()), set(PAPELES_POR_CLAVE.keys()))
		self.assertEqual(prop["proveedores"]["propuesta"], "210101 - PROVEED0RES LOCALES - EMP")
		self.assertEqual(prop["clientes"]["propuesta"], "110201 - CLIENTES LOCALES - EMP")
		self.assertEqual(prop["caja_chica"]["propuesta"], "110101 - CAJA CHICA - EMP")
		self.assertEqual(prop["ventas"]["propuesta"], "510101 - VENTAS GRAVADAS - EMP")
		self.assertEqual(prop["iva_credito"]["propuesta"], "110501 - IVA CRÉDITO FISCAL - EMP")
		self.assertEqual(
			prop["iva_debito_contribuyentes"]["propuesta"],
			"210301 - IVA DÉBITO FISCAL CONTRIBUYENTES - EMP",
		)
		self.assertEqual(
			prop["iva_debito_consumidor"]["propuesta"],
			"210302 - IVA DÉBITO FISCAL CONSUMIDOR FINAL - EMP",
		)
		self.assertEqual(
			prop["retencion_renta_por_pagar"]["propuesta"], "210401 - RETENCIÓN DE RENTA POR PAGAR - EMP"
		)
		self.assertEqual(prop["pago_a_cuenta"]["propuesta"], "210501 - PAGO A CUENTA POR PAGAR - EMP")
		self.assertEqual(prop["gastos_por_clasificar"]["propuesta"], "429901 - GASTOS POR CLASIFICAR - EMP")
		self.assertEqual(prop["costo_venta"]["propuesta"], "410101 - COSTO DE VENTA - EMP")
		self.assertEqual(prop["inventario"]["propuesta"], "110401 - INVENTARIO DE MERCADERIA - EMP")

		# Dos bancos -> nunca adivina: propuesta es None y devuelve ambos candidatos.
		self.assertIsNone(prop["banco"]["propuesta"])
		self.assertEqual(
			prop["banco"]["candidatos"],
			[
				"11010201 - BANCO AGRICOLA CUENTA CORRIENTE - EMP",
				"11010202 - CUENTA DE AHORRO CUSCATLAN - EMP",
			],
		)

		# Papeles sin candidato quedan vacíos.
		self.assertIsNone(prop["redondeo"]["propuesta"])
		self.assertEqual(prop["redondeo"]["candidatos"], [])
		self.assertIsNone(prop["iva_percibido"]["propuesta"])

	def test_propuesta_prioriza_codigo_110600_para_iva_credito(self):
		cuentas = [
			{
				"name": "110600 - IVA, CRÉDITO FISCAL - EMP",
				"account_number": "110600",
				"account_name": "IVA, CRÉDITO FISCAL",
				"root_type": "Asset",
				"is_group": 0,
			},
			{
				"name": "110601 - OTRO CREDITO FISCAL - EMP",
				"account_number": "110601",
				"account_name": "OTRO CREDITO FISCAL",
				"root_type": "Asset",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertEqual(prop["iva_credito"]["propuesta"], "110600 - IVA, CRÉDITO FISCAL - EMP")
		self.assertIn("110600", prop["iva_credito"]["motivo"])

	def test_cuenta_de_grupo_nunca_se_propone(self):
		cuentas = [
			{
				"name": "110600 - IVA CREDITO FISCAL GRUPO - EMP",
				"account_number": "110600",
				"account_name": "IVA CREDITO FISCAL",
				"root_type": "Asset",
				"is_group": 1,
			},
			{
				"name": "2101 - PROVEEDORES GRUPO - EMP",
				"account_number": "2101",
				"account_name": "PROVEEDORES",
				"root_type": "Liability",
				"is_group": 1,
			},
			{
				"name": "1101 - CAJA CHICA GRUPO - EMP",
				"account_number": "1101",
				"account_name": "CAJA CHICA",
				"root_type": "Asset",
				"is_group": 1,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["iva_credito"]["propuesta"])
		self.assertEqual(prop["iva_credito"]["candidatos"], [])
		self.assertIsNone(prop["proveedores"]["propuesta"])
		self.assertEqual(prop["proveedores"]["candidatos"], [])
		self.assertIsNone(prop["caja_chica"]["propuesta"])
		self.assertEqual(prop["caja_chica"]["candidatos"], [])

	def test_catalogo_pequeno_con_un_solo_iva_debito_generico_propone_para_ambos(self):
		cuentas = [
			{
				"name": "2103 - IVA DÉBITO FISCAL - EMP",
				"account_number": "2103",
				"account_name": "IVA DÉBITO FISCAL",
				"root_type": "Liability",
				"is_group": 0,
			}
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertEqual(prop["iva_debito_contribuyentes"]["propuesta"], "2103 - IVA DÉBITO FISCAL - EMP")
		self.assertEqual(prop["iva_debito_consumidor"]["propuesta"], "2103 - IVA DÉBITO FISCAL - EMP")
		self.assertIsNone(prop["iva_por_pagar"]["propuesta"])

	def test_catalogo_cinco_cuentas_iva_con_ancestros_no_se_cruzan(self):
		cuentas = [
			{
				"name": "2103 - DEBITO FISCAL IVA - EMP",
				"account_number": "2103",
				"account_name": "DEBITO FISCAL IVA",
				"root_type": "Liability",
				"is_group": 1,
			},
			{
				"name": "210301 - POR VENTAS A CONSUMIDOR FINAL - EMP",
				"account_number": "210301",
				"account_name": "POR VENTAS A CONSUMIDOR FINAL",
				"parent_account": "2103 - DEBITO FISCAL IVA - EMP",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210302 - POR VENTAS A CONTRIBUYENTES - EMP",
				"account_number": "210302",
				"account_name": "POR VENTAS A CONTRIBUYENTES",
				"parent_account": "2103 - DEBITO FISCAL IVA - EMP",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210303 - IVA POR PAGAR - EMP",
				"account_number": "210303",
				"account_name": "IVA POR PAGAR",
				"parent_account": "2103 - DEBITO FISCAL IVA - EMP",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "110601 - IVA CREDITO FISCAL - EMP",
				"account_number": "110601",
				"account_name": "IVA CREDITO FISCAL",
				"root_type": "Asset",
				"is_group": 0,
			},
			{
				"name": "110602 - REMANENTE DE IVA - EMP",
				"account_number": "110602",
				"account_name": "REMANENTE DE IVA",
				"root_type": "Asset",
				"is_group": 0,
			},
			{
				"name": "110603 - IVA PENDIENTE POR APLICAR - EMP",
				"account_number": "110603",
				"account_name": "IVA PENDIENTE POR APLICAR",
				"root_type": "Asset",
				"is_group": 0,
			},
			{
				"name": "210401 - RETENCION DE IVA POR PAGAR - EMP",
				"account_number": "210401",
				"account_name": "RETENCION DE IVA POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "110604 - IMPUESTOS POR RECUPERAR - EMP",
				"account_number": "110604",
				"account_name": "IMPUESTOS POR RECUPERAR",
				"root_type": "Asset",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)

		esperado = {
			"iva_debito_consumidor": "210301 - POR VENTAS A CONSUMIDOR FINAL - EMP",
			"iva_debito_contribuyentes": "210302 - POR VENTAS A CONTRIBUYENTES - EMP",
			"iva_por_pagar": "210303 - IVA POR PAGAR - EMP",
			"iva_credito": "110601 - IVA CREDITO FISCAL - EMP",
			"remanente_iva": "110602 - REMANENTE DE IVA - EMP",
			"iva_pendiente_aplicar": "110603 - IVA PENDIENTE POR APLICAR - EMP",
		}
		for papel, cuenta_esperada in esperado.items():
			self.assertEqual(prop[papel]["propuesta"], cuenta_esperada, f"Falló papel {papel}")
			self.assertEqual(prop[papel]["candidatos"], [cuenta_esperada], f"Candidatos cruzados en {papel}")

		# Ninguna cuenta de grupo ni cuenta de ruido se propuso.
		propuestas_elegidas = {prop[p]["propuesta"] for p in esperado}
		self.assertEqual(len(propuestas_elegidas), len(esperado))
		self.assertNotIn("2103 - DEBITO FISCAL IVA - EMP", propuestas_elegidas)
		self.assertNotIn("210401 - RETENCION DE IVA POR PAGAR - EMP", propuestas_elegidas)
		self.assertNotIn("110604 - IMPUESTOS POR RECUPERAR - EMP", propuestas_elegidas)

	def test_ancestros_inferidos_por_codigo_sin_parent_account(self):
		cuentas = [
			{
				"name": "2103 - DEBITO FISCAL IVA - EMP",
				"account_number": "2103",
				"account_name": "DEBITO FISCAL IVA",
				"root_type": "Liability",
				"is_group": 1,
			},
			{
				"name": "210301 - POR VENTAS A CONSUMIDOR FINAL - EMP",
				"account_number": "210301",
				"account_name": "POR VENTAS A CONSUMIDOR FINAL",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210302 - POR VENTAS A CONTRIBUYENTES - EMP",
				"account_number": "210302",
				"account_name": "POR VENTAS A CONTRIBUYENTES",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "1106 - IVA CREDITO FISCAL - EMP",
				"account_number": "1106",
				"account_name": "IVA CREDITO FISCAL",
				"root_type": "Asset",
				"is_group": 1,
			},
			{
				"name": "110601 - POR COMPRAS LOCALES - EMP",
				"account_number": "110601",
				"account_name": "POR COMPRAS LOCALES",
				"root_type": "Asset",
				"is_group": 0,
			},
			{
				"name": "110602 - REMANENTE - EMP",
				"account_number": "110602",
				"account_name": "REMANENTE",
				"root_type": "Asset",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertEqual(
			prop["iva_debito_consumidor"]["propuesta"], "210301 - POR VENTAS A CONSUMIDOR FINAL - EMP"
		)
		self.assertEqual(
			prop["iva_debito_contribuyentes"]["propuesta"], "210302 - POR VENTAS A CONTRIBUYENTES - EMP"
		)
		# IVA crédito ya no hereda por ancestro: exige código 110600 o marcador en nombre propio.
		self.assertIsNone(prop["iva_credito"]["propuesta"])
		self.assertEqual(prop["iva_credito"]["candidatos"], [])
		self.assertEqual(prop["remanente_iva"]["propuesta"], "110602 - REMANENTE - EMP")

	def test_negativo_catalogo_sin_credito_fiscal_deja_iva_credito_vacio(self):
		cuentas = [
			{
				"name": "1106 - IVA CREDITO FISCAL - EMP",
				"account_number": "1106",
				"account_name": "IVA CREDITO FISCAL",
				"root_type": "Asset",
				"is_group": 1,
			},
			{
				"name": "110601 - REMANENTE DE IVA - EMP",
				"account_number": "110601",
				"account_name": "REMANENTE DE IVA",
				"parent_account": "1106 - IVA CREDITO FISCAL - EMP",
				"root_type": "Asset",
				"is_group": 0,
			},
			{
				"name": "110602 - IVA PENDIENTE POR APLICAR - EMP",
				"account_number": "110602",
				"account_name": "IVA PENDIENTE POR APLICAR",
				"parent_account": "1106 - IVA CREDITO FISCAL - EMP",
				"root_type": "Asset",
				"is_group": 0,
			},
			{
				"name": "110603 - IMPUESTOS POR RECUPERAR - EMP",
				"account_number": "110603",
				"account_name": "IMPUESTOS POR RECUPERAR",
				"parent_account": "1106 - IVA CREDITO FISCAL - EMP",
				"root_type": "Asset",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["iva_credito"]["propuesta"])
		self.assertEqual(prop["iva_credito"]["candidatos"], [])
		self.assertEqual(prop["remanente_iva"]["propuesta"], "110601 - REMANENTE DE IVA - EMP")
		self.assertEqual(
			prop["iva_pendiente_aplicar"]["propuesta"], "110602 - IVA PENDIENTE POR APLICAR - EMP"
		)

	def test_negativo_iva_por_pagar_unica_cuenta_no_se_propone_a_iva_debito(self):
		cuentas = [
			{
				"name": "2103 - DEBITO FISCAL IVA - EMP",
				"account_number": "2103",
				"account_name": "DEBITO FISCAL IVA",
				"root_type": "Liability",
				"is_group": 1,
			},
			{
				"name": "210301 - IVA POR PAGAR - EMP",
				"account_number": "210301",
				"account_name": "IVA POR PAGAR",
				"parent_account": "2103 - DEBITO FISCAL IVA - EMP",
				"root_type": "Liability",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["iva_debito_contribuyentes"]["propuesta"])
		self.assertEqual(prop["iva_debito_contribuyentes"]["candidatos"], [])
		self.assertIsNone(prop["iva_debito_consumidor"]["propuesta"])
		self.assertEqual(prop["iva_debito_consumidor"]["candidatos"], [])
		self.assertEqual(prop["iva_por_pagar"]["propuesta"], "210301 - IVA POR PAGAR - EMP")

	def test_propuesta_iva_debito_e_iva_por_pagar_excluyen_retencion_y_percepcion(self):
		cuentas = [
			{
				"name": "210301 - IVA POR PAGAR - EMP",
				"account_number": "210301",
				"account_name": "IVA POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210401 - RETENCIÓN DE IVA POR PAGAR - EMP",
				"account_number": "210401",
				"account_name": "RETENCIÓN DE IVA POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210402 - IVA RETENIDO POR PAGAR - EMP",
				"account_number": "210402",
				"account_name": "IVA RETENIDO POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210403 - IVA PERCIBIDO POR PAGAR - EMP",
				"account_number": "210403",
				"account_name": "IVA PERCIBIDO POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210404 - PERCEPCIÓN DE IVA POR PAGAR - EMP",
				"account_number": "210404",
				"account_name": "PERCEPCIÓN DE IVA POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["iva_debito_contribuyentes"]["propuesta"])
		self.assertEqual(prop["iva_debito_contribuyentes"]["candidatos"], [])
		self.assertIsNone(prop["iva_debito_consumidor"]["propuesta"])
		self.assertEqual(prop["iva_debito_consumidor"]["candidatos"], [])
		self.assertEqual(prop["iva_por_pagar"]["propuesta"], "210301 - IVA POR PAGAR - EMP")
		self.assertEqual(prop["iva_por_pagar"]["candidatos"], ["210301 - IVA POR PAGAR - EMP"])

		solo_retencion = [cuentas[1]]
		prop_sin_iva = proponer_cuentas_enlace(solo_retencion)
		self.assertIsNone(prop_sin_iva["iva_debito_contribuyentes"]["propuesta"])
		self.assertEqual(prop_sin_iva["iva_debito_contribuyentes"]["candidatos"], [])
		self.assertIsNone(prop_sin_iva["iva_debito_consumidor"]["propuesta"])
		self.assertEqual(prop_sin_iva["iva_debito_consumidor"]["candidatos"], [])
		self.assertIsNone(prop_sin_iva["iva_por_pagar"]["propuesta"])
		self.assertEqual(prop_sin_iva["iva_por_pagar"]["candidatos"], [])

	def test_exclusiones_iva_debito_discriminan_hojas_con_marcador_debito(self):
		cuentas = [
			{
				"name": "2103 - DEBITO FISCAL IVA - EMP",
				"account_number": "2103",
				"account_name": "DEBITO FISCAL IVA",
				"root_type": "Liability",
				"is_group": 1,
			},
			{
				"name": "210301 - DEBITO FISCAL - IVA POR PAGAR - EMP",
				"account_number": "210301",
				"account_name": "DEBITO FISCAL - IVA POR PAGAR",
				"parent_account": "2103 - DEBITO FISCAL IVA - EMP",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210302 - REMANENTE DE IVA DEBITO FISCAL - EMP",
				"account_number": "210302",
				"account_name": "REMANENTE DE IVA DEBITO FISCAL",
				"parent_account": "2103 - DEBITO FISCAL IVA - EMP",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210303 - IVA DEBITO FISCAL PENDIENTE - EMP",
				"account_number": "210303",
				"account_name": "IVA DEBITO FISCAL PENDIENTE",
				"parent_account": "2103 - DEBITO FISCAL IVA - EMP",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210304 - IVA POR PAGAR A CONTRIBUYENTES - EMP",
				"account_number": "210304",
				"account_name": "IVA POR PAGAR A CONTRIBUYENTES",
				"parent_account": "2103 - DEBITO FISCAL IVA - EMP",
				"root_type": "Liability",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["iva_debito_contribuyentes"]["propuesta"])
		self.assertEqual(prop["iva_debito_contribuyentes"]["candidatos"], [])
		self.assertIsNone(prop["iva_debito_consumidor"]["propuesta"])
		self.assertEqual(prop["iva_debito_consumidor"]["candidatos"], [])

	def test_herencia_debito_bloqueada_por_grupo_intermedio_con_exclusion(self):
		cuentas = [
			{
				"name": "2103 - DEBITO FISCAL IVA - EMP",
				"account_number": "2103",
				"account_name": "DEBITO FISCAL IVA",
				"root_type": "Liability",
				"is_group": 1,
			},
			{
				"name": "210301 - RETENCIONES - EMP",
				"account_number": "210301",
				"account_name": "RETENCIONES",
				"parent_account": "2103 - DEBITO FISCAL IVA - EMP",
				"root_type": "Liability",
				"is_group": 1,
			},
			{
				"name": "21030101 - A CONTRIBUYENTES - EMP",
				"account_number": "21030101",
				"account_name": "A CONTRIBUYENTES",
				"parent_account": "210301 - RETENCIONES - EMP",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210302 - IVA POR PAGAR - EMP",
				"account_number": "210302",
				"account_name": "IVA POR PAGAR",
				"parent_account": "2103 - DEBITO FISCAL IVA - EMP",
				"root_type": "Liability",
				"is_group": 1,
			},
			{
				"name": "21030201 - A CONSUMIDORES - EMP",
				"account_number": "21030201",
				"account_name": "A CONSUMIDORES",
				"parent_account": "210302 - IVA POR PAGAR - EMP",
				"root_type": "Liability",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["iva_debito_contribuyentes"]["propuesta"])
		self.assertEqual(prop["iva_debito_contribuyentes"]["candidatos"], [])
		self.assertIsNone(prop["iva_debito_consumidor"]["propuesta"])
		self.assertEqual(prop["iva_debito_consumidor"]["candidatos"], [])

	def test_madre_por_codigo_no_se_infiere_si_parent_account_apunta_a_grupo_deshabilitado(self):
		cuentas = [
			{
				"name": "2103 - DEBITO FISCAL IVA - EMP",
				"account_number": "2103",
				"account_name": "DEBITO FISCAL IVA",
				"root_type": "Liability",
				"is_group": 1,
				"disabled": 0,
			},
			{
				"name": "210301 - SUBGRUPO DESHABILITADO - EMP",
				"account_number": "210301",
				"account_name": "SUBGRUPO DESHABILITADO",
				"parent_account": "2103 - DEBITO FISCAL IVA - EMP",
				"root_type": "Liability",
				"is_group": 1,
				"disabled": 1,
			},
			{
				"name": "21030101 - POR VENTAS A CONTRIBUYENTES - EMP",
				"account_number": "21030101",
				"account_name": "POR VENTAS A CONTRIBUYENTES",
				"parent_account": "210301 - SUBGRUPO DESHABILITADO - EMP",
				"root_type": "Liability",
				"is_group": 0,
				"disabled": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["iva_debito_contribuyentes"]["propuesta"])
		self.assertEqual(prop["iva_debito_contribuyentes"]["candidatos"], [])

		# También se excluyen grupos deshabilitados al inferir por código con parent_account vacío.
		cuentas_sin_parent = [
			{
				"name": "2103 - DEBITO FISCAL IVA - EMP",
				"account_number": "2103",
				"account_name": "DEBITO FISCAL IVA",
				"root_type": "Liability",
				"is_group": 1,
				"disabled": 1,
			},
			{
				"name": "210301 - POR VENTAS A CONTRIBUYENTES - EMP",
				"account_number": "210301",
				"account_name": "POR VENTAS A CONTRIBUYENTES",
				"root_type": "Liability",
				"is_group": 0,
				"disabled": 0,
			},
		]
		prop_deshab = proponer_cuentas_enlace(cuentas_sin_parent)
		self.assertIsNone(prop_deshab["iva_debito_contribuyentes"]["propuesta"])
		self.assertEqual(prop_deshab["iva_debito_contribuyentes"]["candidatos"], [])

	def test_madre_por_codigo_con_ceros_de_relleno_no_inventa_madre_equivocada(self):
		# buscar_madre solo busca prefijos propios exactos: «110600» no es prefijo de «110601».
		# Con parent_account vacío, 110601 queda sin ancestros en lugar de inventar una madre errónea.
		cuentas_sin_parent = [
			{
				"name": "110600 - IVA CREDITO FISCAL - EMP",
				"account_number": "110600",
				"account_name": "IVA CREDITO FISCAL",
				"root_type": "Asset",
				"is_group": 1,
			},
			{
				"name": "110601 - REMANENTE - EMP",
				"account_number": "110601",
				"account_name": "REMANENTE",
				"root_type": "Asset",
				"is_group": 0,
			},
		]
		prop_sin_parent = proponer_cuentas_enlace(cuentas_sin_parent)
		self.assertIsNone(prop_sin_parent["remanente_iva"]["propuesta"])
		self.assertEqual(prop_sin_parent["remanente_iva"]["candidatos"], [])

		# Cuando parent_account sí viene informado, resuelve el ancestro directo correctamente.
		cuentas_con_parent = [
			cuentas_sin_parent[0],
			{**cuentas_sin_parent[1], "parent_account": "110600 - IVA CREDITO FISCAL - EMP"},
		]
		prop_con_parent = proponer_cuentas_enlace(cuentas_con_parent)
		self.assertEqual(prop_con_parent["remanente_iva"]["propuesta"], "110601 - REMANENTE - EMP")

	def test_iva_credito_mayor_1106_1107_subcuentas_y_duplicados(self):
		for codigo in ("1106", "110600", "1107", "110700"):
			nombre = f"{codigo} - IVA CREDITO FISCAL - EMP"
			prop = proponer_cuentas_enlace(
				[
					{
						"name": nombre,
						"account_number": codigo,
						"account_name": "IVA CREDITO FISCAL",
						"root_type": "Asset",
						"is_group": 0,
					}
				]
			)
			self.assertEqual(prop["iva_credito"]["propuesta"], nombre, f"Falló mayor {codigo}")

		# Subcuenta dentro de «PAGOS ANTICIPADOS».
		prop_pagos = proponer_cuentas_enlace(
			[
				{
					"name": "1105 - PAGOS ANTICIPADOS - EMP",
					"account_number": "1105",
					"account_name": "PAGOS ANTICIPADOS",
					"root_type": "Asset",
					"is_group": 1,
				},
				{
					"name": "110501 - IVA CREDITO FISCAL - EMP",
					"account_number": "110501",
					"account_name": "IVA CREDITO FISCAL",
					"parent_account": "1105 - PAGOS ANTICIPADOS - EMP",
					"root_type": "Asset",
					"is_group": 0,
				},
			]
		)
		self.assertEqual(prop_pagos["iva_credito"]["propuesta"], "110501 - IVA CREDITO FISCAL - EMP")

		# Subcuenta dentro de «IMPUESTOS POR RECUPERAR»: no se descarta por «RECUPERAR» del grupo.
		prop_recup = proponer_cuentas_enlace(
			[
				{
					"name": "1107 - IMPUESTOS POR RECUPERAR - EMP",
					"account_number": "1107",
					"account_name": "IMPUESTOS POR RECUPERAR",
					"root_type": "Asset",
					"is_group": 1,
				},
				{
					"name": "110701 - IVA CREDITO FISCAL - EMP",
					"account_number": "110701",
					"account_name": "IVA CREDITO FISCAL",
					"parent_account": "1107 - IMPUESTOS POR RECUPERAR - EMP",
					"root_type": "Asset",
					"is_group": 0,
				},
			]
		)
		self.assertEqual(prop_recup["iva_credito"]["propuesta"], "110701 - IVA CREDITO FISCAL - EMP")

		# Dos cuentas «IVA CREDITO FISCAL» -> sin propuesta, con ambos candidatos.
		prop_dup = proponer_cuentas_enlace(
			[
				{
					"name": "110601 - IVA CREDITO FISCAL - EMP",
					"account_number": "110601",
					"account_name": "IVA CREDITO FISCAL",
					"root_type": "Asset",
					"is_group": 0,
				},
				{
					"name": "110701 - IVA CREDITO FISCAL - EMP",
					"account_number": "110701",
					"account_name": "IVA CREDITO FISCAL",
					"root_type": "Asset",
					"is_group": 0,
				},
			]
		)
		self.assertIsNone(prop_dup["iva_credito"]["propuesta"])
		self.assertEqual(
			prop_dup["iva_credito"]["candidatos"],
			[
				"110601 - IVA CREDITO FISCAL - EMP",
				"110701 - IVA CREDITO FISCAL - EMP",
			],
		)

		# Sin ruta por ancestro: hoja sin marcador propio bajo grupo «IVA CREDITO FISCAL» no entra.
		prop_sin_propio = proponer_cuentas_enlace(
			[
				{
					"name": "1106 - IVA CREDITO FISCAL - EMP",
					"account_number": "1106",
					"account_name": "IVA CREDITO FISCAL",
					"root_type": "Asset",
					"is_group": 1,
				},
				{
					"name": "110601 - POR COMPRAS LOCALES - EMP",
					"account_number": "110601",
					"account_name": "POR COMPRAS LOCALES",
					"parent_account": "1106 - IVA CREDITO FISCAL - EMP",
					"root_type": "Asset",
					"is_group": 0,
				},
			]
		)
		self.assertIsNone(prop_sin_propio["iva_credito"]["propuesta"])
		self.assertEqual(prop_sin_propio["iva_credito"]["candidatos"], [])

	def test_iva_debito_consumidor_con_ancestro_acepta_consumidores(self):
		cuentas = [
			{
				"name": "2103 - DEBITO FISCAL IVA - EMP",
				"account_number": "2103",
				"account_name": "DEBITO FISCAL IVA",
				"root_type": "Liability",
				"is_group": 1,
			},
			{
				"name": "210301 - POR VENTAS A CONSUMIDORES - EMP",
				"account_number": "210301",
				"account_name": "POR VENTAS A CONSUMIDORES",
				"parent_account": "2103 - DEBITO FISCAL IVA - EMP",
				"root_type": "Liability",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertEqual(
			prop["iva_debito_consumidor"]["propuesta"], "210301 - POR VENTAS A CONSUMIDORES - EMP"
		)

	def test_remanente_y_pendiente_exigen_iva_propio_o_ancestro_directo(self):
		cuentas = [
			{
				"name": "1106 - IVA Y OTROS IMPUESTOS - EMP",
				"account_number": "1106",
				"account_name": "IVA Y OTROS IMPUESTOS",
				"root_type": "Asset",
				"is_group": 1,
			},
			{
				"name": "110601 - CUENTAS VARIAS - EMP",
				"account_number": "110601",
				"account_name": "CUENTAS VARIAS",
				"parent_account": "1106 - IVA Y OTROS IMPUESTOS - EMP",
				"root_type": "Asset",
				"is_group": 1,
			},
			{
				"name": "11060101 - PENDIENTE DE COBRO - EMP",
				"account_number": "11060101",
				"account_name": "PENDIENTE DE COBRO",
				"parent_account": "110601 - CUENTAS VARIAS - EMP",
				"root_type": "Asset",
				"is_group": 0,
			},
			{
				"name": "11060102 - REMANENTE - EMP",
				"account_number": "11060102",
				"account_name": "REMANENTE",
				"parent_account": "110601 - CUENTAS VARIAS - EMP",
				"root_type": "Asset",
				"is_group": 0,
			},
			{
				"name": "110901 - REMANENTE DE CAPITAL - EMP",
				"account_number": "110901",
				"account_name": "REMANENTE DE CAPITAL",
				"root_type": "Asset",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["iva_pendiente_aplicar"]["propuesta"])
		self.assertEqual(prop["iva_pendiente_aplicar"]["candidatos"], [])
		self.assertIsNone(prop["remanente_iva"]["propuesta"])
		self.assertEqual(prop["remanente_iva"]["candidatos"], [])

		# Si el ancestro DIRECTO sí tiene «IVA», entra.
		cuentas_directo = [
			cuentas[0],
			{
				"name": "110602 - PENDIENTE POR APLICAR - EMP",
				"account_number": "110602",
				"account_name": "PENDIENTE POR APLICAR",
				"parent_account": "1106 - IVA Y OTROS IMPUESTOS - EMP",
				"root_type": "Asset",
				"is_group": 0,
			},
		]
		prop_directo = proponer_cuentas_enlace(cuentas_directo)
		self.assertEqual(
			prop_directo["iva_pendiente_aplicar"]["propuesta"], "110602 - PENDIENTE POR APLICAR - EMP"
		)

	def test_propuesta_papeles_iva_1_por_ciento_y_renta_no_se_cruzan(self):
		"""Detecta ausencia o cruce en las reglas de ``iva_percibido``, ``iva_retenido`` y ``retencion_iva_por_pagar``."""
		cuentas = [
			{
				"name": "1107 - IMPUESTOS POR RECUPERAR - EMP",
				"account_number": "1107",
				"account_name": "IMPUESTOS POR RECUPERAR",
				"root_type": "Asset",
				"is_group": 1,
			},
			{
				"name": "110701 - IVA PERCIBIDO - EMP",
				"account_number": "110701",
				"account_name": "IVA PERCIBIDO",
				"parent_account": "1107 - IMPUESTOS POR RECUPERAR - EMP",
				"root_type": "Asset",
				"is_group": 0,
			},
			{
				"name": "110702 - IVA RETENIDO - EMP",
				"account_number": "110702",
				"account_name": "IVA RETENIDO",
				"parent_account": "1107 - IMPUESTOS POR RECUPERAR - EMP",
				"root_type": "Asset",
				"is_group": 0,
			},
			{
				"name": "210401 - RETENCION IVA 1% A TERCEROS POR PAGAR - EMP",
				"account_number": "210401",
				"account_name": "RETENCION IVA 1% A TERCEROS POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210402 - RETENCION DE RENTA POR PAGAR - EMP",
				"account_number": "210402",
				"account_name": "RETENCION DE RENTA POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)

		self.assertEqual(prop["iva_percibido"]["propuesta"], "110701 - IVA PERCIBIDO - EMP")
		self.assertEqual(prop["iva_percibido"]["candidatos"], ["110701 - IVA PERCIBIDO - EMP"])
		self.assertEqual(prop["iva_retenido"]["propuesta"], "110702 - IVA RETENIDO - EMP")
		self.assertEqual(prop["iva_retenido"]["candidatos"], ["110702 - IVA RETENIDO - EMP"])
		self.assertEqual(
			prop["retencion_iva_por_pagar"]["propuesta"],
			"210401 - RETENCION IVA 1% A TERCEROS POR PAGAR - EMP",
		)
		self.assertEqual(
			prop["retencion_iva_por_pagar"]["candidatos"],
			["210401 - RETENCION IVA 1% A TERCEROS POR PAGAR - EMP"],
		)
		self.assertEqual(
			prop["retencion_renta_por_pagar"]["propuesta"],
			"210402 - RETENCION DE RENTA POR PAGAR - EMP",
		)
		self.assertEqual(
			prop["retencion_renta_por_pagar"]["candidatos"],
			["210402 - RETENCION DE RENTA POR PAGAR - EMP"],
		)

	def test_iva_percibido_hereda_iva_de_madre_directa_y_rechaza_sin_iva(self):
		"""Detecta quitar ``_tiene_iva_propio_o_madre`` o romper la herencia de IVA en ``iva_percibido``."""
		cuentas_con_madre_iva = [
			{
				"name": "1106 - IVA POR RECUPERAR - EMP",
				"account_number": "1106",
				"account_name": "IVA POR RECUPERAR",
				"root_type": "Asset",
				"is_group": 1,
			},
			{
				"name": "110601 - PERCIBIDO - EMP",
				"account_number": "110601",
				"account_name": "PERCIBIDO",
				"parent_account": "1106 - IVA POR RECUPERAR - EMP",
				"root_type": "Asset",
				"is_group": 0,
			},
		]
		prop_con_iva = proponer_cuentas_enlace(cuentas_con_madre_iva)
		self.assertEqual(prop_con_iva["iva_percibido"]["propuesta"], "110601 - PERCIBIDO - EMP")
		self.assertEqual(prop_con_iva["iva_percibido"]["candidatos"], ["110601 - PERCIBIDO - EMP"])

		cuentas_sin_madre_iva = [
			{
				"name": "1107 - IMPUESTOS POR RECUPERAR - EMP",
				"account_number": "1107",
				"account_name": "IMPUESTOS POR RECUPERAR",
				"root_type": "Asset",
				"is_group": 1,
			},
			{
				"name": "110701 - PERCIBIDO - EMP",
				"account_number": "110701",
				"account_name": "PERCIBIDO",
				"parent_account": "1107 - IMPUESTOS POR RECUPERAR - EMP",
				"root_type": "Asset",
				"is_group": 0,
			},
		]
		prop_sin_iva = proponer_cuentas_enlace(cuentas_sin_madre_iva)
		self.assertIsNone(prop_sin_iva["iva_percibido"]["propuesta"])
		self.assertEqual(prop_sin_iva["iva_percibido"]["candidatos"], [])

	def test_dos_cuentas_iva_percibido_devuelven_candidatos_sin_propuesta(self):
		"""Detecta proponer una cuenta cuando hay más de un candidato en ``iva_percibido``."""
		cuentas = [
			{
				"name": "110701 - IVA PERCIBIDO LOCAL - EMP",
				"account_number": "110701",
				"account_name": "IVA PERCIBIDO LOCAL",
				"root_type": "Asset",
				"is_group": 0,
			},
			{
				"name": "110702 - PERCEPCION DE IVA IMPORTACIONES - EMP",
				"account_number": "110702",
				"account_name": "PERCEPCION DE IVA IMPORTACIONES",
				"root_type": "Asset",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["iva_percibido"]["propuesta"])
		self.assertEqual(
			prop["iva_percibido"]["candidatos"],
			[
				"110701 - IVA PERCIBIDO LOCAL - EMP",
				"110702 - PERCEPCION DE IVA IMPORTACIONES - EMP",
			],
		)

	def test_negativo_retencion_de_renta_en_activo_no_es_iva_retenido(self):
		"""Detecta quitar la exclusión «RENTA» de ``iva_retenido`` (con madre IVA para aislar el motivo)."""
		cuentas = [
			{
				"name": "1106 - IVA Y RETENCIONES - EMP",
				"account_number": "1106",
				"account_name": "IVA Y RETENCIONES",
				"root_type": "Asset",
				"is_group": 1,
			},
			{
				"name": "110601 - RETENCION DE RENTA - EMP",
				"account_number": "110601",
				"account_name": "RETENCION DE RENTA",
				"parent_account": "1106 - IVA Y RETENCIONES - EMP",
				"root_type": "Asset",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["iva_retenido"]["propuesta"])
		self.assertEqual(prop["iva_retenido"]["candidatos"], [])

	def test_negativo_iva_percibido_por_pagar_en_activo_no_es_iva_percibido(self):
		"""Detecta quitar la exclusión «POR PAGAR» de ``iva_percibido``."""
		cuentas = [
			{
				"name": "110701 - IVA PERCIBIDO POR PAGAR - EMP",
				"account_number": "110701",
				"account_name": "IVA PERCIBIDO POR PAGAR",
				"root_type": "Asset",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["iva_percibido"]["propuesta"])
		self.assertEqual(prop["iva_percibido"]["candidatos"], [])

	def test_negativo_iva_retenido_a_terceros_en_activo_no_es_iva_retenido(self):
		"""Detecta quitar la exclusión «TERCEROS» de ``iva_retenido``."""
		cuentas = [
			{
				"name": "110701 - IVA RETENIDO A TERCEROS - EMP",
				"account_number": "110701",
				"account_name": "IVA RETENIDO A TERCEROS",
				"root_type": "Asset",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["iva_retenido"]["propuesta"])
		self.assertEqual(prop["iva_retenido"]["candidatos"], [])

	def test_negativo_retencion_renta_con_iva_en_pasivo_no_es_retencion_iva_por_pagar(self):
		"""Detecta quitar la exclusión «RENTA» de ``retencion_iva_por_pagar``."""
		cuentas = [
			{
				"name": "2104 - IVA Y RETENCIONES POR PAGAR - EMP",
				"account_number": "2104",
				"account_name": "IVA Y RETENCIONES POR PAGAR",
				"root_type": "Liability",
				"is_group": 1,
			},
			{
				"name": "210401 - RETENCION DE RENTA POR PAGAR - EMP",
				"account_number": "210401",
				"account_name": "RETENCION DE RENTA POR PAGAR",
				"parent_account": "2104 - IVA Y RETENCIONES POR PAGAR - EMP",
				"root_type": "Liability",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["retencion_iva_por_pagar"]["propuesta"])
		self.assertEqual(prop["retencion_iva_por_pagar"]["candidatos"], [])
		self.assertEqual(
			prop["retencion_renta_por_pagar"]["propuesta"],
			"210401 - RETENCION DE RENTA POR PAGAR - EMP",
		)

	def test_negativo_cuentas_de_grupo_iva_1_por_ciento_nunca_se_proponen(self):
		"""Detecta permitir cuentas de grupo (``is_group=1``) en los papeles del 1 %."""
		cuentas = [
			{
				"name": "110701 - IVA PERCIBIDO - EMP",
				"account_number": "110701",
				"account_name": "IVA PERCIBIDO",
				"root_type": "Asset",
				"is_group": 1,
			},
			{
				"name": "110702 - IVA RETENIDO - EMP",
				"account_number": "110702",
				"account_name": "IVA RETENIDO",
				"root_type": "Asset",
				"is_group": 1,
			},
			{
				"name": "210401 - RETENCION IVA 1% POR PAGAR - EMP",
				"account_number": "210401",
				"account_name": "RETENCION IVA 1% POR PAGAR",
				"root_type": "Liability",
				"is_group": 1,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		for clave in ("iva_percibido", "iva_retenido", "retencion_iva_por_pagar"):
			self.assertIsNone(prop[clave]["propuesta"])
			self.assertEqual(prop[clave]["candidatos"], [])

	def test_negativo_iva_retenido_en_pasivo_no_es_iva_retenido_pero_si_retencion_iva_por_pagar(self):
		"""Detecta que ``iva_retenido`` recorra pasivos en lugar de limitarse a ``activos``."""
		cuentas = [
			{
				"name": "210401 - IVA RETENIDO - EMP",
				"account_number": "210401",
				"account_name": "IVA RETENIDO",
				"root_type": "Liability",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["iva_retenido"]["propuesta"])
		self.assertEqual(prop["iva_retenido"]["candidatos"], [])
		self.assertEqual(prop["retencion_iva_por_pagar"]["propuesta"], "210401 - IVA RETENIDO - EMP")
		self.assertEqual(prop["retencion_iva_por_pagar"]["candidatos"], ["210401 - IVA RETENIDO - EMP"])

	def test_negativo_iva_percibido_y_retenido_en_activo_no_se_propone_en_ninguno(self):
		"""Detecta quitar las exclusiones cruzadas entre ``iva_percibido`` e ``iva_retenido``."""
		cuentas = [
			{
				"name": "110701 - IVA PERCIBIDO Y RETENIDO - EMP",
				"account_number": "110701",
				"account_name": "IVA PERCIBIDO Y RETENIDO",
				"root_type": "Asset",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["iva_percibido"]["propuesta"])
		self.assertEqual(prop["iva_percibido"]["candidatos"], [])
		self.assertIsNone(prop["iva_retenido"]["propuesta"])
		self.assertEqual(prop["iva_retenido"]["candidatos"], [])

	def test_negativo_iva_credito_fiscal_retenido_no_es_candidata_de_iva_retenido(self):
		"""Detecta quitar los marcadores de ``_MARCADORES_IVA_CREDITO`` de ``_EXCLUSIONES_IVA_RETENIDO``."""
		cuentas = [
			{
				"name": "110601 - IVA CREDITO FISCAL RETENIDO - EMP",
				"account_number": "110601",
				"account_name": "IVA CREDITO FISCAL RETENIDO",
				"root_type": "Asset",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertIsNone(prop["iva_retenido"]["propuesta"])
		self.assertEqual(prop["iva_retenido"]["candidatos"], [])

	def test_negativo_retenciones_laborales_bajo_iva_no_son_retencion_iva_por_pagar(self):
		"""Detecta quitar las exclusiones laborales (ISSS, AFP, etc.) de ``_EXCLUSIONES_RETENCION_IVA_POR_PAGAR``."""
		cuentas = [
			{
				"name": "2104 - IVA Y RETENCIONES - EMP",
				"account_number": "2104",
				"account_name": "IVA Y RETENCIONES",
				"root_type": "Liability",
				"is_group": 1,
			},
			{
				"name": "210401 - RETENCIONES ISSS - EMP",
				"account_number": "210401",
				"account_name": "RETENCIONES ISSS",
				"parent_account": "2104 - IVA Y RETENCIONES - EMP",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210402 - RETENCIONES AFP - EMP",
				"account_number": "210402",
				"account_name": "RETENCIONES AFP",
				"parent_account": "2104 - IVA Y RETENCIONES - EMP",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210403 - RETENCION IVA 1% A TERCEROS - EMP",
				"account_number": "210403",
				"account_name": "RETENCION IVA 1% A TERCEROS",
				"parent_account": "2104 - IVA Y RETENCIONES - EMP",
				"root_type": "Liability",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertEqual(
			prop["retencion_iva_por_pagar"]["propuesta"],
			"210403 - RETENCION IVA 1% A TERCEROS - EMP",
		)
		self.assertEqual(
			prop["retencion_iva_por_pagar"]["candidatos"],
			["210403 - RETENCION IVA 1% A TERCEROS - EMP"],
		)

	def test_propuesta_iva_percibido_por_pagar_unico_y_multiple_y_madre_iva(self):
		"""Mutación que detecta: omitir la regla de ``iva_percibido_por_pagar``, adivinar con dos candidatos o ignorar IVA en la madre."""
		grupo_iva = {
			"name": "2104 - IVA POR PAGAR Y PERCEPCIONES - EMP",
			"account_number": "2104",
			"account_name": "IVA POR PAGAR Y PERCEPCIONES",
			"root_type": "Liability",
			"is_group": 1,
		}
		cuenta_madre = {
			"name": "210401 - PERCEPCION 1% - EMP",
			"account_number": "210401",
			"account_name": "PERCEPCION 1%",
			"parent_account": grupo_iva["name"],
			"root_type": "Liability",
			"is_group": 0,
		}
		prop_unico = proponer_cuentas_enlace([grupo_iva, cuenta_madre])
		self.assertEqual(prop_unico["iva_percibido_por_pagar"]["propuesta"], cuenta_madre["name"])
		self.assertEqual(prop_unico["iva_percibido_por_pagar"]["candidatos"], [cuenta_madre["name"]])

		cuenta_segunda = {
			"name": "210402 - IVA PERCIBIDO 1% POR PAGAR - EMP",
			"account_number": "210402",
			"account_name": "IVA PERCIBIDO 1% POR PAGAR",
			"root_type": "Liability",
			"is_group": 0,
		}
		prop_doble = proponer_cuentas_enlace([grupo_iva, cuenta_madre, cuenta_segunda])
		self.assertIsNone(prop_doble["iva_percibido_por_pagar"]["propuesta"])
		self.assertEqual(
			prop_doble["iva_percibido_por_pagar"]["candidatos"],
			[cuenta_madre["name"], cuenta_segunda["name"]],
		)

	def test_propuesta_renta_retenida_a_favor_unico_y_multiple(self):
		"""Mutación que detecta: omitir ``renta_retenida_a_favor`` o proponer cuando hay dos candidatos."""
		c1 = {
			"name": "110701 - RENTA RETENIDA A FAVOR - EMP",
			"account_number": "110701",
			"account_name": "RENTA RETENIDA A FAVOR",
			"root_type": "Asset",
			"is_group": 0,
		}
		prop_unico = proponer_cuentas_enlace([c1])
		self.assertEqual(prop_unico["renta_retenida_a_favor"]["propuesta"], c1["name"])
		self.assertEqual(prop_unico["renta_retenida_a_favor"]["candidatos"], [c1["name"]])

		c2 = {
			"name": "110702 - RETENCION DE RENTA POR ACREDITAR - EMP",
			"account_number": "110702",
			"account_name": "RETENCION DE RENTA POR ACREDITAR",
			"root_type": "Asset",
			"is_group": 0,
		}
		prop_doble = proponer_cuentas_enlace([c1, c2])
		self.assertIsNone(prop_doble["renta_retenida_a_favor"]["propuesta"])
		self.assertEqual(prop_doble["renta_retenida_a_favor"]["candidatos"], [c1["name"], c2["name"]])

	def test_propuesta_tributos_especiales_por_pagar_marcadores_y_multiple(self):
		"""Mutación que detecta: omitir algún marcador de ``tributos_especiales_por_pagar``, aceptar Asset o adivinar con dos candidatos."""
		for idx, nombre in enumerate(
			(
				"FOVIAL POR PAGAR",
				"COTRANS POR PAGAR",
				"CONTRIBUCION ESPECIAL POR PAGAR",
				"TRIBUTOS ESPECIALES POR PAGAR",
				"IMPUESTOS ESPECIFICOS POR PAGAR",
			),
			start=1,
		):
			with self.subTest(nombre=nombre):
				cuenta = {
					"name": f"21080{idx} - {nombre} - EMP",
					"account_number": f"21080{idx}",
					"account_name": nombre,
					"root_type": "Liability",
					"is_group": 0,
				}
				prop = proponer_cuentas_enlace([cuenta])
				self.assertEqual(prop["tributos_especiales_por_pagar"]["propuesta"], cuenta["name"])

		doble = [
			{
				"name": "210801 - FOVIAL POR PAGAR - EMP",
				"account_number": "210801",
				"account_name": "FOVIAL POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210802 - COTRANS POR PAGAR - EMP",
				"account_number": "210802",
				"account_name": "COTRANS POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
		]
		prop_doble = proponer_cuentas_enlace(doble)
		self.assertIsNone(prop_doble["tributos_especiales_por_pagar"]["propuesta"])
		self.assertEqual(len(prop_doble["tributos_especiales_por_pagar"]["candidatos"]), 2)

		activo = [
			{
				"name": "110801 - FOVIAL A FAVOR - EMP",
				"account_number": "110801",
				"account_name": "FOVIAL A FAVOR",
				"root_type": "Asset",
				"is_group": 0,
			}
		]
		prop_activo = proponer_cuentas_enlace(activo)
		self.assertIsNone(prop_activo["tributos_especiales_por_pagar"]["propuesta"])

	def test_propuesta_tributos_especiales_excluye_iva_percepcion_y_retencion(self):
		"""Mutación que detecta: no excluir cuentas con IVA, percepción o retención en ``tributos_especiales_por_pagar``."""
		cuentas_excluidas = [
			{
				"name": "210811 - CONTRIBUCION ESPECIAL IVA POR PAGAR - EMP",
				"account_number": "210811",
				"account_name": "CONTRIBUCION ESPECIAL IVA POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210812 - TRIBUTOS ESPECIALES PERCEPCION POR PAGAR - EMP",
				"account_number": "210812",
				"account_name": "TRIBUTOS ESPECIALES PERCEPCION POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210813 - IMPUESTOS ESPECIFICOS RETENCION POR PAGAR - EMP",
				"account_number": "210813",
				"account_name": "IMPUESTOS ESPECIFICOS RETENCION POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas_excluidas)
		self.assertIsNone(prop["tributos_especiales_por_pagar"]["propuesta"])
		self.assertEqual(prop["tributos_especiales_por_pagar"]["candidatos"], [])

	def test_sin_propuesta_cruzada_en_papeles_nuevos_y_existentes(self):
		"""Mutación que detecta: quitar exclusiones cruzadas entre ``retencion_iva_por_pagar``, ``iva_percibido_por_pagar``, ``iva_percibido``, ``retencion_renta_por_pagar`` y ``renta_retenida_a_favor``."""
		cuentas = [
			{
				"name": "110602 - IVA PERCIBIDO 1% - EMP",
				"account_number": "110602",
				"account_name": "IVA PERCIBIDO 1%",
				"root_type": "Asset",
				"is_group": 0,
			},
			{
				"name": "110603 - IVA RETENIDO 1% A FAVOR - EMP",
				"account_number": "110603",
				"account_name": "IVA RETENIDO 1% A FAVOR",
				"root_type": "Asset",
				"is_group": 0,
			},
			{
				"name": "110604 - RENTA RETENIDA A FAVOR - EMP",
				"account_number": "110604",
				"account_name": "RENTA RETENIDA A FAVOR",
				"root_type": "Asset",
				"is_group": 0,
			},
			{
				"name": "210401 - RETENCION IVA 1% POR PAGAR - EMP",
				"account_number": "210401",
				"account_name": "RETENCION IVA 1% POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210402 - IVA PERCIBIDO 1% POR PAGAR - EMP",
				"account_number": "210402",
				"account_name": "IVA PERCIBIDO 1% POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210403 - RETENCION DE RENTA POR PAGAR - EMP",
				"account_number": "210403",
				"account_name": "RETENCION DE RENTA POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
			{
				"name": "210404 - FOVIAL Y COTRANS POR PAGAR - EMP",
				"account_number": "210404",
				"account_name": "FOVIAL Y COTRANS POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
			# Cuenta mixta percepción+retención: no debe proponerse para ninguno de los dos.
			{
				"name": "210405 - IVA PERCIBIDO Y RETENIDO POR PAGAR - EMP",
				"account_number": "210405",
				"account_name": "IVA PERCIBIDO Y RETENIDO POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			},
		]
		prop = proponer_cuentas_enlace(cuentas)

		esperados = {
			"iva_percibido": "110602 - IVA PERCIBIDO 1% - EMP",
			"iva_retenido": "110603 - IVA RETENIDO 1% A FAVOR - EMP",
			"renta_retenida_a_favor": "110604 - RENTA RETENIDA A FAVOR - EMP",
			"retencion_iva_por_pagar": "210401 - RETENCION IVA 1% POR PAGAR - EMP",
			"iva_percibido_por_pagar": "210402 - IVA PERCIBIDO 1% POR PAGAR - EMP",
			"retencion_renta_por_pagar": "210403 - RETENCION DE RENTA POR PAGAR - EMP",
			"tributos_especiales_por_pagar": "210404 - FOVIAL Y COTRANS POR PAGAR - EMP",
		}
		for clave, esperada in esperados.items():
			with self.subTest(clave=clave):
				self.assertEqual(prop[clave]["propuesta"], esperada)
				self.assertEqual(prop[clave]["candidatos"], [esperada])

		# Ninguna cuenta se propone para dos papeles distintos (excepto iva_debito genérico, ausente aquí).
		propuestas_activas = [info["propuesta"] for info in prop.values() if info["propuesta"] is not None]
		self.assertEqual(len(propuestas_activas), len(set(propuestas_activas)))
		self.assertNotIn("210405 - IVA PERCIBIDO Y RETENIDO POR PAGAR - EMP", propuestas_activas)


class TestValidacionCuentasEnlace(unittest.TestCase):
	def setUp(self):
		self.cuentas = _cuentas_en_memoria()
		self.buscar = self.cuentas.get
		self.empresa = "Empresa Prueba"

	def test_vacio_pasa_sin_errores(self):
		self.assertEqual(validar_cuentas_enlace(self.empresa, {}, self.buscar), [])
		self.assertEqual(len(papeles_obligatorios_faltantes({})), 8)

	def test_asignacion_valida_incluye_iva_debito_compartido_y_redondeo_doble_raiz(self):
		asignaciones = {
			"proveedores": "2101 - PROVEEDORES - EMP",
			"clientes": "1102 - CLIENTES - EMP",
			"banco": "1101 - BANCO - EMP",
			"iva_credito": "110600 - IVA CREDITO - EMP",
			"iva_debito_contribuyentes": "2103 - IVA DEBITO - EMP",
			"iva_debito_consumidor": "2103 - IVA DEBITO - EMP",
			"redondeo": "4901 - REDONDEO GASTO - EMP",
			"gastos_por_clasificar": "4299 - POR CLASIFICAR - EMP",
		}
		self.assertEqual(validar_cuentas_enlace(self.empresa, asignaciones, self.buscar), [])

		# Redondeo también acepta Income
		asignaciones["redondeo"] = "5901 - REDONDEO INGRESO - EMP"
		self.assertEqual(validar_cuentas_enlace(self.empresa, asignaciones, self.buscar), [])

	def test_rechaza_cuenta_inexistente(self):
		errores = validar_cuentas_enlace(self.empresa, {"proveedores": "9999 - NO EXISTE - EMP"}, self.buscar)
		self.assertEqual(len(errores), 1)
		self.assertIn("Proveedores", errores[0])
		self.assertIn("no existe", errores[0])

	def test_rechaza_cuenta_de_otra_empresa(self):
		errores = validar_cuentas_enlace(
			self.empresa, {"proveedores": "2101 - PROVEEDORES - OTRA"}, self.buscar
		)
		self.assertEqual(len(errores), 1)
		self.assertIn("Otra Empresa", errores[0])
		self.assertIn("Proveedores", errores[0])

	def test_rechaza_cuenta_de_grupo(self):
		errores = validar_cuentas_enlace(
			self.empresa, {"proveedores": "21 - GRUPO PASIVO - EMP"}, self.buscar
		)
		self.assertEqual(len(errores), 1)
		self.assertIn("de grupo", errores[0])
		self.assertIn("Proveedores", errores[0])

	def test_rechaza_tipo_raiz_equivocado(self):
		errores = validar_cuentas_enlace(self.empresa, {"proveedores": "1101 - BANCO - EMP"}, self.buscar)
		self.assertEqual(len(errores), 1)
		self.assertIn("tipo raíz", errores[0])
		self.assertIn("Liability", errores[0])

		errores_redondeo = validar_cuentas_enlace(
			self.empresa, {"redondeo": "1101 - BANCO - EMP"}, self.buscar
		)
		self.assertEqual(len(errores_redondeo), 1)
		self.assertIn("Expense o Income", errores_redondeo[0])

	def test_rechaza_account_type_incompatible(self):
		errores = validar_cuentas_enlace(self.empresa, {"banco": "1199 - CONFLICTO TIPO - EMP"}, self.buscar)
		self.assertEqual(len(errores), 1)
		self.assertIn("Cash", errores[0])
		self.assertIn("Bank", errores[0])

	def test_rechaza_cuenta_duplicada_en_papeles_distintos(self):
		errores = validar_cuentas_enlace(
			self.empresa,
			{
				"banco": "1101 - BANCO - EMP",
				"iva_credito": "1101 - BANCO - EMP",
			},
			self.buscar,
		)
		self.assertEqual(len(errores), 1)
		self.assertIn("más de un papel", errores[0])
		self.assertIn("Banco", errores[0])
		self.assertIn("IVA crédito fiscal", errores[0])

		# Los papeles nuevos de IVA tampoco pueden compartir cuenta con IVA débito ni entre sí.
		errores_iva = validar_cuentas_enlace(
			self.empresa,
			{
				"iva_debito_contribuyentes": "2103 - IVA DEBITO - EMP",
				"iva_por_pagar": "2103 - IVA DEBITO - EMP",
			},
			self.buscar,
		)
		self.assertEqual(len(errores_iva), 1)
		self.assertIn("más de un papel", errores_iva[0])
		self.assertIn("IVA por pagar", errores_iva[0])

	def test_rechaza_papel_desconocido(self):
		errores = validar_cuentas_enlace(
			self.empresa, {"papel_inexistente": "1101 - BANCO - EMP"}, self.buscar
		)
		self.assertEqual(len(errores), 1)
		self.assertIn("desconocido", errores[0])

	def test_rechaza_cuenta_deshabilitada(self):
		errores = validar_cuentas_enlace(
			self.empresa, {"proveedores": "2109 - PROVEEDORES DESHABILITADA - EMP"}, self.buscar
		)
		self.assertEqual(len(errores), 1)
		self.assertIn("Proveedores", errores[0])
		self.assertIn("2109 - PROVEEDORES DESHABILITADA - EMP", errores[0])
		self.assertIn("deshabilitada", errores[0])

	def test_validacion_doc_solo_valida_papeles_cambiados(self):
		# Papel previo inválido sin cambios (default_bank_account con account_type=Cash) no bloquea
		# cuando solo cambia otro papel válido (kf_cuenta_iva_credito).
		doc_sin_cambios_en_invalido = _FakeCompanyDoc(
			name=self.empresa,
			valores={
				"default_bank_account": "1199 - CONFLICTO TIPO - EMP",
				"kf_cuenta_iva_credito": "110600 - IVA CREDITO - EMP",
			},
			cambiados={"kf_cuenta_iva_credito"},
			nuevo=False,
		)
		self.assertEqual(_validar_doc_con_buscador(doc_sin_cambios_en_invalido, self.buscar), [])

		# Si ningún papel cambió, tampoco bloquea.
		doc_sin_cambios = _FakeCompanyDoc(
			name=self.empresa,
			valores={"default_bank_account": "1199 - CONFLICTO TIPO - EMP"},
			cambiados=set(),
			nuevo=False,
		)
		self.assertEqual(_validar_doc_con_buscador(doc_sin_cambios, self.buscar), [])

		# Si el papel inválido SÍ cambió, bloquea.
		doc_invalido_cambiado = _FakeCompanyDoc(
			name=self.empresa,
			valores={"default_bank_account": "1199 - CONFLICTO TIPO - EMP"},
			cambiados={"default_bank_account"},
			nuevo=False,
		)
		errores = _validar_doc_con_buscador(doc_invalido_cambiado, self.buscar)
		self.assertEqual(len(errores), 1)
		self.assertIn("Banco", errores[0])
		self.assertIn("incompatible", errores[0])

		# Si el documento es nuevo, valida todos los papeles asignados.
		doc_nuevo = _FakeCompanyDoc(
			name=self.empresa,
			valores={"default_bank_account": "1199 - CONFLICTO TIPO - EMP"},
			cambiados=set(),
			nuevo=True,
		)
		errores_nuevo = _validar_doc_con_buscador(doc_nuevo, self.buscar)
		self.assertEqual(len(errores_nuevo), 1)
		self.assertIn("Banco", errores_nuevo[0])

		# Regla de duplicados: se evalúa sobre todas las asignaciones si alguno de los papeles en conflicto cambió.
		doc_duplicado_cambiado = _FakeCompanyDoc(
			name=self.empresa,
			valores={
				"default_bank_account": "1101 - BANCO - EMP",
				"kf_cuenta_iva_credito": "1101 - BANCO - EMP",
			},
			cambiados={"kf_cuenta_iva_credito"},
			nuevo=False,
		)
		errores_dup = _validar_doc_con_buscador(doc_duplicado_cambiado, self.buscar)
		self.assertEqual(len(errores_dup), 1)
		self.assertIn("más de un papel", errores_dup[0])

		# Duplicado previo en papeles que no cambiaron no bloquea el cambio de otro papel ajeno.
		doc_duplicado_ajeno = _FakeCompanyDoc(
			name=self.empresa,
			valores={
				"default_bank_account": "1101 - BANCO - EMP",
				"kf_cuenta_iva_credito": "1101 - BANCO - EMP",
				"default_payable_account": "2101 - PROVEEDORES - EMP",
			},
			cambiados={"default_payable_account"},
			nuevo=False,
		)
		self.assertEqual(_validar_doc_con_buscador(doc_duplicado_ajeno, self.buscar), [])


class TestAsignacionTipoCuentaDefensa(unittest.TestCase):
	def test_no_asigna_account_type_a_cuenta_de_otra_empresa_ni_de_grupo_ni_inexistente(self):
		empresa = "Empresa Prueba"
		cuentas_meta = {
			"2101 - PROVEEDORES - OTRA": {
				"name": "2101 - PROVEEDORES - OTRA",
				"company": "Otra Empresa",
				"is_group": 0,
				"account_type": "",
			},
			"21 - GRUPO PASIVO - EMP": {
				"name": "21 - GRUPO PASIVO - EMP",
				"company": empresa,
				"is_group": 1,
				"account_type": "",
			},
			"110600 - IVA CREDITO - EMP": {
				"name": "110600 - IVA CREDITO - EMP",
				"company": empresa,
				"is_group": 0,
				"account_type": "",
			},
			"1102 - CLIENTES - EMP": {
				"name": "1102 - CLIENTES - EMP",
				"company": empresa,
				"is_group": 0,
				"account_type": "Receivable",
			},
		}
		docs_fake = {
			nombre: _FakeAccountDoc(
				name=nombre,
				company=meta["company"],
				is_group=meta["is_group"],
				account_type=meta["account_type"],
			)
			for nombre, meta in cuentas_meta.items()
		}
		cargadas: list[str] = []

		def cargar(nombre: str) -> _FakeAccountDoc:
			cargadas.append(nombre)
			return docs_fake[nombre]

		company_doc = _FakeCompanyDoc(
			name=empresa,
			valores={
				"default_payable_account": "2101 - PROVEEDORES - OTRA",
				"kf_cuenta_iva_debito_contribuyentes": "21 - GRUPO PASIVO - EMP",
				"default_bank_account": "9999 - INEXISTENTE - EMP",
				"default_receivable_account": "1102 - CLIENTES - EMP",
				"kf_cuenta_iva_credito": "110600 - IVA CREDITO - EMP",
			},
		)

		asignar_tipos_cuenta_doc(company_doc, buscar_cuenta=cuentas_meta.get, cargar_cuenta=cargar)

		# Otra empresa, grupo, inexistente y la que ya tiene account_type no se tocan ni se cargan.
		self.assertEqual(docs_fake["2101 - PROVEEDORES - OTRA"].account_type, "")
		self.assertEqual(docs_fake["2101 - PROVEEDORES - OTRA"].guardados, 0)
		self.assertEqual(docs_fake["21 - GRUPO PASIVO - EMP"].account_type, "")
		self.assertEqual(docs_fake["21 - GRUPO PASIVO - EMP"].guardados, 0)
		self.assertEqual(docs_fake["1102 - CLIENTES - EMP"].account_type, "Receivable")
		self.assertEqual(docs_fake["1102 - CLIENTES - EMP"].guardados, 0)
		self.assertEqual(cargadas, ["110600 - IVA CREDITO - EMP"])

		# Solo la cuenta válida de la misma empresa y detalle recibe Tax.
		self.assertEqual(docs_fake["110600 - IVA CREDITO - EMP"].account_type, "Tax")
		self.assertEqual(docs_fake["110600 - IVA CREDITO - EMP"].guardados, 1)

	def test_listar_papeles_cuentas_enlace_conserva_orden_y_metadatos(self):
		from kontaflow_sv.configuracion.cuentas_enlace import listar_papeles_cuentas_enlace

		listado = listar_papeles_cuentas_enlace()
		self.assertEqual([p["clave"] for p in listado], [p.clave for p in PAPELES_CUENTA])
		for entrada, papel in zip(listado, PAPELES_CUENTA, strict=True):
			self.assertEqual(entrada["etiqueta"], papel.etiqueta)
			self.assertEqual(entrada["campo"], papel.campo)
			self.assertEqual(entrada["obligatorio"], papel.obligatorio)
			self.assertEqual(entrada["tipos_raiz"], list(papel.tipos_raiz))
			self.assertEqual(entrada["account_type"], papel.account_type)


if __name__ == "__main__":
	unittest.main()
