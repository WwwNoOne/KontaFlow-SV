"""Pruebas de integración de los campos fiscales SV sobre ``kf.localhost``."""

from __future__ import annotations

import json
import uuid

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv.catalogos.sincronizar import DOCTYPE_CATALOGO, sincronizar_catalogos
from kontaflow_sv.clientes.reglas import CAMPOS_CLIENTE
from kontaflow_sv.configuracion.alta_empresa import CAMPO_MARCA_CATALOGO
from kontaflow_sv.configuracion.campos_fiscales import (
	_CAMPOS_KF,
	CAMPOS_FISCALES,
	DOCTYPES_FISCALES,
	instalar_campos_fiscales,
)
from kontaflow_sv.proveedores.reglas import CAMPOS_PROVEEDOR
from kontaflow_sv.tests.fixtures import FixturesDePrueba
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A
from kontaflow_sv.usuarios.reglas_espacio import CAMPO_COLOR_EMPRESA


class TestCamposFiscalesIntegracion(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		sincronizar_catalogos()
		instalar_campos_fiscales()
		self.token = uuid.uuid4().hex[:6].upper()
		self.proveedores_creados: list[str] = []
		self.clientes_creados: list[str] = []
		self.fx = FixturesDePrueba(token=self.token)

	def tearDown(self):
		frappe.set_user("Administrator")
		for nombre in reversed(self.proveedores_creados):
			if frappe.db.exists("Supplier", nombre):
				frappe.delete_doc("Supplier", nombre, force=True, ignore_permissions=True)
		for nombre in reversed(self.clientes_creados):
			if frappe.db.exists("Customer", nombre):
				frappe.delete_doc("Customer", nombre, force=True, ignore_permissions=True)
		self.fx.limpiar()
		super().tearDown()

	def test_instalacion_crea_ocho_campos_con_filtros_y_es_idempotente(self):
		estado_inicial: dict[tuple[str, str], object] = {}
		for doctype in DOCTYPES_FISCALES:
			esperados = [c["fieldname"] for c in CAMPOS_FISCALES[doctype]]
			self.assertEqual(len(esperados), 8)
			filas = frappe.get_all(
				"Custom Field",
				filters={"dt": doctype, "fieldname": ["in", esperados]},
				fields=["name", "fieldname", "link_filters", "depends_on", "modified"],
				limit_page_length=0,
			)
			self.assertEqual(len(filas), 8, f"Faltan campos personalizados en {doctype}")
			por_campo = {f["fieldname"]: f for f in filas}
			self.assertEqual(set(por_campo), set(esperados))

			for definicion in CAMPOS_FISCALES[doctype]:
				campo = definicion["fieldname"]
				if "link_filters" in definicion:
					self.assertEqual(
						json.loads(por_campo[campo]["link_filters"]),
						json.loads(definicion["link_filters"]),
					)
				if "depends_on" in definicion:
					self.assertEqual(por_campo[campo]["depends_on"], definicion["depends_on"])
				estado_inicial[(doctype, campo)] = por_campo[campo]["modified"]

		instalar_campos_fiscales()

		for doctype in DOCTYPES_FISCALES:
			esperados = [c["fieldname"] for c in CAMPOS_FISCALES[doctype]]
			filas = frappe.get_all(
				"Custom Field",
				filters={"dt": doctype, "fieldname": ["in", esperados]},
				fields=["fieldname", "modified"],
				limit_page_length=0,
			)
			self.assertEqual(len(filas), 8)
			for fila in filas:
				self.assertEqual(
					fila["modified"],
					estado_inicial[(doctype, fila["fieldname"])],
					f"La segunda instalación modificó {doctype}.{fila['fieldname']}",
				)

	def test_instalacion_limpia_custom_fields_kf_obsoletos_de_forma_idempotente(self):
		viejo = frappe.get_doc(
			{
				"doctype": "Custom Field",
				"dt": "Supplier",
				"fieldname": "kf_seccion_fiscal",
				"label": "Datos fiscales SV",
				"fieldtype": "Section Break",
				"insert_after": "tax_withholding_group",
			}
		).insert(ignore_permissions=True)
		self.assertTrue(frappe.db.exists("Custom Field", viejo.name))

		instalar_campos_fiscales()

		self.assertFalse(frappe.db.exists("Custom Field", viejo.name))
		self.assertTrue(
			frappe.db.exists("Custom Field", {"dt": "Supplier", "fieldname": "kf_pestana_fiscal"})
		)

		# Segunda llamada sin obsoletos: no falla ni altera nada.
		instalar_campos_fiscales()
		self.assertFalse(frappe.db.exists("Custom Field", viejo.name))

	def test_ubicacion_real_en_metadatos_de_company_supplier_y_customer(self):
		siete_campos = [
			"kf_tipo_documento",
			"kf_nrc",
			"kf_actividad_economica",
			"kf_tipo_contribuyente",
			"kf_departamento",
			"kf_municipio",
			"kf_distrito",
		]

		for doctype, ultimo_impuesto in (
			("Supplier", "tax_withholding_group"),
			("Customer", "tax_withholding_category"),
		):
			meta = frappe.get_meta(doctype, cached=False)
			campos = meta.fields
			nombres = [f.fieldname for f in campos]

			self.assertIn("kf_pestana_fiscal", nombres, f"Falta kf_pestana_fiscal en {doctype}")
			self.assertNotIn("kf_seccion_fiscal", nombres, f"Quedó kf_seccion_fiscal viejo en {doctype}")

			idx_ultimo = nombres.index(ultimo_impuesto)
			idx_pestana = nombres.index("kf_pestana_fiscal")
			self.assertEqual(campos[idx_pestana].fieldtype, "Tab Break")
			self.assertGreater(idx_pestana, idx_ultimo)

			entre_impuesto_y_pestana = campos[idx_ultimo + 1 : idx_pestana]
			self.assertFalse(
				any(f.fieldtype == "Tab Break" for f in entre_impuesto_y_pestana),
				f"Hay otro Tab Break entre {ultimo_impuesto} y kf_pestana_fiscal en {doctype}: "
				f"{[f.fieldname for f in entre_impuesto_y_pestana]}",
			)

			siguiente_tab = next(
				(i for i in range(idx_pestana + 1, len(campos)) if campos[i].fieldtype == "Tab Break"),
				len(campos),
			)
			en_pestana = nombres[idx_pestana + 1 : siguiente_tab]
			for campo in siete_campos:
				self.assertIn(
					campo,
					en_pestana,
					f"{campo} no quedó dentro de kf_pestana_fiscal en {doctype} (campos en pestaña: {en_pestana})",
				)
			indices_siete = [en_pestana.index(c) for c in siete_campos]
			self.assertEqual(indices_siete, sorted(indices_siete))
			self.assertEqual(
				en_pestana.index("kf_distrito"),
				en_pestana.index("kf_municipio") + 1,
				f"kf_distrito debe ir inmediatamente después de kf_municipio en {doctype}",
			)

		meta_company = frappe.get_meta("Company", cached=False)
		campos_c = meta_company.fields
		nombres_c = [f.fieldname for f in campos_c]

		self.assertIn("kf_seccion_fiscal", nombres_c)
		self.assertNotIn("kf_pestana_fiscal", nombres_c)

		idx_tax_id = nombres_c.index("tax_id")
		idx_seccion = nombres_c.index("kf_seccion_fiscal")
		self.assertEqual(campos_c[idx_seccion].fieldtype, "Section Break")
		self.assertGreater(idx_seccion, idx_tax_id)

		entre_tax_y_seccion = campos_c[idx_tax_id + 1 : idx_seccion]
		self.assertFalse(
			any(f.fieldtype == "Tab Break" for f in entre_tax_y_seccion),
			f"Hay un Tab Break entre tax_id y kf_seccion_fiscal en Company: "
			f"{[f.fieldname for f in entre_tax_y_seccion]}",
		)

		siguiente_tab_c = next(
			(i for i in range(idx_seccion + 1, len(campos_c)) if campos_c[i].fieldtype == "Tab Break"),
			len(campos_c),
		)
		antes_siguiente_tab = nombres_c[idx_seccion + 1 : siguiente_tab_c]
		for campo in siete_campos:
			self.assertIn(
				campo,
				antes_siguiente_tab,
				f"{campo} quedó fuera de la pestaña de kf_seccion_fiscal en Company",
			)
		indices_siete_c = [antes_siguiente_tab.index(c) for c in siete_campos]
		self.assertEqual(indices_siete_c, sorted(indices_siete_c))
		self.assertEqual(
			antes_siguiente_tab.index("kf_distrito"),
			antes_siguiente_tab.index("kf_municipio") + 1,
			"kf_distrito debe ir inmediatamente después de kf_municipio en Company",
		)

	def test_seccion_datos_fiscales_contiene_solo_campos_kf_esperados(self):
		siete_campos = list(_CAMPOS_KF)
		self.assertIn("kf_distrito", siete_campos)

		esperados_supplier = list(siete_campos)
		for definicion in CAMPOS_PROVEEDOR["Supplier"]:
			ancla = definicion.get("insert_after")
			if ancla in esperados_supplier:
				esperados_supplier.insert(esperados_supplier.index(ancla) + 1, definicion["fieldname"])

		esperados_customer = list(siete_campos)
		for definicion in CAMPOS_CLIENTE["Customer"]:
			ancla = definicion.get("insert_after")
			if ancla in esperados_customer:
				esperados_customer.insert(esperados_customer.index(ancla) + 1, definicion["fieldname"])

		esperados_por_doctype = {
			"Supplier": esperados_supplier,
			"Customer": esperados_customer,
		}

		for doctype in ("Supplier", "Customer"):
			meta = frappe.get_meta(doctype, cached=False)
			campos = meta.fields
			nombres = [f.fieldname for f in campos]

			idx_pestana = nombres.index("kf_pestana_fiscal")
			siguiente_tab = next(
				(i for i in range(idx_pestana + 1, len(campos)) if campos[i].fieldtype == "Tab Break"),
				len(campos),
			)
			en_pestana = nombres[idx_pestana + 1 : siguiente_tab]
			self.assertEqual(
				en_pestana,
				esperados_por_doctype[doctype],
				f"La pestaña «Datos fiscales SV» de {doctype} absorbió campos inesperados: {en_pestana}",
			)

		meta_company = frappe.get_meta("Company", cached=False)
		campos_c = meta_company.fields
		nombres_c = [f.fieldname for f in campos_c]

		idx_seccion = nombres_c.index("kf_seccion_fiscal")
		siguiente_corte = next(
			(
				i
				for i in range(idx_seccion + 1, len(campos_c))
				if campos_c[i].fieldtype in {"Section Break", "Tab Break"}
			),
			len(campos_c),
		)
		en_seccion = nombres_c[idx_seccion + 1 : siguiente_corte]
		permitidos_company = set(siete_campos) | {CAMPO_MARCA_CATALOGO, CAMPO_COLOR_EMPRESA}

		self.assertTrue(
			all(campo.startswith("kf_") and campo in permitidos_company for campo in en_seccion),
			f"La sección «Datos fiscales SV» de Company absorbió campos inesperados: {en_seccion}",
		)
		solo_fiscales = [campo for campo in en_seccion if campo in siete_campos]
		self.assertEqual(solo_fiscales, siete_campos)

	def test_guardar_supplier_y_customer_validos_normaliza_nrc_y_conserva_tax_id(self):
		supplier = frappe.get_doc(
			{
				"doctype": "Supplier",
				"supplier_name": f"KF Proveedor {self.token}",
				"supplier_type": "Company",
				"tax_id": "9999-010101-101-1",
				"kf_tipo_documento": "CAT-022-36",
				"kf_nrc": "123456-7",
				"kf_actividad_economica": "CAT-019-01111",
				"kf_tipo_contribuyente": "Mediano contribuyente",
				"kf_departamento": "CAT-012-06",
				"kf_municipio": "CAT-013-06-23",
				"kf_distrito": "CAT-008-06-14",
			}
		).insert(ignore_permissions=True)
		self.proveedores_creados.append(supplier.name)
		self.assertEqual(supplier.kf_nrc, "1234567")
		self.assertEqual(supplier.tax_id, "9999-010101-101-1")
		self.assertEqual(supplier.kf_distrito, "CAT-008-06-14")

		customer = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": f"KF Cliente {self.token}",
				"customer_type": "Individual",
				"tax_id": "12345678-9",
				"kf_tipo_documento": "CAT-022-13",
				"kf_nrc": "98 765-4",
				"kf_actividad_economica": "CAT-019-01111",
				"kf_tipo_contribuyente": "Otro contribuyente",
				"kf_departamento": "CAT-012-06",
				"kf_municipio": "CAT-013-06-23",
				"kf_distrito": "CAT-008-06-14",
			}
		).insert(ignore_permissions=True)
		self.clientes_creados.append(customer.name)
		self.assertEqual(customer.kf_nrc, "987654")
		self.assertEqual(customer.tax_id, "12345678-9")
		self.assertEqual(customer.kf_distrito, "CAT-008-06-14")

	def test_rechaza_distrito_de_otro_departamento(self):
		with self.assertRaisesRegex(frappe.ValidationError, "no pertenece al departamento"):
			frappe.get_doc(
				{
					"doctype": "Supplier",
					"supplier_name": f"KF Proveedor Dist Mal {self.token}",
					"supplier_type": "Company",
					"kf_departamento": "CAT-012-06",
					"kf_distrito": "CAT-008-08-14",
				}
			).insert(ignore_permissions=True)

	def test_rechaza_municipio_de_otro_departamento_y_catalogo_equivocado(self):
		with self.assertRaisesRegex(frappe.ValidationError, "no pertenece al departamento"):
			frappe.get_doc(
				{
					"doctype": "Supplier",
					"supplier_name": f"KF Proveedor Muni Mal {self.token}",
					"supplier_type": "Company",
					"kf_departamento": "CAT-012-06",
					"kf_municipio": "CAT-013-08-23",
				}
			).insert(ignore_permissions=True)

		with self.assertRaisesRegex(frappe.ValidationError, "CAT-012"):
			frappe.get_doc(
				{
					"doctype": "Customer",
					"customer_name": f"KF Cliente Cat Mal {self.token}",
					"customer_type": "Company",
					"kf_departamento": "CAT-019-01111",
				}
			).insert(ignore_permissions=True)

	def test_rechaza_registro_inactivo_en_hook(self):
		frappe.db.set_value(DOCTYPE_CATALOGO, "CAT-019-01111", "activo", 0)
		try:
			with self.assertRaisesRegex(frappe.ValidationError, "inactivo"):
				frappe.get_doc(
					{
						"doctype": "Supplier",
						"supplier_name": f"KF Proveedor Inactivo {self.token}",
						"supplier_type": "Company",
						"kf_actividad_economica": "CAT-019-01111",
					}
				).insert(ignore_permissions=True)
		finally:
			frappe.db.set_value(DOCTYPE_CATALOGO, "CAT-019-01111", "activo", 1)

	def test_company_de_fixtures_sin_campos_kf_se_guarda_igual(self):
		self.fx.preparar()
		empresa = self.fx.empresa("F", NIT_EMPRESA_A)
		doc = frappe.get_doc("Company", empresa.name)
		doc.save(ignore_permissions=True)
		doc.reload()
		self.assertEqual(doc.tax_id, NIT_EMPRESA_A)
		self.assertFalse(doc.get("kf_nrc"))
