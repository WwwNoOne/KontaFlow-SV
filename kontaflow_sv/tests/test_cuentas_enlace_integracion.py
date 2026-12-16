"""Pruebas de integración de cuentas de enlace por empresa sobre ``kf.localhost``."""

from __future__ import annotations

import json
import uuid
from io import BytesIO

import frappe
import openpyxl
from frappe.tests import IntegrationTestCase

from kontaflow_sv.api import (
	aplicar_cuentas_enlace,
	importar_catalogo_cuentas,
	proponer_cuentas_enlace,
)
from kontaflow_sv.configuracion.campos_fiscales import instalar_campos_fiscales
from kontaflow_sv.configuracion.cuentas_enlace import (
	CAMPOS_CUENTAS_ENLACE,
	PAPELES_CUENTA,
	SECCION_CUENTAS_ENLACE,
	instalar_cuentas_enlace_campos,
)
from kontaflow_sv.tests.fixtures import FixturesDePrueba
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A


def _xlsx_bytes(filas: list[list[object]]) -> bytes:
	libro = openpyxl.Workbook()
	hoja = libro.active
	for fila in filas:
		hoja.append(fila)
	salida = BytesIO()
	libro.save(salida)
	libro.close()
	return salida.getvalue()


def _catalogo_ficticio_enlace() -> list[list[object]]:
	return [
		["id_cuenta", "nombre_cuenta"],
		[1, "ACTIVO"],
		[11, "ACTIVO CORRIENTE"],
		[1101, "EFECTIVO Y EQUIVALENTES"],
		[110101, "CAJA CHICA"],
		[110102, "BANCOS"],
		[11010201, "BANCO UNO CUENTA CORRIENTE"],
		[11010202, "BANCO DOS CUENTA DE AHORRO"],
		[1102, "CUENTAS POR COBRAR"],
		[110201, "CLIENTES LOCALES"],
		[1106, "IMPUESTOS POR COBRAR"],
		[110600, "IVA, CRÉDITO FISCAL"],
		[110601, "REMANENTE DE IVA"],
		[110602, "IVA PENDIENTE POR APLICAR"],
		[2, "PASIVO"],
		[21, "PASIVO CORRIENTE"],
		[2101, "PROVEED0RES LOCALES"],
		[2103, "DEBITO FISCAL IVA"],
		[210301, "POR VENTAS A CONTRIBUYENTES"],
		[210302, "POR VENTAS A CONSUMIDOR FINAL"],
		[210303, "IVA POR PAGAR"],
		[3, "PATRIMONIO"],
		[31, "CAPITAL SOCIAL"],
		[4, "GASTOS"],
		[41, "COSTO DE VENTA"],
		[42, "GASTOS POR CLASIFICAR"],
		[5, "INGRESOS"],
		[51, "VENTAS GRAVADAS"],
	]


