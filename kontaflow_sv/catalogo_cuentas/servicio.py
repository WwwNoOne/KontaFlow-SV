"""Servicio de importación del catálogo de cuentas por empresa en ERPNext."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

import frappe
from erpnext.accounts.doctype.account.chart_of_accounts.chart_of_accounts import create_charts
from erpnext.accounts.doctype.chart_of_accounts_importer.chart_of_accounts_importer import (
	unset_existing_data,
	validate_company,
)
from frappe import _
from frappe.core.doctype.file.utils import find_file_by_url
from frappe.utils import cint, now_datetime

from kontaflow_sv.catalogo_cuentas.nucleo import EXTENSIONES_ADMITIDAS, MAX_BYTES_ARCHIVO, procesar_excel
from kontaflow_sv.configuracion.alta_empresa import CAMPO_MARCA_CATALOGO

# Igual que el importador de ERPNext (``frappe.only_for("Accounts Manager")``). ``System Manager``
# no tiene permisos sobre ``Account`` ni ``Chart of Accounts Importer``; no se suplanta a nadie.
ROLES_PERMITIDOS: tuple[str, ...] = ("Accounts Manager",)


def _eliminar_plantillas_impuesto_articulo(company: str) -> None:
	"""Elimina las ``Item Tax Template`` de la empresa sin forzar el borrado.

	Al crear una ``Company`` de El Salvador, ``setup_taxes_and_charges`` genera una
	``Item Tax Template`` (``El Salvador Tax - <abbr>``) cuyas filas enlazan a ``VAT - <abbr>``.
	``unset_existing_data`` borra las plantillas de impuestos de venta y compra pero omite
	``Item Tax Template``, lo que impide eliminar la cuenta. Si alguna plantilla ya está enlazada
	desde un ``Item`` u otro documento, ``frappe.delete_doc`` lanza ``frappe.LinkExistsError``.
	"""
	for nombre in frappe.get_all("Item Tax Template", filters={"company": company}, pluck="name"):
		try:
			frappe.delete_doc("Item Tax Template", nombre, ignore_permissions=True)
		except frappe.LinkExistsError as exc:
			# El mensaje de ERPNext no dice qué plantilla está en uso: se añade su nombre.
			raise frappe.LinkExistsError(f"Item Tax Template «{nombre}»: {exc}") from exc


def _reemplazar_catalogo_empresa(company: str, arbol: dict[str, Any]) -> None:
	"""Reemplaza el catálogo existente de forma atómica usando un savepoint.

	Se usa ``savepoint`` en lugar de ``frappe.db.rollback()`` completo para revertir únicamente
	los cambios del reemplazo sin deshacer la transacción externa del llamador (p. ej.
	documentos creados antes en la misma petición o en pruebas de integración).
	"""
	savepoint = "kf_reemplazo_catalogo_cuentas"
	frappe.db.savepoint(savepoint)
	try:
		_eliminar_plantillas_impuesto_articulo(company)
		unset_existing_data(company)

		# create_charts activa ignore_update_nsm y rebuild_tree activa auto_commit_on_many_writes, y
		# ninguno de los dos los restaura si falla a mitad: se guardan y restauran aquí.
		previo_root = getattr(frappe.local.flags, "ignore_root_company_validation", False)
		previo_nsm = getattr(frappe.local.flags, "ignore_update_nsm", False)
		previo_autocommit = frappe.db.auto_commit_on_many_writes
		frappe.local.flags.ignore_root_company_validation = True
		try:
			create_charts(company, custom_chart=arbol, from_coa_importer=True)
		finally:
			frappe.local.flags.ignore_root_company_validation = previo_root
			frappe.local.flags.ignore_update_nsm = previo_nsm
			frappe.db.auto_commit_on_many_writes = previo_autocommit

		frappe.db.set_value("Company", company, CAMPO_MARCA_CATALOGO, now_datetime())
	except frappe.LinkExistsError as exc:
		frappe.db.rollback(save_point=savepoint)
		detalle = str(exc).strip()
		mensaje = _(
			"No se puede reemplazar el catálogo de cuentas de la empresa «{0}» porque tiene "
			"documentos o configuraciones que usan su catálogo actual. Este importador solo "
			"sirve para empresas nuevas sin esos datos."
		).format(company)
		if detalle:
			mensaje = f"{mensaje}\n\n{detalle}"
		frappe.throw(mensaje, exc=frappe.ValidationError, title=_("Catálogo de cuentas en uso"))
	except Exception:
		frappe.db.rollback(save_point=savepoint)
		raise
	else:
		frappe.db.release_savepoint(savepoint)


def _normalizar_parametro_mapa(mapa_clases: Mapping[Any, Any] | str | None) -> Mapping[Any, Any] | None:
	if mapa_clases is None or mapa_clases == "":
		return None
	if isinstance(mapa_clases, str):
		texto = mapa_clases.strip()
		if not texto:
			return None
		try:
			mapa_clases = frappe.parse_json(texto)
		except Exception:
			frappe.throw(_("El mapa de clases no es un JSON válido."))
	if not isinstance(mapa_clases, Mapping):
		frappe.throw(_("El mapa de clases debe ser un diccionario (objeto JSON)."))
	return mapa_clases


def _normalizar_parametro_excluidas(excluir_clases: Iterable[Any] | str | None) -> list[Any] | None:
	if excluir_clases is None or excluir_clases == "":
		return None
	if isinstance(excluir_clases, str):
		texto = excluir_clases.strip()
		if not texto:
			return None
		if texto.startswith("["):
			try:
				excluir_clases = frappe.parse_json(texto)
			except Exception:
				frappe.throw(_("La lista de clases excluidas no es un JSON válido."))
		else:
			return [parte.strip() for parte in texto.split(",") if parte.strip()]
	if isinstance(excluir_clases, Mapping) or not isinstance(excluir_clases, Iterable):
		frappe.throw(_("Las clases excluidas deben ser una lista de clases."))
	return list(excluir_clases)


def _leer_archivo_subido(file_url: str) -> tuple[bytes, str]:
	if not file_url or not isinstance(file_url, str):
		frappe.throw(_("Indique la URL del archivo (file_url) a importar."))

	file_doc = find_file_by_url(file_url)
	if not file_doc:
		raise frappe.PermissionError

	ext = file_doc.get_extension()[1]
	extension = ext.lstrip(".").lower()
	if extension not in EXTENSIONES_ADMITIDAS:
		frappe.throw(_("Solo se admiten archivos Excel (.xls o .xlsx)."))

	if cint(file_doc.file_size) > MAX_BYTES_ARCHIVO:
		frappe.throw(_("El archivo supera el máximo de {0} MB.").format(MAX_BYTES_ARCHIVO // (1024 * 1024)))

	contenido = file_doc.get_content()
	if isinstance(contenido, str):
		contenido = contenido.encode("utf-8")
	return bytes(contenido), extension


def importar_catalogo_cuentas(
	company: str,
	file_url: str,
	mapa_clases: Mapping[Any, Any] | str | None = None,
	excluir_clases: Iterable[Any] | str | None = None,
	confirmar: int | bool = 0,
) -> dict[str, Any]:
	"""Previsualiza (``confirmar=0``) o importa (``confirmar=1``) el catálogo de cuentas de una empresa.

	Reemplaza el catálogo existente únicamente cuando ``confirmar=1``, el archivo es válido y la
	empresa no tiene partidas en el mayor (``GL Entry``).
	"""
	frappe.only_for(ROLES_PERMITIDOS)

	if not company or not isinstance(company, str):
		frappe.throw(_("Indique la empresa."))
	if not frappe.db.exists("Company", company):
		frappe.throw(_("La empresa «{0}» no existe.").format(company), frappe.DoesNotExistError)
	frappe.has_permission("Company", "write", company, throw=True)

	validate_company(company)

	mapa = _normalizar_parametro_mapa(mapa_clases)
	excluidas = _normalizar_parametro_excluidas(excluir_clases)
	contenido, extension = _leer_archivo_subido(file_url)
	moneda = frappe.get_cached_value("Company", company, "default_currency") or "USD"

	resultado = procesar_excel(
		contenido,
		extension,
		moneda=moneda,
		mapa_clases=mapa,
		excluir_clases=excluidas,
	)

	if resultado.detalle_tecnico:
		frappe.log_error(
			title="Error al leer archivo de catálogo de cuentas",
			message=f"Empresa: {company}\nArchivo: {file_url}\n{resultado.detalle_tecnico}",
		)

	if not cint(confirmar):
		return {
			"importado": False,
			"company": company,
			"valido": resultado.valido,
			"resumen": resultado.resumen,
			"errores": resultado.errores,
			"muestra": resultado.muestra,
		}

	if not resultado.valido:
		frappe.throw("\n".join(resultado.errores), title=_("Catálogo de cuentas inválido"))

	_reemplazar_catalogo_empresa(company, resultado.arbol)

	return {
		"importado": True,
		"company": company,
		"valido": True,
		"resumen": resultado.resumen,
		"errores": [],
		"muestra": resultado.muestra,
	}
