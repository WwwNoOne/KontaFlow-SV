from decimal import Decimal

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime

from kontaflow_sv.periodo.reglas import (
	ESTADO_ABIERTO,
	ErrorTransicion,
	fechas_y_titulo_del_mes,
	nombre_periodo,
	validar_anio_mes,
)

CAMPOS_TOTALES_CONGELADOS: tuple[str, ...] = (
	"cantidad_dte",
	"total_gravado",
	"total_exento",
	"total_no_sujeto",
	"iva_credito",
	"iva_percibido",
	"iva_retenido",
	"monto_total_operacion",
)
CAMPOS_LIBRO_CONGELADO_TEXTO: tuple[str, ...] = (
	"libro_compras_archivo",
	"libro_compras_sha256",
)
CAMPOS_LIBRO_VENTAS_TEXTO: tuple[str, ...] = (
	"libro_ventas_contrib_archivo",
	"libro_ventas_contrib_sha256",
	"libro_ventas_consumidor_archivo",
	"libro_ventas_consumidor_sha256",
)
CAMPOS_LIBRO_VENTAS_FILAS: tuple[str, ...] = (
	"libro_ventas_contrib_filas",
	"libro_ventas_consumidor_filas",
)
CAMPOS_F07_CONGELADOS: tuple[str, ...] = (
	"f07_regla",
	"f07_debito_contribuyentes",
	"f07_debito_consumidor",
	"f07_debito_total",
	"f07_credito_fiscal",
	"f07_remanente_anterior",
	"f07_iva_mes",
	"f07_impuesto_determinado",
	"f07_remanente_siguiente",
	"f07_iva_retenido_a_favor",
	"f07_iva_percibido_a_favor",
	"f07_excedente_anterior",
	"f07_total_a_favor",
	"f07_iva_a_pagar",
	"f07_excedente_siguiente",
	"f07_iva_percibido_por_pagar",
	"f07_iva_retenido_por_pagar",
	"f07_total_a_pagar",
	"f07_reabierto",
	"remanente_anterior_sobre_f07",
	"excedente_anterior_sobre_f07",
)
CAMPOS_F07_TEXTO: tuple[str, ...] = (
	"f07_remanente_origen",
	"f07_excedente_origen",
	"f07_vigente",
)
CAMPOS_ANEXOS_TEXTO: tuple[str, ...] = (
	"anexo1_archivo",
	"anexo1_sha256",
	"anexo2_archivo",
	"anexo2_sha256",
	"anexo3_archivo",
	"anexo3_sha256",
	"anexo5_archivo",
	"anexo5_sha256",
)
CAMPOS_ANEXOS_FILAS: tuple[str, ...] = (
	"anexo1_filas",
	"anexo2_filas",
	"anexo3_filas",
	"anexo5_filas",
)
CAMPOS_REMANENTE_TEXTO: tuple[str, ...] = (
	"remanente_anterior_origen",
	"remanente_anterior_nota",
)
CAMPOS_EXCEDENTE_TEXTO: tuple[str, ...] = (
	"excedente_anterior_origen",
	"excedente_anterior_nota",
)
CAMPOS_ACUSE_TEXTO: tuple[str, ...] = (
	"acuse_f07",
	"acuse_f07_sha256",
	"acuse_f07_subido_por",
)
_CERO = Decimal("0")


def _normalizar_numero(valor) -> Decimal:
	if valor in (None, ""):
		return _CERO
	return Decimal(str(valor))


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
			fila.estado_anterior or "",
			fila.estado_nuevo or "",
			fila.motivo or "",
		)
		for fila in (doc.get("bitacora") or [])
	]


