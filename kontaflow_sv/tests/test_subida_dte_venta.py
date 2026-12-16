"""Pruebas unitarias puras (sin MariaDB) del lote de subida de DTE de venta (KF-13.1a)."""

from __future__ import annotations

import base64
import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe

from kontaflow_sv.ingesta import lote
from kontaflow_sv.ingesta.dte_compra import DTEInvalido


def _a_b64(contenido: str | bytes) -> str:
	datos = contenido.encode("utf-8") if isinstance(contenido, str) else contenido
	return base64.b64encode(datos).decode("ascii")


def _frappe_falso(*, message_log: list | None = None):
	def _throw(msg, exc=frappe.ValidationError, title=None):
		if isinstance(local.message_log, list):
			local.message_log.append(json.dumps({"message": str(msg), "title": title}))
		raise exc(str(msg))

	local = SimpleNamespace(message_log=[] if message_log is None else message_log)
	db = SimpleNamespace(
		commit=MagicMock(),
		rollback=MagicMock(),
		get_value=MagicMock(),
	)
	return SimpleNamespace(
		ValidationError=frappe.ValidationError,
		DuplicateEntryError=frappe.DuplicateEntryError,
		PermissionError=frappe.PermissionError,
		local=local,
		db=db,
		throw=_throw,
		has_permission=MagicMock(return_value=True),
		log_error=MagicMock(),
		get_traceback=MagicMock(return_value="Traceback simulado"),
	)


class TestLoteDTEVentaUnitaria(unittest.TestCase):
	"""Verifica que ``ingestar_lote_dte_venta`` delega en ventas, conserva orden y transacciones."""

	def test_llama_a_ingesta_de_ventas_y_consulta_doctype_de_ventas(self):
		"""Mutación: dejar ``DOCTYPE`` o ``ingestar_dte_compra`` fijos en ``ingestar_lote_dte_venta`` hace fallar esta prueba."""
		ff = _frappe_falso()
		archivos = [{"nombre": "v1.json", "contenido_base64": _a_b64('{"venta": 1}')}]

		def get_value_simulado(doctype, name, fieldname=None, as_dict=False):
			if doctype == lote.DOCTYPE_VENTA and name == "EMP-V1":
				return {
					"name": "EMP-V1",
					"codigo_generacion": "UUID-V1",
					"tipo_dte": "01",
					"fecha_emision": "2026-09-04",
					"periodo": "EMP-2026-09",
					"fuera_de_periodo": 0,
					"advertencias": None,
				}
			if doctype == lote.DOCTYPE_PERIODO and name == "EMP-2026-09":
				return "Septiembre 2026"
			return None

		ff.db.get_value.side_effect = get_value_simulado

		with (
			patch.object(lote, "frappe", ff),
			patch.object(lote, "_tiene_acceso", return_value=True),
			patch.object(
				lote,
				"ingestar_dte_venta",
				return_value={"resultado": "creado", "name": "EMP-V1", "codigo_generacion": "UUID-V1"},
			) as mock_venta,
			patch.object(lote, "ingestar_dte_compra") as mock_compra,
		):
			salida = lote.ingestar_lote_dte_venta("Empresa Prueba", archivos)

		ff.has_permission.assert_called_once_with("KontaFlow DTE Venta", "create", throw=True)
		mock_venta.assert_called_once_with("Empresa Prueba", b'{"venta": 1}')
		mock_compra.assert_not_called()
		self.assertEqual(salida[0]["resultado"], "creado")
		self.assertEqual(salida[0]["dte"], "EMP-V1")
		self.assertEqual(salida[0]["tipo_dte"], "01")
		self.assertEqual(salida[0]["periodo_titulo"], "Septiembre 2026")

	def test_conserva_orden_y_commit_o_rollback_por_archivo(self):
		"""Mutación: hacer ``commit`` en un rechazo, omitir ``rollback`` o desordenar resultados hace fallar esta prueba."""
		ff = _frappe_falso()
		ff.db.get_value.return_value = {}
		eventos: list[str] = []
		ff.db.commit.side_effect = lambda: eventos.append("commit")
		ff.db.rollback.side_effect = lambda: eventos.append("rollback")

		archivos = [
			{"nombre": "z_ok1.json", "contenido_base64": _a_b64("ok1")},
			{"nombre": "a_fallo.json", "contenido_base64": _a_b64("fallo")},
			{"nombre": "m_excel.xlsx", "contenido_base64": _a_b64("xlsx")},
			{"nombre": "b_ok2.json", "contenido_base64": _a_b64("ok2")},
		]

		def ingesta_simulada(_company, crudo):
			etiqueta = crudo.decode("ascii")
			eventos.append(f"ingesta:{etiqueta}")
			if etiqueta == "fallo":
				raise DTEInvalido("Rechazado")
			return {"resultado": "creado", "name": f"EMP-{etiqueta}", "codigo_generacion": etiqueta}

		with (
			patch.object(lote, "frappe", ff),
			patch.object(lote, "_tiene_acceso", return_value=True),
			patch.object(lote, "ingestar_dte_venta", side_effect=ingesta_simulada),
		):
			salida = lote.ingestar_lote_dte_venta("Empresa Prueba", archivos)

		self.assertEqual(
			[r["nombre"] for r in salida],
			["z_ok1.json", "a_fallo.json", "m_excel.xlsx", "b_ok2.json"],
		)
		self.assertEqual(
			eventos,
			[
				"ingesta:ok1",
				"commit",
				"ingesta:fallo",
				"rollback",
				"ingesta:ok2",
				"commit",
			],
		)


if __name__ == "__main__":
	unittest.main()
