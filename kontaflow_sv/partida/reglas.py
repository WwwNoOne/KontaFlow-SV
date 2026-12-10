"""Reglas puras para construir y validar la partida contable propuesta de un DTE de compra (KF-10.1).

No accede a la base de datos: recibe importes ``Decimal`` y cuentas ya resueltas para que tanto la
vista previa (KF-10.1) como la creación de la factura de compra en borrador (KF-10.2) reutilicen
las mismas reglas.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from kontaflow_sv.configuracion.cuentas_enlace import PAPELES_POR_CLAVE
from kontaflow_sv.ingesta.catalogos import TRIBUTOS_INFORMATIVOS, TRIBUTOS_RESUMEN
from kontaflow_sv.ingesta.dte_compra import TIPO_FSE
from kontaflow_sv.libro_compras.signos import signo
from kontaflow_sv.proveedores.reglas import resolver_cuenta_gasto_proveedor

CENTAVO = Decimal("0.01")
CERO = Decimal("0.00")

ESTADO_CUADRADA = "cuadrada"
ESTADO_DESCUADRADA = "descuadrada"
ESTADO_INCOMPLETA = "incompleta"

# Nombres legibles para los códigos de la sección 1 de CAT-015 cuando el DTE no trae descripción.
NOMBRES_TRIBUTOS_RESUMEN: dict[str, str] = {
	"C3": "Impuesto ad-valorem",
	"59": "Turismo (5 %)",
	"71": "Turismo (hospedaje)",
	"D1": "FOVIAL",
	"C8": "COTRANS",
	"D5": "Otras tasas casos especiales",
	"D4": "Otros impuestos casos especiales",
}

MENSAJE_SIN_PROVEEDOR = (
	"El DTE no tiene proveedor enlazado. Se usa «Gastos por clasificar» para el gasto "
	"y la cuenta de proveedores por defecto de la empresa."
)
MENSAJE_GASTO_POR_CLASIFICAR = (
	"La cuenta de gasto es «Gastos por clasificar» porque el proveedor no tiene cuenta asignada "
	"para esta empresa."
)


def redondear_importe(valor: Any) -> Decimal:
	"""Convierte un importe a ``Decimal`` y lo redondea a 2 decimales con ``ROUND_HALF_UP``."""
	if valor is None or valor == "":
		return CERO
	if isinstance(valor, Decimal):
		numero = valor
	else:
		numero = Decimal(str(valor))
	redondeado = numero.quantize(CENTAVO, rounding=ROUND_HALF_UP)
	return CERO if redondeado == 0 else redondeado


def _formatear_por_defecto(valor: Decimal) -> str:
	return f"{redondear_importe(valor):.2f}"


def _texto_limpio(valor: Any) -> str:
	if valor is None:
		return ""
	return str(valor).strip()


def resolver_cuenta_gasto(
	cuenta_proveedor: str | None,
	cuenta_por_clasificar: str | None,
	*,
	tiene_proveedor: bool = True,
) -> dict[str, Any]:
	"""Punto de enganche único para resolver la cuenta de gasto de una compra.

	Actualmente aplica la prioridad de KF-09 (cuenta del proveedor para la empresa y, si no tiene,
	«Gastos por clasificar» de la empresa). En fases posteriores (KF-22 precedentes e IA) este es el
	único punto donde se integrarán las sugerencias de cuenta de gasto.
	"""
	if not tiene_proveedor:
		return resolver_cuenta_gasto_proveedor(None, cuenta_por_clasificar)
	return resolver_cuenta_gasto_proveedor(cuenta_proveedor, cuenta_por_clasificar)


def _concepto_tributo(codigo: str, descripcion: str | None) -> str:
	desc = _texto_limpio(descripcion)
	if desc:
		if codigo in desc:
			return desc
		return f"{desc} ({codigo})"
	nombre_catalogo = NOMBRES_TRIBUTOS_RESUMEN.get(codigo)
	if nombre_catalogo:
		return f"{nombre_catalogo} ({codigo})"
	return f"Tributo {codigo}"


def _mensaje_cuenta_faltante(clave_papel: str) -> str:
	etiqueta = PAPELES_POR_CLAVE[clave_papel].etiqueta
	return f"Falta la cuenta «{etiqueta}» de la empresa. Asígnela en Cuentas SV (alta de la empresa)."


def _agregar_linea(
	lineas: list[dict[str, Any]],
	papeles_faltantes: list[str],
	*,
	clave: str,
	concepto: str,
	cuenta: str | None,
	papel_faltante: str,
	importe_con_signo: Decimal,
	lado_natural: str,
) -> None:
	if importe_con_signo == CERO:
		return

	cuenta_limpia = _texto_limpio(cuenta) or None
	if cuenta_limpia is None and papel_faltante not in papeles_faltantes:
		papeles_faltantes.append(papel_faltante)

	monto = abs(importe_con_signo)
	if lado_natural == "debe":
		debe, haber = (monto, CERO) if importe_con_signo > 0 else (CERO, monto)
	else:
		debe, haber = (CERO, monto) if importe_con_signo > 0 else (monto, CERO)

	lineas.append(
		{
			"clave": clave,
			"concepto": concepto,
			"cuenta": cuenta_limpia,
			"debe": debe,
			"haber": haber,
		}
	)


def construir_partida_compra(
	tipo_dte: str,
	importes: Mapping[str, Any],
	tributos: Iterable[Mapping[str, Any]] = (),
	cuentas: Mapping[str, str | None] | None = None,
	*,
	origen_gasto: str | None = None,
	tiene_proveedor: bool = True,
	formatear_importe: Callable[[Decimal], str] | None = None,
) -> dict[str, Any]:
	"""Construye la partida propuesta y su diagnóstico para un DTE de compra.

	Parámetros:
	- ``tipo_dte``: ``"03"``, ``"05"``, ``"06"`` o ``"14"``.
	- ``importes``: diccionario con los importes del resumen del DTE (``sub_total``, ``iva``,
	  ``iva_percibido``, ``iva_retenido``, ``retencion_renta``, ``monto_total_operacion``,
	  ``total_no_gravado``, ``total_pagar``).
	- ``tributos``: filas de la tabla ``tributos`` (``codigo``, ``descripcion``, ``valor``).
	- ``cuentas``: diccionario con las cuentas ya resueltas: ``gasto``, ``iva_credito``,
	  ``iva_percibido``, ``proveedores``, ``retencion_iva_por_pagar``, ``retencion_renta_por_pagar``.
	- ``origen_gasto``: ``"proveedor"``, ``"por_clasificar"`` o ``None``.
	- ``tiene_proveedor``: ``False`` si el DTE no tiene ``Supplier`` enlazado.
	- ``formatear_importe``: función opcional para dar formato a las cifras en los mensajes.
	"""
	factor = signo(tipo_dte)
	fmt = formatear_importe or _formatear_por_defecto
	mapa_cuentas = dict(cuentas) if cuentas is not None else {}

	sub_total = redondear_importe(importes.get("sub_total"))
	iva = redondear_importe(importes.get("iva"))
	iva_percibido = redondear_importe(importes.get("iva_percibido"))
	iva_retenido = redondear_importe(importes.get("iva_retenido"))
	retencion_renta = redondear_importe(importes.get("retencion_renta"))
	monto_total_operacion = redondear_importe(importes.get("monto_total_operacion"))
	total_no_gravado = redondear_importe(importes.get("total_no_gravado"))
	total_pagar = redondear_importe(importes.get("total_pagar"))

	tributos_sumables: list[tuple[str, str, Decimal]] = []
	codigos_desconocidos: set[str] = set()
	for fila in tributos or ():
		codigo = _texto_limpio(fila.get("codigo"))
		if not codigo:
			continue
		if codigo in TRIBUTOS_INFORMATIVOS:
			continue
		if codigo not in TRIBUTOS_RESUMEN:
			codigos_desconocidos.add(codigo)
		if codigo == "20":
			continue
		valor = redondear_importe(fila.get("valor"))
		tributos_sumables.append((codigo, _concepto_tributo(codigo, fila.get("descripcion")), valor))

	cuenta_gasto = mapa_cuentas.get("gasto")
	lineas: list[dict[str, Any]] = []
	papeles_faltantes: list[str] = []

	_agregar_linea(
		lineas,
		papeles_faltantes,
		clave="gasto",
		concepto="Compra",
		cuenta=cuenta_gasto,
		papel_faltante="gastos_por_clasificar",
		importe_con_signo=sub_total * factor,
		lado_natural="debe",
	)

	for codigo, concepto, valor in tributos_sumables:
		_agregar_linea(
			lineas,
			papeles_faltantes,
			clave=f"tributo_{codigo}",
			concepto=concepto,
			cuenta=cuenta_gasto,
			papel_faltante="gastos_por_clasificar",
			importe_con_signo=valor * factor,
			lado_natural="debe",
		)

	_agregar_linea(
		lineas,
		papeles_faltantes,
		clave="iva_credito",
		concepto=PAPELES_POR_CLAVE["iva_credito"].etiqueta,
		cuenta=mapa_cuentas.get("iva_credito"),
		papel_faltante="iva_credito",
		importe_con_signo=iva * factor,
		lado_natural="debe",
	)

	_agregar_linea(
		lineas,
		papeles_faltantes,
		clave="iva_percibido",
		concepto=PAPELES_POR_CLAVE["iva_percibido"].etiqueta,
		cuenta=mapa_cuentas.get("iva_percibido"),
		papel_faltante="iva_percibido",
		importe_con_signo=iva_percibido * factor,
		lado_natural="debe",
	)

	_agregar_linea(
		lineas,
		papeles_faltantes,
		clave="no_gravado",
		concepto="No gravado",
		cuenta=cuenta_gasto,
		papel_faltante="gastos_por_clasificar",
		importe_con_signo=total_no_gravado * factor,
		lado_natural="debe",
	)

	_agregar_linea(
		lineas,
		papeles_faltantes,
		clave="proveedores",
		concepto=PAPELES_POR_CLAVE["proveedores"].etiqueta,
		cuenta=mapa_cuentas.get("proveedores"),
		papel_faltante="proveedores",
		importe_con_signo=total_pagar * factor,
		lado_natural="haber",
	)

	_agregar_linea(
		lineas,
		papeles_faltantes,
		clave="retencion_iva_por_pagar",
		concepto=PAPELES_POR_CLAVE["retencion_iva_por_pagar"].etiqueta,
		cuenta=mapa_cuentas.get("retencion_iva_por_pagar"),
		papel_faltante="retencion_iva_por_pagar",
		importe_con_signo=iva_retenido * factor,
		lado_natural="haber",
	)

	_agregar_linea(
		lineas,
		papeles_faltantes,
		clave="retencion_renta_por_pagar",
		concepto=PAPELES_POR_CLAVE["retencion_renta_por_pagar"].etiqueta,
		cuenta=mapa_cuentas.get("retencion_renta_por_pagar"),
		papel_faltante="retencion_renta_por_pagar",
		importe_con_signo=retencion_renta * factor,
		lado_natural="haber",
	)

	total_debe = sum((linea["debe"] for linea in lineas), CERO)
	total_haber = sum((linea["haber"] for linea in lineas), CERO)

	problemas_identidad: list[str] = []
	suma_otros_tributos = sum((valor for _, _, valor in tributos_sumables), CERO)
	if tipo_dte == TIPO_FSE:
		esperado_pagar = sub_total + suma_otros_tributos - retencion_renta
		if total_pagar != esperado_pagar:
			if suma_otros_tributos != CERO:
				problemas_identidad.append(
					f"El total a pagar del DTE ({fmt(total_pagar)}) no coincide con "
					f"el subtotal más los demás tributos menos la retención de renta ({fmt(esperado_pagar)})."
				)
			else:
				problemas_identidad.append(
					f"El total a pagar del DTE ({fmt(total_pagar)}) no coincide con "
					f"el subtotal menos la retención de renta ({fmt(esperado_pagar)})."
				)
	else:
		esperado_monto = sub_total + iva + suma_otros_tributos
		if monto_total_operacion != esperado_monto:
			problemas_identidad.append(
				f"El monto total de la operación del DTE ({fmt(monto_total_operacion)}) no coincide con "
				f"el subtotal más el IVA y los demás tributos ({fmt(esperado_monto)})."
			)
		esperado_pagar = (
			monto_total_operacion + iva_percibido - iva_retenido - retencion_renta + total_no_gravado
		)
		if total_pagar != esperado_pagar:
			problemas_identidad.append(
				f"El total a pagar del DTE ({fmt(total_pagar)}) no coincide con el monto total de la "
				f"operación más la percepción, menos las retenciones y más lo no gravado "
				f"({fmt(esperado_pagar)})."
			)

	debe_igual_haber = total_debe == total_haber
	cuadra = debe_igual_haber and not problemas_identidad
	completa = not papeles_faltantes

	problemas: list[str] = []
	if not debe_igual_haber:
		diferencia = abs(total_debe - total_haber)
		problemas.append(
			f"La partida no cuadra: Debe {fmt(total_debe)} y Haber {fmt(total_haber)} "
			f"(diferencia {fmt(diferencia)}). Revise el DTE antes de contabilizar."
		)
		problemas.extend(problemas_identidad)
	elif problemas_identidad:
		problemas.append(
			"La partida cuadra, pero no coincide al centavo con el DTE. Revise el DTE antes de contabilizar."
		)
		problemas.extend(problemas_identidad)

	for clave_papel in papeles_faltantes:
		problemas.append(_mensaje_cuenta_faltante(clave_papel))

	if not cuadra:
		estado = ESTADO_DESCUADRADA
	elif not completa:
		estado = ESTADO_INCOMPLETA
	else:
		estado = ESTADO_CUADRADA

	avisos: list[str] = []
	if not tiene_proveedor:
		avisos.append(MENSAJE_SIN_PROVEEDOR)
	elif origen_gasto == "por_clasificar":
		avisos.append(MENSAJE_GASTO_POR_CLASIFICAR)

	if codigos_desconocidos:
		lista_codigos = ", ".join(sorted(codigos_desconocidos))
		avisos.append(
			f"El DTE incluye tributos con código desconocido ({lista_codigos}), sumados a la cuenta de "
			"gasto. Verifique su clasificación."
		)

	return {
		"lineas": lineas,
		"total_debe": total_debe,
		"total_haber": total_haber,
		"cuadra": cuadra,
		"completa": completa,
		"estado": estado,
		"problemas": problemas,
		"avisos": avisos,
	}
