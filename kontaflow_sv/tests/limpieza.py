"""Limpieza acotada para las pruebas que dejan datos en la base de datos."""

from collections.abc import Iterable
from unittest.mock import patch

import frappe

DOCTYPE = "KontaFlow DTE Compra"
HIJAS = (
	"KontaFlow DTE Compra Item",
	"KontaFlow DTE Compra Tributo",
	"KontaFlow DTE Compra Relacionado",
	"KontaFlow DTE Compra Bitacora",
)
DOCTYPE_VENTA = "KontaFlow DTE Venta"
HIJAS_VENTA = (
	"KontaFlow DTE Venta Item",
	"KontaFlow DTE Venta Tributo",
	"KontaFlow DTE Venta Relacionado",
	"KontaFlow DTE Venta Bitacora",
)
DOCTYPE_PERIODO = "KontaFlow Periodo"
HIJA_PERIODO = "KontaFlow Periodo Bitacora"
DOCTYPE_F07_PRESENTADO = "KontaFlow F07 Presentado"
DOCTYPE_ACCOUNTING_PERIOD = "Accounting Period"
DOCTYPE_PURCHASE_INVOICE = "Purchase Invoice"
HIJAS_PURCHASE_INVOICE = (
	"Purchase Invoice Item",
	"Purchase Taxes and Charges",
	"Payment Schedule",
	"Item Wise Tax Detail",
	"Purchase Invoice Advance",
	"Pricing Rule Detail",
	"Tax Withholding Entry",
)
DOCTYPE_SALES_INVOICE = "Sales Invoice"
HIJAS_SALES_INVOICE = (
	"Sales Invoice Item",
	"Sales Taxes and Charges",
	"Payment Schedule",
	"Item Wise Tax Detail",
	"Sales Invoice Advance",
	"Sales Invoice Payment",
	"Sales Invoice Timesheet",
	"Sales Team",
	"Pricing Rule Detail",
	"Tax Withholding Entry",
	"Packed Item",
)


def borrar_dte(empresas: list[str], nombres: list[str] | None = None) -> int:
	"""Borra los DTE de prueba (y sus filas hijas) de las ``empresas`` indicadas.

	Nunca toca registros de otras empresas: el alcance es obligatorio. Si se indican ``nombres``, solo
	se borran esos registros dentro de esas empresas. Devuelve cuántos DTE borró. No confirma la
	transacción: eso lo decide quien llama.
	"""
	if not empresas or not all(isinstance(e, str) and e for e in empresas):
		raise ValueError("borrar_dte exige indicar las empresas de prueba; no borra sin alcance")
	filtros = {"company": ["in", list(empresas)]}
	if nombres is not None:
		filtros["name"] = ["in", list(nombres)]
	registros = frappe.get_all(DOCTYPE, filters=filtros, pluck="name")
	if not registros:
		return 0
	for hija in HIJAS:
		frappe.db.delete(hija, {"parent": ["in", registros], "parenttype": DOCTYPE})
	frappe.db.delete(DOCTYPE, {"name": ["in", registros]})
	return len(registros)


def borrar_dte_venta(empresas: list[str], nombres: list[str] | None = None) -> int:
	"""Borra los DTE de venta de prueba (y sus filas hijas) de las ``empresas`` indicadas."""
	if not empresas or not all(isinstance(e, str) and e for e in empresas):
		raise ValueError("borrar_dte_venta exige indicar las empresas de prueba; no borra sin alcance")
	filtros = {"company": ["in", list(empresas)]}
	if nombres is not None:
		filtros["name"] = ["in", list(nombres)]
	registros = frappe.get_all(DOCTYPE_VENTA, filters=filtros, pluck="name")
	if not registros:
		return 0
	for hija in HIJAS_VENTA:
		frappe.db.delete(hija, {"parent": ["in", registros], "parenttype": DOCTYPE_VENTA})
	frappe.db.delete(DOCTYPE_VENTA, {"name": ["in", registros]})
	return len(registros)


