"""Reglas puras (sin base de datos) para factura de compra desde DTE y control antes de contabilizar (KF-10.2)."""

from __future__ import annotations

import html
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from kontaflow_sv.bandeja.reglas import (
	ESTADO_APROBADO,
	ESTADO_CONTABILIZADO,
	ESTADO_DESCARTADO,
	ESTADOS_POR_REVISAR,
	ErrorTransicionDTE,
	validar_periodo_editable,
)
from kontaflow_sv.clasificacion.reglas import mensaje_lote_sin_clasificar
from kontaflow_sv.libro_compras.signos import signo
from kontaflow_sv.partida.reglas import (
	CERO,
	ESTADO_CUADRADA,
	MENSAJE_GASTO_POR_CLASIFICAR,
	redondear_importe,
)
from kontaflow_sv.util_traduccion import _

DOCTYPE_FACTURA_COMPRA = "Purchase Invoice"
DOCTYPE_DTE_COMPRA = "KontaFlow DTE Compra"

UOM_POR_DEFECTO = "Nos"
MAX_LARGO_ITEM_NAME = 140

CLAVES_GASTO_FIJAS: frozenset[str] = frozenset({"gasto", "no_gravado"})
PREFIJO_CLAVE_TRIBUTO = "tributo_"

SENTIDO_IMPUESTOS: dict[str, str] = {
	"iva_credito": "Add",
	"iva_percibido": "Add",
	"retencion_iva_por_pagar": "Deduct",
	"retencion_renta_por_pagar": "Deduct",
}

CAMPOS_FACTURA_COMPRA: dict[str, list[dict[str, Any]]] = {
	DOCTYPE_FACTURA_COMPRA: [
		{
			"fieldname": "kf_dte_compra",
			"label": "DTE de compra (KontaFlow)",
			"fieldtype": "Link",
			"options": DOCTYPE_DTE_COMPRA,
			"read_only": 1,
			"no_copy": 1,
			"insert_after": "bill_date",
		},
	],
}

MENSAJE_SIN_PROVEEDOR_FACTURA = "Enlace el proveedor del DTE antes de crear la factura."
MENSAJE_IMPORTE_NEGATIVO_NO_ADMITIDO = (
	"El DTE tiene importes negativos que la factura de compra no admite; regístrelo a mano."
)
MENSAJE_ENLACE_MANUAL = "El DTE de una factura solo se enlaza al crearla desde el DTE."
TITULO_FACTURA_NO_COINCIDE = "La factura no coincide con el DTE"
MENSAJE_PIE_NO_CONTABILIZO = (
	"No se contabilizó. Corrija la factura o elimínela y vuelva a crearla desde el DTE."
)

MAX_DTE_POR_TANDA = 10

RESULTADO_CONTABILIZADO = "contabilizado"
RESULTADO_OMITIDO = "omitido"
RESULTADO_RECHAZADO = "rechazado"
RESULTADO_ERROR = "error"

MENSAJE_LOTE_YA_CONTABILIZADO = "Ya está contabilizado."
MENSAJE_LOTE_DESCARTADO = "Está descartado."
MENSAJE_LOTE_APROBADO_SIN_BORRADOR = "Está en «Aprobado» pero no tiene una factura de compra en borrador."
MENSAJE_LOTE_CON_ADVERTENCIAS = "Tiene advertencias; revíselo y apruébelo de uno en uno."
MENSAJE_LOTE_GASTO_POR_CLASIFICAR = "El gasto iría a «Gastos por clasificar»; asigne la cuenta de gasto al proveedor o apruébelo de uno en uno."
MENSAJE_LOTE_ERROR_INESPERADO = "Error inesperado al procesar el DTE; quedó registrado para revisión."


def mensaje_lote_error_inesperado() -> str:
	"""Devuelve el mensaje traducible para un error inesperado en operaciones por lote."""
	return _("Error inesperado al procesar el DTE; quedó registrado para revisión.")


