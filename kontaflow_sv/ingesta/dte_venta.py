"""Lectura y validación de DTE de venta (01 v2, 03 v3/v4, 05 v4, 06 v4 y 11 v3).

Este módulo no depende de Frappe: recibe el JSON tal como llegó y devuelve un diccionario
normalizado con la misma forma que ``parsear_dte_compra`` o lanza ``DTEInvalido``.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

from kontaflow_sv.ingesta.catalogos import TRIBUTOS_INFORMATIVOS
from kontaflow_sv.ingesta.dte_compra import (
	_ADVERTENCIA_SOBRE_DTE_JSON,
	_RE_CODIGO_GENERACION,
	DECIMALES_ITEM,
	DECIMALES_RESUMEN,
	LIMITE_IMPORTE,
	PERFILES,
	TIPO_DTE,
	TIPO_FSE,
	TOLERANCIA,
	DTEInvalido,
	PerfilVersion,
	_desenvolver,
	_documentos_relacionados,
	_entero,
	_fecha,
	_hora,
	_importe,
	_leer_sello,
	_objeto,
	_parte,
	_perfil_con_tipo,
	_resumen_fiscal,
	_texto,
	digitos,
	leer_json,
	normalizar_codigo_generacion,
)

DOCTYPE_DTE_VENTA = "KontaFlow DTE Venta"

TIPO_FE = "01"
TIPO_CCF = TIPO_DTE
TIPO_NC = "05"
TIPO_ND = "06"
TIPO_FEX = "11"

TIPOS_VENTA = (TIPO_FE, TIPO_CCF, TIPO_NC, TIPO_ND, TIPO_FEX)

MENSAJE_FSE_EN_VENTAS = "Es una factura de sujeto excluido (compra). Súbala en «Subir DTE de compra»."
ADVERTENCIA_VENTA_TERCERO = "Venta por cuenta de terceros: revise la partida antes de facturar."

_PERFILES_VENTA: dict[str, dict[int, PerfilVersion]] = {
	TIPO_FE: {
		2: replace(_perfil_con_tipo(TIPO_FE), version=2, clave_iva_percibido=None),
	},
	TIPO_CCF: PERFILES,
	TIPO_NC: {4: _perfil_con_tipo(TIPO_NC)},
	TIPO_ND: {4: _perfil_con_tipo(TIPO_ND)},
	TIPO_FEX: {
		3: replace(
			_perfil_con_tipo(TIPO_FEX),
			version=3,
			clave_iva_percibido=None,
			clave_iva_retenido=None,
		),
	},
}


def _codigo_item_sin_recortar(padre: dict, ruta: str) -> str | None:
	"""Conserva ``codigo`` tal como viene en el JSON, sin recortar espacios ni alterar mayúsculas."""
	valor = padre.get("codigo")
	if valor is None:
		return None
	if not isinstance(valor, str):
		raise DTEInvalido(f"{ruta}codigo debe ser texto")
	if len(valor) > 140:
		raise DTEInvalido(f"{ruta}codigo supera 140 caracteres")
	return valor


def _receptor_venta(datos: dict, perfil: PerfilVersion) -> dict | None:
	tipo = perfil.tipo_dte
	if tipo == TIPO_CCF:
		parte = _parte(datos, "receptor", perfil, clave_nit="nit")
		return {
			"tipo_documento": "36",
			"num_documento": parte["nit"],
			"nit": parte["nit"],
			"nrc": parte["nrc"],
			"nombre": parte["nombre"],
			"cod_pais": None,
			"nombre_pais": None,
			"tipo_persona": None,
		}

	if tipo in (TIPO_NC, TIPO_ND):
		obj = _objeto(datos, "receptor", "")
		parte = _parte(datos, "receptor", perfil, clave_nit="numDocumento")
		return {
			"tipo_documento": _texto(obj, "tipoDocumento", "receptor.", max_largo=2),
			"num_documento": parte["nit"],
			"nit": parte["nit"],
			"nrc": parte["nrc"],
			"nombre": parte["nombre"],
			"cod_pais": None,
			"nombre_pais": None,
			"tipo_persona": None,
		}

	if tipo == TIPO_FE:
		crudo = datos.get("receptor")
		if crudo is None:
			return None
		if not isinstance(crudo, dict):
			raise DTEInvalido("receptor debe ser un objeto o nulo")
		num_doc = _texto(crudo, "numDocumento", "receptor.", obligatorio=False, max_largo=30)
		return {
			"tipo_documento": _texto(crudo, "tipoDocumento", "receptor.", obligatorio=False, max_largo=2),
			"num_documento": num_doc,
			"nit": digitos(num_doc) if num_doc and len(digitos(num_doc)) in (9, 14) else None,
			"nrc": _texto(crudo, "nrc", "receptor.", obligatorio=False, max_largo=20),
			"nombre": _texto(
				crudo, "nombre", "receptor.", obligatorio=False, max_largo=perfil.max_nombre["receptor"]
			),
			"cod_pais": None,
			"nombre_pais": None,
			"tipo_persona": None,
		}

	# Tipo 11 (Factura de exportación)
	obj = _objeto(datos, "receptor", "")
	return {
		"tipo_documento": _texto(obj, "tipoDocumento", "receptor.", max_largo=2),
		"num_documento": _texto(obj, "numDocumento", "receptor.", max_largo=30),
		"nit": None,
		"nrc": None,
		"nombre": _texto(obj, "nombre", "receptor.", max_largo=perfil.max_nombre["receptor"]),
		"cod_pais": _texto(obj, "codPais", "receptor.", max_largo=10),
		"nombre_pais": _texto(obj, "nombrePais", "receptor.", max_largo=100),
		"tipo_persona": _entero(obj, "tipoPersona", "receptor."),
	}


def _condicion_operacion(res: dict) -> int | None:
	valor = _entero(res, "condicionOperacion", "resumen.", obligatorio=False)
	if valor is not None and valor not in (1, 2, 3):
		raise DTEInvalido(f"resumen.condicionOperacion debe ser 1, 2 o 3 (recibido: {valor!r})")
	return valor


def _leer_tributos_resumen(res: dict, perfil: PerfilVersion) -> list[dict]:
	lista = res.get("tributos")
	if lista is None:
		return []
	if not isinstance(lista, list):
		raise DTEInvalido("resumen.tributos debe ser una lista")
	tributos = []
	for pos, t in enumerate(lista, start=1):
		ruta = f"resumen.tributos[{pos}]."
		if not isinstance(t, dict):
			raise DTEInvalido(f"resumen.tributos[{pos}] no es un objeto")
		tributos.append(
			{
				"codigo": _texto(t, "codigo", ruta, max_largo=10),
				"descripcion": _texto(
					t, "descripcion", ruta, obligatorio=False, max_largo=perfil.max_descripcion_tributo
				),
				"valor": _importe(t, "valor", ruta, decimales=DECIMALES_RESUMEN, obligatorio=True),
			}
		)
	return tributos


def _resumen_fe(res: dict, items: list[dict], perfil: PerfilVersion) -> tuple[dict, list[dict], list[str]]:
	def imp(clave: str, **kw) -> Decimal:
		kw.setdefault("obligatorio", True)
		return _importe(res, clave, "resumen.", decimales=DECIMALES_RESUMEN, **kw)

	cero = Decimal(0)
	resumen = {
		"total_no_suj": imp("totalNoSuj"),
		"total_exenta": imp("totalExenta"),
		"total_gravada": imp("totalGravada"),
		"sub_total_ventas": imp("subTotalVentas"),
		"total_descuentos": imp("totalDescu"),
		"descu_gravada": imp("descuGravada"),
		"descu_exenta": imp("descuExenta"),
		"descu_no_suj": imp("descuNoSuj"),
		"sub_total": imp("subTotal"),
		"iva": imp("totalIva"),
		"iva_percibido": cero,
		"iva_retenido": imp("ivaRete"),
		"retencion_renta": cero,
		"flete": cero,
		"seguro": cero,
		"monto_total_operacion": imp("montoTotalOperacion"),
		"total_no_gravado": imp("totalNoGravado", permitir_negativo=True),
		"total_pagar": imp("totalPagar"),
		"condicion_operacion": _condicion_operacion(res),
	}
	tributos = _leer_tributos_resumen(res, perfil)

	for campo_item, campo_resumen, etiqueta in (
		("venta_gravada", "total_gravada", "totalGravada"),
		("venta_exenta", "total_exenta", "totalExenta"),
		("venta_no_suj", "total_no_suj", "totalNoSuj"),
	):
		suma = sum((i[campo_item] for i in items), cero)
		if abs(suma - resumen[campo_resumen]) > TOLERANCIA:
			raise DTEInvalido(
				f"resumen.{etiqueta} ({resumen[campo_resumen]}) no cuadra con la suma de los ítems ({suma})"
			)

	suma_iva_items = sum((i["iva_item"] for i in items), cero)
	if abs(suma_iva_items - resumen["iva"]) > TOLERANCIA:
		raise DTEInvalido(
			f"resumen.totalIva ({resumen['iva']}) no cuadra con la suma de ivaItem ({suma_iva_items})"
		)

	suma_tributos = sum(
		(t["valor"] for t in tributos if t["codigo"] not in TRIBUTOS_INFORMATIVOS),
		cero,
	)
	esperado = resumen["sub_total"] + suma_tributos
	if abs(esperado - resumen["monto_total_operacion"]) > TOLERANCIA:
		raise DTEInvalido(
			f"resumen.montoTotalOperacion ({resumen['monto_total_operacion']}) no cuadra con "
			f"subTotal más tributos ({esperado})"
		)

	advertencias: list[str] = []
	for campo_descu, campo_total, etiqueta_descu, etiqueta_total in (
		("descu_gravada", "total_gravada", "descuGravada", "totalGravada"),
		("descu_exenta", "total_exenta", "descuExenta", "totalExenta"),
		("descu_no_suj", "total_no_suj", "descuNoSuj", "totalNoSuj"),
	):
		if resumen[campo_descu] > resumen[campo_total]:
			advertencias.append(
				f"resumen.{etiqueta_descu} ({resumen[campo_descu]}) supera "
				f"resumen.{etiqueta_total} ({resumen[campo_total]}); la base neta queda negativa."
			)
	return resumen, tributos, advertencias


def _resumen_fex(res: dict, items: list[dict], perfil: PerfilVersion) -> tuple[dict, list[dict], list[str]]:
	def imp(clave: str, **kw) -> Decimal:
		kw.setdefault("obligatorio", True)
		return _importe(res, clave, "resumen.", decimales=DECIMALES_RESUMEN, **kw)

	cero = Decimal(0)
	total_gravada = imp("totalGravada")
	descu_gravada = imp("descuGravada")
	total_descu = imp("totalDescu")
	flete = imp("flete")
	seguro = imp("seguro")
	monto_total = imp("montoTotalOperacion")
	total_no_gravado = imp("totalNoGravado", permitir_negativo=True)
	total_pagar = imp("totalPagar")

	suma_gravada = sum((i["venta_gravada"] for i in items), cero)
	if abs(suma_gravada - total_gravada) > TOLERANCIA:
		raise DTEInvalido(
			f"resumen.totalGravada ({total_gravada}) no cuadra con la suma de los ítems ({suma_gravada})"
		)

	tributos = _leer_tributos_resumen(res, perfil)
	resumen = {
		"total_no_suj": cero,
		"total_exenta": cero,
		"total_gravada": total_gravada,
		"sub_total_ventas": total_gravada,
		"total_descuentos": total_descu,
		"descu_gravada": descu_gravada,
		"descu_exenta": cero,
		"descu_no_suj": cero,
		"sub_total": total_gravada - descu_gravada,
		"iva": cero,
		"iva_percibido": cero,
		"iva_retenido": cero,
		"retencion_renta": cero,
		"flete": flete,
		"seguro": seguro,
		"monto_total_operacion": monto_total,
		"total_no_gravado": total_no_gravado,
		"total_pagar": total_pagar,
		"condicion_operacion": _condicion_operacion(res),
	}
	return resumen, tributos, []


def _parsear_venta(datos: dict, perfil: PerfilVersion) -> dict:
	ident = _objeto(datos, "identificacion", "")
	tipo = perfil.tipo_dte
	es_fe = tipo == TIPO_FE
	es_nota = tipo in (TIPO_NC, TIPO_ND)
	es_fex = tipo == TIPO_FEX

	codigo = normalizar_codigo_generacion(_texto(ident, "codigoGeneracion", "identificacion."))
	if not _RE_CODIGO_GENERACION.match(codigo):
		raise DTEInvalido("identificacion.codigoGeneracion no es un UUID válido")
	numero_control = _texto(ident, "numeroControl", "identificacion.", max_largo=31)
	if not perfil.re_numero_control.match(numero_control):
		raise DTEInvalido(f"identificacion.numeroControl no tiene el formato {perfil.formato_numero_control}")
	fecha = _fecha(_texto(ident, "fecEmi", "identificacion."), "identificacion.fecEmi")
	hora = _hora(_texto(ident, "horEmi", "identificacion."), "identificacion.horEmi")
	moneda = _texto(ident, "tipoMoneda", "identificacion.", max_largo=3)
	if moneda != "USD":
		raise DTEInvalido(f"Solo se admite moneda USD (recibida: {moneda!r})")
	ambiente = _texto(ident, "ambiente", "identificacion.", max_largo=2)
	if ambiente not in ("00", "01"):
		raise DTEInvalido(f"identificacion.ambiente debe ser 00 o 01 (recibido: {ambiente!r})")

	sello = _leer_sello(datos)
	emisor = _parte(datos, "emisor", perfil)
	receptor = _receptor_venta(datos, perfil)
	relacionados = _documentos_relacionados(datos) if es_nota else []
	numeros_relacionados = (
		{ref["numeroDocumento"] for ref in datos["documentoRelacionado"]} if es_nota else set()
	)

	cuerpo = datos.get("cuerpoDocumento")
	if not isinstance(cuerpo, list) or not cuerpo:
		raise DTEInvalido("cuerpoDocumento debe ser una lista con al menos un ítem")
	if len(cuerpo) > 2000:
		raise DTEInvalido("cuerpoDocumento supera el máximo de 2000 ítems")

	items = []
	for pos, it in enumerate(cuerpo, start=1):
		ruta = f"cuerpoDocumento[{pos}]."
		if not isinstance(it, dict):
			raise DTEInvalido(f"cuerpoDocumento[{pos}] no es un objeto")
		tributos_item = it.get("tributos")
		if tributos_item is not None and (
			not isinstance(tributos_item, list) or not all(isinstance(t, str) for t in tributos_item)
		):
			raise DTEInvalido(f"{ruta}tributos debe ser una lista de códigos")

		num_item = _entero(it, "numItem", ruta)
		extras_item: dict = {}
		if es_nota:
			numero_documento = _texto(it, "numeroDocumento", ruta, max_largo=36)
			if it["numeroDocumento"] not in numeros_relacionados:
				raise DTEInvalido(
					f"El ítem {num_item} tiene numeroDocumento {it['numeroDocumento']!r} "
					"que no figura en documentoRelacionado"
				)
			extras_item["numero_documento"] = numero_documento
			for campo, clave in (
				("iva", "totalIva"),
				("iva_percibido", "ivaPerci"),
				("iva_retenido", "ivaRete"),
			):
				extras_item[campo] = _importe(it, clave, ruta, decimales=DECIMALES_ITEM, obligatorio=True)

		item = {
			"num_item": num_item,
			"tipo_item": _entero(it, "tipoItem", ruta),
			"codigo": _codigo_item_sin_recortar(it, ruta),
			"descripcion": _texto(it, "descripcion", ruta, max_largo=perfil.max_descripcion_item),
			"uni_medida": _entero(it, "uniMedida", ruta),
			"cantidad": _importe(
				it,
				"cantidad",
				ruta,
				decimales=DECIMALES_ITEM,
				obligatorio=True,
				positivo=True,
				limite=LIMITE_IMPORTE,
			),
			"precio_uni": _importe(
				it, "precioUni", ruta, decimales=DECIMALES_ITEM, obligatorio=True, limite=LIMITE_IMPORTE
			),
			"monto_descu": _importe(
				it,
				"montoDescu",
				ruta,
				decimales=DECIMALES_ITEM,
				obligatorio=es_fe or es_nota or es_fex,
				limite=LIMITE_IMPORTE,
			),
			"venta_no_suj": Decimal(0)
			if es_fex
			else _importe(it, "ventaNoSuj", ruta, decimales=DECIMALES_ITEM, obligatorio=es_fe or es_nota),
			"venta_exenta": Decimal(0)
			if es_fex
			else _importe(it, "ventaExenta", ruta, decimales=DECIMALES_ITEM, obligatorio=es_fe or es_nota),
			"venta_gravada": _importe(
				it, "ventaGravada", ruta, decimales=DECIMALES_ITEM, obligatorio=es_fe or es_nota or es_fex
			),
			"no_gravado": _importe(
				it,
				"noGravado",
				ruta,
				decimales=DECIMALES_ITEM,
				permitir_negativo=True,
				obligatorio=es_fe or es_nota or es_fex,
			),
			"tributos": ",".join(tributos_item or []),
			**extras_item,
		}
		if es_fe:
			item["iva_item"] = _importe(it, "ivaItem", ruta, decimales=DECIMALES_ITEM, obligatorio=True)
		items.append(item)

	numeros = [i["num_item"] for i in items]
	if len(set(numeros)) != len(numeros):
		raise DTEInvalido("cuerpoDocumento tiene números de ítem repetidos")

	res = _objeto(datos, "resumen", "")
	if es_fe:
		resumen, tributos, advertencias = _resumen_fe(res, items, perfil)
	elif es_fex:
		resumen, tributos, advertencias = _resumen_fex(res, items, perfil)
	else:
		resumen, tributos, advertencias = _resumen_fiscal(res, items, perfil)
		resumen["flete"] = Decimal(0)
		resumen["seguro"] = Decimal(0)
		resumen["condicion_operacion"] = _condicion_operacion(res)

	if datos.get("ventaTercero") is not None:
		advertencias.append(ADVERTENCIA_VENTA_TERCERO)

	return {
		"identificacion": {
			"codigo_generacion": codigo,
			"numero_control": numero_control,
			"sello_recibido": sello,
			"fecha_emision": fecha,
			"hora_emision": hora,
			"tipo_dte": perfil.tipo_dte,
			"version": perfil.version,
			"moneda": moneda,
			"ambiente": ambiente,
		},
		"emisor": emisor,
		"receptor": receptor,
		"resumen": resumen,
		"items": items,
		"tributos": tributos,
		"documentos_relacionados": relacionados,
		"advertencias": advertencias,
	}


def parsear_dte_venta(crudo) -> dict:
	"""Valida y normaliza un DTE de venta (01 v2, 03 v3/v4, 05 v4, 06 v4 o 11 v3)."""
	datos, sobre = _desenvolver(leer_json(crudo))
	ident = _objeto(datos, "identificacion", "")
	tipo = ident.get("tipoDte")
	if tipo is None:
		# Un evento de invalidación o contingencia tiene ``identificacion`` sin ``tipoDte``:
		# no es un DTE. Se rechaza con el mismo mensaje del parser de compras para no-DTE.
		raise DTEInvalido("Falta identificacion o no es un objeto")
	if tipo == TIPO_FSE:
		raise DTEInvalido(MENSAJE_FSE_EN_VENTAS)
	version = ident.get("version")
	perfiles = _PERFILES_VENTA.get(tipo) if isinstance(tipo, str) else None
	perfil = perfiles.get(version) if perfiles is not None and type(version) is int else None
	if perfil is None:
		raise DTEInvalido(f"Tipo de DTE no admitido en ventas: {tipo} versión {version}.")

	resultado = _parsear_venta(datos, perfil)
	if sobre is not None:
		if resultado["identificacion"]["sello_recibido"] is None:
			resultado["identificacion"]["sello_recibido"] = _leer_sello(sobre)
		resultado["advertencias"].append(_ADVERTENCIA_SOBRE_DTE_JSON)
	return resultado
