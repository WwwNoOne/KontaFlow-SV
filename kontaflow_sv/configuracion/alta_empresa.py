"""Alta guiada de empresas SV, estado de avance y cuentas operativas.

Separa las funciones puras (sin base de datos) de las operaciones de lectura y
escritura sobre Frappe/ERPNext, reutilizando las piezas de KF-08.2, 08.3, 08.4,
08.5a, 08.6 y 08.7.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from kontaflow_sv.configuracion.campos_fiscales import (
	DOCTYPE_CATALOGO,
	ErrorValidacionFiscal,
	validar_campos_fiscales,
)
from kontaflow_sv.configuracion.cuentas_enlace import (
	_CAMPOS_CUENTA_VALIDACION,
	PAPELES_CUENTA,
	PAPELES_POR_CLAVE,
	_texto,
	_verificar_acceso_empresa,
	extraer_asignaciones_doc,
)
from kontaflow_sv.configuracion.impuestos_sv import (
	CATEGORIAS_IMPUESTO_SV,
	DOCTYPE_CATEGORIA,
	_cargar_info_cuentas,
	_cargar_plantillas_existentes,
	planificar_impuestos_sv,
)
from kontaflow_sv.configuracion.inventario import (
	CAMPO_ALMACEN_VENTAS,
	METODOS_VALUACION_VALIDOS,
)
from kontaflow_sv.configuracion.sitio_sv import (
	MONEDA_SV,
	PAIS_SV,
	_bandera,
	_fecha_iso,
	_leer_anios_fiscales_existentes,
)

CAMPO_MARCA_CATALOGO = "kf_catalogo_importado_en"

CAMPOS_ALTA_EMPRESA: dict[str, list[dict[str, Any]]] = {
	"Company": [
		{
			"fieldname": CAMPO_MARCA_CATALOGO,
			"label": "Catálogo importado en",
			"fieldtype": "Datetime",
			"read_only": 1,
			"hidden": 1,
			"insert_after": "kf_distrito",
		}
	]
}

CAMPOS_FISCALES_ENTRADA: tuple[str, ...] = (
	"tax_id",
	"kf_tipo_documento",
	"kf_nrc",
	"kf_actividad_economica",
	"kf_tipo_contribuyente",
	"kf_departamento",
	"kf_municipio",
	"kf_distrito",
)

MODOS_PAGO_OPERATIVOS: tuple[tuple[str, str], ...] = (
	("Banco", "banco"),
	("Caja chica", "caja_chica"),
)

ROLES_LECTURA_ESTADO: tuple[str, ...] = ("Accounts Manager", "System Manager")

MENSAJE_SITIO_NO_CONFIGURADO = (
	"El sitio aún no está configurado para El Salvador (asistente completado y moneda USD). "
	"Un administrador debe aplicar primero la configuración SV del sitio."
)

MENSAJE_SIN_CUENTA_REDONDEO = (
	'Asigne "Gastos por clasificar" en las cuentas de enlace o elija la cuenta de redondeo'
)

_RAICES_REDONDEO: frozenset[str] = frozenset({"Expense", "Income"})

_PAPELES_OBLIGATORIOS_SIN_IVA_CREDITO = tuple(
	papel for papel in PAPELES_CUENTA if papel.obligatorio and papel.clave != "iva_credito"
)


def instalar_campos_alta_empresa() -> None:
	"""Crea o actualiza el campo ``kf_catalogo_importado_en`` en ``Company`` de forma idempotente."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(CAMPOS_ALTA_EMPRESA, update=True)


def generar_abreviatura(company_name: str) -> str:
	"""Replica la generación de abreviatura por defecto de ERPNext (``Company.validate_abbr``)."""
	return "".join(parte[0] for parte in company_name.split() if parte).upper()


def _validar_cuenta_simple(
	company: str,
	cuenta_nombre: str,
	cuenta_info: Mapping[str, Any] | None,
	*,
	tipos_raiz: frozenset[str] | None = None,
) -> list[str]:
	"""Valida que una cuenta exista, sea de la empresa, de detalle y activa (y tipo raíz opcional)."""
	if cuenta_info is None:
		return [f"la cuenta «{cuenta_nombre}» no existe"]

	problemas: list[str] = []
	empresa_cuenta = _texto(cuenta_info.get("company"))
	if empresa_cuenta != company:
		problemas.append(
			f"la cuenta «{cuenta_nombre}» pertenece a «{empresa_cuenta or '(sin empresa)'}», no a «{company}»"
		)
	if _bandera(cuenta_info.get("is_group")):
		problemas.append(f"la cuenta «{cuenta_nombre}» es de grupo")
	if _bandera(cuenta_info.get("disabled")):
		problemas.append(f"la cuenta «{cuenta_nombre}» está deshabilitada")
	if tipos_raiz is not None:
		raiz = _texto(cuenta_info.get("root_type"))
		if raiz and raiz not in tipos_raiz:
			esperados = " o ".join(sorted(tipos_raiz))
			problemas.append(
				f"la cuenta «{cuenta_nombre}» tiene tipo raíz «{raiz}» (se esperaba {esperados})"
			)
	return problemas


def _validar_centro_costo(
	company: str,
	cc_nombre: str,
	cc_info: Mapping[str, Any] | None,
) -> list[str]:
	"""Valida que un centro de costo exista, sea de la empresa, de detalle y activo."""
	if cc_info is None:
		return [f"el centro de costo «{cc_nombre}» no existe"]

	problemas: list[str] = []
	empresa_cc = _texto(cc_info.get("company"))
	if empresa_cc != company:
		problemas.append(
			f"el centro de costo «{cc_nombre}» pertenece a «{empresa_cc or '(sin empresa)'}», no a «{company}»"
		)
	if _bandera(cc_info.get("is_group")):
		problemas.append(f"el centro de costo «{cc_nombre}» es de grupo")
	if _bandera(cc_info.get("disabled")):
		problemas.append(f"el centro de costo «{cc_nombre}» está deshabilitado")
	return problemas


