"""Pruebas unitarias (sin base de datos) del espacio de trabajo por empresa (KF-29.2)."""

from __future__ import annotations

import ast
import inspect
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
from frappe.utils import CallbackManager

from kontaflow_sv.anexos_f07.renta import CAMPO_RENTA_TIPO_INGRESO
from kontaflow_sv.configuracion.registro_campos import CAMPOS_KF_VIGENTES, nombres_kf_obsoletos
from kontaflow_sv.usuarios import espacio as espacio_mod
from kontaflow_sv.usuarios.reglas import ROL_AUXILIAR
from kontaflow_sv.usuarios.reglas_espacio import (
	CAMPO_COLOR_EMPRESA,
	CLAVE_DEFAULT_COMPANY_ERPNEXT,
	CLAVE_DEFAULT_EMPRESA,
	CLAVE_DEFAULT_PERIODO,
	CLAVES_PALETA,
	DOCTYPES_ESPACIO,
	EVENTO_CONTEXTO_TRABAJO,
	PALETA_EMPRESAS,
	condicion_permiso_empresa,
	construir_contexto_trabajo,
	contraste_wcag,
	elegir_color_libre,
	origen_valido,
)


def _escapar_sql_prueba(valor: str) -> str:
	return "'" + valor.replace("\\", "\\\\").replace("'", "''") + "'"


class TestPaletaYColorEmpresa(unittest.TestCase):
	def test_paleta_tiene_ocho_colores_con_contraste_aa(self):
		self.assertEqual(len(PALETA_EMPRESAS), 8)
		self.assertEqual(len(CLAVES_PALETA), 8)
		for clave, colores in PALETA_EMPRESAS.items():
			with self.subTest(color=clave):
				ratio = contraste_wcag(colores["fondo"], colores["texto"])
				self.assertGreaterEqual(
					ratio,
					4.5,
					f"El color {clave!r} ({colores['fondo']} sobre {colores['texto']}) "
					f"tiene contraste {ratio:.2f}:1 (< 4.5:1 AA).",
				)

	def test_elegir_color_libre_primero_libre(self):
		self.assertEqual(elegir_color_libre([]), CLAVES_PALETA[0])
		self.assertEqual(elegir_color_libre([CLAVES_PALETA[0]]), CLAVES_PALETA[1])
		self.assertEqual(
			elegir_color_libre([CLAVES_PALETA[0], CLAVES_PALETA[2], None, "Invalido"]),
			CLAVES_PALETA[1],
		)

	def test_elegir_color_libre_todos_usados_devuelve_menos_usado(self):
		todos = list(CLAVES_PALETA)
		# Todos usados una vez excepto el último usado una vez y los demás dos veces.
		usados = [*todos, *CLAVES_PALETA[:-1]]
		self.assertEqual(elegir_color_libre(usados), CLAVES_PALETA[-1])

	def test_elegir_color_libre_empate_devuelve_primero_de_paleta(self):
		# Todos usados exactamente una vez -> empate total -> primero de la paleta.
		self.assertEqual(elegir_color_libre(CLAVES_PALETA), CLAVES_PALETA[0])

		# Dos empatados en mínimo (1 uso) frente a los demás con 2 usos -> el primero de la paleta entre ellos.
		usados = [
			*CLAVES_PALETA,
			*(c for c in CLAVES_PALETA if c not in (CLAVES_PALETA[2], CLAVES_PALETA[5])),
		]
		self.assertEqual(elegir_color_libre(usados), CLAVES_PALETA[2])


