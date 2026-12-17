"""Constructores de DTE de venta ficticios para pruebas (01 v2, 03 v3/v4, 05 v4, 06 v4 y 11 v3).

Ningún dato corresponde a una persona o empresa real.
"""

from __future__ import annotations

import copy
from decimal import Decimal

from kontaflow_sv.clientes.reglas import CLAVE_CONSUMIDOR_FINAL
from kontaflow_sv.tests.utilidades import (
	ELIMINAR,
	NIT_EMPRESA_A,
	a_json,
	base_ccf,
	codigo,
)

NIT_CLIENTE = "00000000000004"
NIT_CLIENTE_2 = "00000000000005"
DUI_CLIENTE = "00000004-5"
DOC_EXTRANJERO = "US-TAX-998877"

# Claves normalizadas (``kf_documento_normalizado``) de los clientes ficticios que crean los constructores
# de este módulo. Las clases de integración las registran en el fixture para borrar esos clientes aunque
# sus DTE se hayan borrado antes de la limpieza final (si no, el cliente queda y rompe otras pruebas).
CLAVES_CLIENTES_PRUEBA = (
	NIT_CLIENTE,
	NIT_CLIENTE_2,
	DUI_CLIENTE.replace("-", ""),
	CLAVE_CONSUMIDOR_FINAL,
	f"EXT-9450-{DOC_EXTRANJERO.replace('-', '')}",
)

D = Decimal


def _aplicar_cambios(datos: dict, cambios: dict) -> dict:
	for ruta, valor in cambios.items():
		partes = ruta.split(".")
		destino = datos
		for p in partes[:-1]:
			destino = destino[int(p)] if isinstance(destino, list) else destino[p]
		ultima = int(partes[-1]) if isinstance(destino, list) else partes[-1]
		if valor is ELIMINAR:
			del destino[ultima]
		else:
			destino[ultima] = valor
	return datos


def _emisor_venta_v4(emisor_nit: str) -> dict:
	return {
		"nit": emisor_nit,
		"nrc": "200002",
		"nombre": "EMPRESA DE PRUEBA, S.A. DE C.V.",
		"codActividad": "62020",
		"descActividad": "Actividad ficticia de prueba",
		"nombreComercial": "EMPRESA PRUEBA",
		"direccion": {
			"departamento": "06",
			"municipio": "23",
			"distrito": "14",
			"complemento": "Avenida ficticia 456",
		},
		"telefono": "22221111",
		"correo": "empresa@example.com",
		"codEstable": "M001",
		"codPuntoVenta": "P001",
	}


