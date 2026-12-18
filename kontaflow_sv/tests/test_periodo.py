"""Pruebas unitarias puras (sin MariaDB) para las reglas de Período contable (KF-25.1)."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import MagicMock, patch

import frappe

from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.periodo.reglas import (
	ESTADO_ABIERTO,
	ESTADO_CERRADO,
	ESTADO_DECLARADO,
	ESTADO_EN_REVISION,
	ESTADOS_VALIDOS,
	ErrorPermisoTransicion,
	ErrorTransicion,
	calcular_totales_dte,
	fechas_y_titulo_del_mes,
	mes_terminado,
	nombre_periodo,
	nombre_periodo_erpnext,
	resolver_periodo_para_fecha,
	validar_anio_mes,
	validar_transicion,
)

RAIZ_APP = Path(__file__).resolve().parent.parent
RUTA_DT_PERIODO = RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_periodo" / "kontaflow_periodo.json"
RUTA_DT_BITACORA = (
	RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_periodo_bitacora" / "kontaflow_periodo_bitacora.json"
)


class TestFechasYTituloPeriodo(unittest.TestCase):
	def test_fechas_y_titulo_noviembre_diciembre_y_bisiesto(self):
		self.assertEqual(
			fechas_y_titulo_del_mes(2026, 11),
			(date(2026, 11, 1), date(2026, 11, 30), "Noviembre 2026"),
		)
		self.assertEqual(
			fechas_y_titulo_del_mes(2026, 12),
			(date(2026, 12, 1), date(2026, 12, 31), "Diciembre 2026"),
		)
		self.assertEqual(
			fechas_y_titulo_del_mes(2024, 2),
			(date(2024, 2, 1), date(2024, 2, 29), "Febrero 2024"),
		)
		self.assertEqual(
			fechas_y_titulo_del_mes(2025, 2),
			(date(2025, 2, 1), date(2025, 2, 28), "Febrero 2025"),
		)

	def test_todos_los_meses_en_espanol_y_nombres_identificadores(self):
		esperados = [
			"Enero",
			"Febrero",
			"Marzo",
			"Abril",
			"Mayo",
			"Junio",
			"Julio",
			"Agosto",
			"Septiembre",
			"Octubre",
			"Noviembre",
			"Diciembre",
		]
		for mes, nombre in enumerate(esperados, start=1):
			_, _, titulo = fechas_y_titulo_del_mes(2025, mes)
			self.assertEqual(titulo, f"{nombre} 2025")
		self.assertEqual(nombre_periodo("EMP", 2026, 3), "EMP-2026-03")
		self.assertEqual(nombre_periodo("EMP", 2026, 12), "EMP-2026-12")
		self.assertEqual(nombre_periodo_erpnext(2025, 4), "KontaFlow 2025-04")

	def test_rechaza_anio_o_mes_invalidos(self):
		for anio, mes in ((2025, 0), (2025, 13), (1899, 1), (True, 1), (2025, False), ("abc", 1)):
			with self.subTest(anio=anio, mes=mes):
				with self.assertRaises(ErrorTransicion):
					validar_anio_mes(anio, mes)

	def test_mes_terminado_solo_despues_del_ultimo_dia(self):
		self.assertFalse(mes_terminado(2025, 11, date(2025, 11, 30)))
		self.assertTrue(mes_terminado(2025, 11, date(2025, 12, 1)))
		self.assertFalse(mes_terminado(2025, 12, date(2025, 12, 31)))
		self.assertTrue(mes_terminado(2025, 12, date(2026, 1, 1)))


class TestMatrizTransicionesPeriodo(unittest.TestCase):
	"""Prueba la matriz completa 4x4 de estados por rol, mes terminado y motivo de reapertura."""

	# Pares permitidos y qué roles pueden ejecutarlos
	_PERMITIDAS: ClassVar[dict[tuple[str, str], set[str]]] = {
		(ESTADO_ABIERTO, ESTADO_EN_REVISION): {"Accounts User", "Accounts Manager", "System Manager"},
		(ESTADO_EN_REVISION, ESTADO_ABIERTO): {"Accounts User", "Accounts Manager", "System Manager"},
		(ESTADO_EN_REVISION, ESTADO_DECLARADO): {"Accounts Manager", "System Manager"},
		(ESTADO_DECLARADO, ESTADO_CERRADO): {"Accounts Manager", "System Manager"},
		(ESTADO_DECLARADO, ESTADO_EN_REVISION): {"Accounts Manager", "System Manager"},
		(ESTADO_CERRADO, ESTADO_EN_REVISION): {"Accounts Manager", "System Manager"},
	}

	def test_matriz_completa_estados_y_roles(self):
		roles_probados = ("Accounts User", "Accounts Manager", "System Manager", "Employee")
		for origen in ESTADOS_VALIDOS:
			for destino in ESTADOS_VALIDOS:
				permitidos = self._PERMITIDAS.get((origen, destino))
				motivo = "Ajuste de auditoría" if destino == ESTADO_EN_REVISION else ""
				for rol in roles_probados:
					with self.subTest(origen=origen, destino=destino, rol=rol):
						if permitidos is None:
							with self.assertRaises(ErrorTransicion) as cm:
								validar_transicion(
									origen,
									destino,
									[rol],
									anio=2025,
									mes=10,
									hoy=date(2025, 12, 1),
									motivo=motivo,
								)
							self.assertIn(origen, str(cm.exception))
							self.assertIn(destino, str(cm.exception))
						elif rol in permitidos:
							res = validar_transicion(
								origen,
								destino,
								[rol],
								anio=2025,
								mes=10,
								hoy=date(2025, 12, 1),
								motivo=motivo,
							)
							self.assertEqual(res, motivo)
						else:
							with self.assertRaises(ErrorPermisoTransicion):
								validar_transicion(
									origen,
									destino,
									[rol],
									anio=2025,
									mes=10,
									hoy=date(2025, 12, 1),
									motivo=motivo,
								)

	def test_administrator_puede_ejecutar_todas_las_transiciones_validas(self):
		for origen, destino in self._PERMITIDAS:
			motivo = "Reapertura administrativa" if destino == ESTADO_EN_REVISION else ""
			with self.subTest(origen=origen, destino=destino):
				validar_transicion(
					origen,
					destino,
					[],
					es_admin=True,
					anio=2025,
					mes=10,
					hoy=date(2025, 12, 1),
					motivo=motivo,
				)

	def test_reabrir_exige_motivo_no_vacio(self):
		for origen in (ESTADO_DECLARADO, ESTADO_CERRADO):
			for motivo_invalido in ("", "   ", "\t\n  "):
				with self.subTest(origen=origen, motivo=motivo_invalido):
					with self.assertRaises(ErrorTransicion) as cm:
						validar_transicion(
							origen,
							ESTADO_EN_REVISION,
							["Accounts Manager"],
							anio=2025,
							mes=10,
							hoy=date(2025, 12, 1),
							motivo=motivo_invalido,
						)
					self.assertIn("motivo", str(cm.exception).lower())

	def test_reabrir_limpia_espacios_del_motivo(self):
		motivo = validar_transicion(
			ESTADO_CERRADO,
			ESTADO_EN_REVISION,
			["Accounts Manager"],
			anio=2025,
			mes=10,
			hoy=date(2025, 12, 1),
			motivo="  Faltaba un CCF tardío  ",
		)
		self.assertEqual(motivo, "Faltaba un CCF tardío")

	def test_declarar_y_cerrar_rechazan_mes_no_terminado(self):
		for origen, destino in (
			(ESTADO_EN_REVISION, ESTADO_DECLARADO),
			(ESTADO_DECLARADO, ESTADO_CERRADO),
		):
			with self.subTest(origen=origen, destino=destino):
				with self.assertRaises(ErrorTransicion) as cm:
					validar_transicion(
						origen,
						destino,
						["Accounts Manager"],
						anio=2026,
						mes=12,
						hoy=date(2026, 12, 8),
					)
				self.assertIn("terminado", str(cm.exception).lower())


class TestAsignacionPeriodoDTE(unittest.TestCase):
	"""Prueba la regla de asignación de período del punto 3 con consulta simulada."""

	def test_mes_abierto_o_sin_periodo_asigna_mes_de_emision(self):
		self.assertEqual(
			resolver_periodo_para_fecha("2025-05-15", lambda a, m: None),
			(2025, 5, False),
		)
		self.assertEqual(
			resolver_periodo_para_fecha("2025-05-15", lambda a, m: ESTADO_ABIERTO),
			(2025, 5, False),
		)
		self.assertEqual(
			resolver_periodo_para_fecha("2025-05-15", lambda a, m: ESTADO_EN_REVISION),
			(2025, 5, False),
		)

	def test_mes_cerrado_avanza_al_siguiente_abierto_fuera_de_periodo(self):
		estados = {(2025, 5): ESTADO_CERRADO, (2025, 6): ESTADO_ABIERTO}
		self.assertEqual(
			resolver_periodo_para_fecha("2025-05-10", lambda a, m: estados.get((a, m))),
			(2025, 6, True),
		)

	def test_dos_meses_seguidos_cerrados_avanza_al_tercero(self):
		estados = {(2025, 5): ESTADO_CERRADO, (2025, 6): ESTADO_CERRADO}
		self.assertEqual(
			resolver_periodo_para_fecha("2025-05-10", lambda a, m: estados.get((a, m))),
			(2025, 7, True),
		)

	def test_mes_declarado_avanza_al_siguiente_disponible(self):
		estados = {(2025, 8): ESTADO_DECLARADO, (2025, 9): ESTADO_EN_REVISION}
		self.assertEqual(
			resolver_periodo_para_fecha("2025-08-22", lambda a, m: estados.get((a, m))),
			(2025, 9, True),
		)

	def test_cambio_de_anio_en_diciembre(self):
		estados = {(2025, 12): ESTADO_CERRADO}
		self.assertEqual(
			resolver_periodo_para_fecha("2025-12-28", lambda a, m: estados.get((a, m))),
			(2026, 1, True),
		)


class TestTotalesCongeladosUnitarios(unittest.TestCase):
	def test_totales_aplican_descuentos_globales_y_signo_de_nota_credito(self):
		filas = [
			{
				"tipo_dte": "03",
				"total_gravada": "100.00",
				"descu_gravada": "10.00",
				"total_exenta": "20.00",
				"descu_exenta": "0.00",
				"total_no_suj": "5.00",
				"descu_no_suj": "0.00",
				"iva": "11.70",
				"iva_percibido": "0.90",
				"iva_retenido": "0.00",
				"monto_total_operacion": "126.70",
			},
			{
				"tipo_dte": "05",  # Nota de crédito: resta
				"total_gravada": "30.00",
				"descu_gravada": "0.00",
				"total_exenta": "0.00",
				"descu_exenta": "0.00",
				"total_no_suj": "0.00",
				"descu_no_suj": "0.00",
				"iva": "3.90",
				"iva_percibido": "0.00",
				"iva_retenido": "0.30",
				"monto_total_operacion": "33.90",
			},
		]
		totales = calcular_totales_dte(filas)
		self.assertEqual(totales["cantidad_dte"], 2)
		self.assertEqual(totales["total_gravado"], Decimal("60.00"))
		self.assertEqual(totales["total_exento"], Decimal("20.00"))
		self.assertEqual(totales["total_no_sujeto"], Decimal("5.00"))
		self.assertEqual(totales["iva_credito"], Decimal("7.80"))
		self.assertEqual(totales["iva_percibido"], Decimal("0.90"))
		self.assertEqual(totales["iva_retenido"], Decimal("-0.30"))
		self.assertEqual(totales["monto_total_operacion"], Decimal("92.80"))


class TestDefinicionDocTypesPeriodo(unittest.TestCase):
	def test_json_doctypes_tienen_fechas_no_futuras(self):
		hoy = date.today()
		for ruta in (RUTA_DT_PERIODO, RUTA_DT_BITACORA):
			data = json.loads(ruta.read_text(encoding="utf-8"))
			for campo in ("creation", "modified"):
				fecha = datetime.strptime(data[campo], "%Y-%m-%d %H:%M:%S.%f").date()
				self.assertLessEqual(fecha, hoy, f"{ruta.name} tiene {campo} futuro: {data[campo]}")

	def test_json_periodo_tiene_permisos_esperados(self):
		"""Mutación que detecta: quitar un rol (incluido Auxiliar KontaFlow) o dar create/write/delete a roles no autorizados en KontaFlow Periodo."""
		periodo = json.loads(RUTA_DT_PERIODO.read_text(encoding="utf-8"))
		permisos = {p["role"]: p for p in periodo["permissions"]}
		self.assertEqual(
			set(permisos),
			{"Accounts User", "Auxiliar KontaFlow", "Accounts Manager", "System Manager"},
		)
		for rol_lectura in ("Accounts User", "Auxiliar KontaFlow"):
			self.assertEqual(permisos[rol_lectura].get("read"), 1)
			self.assertEqual(permisos[rol_lectura].get("report"), 1)
			self.assertEqual(permisos[rol_lectura].get("export"), 1)
			self.assertEqual(permisos[rol_lectura].get("print"), 1)
			self.assertFalse(permisos[rol_lectura].get("create"))
			self.assertFalse(permisos[rol_lectura].get("write"))
		self.assertEqual(permisos["Accounts Manager"].get("read"), 1)
		self.assertEqual(permisos["Accounts Manager"].get("create"), 1)
		self.assertFalse(permisos["Accounts Manager"].get("write"))
		self.assertEqual(permisos["System Manager"].get("read"), 1)
		self.assertEqual(permisos["System Manager"].get("create"), 1)
		self.assertEqual(permisos["System Manager"].get("write"), 1)
		for rol, p in permisos.items():
			self.assertFalse(p.get("delete"), f"{rol} no debe tener permiso de borrado")


class TestServicioPeriodoConMocks(unittest.TestCase):
	"""Pruebas unitarias con mocks sobre ``periodo.servicio`` (sin MariaDB)."""

	def test_obtener_o_crear_periodo_con_escrituras_previas_lanza_error_y_no_revierte(self):
		externo = {
			"name": "EMP-2025-05",
			"company": "Empresa A",
			"anio": 2025,
			"mes": 5,
			"titulo": "Mayo 2025",
			"estado": ESTADO_ABIERTO,
			"fecha_inicio": date(2025, 5, 1),
			"fecha_fin": date(2025, 5, 31),
		}
		db_mock = MagicMock()
		db_mock.transaction_writes = 1
		doc_mock = MagicMock()
		doc_mock.insert.side_effect = frappe.DuplicateEntryError("KontaFlow Periodo", "EMP-2025-05")

		def leer_simulado(nombre: str, conexion_propia: bool = False):
			return externo if conexion_propia else None

		def lanzar_validacion(msg: str, *_args, **_kwargs):
			raise frappe.ValidationError(msg)

		with (
			patch.object(frappe, "db", db_mock),
			patch.object(frappe, "get_cached_value", return_value="EMP"),
			patch.object(frappe, "new_doc", return_value=doc_mock),
			patch.object(frappe, "throw", side_effect=lanzar_validacion),
			patch.object(periodo_servicio, "_", side_effect=lambda texto: texto),
			patch.object(periodo_servicio, "_leer_periodo", side_effect=leer_simulado),
		):
			with self.assertRaises(frappe.ValidationError) as cm:
				periodo_servicio.obtener_o_crear_periodo("Empresa A", 2025, 5)

		self.assertIn("Otro usuario creó el mismo período al mismo tiempo", str(cm.exception))
		db_mock.rollback.assert_not_called()

	def test_obtener_o_crear_periodo_sin_escrituras_previas_hace_rollback_tras_choque(self):
		externo = {
			"name": "EMP-2025-05",
			"company": "Empresa A",
			"anio": 2025,
			"mes": 5,
			"titulo": "Mayo 2025",
			"estado": ESTADO_ABIERTO,
			"fecha_inicio": date(2025, 5, 1),
			"fecha_fin": date(2025, 5, 31),
		}
		db_mock = MagicMock()
		db_mock.transaction_writes = 0

		def insertar_con_choque(ignore_permissions: bool = False):
			# Simula check_transaction_status incrementando transaction_writes antes del fallo SQL.
			db_mock.transaction_writes += 1
			raise frappe.DuplicateEntryError("KontaFlow Periodo", "EMP-2025-05")

		doc_mock = MagicMock()
		doc_mock.insert.side_effect = insertar_con_choque

		def leer_simulado(nombre: str, conexion_propia: bool = False):
			return externo if conexion_propia else None

		with (
			patch.object(frappe, "db", db_mock),
			patch.object(frappe, "get_cached_value", return_value="EMP"),
			patch.object(frappe, "new_doc", return_value=doc_mock),
			patch.object(periodo_servicio, "_leer_periodo", side_effect=leer_simulado),
		):
			res = periodo_servicio.obtener_o_crear_periodo("Empresa A", 2025, 5)

		self.assertEqual(res["name"], "EMP-2025-05")
		db_mock.rollback.assert_called_once()

	def test_cambiar_estado_periodo_carga_documento_con_for_update(self):
		db_mock = MagicMock()
		db_mock.get_value.return_value = "Empresa A"
		doc_mock = MagicMock()
		doc_mock.name = "EMP-2025-05"
		doc_mock.company = "Empresa A"
		doc_mock.anio = 2025
		doc_mock.mes = 5
		doc_mock.estado = ESTADO_ABIERTO
		doc_mock.congelado_en = None
		doc_mock.flags = SimpleNamespace()
		sesion_mock = SimpleNamespace(user="Administrator")

		with (
			patch.object(frappe, "db", db_mock),
			patch.object(frappe, "session", sesion_mock),
			patch.object(periodo_servicio, "_tiene_acceso", return_value=True),
			patch.object(frappe, "has_permission", return_value=True),
			patch.object(frappe, "get_doc", return_value=doc_mock) as get_doc_mock,
			patch.object(frappe, "get_roles", return_value=["System Manager"]),
			patch.object(periodo_servicio, "nowdate", return_value="2025-12-01"),
			patch.object(periodo_servicio, "now_datetime", return_value=datetime(2025, 12, 1, 10, 0, 0)),
		):
			periodo_servicio.cambiar_estado_periodo("EMP-2025-05", ESTADO_EN_REVISION)

		get_doc_mock.assert_called_once_with("KontaFlow Periodo", "EMP-2025-05", for_update=True)


class TestEliminarArchivoHuerfano(unittest.TestCase):
	"""Pruebas directas de periodo/servicio._eliminar_archivo_huerfano (KF-M3)."""

	def test_no_borra_si_otro_file_referencia_la_misma_url(self):
		"""Mutación que detecta: borrar en disco sin comprobar si otro File referencia la misma URL."""
		with tempfile.TemporaryDirectory() as tmpdir:
			ruta = Path(tmpdir) / "libro_definitivo.xlsx"
			ruta.write_bytes(b"contenido")
			db_mock = MagicMock()
			db_mock.exists.return_value = "FILE-OTRO"
			with patch.object(frappe, "db", db_mock):
				periodo_servicio._eliminar_archivo_huerfano(
					str(ruta),
					"/private/files/libro_definitivo.xlsx",
					"EMP-2025-04",
				)
			self.assertTrue(ruta.is_file())
			db_mock.exists.assert_called_once_with(
				"File", {"file_url": "/private/files/libro_definitivo.xlsx"}
			)

	def test_registra_error_y_no_lanza_si_falla_al_borrar(self):
		"""Mutación que detecta: propagar el OSError ocultando la excepción original o no registrar el error."""
		with tempfile.TemporaryDirectory() as tmpdir:
			ruta = Path(tmpdir) / "libro_definitivo.xlsx"
			ruta.write_bytes(b"contenido")
			db_mock = MagicMock()
			db_mock.exists.return_value = None
			with (
				patch.object(frappe, "db", db_mock),
				patch.object(Path, "unlink", side_effect=OSError("Permiso denegado")),
				patch.object(frappe, "log_error") as mock_log,
				patch.object(frappe, "get_traceback", return_value="Traceback simulado"),
			):
				periodo_servicio._eliminar_archivo_huerfano(
					str(ruta),
					"/private/files/libro_definitivo.xlsx",
					"EMP-2025-04",
				)
			mock_log.assert_called_once_with(
				title="Error al eliminar archivo huérfano de período (EMP-2025-04)",
				message="Traceback simulado",
			)

	def test_sin_ruta_no_hace_nada(self):
		"""Mutación que detecta: consultar la base o intentar operar sobre Path cuando ruta es vacía o None."""
		db_mock = MagicMock()
		with (
			patch.object(frappe, "db", db_mock),
			patch.object(frappe, "log_error") as mock_log,
		):
			periodo_servicio._eliminar_archivo_huerfano(None, "/private/files/x.xlsx", "EMP-2025-04")
			periodo_servicio._eliminar_archivo_huerfano("", "/private/files/x.xlsx", "EMP-2025-04")
		db_mock.exists.assert_not_called()
		mock_log.assert_not_called()


if __name__ == "__main__":
	unittest.main()