class TestContextoTrabajoPuro(unittest.TestCase):
	def setUp(self):
		self.emp_a = {"company": "Empresa A, S.A.", "color": CLAVES_PALETA[0]}
		self.emp_b = {"company": "Empresa B, S.A.", "color": CLAVES_PALETA[1]}

	def test_constantes_reservadas_declaradas(self):
		self.assertEqual(CLAVE_DEFAULT_EMPRESA, "kf_empresa_trabajo")
		self.assertEqual(CLAVE_DEFAULT_PERIODO, "kf_periodo_trabajo")

	def test_administrator_no_tiene_empresa_ni_requiere_eleccion(self):
		ctx = construir_contexto_trabajo("Administrator", "Empresa A, S.A.", [self.emp_a, self.emp_b])
		self.assertIsNone(ctx["company"])
		self.assertIsNone(ctx["color"])
		self.assertIn("periodo", ctx)
		self.assertIsNone(ctx["periodo"])
		self.assertFalse(ctx["requiere_eleccion"])
		self.assertEqual(len(ctx["empresas"]), 2)

	def test_sin_guardar_y_una_empresa_se_fija_sola(self):
		ctx = construir_contexto_trabajo("contador@despacho.sv", None, [self.emp_a])
		self.assertEqual(ctx["company"], "Empresa A, S.A.")
		self.assertEqual(ctx["color"], CLAVES_PALETA[0])
		self.assertIn("periodo", ctx)
		self.assertIsNone(ctx["periodo"])
		self.assertFalse(ctx["requiere_eleccion"])

	def test_sin_guardar_y_varias_empresas_requiere_eleccion(self):
		ctx = construir_contexto_trabajo("contador@despacho.sv", None, [self.emp_a, self.emp_b])
		self.assertIsNone(ctx["company"])
		self.assertIsNone(ctx["color"])
		self.assertIn("periodo", ctx)
		self.assertIsNone(ctx["periodo"])
		self.assertTrue(ctx["requiere_eleccion"])

	def test_guardada_accesible_se_conserva(self):
		ctx = construir_contexto_trabajo(
			"contador@despacho.sv",
			"Empresa B, S.A.",
			[self.emp_a, self.emp_b],
		)
		self.assertEqual(ctx["company"], "Empresa B, S.A.")
		self.assertEqual(ctx["color"], CLAVES_PALETA[1])
		self.assertIn("periodo", ctx)
		self.assertIsNone(ctx["periodo"])
		self.assertFalse(ctx["requiere_eleccion"])

	def test_guardada_sin_acceso_se_trata_como_vacia(self):
		# Guardada C ya no accesible, con varias disponibles -> None y requiere_eleccion=True.
		ctx = construir_contexto_trabajo(
			"contador@despacho.sv",
			"Empresa C, S.A.",
			[self.emp_a, self.emp_b],
		)
		self.assertIsNone(ctx["company"])
		self.assertIsNone(ctx["color"])
		self.assertIn("periodo", ctx)
		self.assertIsNone(ctx["periodo"])
		self.assertTrue(ctx["requiere_eleccion"])

		# Guardada C ya no accesible, con una sola disponible -> se fija esa empresa.
		ctx_una = construir_contexto_trabajo("contador@despacho.sv", "Empresa C, S.A.", [self.emp_a])
		self.assertEqual(ctx_una["company"], "Empresa A, S.A.")
		self.assertEqual(ctx_una["color"], CLAVES_PALETA[0])
		self.assertIsNone(ctx_una["periodo"])
		self.assertFalse(ctx_una["requiere_eleccion"])


class TestCondicionPermisoEmpresa(unittest.TestCase):
	def test_escapa_comilla_simple_en_nombre_empresa(self):
		for doctype in DOCTYPES_ESPACIO:
			with self.subTest(doctype=doctype):
				cond = condicion_permiso_empresa(doctype, "O'Brien, S.A. de C.V.", _escapar_sql_prueba)
				self.assertEqual(
					cond,
					f"`tab{doctype}`.`company` = 'O''Brien, S.A. de C.V.'",
				)

	def test_vacio_sin_empresa_o_doctype_ajeno(self):
		self.assertEqual(condicion_permiso_empresa("KontaFlow DTE Compra", None, _escapar_sql_prueba), "")
		self.assertEqual(condicion_permiso_empresa("KontaFlow DTE Compra", "", _escapar_sql_prueba), "")
		self.assertEqual(condicion_permiso_empresa("Purchase Invoice", "Empresa A", _escapar_sql_prueba), "")

	def test_porcentaje_en_nombre_empresa_no_se_duplica(self):
		def _escape_como_frappe(valor: str, percent: bool = True) -> str:
			escapado = valor.replace("\\", "\\\\").replace("'", "''")
			if percent:
				escapado = escapado.replace("%", "%%")
			return f"'{escapado}'"

		db_falso = SimpleNamespace(escape=_escape_como_frappe)
		with (
			patch.object(espacio_mod, "empresa_trabajo_actual", return_value="100% Café"),
			patch.object(espacio_mod.frappe, "db", db_falso),
		):
			cond = espacio_mod.permission_query_conditions("contador@despacho.sv", "KontaFlow DTE Compra")

		self.assertEqual(cond, "`tabKontaFlow DTE Compra`.`company` = '100% Café'")
		self.assertNotIn("%%", cond)