def planificar_creacion_empresa(
	datos: Mapping[str, Any],
	*,
	setup_complete: bool | int,
	moneda_sitio: str | None,
	empresa_existe: bool,
	abbr_en_uso: bool,
	buscar_catalogo: Callable[[str], Mapping[str, Any] | None],
) -> dict[str, Any]:
	"""Plan puro (sin base de datos) para crear una empresa SV."""
	errores: list[str] = []
	sitio_configurado = bool(setup_complete) and _texto(moneda_sitio) == MONEDA_SV
	if not sitio_configurado:
		errores.append(MENSAJE_SITIO_NO_CONFIGURADO)

	company_name = _texto(datos.get("company_name"))
	abbr_entrada = _texto(datos.get("abbr"))
	abbr_efectiva = abbr_entrada or (generar_abreviatura(company_name) if company_name else "")
	lleva_inventario = _bandera(datos.get("lleva_inventario", 0))
	valuation_method = _texto(datos.get("valuation_method"))

	if not company_name:
		errores.append("El nombre de la empresa es obligatorio.")
	elif empresa_existe:
		errores.append(f"Ya existe una empresa con el nombre «{company_name}».")

	if company_name and not abbr_efectiva:
		errores.append("No se pudo determinar una abreviatura válida para la empresa.")
	elif abbr_efectiva and abbr_en_uso:
		errores.append(f"La abreviatura «{abbr_efectiva}» ya está en uso por otra empresa.")

	if lleva_inventario:
		if not valuation_method:
			errores.append("Seleccione el método de valuación del inventario.")
		elif valuation_method not in METODOS_VALUACION_VALIDOS:
			errores.append(f"Método de valuación del inventario no válido: «{valuation_method}».")

	datos_fiscales = {campo: _texto(datos.get(campo)) for campo in CAMPOS_FISCALES_ENTRADA}
	try:
		normalizados = validar_campos_fiscales(datos_fiscales, buscar_catalogo)
	except ErrorValidacionFiscal as exc:
		errores.append(str(exc))
	else:
		if datos_fiscales["kf_nrc"]:
			datos_fiscales["kf_nrc"] = normalizados["kf_nrc"]

	payload: dict[str, Any] = {
		"doctype": "Company",
		"company_name": company_name,
		"abbr": abbr_efectiva,
		"country": PAIS_SV,
		"default_currency": MONEDA_SV,
		"create_chart_of_accounts_based_on": "Standard Template",
		"chart_of_accounts": "Standard",
		"enable_perpetual_inventory": lleva_inventario,
	}
	if lleva_inventario and valuation_method in METODOS_VALUACION_VALIDOS:
		payload["valuation_method"] = valuation_method
	for campo, valor in datos_fiscales.items():
		if valor:
			payload[campo] = valor

	return {
		"sitio_configurado": sitio_configurado,
		"valido": len(errores) == 0,
		"errores": errores,
		"datos": payload,
	}


