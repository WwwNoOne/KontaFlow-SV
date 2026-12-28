"""Pruebas unitarias puras del Panel del despacho (KF-26)."""

from __future__ import annotations

import json
import unittest
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import patch

from kontaflow_sv import api, hooks
from kontaflow_sv.anexos_f07.resumen import (
	ESTADO_ANEXO_CON_ERRORES,
	ESTADO_ANEXO_DESCARGADO,
	ESTADO_ANEXO_VACIO,
	ESTADO_ANEXO_VALIDO,
)
from kontaflow_sv.panel import servicio as panel_servicio
from kontaflow_sv.panel.reglas import (
	TEXTO_AL_DIA,
	TEXTO_FALTA_EXCEDENTE,
	TEXTO_FALTA_REMANENTE,
	TEXTO_GUION,
	evaluar_meses_atrasados,
	formatear_iva_mes,
	formatear_mes,
	formatear_resumen_anexos,
	mes_por_defecto,
	ordenar_filas_panel,
	parsear_mes,
	titulo_mes,
)
from kontaflow_sv.periodo.reglas import (
	ESTADO_ABIERTO,
	ESTADO_CERRADO,
	ESTADO_DECLARADO,
	ESTADO_EN_REVISION,
)
from kontaflow_sv.tests.glosario_es_sv import ruta_raiz_repo

ROLES_ESPERADOS = {"System Manager", "Accounts Manager", "Accounts User", "Auxiliar KontaFlow"}


class TestMesesAtrasados(unittest.TestCase):
	def test_sin_periodos_anteriores_da_al_dia(self):
		res = evaluar_meses_atrasados([], 2026, 11)
		self.assertEqual(res["sin_declarar"], 0)
		self.assertEqual(res["sin_cerrar"], 0)
		self.assertEqual(res["total"], 0)
		self.assertTrue(res["al_dia"])
		self.assertEqual(res["texto"], TEXTO_AL_DIA)

	def test_mezcla_de_estados_anteriores(self):
		periodos = [
			{"anio": 2026, "mes": 7, "estado": ESTADO_CERRADO},
			{"anio": 2026, "mes": 8, "estado": ESTADO_ABIERTO},
			{"anio": 2026, "mes": 9, "estado": ESTADO_EN_REVISION},
			{"anio": 2026, "mes": 10, "estado": ESTADO_DECLARADO},
		]
		res = evaluar_meses_atrasados(periodos, 2026, 11)
		self.assertEqual(res["sin_declarar"], 2)
		self.assertEqual(res["sin_cerrar"], 1)
		self.assertEqual(res["total"], 3)
		self.assertFalse(res["al_dia"])
		self.assertEqual(res["texto"], "2 sin declarar · 1 sin cerrar")

	def test_solo_sin_declarar_o_solo_sin_cerrar(self):
		solo_abiertos = evaluar_meses_atrasados(
			[{"anio": 2026, "mes": 10, "estado": ESTADO_ABIERTO}],
			2026,
			11,
		)
		self.assertEqual(solo_abiertos["texto"], "1 sin declarar")

		solo_declarados = evaluar_meses_atrasados(
			[
				{"anio": 2026, "mes": 9, "estado": ESTADO_DECLARADO},
				{"anio": 2026, "mes": 10, "estado": ESTADO_DECLARADO},
			],
			2026,
			11,
		)
		self.assertEqual(solo_declarados["texto"], "2 sin cerrar")

	def test_periodos_del_mismo_mes_o_posteriores_no_cuentan(self):
		periodos = [
			{"anio": 2026, "mes": 11, "estado": ESTADO_ABIERTO},
			{"anio": 2026, "mes": 12, "estado": ESTADO_EN_REVISION},
			{"anio": 2027, "mes": 1, "estado": ESTADO_DECLARADO},
		]
		res = evaluar_meses_atrasados(periodos, 2026, 11)
		self.assertEqual(res["total"], 0)
		self.assertTrue(res["al_dia"])
		self.assertEqual(res["texto"], TEXTO_AL_DIA)

	def test_anio_anterior_si_cuenta(self):
		periodos = [{"anio": 2025, "mes": 12, "estado": ESTADO_ABIERTO}]
		res = evaluar_meses_atrasados(periodos, 2026, 1)
		self.assertEqual(res["sin_declarar"], 1)
		self.assertEqual(res["texto"], "1 sin declarar")


