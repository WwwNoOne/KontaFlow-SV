"""Enlaza el proveedor en los DTE de compra existentes que aún no lo tienen (KF-09)."""

from __future__ import annotations

import frappe

from kontaflow_sv.configuracion.campos_fiscales import instalar_campos_fiscales
from kontaflow_sv.ingesta.servicio import DOCTYPE
from kontaflow_sv.proveedores.servicio import (
	instalar_campos_proveedor,
	resolver_o_crear_proveedor_para_parche,
)

TAMANO_LOTE = 50


def execute() -> None:
	"""Crea los Supplier faltantes y asigna ``proveedor`` con ``set_value``, sin pasar por ``validate``."""
	instalar_campos_fiscales()
	instalar_campos_proveedor()

	ultimo_nombre = ""
	while True:
		lote = frappe.db.sql(
			f"SELECT `name`, `tipo_dte`, `emisor_nit`, `emisor_nrc`, `emisor_tipo_documento`, "
			f"`emisor_nombre`, `dte_original` "
			f"FROM `tab{DOCTYPE}` "
			"WHERE IFNULL(`proveedor`, '') = '' AND `name` > %s "
			"ORDER BY `name` ASC LIMIT %s",
			(ultimo_nombre, TAMANO_LOTE),
			as_dict=True,
		)
		if not lote:
			break
		ultimo_nombre = lote[-1].name
		cambios_en_lote = False

		for indice, dte in enumerate(lote):
			savepoint = f"kf09_2_dte_{indice}"
			frappe.db.savepoint(savepoint)
			try:
				proveedor, advertencias = resolver_o_crear_proveedor_para_parche(
					tipo_dte=dte.tipo_dte or "",
					documento_crudo=dte.emisor_nit,
					nombre_dte=dte.emisor_nombre,
					nrc_dte=dte.emisor_nrc,
					tipo_documento_dte=dte.emisor_tipo_documento,
					dte_original=dte.dte_original,
				)
				if not proveedor:
					if advertencias:
						frappe.log_error(
							title=f"KF-09.2: DTE {dte.name} sin proveedor",
							message="\n".join(advertencias),
						)
					continue
				frappe.db.set_value(
					DOCTYPE,
					dte.name,
					"proveedor",
					proveedor,
					update_modified=False,
				)
				cambios_en_lote = True
			except Exception:
				frappe.db.rollback(save_point=savepoint)
				frappe.log_error(
					title=f"KF-09.2: error al enlazar proveedor en DTE {dte.name}",
					message=frappe.get_traceback(),
				)

		if cambios_en_lote:
			frappe.db.commit()
