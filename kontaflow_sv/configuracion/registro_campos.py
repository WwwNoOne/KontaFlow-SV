"""Registro único de campos personalizados ``kf_*`` vigentes por DocType.

Reúne todos los campos ``kf_*`` que instala KontaFlow SV en DocTypes estándar (datos fiscales SV,
cuentas de enlace, inventario, plantillas de impuestos, alta de empresa, proveedores, clientes,
facturas de compra y venta, clasificación F-07, tipo de ingreso de Renta y color de empresa en la
franja) para que la limpieza de campos obsoletos en ``after_install`` / ``after_migrate`` nunca
borre un campo vigente, sin importar el orden en que corran los hooks.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from kontaflow_sv.anexos_f07.renta import CAMPOS_RENTA_EMPRESA
from kontaflow_sv.clasificacion.reglas import CAMPOS_CLASIFICACION_EMPRESA
from kontaflow_sv.clientes.reglas import CAMPOS_CLIENTE
from kontaflow_sv.configuracion.alta_empresa import CAMPOS_ALTA_EMPRESA
from kontaflow_sv.configuracion.campos_fiscales import CAMPOS_FISCALES
from kontaflow_sv.configuracion.cuentas_enlace import CAMPOS_CUENTAS_ENLACE
from kontaflow_sv.configuracion.impuestos_sv import CAMPOS_PLANTILLAS_IMPUESTO
from kontaflow_sv.configuracion.inventario import CAMPOS_INVENTARIO_EMPRESA
from kontaflow_sv.factura_compra.reglas import CAMPOS_FACTURA_COMPRA
from kontaflow_sv.factura_venta.reglas import CAMPOS_FACTURA_VENTA
from kontaflow_sv.proveedores.reglas import CAMPOS_PROVEEDOR
from kontaflow_sv.usuarios.reglas_espacio import CAMPOS_COLOR_EMPRESA


def _construir_registro_vigentes() -> dict[str, frozenset[str]]:
	acumulado: dict[str, set[str]] = {}
	for origen in (
		CAMPOS_FISCALES,
		CAMPOS_CUENTAS_ENLACE,
		CAMPOS_INVENTARIO_EMPRESA,
		CAMPOS_PLANTILLAS_IMPUESTO,
		CAMPOS_ALTA_EMPRESA,
		CAMPOS_PROVEEDOR,
		CAMPOS_CLIENTE,
		CAMPOS_FACTURA_COMPRA,
		CAMPOS_FACTURA_VENTA,
		CAMPOS_CLASIFICACION_EMPRESA,
		CAMPOS_RENTA_EMPRESA,
		CAMPOS_COLOR_EMPRESA,
	):
		for doctype, definiciones in origen.items():
			acumulado.setdefault(doctype, set()).update(d["fieldname"] for d in definiciones)
	return {doctype: frozenset(nombres) for doctype, nombres in acumulado.items()}


CAMPOS_KF_VIGENTES: dict[str, frozenset[str]] = _construir_registro_vigentes()


def nombres_kf_obsoletos(doctype: str, campos_existentes: Sequence[Mapping[str, Any]]) -> list[str]:
	"""Devuelve los ``name`` de Custom Field ``kf_*`` en ``doctype`` que no están en ``CAMPOS_KF_VIGENTES``."""
	vigentes = CAMPOS_KF_VIGENTES.get(doctype, frozenset())
	return [
		str(fila["name"])
		for fila in campos_existentes
		if str(fila.get("fieldname") or "").startswith("kf_") and fila.get("fieldname") not in vigentes
	]