class ErrorMapeoFactura(ValueError):
	"""La partida del DTE no se puede expresar como una factura de compra de ERPNext."""


class ErrorLoteFactura(ValueError):
	"""La petición del lote de aprobación de DTE no es válida."""


def _texto_limpio(valor: Any) -> str:
	if valor is None:
		return ""
	return str(valor).strip()


def _formatear_por_defecto(valor: Decimal) -> str:
	return f"{redondear_importe(valor):.2f}"


def es_clave_gasto(clave: str) -> bool:
	"""Indica si una línea de partida de KF-10.1 corresponde a una fila de ``items`` en la factura."""
	return clave in CLAVES_GASTO_FIJAS or clave.startswith(PREFIJO_CLAVE_TRIBUTO)


def resolver_posting_date(
	fecha_emision: date | str,
	anio_periodo: int | None,
	mes_periodo: int | None,
) -> str:
	"""Calcula la fecha de contabilización (``posting_date``) de la factura.

	Si ``fecha_emision`` cae dentro del período del DTE, devuelve ``fecha_emision``.
	Si el DTE se trasladó a un período posterior, devuelve el primer día de ese período.
	"""
	if isinstance(fecha_emision, str):
		fecha = date.fromisoformat(fecha_emision)
	elif isinstance(fecha_emision, date):
		fecha = fecha_emision
	else:
		raise ErrorMapeoFactura("La fecha de emisión del DTE no es válida.")

	if anio_periodo is not None and mes_periodo is not None:
		anio_p = int(anio_periodo)
		mes_p = int(mes_periodo)
		if (anio_p, mes_p) > (fecha.year, fecha.month):
			return date(anio_p, mes_p, 1).isoformat()

	return fecha.isoformat()


def _extraer_importe_en_lado_esperado(
	debe: Decimal,
	haber: Decimal,
	*,
	lado_natural: str,
	es_nota_credito: bool,
) -> Decimal:
	"""Devuelve el importe positivo de la línea si está en su lado esperado (tras considerar la 05).

	Si quedó en el lado contrario al habitual, lanza ``ErrorMapeoFactura`` con el mensaje estándar.
	"""
	lado_esperado = lado_natural
	if es_nota_credito:
		lado_esperado = "haber" if lado_natural == "debe" else "debe"

	if lado_esperado == "debe":
		if debe > CERO and haber == CERO:
			return debe
		raise ErrorMapeoFactura(MENSAJE_IMPORTE_NEGATIVO_NO_ADMITIDO)

	if haber > CERO and debe == CERO:
		return haber
	raise ErrorMapeoFactura(MENSAJE_IMPORTE_NEGATIVO_NO_ADMITIDO)