class KontaFlowPeriodo(Document):
	"""Período contable mensual por empresa.

	El nombre es ``<abreviatura de la empresa>-<AAAA>-<MM>``, lo que hace única la combinación
	empresa + año + mes a nivel de clave primaria.
	"""

	def autoname(self):
		if not self.company:
			frappe.throw(_("Indique la empresa del período."), title=_("Período inválido"))
		try:
			anio_int, mes_int = validar_anio_mes(self.anio, self.mes)
		except ErrorTransicion as exc:
			frappe.throw(str(exc), title=_("Período inválido"))
		abreviatura = frappe.get_cached_value("Company", self.company, "abbr")
		if not abreviatura:
			frappe.throw(
				_("La empresa indicada no tiene abreviatura configurada."), title=_("Empresa inválida")
			)
		self.name = nombre_periodo(abreviatura, anio_int, mes_int)

	def validate(self):
		if not self.company:
			frappe.throw(_("Indique la empresa del período."), title=_("Período inválido"))
		try:
			anio_int, mes_int = validar_anio_mes(self.anio, self.mes)
		except ErrorTransicion as exc:
			frappe.throw(str(exc), title=_("Período inválido"))

		fecha_inicio, fecha_fin, titulo = fechas_y_titulo_del_mes(anio_int, mes_int)
		self.anio = anio_int
		self.mes = mes_int
		self.fecha_inicio = fecha_inicio
		self.fecha_fin = fecha_fin
		self.titulo = titulo

		if self.is_new():
			if not self.estado:
				self.estado = ESTADO_ABIERTO
			if self.estado != ESTADO_ABIERTO and not self.flags.transicion_autorizada:
				frappe.throw(
					_("Un período nuevo solo puede crearse en estado «Abierto»."),
					title=_("Estado no permitido"),
				)
		else:
			antes = self.get_doc_before_save()
			if antes is not None:
				if (antes.company, int(antes.anio), int(antes.mes)) != (self.company, anio_int, mes_int):
					frappe.throw(
						_("No puede cambiar la empresa, el año ni el mes de un período existente."),
						title=_("Cambio no permitido"),
					)
				if antes.estado != self.estado and not self.flags.transicion_autorizada:
					frappe.throw(
						_(
							"El estado del período solo se puede cambiar mediante las acciones del flujo, "
							"no editándolo manualmente."
						),
						title=_("Cambio de estado no permitido"),
					)

		self._validar_proteccion_congelados()

	def _validar_proteccion_congelados(self):
		if self.flags.transicion_autorizada:
			return

		if self.is_new():
			if (
				any(_normalizar_numero(self.get(campo)) != _CERO for campo in CAMPOS_TOTALES_CONGELADOS)
				or _normalizar_dt(self.congelado_en) is not None
				or any(bool((self.get(campo) or "").strip()) for campo in CAMPOS_LIBRO_CONGELADO_TEXTO)
				or _normalizar_dt(self.get("libro_compras_congelado_en")) is not None
				or _normalizar_numero(self.get("libro_compras_filas")) != _CERO
			):
				frappe.throw(
					_(
						"Un período nuevo no puede crearse con totales congelados, fecha de congelación "
						"ni libro de compras congelado."
					),
					title=_("Datos congelados no permitidos"),
				)
			if any(bool((self.get(campo) or "").strip()) for campo in CAMPOS_LIBRO_VENTAS_TEXTO) or any(
				_normalizar_numero(self.get(campo)) != _CERO for campo in CAMPOS_LIBRO_VENTAS_FILAS
			):
				frappe.throw(
					_("Un período nuevo no puede crearse con libros de ventas congelados."),
					title=_("Datos congelados no permitidos"),
				)
			if (
				any(_normalizar_numero(self.get(campo)) != _CERO for campo in CAMPOS_F07_CONGELADOS)
				or any(bool((self.get(campo) or "").strip()) for campo in CAMPOS_F07_TEXTO)
				or any(bool((self.get(campo) or "").strip()) for campo in CAMPOS_ANEXOS_TEXTO)
				or any(_normalizar_numero(self.get(campo)) != _CERO for campo in CAMPOS_ANEXOS_FILAS)
				or _normalizar_numero(self.get("remanente_anterior")) != _CERO
				or any(bool((self.get(campo) or "").strip()) for campo in CAMPOS_REMANENTE_TEXTO)
				or _normalizar_numero(self.get("excedente_anterior")) != _CERO
				or any(bool((self.get(campo) or "").strip()) for campo in CAMPOS_EXCEDENTE_TEXTO)
				or any(bool((self.get(campo) or "").strip()) for campo in CAMPOS_ACUSE_TEXTO)
				or _normalizar_dt(self.get("acuse_f07_subido_en")) is not None
			):
				frappe.throw(
					_(
						"Un período nuevo no puede crearse con datos del F-07, remanente, excedente, "
						"anexos congelados ni acuse."
					),
					title=_("Datos fiscales no permitidos"),
				)
			if self.get("bitacora"):
				frappe.throw(
					_("Un período nuevo no puede crearse con entradas en la bitácora."),
					title=_("Bitácora no permitida"),
				)
			return

		antes = self.get_doc_before_save()
		if antes is None:
			return

		if (
			any(
				_normalizar_numero(antes.get(campo)) != _normalizar_numero(self.get(campo))
				for campo in CAMPOS_TOTALES_CONGELADOS
			)
			or _normalizar_dt(antes.congelado_en) != _normalizar_dt(self.congelado_en)
			or any(
				(antes.get(campo) or "") != (self.get(campo) or "") for campo in CAMPOS_LIBRO_CONGELADO_TEXTO
			)
			or _normalizar_dt(antes.get("libro_compras_congelado_en"))
			!= _normalizar_dt(self.get("libro_compras_congelado_en"))
			or _normalizar_numero(antes.get("libro_compras_filas"))
			!= _normalizar_numero(self.get("libro_compras_filas"))
		):
			frappe.throw(
				_(
					"No puede modificar manualmente los totales congelados, la fecha de congelación "
					"ni el libro de compras congelado del período."
				),
				title=_("Cambio no permitido"),
			)

		if any(
			(antes.get(campo) or "") != (self.get(campo) or "") for campo in CAMPOS_LIBRO_VENTAS_TEXTO
		) or any(
			_normalizar_numero(antes.get(campo)) != _normalizar_numero(self.get(campo))
			for campo in CAMPOS_LIBRO_VENTAS_FILAS
		):
			frappe.throw(
				_("No puede modificar manualmente los libros de ventas congelados del período."),
				title=_("Cambio no permitido"),
			)

		if (
			any(
				_normalizar_numero(antes.get(campo)) != _normalizar_numero(self.get(campo))
				for campo in CAMPOS_F07_CONGELADOS
			)
			or any((antes.get(campo) or "") != (self.get(campo) or "") for campo in CAMPOS_F07_TEXTO)
			or any((antes.get(campo) or "") != (self.get(campo) or "") for campo in CAMPOS_ANEXOS_TEXTO)
			or any(
				_normalizar_numero(antes.get(campo)) != _normalizar_numero(self.get(campo))
				for campo in CAMPOS_ANEXOS_FILAS
			)
			or _normalizar_numero(antes.get("remanente_anterior"))
			!= _normalizar_numero(self.get("remanente_anterior"))
			or any((antes.get(campo) or "") != (self.get(campo) or "") for campo in CAMPOS_REMANENTE_TEXTO)
			or _normalizar_numero(antes.get("excedente_anterior"))
			!= _normalizar_numero(self.get("excedente_anterior"))
			or any((antes.get(campo) or "") != (self.get(campo) or "") for campo in CAMPOS_EXCEDENTE_TEXTO)
			or any((antes.get(campo) or "") != (self.get(campo) or "") for campo in CAMPOS_ACUSE_TEXTO)
			or _normalizar_dt(antes.get("acuse_f07_subido_en"))
			!= _normalizar_dt(self.get("acuse_f07_subido_en"))
		):
			frappe.throw(
				_(
					"No puede modificar manualmente los datos del F-07, el remanente, el excedente, "
					"los anexos congelados ni el acuse del período."
				),
				title=_("Cambio no permitido"),
			)

		if _instantanea_bitacora(antes) != _instantanea_bitacora(self):
			frappe.throw(
				_("No puede añadir, modificar ni eliminar entradas de la bitácora manualmente."),
				title=_("Cambio no permitido"),
			)

	def on_trash(self):
		if frappe.db.exists("KontaFlow DTE Compra", {"periodo": self.name}):
			frappe.throw(
				_("No puede eliminar el período {0} porque tiene DTE de compra asociados.").format(self.name),
				title=_("Eliminación no permitida"),
			)
		if frappe.db.exists("KontaFlow F07 Presentado", {"periodo": self.name}):
			frappe.throw(
				_("No puede eliminar el período {0} porque tiene un F-07 presentado.").format(self.name),
				title=_("Eliminación no permitida"),
			)
