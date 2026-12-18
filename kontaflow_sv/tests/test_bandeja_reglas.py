"""Pruebas unitarias puras de la bandeja de DTE de compra (KF-27.1, sin base de datos)."""

from __future__ import annotations

import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe

from kontaflow_sv.bandeja import servicio as bandeja_servicio
from kontaflow_sv.bandeja.reglas import (
	ACCION_CAMBIO_ESTADO,
	ACCION_DESCARTE,
	ACCION_RESTAURACION,
	ESTADO_APROBADO,
	ESTADO_CONTABILIZADO,
	ESTADO_DESCARTADO,
	ESTADO_EN_REVISION,
	ESTADO_RECIBIDO,
	ESTADOS_VALIDOS,
	MENSAJE_CONFLICTO_CONCURRENTE,
	PLAZO_MESES_TRASLADO,
	ROL_AUXILIAR,
	ErrorPermisoDTE,
	ErrorTransicionDTE,
	diferencia_meses,
	en_plazo_traslado,
	es_fuera_de_periodo,
	validar_periodo_editable,
	validar_transicion_dte,
	validar_traslado_periodo,
)
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.periodo.reglas import (
	ESTADO_ABIERTO,
	ESTADO_CERRADO,
	ESTADO_DECLARADO,
)
from kontaflow_sv.periodo.reglas import (
	ESTADO_EN_REVISION as PERIODO_EN_REVISION,
)


