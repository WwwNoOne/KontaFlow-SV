"""Pruebas unitarias puras de la parte 1 de ventas: bandeja, interfaz y verificación de período (KF-13.1b)."""

from __future__ import annotations

import json
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

import frappe

from kontaflow_sv.bandeja import servicio as bandeja_servicio
from kontaflow_sv.periodo.reglas import (
	ESTADO_CERRADO,
	ESTADO_DECLARADO,
	evaluar_verificacion_periodo,
)

RAIZ_APP = Path(__file__).resolve().parent.parent
JSON_DTE_VENTA = RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_dte_venta" / "kontaflow_dte_venta.json"
JS_DTE_VENTA = RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_dte_venta" / "kontaflow_dte_venta.js"
JS_DTE_COMPRA = RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_dte_compra" / "kontaflow_dte_compra.js"
JS_PARTIDA_COMPARTIDA = RAIZ_APP / "public" / "js" / "partida_propuesta.js"


class TestBandejaServicioDoctype(unittest.TestCase):
	def test_rechaza_doctype_no_admitido(self):
		"""Mutación que detecta: aceptar cualquier DocType arbitrario en ``bandeja/servicio.py``."""

		def _lanzar(msg: str, exc=None, **_kwargs):
			raise (exc or frappe.ValidationError)(msg)

		with (
			patch.object(frappe, "throw", side_effect=_lanzar),
			patch.object(bandeja_servicio, "_", side_effect=lambda texto: texto),
		):
			for funcion, args in (
				(bandeja_servicio.cambiar_estado_dte, ("DTE-1", "En revisión", "")),
				(bandeja_servicio.mover_dte_de_periodo, ("DTE-1", "PER-1", "Motivo")),
				(bandeja_servicio.periodos_destino_dte, ("DTE-1",)),
				(bandeja_servicio.obtener_dte_original, ("DTE-1",)),
			):
				with self.subTest(funcion=funcion.__name__):
					with self.assertRaises(frappe.ValidationError):
						funcion(*args, doctype="Sales Invoice")


class TestVerificacionPeriodoVentas(unittest.TestCase):
	def test_sin_ventas_no_agrega_bloqueos_ni_avisos_de_venta(self):
		"""Mutación que detecta: bloquear un período sin ventas por tener 0 DTE de venta."""
		bloqueos, avisos = evaluar_verificacion_periodo(
			ESTADO_DECLARADO,
			cantidad_dte_libro=1,
		)
		self.assertEqual(bloqueos, [])
		self.assertEqual(avisos, [])

	def test_ventas_pendientes_bloquean_declarar_y_cerrar(self):
		"""Mutación que detecta: ignorar ventas en Recibido, En revisión o Aprobado al verificar el período."""
		for estado in (ESTADO_DECLARADO, ESTADO_CERRADO):
			with self.subTest(estado=estado):
				bloqueos, _avisos = evaluar_verificacion_periodo(
					estado,
					cantidad_dte_libro=1,
					ventas_recibidos=1,
					ventas_en_revision=1,
					ventas_aprobados=1,
				)
				self.assertEqual(len(bloqueos), 1)
				self.assertIn("DTE de venta sin contabilizar", bloqueos[0])
				self.assertIn("1 recibido", bloqueos[0])
				self.assertIn("1 en revisión", bloqueos[0])
				self.assertIn("1 aprobado", bloqueos[0])

	def test_ventas_contabilizadas_sin_factura_bloquean_y_fuera_periodo_es_aviso(self):
		"""Mutación que detecta: no bloquear ventas contabilizadas sin factura o convertir avisos en bloqueos."""
		bloqueos, avisos = evaluar_verificacion_periodo(
			ESTADO_DECLARADO,
			cantidad_dte_libro=1,
			ventas_contabilizados_sin_factura_valida=2,
			ventas_fuera_de_periodo=1,
			ventas_descartados=1,
		)
		self.assertEqual(len(bloqueos), 1)
		self.assertIn("factura de venta validada", bloqueos[0])
		self.assertIn("1 DTE de venta fuera de período", avisos)
		self.assertIn("1 DTE de venta descartado", avisos)


class TestInterfazVentaEstructura(unittest.TestCase):
	def test_dte_venta_json_tiene_campo_partida_propuesta_y_fecha_valida(self):
		"""Mutación que detecta: omitir ``partida_propuesta_html`` en ``KontaFlow DTE Venta`` o dejar fecha futura."""
		data = json.loads(JSON_DTE_VENTA.read_text(encoding="utf-8"))
		campos = {c["fieldname"]: c for c in data["fields"]}
		self.assertIn("sb_partida_propuesta", campos)
		self.assertEqual(campos["sb_partida_propuesta"]["fieldtype"], "Section Break")
		self.assertIn("partida_propuesta_html", campos)
		self.assertEqual(campos["partida_propuesta_html"]["fieldtype"], "HTML")
		self.assertIn("partida_propuesta_html", data["field_order"])
		modificado = datetime.strptime(data["modified"], "%Y-%m-%d %H:%M:%S.%f").date()
		self.assertLessEqual(modificado, date.today())

	def test_js_compartido_y_formulario_venta_tienen_acciones_y_apis(self):
		"""Mutación que detecta: no usar ``partida_propuesta.js`` desde ambos formularios u omitir acciones de bandeja en ventas."""
		js_compartido = JS_PARTIDA_COMPARTIDA.read_text(encoding="utf-8")
		js_compra = JS_DTE_COMPRA.read_text(encoding="utf-8")
		js_venta = JS_DTE_VENTA.read_text(encoding="utf-8")

		self.assertIn("kontaflow.partida_propuesta", js_compartido)
		self.assertIn("/assets/kontaflow_sv/js/partida_propuesta.js", js_compra)
		self.assertIn("/assets/kontaflow_sv/js/partida_propuesta.js", js_venta)
		self.assertIn("kontaflow_sv.api.vista_previa_partida_compra", js_compra)
		self.assertIn("kontaflow_sv.api.vista_previa_partida_venta", js_venta)

		for metodo in (
			"kontaflow_sv.api.cambiar_estado_dte_venta",
			"kontaflow_sv.api.mover_dte_venta_de_periodo",
			"kontaflow_sv.api.periodos_destino_dte_venta",
			"kontaflow_sv.api.descargar_dte_venta_original",
		):
			with self.subTest(metodo=metodo):
				self.assertIn(metodo, js_venta)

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
				self.assertIn(etiqueta, js_venta)


if __name__ == "__main__":
	unittest.main()