class TestCuentasEnlaceIntegracion(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		instalar_campos_fiscales()
		instalar_cuentas_enlace_campos()
		self.token = uuid.uuid4().hex[:6].upper()
		self.fx = FixturesDePrueba(token=self.token)
		self.fx.preparar()
		self.archivos_creados: list[str] = []

	def tearDown(self):
		frappe.set_user("Administrator")
		for file_name in reversed(self.archivos_creados):
			if frappe.db.exists("File", file_name):
				frappe.delete_doc("File", file_name, force=True, ignore_permissions=True)
		self.fx.limpiar()
		super().tearDown()

	def _subir_catalogo(self, etiqueta: str) -> str:
		doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"kf_ce_{etiqueta}_{self.token}.xlsx",
				"content": _xlsx_bytes(_catalogo_ficticio_enlace()),
				"is_private": 0,
			}
		).insert(ignore_permissions=True)
		self.archivos_creados.append(doc.name)
		return doc.file_url

	def _importar_catalogo_ficticio(self, company: str, etiqueta: str) -> dict[str, str]:
		file_url = self._subir_catalogo(etiqueta)
		res = importar_catalogo_cuentas(company=company, file_url=file_url, confirmar=1)
		self.assertTrue(res["importado"])
		cuentas = frappe.get_all(
			"Account",
			filters={"company": company},
			fields=["name", "account_number"],
			limit_page_length=0,
		)
		return {c["account_number"]: c["name"] for c in cuentas}

	def test_instalacion_crea_campos_con_filtros_y_es_idempotente(self):
		definiciones = CAMPOS_CUENTAS_ENLACE["Company"]
		esperados = [d["fieldname"] for d in definiciones]
		self.assertEqual(len(esperados), 16)
		for campo_nuevo in (
			"kf_cuenta_iva_por_pagar",
			"kf_cuenta_remanente_iva",
			"kf_cuenta_iva_pendiente_aplicar",
			"kf_cuenta_iva_percibido_por_pagar",
			"kf_cuenta_renta_retenida_a_favor",
			"kf_cuenta_tributos_especiales_por_pagar",
		):
			self.assertIn(campo_nuevo, esperados)

		filas = frappe.get_all(
			"Custom Field",
			filters={"dt": "Company", "fieldname": ["in", esperados]},
			fields=["fieldname", "link_filters", "modified"],
			limit_page_length=0,
		)
		self.assertEqual(len(filas), 16)
		por_campo = {f["fieldname"]: f for f in filas}
		estado_inicial: dict[str, object] = {}
		for definicion in definiciones:
			campo = definicion["fieldname"]
			if "link_filters" in definicion:
				self.assertEqual(
					json.loads(por_campo[campo]["link_filters"]),
					json.loads(definicion["link_filters"]),
				)
			estado_inicial[campo] = por_campo[campo]["modified"]

		instalar_cuentas_enlace_campos()

		filas_despues = frappe.get_all(
			"Custom Field",
			filters={"dt": "Company", "fieldname": ["in", esperados]},
			fields=["fieldname", "modified"],
			limit_page_length=0,
		)
		self.assertEqual(len(filas_despues), 16)
		for fila in filas_despues:
			self.assertEqual(
				fila["modified"],
				estado_inicial[fila["fieldname"]],
				f"La segunda instalación modificó Company.{fila['fieldname']}",
			)

	def test_ubicacion_real_en_pestana_accounts_de_company(self):
		meta = frappe.get_meta("Company", cached=False)
		campos = meta.fields
		nombres = [f.fieldname for f in campos]

		self.assertIn("accounts_tab", nombres)
		self.assertIn("default_discount_account", nombres)
		self.assertIn(SECCION_CUENTAS_ENLACE, nombres)

		idx_accounts_tab = nombres.index("accounts_tab")
		idx_discount = nombres.index("default_discount_account")
		idx_seccion = nombres.index(SECCION_CUENTAS_ENLACE)

		self.assertEqual(campos[idx_seccion].fieldtype, "Section Break")
		self.assertGreater(idx_seccion, idx_accounts_tab)
		self.assertGreater(idx_seccion, idx_discount)

		entre_discount_y_seccion = campos[idx_discount + 1 : idx_seccion]
		self.assertFalse(
			any(f.fieldtype == "Tab Break" for f in entre_discount_y_seccion),
			f"Hay un Tab Break entre default_discount_account y {SECCION_CUENTAS_ENLACE}: "
			f"{[f.fieldname for f in entre_discount_y_seccion]}",
		)

		siguiente_tab = next(
			(i for i in range(idx_accounts_tab + 1, len(campos)) if campos[i].fieldtype == "Tab Break"),
			len(campos),
		)
		self.assertLess(idx_seccion, siguiente_tab)

		en_pestana = nombres[idx_seccion + 1 : siguiente_tab]
		campos_kf = [p.campo for p in PAPELES_CUENTA if p.es_campo_kf]
		self.assertEqual(len(campos_kf), 15)
		for campo in campos_kf:
			self.assertIn(campo, en_pestana, f"{campo} quedó fuera de accounts_tab")
		indices = [en_pestana.index(c) for c in campos_kf]
		self.assertEqual(indices, sorted(indices))

	def test_migrate_simulado_en_ambos_ordenes_conserva_campos_y_valores(self):
		empresa = self.fx.empresa("MIG", NIT_EMPRESA_A)
		por_num = self._importar_catalogo_ficticio(empresa.name, "mig")
		cuenta_iva = por_num["110600"]
		cuenta_por_pagar = por_num["210303"]
		cuenta_remanente = por_num["110601"]
		cuenta_pendiente = por_num["110602"]

		res = aplicar_cuentas_enlace(
			company=empresa.name,
			cuentas={
				"iva_credito": cuenta_iva,
				"iva_por_pagar": cuenta_por_pagar,
				"remanente_iva": cuenta_remanente,
				"iva_pendiente_aplicar": cuenta_pendiente,
			},
			confirmar=1,
		)
		self.assertTrue(res["aplicado"])

		esperados = [d["fieldname"] for d in CAMPOS_CUENTAS_ENLACE["Company"]]

		# Orden 1: fiscales -> cuentas de enlace
		instalar_campos_fiscales()
		instalar_cuentas_enlace_campos()
		self.assertEqual(
			frappe.db.count("Custom Field", {"dt": "Company", "fieldname": ["in", esperados]}),
			16,
		)
		self.assertEqual(frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_credito"), cuenta_iva)
		self.assertEqual(
			frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_por_pagar"), cuenta_por_pagar
		)
		self.assertEqual(
			frappe.db.get_value("Company", empresa.name, "kf_cuenta_remanente_iva"), cuenta_remanente
		)
		self.assertEqual(
			frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_pendiente_aplicar"), cuenta_pendiente
		)

		# Orden 2: cuentas de enlace -> fiscales
		instalar_cuentas_enlace_campos()
		instalar_campos_fiscales()
		self.assertEqual(
			frappe.db.count("Custom Field", {"dt": "Company", "fieldname": ["in", esperados]}),
			16,
		)
		self.assertEqual(frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_credito"), cuenta_iva)
		self.assertEqual(
			frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_por_pagar"), cuenta_por_pagar
		)
		self.assertEqual(
			frappe.db.get_value("Company", empresa.name, "kf_cuenta_remanente_iva"), cuenta_remanente
		)
		self.assertEqual(
			frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_pendiente_aplicar"), cuenta_pendiente
		)

	def test_flujo_propuesta_vista_previa_aplicar_y_validaciones(self):
		empresa = self.fx.empresa("CE", NIT_EMPRESA_A)
		otra = self.fx.empresa("OT", None)
		por_num = self._importar_catalogo_ficticio(empresa.name, "ce")

		# 1. Propuesta automática sobre el catálogo importado
		propuesta_res = proponer_cuentas_enlace(company=empresa.name)
		self.assertEqual(propuesta_res["company"], empresa.name)
		self.assertFalse(propuesta_res["completo"])
		self.assertEqual(len(propuesta_res["obligatorios_faltantes"]), 8)

		prop = propuesta_res["propuesta"]
		self.assertEqual(prop["iva_credito"]["propuesta"], por_num["110600"])
		self.assertEqual(prop["proveedores"]["propuesta"], por_num["2101"])
		self.assertEqual(prop["clientes"]["propuesta"], por_num["110201"])
		self.assertEqual(prop["caja_chica"]["propuesta"], por_num["110101"])
		self.assertEqual(prop["ventas"]["propuesta"], por_num["51"])
		self.assertEqual(prop["iva_debito_contribuyentes"]["propuesta"], por_num["210301"])
		self.assertEqual(prop["iva_debito_consumidor"]["propuesta"], por_num["210302"])
		self.assertEqual(prop["iva_por_pagar"]["propuesta"], por_num["210303"])
		self.assertEqual(prop["remanente_iva"]["propuesta"], por_num["110601"])
		self.assertEqual(prop["iva_pendiente_aplicar"]["propuesta"], por_num["110602"])
		self.assertIsNone(prop["banco"]["propuesta"])
		self.assertEqual(set(prop["banco"]["candidatos"]), {por_num["11010201"], por_num["11010202"]})

		asignaciones = {
			"proveedores": por_num["2101"],
			"clientes": por_num["110201"],
			"banco": por_num["11010201"],
			"caja_chica": por_num["110101"],
			"ventas": por_num["51"],
			"iva_credito": por_num["110600"],
			"iva_debito_contribuyentes": por_num["210301"],
			"iva_debito_consumidor": por_num["210302"],
			"iva_por_pagar": por_num["210303"],
			"remanente_iva": por_num["110601"],
			"iva_pendiente_aplicar": por_num["110602"],
			"gastos_por_clasificar": por_num["42"],
		}

		# 2. confirmar=0 solo valida, no escribe ni en Company ni en Account.account_type
		previa = aplicar_cuentas_enlace(company=empresa.name, cuentas=asignaciones, confirmar=0)
		self.assertFalse(previa["aplicado"])
		self.assertTrue(previa["valido"])
		self.assertEqual(previa["errores"], [])
		self.assertTrue(previa["completo"])
		self.assertFalse(frappe.db.get_value("Company", empresa.name, "default_payable_account"))
		self.assertFalse(frappe.db.get_value("Account", por_num["2101"], "account_type"))

		# 3. confirmar=1 guarda en Company y asigna account_type
		aplicado = aplicar_cuentas_enlace(company=empresa.name, cuentas=asignaciones, confirmar=1)
		self.assertTrue(aplicado["aplicado"])
		self.assertTrue(aplicado["completo"])
		self.assertEqual(
			frappe.db.get_value("Company", empresa.name, "default_payable_account"), por_num["2101"]
		)
		self.assertEqual(
			frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_credito"), por_num["110600"]
		)
		self.assertEqual(frappe.db.get_value("Account", por_num["2101"], "account_type"), "Payable")
		self.assertEqual(frappe.db.get_value("Account", por_num["110201"], "account_type"), "Receivable")
		self.assertEqual(frappe.db.get_value("Account", por_num["11010201"], "account_type"), "Bank")
		self.assertEqual(frappe.db.get_value("Account", por_num["110101"], "account_type"), "Cash")
		self.assertEqual(frappe.db.get_value("Account", por_num["51"], "account_type"), "Income Account")
		self.assertEqual(frappe.db.get_value("Account", por_num["110600"], "account_type"), "Tax")
		self.assertEqual(frappe.db.get_value("Account", por_num["210301"], "account_type"), "Tax")
		self.assertEqual(frappe.db.get_value("Account", por_num["210303"], "account_type"), "Tax")
		self.assertEqual(frappe.db.get_value("Account", por_num["110601"], "account_type"), "Tax")
		self.assertEqual(frappe.db.get_value("Account", por_num["110602"], "account_type"), "Tax")
		self.assertFalse(frappe.db.get_value("Account", por_num["42"], "account_type"))

		# 4. Rechaza cuenta de otra empresa (falla solo por empresa)
		cuenta_otra = frappe.db.get_value(
			"Account",
			{
				"company": otra.name,
				"is_group": 0,
				"disabled": 0,
				"root_type": "Liability",
				"account_type": ["in", ["", "Payable"]],
			},
			"name",
		)
		self.assertIsNotNone(cuenta_otra)
		with self.assertRaises(frappe.ValidationError) as ctx_otra:
			aplicar_cuentas_enlace(company=empresa.name, cuentas={"proveedores": cuenta_otra}, confirmar=1)
		msg_otra = str(ctx_otra.exception)
		self.assertIn("pertenece a la empresa", msg_otra)
		self.assertIn(otra.name, msg_otra)
		self.assertNotIn("de grupo", msg_otra)
		self.assertNotIn("deshabilitada", msg_otra)
		self.assertNotIn("tipo raíz", msg_otra)
		self.assertNotIn("incompatible", msg_otra)

		# 5. Rechaza cuenta de grupo (falla solo por is_group=1)
		with self.assertRaises(frappe.ValidationError) as ctx_grupo:
			aplicar_cuentas_enlace(company=empresa.name, cuentas={"banco": por_num["110102"]}, confirmar=1)
		msg_grupo = str(ctx_grupo.exception)
		self.assertIn("de grupo", msg_grupo)
		self.assertIn("Banco", msg_grupo)
		self.assertNotIn("pertenece a la empresa", msg_grupo)
		self.assertNotIn("deshabilitada", msg_grupo)
		self.assertNotIn("tipo raíz", msg_grupo)
		self.assertNotIn("incompatible", msg_grupo)

		# 6. Rechaza tipo raíz equivocado (falla solo por root_type)
		with self.assertRaises(frappe.ValidationError) as ctx_raiz:
			aplicar_cuentas_enlace(
				company=empresa.name, cuentas={"proveedores": por_num["11010202"]}, confirmar=1
			)
		msg_raiz = str(ctx_raiz.exception)
		self.assertIn("tipo raíz", msg_raiz)
		self.assertIn("Liability", msg_raiz)
		self.assertNotIn("pertenece a la empresa", msg_raiz)
		self.assertNotIn("de grupo", msg_raiz)
		self.assertNotIn("deshabilitada", msg_raiz)
		self.assertNotIn("incompatible", msg_raiz)

		# 7. Rechaza account_type en conflicto (por_num["110101"] ya tiene Cash, no puede ser Bank)
		banco_antes = frappe.db.get_value("Company", empresa.name, "default_bank_account")
		caja_antes = frappe.db.get_value("Company", empresa.name, "default_cash_account")
		with self.assertRaises(frappe.ValidationError) as ctx_conflicto:
			aplicar_cuentas_enlace(
				company=empresa.name,
				cuentas={"caja_chica": "", "banco": por_num["110101"]},
				confirmar=1,
			)
		msg_conflicto = str(ctx_conflicto.exception)
		self.assertIn("incompatible", msg_conflicto)
		self.assertIn("Cash", msg_conflicto)
		self.assertIn("Bank", msg_conflicto)
		self.assertNotIn("pertenece a la empresa", msg_conflicto)
		self.assertNotIn("de grupo", msg_conflicto)
		self.assertNotIn("deshabilitada", msg_conflicto)
		self.assertNotIn("tipo raíz", msg_conflicto)
		self.assertEqual(frappe.db.get_value("Account", por_num["110101"], "account_type"), "Cash")
		self.assertEqual(frappe.db.get_value("Company", empresa.name, "default_bank_account"), banco_antes)
		self.assertEqual(frappe.db.get_value("Company", empresa.name, "default_cash_account"), caja_antes)

	def test_aplicar_cuentas_enlace_acepta_json_como_str(self):
		empresa = self.fx.empresa("JS", NIT_EMPRESA_A)
		por_num = self._importar_catalogo_ficticio(empresa.name, "js")
		payload = json.dumps({"iva_credito": por_num["110600"]})

		previa = aplicar_cuentas_enlace(company=empresa.name, cuentas=payload, confirmar=0)
		self.assertFalse(previa["aplicado"])
		self.assertTrue(previa["valido"])
		self.assertFalse(frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_credito"))

		aplicado = aplicar_cuentas_enlace(company=empresa.name, cuentas=payload, confirmar=1)
		self.assertTrue(aplicado["aplicado"])
		self.assertEqual(
			frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_credito"), por_num["110600"]
		)
		self.assertEqual(frappe.db.get_value("Account", por_num["110600"], "account_type"), "Tax")

	def test_guardar_company_a_mano_con_campo_kf_asigna_account_type_tax(self):
		empresa = self.fx.empresa("MN", NIT_EMPRESA_A)
		por_num = self._importar_catalogo_ficticio(empresa.name, "mn")
		cuenta_iva = por_num["110600"]
		self.assertFalse(frappe.db.get_value("Account", cuenta_iva, "account_type"))

		doc = frappe.get_doc("Company", empresa.name)
		doc.kf_cuenta_iva_credito = cuenta_iva
		doc.save()

		self.assertEqual(frappe.db.get_value("Company", empresa.name, "kf_cuenta_iva_credito"), cuenta_iva)
		self.assertEqual(frappe.db.get_value("Account", cuenta_iva, "account_type"), "Tax")

	def test_rechaza_usuario_con_solo_accounts_user(self):
		empresa = self.fx.empresa("USR", None)
		usuario = self.fx.usuario("solo_user", empresa.name, "Accounts User")
		frappe.set_user(usuario)

		with self.assertRaises(frappe.PermissionError):
			proponer_cuentas_enlace(company=empresa.name)

		with self.assertRaises(frappe.PermissionError):
			aplicar_cuentas_enlace(company=empresa.name, cuentas={}, confirmar=0)

	def test_company_de_fixtures_sin_papeles_kf_se_guarda_igual(self):
		empresa = self.fx.empresa("FX", NIT_EMPRESA_A)
		doc = frappe.get_doc("Company", empresa.name)
		doc.save(ignore_permissions=True)
		doc.reload()
		self.assertEqual(doc.name, empresa.name)
		self.assertFalse(doc.get("kf_cuenta_iva_credito"))