class TestResumenAnexos(unittest.TestCase):
	def test_sin_anexos_da_guion(self):
		res = formatear_resumen_anexos(None)
		self.assertEqual(res["texto"], TEXTO_GUION)
		self.assertEqual(res["nivel"], "neutro")
		self.assertIsNone(res["primer_anexo_con_errores"])

	def test_descargados_y_vacios(self):
		anexos = [
			{"anexo": "1", "estado": ESTADO_ANEXO_DESCARGADO},
			{"anexo": "2", "estado": ESTADO_ANEXO_VACIO},
			{"anexo": "3", "estado": ESTADO_ANEXO_DESCARGADO},
			{"anexo": "5", "estado": ESTADO_ANEXO_VACIO},
		]
		res = formatear_resumen_anexos(anexos)
		self.assertEqual(res["texto"], "2 descargados · 2 vacíos")
		self.assertEqual(res["nivel"], "normal")
		self.assertIsNone(res["primer_anexo_con_errores"])

	def test_todos_los_estados_sin_errores(self):
		anexos = [
			{"anexo": "1", "estado": ESTADO_ANEXO_DESCARGADO},
			{"anexo": "2", "estado": ESTADO_ANEXO_VALIDO},
			{"anexo": "3", "estado": ESTADO_ANEXO_VALIDO},
			{"anexo": "5", "estado": ESTADO_ANEXO_VACIO},
		]
		res = formatear_resumen_anexos(anexos)
		self.assertEqual(res["texto"], "1 descargado · 2 por descargar · 1 vacío")
		self.assertEqual(res["nivel"], "normal")

	def test_con_errores_tiene_prioridad(self):
		anexos = [
			{"anexo": "1", "estado": ESTADO_ANEXO_DESCARGADO},
			{"anexo": "2", "estado": ESTADO_ANEXO_VACIO},
			{"anexo": "3", "estado": ESTADO_ANEXO_CON_ERRORES},
			{"anexo": "5", "estado": ESTADO_ANEXO_VALIDO},
		]
		res = formatear_resumen_anexos(anexos)
		self.assertEqual(res["texto"], "1 con errores")
		self.assertEqual(res["nivel"], "bloqueo")
		self.assertEqual(res["primer_anexo_con_errores"], "3")

	def test_varios_con_errores_reporta_primero(self):
		anexos = [
			{"anexo": "1", "estado": ESTADO_ANEXO_CON_ERRORES},
			{"anexo": "3", "estado": ESTADO_ANEXO_CON_ERRORES},
		]
		res = formatear_resumen_anexos(anexos)
		self.assertEqual(res["texto"], "2 con errores")
		self.assertEqual(res["nivel"], "bloqueo")
		self.assertEqual(res["primer_anexo_con_errores"], "1")