def _db_falso(**atributos) -> SimpleNamespace:
	"""``frappe.db`` mínimo, con las colas reales de Frappe para después de confirmar o revertir."""
	return SimpleNamespace(after_commit=CallbackManager(), after_rollback=CallbackManager(), **atributos)


class TestEspacioTrabajoUnitario(unittest.TestCase):
	def test_boot_session_activa_flags_commit_solo_si_escribe_defaults(self):
		"""Punto A: flags.commit se activa tras boot_session con escritura; sin escritura, no."""
		usuario = "contador@despacho.sv"
		emp_a = [{"company": "Empresa A", "color": CLAVES_PALETA[0]}]

		local_falso = SimpleNamespace(flags=frappe._dict())
		db_falso = _db_falso(commit=MagicMock(side_effect=AssertionError("No debe llamar commit()")))
		defaults_falso = SimpleNamespace(set_user_default=MagicMock())
		session_falso = SimpleNamespace(user=usuario)

		with (
			patch.object(espacio_mod.frappe, "local", local_falso),
			patch.object(espacio_mod.frappe, "db", db_falso),
			patch.object(espacio_mod.frappe, "defaults", defaults_falso, create=True),
			patch.object(espacio_mod.frappe, "session", session_falso),
			patch.object(espacio_mod, "_usuario_tiene_rol_app", return_value=True),
			patch.object(espacio_mod, "_empresas_accesibles_usuario", return_value=emp_a),
			patch.object(espacio_mod, "_leer_empresa_trabajo_guardada", return_value=None),
		):
			bootinfo = frappe._dict(user=frappe._dict(defaults={}))
			espacio_mod.boot_session(bootinfo)

		self.assertTrue(local_falso.flags.get("commit"))
		self.assertEqual(defaults_falso.set_user_default.call_count, 2)
		db_falso.commit.assert_not_called()

		# Sin escritura (default ya guardado): flags.commit no se activa.
		local_falso2 = SimpleNamespace(flags=frappe._dict())
		defaults_falso2 = SimpleNamespace(set_user_default=MagicMock())
		with (
			patch.object(espacio_mod.frappe, "local", local_falso2),
			patch.object(espacio_mod.frappe, "defaults", defaults_falso2, create=True),
			patch.object(espacio_mod.frappe, "session", session_falso),
			patch.object(espacio_mod, "_usuario_tiene_rol_app", return_value=True),
			patch.object(espacio_mod, "_empresas_accesibles_usuario", return_value=emp_a),
			patch.object(espacio_mod, "_leer_empresa_trabajo_guardada", return_value="Empresa A"),
		):
			bootinfo2 = frappe._dict(user=frappe._dict(defaults={}))
			espacio_mod.boot_session(bootinfo2)

		self.assertFalse(local_falso2.flags.get("commit"))
		defaults_falso2.set_user_default.assert_not_called()

	def test_fijar_empresa_trabajo_publica_realtime_con_periodo_y_after_commit(self):
		"""Punto B: publish_realtime lleva contexto completo (con periodo), user propio y after_commit=True."""
		usuario = "contador@despacho.sv"
		ctx_esperado = {
			"company": "Empresa A",
			"color": CLAVES_PALETA[0],
			"periodo": None,
			"requiere_eleccion": False,
			"empresas": [{"company": "Empresa A", "color": CLAVES_PALETA[0]}],
		}
		defaults_falso = SimpleNamespace(set_user_default=MagicMock())
		session_falso = SimpleNamespace(user=usuario)
		publish_mock = MagicMock()

		with (
			patch.object(espacio_mod.frappe, "session", session_falso),
			patch.object(espacio_mod.frappe, "defaults", defaults_falso, create=True),
			patch.object(espacio_mod.frappe, "db", _db_falso()),
			patch.object(espacio_mod.frappe, "publish_realtime", publish_mock),
			patch.object(espacio_mod, "_usuario_tiene_rol_app", return_value=True),
			patch.object(espacio_mod, "_tiene_acceso", return_value=True),
			patch.object(espacio_mod, "contexto_trabajo", return_value=ctx_esperado),
		):
			res = espacio_mod.fijar_empresa_trabajo("Empresa A")

		self.assertEqual(res, ctx_esperado)
		self.assertIn("periodo", res)
		self.assertIsNone(res["periodo"])
		defaults_falso.set_user_default.assert_any_call(CLAVE_DEFAULT_EMPRESA, "Empresa A", user=usuario)
		defaults_falso.set_user_default.assert_any_call(
			CLAVE_DEFAULT_COMPANY_ERPNEXT, "Empresa A", user=usuario
		)
		publish_mock.assert_called_once_with(
			EVENTO_CONTEXTO_TRABAJO,
			ctx_esperado,
			user=usuario,
			after_commit=True,
		)

	def test_guardar_empresa_limpia_cache_al_confirmar_y_al_revertir_antes_del_evento(self):
		"""Al fijar la empresa y al persistir la única, la caché se limpia tras commit o rollback."""
		usuario = "contador@despacho.sv"
		empresas = [{"company": "Empresa A", "color": None}]

		def _fijar():
			espacio_mod.fijar_empresa_trabajo("Empresa A")

		def _persistir_unica():
			espacio_mod.contexto_trabajo(usuario, persistir_unica=True)

		for operacion in (_fijar, _persistir_unica):
			with self.subTest(operacion=operacion.__name__):
				pasos: list[str] = []
				db_falso = _db_falso()

				def _escribir(clave, valor, user=None, db=db_falso, pasos=pasos):
					# Como Frappe: el propio guardado encola la publicación de eventos.
					db.after_commit.add(lambda: pasos.append("evento"))

				defaults_falso = SimpleNamespace(
					set_user_default=_escribir,
					clear_defaults_cache=lambda user, pasos=pasos: pasos.append(f"limpiar {user}"),
				)
				with (
					patch.object(espacio_mod.frappe, "local", SimpleNamespace(flags=frappe._dict())),
					patch.object(espacio_mod.frappe, "session", SimpleNamespace(user=usuario)),
					patch.object(espacio_mod.frappe, "defaults", defaults_falso, create=True),
					patch.object(espacio_mod.frappe, "db", db_falso),
					patch.object(espacio_mod.frappe, "publish_realtime", MagicMock()),
					patch.object(espacio_mod, "_usuario_tiene_rol_app", return_value=True),
					patch.object(espacio_mod, "_tiene_acceso", return_value=True),
					patch.object(espacio_mod, "_empresas_accesibles_usuario", return_value=empresas),
					patch.object(espacio_mod, "_leer_empresa_trabajo_guardada", return_value=None),
				):
					operacion()
					self.assertEqual(pasos, [])
					db_falso.after_commit.run()
					self.assertEqual(pasos, [f"limpiar {usuario}", "evento", "evento"])
					pasos.clear()
					db_falso.after_rollback.run()
					self.assertEqual(pasos, [f"limpiar {usuario}"])

	def test_empresa_guardada_se_lee_de_la_base_y_no_de_la_cache(self):
		usuario = "contador@despacho.sv"
		db_falso = _db_falso(get_value=MagicMock(return_value=" Empresa B "))
		defaults_falso = SimpleNamespace(
			get_defaults_for=MagicMock(return_value={CLAVE_DEFAULT_EMPRESA: "Empresa A"})
		)
		with (
			patch.object(espacio_mod.frappe, "db", db_falso),
			patch.object(espacio_mod.frappe, "defaults", defaults_falso, create=True),
		):
			self.assertEqual(espacio_mod._leer_empresa_trabajo_guardada(usuario), "Empresa B")
			self.assertIsNone(espacio_mod._leer_empresa_trabajo_guardada("Administrator"))

		db_falso.get_value.assert_called_once_with(
			"DefaultValue",
			{"parent": usuario, "defkey": CLAVE_DEFAULT_EMPRESA},
			"defvalue",
			order_by="creation desc",
		)

	def test_origen_valido_solo_acepta_identificador_corto(self):
		for valido in ("a", "Zx9", "a" * 40):
			with self.subTest(origen=valido):
				self.assertTrue(origen_valido(valido))
		for invalido in ("", "a" * 41, "a b", "a\n", "<b>", "ñ", None, 5, ["a"]):
			with self.subTest(origen=invalido):
				self.assertFalse(origen_valido(invalido))

	def test_fijar_empresa_trabajo_devuelve_origen_solo_en_el_evento(self):
		"""El evento lleva el identificador de la pestaña; la respuesta conserva su contrato."""
		usuario = "contador@despacho.sv"
		ctx = {"company": "Empresa A", "periodo": None}
		publish_mock = MagicMock()

		with (
			patch.object(espacio_mod.frappe, "session", SimpleNamespace(user=usuario)),
			patch.object(
				espacio_mod.frappe, "defaults", SimpleNamespace(set_user_default=MagicMock()), create=True
			),
			patch.object(espacio_mod.frappe, "db", _db_falso()),
			patch.object(espacio_mod.frappe, "publish_realtime", publish_mock),
			patch.object(espacio_mod, "_usuario_tiene_rol_app", return_value=True),
			patch.object(espacio_mod, "_tiene_acceso", return_value=True),
			patch.object(espacio_mod, "contexto_trabajo", return_value=ctx),
		):
			res = espacio_mod.fijar_empresa_trabajo("Empresa A", origen="pestana1")

		self.assertEqual(res, {"company": "Empresa A", "periodo": None})
		publish_mock.assert_called_once_with(
			EVENTO_CONTEXTO_TRABAJO,
			{"company": "Empresa A", "periodo": None, "origen": "pestana1"},
			user=usuario,
			after_commit=True,
		)

	def test_fijar_empresa_trabajo_rechaza_origen_no_valido_sin_guardar(self):
		defaults_falso = SimpleNamespace(set_user_default=MagicMock())
		publish_mock = MagicMock()

		with (
			patch.object(espacio_mod.frappe, "session", SimpleNamespace(user="contador@despacho.sv")),
			patch.object(espacio_mod.frappe, "defaults", defaults_falso, create=True),
			patch.object(espacio_mod.frappe, "db", _db_falso()),
			patch.object(espacio_mod.frappe, "publish_realtime", publish_mock),
			patch.object(espacio_mod.frappe, "throw", side_effect=frappe.ValidationError),
			patch.object(espacio_mod, "_", side_effect=lambda texto: texto),
			patch.object(espacio_mod, "_usuario_tiene_rol_app", return_value=True),
			patch.object(espacio_mod, "_tiene_acceso", return_value=True),
			patch.object(espacio_mod, "contexto_trabajo", return_value={"company": "Empresa A"}),
		):
			for origen in ("", "<script>", "a" * 41):
				with self.subTest(origen=origen), self.assertRaises(frappe.ValidationError):
					espacio_mod.fijar_empresa_trabajo("Empresa A", origen=origen)

		defaults_falso.set_user_default.assert_not_called()
		publish_mock.assert_not_called()

	def test_usuario_ajeno_a_kontaflow_en_boot_session_no_consulta_company(self):
		"""Punto C: usuario sin roles de app recibe contexto inactivo sin consultar Company."""
		usuario = "ajeno@ejemplo.sv"
		session_falso = SimpleNamespace(user=usuario)
		local_falso = SimpleNamespace(flags=frappe._dict())

		with (
			patch.object(espacio_mod.frappe, "session", session_falso),
			patch.object(espacio_mod.frappe, "local", local_falso),
			patch.object(espacio_mod.frappe, "get_roles", return_value=["Blogger"]),
			patch.object(
				espacio_mod.frappe,
				"get_list",
				side_effect=frappe.PermissionError("No debe consultar Company"),
			),
		):
			bootinfo = frappe._dict(user=frappe._dict(defaults={}))
			espacio_mod.boot_session(bootinfo)

		self.assertEqual(
			bootinfo.kf_contexto_trabajo,
			{
				"company": None,
				"color": None,
				"periodo": None,
				"requiere_eleccion": False,
				"empresas": [],
			},
		)
		self.assertFalse(local_falso.flags.get("commit"))

	def test_empresa_de_documento_exige_rol_app_y_permiso_lectura_doctype(self):
		"""Punto D: empresa_de_documento exige rol de app (o Administrator) y has_permission(doctype, 'read')."""
		db_falso = SimpleNamespace(get_value=MagicMock(return_value="Empresa A"))

		# Con acceso a la empresa pero sin roles de KontaFlow -> None.
		with (
			patch.object(espacio_mod.frappe, "session", SimpleNamespace(user="ventas@ejemplo.sv")),
			patch.object(espacio_mod.frappe, "get_roles", return_value=["Sales User"]),
			patch.object(espacio_mod.frappe, "has_permission", return_value=True),
			patch.object(espacio_mod.frappe, "db", db_falso),
			patch.object(espacio_mod, "_tiene_acceso", return_value=True),
		):
			self.assertEqual(
				espacio_mod.empresa_de_documento("KontaFlow DTE Compra", "DTE-001"),
				{"company": None},
			)
		db_falso.get_value.assert_not_called()

		# Con rol de app pero sin has_permission(doctype, "read") -> None.
		with (
			patch.object(espacio_mod.frappe, "session", SimpleNamespace(user="aux@ejemplo.sv")),
			patch.object(espacio_mod.frappe, "get_roles", return_value=[ROL_AUXILIAR]),
			patch.object(espacio_mod.frappe, "has_permission", return_value=False),
			patch.object(espacio_mod.frappe, "db", db_falso),
			patch.object(espacio_mod, "_tiene_acceso", return_value=True),
		):
			self.assertEqual(
				espacio_mod.empresa_de_documento("KontaFlow DTE Compra", "DTE-001"),
				{"company": None},
			)
		db_falso.get_value.assert_not_called()

		# Con rol de app, permiso sobre el DocType y acceso a la empresa -> devuelve la empresa.
		with (
			patch.object(espacio_mod.frappe, "session", SimpleNamespace(user="aux@ejemplo.sv")),
			patch.object(espacio_mod.frappe, "get_roles", return_value=[ROL_AUXILIAR]),
			patch.object(espacio_mod.frappe, "has_permission", return_value=True) as perm_mock,
			patch.object(espacio_mod.frappe, "db", db_falso),
			patch.object(espacio_mod, "_tiene_acceso", return_value=True),
		):
			self.assertEqual(
				espacio_mod.empresa_de_documento("KontaFlow DTE Compra", "DTE-001"),
				{"company": "Empresa A"},
			)
		perm_mock.assert_called_once_with("KontaFlow DTE Compra", "read")

	def test_impedir_compartir_documento_espacio_bloquea_doctypes_kontaflow_y_permite_otros(self):
		"""Puntos J, S y U: DocShare.validate bloquea los cinco DocTypes de KontaFlow y permite otros."""
		doctypes_esperados = (
			"KontaFlow DTE Compra",
			"KontaFlow DTE Venta",
			"KontaFlow Periodo",
			"KontaFlow Descarga Anexo",
			"KontaFlow F07 Presentado",
		)
		self.assertEqual(DOCTYPES_ESPACIO, doctypes_esperados)

		mensaje_esperado = (
			"Los documentos de KontaFlow no se comparten uno por uno. "
			"Si quiere asignarlo a otra persona, esa persona debe tener la empresa "
			"en «Usuarios del despacho» y estar trabajando en ella."
		)
		with (
			patch.object(espacio_mod, "_", side_effect=lambda s: s),
			patch.object(
				espacio_mod.frappe,
				"throw",
				side_effect=lambda msg, exc=frappe.ValidationError, **_kw: (_ for _ in ()).throw(exc(msg)),
			),
		):
			for dt in doctypes_esperados:
				with self.subTest(doctype=dt):
					with self.assertRaises(frappe.PermissionError) as ctx:
						espacio_mod.impedir_compartir_documento_espacio(SimpleNamespace(share_doctype=dt))
					self.assertEqual(str(ctx.exception), mensaje_esperado)

			# Otros DocTypes se siguen pudiendo compartir.
			espacio_mod.impedir_compartir_documento_espacio(SimpleNamespace(share_doctype="ToDo"))
			espacio_mod.impedir_compartir_documento_espacio(SimpleNamespace(share_doctype="Company"))

	def test_verificar_empresa_trabajo_usa_literales_en_gettext(self):
		"""Punto K: verificar_empresa_trabajo pasa literales directos a _() para extracción de traducciones."""
		arbol = ast.parse(inspect.getsource(espacio_mod.verificar_empresa_trabajo))
		llamadas_gettext = [
			nodo
			for nodo in ast.walk(arbol)
			if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Name) and nodo.func.id == "_"
		]
		self.assertEqual(len(llamadas_gettext), 2)
		for llamada in llamadas_gettext:
			self.assertEqual(len(llamada.args), 1)
			self.assertIsInstance(llamada.args[0], ast.Constant)
			self.assertIsInstance(llamada.args[0].value, str)

		with (
			patch.object(espacio_mod, "empresa_trabajo_actual", return_value="Empresa A"),
			patch.object(espacio_mod, "_", side_effect=lambda s: s),
			patch.object(
				espacio_mod.frappe,
				"throw",
				side_effect=lambda msg, exc=frappe.ValidationError, **_kw: (_ for _ in ()).throw(exc(msg)),
			),
		):
			with self.assertRaises(frappe.PermissionError) as ctx_doc:
				espacio_mod.verificar_empresa_trabajo("Empresa B", pantalla=False)
			self.assertEqual(
				str(ctx_doc.exception),
				"Este documento es de Empresa B. Cambie la empresa de trabajo para abrirlo.",
			)
			with self.assertRaises(frappe.PermissionError) as ctx_pan:
				espacio_mod.verificar_empresa_trabajo("Empresa B", pantalla=True)
			self.assertEqual(
				str(ctx_pan.exception),
				"Esta pantalla es de Empresa B. Cambie la empresa de trabajo para abrirla.",
			)

	def test_kf_color_y_kf_renta_en_registro_campos_vigentes(self):
		"""Punto M: kf_color y kf_renta_tipo_ingreso están en CAMPOS_KF_VIGENTES y no se marcan obsoletos."""
		self.assertIn(CAMPO_COLOR_EMPRESA, CAMPOS_KF_VIGENTES["Company"])
		self.assertIn(CAMPO_RENTA_TIPO_INGRESO, CAMPOS_KF_VIGENTES["Company"])

		existentes = [
			{"name": f"Company-{CAMPO_COLOR_EMPRESA}", "fieldname": CAMPO_COLOR_EMPRESA},
			{"name": f"Company-{CAMPO_RENTA_TIPO_INGRESO}", "fieldname": CAMPO_RENTA_TIPO_INGRESO},
			{"name": "Company-kf_obsoleto_prueba", "fieldname": "kf_obsoleto_prueba"},
		]
		obsoletos = nombres_kf_obsoletos("Company", existentes)
		self.assertNotIn(f"Company-{CAMPO_COLOR_EMPRESA}", obsoletos)
		self.assertNotIn(f"Company-{CAMPO_RENTA_TIPO_INGRESO}", obsoletos)
		self.assertEqual(obsoletos, ["Company-kf_obsoleto_prueba"])
