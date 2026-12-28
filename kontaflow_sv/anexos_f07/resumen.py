"""Cálculo puro del resumen del F-07, arrastre entre meses y consulta por período (KF-14.1 y KF-14.3)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

import frappe
from frappe import _

from kontaflow_sv.anexos_f07.formato import CERO, redondear_importe
from kontaflow_sv.ingesta.servicio import _tiene_acceso
from kontaflow_sv.libro_compras.consulta import (
	DOCTYPE_PERIODO,
	MODO_DEFINITIVO,
	_leer_dte_libro_sin_permisos,
)
from kontaflow_sv.libro_compras.vista_previa import (
	CAMPOS_IMPORTES_RESUMEN,
	resumen_dte_libro,
)
from kontaflow_sv.libro_compras.vista_previa import (
	_importes_exactos as _importes_exactos_compra,
)
from kontaflow_sv.libro_ventas.consulta import (
	TIPOS_VENTA,
	_leer_dte_libro_ventas_sin_permisos,
)
from kontaflow_sv.libro_ventas.consumidor import (
	CAMPOS_IMPORTES_CONSUMIDOR,
	construir_libro_consumidor,
)
from kontaflow_sv.libro_ventas.contribuyentes import (
	CAMPOS_IMPORTES_CONTRIBUYENTES,
	construir_libro_contribuyentes,
)
from kontaflow_sv.libro_ventas.vista_previa import _importes_exactos_venta
from kontaflow_sv.periodo.reglas import ESTADO_CERRADO
from kontaflow_sv.usuarios.espacio import verificar_empresa_trabajo

DOCTYPE_F07_PRESENTADO = "KontaFlow F07 Presentado"

ORIGEN_F07_PRESENTADO = "F-07 presentado"
# Meses cerrados antes de guardar versiones del F-07 y sin versión: se leen sus campos «f07_*».
ORIGEN_REMANENTE_PERIODO_ANTERIOR = "Período anterior"
ORIGEN_REMANENTE_MANUAL = "Indicado por el contador"

REGLA_F07_ACTUAL = 2

ESTADO_ANEXO_VACIO = "Vacío"
ESTADO_ANEXO_CON_ERRORES = "Con errores"
ESTADO_ANEXO_DESCARGADO = "Descargado"
ESTADO_ANEXO_VALIDO = "Válido"

TEXTO_FALTA_INDICAR = "Falta indicar"
TEXTO_NO_CALCULADO = "—"

# Líneas del F-07 que guarda cada versión presentada, en el orden del formulario.
LINEAS_F07: tuple[tuple[str, str], ...] = (
	("debito_contribuyentes", "Débito fiscal (contribuyentes)"),
	("debito_consumidor", "Débito fiscal (consumidor final)"),
	("debito_total", "Débito fiscal total"),
	("credito_fiscal", "Crédito fiscal del mes"),
	("remanente_anterior", "Remanente del mes anterior"),
	("iva_mes", "IVA del mes"),
	("impuesto_determinado", "Impuesto determinado"),
	("remanente_siguiente", "Remanente para el mes siguiente"),
	("iva_retenido_a_favor", "IVA retenido al declarante"),
	("iva_percibido_a_favor", "IVA percibido al declarante"),
	("excedente_anterior", "Excedente del mes anterior"),
	("total_a_favor", "Total a favor"),
	("iva_a_pagar", "IVA a pagar"),
	("excedente_siguiente", "Excedente para el mes siguiente"),
	("iva_percibido_por_pagar", "IVA percibido a clientes"),
	("iva_retenido_por_pagar", "IVA retenido a proveedores"),
	("total_a_pagar", "Total a pagar"),
)
# Líneas que no existían, o se calculaban de otra forma, antes de la regla 2 (KF-14.3a).
LINEAS_DESDE_REGLA_2: frozenset[str] = frozenset(
	{
		"impuesto_determinado",
		"excedente_anterior",
		"total_a_favor",
		"iva_a_pagar",
		"excedente_siguiente",
		"total_a_pagar",
	}
)

_REFERENCIA_SIN_LEER: Any = object()

_CAMPOS_IMPORTES_VENTA_RESUMEN: tuple[str, ...] = tuple(
	dict.fromkeys((*CAMPOS_IMPORTES_CONTRIBUYENTES, *CAMPOS_IMPORTES_CONSUMIDOR))
)


def _es_cerrado_con_f07_congelado(doc) -> bool:
	"""Indica si ``doc`` está «Cerrado» con resumen/anexos congelados (tiene acuse registrado)."""
	return doc.get("estado") == ESTADO_CERRADO and bool((doc.get("acuse_f07") or "").strip())


def _decimal_desde_campo(valor: Any) -> Decimal:
	"""Convierte un campo numérico de Frappe a ``Decimal`` redondeado sin usar ``or`` sobre importes."""
	if valor is None or valor == "":
		return CERO
	return redondear_importe(Decimal(str(valor)))


def _texto_monto(valor: Decimal | None, *, cuando_falta: str = TEXTO_NO_CALCULADO) -> str:
	if valor is None:
		return cuando_falta
	return f"{valor:.2f}"


def _resumen_desde_campos_congelados(
	doc,
	remanente_info: dict[str, Any],
	excedente_info: dict[str, Any],
) -> dict[str, Any]:
	"""Construye el resumen del F-07 leyendo directamente los campos congelados ``f07_*``."""
	regla = int(doc.get("f07_regla") or 0)
	deb_contrib = _decimal_desde_campo(doc.get("f07_debito_contribuyentes"))
	deb_cons = _decimal_desde_campo(doc.get("f07_debito_consumidor"))
	deb_total = _decimal_desde_campo(doc.get("f07_debito_total"))
	cred = _decimal_desde_campo(doc.get("f07_credito_fiscal"))
	rem_ant = _decimal_desde_campo(doc.get("f07_remanente_anterior"))
	iva_mes = _decimal_desde_campo(doc.get("f07_iva_mes"))
	iva_a_pagar = _decimal_desde_campo(doc.get("f07_iva_a_pagar"))
	rem_sig = _decimal_desde_campo(doc.get("f07_remanente_siguiente"))
	ret_a_favor = _decimal_desde_campo(doc.get("f07_iva_retenido_a_favor"))
	perc_a_favor = _decimal_desde_campo(doc.get("f07_iva_percibido_a_favor"))
	perc_por_pagar = _decimal_desde_campo(doc.get("f07_iva_percibido_por_pagar"))
	ret_por_pagar = _decimal_desde_campo(doc.get("f07_iva_retenido_por_pagar"))
	iva_terceros = redondear_importe(perc_por_pagar + ret_por_pagar)

	if regla >= REGLA_F07_ACTUAL:
		imp_det: Decimal | None = _decimal_desde_campo(doc.get("f07_impuesto_determinado"))
		exc_ant: Decimal | None = _decimal_desde_campo(doc.get("f07_excedente_anterior"))
		tot_favor: Decimal | None = _decimal_desde_campo(doc.get("f07_total_a_favor"))
		exc_sig: Decimal | None = _decimal_desde_campo(doc.get("f07_excedente_siguiente"))
		tot_pagar: Decimal | None = _decimal_desde_campo(doc.get("f07_total_a_pagar"))
	else:
		# Períodos cerrados con la regla anterior no se recalculan solos; sus campos de paso 2/3
		# no existían y su excedente siguiente no se conoce.
		imp_det = None
		exc_ant = None
		tot_favor = None
		exc_sig = None
		tot_pagar = None

	return {
		"regla": regla,
		"debito_contribuyentes": deb_contrib,
		"debito_consumidor": deb_cons,
		"debito_total": deb_total,
		"credito_fiscal": cred,
		"remanente_anterior": rem_ant,
		"remanente_anterior_texto": f"{rem_ant:.2f}",
		"iva_mes": iva_mes,
		"iva_mes_texto": f"{iva_mes:.2f}",
		"impuesto_determinado": imp_det,
		"impuesto_determinado_texto": _texto_monto(imp_det),
		"remanente_siguiente": rem_sig,
		"remanente_siguiente_texto": f"{rem_sig:.2f}",
		"iva_retenido_a_favor": ret_a_favor,
		"iva_percibido_a_favor": perc_a_favor,
		"excedente_anterior": exc_ant,
		"excedente_anterior_texto": _texto_monto(exc_ant),
		"total_a_favor": tot_favor,
		"total_a_favor_texto": _texto_monto(tot_favor),
		"iva_a_pagar": iva_a_pagar,
		"iva_a_pagar_texto": f"{iva_a_pagar:.2f}",
		"excedente_siguiente": exc_sig,
		"excedente_siguiente_texto": _texto_monto(exc_sig),
		"iva_percibido_por_pagar": perc_por_pagar,
		"iva_retenido_por_pagar": ret_por_pagar,
		"iva_terceros": iva_terceros,
		"total_a_pagar": tot_pagar,
		"total_a_pagar_texto": _texto_monto(tot_pagar),
		"remanente_origen": remanente_info["origen"],
		"remanente_nota": remanente_info["nota"],
		"remanente_falta_indicar": remanente_info["falta_indicar"],
		"periodo_anterior": remanente_info["periodo_anterior"],
		"excedente_origen": excedente_info["origen"],
		"excedente_nota": excedente_info["nota"],
		"excedente_falta_indicar": excedente_info["falta_indicar"],
	}


def periodo_anterior_anio_mes(anio: int, mes: int) -> tuple[int, int]:
	"""Devuelve ``(anio_anterior, mes_anterior)`` para el mes calendario previo."""
	if mes == 1:
		return anio - 1, 12
	return anio, mes - 1


def calcular_resumen_f07(
	*,
	debito_contribuyentes: Decimal,
	debito_consumidor: Decimal,
	credito_fiscal: Decimal,
	remanente_anterior: Decimal | None = None,
	excedente_anterior: Decimal | None = None,
	iva_retenido_a_favor: Decimal = CERO,
	iva_percibido_a_favor: Decimal = CERO,
	iva_percibido_por_pagar: Decimal = CERO,
	iva_retenido_por_pagar: Decimal = CERO,
) -> dict[str, Any]:
	"""Calcula el resumen del F-07 en ``Decimal`` a dos decimales con dos arrastres separados.

	Función pura: no accede a la base de datos.
	- Paso 1 (IVA del mes): débito - crédito - remanente anterior → impuesto determinado (160) o remanente siguiente (155).
	- Paso 2 (a favor): retención 1 % (162) + percepción 1 % (163) + excedente anterior (164) → total a favor (166);
	  contra el impuesto determinado da IVA a pagar (168) o excedente siguiente (167). El remanente y el excedente nunca se mezclan.
	- Paso 3 (terceros): percibido a clientes (169) + retenido a proveedores (170) → IVA de terceros;
	  se suma al IVA a pagar para obtener el total a pagar, sin compensarse con remanente ni excedente.
	"""
	deb_contrib = redondear_importe(debito_contribuyentes)
	deb_cons = redondear_importe(debito_consumidor)
	deb_total = redondear_importe(deb_contrib + deb_cons)
	cred = redondear_importe(credito_fiscal)

	ret_a_favor = redondear_importe(iva_retenido_a_favor)
	perc_a_favor = redondear_importe(iva_percibido_a_favor)
	perc_por_pagar = redondear_importe(iva_percibido_por_pagar)
	ret_por_pagar = redondear_importe(iva_retenido_por_pagar)
	iva_terceros = redondear_importe(perc_por_pagar + ret_por_pagar)

	# Paso 1: impuesto determinado (160) y remanente siguiente (155)
	if remanente_anterior is None:
		rem_ant: Decimal | None = None
		iva_mes: Decimal | None = None
		impuesto_determinado: Decimal | None = None
		rem_sig: Decimal | None = None
	else:
		rem_ant = redondear_importe(remanente_anterior)
		iva_mes = redondear_importe(deb_total - cred - rem_ant)
		if iva_mes > CERO:
			impuesto_determinado = iva_mes
			rem_sig = CERO
		elif iva_mes < CERO:
			impuesto_determinado = CERO
			rem_sig = redondear_importe(abs(iva_mes))
		else:
			impuesto_determinado = CERO
			rem_sig = CERO

	# Paso 2: total a favor (166), IVA a pagar (168) y excedente siguiente (167)
	if excedente_anterior is None:
		exc_ant: Decimal | None = None
		total_a_favor: Decimal | None = None
	else:
		exc_ant = redondear_importe(excedente_anterior)
		total_a_favor = redondear_importe(ret_a_favor + perc_a_favor + exc_ant)

	if impuesto_determinado is None or total_a_favor is None:
		iva_a_pagar: Decimal | None = None
		exc_sig: Decimal | None = None
	else:
		neto_paso_2 = redondear_importe(impuesto_determinado - total_a_favor)
		if neto_paso_2 > CERO:
			iva_a_pagar = neto_paso_2
			exc_sig = CERO
		elif neto_paso_2 < CERO:
			iva_a_pagar = CERO
			exc_sig = redondear_importe(abs(neto_paso_2))
		else:
			iva_a_pagar = CERO
			exc_sig = CERO

	# Paso 3: total a pagar = IVA a pagar + IVA de terceros (sin multas ni intereses)
	if iva_a_pagar is None:
		total_a_pagar: Decimal | None = None
	else:
		total_a_pagar = redondear_importe(iva_a_pagar + iva_terceros)

	return {
		"regla": REGLA_F07_ACTUAL,
		"debito_contribuyentes": deb_contrib,
		"debito_consumidor": deb_cons,
		"debito_total": deb_total,
		"credito_fiscal": cred,
		"remanente_anterior": rem_ant,
		"remanente_anterior_texto": _texto_monto(rem_ant, cuando_falta=TEXTO_FALTA_INDICAR),
		"iva_mes": iva_mes,
		"iva_mes_texto": _texto_monto(iva_mes),
		"impuesto_determinado": impuesto_determinado,
		"impuesto_determinado_texto": _texto_monto(impuesto_determinado),
		"remanente_siguiente": rem_sig,
		"remanente_siguiente_texto": _texto_monto(rem_sig),
		"iva_retenido_a_favor": ret_a_favor,
		"iva_percibido_a_favor": perc_a_favor,
		"excedente_anterior": exc_ant,
		"excedente_anterior_texto": _texto_monto(exc_ant, cuando_falta=TEXTO_FALTA_INDICAR),
		"total_a_favor": total_a_favor,
		"total_a_favor_texto": _texto_monto(total_a_favor),
		"iva_a_pagar": iva_a_pagar,
		"iva_a_pagar_texto": _texto_monto(iva_a_pagar),
		"excedente_siguiente": exc_sig,
		"excedente_siguiente_texto": _texto_monto(exc_sig),
		"iva_percibido_por_pagar": perc_por_pagar,
		"iva_retenido_por_pagar": ret_por_pagar,
		"iva_terceros": iva_terceros,
		"total_a_pagar": total_a_pagar,
		"total_a_pagar_texto": _texto_monto(total_a_pagar),
	}


def estado_anexo(
	*,
	filas: int,
	errores: int,
	sha256_actual: str | None = None,
	ultima_descarga_sha256: str | None = None,
	ultima_descarga_fecha: str | None = None,
) -> dict[str, Any]:
	"""Determina el estado calculado de un anexo F-07 y su nota de cambio desde la última descarga.

	Función pura: no accede a la base de datos.
	"""
	if errores > 0:
		return {"estado": ESTADO_ANEXO_CON_ERRORES, "nota": "", "cambio_desde_descarga": False}
	if filas == 0:
		return {"estado": ESTADO_ANEXO_VACIO, "nota": "", "cambio_desde_descarga": False}
	if ultima_descarga_sha256:
		if sha256_actual and ultima_descarga_sha256 == sha256_actual:
			return {"estado": ESTADO_ANEXO_DESCARGADO, "nota": "", "cambio_desde_descarga": False}
		fecha_txt = str(ultima_descarga_fecha or "").strip()
		nota = (
			f"Cambió desde la última descarga ({fecha_txt})"
			if fecha_txt
			else "Cambió desde la última descarga"
		)
		return {"estado": ESTADO_ANEXO_VALIDO, "nota": nota, "cambio_desde_descarga": True}
	return {"estado": ESTADO_ANEXO_VALIDO, "nota": "", "cambio_desde_descarga": False}


def ultima_version_f07(periodo: str) -> dict[str, Any] | None:
	"""Devuelve la última versión del F-07 presentada para ``periodo`` (la vigente) o ``None``."""
	filas = frappe.get_all(
		DOCTYPE_F07_PRESENTADO,
		filters={"periodo": periodo},
		fields=[
			"name",
			"version",
			"tipo",
			"registrado_en",
			"regla",
			"remanente_anterior",
			"excedente_anterior",
			"remanente_siguiente_presentado",
			"excedente_siguiente_presentado",
			"excedente_presentado_conocido",
		],
		order_by="version desc",
		limit_page_length=1,
	)
	return dict(filas[0]) if filas else None


def obtener_f07_vigente_anterior(company: str, anio: int, mes: int) -> dict[str, Any] | None:
	"""Devuelve los saldos que el mes anterior de ``company`` deja para ``(anio, mes)``, o ``None``.

	1. Si el mes anterior tiene un F-07 presentado, manda su última versión con los importes
	   **presentados**, sin mirar el estado del mes (KF-14.3 §6).
	2. Si está «Cerrado» con acuse pero sin versión (cerrado antes de guardar versiones), se leen sus
	   campos ``f07_*``.
	3. En cualquier otro caso no hay saldo conocido: un mes cerrado sin acuse nunca guardó su F-07 y no
	   se le inventan ceros.

	``excedente`` es ``None`` cuando no se conoce (presentado con la regla anterior a KF-14.3a).
	"""
	anio_ant, mes_ant = periodo_anterior_anio_mes(int(anio), int(mes))
	anterior = frappe.db.get_value(
		DOCTYPE_PERIODO,
		{"company": company, "anio": anio_ant, "mes": mes_ant},
		[
			"name",
			"titulo",
			"estado",
			"acuse_f07",
			"f07_remanente_siguiente",
			"f07_excedente_siguiente",
			"f07_regla",
		],
		as_dict=True,
	)
	if not anterior:
		return None

	base = {"name": anterior["name"], "titulo": anterior["titulo"]}
	version = ultima_version_f07(anterior["name"])
	if version is not None:
		return {
			**base,
			"origen": ORIGEN_F07_PRESENTADO,
			"version": int(version["version"]),
			"tipo": version["tipo"],
			"registrado_en": version["registrado_en"],
			"remanente": _decimal_desde_campo(version["remanente_siguiente_presentado"]),
			"excedente": (
				_decimal_desde_campo(version["excedente_siguiente_presentado"])
				if int(version["excedente_presentado_conocido"] or 0)
				else None
			),
		}

	if _es_cerrado_con_f07_congelado(anterior):
		return {
			**base,
			"origen": ORIGEN_REMANENTE_PERIODO_ANTERIOR,
			"version": None,
			"tipo": None,
			"registrado_en": None,
			"remanente": _decimal_desde_campo(anterior.get("f07_remanente_siguiente")),
			"excedente": (
				_decimal_desde_campo(anterior.get("f07_excedente_siguiente"))
				if int(anterior.get("f07_regla") or 0) >= REGLA_F07_ACTUAL
				else None
			),
		}
	return None


def _resolver_saldo(doc, saldo: str, referencia: dict[str, Any] | None, *, en_vivo: bool) -> dict[str, Any]:
	"""Resuelve ``saldo`` («remanente» o «excedente») del mes anterior de ``doc`` según KF-14.3 §6.

	Los dos saldos se resuelven por separado y nunca se mezclan. El valor indicado por el contador
	prevalece sobre el F-07 presentado solo si lo indicó existiendo ya ese F-07; uno anotado antes de
	que el mes anterior se presentara cede ante lo presentado.
	"""
	monto_referencia: Decimal | None = referencia[saldo] if referencia is not None else None
	origen_actual = doc.get(f"{saldo}_anterior_origen") or ""
	manual: Decimal | None = None
	if origen_actual == ORIGEN_REMANENTE_MANUAL:
		manual = _decimal_desde_campo(doc.get(f"{saldo}_anterior"))
	manual_prevalece = manual is not None and (
		monto_referencia is None or bool(int(doc.get(f"{saldo}_anterior_sobre_f07") or 0))
	)

	periodo_anterior = (
		{"name": referencia["name"], "titulo": referencia["titulo"]} if monto_referencia is not None else None
	)
	comunes = {
		"periodo_anterior": periodo_anterior,
		"manual_previo": manual,
		"monto_f07_anterior": monto_referencia,
		"origen_f07_anterior": referencia["origen"] if monto_referencia is not None else "",
	}

	if not en_vivo and _es_cerrado_con_f07_congelado(doc):
		if saldo == "excedente" and int(doc.get("f07_regla") or 0) < REGLA_F07_ACTUAL:
			return {**comunes, "monto": None, "origen": "", "nota": "", "falta_indicar": False}
		origen_congelado = (doc.get(f"f07_{saldo}_origen") or "").strip() or origen_actual
		return {
			**comunes,
			"monto": _decimal_desde_campo(doc.get(f"f07_{saldo}_anterior")),
			"origen": origen_congelado,
			"nota": (
				(doc.get(f"{saldo}_anterior_nota") or "")
				if origen_congelado == ORIGEN_REMANENTE_MANUAL
				else ""
			),
			"falta_indicar": False,
		}

	if manual_prevalece:
		return {
			**comunes,
			"monto": manual,
			"origen": ORIGEN_REMANENTE_MANUAL,
			"nota": doc.get(f"{saldo}_anterior_nota") or "",
			"falta_indicar": False,
		}
	if monto_referencia is not None:
		return {
			**comunes,
			"monto": monto_referencia,
			"origen": referencia["origen"],
			"nota": "",
			"falta_indicar": False,
		}
	return {**comunes, "monto": None, "origen": "", "nota": "", "falta_indicar": True}


def _leer_referencia(doc, referencia: Any) -> dict[str, Any] | None:
	if referencia is _REFERENCIA_SIN_LEER:
		return obtener_f07_vigente_anterior(doc.company, int(doc.anio), int(doc.mes))
	return referencia


def resolver_excedente_periodo(
	doc, *, referencia: Any = _REFERENCIA_SIN_LEER, en_vivo: bool = False
) -> dict[str, Any]:
	"""Resuelve el excedente de retención y percepción del mes anterior de ``doc``.

	Con ``en_vivo=True`` ignora lo congelado de un mes «Cerrado» (para compararlo con lo presentado).
	"""
	return _resolver_saldo(doc, "excedente", _leer_referencia(doc, referencia), en_vivo=en_vivo)


def resolver_remanente_periodo(
	doc, *, referencia: Any = _REFERENCIA_SIN_LEER, en_vivo: bool = False
) -> dict[str, Any]:
	"""Resuelve el remanente de crédito fiscal del mes anterior de ``doc`` (véase ``resolver_excedente_periodo``)."""
	return _resolver_saldo(doc, "remanente", _leer_referencia(doc, referencia), en_vivo=en_vivo)


def comparar_resumen_f07(
	presentado: Mapping[str, Decimal | None],
	actual: Mapping[str, Decimal | None],
	*,
	regla: int,
) -> list[dict[str, Any]]:
	"""Devuelve las líneas del F-07 cuyo importe **calculado** al presentar difiere del cálculo actual.

	Función pura. Un importe actual desconocido (``None``) cuenta como diferencia; las líneas que no
	existían en la regla con la que se presentó no se comparan.
	"""
	diferencias: list[dict[str, Any]] = []
	for linea, etiqueta in LINEAS_F07:
		if regla < REGLA_F07_ACTUAL and linea in LINEAS_DESDE_REGLA_2:
			continue
		valor_presentado = presentado.get(linea)
		valor_actual = actual.get(linea)
		if valor_presentado != valor_actual:
			diferencias.append(
				{
					"linea": linea,
					"etiqueta": etiqueta,
					"presentado": _texto_monto(valor_presentado),
					"actual": _texto_monto(valor_actual),
				}
			)
	return diferencias


def comparar_anexos_f07(
	presentados: Mapping[str, Mapping[str, Any]],
	actuales: Iterable[Mapping[str, Any]],
) -> list[dict[str, Any]]:
	"""Devuelve los anexos cuyo CSV actual no es idéntico al presentado (compara la huella SHA-256).

	Función pura. Un anexo sin filas no tiene archivo ni huella; uno con errores cuenta como cambiado,
	porque hoy no se podría generar.
	"""

	def _texto(filas: int, sha256: str) -> str:
		if filas == 0:
			return "sin filas"
		cantidad = "1 fila" if filas == 1 else f"{filas} filas"
		return f"{cantidad} (SHA-256 {sha256[:12]})"

	diferencias: list[dict[str, Any]] = []
	for actual in actuales:
		codigo = str(actual["anexo"])
		presentado = presentados.get(codigo) or {}
		filas_presentadas = int(presentado.get("filas") or 0)
		sha_presentado = (presentado.get("sha256") or "") if filas_presentadas else ""
		filas_actuales = int(actual.get("filas") or 0)
		sha_actual = (actual.get("sha256") or "") if filas_actuales else ""
		con_errores = int(actual.get("errores") or 0) > 0
		if not con_errores and filas_presentadas == filas_actuales and sha_presentado == sha_actual:
			continue
		diferencias.append(
			{
				"linea": f"anexo{codigo}",
				"etiqueta": f"Anexo {codigo}",
				"presentado": _texto(filas_presentadas, sha_presentado),
				"actual": "con errores" if con_errores else _texto(filas_actuales, sha_actual),
			}
		)
	return diferencias


def calcular_resumen_f07_en_vivo(
	doc,
	*,
	remanente_info: Mapping[str, Any],
	excedente_info: Mapping[str, Any],
) -> dict[str, Any]:
	"""Calcula el resumen del F-07 de ``doc`` con los DTE contabilizados actuales, sin mirar lo congelado."""
	registros_venta = _leer_dte_libro_ventas_sin_permisos(
		doc.company, doc.name, MODO_DEFINITIVO, tipos=TIPOS_VENTA
	)
	importes_venta = _importes_exactos_venta(
		[r["name"] for r in registros_venta],
		campos=_CAMPOS_IMPORTES_VENTA_RESUMEN,
	)
	libro_contrib = construir_libro_contribuyentes(registros_venta, importes_venta)
	libro_cons = construir_libro_consumidor(registros_venta, importes_venta)

	registros_compra = _leer_dte_libro_sin_permisos(doc.company, doc.name, MODO_DEFINITIVO)
	importes_compra = _importes_exactos_compra(
		[r["name"] for r in registros_compra],
		campos=CAMPOS_IMPORTES_RESUMEN,
	)
	resumen_compras = resumen_dte_libro(registros_compra, importes_compra)

	resumen = calcular_resumen_f07(
		debito_contribuyentes=libro_contrib["totales"]["debito_fiscal"],
		debito_consumidor=libro_cons["iva_01"],
		credito_fiscal=resumen_compras["iva_credito"],
		remanente_anterior=remanente_info["monto"],
		excedente_anterior=excedente_info["monto"],
		iva_retenido_a_favor=libro_contrib["totales"]["iva_retenido"] + libro_cons["iva_retenido_01"],
		iva_percibido_a_favor=resumen_compras["iva_percibido"],
		iva_percibido_por_pagar=libro_contrib["totales"]["iva_percibido"],
		iva_retenido_por_pagar=resumen_compras["iva_retenido"],
	)
	resumen["remanente_origen"] = remanente_info["origen"]
	resumen["remanente_nota"] = remanente_info["nota"]
	resumen["remanente_falta_indicar"] = remanente_info["falta_indicar"]
	resumen["periodo_anterior"] = remanente_info["periodo_anterior"]
	resumen["excedente_origen"] = excedente_info["origen"]
	resumen["excedente_nota"] = excedente_info["nota"]
	resumen["excedente_falta_indicar"] = excedente_info["falta_indicar"]
	return resumen


def resumen_f07_periodo(periodo: str, *, verificar_permisos: bool = True) -> dict[str, Any]:
	"""Calcula el resumen del F-07 de ``periodo`` (o lee los campos congelados si está «Cerrado» con acuse)."""
	if not periodo or not isinstance(periodo, str):
		frappe.throw(_("Indique el período contable."), title=_("Período obligatorio"))

	if verificar_permisos:
		company = frappe.db.get_value(DOCTYPE_PERIODO, periodo, "company")
		if not company or not _tiene_acceso(company):
			frappe.throw(_("No tiene acceso al período indicado."), frappe.PermissionError)
		verificar_empresa_trabajo(company)
		frappe.has_permission(DOCTYPE_PERIODO, "read", throw=True)

	doc = frappe.get_doc(DOCTYPE_PERIODO, periodo)
	referencia = obtener_f07_vigente_anterior(doc.company, int(doc.anio), int(doc.mes))
	remanente_info = resolver_remanente_periodo(doc, referencia=referencia)
	excedente_info = resolver_excedente_periodo(doc, referencia=referencia)
	if _es_cerrado_con_f07_congelado(doc):
		return _resumen_desde_campos_congelados(doc, remanente_info, excedente_info)
	return calcular_resumen_f07_en_vivo(doc, remanente_info=remanente_info, excedente_info=excedente_info)


def serializar_resumen_f07(resumen: dict[str, Any]) -> dict[str, Any]:
	"""Serializa ``resumen`` con importes ``Decimal`` como cadenas de dos decimales para la API."""

	def _fmt(valor: Decimal | None) -> str | None:
		if valor is None:
			return None
		return f"{valor:.2f}"

	return {
		"regla": int(resumen.get("regla") or 0),
		"debito_contribuyentes": _fmt(resumen["debito_contribuyentes"]),
		"debito_consumidor": _fmt(resumen["debito_consumidor"]),
		"debito_total": _fmt(resumen["debito_total"]),
		"credito_fiscal": _fmt(resumen["credito_fiscal"]),
		"remanente_anterior": _fmt(resumen["remanente_anterior"]),
		"remanente_anterior_texto": resumen["remanente_anterior_texto"],
		"iva_mes": _fmt(resumen["iva_mes"]),
		"iva_mes_texto": resumen["iva_mes_texto"],
		"impuesto_determinado": _fmt(resumen["impuesto_determinado"]),
		"impuesto_determinado_texto": resumen["impuesto_determinado_texto"],
		"remanente_siguiente": _fmt(resumen["remanente_siguiente"]),
		"remanente_siguiente_texto": resumen["remanente_siguiente_texto"],
		"iva_retenido_a_favor": _fmt(resumen["iva_retenido_a_favor"]),
		"iva_percibido_a_favor": _fmt(resumen["iva_percibido_a_favor"]),
		"excedente_anterior": _fmt(resumen["excedente_anterior"]),
		"excedente_anterior_texto": resumen["excedente_anterior_texto"],
		"total_a_favor": _fmt(resumen["total_a_favor"]),
		"total_a_favor_texto": resumen["total_a_favor_texto"],
		"iva_a_pagar": _fmt(resumen["iva_a_pagar"]),
		"iva_a_pagar_texto": resumen["iva_a_pagar_texto"],
		"excedente_siguiente": _fmt(resumen["excedente_siguiente"]),
		"excedente_siguiente_texto": resumen["excedente_siguiente_texto"],
		"iva_percibido_por_pagar": _fmt(resumen["iva_percibido_por_pagar"]),
		"iva_retenido_por_pagar": _fmt(resumen["iva_retenido_por_pagar"]),
		"iva_terceros": _fmt(resumen["iva_terceros"]),
		"total_a_pagar": _fmt(resumen["total_a_pagar"]),
		"total_a_pagar_texto": resumen["total_a_pagar_texto"],
	}
