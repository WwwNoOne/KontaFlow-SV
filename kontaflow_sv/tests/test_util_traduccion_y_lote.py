"""Pruebas unitarias puras de util_traduccion, pureza de periodo/reglas, MENSAJE_LOTE_* y util_lote (KF-M3)."""

from __future__ import annotations

import ast
import inspect
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe

from kontaflow_sv import util_lote, util_traduccion
from kontaflow_sv.bandeja.reglas import (
	ESTADO_APROBADO,
	ESTADO_CONTABILIZADO,
	ESTADO_DESCARTADO,
	ESTADO_RECIBIDO,
)
from kontaflow_sv.clasificacion.reglas import MENSAJE_LOTE_SIN_CLASIFICAR, mensaje_lote_sin_clasificar
from kontaflow_sv.factura_compra.reglas import (
	MENSAJE_LOTE_APROBADO_SIN_BORRADOR,
	MENSAJE_LOTE_CON_ADVERTENCIAS,
	MENSAJE_LOTE_DESCARTADO,
	MENSAJE_LOTE_ERROR_INESPERADO,
	MENSAJE_LOTE_GASTO_POR_CLASIFICAR,
	MENSAJE_LOTE_YA_CONTABILIZADO,
	mensaje_lote_error_inesperado,
	motivo_no_elegible,
)
from kontaflow_sv.partida.reglas import ESTADO_CUADRADA, MENSAJE_GASTO_POR_CLASIFICAR

RAIZ_APP = Path(__file__).resolve().parent.parent


class TestUtilTraduccionYPureza(unittest.TestCase):
	"""Verifica util_traduccion._ y que periodo/reglas.py no importe frappe a nivel de módulo."""

	def test_sin_sitio_devuelve_literal(self):
		"""Mutación que detecta: llamar a frappe._ sin comprobar que exista un sitio inicializado."""
		frappe_falso = SimpleNamespace(
			local=SimpleNamespace(site=None),
			_=MagicMock(side_effect=AssertionError("No debe llamar a frappe._ sin sitio")),
		)
		with patch.dict("sys.modules", {"frappe": frappe_falso}):
			self.assertEqual(util_traduccion._("Texto de prueba"), "Texto de prueba")

	def test_con_sitio_delega_en_frappe_traduccion(self):
		"""Mutación que detecta: devolver siempre el literal ignorando frappe._ cuando hay sitio."""
		frappe_falso = SimpleNamespace(
			local=SimpleNamespace(site="kf.localhost"),
			_=MagicMock(side_effect=lambda s: f"[T]{s}"),
		)
		with patch.dict("sys.modules", {"frappe": frappe_falso}):
			self.assertEqual(util_traduccion._("Texto de prueba"), "[T]Texto de prueba")
		frappe_falso._.assert_called_once_with("Texto de prueba")

	def test_periodo_reglas_no_importa_frappe_a_nivel_de_modulo(self):
		"""Mutación que detecta: volver a importar frappe a nivel de módulo en periodo/reglas.py."""
		arbol = ast.parse((RAIZ_APP / "periodo" / "reglas.py").read_text(encoding="utf-8"))
		for nodo in arbol.body:
			if isinstance(nodo, ast.Import):
				nombres = [alias.name for alias in nodo.names]
				self.assertNotIn("frappe", nombres)
			elif isinstance(nodo, ast.ImportFrom):
				self.assertNotEqual(nodo.module, "frappe")


class TestMensajesLoteTraducibles(unittest.TestCase):
	"""Verifica que MENSAJE_LOTE_* pasen por _() con literales en el punto de uso."""

	def test_mensajes_lote_pasan_por_traduccion_con_sitio_activo(self):
		"""Mutación que detecta: devolver constantes planas sin pasar por _() en motivo_no_elegible o helpers."""
		frappe_falso = SimpleNamespace(
			local=SimpleNamespace(site="kf.localhost"),
			_=MagicMock(side_effect=lambda s: f"[ES]{s}"),
		)
		partida_gasto = {
			"estado": ESTADO_CUADRADA,
			"problemas": [],
			"avisos": [MENSAJE_GASTO_POR_CLASIFICAR],
		}
		with patch.dict("sys.modules", {"frappe": frappe_falso}):
			self.assertEqual(
				motivo_no_elegible(estado=ESTADO_CONTABILIZADO),
				f"[ES]{MENSAJE_LOTE_YA_CONTABILIZADO}",
			)
			self.assertEqual(
				motivo_no_elegible(estado=ESTADO_DESCARTADO),
				f"[ES]{MENSAJE_LOTE_DESCARTADO}",
			)
			self.assertEqual(
				motivo_no_elegible(estado=ESTADO_APROBADO, factura_compra=None, factura_docstatus=None),
				f"[ES]{MENSAJE_LOTE_APROBADO_SIN_BORRADOR}",
			)
			self.assertEqual(
				motivo_no_elegible(estado=ESTADO_RECIBIDO, advertencias="Advertencia"),
				f"[ES]{MENSAJE_LOTE_CON_ADVERTENCIAS}",
			)
			self.assertEqual(
				motivo_no_elegible(estado=ESTADO_RECIBIDO, clasificada=False),
				f"[ES]{MENSAJE_LOTE_SIN_CLASIFICAR}",
			)
			self.assertEqual(
				motivo_no_elegible(estado=ESTADO_RECIBIDO, partida=partida_gasto),
				f"[ES]{MENSAJE_LOTE_GASTO_POR_CLASIFICAR}",
			)
			self.assertEqual(mensaje_lote_sin_clasificar(), f"[ES]{MENSAJE_LOTE_SIN_CLASIFICAR}")
			self.assertEqual(mensaje_lote_error_inesperado(), f"[ES]{MENSAJE_LOTE_ERROR_INESPERADO}")


