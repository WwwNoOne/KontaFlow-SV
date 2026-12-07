"""Pruebas unitarias puras (sin base de datos) de ``kontaflow_sv.configuracion.sitio_sv``."""

from __future__ import annotations

import sys
import types
import unittest
from datetime import date
from unittest.mock import MagicMock, patch

from kontaflow_sv.configuracion.sitio_sv import (
	AJUSTES_SITIO_SV,
	APP_DEFECTO_SV,
	APPS_ASISTENTE,
	DOCTYPES_UNICOS_ORDEN,
	IDIOMA_RESPALDO_SV,
	IDIOMA_SV,
	LISTAS_PRECIOS_SV,
	MODOS_PAGO_SV,
	MONEDA_SV,
	MOTIVO_IDIOMA_INEXISTENTE,
	MOTIVO_IDIOMA_RESPALDO,
	MOTIVO_IDIOMA_SIN_RESPALDO,
	PAIS_SV,
	ZONA_HORARIA_INSTALACION,
	ZONA_HORARIA_SV,
	configurar_sitio_sv,
	planificar_sitio_sv,
)


def _valores_aplicados() -> dict[str, dict[str, object]]:
	valores: dict[str, dict[str, object]] = {dt: {} for dt in DOCTYPES_UNICOS_ORDEN}
	for ajuste in AJUSTES_SITIO_SV:
		valores[ajuste.doctype][ajuste.campo] = ajuste.valor
	return valores


def _estado_completo(anio_actual: int = 2026) -> dict[str, object]:
	return {
		"valores_actuales": _valores_aplicados(),
		"moneda_usd_habilitada": 1,
		"idioma_sv_existe": True,
		"raiz_grupo_articulos": "All Item Groups",
		"listas_precios_existentes": {
			"Standard Buying": {"name": "Standard Buying", "currency": "USD"},
			"Standard Selling": {"name": "Standard Selling", "currency": "USD"},
		},
		"modos_pago_existentes": {
			"Banco": {"name": "Banco", "type": "Bank"},
			"Caja chica": {"name": "Caja chica", "type": "Cash"},
		},
		"anios_fiscales_existentes": [
			{
				"name": str(anio_actual - 1),
				"year_start_date": f"{anio_actual - 1}-01-01",
				"year_end_date": f"{anio_actual - 1}-12-31",
				"companies": [],
			},
			{
				"name": str(anio_actual),
				"year_start_date": f"{anio_actual}-01-01",
				"year_end_date": f"{anio_actual}-12-31",
				"companies": [],
			},
		],
		"usuarios_existentes": [
			{"name": "Administrator", "time_zone": ZONA_HORARIA_SV},
		],
		"asistente_apps": {"frappe": 1, "erpnext": 1},
		"system_settings_setup_complete": 1,
		"anio_actual": anio_actual,
	}


