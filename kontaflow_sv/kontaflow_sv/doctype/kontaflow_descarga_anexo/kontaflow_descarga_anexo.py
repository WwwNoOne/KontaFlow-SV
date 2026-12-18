import frappe
from frappe import _
from frappe.model.document import Document


class KontaFlowDescargaAnexo(Document):
	"""Bitácora de solo inserción para descargas CSV de los anexos del F-07."""

	def validate(self):
		if not self.is_new():
			frappe.throw(
				_("El registro de descargas de anexos no se puede modificar."),
				title=_("Modificación no permitida"),
			)