def planificar_cuentas_operativas(
	company: str,
	*,
	round_off_account_actual: str | None,
	round_off_cost_center_actual: str | None,
	cost_center_empresa: str | None,
	asignaciones: Mapping[str, Any],
	cuentas_info: Mapping[str, Mapping[str, Any]],
	centros_costo_info: Mapping[str, Mapping[str, Any]],
	modos_pago_existentes: Iterable[str],
	filas_modos_pago_empresa: Iterable[Mapping[str, Any]],
	cuenta_redondeo: str | None = None,
) -> dict[str, Any]:
	"""Plan puro (sin base de datos) para cuenta de redondeo, centro de costo y modos de pago."""
	errores: list[str] = []
	omitidos: list[dict[str, Any]] = []

	actual_ro = _texto(round_off_account_actual) or None
	indicada_ro = _texto(cuenta_redondeo) or None
	gastos_clasif = _texto(asignaciones.get("gastos_por_clasificar")) or None

	nuevo_ro: str | None = None
	origen_ro: str | None = None

	if indicada_ro:
		problemas = _validar_cuenta_simple(
			company, indicada_ro, cuentas_info.get(indicada_ro), tipos_raiz=_RAICES_REDONDEO
		)
		if problemas:
			errores.append(f"Cuenta de redondeo indicada inválida: {'; '.join(problemas)}.")
		else:
			nuevo_ro = indicada_ro
			origen_ro = "indicada"
	else:
		if actual_ro and not _validar_cuenta_simple(
			company, actual_ro, cuentas_info.get(actual_ro), tipos_raiz=_RAICES_REDONDEO
		):
			nuevo_ro = actual_ro
			origen_ro = "actual"
		elif gastos_clasif and not _validar_cuenta_simple(
			company, gastos_clasif, cuentas_info.get(gastos_clasif), tipos_raiz=_RAICES_REDONDEO
		):
			nuevo_ro = gastos_clasif
			origen_ro = "gastos_por_clasificar"
		else:
			errores.append(MENSAJE_SIN_CUENTA_REDONDEO)

	if nuevo_ro is None:
		accion_ro = "bloqueado"
	elif actual_ro == nuevo_ro:
		accion_ro = "sin cambios"
	else:
		accion_ro = "actualizar"

	plan_round_off_account: dict[str, Any] = {
		"campo": "round_off_account",
		"actual": actual_ro,
		"nuevo": nuevo_ro,
		"origen": origen_ro,
		"accion": accion_ro,
	}

	actual_ro_cc = _texto(round_off_cost_center_actual) or None
	default_cc = _texto(cost_center_empresa) or None
	nuevo_ro_cc: str | None = None
	origen_ro_cc: str | None = None

	if actual_ro_cc and not _validar_centro_costo(
		company, actual_ro_cc, centros_costo_info.get(actual_ro_cc)
	):
		nuevo_ro_cc = actual_ro_cc
		origen_ro_cc = "actual"
	elif default_cc and not _validar_centro_costo(company, default_cc, centros_costo_info.get(default_cc)):
		nuevo_ro_cc = default_cc
		origen_ro_cc = "company_cost_center"
	else:
		errores.append(
			f"No hay un centro de costo válido para redondeo ni un centro de costo por defecto en «{company}»."
		)

	if nuevo_ro_cc is None:
		accion_ro_cc = "bloqueado"
	elif actual_ro_cc == nuevo_ro_cc:
		accion_ro_cc = "sin cambios"
	else:
		accion_ro_cc = "actualizar"

	plan_round_off_cc: dict[str, Any] = {
		"campo": "round_off_cost_center",
		"actual": actual_ro_cc,
		"nuevo": nuevo_ro_cc,
		"origen": origen_ro_cc,
		"accion": accion_ro_cc,
	}

	modos_existentes_set = {_texto(mp) for mp in modos_pago_existentes if _texto(mp)}
	filas_por_mp: dict[str, list[dict[str, Any]]] = {}
	for fila in filas_modos_pago_empresa:
		mp_nombre = _texto(fila.get("parent"))
		if not mp_nombre:
			continue
		filas_por_mp.setdefault(mp_nombre, []).append(
			{
				"name": _texto(fila.get("name")),
				"parent": mp_nombre,
				"company": _texto(fila.get("company")) or company,
				"default_account": _texto(fila.get("default_account")) or None,
			}
		)

	modos_pago_plan: list[dict[str, Any]] = []
	modos_gestionados: dict[str, bool] = {}

	for mp_nombre, clave_papel in MODOS_PAGO_OPERATIVOS:
		papel = PAPELES_POR_CLAVE[clave_papel]
		filas_mp = filas_por_mp.get(mp_nombre, [])
		cuenta_actual = filas_mp[0]["default_account"] if filas_mp else None

		if mp_nombre not in modos_existentes_set:
			entrada = {
				"mode_of_payment": mp_nombre,
				"papel": clave_papel,
				"actual": cuenta_actual,
				"nuevo": None,
				"accion": "omitir",
				"motivo": (
					f"El modo de pago «{mp_nombre}» no existe en el sitio "
					"(un administrador debe aplicar la configuración SV del sitio)."
				),
			}
			modos_pago_plan.append(entrada)
			omitidos.append(entrada)
			modos_gestionados[mp_nombre] = False
			continue

		cuenta_papel = _texto(asignaciones.get(clave_papel)) or None
		if not cuenta_papel:
			entrada = {
				"mode_of_payment": mp_nombre,
				"papel": clave_papel,
				"actual": cuenta_actual,
				"nuevo": None,
				"accion": "omitir",
				"motivo": f"Falta asignar la cuenta de enlace «{papel.etiqueta}».",
			}
			modos_pago_plan.append(entrada)
			omitidos.append(entrada)
			modos_gestionados[mp_nombre] = False
			continue

		problemas_cuenta = _validar_cuenta_simple(company, cuenta_papel, cuentas_info.get(cuenta_papel))
		if problemas_cuenta:
			entrada = {
				"mode_of_payment": mp_nombre,
				"papel": clave_papel,
				"actual": cuenta_actual,
				"nuevo": None,
				"accion": "omitir",
				"motivo": f"La cuenta de «{papel.etiqueta}» no es válida: {'; '.join(problemas_cuenta)}.",
			}
			modos_pago_plan.append(entrada)
			omitidos.append(entrada)
			modos_gestionados[mp_nombre] = False
			continue

		modos_gestionados[mp_nombre] = True
		if len(filas_mp) == 1 and cuenta_actual == cuenta_papel:
			modos_pago_plan.append(
				{
					"mode_of_payment": mp_nombre,
					"papel": clave_papel,
					"actual": cuenta_actual,
					"nuevo": cuenta_papel,
					"accion": "sin cambios",
				}
			)
		elif filas_mp:
			modos_pago_plan.append(
				{
					"mode_of_payment": mp_nombre,
					"papel": clave_papel,
					"actual": cuenta_actual,
					"nuevo": cuenta_papel,
					"accion": "actualizar",
				}
			)
		else:
			modos_pago_plan.append(
				{
					"mode_of_payment": mp_nombre,
					"papel": clave_papel,
					"actual": None,
					"nuevo": cuenta_papel,
					"accion": "crear",
				}
			)

	filas_colgantes: list[dict[str, Any]] = []
	for mp_nombre, filas_mp in sorted(filas_por_mp.items()):
		for fila in filas_mp:
			cuenta_fila = fila["default_account"]
			if cuenta_fila and cuenta_fila in cuentas_info:
				continue
			# Si es un modo gestionado que se va a actualizar con cuenta válida y solo hay una fila,
			# se actualiza en el lugar; si hay filas extra o el modo se omite o es otro modo, se elimina.
			if modos_gestionados.get(mp_nombre) and len(filas_mp) == 1:
				continue
			filas_colgantes.append(
				{
					"name": fila["name"],
					"mode_of_payment": mp_nombre,
					"company": company,
					"actual": cuenta_fila,
					"nuevo": None,
					"accion": "eliminar",
					"motivo": (
						f"La fila de «{company}» en «{mp_nombre}» apunta a la cuenta inexistente "
						f"«{cuenta_fila or '(vacía)'}»."
					),
				}
			)

	tiene_cambios = (
		plan_round_off_account["accion"] == "actualizar"
		or plan_round_off_cc["accion"] == "actualizar"
		or any(mp["accion"] in ("crear", "actualizar") for mp in modos_pago_plan)
		or bool(filas_colgantes)
	)

	if errores:
		estado = "bloqueado"
	elif tiene_cambios:
		estado = "cambios pendientes"
	else:
		estado = "sin cambios"

	return {
		"company": company,
		"estado": estado,
		"valido": len(errores) == 0,
		"tiene_cambios": tiene_cambios,
		"round_off_account": plan_round_off_account,
		"round_off_cost_center": plan_round_off_cc,
		"modos_pago": modos_pago_plan,
		"filas_colgantes": filas_colgantes,
		"omitidos": omitidos,
		"errores": errores,
	}


