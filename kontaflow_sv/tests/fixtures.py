"""Empresas y usuarios de prueba con identificadores propios de cada ejecución.

Un nombre fijo no acredita que el registro sea de la prueba: en un sitio compartido puede existir ya una
empresa con ese nombre. Por eso cada ejecución usa un token propio, **aborta** si el nombre o la
abreviatura ya existen (no reutiliza ni modifica lo preexistente) y al terminar elimina únicamente lo que
ella misma creó.
"""

import json
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

import frappe

from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_clientes,
	borrar_clientes_creados,
	borrar_contactos_de_usuarios,
	borrar_dte,
	borrar_dte_venta,
	borrar_facturas_compra,
	borrar_facturas_venta,
	borrar_pagos,
	borrar_periodos,
	borrar_proveedores,
	borrar_proveedores_creados,
)
from kontaflow_sv.tests.utilidades import ELIMINAR, NIT_EMPRESA_A, a_json, base_ccf, codigo, construir_ccf


class FixtureYaExiste(RuntimeError):
	"""El nombre reservado para un fixture ya está en uso: no se toca lo preexistente."""


def forzar_estado_periodo(periodo: str, estado: str) -> None:
	"""Fija el estado de un ``KontaFlow Periodo`` directo en BD, solo para preparar pruebas.

	No registra bitácora, no ejecuta verificaciones ni sincroniza ERPNext. Úsela únicamente
	cuando la transición del período no sea lo que se está probando.
	"""
	frappe.db.set_value("KontaFlow Periodo", periodo, "estado", estado, update_modified=False)


def marcar_dte_contabilizado_para_prueba(
	dte_name: str,
	*,
	clasificacion: tuple[str, str, str, str] = (
		"1 - Gravada",
		"2 - Gasto",
		"2 - Comercio",
		"2 - Gastos de administración sin donación",
	),
) -> str:
	"""Prepara un DTE como ``Contabilizado``, clasificado y con ``Purchase Invoice`` validada (solo pruebas)."""
	dte = frappe.db.get_value(
		"KontaFlow DTE Compra",
		dte_name,
		["company", "proveedor", "fecha_emision"],
		as_dict=True,
	)
	company = dte.company
	credit_to = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Liability", "account_type": "Payable", "is_group": 0},
		"name",
	)
	expense_account = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Expense", "is_group": 0},
		"name",
	)
	cost_center = frappe.db.get_value("Company", company, "cost_center") or frappe.db.get_value(
		"Cost Center", {"company": company, "is_group": 0}, "name"
	)
	pi = frappe.get_doc(
		{
			"doctype": "Purchase Invoice",
			"company": company,
			"supplier": dte.proveedor,
			"posting_date": dte.fecha_emision,
			"set_posting_time": 1,
			"credit_to": credit_to,
			"update_stock": 0,
			"ignore_pricing_rule": 1,
			"items": [
				{
					"item_name": "Compra de prueba",
					"uom": "Nos",
					"qty": 1,
					"rate": 10,
					"expense_account": expense_account,
					"cost_center": cost_center,
				}
			],
		}
	)
	pi.insert(ignore_permissions=True)
	pi.submit()
	q, r, s, t = clasificacion
	frappe.db.set_value(
		"KontaFlow DTE Compra",
		dte_name,
		{
			"estado": "Contabilizado",
			"factura_compra": pi.name,
			"clasif_origen": "Manual",
			"clasif_tipo_operacion": q,
			"clasif_clasificacion": r,
			"clasif_sector": s,
			"clasif_tipo_costo_gasto": t,
		},
		update_modified=False,
	)
	return pi.name


@dataclass(frozen=True)
class Empresa:
	name: str
	abbr: str
	nit: str | None