class TestValidarAccesoTanda(unittest.TestCase):
	"""Verifica la firma limpia de util_lote.validar_acceso_tanda y que no traduzca variables."""

	def test_firma_no_expone_parametros_inyectables(self):
		"""Mutación que detecta: reintroducir modulo_frappe, traducir o tiene_acceso_fn en validar_acceso_tanda."""
		params = set(inspect.signature(util_lote.validar_acceso_tanda).parameters)
		self.assertEqual(params, {"dtes_unicos", "mensaje_sin_permiso"})

	def test_firmas_tanda_venta_y_contabilizacion_son_fijas(self):
		"""Mutación que detecta: agregar parámetros inyectables (como roles_permitidos) a validar_acceso_tanda_venta o a las variantes de contabilización."""
		for funcion in (
			util_lote.validar_acceso_tanda_venta,
			util_lote.validar_acceso_tanda_contabilizacion,
			util_lote.validar_acceso_tanda_venta_contabilizacion,
		):
			with self.subTest(funcion=funcion.__name__):
				params = set(inspect.signature(funcion).parameters)
				self.assertEqual(params, {"dtes_unicos", "mensaje_sin_permiso"})

	def test_contabilizacion_rechaza_auxiliar_kontaflow(self):
		"""Mutación que detecta: usar ROLES_REVISION en lugar de ROLES_CONTABILIZACION en las variantes de contabilización."""
		ff = SimpleNamespace(
			PermissionError=frappe.PermissionError,
			session=SimpleNamespace(user="auxiliar@example.com"),
			get_roles=MagicMock(return_value=["Auxiliar KontaFlow"]),
			has_permission=MagicMock(return_value=True),
			db=SimpleNamespace(get_value=MagicMock()),
			throw=MagicMock(
				side_effect=lambda msg, exc=frappe.ValidationError, **_kw: (_ for _ in ()).throw(exc(msg))
			),
		)
		for funcion in (
			util_lote.validar_acceso_tanda_contabilizacion,
			util_lote.validar_acceso_tanda_venta_contabilizacion,
		):
			with self.subTest(funcion=funcion.__name__):
				with (
					patch.object(util_lote, "frappe", ff),
					patch.object(util_lote, "_", side_effect=lambda s: s),
				):
					with self.assertRaises(frappe.PermissionError):
						funcion(["DTE-1"], mensaje_sin_permiso="Sin permiso de contabilización.")
		ff.db.get_value.assert_not_called()

	def test_util_lote_no_traduce_variables(self):
		"""Mutación que detecta: pasar una variable a _(...) en util_lote.py."""
		arbol = ast.parse((RAIZ_APP / "util_lote.py").read_text(encoding="utf-8"))
		for nodo in ast.walk(arbol):
			if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Name) and nodo.func.id == "_":
				self.assertTrue(nodo.args, "Llamada a _() sin argumentos")
				self.assertIsInstance(
					nodo.args[0],
					ast.Constant,
					f"Llamada a _() con argumento no literal en línea {nodo.lineno}",
				)
				self.assertIsInstance(nodo.args[0].value, str)

	def test_rechaza_usuario_sin_rol_con_mensaje_recibido(self):
		"""Mutación que detecta: ignorar mensaje_sin_permiso o omitir el control de roles."""
		ff = SimpleNamespace(
			PermissionError=frappe.PermissionError,
			session=SimpleNamespace(user="ventas@example.com"),
			get_roles=MagicMock(return_value=["Sales User"]),
			has_permission=MagicMock(return_value=True),
			db=SimpleNamespace(get_value=MagicMock()),
			throw=MagicMock(
				side_effect=lambda msg, exc=frappe.ValidationError, **_kw: (_ for _ in ()).throw(exc(msg))
			),
		)
		with (
			patch.object(util_lote, "frappe", ff),
			patch.object(util_lote, "_", side_effect=lambda s: s),
		):
			with self.assertRaises(frappe.PermissionError) as ctx:
				util_lote.validar_acceso_tanda(
					["DTE-1"],
					mensaje_sin_permiso="Mensaje traducido por el llamador.",
				)
		self.assertEqual(str(ctx.exception), "Mensaje traducido por el llamador.")
		ff.db.get_value.assert_not_called()


if __name__ == "__main__":
	unittest.main()