def evaluar_estado_alta_empresa(
	company: str,
	*,
	empresa_existe: bool,
	country: str | None,
	default_currency: str | None,
	catalogo_importado_en: Any,
	asignaciones: Mapping[str, Any],
	round_off_account: str | None,
	round_off_cost_center: str | None,
	cuentas_info: Mapping[str, Mapping[str, Any]],
	centros_costo_info: Mapping[str, Mapping[str, Any]],
	modos_pago_existentes: Iterable[str],
	filas_modos_pago_empresa: Iterable[Mapping[str, Any]],
	plan_impuestos: Mapping[str, Any] | None,
	anios_fiscales: Iterable[Mapping[str, Any]],
	fecha_hoy: Any,
) -> dict[str, Any]:
	"""Evalúa de forma pura los 7 pasos ordenados del alta de una empresa SV."""
	pasos: list[dict[str, Any]] = []
	advertencias: list[str] = []

	# 1. Empresa
	problemas_empresa: list[str] = []
	if not empresa_existe:
		problemas_empresa.append(f"La empresa «{company}» no existe.")
	else:
		if _texto(default_currency) != MONEDA_SV:
			problemas_empresa.append(
				f"Moneda por defecto «{_texto(default_currency) or '(vacía)'}», se esperaba {MONEDA_SV}."
			)
		if _texto(country) != PAIS_SV:
			problemas_empresa.append(f"País «{_texto(country) or '(vacío)'}», se esperaba {PAIS_SV}.")

	empresa_hecha = len(problemas_empresa) == 0
	pasos.append(
		{
			"clave": "empresa",
			"titulo": "Empresa creada en USD y El Salvador",
			"estado": "hecho" if empresa_hecha else "pendiente",
			"detalle": "" if empresa_hecha else " ".join(problemas_empresa),
			"accion": "crear_empresa_sv",
		}
	)

	# 2. Catálogo importado con KF-08.3
	catalogo_hecho = False
	if not empresa_hecha:
		pasos.append(
			{
				"clave": "catalogo",
				"titulo": "Catálogo de cuentas importado",
				"estado": "bloqueado",
				"detalle": "Requiere completar primero el paso «empresa».",
				"accion": "importar_catalogo_cuentas",
			}
		)
	else:
		catalogo_hecho = bool(_texto(catalogo_importado_en))
		pasos.append(
			{
				"clave": "catalogo",
				"titulo": "Catálogo de cuentas importado",
				"estado": "hecho" if catalogo_hecho else "pendiente",
				"detalle": (
					""
					if catalogo_hecho
					else "Falta importar el catálogo de cuentas de la empresa con KF-08.3."
				),
				"accion": "importar_catalogo_cuentas",
			}
		)

	# 3. Cuentas de enlace obligatorias (salvo iva_credito)
	cuentas_enlace_hechas = False
	if not catalogo_hecho:
		pasos.append(
			{
				"clave": "cuentas_enlace",
				"titulo": "Cuentas de enlace obligatorias",
				"estado": "bloqueado",
				"detalle": "Requiere importar primero el catálogo de cuentas.",
				"accion": "aplicar_cuentas_enlace",
			}
		)
	else:
		faltantes_enlace: list[str] = []
		for papel in _PAPELES_OBLIGATORIOS_SIN_IVA_CREDITO:
			cuenta = _texto(asignaciones.get(papel.clave))
			if not cuenta:
				faltantes_enlace.append(papel.etiqueta)
			else:
				problemas = _validar_cuenta_simple(company, cuenta, cuentas_info.get(cuenta))
				if problemas:
					faltantes_enlace.append(f"{papel.etiqueta} ({', '.join(problemas)})")
		cuentas_enlace_hechas = len(faltantes_enlace) == 0
		pasos.append(
			{
				"clave": "cuentas_enlace",
				"titulo": "Cuentas de enlace obligatorias",
				"estado": "hecho" if cuentas_enlace_hechas else "pendiente",
				"detalle": (
					""
					if cuentas_enlace_hechas
					else f"Faltan cuentas de enlace obligatorias: {', '.join(faltantes_enlace)}."
				),
				"accion": "aplicar_cuentas_enlace",
			}
		)

	# 4. IVA crédito fiscal
	iva_credito_hecho = False
	if not catalogo_hecho:
		pasos.append(
			{
				"clave": "iva_credito",
				"titulo": "Cuenta IVA crédito fiscal",
				"estado": "bloqueado",
				"detalle": "Requiere importar primero el catálogo de cuentas.",
				"accion": "crear_cuenta_iva_credito",
			}
		)
	else:
		papel_iva = PAPELES_POR_CLAVE["iva_credito"]
		cuenta_iva = _texto(asignaciones.get("iva_credito"))
		detalle_iva = ""
		if not cuenta_iva:
			detalle_iva = (
				f"Falta asignar la cuenta de «{papel_iva.etiqueta}». "
				"Créela en este paso o asígnela en cuentas de enlace."
			)
		else:
			problemas_iva = _validar_cuenta_simple(company, cuenta_iva, cuentas_info.get(cuenta_iva))
			if problemas_iva:
				detalle_iva = f"La cuenta de «{papel_iva.etiqueta}» no es válida: {', '.join(problemas_iva)}."
			else:
				iva_credito_hecho = True
		pasos.append(
			{
				"clave": "iva_credito",
				"titulo": "Cuenta IVA crédito fiscal",
				"estado": "hecho" if iva_credito_hecho else "pendiente",
				"detalle": detalle_iva,
				"accion": "crear_cuenta_iva_credito",
			}
		)

	# 5. Cuentas operativas (redondeo, centro de costo y modos de pago Banco / Caja chica)
	if not catalogo_hecho or not cuentas_enlace_hechas:
		motivo_bloqueo = (
			"Requiere importar primero el catálogo de cuentas."
			if not catalogo_hecho
			else "Requiere completar primero las cuentas de enlace obligatorias."
		)
		pasos.append(
			{
				"clave": "cuentas_operativas",
				"titulo": "Cuentas operativas (redondeo y modos de pago)",
				"estado": "bloqueado",
				"detalle": motivo_bloqueo,
				"accion": "aplicar_cuentas_operativas",
			}
		)
	else:
		faltantes_op: list[str] = []
		ro_cuenta = _texto(round_off_account)
		if not ro_cuenta:
			faltantes_op.append("cuenta de redondeo sin asignar")
		else:
			problemas_ro = _validar_cuenta_simple(
				company, ro_cuenta, cuentas_info.get(ro_cuenta), tipos_raiz=_RAICES_REDONDEO
			)
			if problemas_ro:
				faltantes_op.append(f"cuenta de redondeo inválida ({', '.join(problemas_ro)})")

		ro_cc = _texto(round_off_cost_center)
		if not ro_cc:
			faltantes_op.append("centro de costo de redondeo sin asignar")
		else:
			problemas_cc = _validar_centro_costo(company, ro_cc, centros_costo_info.get(ro_cc))
			if problemas_cc:
				faltantes_op.append(f"centro de costo de redondeo inválido ({', '.join(problemas_cc)})")

		modos_set = {_texto(mp) for mp in modos_pago_existentes if _texto(mp)}
		filas_por_mp: dict[str, list[str]] = {}
		colgantes_op: list[str] = []
		for fila in filas_modos_pago_empresa:
			mp_nombre = _texto(fila.get("parent"))
			cuenta_fila = _texto(fila.get("default_account"))
			if not mp_nombre:
				continue
			filas_por_mp.setdefault(mp_nombre, []).append(cuenta_fila)
			if not cuenta_fila or cuenta_fila not in cuentas_info:
				colgantes_op.append(f"«{mp_nombre}» -> «{cuenta_fila or '(vacía)'}»")

		for mp_nombre, clave_papel in MODOS_PAGO_OPERATIVOS:
			cuenta_esperada = _texto(asignaciones.get(clave_papel))
			if mp_nombre not in modos_set:
				faltantes_op.append(f"modo de pago «{mp_nombre}» no existe en el sitio")
				continue
			cuentas_mp = filas_por_mp.get(mp_nombre, [])
			if len(cuentas_mp) != 1 or cuentas_mp[0] != cuenta_esperada:
				etiqueta_papel = PAPELES_POR_CLAVE[clave_papel].etiqueta
				faltantes_op.append(f"modo de pago «{mp_nombre}» sin cuenta de «{etiqueta_papel}»")

		if colgantes_op:
			faltantes_op.append(f"filas colgantes en modos de pago: {', '.join(colgantes_op)}")

		op_hechas = len(faltantes_op) == 0
		pasos.append(
			{
				"clave": "cuentas_operativas",
				"titulo": "Cuentas operativas (redondeo y modos de pago)",
				"estado": "hecho" if op_hechas else "pendiente",
				"detalle": "" if op_hechas else f"Falta configurar: {'; '.join(faltantes_op)}.",
				"accion": "aplicar_cuentas_operativas",
			}
		)

	# 6. Plantillas de impuestos SV
	if not catalogo_hecho or not cuentas_enlace_hechas or not iva_credito_hecho:
		dependencias_faltantes = []
		if not catalogo_hecho:
			dependencias_faltantes.append("catálogo")
		if not cuentas_enlace_hechas:
			dependencias_faltantes.append("cuentas de enlace")
		if not iva_credito_hecho:
			dependencias_faltantes.append("IVA crédito fiscal")
		pasos.append(
			{
				"clave": "impuestos",
				"titulo": "Plantillas de impuestos SV",
				"estado": "bloqueado",
				"detalle": f"Requiere completar primero: {', '.join(dependencias_faltantes)}.",
				"accion": "instalar_impuestos_sv",
			}
		)
	else:
		plan_imp = plan_impuestos or {}
		cats_crear = list(plan_imp.get("categorias_crear") or ())
		plantillas_crear = list(plan_imp.get("crear") or ())
		plantillas_actualizar = list(plan_imp.get("actualizar") or ())
		plantillas_omitidas = list(plan_imp.get("omitidas") or ())

		bloqueos_impuestos: list[str] = []
		if cats_crear:
			bloqueos_impuestos.append(f"categorías por crear: {', '.join(cats_crear)}")
		if plantillas_crear:
			nombres_c = ", ".join(str(p.get("titulo") or p.get("name")) for p in plantillas_crear)
			bloqueos_impuestos.append(f"plantillas por crear ({len(plantillas_crear)}): {nombres_c}")
		if plantillas_actualizar:
			nombres_a = ", ".join(str(p.get("titulo") or p.get("name")) for p in plantillas_actualizar)
			bloqueos_impuestos.append(
				f"plantillas por actualizar ({len(plantillas_actualizar)}): {nombres_a}"
			)

		for omitida in plantillas_omitidas:
			titulo = str(omitida.get("titulo") or omitida.get("name") or "")
			motivo = _texto(omitida.get("motivo"))
			faltantes_pl = omitida.get("faltantes") or ()
			obligatorios_pl = [
				f
				for f in faltantes_pl
				if f.get("papel") in PAPELES_POR_CLAVE and PAPELES_POR_CLAVE[f["papel"]].obligatorio
			]
			if obligatorios_pl:
				bloqueos_impuestos.append(f"plantilla «{titulo}» omitida por papel obligatorio: {motivo}")
			else:
				advertencias.append(f"Plantilla «{titulo}» omitida: {motivo}")

		impuestos_hechos = len(bloqueos_impuestos) == 0
		pasos.append(
			{
				"clave": "impuestos",
				"titulo": "Plantillas de impuestos SV",
				"estado": "hecho" if impuestos_hechos else "pendiente",
				"detalle": "" if impuestos_hechos else "; ".join(bloqueos_impuestos) + ".",
				"accion": "instalar_impuestos_sv",
			}
		)

	# 7. Año fiscal vigente
	if not empresa_hecha:
		pasos.append(
			{
				"clave": "anio_fiscal",
				"titulo": "Año fiscal vigente",
				"estado": "bloqueado",
				"detalle": "Requiere completar primero el paso «empresa».",
				"accion": "configurar_sitio_sv",
			}
		)
	else:
		hoy_iso = _fecha_iso(fecha_hoy)
		fy_vigente = False
		for fy in anios_fiscales:
			if _bandera(fy.get("disabled")):
				continue
			inicio = _fecha_iso(fy.get("year_start_date"))
			fin = _fecha_iso(fy.get("year_end_date"))
			if not inicio or not fin or not (inicio <= hoy_iso <= fin):
				continue
			empresas_fy = [
				_texto(e.get("company") if isinstance(e, Mapping) else e) for e in (fy.get("companies") or ())
			]
			empresas_fy = [e for e in empresas_fy if e]
			if not empresas_fy or company in empresas_fy:
				fy_vigente = True
				break
		pasos.append(
			{
				"clave": "anio_fiscal",
				"titulo": "Año fiscal vigente",
				"estado": "hecho" if fy_vigente else "pendiente",
				"detalle": (
					""
					if fy_vigente
					else f"No existe un año fiscal activo que cubra {hoy_iso} para «{company}»."
				),
				"accion": "configurar_sitio_sv",
			}
		)

	completa = all(paso["estado"] == "hecho" for paso in pasos)
	siguiente_paso = next((paso["clave"] for paso in pasos if paso["estado"] == "pendiente"), None)

	return {
		"company": company,
		"completa": completa,
		"siguiente_paso": siguiente_paso,
		"pasos": pasos,
		"advertencias": advertencias,
	}


