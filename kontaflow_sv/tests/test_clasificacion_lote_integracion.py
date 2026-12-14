"""Pruebas de integración (con MariaDB) para clasificación en lote de DTE de compra (KF-05-6.2).

Los lotes hacen ``commit`` por cada DTE procesado y ``rollback`` cuando un DTE falla. Por eso los
fixtures usan un token propio y toda limpieza se ejecuta de forma explícita con ``FixturesDePrueba``
y ``tests/limpieza.py`` (incluyendo Supplier, Address, Contact, ``Error Log`` y años fiscales).
"""

from __future__ import annotations

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.bandeja.reglas import ACCION_CLASIFICACION, ESTADO_DESCARTADO
from kontaflow_sv.bandeja.servicio import cambiar_estado_dte
from kontaflow_sv.clasificacion import lote as modulo_lote
from kontaflow_sv.clasificacion.reglas import (
	MENSAJE_CLASIFICACION_MANUAL_NO_SUSTITUYE,
	MENSAJE_CLASIFICAR_DESCARTADO,
	MENSAJE_SIN_CLASIFICACION_POR_DEFECTO,
	ORIGEN_EMPRESA,
	ORIGEN_MANUAL,
	ORIGEN_PROVEEDOR,
	ORIGEN_SIN_CLASIFICAR,
	RESULTADO_CLASIFICADO,
	RESULTADO_SIN_CAMBIOS,
)
from kontaflow_sv.clasificacion.servicio import instalar_campos_clasificacion
from kontaflow_sv.factura_compra.reglas import (
	MENSAJE_LOTE_ERROR_INESPERADO,
	RESULTADO_ERROR,
	RESULTADO_OMITIDO,
)
from kontaflow_sv.ingesta import servicio as ingesta_servicio
from kontaflow_sv.periodo.reglas import ESTADO_DECLARADO, ESTADO_EN_REVISION
from kontaflow_sv.periodo.servicio import cambiar_estado_periodo
from kontaflow_sv.proveedores.servicio import instalar_campos_proveedor
from kontaflow_sv.tests.fixtures import FixturesDePrueba, ccf_con_importes
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte,
	borrar_periodos,
	borrar_proveedores_creados,
)

NIT_EMP_CL_A = "06149000000601"
NIT_EMP_CL_B = "06149000000602"
DOCTYPE_DTE = "KontaFlow DTE Compra"

CLASIF_GASTO_ADMIN = (
	"1 - Gravada",
	"2 - Gasto",
	"2 - Comercio",
	"2 - Gastos de administración sin donación",
)
CLASIF_GASTO_VENTA = (
	"1 - Gravada",
	"2 - Gasto",
	"2 - Comercio",
	"1 - Gastos de venta sin donación",
)
CLASIF_COSTO_INDUSTRIA = (
	"1 - Gravada",
	"1 - Costo",
	"1 - Industria",
	"6 - Costos indirectos de fabricación",
)


class TestClasificacionLoteIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		instalar_campos_clasificacion()
		instalar_campos_proveedor()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._retirar_fixtures)
		cls.fx.preparar()
		cls.emp_a = cls.fx.empresa("CLA", NIT_EMP_CL_A)
		cls.emp_b = cls.fx.empresa("CLB", NIT_EMP_CL_B)
		cls.fx.asegurar_anio_fiscal(2026, cls.emp_a.name)
		cls.fx.asegurar_anio_fiscal(2026, cls.emp_b.name)
		cls.usuario_a = cls.fx.usuario("cla", cls.emp_a.name, "Accounts User")
		cls.usuario_sin_rol = cls.fx.usuario("clp", cls.emp_a.name, "Purchase User")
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
		borrar_dte(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)
		if self.fx.documentos_proveedores:
			borrar_proveedores_creados(self.fx.documentos_proveedores, self.fx.proveedores_previos)
		for emp in empresas:
			frappe.db.set_value(
				"Company",
				emp,
				{
					"kf_clasif_tipo_operacion": "",
					"kf_clasif_clasificacion": "",
					"kf_clasif_sector": "",
					"kf_clasif_tipo_costo_gasto": "",
				},
				update_modified=False,
			)

	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		frappe.local.message_log = []
		self._limpiar_datos()
		frappe.db.commit()

	def tearDown(self):
		frappe.set_user("Administrator")
		self._limpiar_datos()
		frappe.db.commit()
		super().tearDown()

	def _nit_unico(self, sufijo: int) -> str:
		nit = f"97000000{sufijo:06d}"
		self.fx.registrar_documentos_proveedor(nit)
		return nit

	def _ingestar_ccf(
		self,
		numero: int,
		*,
		empresa: str | None = None,
		receptor_nit: str | None = None,
		fecha: str = "2026-10-15",
	) -> str:
		company = empresa or self.emp_a.name
		nit_rec = receptor_nit or (NIT_EMP_CL_B if company == self.emp_b.name else NIT_EMP_CL_A)
		nit = self._nit_unico(numero)
		dte_json = ccf_con_importes(
			numero,
			fecha,
			gravada="100.00",
			receptor_nit=nit_rec,
			**{"emisor.nit": nit, "emisor.nombre": f"PROV CL LOTE {numero} {self.fx.token}"},
		)
		res = ingesta_servicio.ingestar_dte_compra(company, dte_json)
		return res["name"]

	def _fijar_clasificacion_empresa(self, company: str, clasif: tuple[str, str, str, str]) -> None:
		comp = frappe.get_doc("Company", company)
		comp.kf_clasif_tipo_operacion = clasif[0]
		comp.kf_clasif_clasificacion = clasif[1]
		comp.kf_clasif_sector = clasif[2]
		comp.kf_clasif_tipo_costo_gasto = clasif[3]
		comp.save(ignore_permissions=True)

	def _borrar_error_log(self, titulo: str) -> None:
		frappe.set_user("Administrator")
		for nombre in frappe.get_all("Error Log", filters={"method": titulo}, pluck="name"):
			frappe.delete_doc("Error Log", nombre, ignore_permissions=True)
		frappe.db.commit()

	def test_clasificar_en_lote_tanda_mixta_respeta_orden_y_estados(self):
		"""Mutación que detecta: alterar orden, no detectar sin_cambios o clasificar DTE descartado/en período declarado."""
		# 1. Sin clasificar -> clasificado, origen Manual y bitácora
		dte_1 = self._ingestar_ccf(601)
		# 2. Ya manual con los mismos valores -> sin_cambios
		dte_2 = self._ingestar_ccf(602)
		api.clasificar_dte_compra(dte_2, *CLASIF_GASTO_VENTA)
		# 3. Descartado -> omitido
		dte_3 = self._ingestar_ccf(603)
		cambiar_estado_dte(dte_3, ESTADO_DESCARTADO, motivo="Descartado en lote")
		# 4. De un período declarado -> omitido
		dte_4 = self._ingestar_ccf(604, fecha="2026-08-10")
		periodo_decl = frappe.db.get_value(DOCTYPE_DTE, dte_4, "periodo")
		cambiar_estado_periodo(periodo_decl, ESTADO_EN_REVISION)
		cambiar_estado_periodo(periodo_decl, ESTADO_DECLARADO)
		frappe.db.commit()

		entrada = [dte_1, dte_2, dte_3, dte_4]
		salida = api.clasificar_lote_dte_compra(entrada, *CLASIF_GASTO_VENTA)

		self.assertEqual([r["dte"] for r in salida], entrada)
		self.assertEqual(getattr(frappe.local, "message_log", []), [])

		# 1. Clasificado
		self.assertEqual(salida[0]["resultado"], RESULTADO_CLASIFICADO)
		self.assertEqual(salida[0]["clasificacion"], "1-2-2-1")
		self.assertEqual(salida[0]["origen"], ORIGEN_MANUAL)
		self.assertIsNone(salida[0]["motivo"])
		doc_1 = frappe.get_doc(DOCTYPE_DTE, dte_1)
		self.assertEqual(doc_1.clasif_origen, ORIGEN_MANUAL)
		self.assertEqual(len(doc_1.bitacora), 1)
		self.assertEqual(doc_1.bitacora[0].accion, ACCION_CLASIFICACION)
		self.assertEqual(doc_1.bitacora[0].motivo, "Q-R-S-T: 1-2-2-1 (antes: sin clasificar)")

		# 2. Sin cambios
		self.assertEqual(salida[1]["resultado"], RESULTADO_SIN_CAMBIOS)
		self.assertEqual(salida[1]["clasificacion"], "1-2-2-1")
		self.assertEqual(salida[1]["origen"], ORIGEN_MANUAL)
		self.assertIsNone(salida[1]["motivo"])
		self.assertEqual(len(frappe.get_doc(DOCTYPE_DTE, dte_2).bitacora), 1)

		# 3. Descartado -> omitido
		self.assertEqual(salida[2]["resultado"], RESULTADO_OMITIDO)
		self.assertEqual(salida[2]["motivo"], MENSAJE_CLASIFICAR_DESCARTADO)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_3, "clasif_origen"), ORIGEN_SIN_CLASIFICAR)

		# 4. Período declarado -> omitido
		self.assertEqual(salida[3]["resultado"], RESULTADO_OMITIDO)
		self.assertIn("«Declarado»", salida[3]["motivo"])
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_4, "clasif_origen"), ORIGEN_SIN_CLASIFICAR)

	def test_aplicar_por_defecto_tanda_mixta_y_recalculo_al_cambiar_empresa(self):
		"""Mutación que detecta: sobrescribir Manual, no priorizar Proveedor sobre Empresa o no recalcular Empresa."""
		# 1. Sin clasificar en emp_a (luego le pondremos clasificación a emp_a)
		dte_1 = self._ingestar_ccf(610, empresa=self.emp_a.name)
		# 2. Con fila del proveedor en emp_a -> Proveedor
		dte_2 = self._ingestar_ccf(611, empresa=self.emp_a.name)
		prov_2 = frappe.db.get_value(DOCTYPE_DTE, dte_2, "proveedor")
		sup_2 = frappe.get_doc("Supplier", prov_2)
		sup_2.append(
			"kf_cuentas_gasto",
			{
				"company": self.emp_a.name,
				"tipo_operacion": CLASIF_COSTO_INDUSTRIA[0],
				"clasificacion": CLASIF_COSTO_INDUSTRIA[1],
				"sector": CLASIF_COSTO_INDUSTRIA[2],
				"tipo_costo_gasto": CLASIF_COSTO_INDUSTRIA[3],
			},
		)
		sup_2.save(ignore_permissions=True)
		# 3. Manual -> omitido
		dte_3 = self._ingestar_ccf(612, empresa=self.emp_a.name)
		api.clasificar_dte_compra(dte_3, *CLASIF_GASTO_VENTA)
		# 4. Sin ningún predeterminado (en emp_b que no tiene clasificación) -> omitido
		dte_4 = self._ingestar_ccf(613, empresa=self.emp_b.name)

		# Ahora damos clasificación por defecto a emp_a y cargamos dte_5 para que ya nazca con origen Empresa
		self._fijar_clasificacion_empresa(self.emp_a.name, CLASIF_GASTO_ADMIN)
		# 5. Ya con el mismo origen (Empresa) y mismos valores -> sin_cambios
		dte_5 = self._ingestar_ccf(614, empresa=self.emp_a.name)
		frappe.db.commit()

		entrada = [dte_1, dte_2, dte_3, dte_4, dte_5]
		salida = api.aplicar_clasificacion_por_defecto_lote(entrada)

		self.assertEqual([r["dte"] for r in salida], entrada)
		self.assertEqual(getattr(frappe.local, "message_log", []), [])

		# 1. Empresa
		self.assertEqual(salida[0]["resultado"], RESULTADO_CLASIFICADO)
		self.assertEqual(salida[0]["origen"], ORIGEN_EMPRESA)
		self.assertEqual(salida[0]["clasificacion"], "1-2-2-2")
		doc_1 = frappe.get_doc(DOCTYPE_DTE, dte_1)
		self.assertEqual(doc_1.clasif_origen, ORIGEN_EMPRESA)
		self.assertEqual(
			doc_1.bitacora[-1].motivo,
			"Q-R-S-T: 1-2-2-2 por defecto de la empresa (antes: sin clasificar)",
		)

		# 2. Proveedor
		self.assertEqual(salida[1]["resultado"], RESULTADO_CLASIFICADO)
		self.assertEqual(salida[1]["origen"], ORIGEN_PROVEEDOR)
		self.assertEqual(salida[1]["clasificacion"], "1-1-1-6")
		doc_2 = frappe.get_doc(DOCTYPE_DTE, dte_2)
		self.assertEqual(doc_2.clasif_origen, ORIGEN_PROVEEDOR)
		self.assertEqual(
			doc_2.bitacora[-1].motivo,
			"Q-R-S-T: 1-1-1-6 por defecto del proveedor (antes: sin clasificar)",
		)

		# 3. Manual -> omitido y sin tocar
		self.assertEqual(salida[2]["resultado"], RESULTADO_OMITIDO)
		self.assertEqual(salida[2]["motivo"], MENSAJE_CLASIFICACION_MANUAL_NO_SUSTITUYE)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_3, "clasif_origen"), ORIGEN_MANUAL)
		self.assertEqual(
			frappe.db.get_value(DOCTYPE_DTE, dte_3, "clasif_tipo_costo_gasto"),
			CLASIF_GASTO_VENTA[3],
		)

		# 4. Sin predeterminado -> omitido con su motivo
		self.assertEqual(salida[3]["resultado"], RESULTADO_OMITIDO)
		self.assertEqual(salida[3]["motivo"], MENSAJE_SIN_CLASIFICACION_POR_DEFECTO)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_4, "clasif_origen"), ORIGEN_SIN_CLASIFICAR)

		# 5. Ya con el mismo origen y valores -> sin_cambios
		self.assertEqual(salida[4]["resultado"], RESULTADO_SIN_CAMBIOS)
		self.assertEqual(salida[4]["origen"], ORIGEN_EMPRESA)
		self.assertEqual(salida[4]["clasificacion"], "1-2-2-2")

		# Cambiar la clasificación de la empresa y volver a aplicar recalcula el DTE con origen «Empresa»
		self._fijar_clasificacion_empresa(self.emp_a.name, CLASIF_GASTO_VENTA)
		frappe.db.commit()

		recalculo = api.aplicar_clasificacion_por_defecto_lote([dte_1])
		self.assertEqual(recalculo[0]["resultado"], RESULTADO_CLASIFICADO)
		self.assertEqual(recalculo[0]["origen"], ORIGEN_EMPRESA)
		self.assertEqual(recalculo[0]["clasificacion"], "1-2-2-1")
		doc_1.reload()
		self.assertEqual(doc_1.clasif_tipo_costo_gasto, CLASIF_GASTO_VENTA[3])
		self.assertEqual(
			doc_1.bitacora[-1].motivo,
			"Q-R-S-T: 1-2-2-1 por defecto de la empresa (antes: 1-2-2-2, origen Empresa)",
		)

	def test_fallo_inesperado_revierte_dte_registra_error_log_y_procesa_siguiente(self):
		"""Mutación que detecta: quitar el rollback por DTE o abortar el lote ante un fallo inesperado."""
		dte_falla = self._ingestar_ccf(620)
		dte_ok = self._ingestar_ccf(621)
		frappe.db.commit()

		titulo_error = f"Error inesperado al clasificar DTE en lote ({dte_falla})"[:140]
		self.addCleanup(self._borrar_error_log, titulo_error)

		clasificar_real = modulo_lote.clasificar_dte_compra

		def clasificar_con_fallo(dte, *args, **kwargs):
			res = clasificar_real(dte, *args, **kwargs)
			if dte == dte_falla:
				raise RuntimeError("Fallo inesperado tras guardar DTE KF-05-6.2")
			return res

		with patch.object(modulo_lote, "clasificar_dte_compra", side_effect=clasificar_con_fallo):
			salida = api.clasificar_lote_dte_compra([dte_falla, dte_ok], *CLASIF_GASTO_VENTA)

		self.assertEqual(len(salida), 2)
		self.assertEqual(salida[0]["resultado"], RESULTADO_ERROR)
		self.assertEqual(salida[0]["motivo"], MENSAJE_LOTE_ERROR_INESPERADO)
		self.assertEqual(salida[1]["resultado"], RESULTADO_CLASIFICADO)
		self.assertEqual(salida[1]["clasificacion"], "1-2-2-1")

		frappe.db.rollback()
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_falla, "clasif_origen"), ORIGEN_SIN_CLASIFICAR)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_ok, "clasif_origen"), ORIGEN_MANUAL)
		self.assertTrue(frappe.get_all("Error Log", filters={"method": titulo_error}, pluck="name"))

	def test_once_dte_rechaza_tanda_entera_sin_procesar_ninguno(self):
		"""Mutación que detecta: permitir más de 10 DTE por llamada en cualquiera de los dos lotes."""
		dtes = [self._ingestar_ccf(630 + i) for i in range(11)]
		frappe.db.commit()

		with self.assertRaises(frappe.ValidationError) as ctx_clasif:
			api.clasificar_lote_dte_compra(dtes, *CLASIF_GASTO_VENTA)
		self.assertIn("10", str(ctx_clasif.exception))

		with self.assertRaises(frappe.ValidationError) as ctx_aplicar:
			api.aplicar_clasificacion_por_defecto_lote(dtes)
		self.assertIn("10", str(ctx_aplicar.exception))

		for nombre in dtes:
			self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, nombre, "clasif_origen"), ORIGEN_SIN_CLASIFICAR)

	def test_dte_de_otra_empresa_sin_acceso_rechaza_tanda_con_permission_error(self):
		"""Mutación que detecta: validar acceso empresa a empresa durante el bucle en lugar de antes de procesar."""
		dte_a = self._ingestar_ccf(650, empresa=self.emp_a.name)
		dte_b = self._ingestar_ccf(651, empresa=self.emp_b.name)
		frappe.db.commit()

		frappe.set_user(self.usuario_a)
		with self.assertRaises(frappe.PermissionError) as ctx:
			api.clasificar_lote_dte_compra([dte_a, dte_b], *CLASIF_GASTO_VENTA)
		self.assertIn("No tiene acceso a la empresa", str(ctx.exception))

		frappe.set_user("Administrator")
		frappe.db.rollback()
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_a, "clasif_origen"), ORIGEN_SIN_CLASIFICAR)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_b, "clasif_origen"), ORIGEN_SIN_CLASIFICAR)

	def test_usuario_sin_rol_revision_rechaza_tanda_con_permission_error(self):
		"""Mutación que detecta: omitir la comprobación de ROLES_REVISION al inicio del lote."""
		dte_a = self._ingestar_ccf(655, empresa=self.emp_a.name)
		frappe.db.commit()

		frappe.set_user(self.usuario_sin_rol)
		with self.assertRaises(frappe.PermissionError) as ctx:
			api.clasificar_lote_dte_compra([dte_a], *CLASIF_GASTO_VENTA)
		self.assertIn("Su rol no tiene permiso para clasificar DTE de compra.", str(ctx.exception))

		frappe.set_user("Administrator")
		frappe.db.rollback()
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_a, "clasif_origen"), ORIGEN_SIN_CLASIFICAR)

	def test_nombres_repetidos_se_procesan_una_sola_vez(self):
		"""Mutación que detecta: no deduplicar los nombres de DTE antes de procesar el lote."""
		dte_name = self._ingestar_ccf(660)
		frappe.db.commit()

		salida = api.clasificar_lote_dte_compra([dte_name, dte_name, dte_name], *CLASIF_GASTO_VENTA)
		self.assertEqual(len(salida), 1)
		self.assertEqual(salida[0]["dte"], dte_name)
		self.assertEqual(salida[0]["resultado"], RESULTADO_CLASIFICADO)
		self.assertEqual(len(frappe.get_doc(DOCTYPE_DTE, dte_name).bitacora), 1)