def mapear_partida_a_factura(
	partida: Mapping[str, Any],
	tipo_dte: str,
	numero_control: str = "",
) -> dict[str, Any]:
	"""Traduce una partida cuadrada de KF-10.1 a filas ``items``, ``taxes`` y ``credit_to``.

	Lanza ``ErrorMapeoFactura`` si alguna línea quedó en el lado contrario al habitual (por ejemplo,
	``no_gravado`` negativo) o si no hay líneas de gasto.
	"""
	factor = signo(tipo_dte)
	es_nota_credito = factor < 0
	control_limpio = _texto_limpio(numero_control)

	items: list[dict[str, Any]] = []
	taxes: list[dict[str, Any]] = []
	credit_to: str | None = None

	for linea in partida.get("lineas") or ():
		clave = _texto_limpio(linea.get("clave"))
		concepto = _texto_limpio(linea.get("concepto"))
		cuenta = _texto_limpio(linea.get("cuenta")) or None
		debe = redondear_importe(linea.get("debe"))
		haber = redondear_importe(linea.get("haber"))

		if debe == CERO and haber == CERO:
			continue

		if es_clave_gasto(clave):
			importe = _extraer_importe_en_lado_esperado(
				debe,
				haber,
				lado_natural="debe",
				es_nota_credito=es_nota_credito,
			)
			descripcion = f"{concepto} - {control_limpio}" if control_limpio else concepto
			items.append(
				{
					"item_name": descripcion[:MAX_LARGO_ITEM_NAME],
					"description": descripcion,
					"qty": -1 if es_nota_credito else 1,
					"rate": float(importe),
					"expense_account": cuenta,
					"uom": UOM_POR_DEFECTO,
				}
			)
		elif clave in SENTIDO_IMPUESTOS:
			sentido = SENTIDO_IMPUESTOS[clave]
			lado_natural = "debe" if sentido == "Add" else "haber"
			importe = _extraer_importe_en_lado_esperado(
				debe,
				haber,
				lado_natural=lado_natural,
				es_nota_credito=es_nota_credito,
			)
			tax_amount = -importe if es_nota_credito else importe
			taxes.append(
				{
					"charge_type": "Actual",
					"category": "Total",
					"add_deduct_tax": sentido,
					"account_head": cuenta,
					"description": concepto,
					"tax_amount": float(tax_amount),
				}
			)
		elif clave == "proveedores":
			_extraer_importe_en_lado_esperado(
				debe,
				haber,
				lado_natural="haber",
				es_nota_credito=es_nota_credito,
			)
			credit_to = cuenta
		else:
			raise ErrorMapeoFactura(f"La partida contiene una línea no admitida en factura ({clave}).")

	if not items:
		raise ErrorMapeoFactura("El DTE no tiene líneas de gasto para crear la factura de compra.")

	return {
		"is_return": 1 if es_nota_credito else 0,
		"credit_to": credit_to,
		"items": items,
		"taxes": taxes,
	}


