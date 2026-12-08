"""Limpieza acotada para las pruebas que dejan datos en la base de datos."""

import frappe

DOCTYPE = "KontaFlow DTE Compra"
HIJAS = (
	"KontaFlow DTE Compra Item",
	"KontaFlow DTE Compra Tributo",
	"KontaFlow DTE Compra Relacionado",
	"KontaFlow DTE Compra Bitacora",
)
DOCTYPE_PERIODO = "KontaFlow Periodo"
HIJA_PERIODO = "KontaFlow Periodo Bitacora"
DOCTYPE_ACCOUNTING_PERIOD = "Accounting Period"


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


def borrar_periodos(empresas: list[str], nombres: list[str] | None = None) -> int:
	"""Borra los períodos contables (y su bitácora) de las ``empresas`` de prueba indicadas."""
	if not empresas or not all(isinstance(e, str) and e for e in empresas):
		raise ValueError("borrar_periodos exige indicar las empresas de prueba; no borra sin alcance")
	filtros = {"company": ["in", list(empresas)]}
	if nombres is not None:
		filtros["name"] = ["in", list(nombres)]
	registros = frappe.get_all(DOCTYPE_PERIODO, filters=filtros, pluck="name")
	if not registros:
		return 0
	frappe.db.delete(HIJA_PERIODO, {"parent": ["in", registros], "parenttype": DOCTYPE_PERIODO})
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