def _construir_frappe_falso(
	*,
	permiso_error: bool = False,
	valores_actuales: dict[str, dict[str, object]] | None = None,
	moneda_usd_habilitada: int = 0,
	idioma_sv_existe: bool = True,
	idioma_respaldo_existe: bool = True,
	raiz_item_group: str | None = "All Item Groups",
	raices_por_doctype: dict[str, str | None] | None = None,
	territorio_sv_existe: bool = True,
	uom_nos_existe: bool = True,
	uoms_existentes: list[dict[str, object]] | None = None,
	listas_precios: list[dict[str, object]] | None = None,
	modos_pago: list[dict[str, object]] | None = None,
	anios_fiscales: list[dict[str, object]] | None = None,
	usuarios: list[dict[str, object]] | None = None,
	asistente_apps: list[dict[str, object]] | None = None,
	setup_complete: int = 0,
):
	"""Construye módulos simulados de ``frappe`` y ``erpnext`` para pruebas unitarias sin BD."""

	class PermissionErrorFake(Exception):
		pass

	class ValidationErrorFake(Exception):
		pass

	frappe_mod = types.ModuleType("frappe")
	frappe_mod.PermissionError = PermissionErrorFake
	frappe_mod.ValidationError = ValidationErrorFake
	frappe_mod.local = types.SimpleNamespace(lang="en")
	frappe_mod.flags = types.SimpleNamespace(ignore_permissions=False)

	def _only_for(role):
		if permiso_error:
			raise PermissionErrorFake(f"Sin rol {role}")

	frappe_mod.only_for = MagicMock(side_effect=_only_for)

	def _throw(msg, exc=ValidationErrorFake):
		raise exc(msg)

	frappe_mod.throw = MagicMock(side_effect=_throw)
	frappe_mod.clear_cache = MagicMock()
	frappe_mod.is_setup_complete = MagicMock(return_value=True)

	valores = valores_actuales or {
		"System Settings": {
			"country": "",
			"language": "en",
			"time_zone": "",
			"date_format": "yyyy-mm-dd",
			"number_format": "#,###.##",
			"currency": "INR",
			"currency_precision": "",
			"rounding_method": "Banker's Rounding (legacy)",
			"default_app": "",
		},
		"Global Defaults": {
			"default_currency": "INR",
			"country": "",
			"disable_rounded_total": 0,
		},
		"Accounts Settings": {
			"round_row_wise_tax": 1,
		},
	}

	docs_unicos: dict[str, MagicMock] = {}
	for dt, campos in valores.items():
		estado_doc = dict(campos)
		doc_mock = MagicMock(name=f"single_{dt}")
		doc_mock.get = MagicMock(side_effect=lambda k, d=None, _e=estado_doc: _e.get(k, d))
		doc_mock.set = MagicMock(side_effect=lambda k, v, _e=estado_doc: _e.__setitem__(k, v))
		doc_mock.save = MagicMock()
		docs_unicos[dt] = doc_mock

	frappe_mod.get_single = MagicMock(side_effect=lambda dt: docs_unicos[dt])

	docs_creados: list[dict[str, object]] = []

	def _get_doc(payload):
		doc_mock = MagicMock()
		doc_mock.insert = MagicMock(side_effect=lambda **kwargs: docs_creados.append(dict(payload)))
		return doc_mock

	frappe_mod.get_doc = MagicMock(side_effect=_get_doc)

	db_mock = MagicMock()
	db_mock.get_value = MagicMock(
		side_effect=lambda dt, name, field: (
			moneda_usd_habilitada if (dt == "Currency" and name == MONEDA_SV and field == "enabled") else None
		)
	)

	def _db_exists(dt, name):
		if dt == "Language" and name == IDIOMA_SV:
			return idioma_sv_existe
		if dt == "Language" and name == IDIOMA_RESPALDO_SV:
			return idioma_respaldo_existe
		if dt == "Territory" and name == PAIS_SV:
			return territorio_sv_existe
		if dt == "UOM" and name == "Nos":
			return uom_nos_existe
		return False

	db_mock.exists = MagicMock(side_effect=_db_exists)
	db_mock.get_single_value = MagicMock(
		side_effect=lambda dt, field: (
			setup_complete if (dt == "System Settings" and field == "setup_complete") else None
		)
	)
	db_mock.set_value = MagicMock()
	db_mock.set_single_value = MagicMock()
	db_mock.savepoint = MagicMock()
	db_mock.rollback = MagicMock()
	db_mock.release_savepoint = MagicMock()
	frappe_mod.db = db_mock

	def _get_all(doctype, **kwargs):
		if doctype == "Price List":
			return list(listas_precios or [])
		if doctype == "Mode of Payment":
			return list(modos_pago or [])
		if doctype == "Fiscal Year":
			return list(anios_fiscales or [])
		if doctype == "Fiscal Year Company":
			return []
		if doctype == "User":
			return list(
				usuarios
				if usuarios is not None
				else [{"name": "Administrator", "time_zone": ZONA_HORARIA_INSTALACION}]
			)
		if doctype == "Installed Application":
			return list(
				asistente_apps
				if asistente_apps is not None
				else [
					{"app_name": "frappe", "is_setup_complete": 0},
					{"app_name": "erpnext", "is_setup_complete": 0},
				]
			)
		if doctype == "UOM":
			return list(uoms_existentes or [])
		return []

	frappe_mod.get_all = MagicMock(side_effect=_get_all)

	utils_mod = types.ModuleType("frappe.utils")
	utils_mod.cint = lambda v: int(v or 0)
	utils_mod.nowdate = lambda: "2026-12-07"
	utils_mod.getdate = lambda s: date.fromisoformat(str(s)[:10])

	raices_estado: dict[str, str | None] = (
		dict(raices_por_doctype)
		if raices_por_doctype is not None
		else {
			"Item Group": raiz_item_group,
			"Territory": "All Territories",
			"Customer Group": "All Customer Groups",
			"Supplier Group": "All Supplier Groups",
		}
	)
	nestedset_mod = types.ModuleType("frappe.utils.nestedset")
	nestedset_mod.get_root_of = MagicMock(side_effect=lambda dt: raices_estado.get(dt))

	setup_wizard_mod = types.ModuleType("frappe.desk.page.setup_wizard.setup_wizard")
	setup_wizard_mod.enable_setup_wizard_complete = MagicMock()

	install_fixtures_mod = types.ModuleType("erpnext.setup.setup_wizard.operations.install_fixtures")
	install_fixtures_mod.install = MagicMock()

	erpnext_ops_mod = types.ModuleType("erpnext.setup.setup_wizard.operations")
	erpnext_ops_mod.install_fixtures = install_fixtures_mod

	modulos = {
		"frappe": frappe_mod,
		"frappe.utils": utils_mod,
		"frappe.utils.nestedset": nestedset_mod,
		"frappe.desk": types.ModuleType("frappe.desk"),
		"frappe.desk.page": types.ModuleType("frappe.desk.page"),
		"frappe.desk.page.setup_wizard": types.ModuleType("frappe.desk.page.setup_wizard"),
		"frappe.desk.page.setup_wizard.setup_wizard": setup_wizard_mod,
		"erpnext": types.ModuleType("erpnext"),
		"erpnext.setup": types.ModuleType("erpnext.setup"),
		"erpnext.setup.setup_wizard": types.ModuleType("erpnext.setup.setup_wizard"),
		"erpnext.setup.setup_wizard.operations": erpnext_ops_mod,
		"erpnext.setup.setup_wizard.operations.install_fixtures": install_fixtures_mod,
	}
	return modulos, frappe_mod, docs_unicos, docs_creados, setup_wizard_mod, install_fixtures_mod


