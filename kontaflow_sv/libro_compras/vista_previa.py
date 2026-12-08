"""Filas y totales de la vista previa del Libro de Compras sobre los borradores autorizados de un
período contable.

Solo lee. Los importes guardados se muestran como ``Decimal`` con el signo del Libro de Compras.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

import frappe

from kontaflow_sv.ingesta.dte_compra import TIPO_FSE
from kontaflow_sv.libro_compras.consulta import DOCTYPE, consultar_borradores
from kontaflow_sv.libro_compras.signos import aplicar_signo, importes_netos

COLUMNAS_FISCALES = ("total_gravada", "total_exenta", "total_no_suj", "iva")
CAMPOS_DESCUENTOS = ("descu_gravada", "descu_exenta", "descu_no_suj")
CAMPOS_IMPORTES = (*COLUMNAS_FISCALES, *CAMPOS_DESCUENTOS, "sub_total", "retencion_renta")
COLUMNAS_MONETARIAS = (*COLUMNAS_FISCALES, "compras_sujetos_excluidos", "retencion_renta")

# Fila de la vista previa. Además de las columnas del libro, lleva la trazabilidad del DTE (código de
# generación, sello y NRC del proveedor); el sello o el NRC pueden venir vacíos (``None``).
COLUMNAS = (
	"name",
	"fecha_emision",
	"fuera_de_periodo",
	"tipo_dte",
	"codigo_generacion",
	"numero_control",
	"documento_relacionado",
	"sello_recibido",
	"emisor_nombre",
	"emisor_nit",
	"emisor_nrc",
	*COLUMNAS_MONETARIAS,
	"advertencias",
)


def vista_previa(company: str, periodo: str) -> dict:
	"""``{"filas": [...], "totales": {...}}`` de los borradores de ``company`` en ``periodo``.

	Cada fila trae ``COLUMNAS`` con importes con signo y una lista de advertencias (vacía si no hay).
	``totales`` suma con ``Decimal`` las columnas monetarias de todas las filas.
	Los permisos, la validación del período y el orden son los de ``consultar_borradores``.
	"""
	registros = consultar_borradores(company, periodo)
	importes = _importes_exactos([r.name for r in registros])
	relacionados = _documentos_relacionados([r.name for r in registros if r.tipo_dte in ("05", "06")])

	filas = []
	totales = dict.fromkeys(COLUMNAS_MONETARIAS, Decimal(0))
	for r in registros:
		fila = {columna: r.get(columna) for columna in COLUMNAS if columna not in COLUMNAS_MONETARIAS}
		fila["fuera_de_periodo"] = 1 if r.get("fuera_de_periodo") else 0
		fila["advertencias"] = (r.advertencias or "").splitlines()
		fila["documento_relacionado"] = "; ".join(relacionados.get(r.name, ()))
		montos = aplicar_signo(r.tipo_dte, importes_netos(importes[r.name]))
		sub_total = montos.pop("sub_total")
		montos["compras_sujetos_excluidos"] = sub_total if r.tipo_dte == TIPO_FSE else Decimal(0)
		fila.update(montos)
		for columna, importe in montos.items():
			totales[columna] += importe
		filas.append({columna: fila[columna] for columna in COLUMNAS})
	return {"filas": filas, "totales": totales}


def _importes_exactos(nombres: list[str]) -> dict[str, dict[str, Decimal]]:
	"""Importes guardados, leídos como texto decimal para no pasar por ``float``.

	Frappe convierte los ``DECIMAL`` de MariaDB en ``float`` y ``get_list`` no admite ``CAST``. Por eso
	los importes se leen aparte, **solo** para los nombres que ya devolvió la consulta autorizada.
	"""
	if not nombres:
		return {}
	columnas = ", ".join(f"CAST(`{c}` AS CHAR) AS `{c}`" for c in CAMPOS_IMPORTES)
	filas = frappe.db.sql(
		f"SELECT `name`, {columnas} FROM `tab{DOCTYPE}` WHERE `name` IN %(nombres)s",
		{"nombres": tuple(nombres)},
		as_dict=True,
	)
	importes = {f.name: {c: Decimal(f[c]) for c in CAMPOS_IMPORTES} for f in filas}
	faltan = set(nombres) - set(importes)
	if faltan:  # los DTE no se borran; si faltara alguno, mejor fallar que dar totales incompletos
		raise RuntimeError(f"No se pudieron leer los importes de {len(faltan)} DTE de la consulta.")
	return importes


def _documentos_relacionados(nombres: list[str]) -> dict[str, list[str]]:
	"""Lee los números de documento en el orden guardado, dentro de los borradores autorizados."""
	if not nombres:
		return {}
	filas = frappe.db.sql(
		"""
		SELECT `parent`, `numero_documento`
		FROM `tabKontaFlow DTE Compra Relacionado`
		WHERE `parent` IN %(nombres)s AND `parenttype` = %(doctype)s
		  AND `parentfield` = 'documentos_relacionados'
		ORDER BY `parent`, `idx`
		""",
		{"nombres": tuple(nombres), "doctype": DOCTYPE},
		as_dict=True,
	)
	relacionados = defaultdict(list)
	for fila in filas:
		relacionados[fila.parent].append(fila.numero_documento)
	return relacionados
