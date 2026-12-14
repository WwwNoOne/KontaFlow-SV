"""Pruebas unitarias puras (sin MariaDB) para clasificación en lote de DTE de compra (KF-05-6.2)."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe

from kontaflow_sv import util_lote
from kontaflow_sv.bandeja.reglas import ESTADO_RECIBIDO
from kontaflow_sv.clasificacion import lote as modulo_lote
from kontaflow_sv.clasificacion.reglas import (
	MENSAJE_CLASIFICACION_MANUAL_NO_SUSTITUYE,
	MENSAJE_CLASIFICACION_VACIA_ACCION,
	MENSAJE_SIN_CLASIFICACION_POR_DEFECTO,
	ORIGEN_EMPRESA,
	ORIGEN_MANUAL,
	ORIGEN_SIN_CLASIFICAR,
	RESULTADO_CLASIFICADO,
)
from kontaflow_sv.clasificacion.servicio import ErrorSinClasificacionPorDefecto
from kontaflow_sv.factura_compra.reglas import (
	MENSAJE_LOTE_ERROR_INESPERADO,
	RESULTADO_ERROR,
	RESULTADO_OMITIDO,
	RESULTADO_RECHAZADO,
)

CLASIF_VALIDA = (
	"1 - Gravada",
	"2 - Gasto",
	"2 - Comercio",
	"2 - Gastos de administración sin donación",
)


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
		TimestampMismatchError=frappe.TimestampMismatchError,
		local=local,
		db=db,
		session=SimpleNamespace(user=user),
		get_roles=MagicMock(return_value=["Accounts User"] if roles is None else roles),
		has_permission=MagicMock(return_value=True),
		throw=_throw,
		log_error=MagicMock(),
		get_traceback=MagicMock(return_value="Traceback simulado"),
	)


class TestClasificacionLoteUnit(unittest.TestCase):
	"""Cubre validaciones previas, tope de 10 y manejo de resultados en clasificacion/lote.py."""

	def test_tope_de_10_rechaza_tanda_sin_procesar_en_ambos_lotes(self):
		"""Mutación que detecta: subir o quitar el tope de 10 DTE por llamada."""
		once = [f"DTE-{i}" for i in range(11)]

		ff1 = _frappe_falso()
		with (
			patch.object(modulo_lote, "frappe", ff1),
			patch.object(modulo_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(modulo_lote, "clasificar_dte_compra") as mock_clasif,
		):
			with self.assertRaises(frappe.ValidationError) as ctx1:
				modulo_lote.clasificar_lote_dte_compra(once, *CLASIF_VALIDA)
			self.assertIn("10", str(ctx1.exception))
			mock_clasif.assert_not_called()
			ff1.db.get_value.assert_not_called()

		ff2 = _frappe_falso()
		with (
			patch.object(modulo_lote, "frappe", ff2),
			patch.object(modulo_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(modulo_lote, "aplicar_clasificacion_por_defecto_dte") as mock_aplicar,
		):
			with self.assertRaises(frappe.ValidationError) as ctx2:
				modulo_lote.aplicar_clasificacion_por_defecto_lote(once)
			self.assertIn("10", str(ctx2.exception))
			mock_aplicar.assert_not_called()
			ff2.db.get_value.assert_not_called()

	def test_clasificacion_vacia_o_invalida_rechaza_tanda_antes_de_procesar(self):
		"""Mutación que detecta: procesar la tanda sin validar antes la clasificación."""
		ff = _frappe_falso()
		with (
			patch.object(modulo_lote, "frappe", ff),
			patch.object(modulo_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(modulo_lote, "clasificar_dte_compra") as mock_clasif,
		):
			with self.assertRaises(frappe.ValidationError) as ctx_vacia:
				modulo_lote.clasificar_lote_dte_compra(["DTE-1"], "", "", "", "")
			self.assertIn(MENSAJE_CLASIFICACION_VACIA_ACCION, str(ctx_vacia.exception))
			mock_clasif.assert_not_called()
			ff.db.get_value.assert_not_called()

			with self.assertRaises(frappe.ValidationError) as ctx_inval:
				modulo_lote.clasificar_lote_dte_compra(
					["DTE-1"],
					"1 - Gravada",
					"2 - Gasto",
					"2 - Comercio",
					"5 - Costo artículos producidos/comprados interno",
				)
			self.assertIn("2 - Gasto", str(ctx_inval.exception))
			self.assertIn("1, 2 o 3", str(ctx_inval.exception))
			mock_clasif.assert_not_called()
			ff.db.get_value.assert_not_called()

	def test_aplicar_omite_manual_sin_llamar_al_servicio(self):
		"""Mutación que detecta: no omitir DTE con origen «Manual» antes de bloquear/llamar al servicio."""
		ff = _frappe_falso()
		cab = frappe._dict(
			name="DTE-1",
			company="Emp A",
			numero_control="NC-1",
			emisor_nombre="Prov 1",
			proveedor="Prov 1",
		)
		datos_dte = frappe._dict(
			estado=ESTADO_RECIBIDO,
			periodo="EMP-2026-10",
			clasif_origen=ORIGEN_MANUAL,
			clasif_tipo_operacion=CLASIF_VALIDA[0],
			clasif_clasificacion=CLASIF_VALIDA[1],
			clasif_sector=CLASIF_VALIDA[2],
			clasif_tipo_costo_gasto=CLASIF_VALIDA[3],
		)
		info_periodo = frappe._dict(name="EMP-2026-10", estado="Abierto", titulo="Octubre 2026")

		def _get_value(doctype, name, fieldname=None, **_kw):
			if doctype == "KontaFlow DTE Compra" and name == "DTE-1":
				if isinstance(fieldname, list) and "estado" in fieldname:
					return datos_dte
				return cab
			if doctype == "KontaFlow Periodo" and name == "EMP-2026-10":
				return info_periodo
			return None

		ff.db.get_value.side_effect = _get_value

		with (
			patch.object(modulo_lote, "frappe", ff),
			patch.object(modulo_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(util_lote, "frappe", ff),
			patch.object(util_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(util_lote, "_tiene_acceso", return_value=True),
			patch.object(modulo_lote, "aplicar_clasificacion_por_defecto_dte") as mock_aplicar,
		):
			salida = modulo_lote.aplicar_clasificacion_por_defecto_lote(["DTE-1"])

		self.assertEqual(len(salida), 1)
		self.assertEqual(salida[0]["resultado"], RESULTADO_OMITIDO)
		self.assertEqual(salida[0]["motivo"], MENSAJE_CLASIFICACION_MANUAL_NO_SUSTITUYE)
		self.assertEqual(salida[0]["clasificacion"], "1-2-2-2")
		self.assertEqual(salida[0]["origen"], ORIGEN_MANUAL)
		mock_aplicar.assert_not_called()

	def test_aplicar_sin_predeterminado_devuelve_omitido_con_rollback(self):
		"""Mutación que detecta: reportar como «rechazado» en lugar de «omitido» cuando no hay predeterminado."""
		ff = _frappe_falso()
		cab = frappe._dict(
			name="DTE-1",
			company="Emp A",
			numero_control="NC-1",
			emisor_nombre="Prov 1",
			proveedor="Prov 1",
		)
		datos_dte = frappe._dict(
			estado=ESTADO_RECIBIDO,
			periodo="EMP-2026-10",
			clasif_origen=ORIGEN_SIN_CLASIFICAR,
			clasif_tipo_operacion="",
			clasif_clasificacion="",
			clasif_sector="",
			clasif_tipo_costo_gasto="",
		)
		info_periodo = frappe._dict(name="EMP-2026-10", estado="Abierto", titulo="Octubre 2026")

		def _get_value(doctype, name, fieldname=None, **_kw):
			if doctype == "KontaFlow DTE Compra" and name == "DTE-1":
				if isinstance(fieldname, list) and "estado" in fieldname:
					return datos_dte
				return cab
			if doctype == "KontaFlow Periodo" and name == "EMP-2026-10":
				return info_periodo
			return None

		ff.db.get_value.side_effect = _get_value

		with (
			patch.object(modulo_lote, "frappe", ff),
			patch.object(modulo_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(util_lote, "frappe", ff),
			patch.object(util_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(util_lote, "_tiene_acceso", return_value=True),
			patch.object(
				modulo_lote,
				"aplicar_clasificacion_por_defecto_dte",
				side_effect=ErrorSinClasificacionPorDefecto(MENSAJE_SIN_CLASIFICACION_POR_DEFECTO),
			),
		):
			salida = modulo_lote.aplicar_clasificacion_por_defecto_lote(["DTE-1"])

		self.assertEqual(salida[0]["resultado"], RESULTADO_OMITIDO)
		self.assertEqual(salida[0]["motivo"], MENSAJE_SIN_CLASIFICACION_POR_DEFECTO)
		self.assertEqual(salida[0]["clasificacion"], "")
		self.assertEqual(salida[0]["origen"], ORIGEN_SIN_CLASIFICAR)
		ff.db.rollback.assert_called_once_with()

	def test_conflicto_concurrente_devuelve_rechazado_y_error_inesperado_continua(self):
		"""Mutación que detecta: abortar ante deadlock o error inesperado, o no hacer rollback/log_error."""
		ff = _frappe_falso()
		eventos: list[str] = []
		ff.db.rollback.side_effect = lambda: eventos.append("rollback")
		ff.log_error.side_effect = lambda **_kw: eventos.append("log_error")
		ff.db.commit.side_effect = lambda: eventos.append("commit")

		cab1 = frappe._dict(
			name="DTE-1", company="Emp A", numero_control="NC-1", emisor_nombre="P1", proveedor="P1"
		)
		cab2 = frappe._dict(
			name="DTE-2", company="Emp A", numero_control="NC-2", emisor_nombre="P2", proveedor="P2"
		)
		cab3 = frappe._dict(
			name="DTE-3", company="Emp A", numero_control="NC-3", emisor_nombre="P3", proveedor="P3"
		)
		dte_sin = frappe._dict(
			estado=ESTADO_RECIBIDO,
			periodo="EMP-2026-10",
			clasif_origen=ORIGEN_SIN_CLASIFICAR,
			clasif_tipo_operacion="",
			clasif_clasificacion="",
			clasif_sector="",
			clasif_tipo_costo_gasto="",
		)
		periodo_ok = frappe._dict(name="EMP-2026-10", estado="Abierto", titulo="Octubre 2026")
		cabeceras_por_nombre = {"DTE-1": cab1, "DTE-2": cab2, "DTE-3": cab3}

		def _get_value(doctype, name, fieldname=None, **_kw):
			if doctype == "KontaFlow DTE Compra":
				if isinstance(fieldname, list) and "estado" in fieldname:
					return dte_sin
				return cabeceras_por_nombre.get(name)
			if doctype == "KontaFlow Periodo" and name == "EMP-2026-10":
				return periodo_ok
			return None

		ff.db.get_value.side_effect = _get_value

		def servicio_falso(dte_name, *_args, **_kwargs):
			if dte_name == "DTE-1":
				raise frappe.QueryDeadlockError()
			if dte_name == "DTE-2":
				raise RuntimeError("Fallo inesperado simulado")
			return {
				"name": dte_name,
				"clasif_tipo_operacion": CLASIF_VALIDA[0],
				"clasif_clasificacion": CLASIF_VALIDA[1],
				"clasif_sector": CLASIF_VALIDA[2],
				"clasif_tipo_costo_gasto": CLASIF_VALIDA[3],
				"origen": ORIGEN_EMPRESA,
				"sin_cambios": False,
			}

		with (
			patch.object(modulo_lote, "frappe", ff),
			patch.object(modulo_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(util_lote, "frappe", ff),
			patch.object(util_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(util_lote, "_tiene_acceso", return_value=True),
			patch.object(modulo_lote, "clasificar_dte_compra", side_effect=servicio_falso),
			patch.object(
				modulo_lote,
				"mensaje_conflicto_concurrente",
				return_value="Otro usuario modificó el período o sus DTE mientras se procesaba. Intente de nuevo.",
			),
		):
			salida = modulo_lote.clasificar_lote_dte_compra(["DTE-1", "DTE-2", "DTE-3"], *CLASIF_VALIDA)

		self.assertEqual([r["dte"] for r in salida], ["DTE-1", "DTE-2", "DTE-3"])
		self.assertEqual(salida[0]["resultado"], RESULTADO_RECHAZADO)
		self.assertIn("Otro usuario modificó", salida[0]["motivo"])
		self.assertEqual(salida[1]["resultado"], RESULTADO_ERROR)
		self.assertEqual(salida[1]["motivo"], MENSAJE_LOTE_ERROR_INESPERADO)
		self.assertEqual(salida[2]["resultado"], RESULTADO_CLASIFICADO)
		self.assertEqual(salida[2]["clasificacion"], "1-2-2-2")
		self.assertEqual(eventos, ["rollback", "rollback", "log_error", "commit", "commit"])


if __name__ == "__main__":
	unittest.main()
