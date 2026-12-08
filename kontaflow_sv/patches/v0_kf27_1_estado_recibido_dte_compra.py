"""Actualiza a «Recibido» los DTE de compra creados en estado «Borrador» (KF-27.1)."""

from __future__ import annotations

import frappe

from kontaflow_sv.bandeja.reglas import ESTADO_RECIBIDO
from kontaflow_sv.ingesta.servicio import DOCTYPE


def execute() -> None:
	"""Pasa los DTE de compra en estado «Borrador» a «Recibido» sin pasar por ``validate``."""
	frappe.db.sql(
		f"UPDATE `tab{DOCTYPE}` SET `estado` = %(nuevo)s WHERE `estado` = %(anterior)s",
		{"nuevo": ESTADO_RECIBIDO, "anterior": "Borrador"},
	)