class FixturesDePrueba:
	"""Crea y registra lo que necesita una clase de pruebas; ``limpiar`` elimina solo lo registrado."""

	def __init__(self, token: str | None = None):
		self.token = (token or uuid.uuid4().hex[:6]).upper()
		self.empresas: list[Empresa] = []
		self.usuarios: list[str] = []
		self.proveedores: list[str] = []
		self.documentos_proveedores: set[str] = set()
		self._proveedores_previos: set[str] | None = None
		self.clientes: list[str] = []
		self.documentos_clientes: set[str] = set()
		self._clientes_previos: set[str] | None = None
		self.facturas_eliminadas: list[str] = []
		self.anios_fiscales_creados: list[str] = []

	@property
	def proveedores_previos(self) -> frozenset[str]:
		return frozenset(self._proveedores_previos or ())

	@property
	def clientes_previos(self) -> frozenset[str]:
		return frozenset(self._clientes_previos or ())

	def registrar_documentos_cliente(self, *documentos: str) -> None:
		"""Registra claves normalizadas de clientes usados por la prueba para su limpieza acotada."""
		for doc in documentos:
			if isinstance(doc, str) and doc:
				self.documentos_clientes.add(doc)

	def registrar_clientes_de_empresas(self) -> None:
		"""Anota los clientes nuevos enlazados a los DTE de venta actuales de las empresas del fixture."""
		if self._clientes_previos is None:
			return
		previos = self._clientes_previos
		for empresa in self.empresas:
			enlazados = frappe.get_all(
				"KontaFlow DTE Venta",
				filters={"company": empresa.name, "cliente": ["is", "set"]},
				pluck="cliente",
				distinct=True,
				limit_page_length=0,
			)
			for cliente in enlazados:
				if cliente and cliente not in previos and cliente not in self.clientes:
					self.clientes.append(cliente)

	def registrar_documentos_proveedor(self, *documentos: str) -> None:
		"""Registra documentos normalizados (NIT/DUI) usados por la prueba para su limpieza acotada."""
		for doc in documentos:
			if isinstance(doc, str) and doc:
				self.documentos_proveedores.add(doc)

	def registrar_proveedores_de_empresas(self) -> None:
		"""Anota los proveedores nuevos enlazados a los DTE actuales de las empresas del fixture."""
		if self._proveedores_previos is None:
			return
		previos = self._proveedores_previos
		for empresa in self.empresas:
			enlazados = frappe.get_all(
				"KontaFlow DTE Compra",
				filters={"company": empresa.name, "proveedor": ["is", "set"]},
				pluck="proveedor",
				distinct=True,
				limit_page_length=0,
			)
			for proveedor in enlazados:
				if proveedor and proveedor not in previos and proveedor not in self.proveedores:
					self.proveedores.append(proveedor)

	def nombres_de_empresas(self) -> list[str]:
		return [e.name for e in self.empresas]

	def preparar(self):
		"""Datos base que ERPNext da por existentes al crear una Company (el sitio de prueba no pasó por el
		asistente). Si falta, se crea; si existe, no se toca.

		El tipo de almacén «Transit» es un dato obligatorio de ERPNext («required by the system»): el
		sistema no deja eliminarlo, así que no se intenta retirarlo. Es la única cosa que estas pruebas
		dejan en el sitio, y solo cuando faltaba."""
		if not frappe.db.exists("Warehouse Type", "Transit"):
			frappe.get_doc({"doctype": "Warehouse Type", "name": "Transit"}).insert(ignore_permissions=True)
		if self._proveedores_previos is None:
			self._proveedores_previos = set(frappe.get_all("Supplier", pluck="name", limit_page_length=0))
		if self._clientes_previos is None:
			self._clientes_previos = set(frappe.get_all("Customer", pluck="name", limit_page_length=0))

	def empresa(
		self,
		etiqueta: str,
		nit: str | None,
		*,
		clasificacion: tuple[str, str, str, str] | None = None,
	) -> Empresa:
		nombre = f"KF Prueba {etiqueta} {self.token}"
		abreviatura = f"{etiqueta}{self.token}"
		if frappe.db.exists("Company", nombre) or frappe.db.exists("Company", {"abbr": abreviatura}):
			raise FixtureYaExiste(
				f"La empresa «{nombre}» (abreviatura {abreviatura}) ya existe; no se reutiliza ni se modifica."
			)
		datos = {
			"doctype": "Company",
			"company_name": nombre,
			"abbr": abreviatura,
			"default_currency": "USD",
			"country": "El Salvador",
			"tax_id": nit,
			# ERPNext crea las empresas con inventario perpetuo por defecto; el alta de KontaFlow lo fija
			# explícitamente y las empresas de prueba no llevan inventario salvo que la prueba lo active.
			"enable_perpetual_inventory": 0,
		}
		if clasificacion is not None:
			q, r, s, t = clasificacion
			datos.update(
				{
					"kf_clasif_tipo_operacion": q,
					"kf_clasif_clasificacion": r,
					"kf_clasif_sector": s,
					"kf_clasif_tipo_costo_gasto": t,
				}
			)
		frappe.get_doc(datos).insert(ignore_permissions=True)
		empresa = Empresa(nombre, abreviatura, nit)
		self.empresas.append(empresa)
		return empresa

	def registrar_factura_eliminada(self, nombre: str) -> None:
		"""Anota el nombre de una ``Purchase Invoice`` borrada para limpiar su ``Deleted Document``."""
		if isinstance(nombre, str) and nombre and nombre not in self.facturas_eliminadas:
			self.facturas_eliminadas.append(nombre)

	def asegurar_anio_fiscal(self, anio: int, empresa: str) -> str:
		"""Asegura que exista un ``Fiscal Year`` activo que cubra ``anio`` para ``empresa``.

		Si el sitio ya tiene uno que cubre el año sin restricción de empresa (o con ``empresa``),
		lo reutiliza sin tocarlo. Solo crea uno nuevo si falta y lo registra para borrarlo al limpiar.
		"""
		inicio = f"{anio}-01-01"
		fin = f"{anio}-12-31"
		existentes = frappe.get_all(
			"Fiscal Year",
			filters={
				"disabled": 0,
				"year_start_date": ["<=", inicio],
				"year_end_date": [">=", fin],
			},
			pluck="name",
		)
		for nombre_fy in existentes:
			empresas_fy = frappe.get_all(
				"Fiscal Year Company",
				filters={"parent": nombre_fy, "parenttype": "Fiscal Year"},
				pluck="company",
			)
			if not empresas_fy or empresa in empresas_fy:
				return nombre_fy

		nombre_nuevo = f"KF-{anio}-{self.token}"
		if frappe.db.exists("Fiscal Year", nombre_nuevo):
			raise FixtureYaExiste(
				f"El año fiscal «{nombre_nuevo}» ya existe; no se reutiliza ni se modifica."
			)
		fy = frappe.get_doc(
			{
				"doctype": "Fiscal Year",
				"year": nombre_nuevo,
				"year_start_date": inicio,
				"year_end_date": fin,
				"companies": [{"company": empresa}],
			}
		)
		fy.insert(ignore_permissions=True)
		self.anios_fiscales_creados.append(fy.name)
		return fy.name

	def usuario(
		self,
		etiqueta: str,
		empresa: str,
		rol: str,
		*,
		roles_adicionales: Iterable[str] | None = None,
	) -> str:
		"""Usuario con ``rol`` (y ``roles_adicionales`` si se indican) y permiso solo sobre ``empresa``."""
		correo = f"kf.{etiqueta}.{self.token.lower()}@example.com"
		if frappe.db.exists("User", correo):
			raise FixtureYaExiste(f"El usuario {correo} ya existe; no se reutiliza ni se modifica.")
		roles = [{"role": rol}]
		vistos = {rol}
		for rol_extra in roles_adicionales or ():
			if rol_extra and rol_extra not in vistos:
				roles.append({"role": rol_extra})
				vistos.add(rol_extra)
		frappe.get_doc(
			{
				"doctype": "User",
				"email": correo,
				"first_name": "Prueba",
				"send_welcome_email": 0,
				"roles": roles,
			}
		).insert(ignore_permissions=True)
		self.usuarios.append(correo)
		frappe.get_doc(
			{"doctype": "User Permission", "user": correo, "allow": "Company", "for_value": empresa}
		).insert(ignore_permissions=True)
		return correo

	def limpiar(self):
		"""Elimina lo que este objeto creó, en orden inverso, y nada más. No confirma la transacción."""
		self.registrar_proveedores_de_empresas()
		self.registrar_clientes_de_empresas()
		proveedores_a_borrar = (
			[p for p in self.proveedores if p not in self._proveedores_previos]
			if self._proveedores_previos is not None
			else []
		)
		clientes_a_borrar = (
			[c for c in self.clientes if c not in self._clientes_previos]
			if self._clientes_previos is not None
			else []
		)

		for correo in reversed(self.usuarios):
			frappe.defaults.clear_user_default("kf_empresa_trabajo", user=correo)
			frappe.defaults.clear_user_default("company", user=correo)
			frappe.db.delete("User Permission", {"user": correo})
			if frappe.db.exists("User", correo):
				frappe.delete_doc("User", correo, force=True, ignore_permissions=True)
		if self.usuarios:
			borrar_contactos_de_usuarios(self.usuarios)
		for empresa in reversed(self.empresas):
			borrar_pagos([empresa.name])
			borrar_facturas_compra([empresa.name], nombres_eliminados=self.facturas_eliminadas)
			borrar_facturas_venta([empresa.name], nombres_eliminados=self.facturas_eliminadas)
			borrar_dte([empresa.name])
			borrar_dte_venta([empresa.name])
			borrar_periodos([empresa.name])
			borrar_accounting_periods([empresa.name])
			frappe.db.delete("Fiscal Year Company", {"company": empresa.name})
			if frappe.db.exists("Company", empresa.name):
				frappe.delete_doc("Company", empresa.name, force=True, ignore_permissions=True)
		for nombre_fy in reversed(self.anios_fiscales_creados):
			frappe.db.delete("Fiscal Year Company", {"parent": nombre_fy, "parenttype": "Fiscal Year"})
			frappe.db.delete("Fiscal Year", {"name": nombre_fy})
		if proveedores_a_borrar:
			borrar_proveedores(proveedores_a_borrar)
		if self.documentos_proveedores and self._proveedores_previos is not None:
			borrar_proveedores_creados(self.documentos_proveedores, self._proveedores_previos)
		if clientes_a_borrar:
			borrar_clientes(clientes_a_borrar)
		if self.documentos_clientes and self._clientes_previos is not None:
			borrar_clientes_creados(self.documentos_clientes, self._clientes_previos)
		self.facturas_eliminadas.clear()
		self.anios_fiscales_creados.clear()
		self.proveedores.clear()
		self.documentos_proveedores.clear()
		self.clientes.clear()
		self.documentos_clientes.clear()
		self.usuarios.clear()
		self.empresas.clear()


