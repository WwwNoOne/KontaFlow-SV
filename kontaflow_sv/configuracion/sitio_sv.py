"""Configuración base de un sitio KontaFlow para El Salvador.

Define los ajustes del sitio, listas de precios, modos de pago y años fiscales
en una única fuente de datos, separando el plan puro (sin base de datos) de la
lectura y escritura sobre Frappe/ERPNext.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

PAIS_SV = "El Salvador"
MONEDA_SV = "USD"
IDIOMA_SV = "es-SV"
IDIOMA_RESPALDO_SV = "es"
ZONA_HORARIA_SV = "America/El_Salvador"
ZONA_HORARIA_INSTALACION = "Asia/Kolkata"
APP_DEFECTO_SV = "kontaflow_sv"
ZONAS_HORARIAS_REEMPLAZABLES: frozenset[str] = frozenset({"", ZONA_HORARIA_INSTALACION})
APPS_ASISTENTE: tuple[str, ...] = ("frappe", "erpnext")
DOCTYPES_UNICOS_ORDEN: tuple[str, ...] = (
	"System Settings",
	"Global Defaults",
	"Accounts Settings",
)

MOTIVO_IDIOMA_INEXISTENTE = f"El idioma «{IDIOMA_SV}» no existe en el sitio (lo crea KF-21)."
MOTIVO_IDIOMA_RESPALDO = (
	f"No existe {IDIOMA_SV}; se usa {IDIOMA_RESPALDO_SV} hasta que KF-21 lo cree con bench migrate."
)
MOTIVO_IDIOMA_SIN_RESPALDO = (
	f"System Settings.language está vacío y no existen ni «{IDIOMA_SV}» ni «{IDIOMA_RESPALDO_SV}» "
	"en el sitio; no es posible guardar System Settings sin un idioma válido."
)


@dataclass(frozen=True)
class AjusteUnicoSV:
	"""Definición única de un campo en un DocType Single del sitio."""

	doctype: str
	campo: str
	valor: str | int
	requiere_idioma: bool = False


@dataclass(frozen=True)
class ListaPreciosSV:
	"""Definición única de una lista de precios base del sitio."""

	nombre: str
	buying: int
	selling: int
	currency: str = MONEDA_SV


@dataclass(frozen=True)
class ModoPagoSV:
	"""Definición única de un modo de pago base del sitio (sin cuentas por empresa)."""

	nombre: str
	tipo: str


AJUSTES_SITIO_SV: tuple[AjusteUnicoSV, ...] = (
	AjusteUnicoSV("System Settings", "country", PAIS_SV),
	AjusteUnicoSV("System Settings", "language", IDIOMA_SV, requiere_idioma=True),
	AjusteUnicoSV("System Settings", "time_zone", ZONA_HORARIA_SV),
	AjusteUnicoSV("System Settings", "date_format", "dd-mm-yyyy"),
	AjusteUnicoSV("System Settings", "number_format", "#,###.##"),
	AjusteUnicoSV("System Settings", "currency", MONEDA_SV),
	AjusteUnicoSV("System Settings", "currency_precision", "2"),
	AjusteUnicoSV("System Settings", "rounding_method", "Commercial Rounding"),
	AjusteUnicoSV("System Settings", "default_app", APP_DEFECTO_SV),
	AjusteUnicoSV("Global Defaults", "default_currency", MONEDA_SV),
	AjusteUnicoSV("Global Defaults", "country", PAIS_SV),
	AjusteUnicoSV("Global Defaults", "disable_rounded_total", 1),
	AjusteUnicoSV("Accounts Settings", "round_row_wise_tax", 0),
)

LISTAS_PRECIOS_SV: tuple[ListaPreciosSV, ...] = (
	ListaPreciosSV(nombre="Standard Buying", buying=1, selling=0, currency=MONEDA_SV),
	ListaPreciosSV(nombre="Standard Selling", buying=0, selling=1, currency=MONEDA_SV),
)

MODOS_PAGO_SV: tuple[ModoPagoSV, ...] = (
	ModoPagoSV(nombre="Banco", tipo="Bank"),
	ModoPagoSV(nombre="Caja chica", tipo="Cash"),
)


def _texto(valor: Any) -> str:
	if valor is None:
		return ""
	return str(valor).strip()


def _bandera(valor: Any) -> int:
	if isinstance(valor, bool):
		return int(valor)
	if valor is None or valor == "":
		return 0
	try:
		return 1 if int(float(valor)) else 0
	except TypeError, ValueError:
		return 0


def _fecha_iso(valor: Any) -> str:
	if valor is None or valor == "":
		return ""
	if isinstance(valor, datetime):
		return valor.date().isoformat()
	if isinstance(valor, date):
		return valor.isoformat()
	return str(valor).strip()[:10]


def _normalizar_anio_inicial(anio_inicial: int | str | None, anio_actual: int) -> int:
	if isinstance(anio_actual, bool) or not isinstance(anio_actual, int):
		raise ValueError("El año actual debe ser un número entero.")
	if anio_inicial is None or anio_inicial == "":
		return anio_actual - 1
	if isinstance(anio_inicial, bool):
		raise ValueError("El año inicial debe ser un número entero.")
	if isinstance(anio_inicial, int):
		anio = anio_inicial
	elif isinstance(anio_inicial, str) and anio_inicial.strip().isdigit():
		anio = int(anio_inicial.strip())
	else:
		raise ValueError(f"El año inicial «{anio_inicial}» no es un entero válido.")
	if anio < 1900:
		raise ValueError(f"El año inicial ({anio}) no puede ser anterior a 1900.")
	if anio > anio_actual:
		raise ValueError(f"El año inicial ({anio}) no puede ser posterior al año en curso ({anio_actual}).")
	return anio


def _normalizar_valor_ajuste(valor_actual: Any, valor_esperado: str | int) -> str | int:
	if isinstance(valor_esperado, int):
		return _bandera(valor_actual)
	return _texto(valor_actual)


def _normalizar_anios_fiscales_existentes(
	anios_fiscales_existentes: Iterable[Mapping[str, Any]],
) -> list[dict[str, Any]]:
	normalizados: list[dict[str, Any]] = []
	for item in anios_fiscales_existentes:
		nombre = _texto(item.get("name") or item.get("year"))
		inicio = _fecha_iso(item.get("year_start_date"))
		fin = _fecha_iso(item.get("year_end_date"))
		empresas_raw = item.get("companies") or ()
		empresas: list[str] = []
		for emp in empresas_raw:
			if isinstance(emp, Mapping):
				texto_emp = _texto(emp.get("company"))
			else:
				texto_emp = _texto(emp)
			if texto_emp:
				empresas.append(texto_emp)
		normalizados.append(
			{
				"name": nombre,
				"year_start_date": inicio,
				"year_end_date": fin,
				"companies": empresas,
			}
		)
	return normalizados


def planificar_sitio_sv(
	*,
	valores_actuales: Mapping[str, Mapping[str, Any]],
	moneda_usd_habilitada: int | bool,
	idioma_sv_existe: bool,
	raiz_grupo_articulos: str | None,
	listas_precios_existentes: Mapping[str, Mapping[str, Any]],
	modos_pago_existentes: Mapping[str, Mapping[str, Any]],
	anios_fiscales_existentes: Iterable[Mapping[str, Any]],
	asistente_apps: Mapping[str, int | bool],
	system_settings_setup_complete: int | bool,
	anio_actual: int,
	anio_inicial: int | str | None = None,
	idioma_respaldo_existe: bool = False,
	usuarios_existentes: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
	"""Construye el plan puro (sin base de datos) de configuración SV del sitio."""
	anio_inicial_efectivo = _normalizar_anio_inicial(anio_inicial, anio_actual)

	ajustes: list[dict[str, Any]] = []
	cambios_ajustes: list[dict[str, Any]] = []
	crear: list[dict[str, Any]] = []
	omitidos: list[dict[str, Any]] = []
	advertencias: list[dict[str, Any]] = []
	errores: list[dict[str, Any]] = []

	for ajuste in AJUSTES_SITIO_SV:
		doc_actual = valores_actuales.get(ajuste.doctype, {})
		actual_norm = _normalizar_valor_ajuste(doc_actual.get(ajuste.campo), ajuste.valor)

		if ajuste.requiere_idioma and not idioma_sv_existe:
			if not actual_norm:
				if idioma_respaldo_existe:
					entrada = {
						"doctype": ajuste.doctype,
						"campo": ajuste.campo,
						"actual": actual_norm,
						"nuevo": IDIOMA_RESPALDO_SV,
						"accion": "cambiar",
						"advertencia": True,
						"motivo": MOTIVO_IDIOMA_RESPALDO,
					}
					ajustes.append(entrada)
					cambios_ajustes.append(entrada)
					advertencias.append(entrada)
					continue

				entrada = {
					"doctype": ajuste.doctype,
					"campo": ajuste.campo,
					"actual": actual_norm,
					"nuevo": ajuste.valor,
					"accion": "bloqueado",
					"motivo": MOTIVO_IDIOMA_SIN_RESPALDO,
				}
				ajustes.append(entrada)
				errores.append(entrada)
				continue

			entrada = {
				"doctype": ajuste.doctype,
				"campo": ajuste.campo,
				"actual": actual_norm,
				"nuevo": ajuste.valor,
				"accion": "omitir",
				"motivo": MOTIVO_IDIOMA_INEXISTENTE,
			}
			ajustes.append(entrada)
			omitidos.append(entrada)
			continue

		if actual_norm == ajuste.valor:
			ajustes.append(
				{
					"doctype": ajuste.doctype,
					"campo": ajuste.campo,
					"actual": actual_norm,
					"nuevo": ajuste.valor,
					"accion": "sin cambios",
				}
			)
		else:
			entrada = {
				"doctype": ajuste.doctype,
				"campo": ajuste.campo,
				"actual": actual_norm,
				"nuevo": ajuste.valor,
				"accion": "cambiar",
			}
			ajustes.append(entrada)
			cambios_ajustes.append(entrada)

	usd_actual = _bandera(moneda_usd_habilitada)
	if usd_actual == 1:
		moneda_usd: dict[str, Any] = {
			"doctype": "Currency",
			"name": MONEDA_SV,
			"campo": "enabled",
			"actual": 1,
			"nuevo": 1,
			"accion": "sin cambios",
		}
	else:
		moneda_usd = {
			"doctype": "Currency",
			"name": MONEDA_SV,
			"campo": "enabled",
			"actual": usd_actual,
			"nuevo": 1,
			"accion": "cambiar",
		}

	raiz = _texto(raiz_grupo_articulos)
	if raiz:
		datos_base: dict[str, Any] = {
			"doctype": "Datos base ERPNext",
			"name": PAIS_SV,
			"accion": "omitir",
			"motivo": f"Ya existen datos base de ERPNext (raíz de Item Group: «{raiz}»).",
		}
		omitidos.append(datos_base)
	else:
		datos_base = {
			"doctype": "Datos base ERPNext",
			"name": PAIS_SV,
			"idioma": IDIOMA_SV,
			"accion": "crear",
		}
		crear.append(datos_base)

	listas_precios: list[dict[str, Any]] = []
	for lp in LISTAS_PRECIOS_SV:
		existente = listas_precios_existentes.get(lp.nombre)
		if existente is None:
			entrada = {
				"doctype": "Price List",
				"name": lp.nombre,
				"currency": lp.currency,
				"buying": lp.buying,
				"selling": lp.selling,
				"enabled": 1,
				"accion": "crear",
			}
			listas_precios.append(entrada)
			crear.append(entrada)
			continue

		moneda_actual = _texto(existente.get("currency"))
		if moneda_actual == lp.currency:
			listas_precios.append(
				{
					"doctype": "Price List",
					"name": lp.nombre,
					"currency": moneda_actual,
					"accion": "sin cambios",
				}
			)
		else:
			entrada = {
				"doctype": "Price List",
				"name": lp.nombre,
				"currency_actual": moneda_actual,
				"currency_esperada": lp.currency,
				"accion": "omitir",
				"motivo": (
					f"La lista de precios «{lp.nombre}» ya existe con moneda "
					f"«{moneda_actual or '(vacía)'}» (esperada: «{lp.currency}»); no se modifica."
				),
			}
			listas_precios.append(entrada)
			omitidos.append(entrada)

	modos_pago: list[dict[str, Any]] = []
	for mp in MODOS_PAGO_SV:
		existente = modos_pago_existentes.get(mp.nombre)
		if existente is None:
			entrada = {
				"doctype": "Mode of Payment",
				"name": mp.nombre,
				"type": mp.tipo,
				"enabled": 1,
				"accion": "crear",
			}
			modos_pago.append(entrada)
			crear.append(entrada)
			continue

		tipo_actual = _texto(existente.get("type"))
		if tipo_actual == mp.tipo:
			modos_pago.append(
				{
					"doctype": "Mode of Payment",
					"name": mp.nombre,
					"type": tipo_actual,
					"accion": "sin cambios",
				}
			)
		else:
			entrada = {
				"doctype": "Mode of Payment",
				"name": mp.nombre,
				"type_actual": tipo_actual,
				"type_esperado": mp.tipo,
				"accion": "omitir",
				"motivo": (
					f"El modo de pago «{mp.nombre}» ya existe con tipo "
					f"«{tipo_actual or '(vacío)'}» (esperado: «{mp.tipo}»); no se modifica."
				),
			}
			modos_pago.append(entrada)
			omitidos.append(entrada)

	existentes_fy = _normalizar_anios_fiscales_existentes(anios_fiscales_existentes)
	fy_por_nombre = {item["name"]: item for item in existentes_fy if item["name"]}
	anios_fiscales: list[dict[str, Any]] = []

	for anio in range(anio_inicial_efectivo, anio_actual + 1):
		nombre = str(anio)
		inicio = f"{anio}-01-01"
		fin = f"{anio}-12-31"
		existente = fy_por_nombre.get(nombre)

		if existente is not None:
			mismas_fechas = existente["year_start_date"] == inicio and existente["year_end_date"] == fin
			sin_empresas = not existente["companies"]
			if mismas_fechas and sin_empresas:
				anios_fiscales.append(
					{
						"doctype": "Fiscal Year",
						"name": nombre,
						"year": nombre,
						"year_start_date": inicio,
						"year_end_date": fin,
						"accion": "sin cambios",
					}
				)
				continue

			razones: list[str] = []
			if not mismas_fechas:
				razones.append(
					f"tiene fechas {existente['year_start_date'] or '(vacía)'} a "
					f"{existente['year_end_date'] or '(vacía)'}"
				)
			if not sin_empresas:
				razones.append(f"está asignado a empresas ({', '.join(existente['companies'])})")
			entrada = {
				"doctype": "Fiscal Year",
				"name": nombre,
				"year": nombre,
				"year_start_date": inicio,
				"year_end_date": fin,
				"accion": "omitir",
				"motivo": (f"El año fiscal «{nombre}» ya existe y {' y '.join(razones)}; no se modifica."),
			}
			anios_fiscales.append(entrada)
			omitidos.append(entrada)
			continue

		traslapes = [
			ex
			for ex in existentes_fy
			if ex["year_start_date"]
			and ex["year_end_date"]
			and ex["year_start_date"] <= fin
			and ex["year_end_date"] >= inicio
		]
		if traslapes:
			detalles: list[str] = []
			for tr in traslapes:
				detalle = f"«{tr['name']}» ({tr['year_start_date']} a {tr['year_end_date']})"
				if tr["companies"]:
					detalle += f" [empresas: {', '.join(tr['companies'])}]"
				detalles.append(detalle)
			entrada = {
				"doctype": "Fiscal Year",
				"name": nombre,
				"year": nombre,
				"year_start_date": inicio,
				"year_end_date": fin,
				"accion": "omitir",
				"motivo": (f"El rango {inicio} a {fin} se traslapa con {', '.join(detalles)}; no se crea."),
			}
			anios_fiscales.append(entrada)
			omitidos.append(entrada)
			continue

		entrada = {
			"doctype": "Fiscal Year",
			"name": nombre,
			"year": nombre,
			"year_start_date": inicio,
			"year_end_date": fin,
			"companies": [],
			"accion": "crear",
		}
		anios_fiscales.append(entrada)
		crear.append(entrada)

	usuarios_zona_horaria: list[dict[str, Any]] = []
	for usuario in usuarios_existentes:
		nombre_usuario = _texto(usuario.get("name"))
		if not nombre_usuario:
			continue
		zona_actual = _texto(usuario.get("time_zone"))
		if zona_actual == ZONA_HORARIA_SV:
			usuarios_zona_horaria.append(
				{
					"doctype": "User",
					"name": nombre_usuario,
					"campo": "time_zone",
					"actual": zona_actual,
					"nuevo": ZONA_HORARIA_SV,
					"accion": "sin cambios",
				}
			)
		elif zona_actual in ZONAS_HORARIAS_REEMPLAZABLES:
			usuarios_zona_horaria.append(
				{
					"doctype": "User",
					"name": nombre_usuario,
					"campo": "time_zone",
					"actual": zona_actual,
					"nuevo": ZONA_HORARIA_SV,
					"accion": "cambiar",
				}
			)
		else:
			entrada = {
				"doctype": "User",
				"name": nombre_usuario,
				"campo": "time_zone",
				"actual": zona_actual,
				"nuevo": ZONA_HORARIA_SV,
				"accion": "omitir",
				"motivo": (
					f"El usuario «{nombre_usuario}» ya tiene la zona horaria «{zona_actual}»; no se modifica."
				),
			}
			usuarios_zona_horaria.append(entrada)
			omitidos.append(entrada)

	apps_pendientes = [app for app in APPS_ASISTENTE if _bandera(asistente_apps.get(app, 0)) != 1]
	setup_complete_actual = _bandera(system_settings_setup_complete)
	marcar_completado = bool(apps_pendientes) or setup_complete_actual != 1
	asistente: dict[str, Any] = {
		"marcar_completado": marcar_completado,
		"accion": "marcar completado" if marcar_completado else "sin cambios",
		"apps_pendientes": apps_pendientes,
		"setup_complete_actual": setup_complete_actual,
		"setup_complete_nuevo": 1,
	}

	tiene_cambios = (
		bool(cambios_ajustes)
		or moneda_usd["accion"] == "cambiar"
		or bool(crear)
		or any(u["accion"] == "cambiar" for u in usuarios_zona_horaria)
		or marcar_completado
	)

	if errores:
		estado_plan = "bloqueado"
	elif tiene_cambios:
		estado_plan = "cambios pendientes"
	else:
		estado_plan = "sin cambios"

	return {
		"estado": estado_plan,
		"tiene_cambios": tiene_cambios,
		"anio_inicial": anio_inicial_efectivo,
		"anio_actual": anio_actual,
		"ajustes": ajustes,
		"cambios_ajustes": cambios_ajustes,
		"moneda_usd": moneda_usd,
		"datos_base": datos_base,
		"listas_precios": listas_precios,
		"modos_pago": modos_pago,
		"anios_fiscales": anios_fiscales,
		"usuarios_zona_horaria": usuarios_zona_horaria,
		"crear": crear,
		"omitidos": omitidos,
		"advertencias": advertencias,
		"errores": errores,
		"asistente": asistente,
	}


def _leer_valores_doctypes_unicos() -> dict[str, dict[str, Any]]:
	import frappe

	resultado: dict[str, dict[str, Any]] = {}
	for doctype in DOCTYPES_UNICOS_ORDEN:
		doc = frappe.get_single(doctype)
		resultado[doctype] = {
			ajuste.campo: doc.get(ajuste.campo) for ajuste in AJUSTES_SITIO_SV if ajuste.doctype == doctype
		}
	return resultado


def _obtener_raiz_item_group() -> str | None:
	from frappe.utils.nestedset import get_root_of

	return get_root_of("Item Group")


def _leer_listas_precios_existentes() -> dict[str, dict[str, Any]]:
	import frappe

	nombres = [lp.nombre for lp in LISTAS_PRECIOS_SV]
	filas = frappe.get_all(
		"Price List",
		filters={"name": ["in", nombres]},
		fields=["name", "currency", "buying", "selling", "enabled"],
		limit_page_length=0,
	)
	return {str(fila["name"]): dict(fila) for fila in filas}


def _leer_modos_pago_existentes() -> dict[str, dict[str, Any]]:
	import frappe

	nombres = [mp.nombre for mp in MODOS_PAGO_SV]
	filas = frappe.get_all(
		"Mode of Payment",
		filters={"name": ["in", nombres]},
		fields=["name", "type", "enabled"],
		limit_page_length=0,
	)
	return {str(fila["name"]): dict(fila) for fila in filas}


def _leer_anios_fiscales_existentes() -> list[dict[str, Any]]:
	import frappe

	filas = frappe.get_all(
		"Fiscal Year",
		fields=["name", "year_start_date", "year_end_date"],
		limit_page_length=0,
	)
	empresas_por_fy: dict[str, list[str]] = {}
	for row in frappe.get_all(
		"Fiscal Year Company",
		fields=["parent", "company"],
		limit_page_length=0,
	):
		parent = _texto(row.get("parent"))
		company = _texto(row.get("company"))
		if parent and company:
			empresas_por_fy.setdefault(parent, []).append(company)

	resultado: list[dict[str, Any]] = []
	for fila in filas:
		nombre = str(fila["name"])
		resultado.append(
			{
				"name": nombre,
				"year_start_date": fila.get("year_start_date"),
				"year_end_date": fila.get("year_end_date"),
				"companies": empresas_por_fy.get(nombre, []),
			}
		)
	return resultado


def _leer_asistente_apps() -> dict[str, int]:
	import frappe
	from frappe.utils import cint

	filas = frappe.get_all(
		"Installed Application",
		filters={"app_name": ["in", list(APPS_ASISTENTE)]},
		fields=["app_name", "is_setup_complete"],
		limit_page_length=0,
	)
	return {str(fila["app_name"]): cint(fila.get("is_setup_complete")) for fila in filas}


def _leer_usuarios_zona_horaria() -> list[dict[str, Any]]:
	import frappe

	filas = frappe.get_all(
		"User",
		filters={"enabled": 1, "user_type": "System User"},
		fields=["name", "time_zone"],
		order_by="name asc",
		limit_page_length=0,
	)
	usuarios = [{"name": str(fila["name"]), "time_zone": fila.get("time_zone")} for fila in filas]
	nombres = {u["name"] for u in usuarios}
	if "Administrator" not in nombres and frappe.db.exists("User", "Administrator"):
		usuarios.insert(
			0,
			{
				"name": "Administrator",
				"time_zone": frappe.db.get_value("User", "Administrator", "time_zone"),
			},
		)
	return usuarios


def _verificar_datos_base_erpnext() -> None:
	import frappe
	from frappe.utils.nestedset import get_root_of

	faltantes: list[str] = []
	for doctype in ("Item Group", "Territory", "Customer Group", "Supplier Group"):
		if not _texto(get_root_of(doctype)):
			faltantes.append(f"raíz de {doctype}")

	if not frappe.db.exists("Territory", PAIS_SV):
		faltantes.append(f"territorio «{PAIS_SV}»")

	if not (frappe.db.exists("UOM", "Nos") or bool(frappe.get_all("UOM", limit_page_length=1))):
		faltantes.append("al menos una UOM (p. ej. «Nos»)")

	if faltantes:
		detalle = ", ".join(faltantes)
		frappe.throw(
			f"La instalación de datos base de ERPNext quedó incompleta; faltan: {detalle}.",
			frappe.ValidationError,
		)


def _instalar_datos_base_erpnext() -> None:
	import frappe
	from erpnext.setup.setup_wizard.operations import install_fixtures

	tenia_lang = hasattr(frappe.local, "lang")
	lang_anterior = getattr(frappe.local, "lang", None)
	ignore_perm_anterior = getattr(frappe.flags, "ignore_permissions", False)

	frappe.local.lang = IDIOMA_SV
	frappe.flags.ignore_permissions = True
	try:
		install_fixtures.install(PAIS_SV)
	finally:
		frappe.flags.ignore_permissions = ignore_perm_anterior
		if tenia_lang:
			frappe.local.lang = lang_anterior
		elif hasattr(frappe.local, "lang"):
			delattr(frappe.local, "lang")

	_verificar_datos_base_erpnext()


def _aplicar_doctypes_unicos(cambios_ajustes: Iterable[Mapping[str, Any]]) -> None:
	import frappe

	por_doctype: dict[str, list[Mapping[str, Any]]] = {}
	for cambio in cambios_ajustes:
		por_doctype.setdefault(str(cambio["doctype"]), []).append(cambio)

	for doctype in DOCTYPES_UNICOS_ORDEN:
		cambios = por_doctype.get(doctype)
		if not cambios:
			continue
		doc = frappe.get_single(doctype)
		for cambio in cambios:
			doc.set(str(cambio["campo"]), cambio["nuevo"])
		doc.save(ignore_permissions=True)


def _marcar_asistente_completado(apps_pendientes: Iterable[str]) -> None:
	import frappe
	from frappe.desk.page.setup_wizard.setup_wizard import enable_setup_wizard_complete
	from frappe.utils import cint

	for app_name in apps_pendientes:
		enable_setup_wizard_complete(app_name)

	frappe.clear_cache(doctype="System Settings")
	frappe.db.set_single_value("System Settings", "setup_complete", cint(frappe.is_setup_complete()))


def _aplicar_plan_sitio_sv(plan: Mapping[str, Any]) -> None:
	import frappe

	if plan["moneda_usd"]["accion"] == "cambiar":
		frappe.db.set_value("Currency", MONEDA_SV, "enabled", 1)

	_aplicar_doctypes_unicos(plan["cambios_ajustes"])

	if plan["datos_base"]["accion"] == "crear":
		_instalar_datos_base_erpnext()

	for lp in plan["listas_precios"]:
		if lp["accion"] != "crear":
			continue
		frappe.get_doc(
			{
				"doctype": "Price List",
				"price_list_name": lp["name"],
				"enabled": 1,
				"buying": lp["buying"],
				"selling": lp["selling"],
				"currency": lp["currency"],
			}
		).insert(ignore_permissions=True)

	for mp in plan["modos_pago"]:
		if mp["accion"] != "crear":
			continue
		frappe.get_doc(
			{
				"doctype": "Mode of Payment",
				"mode_of_payment": mp["name"],
				"type": mp["type"],
				"enabled": 1,
			}
		).insert(ignore_permissions=True)

	for fy in plan["anios_fiscales"]:
		if fy["accion"] != "crear":
			continue
		frappe.get_doc(
			{
				"doctype": "Fiscal Year",
				"year": fy["year"],
				"year_start_date": fy["year_start_date"],
				"year_end_date": fy["year_end_date"],
			}
		).insert(ignore_permissions=True)

	for usuario in plan.get("usuarios_zona_horaria", ()):
		if usuario["accion"] != "cambiar":
			continue
		frappe.db.set_value("User", usuario["name"], "time_zone", usuario["nuevo"])

	if plan["asistente"]["marcar_completado"]:
		_marcar_asistente_completado(plan["asistente"]["apps_pendientes"])


def configurar_sitio_sv(
	confirmar: int | bool = 0,
	anio_inicial: int | str | None = None,
) -> dict[str, Any]:
	"""Previsualiza (``confirmar=0``) o aplica (``confirmar=1``) la configuración base SV del sitio.

	Exige el rol ``System Manager`` antes de leer o escribir. Cuando ``confirmar=1``,
	aplica todos los cambios dentro de un savepoint atómico y limpia la caché al terminar.
	"""
	import frappe
	from frappe.utils import cint, getdate, nowdate

	frappe.only_for("System Manager")

	anio_actual = getdate(nowdate()).year
	try:
		_normalizar_anio_inicial(anio_inicial, anio_actual)
	except ValueError as exc:
		frappe.throw(str(exc), frappe.ValidationError)

	valores_actuales = _leer_valores_doctypes_unicos()
	moneda_usd_habilitada = cint(frappe.db.get_value("Currency", MONEDA_SV, "enabled") or 0)
	idioma_sv_existe = bool(frappe.db.exists("Language", IDIOMA_SV))
	idioma_respaldo_existe = bool(frappe.db.exists("Language", IDIOMA_RESPALDO_SV))
	raiz_grupo_articulos = _obtener_raiz_item_group()
	listas_precios_existentes = _leer_listas_precios_existentes()
	modos_pago_existentes = _leer_modos_pago_existentes()
	anios_fiscales_existentes = _leer_anios_fiscales_existentes()
	usuarios_existentes = _leer_usuarios_zona_horaria()
	asistente_apps = _leer_asistente_apps()
	system_settings_setup_complete = cint(
		frappe.db.get_single_value("System Settings", "setup_complete") or 0
	)

	plan = planificar_sitio_sv(
		valores_actuales=valores_actuales,
		moneda_usd_habilitada=moneda_usd_habilitada,
		idioma_sv_existe=idioma_sv_existe,
		idioma_respaldo_existe=idioma_respaldo_existe,
		raiz_grupo_articulos=raiz_grupo_articulos,
		listas_precios_existentes=listas_precios_existentes,
		modos_pago_existentes=modos_pago_existentes,
		anios_fiscales_existentes=anios_fiscales_existentes,
		usuarios_existentes=usuarios_existentes,
		asistente_apps=asistente_apps,
		system_settings_setup_complete=system_settings_setup_complete,
		anio_actual=anio_actual,
		anio_inicial=anio_inicial,
	)

	if not cint(confirmar):
		return {"aplicado": False, **plan}

	if plan["errores"]:
		mensajes = " ".join(str(err.get("motivo") or "") for err in plan["errores"]).strip()
		frappe.throw(
			mensajes or "No se puede aplicar la configuración del sitio por errores bloqueantes.",
			frappe.ValidationError,
		)

	if not plan["tiene_cambios"]:
		return {"aplicado": True, **plan}

	tenia_lang = hasattr(frappe.local, "lang")
	lang_anterior = getattr(frappe.local, "lang", None)
	savepoint = "kf_configurar_sitio_sv"
	frappe.db.savepoint(savepoint)
	try:
		_aplicar_plan_sitio_sv(plan)
	except Exception:
		frappe.db.rollback(save_point=savepoint)
		if tenia_lang:
			frappe.local.lang = lang_anterior
		elif hasattr(frappe.local, "lang"):
			delattr(frappe.local, "lang")
		frappe.clear_cache()
		raise
	else:
		frappe.db.release_savepoint(savepoint)

	frappe.clear_cache()
	return {"aplicado": True, **plan}
