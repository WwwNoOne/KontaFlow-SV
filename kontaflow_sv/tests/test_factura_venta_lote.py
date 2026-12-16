"""Pruebas unitarias puras (sin MariaDB) para aprobación en lote de DTE de venta (KF-13.1b parte 2)."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe

from kontaflow_sv import util_lote
from kontaflow_sv.bandeja.reglas import (
	ESTADO_APROBADO,
	ESTADO_CONTABILIZADO,
	ESTADO_DESCARTADO,
	ESTADO_EN_REVISION,
	ESTADO_RECIBIDO,
)
from kontaflow_sv.factura_venta import lote as modulo_lote
from kontaflow_sv.factura_venta.reglas import (
	MENSAJE_LOTE_APROBADO_SIN_BORRADOR_VENTA,
	MENSAJE_LOTE_CON_ADVERTENCIAS,
	MENSAJE_LOTE_DESCARTADO,
	MENSAJE_LOTE_ERROR_INESPERADO,
	MENSAJE_LOTE_YA_CONTABILIZADO,
	RESULTADO_CONTABILIZADO,
	RESULTADO_ERROR,
	RESULTADO_OMITIDO,
	RESULTADO_RECHAZADO,
	motivo_no_elegible_venta,
)
from kontaflow_sv.partida.reglas import ESTADO_CUADRADA, ESTADO_DESCUADRADA, ESTADO_INCOMPLETA
from kontaflow_sv.partida.venta import MENSAJE_NO_GRAVADO, MENSAJE_SIN_CLIENTE


def _partida_ok() -> dict:
	return {
		"estado": ESTADO_CUADRADA,
		"problemas": [],
		"avisos": [],
	}


def _frappe_falso(*, roles: list[str] | None = None, user: str = "contador@example.com"):
	def _throw(msg, exc=frappe.ValidationError, title=None):
		if isinstance(local.message_log, list):
			local.message_log.append(json.dumps({"message": str(msg), "title": title}))
		raise exc(str(msg))

	local = SimpleNamespace(message_log=[])
	db = SimpleNamespace(
		commit=MagicMock(),
		rollback=MagicMock(),
		get_value=MagicMock(),
	)
	return SimpleNamespace(
		ValidationError=frappe.ValidationError,
		PermissionError=frappe.PermissionError,
		QueryDeadlockError=frappe.QueryDeadlockError,
		local=local,
		db=db,
		session=SimpleNamespace(user=user),
		get_roles=MagicMock(return_value=["Accounts User"] if roles is None else roles),
		has_permission=MagicMock(return_value=True),
		get_doc=MagicMock(),
		throw=_throw,
		log_error=MagicMock(),
		get_traceback=MagicMock(return_value="Traceback simulado"),
	)


class TestMotivoNoElegibleVenta(unittest.TestCase):
	def test_recibido_en_revision_y_aprobado_con_borrador_son_elegibles(self):
		"""Mutación que detecta: rechazar Recibido, En revisión o Aprobado con borrador en lote de ventas."""
		self.assertIsNone(
			motivo_no_elegible_venta(
				estado=ESTADO_RECIBIDO,
				periodo="EMP-2026-10",
				estado_periodo="Abierto",
				titulo_periodo="Octubre 2026",
				advertencias="",
				partida=_partida_ok(),
			)
		)
		self.assertIsNone(
			motivo_no_elegible_venta(
				estado=ESTADO_EN_REVISION,
				periodo="EMP-2026-10",
				estado_periodo="En revisión",
				titulo_periodo="Octubre 2026",
				advertencias=None,
				partida=_partida_ok(),
			)
		)
		self.assertIsNone(
			motivo_no_elegible_venta(
				estado=ESTADO_APROBADO,
				factura_venta="ACC-SINV-2026-00001",
				factura_docstatus=0,
				periodo="EMP-2026-10",
				estado_periodo="Abierto",
				titulo_periodo="Octubre 2026",
				advertencias="",
				partida=_partida_ok(),
			)
		)

	def test_contabilizado_descartado_y_aprobado_sin_borrador_no_son_elegibles(self):
		"""Mutación que detecta: aceptar Contabilizado, Descartado o Aprobado sin borrador en el lote de ventas."""
		self.assertEqual(
			motivo_no_elegible_venta(estado=ESTADO_CONTABILIZADO, partida=_partida_ok()),
			MENSAJE_LOTE_YA_CONTABILIZADO,
		)
		self.assertEqual(
			motivo_no_elegible_venta(estado=ESTADO_DESCARTADO, partida=_partida_ok()),
			MENSAJE_LOTE_DESCARTADO,
		)
		for factura, docstatus in ((None, None), ("ACC-SINV-1", None), ("ACC-SINV-1", 1), ("ACC-SINV-1", 2)):
			with self.subTest(factura=factura, docstatus=docstatus):
				self.assertEqual(
					motivo_no_elegible_venta(
						estado=ESTADO_APROBADO,
						factura_venta=factura,
						factura_docstatus=docstatus,
						partida=_partida_ok(),
					),
					MENSAJE_LOTE_APROBADO_SIN_BORRADOR_VENTA,
				)

	def test_motivo_no_elegible_periodo_no_editable(self):
		"""Mutación que detecta: omitir el filtro de período no editable en ``motivo_no_elegible_venta``."""
		motivo_per = motivo_no_elegible_venta(
			estado=ESTADO_RECIBIDO,
			periodo="EMP-2026-09",
			estado_periodo="Declarado",
			titulo_periodo="Septiembre 2026",
			partida=_partida_ok(),
		)
		self.assertIn("«Declarado»", motivo_per)

	def test_motivo_no_elegible_con_advertencias(self):
		"""Mutación que detecta: omitir el filtro de advertencias del DTE en ``motivo_no_elegible_venta``."""
		self.assertEqual(
			motivo_no_elegible_venta(
				estado=ESTADO_RECIBIDO,
				advertencias="IVA distinto al 13 %",
				partida=_partida_ok(),
			),
			MENSAJE_LOTE_CON_ADVERTENCIAS,
		)

	def test_motivo_no_elegible_partida_descuadrada(self):
		"""Mutación que detecta: aceptar una partida en estado ``descuadrada`` en el lote de ventas."""
		self.assertEqual(
			motivo_no_elegible_venta(
				estado=ESTADO_RECIBIDO,
				partida={"estado": ESTADO_DESCUADRADA, "problemas": ["Descuadre"], "avisos": []},
			),
			"Descuadre",
		)

	def test_motivo_no_elegible_partida_incompleta(self):
		"""Mutación que detecta: aceptar una partida en estado ``incompleta`` en el lote de ventas."""
		self.assertEqual(
			motivo_no_elegible_venta(
				estado=ESTADO_RECIBIDO,
				partida={"estado": ESTADO_INCOMPLETA, "problemas": ["Falta cuenta"], "avisos": []},
			),
			"Falta cuenta",
		)

	def test_motivo_no_elegible_partida_sin_cliente(self):
		"""Mutación que detecta: aceptar en lote una partida con aviso de cliente faltante."""
		self.assertEqual(
			motivo_no_elegible_venta(
				estado=ESTADO_RECIBIDO,
				partida={"estado": ESTADO_CUADRADA, "problemas": [], "avisos": [MENSAJE_SIN_CLIENTE]},
			),
			MENSAJE_SIN_CLIENTE,
		)

	def test_motivo_no_elegible_partida_con_no_gravado(self):
		"""Mutación que detecta: aceptar en lote una partida con aviso de montos no gravados."""
		self.assertEqual(
			motivo_no_elegible_venta(
				estado=ESTADO_RECIBIDO,
				partida={"estado": ESTADO_CUADRADA, "problemas": [], "avisos": [MENSAJE_NO_GRAVADO]},
			),
			MENSAJE_NO_GRAVADO,
		)


class TestAprobarLoteVentaUnit(unittest.TestCase):
	def test_lote_mixto_aisla_transacciones_y_limpia_message_log(self):
		"""Mutación que detecta: no aislar transacciones por DTE, no limpiar ``message_log`` o perder resultados."""
		falso = _frappe_falso()
		cabeceras = {
			"DTE-OK": {
				"name": "DTE-OK",
				"company": "EMP",
				"numero_control": "DTE-01-1",
				"receptor_nombre": "Cliente Uno",
				"cliente": "CLI-1",
			},
			"DTE-OMIT": {
				"name": "DTE-OMIT",
				"company": "EMP",
				"numero_control": "DTE-01-2",
				"receptor_nombre": "Cliente Dos",
				"cliente": "CLI-2",
			},
			"DTE-RECH": {
				"name": "DTE-RECH",
				"company": "EMP",
				"numero_control": "DTE-01-3",
				"receptor_nombre": "Cliente Tres",
				"cliente": "CLI-3",
			},
			"DTE-ERR": {
				"name": "DTE-ERR",
				"company": "EMP",
				"numero_control": "DTE-01-4",
				"receptor_nombre": "Cliente Cuatro",
				"cliente": "CLI-4",
			},
		}
		docs = {
			"DTE-OK": SimpleNamespace(
				name="DTE-OK",
				estado=ESTADO_RECIBIDO,
				factura_venta=None,
				periodo=None,
				advertencias="",
				numero_control="DTE-01-1",
				receptor_nombre="Cliente Uno",
				cliente="CLI-1",
			),
			"DTE-OMIT": SimpleNamespace(
				name="DTE-OMIT",
				estado=ESTADO_DESCARTADO,
				factura_venta=None,
				periodo=None,
				advertencias="",
				numero_control="DTE-01-2",
				receptor_nombre="Cliente Dos",
				cliente="CLI-2",
			),
			"DTE-RECH": SimpleNamespace(
				name="DTE-RECH",
				estado=ESTADO_RECIBIDO,
				factura_venta=None,
				periodo=None,
				advertencias="",
				numero_control="DTE-01-3",
				receptor_nombre="Cliente Tres",
				cliente="CLI-3",
			),
			"DTE-ERR": SimpleNamespace(
				name="DTE-ERR",
				estado=ESTADO_RECIBIDO,
				factura_venta=None,
				periodo=None,
				advertencias="",
				numero_control="DTE-01-4",
				receptor_nombre="Cliente Cuatro",
				cliente="CLI-4",
			),
		}

		factura_ok = MagicMock()

		def _get_doc(doctype, name):
			if doctype == "Sales Invoice":
				return factura_ok
			return docs[name]

		falso.get_doc.side_effect = _get_doc

		def _crear(dte_name):
			if dte_name == "DTE-OK":
				return {"dte": dte_name, "factura": "ACC-SINV-0001", "estado": ESTADO_APROBADO}
			if dte_name == "DTE-RECH":
				falso.throw("<p>Factura alterada</p>", frappe.ValidationError)
			raise RuntimeError("Fallo simulado")

		with (
			patch.object(modulo_lote, "frappe", falso),
			patch.object(modulo_lote, "_", side_effect=lambda t: t),
			patch.object(modulo_lote, "_validar_acceso_tanda_venta", return_value=cabeceras),
			patch.object(modulo_lote, "calcular_partida_dte_venta", return_value=(_partida_ok(), "USD")),
			patch.object(modulo_lote, "crear_factura_venta", side_effect=_crear),
		):
			resultados = modulo_lote.aprobar_lote_dte_venta(["DTE-OK", "DTE-OMIT", "DTE-RECH", "DTE-ERR"])

		por_dte = {r["dte"]: r for r in resultados}
		self.assertEqual(por_dte["DTE-OK"]["resultado"], RESULTADO_CONTABILIZADO)
		self.assertEqual(por_dte["DTE-OK"]["factura"], "ACC-SINV-0001")
		self.assertEqual(por_dte["DTE-OMIT"]["resultado"], RESULTADO_OMITIDO)
		self.assertEqual(por_dte["DTE-OMIT"]["motivo"], MENSAJE_LOTE_DESCARTADO)
		self.assertEqual(por_dte["DTE-RECH"]["resultado"], RESULTADO_RECHAZADO)
		self.assertEqual(por_dte["DTE-RECH"]["motivo"], "Factura alterada")
		self.assertEqual(por_dte["DTE-ERR"]["resultado"], RESULTADO_ERROR)
		self.assertEqual(por_dte["DTE-ERR"]["motivo"], MENSAJE_LOTE_ERROR_INESPERADO)
		self.assertEqual(falso.local.message_log, [])
		self.assertEqual(falso.db.rollback.call_count, 2)
		self.assertEqual(falso.log_error.call_count, 1)

	def test_validar_acceso_tanda_rechaza_doctype_invalido(self):
		"""Mutación que detecta: aceptar cualquier DocType arbitrario en ``util_lote._validar_acceso_tanda_doctype``."""
		falso = _frappe_falso()
		with (
			patch.object(util_lote, "frappe", falso),
			patch.object(util_lote, "_", side_effect=lambda t: t),
		):
			with self.assertRaises(frappe.ValidationError):
				util_lote._validar_acceso_tanda_doctype(["DTE-1"], doctype="Sales Invoice")


if __name__ == "__main__":
	unittest.main()