def construir_fe_v2(
	n: int = 1,
	emisor_nit: str = NIT_EMPRESA_A,
	*,
	receptor: dict | None = "default",
	fecha: str = "2026-09-04",
	**cambios,
) -> str:
	"""Factura de consumidor final (tipo 01, versión 2). Precios con IVA incluido."""
	if receptor == "default":
		receptor_obj = {
			"tipoDocumento": "13",
			"numDocumento": DUI_CLIENTE,
			"nrc": None,
			"nombre": "CLIENTE CONSUMIDOR DE PRUEBA",
			"codActividad": None,
			"descActividad": None,
			"direccion": {
				"departamento": "06",
				"municipio": "23",
				"distrito": "14",
				"complemento": "Calle cliente 123",
			},
			"telefono": "22223333",
			"correo": "cliente@example.com",
		}
	else:
		receptor_obj = copy.deepcopy(receptor)

	doc = {
		"identificacion": {
			"version": 2,
			"ambiente": "00",
			"tipoDte": "01",
			"numeroControl": f"DTE-01-M001P001-{n:015d}",
			"codigoGeneracion": codigo(n),
			"tipoModelo": 1,
			"tipoOperacion": 1,
			"tipoContingencia": None,
			"motivoContin": None,
			"fecEmi": fecha,
			"horEmi": "10:30:00",
			"tipoMoneda": "USD",
		},
		"documentoRelacionado": None,
		"emisor": _emisor_venta_v4(emisor_nit),
		"receptor": receptor_obj,
		"otrosDocumentos": None,
		"ventaTercero": None,
		"cuerpoDocumento": [
			{
				"numItem": 1,
				"tipoItem": 1,
				"numeroDocumento": None,
				"cantidad": D("2"),
				"codigo": "PROD-001",
				"codTributo": None,
				"uniMedida": 59,
				"descripcion": "Artículo de prueba con IVA incluido",
				"precioUni": D("11.30"),
				"montoDescu": D("0"),
				"ventaNoSuj": D("0"),
				"ventaExenta": D("0"),
				"ventaGravada": D("22.60"),
				"tributos": None,
				"psv": D("0"),
				"noGravado": D("0"),
				"ivaItem": D("2.60"),
			},
			{
				"numItem": 2,
				"tipoItem": 1,
				"numeroDocumento": None,
				"cantidad": D("1"),
				"codigo": "srv-ABC",
				"codTributo": None,
				"uniMedida": 59,
				"descripcion": "Servicio de prueba con IVA incluido",
				"precioUni": D("5.65"),
				"montoDescu": D("0"),
				"ventaNoSuj": D("0"),
				"ventaExenta": D("0"),
				"ventaGravada": D("5.65"),
				"tributos": None,
				"psv": D("0"),
				"noGravado": D("0"),
				"ivaItem": D("0.65"),
			},
		],
		"resumen": {
			"totalNoSuj": D("0"),
			"totalExenta": D("0"),
			"totalGravada": D("28.25"),
			"subTotalVentas": D("28.25"),
			"descuNoSuj": D("0"),
			"descuExenta": D("0"),
			"descuGravada": D("0"),
			"porcentajeDescuento": D("0"),
			"totalDescu": D("0"),
			"tributos": None,
			"subTotal": D("28.25"),
			"ivaRete": D("0"),
			"totalNoGravado": D("0"),
			"montoTotalOperacion": D("28.25"),
			"totalPagar": D("28.25"),
			"totalLetras": "VEINTIOCHO 25/100 DÓLARES",
			"totalIva": D("3.25"),
			"saldoFavor": D("0"),
			"condicionOperacion": 1,
			"pagos": None,
			"numPagoElectronico": None,
			"observaciones": None,
		},
		"apendice": None,
		"selloRecibido": "2026ABCDEF0123456789ABCDEF0123456789ABCD",
	}
	return a_json(_aplicar_cambios(doc, cambios))


def construir_ccf_venta(
	n: int = 1,
	emisor_nit: str = NIT_EMPRESA_A,
	*,
	receptor_nit: str = NIT_CLIENTE,
	version_dte: int = 4,
	fecha: str = "2026-09-04",
	**cambios,
) -> str:
	"""CCF de venta (tipo 03, versión 3 o 4)."""
	doc = copy.deepcopy(base_ccf(n, receptor_nit))
	doc["identificacion"]["fecEmi"] = fecha
	doc["emisor"]["nit"] = emisor_nit
	doc["emisor"]["nrc"] = "200002"
	doc["emisor"]["nombre"] = "EMPRESA DE PRUEBA, S.A. DE C.V."
	doc["receptor"]["nit"] = receptor_nit
	doc["receptor"]["nrc"] = "300003"
	doc["receptor"]["nombre"] = "CLIENTE CONTRIBUYENTE, S.A. DE C.V."
	if version_dte == 4:
		doc["identificacion"]["version"] = 4
		for clave in ("codEstableMH", "codPuntoVentaMH", "tipoEstablecimiento"):
			del doc["emisor"][clave]
		del doc["extension"]
		for parte in ("emisor", "receptor"):
			doc[parte]["direccion"]["distrito"] = "14"
			doc[parte]["direccion"]["departamento"] = "06"
			doc[parte]["direccion"]["municipio"] = "23"
		resumen = doc["resumen"]
		resumen["ivaPerci"] = resumen.pop("ivaPerci1")
		resumen["ivaRete"] = resumen.pop("ivaRete1")
		del resumen["reteRenta"]
		resumen["observaciones"] = None
	elif version_dte != 3:
		raise ValueError(f"version_dte debe ser 3 o 4 (recibida: {version_dte})")
	return a_json(_aplicar_cambios(doc, cambios))