def comparar_factura_con_partida(
	partida: Mapping[str, Any],
	factura: Mapping[str, Any],
	*,
	formatear_importe: Callable[[Decimal], str] | None = None,
) -> list[str]:
	"""Compara los importes y cuentas por papel de una factura de compra contra la partida de KF-10.1.

	Permite reclasificar la cuenta de gasto de los ``items`` en el borrador, pero exige igualdad al
	centavo en ``grand_total``, ``net_total``, ``credit_to`` y en cada papel de impuesto (cuenta y
	sentido), y rechaza cualquier fila ``taxes`` cuya cuenta no corresponda a esos papeles.
	"""
	fmt = formatear_importe or _formatear_por_defecto
	problemas: list[str] = []

	lineas = list(partida.get("lineas") or ())
	esperado_grand_total = CERO
	cuenta_proveedores: str | None = None
	esperado_net_total = CERO
	impuestos_esperados: list[dict[str, Any]] = []

	for linea in lineas:
		clave = _texto_limpio(linea.get("clave"))
		cuenta = _texto_limpio(linea.get("cuenta")) or None
		concepto = _texto_limpio(linea.get("concepto")) or clave
		debe = redondear_importe(linea.get("debe"))
		haber = redondear_importe(linea.get("haber"))

		if clave == "proveedores":
			esperado_grand_total += haber - debe
			if cuenta:
				cuenta_proveedores = cuenta
		elif es_clave_gasto(clave):
			esperado_net_total += debe - haber
		elif clave in SENTIDO_IMPUESTOS:
			sentido = SENTIDO_IMPUESTOS[clave]
			monto_esperado = (debe - haber) if sentido == "Add" else (haber - debe)
			impuestos_esperados.append(
				{
					"clave": clave,
					"concepto": concepto,
					"cuenta": cuenta,
					"sentido": sentido,
					"monto": monto_esperado,
				}
			)

	grand_total_actual = redondear_importe(factura.get("grand_total"))
	if grand_total_actual != esperado_grand_total:
		problemas.append(
			f"El total de la factura ({fmt(grand_total_actual)}) no coincide con el importe de "
			f"Proveedores del DTE ({fmt(esperado_grand_total)})."
		)

	credit_to_actual = _texto_limpio(factura.get("credit_to")) or None
	if cuenta_proveedores and credit_to_actual != cuenta_proveedores:
		problemas.append(
			f"La cuenta de Proveedores de la factura («{credit_to_actual or '(sin cuenta)'}») "
			f"no coincide con la cuenta del DTE («{cuenta_proveedores}»)."
		)

	net_total_actual = redondear_importe(factura.get("net_total"))
	if net_total_actual != esperado_net_total:
		problemas.append(
			f"La suma de los ítems de la factura ({fmt(net_total_actual)}) no coincide con "
			f"la suma de gastos del DTE ({fmt(esperado_net_total)})."
		)

	filas_taxes = list(factura.get("taxes") or ())
	cuentas_impuestos_esperadas = {imp["cuenta"] for imp in impuestos_esperados if imp["cuenta"]}
	pares_esperados = {(imp["cuenta"], imp["sentido"]) for imp in impuestos_esperados if imp["cuenta"]}

	totales_por_par: dict[tuple[str | None, str], Decimal] = {}
	for fila in filas_taxes:
		categoria = _texto_limpio(fila.get("category"))
		if categoria and categoria not in ("Total", "Valuation and Total"):
			cuenta_fila = _texto_limpio(fila.get("account_head")) or "(sin cuenta)"
			monto_fila = redondear_importe(fila.get("tax_amount"))
			problemas.append(
				f"Impuesto no esperado en la factura: la fila de cuenta «{cuenta_fila}» "
				f"({fmt(monto_fila)}) tiene categoría «{categoria}»."
			)
			continue

		cuenta_fila = _texto_limpio(fila.get("account_head")) or None
		sentido_fila = _texto_limpio(fila.get("add_deduct_tax")) or "Add"
		monto_fila = redondear_importe(fila.get("tax_amount"))

		if cuenta_fila not in cuentas_impuestos_esperadas:
			problemas.append(
				f"Impuesto no esperado en la factura: cuenta «{cuenta_fila or '(sin cuenta)'}» "
				f"por {fmt(monto_fila)}."
			)
			continue

		par = (cuenta_fila, sentido_fila)
		if par not in pares_esperados:
			problemas.append(
				f"Impuesto no esperado en la factura: la cuenta «{cuenta_fila}» tiene sentido "
				f"«{sentido_fila}» por {fmt(monto_fila)}."
			)
			continue

		totales_por_par[par] = totales_por_par.get(par, CERO) + monto_fila

	for imp in impuestos_esperados:
		par = (imp["cuenta"], imp["sentido"])
		actual = totales_por_par.get(par, CERO)
		if actual != imp["monto"]:
			problemas.append(
				f"El importe de «{imp['concepto']}» en la factura ({fmt(actual)}) no coincide con "
				f"el del DTE ({fmt(imp['monto'])})."
			)

	return problemas


def verificar_cuadre_gl(
	gl_entries: Iterable[Mapping[str, Any]],
	*,
	formatear_importe: Callable[[Decimal], str] | None = None,
) -> str | None:
	"""Comprueba que Debe y Haber de los asientos propuestos cuadren al centavo antes del redondeo de ERPNext."""
	fmt = formatear_importe or _formatear_por_defecto
	total_debe = CERO
	total_haber = CERO

	for entry in gl_entries or ():
		debe = redondear_importe(entry.get("debit"))
		haber = redondear_importe(entry.get("credit"))
		if debe < CERO:
			total_haber += abs(debe)
		else:
			total_debe += debe
		if haber < CERO:
			total_debe += abs(haber)
		else:
			total_haber += haber

	if total_debe != total_haber:
		diferencia = abs(total_debe - total_haber)
		return (
			f"Debe {fmt(total_debe)} y Haber {fmt(total_haber)} (diferencia {fmt(diferencia)}); "
			"ERPNext la habría llevado a la cuenta de redondeo."
		)
	return None


