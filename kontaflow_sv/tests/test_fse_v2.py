"""Ingesta de facturas de sujeto excluido v2 con datos ficticios."""

import json
import os
from decimal import Decimal
from unittest.mock import patch
from zipfile import ZipFile

import frappe
from frappe.tests import IntegrationTestCase, UnitTestCase
from jsonschema import Draft7Validator, FormatChecker

from kontaflow_sv.api import ingestar_dte_compra
from kontaflow_sv.ingesta import servicio
from kontaflow_sv.ingesta.dte_compra import MAX_BYTES, DTEInvalido, hash_contenido, parsear_dte_compra
from kontaflow_sv.tests.fixtures import FixturesDePrueba, fse_con_importes
from kontaflow_sv.tests.limpieza import borrar_dte
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B, a_json, construir_ccf

D = Decimal


def _doc(**opciones):
	return json.loads(fse_con_importes(**opciones), parse_float=D)


class TestFseV2(UnitTestCase):
	def test_fixture_con_esquema_oficial(self):
		ruta = os.environ.get("KF_ESQUEMAS_ZIP")
		if not ruta:
			self.skipTest("Defina KF_ESQUEMAS_ZIP")
		with ZipFile(ruta) as archivo:
			esquema = json.loads(archivo.read("svfe-json-schemas/v2/fe-fse-v2.json"), parse_float=D)
		validador = Draft7Validator(esquema, format_checker=FormatChecker())
		for tipo in ("13", "36"):
			with self.subTest(tipo=tipo):
				validador.validate(_doc(tipo_documento=tipo))

	def test_normaliza_partes_y_montos(self):
		datos = parsear_dte_compra(fse_con_importes())
		self.assertEqual((datos["identificacion"]["tipo_dte"], datos["identificacion"]["version"]), ("14", 2))
		self.assertEqual(
			datos["emisor"],
			{
				"nit": "00000000-1",
				"nombre": "PROVEEDOR EXCLUIDO DE PRUEBA",
				"nrc": None,
				"tipo_documento": "13",
			},
		)
		self.assertEqual(
			datos["receptor"],
			{"nit": NIT_EMPRESA_A, "nrc": "200002", "nombre": "EMPRESA DE PRUEBA, S.A. DE C.V."},
		)
		self.assertEqual(
			datos["resumen"],
			{
				"total_compra": D("100.24"),
				"total_descuentos": D("1.24"),
				"sub_total": D("99.11"),
				"retencion_renta": D("9.91"),
				"total_pagar": D("89.20"),
				"monto_total_operacion": D("99.11"),
				**dict.fromkeys(
					(
						"total_gravada",
						"total_exenta",
						"total_no_suj",
						"descu_gravada",
						"descu_exenta",
						"descu_no_suj",
						"iva",
					),
					D(0),
				),
			},
		)
		self.assertTrue(all(isinstance(v, D) for v in datos["resumen"].values()))
		self.assertEqual(datos["items"][0]["compra"], D("100.24"))
		self.assertEqual(datos["items"][0]["monto_descu"], D("0.11"))
		self.assertEqual((datos["tributos"], datos["advertencias"]), ([], []))

	def test_acepta_dui_y_nit_de_proveedores_distintos_de_la_empresa(self):
		for tipo, numero in (("13", "00000000-1"), ("36", NIT_EMPRESA_B)):
			with self.subTest(tipo=tipo):
				proveedor = parsear_dte_compra(fse_con_importes(tipo_documento=tipo, num_documento=numero))[
					"emisor"
				]
				self.assertEqual((proveedor["tipo_documento"], proveedor["nit"]), (tipo, numero))

	def test_rechaza_a_la_empresa_emisora_como_proveedor(self):
		for numero in (NIT_EMPRESA_A, "0000-000000-000 2"):
			with (
				self.subTest(numero=numero),
				self.assertRaisesRegex(
					DTEInvalido, "El proveedor del DTE 14 no puede ser la propia empresa emisora"
				),
			):
				parsear_dte_compra(fse_con_importes(tipo_documento="36", num_documento=numero))

	def test_tipo_version_y_numero_control(self):
		for clave, valor, error in (
			("tipoDte", "04", "tipo de DTE"),
			("version", 1, "se admiten: 2"),
			("version", 4, "se admiten: 2"),
			("version", "2", "se admiten: 2"),
			("numeroControl", "DTE-03-M001P001-000000000000001", "numeroControl.*DTE-14"),
		):
			with self.subTest(clave=clave, valor=valor):
				doc = _doc()
				doc["identificacion"][clave] = valor
				with self.assertRaisesRegex(DTEInvalido, error):
					parsear_dte_compra(a_json(doc))

	def test_documento_del_proveedor_y_compra_obligatorios(self):
		for seccion, clave in (("receptor", "numDocumento"), ("cuerpoDocumento", "compra")):
			with self.subTest(clave=clave):
				doc = _doc()
				objeto = doc[seccion] if seccion == "receptor" else doc[seccion][0]
				del objeto[clave]
				with self.assertRaisesRegex(DTEInvalido, clave):
					parsear_dte_compra(a_json(doc))
		for tipo in (None, 13, "99"):
			with self.subTest(tipo=tipo), self.assertRaisesRegex(DTEInvalido, "receptor.tipoDocumento"):
				parsear_dte_compra(a_json(_doc(tipo_documento=tipo)))

	def test_rechaza_campos_de_otros_tipos(self):
		for seccion, clave in (
			(None, "documentoRelacionado"),
			("identificacion", "fusion"),
			("emisor", "nombreComercial"),
			("receptor", "nrc"),
			("resumen", "totalGravada"),
			("resumen", "ivaRete"),
			("resumen", "tributos"),
			("cuerpoDocumento", "ventaExenta"),
		):
			with self.subTest(clave=clave):
				doc = _doc()
				objeto = doc if seccion is None else doc[seccion]
				if isinstance(objeto, list):
					objeto = objeto[0]
				objeto[clave] = None
				with self.assertRaisesRegex(DTEInvalido, f"{clave} no se admite"):
					parsear_dte_compra(a_json(doc))

	def test_rechaza_descuadres_fuera_de_un_centavo(self):
		for campo in ("totalCompra", "subTotal", "totalPagar", "reteRenta"):
			for diferencia in (D("0.01"), D("0.02")):
				with self.subTest(campo=campo, diferencia=diferencia):
					doc = _doc()
					doc["resumen"][campo] += diferencia
					texto = a_json(doc)
					if diferencia == D("0.01"):
						parsear_dte_compra(texto)
					else:
						mensaje = "totalPagar" if campo == "reteRenta" else campo
						with self.assertRaisesRegex(DTEInvalido, f"resumen.{mensaje}.*no cuadra"):
							parsear_dte_compra(texto)

	def test_total_descu_solo_advierte_si_el_descuadre_supera_un_centavo(self):
		doc = _doc()
		doc["resumen"]["totalDescu"] = D("1.25")
		self.assertEqual(parsear_dte_compra(a_json(doc))["advertencias"], [])
		doc["resumen"]["totalDescu"] = D("1.26")
		datos = parsear_dte_compra(a_json(doc))
		self.assertEqual(datos["resumen"]["total_descuentos"], D("1.26"))
		self.assertEqual(
			datos["advertencias"], ["resumen.totalDescu (1.26) no cuadra con el importe esperado (1.24)"]
		)

	def test_limites_de_items_y_bytes(self):
		doc = _doc()
		doc["cuerpoDocumento"] *= 2000
		for num_item, item in enumerate(doc["cuerpoDocumento"], start=1):
			item = item.copy()
			item["numItem"] = num_item
			doc["cuerpoDocumento"][num_item - 1] = item
			item.update(precioUni=D(0), montoDescu=D(0), compra=D(0))
		doc["resumen"].update(totalCompra=0, descu=0, totalDescu=0, subTotal=0, reteRenta=0, totalPagar=0)
		self.assertEqual(len(parsear_dte_compra(a_json(doc))["items"]), 2000)
		doc["cuerpoDocumento"].append(doc["cuerpoDocumento"][0])
		with self.assertRaisesRegex(DTEInvalido, "máximo de 2000 ítems"):
			parsear_dte_compra(a_json(doc))
		with self.assertRaisesRegex(DTEInvalido, "tamaño máximo"):
			parsear_dte_compra(b" " * (MAX_BYTES + 1))

	def test_servicio_valida_empresa_contra_emisor_del_dte(self):
		# Simula solo los límites de Frappe y la respuesta del reintento, con el parser real.
		with (
			patch.object(servicio, "_tiene_acceso", return_value=True),
			patch.object(servicio, "_", side_effect=lambda mensaje: mensaje),
			patch.object(frappe, "has_permission"),
			patch.object(
				frappe,
				"get_cached_value",
				side_effect=lambda doctype, name, campo: {"tax_id": NIT_EMPRESA_A, "abbr": "FA"}[campo],
			),
			patch.object(servicio, "_existente", return_value={"resultado": "existente"}) as existente,
		):
			for tipo in ("13", "36"):
				with self.subTest(tipo=tipo):
					texto = fse_con_importes(tipo_documento=tipo)
					self.assertEqual(
						servicio.ingestar_dte_compra("Empresa A", texto)["resultado"], "existente"
					)
			# La empresa coincide con el receptor del JSON, pero el emisor pertenece a otra empresa.
			ajeno = fse_con_importes(
				emisor_nit=NIT_EMPRESA_B, tipo_documento="36", num_documento=NIT_EMPRESA_A
			)
			with self.assertRaisesRegex(frappe.ValidationError, "emisor.*no corresponde"):
				servicio.ingestar_dte_compra("Empresa A", ajeno)
			propio = fse_con_importes(tipo_documento="36", num_documento=NIT_EMPRESA_A)
			with self.assertRaisesRegex(
				frappe.ValidationError, "El proveedor del DTE 14 no puede ser la propia empresa emisora"
			):
				servicio.ingestar_dte_compra("Empresa A", propio)
			self.assertEqual(existente.call_count, 2)


