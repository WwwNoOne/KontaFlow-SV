"""Reglas puras (sin Frappe ni base de datos) para clasificación de compras F-07 (columnas Q, R, S y T)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kontaflow_sv.bandeja.reglas import (
	ESTADO_DESCARTADO,
	ErrorTransicionDTE,
	validar_periodo_editable,
)
from kontaflow_sv.util_traduccion import _

CODIGO_NO_DEDUCIBLE = "9"
OPCION_NO_DEDUCIBLE = "9 - No deducible o institución pública"

OPCIONES_TIPO_OPERACION: tuple[str, ...] = (
	"",
	"1 - Gravada",
	"2 - No gravada o exenta",
	"3 - Excluido o no constituye renta",
	"4 - Mixta",
	OPCION_NO_DEDUCIBLE,
)

OPCIONES_CLASIFICACION: tuple[str, ...] = (
	"",
	"1 - Costo",
	"2 - Gasto",
	OPCION_NO_DEDUCIBLE,
)

OPCIONES_SECTOR: tuple[str, ...] = (
	"",
	"1 - Industria",
	"2 - Comercio",
	"3 - Agropecuaria",
	"4 - Servicios, profesiones, artes y oficios",
	OPCION_NO_DEDUCIBLE,
)

OPCIONES_TIPO_COSTO_GASTO: tuple[str, ...] = (
	"",
	"1 - Gastos de venta sin donación",
	"2 - Gastos de administración sin donación",
	"3 - Gastos financieros sin donación",
	"4 - Costo artículos producidos/comprados importaciones/internaciones",
	"5 - Costo artículos producidos/comprados interno",
	"6 - Costos indirectos de fabricación",
	"7 - Mano de obra",
	OPCION_NO_DEDUCIBLE,
)

_VALIDAS_Q: frozenset[str] = frozenset(OPCIONES_TIPO_OPERACION[1:])
_VALIDAS_R: frozenset[str] = frozenset(OPCIONES_CLASIFICACION[1:])
_VALIDAS_S: frozenset[str] = frozenset(OPCIONES_SECTOR[1:])
_VALIDAS_T: frozenset[str] = frozenset(OPCIONES_TIPO_COSTO_GASTO[1:])

_CODIGOS_T_GASTO: frozenset[str] = frozenset({"1", "2", "3"})
_CODIGOS_T_COSTO_BASE: frozenset[str] = frozenset({"4", "5"})
_CODIGOS_T_COSTO_INDUSTRIA: frozenset[str] = frozenset({"4", "5", "6", "7"})

ORIGEN_SIN_CLASIFICAR = "Sin clasificar"
ORIGEN_PROVEEDOR = "Proveedor"
ORIGEN_EMPRESA = "Empresa"
ORIGEN_MANUAL = "Manual"

OPCIONES_ORIGEN: tuple[str, ...] = (
	ORIGEN_SIN_CLASIFICAR,
	ORIGEN_PROVEEDOR,
	ORIGEN_EMPRESA,
	ORIGEN_MANUAL,
)

MENSAJE_CLASIFICACION_PARCIAL = (
	"Complete las cuatro columnas de la clasificación "
	"(tipo de operación, clasificación, sector y tipo de costo o gasto) "
	"o deje las cuatro vacías."
)
MENSAJE_CODIGO_9_CONJUNTO = "El código 9 se usa en las cuatro columnas a la vez."
MENSAJE_CLASIFICACION_VACIA_ACCION = "Indique la clasificación completa."
MENSAJE_SIN_CLASIFICAR_APROBAR = (
	"Clasifique la compra para los anexos "
	"(tipo de operación, clasificación, sector y tipo de costo o gasto) "
	"antes de aprobarla."
)
MENSAJE_SIN_CLASIFICAR_CONTABILIZAR = (
	"Clasifique la compra para los anexos "
	"(tipo de operación, clasificación, sector y tipo de costo o gasto) "
	"antes de contabilizarla."
)
MENSAJE_LOTE_SIN_CLASIFICAR = "Sin clasificar para los anexos; clasifíquelo antes de aprobarlo."


def mensaje_lote_sin_clasificar() -> str:
	"""Devuelve el motivo traducible para DTE sin clasificar en aprobación por lote."""
	return _("Sin clasificar para los anexos; clasifíquelo antes de aprobarlo.")


MENSAJE_CLASIFICAR_DESCARTADO = "No puede clasificar un DTE descartado; restáurelo primero."
MENSAJE_CLASIFICACION_MANUAL_NO_SUSTITUYE = "Tiene una clasificación manual; no se sustituye."
MENSAJE_SIN_CLASIFICACION_POR_DEFECTO = (
	"Ni el proveedor ni la empresa tienen clasificación por defecto; "
	"asígnela en la empresa o clasifique el DTE."
)

RESULTADO_CLASIFICADO = "clasificado"
RESULTADO_SIN_CAMBIOS = "sin_cambios"

SECCION_CLASIFICACION_EMPRESA = "kf_seccion_clasificacion_anexos"
CAMPOS_EMPRESA_CLASIFICACION: tuple[str, str, str, str] = (
	"kf_clasif_tipo_operacion",
	"kf_clasif_clasificacion",
	"kf_clasif_sector",
	"kf_clasif_tipo_costo_gasto",
)

CAMPOS_CLASIFICACION_EMPRESA: dict[str, list[dict[str, Any]]] = {
	"Company": [
		{
			"fieldname": SECCION_CLASIFICACION_EMPRESA,
			"label": "Clasificación por defecto para los anexos (KontaFlow)",
			"fieldtype": "Section Break",
			"collapsible": 1,
			"insert_after": "kf_cuenta_gastos_por_clasificar",
		},
		{
			"fieldname": "kf_clasif_tipo_operacion",
			"label": "Tipo de operación (Q)",
			"fieldtype": "Select",
			"options": "\n".join(OPCIONES_TIPO_OPERACION),
			"insert_after": SECCION_CLASIFICACION_EMPRESA,
		},
		{
			"fieldname": "kf_clasif_clasificacion",
			"label": "Clasificación (R)",
			"fieldtype": "Select",
			"options": "\n".join(OPCIONES_CLASIFICACION),
			"insert_after": "kf_clasif_tipo_operacion",
		},
		{
			"fieldname": "kf_clasif_sector",
			"label": "Sector (S)",
			"fieldtype": "Select",
			"options": "\n".join(OPCIONES_SECTOR),
			"insert_after": "kf_clasif_clasificacion",
		},
		{
			"fieldname": "kf_clasif_tipo_costo_gasto",
			"label": "Tipo de costo o gasto (T)",
			"fieldtype": "Select",
			"options": "\n".join(OPCIONES_TIPO_COSTO_GASTO),
			"insert_after": "kf_clasif_sector",
		},
	],
}


def _texto(valor: Any) -> str:
	if valor is None or not isinstance(valor, str):
		return ""
	return valor.strip()


def codigo_clasificacion(valor: Any) -> str | None:
	"""Extrae el dígito inicial de una opción de clasificación («1 - Gravada» → «1»; vacío → ``None``)."""
	limpio = _texto(valor)
	if not limpio:
		return None
	cabeza = limpio.split(" - ", 1)[0].strip()
	if cabeza.isdigit():
		return cabeza
	return None


def validar_clasificacion(q: Any, r: Any, s: Any, t: Any) -> list[str]:
	"""Valida las cuatro columnas de clasificación F-07 y devuelve los problemas en español («usted»)."""
	vq, vr, vs, vt = _texto(q), _texto(r), _texto(s), _texto(t)
	valores = (vq, vr, vs, vt)

	if not any(valores):
		return []

	if not all(valores):
		return [MENSAJE_CLASIFICACION_PARCIAL]

	errores: list[str] = []
	for etiqueta, valor, validas in (
		("tipo de operación", vq, _VALIDAS_Q),
		("clasificación", vr, _VALIDAS_R),
		("sector", vs, _VALIDAS_S),
		("tipo de costo o gasto", vt, _VALIDAS_T),
	):
		if valor not in validas:
			errores.append(f"Seleccione una opción válida para {etiqueta}; se indicó «{valor}».")
	if errores:
		return errores

	cq = codigo_clasificacion(vq)
	cr = codigo_clasificacion(vr)
	cs = codigo_clasificacion(vs)
	ct = codigo_clasificacion(vt)
	codigos = (cq, cr, cs, ct)

	if CODIGO_NO_DEDUCIBLE in codigos:
		if any(c != CODIGO_NO_DEDUCIBLE for c in codigos):
			return [MENSAJE_CODIGO_9_CONJUNTO]
		return []

	if cr == "1":
		permitidos = _CODIGOS_T_COSTO_INDUSTRIA if cs == "1" else _CODIGOS_T_COSTO_BASE
		if ct not in permitidos:
			if cs != "1" and ct in ("6", "7"):
				return [
					f"Con la clasificación «1 - Costo» y el sector «{vs}», "
					"el tipo de costo o gasto debe ser 4 o 5 (6 y 7 solo aplican al sector «1 - Industria»); "
					f"se indicó «{vt}»."
				]
			return [
				"Con la clasificación «1 - Costo», el tipo de costo o gasto debe ser 4 o 5 "
				f"(o 6 o 7 en el sector Industria); se indicó «{vt}»."
			]
	elif cr == "2":
		if ct not in _CODIGOS_T_GASTO:
			return [
				f"Con la clasificación «2 - Gasto», el tipo de costo o gasto debe ser 1, 2 o 3; se indicó «{vt}»."
			]

	return []


def clasificacion_completa(q: Any, r: Any, s: Any, t: Any) -> bool:
	"""``True`` si las cuatro columnas están llenas y cumplen todas las reglas de combinación."""
	valores = (_texto(q), _texto(r), _texto(s), _texto(t))
	if not all(valores):
		return False
	return not validar_clasificacion(*valores)


def esta_clasificada(origen: Any, q: Any, r: Any, s: Any, t: Any) -> bool:
	"""``True`` si el DTE tiene origen distinto de «Sin clasificar» y las cuatro columnas válidas."""
	if _texto(origen) in ("", ORIGEN_SIN_CLASIFICAR):
		return False
	return clasificacion_completa(q, r, s, t)


def _extraer_tupla_proveedor(fila: Mapping[str, Any] | None) -> tuple[str, str, str, str]:
	if not fila:
		return ("", "", "", "")
	return (
		_texto(fila.get("tipo_operacion")),
		_texto(fila.get("clasificacion")),
		_texto(fila.get("sector")),
		_texto(fila.get("tipo_costo_gasto")),
	)


def _extraer_tupla_empresa(empresa: Mapping[str, Any] | None) -> tuple[str, str, str, str]:
	if not empresa:
		return ("", "", "", "")
	if any(k in empresa for k in CAMPOS_EMPRESA_CLASIFICACION):
		return (
			_texto(empresa.get("kf_clasif_tipo_operacion")),
			_texto(empresa.get("kf_clasif_clasificacion")),
			_texto(empresa.get("kf_clasif_sector")),
			_texto(empresa.get("kf_clasif_tipo_costo_gasto")),
		)
	return _extraer_tupla_proveedor(empresa)


def _empaquetar_valores(q: str | None, r: str | None, s: str | None, t: str | None) -> dict[str, str | None]:
	return {
		"tipo_operacion": q or None,
		"clasificacion": r or None,
		"sector": s or None,
		"tipo_costo_gasto": t or None,
	}


def resolver_clasificacion(
	fila_proveedor: Mapping[str, Any] | None,
	empresa: Mapping[str, Any] | None,
) -> tuple[dict[str, str | None], str]:
	"""Propone la clasificación de una compra: proveedor completo → empresa completa → «Sin clasificar».

	Nunca mezcla columnas de orígenes distintos.
	"""
	tupla_prov = _extraer_tupla_proveedor(fila_proveedor)
	if clasificacion_completa(*tupla_prov):
		return _empaquetar_valores(*tupla_prov), ORIGEN_PROVEEDOR

	tupla_emp = _extraer_tupla_empresa(empresa)
	if clasificacion_completa(*tupla_emp):
		return _empaquetar_valores(*tupla_emp), ORIGEN_EMPRESA

	return _empaquetar_valores(None, None, None, None), ORIGEN_SIN_CLASIFICAR


def resumen_codigos_clasificacion(q: Any, r: Any, s: Any, t: Any) -> str:
	"""Devuelve los cuatro códigos con la forma «1-2-2-2», o cadena vacía si falta alguno."""
	codigos = [codigo_clasificacion(v) for v in (q, r, s, t)]
	if any(c is None for c in codigos):
		return ""
	return "-".join(c for c in codigos if c is not None)


def motivo_no_clasificable(
	estado: str,
	periodo: str | None = None,
	estado_periodo: str | None = None,
	titulo_periodo: str | None = None,
) -> str | None:
	"""Indica por qué un DTE no puede clasificarse, o ``None`` si es clasificable.

	Orden de comprobaciones (igual que ``clasificar_dte_compra``):
	1. Período editable (mensaje de ``validar_periodo_editable``).
	2. Estado «Descartado».
	"""
	if periodo and estado_periodo:
		try:
			validar_periodo_editable(periodo, estado_periodo, titulo_periodo)
		except ErrorTransicionDTE as exc:
			return str(exc)

	if _texto(estado) == ESTADO_DESCARTADO:
		return MENSAJE_CLASIFICAR_DESCARTADO

	return None


def formatear_motivo_clasificacion(
	nuevos: tuple[Any, Any, Any, Any],
	anteriores: tuple[Any, Any, Any, Any],
	origen_anterior: Any,
	origen_nuevo: Any = None,
) -> str:
	"""Construye el motivo de la bitácora con los códigos Q-R-S-T, el origen nuevo opcional y el estado anterior."""
	codigos_nuevos = [codigo_clasificacion(v) or "?" for v in nuevos]
	resumen_nuevo = "-".join(codigos_nuevos)

	origen_nuevo_limpio = _texto(origen_nuevo)
	if origen_nuevo_limpio == ORIGEN_EMPRESA:
		sufijo_origen = " por defecto de la empresa"
	elif origen_nuevo_limpio == ORIGEN_PROVEEDOR:
		sufijo_origen = " por defecto del proveedor"
	else:
		sufijo_origen = ""

	origen_limpio = _texto(origen_anterior) or ORIGEN_SIN_CLASIFICAR
	codigos_anteriores = [codigo_clasificacion(v) for v in anteriores]
	if origen_limpio == ORIGEN_SIN_CLASIFICAR or any(c is None for c in codigos_anteriores):
		return f"Q-R-S-T: {resumen_nuevo}{sufijo_origen} (antes: sin clasificar)"

	resumen_anterior = "-".join(c for c in codigos_anteriores if c is not None)
	return f"Q-R-S-T: {resumen_nuevo}{sufijo_origen} (antes: {resumen_anterior}, origen {origen_limpio})"
