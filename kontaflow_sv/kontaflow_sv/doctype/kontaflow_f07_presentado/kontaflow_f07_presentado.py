import frappe
from frappe import _
from frappe.model.document import Document

# Único cambio permitido en una versión: sustituir un acuse equivocado, y solo desde
# «registrar_acuse_f07» (KF-14.3 §5). El número y la fecha se leen de ese mismo acuse.
CAMPOS_CORREGIBLES: frozenset[str] = frozenset(
	{
		"acuse_f07",
		"acuse_f07_nombre",
		"acuse_f07_sha256",
		"numero_declaracion",
		"fecha_presentacion",
	}
)
INDICE_PERIODO_VERSION = "kf_f07_periodo_version_unica"


def nombre_version_f07(periodo: str, version: int) -> str:
	"""Nombre determinista de una versión: impide por clave primaria dos versiones iguales."""
	return f"{periodo}-F07-{int(version)}"


class KontaFlowF07Presentado(Document):
	"""Una declaración F-07 tal como se presentó: solo inserción, una fila por versión y período."""

	def autoname(self):
		self.name = nombre_version_f07(self.periodo, self.version)

	def before_insert(self):
		if not self.flags.registro_autorizado:
			frappe.throw(
				_("El F-07 presentado se guarda al registrar su acuse; no se puede crear a mano."),
				title=_("Creación no permitida"),
			)

	def validate(self):
		if self.is_new():
			return
		antes = self.get_doc_before_save()
		if self.flags.correccion_acuse_autorizada and antes is not None:
			campos = [
				df.fieldname
				for df in self.meta.fields
				if df.fieldtype not in ("Section Break", "Column Break")
				and df.fieldname not in CAMPOS_CORREGIBLES
			]
			if not any(self.has_value_changed(campo) for campo in campos):
				return
		frappe.throw(
			_(
				"Un F-07 presentado no se puede modificar. Para corregirlo, reabra el período y "
				"presente una modificatoria."
			),
			title=_("Modificación no permitida"),
		)

	def before_rename(self, *args, **kwargs):
		frappe.throw(
			_("Un F-07 presentado no se puede renombrar."),
			title=_("Modificación no permitida"),
		)

	def on_trash(self):
		from kontaflow_sv.periodo.f07_presentado import retirar_version_del_periodo

		retirar_version_del_periodo(self)


def on_doctype_update():
	frappe.db.add_unique(
		"KontaFlow F07 Presentado",
		["periodo", "version"],
		constraint_name=INDICE_PERIODO_VERSION,
	)
