"""Pruebas de integración de plantillas de impuestos SV por empresa sobre ``kf.localhost``."""

from __future__ import annotations

import uuid
from io import BytesIO
from unittest.mock import patch

import frappe
import openpyxl
from erpnext.accounts.general_ledger import toggle_debit_credit_if_negative
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, today

from kontaflow_sv import api
from kontaflow_sv.api import (
	aplicar_cuentas_enlace,
	importar_catalogo_cuentas,
	instalar_impuestos_sv,
)
from kontaflow_sv.configuracion.campos_fiscales import instalar_campos_fiscales
from kontaflow_sv.configuracion.cuentas_enlace import instalar_cuentas_enlace_campos
from kontaflow_sv.configuracion.impuestos_sv import (
	CAMPO_MARCA_PLANTILLA,
	CATEGORIAS_IMPUESTO_SV,
	DOCTYPE_ARTICULO,
	DOCTYPE_CATEGORIA,
	DOCTYPE_COMPRA,
	DOCTYPE_VENTA,
	MOTIVO_PLANTILLA_AJENA,
	MOTIVO_PLANTILLA_DESHABILITADA,
	PLANTILLAS_IMPUESTO_SV,
	_aplicar_plantilla,
	instalar_campos_plantillas_impuesto,
	nombre_plantilla,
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


def _catalogo_ficticio_impuestos() -> list[list[object]]:
	return [
		["id_cuenta", "nombre_cuenta"],
		[1, "ACTIVO"],
		[11, "ACTIVO CORRIENTE"],
		[1101, "EFECTIVO Y EQUIVALENTES"],
		[110101, "CAJA CHICA"],
		[110102, "BANCOS"],
		[11010201, "BANCO UNO CUENTA CORRIENTE"],
		[1102, "CUENTAS POR COBRAR"],
		[110201, "CLIENTES LOCALES"],
		[1106, "IMPUESTOS POR COBRAR"],
		[110600, "IVA, CRÉDITO FISCAL"],
		[110603, "IVA PERCIBIDO 1%"],
		[110604, "IVA RETENIDO A FAVOR 1%"],
		[2, "PASIVO"],
		[21, "PASIVO CORRIENTE"],
		[2101, "PROVEEDORES LOCALES"],
		[2103, "DEBITO FISCAL IVA"],
		[210301, "POR VENTAS A CONTRIBUYENTES"],
		[210302, "POR VENTAS A CONSUMIDOR FINAL"],
		[2104, "RETENCIONES POR PAGAR"],
		[210401, "RETENCION DE IVA 1% POR PAGAR"],
		[210402, "RETENCION DE RENTA 10% POR PAGAR"],
		[3, "PATRIMONIO"],
		[31, "CAPITAL SOCIAL"],
		[4, "GASTOS"],
		[41, "GASTOS OPERATIVOS"],
		[4101, "SERVICIOS GENERALES"],
		[4102, "DIFERENCIAS POR REDONDEO"],
		[5, "INGRESOS"],
		[51, "VENTAS GRAVADAS"],
	]


class TestImpuestosSVIntegracion(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		instalar_campos_fiscales()
		instalar_cuentas_enlace_campos()
		instalar_campos_plantillas_impuesto()
		self.token = uuid.uuid4().hex[:6].upper()
		self.fx = FixturesDePrueba(token=self.token)
		self.fx.preparar()

		self.categorias_preexistentes = set(
			frappe.get_all(
				DOCTYPE_CATEGORIA,
				filters={"name": ["in", list(CATEGORIAS_IMPUESTO_SV)]},
				pluck="name",
			)
		)
		self.archivos_creados: list[str] = []
		self.docs_creados: list[tuple[str, str]] = []

	def tearDown(self):
		frappe.set_user("Administrator")

		for doctype, name in reversed(self.docs_creados):
			if frappe.db.exists(doctype, name):
				frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)

		empresas = self.fx.nombres_de_empresas()
		if empresas:
			for dt in (DOCTYPE_COMPRA, DOCTYPE_VENTA, DOCTYPE_ARTICULO):
				nombres = frappe.get_all(dt, filters={"company": ["in", empresas]}, pluck="name")
				for nombre in nombres:
					frappe.delete_doc(dt, nombre, force=True, ignore_permissions=True)

		for categoria in CATEGORIAS_IMPUESTO_SV:
			if categoria not in self.categorias_preexistentes and frappe.db.exists(
				DOCTYPE_CATEGORIA, categoria
			):
				frappe.delete_doc(DOCTYPE_CATEGORIA, categoria, force=True, ignore_permissions=True)

		for file_name in reversed(self.archivos_creados):
			if frappe.db.exists("File", file_name):
				frappe.delete_doc("File", file_name, force=True, ignore_permissions=True)

		self.fx.limpiar()
		super().tearDown()

	def _preparar_empresa_con_cuentas(
		self,
		etiqueta: str,
		*,
		omitir_papeles: tuple[str, ...] = (),
		compartir_iva_debito: bool = False,
	):
		empresa = self.fx.empresa(etiqueta, NIT_EMPRESA_A)
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"kf_imp_{etiqueta}_{self.token}.xlsx",
				"content": _xlsx_bytes(_catalogo_ficticio_impuestos()),
				"is_private": 0,
			}
		).insert(ignore_permissions=True)
		self.archivos_creados.append(file_doc.name)

		res_imp = importar_catalogo_cuentas(company=empresa.name, file_url=file_doc.file_url, confirmar=1)
		self.assertTrue(res_imp["importado"])

		cuentas = frappe.get_all(
			"Account",
			filters={"company": empresa.name},
			fields=["name", "account_number"],
			limit_page_length=0,
		)
		por_num = {c["account_number"]: c["name"] for c in cuentas}

		asignaciones = {
			"proveedores": por_num["2101"],
			"clientes": por_num["110201"],
			"banco": por_num["11010201"],
			"caja_chica": por_num["110101"],
			"ventas": por_num["51"],
			"iva_credito": por_num["110600"],
			"iva_debito_contribuyentes": por_num["210301"],
			"iva_debito_consumidor": por_num["210301"] if compartir_iva_debito else por_num["210302"],
			"iva_percibido": por_num["110603"],
			"iva_retenido": por_num["110604"],
			"retencion_iva_por_pagar": por_num["210401"],
			"retencion_renta_por_pagar": por_num["210402"],
			"gastos_por_clasificar": por_num["4101"],
			# ERPNext exige la cuenta de redondeo de la empresa para guardar facturas.
			"redondeo": por_num["4102"],
		}
		for clave in omitir_papeles:
			asignaciones.pop(clave, None)

		res_asig = aplicar_cuentas_enlace(company=empresa.name, cuentas=asignaciones, confirmar=1)
		self.assertTrue(res_asig["aplicado"])
		return empresa, por_num

	def _crear_maestros_factura(self) -> tuple[str, str, str, str]:
		uom = frappe.db.get_value("UOM", {"enabled": 1}, "name") or "Nos"
		if not frappe.db.exists("UOM", uom):
			frappe.get_doc({"doctype": "UOM", "uom_name": uom}).insert(ignore_permissions=True)
			self.docs_creados.append(("UOM", uom))

		item_group = frappe.db.get_value("Item Group", {"is_group": 0}, "name") or frappe.db.get_value(
			"Item Group", {}, "name"
		)
		if not item_group:
			ig = frappe.get_doc({"doctype": "Item Group", "item_group_name": f"IG {self.token}"}).insert(
				ignore_permissions=True
			)
			self.docs_creados.append(("Item Group", ig.name))
			item_group = ig.name

		item_code = f"KF-SRV-{self.token}"
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": item_code,
				"item_name": f"Servicio prueba {self.token}",
				"item_group": item_group,
				"stock_uom": uom,
				"is_stock_item": 0,
			}
		).insert(ignore_permissions=True)
		self.docs_creados.append(("Item", item_code))

		supplier_group = frappe.db.get_value(
			"Supplier Group", {"is_group": 0}, "name"
		) or frappe.db.get_value("Supplier Group", {}, "name")
		if not supplier_group:
			sg = frappe.get_doc(
				{"doctype": "Supplier Group", "supplier_group_name": f"SG {self.token}"}
			).insert(ignore_permissions=True)
			self.docs_creados.append(("Supplier Group", sg.name))
			supplier_group = sg.name

		supplier = frappe.get_doc(
			{
				"doctype": "Supplier",
				"supplier_name": f"Proveedor Prueba {self.token}",
				"supplier_group": supplier_group,
				"default_currency": "USD",
			}
		).insert(ignore_permissions=True)
		self.docs_creados.append(("Supplier", supplier.name))

		customer_group = frappe.db.get_value(
			"Customer Group", {"is_group": 0}, "name"
		) or frappe.db.get_value("Customer Group", {}, "name")
		if not customer_group:
			cg = frappe.get_doc(
				{"doctype": "Customer Group", "customer_group_name": f"CG {self.token}"}
			).insert(ignore_permissions=True)
			self.docs_creados.append(("Customer Group", cg.name))
			customer_group = cg.name

		territory = frappe.db.get_value("Territory", {"is_group": 0}, "name") or frappe.db.get_value(
			"Territory", {}, "name"
		)
		if not territory:
			ter = frappe.get_doc({"doctype": "Territory", "territory_name": f"TR {self.token}"}).insert(
				ignore_permissions=True
			)
			self.docs_creados.append(("Territory", ter.name))
			territory = ter.name

		customer = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": f"Cliente Prueba {self.token}",
				"customer_group": customer_group,
				"territory": territory,
				"default_currency": "USD",
			}
		).insert(ignore_permissions=True)
		self.docs_creados.append(("Customer", customer.name))

		# Lista de precios propia en USD para no depender de Standard Buying/Selling
		# (que en un sitio sin asistente pueden estar en INR) ni alterar ajustes globales.
		price_list = frappe.get_doc(
			{
				"doctype": "Price List",
				"price_list_name": f"KF Lista USD {self.token}",
				"currency": "USD",
				"buying": 1,
				"selling": 1,
				"enabled": 1,
			}
		).insert(ignore_permissions=True)
		self.docs_creados.append(("Price List", price_list.name))

		return item_code, supplier.name, customer.name, price_list.name

	def _preparar_entorno_facturas(self, etiqueta: str):
		empresa, por_num = self._preparar_empresa_con_cuentas(etiqueta)
		res = instalar_impuestos_sv(company=empresa.name, confirmar=1)
		self.assertTrue(res["aplicado"])
		self.assertEqual(len(res["crear"]), 11)

		# Empresa pequeña sin inventario (auditor, 2026-12-01): sin inventario perpetuo,
		# ERPNext no exige la cuenta «Stock Received But Not Billed» en la compra.
		frappe.db.set_value("Company", empresa.name, "enable_perpetual_inventory", 0)
		# El sitio de pruebas no tiene años fiscales (no pasó por el asistente): se crea
		# uno propio, solo para esta empresa, y se borra en tearDown antes que la empresa.
		anio = frappe.utils.getdate().year
		fiscal = frappe.get_doc(
			{
				"doctype": "Fiscal Year",
				"year": f"KF {anio} {etiqueta} {self.token}",
				"year_start_date": f"{anio}-01-01",
				"year_end_date": f"{anio}-12-31",
				"companies": [{"company": empresa.name}],
			}
		).insert(ignore_permissions=True)
		self.docs_creados.append(("Fiscal Year", fiscal.name))
		item_code, supplier, customer, price_list = self._crear_maestros_factura()
		cost_center = frappe.db.get_value("Company", empresa.name, "cost_center")
		return empresa, por_num, item_code, supplier, customer, price_list, cost_center

	def _crear_factura_compra_borrador(
		self,
		*,
		empresa,
		por_num: dict[str, str],
		supplier: str,
		price_list: str,
		item_code: str,
		cost_center: str | None,
		titulo_plantilla: str,
		rate: float = 100.0,
	):
		pi = frappe.get_doc(
			{
				"doctype": "Purchase Invoice",
				"company": empresa.name,
				"supplier": supplier,
				"posting_date": today(),
				"currency": "USD",
				"conversion_rate": 1.0,
				"buying_price_list": price_list,
				"price_list_currency": "USD",
				"plc_conversion_rate": 1.0,
				"taxes_and_charges": nombre_plantilla(titulo_plantilla, empresa.abbr),
				"items": [
					{
						"item_code": item_code,
						"qty": 1,
						"rate": rate,
						"expense_account": por_num["4101"],
						"cost_center": cost_center,
					}
				],
			}
		)
		pi.set_missing_values()
		pi.insert(ignore_permissions=True)
		self.docs_creados.append(("Purchase Invoice", pi.name))
		return pi

	def _crear_factura_venta_borrador(
		self,
		*,
		empresa,
		por_num: dict[str, str],
		customer: str,
		price_list: str,
		item_code: str,
		cost_center: str | None,
		titulo_plantilla: str,
		rate: float = 100.0,
	):
		si = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": empresa.name,
				"customer": customer,
				"posting_date": today(),
				"currency": "USD",
				"conversion_rate": 1.0,
				"selling_price_list": price_list,
				"price_list_currency": "USD",
				"plc_conversion_rate": 1.0,
				"taxes_and_charges": nombre_plantilla(titulo_plantilla, empresa.abbr),
				"items": [
					{
						"item_code": item_code,
						"qty": 1,
						"rate": rate,
						"income_account": por_num["51"],
						"cost_center": cost_center,
					}
				],
			}
		)
		si.set_missing_values()
		si.insert(ignore_permissions=True)
		self.docs_creados.append(("Sales Invoice", si.name))
		return si

	def test_api_whitelisted_solo_post(self):
		self.assertIn(api.instalar_impuestos_sv, frappe.whitelisted)
		self.assertEqual(
			frappe.allowed_http_methods_for_whitelisted_func[api.instalar_impuestos_sv],
			("POST",),
		)

	def test_confirmar_cero_no_escribe(self):
		empresa, _ = self._preparar_empresa_con_cuentas("PRV")

		previa = instalar_impuestos_sv(company=empresa.name, confirmar=0)
		self.assertFalse(previa["aplicado"])
		self.assertEqual(len(previa["crear"]), 11)
		self.assertEqual(previa["actualizar"], [])
		self.assertEqual(previa["sin_cambios"], [])
		self.assertEqual(previa["omitidas"], [])

		for dt in (DOCTYPE_ARTICULO, DOCTYPE_COMPRA, DOCTYPE_VENTA):
			self.assertEqual(frappe.db.count(dt, {"company": empresa.name}), 0)

		for categoria in CATEGORIAS_IMPUESTO_SV:
			if categoria not in self.categorias_preexistentes:
				self.assertFalse(frappe.db.exists(DOCTYPE_CATEGORIA, categoria))

	def test_confirmar_uno_idempotente_sin_cambios_y_diferencias_en_actualizacion(self):
		empresa, por_num = self._preparar_empresa_con_cuentas("IDM")

		primera = instalar_impuestos_sv(company=empresa.name, confirmar=1)
		self.assertTrue(primera["aplicado"])
		self.assertEqual(len(primera["crear"]), 11)
		self.assertEqual(primera["actualizar"], [])
		self.assertEqual(primera["sin_cambios"], [])
		self.assertEqual(primera["omitidas"], [])

		for categoria in CATEGORIAS_IMPUESTO_SV:
			self.assertTrue(frappe.db.exists(DOCTYPE_CATEGORIA, categoria))

		for definicion in PLANTILLAS_IMPUESTO_SV:
			nombre = nombre_plantilla(definicion.titulo, empresa.abbr)
			self.assertTrue(frappe.db.exists(definicion.doctype, nombre))
			self.assertEqual(frappe.db.get_value(definicion.doctype, nombre, CAMPO_MARCA_PLANTILLA), 1)
			if definicion.doctype != DOCTYPE_ARTICULO:
				self.assertEqual(frappe.db.get_value(definicion.doctype, nombre, "is_default"), 0)

		# Segunda llamada inmediata sin cambios -> todas «sin cambios» y no se guarda
		nombre_grav = nombre_plantilla("Compras gravadas SV", empresa.abbr)
		modified_antes = frappe.db.get_value(DOCTYPE_COMPRA, nombre_grav, "modified")
		segunda = instalar_impuestos_sv(company=empresa.name, confirmar=1)
		self.assertTrue(segunda["aplicado"])
		self.assertEqual(segunda["crear"], [])
		self.assertEqual(segunda["actualizar"], [])
		self.assertEqual(len(segunda["sin_cambios"]), 11)
		self.assertEqual(segunda["omitidas"], [])
		self.assertEqual(frappe.db.get_value(DOCTYPE_COMPRA, nombre_grav, "modified"), modified_antes)

		# Modificar a mano la tasa de fila 1 y añadir a mano una segunda fila
		doc_grav = frappe.get_doc(DOCTYPE_COMPRA, nombre_grav)
		doc_grav.taxes[0].rate = 99.0
		doc_grav.append(
			"taxes",
			{
				"charge_type": "On Net Total",
				"account_head": por_num["110603"],
				"description": "Fila manual extra",
				"rate": 3.0,
				"add_deduct_tax": "Add",
				"category": "Total",
			},
		)
		doc_grav.save(ignore_permissions=True)

		# confirmar=0 muestra las diferencias (fila modificada + fila a quitar) y no escribe
		previa_dif = instalar_impuestos_sv(company=empresa.name, confirmar=0)
		self.assertFalse(previa_dif["aplicado"])
		self.assertEqual(len(previa_dif["actualizar"]), 1)
		self.assertEqual(len(previa_dif["sin_cambios"]), 10)
		entrada_act = previa_dif["actualizar"][0]
		self.assertEqual(entrada_act["name"], nombre_grav)
		dif = entrada_act["diferencias"]
		self.assertEqual(len(dif["filas_modificadas"]), 1)
		self.assertEqual(dif["filas_modificadas"][0]["cambios"]["rate"], {"actual": 99.0, "esperado": 13.0})
		self.assertEqual(len(dif["filas_quitar"]), 1)
		self.assertEqual(dif["filas_quitar"][0]["fila"]["description"], "Fila manual extra")

		doc_grav.reload()
		self.assertEqual(len(doc_grav.taxes), 2)

		# confirmar=1 actualiza la plantilla y elimina la fila añadida a mano
		tercera = instalar_impuestos_sv(company=empresa.name, confirmar=1)
		self.assertTrue(tercera["aplicado"])
		self.assertEqual(len(tercera["actualizar"]), 1)
		self.assertEqual(len(tercera["sin_cambios"]), 10)

		doc_grav.reload()
		self.assertEqual(len(doc_grav.taxes), 1)
		self.assertEqual(flt(doc_grav.taxes[0].rate), 13.0)
		self.assertEqual(doc_grav.taxes[0].account_head, por_num["110600"])
		self.assertEqual(doc_grav.get(CAMPO_MARCA_PLANTILLA), 1)

	def test_plantilla_ajena_mismo_nombre_no_se_toca_y_se_omite(self):
		empresa, por_num = self._preparar_empresa_con_cuentas("AJE")

		ajena = frappe.get_doc(
			{
				"doctype": DOCTYPE_COMPRA,
				"title": "Compras gravadas SV",
				"company": empresa.name,
				"is_default": 0,
				"taxes": [
					{
						"charge_type": "On Net Total",
						"account_head": por_num["110600"],
						"description": "Ajena 5 %",
						"rate": 5.0,
						"add_deduct_tax": "Add",
						"category": "Total",
					}
				],
			}
		).insert(ignore_permissions=True)
		self.assertEqual(ajena.get(CAMPO_MARCA_PLANTILLA), 0)

		previa = instalar_impuestos_sv(company=empresa.name, confirmar=0)
		self.assertEqual(len(previa["omitidas"]), 1)
		self.assertEqual(previa["omitidas"][0]["name"], ajena.name)
		self.assertEqual(previa["omitidas"][0]["motivo"], MOTIVO_PLANTILLA_AJENA)

		res = instalar_impuestos_sv(company=empresa.name, confirmar=1)
		self.assertTrue(res["aplicado"])
		self.assertEqual(len(res["crear"]), 10)
		self.assertEqual(res["actualizar"], [])
		self.assertEqual(len(res["omitidas"]), 1)
		self.assertEqual(res["omitidas"][0]["motivo"], MOTIVO_PLANTILLA_AJENA)

		ajena.reload()
		self.assertEqual(len(ajena.taxes), 1)
		self.assertEqual(flt(ajena.taxes[0].rate), 5.0)
		self.assertEqual(ajena.taxes[0].description, "Ajena 5 %")
		self.assertEqual(ajena.get(CAMPO_MARCA_PLANTILLA), 0)

	def test_plantilla_marcada_deshabilitada_no_se_reactiva(self):
		empresa, _ = self._preparar_empresa_con_cuentas("DES")
		primera = instalar_impuestos_sv(company=empresa.name, confirmar=1)
		self.assertEqual(len(primera["crear"]), 11)

		nombre_grav = nombre_plantilla("Compras gravadas SV", empresa.abbr)
		doc_grav = frappe.get_doc(DOCTYPE_COMPRA, nombre_grav)
		doc_grav.disabled = 1
		doc_grav.save(ignore_permissions=True)

		previa = instalar_impuestos_sv(company=empresa.name, confirmar=0)
		self.assertEqual(len(previa["omitidas"]), 1)
		self.assertEqual(previa["omitidas"][0]["name"], nombre_grav)
		self.assertEqual(previa["omitidas"][0]["motivo"], MOTIVO_PLANTILLA_DESHABILITADA)

		segunda = instalar_impuestos_sv(company=empresa.name, confirmar=1)
		self.assertTrue(segunda["aplicado"])
		self.assertEqual(segunda["crear"], [])
		self.assertEqual(segunda["actualizar"], [])
		self.assertEqual(len(segunda["sin_cambios"]), 10)
		self.assertEqual(len(segunda["omitidas"]), 1)
		self.assertEqual(segunda["omitidas"][0]["motivo"], MOTIVO_PLANTILLA_DESHABILITADA)

		doc_grav.reload()
		self.assertEqual(doc_grav.disabled, 1)

	def test_tax_category_ocupada_por_plantilla_ajena_se_omite_con_motivo(self):
		empresa, _ = self._preparar_empresa_con_cuentas("CAT")

		if not frappe.db.exists(DOCTYPE_CATEGORIA, "Exportación"):
			frappe.get_doc({"doctype": DOCTYPE_CATEGORIA, "title": "Exportación"}).insert(
				ignore_permissions=True
			)

		ajena_exp = frappe.get_doc(
			{
				"doctype": DOCTYPE_VENTA,
				"title": f"Exportación Ajena {self.token}",
				"company": empresa.name,
				"tax_category": "Exportación",
				"is_default": 0,
				"disabled": 0,
				"taxes": [],
			}
		).insert(ignore_permissions=True)

		res = instalar_impuestos_sv(company=empresa.name, confirmar=1)
		self.assertTrue(res["aplicado"])
		self.assertEqual(len(res["crear"]), 10)
		self.assertEqual(len(res["omitidas"]), 1)
		omitida = res["omitidas"][0]
		self.assertEqual(omitida["titulo"], "Ventas de exportación SV")
		self.assertIn(ajena_exp.name, omitida["motivo"])
		self.assertIn("Exportación", omitida["motivo"])
		self.assertFalse(
			frappe.db.exists(DOCTYPE_VENTA, nombre_plantilla("Ventas de exportación SV", empresa.abbr))
		)

	def test_cuenta_deshabilitada_se_omite_con_motivo(self):
		empresa, por_num = self._preparar_empresa_con_cuentas("CTA")
		frappe.db.set_value("Account", por_num["110603"], "disabled", 1)

		res = instalar_impuestos_sv(company=empresa.name, confirmar=1)
		self.assertTrue(res["aplicado"])
		self.assertEqual(len(res["crear"]), 10)
		self.assertEqual(len(res["omitidas"]), 1)
		omitida = res["omitidas"][0]
		self.assertEqual(omitida["titulo"], "Compras gravadas con percepción 1 % SV")
		self.assertIn("deshabilitada", omitida["motivo"])
		self.assertFalse(
			frappe.db.exists(
				DOCTYPE_COMPRA,
				nombre_plantilla("Compras gravadas con percepción 1 % SV", empresa.abbr),
			)
		)

	def test_savepoint_revierte_todo_si_falla_a_mitad(self):
		empresa, _ = self._preparar_empresa_con_cuentas("SVP")
		llamadas = {"n": 0}

		def _aplicar_con_fallo(company: str, entrada):
			llamadas["n"] += 1
			if llamadas["n"] == 2:
				raise RuntimeError("Fallo simulado en segunda plantilla")
			return _aplicar_plantilla(company, entrada)

		with (
			patch(
				"kontaflow_sv.configuracion.impuestos_sv._aplicar_plantilla",
				side_effect=_aplicar_con_fallo,
			),
			self.assertRaisesRegex(RuntimeError, "Fallo simulado"),
		):
			instalar_impuestos_sv(company=empresa.name, confirmar=1)

		self.assertEqual(llamadas["n"], 2)
		for dt in (DOCTYPE_ARTICULO, DOCTYPE_COMPRA, DOCTYPE_VENTA):
			self.assertEqual(frappe.db.count(dt, {"company": empresa.name}), 0)

		for categoria in CATEGORIAS_IMPUESTO_SV:
			if categoria not in self.categorias_preexistentes:
				self.assertFalse(frappe.db.exists(DOCTYPE_CATEGORIA, categoria))

	def test_papel_faltante_omite_solo_plantilla_afectada(self):
		empresa, _ = self._preparar_empresa_con_cuentas("FLT", omitir_papeles=("iva_percibido",))

		res = instalar_impuestos_sv(company=empresa.name, confirmar=1)
		self.assertTrue(res["aplicado"])
		self.assertEqual(len(res["crear"]), 10)
		self.assertEqual(len(res["omitidas"]), 1)
		self.assertEqual(res["omitidas"][0]["titulo"], "Compras gravadas con percepción 1 % SV")
		self.assertFalse(
			frappe.db.exists(
				DOCTYPE_COMPRA,
				nombre_plantilla("Compras gravadas con percepción 1 % SV", empresa.abbr),
			)
		)

	def test_cuenta_compartida_iva_debito_crea_item_tax_templates_sin_duplicar(self):
		empresa, por_num = self._preparar_empresa_con_cuentas("CMP", compartir_iva_debito=True)

		res = instalar_impuestos_sv(company=empresa.name, confirmar=1)
		self.assertTrue(res["aplicado"])
		self.assertEqual(len(res["crear"]), 11)

		item_tpl = frappe.get_doc(DOCTYPE_ARTICULO, nombre_plantilla("IVA 13 % gravado", empresa.abbr))
		self.assertEqual(
			[(t.tax_type, flt(t.tax_rate)) for t in item_tpl.taxes],
			[(por_num["110600"], 13.0), (por_num["210301"], 13.0)],
		)

	def test_factura_compra_gravada_sv(self):
		empresa, por_num, item_code, supplier, _customer, price_list, cost_center = (
			self._preparar_entorno_facturas("FCG")
		)
		pi = self._crear_factura_compra_borrador(
			empresa=empresa,
			por_num=por_num,
			supplier=supplier,
			price_list=price_list,
			item_code=item_code,
			cost_center=cost_center,
			titulo_plantilla="Compras gravadas SV",
			rate=100.0,
		)
		self.assertEqual(pi.docstatus, 0)
		self.assertEqual(len(pi.taxes), 1)
		self.assertEqual(pi.taxes[0].account_head, por_num["110600"])
		self.assertAlmostEqual(flt(pi.taxes[0].tax_amount), 13.0, places=2)
		self.assertAlmostEqual(flt(pi.grand_total), 113.0, places=2)

	def test_factura_compra_con_percepcion_sv(self):
		empresa, por_num, item_code, supplier, _customer, price_list, cost_center = (
			self._preparar_entorno_facturas("FCP")
		)
		pi = self._crear_factura_compra_borrador(
			empresa=empresa,
			por_num=por_num,
			supplier=supplier,
			price_list=price_list,
			item_code=item_code,
			cost_center=cost_center,
			titulo_plantilla="Compras gravadas con percepción 1 % SV",
			rate=100.0,
		)
		self.assertEqual(pi.docstatus, 0)
		self.assertEqual(len(pi.taxes), 2)
		self.assertEqual(pi.taxes[0].account_head, por_num["110600"])
		self.assertAlmostEqual(flt(pi.taxes[0].tax_amount), 13.0, places=2)
		self.assertEqual(pi.taxes[1].account_head, por_num["110603"])
		self.assertAlmostEqual(flt(pi.taxes[1].tax_amount), 1.0, places=2)
		self.assertEqual(pi.taxes[1].add_deduct_tax, "Add")
		self.assertAlmostEqual(flt(pi.grand_total), 114.0, places=2)

	def test_factura_compra_con_retencion_sv(self):
		empresa, por_num, item_code, supplier, _customer, price_list, cost_center = (
			self._preparar_entorno_facturas("FCR")
		)
		pi = self._crear_factura_compra_borrador(
			empresa=empresa,
			por_num=por_num,
			supplier=supplier,
			price_list=price_list,
			item_code=item_code,
			cost_center=cost_center,
			titulo_plantilla="Compras gravadas con retención 1 % SV",
			rate=100.0,
		)
		self.assertEqual(pi.docstatus, 0)
		self.assertEqual(len(pi.taxes), 2)
		self.assertAlmostEqual(flt(pi.taxes[0].tax_amount), 13.0, places=2)
		self.assertAlmostEqual(flt(pi.taxes[1].tax_amount), 1.0, places=2)
		self.assertEqual(pi.taxes[1].add_deduct_tax, "Deduct")
		self.assertAlmostEqual(flt(pi.grand_total), 112.0, places=2)

	def test_factura_compra_sujeto_excluido_sv(self):
		empresa, por_num, item_code, supplier, _customer, price_list, cost_center = (
			self._preparar_entorno_facturas("FCE")
		)
		pi = self._crear_factura_compra_borrador(
			empresa=empresa,
			por_num=por_num,
			supplier=supplier,
			price_list=price_list,
			item_code=item_code,
			cost_center=cost_center,
			titulo_plantilla="Compras a sujeto excluido SV",
			rate=100.0,
		)
		self.assertEqual(pi.docstatus, 0)
		self.assertEqual(len(pi.taxes), 1)
		self.assertEqual(pi.taxes[0].account_head, por_num["210402"])
		self.assertEqual(pi.taxes[0].add_deduct_tax, "Deduct")
		self.assertAlmostEqual(flt(pi.taxes[0].tax_amount), 10.0, places=2)
		self.assertAlmostEqual(flt(pi.grand_total), 90.0, places=2)

	def test_factura_venta_contribuyentes_sv(self):
		empresa, por_num, item_code, _supplier, customer, price_list, cost_center = (
			self._preparar_entorno_facturas("FVC")
		)
		si = self._crear_factura_venta_borrador(
			empresa=empresa,
			por_num=por_num,
			customer=customer,
			price_list=price_list,
			item_code=item_code,
			cost_center=cost_center,
			titulo_plantilla="Ventas a contribuyentes SV",
			rate=100.0,
		)
		self.assertEqual(si.docstatus, 0)
		self.assertAlmostEqual(flt(si.net_total), 100.0, places=2)
		self.assertAlmostEqual(flt(si.taxes[0].tax_amount), 13.0, places=2)
		self.assertEqual(si.taxes[0].account_head, por_num["210301"])
		self.assertAlmostEqual(flt(si.grand_total), 113.0, places=2)

	def test_factura_venta_consumidor_final_sv(self):
		empresa, por_num, item_code, _supplier, customer, price_list, cost_center = (
			self._preparar_entorno_facturas("FVF")
		)
		si = self._crear_factura_venta_borrador(
			empresa=empresa,
			por_num=por_num,
			customer=customer,
			price_list=price_list,
			item_code=item_code,
			cost_center=cost_center,
			titulo_plantilla="Ventas a consumidor final SV",
			rate=113.0,
		)
		self.assertEqual(si.docstatus, 0)
		self.assertEqual(si.taxes[0].included_in_print_rate, 1)
		self.assertAlmostEqual(flt(si.net_total), 100.0, places=2)
		self.assertAlmostEqual(flt(si.taxes[0].tax_amount), 13.0, places=2)
		self.assertEqual(si.taxes[0].account_head, por_num["210302"])
		self.assertAlmostEqual(flt(si.grand_total), 113.0, places=2)

	def test_factura_venta_con_retencion_sv(self):
		empresa, por_num, item_code, _supplier, customer, price_list, cost_center = (
			self._preparar_entorno_facturas("FVR")
		)
		si = self._crear_factura_venta_borrador(
			empresa=empresa,
			por_num=por_num,
			customer=customer,
			price_list=price_list,
			item_code=item_code,
			cost_center=cost_center,
			titulo_plantilla="Ventas a contribuyentes con retención 1 % SV",
			rate=100.0,
		)
		self.assertEqual(si.docstatus, 0)
		self.assertAlmostEqual(flt(si.taxes[0].tax_amount), 13.0, places=2)
		self.assertAlmostEqual(flt(si.taxes[1].tax_amount), -1.0, places=2)
		self.assertEqual(si.taxes[1].account_head, por_num["110604"])
		self.assertAlmostEqual(flt(si.grand_total), 112.0, places=2)

		# Comprobar asiento proyectado (sin enviar) para confirmar el 1,00 al debe de IVA retenido
		gl_entries = toggle_debit_credit_if_negative(si.get_gl_entries())
		asientos_ret = [e for e in gl_entries if e.get("account") == por_num["110604"]]
		self.assertEqual(len(asientos_ret), 1)
		self.assertAlmostEqual(flt(asientos_ret[0].get("debit")), 1.0, places=2)
		self.assertAlmostEqual(flt(asientos_ret[0].get("credit")), 0.0, places=2)

	def test_rechaza_usuario_con_solo_accounts_user(self):
		empresa, _ = self._preparar_empresa_con_cuentas("USR")
		usuario = self.fx.usuario("solo_user", empresa.name, "Accounts User")
		frappe.set_user(usuario)

		with self.assertRaises(frappe.PermissionError):
			instalar_impuestos_sv(company=empresa.name, confirmar=0)

		with self.assertRaises(frappe.PermissionError):
			instalar_impuestos_sv(company=empresa.name, confirmar=1)

		frappe.set_user("Administrator")
		for dt in (DOCTYPE_ARTICULO, DOCTYPE_COMPRA, DOCTYPE_VENTA):
			self.assertEqual(frappe.db.count(dt, {"company": empresa.name}), 0)
