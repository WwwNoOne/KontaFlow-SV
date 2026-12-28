"""Auxiliares de prueba para preparar períodos contables según las reglas de KF-14.1."""

from __future__ import annotations

from contextlib import contextmanager
from io import BytesIO

import frappe
from pypdf import PdfWriter

from kontaflow_sv.anexos_f07.renta import CAMPO_RENTA_TIPO_INGRESO
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.periodo.reglas import ROLES_GESTION

DOCTYPE_PERIODO = "KontaFlow Periodo"
TIPO_INGRESO_RENTA_PRUEBA = "3 - Actividades Comerciales"


def pdf_minimo_valido(titulo: str = "Acuse F-07 de prueba") -> bytes:
	"""Genera los bytes de un PDF mínimo válido (aceptado por ``pypdf.PdfReader``)."""
	escritor = PdfWriter()
	escritor.add_blank_page(width=72, height=72)
	escritor.add_metadata({"/Title": titulo})
	salida = BytesIO()
	escritor.write(salida)
	return salida.getvalue()


@contextmanager
def _como_gestor():
	"""Si el usuario activo no tiene ``ROLES_GESTION``, cambia a ``Administrator`` y lo restaura al salir."""
	usuario_anterior = frappe.session.user
	requiere_cambio = usuario_anterior != "Administrator" and not (
		ROLES_GESTION & set(frappe.get_roles(usuario_anterior))
	)
	if requiere_cambio:
		frappe.set_user("Administrator")
	try:
		yield
	finally:
		if requiere_cambio:
			frappe.set_user(usuario_anterior)


def fijar_tipo_ingreso_empresa(
	company: str,
	tipo_ingreso: str = TIPO_INGRESO_RENTA_PRUEBA,
) -> str | None:
	"""Fija ``kf_renta_tipo_ingreso`` en ``Company`` y devuelve el valor anterior para restaurarlo en limpieza."""
	anterior = frappe.db.get_value("Company", company, CAMPO_RENTA_TIPO_INGRESO)
	frappe.db.set_value("Company", company, CAMPO_RENTA_TIPO_INGRESO, tipo_ingreso, update_modified=False)
	return anterior


def restaurar_tipo_ingreso_empresa(company: str, valor_anterior: str | None) -> None:
	"""Restaura ``kf_renta_tipo_ingreso`` al valor devuelto por ``fijar_tipo_ingreso_empresa``."""
	if frappe.db.exists("Company", company):
		frappe.db.set_value(
			"Company",
			company,
			CAMPO_RENTA_TIPO_INGRESO,
			valor_anterior or "",
			update_modified=False,
		)


def indicar_remanente_cero(
	periodo: str,
	*,
	monto: str = "0.00",
	excedente: str = "0.00",
	nota: str = "Preparación de prueba",
) -> dict:
	"""Indica el remanente y el excedente del mes anterior (``0.00`` por defecto) usando ``indicar_remanente_anterior``."""
	with _como_gestor():
		return periodo_servicio.indicar_remanente_anterior(periodo, monto, nota, excedente=excedente)


def registrar_acuse_prueba(
	periodo: str,
	*,
	nombre_archivo: str | None = None,
	titulo_pdf: str = "Acuse F-07 de prueba",
	**datos_registro,
) -> dict:
	"""Adjunta un PDF válido al período (en estado ``Declarado``) y registra el acuse con ``registrar_acuse_f07``.

	``datos_registro`` pasa tal cual (``motivo`` para una modificatoria, importes presentados, ``nota``…).
	"""
	with _como_gestor():
		archivo = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": nombre_archivo or f"acuse_{periodo}.pdf",
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": periodo,
				"is_private": 1,
				"content": pdf_minimo_valido(titulo_pdf),
			}
		)
		archivo.insert(ignore_permissions=True)
		return periodo_servicio.registrar_acuse_f07(periodo, archivo.file_url, **datos_registro)
