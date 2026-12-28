"""Pruebas de concurrencia real entre la bandeja de DTE y el cierre de período (KF-27.1 · Iteración 2).

Usa procesos reales con conexiones y transacciones independientes (siguiendo ``test_ingesta_concurrente``).
Confirma (``commit``) solo los datos de la empresa con token propio y los limpia de forma confirmada
al terminar, tanto en éxito como en fallo.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from decimal import Decimal

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv.bandeja import servicio as bandeja_servicio
from kontaflow_sv.bandeja.reglas import MENSAJE_CONFLICTO_CONCURRENTE
from kontaflow_sv.ingesta import servicio as ingesta_servicio
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.tests.fixtures import (
	FixturesDePrueba,
	ccf_con_importes,
	marcar_dte_contabilizado_para_prueba,
)
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte,
	borrar_facturas_compra,
	borrar_periodos,
	borrar_proveedores_creados,
)
from kontaflow_sv.tests.utilidades import NIT_PROVEEDOR
from kontaflow_sv.tests.utilidades_periodo import (
	indicar_remanente_cero,
	pdf_minimo_valido,
	registrar_acuse_prueba,
)

DOCTYPE_DTE = "KontaFlow DTE Compra"
DOCTYPE_PERIODO = "KontaFlow Periodo"
NIT_EMPRESA_CONC = "00000000000006"
ESPERA_ARRANQUE = 6.0  # segundos para que ambos procesos inicien Frappe antes de la barrera
D = Decimal


def _snapshot_isolation_activo() -> bool | None:
	try:
		valor = frappe.db.sql("SELECT @@innodb_snapshot_isolation")[0][0]
	except Exception:
		return None
	if isinstance(valor, str):
		return valor.upper() in ("ON", "1", "TRUE")
	return bool(valor)


class TestBandejaConcurrente(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._retirar_fixtures)
		cls.fx.preparar()
		cls.fx.registrar_documentos_proveedor(NIT_PROVEEDOR)
		emp = cls.fx.empresa("BC", NIT_EMPRESA_CONC)
		cls.empresa = emp.name
		cls.abbr = emp.abbr
		cls.fx.asegurar_anio_fiscal(2025, cls.empresa)
		cls.manager = cls.fx.usuario("bcm", cls.empresa, "Accounts Manager")
		frappe.db.commit()

	@classmethod
	def _retirar_fixtures(cls):
		frappe.set_user("Administrator")
		try:
			cls.fx.limpiar()
		finally:
			frappe.db.commit()

	def _limpiar_datos(self):
		empresas = self.fx.nombres_de_empresas()
		self.fx.registrar_proveedores_de_empresas()
		borrar_facturas_compra(empresas)
		borrar_dte(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)
		borrar_proveedores_creados(self.fx.documentos_proveedores, self.fx.proveedores_previos)
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		self._limpiar_datos()

	def tearDown(self):
		frappe.set_user("Administrator")
		self._limpiar_datos()

	def _ingestar(self, n: int, fecha: str, *, gravada: str = "100.00") -> str:
		texto = ccf_con_importes(n, fecha, receptor_nit=NIT_EMPRESA_CONC, gravada=gravada)
		return ingesta_servicio.ingestar_dte_compra(self.empresa, texto)["name"]

	def _lanzar(self, tareas: list[dict]) -> list[dict]:
		"""Lanza un proceso por tarea y devuelve la lista de resultados en el mismo orden."""
		sites_path = os.path.abspath(frappe.local.sites_path)
		base_inicio = time.time() + ESPERA_ARRANQUE
		with tempfile.TemporaryDirectory() as carpeta:
			procesos = []
			for i, tarea in enumerate(tareas):
				cfg = dict(tarea)
				cfg["inicio"] = base_inicio + float(cfg.pop("retraso", 0.0))
				archivo = os.path.join(carpeta, f"tarea_{i}.json")
				with open(archivo, "w", encoding="utf-8") as f:
					json.dump(cfg, f)
				procesos.append(
					subprocess.Popen(
						[
							sys.executable,
							"-m",
							"kontaflow_sv.tests.trabajador_bandeja_concurrente",
							frappe.local.site,
							sites_path,
							archivo,
						],
						cwd=sites_path,
						stdout=subprocess.PIPE,
						stderr=subprocess.PIPE,
						text=True,
					)
				)
			resultados = []
			for proceso in procesos:
				salida, errores = proceso.communicate(timeout=180)
				lineas = [x for x in salida.splitlines() if x.startswith("RESULTADO ")]
				self.assertTrue(
					lineas,
					f"El proceso no devolvió resultado.\nstdout: {salida[-500:]}\nstderr: {errores[-1500:]}",
				)
				resultados.append(json.loads(lineas[-1][len("RESULTADO ") :]))
		# Abrir una instantánea nueva para observar lo confirmado por los procesos hijos.
		frappe.db.rollback()
		return resultados

	def test_cierre_concurrente_rechaza_restaurar_dte_del_periodo(self):
		"""Escenario (a) con restauración concurrente.

		Mutación que detecta: no bloquear el período con FOR UPDATE en cambiar_estado_dte antes
		de validar su estado (permitiría restaurar un DTE descartado en un período que acaba de cerrarse).
		"""
		dte = self._ingestar(1, "2025-03-10", gravada="100.00")
		marzo = f"{self.abbr}-2025-03"
		bandeja_servicio.cambiar_estado_dte(dte, "Descartado", motivo="Descartado previo al cierre")
		indicar_remanente_cero(marzo)
		periodo_servicio.cambiar_estado_periodo(marzo, "En revisión")
		frappe.db.commit()

		res_cierre, res_cambio = self._lanzar(
			[
				{
					"accion": "cerrar_periodo",
					"usuario": self.manager,
					"periodo": marzo,
					"desde_en_revision": True,
					"retraso": 0.0,
					"espera_antes_commit": 2.0,
				},
				{
					"accion": "restaurar_dte",
					"usuario": self.manager,
					"dte": dte,
					"motivo": "Intento durante cierre",
					"retraso": 0.5,
				},
			]
		)

		self.assertEqual(res_cierre["estado"], "ok", res_cierre)
		snapshot_on = _snapshot_isolation_activo()
		if snapshot_on is False:
			self.assertEqual(res_cambio["estado"], "validacion", res_cambio)
			self.assertIn("Cerrado", res_cambio["mensaje"])
		else:
			self.assertIn(res_cambio["estado"], ("validacion", "conflicto"), res_cambio)
			if res_cambio["estado"] == "validacion":
				self.assertIn("Cerrado", res_cambio["mensaje"])
			else:
				self.assertIn(MENSAJE_CONFLICTO_CONCURRENTE, res_cambio["mensaje"])

		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, marzo, "estado"), "Cerrado")
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte, "estado"), "Descartado")
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, marzo, "cantidad_dte"), 0)

	def test_cierre_concurrente_rechaza_traslado_de_dte_hacia_ese_periodo(self):
		"""Escenario (a) con traslado.

		Mutación que detecta: no bloquear los períodos con FOR UPDATE en mover_dte_de_periodo
		(permitiría meter un DTE en un período que acaba de cerrarse).
		"""
		dte = self._ingestar(2, "2025-02-15", gravada="100.00")
		febrero = f"{self.abbr}-2025-02"
		marzo = periodo_servicio.periodo_de(self.empresa, 2025, 3)["name"]
		indicar_remanente_cero(marzo)
		periodo_servicio.cambiar_estado_periodo(marzo, "En revisión")
		frappe.db.commit()

		res_cierre, res_traslado = self._lanzar(
			[
				{
					"accion": "cerrar_periodo",
					"usuario": self.manager,
					"periodo": marzo,
					"desde_en_revision": True,
					"retraso": 0.0,
					"espera_antes_commit": 2.0,
				},
				{
					"accion": "mover_dte",
					"usuario": self.manager,
					"dte": dte,
					"periodo_destino": marzo,
					"motivo": "Intento de traslado durante cierre",
					"retraso": 0.5,
				},
			]
		)

		self.assertEqual(res_cierre["estado"], "ok", res_cierre)
		snapshot_on = _snapshot_isolation_activo()
		if snapshot_on is False:
			self.assertEqual(res_traslado["estado"], "validacion", res_traslado)
			self.assertIn("Cerrado", res_traslado["mensaje"])
		else:
			self.assertIn(res_traslado["estado"], ("validacion", "conflicto"), res_traslado)
			if res_traslado["estado"] == "validacion":
				self.assertIn("Cerrado", res_traslado["mensaje"])
			else:
				self.assertIn(MENSAJE_CONFLICTO_CONCURRENTE, res_traslado["mensaje"])

		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, marzo, "estado"), "Cerrado")
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, marzo, "cantidad_dte"), 0)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte, "periodo"), febrero)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte, "fuera_de_periodo"), 0)

	def test_descarte_concurrente_queda_excluido_de_totales_congelados_al_cerrar(self):
		"""Escenario (b): descarte en curso con espera antes del commit frente a cierre concurrente.

		Mutación que detecta: congelar totales con SELECT sin FOR UPDATE (leería la instantánea
		previa e incluiría el DTE descartado) o no bloquear el período desde la bandeja.
		"""
		dte_cont = self._ingestar(3, "2025-04-10", gravada="100.00")
		marcar_dte_contabilizado_para_prueba(dte_cont)
		dte_descartado = self._ingestar(4, "2025-04-12", gravada="200.00")
		abril = f"{self.abbr}-2025-04"
		indicar_remanente_cero(abril)
		periodo_servicio.cambiar_estado_periodo(abril, "En revisión")
		frappe.db.commit()

		res_descarte, res_cierre = self._lanzar(
			[
				{
					"accion": "descartar_dte",
					"usuario": self.manager,
					"dte": dte_descartado,
					"motivo": "Descarte concurrente con cierre",
					"retraso": 0.0,
					"espera_antes_commit": 2.0,
				},
				{
					"accion": "cerrar_periodo",
					"usuario": self.manager,
					"periodo": abril,
					"desde_en_revision": True,
					"retraso": 0.5,
				},
			]
		)

		self.assertEqual(res_descarte["estado"], "ok", res_descarte)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_descartado, "estado"), "Descartado")

		snapshot_on = _snapshot_isolation_activo()
		if snapshot_on is False:
			self.assertEqual(res_cierre["estado"], "ok", res_cierre)
		else:
			self.assertIn(res_cierre["estado"], ("ok", "conflicto"), res_cierre)
			if res_cierre["estado"] == "conflicto":
				self.assertIn(MENSAJE_CONFLICTO_CONCURRENTE, res_cierre["mensaje"])

		periodo_doc = frappe.get_doc(DOCTYPE_PERIODO, abril)
		if res_cierre["estado"] == "ok":
			self.assertEqual(periodo_doc.estado, "Cerrado")
			self.assertEqual(periodo_doc.cantidad_dte, 1)
			self.assertEqual(D(str(periodo_doc.total_gravado)), D("100"))
			self.assertEqual(D(str(periodo_doc.iva_credito)), D("13"))
		else:
			# Con innodb_snapshot_isolation=ON, el conflicto revierte el cierre entero sin congelar totales.
			self.assertEqual(periodo_doc.estado, "En revisión")
			self.assertFalse(periodo_doc.congelado_en)
			self.assertEqual(periodo_doc.cantidad_dte or 0, 0)
			frappe.set_user(self.manager)
			periodo_servicio.cambiar_estado_periodo(abril, "Declarado", confirmacion="Abril 2025")
			registrar_acuse_prueba(abril)
			periodo_servicio.cambiar_estado_periodo(abril, "Cerrado", confirmacion="Abril 2025")
			periodo_doc = frappe.get_doc(DOCTYPE_PERIODO, abril)
			self.assertEqual(periodo_doc.estado, "Cerrado")
			self.assertEqual(periodo_doc.cantidad_dte, 1)
			self.assertEqual(D(str(periodo_doc.total_gravado)), D("100"))
			self.assertEqual(D(str(periodo_doc.iva_credito)), D("13"))

	def test_cierre_concurrente_no_permite_ingesta_en_periodo_cerrado(self):
		"""Cierre de período en curso con espera antes del commit frente a ingesta concurrente.

		Mutación que detecta: omitir el bloqueo FOR UPDATE y la revalidación de estado en
		asignar_periodo_para_dte (permitiría insertar el nuevo DTE en mayo ya cerrado, fuera
		de sus totales congelados).
		"""
		dte_mayo = self._ingestar(5, "2025-05-10", gravada="100.00")
		marcar_dte_contabilizado_para_prueba(dte_mayo)
		mayo = f"{self.abbr}-2025-05"
		junio = f"{self.abbr}-2025-06"
		indicar_remanente_cero(mayo)
		periodo_servicio.cambiar_estado_periodo(mayo, "En revisión")
		frappe.db.commit()

		crudo_nuevo = ccf_con_importes(6, "2025-05-15", receptor_nit=NIT_EMPRESA_CONC, gravada="250.00")

		res_cierre, res_ingesta = self._lanzar(
			[
				{
					"accion": "cerrar_periodo",
					"usuario": self.manager,
					"periodo": mayo,
					"desde_en_revision": True,
					"retraso": 0.0,
					"espera_antes_commit": 2.0,
				},
				{
					"accion": "ingestar_dte",
					"usuario": self.manager,
					"company": self.empresa,
					"crudo": crudo_nuevo,
					"retraso": 0.5,
				},
			]
		)

		self.assertEqual(res_cierre["estado"], "ok", res_cierre)
		snapshot_on = _snapshot_isolation_activo()
		if snapshot_on is False:
			self.assertEqual(res_ingesta["estado"], "ok", res_ingesta)
		else:
			self.assertIn(res_ingesta["estado"], ("ok", "conflicto"), res_ingesta)
			if res_ingesta["estado"] == "conflicto":
				self.assertIn(MENSAJE_CONFLICTO_CONCURRENTE, res_ingesta["mensaje"])

		periodo_mayo = frappe.get_doc(DOCTYPE_PERIODO, mayo)
		self.assertEqual(periodo_mayo.estado, "Cerrado")
		self.assertEqual(periodo_mayo.cantidad_dte, 1)
		self.assertEqual(D(str(periodo_mayo.total_gravado)), D("100"))
		self.assertEqual(D(str(periodo_mayo.iva_credito)), D("13"))
		# Nunca puede quedar el nuevo DTE dentro del período cerrado.
		self.assertEqual(frappe.db.count(DOCTYPE_DTE, {"company": self.empresa, "periodo": mayo}), 1)

		if res_ingesta["estado"] == "ok":
			dte_nuevo = res_ingesta["resultado"]["name"]
			self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_nuevo, "periodo"), junio)
			self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_nuevo, "fuera_de_periodo"), 1)
			self.assertEqual(frappe.db.count(DOCTYPE_DTE, {"company": self.empresa}), 2)
		else:
			self.assertEqual(frappe.db.count(DOCTYPE_DTE, {"company": self.empresa}), 1)

	def test_dos_registros_simultaneos_del_acuse_no_crean_dos_versiones(self):
		"""Mutación que detecta: registrar el F-07 sin bloquear la fila del período o sin tratar el choque como conflicto."""
		marzo = periodo_servicio.periodo_de(self.empresa, 2025, 3)["name"]
		dte = self._ingestar(60, "2025-03-05")
		marcar_dte_contabilizado_para_prueba(dte)
		indicar_remanente_cero(marzo)
		periodo_servicio.cambiar_estado_periodo(marzo, "En revisión")
		periodo_servicio.cambiar_estado_periodo(marzo, "Declarado", confirmacion="Marzo 2025")
		urls = [
			frappe.get_doc(
				{
					"doctype": "File",
					"file_name": f"acuse_concurrente_{i}.pdf",
					"attached_to_doctype": DOCTYPE_PERIODO,
					"attached_to_name": marzo,
					"is_private": 1,
					"content": pdf_minimo_valido(f"Acuse concurrente {i}"),
				}
			)
			.insert(ignore_permissions=True)
			.file_url
			for i in (1, 2)
		]
		frappe.db.commit()

		resultados = self._lanzar(
			[
				{
					"accion": "registrar_acuse",
					"periodo": marzo,
					"file_url": url,
					"usuario": self.manager,
					"espera_antes_commit": 1.5,
				}
				for url in urls
			]
		)

		versiones = frappe.get_all(
			"KontaFlow F07 Presentado",
			filters={"periodo": marzo},
			fields=["name", "version", "acuse_f07", "acuse_f07_sha256", "anexo3_archivo"],
		)
		self.assertEqual(len(versiones), 1, resultados)
		self.assertEqual(versiones[0].version, 1)
		self.assertIn("ok", [r["estado"] for r in resultados])
		for r in resultados:
			# El segundo se rechaza por conflicto o, si lee después, corrige el acuse de la misma versión.
			self.assertIn(r["estado"], ("ok", "conflicto"), resultados)
		periodo = frappe.get_doc(DOCTYPE_PERIODO, marzo)
		self.assertEqual(periodo.f07_vigente, versiones[0].name)
		self.assertEqual(periodo.acuse_f07_sha256, versiones[0].acuse_f07_sha256)
		self.assertTrue(os.path.exists(frappe.get_site_path(versiones[0].anexo3_archivo.lstrip("/"))))