def _normalizar_datos_entrada(datos: Mapping[str, Any] | str) -> Mapping[str, Any]:
	import frappe
	from frappe import _

	if isinstance(datos, str):
		texto = datos.strip()
		if not texto:
			frappe.throw(_("El parámetro datos no puede estar vacío."), frappe.ValidationError)
		try:
			datos = frappe.parse_json(texto)
		except Exception:
			frappe.throw(_("El parámetro datos no es un JSON válido."), frappe.ValidationError)
	if not isinstance(datos, Mapping):
		frappe.throw(_("El parámetro datos debe ser un diccionario (objeto JSON)."), frappe.ValidationError)
	return datos


def _cargar_cuentas_por_nombre(nombres: Iterable[str]) -> dict[str, dict[str, Any]]:
	import frappe

	unicos = sorted({_texto(n) for n in nombres if _texto(n)})
	if not unicos:
		return {}
	filas = frappe.get_all(
		"Account",
		filters={"name": ["in", unicos]},
		fields=_CAMPOS_CUENTA_VALIDACION,
		limit_page_length=0,
	)
	return {str(fila["name"]): dict(fila) for fila in filas}


def _cargar_centros_costo_por_nombre(nombres: Iterable[str]) -> dict[str, dict[str, Any]]:
	import frappe

	unicos = sorted({_texto(n) for n in nombres if _texto(n)})
	if not unicos:
		return {}
	filas = frappe.get_all(
		"Cost Center",
		filters={"name": ["in", unicos]},
		fields=["name", "company", "is_group", "disabled"],
		limit_page_length=0,
	)
	return {str(fila["name"]): dict(fila) for fila in filas}