class TestBandejaReglas(unittest.TestCase):
	# --- Matriz completa de transiciones por estado y rol ---

	def test_matriz_completa_de_transiciones_por_estado_y_rol(self):
		"""Cubre los 25 pares de estados contra todos los roles.

		Mutación que detecta: habilitar una transición prohibida (p. ej. a Aprobado/Contabilizado),
		permitir a Accounts User descartar/restaurar, o quitarle permiso a Accounts Manager/System Manager.
		"""
		permitidas = {
			(ESTADO_RECIBIDO, ESTADO_EN_REVISION): (
				{"Accounts User", "Accounts Manager", "System Manager"},
				ACCION_CAMBIO_ESTADO,
			),
			(ESTADO_EN_REVISION, ESTADO_RECIBIDO): (
				{"Accounts User", "Accounts Manager", "System Manager"},
				ACCION_CAMBIO_ESTADO,
			),
			(ESTADO_RECIBIDO, ESTADO_DESCARTADO): (
				{"Accounts Manager", "System Manager"},
				ACCION_DESCARTE,
			),
			(ESTADO_EN_REVISION, ESTADO_DESCARTADO): (
				{"Accounts Manager", "System Manager"},
				ACCION_DESCARTE,
			),
			(ESTADO_DESCARTADO, ESTADO_RECIBIDO): (
				{"Accounts Manager", "System Manager"},
				ACCION_RESTAURACION,
			),
		}
		roles_prueba = ("Accounts User", "Accounts Manager", "System Manager", "Purchase User")

		for origen in ESTADOS_VALIDOS:
			for destino in ESTADOS_VALIDOS:
				esperado = permitidas.get((origen, destino))
				for rol in roles_prueba:
					with self.subTest(origen=origen, destino=destino, rol=rol):
						if esperado is None:
							with self.assertRaises(ErrorTransicionDTE) as cm:
								validar_transicion_dte(origen, destino, [rol], motivo="Motivo válido")
							self.assertIn(origen, str(cm.exception))
							self.assertIn(destino, str(cm.exception))
						else:
							roles_ok, accion_ok = esperado
							if rol in roles_ok:
								accion, motivo = validar_transicion_dte(
									origen, destino, [rol], motivo="  Motivo válido  "
								)
								self.assertEqual(accion, accion_ok)
								self.assertEqual(motivo, "Motivo válido")
							else:
								with self.assertRaises(ErrorPermisoDTE):
									validar_transicion_dte(origen, destino, [rol], motivo="Motivo válido")

	def test_administrator_puede_ejecutar_todas_las_transiciones_validas(self):
		"""Mutación que detecta: ignorar ``es_admin=True`` en la comprobación de roles."""
		for origen, destino, accion_esperada in (
			(ESTADO_RECIBIDO, ESTADO_EN_REVISION, ACCION_CAMBIO_ESTADO),
			(ESTADO_EN_REVISION, ESTADO_RECIBIDO, ACCION_CAMBIO_ESTADO),
			(ESTADO_RECIBIDO, ESTADO_DESCARTADO, ACCION_DESCARTE),
			(ESTADO_EN_REVISION, ESTADO_DESCARTADO, ACCION_DESCARTE),
			(ESTADO_DESCARTADO, ESTADO_RECIBIDO, ACCION_RESTAURACION),
		):
			with self.subTest(origen=origen, destino=destino):
				accion, _ = validar_transicion_dte(origen, destino, [], es_admin=True, motivo="Ajuste admin")
				self.assertEqual(accion, accion_esperada)

	def test_rechaza_cualquier_paso_a_aprobado_o_contabilizado_incluso_admin(self):
		"""Mutación que detecta: agregar transiciones hacia Aprobado o Contabilizado en KF-27.1."""
		for origen in ESTADOS_VALIDOS:
			for destino in (ESTADO_APROBADO, ESTADO_CONTABILIZADO):
				with self.subTest(origen=origen, destino=destino):
					with self.assertRaises(ErrorTransicionDTE) as cm:
						validar_transicion_dte(
							origen, destino, ["Accounts Manager"], es_admin=True, motivo="Ok"
						)
					self.assertIn(origen, str(cm.exception))
					self.assertIn(destino, str(cm.exception))

	# --- Motivo obligatorio ---

	def test_motivo_obligatorio_en_descarte_y_restauracion(self):
		"""Mutación que detecta: omitir ``requiere_motivo`` o no hacer ``strip()`` al motivo."""
		for origen, destino in (
			(ESTADO_RECIBIDO, ESTADO_DESCARTADO),
			(ESTADO_EN_REVISION, ESTADO_DESCARTADO),
			(ESTADO_DESCARTADO, ESTADO_RECIBIDO),
		):
			for motivo_invalido in ("", "   ", "\t\n  "):
				with self.subTest(origen=origen, destino=destino, motivo=repr(motivo_invalido)):
					with self.assertRaises(ErrorTransicionDTE) as cm:
						validar_transicion_dte(origen, destino, ["Accounts Manager"], motivo=motivo_invalido)
					self.assertIn("motivo", str(cm.exception).lower())

	def test_motivo_opcional_entre_recibido_y_en_revision(self):
		"""Mutación que detecta: exigir motivo al pasar entre Recibido y En revisión."""
		for origen, destino in (
			(ESTADO_RECIBIDO, ESTADO_EN_REVISION),
			(ESTADO_EN_REVISION, ESTADO_RECIBIDO),
		):
			accion, motivo = validar_transicion_dte(origen, destino, ["Accounts User"], motivo="")
			self.assertEqual(accion, ACCION_CAMBIO_ESTADO)
			self.assertEqual(motivo, "")

	# --- Bloqueo por estado del período ---

	def test_periodo_declarado_o_cerrado_bloquea_con_nombre_y_estado(self):
		"""Mutación que detecta: permitir cambios con período Declarado/Cerrado o no nombrar período/estado."""
		for estado_ok in (ESTADO_ABIERTO, PERIODO_EN_REVISION):
			validar_periodo_editable("EMP-2026-03", estado_ok, "Marzo 2026")

		for estado_bloqueado in (ESTADO_DECLARADO, ESTADO_CERRADO):
			with self.subTest(estado=estado_bloqueado):
				with self.assertRaises(ErrorTransicionDTE) as cm:
					validar_periodo_editable("EMP-2026-03", estado_bloqueado, "Marzo 2026")
				mensaje = str(cm.exception)
				self.assertIn("Marzo 2026", mensaje)
				self.assertIn("EMP-2026-03", mensaje)
				self.assertIn(estado_bloqueado, mensaje)

	# --- Plazo de traslado y recálculo de fuera_de_periodo ---

	def test_plazo_de_traslado_limites_y_cambio_de_anio(self):
		"""Mutación que detecta: error de límite (< en vez de <=), permitir meses previos o fallar en cambio de año."""
		self.assertEqual(PLAZO_MESES_TRASLADO, 3)

		# Mismo año: emisión en marzo 2026
		casos_mismo_anio = (
			(2026, 2, -1, False),  # anterior al de emisión
			(2026, 3, 0, True),  # mes de emisión
			(2026, 4, 1, True),  # +1
			(2026, 5, 2, True),  # +2
			(2026, 6, 3, True),  # +3 (límite)
			(2026, 7, 4, False),  # +4 (rechazado)
		)
		for anio, mes, diff_esperada, permitido in casos_mismo_anio:
			with self.subTest(caso="mismo_anio", anio=anio, mes=mes):
				self.assertEqual(diferencia_meses("2026-03-15", anio, mes), diff_esperada)
				self.assertEqual(en_plazo_traslado("2026-03-15", anio, mes), permitido)

		# Cambio de año: emisión en noviembre 2025
		casos_cambio_anio = (
			(2025, 10, -1, False),  # anterior
			(2025, 11, 0, True),  # mes de emisión
			(2025, 12, 1, True),  # +1
			(2026, 1, 2, True),  # +2 (enero año siguiente)
			(2026, 2, 3, True),  # +3 (límite en año siguiente)
			(2026, 3, 4, False),  # +4 (rechazado en año siguiente)
		)
		for anio, mes, diff_esperada, permitido in casos_cambio_anio:
			with self.subTest(caso="cambio_anio", anio=anio, mes=mes):
				self.assertEqual(diferencia_meses(date(2025, 11, 28), anio, mes), diff_esperada)
				self.assertEqual(en_plazo_traslado(date(2025, 11, 28), anio, mes), permitido)

	def test_recalculo_fuera_de_periodo(self):
		"""Mutación que detecta: no recalcular fuera_de_periodo al volver al mes de emisión o al salir de él."""
		self.assertFalse(es_fuera_de_periodo("2026-03-01", 2026, 3))
		self.assertTrue(es_fuera_de_periodo("2026-03-01", 2026, 4))
		self.assertTrue(es_fuera_de_periodo("2025-11-30", 2026, 2))
		self.assertFalse(es_fuera_de_periodo(date(2025, 11, 30), 2025, 11))

	def test_validar_traslado_periodo_reglas_completas(self):
		"""Mutación que detecta: omitir alguna precondición de traslado (rol, estado DTE, períodos, motivo, plazo)."""
		base = {
			"estado_dte": ESTADO_RECIBIDO,
			"fecha_emision": "2025-11-15",
			"periodo_actual": "EMP-2025-11",
			"estado_periodo_actual": ESTADO_ABIERTO,
			"titulo_periodo_actual": "Noviembre 2025",
			"periodo_destino": "EMP-2026-02",
			"estado_periodo_destino": PERIODO_EN_REVISION,
			"titulo_periodo_destino": "Febrero 2026",
			"anio_destino": 2026,
			"mes_destino": 2,
			"roles_usuario": ["Accounts User"],
			"motivo": "  Se recibió después del cierre  ",
		}

		# Válido (+3 meses con cambio de año -> fuera_de_periodo = True)
		motivo, fuera = validar_traslado_periodo(**base)
		self.assertEqual(motivo, "Se recibió después del cierre")
		self.assertTrue(fuera)

		# Volver al mes de emisión -> fuera_de_periodo = False
		motivo_vuelta, fuera_vuelta = validar_traslado_periodo(
			**(
				base
				| {
					"periodo_actual": "EMP-2025-12",
					"periodo_destino": "EMP-2025-11",
					"anio_destino": 2025,
					"mes_destino": 11,
				}
			)
		)
		self.assertEqual(motivo_vuelta, "Se recibió después del cierre")
		self.assertFalse(fuera_vuelta)

		# Roles no autorizados (incluye Auxiliar KontaFlow, que no cambia libros del mes)
		for rol_rechazado in ("Purchase User", ROL_AUXILIAR):
			with self.subTest(rol_rechazado=rol_rechazado):
				with self.assertRaises(ErrorPermisoDTE):
					validar_traslado_periodo(**(base | {"roles_usuario": [rol_rechazado]}))

		# Estados no trasladables
		for estado in (ESTADO_DESCARTADO, ESTADO_APROBADO, ESTADO_CONTABILIZADO):
			with self.subTest(estado_dte=estado):
				with self.assertRaises(ErrorTransicionDTE):
					validar_traslado_periodo(**(base | {"estado_dte": estado}))

		# Período actual bloqueado
		for estado_p in (ESTADO_DECLARADO, ESTADO_CERRADO):
			with self.subTest(periodo_actual=estado_p):
				with self.assertRaises(ErrorTransicionDTE) as cm:
					validar_traslado_periodo(**(base | {"estado_periodo_actual": estado_p}))
				self.assertIn(estado_p, str(cm.exception))

		# Destino igual al actual
		with self.assertRaises(ErrorTransicionDTE):
			validar_traslado_periodo(
				**(base | {"periodo_destino": "EMP-2025-11", "anio_destino": 2025, "mes_destino": 11})
			)

		# Destino Declarado o Cerrado
		for estado_dest in (ESTADO_DECLARADO, ESTADO_CERRADO):
			with self.subTest(destino=estado_dest):
				with self.assertRaises(ErrorTransicionDTE) as cm:
					validar_traslado_periodo(**(base | {"estado_periodo_destino": estado_dest}))
				self.assertIn(estado_dest, str(cm.exception))

		# Motivo vacío o espacios
		for vacio in ("", "   "):
			with self.subTest(motivo=repr(vacio)):
				with self.assertRaises(ErrorTransicionDTE):
					validar_traslado_periodo(**(base | {"motivo": vacio}))

		# Fuera de plazo: anterior (-1) y +4
		with self.assertRaises(ErrorTransicionDTE):
			validar_traslado_periodo(
				**(base | {"periodo_destino": "EMP-2025-10", "anio_destino": 2025, "mes_destino": 10})
			)
		with self.assertRaises(ErrorTransicionDTE):
			validar_traslado_periodo(
				**(base | {"periodo_destino": "EMP-2026-03", "anio_destino": 2026, "mes_destino": 3})
			)


