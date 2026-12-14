import json

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime

from kontaflow_sv.bandeja.reglas import ESTADO_RECIBIDO, ESTADOS_VALIDOS

_CAMPOS_META = {
	"name",
	"owner",
	"creation",
	"modified",
	"modified_by",
	"docstatus",
	"idx",
	"parent",
	"parenttype",
	"parentfield",
	"doctype",
}

_CAMPOS_FLUJO = {
	"estado",
	"periodo",
	"fuera_de_periodo",
	"proveedor",
	"factura_compra",
	"clasif_tipo_operacion",
	"clasif_clasificacion",
	"clasif_sector",
	"clasif_tipo_costo_gasto",
	"clasif_origen",
	"bitacora",
}

_CAMPOS_IGNORADOS_FIRMA = _CAMPOS_META | _CAMPOS_FLUJO


def _normalizar_dt(valor):
	if not valor:
		return None
	return get_datetime(valor)


def _instantanea_bitacora(doc) -> list[tuple]:
	return [
		(
			fila.name,
			_normalizar_dt(fila.fecha),
			fila.usuario or "",
			fila.accion or "",
			fila.estado_anterior or "",
			fila.estado_nuevo or "",
			fila.periodo_anterior or "",
			fila.periodo_nuevo or "",
			fila.motivo or "",
		)
		for fila in (doc.get("bitacora") or [])
	]


def _firma(doc) -> str:
	"""Contenido fiscal del documento y de sus filas, para detectar cualquier cambio posterior a la ingesta.

	Deja fuera los campos de flujo (``estado``, ``periodo``, ``fuera_de_periodo``, ``proveedor``,
	``factura_compra``, ``clasif_*`` y ``bitacora``), que se protegen aparte mediante ``flags.cambio_flujo_autorizado``.
	"""
	datos = {k: v for k, v in doc.as_dict(no_nulls=False).items() if k not in _CAMPOS_IGNORADOS_FIRMA}
	for clave, valor in list(datos.items()):
		if isinstance(valor, list):
			datos[clave] = [{k: v for k, v in fila.items() if k not in _CAMPOS_META} for fila in valor]
	return json.dumps(datos, default=str, sort_keys=True)


class KontaFlowDTECompra(Document):
	"""DTE de compra recibido. Su contenido fiscal es inmutable tras la ingesta.

	El nombre es ``<abreviatura de la empresa>-<codigoGeneracion>``. La abreviatura de Company es
	única, así que la clave primaria de la base de datos garantiza un solo registro por
	(empresa, codigoGeneracion), incluso con inserciones concurrentes.
	"""

	def autoname(self):
		abreviatura = frappe.get_cached_value("Company", self.company, "abbr")
		self.name = f"{abreviatura}-{self.codigo_generacion}"

	def validate(self):
		# Los datos fiscales salen del parser, no de la captura manual: sin esa marca no se crea ni se edita.
		if self.is_new():
			if not self.flags.ingesta_validada:
				frappe.throw(
					_("Los DTE de compra se registran mediante la ingesta, no se crean a mano."),
					title=_("Registro no permitido"),
				)
			if not self.estado:
				self.estado = ESTADO_RECIBIDO
			if self.estado != ESTADO_RECIBIDO:
				frappe.throw(
					_("Un DTE de compra nuevo solo puede registrarse en estado «Recibido»."),
					title=_("Estado no permitido"),
				)
			if self.get("bitacora"):
				frappe.throw(
					_("Un DTE de compra nuevo no puede registrarse con entradas en la bitácora."),
					title=_("Bitácora no permitida"),
				)
			if self.get("factura_compra"):
				frappe.throw(
					_("Un DTE de compra nuevo no puede registrarse con una factura de compra enlazada."),
					title=_("Factura no permitida"),
				)
			return

		if self.estado not in ESTADOS_VALIDOS:
			frappe.throw(
				_("El estado indicado no es válido para un DTE de compra."),
				title=_("Estado no permitido"),
			)

		antes = self.get_doc_before_save()
		if antes is None:
			return

		if _firma(antes) != _firma(self):
			frappe.throw(
				_("El DTE recibido no se puede modificar: se conserva tal como llegó."),
				title=_("Registro no permitido"),
			)

		if not self.flags.cambio_flujo_autorizado:
			cambio_flujo = (
				antes.estado != self.estado
				or (antes.periodo or "") != (self.periodo or "")
				or bool(antes.fuera_de_periodo) != bool(self.fuera_de_periodo)
				or (antes.proveedor or "") != (self.proveedor or "")
				or (antes.factura_compra or "") != (self.factura_compra or "")
				or (antes.clasif_tipo_operacion or "") != (self.clasif_tipo_operacion or "")
				or (antes.clasif_clasificacion or "") != (self.clasif_clasificacion or "")
				or (antes.clasif_sector or "") != (self.clasif_sector or "")
				or (antes.clasif_tipo_costo_gasto or "") != (self.clasif_tipo_costo_gasto or "")
				or (antes.clasif_origen or "") != (self.clasif_origen or "")
				or _instantanea_bitacora(antes) != _instantanea_bitacora(self)
			)
			if cambio_flujo:
				frappe.throw(
					_(
						"El estado, el período, el proveedor, la clasificación, la factura de compra y la "
						"bitácora del DTE solo se pueden cambiar mediante las acciones del flujo, no "
						"editándolos manualmente."
					),
					title=_("Cambio no permitido"),
				)
