"""Pruebas unitarias de tono «usted» y ausencia de nombres técnicos en mensajes (KF-21.2)."""

from __future__ import annotations

import ast
import re
import unittest

from kontaflow_sv.configuracion.alta_empresa import (
	MENSAJE_SIN_CUENTA_REDONDEO,
	evaluar_estado_alta_empresa,
	planificar_cuentas_operativas,
)
from kontaflow_sv.configuracion.cuentas_enlace import validar_cuentas_enlace
from kontaflow_sv.configuracion.impuestos_sv import planificar_impuestos_sv
from kontaflow_sv.tests.glosario_es_sv import ruta_raiz_repo

# Formas verbales y posesivas en «tú» que no deben aparecer en mensajes visibles.
_PATRON_TU = re.compile(
	r"\b(?:Elige|Sube|Indica|Revisa|Corrige|Ajusta|Asigna|Usa|Selecciona|Pulsa|Crea"
	r"|puedes|tienes|revisa|créala|créalo|asígnala|exclúyela|tu|tus)\b"
)

# Nombres técnicos internos que no deben filtrarse a mensajes visibles para el usuario.
_NOMBRES_TECNICOS_PROHIBIDOS: tuple[str, ...] = (
	"Company.",
	"mapa_clases",
	"excluir_clases",
	"configurar_sitio_sv",
	"crear_cuenta_iva_credito",
	"aplicar_cuentas_enlace",
	"round_off_account",
)

# Excepciones justificadas de tono: (ruta_relativa, subcadena_exacta) donde alguna palabra
# coincide por homonimia con tercera persona o texto técnico, no por tuteo.
EXCEPCIONES_TONO: tuple[tuple[str, str], ...] = ()

# Excepciones justificadas de nombres técnicos: (ruta_relativa, subcadena_exacta).
EXCEPCIONES_NOMBRES_TECNICOS: tuple[tuple[str, str], ...] = ()

# Cadenas literales en archivos .js (comillas simples, dobles o bloques de template literal).
_RE_CADENAS_JS = re.compile(
	r"""(?:"((?:\\.|[^"\\])*)"|'((?:\\.|[^'\\])*)'|`((?:\\.|[^`\\])*)`)""",
	re.DOTALL,
)


def _extraer_cadenas_ast(nodo: ast.AST) -> list[tuple[int, str]]:
	"""Extrae literales de texto visibles de un subárbol AST.

	En f-strings (``ast.JoinedStr``) solo toma las partes literales y omite las
	expresiones dentro de ``{...}`` (``ast.FormattedValue``), para no confundir
	claves técnicas de diccionarios con texto visible.
	"""
	cadenas: list[tuple[int, str]] = []

	def _visitar(actual: ast.AST) -> None:
		if isinstance(actual, ast.Constant) and isinstance(actual.value, str):
			cadenas.append((getattr(actual, "lineno", 0), actual.value))
			return
		if isinstance(actual, ast.JoinedStr):
			for parte in actual.values:
				if isinstance(parte, ast.Constant) and isinstance(parte.value, str):
					cadenas.append((getattr(parte, "lineno", 0), parte.value))
			return
		if isinstance(actual, ast.FormattedValue):
			return
		if isinstance(actual, ast.Subscript):
			_visitar(actual.value)
			return
		for hijo in ast.iter_child_nodes(actual):
			_visitar(hijo)

	_visitar(nodo)
	return cadenas


def _es_llamada_mensaje_frappe(nodo: ast.Call) -> bool:
	"""Devuelve True si la llamada es ``frappe.throw(...)`` o ``frappe.msgprint(...)``."""
	func = nodo.func
	if isinstance(func, ast.Attribute) and func.attr in {"throw", "msgprint"}:
		if isinstance(func.value, ast.Name) and func.value.id == "frappe":
			return True
	return False


def _es_llamada_errores_append(nodo: ast.Call) -> bool:
	"""Devuelve True si la llamada es ``errores.append(...)``."""
	func = nodo.func
	if isinstance(func, ast.Attribute) and func.attr == "append":
		if isinstance(func.value, ast.Name) and func.value.id == "errores":
			return True
	return False