def ccf_con_importes(
	n, fecha, gravada="0", exenta="0", no_suj="0", iva=None, receptor_nit=NIT_EMPRESA_A, **kw
):
	"""CCF coherente de un solo ítem con los importes indicados. Sin ``iva`` se usa el 13 % redondeado,
	que no produce advertencia; un ``iva`` distinto la produce."""
	g, e, ns = Decimal(gravada), Decimal(exenta), Decimal(no_suj)
	iva = (g * Decimal("0.13")).quantize(Decimal("0.01")) if iva is None else Decimal(iva)
	sub_total = g + e + ns
	cambios = {
		"identificacion.fecEmi": fecha,
		"cuerpoDocumento.1": ELIMINAR,
		"cuerpoDocumento.0.cantidad": Decimal("1"),
		"cuerpoDocumento.0.precioUni": sub_total,
		"cuerpoDocumento.0.ventaGravada": g,
		"cuerpoDocumento.0.ventaExenta": e,
		"cuerpoDocumento.0.ventaNoSuj": ns,
		"resumen.totalGravada": g,
		"resumen.totalExenta": e,
		"resumen.totalNoSuj": ns,
		"resumen.subTotalVentas": sub_total,
		"resumen.subTotal": sub_total,
		"resumen.tributos": [{"codigo": "20", "descripcion": "IVA 13%", "valor": iva}],
		"resumen.montoTotalOperacion": sub_total + iva,
		"resumen.totalPagar": sub_total + iva,
	}
	return construir_ccf(n, receptor_nit=receptor_nit, **{**cambios, **kw})


