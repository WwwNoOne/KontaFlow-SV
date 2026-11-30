"""Pruebas unitarias de presentación del formulario KontaFlow DTE Compra."""

import json
from pathlib import Path

from frappe.tests import UnitTestCase

DOCTYPES_DIR = Path(__file__).resolve().parents[1] / "kontaflow_sv" / "doctype"
DTE_COMPRA_JSON = DOCTYPES_DIR / "kontaflow_dte_compra" / "kontaflow_dte_compra.json"
DTE_COMPRA_ITEM_JSON = DOCTYPES_DIR / "kontaflow_dte_compra_item" / "kontaflow_dte_compra_item.json"


def _campos_por_nombre(ruta: Path) -> dict[str, dict]:
	data = json.loads(ruta.read_text(encoding="utf-8"))
	return {campo["fieldname"]: campo for campo in data["fields"]}


class TestFormularioDteCompra(UnitTestCase):
	def test_etiquetas_de_proveedor_y_empresa(self):
		campos = _campos_por_nombre(DTE_COMPRA_JSON)

		etiquetas_esperadas = {
			"sb_emisor": "Proveedor y empresa",
			"emisor_nit": "NIT o DUI del proveedor",
			"emisor_nrc": "NRC del proveedor",
			"emisor_nombre": "Nombre del proveedor",
			"receptor_nit": "NIT de la empresa",
			"receptor_nrc": "NRC de la empresa",
			"receptor_nombre": "Nombre de la empresa según el DTE",
		}
		for nombre, etiqueta in etiquetas_esperadas.items():
			with self.subTest(fieldname=nombre):
				self.assertEqual(campos[nombre]["label"], etiqueta)

		self.assertEqual(
			campos["sb_emisor"]["description"],
			"El proveedor y la empresa se muestran igual en todos los tipos. "
			"En la factura de sujeto excluido (14) la empresa es quien emite el DTE "
			"y el proveedor es su receptor.",
		)
		self.assertEqual(
			campos["emisor_tipo_documento"]["label"],
			"Tipo de documento del proveedor (CAT-022)",
		)

		for nombre, campo in campos.items():
			if nombre.startswith(("emisor_", "receptor_")):
				etiqueta = campo["label"].casefold()
				with self.subTest(fieldname=nombre):
					self.assertNotIn("emisor", etiqueta)
					self.assertNotIn("receptor", etiqueta)

	def test_depends_on_en_items_segun_tipo_dte(self):
		campos = _campos_por_nombre(DTE_COMPRA_ITEM_JSON)

		self.assertEqual(campos["compra"].get("depends_on"), 'eval:parent.tipo_dte=="14"')
		self.assertFalse(campos["compra"].get("in_list_view"))
		self.assertEqual(campos["venta_gravada"].get("in_list_view"), 1)

		campos_no_14 = (
			"venta_no_suj",
			"venta_exenta",
			"venta_gravada",
			"no_gravado",
			"iva",
			"iva_percibido",
			"iva_retenido",
			"tributos",
		)
		for nombre in campos_no_14:
			with self.subTest(fieldname=nombre):
				self.assertEqual(campos[nombre].get("depends_on"), 'eval:parent.tipo_dte!="14"')