class TestIngestaFseV2(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls.fx.limpiar)
		cls.fx.preparar()
		cls.empresa_a = cls.fx.empresa("A", NIT_EMPRESA_A).name
		cls.empresa_b = cls.fx.empresa("B", NIT_EMPRESA_B).name
		cls.contador = cls.fx.usuario("contador", cls.empresa_a, "Accounts User")
		cls.compras = cls.fx.usuario("compras", cls.empresa_a, "Purchase User")

	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		borrar_dte(self.fx.nombres_de_empresas())

	def test_borrador_guarda_compras_excluidas_sin_bases_de_iva(self):
		original = fse_con_importes()
		name = ingestar_dte_compra(self.empresa_a, original)["name"]
		doc = frappe.get_doc(servicio.DOCTYPE, name)
		self.assertEqual((doc.tipo_dte, doc.version, doc.estado), ("14", 2, "Borrador"))
		self.assertEqual((doc.emisor_nit, doc.emisor_tipo_documento), ("00000000-1", "13"))
		self.assertEqual(doc.emisor_nombre, "PROVEEDOR EXCLUIDO DE PRUEBA")
		self.assertFalse(doc.emisor_nrc)
		self.assertEqual((doc.receptor_nit, doc.receptor_nrc), (NIT_EMPRESA_A, "200002"))
		self.assertEqual((doc.dte_original, doc.dte_sha256), (original, hash_contenido(original)))
		self.assertFalse(doc.advertencias or doc.tributos or doc.documentos_relacionados)
		for campo, esperado in (
			("total_compra", "100.24"),
			("total_descuentos", "1.24"),
			("sub_total", "99.11"),
			("monto_total_operacion", "99.11"),
			("retencion_renta", "9.91"),
			("total_pagar", "89.20"),
			("total_gravada", "0"),
			("total_exenta", "0"),
			("total_no_suj", "0"),
			("iva", "0"),
		):
			self.assertEqual(D(str(doc.get(campo))), D(esperado), campo)
		self.assertEqual(D(str(doc.items[0].compra)), D("100.24"))

	def test_crea_borrador_con_advertencia_si_total_descu_no_cuadra(self):
		datos = _doc()
		datos["resumen"]["totalDescu"] = D("1.26")
		resultado = ingestar_dte_compra(self.empresa_a, a_json(datos))
		self.assertEqual(resultado["resultado"], "creado")
		doc = frappe.get_doc(servicio.DOCTYPE, resultado["name"])
		self.assertEqual(doc.estado, "Borrador")
		self.assertEqual(D(str(doc.total_descuentos)), D("1.26"))
		self.assertEqual(
			doc.advertencias, "resumen.totalDescu (1.26) no cuadra con el importe esperado (1.24)"
		)

	def test_idempotencia_conflicto_y_aislamiento(self):
		original = fse_con_importes()
		primero = ingestar_dte_compra(self.empresa_a, original)
		reintento = ingestar_dte_compra(self.empresa_a, original)
		self.assertEqual((reintento["resultado"], reintento["name"]), ("existente", primero["name"]))
		for conflicto in (fse_con_importes(renta="9.92"), construir_ccf()):
			with self.assertRaises(frappe.DuplicateEntryError):
				ingestar_dte_compra(self.empresa_a, conflicto)
		otro = ingestar_dte_compra(self.empresa_b, fse_con_importes(emisor_nit=NIT_EMPRESA_B))
		self.assertNotEqual(primero["name"], otro["name"])
		self.assertEqual(frappe.db.get_value(servicio.DOCTYPE, primero["name"], "dte_original"), original)

	def test_permisos_y_nit_del_emisor(self):
		frappe.set_user(self.contador)
		ajeno = fse_con_importes(emisor_nit=NIT_EMPRESA_B, tipo_documento="36", num_documento=NIT_EMPRESA_A)
		with self.assertRaisesRegex(frappe.ValidationError, "emisor.*no corresponde"):
			ingestar_dte_compra(self.empresa_a, ajeno)
		with self.assertRaises(frappe.PermissionError):
			ingestar_dte_compra(self.empresa_b, ajeno)
		self.assertEqual(ingestar_dte_compra(self.empresa_a, fse_con_importes())["resultado"], "creado")
		frappe.set_user(self.compras)
		with self.assertRaises(frappe.PermissionError):
			ingestar_dte_compra(self.empresa_a, fse_con_importes(2))
