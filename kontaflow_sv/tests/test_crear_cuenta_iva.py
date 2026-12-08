"""Pruebas unitarias para la creación de la cuenta «IVA crédito fiscal» (sin base de datos)."""

from __future__ import annotations

import unittest
from typing import Any

from kontaflow_sv.configuracion.crear_cuenta_iva import (
	NOMBRE_CUENTA_CON_TILDE,
	NOMBRE_CUENTA_SIN_TILDE,
	formatear_nombre_cuenta_erpnext,
	opciones_cuenta_iva_credito,
	seleccionar_opcion_cuenta_iva,
)


def _cuenta(
	codigo: str,
	nombre: str,
	*,
	madre: str = "",
	es_grupo: int = 0,
	tipo_raiz: str = "Asset",
	empresa: str = "Empresa Demo",
	abbr: str = "EMP",
	disabled: int = 0,
) -> dict[str, Any]:
	return {
		"name": f"{codigo} - {nombre} - {abbr}",
		"account_number": codigo,
		"account_name": nombre,
		"parent_account": madre,
		"is_group": es_grupo,
		"root_type": tipo_raiz,
		"company": empresa,
		"disabled": disabled,
	}


def _catalogo_base_4_digitos(*, con_tildes: bool = False) -> list[dict[str, Any]]:
	nombre_efectivo = "EFECTIVO Y EQUIVALENTES"
	nombre_cxc = "CUENTAS POR COBRAR"
	nombre_inv = "INVENTARIOS"
	nombre_cat_tilde = "CRÉDITOS DIVERSOS" if con_tildes else "CREDITOS DIVERSOS"
	return [
		_cuenta("1", "ACTIVO", es_grupo=1),
		_cuenta("11", "ACTIVO CORRIENTE", madre="1 - ACTIVO - EMP", es_grupo=1),
		_cuenta("1101", nombre_efectivo, madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
		_cuenta("110101", "CAJA GENERAL", madre=f"1101 - {nombre_efectivo} - EMP"),
		_cuenta("1102", nombre_cxc, madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
		_cuenta("110201", "CLIENTES LOCALES", madre=f"1102 - {nombre_cxc} - EMP"),
		_cuenta("1103", nombre_inv, madre="11 - ACTIVO CORRIENTE - EMP"),
		_cuenta("1104", nombre_cat_tilde, madre="11 - ACTIVO CORRIENTE - EMP"),
		_cuenta("2", "PASIVO", es_grupo=1, tipo_raiz="Liability"),
	]


def _catalogo_base_6_digitos() -> list[dict[str, Any]]:
	return [
		_cuenta("1", "ACTIVO", es_grupo=1),
		_cuenta("11", "ACTIVO CORRIENTE", madre="1 - ACTIVO - EMP", es_grupo=1),
		_cuenta("110100", "EFECTIVO Y EQUIVALENTES", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
		_cuenta("110101", "CAJA GENERAL", madre="110100 - EFECTIVO Y EQUIVALENTES - EMP"),
		_cuenta("110200", "CUENTAS POR COBRAR", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
		_cuenta("110201", "CLIENTES LOCALES", madre="110200 - CUENTAS POR COBRAR - EMP"),
		_cuenta("110500", "INVENTARIOS", madre="11 - ACTIVO CORRIENTE - EMP"),
	]


class TestDeteccionIvaCredito(unittest.TestCase):
	def test_detecta_iva_credito_fiscal_como_cuenta_de_mayor_y_no_ofrece_crear(self):
		cuentas = [
			*_catalogo_base_4_digitos(),
			_cuenta("1106", "IVA CREDITO FISCAL", madre="11 - ACTIVO CORRIENTE - EMP"),
		]
		plan = opciones_cuenta_iva_credito(cuentas)
		self.assertTrue(plan["ya_existe"])
		self.assertEqual(plan["cuenta_existente"]["name"], "1106 - IVA CREDITO FISCAL - EMP")
		self.assertEqual(plan["cuenta_existente"]["codigo"], "1106")
		self.assertEqual(plan["opciones"], [])

	def test_detecta_iva_credito_fiscal_como_subcuenta_y_no_ofrece_crear(self):
		cuentas = [
			*_catalogo_base_4_digitos(),
			_cuenta("1107", "PAGOS ANTICIPADOS", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
			_cuenta("110701", "IVA CRÉDITO FISCAL", madre="1107 - PAGOS ANTICIPADOS - EMP"),
		]
		plan = opciones_cuenta_iva_credito(cuentas)
		self.assertTrue(plan["ya_existe"])
		self.assertEqual(plan["cuenta_existente"]["name"], "110701 - IVA CRÉDITO FISCAL - EMP")
		self.assertEqual(plan["opciones"], [])

	def test_detecta_cero_en_lugar_de_o_en_nombre_normalizado(self):
		cuentas = [
			*_catalogo_base_4_digitos(),
			_cuenta("1106", "IVA CREDITO FISCAL L0CAL", madre="11 - ACTIVO CORRIENTE - EMP"),
		]
		plan = opciones_cuenta_iva_credito(cuentas)
		self.assertTrue(plan["ya_existe"])
		self.assertEqual(plan["cuenta_existente"]["codigo"], "1106")
		self.assertEqual(plan["opciones"], [])

	def test_ignora_grupo_deshabilitada_otro_root_type_y_exclusiones(self):
		cuentas = [
			*_catalogo_base_4_digitos(),
			_cuenta("1105", "IVA CREDITO FISCAL", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
			_cuenta("110501", "IVA CREDITO FISCAL", madre="1105 - IVA CREDITO FISCAL - EMP", disabled=1),
			_cuenta(
				"110502",
				"REMANENTE DE CREDITO FISCAL",
				madre="1105 - IVA CREDITO FISCAL - EMP",
			),
			_cuenta(
				"110503",
				"CREDITO FISCAL PENDIENTE POR APLICAR",
				madre="1105 - IVA CREDITO FISCAL - EMP",
			),
			_cuenta("2101", "CREDITO FISCAL", madre="2 - PASIVO - EMP", tipo_raiz="Liability"),
		]
		plan = opciones_cuenta_iva_credito(cuentas)
		self.assertFalse(plan["ya_existe"])
		self.assertIsNone(plan["cuenta_existente"])
		self.assertTrue(any(op["forma"] == "mayor" for op in plan["opciones"]))
		self.assertTrue(
			any("1105 - IVA CREDITO FISCAL - EMP" in aviso and "grupo" in aviso for aviso in plan["avisos"]),
			f"Se esperaba aviso sobre el grupo IVA CREDITO FISCAL; avisos={plan['avisos']}",
		)

	def test_avisa_si_existe_grupo_iva_credito_fiscal_sin_contarlo_como_existente(self):
		cuentas = [
			*_catalogo_base_4_digitos(),
			_cuenta("1105", "IVA CRÉDITO FISCAL", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
		]
		plan = opciones_cuenta_iva_credito(cuentas)
		self.assertFalse(plan["ya_existe"])
		self.assertIsNone(plan["cuenta_existente"])
		self.assertTrue(
			any(
				"1105 - IVA CRÉDITO FISCAL - EMP" in aviso and "grupo" in aviso and "papel" in aviso
				for aviso in plan["avisos"]
			),
			f"Se esperaba aviso sobre grupo IVA CRÉDITO FISCAL; avisos={plan['avisos']}",
		)

	def test_aviso_grupo_iva_credito_ofrece_opciones_y_omite_inactivos_o_excluidos(self):
		cuentas_con_grupo = [
			*_catalogo_base_4_digitos(),
			_cuenta("1105", "IVA CREDITO FISCAL", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
		]
		plan = opciones_cuenta_iva_credito(cuentas_con_grupo)
		self.assertFalse(plan["ya_existe"])
		self.assertEqual(plan["cuentas_existentes"], [])
		self.assertTrue(any(op["forma"] == "mayor" and op["codigo"] == "1106" for op in plan["opciones"]))
		avisos_grupo = [
			a for a in plan["avisos"] if "1105 - IVA CREDITO FISCAL - EMP" in a and "cuenta de grupo" in a
		]
		self.assertEqual(len(avisos_grupo), 1)

		# Grupos deshabilitados, de otro root_type o con palabras excluidas no generan ese aviso.
		cuentas_sin_aviso = [
			*_catalogo_base_4_digitos(),
			_cuenta(
				"1105",
				"IVA CREDITO FISCAL",
				madre="11 - ACTIVO CORRIENTE - EMP",
				es_grupo=1,
				disabled=1,
			),
			_cuenta(
				"1108",
				"REMANENTE DE CREDITO FISCAL",
				madre="11 - ACTIVO CORRIENTE - EMP",
				es_grupo=1,
			),
			_cuenta(
				"2102", "IVA CREDITO FISCAL", madre="2 - PASIVO - EMP", es_grupo=1, tipo_raiz="Liability"
			),
		]
		plan_sin_aviso = opciones_cuenta_iva_credito(cuentas_sin_aviso)
		self.assertFalse(plan_sin_aviso["ya_existe"])
		self.assertFalse(
			any("cuenta de grupo" in aviso for aviso in plan_sin_aviso["avisos"]),
			f"No se esperaba aviso de grupo IVA crédito fiscal; avisos={plan_sin_aviso['avisos']}",
		)


class TestImpuestosPorRecuperarDetalle(unittest.TestCase):
	def test_impuestos_por_recuperar_detalle_no_se_detecta_ni_ofrece_y_avisa(self):
		cuentas = [
			*_catalogo_base_4_digitos(),
			_cuenta("1107", "OTROS ACTIVOS", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
			_cuenta("110701", "IMPUESTOS POR RECUPERAR", madre="1107 - OTROS ACTIVOS - EMP", es_grupo=0),
		]
		plan = opciones_cuenta_iva_credito(cuentas)
		self.assertFalse(plan["ya_existe"])
		self.assertIsNone(plan["cuenta_existente"])

		subcuentas = [op for op in plan["opciones"] if op["forma"] == "subcuenta"]
		self.assertEqual(subcuentas, [])
		self.assertTrue(
			any(
				"110701 - IMPUESTOS POR RECUPERAR - EMP" in aviso and "detalle" in aviso
				for aviso in plan["avisos"]
			),
			f"Se esperaba aviso sobre cuenta de detalle; avisos={plan['avisos']}",
		)

		mayores = [op for op in plan["opciones"] if op["forma"] == "mayor"]
		self.assertEqual(len(mayores), 1)
		self.assertEqual(mayores[0]["codigo"], "1106")

	def test_cero_en_lugar_de_o_en_impuestos_p0r_recuperar_detalle(self):
		cuentas = [
			*_catalogo_base_4_digitos(),
			_cuenta("110701", "IMPUESTOS P0R RECUPERAR", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=0),
		]
		plan = opciones_cuenta_iva_credito(cuentas)
		self.assertFalse(plan["ya_existe"])
		subcuentas = [op for op in plan["opciones"] if op["forma"] == "subcuenta"]
		self.assertEqual(subcuentas, [])
		self.assertTrue(
			any("IMPUESTOS P0R RECUPERAR" in aviso and "detalle" in aviso for aviso in plan["avisos"])
		)


class TestFormaMayor(unittest.TestCase):
	def test_1106_libre_con_hermanas_de_4_digitos(self):
		plan = opciones_cuenta_iva_credito(_catalogo_base_4_digitos())
		self.assertFalse(plan["ya_existe"])
		self.assertEqual(len(plan["opciones"]), 1)
		op = plan["opciones"][0]
		self.assertEqual(op["forma"], "mayor")
		self.assertEqual(op["madre"], "11 - ACTIVO CORRIENTE - EMP")
		self.assertEqual(op["codigo"], "1106")
		self.assertEqual(op["nombre"], NOMBRE_CUENTA_SIN_TILDE)
		self.assertEqual(op["nombre_cuenta_erpnext"], "1106 - IVA CREDITO FISCAL - EMP")

	def test_1106_libre_con_hermanas_de_6_digitos(self):
		plan = opciones_cuenta_iva_credito(_catalogo_base_6_digitos())
		self.assertFalse(plan["ya_existe"])
		self.assertEqual(len(plan["opciones"]), 1)
		op = plan["opciones"][0]
		self.assertEqual(op["forma"], "mayor")
		self.assertEqual(op["madre"], "11 - ACTIVO CORRIENTE - EMP")
		self.assertEqual(op["codigo"], "110600")
		self.assertEqual(op["nombre_cuenta_erpnext"], "110600 - IVA CREDITO FISCAL - EMP")

	def test_1106_ocupado_ofrece_1107_en_4_y_6_digitos(self):
		cuentas_4 = [
			*_catalogo_base_4_digitos(),
			_cuenta("1106", "GASTOS PAGADOS POR ANTICIPADO", madre="11 - ACTIVO CORRIENTE - EMP"),
		]
		plan_4 = opciones_cuenta_iva_credito(cuentas_4)
		op_4 = next(op for op in plan_4["opciones"] if op["forma"] == "mayor")
		self.assertEqual(op_4["codigo"], "1107")
		self.assertEqual(op_4["nombre_cuenta_erpnext"], "1107 - IVA CREDITO FISCAL - EMP")

		cuentas_6 = [
			*_catalogo_base_6_digitos(),
			_cuenta("110600", "OTROS ACTIVOS CORRIENTES", madre="11 - ACTIVO CORRIENTE - EMP"),
		]
		plan_6 = opciones_cuenta_iva_credito(cuentas_6)
		op_6 = next(op for op in plan_6["opciones"] if op["forma"] == "mayor")
		self.assertEqual(op_6["codigo"], "110700")
		self.assertEqual(op_6["nombre_cuenta_erpnext"], "110700 - IVA CREDITO FISCAL - EMP")

	def test_1106_y_1107_ocupados_deshabilita_forma_mayor_y_explica_por_que(self):
		cuentas = [
			*_catalogo_base_4_digitos(),
			_cuenta("1106", "ANTICIPOS A PROVEEDORES", madre="11 - ACTIVO CORRIENTE - EMP"),
			_cuenta("1107", "OTROS ACTIVOS CORRIENTES", madre="11 - ACTIVO CORRIENTE - EMP"),
		]
		plan = opciones_cuenta_iva_credito(cuentas)
		self.assertFalse(plan["ya_existe"])
		self.assertEqual([op for op in plan["opciones"] if op["forma"] == "mayor"], [])
		self.assertTrue(
			any("1106" in aviso and "1107" in aviso and "ocupados" in aviso for aviso in plan["avisos"]),
			f"Se esperaba aviso indicando que 1106 y 1107 están ocupados; avisos={plan['avisos']}",
		)

	def test_usa_tilde_si_el_catalogo_usa_tildes(self):
		plan = opciones_cuenta_iva_credito(_catalogo_base_4_digitos(con_tildes=True))
		op = plan["opciones"][0]
		self.assertEqual(op["nombre"], NOMBRE_CUENTA_CON_TILDE)
		self.assertEqual(op["nombre_cuenta_erpnext"], "1106 - IVA CRÉDITO FISCAL - EMP")

	def test_forma_mayor_detecta_ocupado_por_equivalencia_de_ceros_en_ambos_sentidos(self):
		# Sentido 1: hermanas de 4 dígitos con 110600 ya existente -> 1106 choca, ofrece 1107.
		cuentas_4_con_110600 = [
			*_catalogo_base_4_digitos(),
			_cuenta("110600", "OTROS CREDITOS", madre="11 - ACTIVO CORRIENTE - EMP"),
		]
		plan_4 = opciones_cuenta_iva_credito(cuentas_4_con_110600)
		op_4 = next(op for op in plan_4["opciones"] if op["forma"] == "mayor")
		self.assertEqual(op_4["codigo"], "1107")

		# Sentido 2: hermanas de 6 dígitos con 1106 ya existente -> 110600 choca, ofrece 110700.
		cuentas_6_con_1106 = [
			*_catalogo_base_6_digitos(),
			_cuenta("1106", "OTROS CREDITOS", madre="11 - ACTIVO CORRIENTE - EMP"),
		]
		plan_6 = opciones_cuenta_iva_credito(cuentas_6_con_1106)
		op_6 = next(op for op in plan_6["opciones"] if op["forma"] == "mayor")
		self.assertEqual(op_6["codigo"], "110700")

		# Ambos ocupados con relleno distinto (11060000 y 110700) -> forma mayor no disponible.
		cuentas_ambos = [
			*_catalogo_base_4_digitos(),
			_cuenta("11060000", "OTROS CREDITOS A", madre="11 - ACTIVO CORRIENTE - EMP"),
			_cuenta("110700", "OTROS CREDITOS B", madre="11 - ACTIVO CORRIENTE - EMP"),
		]
		plan_ambos = opciones_cuenta_iva_credito(cuentas_ambos)
		self.assertEqual([op for op in plan_ambos["opciones"] if op["forma"] == "mayor"], [])

	def test_forma_mayor_empate_longitudes_desempata_por_mayor_longitud(self):
		# Dos hermanas de 4 dígitos y dos de 6 dígitos: en ambos órdenes gana 6 dígitos.
		base_comun = [
			_cuenta("1", "ACTIVO", es_grupo=1),
			_cuenta("11", "ACTIVO CORRIENTE", madre="1 - ACTIVO - EMP", es_grupo=1),
		]
		hermanas_a = [
			_cuenta("1101", "EFECTIVO", madre="11 - ACTIVO CORRIENTE - EMP"),
			_cuenta("1102", "CLIENTES", madre="11 - ACTIVO CORRIENTE - EMP"),
			_cuenta("110300", "INVENTARIOS", madre="11 - ACTIVO CORRIENTE - EMP"),
			_cuenta("110400", "OTROS", madre="11 - ACTIVO CORRIENTE - EMP"),
		]
		hermanas_b = list(reversed(hermanas_a))

		op_a = next(
			op
			for op in opciones_cuenta_iva_credito([*base_comun, *hermanas_a])["opciones"]
			if op["forma"] == "mayor"
		)
		op_b = next(
			op
			for op in opciones_cuenta_iva_credito([*base_comun, *hermanas_b])["opciones"]
			if op["forma"] == "mayor"
		)
		self.assertEqual(op_a["codigo"], "110600")
		self.assertEqual(op_b["codigo"], "110600")


class TestFormaSubcuenta(unittest.TestCase):
	def test_ofrece_una_opcion_por_cada_grupo_valido_con_siguiente_codigo_libre(self):
		cuentas = [
			*_catalogo_base_4_digitos(),
			_cuenta("1106", "PAGOS ANTICIPADOS", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
			_cuenta("110601", "SEGUROS PAGADOS POR ANTICIPADO", madre="1106 - PAGOS ANTICIPADOS - EMP"),
			_cuenta("110602", "ALQUILERES ANTICIPADOS", madre="1106 - PAGOS ANTICIPADOS - EMP"),
			_cuenta("1107", "IMPUESTOS POR RECUPERAR", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
		]
		plan = opciones_cuenta_iva_credito(cuentas)
		self.assertFalse(plan["ya_existe"])
		# 1106 y 1107 ocupados -> no hay forma mayor, pero sí dos opciones de subcuenta.
		self.assertEqual([op for op in plan["opciones"] if op["forma"] == "mayor"], [])

		subcuentas = [op for op in plan["opciones"] if op["forma"] == "subcuenta"]
		self.assertEqual(len(subcuentas), 2)
		por_madre = {op["madre"]: op for op in subcuentas}

		self.assertEqual(por_madre["1106 - PAGOS ANTICIPADOS - EMP"]["codigo"], "110603")
		self.assertEqual(
			por_madre["1106 - PAGOS ANTICIPADOS - EMP"]["nombre_cuenta_erpnext"],
			"110603 - IVA CREDITO FISCAL - EMP",
		)
		# Grupo sin hijas: código de la madre + 01.
		self.assertEqual(por_madre["1107 - IMPUESTOS POR RECUPERAR - EMP"]["codigo"], "110701")
		self.assertEqual(
			por_madre["1107 - IMPUESTOS POR RECUPERAR - EMP"]["nombre_cuenta_erpnext"],
			"110701 - IVA CREDITO FISCAL - EMP",
		)

	def test_cero_en_lugar_de_o_en_grupo_impuestos_p0r_recuperar_y_pag0s(self):
		cuentas = [
			*_catalogo_base_4_digitos(),
			_cuenta("1108", "IMPUESTOS P0R RECUPERAR", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
			_cuenta("110801", "PAGO A CUENTA", madre="1108 - IMPUESTOS P0R RECUPERAR - EMP"),
			_cuenta("1109", "PAG0S ANTICIPAD0S", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
		]
		plan = opciones_cuenta_iva_credito(cuentas)
		# Hay 1 opción mayor (1106) + 2 opciones de subcuenta (1108 y 1109); no elige sola.
		self.assertEqual(len(plan["opciones"]), 3)
		subcuentas = {op["madre"]: op for op in plan["opciones"] if op["forma"] == "subcuenta"}
		self.assertEqual(subcuentas["1108 - IMPUESTOS P0R RECUPERAR - EMP"]["codigo"], "110802")
		self.assertEqual(subcuentas["1109 - PAG0S ANTICIPAD0S - EMP"]["codigo"], "110901")

	def test_subcuenta_sin_hijas_en_catalogo_rellenado_con_ceros(self):
		cuentas = [
			*_catalogo_base_6_digitos(),
			_cuenta("110800", "PAGOS ANTICIPADOS", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
		]
		plan = opciones_cuenta_iva_credito(cuentas)
		subcuentas = [op for op in plan["opciones"] if op["forma"] == "subcuenta"]
		self.assertEqual(len(subcuentas), 1)
		self.assertEqual(subcuentas[0]["codigo"], "110801")

	def test_subcuenta_no_se_sale_del_rango_con_110999_y_grupo_1110(self):
		# Caso 2: madre 1109 con hijas 110905 y 110999, y existe grupo 1110 -> busca hueco libre bajo 1109.
		cuentas = [
			*_catalogo_base_4_digitos(),
			_cuenta("1109", "PAGOS ANTICIPADOS", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
			_cuenta("110905", "SEGUROS", madre="1109 - PAGOS ANTICIPADOS - EMP"),
			_cuenta("110999", "OTROS PAGOS ANTICIPADOS", madre="1109 - PAGOS ANTICIPADOS - EMP"),
			_cuenta("1110", "OTROS ACTIVOS CORRIENTES", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
		]
		plan = opciones_cuenta_iva_credito(cuentas)
		sub = next(op for op in plan["opciones"] if op["forma"] == "subcuenta")
		self.assertTrue(sub["codigo"].startswith("1109"), f"Código fuera de rango: {sub['codigo']}")
		self.assertEqual(sub["codigo"], "110901")

		# Si 110901..110905 están ocupadas y existe 110999, el primer hueco libre es 110906.
		cuentas_hueco_06 = [
			*_catalogo_base_4_digitos(),
			_cuenta("1109", "PAGOS ANTICIPADOS", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
			*[
				_cuenta(f"11090{i}", f"ANTICIPO {i}", madre="1109 - PAGOS ANTICIPADOS - EMP")
				for i in range(1, 6)
			],
			_cuenta("110999", "OTROS PAGOS ANTICIPADOS", madre="1109 - PAGOS ANTICIPADOS - EMP"),
			_cuenta("1110", "OTROS ACTIVOS CORRIENTES", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
		]
		plan_06 = opciones_cuenta_iva_credito(cuentas_hueco_06)
		sub_06 = next(op for op in plan_06["opciones"] if op["forma"] == "subcuenta")
		self.assertEqual(sub_06["codigo"], "110906")

	def test_subcuenta_110799_bajo_1107_con_1108_existente_nunca_ofrece_110800(self):
		cuentas = [
			*_catalogo_base_4_digitos(),
			_cuenta("1107", "IMPUESTOS POR RECUPERAR", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
			_cuenta("110799", "OTROS IMPUESTOS", madre="1107 - IMPUESTOS POR RECUPERAR - EMP"),
			_cuenta("1108", "OTROS ACTIVOS", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
		]
		plan = opciones_cuenta_iva_credito(cuentas)
		sub = next(op for op in plan["opciones"] if op["forma"] == "subcuenta")
		self.assertTrue(sub["codigo"].startswith("1107"), f"Código fuera de rango: {sub['codigo']}")
		self.assertNotEqual(sub["codigo"], "110800")
		self.assertEqual(sub["codigo"], "110701")

	def test_subcuenta_rango_lleno_no_se_ofrece_y_avisa(self):
		cuentas = [
			*_catalogo_base_4_digitos(),
			_cuenta("1109", "PAGOS ANTICIPADOS", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
			*[
				_cuenta(f"1109{i:02d}", f"ANTICIPO {i}", madre="1109 - PAGOS ANTICIPADOS - EMP")
				for i in range(1, 100)
			],
		]
		plan = opciones_cuenta_iva_credito(cuentas)
		subcuentas = [op for op in plan["opciones"] if op["forma"] == "subcuenta"]
		self.assertEqual(subcuentas, [])
		self.assertTrue(
			any("1109 - PAGOS ANTICIPADOS - EMP" in aviso and "rango" in aviso for aviso in plan["avisos"]),
			f"Se esperaba aviso de rango lleno; avisos={plan['avisos']}",
		)

	def test_subcuenta_empate_longitudes_hijas_desempata_por_mayor_longitud(self):
		base = [
			*_catalogo_base_4_digitos(),
			_cuenta("1109", "PAGOS ANTICIPADOS", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
		]
		hijas_a = [
			_cuenta("11091", "ANTICIPO CORTO", madre="1109 - PAGOS ANTICIPADOS - EMP"),
			_cuenta("110902", "ANTICIPO LARGO", madre="1109 - PAGOS ANTICIPADOS - EMP"),
		]
		hijas_b = list(reversed(hijas_a))

		sub_a = next(
			op
			for op in opciones_cuenta_iva_credito([*base, *hijas_a])["opciones"]
			if op["forma"] == "subcuenta"
		)
		sub_b = next(
			op
			for op in opciones_cuenta_iva_credito([*base, *hijas_b])["opciones"]
			if op["forma"] == "subcuenta"
		)
		self.assertEqual(sub_a["codigo"], "110903")
		self.assertEqual(sub_b["codigo"], "110903")


class TestSeleccionarOpcion(unittest.TestCase):
	def test_rechaza_forma_invalida_y_madre_fuera_de_opciones(self):
		cuentas = [
			*_catalogo_base_4_digitos(),
			_cuenta("1108", "PAGOS ANTICIPADOS", madre="11 - ACTIVO CORRIENTE - EMP", es_grupo=1),
		]
		plan = opciones_cuenta_iva_credito(cuentas)

		with self.assertRaises(ValueError):
			seleccionar_opcion_cuenta_iva(plan, "otra_forma")

		with self.assertRaises(ValueError):
			seleccionar_opcion_cuenta_iva(plan, "subcuenta", madre=None)

		with self.assertRaises(ValueError):
			seleccionar_opcion_cuenta_iva(plan, "subcuenta", madre="1101 - EFECTIVO Y EQUIVALENTES - EMP")

		with self.assertRaises(ValueError):
			seleccionar_opcion_cuenta_iva(plan, "mayor", madre="1101 - EFECTIVO Y EQUIVALENTES - EMP")

		op_mayor = seleccionar_opcion_cuenta_iva(plan, "mayor")
		self.assertEqual(op_mayor["codigo"], "1106")

		op_sub = seleccionar_opcion_cuenta_iva(plan, "subcuenta", madre="1108 - PAGOS ANTICIPADOS - EMP")
		self.assertEqual(op_sub["codigo"], "110801")

	def test_formatear_nombre_cuenta_erpnext(self):
		self.assertEqual(
			formatear_nombre_cuenta_erpnext("1106", "IVA CREDITO FISCAL", "EMP"),
			"1106 - IVA CREDITO FISCAL - EMP",
		)
		self.assertEqual(
			formatear_nombre_cuenta_erpnext("1106", "IVA CREDITO FISCAL", ""),
			"1106 - IVA CREDITO FISCAL",
		)


if __name__ == "__main__":
	unittest.main()