def borrar_periodos(empresas: list[str], nombres: list[str] | None = None) -> int:
	"""Borra los períodos contables (bitácora, F-07 presentados y archivos adjuntos) de las ``empresas`` indicadas."""
	if not empresas or not all(isinstance(e, str) and e for e in empresas):
		raise ValueError("borrar_periodos exige indicar las empresas de prueba; no borra sin alcance")
	filtros = {"company": ["in", list(empresas)]}
	if nombres is not None:
		filtros["name"] = ["in", list(nombres)]
	registros = frappe.get_all(DOCTYPE_PERIODO, filters=filtros, pluck="name")
	if not registros:
		return 0
	versiones = frappe.get_all(
		DOCTYPE_F07_PRESENTADO,
		filters={"periodo": ["in", registros]},
		pluck="name",
		limit_page_length=0,
	)
	archivos = frappe.get_all(
		"File",
		filters={"attached_to_doctype": DOCTYPE_PERIODO, "attached_to_name": ["in", registros]},
		pluck="name",
		limit_page_length=0,
	)
	if versiones:
		archivos += frappe.get_all(
			"File",
			filters={"attached_to_doctype": DOCTYPE_F07_PRESENTADO, "attached_to_name": ["in", versiones]},
			pluck="name",
			limit_page_length=0,
		)
		frappe.db.delete(DOCTYPE_F07_PRESENTADO, {"name": ["in", versiones]})
		frappe.db.delete(
			"Comment", {"reference_doctype": DOCTYPE_F07_PRESENTADO, "reference_name": ["in", versiones]}
		)
	for registro in registros:
		frappe.db.delete(
			"Deleted Document",
			{"deleted_doctype": DOCTYPE_F07_PRESENTADO, "deleted_name": ["like", f"{registro}-F07-%"]},
		)
	if archivos:
		with patch("kontaflow_sv.periodo.servicio.proteger_libro_congelado_al_eliminar"):
			for nombre_archivo in archivos:
				if frappe.db.exists("File", nombre_archivo):
					frappe.delete_doc("File", nombre_archivo, force=True, ignore_permissions=True)
	frappe.db.delete(HIJA_PERIODO, {"parent": ["in", registros], "parenttype": DOCTYPE_PERIODO})
	if frappe.db.table_exists("KontaFlow Descarga Anexo"):
		frappe.db.delete("KontaFlow Descarga Anexo", {"periodo": ["in", registros]})
	frappe.db.delete(DOCTYPE_PERIODO, {"name": ["in", registros]})
	return len(registros)


def borrar_accounting_periods(empresas: list[str], nombres: list[str] | None = None) -> int:
	"""Borra los ``Accounting Period`` de ERPNext de las ``empresas`` de prueba indicadas."""
	if not empresas or not all(isinstance(e, str) and e for e in empresas):
		raise ValueError(
			"borrar_accounting_periods exige indicar las empresas de prueba; no borra sin alcance"
		)
	filtros = {"company": ["in", list(empresas)]}
	if nombres is not None:
		filtros["name"] = ["in", list(nombres)]
	registros = frappe.get_all(DOCTYPE_ACCOUNTING_PERIOD, filters=filtros, pluck="name")
	if not registros:
		return 0
	frappe.db.delete(
		"Closed Document", {"parent": ["in", registros], "parenttype": DOCTYPE_ACCOUNTING_PERIOD}
	)
	frappe.db.delete(DOCTYPE_ACCOUNTING_PERIOD, {"name": ["in", registros]})
	return len(registros)


DOCTYPE_SUPPLIER = "Supplier"
HIJAS_SUPPLIER = (
	"KontaFlow Proveedor Cuenta",
	"Party Account",
	"Allowed To Transact With",
	"Company Restriction",
	"Portal User",
	"Customer Number At Supplier",
)