class TestTablaConfiguracionSitioSV(unittest.TestCase):
	def test_tabla_sin_campos_repetidos_y_tipos_esperados(self):
		vistos: set[tuple[str, str]] = set()
		tipos_check = {
			("Global Defaults", "disable_rounded_total"),
			("Accounts Settings", "round_row_wise_tax"),
		}
		for ajuste in AJUSTES_SITIO_SV:
			clave = (ajuste.doctype, ajuste.campo)
			self.assertNotIn(clave, vistos, f"Campo repetido en AJUSTES_SITIO_SV: {clave}")
			vistos.add(clave)
			self.assertIn(ajuste.doctype, DOCTYPES_UNICOS_ORDEN)
			if clave in tipos_check:
				self.assertIsInstance(ajuste.valor, int)
				self.assertNotIsInstance(ajuste.valor, bool)
				self.assertIn(ajuste.valor, (0, 1))
			else:
				self.assertIsInstance(ajuste.valor, str)
				self.assertTrue(ajuste.valor.strip())

		self.assertEqual(len(AJUSTES_SITIO_SV), 13)
		self.assertIn(("System Settings", "default_app"), vistos)
		self.assertNotIn(("Global Defaults", "default_company"), vistos)
		self.assertNotIn(("System Settings", "time_format"), vistos)
		self.assertNotIn(("System Settings", "first_day_of_the_week"), vistos)

	def test_listas_precios_y_modos_pago_unicos(self):
		nombres_lp = [lp.nombre for lp in LISTAS_PRECIOS_SV]
		self.assertEqual(nombres_lp, ["Standard Buying", "Standard Selling"])
		self.assertEqual(len(set(nombres_lp)), len(nombres_lp))
		for lp in LISTAS_PRECIOS_SV:
			self.assertEqual(lp.currency, MONEDA_SV)

		nombres_mp = [mp.nombre for mp in MODOS_PAGO_SV]
		self.assertEqual(nombres_mp, ["Banco", "Caja chica"])
		self.assertEqual(len(set(nombres_mp)), len(nombres_mp))
		tipos_por_nombre = {mp.nombre: mp.tipo for mp in MODOS_PAGO_SV}
		self.assertEqual(tipos_por_nombre, {"Banco": "Bank", "Caja chica": "Cash"})


