"""Pruebas de integración de configuración SV del sitio sobre ``kf.localhost``.

Cada prueba respalda todos los ajustes globales y registros tocados y verifica
su restauración exacta en ``addCleanup``, incluido ``frappe.is_setup_complete()``.
La llamada a ``install_fixtures.install`` se simula con ``patch`` porque crea
cientos de registros globales (UOMs, grupos, territorios, plantillas); el
orquestador la verifica en un sitio desechable.
"""

from __future__ import annotations

import uuid
from unittest.mock import patch

import frappe
from erpnext.setup.doctype.global_defaults.global_defaults import ROUNDED_TOTAL_DOCTYPES
from frappe.tests import IntegrationTestCase
from frappe.utils import cint, getdate, nowdate

from kontaflow_sv.api import configurar_sitio_sv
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
	PAIS_SV,
	ZONA_HORARIA_SV,
)


class TestSitioSVIntegracion(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self.addCleanup(self._restaurar_usuario_admin)
		self._respaldar_estado_sitio()

	def _restaurar_usuario_admin(self):
		frappe.set_user("Administrator")

	def _capturar_snapshot(self) -> dict[str, object]:
		unicos: dict[str, dict[str, object]] = {}
		for doctype in DOCTYPES_UNICOS_ORDEN:
			doc = frappe.get_single(doctype)
			campos = [a.campo for a in AJUSTES_SITIO_SV if a.doctype == doctype]
			if doctype == "System Settings":
				campos.append("setup_complete")
			if doctype == "Global Defaults":
				campos.append("default_company")
			unicos[doctype] = {campo: doc.get(campo) for campo in campos}

		moneda_usd = cint(frappe.db.get_value("Currency", MONEDA_SV, "enabled") or 0)
		asistente_apps = {
			row["app_name"]: cint(row["is_setup_complete"])
			for row in frappe.get_all(
				"Installed Application",
				filters={"app_name": ["in", list(APPS_ASISTENTE)]},
				fields=["app_name", "is_setup_complete"],
			)
		}
		listas_precios = {
			row["name"]: dict(row)
			for row in frappe.get_all(
				"Price List",
				filters={"name": ["in", [lp.nombre for lp in LISTAS_PRECIOS_SV]]},
				fields=["name", "currency", "buying", "selling", "enabled"],
			)
		}
		modos_pago = {
			row["name"]: dict(row)
			for row in frappe.get_all(
				"Mode of Payment",
				filters={"name": ["in", [mp.nombre for mp in MODOS_PAGO_SV]]},
				fields=["name", "type", "enabled"],
			)
		}
		anios_fiscales = set(frappe.get_all("Fiscal Year", pluck="name"))
		usuarios_zona_horaria = {
			row["name"]: row.get("time_zone")
			for row in frappe.get_all(
				"User",
				filters={"enabled": 1, "user_type": "System User"},
				fields=["name", "time_zone"],
				limit_page_length=0,
			)
		}
		if "Administrator" not in usuarios_zona_horaria and frappe.db.exists("User", "Administrator"):
			usuarios_zona_horaria["Administrator"] = frappe.db.get_value("User", "Administrator", "time_zone")
		property_setters = set(
			frappe.get_all(
				"Property Setter",
				filters={"doc_type": ["in", list(ROUNDED_TOTAL_DOCTYPES)]},
				pluck="name",
			)
		)
		campos_ss = [a.campo for a in AJUSTES_SITIO_SV if a.doctype == "System Settings"]
		defaults_sistema = {clave: frappe.db.get_default(clave) for clave in [*campos_ss, "lang"]}
		lang_local = (hasattr(frappe.local, "lang"), getattr(frappe.local, "lang", None))
		return {
			"unicos": unicos,
			"defaults_sistema": defaults_sistema,
			"lang_local": lang_local,
			"moneda_usd": moneda_usd,
			"asistente_apps": asistente_apps,
			"is_setup_complete": frappe.is_setup_complete(),
			"listas_precios": listas_precios,
			"modos_pago": modos_pago,
			"anios_fiscales": anios_fiscales,
			"usuarios_zona_horaria": usuarios_zona_horaria,
			"property_setters": property_setters,
		}

	def _respaldar_estado_sitio(self):
		self.snapshot_inicial = self._capturar_snapshot()
		self.usuarios_creados: list[str] = []
		self.addCleanup(self._restaurar_estado_sitio)

	def _restaurar_estado_sitio(self):
		frappe.set_user("Administrator")
		hubo_cambios = False

		for correo in reversed(self.usuarios_creados):
			if frappe.db.exists("User", correo):
				frappe.delete_doc("User", correo, force=True, ignore_permissions=True)
				hubo_cambios = True

		# Eliminar registros nuevos creados durante la prueba.
		anios_actuales = set(frappe.get_all("Fiscal Year", pluck="name"))
		for fy in sorted(anios_actuales - self.snapshot_inicial["anios_fiscales"]):
			if frappe.db.exists("Fiscal Year", fy):
				frappe.delete_doc("Fiscal Year", fy, force=True, ignore_permissions=True)
				hubo_cambios = True

		for mp in MODOS_PAGO_SV:
			prev = self.snapshot_inicial["modos_pago"].get(mp.nombre)
			if prev is None:
				if frappe.db.exists("Mode of Payment", mp.nombre):
					frappe.delete_doc("Mode of Payment", mp.nombre, force=True, ignore_permissions=True)
					hubo_cambios = True
			elif frappe.db.exists("Mode of Payment", mp.nombre):
				doc = frappe.get_doc("Mode of Payment", mp.nombre)
				if doc.type != prev["type"] or cint(doc.enabled) != cint(prev["enabled"]):
					doc.type = prev["type"]
					doc.enabled = prev["enabled"]
					doc.save(ignore_permissions=True)
					hubo_cambios = True

		for lp in LISTAS_PRECIOS_SV:
			prev = self.snapshot_inicial["listas_precios"].get(lp.nombre)
			if prev is None:
				if frappe.db.exists("Price List", lp.nombre):
					frappe.delete_doc("Price List", lp.nombre, force=True, ignore_permissions=True)
					hubo_cambios = True
			elif frappe.db.exists("Price List", lp.nombre):
				doc = frappe.get_doc("Price List", lp.nombre)
				if (
					doc.currency != prev["currency"]
					or cint(doc.buying) != cint(prev["buying"])
					or cint(doc.selling) != cint(prev["selling"])
					or cint(doc.enabled) != cint(prev["enabled"])
				):
					doc.currency = prev["currency"]
					doc.buying = prev["buying"]
					doc.selling = prev["selling"]
					doc.enabled = prev["enabled"]
					doc.save(ignore_permissions=True)
					hubo_cambios = True

		# System Settings: restaurar campo a campo sin validar (language/time_zone pueden ser None
		# en sitios que nunca pasaron el asistente) y revertir los defaults de on_update.
		ss_doc = frappe.get_single("System Settings")
		for campo, valor in self.snapshot_inicial["unicos"]["System Settings"].items():
			if campo == "setup_complete":
				continue
			if ss_doc.get(campo) != valor:
				frappe.db.set_single_value("System Settings", campo, valor)
				hubo_cambios = True
		for clave, valor_default in self.snapshot_inicial["defaults_sistema"].items():
			if frappe.db.get_default(clave) != valor_default:
				frappe.db.set_default(clave, valor_default)
				hubo_cambios = True
		tenia_lang, lang_valor = self.snapshot_inicial["lang_local"]
		if tenia_lang:
			frappe.local.lang = lang_valor
		elif hasattr(frappe.local, "lang"):
			delattr(frappe.local, "lang")

		# Global Defaults y Accounts Settings: usar save() solo si cambió algún campo
		# (así Global Defaults revierte Property Setters de disable_rounded_total).
		for doctype in DOCTYPES_UNICOS_ORDEN:
			if doctype == "System Settings":
				continue
			doc = frappe.get_single(doctype)
			valores_orig = self.snapshot_inicial["unicos"][doctype]
			if any(doc.get(campo) != valor for campo, valor in valores_orig.items()):
				for campo, valor in valores_orig.items():
					doc.set(campo, valor)
				doc.save(ignore_permissions=True)
				hubo_cambios = True

		# Eliminar Property Setters sobrantes si Global Defaults no los borró.
		ps_actuales = set(
			frappe.get_all(
				"Property Setter",
				filters={"doc_type": ["in", list(ROUNDED_TOTAL_DOCTYPES)]},
				pluck="name",
			)
		)
		for ps in sorted(ps_actuales - self.snapshot_inicial["property_setters"]):
			if frappe.db.exists("Property Setter", ps):
				frappe.delete_doc("Property Setter", ps, force=True, ignore_permissions=True)
				hubo_cambios = True

		# Restaurar Currency USD y estado del asistente solo si cambiaron.
		moneda_actual = cint(frappe.db.get_value("Currency", MONEDA_SV, "enabled") or 0)
		if moneda_actual != self.snapshot_inicial["moneda_usd"]:
			frappe.db.set_value("Currency", MONEDA_SV, "enabled", self.snapshot_inicial["moneda_usd"])
			hubo_cambios = True

		for app_name, valor in self.snapshot_inicial["asistente_apps"].items():
			actual_app = cint(
				frappe.db.get_value("Installed Application", {"app_name": app_name}, "is_setup_complete") or 0
			)
			if actual_app != valor:
				frappe.db.set_value(
					"Installed Application", {"app_name": app_name}, "is_setup_complete", valor
				)
				hubo_cambios = True

		setup_complete_orig = cint(self.snapshot_inicial["unicos"]["System Settings"]["setup_complete"])
		setup_complete_actual = cint(frappe.db.get_single_value("System Settings", "setup_complete") or 0)
		if setup_complete_actual != setup_complete_orig:
			frappe.clear_cache(doctype="System Settings")
			frappe.db.set_single_value("System Settings", "setup_complete", setup_complete_orig)
			hubo_cambios = True

		for nombre_usuario, tz_orig in self.snapshot_inicial["usuarios_zona_horaria"].items():
			if frappe.db.exists("User", nombre_usuario):
				tz_actual = frappe.db.get_value("User", nombre_usuario, "time_zone")
				if tz_actual != tz_orig:
					frappe.db.set_value("User", nombre_usuario, "time_zone", tz_orig)
					hubo_cambios = True

		if hubo_cambios:
			frappe.clear_cache()

		# Comprobar explícitamente que el sitio quedó restaurado al estado inicial.
		snapshot_final = self._capturar_snapshot()
		self.assertEqual(snapshot_final["unicos"], self.snapshot_inicial["unicos"])
		self.assertEqual(snapshot_final["defaults_sistema"], self.snapshot_inicial["defaults_sistema"])
		self.assertEqual(snapshot_final["lang_local"], self.snapshot_inicial["lang_local"])
		self.assertEqual(snapshot_final["moneda_usd"], self.snapshot_inicial["moneda_usd"])
		self.assertEqual(snapshot_final["asistente_apps"], self.snapshot_inicial["asistente_apps"])
		self.assertEqual(snapshot_final["is_setup_complete"], self.snapshot_inicial["is_setup_complete"])
		self.assertEqual(snapshot_final["listas_precios"], self.snapshot_inicial["listas_precios"])
		self.assertEqual(snapshot_final["modos_pago"], self.snapshot_inicial["modos_pago"])
		self.assertEqual(snapshot_final["anios_fiscales"], self.snapshot_inicial["anios_fiscales"])
		self.assertEqual(
			snapshot_final["usuarios_zona_horaria"],
			self.snapshot_inicial["usuarios_zona_horaria"],
		)
		self.assertEqual(snapshot_final["property_setters"], self.snapshot_inicial["property_setters"])

	def _crear_usuario_sin_system_manager(self) -> str:
		correo = f"kf_sin_sm_{uuid.uuid4().hex[:8]}@ejemplo.sv"
		usuario = frappe.get_doc(
			{
				"doctype": "User",
				"email": correo,
				"first_name": "Usuario",
				"last_name": "Contable",
				"enabled": 1,
				"send_welcome_email": 0,
				"roles": [{"role": "Accounts Manager"}],
			}
		)
		usuario.insert(ignore_permissions=True)
		self.usuarios_creados.append(correo)
		return correo

	def test_confirmar_cero_no_escribe_nada(self):
		antes = self._capturar_snapshot()
		with patch("erpnext.setup.setup_wizard.operations.install_fixtures.install") as mock_fixtures:
			res = configurar_sitio_sv(confirmar=0)

		despues = self._capturar_snapshot()
		self.assertFalse(res["aplicado"])
		mock_fixtures.assert_not_called()
		self.assertEqual(antes, despues)

	def test_confirmar_uno_aplica_todo_y_segunda_llamada_sin_cambios(self):
		anio_actual = getdate(nowdate()).year
		with (
			patch("erpnext.setup.setup_wizard.operations.install_fixtures.install") as mock_fixtures,
			patch("kontaflow_sv.configuracion.sitio_sv._verificar_datos_base_erpnext"),
		):
			res1 = configurar_sitio_sv(confirmar=1)

		self.assertTrue(res1["aplicado"])
		if res1["datos_base"]["accion"] == "crear":
			mock_fixtures.assert_called_once_with(PAIS_SV)
		else:
			mock_fixtures.assert_not_called()

		# Comprobar ajustes en los 3 DocTypes únicos y moneda USD.
		ss = frappe.get_single("System Settings")
		self.assertEqual(ss.country, PAIS_SV)
		self.assertEqual(ss.time_zone, "America/El_Salvador")
		self.assertEqual(ss.date_format, "dd-mm-yyyy")
		self.assertEqual(ss.number_format, "#,###.##")
		self.assertEqual(ss.currency, MONEDA_SV)
		self.assertEqual(str(ss.currency_precision), "2")
		self.assertEqual(ss.rounding_method, "Commercial Rounding")
		self.assertEqual(ss.default_app, APP_DEFECTO_SV)
		if frappe.db.exists("Language", IDIOMA_SV):
			self.assertEqual(ss.language, IDIOMA_SV)
		elif not self.snapshot_inicial["unicos"]["System Settings"]["language"] and frappe.db.exists(
			"Language", IDIOMA_RESPALDO_SV
		):
			self.assertEqual(ss.language, IDIOMA_RESPALDO_SV)

		gd = frappe.get_single("Global Defaults")
		self.assertEqual(gd.default_currency, MONEDA_SV)
		self.assertEqual(gd.country, PAIS_SV)
		self.assertEqual(cint(gd.disable_rounded_total), 1)
		self.assertEqual(
			gd.default_company, self.snapshot_inicial["unicos"]["Global Defaults"]["default_company"]
		)

		acc = frappe.get_single("Accounts Settings")
		self.assertEqual(cint(acc.round_row_wise_tax), 0)
		self.assertEqual(cint(frappe.db.get_value("Currency", MONEDA_SV, "enabled")), 1)

		# Listas de precios, modos de pago y años fiscales.
		for lp in LISTAS_PRECIOS_SV:
			self.assertTrue(frappe.db.exists("Price List", lp.nombre))
		for mp in MODOS_PAGO_SV:
			self.assertTrue(frappe.db.exists("Mode of Payment", mp.nombre))
		for anio in (anio_actual - 1, anio_actual):
			if any(fy["name"] == str(anio) and fy["accion"] == "crear" for fy in res1["anios_fiscales"]):
				fy_doc = frappe.get_doc("Fiscal Year", str(anio))
				self.assertEqual(str(fy_doc.year_start_date), f"{anio}-01-01")
				self.assertEqual(str(fy_doc.year_end_date), f"{anio}-12-31")
				self.assertEqual(len(fy_doc.companies), 0)

		# Zona horaria de usuarios actualizados.
		for usuario in res1["usuarios_zona_horaria"]:
			if usuario["accion"] == "cambiar":
				self.assertEqual(
					frappe.db.get_value("User", usuario["name"], "time_zone"),
					ZONA_HORARIA_SV,
				)

		# Asistente completado.
		self.assertTrue(frappe.is_setup_complete())
		self.assertEqual(cint(frappe.db.get_single_value("System Settings", "setup_complete")), 1)

		# Segunda llamada: idempotente, sin cambios.
		with (
			patch("erpnext.setup.setup_wizard.operations.install_fixtures.install") as mock_fixtures_2,
			patch(
				"kontaflow_sv.configuracion.sitio_sv._obtener_raiz_item_group", return_value="All Item Groups"
			),
		):
			res2 = configurar_sitio_sv(confirmar=1)

		self.assertTrue(res2["aplicado"])
		self.assertFalse(res2["tiene_cambios"])
		self.assertEqual(res2["estado"], "sin cambios")
		self.assertEqual(res2["cambios_ajustes"], [])
		self.assertEqual(res2["crear"], [])
		self.assertFalse(any(u["accion"] == "cambiar" for u in res2["usuarios_zona_horaria"]))
		self.assertFalse(res2["asistente"]["marcar_completado"])
		mock_fixtures_2.assert_not_called()

	def test_fallo_a_mitad_revierte_con_savepoint(self):
		# Asegurar que haya al menos un cambio pendiente para entrar al savepoint.
		frappe.db.set_single_value("System Settings", "rounding_method", "Banker's Rounding (legacy)")
		frappe.db.set_value("Installed Application", {"app_name": "frappe"}, "is_setup_complete", 0)
		frappe.db.set_single_value("System Settings", "setup_complete", 0)
		frappe.clear_cache()

		antes = self._capturar_snapshot()

		with (
			patch("erpnext.setup.setup_wizard.operations.install_fixtures.install"),
			patch("kontaflow_sv.configuracion.sitio_sv._verificar_datos_base_erpnext"),
			patch(
				"kontaflow_sv.configuracion.sitio_sv._marcar_asistente_completado",
				side_effect=RuntimeError("Fallo simulado a mitad"),
			),
		):
			with self.assertRaisesRegex(RuntimeError, "Fallo simulado"):
				configurar_sitio_sv(confirmar=1)

		despues = self._capturar_snapshot()
		self.assertEqual(antes, despues)

	def test_fallo_temprano_creando_anio_fiscal_revierte_ajustes_unicos(self):
		# Forzar cambios en los 3 DocTypes únicos y en la moneda USD antes de fallar creando Fiscal Year.
		frappe.db.set_single_value("System Settings", "rounding_method", "Banker's Rounding (legacy)")
		frappe.db.set_single_value("Global Defaults", "disable_rounded_total", 0)
		frappe.db.set_single_value("Accounts Settings", "round_row_wise_tax", 1)
		frappe.db.set_value("Currency", MONEDA_SV, "enabled", 0)
		frappe.clear_cache()

		antes = self._capturar_snapshot()
		anio_actual = getdate(nowdate()).year
		inicios_existentes = [
			getdate(row["year_start_date"]).year
			for row in frappe.get_all("Fiscal Year", fields=["year_start_date"], limit_page_length=0)
			if row.get("year_start_date")
		]
		anio_libre = min(anio_actual, min(inicios_existentes, default=anio_actual)) - 1
		original_get_doc = frappe.get_doc

		def _get_doc_falla_en_fy(*args, **kwargs):
			if args and isinstance(args[0], dict) and args[0].get("doctype") == "Fiscal Year":
				raise RuntimeError("Fallo temprano simulado en Fiscal Year")
			return original_get_doc(*args, **kwargs)

		with (
			patch("erpnext.setup.setup_wizard.operations.install_fixtures.install"),
			patch("kontaflow_sv.configuracion.sitio_sv._verificar_datos_base_erpnext"),
			patch("frappe.get_doc", side_effect=_get_doc_falla_en_fy),
		):
			with self.assertRaisesRegex(RuntimeError, "Fallo temprano simulado"):
				configurar_sitio_sv(confirmar=1, anio_inicial=anio_libre)

		despues = self._capturar_snapshot()
		self.assertEqual(antes, despues)

	def test_rechaza_usuario_sin_system_manager(self):
		correo = self._crear_usuario_sin_system_manager()
		antes = self._capturar_snapshot()

		frappe.set_user(correo)
		with self.assertRaises(frappe.PermissionError):
			configurar_sitio_sv(confirmar=1)

		frappe.set_user("Administrator")
		despues = self._capturar_snapshot()
		self.assertEqual(antes, despues)

	def test_default_app_se_aplica_y_restaura_a_valor_original(self):
		frappe.db.set_single_value("System Settings", "default_app", "")
		frappe.clear_cache()

		with (
			patch("erpnext.setup.setup_wizard.operations.install_fixtures.install"),
			patch("kontaflow_sv.configuracion.sitio_sv._verificar_datos_base_erpnext"),
		):
			vista = configurar_sitio_sv(confirmar=0)
			ajuste_vista = next(
				a
				for a in vista["ajustes"]
				if a["doctype"] == "System Settings" and a["campo"] == "default_app"
			)
			self.assertEqual(ajuste_vista["accion"], "cambiar")
			self.assertEqual(ajuste_vista["nuevo"], APP_DEFECTO_SV)

			res = configurar_sitio_sv(confirmar=1)

		self.assertTrue(res["aplicado"])
		self.assertEqual(frappe.get_single("System Settings").default_app, APP_DEFECTO_SV)
		# La restauración exacta al valor inicial del sitio se verifica en addCleanup(_restaurar_estado_sitio).
