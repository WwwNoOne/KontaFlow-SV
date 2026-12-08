from frappe.model.document import Document

from kontaflow_sv.catalogos.nombres import nombre_registro_catalogo


class KontaFlowCatalogoHacienda(Document):
	"""Registro de un catálogo oficial de facturación electrónica de Hacienda (El Salvador).

	El nombre es estable y determinista:
	- ``CAT-008-<departamento>-<codigo>`` para distritos con departamento (por ejemplo ``CAT-008-06-14``).
	- ``CAT-013-<departamento>-<codigo>`` para municipios con departamento (por ejemplo ``CAT-013-05-26``).
	- ``CAT-0xx-<codigo>`` para el resto (incluidos ``CAT-008-00`` y ``CAT-013-00``).
	"""

	def autoname(self):
		self.name = nombre_registro_catalogo(self.catalogo, self.codigo, self.departamento)
