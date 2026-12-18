"""Pruebas unitarias puras (sin base de datos) de la capa de navegación KontaFlow SV (KF-23)."""

from __future__ import annotations

import importlib
import json
import re
import unittest
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from kontaflow_sv import hooks

RAIZ_APP = Path(__file__).resolve().parent.parent
RUTA_WORKSPACE = RAIZ_APP / "kontaflow_sv" / "workspace" / "kontaflow_sv" / "kontaflow_sv.json"
RUTA_SIDEBAR = RAIZ_APP / "kontaflow_sv" / "sidebar" / "kontaflow_sv" / "kontaflow_sv.json"
RUTA_DOCK = RAIZ_APP / "dock" / "kontaflow_sv" / "kontaflow_sv.json"

ARCHIVOS_NAVEGACION = {
	"Workspace": RUTA_WORKSPACE,
	"Sidebar": RUTA_SIDEBAR,
	"Dock": RUTA_DOCK,
}


def _cargar_json(ruta: Path) -> dict:
	with ruta.open(encoding="utf-8") as archivo:
		data = json.load(archivo)
	assert isinstance(data, dict)
	return data


def _parsear_fecha(valor: str) -> datetime:
	texto = valor.strip()
	for formato in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
		try:
			return datetime.strptime(texto, formato)
		except ValueError:
			continue
	raise ValueError(f"Formato de fecha no reconocido: {valor!r}")


def _extraer_textos(obj: object) -> list[str]:
	textos: list[str] = []
	if isinstance(obj, str):
		textos.append(obj)
	elif isinstance(obj, list):
		for item in obj:
			textos.extend(_extraer_textos(item))
	elif isinstance(obj, dict):
		for valor in obj.values():
			textos.extend(_extraer_textos(valor))
	return textos


def _extraer_iconos(obj: object) -> set[str]:
	iconos: set[str] = set()
	if isinstance(obj, list):
		for item in obj:
			iconos.update(_extraer_iconos(item))
	elif isinstance(obj, dict):
		for clave, valor in obj.items():
			if clave in ("icon", "header_icon") and isinstance(valor, str) and valor.strip():
				iconos.add(valor.strip())
			else:
				iconos.update(_extraer_iconos(valor))
	return iconos


def _cargar_iconos_svg_instalados() -> tuple[set[str], list[str]]:
	iconos: set[str] = set()
	faltantes: list[str] = []
	patron = re.compile(r'id="icon-([^"]+)"')
	for paquete in ("frappe", "erpnext"):
		try:
			modulo = importlib.import_module(paquete)
		except ImportError:
			faltantes.append(f"paquete {paquete!r} no instalado")
			continue
		archivo_mod = getattr(modulo, "__file__", None)
		if not archivo_mod:
			faltantes.append(f"paquete {paquete!r} sin ruta de archivo")
			continue
		dir_iconos = Path(archivo_mod).resolve().parent / "public" / "icons"
		if not dir_iconos.is_dir():
			faltantes.append(f"no existe {dir_iconos}")
			continue
		for ruta_svg in dir_iconos.rglob("*.svg"):
			contenido = ruta_svg.read_text(encoding="utf-8", errors="ignore")
			iconos.update(patron.findall(contenido))
	return iconos, faltantes