def borrar_proveedores(nombres: list[str]) -> int:
	"""Borra los ``Supplier`` indicados y los ``Address`` y ``Contact`` enlazados solo a ellos.

	Exige lista explícita de nombres: nunca borra sin alcance. No confirma la transacción.
	"""
	if not nombres or not all(isinstance(n, str) and n for n in nombres):
		raise ValueError("borrar_proveedores exige indicar los nombres de proveedores a borrar")
	existentes = frappe.get_all(
		DOCTYPE_SUPPLIER,
		filters={"name": ["in", list(nombres)]},
		pluck="name",
		limit_page_length=0,
	)
	if not existentes:
		return 0

	enlaces = frappe.get_all(
		"Dynamic Link",
		filters={"link_doctype": DOCTYPE_SUPPLIER, "link_name": ["in", existentes]},
		fields=["name", "parent", "parenttype"],
		limit_page_length=0,
	)
	padres_afectados: dict[str, set[str]] = {"Address": set(), "Contact": set()}
	for enlace in enlaces:
		if enlace.parenttype in padres_afectados:
			padres_afectados[enlace.parenttype].add(enlace.parent)

	if enlaces:
		frappe.db.delete("Dynamic Link", {"name": ["in", [e.name for e in enlaces]]})

	for dt_padre, candidatos in padres_afectados.items():
		if not candidatos:
			continue
		con_otros_enlaces = set(
			frappe.get_all(
				"Dynamic Link",
				filters={"parenttype": dt_padre, "parent": ["in", list(candidatos)]},
				pluck="parent",
				limit_page_length=0,
			)
		)
		huerfanos = sorted(candidatos - con_otros_enlaces)
		if huerfanos:
			if dt_padre == "Contact":
				frappe.db.delete("Contact Email", {"parent": ["in", huerfanos], "parenttype": "Contact"})
				frappe.db.delete("Contact Phone", {"parent": ["in", huerfanos], "parenttype": "Contact"})
			frappe.db.delete(dt_padre, {"name": ["in", huerfanos]})

	for hija in HIJAS_SUPPLIER:
		frappe.db.delete(hija, {"parent": ["in", existentes], "parenttype": DOCTYPE_SUPPLIER})

	frappe.db.delete(DOCTYPE_SUPPLIER, {"name": ["in", existentes]})
	return len(existentes)


def borrar_proveedores_creados(
	documentos: Iterable[str],
	previos: Iterable[str] | None,
) -> int:
	"""Borra solo los ``Supplier`` nuevos cuyo ``kf_documento_normalizado`` está en ``documentos``.

	Exige alcance explícito: ``documentos`` no puede estar vacío y ``previos`` (nombres que ya existían
	antes de la prueba, aunque sea vacío) es obligatorio para garantizar que nunca se borre un proveedor
	preexistente. Borra también los ``Address`` y ``Contact`` huérfanos mediante ``borrar_proveedores``.
	No confirma la transacción.
	"""
	lista_docs = list(documentos)
	if not lista_docs or not all(isinstance(d, str) and d for d in lista_docs):
		raise ValueError("borrar_proveedores_creados exige documentos normalizados no vacíos")
	if previos is None:
		raise ValueError("borrar_proveedores_creados exige la colección de proveedores previos")
	excluidos = set(previos)
	candidatos = frappe.get_all(
		DOCTYPE_SUPPLIER,
		filters={"kf_documento_normalizado": ["in", sorted(set(lista_docs))]},
		pluck="name",
		limit_page_length=0,
	)
	a_borrar = [nombre for nombre in candidatos if nombre not in excluidos]
	if not a_borrar:
		return 0
	return borrar_proveedores(a_borrar)


DOCTYPE_CUSTOMER = "Customer"
HIJAS_CUSTOMER = (
	"Party Account",
	"Allowed To Transact With",
	"Company Restriction",
	"Portal User",
	"Sales Team",
	"Customer Credit Limit",
)


