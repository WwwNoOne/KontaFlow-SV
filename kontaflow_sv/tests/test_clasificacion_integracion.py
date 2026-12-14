"""Pruebas de integración (con MariaDB, sin commit propio) para clasificación F-07 de compras (KF-05-6.1)."""

from __future__ import annotations

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.bandeja.reglas import (
	ACCION_CLASIFICACION,
	ESTADO_CONTABILIZADO,
	ESTADO_DESCARTADO,
)
from kontaflow_sv.bandeja.servicio import cambiar_estado_dte
from kontaflow_sv.clasificacion.reglas import (
	MENSAJE_CLASIFICACION_PARCIAL,
	MENSAJE_CLASIFICACION_VACIA_ACCION,
	MENSAJE_LOTE_SIN_CLASIFICAR,
	MENSAJE_SIN_CLASIFICAR_APROBAR,
	MENSAJE_SIN_CLASIFICAR_CONTABILIZAR,
	ORIGEN_EMPRESA,
	ORIGEN_MANUAL,
	ORIGEN_PROVEEDOR,
	ORIGEN_SIN_CLASIFICAR,
)
from kontaflow_sv.clasificacion.servicio import instalar_campos_clasificacion
from kontaflow_sv.configuracion.cuentas_enlace import PAPELES_POR_CLAVE
from kontaflow_sv.factura_compra import lote as modulo_lote
from kontaflow_sv.factura_compra.reglas import RESULTADO_OMITIDO
from kontaflow_sv.ingesta import servicio as ingesta_servicio
from kontaflow_sv.partida.reglas import MENSAJE_GASTO_POR_CLASIFICAR
from kontaflow_sv.periodo.reglas import ESTADO_DECLARADO, ESTADO_EN_REVISION
from kontaflow_sv.periodo.servicio import cambiar_estado_periodo, mensaje_conflicto_concurrente
from kontaflow_sv.proveedores.servicio import instalar_campos_proveedor
from kontaflow_sv.tests.fixtures import FixturesDePrueba, ccf_con_importes, fse_con_importes

NIT_EMP_1 = "06149000000501"
NIT_EMP_2 = "06149000000502"

CLASIF_GASTO_COMERCIO = (
	"1 - Gravada",
	"2 - Gasto",
	"2 - Comercio",
	"2 - Gastos de administración sin donación",
)
CLASIF_COSTO_INDUSTRIA = (
	"1 - Gravada",
	"1 - Costo",
	"1 - Industria",
	"6 - Costos indirectos de fabricación",
)
CLASIF_GASTO_VENTA = (
	"1 - Gravada",
	"2 - Gasto",
	"2 - Comercio",
	"1 - Gastos de venta sin donación",
)


def _crear_cuenta_hoja(
	company: str,
	nombre: str,
	root_type: str,
	account_type: str | None = None,
) -> str:
	madre = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": root_type, "is_group": 1},
		"name",
	)
	if not madre:
		raise AssertionError(f"La empresa {company} no tiene grupo {root_type}.")
	doc = frappe.get_doc(
		{
			"doctype": "Account",
			"company": company,
			"account_name": nombre,
			"parent_account": madre,
			"root_type": root_type,
			"account_type": account_type,
			"is_group": 0,
		}
	).insert(ignore_permissions=True)
	return doc.name


def _asegurar_cost_center(company: str, abbr: str) -> str:
	cc = frappe.db.get_value("Company", company, "cost_center")
	if cc:
		return cc
	cc_existente = frappe.db.get_value("Cost Center", {"company": company, "is_group": 0}, "name")
	if cc_existente:
		return cc_existente
	raiz = frappe.db.get_value("Cost Center", {"company": company, "is_group": 1}, "name")
	doc = frappe.get_doc(
		{
			"doctype": "Cost Center",
			"cost_center_name": f"Principal {abbr}",
			"parent_cost_center": raiz,
			"company": company,
			"is_group": 0,
		}
	).insert(ignore_permissions=True)
	return doc.name