def nc_con_importes(n=1, receptor_nit=NIT_EMPRESA_A, **opciones):
	"""Nota de crédito v4 ficticia; el IVA por defecto permite comprobar advertencias."""
	return _nota_con_importes("05", n, receptor_nit, **opciones)


def nd_con_importes(n=2, receptor_nit=NIT_EMPRESA_A, **opciones):
	"""Nota de débito v4 ficticia."""
	return _nota_con_importes("06", n, receptor_nit, **opciones)


def _nota_con_importes(
	tipo,
	n,
	receptor_nit,
	*,
	fecha="2026-09-04",
	gravada="100.00",
	iva="12.00",
	exenta="0",
	no_suj="0",
	fovial="0",
	cotrans="0",
	percibido="0",
	retenido="0",
):
	doc = json.loads(construir_ccf(n, receptor_nit, version_dte=4), parse_float=Decimal)
	for clave in ("otrosDocumentos", "selloRecibido"):
		del doc[clave]
	doc["identificacion"].update(
		tipoDte=tipo, numeroControl=f"DTE-{tipo}-M001P001-{n:015d}", fecEmi=fecha, fusion=None
	)
	emisor = doc["emisor"]
	del emisor["codEstable"], emisor["codPuntoVenta"]
	receptor = doc["receptor"]
	receptor.update(tipoDocumento="36", numDocumento=receptor.pop("nit"))
	codigo_relacionado = codigo(500)
	doc["documentoRelacionado"] = [
		{
			"tipoDocumento": "03",
			"tipoGeneracion": 2,
			"numeroDocumento": codigo_relacionado,
			"fechaEmision": min(fecha, "2026-09-01"),
		}
	]
	gravada, iva, exenta, no_suj = map(Decimal, (gravada, iva, exenta, no_suj))
	percibido, retenido = map(Decimal, (percibido, retenido))
	subtotal = gravada + exenta + no_suj
	tributos = [{"codigo": "20", "descripcion": "IVA", "valor": iva}]
	monto = subtotal + iva
	for codigo_tributo, descripcion, importe in (("D1", "FOVIAL", fovial), ("C8", "COTRANS", cotrans)):
		valor = Decimal(importe)
		if valor:
			tributos.append({"codigo": codigo_tributo, "descripcion": descripcion, "valor": valor})
			monto += valor
	item = doc["cuerpoDocumento"][0]
	del item["psv"]
	item.update(
		cantidad=1,
		precioUni=subtotal,
		ventaGravada=gravada,
		ventaExenta=exenta,
		ventaNoSuj=no_suj,
		numeroDocumento=codigo_relacionado,
		ivaPerci=percibido,
		ivaRete=retenido,
		totalIva=iva,
		tributos=[tributo["codigo"] for tributo in tributos],
	)
	doc["cuerpoDocumento"] = [item]
	resumen = doc["resumen"]
	for clave in (
		"subTotal",
		"descuNoSuj",
		"descuExenta",
		"descuGravada",
		"porcentajeDescuento",
		"saldoFavor",
		"pagos",
	):
		del resumen[clave]
	if tipo == "05":
		del resumen["numPagoElectronico"]
	resumen.update(
		totalGravada=gravada,
		totalExenta=exenta,
		totalNoSuj=no_suj,
		subTotalVentas=subtotal,
		totalIva=iva,
		ivaPerci=percibido,
		ivaRete=retenido,
		codigoRetencionMH=None,
		tributos=tributos,
		montoTotalOperacion=monto,
		totalPagar=monto + percibido - retenido,
	)
	return a_json(doc)