class TestArchivosNavegacion(unittest.TestCase):
	def test_json_parsean_son_estandar_y_cumplen_campos_requeridos(self):
		workspace = _cargar_json(RUTA_WORKSPACE)
		self.assertEqual(workspace.get("doctype"), "Workspace")
		self.assertEqual(workspace.get("standard"), 1)
		for campo in ("name", "label", "title", "module", "type", "content"):
			self.assertTrue(workspace.get(campo), f"Workspace sin campo obligatorio {campo!r}")
		self.assertEqual(workspace["name"], workspace["label"])
		self.assertIn(workspace["type"], ("Workspace", "Link", "URL"))

		bloques = json.loads(workspace["content"])
		self.assertIsInstance(bloques, list)
		self.assertTrue(bloques)

		tarjetas_definidas = [
			fila["label"] for fila in workspace.get("links", []) if fila.get("type") == "Card Break"
		]
		tarjetas_en_contenido = [
			bloque["data"]["card_name"] for bloque in bloques if bloque.get("type") == "card"
		]
		self.assertEqual(set(tarjetas_en_contenido), set(tarjetas_definidas))

		atajos_definidos = [fila["label"] for fila in workspace.get("shortcuts", [])]
		atajos_en_contenido = [
			bloque["data"]["shortcut_name"] for bloque in bloques if bloque.get("type") == "shortcut"
		]
		self.assertEqual(set(atajos_en_contenido), set(atajos_definidos))

		# Comprobar que link_count de cada Card Break coincide con sus enlaces reales.
		links = workspace.get("links", [])
		for idx, fila in enumerate(links):
			if fila.get("type") != "Card Break":
				continue
			conteo = 0
			for siguiente in links[idx + 1 :]:
				if siguiente.get("type") == "Card Break":
					break
				if siguiente.get("type") == "Link":
					conteo += 1
			self.assertEqual(
				fila.get("link_count"),
				conteo,
				f"Card Break {fila.get('label')!r} declara link_count={fila.get('link_count')} pero tiene {conteo}",
			)

		sidebar = _cargar_json(RUTA_SIDEBAR)
		self.assertEqual(sidebar.get("doctype"), "Sidebar")
		self.assertEqual(sidebar.get("standard"), 1)
		for campo in ("name", "title", "module", "app", "items"):
			self.assertTrue(sidebar.get(campo), f"Sidebar sin campo obligatorio {campo!r}")
		self.assertEqual(sidebar["name"], sidebar["title"])
		self.assertEqual(sidebar["app"], "kontaflow_sv")
		for item in sidebar["items"]:
			self.assertIn(item.get("type"), ("Link", "Section Break", "Spacer"))
			if item.get("type") == "Link":
				self.assertTrue(item.get("label"))
				self.assertTrue(item.get("link_type"))
				if item.get("link_type") == "URL":
					self.assertTrue(item.get("url"))
				else:
					self.assertTrue(item.get("link_to"))

		dock = _cargar_json(RUTA_DOCK)
		self.assertEqual(dock.get("doctype"), "Dock")
		self.assertEqual(dock.get("standard"), 1)
		for campo in ("name", "app", "items"):
			self.assertTrue(dock.get(campo), f"Dock sin campo obligatorio {campo!r}")
		self.assertEqual(dock["app"], "kontaflow_sv")
		for item in dock["items"]:
			self.assertIn(item.get("link_type"), ("Sidebar", "Workspace", "URL"))
			self.assertTrue(item.get("title"))
			self.assertTrue(item.get("icon"))
			if item.get("link_type") == "URL":
				self.assertTrue(item.get("url"))
			else:
				self.assertTrue(item.get("link_to"))

	def test_ninguna_etiqueta_dice_mi_mes_y_titulo_workspace_no_se_duplica(self):
		for nombre, ruta in ARCHIVOS_NAVEGACION.items():
			data = _cargar_json(ruta)
			for texto in _extraer_textos(data):
				self.assertNotIn("mi mes", texto.lower(), f"{nombre} todavía contiene «Mi mes»: {texto!r}")

		workspace = _cargar_json(RUTA_WORKSPACE)
		bloques = json.loads(workspace["content"])
		headers = [b for b in bloques if b.get("type") == "header"]
		for header in headers:
			texto_header = str(header.get("data", {}).get("text", ""))
			self.assertNotIn(
				workspace["title"],
				texto_header,
				"El bloque header del Workspace no debe repetir el título «KontaFlow SV».",
			)

		sidebar = _cargar_json(RUTA_SIDEBAR)
		self.assertEqual(sidebar["items"][0]["label"], "Inicio")

		dock = _cargar_json(RUTA_DOCK)
		self.assertEqual(dock["items"][0]["title"], "Inicio")

	def test_sin_enlaces_repetidos_por_seccion_y_un_solo_libro_de_compras(self):
		workspace = _cargar_json(RUTA_WORKSPACE)
		seccion_actual = "(raíz)"
		destinos_por_seccion: dict[str, set[tuple[str, str]]] = {}
		apariciones_libro_ws = 0
		for fila in workspace.get("links", []):
			if fila.get("type") == "Card Break":
				seccion_actual = str(fila.get("label") or "")
				continue
			if fila.get("type") != "Link":
				continue
			destino = (str(fila.get("link_type") or ""), str(fila.get("link_to") or ""))
			vistos = destinos_por_seccion.setdefault(seccion_actual, set())
			self.assertNotIn(
				destino,
				vistos,
				f"Workspace repite destino {destino} dentro de la sección {seccion_actual!r}",
			)
			vistos.add(destino)
			if destino == ("Report", "Vista previa del Libro de Compras"):
				apariciones_libro_ws += 1
				self.assertEqual(seccion_actual, "Compras")
		self.assertEqual(apariciones_libro_ws, 1)

		sidebar = _cargar_json(RUTA_SIDEBAR)
		seccion_actual = "(raíz)"
		destinos_sidebar: dict[str, set[tuple[str, str]]] = {}
		apariciones_libro_sb = 0
		for item in sidebar.get("items", []):
			if item.get("type") == "Section Break":
				seccion_actual = str(item.get("label") or "")
				continue
			if item.get("type") != "Link":
				continue
			destino = (
				str(item.get("link_type") or ""),
				str(item.get("url") if item.get("link_type") == "URL" else item.get("link_to") or ""),
			)
			vistos = destinos_sidebar.setdefault(seccion_actual, set())
			self.assertNotIn(
				destino,
				vistos,
				f"Sidebar repite destino {destino} dentro de la sección {seccion_actual!r}",
			)
			vistos.add(destino)
			if destino == ("Report", "Vista previa del Libro de Compras"):
				apariciones_libro_sb += 1
				self.assertEqual(seccion_actual, "Compras")
		self.assertEqual(apariciones_libro_sb, 1)

		dock = _cargar_json(RUTA_DOCK)
		destinos_dock: set[tuple[str, str]] = set()
		for item in dock.get("items", []):
			destino = (
				str(item.get("link_type") or ""),
				str(item.get("url") if item.get("link_type") == "URL" else item.get("link_to") or ""),
			)
			self.assertNotIn(destino, destinos_dock, f"Dock repite destino {destino}")
			destinos_dock.add(destino)

	def test_fechas_modified_no_son_posteriores_a_hoy(self):
		hoy = date.today()
		for nombre, ruta in ARCHIVOS_NAVEGACION.items():
			data = _cargar_json(ruta)
			mod = _parsear_fecha(str(data.get("modified") or ""))
			self.assertLessEqual(
				mod.date(),
				hoy,
				f"{nombre} tiene fecha modified adelantada ({data.get('modified')}) respecto a {hoy}",
			)
			crea = _parsear_fecha(str(data.get("creation") or ""))
			self.assertLessEqual(
				crea.date(),
				hoy,
				f"{nombre} tiene fecha creation adelantada ({data.get('creation')}) respecto a {hoy}",
			)

	def test_iconos_existen_en_svg_de_frappe_y_erpnext(self):
		iconos_disponibles, faltantes = _cargar_iconos_svg_instalados()
		if faltantes:
			self.skipTest("No se encontraron todos los directorios de iconos SVG: " + "; ".join(faltantes))

		self.assertNotIn(
			"storefront",
			iconos_disponibles,
			"El catálogo de iconos no debería contener 'storefront'",
		)

		for nombre, ruta in ARCHIVOS_NAVEGACION.items():
			data = _cargar_json(ruta)
			iconos_usados = _extraer_iconos(data)
			self.assertTrue(iconos_usados, f"{nombre} debería declarar al menos un icono")
			desconocidos = sorted(iconos_usados - iconos_disponibles)
			self.assertEqual(
				desconocidos,
				[],
				f"{nombre} usa iconos inexistentes en Frappe/ERPNext: {desconocidos}",
			)

	def test_periodos_contables_aparece_en_contabilidad_de_sidebar_y_workspace(self):
		objetivo = ("DocType", "KontaFlow Periodo")

		sidebar = _cargar_json(RUTA_SIDEBAR)
		seccion = ""
		encontrado_sb = False
		for item in sidebar.get("items", []):
			if item.get("type") == "Section Break":
				seccion = str(item.get("label") or "")
			elif item.get("type") == "Link" and (item.get("link_type"), item.get("link_to")) == objetivo:
				self.assertEqual(seccion, "Contabilidad")
				self.assertEqual(item.get("label"), "Períodos contables")
				encontrado_sb = True
		self.assertTrue(encontrado_sb, "Falta el enlace «Períodos contables» en la barra lateral")

		workspace = _cargar_json(RUTA_WORKSPACE)
		seccion = ""
		encontrado_ws = False
		for fila in workspace.get("links", []):
			if fila.get("type") == "Card Break":
				seccion = str(fila.get("label") or "")
			elif fila.get("type") == "Link" and (fila.get("link_type"), fila.get("link_to")) == objetivo:
				self.assertEqual(seccion, "Contabilidad")
				self.assertEqual(fila.get("label"), "Períodos contables")
				encontrado_ws = True
		self.assertTrue(encontrado_ws, "Falta el enlace «Períodos contables» en el Workspace")

	def test_subir_dte_compra_aparece_en_compras_de_sidebar_y_workspace(self):
		objetivo = ("Page", "subir-dte-compra")

		sidebar = _cargar_json(RUTA_SIDEBAR)
		seccion = ""
		encontrado_sb = False
		for item in sidebar.get("items", []):
			if item.get("type") == "Section Break":
				seccion = str(item.get("label") or "")
			elif item.get("type") == "Link" and (item.get("link_type"), item.get("link_to")) == objetivo:
				self.assertEqual(seccion, "Compras")
				self.assertEqual(item.get("label"), "Subir DTE de compra")
				encontrado_sb = True
		self.assertTrue(encontrado_sb, "Falta el enlace «Subir DTE de compra» en la barra lateral")

		workspace = _cargar_json(RUTA_WORKSPACE)
		seccion = ""
		encontrado_ws = False
		for fila in workspace.get("links", []):
			if fila.get("type") == "Card Break":
				seccion = str(fila.get("label") or "")
			elif fila.get("type") == "Link" and (fila.get("link_type"), fila.get("link_to")) == objetivo:
				self.assertEqual(seccion, "Compras")
				self.assertEqual(fila.get("label"), "Subir DTE de compra")
				encontrado_ws = True
		self.assertTrue(encontrado_ws, "Falta el enlace «Subir DTE de compra» en el Workspace")

	def test_pagina_subir_dte_compra_tiene_json_roles_y_fechas_validas(self):
		"""Mutación que detecta: quitar un rol autorizado (incluido Auxiliar KontaFlow) o adelantar ``modified`` en ``subir_dte_compra.json``."""
		ruta_pagina = RAIZ_APP / "kontaflow_sv" / "page" / "subir_dte_compra" / "subir_dte_compra.json"
		self.assertTrue(ruta_pagina.is_file(), f"No existe {ruta_pagina}")
		pagina = _cargar_json(ruta_pagina)
		self.assertEqual(pagina.get("doctype"), "Page")
		self.assertEqual(pagina.get("name"), "subir-dte-compra")
		self.assertEqual(pagina.get("page_name"), "subir-dte-compra")
		self.assertEqual(pagina.get("title"), "Subir DTE de compra")
		self.assertEqual(pagina.get("standard"), "Yes")

		roles = {r.get("role") for r in pagina.get("roles", [])}
		self.assertEqual(roles, {"Accounts User", "Accounts Manager", "System Manager", "Auxiliar KontaFlow"})

		hoy = date.today()
		for campo in ("modified", "creation"):
			fecha = _parsear_fecha(str(pagina.get(campo) or ""))
			self.assertLessEqual(
				fecha.date(), hoy, f"La página tiene {campo} adelantada: {pagina.get(campo)}"
			)

	def test_enlaces_de_ventas_aparecen_en_sidebar_y_workspace(self):
		"""Mutación: quitar «Subir DTE de venta» o «DTE de venta» de Ventas hace fallar esta prueba."""
		esperados = {
			("Page", "subir-dte-venta"): "Subir DTE de venta",
			("DocType", "KontaFlow DTE Venta"): "DTE de venta",
			("DocType", "Sales Invoice"): "Facturas de venta",
			("DocType", "Customer"): "Clientes",
		}

		sidebar = _cargar_json(RUTA_SIDEBAR)
		seccion = ""
		en_sidebar: dict[tuple[str, str], str] = {}
		for item in sidebar.get("items", []):
			if item.get("type") == "Section Break":
				seccion = str(item.get("label") or "")
			elif item.get("type") == "Link" and seccion == "Ventas":
				en_sidebar[(str(item.get("link_type") or ""), str(item.get("link_to") or ""))] = str(
					item.get("label") or ""
				)
		for destino, etiqueta in esperados.items():
			self.assertEqual(en_sidebar.get(destino), etiqueta, f"Falta {etiqueta!r} en Ventas del Sidebar")

		workspace = _cargar_json(RUTA_WORKSPACE)
		seccion = ""
		en_workspace: dict[tuple[str, str], str] = {}
		for fila in workspace.get("links", []):
			if fila.get("type") == "Card Break":
				seccion = str(fila.get("label") or "")
			elif fila.get("type") == "Link" and seccion == "Ventas":
				en_workspace[(str(fila.get("link_type") or ""), str(fila.get("link_to") or ""))] = str(
					fila.get("label") or ""
				)
		for destino, etiqueta in esperados.items():
			self.assertEqual(
				en_workspace.get(destino), etiqueta, f"Falta {etiqueta!r} en Ventas del Workspace"
			)

	def test_pagina_subir_dte_venta_tiene_json_roles_y_fechas_validas(self):
		"""Mutación que detecta: quitar un rol autorizado (incluido Auxiliar KontaFlow) o adelantar ``modified`` en ``subir_dte_venta.json``."""
		ruta_pagina = RAIZ_APP / "kontaflow_sv" / "page" / "subir_dte_venta" / "subir_dte_venta.json"
		self.assertTrue(ruta_pagina.is_file(), f"No existe {ruta_pagina}")
		pagina = _cargar_json(ruta_pagina)
		self.assertEqual(pagina.get("doctype"), "Page")
		self.assertEqual(pagina.get("name"), "subir-dte-venta")
		self.assertEqual(pagina.get("page_name"), "subir-dte-venta")
		self.assertEqual(pagina.get("title"), "Subir DTE de venta")
		self.assertEqual(pagina.get("standard"), "Yes")

		roles = {r.get("role") for r in pagina.get("roles", [])}
		self.assertEqual(roles, {"Accounts User", "Accounts Manager", "System Manager", "Auxiliar KontaFlow"})

		hoy = date.today()
		for campo in ("modified", "creation"):
			fecha = _parsear_fecha(str(pagina.get(campo) or ""))
			self.assertLessEqual(
				fecha.date(), hoy, f"La página tiene {campo} adelantada: {pagina.get(campo)}"
			)