def _como_fecha(valor: date | datetime | str | None) -> date | None:
	if valor is None or valor == "":
		return None
	if isinstance(valor, datetime):
		return valor.date()
	if isinstance(valor, date):
		return valor
	return date.fromisoformat(str(valor)[:10])


def validar_campos_factura_dte(
	factura: Mapping[str, Any],
	*,
	fecha_inicio_periodo: date | str | None = None,
	fecha_fin_periodo: date | str | None = None,
	titulo_periodo: str | None = None,
	formatear_importe: Callable[[Decimal], str] | None = None,
) -> list[str]:
	"""Valida los campos de control de una factura de compra enlazada a un DTE antes de contabilizar."""
	fmt = formatear_importe or _formatear_por_defecto
	problemas: list[str] = []

	disable_rounded_total = int(factura.get("disable_rounded_total") or 0)
	rounding_adjustment = redondear_importe(factura.get("rounding_adjustment"))
	if not disable_rounded_total:
		problemas.append(
			"La casilla «Deshabilitar total redondeado» (Disable Rounded Total) debe permanecer marcada "
			f"y el «Ajuste por redondeo» (Rounding Adjustment) debe ser {fmt(CERO)} "
			f"(actual: {fmt(rounding_adjustment)})."
		)
	elif rounding_adjustment != CERO:
		problemas.append(
			f"El «Ajuste por redondeo» (Rounding Adjustment) debe ser {fmt(CERO)} "
			f"(actual: {fmt(rounding_adjustment)})."
		)

	if int(factura.get("is_paid") or 0):
		problemas.append(
			"La casilla «Pagada» (Is Paid) debe estar desmarcada; registre el pago en un asiento aparte."
		)

	write_off = redondear_importe(factura.get("write_off_amount"))
	if write_off != CERO:
		problemas.append(
			f"El «Monto de cancelación» (Write Off Amount) debe ser {fmt(CERO)} (actual: {fmt(write_off)})."
		)

	if int(factura.get("apply_tds") or 0):
		problemas.append(
			"La casilla «Aplicar retención de impuestos» (Apply Tax Withholding) debe estar desmarcada."
		)

	descuento = redondear_importe(factura.get("discount_amount"))
	if descuento != CERO:
		problemas.append(
			f"El «Descuento adicional» (Additional Discount Amount) debe ser {fmt(CERO)} "
			f"(actual: {fmt(descuento)})."
		)

	anticipos = sum(
		(redondear_importe(fila.get("allocated_amount")) for fila in (factura.get("advances") or ())),
		CERO,
	)
	if anticipos != CERO:
		problemas.append(
			f"Los «Anticipos» (Advances) asignados deben sumar {fmt(CERO)} (actual: {fmt(anticipos)})."
		)

	fecha_post = _como_fecha(factura.get("posting_date"))
	fecha_ini = _como_fecha(fecha_inicio_periodo)
	fecha_fin = _como_fecha(fecha_fin_periodo)
	if fecha_post and fecha_ini and fecha_fin and (fecha_post < fecha_ini or fecha_post > fecha_fin):
		etiqueta_periodo = titulo_periodo or f"{fecha_ini.isoformat()} a {fecha_fin.isoformat()}"
		problemas.append(
			f"La «Fecha de contabilización» (Posting Date, {fecha_post.isoformat()}) está fuera del "
			f"período «{etiqueta_periodo}» ({fecha_ini.isoformat()} a {fecha_fin.isoformat()})."
		)

	return problemas