def _leer_filas_modos_pago_empresa(company: str) -> list[dict[str, Any]]:
	import frappe

	filas = frappe.get_all(
		"Mode of Payment Account",
		filters={"company": company, "parenttype": "Mode of Payment"},
		fields=["name", "parent", "company", "default_account"],
		order_by="parent asc, idx asc",
		limit_page_length=0,
	)
	return [dict(fila) for fila in filas]


def _leer_anios_fiscales_con_estado() -> list[dict[str, Any]]:
	import frappe

	anios = _leer_anios_fiscales_existentes()
	if not anios:
		return []
	deshabilitados = {
		str(fila["name"]): _bandera(fila.get("disabled"))
		for fila in frappe.get_all(
			"Fiscal Year",
			fields=["name", "disabled"],
			limit_page_length=0,
		)
	}
	for fy in anios:
		fy["disabled"] = deshabilitados.get(fy["name"], 0)
	return anios


def _verificar_lectura_empresa(company: str) -> None:
	import frappe
	from frappe import _

	frappe.only_for(ROLES_LECTURA_ESTADO)
	if not company or not isinstance(company, str):
		frappe.throw(_("Indique la empresa."))
	if not frappe.db.exists("Company", company):
		frappe.throw(_("La empresa «{0}» no existe.").format(company), frappe.DoesNotExistError)
	frappe.has_permission("Company", "read", company, throw=True)