class TestHooksNavegacion(unittest.TestCase):
	def test_add_to_apps_screen_tiene_ruta_logo_y_has_permission_validos(self):
		self.assertIsInstance(hooks.add_to_apps_screen, list)
		self.assertEqual(len(hooks.add_to_apps_screen), 1)
		app = hooks.add_to_apps_screen[0]

		self.assertEqual(app.get("name"), "kontaflow_sv")
		self.assertEqual(app.get("title"), "KontaFlow SV")
		self.assertEqual(app.get("route"), "/desk/panel-despacho")

		logo = str(app.get("logo") or "")
		prefijo = "/assets/kontaflow_sv/"
		self.assertTrue(logo.startswith(prefijo), f"Logo inesperado: {logo!r}")
		ruta_logo = RAIZ_APP / "public" / logo.removeprefix(prefijo)
		self.assertTrue(ruta_logo.is_file(), f"No existe el archivo de logo {ruta_logo}")

		perm_path = str(app.get("has_permission") or "")
		self.assertEqual(perm_path, "kontaflow_sv.api.tiene_acceso_app")
		modulo_nombre, funcion_nombre = perm_path.rsplit(".", 1)
		modulo = importlib.import_module(modulo_nombre)
		funcion = getattr(modulo, funcion_nombre, None)
		self.assertTrue(callable(funcion), f"has_permission no es invocable: {perm_path!r}")

	def test_doctype_list_js_apunta_a_archivo_existente(self):
		self.assertIsInstance(hooks.doctype_list_js, dict)
		for doctype, esperado in (
			("KontaFlow DTE Compra", "public/js/kontaflow_dte_compra_list.js"),
			("KontaFlow DTE Venta", "public/js/kontaflow_dte_venta_list.js"),
		):
			ruta_rel = hooks.doctype_list_js.get(doctype)
			self.assertEqual(ruta_rel, esperado)
			ruta_js = RAIZ_APP / ruta_rel
			self.assertTrue(ruta_js.is_file(), f"No existe el archivo {ruta_js}")