def borrar_clientes(nombres: list[str]) -> int:
	"""Borra los ``Customer`` indicados y los ``Address`` y ``Contact`` enlazados solo a ellos."""
	if not nombres or not all(isinstance(n, str) and n for n in nombres):
		raise ValueError("borrar_clientes exige indicar los nombres de clientes a borrar")
	existentes = frappe.get_all(
		DOCTYPE_CUSTOMER,
		filters={"name": ["in", list(nombres)]},
		pluck="name",
		limit_page_length=0,
	)
	if not existentes:
		return 0

	enlaces = frappe.get_all(
		"Dynamic Link",
		filters={"link_doctype": DOCTYPE_CUSTOMER, "link_name": ["in", existentes]},
		fields=["name", "parent", "parenttype"],
		limit_page_length=0,
	)
	padres_afectados: dict[str, set[str]] = {"Address": set(), "Contact": set()}
	for enlace in enlaces:
		if enlace.parenttype in padres_afectados:
			padres_afectados[enlace.parenttype].add(enlace.parent)

	if enlaces:
		frappe.db.delete("Dynamic Link", {"name": ["in", [e.name for e in enlaces]]})

	for dt_padre, candidatos in padres_afectados.items():
		if not candidatos:
			continue
		con_otros_enlaces = set(
			frappe.get_all(
				"Dynamic Link",
				filters={"parenttype": dt_padre, "parent": ["in", list(candidatos)]},
				pluck="parent",
				limit_page_length=0,
			)
		)
		huerfanos = sorted(candidatos - con_otros_enlaces)
		if huerfanos:
			if dt_padre == "Contact":
				frappe.db.delete("Contact Email", {"parent": ["in", huerfanos], "parenttype": "Contact"})
				frappe.db.delete("Contact Phone", {"parent": ["in", huerfanos], "parenttype": "Contact"})
			frappe.db.delete(dt_padre, {"name": ["in", huerfanos]})

	for hija in HIJAS_CUSTOMER:
		frappe.db.delete(hija, {"parent": ["in", existentes], "parenttype": DOCTYPE_CUSTOMER})

	frappe.db.delete(DOCTYPE_CUSTOMER, {"name": ["in", existentes]})
	return len(existentes)


def borrar_clientes_creados(
	documentos: Iterable[str],
	previos: Iterable[str] | None,
) -> int:
	"""Borra solo los ``Customer`` nuevos cuyo ``kf_documento_normalizado`` está en ``documentos``."""
	lista_docs = list(documentos)
	if not lista_docs or not all(isinstance(d, str) and d for d in lista_docs):
		raise ValueError("borrar_clientes_creados exige documentos normalizados no vacíos")
	if previos is None:
		raise ValueError("borrar_clientes_creados exige la colección de clientes previos")
	excluidos = set(previos)
	candidatos = frappe.get_all(
		DOCTYPE_CUSTOMER,
		filters={"kf_documento_normalizado": ["in", sorted(set(lista_docs))]},
		pluck="name",
		limit_page_length=0,
	)
	a_borrar = [nombre for nombre in candidatos if nombre not in excluidos]
	if not a_borrar:
		return 0
	return borrar_clientes(a_borrar)


def borrar_contactos_de_usuarios(correos: Iterable[str]) -> int:
	"""Borra los ``Contact`` (y sus tablas hijas) de los usuarios de prueba indicados.

	Solo borra contactos cuyo ``email_id`` o ``user`` pertenezca a ``correos``.
	Exige alcance explícito: nunca borra sin lista de correos. No confirma la transacción.
	"""
	lista = sorted({c for c in correos if isinstance(c, str) and c})
	if not lista:
		raise ValueError("borrar_contactos_de_usuarios exige indicar los correos de prueba")
	por_email = frappe.get_all(
		"Contact",
		filters={"email_id": ["in", lista]},
		pluck="name",
		limit_page_length=0,
	)
	por_user = frappe.get_all(
		"Contact",
		filters={"user": ["in", lista]},
		pluck="name",
		limit_page_length=0,
	)
	contactos = sorted(set(por_email) | set(por_user))
	if not contactos:
		return 0
	frappe.db.delete("Contact Email", {"parent": ["in", contactos], "parenttype": "Contact"})
	frappe.db.delete("Contact Phone", {"parent": ["in", contactos], "parenttype": "Contact"})
	frappe.db.delete("Dynamic Link", {"parent": ["in", contactos], "parenttype": "Contact"})
	frappe.db.delete("Contact", {"name": ["in", contactos]})
	return len(contactos)