def fse_con_importes(
	n=1,
	emisor_nit=NIT_EMPRESA_A,
	*,
	fecha="2026-09-15",
	compra="100.24",
	descuento_item="0.11",
	descu="1.13",
	renta="9.91",
	tipo_documento="13",
	num_documento=None,
	sello=None,
):
	"""Factura de sujeto excluido v2 ficticia con descuentos por ítem y global."""
	compra, descuento_item, descu, renta = map(Decimal, (compra, descuento_item, descu, renta))
	subtotal = compra - descu
	identificacion = base_ccf(n)["identificacion"]
	identificacion.update(version=2, tipoDte="14", numeroControl=f"DTE-14-M001P001-{n:015d}", fecEmi=fecha)
	direccion = {"departamento": "01", "municipio": "01", "distrito": "01", "complemento": "Calle ficticia"}
	doc = {
		"identificacion": identificacion,
		"emisor": {
			"nit": emisor_nit,
			"nrc": "200002",
			"nombre": "EMPRESA DE PRUEBA, S.A. DE C.V.",
			"codActividad": "62020",
			"descActividad": "Actividad ficticia de prueba",
			"direccion": direccion,
			"telefono": "22221111",
			"codEstable": "M001",
			"codPuntoVenta": "P001",
			"correo": "empresa@example.com",
		},
		"receptor": {
			"tipoDocumento": tipo_documento,
			"numDocumento": num_documento or ("00000000-1" if tipo_documento == "13" else "00000000000001"),
			"nombre": "PROVEEDOR EXCLUIDO DE PRUEBA",
			"codActividad": None,
			"descActividad": None,
			"direccion": direccion,
			"telefono": None,
			"correo": None,
		},
		"cuerpoDocumento": [
			{
				"numItem": 1,
				"tipoItem": 1,
				"cantidad": 1,
				"codigo": None,
				"uniMedida": 59,
				"descripcion": "Artículo ficticio sin IVA",
				"precioUni": compra + descuento_item,
				"montoDescu": descuento_item,
				"compra": compra,
			},
		],
		"resumen": {
			"totalCompra": compra,
			"descu": descu,
			"totalDescu": descu + descuento_item,
			"subTotal": subtotal,
			"reteRenta": renta,
			"totalPagar": subtotal - renta,
			"totalLetras": None,
			"condicionOperacion": 1,
			"pagos": None,
			"observaciones": None,
		},
		"apendice": None,
	}
	if sello:
		doc["selloRecibido"] = sello
	return a_json(doc)