def _extraer_literales_visibles_py(arbol: ast.Module) -> list[tuple[int, str, str]]:
	"""Devuelve ``(linea, texto, origen)`` de los literales visibles en un módulo Python.

	Cubre:
	- llamadas a ``frappe.throw(...)`` y ``frappe.msgprint(...)``;
	- llamadas a ``errores.append(...)``;
	- valores de claves ``"motivo"`` y ``"detalle"`` en diccionarios;
	- constantes de módulo cuyo nombre empiece por ``MENSAJE_`` o ``MOTIVO_``.
	No recorre docstrings.
	"""
	resultados: list[tuple[int, str, str]] = []
	vistos: set[tuple[int, str]] = set()

	def _agregar(nodo: ast.AST, origen: str) -> None:
		for linea, texto in _extraer_cadenas_ast(nodo):
			clave = (linea, texto)
			if clave in vistos:
				continue
			vistos.add(clave)
			resultados.append((linea, texto, origen))

	for sentencia in arbol.body:
		if isinstance(sentencia, ast.Assign):
			nombres = [
				t.id
				for t in sentencia.targets
				if isinstance(t, ast.Name) and t.id.startswith(("MENSAJE_", "MOTIVO_"))
			]
			if nombres:
				_agregar(sentencia.value, f"constante {nombres[0]}")
		elif isinstance(sentencia, ast.AnnAssign):
			if (
				isinstance(sentencia.target, ast.Name)
				and sentencia.target.id.startswith(("MENSAJE_", "MOTIVO_"))
				and sentencia.value is not None
			):
				_agregar(sentencia.value, f"constante {sentencia.target.id}")

	for nodo in ast.walk(arbol):
		if isinstance(nodo, ast.Call):
			if _es_llamada_mensaje_frappe(nodo):
				_agregar(nodo, "frappe.throw/msgprint")
			elif _es_llamada_errores_append(nodo):
				_agregar(nodo, "errores.append")
		elif isinstance(nodo, ast.Dict):
			for clave, valor in zip(nodo.keys, nodo.values, strict=False):
				if (
					isinstance(clave, ast.Constant)
					and isinstance(clave.value, str)
					and clave.value in {"motivo", "detalle"}
					and valor is not None
				):
					_agregar(valor, f'dict["{clave.value}"]')

	return resultados


def _es_excepcion(ruta_rel: str, texto: str, excepciones: tuple[tuple[str, str], ...]) -> bool:
	return any(ruta_rel == ruta_exc and frag in texto for ruta_exc, frag in excepciones)


def _iterar_archivos_py_app():
	raiz = ruta_raiz_repo()
	paquete = raiz / "kontaflow_sv"
	for ruta_py in sorted(paquete.rglob("*.py")):
		if "tests" in ruta_py.parts or "__pycache__" in ruta_py.parts:
			continue
		yield ruta_py, ruta_py.relative_to(raiz).as_posix()


class TestTonoUsted(unittest.TestCase):
	"""Comprueba que los textos visibles de la app usen «usted» y no formas en «tú»."""

	def test_archivos_js_sin_formas_en_tu(self):
		raiz = ruta_raiz_repo()
		paquete = raiz / "kontaflow_sv"
		hallazgos: list[str] = []

		for ruta_js in sorted(paquete.rglob("*.js")):
			if "tests" in ruta_js.parts or "__pycache__" in ruta_js.parts:
				continue
			ruta_rel = ruta_js.relative_to(raiz).as_posix()
			contenido = ruta_js.read_text(encoding="utf-8")

			for match in _RE_CADENAS_JS.finditer(contenido):
				texto = next(g for g in match.groups() if g is not None)
				if not texto or _es_excepcion(ruta_rel, texto, EXCEPCIONES_TONO):
					continue
				coincidencia = _PATRON_TU.search(texto)
				if coincidencia:
					linea = contenido.count("\n", 0, match.start()) + 1
					hallazgos.append(f"{ruta_rel}:{linea} ({coincidencia.group(0)!r}): {texto!r}")

		self.assertEqual(
			hallazgos,
			[],
			"Se encontraron formas en «tú» en archivos JS:\n" + "\n".join(hallazgos),
		)

	def test_textos_traducibles_js_sin_nombres_tecnicos(self):
		# Solo los textos dentro de __(...): las demás cadenas del JS incluyen
		# rutas de métodos (p. ej. "kontaflow_sv.api.aplicar_cuentas_enlace").
		raiz = ruta_raiz_repo()
		paquete = raiz / "kontaflow_sv"
		patron = re.compile(r"""__\(\s*(["'`])((?:\\.|(?!\1).)*)\1""", re.DOTALL)
		hallazgos: list[str] = []

		for ruta_js in sorted(paquete.rglob("*.js")):
			if "tests" in ruta_js.parts or "__pycache__" in ruta_js.parts:
				continue
			ruta_rel = ruta_js.relative_to(raiz).as_posix()
			contenido = ruta_js.read_text(encoding="utf-8")

			for match in patron.finditer(contenido):
				texto = match.group(2)
				for nombre_tecnico in _NOMBRES_TECNICOS_PROHIBIDOS:
					if nombre_tecnico in texto:
						linea = contenido.count("\n", 0, match.start()) + 1
						hallazgos.append(f"{ruta_rel}:{linea} ({nombre_tecnico!r}): {texto!r}")

		self.assertEqual(
			hallazgos,
			[],
			"Se encontraron nombres técnicos en textos traducibles JS:\n" + "\n".join(hallazgos),
		)

	def test_mensajes_visibles_py_sin_formas_en_tu(self):
		hallazgos: list[str] = []

		for ruta_py, ruta_rel in _iterar_archivos_py_app():
			fuente = ruta_py.read_text(encoding="utf-8")
			arbol = ast.parse(fuente, filename=ruta_rel)

			for linea, texto, origen in _extraer_literales_visibles_py(arbol):
				if _es_excepcion(ruta_rel, texto, EXCEPCIONES_TONO):
					continue
				coincidencia = _PATRON_TU.search(texto)
				if coincidencia:
					hallazgos.append(f"{ruta_rel}:{linea} [{origen}] ({coincidencia.group(0)!r}): {texto!r}")

		self.assertEqual(
			hallazgos,
			[],
			"Se encontraron formas en «tú» en mensajes visibles Python:\n" + "\n".join(hallazgos),
		)

	def test_mensaje_sin_cuenta_redondeo_en_usted(self):
		self.assertIsNone(_PATRON_TU.search(MENSAJE_SIN_CUENTA_REDONDEO))
		self.assertIn("Asigne", MENSAJE_SIN_CUENTA_REDONDEO)
		self.assertIn("elija", MENSAJE_SIN_CUENTA_REDONDEO)


