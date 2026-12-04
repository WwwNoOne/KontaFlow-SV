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
		self.assertEqual(len(PAPELES_CUENTA), 17)
		campos_kf = [p for p in PAPELES_CUENTA if p.es_campo_kf]
		campos_erpnext = [p for p in PAPELES_CUENTA if not p.es_campo_kf]
		obligatorios = [p for p in PAPELES_CUENTA if p.obligatorio]

		self.assertEqual(len(campos_kf), 9)
		self.assertEqual(len(campos_erpnext), 8)
		self.assertEqual(len(obligatorios), 8)

		definiciones = CAMPOS_CUENTAS_ENLACE["Company"]
		self.assertEqual(len(definiciones), 10)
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
				"name": "2103 - IVA POR PAGAR - EMP",
				"account_number": "2103",
				"account_name": "IVA POR PAGAR",
				"root_type": "Liability",
				"is_group": 0,
			}
		]
		prop = proponer_cuentas_enlace(cuentas)
		self.assertEqual(prop["iva_debito_contribuyentes"]["propuesta"], "2103 - IVA POR PAGAR - EMP")
		self.assertEqual(prop["iva_debito_consumidor"]["propuesta"], "2103 - IVA POR PAGAR - EMP")

	def test_propuesta_iva_debito_excluye_retencion_y_percepcion(self):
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
		self.assertEqual(prop["iva_debito_contribuyentes"]["propuesta"], "210301 - IVA POR PAGAR - EMP")
		self.assertEqual(prop["iva_debito_contribuyentes"]["candidatos"], ["210301 - IVA POR PAGAR - EMP"])
		self.assertEqual(prop["iva_debito_consumidor"]["propuesta"], "210301 - IVA POR PAGAR - EMP")
		self.assertEqual(prop["iva_debito_consumidor"]["candidatos"], ["210301 - IVA POR PAGAR - EMP"])

		solo_retencion = [cuentas[1]]
		prop_sin_debito = proponer_cuentas_enlace(solo_retencion)
		self.assertIsNone(prop_sin_debito["iva_debito_contribuyentes"]["propuesta"])
		self.assertEqual(prop_sin_debito["iva_debito_contribuyentes"]["candidatos"], [])
		self.assertIsNone(prop_sin_debito["iva_debito_consumidor"]["propuesta"])
		self.assertEqual(prop_sin_debito["iva_debito_consumidor"]["candidatos"], [])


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


if __name__ == "__main__":
	unittest.main()
