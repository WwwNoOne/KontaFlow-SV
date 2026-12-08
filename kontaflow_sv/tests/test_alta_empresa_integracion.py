"""Pruebas de integración del alta de empresa SV, estado de avance y cuentas operativas sobre ``kf.localhost``."""

from __future__ import annotations

import uuid
from io import BytesIO

import frappe
import openpyxl
from frappe.tests import IntegrationTestCase
from frappe.utils import flt, today

from kontaflow_sv import api
from kontaflow_sv.api import (
	aplicar_cuentas_enlace,
	aplicar_cuentas_operativas,
	crear_empresa_sv,
	estado_alta_empresa,
	importar_catalogo_cuentas,
	instalar_impuestos_sv,
)
from kontaflow_sv.catalogos.sincronizar import sincronizar_catalogos
from kontaflow_sv.configuracion.alta_empresa import (
	CAMPO_MARCA_CATALOGO,
	instalar_campos_alta_empresa,
)
from kontaflow_sv.configuracion.campos_fiscales import instalar_campos_fiscales
from kontaflow_sv.configuracion.cuentas_enlace import instalar_cuentas_enlace_campos
from kontaflow_sv.configuracion.impuestos_sv import (
	CATEGORIAS_IMPUESTO_SV,
	DOCTYPE_ARTICULO,
	DOCTYPE_CATEGORIA,
	DOCTYPE_COMPRA,
	DOCTYPE_VENTA,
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


def _catalogo_ficticio_alta() -> list[list[object]]:
	return [
		["id_cuenta", "nombre_cuenta"],
		[1, "ACTIVO"],
		[11, "ACTIVO CORRIENTE"],
		[1101, "EFECTIVO Y EQUIVALENTES"],
		[110101, "CAJA CHICA"],
		[110102, "BANCOS"],
		[11010201, "BANCO PRINCIPAL CUENTA CORRIENTE"],
		[1102, "CUENTAS POR COBRAR"],
		[110201, "CLIENTES LOCALES"],
		[1106, "IMPUESTOS POR COBRAR"],
		[110600, "IVA, CRÉDITO FISCAL"],
		[2, "PASIVO"],
		[21, "PASIVO CORRIENTE"],
		[2101, "PROVEEDORES LOCALES"],
		[2103, "DEBITO FISCAL IVA"],
		[210301, "POR VENTAS A CONTRIBUYENTES"],
		[210302, "POR VENTAS A CONSUMIDOR FINAL"],
		[3, "PATRIMONIO"],
		[31, "CAPITAL SOCIAL"],
		[4, "GASTOS"],
		[41, "GASTOS OPERATIVOS"],
		[4199, "GASTOS POR CLASIFICAR"],
		[5, "INGRESOS"],
		[51, "VENTAS GRAVADAS"],
	]


class TestAltaEmpresaIntegracion(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		sincronizar_catalogos()
		instalar_campos_fiscales()
		instalar_cuentas_enlace_campos()
		instalar_campos_plantillas_impuesto()
		instalar_campos_alta_empresa()

		self.token = uuid.uuid4().hex[:6].upper()
		self.fx = FixturesDePrueba(token=self.token)
		self.fx.preparar()

		self.default_company_inicial = frappe.db.get_single_value("Global Defaults", "default_company")
		self.default_company_sesion_inicial = frappe.db.get_default("company")
		self.categorias_preexistentes = set(
			frappe.get_all(
				DOCTYPE_CATEGORIA,
				filters={"name": ["in", list(CATEGORIAS_IMPUESTO_SV)]},
				pluck="name",
			)
		)
		self.empresas_creadas: list[str] = []
		self.archivos_creados: list[str] = []
		self.docs_creados: list[tuple[str, str]] = []

	def tearDown(self):
		frappe.set_user("Administrator")

		for doctype, name in reversed(self.docs_creados):
			if frappe.db.exists(doctype, name):
				frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)

		todas_empresas = list(dict.fromkeys([*self.empresas_creadas, *self.fx.nombres_de_empresas()]))
		if todas_empresas:
			frappe.db.delete("Mode of Payment Account", {"company": ["in", todas_empresas]})
			for dt in (DOCTYPE_COMPRA, DOCTYPE_VENTA, DOCTYPE_ARTICULO):
				nombres = frappe.get_all(dt, filters={"company": ["in", todas_empresas]}, pluck="name")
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

		for company_name in reversed(self.empresas_creadas):
			if frappe.db.exists("Company", company_name):
				frappe.delete_doc("Company", company_name, force=True, ignore_permissions=True)

		self.fx.limpiar()

		actual_default = frappe.db.get_single_value("Global Defaults", "default_company")
		if actual_default != self.default_company_inicial:
			frappe.db.set_single_value("Global Defaults", "default_company", self.default_company_inicial)
			frappe.db.set_default("company", self.default_company_sesion_inicial or "")
			frappe.clear_cache()

		super().tearDown()

	def _subir_xlsx(self, etiqueta: str, filas: list[list[object]]) -> str:
		doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"kf_alta_{etiqueta}_{self.token}.xlsx",
				"content": _xlsx_bytes(filas),
				"is_private": 0,
			}
		).insert(ignore_permissions=True)
		self.archivos_creados.append(doc.name)
		return doc.file_url

	def _crear_maestros_compra(self) -> tuple[str, str, str]:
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

		item_code = f"KF-ALTA-SRV-{self.token}"
		frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": item_code,
				"item_name": f"Servicio alta {self.token}",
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
				"supplier_name": f"Proveedor Alta {self.token}",
				"supplier_group": supplier_group,
				"default_currency": "USD",
			}
		).insert(ignore_permissions=True)
		self.docs_creados.append(("Supplier", supplier.name))

		price_list = "Standard Buying"
		if not frappe.db.exists("Price List", price_list):
			pl = frappe.get_doc(
				{
					"doctype": "Price List",
					"price_list_name": f"PL Alta {self.token}",
					"currency": "USD",
					"buying": 1,
					"selling": 0,
					"enabled": 1,
				}
			).insert(ignore_permissions=True)
			self.docs_creados.append(("Price List", pl.name))
			price_list = pl.name

		return item_code, supplier.name, price_list

	def test_crear_empresa_vista_previa_creacion_y_duplicados(self):
		nombre = f"KF Alta Empresa {self.token}"
		abbr = f"KA{self.token[:4]}"
		datos = {
			"company_name": nombre,
			"abbr": abbr,
			"tax_id": NIT_EMPRESA_A,
			"kf_tipo_documento": "CAT-022-36",
			"kf_nrc": "123456-7",
			"kf_tipo_contribuyente": "Mediano contribuyente",
			"kf_departamento": "CAT-012-06",
			"kf_municipio": "CAT-013-06-23",
			"kf_distrito": "CAT-008-06-14",
		}

		previa = crear_empresa_sv(datos=datos, confirmar=0)
		self.assertFalse(previa["aplicado"])
		self.assertFalse(previa["creada"])
		self.assertTrue(previa["valido"])
		self.assertEqual(previa["errores"], [])
		self.assertFalse(frappe.db.exists("Company", nombre))

		creada = crear_empresa_sv(datos=datos, confirmar=1)
		self.empresas_creadas.append(nombre)
		self.assertTrue(creada["aplicado"])
		self.assertTrue(creada["creada"])
		self.assertEqual(creada["company"], nombre)
		self.assertEqual(creada["abbr"], abbr)
		self.assertIn("estado_alta", creada)

		doc = frappe.get_doc("Company", nombre)
		self.assertEqual(doc.default_currency, "USD")
		self.assertEqual(doc.country, "El Salvador")
		self.assertEqual(int(doc.enable_perpetual_inventory), 0)
		self.assertEqual(doc.tax_id, NIT_EMPRESA_A)
		self.assertEqual(doc.kf_tipo_documento, "CAT-022-36")
		self.assertEqual(doc.kf_nrc, "1234567")
		self.assertEqual(doc.kf_tipo_contribuyente, "Mediano contribuyente")
		self.assertEqual(doc.kf_departamento, "CAT-012-06")
		self.assertEqual(doc.kf_municipio, "CAT-013-06-23")
		self.assertEqual(doc.kf_distrito, "CAT-008-06-14")
		self.assertFalse(doc.get(CAMPO_MARCA_CATALOGO))

		# Nombre repetido se rechaza
		with self.assertRaises(frappe.ValidationError):
			crear_empresa_sv(datos={"company_name": nombre, "abbr": f"KB{self.token[:4]}"}, confirmar=1)

		# Abreviatura repetida se rechaza
		with self.assertRaises(frappe.ValidationError):
			crear_empresa_sv(datos={"company_name": f"KF Otra {self.token}", "abbr": abbr}, confirmar=1)

	def test_recorrido_completo_y_factura_compra_borrador(self):
		# Otra empresa para verificar que sus filas en Mode of Payment quedan intactas
		otra = self.fx.empresa("OTR", None)
		cuenta_banco_otra = frappe.db.get_value(
			"Account", {"company": otra.name, "account_type": "Bank", "is_group": 0}, "name"
		)
		if cuenta_banco_otra and frappe.db.exists("Mode of Payment", "Banco"):
			mp_banco = frappe.get_doc("Mode of Payment", "Banco")
			if not any(r.company == otra.name for r in mp_banco.accounts):
				mp_banco.append("accounts", {"company": otra.name, "default_account": cuenta_banco_otra})
				mp_banco.save(ignore_permissions=True)

		nombre = f"KF Recorrido {self.token}"
		abbr = f"KR{self.token[:4]}"

		# Paso 1: crear la empresa
		res_crear = crear_empresa_sv(
			datos={"company_name": nombre, "abbr": abbr, "tax_id": NIT_EMPRESA_A},
			confirmar=1,
		)
		self.empresas_creadas.append(nombre)
		estado_1 = res_crear["estado_alta"]
		por_clave_1 = {p["clave"]: p["estado"] for p in estado_1["pasos"]}
		self.assertFalse(estado_1["completa"])
		self.assertEqual(por_clave_1["empresa"], "hecho")
		self.assertEqual(por_clave_1["catalogo"], "pendiente")
		self.assertEqual(por_clave_1["cuentas_enlace"], "bloqueado")
		self.assertEqual(por_clave_1["iva_credito"], "bloqueado")
		self.assertEqual(por_clave_1["cuentas_operativas"], "bloqueado")
		self.assertEqual(por_clave_1["impuestos"], "bloqueado")
		self.assertEqual(estado_1["siguiente_paso"], "catalogo")

		# Paso 2: importar catálogo ficticio con KF-08.3
		file_url = self._subir_xlsx("recorrido", _catalogo_ficticio_alta())
		res_cat = importar_catalogo_cuentas(company=nombre, file_url=file_url, confirmar=1)
		self.assertTrue(res_cat["importado"])
		self.assertTrue(frappe.db.get_value("Company", nombre, CAMPO_MARCA_CATALOGO))

		estado_2 = estado_alta_empresa(nombre)
		por_clave_2 = {p["clave"]: p["estado"] for p in estado_2["pasos"]}
		self.assertEqual(por_clave_2["catalogo"], "hecho")
		self.assertEqual(por_clave_2["cuentas_enlace"], "pendiente")
		self.assertEqual(por_clave_2["iva_credito"], "pendiente")
		self.assertEqual(por_clave_2["cuentas_operativas"], "bloqueado")
		self.assertEqual(por_clave_2["impuestos"], "bloqueado")

		# Paso 3: aplicar cuentas de enlace con KF-08.6 (sin redondeo, con gastos_por_clasificar)
		cuentas = frappe.get_all(
			"Account",
			filters={"company": nombre},
			fields=["name", "account_number"],
			limit_page_length=0,
		)
		por_num = {c["account_number"]: c["name"] for c in cuentas}
		res_enlace = aplicar_cuentas_enlace(
			company=nombre,
			cuentas={
				"proveedores": por_num["2101"],
				"clientes": por_num["110201"],
				"banco": por_num["11010201"],
				"caja_chica": por_num["110101"],
				"ventas": por_num["51"],
				"iva_credito": por_num["110600"],
				"iva_debito_contribuyentes": por_num["210301"],
				"iva_debito_consumidor": por_num["210302"],
				"gastos_por_clasificar": por_num["4199"],
			},
			confirmar=1,
		)
		self.assertTrue(res_enlace["aplicado"])

		estado_3 = estado_alta_empresa(nombre)
		por_clave_3 = {p["clave"]: p["estado"] for p in estado_3["pasos"]}
		self.assertEqual(por_clave_3["cuentas_enlace"], "hecho")
		self.assertEqual(por_clave_3["iva_credito"], "hecho")
		self.assertEqual(por_clave_3["cuentas_operativas"], "pendiente")
		self.assertEqual(por_clave_3["impuestos"], "pendiente")
		self.assertEqual(estado_3["siguiente_paso"], "cuentas_operativas")

		# Paso 4: aplicar cuentas operativas (vista previa + confirmación + idempotencia)
		previa_op = aplicar_cuentas_operativas(company=nombre, confirmar=0)
		self.assertFalse(previa_op["aplicado"])
		self.assertTrue(previa_op["valido"])
		self.assertEqual(previa_op["round_off_account"]["nuevo"], por_num["4199"])
		self.assertFalse(frappe.db.get_value("Company", nombre, "round_off_account"))

		res_op = aplicar_cuentas_operativas(company=nombre, confirmar=1)
		self.assertTrue(res_op["aplicado"])
		self.assertEqual(frappe.db.get_value("Company", nombre, "round_off_account"), por_num["4199"])
		self.assertEqual(
			frappe.db.get_value("Company", nombre, "round_off_cost_center"),
			frappe.db.get_value("Company", nombre, "cost_center"),
		)

		# Idempotencia
		res_op_2 = aplicar_cuentas_operativas(company=nombre, confirmar=1)
		self.assertTrue(res_op_2["aplicado"])
		self.assertFalse(res_op_2["tiene_cambios"])

		# Fila de la otra empresa en Banco sigue intacta
		if cuenta_banco_otra and frappe.db.exists("Mode of Payment", "Banco"):
			fila_otra = frappe.db.get_value(
				"Mode of Payment Account",
				{"parent": "Banco", "company": otra.name},
				"default_account",
			)
			self.assertEqual(fila_otra, cuenta_banco_otra)

		estado_4 = estado_alta_empresa(nombre)
		por_clave_4 = {p["clave"]: p["estado"] for p in estado_4["pasos"]}
		self.assertEqual(por_clave_4["cuentas_operativas"], "hecho")
		self.assertEqual(por_clave_4["impuestos"], "pendiente")
		self.assertEqual(estado_4["siguiente_paso"], "impuestos")

		# Paso 5: instalar impuestos SV con KF-08.4
		res_imp = instalar_impuestos_sv(company=nombre, confirmar=1)
		self.assertTrue(res_imp["aplicado"])

		estado_5 = estado_alta_empresa(nombre)
		self.assertTrue(estado_5["completa"], estado_5["pasos"])
		self.assertIsNone(estado_5["siguiente_paso"])
		# Faltan papeles opcionales (percepción/retención), así que hay advertencias pero no bloqueo
		self.assertGreater(len(estado_5["advertencias"]), 0)

		# Punta a punta: factura de compra de 100.00 con «Compras gravadas SV» se guarda en borrador con 113.00
		item_code, supplier, price_list = self._crear_maestros_compra()
		cost_center = frappe.db.get_value("Company", nombre, "cost_center")
		pi = frappe.get_doc(
			{
				"doctype": "Purchase Invoice",
				"company": nombre,
				"supplier": supplier,
				"posting_date": today(),
				"currency": "USD",
				"conversion_rate": 1.0,
				"buying_price_list": price_list,
				"price_list_currency": "USD",
				"plc_conversion_rate": 1.0,
				"taxes_and_charges": nombre_plantilla("Compras gravadas SV", abbr),
				"items": [
					{
						"item_code": item_code,
						"qty": 1,
						"rate": 100.0,
						"expense_account": por_num["4199"],
						"cost_center": cost_center,
					}
				],
			}
		)
		pi.set_missing_values()
		pi.insert(ignore_permissions=True)
		self.docs_creados.append(("Purchase Invoice", pi.name))

		self.assertEqual(pi.docstatus, 0)
		self.assertEqual(flt(pi.net_total, 2), 100.0)
		self.assertEqual(flt(pi.total_taxes_and_charges, 2), 13.0)
		self.assertEqual(flt(pi.grand_total, 2), 113.0)

	def test_catalogo_fallido_no_fija_marca(self):
		empresa = self.fx.empresa("FAL", None)
		# Archivo inválido: sin filas válidas
		file_url = self._subir_xlsx("invalido", [["id_cuenta", "nombre_cuenta"], ["ABC", "INVALIDA"]])
		with self.assertRaises(frappe.ValidationError):
			importar_catalogo_cuentas(company=empresa.name, file_url=file_url, confirmar=1)
		self.assertFalse(frappe.db.get_value("Company", empresa.name, CAMPO_MARCA_CATALOGO))

	def test_permisos_y_metodos_api(self):
		empresa = self.fx.empresa("PRM", None)
		solo_am = self.fx.usuario("am_alta", empresa.name, "Accounts Manager")
		solo_au = self.fx.usuario("au_alta", empresa.name, "Accounts User")

		frappe.set_user(solo_am)
		with self.assertRaises(frappe.PermissionError):
			crear_empresa_sv(datos={"company_name": f"KF Denegada {self.token}"}, confirmar=0)
		# Accounts Manager sí puede consultar estado_alta_empresa
		estado = estado_alta_empresa(empresa.name)
		self.assertEqual(estado["company"], empresa.name)

		frappe.set_user(solo_au)
		with self.assertRaises(frappe.PermissionError):
			aplicar_cuentas_operativas(company=empresa.name, confirmar=0)
		with self.assertRaises(frappe.PermissionError):
			estado_alta_empresa(empresa.name)

		# Decoradores de API
		self.assertEqual(frappe.allowed_http_methods_for_whitelisted_func[api.crear_empresa_sv], ("POST",))
		self.assertEqual(
			frappe.allowed_http_methods_for_whitelisted_func[api.aplicar_cuentas_operativas],
			("POST",),
		)
		self.assertIn("GET", frappe.allowed_http_methods_for_whitelisted_func[api.estado_alta_empresa])