def _configurar_empresa_contable(company: str, abbr: str) -> dict[str, str]:
	cxp = frappe.db.get_value(
		"Account",
		{"company": company, "root_type": "Liability", "account_type": "Payable", "is_group": 0},
		"name",
	) or _crear_cuenta_hoja(company, f"Proveedores {abbr}", "Liability", "Payable")
	gasto_por_clasificar = _crear_cuenta_hoja(company, f"Gastos por Clasificar {abbr}", "Expense")
	gasto_propio = _crear_cuenta_hoja(company, f"Servicios Propios {abbr}", "Expense")
	redondeo = _crear_cuenta_hoja(company, f"Diferencias Redondeo {abbr}", "Expense", "Round Off")
	iva_credito = _crear_cuenta_hoja(company, f"IVA Credito Fiscal {abbr}", "Asset", "Tax")
	cost_center = _asegurar_cost_center(company, abbr)

	frappe.db.set_value(
		"Company",
		company,
		{
			PAPELES_POR_CLAVE["proveedores"].campo: cxp,
			PAPELES_POR_CLAVE["gastos_por_clasificar"].campo: gasto_por_clasificar,
			PAPELES_POR_CLAVE["iva_credito"].campo: iva_credito,
			"round_off_account": redondeo,
			"cost_center": cost_center,
			"round_off_cost_center": cost_center,
		},
		update_modified=False,
	)
	return {
		"cxp": cxp,
		"gasto_por_clasificar": gasto_por_clasificar,
		"gasto_propio": gasto_propio,
		"redondeo": redondeo,
		"iva_credito": iva_credito,
		"cost_center": cost_center,
	}


