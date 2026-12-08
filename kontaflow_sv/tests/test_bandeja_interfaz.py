"""Pruebas unitarias de estructura de la interfaz de la bandeja de compras (KF-27.2)."""

from __future__ import annotations

import json
import unittest
from datetime import date, datetime
from pathlib import Path

from kontaflow_sv.tests.glosario_es_sv import leer_csv_traducciones

RAIZ_APP = Path(__file__).resolve().parent.parent
JSON_DTE_COMPRA = RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_dte_compra" / "kontaflow_dte_compra.json"
JSON_DTE_ITEM = (
	RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_dte_compra_item" / "kontaflow_dte_compra_item.json"
)
JSON_PERIODO = RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_periodo" / "kontaflow_periodo.json"
JS_LISTA = RAIZ_APP / "public" / "js" / "kontaflow_dte_compra_list.js"
JS_FORMULARIO = RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_dte_compra" / "kontaflow_dte_compra.js"

COLORES_VALIDOS_FRAPPE: frozenset[str] = frozenset(
	{
		"green",
		"cyan",
		"blue",
		"orange",
		"yellow",
		"gray",
		"grey",
		"red",
		"pink",
		"darkgrey",
		"purple",
		"light-blue",
		"amber",
		"violet",
	}
)


def _cargar_json(ruta: Path) -> dict:
	with ruta.open(encoding="utf-8") as archivo:
		data = json.load(archivo)
	assert isinstance(data, dict)
	return data


def _campos_por_nombre(doctype_json: dict) -> dict[str, dict]:
	return {campo["fieldname"]: campo for campo in doctype_json.get("fields", [])}


def _fecha_modified(doctype_json: dict) -> date:
	texto = str(doctype_json.get("modified") or "").strip()
	for formato in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
		try:
			return datetime.strptime(texto, formato).date()
		except ValueError:
			continue
	raise AssertionError(f"Formato de fecha modified no reconocido: {texto!r}")