def _construir_nota_venta(
	tipo: str,
	n: int,
	emisor_nit: str,
	*,
	receptor_nit: str = NIT_CLIENTE,
	fecha: str = "2026-09-04",
	**cambios,
) -> str:
	codigo_relacionado = codigo(500 + n)
	emisor = _emisor_venta_v4(emisor_nit)
	del emisor["codEstable"], emisor["codPuntoVenta"]
	doc = {
		"identificacion": {
			"version": 4,
			"ambiente": "00",
			"tipoDte": tipo,
			"numeroControl": f"DTE-{tipo}-M001P001-{n:015d}",
			"codigoGeneracion": codigo(n),
			"tipoModelo": 1,
			"tipoOperacion": 1,
			"tipoContingencia": None,
			"motivoContin": None,
			"fecEmi": fecha,
			"horEmi": "10:30:00",
			"tipoMoneda": "USD",
			"fusion": None,
		},
		"documentoRelacionado": [
			{
				"tipoDocumento": "03",
				"tipoGeneracion": 2,
				"numeroDocumento": codigo_relacionado,
				"fechaEmision": min(fecha, "2026-09-01"),
			}
		],
		"emisor": emisor,
		"receptor": {
			"tipoDocumento": "36",
			"numDocumento": receptor_nit,
			"nrc": "300003",
			"nombre": "CLIENTE CONTRIBUYENTE, S.A. DE C.V.",
			"codActividad": "62020",
			"descActividad": "Actividad ficticia de prueba",
			"nombreComercial": "CLIENTE PRUEBA",
			"direccion": {
				"departamento": "06",
				"municipio": "23",
				"distrito": "14",
				"complemento": "Calle cliente 456",
			},
			"telefono": "22224444",
			"correo": "cliente@example.com",
		},
		"ventaTercero": None,
		"cuerpoDocumento": [
			{
				"numItem": 1,
				"tipoItem": 1,
				"numeroDocumento": codigo_relacionado,
				"cantidad": D("1"),
				"codigo": "NC-01",
				"codTributo": None,
				"uniMedida": 59,
				"descripcion": "Ajuste de prueba en venta",
				"precioUni": D("100.00"),
				"montoDescu": D("0"),
				"ventaNoSuj": D("0"),
				"ventaExenta": D("0"),
				"ventaGravada": D("100.00"),
				"tributos": ["20"],
				"noGravado": D("0"),
				"ivaPerci": D("0"),
				"ivaRete": D("0"),
				"totalIva": D("13.00"),
			}
		],
		"resumen": {
			"totalNoSuj": D("0"),
			"totalExenta": D("0"),
			"totalGravada": D("100.00"),
			"subTotalVentas": D("100.00"),
			"totalDescu": D("0"),
			"tributos": [
				{"codigo": "20", "descripcion": "Impuesto al Valor Agregado 13%", "valor": D("13.00")}
			],
			"totalIva": D("13.00"),
			"ivaPerci": D("0"),
			"ivaRete": D("0"),
			"codigoRetencionMH": None,
			"montoTotalOperacion": D("113.00"),
			"totalNoGravado": D("0"),
			"totalPagar": D("113.00"),
			"totalLetras": "CIENTO TRECE 00/100 DÓLARES",
			"condicionOperacion": 1,
			"observaciones": None,
			**({"numPagoElectronico": None} if tipo == "06" else {}),
		},
		"apendice": None,
		"selloRecibido": "2026ABCDEF0123456789ABCDEF0123456789ABCD",
	}
	return a_json(_aplicar_cambios(doc, cambios))