def borrar_facturas_compra(
	empresas: list[str],
	nombres_eliminados: Iterable[str] | None = None,
) -> int:
	"""Borra ``Purchase Invoice`` (y sus tablas hijas), ``GL Entry`` y ``Payment Ledger Entry`` de ``empresas``.

	Exige alcance explícito por empresa. Limpia también entradas de ``Deleted Document`` de las facturas
	borradas o indicadas en ``nombres_eliminados``. No confirma la transacción.
	"""
	if not empresas or not all(isinstance(e, str) and e for e in empresas):
		raise ValueError("borrar_facturas_compra exige indicar las empresas de prueba; no borra sin alcance")

	lista_empresas = list(empresas)
	frappe.db.delete("GL Entry", {"company": ["in", lista_empresas]})
	frappe.db.delete("Payment Ledger Entry", {"company": ["in", lista_empresas]})

	registros = frappe.get_all(
		DOCTYPE_PURCHASE_INVOICE,
		filters={"company": ["in", lista_empresas]},
		pluck="name",
		limit_page_length=0,
	)
	if registros:
		for hija in HIJAS_PURCHASE_INVOICE:
			frappe.db.delete(hija, {"parent": ["in", registros], "parenttype": DOCTYPE_PURCHASE_INVOICE})
		frappe.db.delete(DOCTYPE_PURCHASE_INVOICE, {"name": ["in", registros]})

	nombres_papelera = sorted(set(registros) | {n for n in (nombres_eliminados or ()) if n})
	if nombres_papelera:
		frappe.db.delete(
			"Deleted Document",
			{"deleted_doctype": DOCTYPE_PURCHASE_INVOICE, "deleted_name": ["in", nombres_papelera]},
		)
	return len(registros)


def borrar_facturas_venta(
	empresas: list[str],
	nombres_eliminados: Iterable[str] | None = None,
) -> int:
	"""Borra ``Sales Invoice`` (y sus tablas hijas), ``GL Entry`` y ``Payment Ledger Entry`` de ``empresas``.

	Exige alcance explícito por empresa. Limpia también entradas de ``Deleted Document`` de las facturas
	borradas o indicadas en ``nombres_eliminados``. No confirma la transacción.
	"""
	if not empresas or not all(isinstance(e, str) and e for e in empresas):
		raise ValueError("borrar_facturas_venta exige indicar las empresas de prueba; no borra sin alcance")

	lista_empresas = list(empresas)
	frappe.db.delete("GL Entry", {"company": ["in", lista_empresas]})
	frappe.db.delete("Payment Ledger Entry", {"company": ["in", lista_empresas]})

	registros = frappe.get_all(
		DOCTYPE_SALES_INVOICE,
		filters={"company": ["in", lista_empresas]},
		pluck="name",
		limit_page_length=0,
	)
	if registros:
		for hija in HIJAS_SALES_INVOICE:
			frappe.db.delete(hija, {"parent": ["in", registros], "parenttype": DOCTYPE_SALES_INVOICE})
		frappe.db.delete(DOCTYPE_SALES_INVOICE, {"name": ["in", registros]})

	nombres_papelera = sorted(set(registros) | {n for n in (nombres_eliminados or ()) if n})
	if nombres_papelera:
		frappe.db.delete(
			"Deleted Document",
			{"deleted_doctype": DOCTYPE_SALES_INVOICE, "deleted_name": ["in", nombres_papelera]},
		)
	return len(registros)


DOCTYPE_PAYMENT_ENTRY = "Payment Entry"
HIJAS_PAYMENT_ENTRY = (
	"Payment Entry Reference",
	"Payment Entry Deduction",
	"Advance Taxes and Charges",
)