def verificar_cxp_en_gl(
	partida: Mapping[str, Any],
	gl_entries: Iterable[Mapping[str, Any]],
	credit_to: str | None = None,
	*,
	formatear_importe: Callable[[Decimal], str] | None = None,
) -> list[str]:
	"""Comprueba en el GL propuesto el abono neto a Proveedores y la suma neta de cada papel de impuesto."""
	fmt = formatear_importe or _formatear_por_defecto
	problemas: list[str] = []
	entradas = list(gl_entries or ())
	lineas = list(partida.get("lineas") or ())

	esperado_proveedores = CERO
	cuenta_proveedores_partida: str | None = None
	impuestos_por_cuenta: dict[str, dict[str, Any]] = {}

	for linea in lineas:
		clave = _texto_limpio(linea.get("clave"))
		cuenta = _texto_limpio(linea.get("cuenta")) or None
		concepto = _texto_limpio(linea.get("concepto")) or clave
		debe = redondear_importe(linea.get("debe"))
		haber = redondear_importe(linea.get("haber"))

		if clave == "proveedores":
			esperado_proveedores += haber - debe
			if cuenta:
				cuenta_proveedores_partida = cuenta
		elif clave in SENTIDO_IMPUESTOS and cuenta:
			sentido = SENTIDO_IMPUESTOS[clave]
			if cuenta not in impuestos_por_cuenta:
				impuestos_por_cuenta[cuenta] = {
					"conceptos": [],
					"sentidos": set(),
					"neto_debe": CERO,
				}
			if concepto not in impuestos_por_cuenta[cuenta]["conceptos"]:
				impuestos_por_cuenta[cuenta]["conceptos"].append(concepto)
			impuestos_por_cuenta[cuenta]["sentidos"].add(sentido)
			impuestos_por_cuenta[cuenta]["neto_debe"] += debe - haber

	cuenta_cxp = _texto_limpio(credit_to) or cuenta_proveedores_partida
	if cuenta_cxp:
		abono_gl = CERO
		for entry in entradas:
			if _texto_limpio(entry.get("account")) == cuenta_cxp:
				debe_gl = redondear_importe(entry.get("debit"))
				haber_gl = redondear_importe(entry.get("credit"))
				abono_gl += haber_gl - debe_gl
		if abono_gl != esperado_proveedores:
			problemas.append(
				f"La factura abona a Proveedores {fmt(abono_gl)} y el DTE dice {fmt(esperado_proveedores)}."
			)

	for cuenta, info in impuestos_por_cuenta.items():
		neto_gl = CERO
		for entry in entradas:
			if _texto_limpio(entry.get("account")) == cuenta:
				debe_gl = redondear_importe(entry.get("debit"))
				haber_gl = redondear_importe(entry.get("credit"))
				neto_gl += debe_gl - haber_gl
		if neto_gl != info["neto_debe"]:
			solo_deduct = info["sentidos"] == {"Deduct"}
			actual_fmt = -neto_gl if solo_deduct else neto_gl
			esperado_fmt = -info["neto_debe"] if solo_deduct else info["neto_debe"]
			conceptos_texto = ", ".join(info["conceptos"])
			problemas.append(
				f"La factura registra {fmt(actual_fmt)} en «{conceptos_texto}» ({cuenta}) y el DTE dice "
				f"{fmt(esperado_fmt)}."
			)

	return problemas


def formatear_lista_problemas_html(problemas: Sequence[str], *, pie: str | None = None) -> str:
	"""Formatea una lista de problemas como ``<ul><li>...</li></ul>`` escapando HTML y un ``<p>`` opcional."""
	elementos = [f"<li>{html.escape(problema)}</li>" for problema in problemas if problema]
	partes: list[str] = []
	if elementos:
		partes.append(f"<ul>{''.join(elementos)}</ul>")
	if pie:
		partes.append(f"<p>{html.escape(pie)}</p>")
	return "".join(partes)


def formatear_mensaje_rechazo_contabilizacion(problemas: Sequence[str]) -> str:
	"""Arma el mensaje único de rechazo al intentar contabilizar una factura incoherente con su DTE."""
	return formatear_lista_problemas_html(problemas, pie=MENSAJE_PIE_NO_CONTABILIZO)