def crear_empresa_sv(datos: Mapping[str, Any] | str, confirmar: int | bool = 0) -> dict[str, Any]:
	"""Previsualiza (``confirmar=0``) o crea (``confirmar=1``) una empresa SV.

	Exige rol ``System Manager`` y que el sitio esté configurado con KF-08.5a.
	"""
	import frappe
	from frappe.utils import cint

	frappe.only_for("System Manager")
	datos_mapa = _normalizar_datos_entrada(datos)

	setup_complete = bool(frappe.is_setup_complete())
	moneda_sitio = frappe.db.get_single_value("Global Defaults", "default_currency")

	company_name = _texto(datos_mapa.get("company_name"))
	abbr_entrada = _texto(datos_mapa.get("abbr"))
	abbr_efectiva = abbr_entrada or (generar_abreviatura(company_name) if company_name else "")

	empresa_existe = bool(company_name and frappe.db.exists("Company", company_name))
	abbr_en_uso = bool(abbr_efectiva and frappe.db.exists("Company", {"abbr": abbr_efectiva}))

	def buscar_catalogo(nombre: str) -> dict[str, Any] | None:
		return frappe.db.get_value(
			DOCTYPE_CATALOGO,
			nombre,
			["name", "catalogo", "codigo", "departamento", "activo"],
			as_dict=True,
		)

	plan = planificar_creacion_empresa(
		datos_mapa,
		setup_complete=setup_complete,
		moneda_sitio=moneda_sitio,
		empresa_existe=empresa_existe,
		abbr_en_uso=abbr_en_uso,
		buscar_catalogo=buscar_catalogo,
	)

	if not plan["sitio_configurado"]:
		frappe.throw(MENSAJE_SITIO_NO_CONFIGURADO, frappe.ValidationError)

	if not cint(confirmar):
		return {
			"aplicado": False,
			"creada": False,
			"valido": plan["valido"],
			"errores": plan["errores"],
			"company": plan["datos"]["company_name"],
			"abbr": plan["datos"]["abbr"],
			"datos": plan["datos"],
		}

	if not plan["valido"]:
		frappe.throw("\n".join(plan["errores"]), frappe.ValidationError)

	default_company_fijada = False
	almacen_ventas: str | None = None
	advertencias_alta: list[str] = []
	savepoint = "kf_crear_empresa_sv"
	frappe.db.savepoint(savepoint)
	try:
		from kontaflow_sv.usuarios.espacio import color_para_nueva_empresa
		from kontaflow_sv.usuarios.reglas_espacio import CAMPO_COLOR_EMPRESA

		datos_doc = dict(plan["datos"])
		if not datos_doc.get(CAMPO_COLOR_EMPRESA):
			datos_doc[CAMPO_COLOR_EMPRESA] = color_para_nueva_empresa()
		doc = frappe.get_doc(datos_doc)
		doc.insert()

		if _bandera(doc.get("enable_perpetual_inventory")):
			from frappe import _

			almacen_ventas = (
				frappe.db.get_value(
					"Warehouse",
					{
						"company": doc.name,
						"warehouse_name": _("Finished Goods"),
						"is_group": 0,
					},
					"name",
				)
				or None
			)
			if almacen_ventas:
				doc.reload()
				doc.set(CAMPO_ALMACEN_VENTAS, almacen_ventas)
				doc.save()
			else:
				advertencias_alta.append(
					_(
						"No se encontró el almacén «{0}» para asignarlo como almacén de ventas; "
						"configúrelo manualmente en la empresa."
					).format(_("Finished Goods"))
				)

		default_actual = _texto(frappe.db.get_single_value("Global Defaults", "default_company"))
		if not default_actual:
			gd = frappe.get_single("Global Defaults")
			gd.default_company = doc.name
			gd.save(ignore_permissions=True)
			default_company_fijada = True
	except Exception:
		frappe.db.rollback(save_point=savepoint)
		raise
	else:
		frappe.db.release_savepoint(savepoint)

	if frappe.session.user != "Administrator":
		from frappe import _

		from kontaflow_sv.ingesta.servicio import _tiene_acceso
		from kontaflow_sv.usuarios.espacio import fijar_empresa_trabajo

		empresa_trabajo_fijada = False
		savepoint_fijar = "kf_alta_fijar_empresa_trabajo"
		frappe.db.savepoint(savepoint_fijar)
		try:
			if _tiene_acceso(doc.name):
				fijar_empresa_trabajo(doc.name)
				empresa_trabajo_fijada = True
		except Exception:
			frappe.db.rollback(save_point=savepoint_fijar)
			frappe.defaults.clear_defaults_cache(frappe.session.user)
			frappe.log_error(
				title="Error al fijar empresa de trabajo tras alta",
				message=frappe.get_traceback(),
			)
		else:
			frappe.db.release_savepoint(savepoint_fijar)
		if not empresa_trabajo_fijada:
			advertencias_alta.append(
				_("La empresa se creó, pero no quedó como su empresa de trabajo. Elíjala en la franja.")
			)

	estado = estado_alta_empresa(doc.name)
	return {
		"aplicado": True,
		"creada": True,
		"valido": True,
		"errores": [],
		"advertencias": advertencias_alta,
		"company": doc.name,
		"abbr": doc.abbr,
		"almacen_ventas": almacen_ventas,
		"default_company_fijada": default_company_fijada,
		"datos": plan["datos"],
		"estado_alta": estado,
	}


