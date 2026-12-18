"""Pruebas unitarias puras (sin MariaDB) de los ajustes de KF-M2."""

from __future__ import annotations

import ast
import datetime
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe

from kontaflow_sv.bandeja.reglas import MENSAJE_CONFLICTO_CONCURRENTE
from kontaflow_sv.ingesta.dte_compra import _PERFILES_POR_TIPO
from kontaflow_sv.kontaflow_sv.doctype.kontaflow_dte_compra.kontaflow_dte_compra import _firma
from kontaflow_sv.periodo import servicio as periodo_servicio

RAIZ_APP = Path(__file__).resolve().parents[1]


def _frappe_falso_periodo():
	"""Construye un doble mínimo de ``frappe`` para pruebas puras de ``periodo.servicio``."""

	def _throw(msg, exc=frappe.ValidationError, title=None):
		raise exc(str(msg))

	db = SimpleNamespace(
		sql=MagicMock(),
		rollback=MagicMock(),
		savepoint=MagicMock(),
	)
	return SimpleNamespace(
		ValidationError=frappe.ValidationError,
		PermissionError=frappe.PermissionError,
		QueryDeadlockError=frappe.QueryDeadlockError,
		db=db,
		session=SimpleNamespace(user="manager@example.com"),
		get_roles=MagicMock(return_value=["Accounts Manager"]),
		throw=_throw,
		log_error=MagicMock(),
		get_traceback=MagicMock(return_value="Traceback simulado"),
	)