def borrar_pagos(empresas: list[str]) -> int:
	"""Borra ``Payment Entry`` (y sus tablas hijas), ``GL Entry`` y ``Payment Ledger Entry`` de ``empresas``.

	Exige alcance explícito por empresa. No confirma la transacción.
	"""
	if not empresas or not all(isinstance(e, str) and e for e in empresas):
		raise ValueError("borrar_pagos exige indicar las empresas de prueba; no borra sin alcance")

	lista_empresas = list(empresas)
	frappe.db.delete("GL Entry", {"company": ["in", lista_empresas]})
	frappe.db.delete("Payment Ledger Entry", {"company": ["in", lista_empresas]})

	registros = frappe.get_all(
		DOCTYPE_PAYMENT_ENTRY,
		filters={"company": ["in", lista_empresas]},
		pluck="name",
		limit_page_length=0,
	)
	if registros:
		for hija in HIJAS_PAYMENT_ENTRY:
			frappe.db.delete(hija, {"parent": ["in", registros], "parenttype": DOCTYPE_PAYMENT_ENTRY})
		frappe.db.delete(DOCTYPE_PAYMENT_ENTRY, {"name": ["in", registros]})
	return len(registros)


DOCTYPE_STOCK_ENTRY = "Stock Entry"
HIJAS_STOCK_ENTRY = (
	"Stock Entry Detail",
	"Landed Cost Taxes and Charges",
)
HIJAS_ITEM = (
	"Item Default",
	"UOM Conversion Detail",
	"Item Tax",
	"Item Barcode",
	"Item Supplier",
	"Item Customer Detail",
	"Item Reorder",
	"Item Variant Attribute",
	"Company Restriction",
)


def borrar_inventario_prueba(
	empresas: list[str],
	items: Iterable[str] | None = None,
) -> dict[str, int]:
	"""Borra ``Stock Entry``, ``Stock Ledger Entry``, ``Bin``, ``Repost Item Valuation``, ``GL Entry``
	de ``empresas`` y los ``Item`` explícitamente indicados en ``items``.

	Exige alcance explícito por empresa. No confirma la transacción.
	"""
	if not empresas or not all(isinstance(e, str) and e for e in empresas):
		raise ValueError(
			"borrar_inventario_prueba exige indicar las empresas de prueba; no borra sin alcance"
		)

	lista_empresas = list(empresas)
	almacenes = frappe.get_all(
		"Warehouse",
		filters={"company": ["in", lista_empresas]},
		pluck="name",
		limit_page_length=0,
	)

	frappe.db.delete("Repost Item Valuation", {"company": ["in", lista_empresas]})
	frappe.db.delete("Stock Ledger Entry", {"company": ["in", lista_empresas]})
	frappe.db.delete("GL Entry", {"company": ["in", lista_empresas]})
	if almacenes:
		frappe.db.delete("Bin", {"warehouse": ["in", almacenes]})

	bundles = frappe.get_all(
		"Serial and Batch Bundle",
		filters={"company": ["in", lista_empresas]},
		pluck="name",
		limit_page_length=0,
	)
	if bundles:
		frappe.db.delete(
			"Serial and Batch Entry",
			{"parent": ["in", bundles], "parenttype": "Serial and Batch Bundle"},
		)
		frappe.db.delete("Serial and Batch Bundle", {"name": ["in", bundles]})

	entradas = frappe.get_all(
		DOCTYPE_STOCK_ENTRY,
		filters={"company": ["in", lista_empresas]},
		pluck="name",
		limit_page_length=0,
	)
	if entradas:
		for hija in HIJAS_STOCK_ENTRY:
			frappe.db.delete(hija, {"parent": ["in", entradas], "parenttype": DOCTYPE_STOCK_ENTRY})
		frappe.db.delete(DOCTYPE_STOCK_ENTRY, {"name": ["in", entradas]})

	lista_items = sorted({i for i in (items or ()) if isinstance(i, str) and i})
	items_borrados = 0
	if lista_items:
		frappe.db.delete("Bin", {"item_code": ["in", lista_items]})
		frappe.db.delete("Stock Ledger Entry", {"item_code": ["in", lista_items]})
		for hija in HIJAS_ITEM:
			frappe.db.delete(hija, {"parent": ["in", lista_items], "parenttype": "Item"})
		frappe.db.delete("Item", {"name": ["in", lista_items]})
		items_borrados = len(lista_items)

	return {"stock_entries": len(entradas), "items": items_borrados}
