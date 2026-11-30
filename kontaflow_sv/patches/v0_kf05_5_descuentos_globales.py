"""Rellena los descuentos globales por categoría en borradores CCF (03) existentes (KF-05-5)."""

from __future__ import annotations

import frappe

from kontaflow_sv.ingesta.dte_compra import TIPO_DTE, parsear_dte_compra
from kontaflow_sv.ingesta.servicio import DOCTYPE


def execute() -> None:
	"""Relee ``dte_original`` de cada CCF (03) y guarda solo los tres descuentos globales."""
	borradores = frappe.get_all(
		DOCTYPE,
		filters={"tipo_dte": TIPO_DTE},
		fields=["name", "dte_original"],
	)
	for borrador in borradores:
		try:
			resumen = parsear_dte_compra(borrador.dte_original)["resumen"]
		except Exception as err:
			frappe.log_error(
				title=f"KF-05-5: no se pudo parsear {borrador.name}",
				message=f"{err}\n\n{frappe.get_traceback()}",
			)
			print(f"KF-05-5: omitido {borrador.name} (dte_original inválido): {err}")
			continue

		frappe.db.set_value(
			DOCTYPE,
			borrador.name,
			{
				"descu_gravada": resumen["descu_gravada"],
				"descu_exenta": resumen["descu_exenta"],
				"descu_no_suj": resumen["descu_no_suj"],
			},
			update_modified=False,
		)