class TestBandejaInterfazEstructura(unittest.TestCase):
	def test_item_dte_compra_usa_currency_en_importes_y_conserva_cantidad_float(self):
		"""Mutación que detecta: dejar algún importe del ítem en Float o cambiar cantidad a Currency."""
		data = _cargar_json(JSON_DTE_ITEM)
		campos = _campos_por_nombre(data)

		importes_currency = (
			"precio_uni",
			"monto_descu",
			"venta_no_suj",
			"venta_exenta",
			"venta_gravada",
			"no_gravado",
		)
		for nombre in importes_currency:
			with self.subTest(campo=nombre):
				self.assertEqual(campos[nombre]["fieldtype"], "Currency")
				self.assertEqual(campos[nombre]["precision"], "8")

		self.assertEqual(campos["cantidad"]["fieldtype"], "Float")
		self.assertEqual(campos["cantidad"]["precision"], "8")
		self.assertLessEqual(_fecha_modified(data), date.today())

	def test_periodo_muestra_titulo_en_enlaces(self):
		"""Mutación que detecta: omitir show_title_field_in_link en KontaFlow Periodo."""
		data = _cargar_json(JSON_PERIODO)
		self.assertEqual(data.get("title_field"), "titulo")
		self.assertEqual(data.get("show_title_field_in_link"), 1)
		self.assertLessEqual(_fecha_modified(data), date.today())

	def test_dte_compra_tiene_filtros_columnas_y_bitacora_solo_lectura(self):
		"""Mutación que detecta: quitar filtros estándar, columnas de la bandeja o solo lectura de bitácora."""
		data = _cargar_json(JSON_DTE_COMPRA)
		campos = _campos_por_nombre(data)

		for filtro in ("periodo", "estado", "tipo_dte"):
			with self.subTest(filtro=filtro):
				self.assertEqual(campos[filtro].get("in_standard_filter"), 1)

		for columna in ("fecha_emision", "tipo_dte", "periodo", "monto_total_operacion", "advertencias"):
			with self.subTest(columna=columna):
				self.assertEqual(campos[columna].get("in_list_view"), 1)

		self.assertNotEqual(campos["estado"].get("in_list_view"), 1)
		self.assertEqual(campos["sb_bitacora"]["fieldtype"], "Section Break")
		self.assertEqual(campos["bitacora"]["fieldtype"], "Table")
		self.assertEqual(campos["bitacora"].get("read_only"), 1)
		self.assertLessEqual(_fecha_modified(data), date.today())

	def test_traducciones_doctypes_presentes_en_csv(self):
		"""Mutación que detecta: eliminar la traducción visible de los DocTypes en es-SV.csv."""
		mapa = dict(leer_csv_traducciones())
		self.assertEqual(mapa.get("KontaFlow DTE Compra"), "DTE de compra")
		self.assertEqual(mapa.get("KontaFlow Periodo"), "Período contable")

	def test_js_lista_bandeja_titulo_indicadores_marcas_y_estado_vacio(self):
		"""Mutación que detecta: perder título, indicadores de estado, marcas o estado vacío en la lista."""
		script = JS_LISTA.read_text(encoding="utf-8")

		self.assertIn('__("Bandeja de compras")', script)
		self.assertIn("get_indicator(doc)", script)

		estados_y_colores = {
			"Recibido": "gray",
			"En revisión": "blue",
			"Aprobado": "cyan",
			"Contabilizado": "green",
			"Descartado": "darkgrey",
		}
		for estado, color in estados_y_colores.items():
			with self.subTest(estado=estado):
				self.assertIn(color, COLORES_VALIDOS_FRAPPE)
				self.assertIn(estado, script)
				self.assertIn(f'"{color}"', script)

		for campo in (
			"estado",
			"periodo",
			"fuera_de_periodo",
			"advertencias",
			"tipo_dte",
			"fecha_emision",
			"emisor_nombre",
			"monto_total_operacion",
		):
			self.assertIn(f'"{campo}"', script)

		self.assertIn('__("Fuera de período")', script)
		self.assertIn('__("Con advertencias")', script)
		self.assertIn("frappe.utils.escape_html", script)
		self.assertIn('__("Subir DTE")', script)
		self.assertIn('__("Aún no hay DTE de compra")', script)

	def test_js_formulario_dte_acciones_apis_escapado_y_solo_lectura(self):
		"""Mutación que detecta: cambiar rutas de API, omitir botones, escapado o aviso de período cerrado."""
		script = JS_FORMULARIO.read_text(encoding="utf-8")

		for metodo in (
			"kontaflow_sv.api.cambiar_estado_dte",
			"kontaflow_sv.api.mover_dte_de_periodo",
			"kontaflow_sv.api.periodos_destino_dte",
			"kontaflow_sv.api.descargar_dte_original",
		):
			with self.subTest(metodo=metodo):
				self.assertIn(metodo, script)

		for etiqueta in (
			'__("Pasar a revisión")',
			'__("Volver a recibido")',
			'__("Descartar")',
			'__("Restaurar")',
			'__("Mover de período")',
			'__("Ver original")',
			'__("Descargar JSON")',
		):
			with self.subTest(etiqueta=etiqueta):
				self.assertIn(etiqueta, script)

		for rol in ("Accounts Manager", "System Manager", "Accounts User"):
			self.assertIn(f'"{rol}"', script)

		self.assertIn("El período {0} está cerrado: el DTE es de solo lectura.", script)
		self.assertIn("El período {0} está declarado: el DTE es de solo lectura.", script)
		self.assertIn("JSON.stringify", script)
		self.assertIn("<pre", script)
		self.assertIn("frappe.utils.escape_html", script)
		self.assertIn('frm.set_df_property("bitacora", "read_only", 1)', script)
		self.assertIn("frm.reload_doc()", script)


if __name__ == "__main__":
	unittest.main()