class TestBloqueoPeriodoIngestaUnitarias(unittest.TestCase):
	"""Decisión 1: la ingesta bloquea el período con FOR UPDATE, reasigna si cerró y convierte 1020."""

	def test_bloquea_con_for_update_y_devuelve_periodo_abierto(self):
		"""Mutación que detecta: omitir la lectura bloqueante FOR UPDATE en asignar_periodo_para_dte."""
		ff = _frappe_falso_periodo()
		ff.db.sql.return_value = [{"name": "EMP-2025-03", "estado": "Abierto"}]

		with (
			patch.object(periodo_servicio, "frappe", ff),
			patch.object(periodo_servicio, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(periodo_servicio, "_estado_periodo_existente", return_value="Abierto"),
			patch.object(
				periodo_servicio,
				"obtener_o_crear_periodo",
				return_value={"name": "EMP-2025-03", "estado": "Abierto"},
			),
		):
			nombre, fuera = periodo_servicio.asignar_periodo_para_dte("Empresa A", "2025-03-10")

		self.assertEqual(nombre, "EMP-2025-03")
		self.assertFalse(fuera)
		ff.db.sql.assert_called_once()
		consulta = ff.db.sql.call_args[0][0]
		self.assertIn("FOR UPDATE", consulta)

	def test_reasigna_al_siguiente_periodo_cuando_el_bloqueado_ya_esta_cerrado(self):
		"""Mutación que detecta: no revalidar el estado bloqueado o volver a leer la instantánea vieja."""
		ff = _frappe_falso_periodo()

		# Simula REPEATABLE READ sin snapshot isolation: la lectura sin bloqueo sigue viendo
		# marzo en "En revisión", pero la lectura bloqueante (FOR UPDATE) revela "Cerrado".
		def _estado_sin_bloqueo(_company, anio, mes):
			return "En revisión" if (anio, mes) == (2025, 3) else None

		def _obtener_o_crear(_company, anio, mes):
			return {"name": f"EMP-{anio:04d}-{mes:02d}", "estado": "Abierto"}

		def _sql_bloqueo(_query, params, as_dict=False):
			if params["name"] == "EMP-2025-03":
				return [{"name": "EMP-2025-03", "estado": "Cerrado"}]
			return [{"name": "EMP-2025-04", "estado": "Abierto"}]

		ff.db.sql.side_effect = _sql_bloqueo

		with (
			patch.object(periodo_servicio, "frappe", ff),
			patch.object(periodo_servicio, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(periodo_servicio, "_estado_periodo_existente", side_effect=_estado_sin_bloqueo),
			patch.object(periodo_servicio, "obtener_o_crear_periodo", side_effect=_obtener_o_crear),
		):
			nombre, fuera = periodo_servicio.asignar_periodo_para_dte("Empresa A", "2025-03-10")

		self.assertEqual(nombre, "EMP-2025-04")
		self.assertTrue(fuera)
		self.assertEqual(ff.db.sql.call_count, 2)

	def test_reasigna_al_siguiente_periodo_cuando_el_bloqueado_ya_esta_declarado(self):
		"""Mutación que detecta: permitir ingesta en un período que pasó a «Declarado»."""
		ff = _frappe_falso_periodo()

		def _obtener_o_crear(_company, anio, mes):
			return {"name": f"EMP-{anio:04d}-{mes:02d}", "estado": "Abierto"}

		def _sql_bloqueo(_query, params, as_dict=False):
			if params["name"] == "EMP-2025-03":
				return [{"name": "EMP-2025-03", "estado": "Declarado"}]
			return [{"name": "EMP-2025-04", "estado": "En revisión"}]

		ff.db.sql.side_effect = _sql_bloqueo

		with (
			patch.object(periodo_servicio, "frappe", ff),
			patch.object(periodo_servicio, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(periodo_servicio, "_estado_periodo_existente", return_value="En revisión"),
			patch.object(periodo_servicio, "obtener_o_crear_periodo", side_effect=_obtener_o_crear),
		):
			nombre, fuera = periodo_servicio.asignar_periodo_para_dte("Empresa A", "2025-03-10")

		self.assertEqual(nombre, "EMP-2025-04")
		self.assertTrue(fuera)

	def test_error_1020_en_bloqueo_se_convierte_en_conflicto_concurrente_con_rollback(self):
		"""Mutación que detecta: no capturar QueryDeadlockError (1020) o no revertir la transacción."""
		ff = _frappe_falso_periodo()
		ff.db.sql.side_effect = frappe.QueryDeadlockError("Record has changed since last read")

		with (
			patch.object(periodo_servicio, "frappe", ff),
			patch.object(periodo_servicio, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(periodo_servicio, "_estado_periodo_existente", return_value="En revisión"),
			patch.object(
				periodo_servicio,
				"obtener_o_crear_periodo",
				return_value={"name": "EMP-2025-03", "estado": "En revisión"},
			),
		):
			with self.assertRaises(frappe.ValidationError) as ctx:
				periodo_servicio.asignar_periodo_para_dte("Empresa A", "2025-03-10")

		self.assertEqual(str(ctx.exception), MENSAJE_CONFLICTO_CONCURRENTE)
		self.assertIn("Intente de nuevo", str(ctx.exception))
		ff.db.rollback.assert_called_once()

	def test_agota_max_intentos_y_lanza_error_claro_en_usted(self):
		"""Mutación que detecta: no limitar los reintentos o devolver un error sin trato en «usted»."""
		ff = _frappe_falso_periodo()

		def _obtener_o_crear(_company, anio, mes):
			return {"name": f"EMP-{anio:04d}-{mes:02d}", "estado": "Cerrado"}

		ff.db.sql.return_value = [{"name": "EMP-2025-03", "estado": "Cerrado"}]

		with (
			patch.object(periodo_servicio, "frappe", ff),
			patch.object(periodo_servicio, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(periodo_servicio, "_estado_periodo_existente", return_value="En revisión"),
			patch.object(periodo_servicio, "obtener_o_crear_periodo", side_effect=_obtener_o_crear),
		):
			with self.assertRaises(frappe.ValidationError) as ctx:
				periodo_servicio.asignar_periodo_para_dte("Empresa A", "2025-03-10", max_intentos=3)

		self.assertEqual(ff.db.sql.call_count, 3)
		self.assertIn("Intente de nuevo", str(ctx.exception))


class TestMensajesYRollbackPeriodoUnitarias(unittest.TestCase):
	"""Decisión 4: mensaje de conflicto extraíble para traducción y log_error si falla rollback."""

	def test_constante_de_clasificacion_coincide_con_el_mensaje_al_usuario(self):
		"""Las pruebas y el trabajador concurrente clasifican el conflicto con la constante de
		``bandeja.reglas``; debe ser el mismo texto que ve el usuario."""
		with patch.object(periodo_servicio, "_", side_effect=lambda texto: texto):
			self.assertEqual(periodo_servicio.mensaje_conflicto_concurrente(), MENSAJE_CONFLICTO_CONCURRENTE)

	def test_mensaje_conflicto_concurrente_usa_literal_dentro_de_guion_bajo(self):
		"""Mutación que detecta: volver a llamar _(MENSAJE_CONFLICTO_CONCURRENTE) con una variable."""
		archivos = [
			RAIZ_APP / "periodo" / "servicio.py",
			RAIZ_APP / "bandeja" / "servicio.py",
		]
		literales_en_traduccion: list[str] = []
		for ruta in archivos:
			arbol = ast.parse(ruta.read_text(encoding="utf-8"))
			for nodo in ast.walk(arbol):
				if (
					isinstance(nodo, ast.Call)
					and isinstance(nodo.func, ast.Name)
					and nodo.func.id == "_"
					and nodo.args
				):
					arg0 = nodo.args[0]
					if isinstance(arg0, ast.Name):
						self.assertNotEqual(
							arg0.id,
							"MENSAJE_CONFLICTO_CONCURRENTE",
							f"{ruta} pasa la variable MENSAJE_CONFLICTO_CONCURRENTE a _()",
						)
					elif isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
						literales_en_traduccion.append(arg0.value)

		self.assertIn(MENSAJE_CONFLICTO_CONCURRENTE, literales_en_traduccion)

	def test_cambiar_estado_periodo_registra_log_error_si_falla_rollback_al_savepoint(self):
		"""Mutación que detecta: silenciar con pass un fallo de rollback al savepoint."""
		ff = _frappe_falso_periodo()
		ff.db.rollback.side_effect = RuntimeError("SAVEPOINT no existe")

		doc = SimpleNamespace(
			name="EMP-2025-03",
			company="Empresa A",
			anio=2025,
			mes=3,
			estado="Abierto",
			congelado_en=None,
			flags=SimpleNamespace(),
			append=MagicMock(),
			save=MagicMock(side_effect=ValueError("Error original al guardar")),
		)

		with (
			patch.object(periodo_servicio, "frappe", ff),
			patch.object(periodo_servicio, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(periodo_servicio, "_cargar_periodo_autorizado", return_value=doc),
			patch.object(periodo_servicio, "validar_transicion", return_value=""),
			patch.object(periodo_servicio, "getdate", return_value=datetime.date(2025, 4, 1)),
			patch.object(periodo_servicio, "nowdate", return_value="2025-04-01"),
			patch.object(periodo_servicio, "now_datetime", return_value=datetime.datetime(2025, 4, 1, 10, 0)),
		):
			with self.assertRaises(ValueError) as ctx:
				periodo_servicio.cambiar_estado_periodo("EMP-2025-03", "En revisión")

		self.assertEqual(str(ctx.exception), "Error original al guardar")
		ff.log_error.assert_called_once()
		self.assertIn("EMP-2025-03", ff.log_error.call_args.kwargs["title"])


class TestDocTypesPeriodoYDTEUnitarias(unittest.TestCase):
	"""Decisiones 5 y 6: metadatos JSON de KontaFlow Periodo y KontaFlow DTE Compra."""

	def test_kontaflow_periodo_campos_clave_son_set_only_once_y_modified_real(self):
		"""Mutación que detecta: quitar set_only_once de company/anio/mes o usar fecha futura."""
		ruta = RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_periodo" / "kontaflow_periodo.json"
		meta = json.loads(ruta.read_text(encoding="utf-8"))
		por_campo = {f["fieldname"]: f for f in meta["fields"]}

		for campo in ("company", "anio", "mes"):
			self.assertEqual(
				por_campo[campo].get("set_only_once"),
				1,
				f"El campo {campo} debe tener set_only_once = 1",
			)

		modified = datetime.datetime.strptime(meta["modified"], "%Y-%m-%d %H:%M:%S.%f")
		self.assertLessEqual(modified, datetime.datetime.now())

	def test_kontaflow_dte_compra_tipo_dte_es_select_con_los_cuatro_tipos_de_ingesta(self):
		"""Mutación que detecta: dejar tipo_dte como Data, omitir un tipo aceptado, alterar permisos del DocType (p. ej. quitar Auxiliar KontaFlow o darle write/delete) o usar fecha futura."""
		ruta = RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_dte_compra" / "kontaflow_dte_compra.json"
		meta = json.loads(ruta.read_text(encoding="utf-8"))
		por_campo = {f["fieldname"]: f for f in meta["fields"]}
		campo_tipo = por_campo["tipo_dte"]

		self.assertEqual(campo_tipo["fieldtype"], "Select")
		self.assertEqual(campo_tipo.get("in_standard_filter"), 1)
		opciones = [op for op in (campo_tipo.get("options") or "").splitlines() if op]
		self.assertEqual(opciones, ["03", "05", "06", "14"])
		self.assertEqual(set(opciones), set(_PERFILES_POR_TIPO.keys()))

		permisos = {p["role"]: p for p in meta["permissions"]}
		self.assertEqual(
			set(permisos),
			{"Accounts Manager", "Accounts User", "Auxiliar KontaFlow", "System Manager"},
		)
		for rol in ("Accounts Manager", "Accounts User", "Auxiliar KontaFlow"):
			self.assertEqual(permisos[rol].get("read"), 1)
			self.assertEqual(permisos[rol].get("create"), 1)
			self.assertEqual(permisos[rol].get("report"), 1)
			self.assertEqual(permisos[rol].get("export"), 1)
			self.assertEqual(permisos[rol].get("print"), 1)
			self.assertFalse(permisos[rol].get("write"))
			self.assertFalse(permisos[rol].get("delete"))
		self.assertEqual(permisos["System Manager"].get("read"), 1)
		self.assertFalse(permisos["System Manager"].get("delete"))

		modified = datetime.datetime.strptime(meta["modified"], "%Y-%m-%d %H:%M:%S.%f")
		self.assertLessEqual(modified, datetime.datetime.now())

	def test_firma_inmutabilidad_conserva_tipo_dte_como_cadena(self):
		"""Mutación que detecta: excluir tipo_dte de _firma o alterar su serialización."""
		for tipo in ("03", "05", "06", "14"):
			doc = SimpleNamespace(
				as_dict=lambda no_nulls=False, t=tipo: {
					"name": "EMP-UUID",
					"tipo_dte": t,
					"codigo_generacion": "UUID",
					"estado": "Recibido",
					"periodo": "EMP-2025-03",
					"fuera_de_periodo": 0,
					"bitacora": [],
				}
			)
			firma = json.loads(_firma(doc))
			self.assertEqual(firma["tipo_dte"], tipo)
			self.assertNotIn("estado", firma)


class TestFrontendMensajesYSubidaUnitarias(unittest.TestCase):
	"""Decisiones 2 y 3: helper compartido de _server_messages y lectura fallida en subida web."""

	def test_helper_mensajes_servidor_registrado_en_hooks_y_usado_en_descargas(self):
		"""Mutación que detecta: pasar _server_messages sin decodificar a frappe.msgprint o no incluir el JS."""
		# Se lee el valor del hook, no el texto de la línea: desde KF-05-6.2 app_include_js es una lista.
		hooks: dict = {}
		exec((RAIZ_APP / "hooks.py").read_text(encoding="utf-8"), hooks)
		incluidos = hooks["app_include_js"]
		if isinstance(incluidos, str):
			incluidos = [incluidos]
		self.assertIn("/assets/kontaflow_sv/js/mensajes_servidor.js", incluidos)

		helper = (RAIZ_APP / "public" / "js" / "mensajes_servidor.js").read_text(encoding="utf-8")
		self.assertIn("kontaflow.decodificar_mensajes_servidor", helper)
		self.assertIn("kontaflow.mostrar_mensajes_servidor", helper)
		self.assertIn("JSON.parse", helper)
		self.assertIn("entrada.message", helper)
		self.assertIn("frappe.msgprint", helper)

		for ruta in (
			RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_dte_compra" / "kontaflow_dte_compra.js",
			RAIZ_APP / "public" / "js" / "libro_compras.js",
		):
			texto = ruta.read_text(encoding="utf-8")
			self.assertIn("kontaflow.mostrar_mensajes_servidor(", texto, f"Falta usar helper en {ruta}")
			self.assertNotIn(
				"{ message: mensajes }",
				texto,
				f"{ruta} todavía pasa la lista sin decodificar a frappe.msgprint",
			)

	def test_subir_dte_compra_maneja_fallo_de_lectura_local_por_archivo(self):
		"""Mutación que detecta: dejar arrayBuffer() sin try/catch o desalinear tanda con respuesta.

		Desde KF-13.1a la lógica de subida vive en el JS compartido por compras y ventas.
		"""
		ruta = RAIZ_APP / "public" / "js" / "subida_dte.js"
		texto = ruta.read_text(encoding="utf-8")

		self.assertIn("No se pudo leer el archivo desde su equipo.", texto)
		self.assertIn("await item.archivo.arrayBuffer()", texto)
		self.assertIn("const enviados = [];", texto)
		self.assertIn("if (!enviados.length)", texto)
		self.assertIn("enviados.forEach((item, pos) =>", texto)


if __name__ == "__main__":
	unittest.main()