def construir_nc_venta(
	n: int = 1,
	emisor_nit: str = NIT_EMPRESA_A,
	*,
	receptor_nit: str = NIT_CLIENTE,
	fecha: str = "2026-09-04",
	**cambios,
) -> str:
	"""Nota de crédito de venta (tipo 05, versión 4)."""
	return _construir_nota_venta("05", n, emisor_nit, receptor_nit=receptor_nit, fecha=fecha, **cambios)


def construir_nd_venta(
	n: int = 2,
	emisor_nit: str = NIT_EMPRESA_A,
	*,
	receptor_nit: str = NIT_CLIENTE,
	fecha: str = "2026-09-04",
	**cambios,
) -> str:
	"""Nota de débito de venta (tipo 06, versión 4)."""
	return _construir_nota_venta("06", n, emisor_nit, receptor_nit=receptor_nit, fecha=fecha, **cambios)


def construir_fex_v3(
	n: int = 1,
	emisor_nit: str = NIT_EMPRESA_A,
	*,
	num_documento: str = DOC_EXTRANJERO,
	cod_pais: str = "9450",
	nombre_pais: str = "ESTADOS UNIDOS",
	fecha: str = "2026-09-04",
	flete: Decimal | None = None,
	seguro: Decimal | None = None,
	**cambios,
) -> str:
	"""Factura de exportación (tipo 11, versión 3). Sin IVA, con flete y seguro."""
	flete = D("50.00") if flete is None else flete
	seguro = D("25.00") if seguro is None else seguro
	emisor = _emisor_venta_v4(emisor_nit)
	emisor.update(
		{
			"tipoItemExpor": 1,
			"recintoFiscal": "01",
			"regimen": "EX-1.1000.000",
			"tipoRegimen": None,
		}
	)
	gravada = D("200.00")
	monto = gravada + flete + seguro
	doc = {
		"identificacion": {
			"version": 3,
			"ambiente": "00",
			"tipoDte": "11",
			"numeroControl": f"DTE-11-M001P001-{n:015d}",
			"codigoGeneracion": codigo(n),
			"tipoModelo": 1,
			"tipoOperacion": 1,
			"tipoContingencia": None,
			"motivoContin": None,
			"fecEmi": fecha,
			"horEmi": "10:30:00",
			"tipoMoneda": "USD",
		},
		"documentoRelacionado": None,
		"emisor": emisor,
		"receptor": {
			"nombre": "EXTRANJERO DE PRUEBA INC.",
			"tipoDocumento": "37",
			"numDocumento": num_documento,
			"nombreComercial": "EXTRANJERO PRUEBA",
			"codPais": cod_pais,
			"nombrePais": nombre_pais,
			"complemento": "100 Main St, Miami, FL",
			"tipoPersona": 2,
			"descActividad": "Comercio exterior",
			"telefono": "3055550100",
			"correo": "export@example.com",
		},
		"otrosDocumentos": None,
		"ventaTercero": None,
		"compraTercero": None,
		"cuerpoDocumento": [
			{
				"numItem": 1,
				"tipoItem": 1,
				"numeroDocumento": None,
				"cantidad": D("4"),
				"codigo": "EXP-01",
				"codTributo": None,
				"uniMedida": 59,
				"descripcion": "Mercadería de exportación de prueba",
				"precioUni": D("50.00"),
				"montoDescu": D("0"),
				"ventaGravada": gravada,
				"tributos": None,
				"noGravado": D("0"),
			}
		],
		"resumen": {
			"totalGravada": gravada,
			"descuGravada": D("0"),
			"porcentajeDescuento": D("0"),
			"totalDescu": D("0"),
			"tributos": None,
			"seguro": seguro,
			"flete": flete,
			"montoTotalOperacion": monto,
			"totalNoGravado": D("0"),
			"totalNoOnerosas": D("0"),
			"totalPagar": monto,
			"totalLetras": "DOSCIENTOS SETENTA Y CINCO 00/100 DÓLARES",
			"saldoFavor": D("0"),
			"condicionOperacion": 1,
			"pagos": None,
			"codIncoterms": "01",
			"descIncoterms": "EXW-En fabrica",
			"numPagoElectronico": None,
			"observaciones": None,
		},
		"apendice": None,
		"selloRecibido": "2026ABCDEF0123456789ABCDEF0123456789ABCD",
	}
	return a_json(_aplicar_cambios(doc, cambios))


