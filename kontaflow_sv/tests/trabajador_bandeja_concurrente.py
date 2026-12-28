"""Proceso de apoyo de ``test_bandeja_concurrente``: ejecuta una operación de bandeja o cierre en su
propia conexión y transacción, con una espera opcional antes de confirmar (``commit``).

Uso: ``python -m kontaflow_sv.tests.trabajador_bandeja_concurrente <sitio> <sites_path> <config_json>``.
No es una prueba: lo invoca ``test_bandeja_concurrente`` mediante ``subprocess``.
"""

from __future__ import annotations

import json
import sys
import time

import frappe


def main():
	sitio, sites_path, ruta_config = sys.argv[1:4]
	with open(ruta_config, encoding="utf-8") as f:
		cfg = json.load(f)

	frappe.init(site=sitio, sites_path=sites_path)
	frappe.connect()
	frappe.set_user(cfg.get("usuario") or "Administrator")

	from kontaflow_sv.bandeja import servicio as bandeja_servicio
	from kontaflow_sv.bandeja.reglas import MENSAJE_CONFLICTO_CONCURRENTE
	from kontaflow_sv.periodo import servicio as periodo_servicio
	from kontaflow_sv.tests.utilidades_periodo import registrar_acuse_prueba

	inicio = float(cfg["inicio"])
	while time.time() < inicio:
		time.sleep(0.005)

	try:
		accion = cfg["accion"]
		if accion == "cerrar_periodo":
			periodo = cfg["periodo"]
			confirmacion = frappe.db.get_value("KontaFlow Periodo", periodo, "titulo") or ""
			if cfg.get("desde_en_revision"):
				periodo_servicio.cambiar_estado_periodo(periodo, "Declarado", confirmacion=confirmacion)
				registrar_acuse_prueba(periodo)
			resultado = periodo_servicio.cambiar_estado_periodo(periodo, "Cerrado", confirmacion=confirmacion)
		elif accion == "registrar_acuse":
			resultado = periodo_servicio.registrar_acuse_f07(
				cfg["periodo"], cfg["file_url"], motivo=cfg.get("motivo") or ""
			)
		elif accion == "descartar_dte":
			resultado = bandeja_servicio.cambiar_estado_dte(
				cfg["dte"],
				"Descartado",
				motivo=cfg.get("motivo") or "Descarte concurrente",
			)
		elif accion == "restaurar_dte":
			resultado = bandeja_servicio.cambiar_estado_dte(
				cfg["dte"],
				"Recibido",
				motivo=cfg.get("motivo") or "Restauración concurrente",
			)
		elif accion == "mover_dte":
			resultado = bandeja_servicio.mover_dte_de_periodo(
				cfg["dte"],
				cfg["periodo_destino"],
				motivo=cfg.get("motivo") or "Traslado concurrente",
			)
		elif accion == "ingestar_dte":
			from kontaflow_sv.ingesta import servicio as ingesta_servicio

			resultado = ingesta_servicio.ingestar_dte_compra(
				cfg["company"],
				cfg["crudo"],
			)
		else:
			raise ValueError(f"Acción no soportada: {accion}")

		espera = float(cfg.get("espera_antes_commit") or 0.0)
		if espera > 0:
			time.sleep(espera)

		frappe.db.commit()
		salida = {"estado": "ok", "resultado": resultado}
	except frappe.ValidationError as exc:
		frappe.db.rollback()
		mensaje = str(exc)
		estado = "conflicto" if MENSAJE_CONFLICTO_CONCURRENTE in mensaje else "validacion"
		salida = {"estado": estado, "tipo": type(exc).__name__, "mensaje": mensaje[:300]}
	except frappe.PermissionError as exc:
		frappe.db.rollback()
		salida = {"estado": "permiso", "tipo": type(exc).__name__, "mensaje": str(exc)[:300]}
	except Exception as exc:
		frappe.db.rollback()
		salida = {"estado": "error", "tipo": type(exc).__name__, "mensaje": str(exc)[:300]}
	finally:
		frappe.destroy()

	print("RESULTADO " + json.dumps(salida, default=str))


if __name__ == "__main__":
	main()