def estado_alta_empresa(company: str) -> dict[str, Any]:
	"""Servicio de solo lectura: devuelve el estado de los 7 pasos del alta de ``company``."""
	import frappe
	from frappe.utils import nowdate

	_verificar_lectura_empresa(company)

	company_doc = frappe.get_doc("Company", company)
	asignaciones = extraer_asignaciones_doc(company_doc)
	abbr = _texto(company_doc.get("abbr"))
	cost_center = _texto(company_doc.get("cost_center")) or None
	round_off_account = _texto(company_doc.get("round_off_account")) or None
	round_off_cost_center = _texto(company_doc.get("round_off_cost_center")) or None
	catalogo_importado_en = company_doc.get(CAMPO_MARCA_CATALOGO)

	filas_mp = _leer_filas_modos_pago_empresa(company)
	modos_existentes = frappe.get_all(
		"Mode of Payment",
		filters={"name": ["in", [mp for mp, _ in MODOS_PAGO_OPERATIVOS]]},
		pluck="name",
	)

	cuentas_a_consultar: list[str] = [v for v in asignaciones.values() if v]
	if round_off_account:
		cuentas_a_consultar.append(round_off_account)
	for fila in filas_mp:
		if fila.get("default_account"):
			cuentas_a_consultar.append(str(fila["default_account"]))
	cuentas_info = _cargar_cuentas_por_nombre(cuentas_a_consultar)

	ccs_a_consultar = [cc for cc in (round_off_cost_center, cost_center) if cc]
	centros_costo_info = _cargar_centros_costo_por_nombre(ccs_a_consultar)

	categorias_existentes = frappe.get_all(
		DOCTYPE_CATEGORIA,
		filters={"name": ["in", list(CATEGORIAS_IMPUESTO_SV)]},
		pluck="name",
	)
	plantillas_existentes = _cargar_plantillas_existentes(company)
	cuentas_info_imp = _cargar_info_cuentas(asignaciones)
	plan_impuestos = planificar_impuestos_sv(
		company=company,
		abbr=abbr,
		asignaciones=asignaciones,
		categorias_existentes=categorias_existentes,
		plantillas_existentes=plantillas_existentes,
		cuentas_info=cuentas_info_imp,
		cost_center=cost_center,
	)

	anios_fiscales = _leer_anios_fiscales_con_estado()

	return evaluar_estado_alta_empresa(
		company,
		empresa_existe=True,
		country=company_doc.get("country"),
		default_currency=company_doc.get("default_currency"),
		catalogo_importado_en=catalogo_importado_en,
		asignaciones=asignaciones,
		round_off_account=round_off_account,
		round_off_cost_center=round_off_cost_center,
		cuentas_info=cuentas_info,
		centros_costo_info=centros_costo_info,
		modos_pago_existentes=modos_existentes,
		filas_modos_pago_empresa=filas_mp,
		plan_impuestos=plan_impuestos,
		anios_fiscales=anios_fiscales,
		fecha_hoy=nowdate(),
	)


def aplicar_cuentas_operativas(
	company: str,
	cuenta_redondeo: str | None = None,
	confirmar: int | bool = 0,
) -> dict[str, Any]:
	"""Previsualiza (``confirmar=0``) o aplica (``confirmar=1``) redondeo, centro de costo y modos de pago."""
	import frappe
	from frappe.utils import cint

	_verificar_acceso_empresa(company)

	company_doc = frappe.get_doc("Company", company)
	asignaciones = extraer_asignaciones_doc(company_doc)
	round_off_actual = _texto(company_doc.get("round_off_account")) or None
	round_off_cc_actual = _texto(company_doc.get("round_off_cost_center")) or None
	cost_center_empresa = _texto(company_doc.get("cost_center")) or None

	filas_mp = _leer_filas_modos_pago_empresa(company)
	modos_existentes = frappe.get_all(
		"Mode of Payment",
		filters={"name": ["in", [mp for mp, _ in MODOS_PAGO_OPERATIVOS]]},
		pluck="name",
	)

	cuentas_a_consultar: list[str] = [v for v in asignaciones.values() if v]
	for candidata in (cuenta_redondeo, round_off_actual):
		if _texto(candidata):
			cuentas_a_consultar.append(_texto(candidata))
	for fila in filas_mp:
		if fila.get("default_account"):
			cuentas_a_consultar.append(str(fila["default_account"]))
	cuentas_info = _cargar_cuentas_por_nombre(cuentas_a_consultar)

	ccs_a_consultar = [cc for cc in (round_off_cc_actual, cost_center_empresa) if cc]
	centros_costo_info = _cargar_centros_costo_por_nombre(ccs_a_consultar)

	plan = planificar_cuentas_operativas(
		company,
		round_off_account_actual=round_off_actual,
		round_off_cost_center_actual=round_off_cc_actual,
		cost_center_empresa=cost_center_empresa,
		asignaciones=asignaciones,
		cuentas_info=cuentas_info,
		centros_costo_info=centros_costo_info,
		modos_pago_existentes=modos_existentes,
		filas_modos_pago_empresa=filas_mp,
		cuenta_redondeo=cuenta_redondeo,
	)

	if not cint(confirmar):
		return {"aplicado": False, **plan}

	if not plan["valido"]:
		frappe.throw("\n".join(plan["errores"]), frappe.ValidationError)

	if not plan["tiene_cambios"]:
		return {"aplicado": True, **plan}

	savepoint = "kf_aplicar_cuentas_operativas"
	frappe.db.savepoint(savepoint)
	try:
		cambio_company = False
		if plan["round_off_account"]["accion"] == "actualizar":
			company_doc.round_off_account = plan["round_off_account"]["nuevo"]
			cambio_company = True
		if plan["round_off_cost_center"]["accion"] == "actualizar":
			company_doc.round_off_cost_center = plan["round_off_cost_center"]["nuevo"]
			cambio_company = True
		if cambio_company:
			company_doc.save()

		nombres_colgantes = [fila["name"] for fila in plan["filas_colgantes"] if fila.get("name")]
		if nombres_colgantes:
			frappe.db.delete(
				"Mode of Payment Account",
				{"name": ["in", nombres_colgantes], "company": company},
			)

		for entrada in plan["modos_pago"]:
			if entrada["accion"] not in ("crear", "actualizar"):
				continue
			mp_doc = frappe.get_doc("Mode of Payment", entrada["mode_of_payment"])
			filas_empresa = [row for row in mp_doc.accounts if row.company == company]
			if filas_empresa:
				filas_empresa[0].default_account = entrada["nuevo"]
				if len(filas_empresa) > 1:
					sobrantes = set(filas_empresa[1:])
					mp_doc.accounts = [row for row in mp_doc.accounts if row not in sobrantes]
			else:
				mp_doc.append(
					"accounts",
					{"company": company, "default_account": entrada["nuevo"]},
				)
			mp_doc.save(ignore_permissions=True)
	except Exception:
		frappe.db.rollback(save_point=savepoint)
		raise
	else:
		frappe.db.release_savepoint(savepoint)

	return {"aplicado": True, **plan}