class TestPlanificarSitioSV(unittest.TestCase):
	def test_plan_con_valores_distintos_lista_cada_cambio(self):
		plan = planificar_sitio_sv(
			valores_actuales={
				"System Settings": {
					"country": "",
					"language": "en",
					"time_zone": "Asia/Kolkata",
					"date_format": "yyyy-mm-dd",
					"number_format": "#,##,###.##",
					"currency": "INR",
					"currency_precision": "",
					"rounding_method": "Banker's Rounding (legacy)",
					"default_app": "",
				},
				"Global Defaults": {
					"default_currency": "INR",
					"country": "",
					"disable_rounded_total": 0,
				},
				"Accounts Settings": {
					"round_row_wise_tax": 1,
				},
			},
			moneda_usd_habilitada=0,
			idioma_sv_existe=True,
			raiz_grupo_articulos=None,
			listas_precios_existentes={},
			modos_pago_existentes={},
			anios_fiscales_existentes=[],
			asistente_apps={"frappe": 0, "erpnext": 0},
			system_settings_setup_complete=0,
			anio_actual=2026,
		)

		self.assertEqual(plan["estado"], "cambios pendientes")
		self.assertTrue(plan["tiene_cambios"])
		self.assertEqual(len(plan["cambios_ajustes"]), len(AJUSTES_SITIO_SV))
		for cambio in plan["cambios_ajustes"]:
			self.assertEqual(cambio["accion"], "cambiar")
			self.assertIn("actual", cambio)
			self.assertIn("nuevo", cambio)
			self.assertNotEqual(cambio["actual"], cambio["nuevo"])

		self.assertEqual(plan["moneda_usd"]["accion"], "cambiar")
		self.assertEqual(plan["moneda_usd"]["actual"], 0)
		self.assertEqual(plan["moneda_usd"]["nuevo"], 1)

		self.assertEqual(plan["datos_base"]["accion"], "crear")
		self.assertEqual(plan["datos_base"]["name"], PAIS_SV)
		self.assertEqual(plan["datos_base"]["idioma"], IDIOMA_SV)

		self.assertEqual(plan["anio_inicial"], 2025)
		self.assertEqual([fy["name"] for fy in plan["anios_fiscales"]], ["2025", "2026"])
		self.assertTrue(all(fy["accion"] == "crear" for fy in plan["anios_fiscales"]))
		self.assertTrue(plan["asistente"]["marcar_completado"])
		self.assertEqual(plan["asistente"]["apps_pendientes"], list(APPS_ASISTENTE))
		self.assertEqual(plan["omitidos"], [])

	def test_plan_con_valores_aplicados_queda_sin_cambios(self):
		plan = planificar_sitio_sv(**_estado_completo(anio_actual=2026))

		self.assertEqual(plan["estado"], "sin cambios")
		self.assertFalse(plan["tiene_cambios"])
		self.assertEqual(plan["cambios_ajustes"], [])
		self.assertTrue(all(a["accion"] == "sin cambios" for a in plan["ajustes"]))
		self.assertEqual(plan["moneda_usd"]["accion"], "sin cambios")
		self.assertEqual(plan["crear"], [])
		self.assertFalse(plan["asistente"]["marcar_completado"])
		self.assertEqual(plan["asistente"]["accion"], "sin cambios")
		self.assertEqual(plan["datos_base"]["accion"], "omitir")
		self.assertEqual(len(plan["omitidos"]), 1)

	def test_idioma_inexistente_se_omite_con_motivo(self):
		estado = _estado_completo(anio_actual=2026)
		estado["idioma_sv_existe"] = False
		plan = planificar_sitio_sv(**estado)

		ajuste_idioma = next(
			a for a in plan["ajustes"] if a["doctype"] == "System Settings" and a["campo"] == "language"
		)
		self.assertEqual(ajuste_idioma["accion"], "omitir")
		self.assertEqual(ajuste_idioma["motivo"], MOTIVO_IDIOMA_INEXISTENTE)
		self.assertIn(ajuste_idioma, plan["omitidos"])
		self.assertEqual(plan["advertencias"], [])

	def test_idioma_sv_inexistente_con_idioma_vacio_usa_respaldo_es(self):
		estado = _estado_completo(anio_actual=2026)
		estado["valores_actuales"]["System Settings"]["language"] = None
		estado["idioma_sv_existe"] = False
		plan = planificar_sitio_sv(**estado, idioma_respaldo_existe=True)

		ajuste_idioma = next(
			a for a in plan["ajustes"] if a["doctype"] == "System Settings" and a["campo"] == "language"
		)
		self.assertEqual(ajuste_idioma["accion"], "cambiar")
		self.assertEqual(ajuste_idioma["actual"], "")
		self.assertEqual(ajuste_idioma["nuevo"], IDIOMA_RESPALDO_SV)
		self.assertTrue(ajuste_idioma["advertencia"])
		self.assertEqual(ajuste_idioma["motivo"], MOTIVO_IDIOMA_RESPALDO)
		self.assertIn(ajuste_idioma, plan["cambios_ajustes"])
		self.assertIn(ajuste_idioma, plan["advertencias"])
		self.assertNotIn(ajuste_idioma, plan["omitidos"])
		self.assertTrue(plan["tiene_cambios"])

		# Si tampoco existe el idioma de respaldo «es», el plan se marca bloqueado.
		plan_sin_respaldo = planificar_sitio_sv(**estado, idioma_respaldo_existe=False)
		ajuste_sin_respaldo = next(
			a
			for a in plan_sin_respaldo["ajustes"]
			if a["doctype"] == "System Settings" and a["campo"] == "language"
		)
		self.assertEqual(ajuste_sin_respaldo["accion"], "bloqueado")
		self.assertEqual(ajuste_sin_respaldo["motivo"], MOTIVO_IDIOMA_SIN_RESPALDO)
		self.assertIn(ajuste_sin_respaldo, plan_sin_respaldo["errores"])
		self.assertEqual(plan_sin_respaldo["estado"], "bloqueado")
		self.assertEqual(plan_sin_respaldo["advertencias"], [])

	def test_idioma_sv_inexistente_con_idioma_actual_no_vacio_mantiene_omision(self):
		estado = _estado_completo(anio_actual=2026)
		estado["valores_actuales"]["System Settings"]["language"] = "en"
		estado["idioma_sv_existe"] = False
		plan = planificar_sitio_sv(**estado, idioma_respaldo_existe=True)

		ajuste_idioma = next(
			a for a in plan["ajustes"] if a["doctype"] == "System Settings" and a["campo"] == "language"
		)
		self.assertEqual(ajuste_idioma["accion"], "omitir")
		self.assertEqual(ajuste_idioma["actual"], "en")
		self.assertEqual(ajuste_idioma["nuevo"], IDIOMA_SV)
		self.assertEqual(ajuste_idioma["motivo"], MOTIVO_IDIOMA_INEXISTENTE)
		self.assertIn(ajuste_idioma, plan["omitidos"])
		self.assertNotIn(ajuste_idioma, plan["cambios_ajustes"])
		self.assertEqual(plan["advertencias"], [])
		self.assertFalse(plan["tiene_cambios"])

	def test_rango_anios_fiscales_por_defecto_y_rechazo_posterior(self):
		estado = _estado_completo(anio_actual=2026)
		estado["anios_fiscales_existentes"] = []
		plan_defecto = planificar_sitio_sv(**estado)
		self.assertEqual(plan_defecto["anio_inicial"], 2025)
		self.assertEqual([fy["name"] for fy in plan_defecto["anios_fiscales"]], ["2025", "2026"])

		plan_personalizado = planificar_sitio_sv(**estado, anio_inicial=2024)
		self.assertEqual(
			[fy["name"] for fy in plan_personalizado["anios_fiscales"]], ["2024", "2025", "2026"]
		)

		with self.assertRaises(ValueError):
			planificar_sitio_sv(**estado, anio_inicial=2027)

		with self.assertRaises(ValueError):
			planificar_sitio_sv(**estado, anio_inicial="no_entero")

	def test_anios_fiscales_existentes_traslapados_o_con_empresas_se_omiten(self):
		estado = _estado_completo(anio_actual=2026)
		estado["anios_fiscales_existentes"] = [
			{
				"name": "2024",
				"year_start_date": "2024-01-01",
				"year_end_date": "2024-12-31",
				"companies": ["Empresa Demo SA"],
			},
			{
				"name": "2025-2026",
				"year_start_date": "2025-07-01",
				"year_end_date": "2026-06-30",
				"companies": [],
			},
		]

		plan = planificar_sitio_sv(**estado, anio_inicial=2024)
		por_anio = {fy["name"]: fy for fy in plan["anios_fiscales"]}

		self.assertEqual(por_anio["2024"]["accion"], "omitir")
		self.assertIn("Empresa Demo SA", por_anio["2024"]["motivo"])

		self.assertEqual(por_anio["2025"]["accion"], "omitir")
		self.assertIn("2025-2026", por_anio["2025"]["motivo"])

		self.assertEqual(por_anio["2026"]["accion"], "omitir")
		self.assertIn("2025-2026", por_anio["2026"]["motivo"])

		self.assertEqual(plan["crear"], [])

	def test_lista_precios_otra_moneda_y_modo_pago_otro_tipo_se_omiten(self):
		estado = _estado_completo(anio_actual=2026)
		estado["listas_precios_existentes"] = {
			"Standard Buying": {"name": "Standard Buying", "currency": "EUR"},
			"Standard Selling": {"name": "Standard Selling", "currency": "USD"},
		}
		estado["modos_pago_existentes"] = {
			"Banco": {"name": "Banco", "type": "Cash"},
			"Caja chica": {"name": "Caja chica", "type": "Cash"},
		}

		plan = planificar_sitio_sv(**estado)
		lp_buying = next(lp for lp in plan["listas_precios"] if lp["name"] == "Standard Buying")
		self.assertEqual(lp_buying["accion"], "omitir")
		self.assertEqual(lp_buying["currency_actual"], "EUR")
		self.assertIn("EUR", lp_buying["motivo"])

		mp_banco = next(mp for mp in plan["modos_pago"] if mp["name"] == "Banco")
		self.assertEqual(mp_banco["accion"], "omitir")
		self.assertEqual(mp_banco["type_actual"], "Cash")
		self.assertIn("Cash", mp_banco["motivo"])

		self.assertEqual(plan["crear"], [])

	def test_usuarios_zona_horaria_cambia_vacio_y_kolkata_y_omite_otra_zona(self):
		estado = _estado_completo(anio_actual=2026)
		estado["usuarios_existentes"] = [
			{"name": "Administrator", "time_zone": ZONA_HORARIA_INSTALACION},
			{"name": "vacio@ejemplo.sv", "time_zone": ""},
			{"name": "nulo@ejemplo.sv", "time_zone": None},
			{"name": "gt@ejemplo.sv", "time_zone": "America/Guatemala"},
			{"name": "sv@ejemplo.sv", "time_zone": ZONA_HORARIA_SV},
		]

		plan = planificar_sitio_sv(**estado)
		por_usuario = {u["name"]: u for u in plan["usuarios_zona_horaria"]}

		self.assertEqual(por_usuario["Administrator"]["accion"], "cambiar")
		self.assertEqual(por_usuario["Administrator"]["actual"], ZONA_HORARIA_INSTALACION)
		self.assertEqual(por_usuario["Administrator"]["nuevo"], ZONA_HORARIA_SV)

		self.assertEqual(por_usuario["vacio@ejemplo.sv"]["accion"], "cambiar")
		self.assertEqual(por_usuario["vacio@ejemplo.sv"]["actual"], "")
		self.assertEqual(por_usuario["vacio@ejemplo.sv"]["nuevo"], ZONA_HORARIA_SV)

		self.assertEqual(por_usuario["nulo@ejemplo.sv"]["accion"], "cambiar")
		self.assertEqual(por_usuario["nulo@ejemplo.sv"]["actual"], "")
		self.assertEqual(por_usuario["nulo@ejemplo.sv"]["nuevo"], ZONA_HORARIA_SV)

		self.assertEqual(por_usuario["gt@ejemplo.sv"]["accion"], "omitir")
		self.assertEqual(por_usuario["gt@ejemplo.sv"]["actual"], "America/Guatemala")
		self.assertIn("America/Guatemala", por_usuario["gt@ejemplo.sv"]["motivo"])
		self.assertIn(por_usuario["gt@ejemplo.sv"], plan["omitidos"])

		self.assertEqual(por_usuario["sv@ejemplo.sv"]["accion"], "sin cambios")
		self.assertEqual(por_usuario["sv@ejemplo.sv"]["actual"], ZONA_HORARIA_SV)
		self.assertTrue(plan["tiene_cambios"])
		self.assertEqual(plan["estado"], "cambios pendientes")

	def test_usuarios_zona_horaria_solo_sv_o_personalizada_queda_sin_cambios(self):
		estado = _estado_completo(anio_actual=2026)
		estado["usuarios_existentes"] = [
			{"name": "Administrator", "time_zone": ZONA_HORARIA_SV},
			{"name": "gt@ejemplo.sv", "time_zone": "America/Guatemala"},
		]

		plan = planificar_sitio_sv(**estado)
		self.assertFalse(plan["tiene_cambios"])
		self.assertEqual(plan["estado"], "sin cambios")
		por_usuario = {u["name"]: u for u in plan["usuarios_zona_horaria"]}
		self.assertEqual(por_usuario["Administrator"]["accion"], "sin cambios")
		self.assertEqual(por_usuario["gt@ejemplo.sv"]["accion"], "omitir")

	def test_default_app_en_vista_previa_e_idempotencia(self):
		estado = _estado_completo(anio_actual=2026)
		estado["valores_actuales"]["System Settings"]["default_app"] = ""
		plan_cambio = planificar_sitio_sv(**estado)

		ajuste_cambio = next(
			a
			for a in plan_cambio["ajustes"]
			if a["doctype"] == "System Settings" and a["campo"] == "default_app"
		)
		self.assertEqual(ajuste_cambio["accion"], "cambiar")
		self.assertEqual(ajuste_cambio["actual"], "")
		self.assertEqual(ajuste_cambio["nuevo"], APP_DEFECTO_SV)
		self.assertIn(ajuste_cambio, plan_cambio["cambios_ajustes"])
		self.assertTrue(plan_cambio["tiene_cambios"])

		estado["valores_actuales"]["System Settings"]["default_app"] = APP_DEFECTO_SV
		plan_igual = planificar_sitio_sv(**estado)
		ajuste_igual = next(
			a
			for a in plan_igual["ajustes"]
			if a["doctype"] == "System Settings" and a["campo"] == "default_app"
		)
		self.assertEqual(ajuste_igual["accion"], "sin cambios")
		self.assertEqual(ajuste_igual["actual"], APP_DEFECTO_SV)
		self.assertEqual(ajuste_igual["nuevo"], APP_DEFECTO_SV)
		self.assertNotIn(ajuste_igual, plan_igual["cambios_ajustes"])
		self.assertFalse(plan_igual["tiene_cambios"])


