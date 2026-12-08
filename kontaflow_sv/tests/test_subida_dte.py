"""Pruebas unitarias puras (sin MariaDB) de la subida por lote de DTE de compra (KF-11)."""

from __future__ import annotations

import base64
import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe

from kontaflow_sv.ingesta import lote, servicio
from kontaflow_sv.ingesta.dte_compra import DTEInvalido
from kontaflow_sv.tests.fixtures import fse_con_importes
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B, construir_ccf


def _a_b64(contenido: str | bytes) -> str:
	datos = contenido.encode("utf-8") if isinstance(contenido, str) else contenido
	return base64.b64encode(datos).decode("ascii")


def _frappe_falso(*, message_log: list | None = None):
	"""Construye un doble mínimo de ``frappe`` sin conexión a MariaDB."""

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


class TestValidacionPeticionLote(unittest.TestCase):
	"""Valida que la petición entera se rechace cuando el lote está mal formado o sin permiso."""

	def test_rechaza_mas_de_10_archivos(self):
		ff = _frappe_falso()
		archivos = [{"nombre": f"dte_{i}.json", "contenido_base64": _a_b64("{}")} for i in range(11)]
		with (
			patch.object(lote, "frappe", ff),
			patch.object(lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(lote, "_tiene_acceso", return_value=True),
			patch.object(lote, "ingestar_dte_compra") as mock_ingesta,
		):
			with self.assertRaises(frappe.ValidationError):
				lote.ingestar_lote_dte_compra("Empresa Prueba", archivos)
			mock_ingesta.assert_not_called()

	def test_rechaza_elemento_sin_nombre(self):
		ff = _frappe_falso()
		for elemento in (
			{"contenido_base64": _a_b64("{}")},
			{"nombre": "   ", "contenido_base64": _a_b64("{}")},
		):
			with (
				patch.object(lote, "frappe", ff),
				patch.object(lote, "_", side_effect=lambda s, *_a, **_kw: s),
				patch.object(lote, "_tiene_acceso", return_value=True),
				patch.object(lote, "ingestar_dte_compra") as mock_ingesta,
			):
				with self.assertRaises(frappe.ValidationError):
					lote.ingestar_lote_dte_compra("Empresa Prueba", [elemento])
				mock_ingesta.assert_not_called()

	def test_rechaza_elemento_sin_contenido(self):
		ff = _frappe_falso()
		for elemento in (
			{"nombre": "a.json"},
			{"nombre": "a.json", "contenido_base64": None},
		):
			with (
				patch.object(lote, "frappe", ff),
				patch.object(lote, "_", side_effect=lambda s, *_a, **_kw: s),
				patch.object(lote, "_tiene_acceso", return_value=True),
				patch.object(lote, "ingestar_dte_compra") as mock_ingesta,
			):
				with self.assertRaises(frappe.ValidationError):
					lote.ingestar_lote_dte_compra("Empresa Prueba", [elemento])
				mock_ingesta.assert_not_called()

	def test_rechaza_base64_invalido(self):
		ff = _frappe_falso()
		archivos = [{"nombre": "a.json", "contenido_base64": "@@@no-es-base64@@@"}]
		with (
			patch.object(lote, "frappe", ff),
			patch.object(lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(lote, "_tiene_acceso", return_value=True),
			patch.object(lote, "ingestar_dte_compra") as mock_ingesta,
		):
			with self.assertRaises(frappe.ValidationError):
				lote.ingestar_lote_dte_compra("Empresa Prueba", archivos)
			mock_ingesta.assert_not_called()

	def test_sin_acceso_a_empresa_lanza_permission_error(self):
		ff = _frappe_falso()
		archivos = [{"nombre": "a.json", "contenido_base64": _a_b64("{}")}]
		with (
			patch.object(lote, "frappe", ff),
			patch.object(lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(lote, "_tiene_acceso", return_value=False),
			patch.object(lote, "ingestar_dte_compra") as mock_ingesta,
		):
			with self.assertRaises(frappe.PermissionError):
				lote.ingestar_lote_dte_compra("Empresa Ajena", archivos)
			mock_ingesta.assert_not_called()

	def test_sin_permiso_create_en_dte_lanza_permission_error(self):
		ff = _frappe_falso()
		ff.has_permission.side_effect = frappe.PermissionError("Sin permiso para crear")
		archivos = [{"nombre": "a.json", "contenido_base64": _a_b64("{}")}]
		with (
			patch.object(lote, "frappe", ff),
			patch.object(lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(lote, "_tiene_acceso", return_value=True),
			patch.object(lote, "ingestar_dte_compra") as mock_ingesta,
		):
			with self.assertRaises(frappe.PermissionError):
				lote.ingestar_lote_dte_compra("Empresa Prueba", archivos)
			ff.has_permission.assert_called_once_with(lote.DOCTYPE, "create", throw=True)
			mock_ingesta.assert_not_called()


class TestProcesamientoLoteSimulado(unittest.TestCase):
	"""Verifica clasificación, orden, respuesta, transacciones, errores inesperados y message_log."""

	def test_clasifica_creado_existente_y_rechazados_con_sus_campos(self):
		ff = _frappe_falso()
		bytes_no_utf8 = b"\xff\xfe\x00"
		archivos = [
			{"nombre": "uno.json", "contenido_base64": _a_b64('{"a": 1}')},
			{"nombre": "dos.json", "contenido_base64": _a_b64('{"a": 2}')},
			{"nombre": "mal.pdf", "contenido_base64": _a_b64("PDF")},
			{"nombre": "conflicto.json", "contenido_base64": _a_b64('{"a": 3}')},
			{"nombre": "invalido.json", "contenido_base64": _a_b64(bytes_no_utf8)},
		]

		llamadas_crudo: list[bytes] = []

		def ingesta_simulada(_company, crudo):
			llamadas_crudo.append(crudo)
			if crudo == b'{"a": 1}':
				return {"resultado": "creado", "name": "EMP-UUID1", "codigo_generacion": "UUID1"}
			if crudo == b'{"a": 2}':
				return {"resultado": "existente", "name": "EMP-UUID2", "codigo_generacion": "UUID2"}
			if crudo == b'{"a": 3}':
				ff.throw(
					"Ya existe un DTE con ese código de generación y un contenido distinto.",
					frappe.DuplicateEntryError,
				)
			raise DTEInvalido("El archivo no está codificado en UTF-8")

		def get_value_simulado(doctype, name, fieldname=None, as_dict=False):
			if doctype == lote.DOCTYPE and name == "EMP-UUID1":
				return {
					"name": "EMP-UUID1",
					"codigo_generacion": "UUID1",
					"tipo_dte": "03",
					"fecha_emision": "2025-03-10",
					"periodo": "EMP-2025-03",
					"fuera_de_periodo": 0,
					"advertencias": None,
				}
			if doctype == lote.DOCTYPE and name == "EMP-UUID2":
				return {
					"name": "EMP-UUID2",
					"codigo_generacion": "UUID2",
					"tipo_dte": "03",
					"fecha_emision": "2025-02-15",
					"periodo": "EMP-2025-03",
					"fuera_de_periodo": 1,
					"advertencias": "Advertencia 1\nAdvertencia 2",
				}
			if doctype == lote.DOCTYPE_PERIODO and name == "EMP-2025-03":
				return "Marzo 2025"
			return None

		ff.db.get_value.side_effect = get_value_simulado

		with (
			patch.object(lote, "frappe", ff),
			patch.object(lote, "_tiene_acceso", return_value=True),
			patch.object(lote, "ingestar_dte_compra", side_effect=ingesta_simulada),
		):
			salida = lote.ingestar_lote_dte_compra("Empresa Prueba", archivos)

		# 1: creado
		self.assertEqual(salida[0]["resultado"], "creado")
		self.assertIsNone(salida[0]["motivo"])
		self.assertEqual(salida[0]["dte"], "EMP-UUID1")
		self.assertEqual(salida[0]["codigo_generacion"], "UUID1")
		self.assertEqual(salida[0]["tipo_dte"], "03")
		self.assertEqual(salida[0]["fecha_emision"], "2025-03-10")
		self.assertEqual(salida[0]["periodo"], "EMP-2025-03")
		self.assertEqual(salida[0]["periodo_titulo"], "Marzo 2025")
		self.assertFalse(salida[0]["fuera_de_periodo"])
		self.assertEqual(salida[0]["advertencias"], [])

		# 2: existente con advertencias y fuera de período
		self.assertEqual(salida[1]["resultado"], "existente")
		self.assertIsNone(salida[1]["motivo"])
		self.assertEqual(salida[1]["periodo_titulo"], "Marzo 2025")
		self.assertTrue(salida[1]["fuera_de_periodo"])
		self.assertEqual(salida[1]["advertencias"], ["Advertencia 1", "Advertencia 2"])

		# 3: extensión no .json rechazada antes de llamar a la ingesta
		self.assertEqual(salida[2]["resultado"], "rechazado")
		self.assertIn(".json", salida[2]["motivo"])
		self.assertIsNone(salida[2]["dte"])

		# 4: conflicto (DuplicateEntryError) no se trata como error inesperado
		self.assertEqual(salida[3]["resultado"], "rechazado")
		self.assertIn("contenido distinto", salida[3]["motivo"])
		ff.log_error.assert_not_called()

		# 5: bytes originales no UTF-8 llegaron intactos a la ingesta
		self.assertEqual(llamadas_crudo[-1], bytes_no_utf8)
		self.assertEqual(salida[4]["resultado"], "rechazado")
		self.assertEqual(salida[4]["motivo"], "El archivo no está codificado en UTF-8")

	def test_preserva_orden_de_archivos_en_la_respuesta(self):
		ff = _frappe_falso()
		ff.db.get_value.return_value = {}
		archivos = json.dumps(
			[
				{"nombre": "z_primero.json", "contenido_base64": _a_b64("ok")},
				{"nombre": "a_no_json.txt", "contenido_base64": _a_b64("txt")},
				{"nombre": "m_invalido.json", "contenido_base64": _a_b64("bad")},
				{"nombre": "b_ultimo.json", "contenido_base64": _a_b64("ok")},
			]
		)

		def ingesta_simulada(_company, crudo):
			if crudo == b"bad":
				raise DTEInvalido("Inválido")
			return {"resultado": "creado", "name": "EMP-1", "codigo_generacion": "UUID1"}

		with (
			patch.object(lote, "frappe", ff),
			patch.object(lote, "_tiene_acceso", return_value=True),
			patch.object(lote, "ingestar_dte_compra", side_effect=ingesta_simulada),
		):
			salida = lote.ingestar_lote_dte_compra("Empresa Prueba", archivos)

		self.assertEqual(
			[r["nombre"] for r in salida],
			["z_primero.json", "a_no_json.txt", "m_invalido.json", "b_ultimo.json"],
		)

	def test_confirma_tras_exito_y_revierte_tras_rechazo_por_archivo(self):
		ff = _frappe_falso()
		ff.db.get_value.return_value = {}
		eventos: list[str] = []
		ff.db.commit.side_effect = lambda: eventos.append("commit")
		ff.db.rollback.side_effect = lambda: eventos.append("rollback")

		archivos = [
			{"nombre": "ok1.json", "contenido_base64": _a_b64("ok1")},
			{"nombre": "fallo.json", "contenido_base64": _a_b64("fallo")},
			{"nombre": "mal.pdf", "contenido_base64": _a_b64("pdf")},
			{"nombre": "ok2.json", "contenido_base64": _a_b64("ok2")},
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
			patch.object(lote, "ingestar_dte_compra", side_effect=ingesta_simulada),
		):
			lote.ingestar_lote_dte_compra("Empresa Prueba", archivos)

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

	def test_error_inesperado_se_registra_y_el_lote_sigue(self):
		ff = _frappe_falso()
		archivos = [
			{"nombre": "falla.json", "contenido_base64": _a_b64('{"falla": true}')},
			{"nombre": "ok.json", "contenido_base64": _a_b64('{"ok": true}')},
		]

		def ingesta_simulada(_company, crudo):
			if crudo == b'{"falla": true}':
				raise RuntimeError("Fallo interno simulado")
			return {"resultado": "creado", "name": "EMP-OK", "codigo_generacion": "UUID-OK"}

		def get_value_simulado(doctype, name, fieldname=None, as_dict=False):
			if doctype == lote.DOCTYPE and name == "EMP-OK":
				return {
					"name": "EMP-OK",
					"codigo_generacion": "UUID-OK",
					"tipo_dte": "03",
					"fecha_emision": "2025-03-11",
					"periodo": "EMP-2025-03",
					"fuera_de_periodo": 0,
					"advertencias": None,
				}
			if doctype == lote.DOCTYPE_PERIODO and name == "EMP-2025-03":
				return "Marzo 2025"
			return None

		ff.db.get_value.side_effect = get_value_simulado

		with (
			patch.object(lote, "frappe", ff),
			patch.object(lote, "_tiene_acceso", return_value=True),
			patch.object(lote, "ingestar_dte_compra", side_effect=ingesta_simulada),
		):
			salida = lote.ingestar_lote_dte_compra("Empresa Prueba", archivos)

		self.assertEqual(len(salida), 2)
		self.assertEqual(salida[0]["resultado"], "rechazado")
		self.assertEqual(
			salida[0]["motivo"],
			"Error inesperado al procesar el archivo; quedó registrado para revisión.",
		)
		self.assertEqual(salida[1]["resultado"], "creado")
		self.assertEqual(salida[1]["dte"], "EMP-OK")
		ff.log_error.assert_called_once()

	def test_error_inesperado_registra_error_y_cierra_transaccion_limpia_antes_del_siguiente_archivo(self):
		"""Verifica que tras un error inesperado se revierte, se registra el Error Log y se cierra
		la transacción limpia antes de procesar el siguiente archivo.
		"""
		ff = _frappe_falso()
		ff.db.get_value.return_value = {}
		eventos: list[str] = []
		ff.db.rollback.side_effect = lambda: eventos.append("rollback")
		ff.log_error.side_effect = lambda **_kw: eventos.append("log_error")
		ff.db.commit.side_effect = lambda: eventos.append("commit")

		archivos = [
			{"nombre": "falla.json", "contenido_base64": _a_b64("falla")},
			{"nombre": "siguiente.json", "contenido_base64": _a_b64("siguiente")},
		]

		def ingesta_simulada(_company, crudo):
			etiqueta = crudo.decode("ascii")
			eventos.append(f"ingesta:{etiqueta}")
			if etiqueta == "falla":
				raise RuntimeError("Fallo interno simulado")
			raise DTEInvalido("Rechazado posterior")

		with (
			patch.object(lote, "frappe", ff),
			patch.object(lote, "_tiene_acceso", return_value=True),
			patch.object(lote, "ingestar_dte_compra", side_effect=ingesta_simulada),
		):
			lote.ingestar_lote_dte_compra("Empresa Prueba", archivos)

		self.assertEqual(
			eventos,
			[
				"ingesta:falla",
				"rollback",
				"log_error",
				"commit",
				"ingesta:siguiente",
				"rollback",
			],
		)

	def test_message_log_queda_limpio_tras_rechazo(self):
		ff = _frappe_falso(message_log=[])
		archivos = [
			{"nombre": "malo.json", "contenido_base64": _a_b64("{}")},
			{"nombre": "otro_malo.json", "contenido_base64": _a_b64("{}")},
		]

		def ingesta_con_throw(_company, _crudo):
			ff.throw("<b>JSON inválido</b>")

		with (
			patch.object(lote, "frappe", ff),
			patch.object(lote, "_tiene_acceso", return_value=True),
			patch.object(lote, "ingestar_dte_compra", side_effect=ingesta_con_throw),
		):
			salida = lote.ingestar_lote_dte_compra("Empresa Prueba", archivos)

		self.assertEqual(ff.local.message_log, [])
		self.assertEqual(salida[0]["motivo"], "JSON inválido")
		self.assertEqual(salida[1]["motivo"], "JSON inválido")


class TestReglaVentaEnIngestaUnitaria(unittest.TestCase):
	"""Verifica la decisión 4 sin MariaDB: DTE emitido por la empresa vs FSE."""

	def test_ccf_emitido_por_la_empresa_se_rechaza_como_venta(self):
		ff = _frappe_falso()
		ff.get_cached_value = MagicMock(return_value=NIT_EMPRESA_A)
		dte_venta = construir_ccf(
			90,
			receptor_nit=NIT_EMPRESA_B,
			**{"emisor.nit": NIT_EMPRESA_A},
		)

		with (
			patch.object(servicio, "frappe", ff),
			patch.object(servicio, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(servicio, "_tiene_acceso", return_value=True),
		):
			with self.assertRaises(frappe.ValidationError) as ctx:
				servicio.ingestar_dte_compra("Empresa A", dte_venta)

		self.assertEqual(
			str(ctx.exception),
			"Este DTE fue emitido por la empresa (es una venta). La carga de ventas aún no está disponible.",
		)

	def test_fse_emitido_por_la_empresa_no_dispara_regla_de_venta(self):
		ff = _frappe_falso()
		ff.get_cached_value = MagicMock(side_effect=[NIT_EMPRESA_A, "EA"])
		dte_fse = fse_con_importes(91, emisor_nit=NIT_EMPRESA_A)

		with (
			patch.object(servicio, "frappe", ff),
			patch.object(servicio, "_tiene_acceso", return_value=True),
			patch.object(
				servicio,
				"_existente",
				return_value={"resultado": "existente", "name": "EA-FSE", "codigo_generacion": "UUID"},
			),
		):
			res = servicio.ingestar_dte_compra("Empresa A", dte_fse)

		self.assertEqual(res["resultado"], "existente")


if __name__ == "__main__":
	unittest.main()