class TestTieneAccesoAppUnitaria(unittest.TestCase):
	def test_permite_roles_autorizados_y_rechaza_otros(self):
		from kontaflow_sv import api

		for rol in ("System Manager", "Accounts Manager", "Accounts User"):
			frappe_falso = SimpleNamespace(
				session=SimpleNamespace(user="contador@ejemplo.sv"),
				get_roles=lambda _r=rol: [_r, "Desk User"],
			)
			with patch.object(api, "frappe", frappe_falso):
				self.assertTrue(api.tiene_acceso_app(), f"Debería permitir el rol {rol!r}")

		frappe_sin_permiso = SimpleNamespace(
			session=SimpleNamespace(user="sin_permiso@ejemplo.sv"),
			get_roles=lambda: ["Desk User", "Employee"],
		)
		with patch.object(api, "frappe", frappe_sin_permiso):
			self.assertFalse(api.tiene_acceso_app())

		frappe_guest = SimpleNamespace(
			session=SimpleNamespace(user="Guest"),
			get_roles=lambda: ["Guest"],
		)
		with patch.object(api, "frappe", frappe_guest):
			self.assertFalse(api.tiene_acceso_app())

		frappe_admin = SimpleNamespace(
			session=SimpleNamespace(user="Administrator"),
			get_roles=lambda: [],
		)
		with patch.object(api, "frappe", frappe_admin):
			self.assertTrue(api.tiene_acceso_app())


if __name__ == "__main__":
	unittest.main()