def normalizar_lista_dtes_lote(
	dtes: list[Any] | str,
	*,
	max_por_tanda: int = MAX_DTE_POR_TANDA,
) -> list[str]:
	"""Valida la lista de nombres de DTE para el lote, impone el tope y deduplica preservando el orden."""
	if isinstance(dtes, str):
		try:
			dtes = json.loads(dtes)
		except json.JSONDecodeError as exc:
			raise ErrorLoteFactura("La lista de DTE no es válida.") from exc

	if not isinstance(dtes, list):
		raise ErrorLoteFactura("Debe enviar una lista de DTE.")

	if len(dtes) > max_por_tanda:
		raise ErrorLoteFactura(f"Cada envío admite hasta {max_por_tanda} DTE.")

	vistos: set[str] = set()
	unicos: list[str] = []
	for idx, elemento in enumerate(dtes, start=1):
		if not isinstance(elemento, str) or not elemento.strip():
			raise ErrorLoteFactura(f"El elemento {idx} del lote no indica un DTE válido.")
		nombre = elemento.strip()
		if nombre not in vistos:
			vistos.add(nombre)
			unicos.append(nombre)

	return unicos


def _tiene_advertencias(advertencias: str | Sequence[str] | None) -> bool:
	if advertencias is None:
		return False
	if isinstance(advertencias, str):
		return bool(advertencias.strip())
	return any(_texto_limpio(item) for item in advertencias)


def motivo_no_elegible(
	*,
	estado: str,
	factura_compra: str | None = None,
	factura_docstatus: int | None = None,
	periodo: str | None = None,
	estado_periodo: str | None = None,
	titulo_periodo: str | None = None,
	advertencias: str | Sequence[str] | None = None,
	clasificada: bool = True,
	partida: Mapping[str, Any] | None = None,
) -> str | None:
	"""Evalúa si un DTE es elegible para aprobación en lote y devuelve ``None`` o el motivo en español.

	Orden de comprobaciones (la primera que falle da el motivo):
	1. Estado del DTE (y factura en borrador si está en «Aprobado»).
	2. Período editable (mensaje de ``validar_periodo_editable``).
	3. Advertencias del DTE.
	4. Clasificación para los anexos del F-07.
	5. Partida de KF-10.1 (debe estar ``cuadrada`` y sin ``avisos``).
	"""
	estado_limpio = _texto_limpio(estado)
	if estado_limpio == ESTADO_CONTABILIZADO:
		return _("Ya está contabilizado.")
	if estado_limpio == ESTADO_DESCARTADO:
		return _("Está descartado.")
	if estado_limpio == ESTADO_APROBADO:
		if not _texto_limpio(factura_compra) or factura_docstatus != 0:
			return _("Está en «Aprobado» pero no tiene una factura de compra en borrador.")
	elif estado_limpio not in ESTADOS_POR_REVISAR:
		return _("El estado «{0}» no es elegible para aprobar en lote.").format(estado_limpio)

	if periodo and estado_periodo:
		try:
			validar_periodo_editable(periodo, estado_periodo, titulo_periodo)
		except ErrorTransicionDTE as exc:
			return str(exc)

	if _tiene_advertencias(advertencias):
		return _("Tiene advertencias; revíselo y apruébelo de uno en uno.")

	if not clasificada:
		return mensaje_lote_sin_clasificar()

	if partida is None:
		return _("No se pudo calcular la partida del DTE.")

	if partida.get("estado") != ESTADO_CUADRADA:
		problemas = [_texto_limpio(p) for p in (partida.get("problemas") or ()) if _texto_limpio(p)]
		if problemas:
			return " ".join(problemas)
		return _("La partida del DTE no está cuadrada.")

	avisos = [_texto_limpio(a) for a in (partida.get("avisos") or ()) if _texto_limpio(a)]
	if avisos:
		mensaje_gasto = _(
			"El gasto iría a «Gastos por clasificar»; asigne la cuenta de gasto al proveedor o apruébelo de uno en uno."
		)
		traducidos = [mensaje_gasto if aviso == MENSAJE_GASTO_POR_CLASIFICAR else aviso for aviso in avisos]
		return " ".join(traducidos)

	return None