class TestTextoIvaMes(unittest.TestCase):
	def test_sin_periodo_da_guion(self):
		res = formatear_iva_mes(None)
		self.assertEqual(res, {"texto": TEXTO_GUION, "nivel": "neutro"})

	def test_iva_a_pagar(self):
		estado = {
			"remanente": {"falta_indicar": False},
			"resumen": {"iva_mes": "1250.50", "iva_a_pagar": "1250.50", "remanente_siguiente": "0.00"},
		}
		res = formatear_iva_mes(estado)
		self.assertEqual(res, {"texto": "A pagar $1,250.50", "nivel": "normal"})

	def test_remanente_siguiente(self):
		estado = {
			"remanente": {"falta_indicar": False},
			"resumen": {"iva_mes": "-80.25", "iva_a_pagar": "0.00", "remanente_siguiente": "80.25"},
		}
		res = formatear_iva_mes(estado)
		self.assertEqual(res, {"texto": "Remanente $80.25", "nivel": "normal"})

	def test_saldo_cero(self):
		estado = {
			"remanente": {"falta_indicar": False},
			"resumen": {"iva_mes": "0.00", "iva_a_pagar": "0.00", "remanente_siguiente": "0.00"},
		}
		res = formatear_iva_mes(estado)
		self.assertEqual(res, {"texto": "A pagar $0.00", "nivel": "normal"})

	def test_falta_remanente_es_bloqueo(self):
		estado = {
			"remanente": {"falta_indicar": True},
			"resumen": {"iva_mes": None, "iva_a_pagar": None, "remanente_siguiente": None},
		}
		res = formatear_iva_mes(estado)
		self.assertEqual(res, {"texto": TEXTO_FALTA_REMANENTE, "nivel": "bloqueo"})

	def test_falta_excedente_es_bloqueo(self):
		"""Mutación que detecta: mostrar «A pagar $0.00» en el panel cuando falta indicar el excedente anterior."""
		estado = {
			"remanente": {"falta_indicar": False},
			"excedente": {"falta_indicar": True},
			"resumen": {
				"iva_mes": "100.00",
				"iva_a_pagar": None,
				"remanente_siguiente": "0.00",
				"excedente_siguiente": None,
				"total_a_pagar": None,
			},
		}
		res = formatear_iva_mes(estado)
		self.assertEqual(res, {"texto": TEXTO_FALTA_EXCEDENTE, "nivel": "bloqueo"})

	def test_total_a_pagar_con_iva_terceros_prevalece_en_panel(self):
		"""Mutación que detecta: ignorar total_a_pagar (IVA de terceros) cuando iva_a_pagar es 0.00."""
		estado = {
			"remanente": {"falta_indicar": False},
			"excedente": {"falta_indicar": False},
			"resumen": {
				"iva_mes": "-20.00",
				"iva_a_pagar": "0.00",
				"remanente_siguiente": "20.00",
				"excedente_siguiente": "5.00",
				"total_a_pagar": "12.50",
			},
		}
		res = formatear_iva_mes(estado)
		self.assertEqual(res, {"texto": "A pagar $12.50", "nivel": "normal"})

	def test_excedente_siguiente_sin_remanente_ni_pago(self):
		"""Mutación que detecta: mostrar «A pagar $0.00» cuando queda excedente siguiente sin remanente."""
		estado = {
			"remanente": {"falta_indicar": False},
			"excedente": {"falta_indicar": False},
			"resumen": {
				"iva_mes": "10.00",
				"iva_a_pagar": "0.00",
				"remanente_siguiente": "0.00",
				"excedente_siguiente": "15.00",
				"total_a_pagar": "0.00",
			},
		}
		res = formatear_iva_mes(estado)
		self.assertEqual(res, {"texto": "Excedente $15.00", "nivel": "normal"})

	def test_remanente_y_excedente_positivos_con_total_cero_muestra_ambos(self):
		"""Mutación que detecta: ocultar el excedente siguiente en el panel cuando también hay remanente siguiente y total a pagar 0.00."""
		estado = {
			"remanente": {"falta_indicar": False},
			"excedente": {"falta_indicar": False},
			"resumen": {
				"iva_mes": "-45.00",
				"iva_a_pagar": "0.00",
				"remanente_siguiente": "45.00",
				"excedente_siguiente": "15.00",
				"total_a_pagar": "0.00",
			},
		}
		res = formatear_iva_mes(estado)
		self.assertEqual(res, {"texto": "Remanente $45.00 · Excedente $15.00", "nivel": "normal"})


class TestOrdenFilas(unittest.TestCase):
	def test_pendientes_primero_y_despues_por_nombre(self):
		filas = [
			{"company": "Alpha", "company_name": "Alpha S.A.", "compras_por_revisar": 0},
			{"company": "Zeta", "company_name": "Zeta S.A.", "compras_por_revisar": 2},
			{
				"company": "Beta",
				"company_name": "Beta S.A.",
				"meses_atrasados": {"total": 1},
			},
			{"company": "Delta", "company_name": "Delta S.A.", "tiene_bloqueo": True},
			{"company": "Gamma", "company_name": "Gamma S.A."},
		]
		ordenadas = ordenar_filas_panel(filas)
		self.assertEqual(
			[f["company"] for f in ordenadas],
			["Beta", "Delta", "Zeta", "Alpha", "Gamma"],
		)


