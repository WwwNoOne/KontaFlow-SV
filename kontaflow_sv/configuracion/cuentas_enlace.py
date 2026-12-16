"""Cuentas de enlace contable por empresa (El Salvador).

Define la tabla única de papeles contables (``PAPELES_CUENTA``), los campos personalizados
``kf_*`` en ``Company``, las reglas puras de validación y propuesta automática, los hooks de
``Company`` y las operaciones de servicio invocadas desde ``kontaflow_sv.api``.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from kontaflow_sv.catalogo_cuentas.nucleo import buscar_madre

ROLES_PERMITIDOS: tuple[str, ...] = ("Accounts Manager",)

SECCION_CUENTAS_ENLACE = "kf_seccion_cuentas_enlace"

# En company.json (ERPNext), la sección «Default Accounts» (``default_settings``) incluye
# ``default_discount_account``, ``payment_terms``, ``cost_center`` y termina en
# ``default_finance_book``, inmediatamente antes de ``exchange_gain__loss_section``.
# Insertar tras ``default_finance_book`` coloca la sección colapsable justo después de
# «Default Accounts» dentro de ``accounts_tab`` sin absorber los campos finales de esa sección.
INSERT_AFTER_SECCION = "default_finance_book"

PAPELES_IVA_DEBITO_COMPARTIDO: frozenset[str] = frozenset(
	{"iva_debito_contribuyentes", "iva_debito_consumidor"}
)
PAPELES_REDONDEO_COMPARTIDO: frozenset[str] = frozenset({"redondeo", "gastos_por_clasificar"})
PAPELES_COMPARTIDOS_PERMITIDOS: tuple[frozenset[str], ...] = (
	PAPELES_IVA_DEBITO_COMPARTIDO,
	PAPELES_REDONDEO_COMPARTIDO,
)

CODIGO_IVA_CREDITO_FISCAL = "110600"

_MARCADORES_IVA_DEBITO: tuple[str, ...] = ("DEBITO FISCAL", "IVA DEBITO")
_MARCADORES_IVA_CREDITO: tuple[str, ...] = ("CREDITO FISCAL", "IVA CREDITO")
_MARCADORES_PERCEPCION: tuple[str, ...] = ("PERCIBIDO", "PERCIBIDA", "PERCEPCION")
_MARCADORES_RETENCION: tuple[str, ...] = ("RETENCION", "RETENIDO", "RETENIDA")
_EXCLUSIONES_RETENCION_PERCEPCION: tuple[str, ...] = (
	"RETEN",
	"PERCIB",
	"PERCEPCION",
)
_EXCLUSIONES_IVA_DEBITO: tuple[str, ...] = (
	"IVA POR PAGAR",
	"REMANENTE",
	"PENDIENTE",
	*_EXCLUSIONES_RETENCION_PERCEPCION,
)
_EXCLUSIONES_IVA_CREDITO: tuple[str, ...] = (
	"REMANENTE",
	"PENDIENTE",
	"POR APLICAR",
	"POR PAGAR",
	"RECUPERAR",
)
_EXCLUSIONES_IVA_PERCIBIDO: tuple[str, ...] = ("POR PAGAR", *_MARCADORES_RETENCION)
_EXCLUSIONES_IVA_RETENIDO: tuple[str, ...] = (
	"RENTA",
	"POR PAGAR",
	"TERCEROS",
	*_MARCADORES_PERCEPCION,
	*_MARCADORES_IVA_CREDITO,
)
_EXCLUSIONES_RETENCION_IVA_POR_PAGAR: tuple[str, ...] = (
	"RENTA",
	"ISSS",
	"AFP",
	"INSAFORP",
	"IPSFA",
	"PLANILLA",
	*_MARCADORES_PERCEPCION,
)
_EXCLUSIONES_IVA_PERCIBIDO_POR_PAGAR: tuple[str, ...] = (
	"RENTA",
	*_MARCADORES_RETENCION,
)
_MARCADORES_TRIBUTOS_ESPECIALES: tuple[str, ...] = (
	"FOVIAL",
	"COTRANS",
	"CONTRIBUCION ESPECIAL",
	"TRIBUTOS ESPECIALES",
	"IMPUESTOS ESPECIFICOS",
)

_CAMPOS_CUENTA_VALIDACION: list[str] = [
	"name",
	"company",
	"is_group",
	"disabled",
	"root_type",
	"account_type",
]

_RE_CERO_ENTRE_LETRAS = re.compile(r"(?<=[A-Z])0+(?=[A-Z])")
_RE_ESPACIOS = re.compile(r"\s+")
_RE_PALABRA_IVA = re.compile(r"\bIVA\b")


@dataclass(frozen=True)
class PapelCuenta:
	"""Definición única de un papel contable por empresa."""

	clave: str
	etiqueta: str
	campo: str
	tipos_raiz: tuple[str, ...]
	account_type: str | None
	obligatorio: bool

	@property
	def es_campo_kf(self) -> bool:
		return self.campo.startswith("kf_")


PAPELES_CUENTA: tuple[PapelCuenta, ...] = (
	PapelCuenta(
		clave="proveedores",
		etiqueta="Proveedores (CxP)",
		campo="default_payable_account",
		tipos_raiz=("Liability",),
		account_type="Payable",
		obligatorio=True,
	),
	PapelCuenta(
		clave="clientes",
		etiqueta="Clientes (CxC)",
		campo="default_receivable_account",
		tipos_raiz=("Asset",),
		account_type="Receivable",
		obligatorio=True,
	),
	PapelCuenta(
		clave="banco",
		etiqueta="Banco",
		campo="default_bank_account",
		tipos_raiz=("Asset",),
		account_type="Bank",
		obligatorio=True,
	),
	PapelCuenta(
		clave="caja_chica",
		etiqueta="Caja chica",
		campo="default_cash_account",
		tipos_raiz=("Asset",),
		account_type="Cash",
		obligatorio=True,
	),
	PapelCuenta(
		clave="ventas",
		etiqueta="Ventas",
		campo="default_income_account",
		tipos_raiz=("Income",),
		account_type="Income Account",
		obligatorio=True,
	),
	PapelCuenta(
		clave="iva_credito",
		etiqueta="IVA crédito fiscal",
		campo="kf_cuenta_iva_credito",
		tipos_raiz=("Asset",),
		account_type="Tax",
		obligatorio=True,
	),
	PapelCuenta(
		clave="iva_debito_contribuyentes",
		etiqueta="IVA débito, ventas a contribuyentes",
		campo="kf_cuenta_iva_debito_contribuyentes",
		tipos_raiz=("Liability",),
		account_type="Tax",
		obligatorio=True,
	),
	PapelCuenta(
		clave="iva_debito_consumidor",
		etiqueta="IVA débito, ventas a consumidor final",
		campo="kf_cuenta_iva_debito_consumidor",
		tipos_raiz=("Liability",),
		account_type="Tax",
		obligatorio=True,
	),
	PapelCuenta(
		clave="redondeo",
		etiqueta="Redondeo",
		campo="round_off_account",
		tipos_raiz=("Expense", "Income"),
		account_type="Round Off",
		obligatorio=False,
	),
	PapelCuenta(
		clave="costo_venta",
		etiqueta="Costo de venta",
		campo="default_expense_account",
		tipos_raiz=("Expense",),
		account_type="Cost of Goods Sold",
		obligatorio=False,
	),
	PapelCuenta(
		clave="inventario",
		etiqueta="Inventario",
		campo="default_inventory_account",
		tipos_raiz=("Asset",),
		account_type="Stock",
		obligatorio=False,
	),
	PapelCuenta(
		clave="iva_por_pagar",
		etiqueta="IVA por pagar",
		campo="kf_cuenta_iva_por_pagar",
		tipos_raiz=("Liability",),
		account_type="Tax",
		obligatorio=False,
	),
	PapelCuenta(
		clave="remanente_iva",
		etiqueta="Remanente de IVA",
		campo="kf_cuenta_remanente_iva",
		tipos_raiz=("Asset",),
		account_type="Tax",
		obligatorio=False,
	),
	PapelCuenta(
		clave="iva_pendiente_aplicar",
		etiqueta="IVA pendiente por aplicar",
		campo="kf_cuenta_iva_pendiente_aplicar",
		tipos_raiz=("Asset",),
		account_type="Tax",
		obligatorio=False,
	),
	PapelCuenta(
		clave="iva_percibido",
		etiqueta="IVA percibido (1 %)",
		campo="kf_cuenta_iva_percibido",
		tipos_raiz=("Asset",),
		account_type="Tax",
		obligatorio=False,
	),
	PapelCuenta(
		clave="iva_retenido",
		etiqueta="IVA retenido a favor (1 %)",
		campo="kf_cuenta_iva_retenido",
		tipos_raiz=("Asset",),
		account_type="Tax",
		obligatorio=False,
	),
	PapelCuenta(
		clave="retencion_iva_por_pagar",
		etiqueta="Retención de IVA 1 % por pagar",
		campo="kf_cuenta_retencion_iva_por_pagar",
		tipos_raiz=("Liability",),
		account_type="Tax",
		obligatorio=False,
	),
	PapelCuenta(
		clave="iva_percibido_por_pagar",
		etiqueta="IVA percibido por pagar (1 %)",
		campo="kf_cuenta_iva_percibido_por_pagar",
		tipos_raiz=("Liability",),
		account_type="Tax",
		obligatorio=False,
	),
	PapelCuenta(
		clave="retencion_renta_por_pagar",
		etiqueta="Retención de renta por pagar",
		campo="kf_cuenta_retencion_renta_por_pagar",
		tipos_raiz=("Liability",),
		account_type="Tax",
		obligatorio=False,
	),
	PapelCuenta(
		clave="renta_retenida_a_favor",
		etiqueta="Renta retenida a favor",
		campo="kf_cuenta_renta_retenida_a_favor",
		tipos_raiz=("Asset",),
		account_type="Tax",
		obligatorio=False,
	),
	PapelCuenta(
		clave="tributos_especiales_por_pagar",
		etiqueta="Tributos especiales por pagar",
		campo="kf_cuenta_tributos_especiales_por_pagar",
		tipos_raiz=("Liability",),
		account_type="Tax",
		obligatorio=False,
	),
	PapelCuenta(
		clave="pago_a_cuenta",
		etiqueta="Pago a cuenta por pagar",
		campo="kf_cuenta_pago_a_cuenta",
		tipos_raiz=("Liability",),
		account_type="Tax",
		obligatorio=False,
	),
	PapelCuenta(
		clave="gastos_por_clasificar",
		etiqueta="Gastos por clasificar",
		campo="kf_cuenta_gastos_por_clasificar",
		tipos_raiz=("Expense",),
		account_type=None,
		obligatorio=False,
	),
)

PAPELES_POR_CLAVE: dict[str, PapelCuenta] = {p.clave: p for p in PAPELES_CUENTA}
PAPELES_POR_CAMPO: dict[str, PapelCuenta] = {p.campo: p for p in PAPELES_CUENTA}


def listar_papeles_cuentas_enlace() -> list[dict[str, Any]]:
	"""Devuelve la definición ordenada de todos los papeles contables desde ``PAPELES_CUENTA``."""
	return [
		{
			"clave": papel.clave,
			"etiqueta": papel.etiqueta,
			"campo": papel.campo,
			"obligatorio": papel.obligatorio,
			"tipos_raiz": list(papel.tipos_raiz),
			"account_type": papel.account_type,
		}
		for papel in PAPELES_CUENTA
	]


def _filtros_cuenta_json(tipos_raiz: tuple[str, ...]) -> str:
	filtros: list[list[Any]] = [
		["Account", "company", "=", "eval:doc.name"],
		["Account", "is_group", "=", 0],
	]
	if len(tipos_raiz) == 1:
		filtros.append(["Account", "root_type", "=", tipos_raiz[0]])
	else:
		filtros.append(["Account", "root_type", "in", list(tipos_raiz)])
	return json.dumps(filtros, ensure_ascii=False)


def _construir_campos_cuentas_enlace() -> list[dict[str, Any]]:
	campos: list[dict[str, Any]] = [
		{
			"fieldname": SECCION_CUENTAS_ENLACE,
			"label": "Cuentas SV (KontaFlow)",
			"fieldtype": "Section Break",
			"collapsible": 1,
			"insert_after": INSERT_AFTER_SECCION,
		}
	]
	anterior = SECCION_CUENTAS_ENLACE
	for papel in PAPELES_CUENTA:
		if not papel.es_campo_kf:
			continue
		campos.append(
			{
				"fieldname": papel.campo,
				"label": papel.etiqueta,
				"fieldtype": "Link",
				"options": "Account",
				"insert_after": anterior,
				"link_filters": _filtros_cuenta_json(papel.tipos_raiz),
			}
		)
		anterior = papel.campo
	return campos


CAMPOS_CUENTAS_ENLACE: dict[str, list[dict[str, Any]]] = {
	"Company": _construir_campos_cuentas_enlace(),
}


def instalar_cuentas_enlace_campos() -> None:
	"""Crea o actualiza los campos ``kf_*`` de cuentas de enlace en ``Company`` de forma idempotente."""
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	create_custom_fields(CAMPOS_CUENTAS_ENLACE, update=True)


def _texto(valor: Any) -> str:
	if valor is None:
		return ""
	return str(valor).strip()


def normalizar_nombre_cuenta(texto: Any) -> str:
	"""Normaliza un nombre de cuenta para búsqueda: mayúsculas, sin tildes, espacios colapsados y ``0`` entre letras a ``O``."""
	crudo = _texto(texto)
	if not crudo:
		return ""
	sin_tildes = "".join(ch for ch in unicodedata.normalize("NFD", crudo) if unicodedata.category(ch) != "Mn")
	mayus = sin_tildes.upper()
	corregido = _RE_CERO_ENTRE_LETRAS.sub(lambda m: "O" * len(m.group(0)), mayus)
	return _RE_ESPACIOS.sub(" ", corregido).strip()


def validar_cuentas_enlace(
	company: str,
	asignaciones: Mapping[str, Any],
	buscar_cuenta: Callable[[str], Mapping[str, Any] | None],
	claves_a_validar: Iterable[str] | None = None,
) -> list[str]:
	"""Valida las cuentas de enlace de una empresa sin depender de la base de datos.

	``asignaciones`` mapea ``papel.clave`` -> nombre de ``Account`` (o vacío/None si no se asigna).
	Si se indica ``claves_a_validar``, solo se validan individualmente esos papeles y los
	conflictos de cuenta repetida en los que participe alguno de ellos.
	Devuelve una lista de mensajes de error en español (vacía si todo es válido).
	"""
	errores: list[str] = []
	usadas: dict[str, list[PapelCuenta]] = {}
	claves_set = set(claves_a_validar) if claves_a_validar is not None else None

	for clave in asignaciones:
		if claves_set is not None and clave not in claves_set:
			continue
		if clave not in PAPELES_POR_CLAVE:
			errores.append(f"Papel de cuenta desconocido: «{clave}».")

	for papel in PAPELES_CUENTA:
		cuenta_nombre = _texto(asignaciones.get(papel.clave))
		if not cuenta_nombre:
			continue

		usadas.setdefault(cuenta_nombre, []).append(papel)

		if claves_set is not None and papel.clave not in claves_set:
			continue

		cuenta = buscar_cuenta(cuenta_nombre)
		if cuenta is None:
			errores.append(f"{papel.etiqueta}: la cuenta «{cuenta_nombre}» no existe.")
			continue

		empresa_cuenta = _texto(cuenta.get("company"))
		if empresa_cuenta != company:
			errores.append(
				f"{papel.etiqueta}: la cuenta «{cuenta_nombre}» pertenece a la empresa "
				f"«{empresa_cuenta or '(sin empresa)'}», no a «{company}»."
			)

		if int(bool(cuenta.get("is_group"))):
			errores.append(
				f"{papel.etiqueta}: la cuenta «{cuenta_nombre}» es de grupo; "
				"debe seleccionar una cuenta de detalle."
			)

		if int(bool(cuenta.get("disabled"))):
			errores.append(
				f"{papel.etiqueta}: la cuenta «{cuenta_nombre}» está deshabilitada; "
				"debe seleccionar una cuenta activa."
			)

		tipo_raiz = _texto(cuenta.get("root_type"))
		if tipo_raiz not in papel.tipos_raiz:
			esperados = " o ".join(papel.tipos_raiz)
			errores.append(
				f"{papel.etiqueta}: la cuenta «{cuenta_nombre}» tiene tipo raíz "
				f"«{tipo_raiz or '(vacío)'}», se esperaba {esperados}."
			)

		tipo_cuenta = _texto(cuenta.get("account_type"))
		if papel.account_type and tipo_cuenta and tipo_cuenta != papel.account_type:
			errores.append(
				f"{papel.etiqueta}: la cuenta «{cuenta_nombre}» ya tiene tipo de cuenta "
				f"«{tipo_cuenta}», incompatible con «{papel.account_type}»."
			)

	for cuenta_nombre, lista_papeles in usadas.items():
		if len(lista_papeles) <= 1:
			continue
		claves = {p.clave for p in lista_papeles}
		if claves in PAPELES_COMPARTIDOS_PERMITIDOS:
			continue
		if claves_set is not None and not (claves & claves_set):
			continue
		etiquetas = ", ".join(p.etiqueta for p in lista_papeles)
		errores.append(f"La cuenta «{cuenta_nombre}» no puede asignarse a más de un papel ({etiquetas}).")

	return errores


def extraer_asignaciones_doc(doc: Any) -> dict[str, str | None]:
	"""Lee las asignaciones actuales de un documento ``Company`` indexadas por ``papel.clave``."""
	return {papel.clave: (_texto(doc.get(papel.campo)) or None) for papel in PAPELES_CUENTA}


def papeles_obligatorios_faltantes(asignaciones: Mapping[str, Any]) -> list[str]:
	"""Devuelve las claves de los papeles obligatorios sin cuenta asignada."""
	return [
		papel.clave
		for papel in PAPELES_CUENTA
		if papel.obligatorio and not _texto(asignaciones.get(papel.clave))
	]


def _claves_cambiadas_doc(doc: Any) -> set[str]:
	"""Devuelve las claves de papeles cuyo campo en ``Company`` es nuevo o cambió."""
	es_nuevo = bool(doc.is_new())
	return {papel.clave for papel in PAPELES_CUENTA if es_nuevo or bool(doc.has_value_changed(papel.campo))}


def _validar_doc_con_buscador(
	doc: Any,
	buscar_cuenta: Callable[[str], Mapping[str, Any] | None],
) -> list[str]:
	"""Valida solo los papeles nuevos o modificados de un documento ``Company``."""
	asignaciones = extraer_asignaciones_doc(doc)
	if not any(asignaciones.values()):
		return []

	claves_a_validar = _claves_cambiadas_doc(doc)
	if not claves_a_validar:
		return []

	return validar_cuentas_enlace(doc.name, asignaciones, buscar_cuenta, claves_a_validar=claves_a_validar)


def validar_cuentas_enlace_doc(doc: Any, method: str | None = None) -> None:
	"""Hook ``validate`` de ``Company``."""
	import frappe

	def buscar_cuenta(nombre: str) -> dict[str, Any] | None:
		return frappe.db.get_value(
			"Account",
			nombre,
			_CAMPOS_CUENTA_VALIDACION,
			as_dict=True,
		)

	errores = _validar_doc_con_buscador(doc, buscar_cuenta)
	if errores:
		frappe.throw("\n".join(errores), exc=frappe.ValidationError)


def _asignar_account_type_si_falta(
	company: str,
	cuenta_nombre: str,
	account_type: str,
	*,
	buscar_cuenta: Callable[[str], Mapping[str, Any] | None] | None = None,
	cargar_cuenta: Callable[[str], Any] | None = None,
) -> bool:
	"""Asigna ``account_type`` a una cuenta usando la API de documentos solo si es válida y aún no tiene uno.

	Defensa en profundidad: solo modifica la cuenta si existe, pertenece a ``company``,
	es de detalle (``is_group = 0``) y todavía no tiene ``account_type``.
	"""
	if buscar_cuenta is None or cargar_cuenta is None:
		import frappe

		if buscar_cuenta is None:

			def buscar_cuenta(nombre: str) -> dict[str, Any] | None:
				return frappe.db.get_value(
					"Account",
					nombre,
					["name", "company", "is_group", "account_type"],
					as_dict=True,
				)

		if cargar_cuenta is None:

			def cargar_cuenta(nombre: str) -> Any:
				return frappe.get_doc("Account", nombre)

	datos = buscar_cuenta(cuenta_nombre)
	if not datos:
		return False
	if _texto(datos.get("company")) != company:
		return False
	if int(bool(datos.get("is_group"))):
		return False
	if _texto(datos.get("account_type")):
		return False

	cuenta_doc = cargar_cuenta(cuenta_nombre)
	if (
		_texto(getattr(cuenta_doc, "company", None)) != company
		or int(bool(getattr(cuenta_doc, "is_group", 0)))
		or _texto(getattr(cuenta_doc, "account_type", None))
	):
		return False

	cuenta_doc.account_type = account_type
	cuenta_doc.save()
	return True


def asignar_tipos_cuenta_doc(
	doc: Any,
	method: str | None = None,
	*,
	buscar_cuenta: Callable[[str], Mapping[str, Any] | None] | None = None,
	cargar_cuenta: Callable[[str], Any] | None = None,
) -> None:
	"""Hook ``on_update`` de ``Company``: asigna ``account_type`` faltante a cada cuenta enlazada."""
	procesadas: set[str] = set()
	for papel in PAPELES_CUENTA:
		if not papel.account_type:
			continue
		cuenta_nombre = _texto(doc.get(papel.campo))
		if not cuenta_nombre or cuenta_nombre in procesadas:
			continue
		procesadas.add(cuenta_nombre)
		_asignar_account_type_si_falta(
			doc.name,
			cuenta_nombre,
			papel.account_type,
			buscar_cuenta=buscar_cuenta,
			cargar_cuenta=cargar_cuenta,
		)


@dataclass(frozen=True)
class _NodoCuenta:
	identificador: str
	codigo: str
	nombre_normalizado: str
	tipo_raiz: str
	parent_account: str
	es_grupo: bool
	disabled: bool


@dataclass(frozen=True)
class _CuentaDetalle:
	identificador: str
	codigo: str
	nombre_normalizado: str
	tipo_raiz: str
	ancestros_normalizados: tuple[str, ...] = ()


def _contiene_alguno(texto: str, marcadores: Iterable[str]) -> bool:
	return any(marcador in texto for marcador in marcadores)


def _tiene_ancestro_con(
	cuenta: _CuentaDetalle,
	marcadores: Iterable[str],
	exclusiones: Iterable[str] = (),
) -> bool:
	exclusiones_lista = tuple(exclusiones)
	for ancestro in cuenta.ancestros_normalizados:
		if exclusiones_lista and _contiene_alguno(ancestro, exclusiones_lista):
			return False
		if _contiene_alguno(ancestro, marcadores):
			return True
	return False


def _tiene_iva_propio_o_madre(cuenta: _CuentaDetalle) -> bool:
	if _RE_PALABRA_IVA.search(cuenta.nombre_normalizado):
		return True
	if cuenta.ancestros_normalizados:
		return bool(_RE_PALABRA_IVA.search(cuenta.ancestros_normalizados[0]))
	return False


def _preparar_cuentas_detalle(cuentas: Iterable[Mapping[str, Any]]) -> list[_CuentaDetalle]:
	nodos: list[_NodoCuenta] = []
	for fila in cuentas:
		codigo = _texto(fila.get("account_number") if "account_number" in fila else fila.get("codigo"))
		nombre_crudo = _texto(fila.get("account_name") if "account_name" in fila else fila.get("nombre"))
		tipo_raiz = _texto(fila.get("root_type") if "root_type" in fila else fila.get("tipo_raiz"))
		parent_account = _texto(fila.get("parent_account") if "parent_account" in fila else fila.get("madre"))
		identificador = _texto(fila.get("name")) or (
			f"{codigo} - {nombre_crudo}" if codigo and nombre_crudo else codigo or nombre_crudo
		)
		if not identificador:
			continue
		nodos.append(
			_NodoCuenta(
				identificador=identificador,
				codigo=codigo,
				nombre_normalizado=normalizar_nombre_cuenta(nombre_crudo),
				tipo_raiz=tipo_raiz,
				parent_account=parent_account,
				es_grupo=bool(int(bool(fila.get("is_group") or fila.get("es_grupo")))),
				disabled=bool(int(bool(fila.get("disabled")))),
			)
		)

	nodos_por_id: dict[str, _NodoCuenta] = {n.identificador: n for n in nodos if not n.disabled}
	grupos_por_codigo: dict[str, _NodoCuenta] = {
		n.codigo: n for n in nodos if n.es_grupo and n.codigo and not n.disabled
	}
	codigos_grupos: set[str] = set(grupos_por_codigo)

	def _obtener_ancestros(nodo: _NodoCuenta) -> tuple[str, ...]:
		ancestros: list[str] = []
		visitados: set[str] = {nodo.identificador}
		actual = nodo
		while True:
			padre: _NodoCuenta | None = None
			if actual.parent_account:
				padre = nodos_por_id.get(actual.parent_account) or grupos_por_codigo.get(
					actual.parent_account
				)
			elif actual.codigo and codigos_grupos:
				codigo_madre = buscar_madre(actual.codigo, codigos_grupos)
				if codigo_madre is not None:
					padre = grupos_por_codigo[codigo_madre]
			if padre is None or padre.identificador in visitados:
				break
			visitados.add(padre.identificador)
			if padre.nombre_normalizado:
				ancestros.append(padre.nombre_normalizado)
			actual = padre
		return tuple(ancestros)

	resultado: list[_CuentaDetalle] = []
	for nodo in nodos:
		if nodo.es_grupo or nodo.disabled:
			continue
		resultado.append(
			_CuentaDetalle(
				identificador=nodo.identificador,
				codigo=nodo.codigo,
				nombre_normalizado=nodo.nombre_normalizado,
				tipo_raiz=nodo.tipo_raiz,
				ancestros_normalizados=_obtener_ancestros(nodo),
			)
		)
	return resultado


def _empaquetar_propuesta(
	papel: PapelCuenta, candidatos: list[_CuentaDetalle], motivo_regla: str
) -> dict[str, Any]:
	nombres = [c.identificador for c in candidatos]
	if len(nombres) == 1:
		return {
			"campo": papel.campo,
			"etiqueta": papel.etiqueta,
			"obligatorio": papel.obligatorio,
			"propuesta": nombres[0],
			"candidatos": nombres,
			"motivo": motivo_regla,
		}
	if len(nombres) > 1:
		return {
			"campo": papel.campo,
			"etiqueta": papel.etiqueta,
			"obligatorio": papel.obligatorio,
			"propuesta": None,
			"candidatos": nombres,
			"motivo": f"Hay {len(nombres)} candidatos ({motivo_regla}); seleccione uno manualmente.",
		}
	return {
		"campo": papel.campo,
		"etiqueta": papel.etiqueta,
		"obligatorio": papel.obligatorio,
		"propuesta": None,
		"candidatos": [],
		"motivo": "Sin candidatos en el catálogo.",
	}


def proponer_cuentas_enlace(cuentas: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
	"""Propone cuentas de enlace a partir de las cuentas del catálogo de la empresa.

	Recibe cuentas de detalle y de grupo (para resolver ancestros); los grupos nunca se proponen.
	Función pura (sin base de datos). Nunca adivina cuando hay más de un candidato:
	devuelve ``propuesta = None`` y la lista completa de candidatos.
	"""
	detalle = _preparar_cuentas_detalle(cuentas)

	def por_raiz(raiz: str) -> list[_CuentaDetalle]:
		return [c for c in detalle if c.tipo_raiz == raiz]

	activos = por_raiz("Asset")
	pasivos = por_raiz("Liability")
	gastos = por_raiz("Expense")
	ingresos = por_raiz("Income")

	propuestas: dict[str, dict[str, Any]] = {}

	# 1. IVA crédito fiscal: código 110600 primero; si no, hojas en Asset cuyo nombre propio
	# contenga «CREDITO FISCAL» o «IVA CREDITO» y ninguna exclusión (sin ruta por ancestro).
	activos_iva_credito = [
		c for c in activos if not _contiene_alguno(c.nombre_normalizado, _EXCLUSIONES_IVA_CREDITO)
	]
	iva_cred_codigo = [c for c in activos_iva_credito if c.codigo == CODIGO_IVA_CREDITO_FISCAL]
	if iva_cred_codigo:
		propuestas["iva_credito"] = _empaquetar_propuesta(
			PAPELES_POR_CLAVE["iva_credito"], iva_cred_codigo, f"Código {CODIGO_IVA_CREDITO_FISCAL}"
		)
	else:
		iva_cred_propio = [
			c for c in activos_iva_credito if _contiene_alguno(c.nombre_normalizado, _MARCADORES_IVA_CREDITO)
		]
		propuestas["iva_credito"] = _empaquetar_propuesta(
			PAPELES_POR_CLAVE["iva_credito"],
			iva_cred_propio,
			"Nombre con «CREDITO FISCAL» o «IVA CREDITO» (Asset)",
		)

	# 2. IVA débito: «DEBITO FISCAL» o «IVA DEBITO» (propio o ancestro sin exclusiones intermedias)
	# en Liability. Nunca «IVA POR PAGAR», «REMANENTE», «PENDIENTE», «RETEN*», «PERCIB*» ni «PERCEPCION».
	pasivos_iva_debito = [
		c for c in pasivos if not _contiene_alguno(c.nombre_normalizado, _EXCLUSIONES_IVA_DEBITO)
	]
	iva_deb_contrib = [
		c
		for c in pasivos_iva_debito
		if "CONTRIBUYENTE" in c.nombre_normalizado
		and (
			_contiene_alguno(c.nombre_normalizado, _MARCADORES_IVA_DEBITO)
			or _tiene_ancestro_con(c, _MARCADORES_IVA_DEBITO, _EXCLUSIONES_IVA_DEBITO)
		)
	]
	iva_deb_cons = [
		c
		for c in pasivos_iva_debito
		if "CONSUMIDOR" in c.nombre_normalizado
		and (
			_contiene_alguno(c.nombre_normalizado, _MARCADORES_IVA_DEBITO)
			or _tiene_ancestro_con(c, _MARCADORES_IVA_DEBITO, _EXCLUSIONES_IVA_DEBITO)
		)
	]
	iva_deb_generico = [
		c
		for c in pasivos_iva_debito
		if _contiene_alguno(c.nombre_normalizado, _MARCADORES_IVA_DEBITO)
		and "CONSUMIDOR" not in c.nombre_normalizado
		and "CONTRIBUYENTE" not in c.nombre_normalizado
	]

	if iva_deb_contrib:
		propuestas["iva_debito_contribuyentes"] = _empaquetar_propuesta(
			PAPELES_POR_CLAVE["iva_debito_contribuyentes"],
			iva_deb_contrib,
			"IVA débito (propio o ancestro) y «CONTRIBUYENTE» (Liability)",
		)
	else:
		propuestas["iva_debito_contribuyentes"] = _empaquetar_propuesta(
			PAPELES_POR_CLAVE["iva_debito_contribuyentes"],
			iva_deb_generico,
			"Nombre con «DEBITO FISCAL» o «IVA DEBITO» sin especificar (Liability)",
		)

	if iva_deb_cons:
		propuestas["iva_debito_consumidor"] = _empaquetar_propuesta(
			PAPELES_POR_CLAVE["iva_debito_consumidor"],
			iva_deb_cons,
			"IVA débito (propio o ancestro) y «CONSUMIDOR» (Liability)",
		)
	else:
		propuestas["iva_debito_consumidor"] = _empaquetar_propuesta(
			PAPELES_POR_CLAVE["iva_debito_consumidor"],
			iva_deb_generico,
			"Nombre con «DEBITO FISCAL» o «IVA DEBITO» sin especificar (Liability)",
		)

	# 2b. Cuentas de cierre y diferido de IVA (papeles opcionales).
	propuestas["iva_por_pagar"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["iva_por_pagar"],
		[
			c
			for c in pasivos
			if "IVA POR PAGAR" in c.nombre_normalizado
			and not _contiene_alguno(c.nombre_normalizado, _EXCLUSIONES_RETENCION_PERCEPCION)
		],
		"Nombre con «IVA POR PAGAR» (Liability)",
	)

	propuestas["remanente_iva"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["remanente_iva"],
		[c for c in activos if "REMANENTE" in c.nombre_normalizado and _tiene_iva_propio_o_madre(c)],
		"Nombre con «REMANENTE» e «IVA» (Asset)",
	)

	propuestas["iva_pendiente_aplicar"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["iva_pendiente_aplicar"],
		[
			c
			for c in activos
			if ("PENDIENTE" in c.nombre_normalizado or "POR APLICAR" in c.nombre_normalizado)
			and _tiene_iva_propio_o_madre(c)
		],
		"Nombre con «IVA» y «PENDIENTE» o «POR APLICAR» (Asset)",
	)

	# 2c. Papeles de percepción y retención de IVA 1 % (opcionales).
	propuestas["iva_percibido"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["iva_percibido"],
		[
			c
			for c in activos
			if _contiene_alguno(c.nombre_normalizado, _MARCADORES_PERCEPCION)
			and _tiene_iva_propio_o_madre(c)
			and not _contiene_alguno(c.nombre_normalizado, _EXCLUSIONES_IVA_PERCIBIDO)
		],
		"Nombre con «PERCIBIDO», «PERCIBIDA» o «PERCEPCION» e «IVA» (Asset)",
	)

	propuestas["iva_retenido"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["iva_retenido"],
		[
			c
			for c in activos
			if _contiene_alguno(c.nombre_normalizado, _MARCADORES_RETENCION)
			and _tiene_iva_propio_o_madre(c)
			and not _contiene_alguno(c.nombre_normalizado, _EXCLUSIONES_IVA_RETENIDO)
		],
		"Nombre con «RETENIDO», «RETENIDA» o «RETENCION» e «IVA» (Asset)",
	)

	propuestas["retencion_iva_por_pagar"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["retencion_iva_por_pagar"],
		[
			c
			for c in pasivos
			if _contiene_alguno(c.nombre_normalizado, _MARCADORES_RETENCION)
			and _tiene_iva_propio_o_madre(c)
			and not _contiene_alguno(c.nombre_normalizado, _EXCLUSIONES_RETENCION_IVA_POR_PAGAR)
		],
		"Nombre con «RETENCION», «RETENIDO» o «RETENIDA» e «IVA» (Liability)",
	)

	propuestas["iva_percibido_por_pagar"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["iva_percibido_por_pagar"],
		[
			c
			for c in pasivos
			if _contiene_alguno(c.nombre_normalizado, _MARCADORES_PERCEPCION)
			and _tiene_iva_propio_o_madre(c)
			and not _contiene_alguno(c.nombre_normalizado, _EXCLUSIONES_IVA_PERCIBIDO_POR_PAGAR)
		],
		"Nombre con «PERCIBIDO», «PERCIBIDA» o «PERCEPCION» e «IVA» (Liability)",
	)

	# 3. Proveedores
	propuestas["proveedores"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["proveedores"],
		[c for c in pasivos if "PROVEEDORES" in c.nombre_normalizado],
		"Nombre con «PROVEEDORES» (Liability)",
	)

	# 4. Clientes
	propuestas["clientes"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["clientes"],
		[c for c in activos if "CLIENTES" in c.nombre_normalizado],
		"Nombre con «CLIENTES» (Asset)",
	)

	# 5. Caja chica
	propuestas["caja_chica"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["caja_chica"],
		[c for c in activos if "CAJA CHICA" in c.nombre_normalizado],
		"Nombre con «CAJA CHICA» (Asset)",
	)

	# 6. Banco
	propuestas["banco"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["banco"],
		[
			c
			for c in activos
			if any(p in c.nombre_normalizado for p in ("BANCO", "CUENTA CORRIENTE", "AHORRO"))
		],
		"Nombre con «BANCO», «CUENTA CORRIENTE» o «AHORRO» (Asset)",
	)

	# 7. Ventas
	propuestas["ventas"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["ventas"],
		[c for c in ingresos if "VENTA" in c.nombre_normalizado],
		"Nombre con «VENTA» (Income)",
	)

	# 8. Retención de renta por pagar y renta retenida a favor
	propuestas["retencion_renta_por_pagar"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["retencion_renta_por_pagar"],
		[c for c in pasivos if "RETENCION" in c.nombre_normalizado and "RENTA" in c.nombre_normalizado],
		"Nombre con «RETENCION» y «RENTA» (Liability)",
	)

	propuestas["renta_retenida_a_favor"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["renta_retenida_a_favor"],
		[
			c
			for c in activos
			if "RENTA" in c.nombre_normalizado
			and _contiene_alguno(c.nombre_normalizado, _MARCADORES_RETENCION)
		],
		"Nombre con «RENTA» y «RETENIDA», «RETENIDO» o «RETENCION» (Asset)",
	)

	# 8b. Tributos especiales por pagar
	propuestas["tributos_especiales_por_pagar"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["tributos_especiales_por_pagar"],
		[
			c
			for c in pasivos
			if _contiene_alguno(c.nombre_normalizado, _MARCADORES_TRIBUTOS_ESPECIALES)
			and not _RE_PALABRA_IVA.search(c.nombre_normalizado)
			and not _contiene_alguno(c.nombre_normalizado, _EXCLUSIONES_RETENCION_PERCEPCION)
		],
		"Nombre con «FOVIAL», «COTRANS», «CONTRIBUCION ESPECIAL», «TRIBUTOS ESPECIALES» o «IMPUESTOS ESPECIFICOS» (Liability)",
	)

	# 9. Pago a cuenta
	propuestas["pago_a_cuenta"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["pago_a_cuenta"],
		[c for c in pasivos if "PAGO A CUENTA" in c.nombre_normalizado],
		"Nombre con «PAGO A CUENTA» (Liability)",
	)

	# 10. Gastos por clasificar
	propuestas["gastos_por_clasificar"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["gastos_por_clasificar"],
		[c for c in gastos if "POR CLASIFICAR" in c.nombre_normalizado],
		"Nombre con «POR CLASIFICAR» (Expense)",
	)

	# 11. Costo de venta
	propuestas["costo_venta"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["costo_venta"],
		[c for c in gastos if "COSTO DE VENTA" in c.nombre_normalizado],
		"Nombre con «COSTO DE VENTA» (Expense)",
	)

	# 12. Inventario
	propuestas["inventario"] = _empaquetar_propuesta(
		PAPELES_POR_CLAVE["inventario"],
		[c for c in activos if "INVENTARIO" in c.nombre_normalizado],
		"Nombre con «INVENTARIO» (Asset)",
	)

	# Papeles sin regla automática (actualmente «redondeo»); se devuelven vacíos en el orden de PAPELES_CUENTA.
	return {
		papel.clave: propuestas.get(papel.clave, _empaquetar_propuesta(papel, [], ""))
		for papel in PAPELES_CUENTA
	}


def _verificar_acceso_empresa(company: str) -> None:
	import frappe
	from frappe import _

	frappe.only_for(ROLES_PERMITIDOS)
	if not company or not isinstance(company, str):
		frappe.throw(_("Indique la empresa."))
	if not frappe.db.exists("Company", company):
		frappe.throw(_("La empresa «{0}» no existe.").format(company), frappe.DoesNotExistError)
	frappe.has_permission("Company", "write", company, throw=True)


def _normalizar_parametro_cuentas(cuentas: Mapping[str, Any] | str) -> Mapping[str, Any]:
	import frappe
	from frappe import _

	if isinstance(cuentas, str):
		texto = cuentas.strip()
		if not texto:
			frappe.throw(_("El parámetro cuentas no puede estar vacío."))
		try:
			cuentas = frappe.parse_json(texto)
		except Exception:
			frappe.throw(_("El parámetro cuentas no es un JSON válido."))
	if not isinstance(cuentas, Mapping):
		frappe.throw(_("El parámetro cuentas debe ser un diccionario (objeto JSON)."))
	return cuentas


def obtener_propuesta_cuentas_enlace(company: str) -> dict[str, Any]:
	"""Servicio de solo lectura: devuelve propuesta, asignaciones actuales y obligatorios faltantes."""
	import frappe

	_verificar_acceso_empresa(company)

	cuentas_db = frappe.get_all(
		"Account",
		filters={"company": company, "disabled": 0},
		fields=[
			"name",
			"account_number",
			"account_name",
			"parent_account",
			"root_type",
			"is_group",
			"disabled",
		],
		limit_page_length=0,
	)
	propuesta = proponer_cuentas_enlace(cuentas_db)

	company_doc = frappe.get_doc("Company", company)
	actuales = extraer_asignaciones_doc(company_doc)
	faltantes = papeles_obligatorios_faltantes(actuales)

	return {
		"company": company,
		"propuesta": propuesta,
		"actuales": actuales,
		"obligatorios_faltantes": faltantes,
		"completo": len(faltantes) == 0,
	}


def aplicar_cuentas_enlace_empresa(
	company: str,
	cuentas: Mapping[str, Any] | str,
	confirmar: int | bool = 0,
) -> dict[str, Any]:
	"""Valida (``confirmar=0``) o aplica (``confirmar=1``) las cuentas de enlace en ``Company``.

	Con ``confirmar=1`` asigna primero el ``account_type`` faltante a cada cuenta (porque ERPNext
	exige ``Payable``, ``Receivable``, ``Bank``, ``Cash`` y ``Stock`` antes de guardar ``Company``)
	y luego guarda ``Company`` dentro de un savepoint atómico.
	"""
	import frappe
	from frappe.utils import cint

	_verificar_acceso_empresa(company)
	mapa_entrada = _normalizar_parametro_cuentas(cuentas)

	company_doc = frappe.get_doc("Company", company)
	asignaciones_finales: dict[str, Any] = extraer_asignaciones_doc(company_doc)
	for clave, valor in mapa_entrada.items():
		asignaciones_finales[str(clave)] = _texto(valor) or None

	def buscar_cuenta(nombre: str) -> dict[str, Any] | None:
		return frappe.db.get_value(
			"Account",
			nombre,
			_CAMPOS_CUENTA_VALIDACION,
			as_dict=True,
		)

	errores = validar_cuentas_enlace(company, asignaciones_finales, buscar_cuenta)
	asignaciones_conocidas = {p.clave: asignaciones_finales.get(p.clave) for p in PAPELES_CUENTA}
	faltantes = papeles_obligatorios_faltantes(asignaciones_conocidas)

	if not cint(confirmar):
		return {
			"aplicado": False,
			"company": company,
			"valido": len(errores) == 0,
			"errores": errores,
			"asignaciones": asignaciones_conocidas,
			"obligatorios_faltantes": faltantes,
			"completo": len(faltantes) == 0,
		}

	if errores:
		frappe.throw("\n".join(errores), exc=frappe.ValidationError)

	savepoint = "kf_aplicar_cuentas_enlace"
	frappe.db.savepoint(savepoint)
	try:
		procesadas: set[str] = set()
		for papel in PAPELES_CUENTA:
			cuenta_nombre = asignaciones_conocidas[papel.clave]
			if cuenta_nombre and papel.account_type and cuenta_nombre not in procesadas:
				procesadas.add(cuenta_nombre)
				_asignar_account_type_si_falta(company, cuenta_nombre, papel.account_type)

		for papel in PAPELES_CUENTA:
			company_doc.set(papel.campo, asignaciones_conocidas[papel.clave])
		company_doc.save()
	except Exception:
		frappe.db.rollback(save_point=savepoint)
		raise
	else:
		frappe.db.release_savepoint(savepoint)

	return {
		"aplicado": True,
		"company": company,
		"valido": True,
		"errores": [],
		"asignaciones": asignaciones_conocidas,
		"obligatorios_faltantes": faltantes,
		"completo": len(faltantes) == 0,
	}