class TestSinNombresTecnicosEnMensajes(unittest.TestCase):
	"""Verifica que los mensajes visibles usen etiquetas legibles y nunca nombres técnicos."""

	def test_mensajes_visibles_py_sin_nombres_tecnicos(self):
		hallazgos: list[str] = []

		for ruta_py, ruta_rel in _iterar_archivos_py_app():
			fuente = ruta_py.read_text(encoding="utf-8")
			arbol = ast.parse(fuente, filename=ruta_rel)

			for linea, texto, origen in _extraer_literales_visibles_py(arbol):
				if _es_excepcion(ruta_rel, texto, EXCEPCIONES_NOMBRES_TECNICOS):
					continue
				for nombre_tecnico in _NOMBRES_TECNICOS_PROHIBIDOS:
					if nombre_tecnico in texto:
						hallazgos.append(f"{ruta_rel}:{linea} [{origen}] ({nombre_tecnico!r}): {texto!r}")

		self.assertEqual(
			hallazgos,
			[],
			"Se encontraron nombres técnicos en mensajes visibles Python:\n" + "\n".join(hallazgos),
		)

	def test_alta_empresa_mensajes_faltantes_usan_etiquetas_sin_company(self):
		res = evaluar_estado_alta_empresa(
			"Empresa Prueba, S.A. de C.V.",
			empresa_existe=True,
			country="El Salvador",
			default_currency="USD",
			catalogo_importado_en="2026-12-07 10:00:00",
			asignaciones={
				"proveedores": None,
				"clientes": None,
				"banco": None,
				"caja_chica": None,
				"ventas": None,
				"iva_credito": None,
				"iva_debito_contribuyentes": None,
				"iva_debito_consumidor": None,
			},
			round_off_account=None,
			round_off_cost_center=None,
			cuentas_info={},
			centros_costo_info={},
			modos_pago_existentes=("Banco", "Caja chica"),
			filas_modos_pago_empresa=(),
			plan_impuestos=None,
			anios_fiscales=(),
			fecha_hoy="2026-12-07",
		)
		por_clave = {p["clave"]: p for p in res["pasos"]}

		detalle_enlace = por_clave["cuentas_enlace"]["detalle"]
		self.assertIn("Proveedores (CxP)", detalle_enlace)
		self.assertIn("Banco", detalle_enlace)
		self.assertNotIn("Company.", detalle_enlace)

		detalle_iva = por_clave["iva_credito"]["detalle"]
		self.assertIn("IVA crédito fiscal", detalle_iva)
		self.assertNotIn("Company.", detalle_iva)

		plan_op = planificar_cuentas_operativas(
			"Empresa Prueba, S.A. de C.V.",
			round_off_account_actual=None,
			round_off_cost_center_actual=None,
			cost_center_empresa=None,
			asignaciones={"banco": None, "caja_chica": None},
			cuentas_info={},
			centros_costo_info={},
			modos_pago_existentes=("Banco", "Caja chica"),
			filas_modos_pago_empresa=(),
		)
		for entrada in plan_op["modos_pago"]:
			self.assertNotIn("Company.", entrada.get("motivo", ""))
		self.assertIn("Banco", plan_op["modos_pago"][0]["motivo"])
		self.assertIn("Caja chica", plan_op["modos_pago"][1]["motivo"])

	def test_impuestos_sv_mensajes_faltantes_usan_etiquetas_sin_company(self):
		plan = planificar_impuestos_sv(
			"Empresa Prueba",
			"EP",
			asignaciones={},
		)
		self.assertGreater(len(plan["omitidas"]), 0)
		for omitida in plan["omitidas"]:
			motivo = omitida.get("motivo", "")
			self.assertNotIn("Company.", motivo)
		motivo_percepcion = next(
			o["motivo"] for o in plan["omitidas"] if o["titulo"] == "Compras gravadas con percepción 1 % SV"
		)
		self.assertIn("IVA crédito fiscal", motivo_percepcion)
		self.assertIn("IVA percibido (1 %)", motivo_percepcion)

	def test_cuentas_enlace_errores_usan_etiquetas_sin_company(self):
		errores = validar_cuentas_enlace(
			"Empresa Prueba",
			{"proveedores": "2101 - INEXISTENTE - EP"},
			buscar_cuenta=lambda _nombre: None,
		)
		self.assertEqual(len(errores), 1)
		self.assertIn("Proveedores (CxP)", errores[0])
		self.assertNotIn("Company.", errores[0])