class TestMesPorDefectoYParseo(unittest.TestCase):
	def test_mes_por_defecto_es_anterior_al_actual(self):
		self.assertEqual(mes_por_defecto(date(2026, 12, 18)), (2026, 11))
		self.assertEqual(mes_por_defecto(date(2026, 3, 1)), (2026, 2))

	def test_mes_por_defecto_en_enero_da_diciembre_anterior(self):
		self.assertEqual(mes_por_defecto(date(2026, 1, 15)), (2025, 12))

	def test_parsear_mes_vacio_usa_defecto(self):
		self.assertEqual(parsear_mes(None, hoy=date(2026, 12, 18)), (2026, 11))
		self.assertEqual(parsear_mes("   ", hoy=date(2026, 1, 5)), (2025, 12))

	def test_parsear_mes_valido_e_invalido(self):
		self.assertEqual(parsear_mes("2026-11"), (2026, 11))
		self.assertEqual(formatear_mes(2026, 3), "2026-03")
		self.assertEqual(titulo_mes(2026, 11), "Noviembre 2026")
		with self.assertRaises(ValueError):
			parsear_mes("2026-13")
		with self.assertRaises(ValueError):
			parsear_mes("noviembre")


class TestConfiguracionNavegacionYJson(unittest.TestCase):
	def _cargar_json(self, ruta_relativa: str) -> dict:
		ruta = ruta_raiz_repo() / ruta_relativa
		return json.loads(ruta.read_text(encoding="utf-8"))

	def _verificar_modified_no_futuro(self, doc: dict, etiqueta: str) -> None:
		self.assertIn("modified", doc, f"{etiqueta} debe tener campo modified")
		fecha_mod = datetime.strptime(doc["modified"], "%Y-%m-%d %H:%M:%S.%f")
		self.assertLessEqual(
			fecha_mod,
			datetime.now(),
			f"{etiqueta} tiene modified futuro: {doc['modified']}",
		)

	def test_json_pagina_panel_despacho(self):
		"""Mutación que detecta: quitar un rol autorizado (incluido Auxiliar KontaFlow) o adelantar modified en panel_despacho.json."""
		doc = self._cargar_json("kontaflow_sv/kontaflow_sv/page/panel_despacho/panel_despacho.json")
		self.assertEqual(doc["doctype"], "Page")
		self.assertEqual(doc["name"], "panel-despacho")
		self.assertEqual(doc["page_name"], "panel-despacho")
		self.assertEqual(doc["title"], "Panel del despacho")
		self.assertEqual(doc["standard"], "Yes")
		roles = {r["role"] for r in doc["roles"]}
		self.assertEqual(roles, ROLES_ESPERADOS)
		self._verificar_modified_no_futuro(doc, "panel_despacho.json")

	def test_json_riel_dock(self):
		doc = self._cargar_json("kontaflow_sv/dock/kontaflow_sv/kontaflow_sv.json")
		por_titulo = {item["title"]: item for item in doc["items"]}
		self.assertIn("Inicio", por_titulo)
		self.assertEqual(por_titulo["Inicio"]["link_type"], "URL")
		self.assertEqual(por_titulo["Inicio"]["url"], "/desk/panel-despacho")

		self.assertIn("Accesos", por_titulo)
		self.assertEqual(por_titulo["Accesos"]["link_type"], "Workspace")
		self.assertEqual(por_titulo["Accesos"]["link_to"], "KontaFlow SV")
		self._verificar_modified_no_futuro(doc, "dock/kontaflow_sv/kontaflow_sv.json")

	def test_json_workspace_kontaflow(self):
		"""Mutación que detecta: quitar el atajo «Panel del despacho», quitar el enlace «Usuarios del despacho» o adelantar modified en el workspace."""
		doc = self._cargar_json("kontaflow_sv/kontaflow_sv/workspace/kontaflow_sv/kontaflow_sv.json")
		self.assertNotIn("Cuando haya datos, aquí verá el resumen del período", doc["content"])
		self.assertIn("Panel del despacho", doc["content"])
		atajos = {s["label"]: s for s in doc["shortcuts"]}
		self.assertIn("Panel del despacho", atajos)
		self.assertEqual(atajos["Panel del despacho"]["type"], "Page")
		self.assertEqual(atajos["Panel del despacho"]["link_to"], "panel-despacho")
		enlaces_config = [
			fila
			for fila in doc.get("links", [])
			if fila.get("type") == "Link" and fila.get("label") == "Usuarios del despacho"
		]
		self.assertEqual(len(enlaces_config), 1)
		self.assertEqual(enlaces_config[0].get("link_type"), "Page")
		self.assertEqual(enlaces_config[0].get("link_to"), "usuarios-despacho")
		self._verificar_modified_no_futuro(doc, "workspace/kontaflow_sv/kontaflow_sv.json")

	def test_hooks_add_to_apps_screen_apunta_al_panel(self):
		self.assertEqual(hooks.add_to_apps_screen[0]["route"], "/desk/panel-despacho")

	def test_pagina_y_endpoints_usan_los_mismos_roles(self):
		doc = self._cargar_json("kontaflow_sv/kontaflow_sv/page/panel_despacho/panel_despacho.json")
		roles_pagina = {r["role"] for r in doc["roles"]}
		self.assertEqual(roles_pagina, api.ROLES_ACCESO_APP)
		self.assertFalse(
			hasattr(panel_servicio, "ROLES_PANEL_DESPACHO"),
			"panel/servicio.py no debe duplicar ROLES_ACCESO_APP en una segunda constante",
		)

		class _ErrorPermiso(Exception):
			pass

		def _lanzar(msg, exc=None):
			raise (exc or _ErrorPermiso)(msg)

		for rol in roles_pagina:
			frappe_falso = SimpleNamespace(
				session=SimpleNamespace(user="contador@ejemplo.sv"),
				get_roles=lambda _r=rol: [_r, "Desk User"],
				PermissionError=_ErrorPermiso,
				throw=_lanzar,
			)
			with (
				patch.object(api, "frappe", frappe_falso),
				patch.object(panel_servicio, "frappe", frappe_falso),
				patch.object(panel_servicio, "_", lambda s: s),
			):
				self.assertTrue(api.tiene_acceso_app(), f"tiene_acceso_app debe permitir {rol!r}")
				panel_servicio._verificar_acceso_panel()

		frappe_sin_rol = SimpleNamespace(
			session=SimpleNamespace(user="sin_permiso@ejemplo.sv"),
			get_roles=lambda: ["Desk User", "Employee"],
			PermissionError=_ErrorPermiso,
			throw=_lanzar,
		)
		with (
			patch.object(api, "frappe", frappe_sin_rol),
			patch.object(panel_servicio, "frappe", frappe_sin_rol),
			patch.object(panel_servicio, "_", lambda s: s),
		):
			self.assertFalse(api.tiene_acceso_app())
			with self.assertRaises(_ErrorPermiso):
				panel_servicio._verificar_acceso_panel()

		# Comprobar que ambos comparten la misma constante (mutación en ROLES_ACCESO_APP).
		frappe_solo_especial = SimpleNamespace(
			session=SimpleNamespace(user="especial@ejemplo.sv"),
			get_roles=lambda: ["Rol Temporal Prueba"],
			PermissionError=_ErrorPermiso,
			throw=_lanzar,
		)
		with (
			patch.object(api, "ROLES_ACCESO_APP", frozenset({"Rol Temporal Prueba"})),
			patch.object(api, "frappe", frappe_solo_especial),
			patch.object(panel_servicio, "frappe", frappe_solo_especial),
			patch.object(panel_servicio, "_", lambda s: s),
		):
			self.assertTrue(api.tiene_acceso_app())
			panel_servicio._verificar_acceso_panel()