class TestClasificacionIntegracion(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		instalar_campos_clasificacion()
		instalar_campos_proveedor()
		self.fx = FixturesDePrueba()
		self.fx.preparar()
		self.addCleanup(self.fx.limpiar)
		self.emp1 = self.fx.empresa("CL1", NIT_EMP_1)
		self.emp2 = self.fx.empresa("CL2", NIT_EMP_2, clasificacion=CLASIF_GASTO_COMERCIO)
		self.fx.asegurar_anio_fiscal(2026, self.emp1.name)
		self.fx.asegurar_anio_fiscal(2026, self.emp2.name)
		self.cuentas1 = _configurar_empresa_contable(self.emp1.name, self.emp1.abbr)
		self.cuentas2 = _configurar_empresa_contable(self.emp2.name, self.emp2.abbr)
		self.token = self.fx.token

	def _nit_unico(self, sufijo: int) -> str:
		nit = f"96000000{sufijo:06d}"
		self.fx.registrar_documentos_proveedor(nit)
		return nit

	def _ingestar_ccf(
		self,
		numero: int,
		*,
		empresa: str | None = None,
		receptor_nit: str | None = None,
		nit_emisor: str | None = None,
		fecha: str = "2026-10-15",
		gravada: str = "100.00",
	) -> str:
		company = empresa or self.emp1.name
		nit_rec = receptor_nit or (NIT_EMP_2 if company == self.emp2.name else NIT_EMP_1)
		nit = nit_emisor or self._nit_unico(numero)
		dte_json = ccf_con_importes(
			numero,
			fecha,
			gravada=gravada,
			receptor_nit=nit_rec,
			**{"emisor.nit": nit, "emisor.nombre": f"PROV CLASIF {numero} {self.token}"},
		)
		res = ingesta_servicio.ingestar_dte_compra(company, dte_json)
		return res["name"]

	# --- Ingesta ---

	def test_ingesta_sin_predeterminados_queda_sin_clasificar(self):
		"""Mutación que detecta: asignar un origen distinto de «Sin clasificar» cuando ni proveedor ni empresa tienen clasificación."""
		dte_name = self._ingestar_ccf(501, empresa=self.emp1.name)
		dte = frappe.get_doc("KontaFlow DTE Compra", dte_name)
		self.assertEqual(dte.clasif_origen, ORIGEN_SIN_CLASIFICAR)
		self.assertFalse(dte.clasif_tipo_operacion)
		self.assertFalse(dte.clasif_clasificacion)
		self.assertFalse(dte.clasif_sector)
		self.assertFalse(dte.clasif_tipo_costo_gasto)
		self.assertEqual(len(dte.bitacora), 0)

	def test_ingesta_toma_predeterminado_de_empresa_para_ccf_y_fse(self):
		"""Mutación que detecta: omitir la propuesta desde Company al ingestar CCF (03) o FSE (14)."""
		dte_ccf = self._ingestar_ccf(502, empresa=self.emp2.name)
		doc_ccf = frappe.get_doc("KontaFlow DTE Compra", dte_ccf)
		self.assertEqual(doc_ccf.clasif_origen, ORIGEN_EMPRESA)
		self.assertEqual(
			(
				doc_ccf.clasif_tipo_operacion,
				doc_ccf.clasif_clasificacion,
				doc_ccf.clasif_sector,
				doc_ccf.clasif_tipo_costo_gasto,
			),
			CLASIF_GASTO_COMERCIO,
		)

		dui = f"8{503:07d}-1"
		self.fx.registrar_documentos_proveedor(dui.replace("-", ""))
		res_fse = ingesta_servicio.ingestar_dte_compra(
			self.emp2.name,
			fse_con_importes(503, emisor_nit=NIT_EMP_2, tipo_documento="13", num_documento=dui),
		)
		doc_fse = frappe.get_doc("KontaFlow DTE Compra", res_fse["name"])
		self.assertEqual(doc_fse.clasif_origen, ORIGEN_EMPRESA)
		self.assertEqual(doc_fse.clasif_tipo_costo_gasto, CLASIF_GASTO_COMERCIO[3])

	def test_ingesta_prioriza_fila_completa_del_proveedor_sobre_empresa(self):
		"""Mutación que detecta: leer primero Company o ignorar la fila del proveedor en la empresa."""
		nit = self._nit_unico(504)
		sup = frappe.get_doc(
			{
				"doctype": "Supplier",
				"supplier_name": f"SUP PREDET {self.token}",
				"tax_id": nit,
				"kf_documento_normalizado": nit,
			}
		)
		sup.append(
			"kf_cuentas_gasto",
			{
				"company": self.emp2.name,
				"tipo_operacion": CLASIF_COSTO_INDUSTRIA[0],
				"clasificacion": CLASIF_COSTO_INDUSTRIA[1],
				"sector": CLASIF_COSTO_INDUSTRIA[2],
				"tipo_costo_gasto": CLASIF_COSTO_INDUSTRIA[3],
			},
		)
		sup.insert(ignore_permissions=True)

		dte_name = self._ingestar_ccf(504, empresa=self.emp2.name, nit_emisor=nit)
		dte = frappe.get_doc("KontaFlow DTE Compra", dte_name)
		self.assertEqual(dte.clasif_origen, ORIGEN_PROVEEDOR)
		self.assertEqual(
			(
				dte.clasif_tipo_operacion,
				dte.clasif_clasificacion,
				dte.clasif_sector,
				dte.clasif_tipo_costo_gasto,
			),
			CLASIF_COSTO_INDUSTRIA,
		)

	# --- Acción clasificar_dte_compra ---

	def test_clasificar_guarda_manual_bitacora_y_repetir_da_sin_cambios(self):
		"""Mutación que detecta: no registrar bitácora, no detectar sin_cambios o duplicar fila al repetir."""
		dte_name = self._ingestar_ccf(505, empresa=self.emp1.name)

		res1 = api.clasificar_dte_compra(dte_name, *CLASIF_GASTO_VENTA)
		self.assertFalse(res1["sin_cambios"])
		self.assertFalse(res1["proveedor_actualizado"])
		self.assertEqual(res1["origen"], ORIGEN_MANUAL)

		dte = frappe.get_doc("KontaFlow DTE Compra", dte_name)
		self.assertEqual(dte.clasif_origen, ORIGEN_MANUAL)
		self.assertEqual(len(dte.bitacora), 1)
		self.assertEqual(dte.bitacora[0].accion, ACCION_CLASIFICACION)
		self.assertEqual(dte.bitacora[0].estado_anterior, dte.estado)
		self.assertEqual(dte.bitacora[0].estado_nuevo, dte.estado)
		self.assertEqual(dte.bitacora[0].motivo, "Q-R-S-T: 1-2-2-1 (antes: sin clasificar)")

		# Repetir lo mismo: sin_cambios y sin nueva fila en bitácora
		res2 = api.clasificar_dte_compra(dte_name, *CLASIF_GASTO_VENTA)
		self.assertTrue(res2["sin_cambios"])
		dte.reload()
		self.assertEqual(len(dte.bitacora), 1)

	def test_clasificar_rechaza_vacia_y_combinacion_invalida_sin_cambios(self):
		"""Mutación que detecta: aceptar clasificación vacía o combinación incompatible en clasificar_dte_compra."""
		dte_name = self._ingestar_ccf(506, empresa=self.emp1.name)

		with self.assertRaises(frappe.ValidationError) as ctx_vacia:
			api.clasificar_dte_compra(dte_name, "", "", "", "")
		self.assertIn(MENSAJE_CLASIFICACION_VACIA_ACCION, str(ctx_vacia.exception))

		with self.assertRaises(frappe.ValidationError) as ctx_inval:
			api.clasificar_dte_compra(
				dte_name,
				"1 - Gravada",
				"2 - Gasto",
				"2 - Comercio",
				"5 - Costo artículos producidos/comprados interno",
			)
		self.assertIn("2 - Gasto", str(ctx_inval.exception))
		self.assertIn("1, 2 o 3", str(ctx_inval.exception))

		dte = frappe.get_doc("KontaFlow DTE Compra", dte_name)
		self.assertEqual(dte.clasif_origen, ORIGEN_SIN_CLASIFICAR)
		self.assertEqual(len(dte.bitacora), 0)

	def test_clasificar_rechaza_periodo_declarado_y_dte_descartado(self):
		"""Mutación que detecta: omitir validar_periodo_editable o permitir clasificar un DTE descartado."""
		dte_desc = self._ingestar_ccf(507, empresa=self.emp1.name, fecha="2026-09-10")
		cambiar_estado_dte(dte_desc, ESTADO_DESCARTADO, motivo="Duplicado en prueba")
		with self.assertRaises(frappe.ValidationError) as ctx_desc:
			api.clasificar_dte_compra(dte_desc, *CLASIF_GASTO_VENTA)
		self.assertIn("No puede clasificar un DTE descartado", str(ctx_desc.exception))

		dte_decl = self._ingestar_ccf(508, empresa=self.emp1.name, fecha="2026-08-10")
		periodo_decl = frappe.db.get_value("KontaFlow DTE Compra", dte_decl, "periodo")
		cambiar_estado_periodo(periodo_decl, ESTADO_EN_REVISION)
		cambiar_estado_periodo(periodo_decl, ESTADO_DECLARADO)

		with self.assertRaises(frappe.ValidationError) as ctx_decl:
			api.clasificar_dte_compra(dte_decl, *CLASIF_GASTO_VENTA)
		self.assertIn("Declarado", str(ctx_decl.exception))

	def test_clasificar_permite_dte_contabilizado_si_periodo_editable(self):
		"""Mutación que detecta: bloquear la clasificación sobre DTE en estado «Contabilizado» con período editable."""
		dte_name = self._ingestar_ccf(509, empresa=self.emp2.name)
		creada = api.crear_factura_compra(dte_name)
		frappe.get_doc("Purchase Invoice", creada["factura"]).submit()

		dte = frappe.get_doc("KontaFlow DTE Compra", dte_name)
		self.assertEqual(dte.estado, ESTADO_CONTABILIZADO)

		res = api.clasificar_dte_compra(dte_name, *CLASIF_GASTO_VENTA)
		self.assertEqual(res["origen"], ORIGEN_MANUAL)
		dte.reload()
		self.assertEqual(dte.clasif_tipo_costo_gasto, CLASIF_GASTO_VENTA[3])
		self.assertEqual(dte.bitacora[-1].accion, ACCION_CLASIFICACION)
		self.assertEqual(dte.bitacora[-1].motivo, "Q-R-S-T: 1-2-2-1 (antes: 1-2-2-2, origen Empresa)")

	def test_clasificar_exige_acceso_empresa_y_rol_revision(self):
		"""Mutación que detecta: omitir la comprobación de acceso a empresa o de ROLES_REVISION."""
		dte_name = self._ingestar_ccf(510, empresa=self.emp1.name)
		usuario_otra_emp = self.fx.usuario("clotra", self.emp2.name, "Accounts User")
		usuario_sin_rol = self.fx.usuario("clsinrol", self.emp1.name, "Purchase User")

		frappe.set_user(usuario_otra_emp)
		try:
			with self.assertRaises(frappe.PermissionError):
				api.clasificar_dte_compra(dte_name, *CLASIF_GASTO_VENTA)
		finally:
			frappe.set_user("Administrator")

		frappe.set_user(usuario_sin_rol)
		try:
			with self.assertRaises(frappe.PermissionError):
				api.clasificar_dte_compra(dte_name, *CLASIF_GASTO_VENTA)
		finally:
			frappe.set_user("Administrator")

	# --- guardar_en_proveedor ---

	def test_guardar_en_proveedor_crea_fila_sin_cuenta_y_partida_usa_por_clasificar(self):
		"""Mutación que detecta: exigir cuenta_gasto al guardar desde DTE o romper el respaldo «Gastos por clasificar»."""
		dte_name = self._ingestar_ccf(511, empresa=self.emp1.name)
		dte = frappe.get_doc("KontaFlow DTE Compra", dte_name)
		proveedor = dte.proveedor
		self.assertTrue(proveedor)

		# Incluso un Accounts User (que solo lee Supplier) puede usar guardar_en_proveedor=1.
		usuario = self.fx.usuario("claux", self.emp1.name, "Accounts User")
		frappe.set_user(usuario)
		try:
			res = api.clasificar_dte_compra(dte_name, *CLASIF_GASTO_VENTA, guardar_en_proveedor=1)
		finally:
			frappe.set_user("Administrator")

		self.assertTrue(res["proveedor_actualizado"])
		sup = frappe.get_doc("Supplier", proveedor)
		filas_emp = [f for f in sup.kf_cuentas_gasto if f.company == self.emp1.name]
		self.assertEqual(len(filas_emp), 1)
		self.assertFalse(filas_emp[0].cuenta_gasto)
		self.assertEqual(filas_emp[0].tipo_costo_gasto, CLASIF_GASTO_VENTA[3])

		# La partida propuesta (KF-10.1) debe usar «Gastos por clasificar» cuando cuenta_gasto está vacía.
		vista = api.vista_previa_partida_compra(dte_name)
		linea_gasto = next(linea for linea in vista["lineas"] if linea["clave"] == "gasto")
		self.assertEqual(linea_gasto["cuenta"], self.cuentas1["gasto_por_clasificar"])
		self.assertIn(MENSAJE_GASTO_POR_CLASIFICAR, vista["avisos"])

	def test_guardar_en_proveedor_actualiza_fila_existente_sin_tocar_cuenta(self):
		"""Mutación que detecta: sobrescribir o borrar cuenta_gasto al actualizar una fila existente del proveedor."""
		dte_name = self._ingestar_ccf(512, empresa=self.emp1.name)
		proveedor = frappe.db.get_value("KontaFlow DTE Compra", dte_name, "proveedor")

		sup = frappe.get_doc("Supplier", proveedor)
		sup.append(
			"kf_cuentas_gasto",
			{"company": self.emp1.name, "cuenta_gasto": self.cuentas1["gasto_propio"]},
		)
		sup.save(ignore_permissions=True)

		res = api.clasificar_dte_compra(dte_name, *CLASIF_COSTO_INDUSTRIA, guardar_en_proveedor=1)
		self.assertTrue(res["proveedor_actualizado"])

		sup.reload()
		filas_emp = [f for f in sup.kf_cuentas_gasto if f.company == self.emp1.name]
		self.assertEqual(len(filas_emp), 1)
		self.assertEqual(filas_emp[0].cuenta_gasto, self.cuentas1["gasto_propio"])
		self.assertEqual(filas_emp[0].tipo_costo_gasto, CLASIF_COSTO_INDUSTRIA[3])

	def test_guardar_en_proveedor_falla_en_supplier_revierte_dte(self):
		"""Mutación que detecta: guardar el DTE sin revertirlo cuando falla el guardado del Supplier."""
		dte_name = self._ingestar_ccf(513, empresa=self.emp1.name)

		with (
			patch(
				"kontaflow_sv.proveedores.servicio.validar_proveedor_doc",
				side_effect=frappe.ValidationError("NIT duplicado simulado en Supplier"),
			),
			self.assertRaises(frappe.ValidationError) as ctx,
		):
			api.clasificar_dte_compra(dte_name, *CLASIF_GASTO_VENTA, guardar_en_proveedor=1)

		self.assertIn("NIT duplicado simulado en Supplier", str(ctx.exception))
		dte = frappe.get_doc("KontaFlow DTE Compra", dte_name)
		self.assertEqual(dte.clasif_origen, ORIGEN_SIN_CLASIFICAR)
		self.assertFalse(dte.clasif_tipo_operacion)
		self.assertEqual(len(dte.bitacora), 0)

	def test_guardar_en_proveedor_sin_proveedor_enlazado_rechaza_sin_guardar(self):
		"""Mutación que detecta: guardar clasificación en el DTE cuando guardar_en_proveedor=1 y no hay proveedor."""
		dte_name = self._ingestar_ccf(514, empresa=self.emp1.name)
		frappe.db.set_value("KontaFlow DTE Compra", dte_name, "proveedor", None, update_modified=False)

		with self.assertRaises(frappe.ValidationError) as ctx:
			api.clasificar_dte_compra(dte_name, *CLASIF_GASTO_VENTA, guardar_en_proveedor=1)
		self.assertIn("no tiene proveedor enlazado", str(ctx.exception))

		dte = frappe.get_doc("KontaFlow DTE Compra", dte_name)
		self.assertEqual(dte.clasif_origen, ORIGEN_SIN_CLASIFICAR)

	def test_clasificar_conflicto_concurrente_hace_rollback_completo_y_devuelve_mensaje(self):
		"""Mutación que detecta: revertir solo a savepoint ante QueryDeadlockError o cambiar el mensaje de conflicto."""
		dte_name = self._ingestar_ccf(522, empresa=self.emp1.name)

		with (
			patch(
				"kontaflow_sv.kontaflow_sv.doctype.kontaflow_dte_compra.kontaflow_dte_compra.KontaFlowDTECompra.save",
				side_effect=frappe.QueryDeadlockError(),
			),
			patch.object(frappe.db, "rollback") as mock_rollback,
			self.assertRaises(frappe.ValidationError) as ctx,
		):
			api.clasificar_dte_compra(dte_name, *CLASIF_GASTO_VENTA)

		self.assertIn(mensaje_conflicto_concurrente(), str(ctx.exception))
		mock_rollback.assert_called_once_with()

	# --- Inmutabilidad ---

	def test_editar_clasif_directo_sin_bandera_flujo_se_rechaza(self):
		"""Mutación que detecta: quitar cualquiera de los cinco campos clasif_* de cambio_flujo_autorizado."""
		dte_name = self._ingestar_ccf(515, empresa=self.emp1.name)
		cambios = (
			("clasif_tipo_operacion", "1 - Gravada"),
			("clasif_clasificacion", "2 - Gasto"),
			("clasif_sector", "2 - Comercio"),
			("clasif_tipo_costo_gasto", "2 - Gastos de administración sin donación"),
			("clasif_origen", ORIGEN_MANUAL),
		)
		for campo, valor in cambios:
			with self.subTest(campo=campo):
				dte = frappe.get_doc("KontaFlow DTE Compra", dte_name)
				setattr(dte, campo, valor)
				with self.assertRaises(frappe.ValidationError) as ctx:
					dte.save()
				self.assertIn("clasificación", str(ctx.exception))
				self.assertIn("acciones del flujo", str(ctx.exception))

	# --- Bloqueo de aprobar y contabilizar ---

	def test_crear_factura_compra_rechaza_dte_sin_clasificar_y_no_crea_factura(self):
		"""Mutación que detecta: permitir crear_factura_compra sobre un DTE «Sin clasificar»."""
		dte_name = self._ingestar_ccf(516, empresa=self.emp1.name)

		with self.assertRaises(frappe.ValidationError) as ctx:
			api.crear_factura_compra(dte_name)
		self.assertIn(MENSAJE_SIN_CLASIFICAR_APROBAR, str(ctx.exception))
		self.assertEqual(frappe.db.count("Purchase Invoice", {"kf_dte_compra": dte_name}), 0)

	def test_borrador_existente_con_dte_sin_clasificar_rechazado_al_contabilizar(self):
		"""Mutación que detecta: quitar la comprobación de «Sin clasificar» en controlar_factura_antes_de_contabilizar."""
		dte_name = self._ingestar_ccf(517, empresa=self.emp2.name)
		creada = api.crear_factura_compra(dte_name)
		factura_name = creada["factura"]

		# Simula un borrador existente cuyo DTE quedó sin clasificar.
		frappe.db.set_value(
			"KontaFlow DTE Compra",
			dte_name,
			{
				"clasif_origen": ORIGEN_SIN_CLASIFICAR,
				"clasif_tipo_operacion": "",
				"clasif_clasificacion": "",
				"clasif_sector": "",
				"clasif_tipo_costo_gasto": "",
			},
			update_modified=False,
		)

		pi = frappe.get_doc("Purchase Invoice", factura_name)
		with self.assertRaises(frappe.ValidationError) as ctx:
			pi.submit()
		self.assertIn(MENSAJE_SIN_CLASIFICAR_CONTABILIZAR, str(ctx.exception))

	def test_lote_omite_dte_sin_clasificar_con_su_motivo(self):
		"""Mutación que detecta: no pasar clasificada a motivo_no_elegible desde lote.py."""
		dte_name = self._ingestar_ccf(518, empresa=self.emp1.name)
		proveedor = frappe.db.get_value("KontaFlow DTE Compra", dte_name, "proveedor")
		sup = frappe.get_doc("Supplier", proveedor)
		sup.append(
			"kf_cuentas_gasto",
			{"company": self.emp1.name, "cuenta_gasto": self.cuentas1["gasto_propio"]},
		)
		sup.save(ignore_permissions=True)

		with patch.object(modulo_lote.frappe.db, "commit"):
			salida = api.aprobar_lote_dte_compra([dte_name])

		self.assertEqual(len(salida), 1)
		self.assertEqual(salida[0]["resultado"], RESULTADO_OMITIDO)
		self.assertEqual(salida[0]["motivo"], MENSAJE_LOTE_SIN_CLASIFICAR)

	# --- Validación en Company y Supplier ---

	def test_company_rechaza_clasificacion_parcial_o_incompatible(self):
		"""Mutación que detecta: no registrar validar_clasificacion_company_doc en hooks.py."""
		comp = frappe.get_doc("Company", self.emp1.name)
		comp.kf_clasif_tipo_operacion = "1 - Gravada"
		with self.assertRaises(frappe.ValidationError) as ctx_parcial:
			comp.save(ignore_permissions=True)
		self.assertIn(MENSAJE_CLASIFICACION_PARCIAL, str(ctx_parcial.exception))

		comp.reload()
		comp.kf_clasif_tipo_operacion = "1 - Gravada"
		comp.kf_clasif_clasificacion = "2 - Gasto"
		comp.kf_clasif_sector = "2 - Comercio"
		comp.kf_clasif_tipo_costo_gasto = "5 - Costo artículos producidos/comprados interno"
		with self.assertRaises(frappe.ValidationError) as ctx_incomp:
			comp.save(ignore_permissions=True)
		self.assertIn("2 - Gasto", str(ctx_incomp.exception))

	def test_supplier_rechaza_fila_vacia_y_clasificacion_invalida(self):
		"""Mutación que detecta: no validar filas vacías o clasificación en validar_proveedor_doc."""
		sup = frappe.get_doc({"doctype": "Supplier", "supplier_name": f"SUP VAL CLASIF {self.token}"})
		sup.append("kf_cuentas_gasto", {"company": self.emp1.name})
		with self.assertRaises(frappe.ValidationError) as ctx_vacia:
			sup.insert(ignore_permissions=True)
		self.assertIn(
			f"La fila de «{self.emp1.name}» no tiene cuenta de gasto ni clasificación",
			str(ctx_vacia.exception),
		)

		sup2 = frappe.get_doc({"doctype": "Supplier", "supplier_name": f"SUP VAL INCOMP {self.token}"})
		sup2.append(
			"kf_cuentas_gasto",
			{
				"company": self.emp1.name,
				"tipo_operacion": "1 - Gravada",
				"clasificacion": "1 - Costo",
				"sector": "2 - Comercio",
				"tipo_costo_gasto": "6 - Costos indirectos de fabricación",
			},
		)
		with self.assertRaises(frappe.ValidationError) as ctx_incomp:
			sup2.insert(ignore_permissions=True)
		self.assertIn(self.emp1.name, str(ctx_incomp.exception))
		self.assertIn("1 - Industria", str(ctx_incomp.exception))

	# --- Lista de comprobación del período ---

	def test_checklist_periodo_cuenta_sin_clasificar_y_excluye_descartados(self):
		"""Mutación que detecta: no excluir descartados o no contar DTE sin clasificar en _verificar_dte_sin_clasificar."""
		dte_sin_1 = self._ingestar_ccf(519, empresa=self.emp1.name, fecha="2026-10-11")
		dte_sin_2 = self._ingestar_ccf(520, empresa=self.emp1.name, fecha="2026-10-12")
		dte_clasif = self._ingestar_ccf(521, empresa=self.emp1.name, fecha="2026-10-13")

		api.clasificar_dte_compra(dte_clasif, *CLASIF_GASTO_VENTA)
		cambiar_estado_dte(dte_sin_2, ESTADO_DESCARTADO, motivo="Descartado en prueba checklist")

		periodo = frappe.db.get_value("KontaFlow DTE Compra", dte_sin_1, "periodo")
		items = api.checklist_periodo(periodo)
		elemento = next(i for i in items if i["clave"] == "dte_sin_clasificar")
		self.assertEqual(elemento["etiqueta"], "DTE sin clasificar para los anexos")
		self.assertEqual(elemento["valor"], 1)
		self.assertEqual(elemento["estado"], "aviso")