def construir_ccf_venta_con_percepcion_y_retenciones(
	n: int = 102,
	emisor_nit: str = NIT_EMPRESA_A,
	*,
	receptor_nit: str = NIT_CLIENTE,
	fecha: str = "2026-09-05",
	**cambios,
) -> str:
	"""CCF v3 de venta coherente al centavo con percepción 1 %, retención IVA 1 % y renta retenida."""
	base_cambios = {
		"cuerpoDocumento": [
			{
				"numItem": 1,
				"tipoItem": 1,
				"codigo": "A-1",
				"descripcion": "Servicio gravado de prueba",
				"cantidad": D("1"),
				"uniMedida": 59,
				"precioUni": D("200.00"),
				"montoDescu": D("0"),
				"ventaNoSuj": D("0"),
				"ventaExenta": D("0"),
				"ventaGravada": D("200.00"),
				"tributos": ["20"],
				"noGravado": D("0"),
				"psv": D("0"),
				"numeroDocumento": None,
				"codTributo": None,
			}
		],
		"resumen.totalGravada": D("200.00"),
		"resumen.subTotalVentas": D("200.00"),
		"resumen.subTotal": D("200.00"),
		"resumen.tributos": [
			{"codigo": "20", "descripcion": "Impuesto al Valor Agregado 13%", "valor": D("26.00")}
		],
		"resumen.ivaPerci1": D("2.00"),
		"resumen.ivaRete1": D("2.00"),
		"resumen.reteRenta": D("20.00"),
		"resumen.montoTotalOperacion": D("226.00"),
		"resumen.totalPagar": D("206.00"),
		"resumen.totalLetras": "DOSCIENTOS SEIS 00/100 DÓLARES",
	}
	base_cambios.update(cambios)
	return construir_ccf_venta(
		n,
		emisor_nit,
		receptor_nit=receptor_nit,
		version_dte=3,
		fecha=fecha,
		**base_cambios,
	)


def construir_fe_v2_con_fovial_y_cotrans(
	n: int = 106,
	emisor_nit: str = NIT_EMPRESA_A,
	*,
	fecha: str = "2026-09-09",
	**cambios,
) -> str:
	"""FE v2 coherente al centavo con tributos FOVIAL (D1) y COTRANS (C8) en ``resumen.tributos``."""
	base_cambios = {
		"cuerpoDocumento": [
			{
				"numItem": 1,
				"tipoItem": 1,
				"numeroDocumento": None,
				"cantidad": D("1"),
				"codigo": "COMB-001",
				"codTributo": None,
				"uniMedida": 59,
				"descripcion": "Combustible de prueba con IVA incluido",
				"precioUni": D("45.20"),
				"montoDescu": D("0"),
				"ventaNoSuj": D("0"),
				"ventaExenta": D("0"),
				"ventaGravada": D("45.20"),
				"tributos": ["D1", "C8"],
				"psv": D("0"),
				"noGravado": D("0"),
				"ivaItem": D("5.20"),
			}
		],
		"resumen.totalGravada": D("45.20"),
		"resumen.subTotalVentas": D("45.20"),
		"resumen.subTotal": D("45.20"),
		"resumen.totalIva": D("5.20"),
		"resumen.tributos": [
			{"codigo": "D1", "descripcion": "FOVIAL ($0.20 Ctvs. por galón)", "valor": D("2.00")},
			{"codigo": "C8", "descripcion": "COTRANS ($0.10 Ctvs. por galón)", "valor": D("1.00")},
		],
		"resumen.montoTotalOperacion": D("48.20"),
		"resumen.totalPagar": D("48.20"),
		"resumen.totalLetras": "CUARENTA Y OCHO 20/100 DÓLARES",
	}
	base_cambios.update(cambios)
	return construir_fe_v2(n, emisor_nit, fecha=fecha, **base_cambios)