class TestManejoConflictosServicio(unittest.TestCase):
	"""Pruebas unitarias con mock del manejo de QueryDeadlockError y rollback al savepoint."""

	def setUp(self):
		# Sin sitio de Frappe: el mensaje de conflicto (``_()`` en periodo.servicio) y ``log_error``
		# necesitan caché y registro, así que se simulan.
		for parche in (patch.object(periodo_servicio, "_", side_effect=lambda texto: texto),):
			parche.start()
			self.addCleanup(parche.stop)
		parche_log = patch.object(frappe, "log_error")
		self.log_error = parche_log.start()
		self.addCleanup(parche_log.stop)

	@staticmethod
	def _throw_falso(msg, exc=frappe.ValidationError, **_kwargs):
		raise exc(msg)

	def _periodo_falso(self) -> MagicMock:
		doc = MagicMock()
		doc.name = "EMP-2025-04"
		doc.company = "Empresa Prueba"
		doc.anio = 2025
		doc.mes = 4
		doc.titulo = "Abril 2025"
		doc.estado = ESTADO_DECLARADO
		doc.congelado_en = None
		doc.flags = SimpleNamespace()
		return doc

	def test_cambiar_estado_periodo_deadlock_no_usa_savepoint_y_lanza_mensaje(self):
		"""Mutación que detecta: intentar rollback(save_point=...) tras QueryDeadlockError o no convertir el error."""
		doc = self._periodo_falso()
		mock_db = MagicMock()

		with (
			patch.object(periodo_servicio, "_cargar_periodo_autorizado", return_value=doc),
			patch.object(
				periodo_servicio,
				"_verificar_periodo_interno",
				return_value={"bloqueos": [], "avisos": [], "resumen": {}},
			),
			patch.object(
				periodo_servicio,
				"_calcular_totales_periodo",
				side_effect=frappe.QueryDeadlockError("1020 Record has changed"),
			),
			patch.object(periodo_servicio, "_", side_effect=lambda texto: texto),
			patch.object(periodo_servicio, "nowdate", return_value="2025-05-10"),
			patch.object(periodo_servicio, "now_datetime", return_value="2025-05-10 10:00:00"),
			patch.object(frappe, "session", SimpleNamespace(user="Administrator"), create=True),
			patch.object(frappe, "get_roles", return_value=["Accounts Manager"]),
			patch.object(frappe, "db", mock_db, create=True),
			patch.object(frappe, "throw", side_effect=self._throw_falso),
		):
			with self.assertRaises(frappe.ValidationError) as cm:
				periodo_servicio.cambiar_estado_periodo(
					"EMP-2025-04", ESTADO_CERRADO, confirmacion="Abril 2025"
				)

		self.assertIn(MENSAJE_CONFLICTO_CONCURRENTE, str(cm.exception))
		mock_db.savepoint.assert_called_once_with("kf_periodo_transicion")
		mock_db.rollback.assert_called_once_with()

	def test_cambiar_estado_periodo_fallo_rollback_savepoint_relanza_excepcion_original(self):
		"""Mutación que detecta: dejar que el fallo de rollback(save_point=...) tape la excepción original."""
		doc = self._periodo_falso()
		mock_db = MagicMock()
		mock_db.rollback.side_effect = RuntimeError("1305 SAVEPOINT kf_periodo_transicion does not exist")

		with (
			patch.object(periodo_servicio, "_cargar_periodo_autorizado", return_value=doc),
			patch.object(
				periodo_servicio,
				"_verificar_periodo_interno",
				return_value={"bloqueos": [], "avisos": [], "resumen": {}},
			),
			patch.object(
				periodo_servicio,
				"_calcular_totales_periodo",
				side_effect=RuntimeError("fallo original del cierre"),
			),
			patch.object(periodo_servicio, "_", side_effect=lambda texto: texto),
			patch.object(periodo_servicio, "nowdate", return_value="2025-05-10"),
			patch.object(periodo_servicio, "now_datetime", return_value="2025-05-10 10:00:00"),
			patch.object(frappe, "session", SimpleNamespace(user="Administrator"), create=True),
			patch.object(frappe, "get_roles", return_value=["Accounts Manager"]),
			patch.object(frappe, "db", mock_db, create=True),
			patch.object(frappe, "throw", side_effect=self._throw_falso),
		):
			with self.assertRaises(RuntimeError) as cm:
				periodo_servicio.cambiar_estado_periodo(
					"EMP-2025-04", ESTADO_CERRADO, confirmacion="Abril 2025"
				)

		self.assertEqual(str(cm.exception), "fallo original del cierre")
		mock_db.rollback.assert_called_once_with(save_point="kf_periodo_transicion")
		self.log_error.assert_called_once()

	def test_cambiar_estado_dte_deadlock_revierte_y_lanza_mensaje(self):
		"""Mutación que detecta: omitir la captura de QueryDeadlockError o el rollback en cambiar_estado_dte."""
		mock_db = MagicMock()
		previo = SimpleNamespace(company="Empresa Prueba", periodo="EMP-2025-04")

		with (
			patch.object(bandeja_servicio, "_leer_cabecera_dte_autorizado", return_value=previo),
			patch.object(
				bandeja_servicio,
				"_bloquear_periodos",
				side_effect=frappe.QueryDeadlockError("1020 Record has changed"),
			),
			patch.object(bandeja_servicio, "_", side_effect=lambda texto: texto),
			patch.object(frappe, "db", mock_db, create=True),
			patch.object(frappe, "throw", side_effect=self._throw_falso),
		):
			with self.assertRaises(frappe.ValidationError) as cm:
				bandeja_servicio.cambiar_estado_dte("DTE-0001", ESTADO_DESCARTADO, motivo="Duplicado")

		self.assertIn(MENSAJE_CONFLICTO_CONCURRENTE, str(cm.exception))
		mock_db.rollback.assert_called_once_with()

	def test_mover_dte_de_periodo_deadlock_revierte_y_lanza_mensaje(self):
		"""Mutación que detecta: omitir la captura de QueryDeadlockError o el rollback en mover_dte_de_periodo."""
		mock_db = MagicMock()
		previo = SimpleNamespace(company="Empresa Prueba", periodo="EMP-2025-04")

		with (
			patch.object(bandeja_servicio, "_leer_cabecera_dte_autorizado", return_value=previo),
			patch.object(
				bandeja_servicio,
				"_bloquear_periodos",
				side_effect=frappe.QueryDeadlockError("1020 Record has changed"),
			),
			patch.object(bandeja_servicio, "_", side_effect=lambda texto: texto),
			patch.object(frappe, "session", SimpleNamespace(user="Administrator"), create=True),
			patch.object(frappe, "get_roles", return_value=["Accounts Manager"]),
			patch.object(frappe, "db", mock_db, create=True),
			patch.object(frappe, "throw", side_effect=self._throw_falso),
		):
			with self.assertRaises(frappe.ValidationError) as cm:
				bandeja_servicio.mover_dte_de_periodo("DTE-0001", "EMP-2025-05", motivo="Recibido tarde")

		self.assertIn(MENSAJE_CONFLICTO_CONCURRENTE, str(cm.exception))
		mock_db.rollback.assert_called_once_with()


if __name__ == "__main__":
	unittest.main()