class TestServicioSitioSVConMocks(unittest.TestCase):
	"""Pruebas unitarias de las guardas del servicio (permisos, confirmar=0 y no tocar existentes)."""

	def test_rechaza_sin_system_manager_antes_de_leer_o_escribir(self):
		modulos, frappe_mod, docs_unicos, docs_creados, _, _ = _construir_frappe_falso(permiso_error=True)
		with patch.dict(sys.modules, modulos):
			with self.assertRaises(frappe_mod.PermissionError):
				configurar_sitio_sv(confirmar=1)

		frappe_mod.only_for.assert_called_once_with("System Manager")
		frappe_mod.get_single.assert_not_called()
		frappe_mod.db.set_value.assert_not_called()
		frappe_mod.db.set_single_value.assert_not_called()
		self.assertEqual(docs_creados, [])
		for doc in docs_unicos.values():
			doc.save.assert_not_called()

	def test_confirmar_cero_no_escribe_nada(self):
		modulos, frappe_mod, docs_unicos, docs_creados, setup_mod, fixtures_mod = _construir_frappe_falso(
			raiz_item_group=None
		)
		with patch.dict(sys.modules, modulos):
			res = configurar_sitio_sv(confirmar=0)

		self.assertFalse(res["aplicado"])
		self.assertTrue(res["tiene_cambios"])
		frappe_mod.db.savepoint.assert_not_called()
		frappe_mod.db.set_value.assert_not_called()
		frappe_mod.db.set_single_value.assert_not_called()
		setup_mod.enable_setup_wizard_complete.assert_not_called()
		fixtures_mod.install.assert_not_called()
		self.assertEqual(docs_creados, [])
		for doc in docs_unicos.values():
			doc.save.assert_not_called()

	def test_confirmar_uno_no_modifica_lista_precios_otra_moneda(self):
		modulos, frappe_mod, _, docs_creados, _, _ = _construir_frappe_falso(
			listas_precios=[{"name": "Standard Buying", "currency": "EUR"}],
		)
		with patch.dict(sys.modules, modulos):
			res = configurar_sitio_sv(confirmar=1)

		self.assertTrue(res["aplicado"])
		# Solo se crea Standard Selling; Standard Buying en EUR no se toca ni por insert ni por set_value.
		creadas_lp = [d["price_list_name"] for d in docs_creados if d.get("doctype") == "Price List"]
		self.assertEqual(creadas_lp, ["Standard Selling"])
		for llamada in frappe_mod.db.set_value.call_args_list:
			self.assertNotEqual(llamada.args[0], "Price List")

	def test_confirmar_uno_sin_es_sv_y_language_vacio_aplica_respaldo_es(self):
		valores = _valores_aplicados()
		valores["System Settings"]["language"] = None
		modulos, _, docs_unicos, _, _, _ = _construir_frappe_falso(
			valores_actuales=valores,
			moneda_usd_habilitada=1,
			idioma_sv_existe=False,
			idioma_respaldo_existe=True,
			usuarios=[{"name": "Administrator", "time_zone": ZONA_HORARIA_SV}],
			asistente_apps=[
				{"app_name": "frappe", "is_setup_complete": 1},
				{"app_name": "erpnext", "is_setup_complete": 1},
			],
			setup_complete=1,
		)
		with patch.dict(sys.modules, modulos):
			res = configurar_sitio_sv(confirmar=1)

		self.assertTrue(res["aplicado"])
		self.assertEqual(len(res["advertencias"]), 1)
		self.assertEqual(res["advertencias"][0]["nuevo"], IDIOMA_RESPALDO_SV)
		self.assertEqual(res["advertencias"][0]["motivo"], MOTIVO_IDIOMA_RESPALDO)
		docs_unicos["System Settings"].set.assert_any_call("language", IDIOMA_RESPALDO_SV)
		docs_unicos["System Settings"].save.assert_called_once_with(ignore_permissions=True)

	def test_confirmar_uno_actualiza_solo_usuarios_con_zona_reemplazable(self):
		modulos, frappe_mod, _, _, _, _ = _construir_frappe_falso(
			valores_actuales=_valores_aplicados(),
			moneda_usd_habilitada=1,
			idioma_sv_existe=True,
			listas_precios=[
				{"name": "Standard Buying", "currency": MONEDA_SV},
				{"name": "Standard Selling", "currency": MONEDA_SV},
			],
			modos_pago=[
				{"name": "Banco", "type": "Bank"},
				{"name": "Caja chica", "type": "Cash"},
			],
			anios_fiscales=[
				{"name": "2025", "year_start_date": "2025-01-01", "year_end_date": "2025-12-31"},
				{"name": "2026", "year_start_date": "2026-01-01", "year_end_date": "2026-12-31"},
			],
			usuarios=[
				{"name": "Administrator", "time_zone": ZONA_HORARIA_INSTALACION},
				{"name": "vacio@ejemplo.sv", "time_zone": None},
				{"name": "gt@ejemplo.sv", "time_zone": "America/Guatemala"},
				{"name": "sv@ejemplo.sv", "time_zone": ZONA_HORARIA_SV},
			],
			asistente_apps=[
				{"app_name": "frappe", "is_setup_complete": 1},
				{"app_name": "erpnext", "is_setup_complete": 1},
			],
			setup_complete=1,
		)
		with patch.dict(sys.modules, modulos):
			res = configurar_sitio_sv(confirmar=1)

		self.assertTrue(res["aplicado"])
		self.assertTrue(res["tiene_cambios"])
		frappe_mod.db.savepoint.assert_called_once_with("kf_configurar_sitio_sv")
		frappe_mod.db.release_savepoint.assert_called_once_with("kf_configurar_sitio_sv")
		llamadas_user = [
			llamada.args
			for llamada in frappe_mod.db.set_value.call_args_list
			if llamada.args and llamada.args[0] == "User"
		]
		self.assertEqual(
			llamadas_user,
			[
				("User", "Administrator", "time_zone", ZONA_HORARIA_SV),
				("User", "vacio@ejemplo.sv", "time_zone", ZONA_HORARIA_SV),
			],
		)

	def test_idioma_vacio_sin_es_sv_ni_es_bloquea_y_no_escribe(self):
		valores = _valores_aplicados()
		valores["System Settings"]["language"] = ""
		modulos, frappe_mod, docs_unicos, docs_creados, setup_mod, fixtures_mod = _construir_frappe_falso(
			valores_actuales=valores,
			idioma_sv_existe=False,
			idioma_respaldo_existe=False,
		)
		with patch.dict(sys.modules, modulos):
			plan = configurar_sitio_sv(confirmar=0)
			self.assertFalse(plan["aplicado"])
			self.assertEqual(plan["estado"], "bloqueado")
			self.assertEqual(len(plan["errores"]), 1)
			self.assertEqual(plan["errores"][0]["motivo"], MOTIVO_IDIOMA_SIN_RESPALDO)

			with self.assertRaisesRegex(frappe_mod.ValidationError, "System Settings.language"):
				configurar_sitio_sv(confirmar=1)

		frappe_mod.db.savepoint.assert_not_called()
		frappe_mod.db.set_value.assert_not_called()
		frappe_mod.db.set_single_value.assert_not_called()
		setup_mod.enable_setup_wizard_complete.assert_not_called()
		fixtures_mod.install.assert_not_called()
		self.assertEqual(docs_creados, [])
		for doc in docs_unicos.values():
			doc.save.assert_not_called()

	def test_datos_base_incompletos_tras_install_fixtures_lanza_y_revierte(self):
		modulos, frappe_mod, _, _, setup_mod, fixtures_mod = _construir_frappe_falso(
			raices_por_doctype={
				"Item Group": None,
				"Territory": None,
				"Customer Group": "All Customer Groups",
				"Supplier Group": None,
			},
			territorio_sv_existe=False,
			uom_nos_existe=False,
			uoms_existentes=[],
		)
		with patch.dict(sys.modules, modulos):
			with self.assertRaises(frappe_mod.ValidationError) as ctx:
				configurar_sitio_sv(confirmar=1)

		mensaje = str(ctx.exception)
		self.assertIn("Item Group", mensaje)
		self.assertIn("Territory", mensaje)
		self.assertIn("Supplier Group", mensaje)
		self.assertIn(PAIS_SV, mensaje)
		self.assertIn("UOM", mensaje)
		fixtures_mod.install.assert_called_once_with(PAIS_SV)
		frappe_mod.db.rollback.assert_called_once_with(save_point="kf_configurar_sitio_sv")
		frappe_mod.db.release_savepoint.assert_not_called()
		frappe_mod.clear_cache.assert_called_once()
		setup_mod.enable_setup_wizard_complete.assert_not_called()
		frappe_mod.db.set_single_value.assert_not_called()

	def test_datos_base_completos_tras_install_fixtures_no_lanza_y_completa(self):
		raices = {
			"Item Group": None,
			"Territory": None,
			"Customer Group": None,
			"Supplier Group": None,
		}
		modulos, frappe_mod, _, _, setup_mod, fixtures_mod = _construir_frappe_falso(
			raices_por_doctype=raices,
			territorio_sv_existe=True,
			uom_nos_existe=True,
		)
		nestedset_mod = modulos["frappe.utils.nestedset"]
		nestedset_mod.get_root_of.side_effect = lambda dt: raices.get(dt)

		def _simular_install(pais):
			raices["Item Group"] = "All Item Groups"
			raices["Territory"] = "All Territories"
			raices["Customer Group"] = "All Customer Groups"
			raices["Supplier Group"] = "All Supplier Groups"

		fixtures_mod.install.side_effect = _simular_install

		with patch.dict(sys.modules, modulos):
			res = configurar_sitio_sv(confirmar=1)

		self.assertTrue(res["aplicado"])
		fixtures_mod.install.assert_called_once_with(PAIS_SV)
		frappe_mod.db.rollback.assert_not_called()
		frappe_mod.db.release_savepoint.assert_called_once_with("kf_configurar_sitio_sv")
		self.assertEqual(setup_mod.enable_setup_wizard_complete.call_count, len(APPS_ASISTENTE))

	def test_rollback_restaura_lang_y_limpia_cache(self):
		modulos, frappe_mod, docs_unicos, _, _, _ = _construir_frappe_falso()
		frappe_mod.local.lang = "en"

		def _fallar_al_guardar(**kwargs):
			frappe_mod.local.lang = IDIOMA_SV
			raise RuntimeError("Fallo simulado")

		docs_unicos["System Settings"].save.side_effect = _fallar_al_guardar

		with patch.dict(sys.modules, modulos):
			with self.assertRaisesRegex(RuntimeError, "Fallo simulado"):
				configurar_sitio_sv(confirmar=1)

		frappe_mod.db.rollback.assert_called_once_with(save_point="kf_configurar_sitio_sv")
		frappe_mod.clear_cache.assert_called_once()
		self.assertEqual(frappe_mod.local.lang, "en")


if __name__ == "__main__":
	unittest.main()
