"""Pruebas de integración (con MariaDB) del espacio de trabajo por empresa (KF-29.2).

Se ejecutan vía ``bench --site kf.localhost run-tests --module kontaflow_sv.tests.test_espacio_trabajo_integracion``.
Usa ``FixturesDePrueba`` con token propio y limpia únicamente lo que crea, incluidos los defaults
``kf_empresa_trabajo`` y ``company`` de los usuarios de prueba (y de Administrator en el test 7).
"""

from __future__ import annotations

import base64
from unittest.mock import patch

import frappe
import frappe.share
from frappe.desk.form import assign_to
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api, hooks
from kontaflow_sv.anexos_f07.renta import CAMPO_RENTA_TIPO_INGRESO
from kontaflow_sv.anexos_f07.resumen import resumen_f07_periodo
from kontaflow_sv.anexos_f07.servicio import (
	DOCTYPE_DESCARGA_ANEXO,
	consultar_anexo_f07,
	generar_anexo_f07,
	registrar_descarga_anexo,
)
from kontaflow_sv.bandeja.reglas import ESTADO_EN_REVISION
from kontaflow_sv.configuracion.campos_fiscales import DOCTYPES_FISCALES, instalar_campos_fiscales
from kontaflow_sv.configuracion.registro_campos import CAMPOS_KF_VIGENTES
from kontaflow_sv.ingesta import servicio_venta as ingesta_venta
from kontaflow_sv.libro_compras.consulta import MODO_BORRADOR, consultar_dte_libro
from kontaflow_sv.libro_compras.exportacion import generar_libro_compras
from kontaflow_sv.libro_ventas.consulta import consultar_dte_libro_ventas
from kontaflow_sv.libro_ventas.exportacion import LIBRO_CONTRIBUYENTES, generar_libro_ventas
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.periodo.reglas import ESTADO_EN_REVISION as PERIODO_EN_REVISION
from kontaflow_sv.proveedores.reglas import DOCTYPE_PROVEEDOR_CUENTA
from kontaflow_sv.tests.fixtures import FixturesDePrueba, ccf_con_importes
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte,
	borrar_dte_venta,
	borrar_facturas_compra,
	borrar_facturas_venta,
	borrar_periodos,
)
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B, NIT_PROVEEDOR
from kontaflow_sv.tests.utilidades_venta import CLAVES_CLIENTES_PRUEBA, construir_ccf_venta
from kontaflow_sv.usuarios.espacio import (
	boot_session,
	empresa_trabajo_actual,
	instalar_campos_color_empresa,
)
from kontaflow_sv.usuarios.instalacion import instalar_perfiles_y_roles
from kontaflow_sv.usuarios.reglas import PERFIL_ADMIN, PERFIL_AUXILIAR, PERFIL_CONTADOR
from kontaflow_sv.usuarios.reglas_espacio import (
	CAMPO_COLOR_EMPRESA,
	CLAVE_DEFAULT_COMPANY_ERPNEXT,
	CLAVE_DEFAULT_EMPRESA,
	CLAVES_PALETA,
	EVENTO_CONTEXTO_TRABAJO,
	PALETA_EMPRESAS,
	elegir_color_libre,
)

CLASIF_GASTO = (
	"1 - Gravada",
	"2 - Gasto",
	"2 - Comercio",
	"2 - Gastos de administración sin donación",
)
TIPO_ING_COMERCIAL = "3 - Actividades Comerciales"


class TestEspacioTrabajoIntegracion(IntegrationTestCase):
	@classmethod
	def _restaurar_default_admin(cls, valor: str | None) -> None:
		if valor:
			frappe.defaults.set_user_default(CLAVE_DEFAULT_EMPRESA, valor, user="Administrator")
		else:
			frappe.defaults.clear_user_default(CLAVE_DEFAULT_EMPRESA, user="Administrator")

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls._admin_default_empresa_inicial = (frappe.defaults.get_defaults_for("Administrator") or {}).get(
			CLAVE_DEFAULT_EMPRESA
		)
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		cls.fx.registrar_documentos_proveedor(NIT_PROVEEDOR)
		cls.fx.registrar_documentos_cliente(*CLAVES_CLIENTES_PRUEBA)

		instalar_perfiles_y_roles()
		if not frappe.get_meta("Company").has_field(CAMPO_COLOR_EMPRESA):
			raise AssertionError(f"Falta el campo {CAMPO_COLOR_EMPRESA} en Company; ejecute bench migrate.")

		a = cls.fx.empresa("ESPA", NIT_EMPRESA_A, clasificacion=CLASIF_GASTO)
		b = cls.fx.empresa("ESPB", NIT_EMPRESA_B, clasificacion=CLASIF_GASTO)
		c = cls.fx.empresa("ESPC", "06140101900033", clasificacion=CLASIF_GASTO)
		cls.empresa_a = a.name
		cls.empresa_b = b.name
		cls.empresa_c = c.name
		for idx, emp in enumerate((cls.empresa_a, cls.empresa_b, cls.empresa_c)):
			cls.fx.asegurar_anio_fiscal(2025, emp)
			frappe.db.set_value("Company", emp, CAMPO_RENTA_TIPO_INGRESO, TIPO_ING_COMERCIAL)
			frappe.db.set_value(
				"Company",
				emp,
				CAMPO_COLOR_EMPRESA,
				CLAVES_PALETA[idx],
				update_modified=False,
			)

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		cls._restaurar_default_admin(cls._admin_default_empresa_inicial)
		empresas = cls.fx.nombres_de_empresas()
		if empresas:
			frappe.db.delete(DOCTYPE_PROVEEDOR_CUENTA, {"company": ["in", empresas]})
		cls.fx.limpiar()
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(self.fx.registrar_proveedores_de_empresas)
		self.addCleanup(self.fx.registrar_clientes_de_empresas)
		self.addCleanup(frappe.set_user, "Administrator")
		self.fx.registrar_proveedores_de_empresas()
		self.fx.registrar_clientes_de_empresas()
		empresas = self.fx.nombres_de_empresas()
		frappe.db.delete(DOCTYPE_PROVEEDOR_CUENTA, {"company": ["in", empresas]})
		borrar_facturas_compra(empresas)
		borrar_facturas_venta(empresas)
		borrar_dte(empresas)
		borrar_dte_venta(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	def _correo(self, etiqueta: str) -> str:
		return f"kf.esp.{etiqueta}.{self.fx.token.lower()}@example.com"

	def _crear_usuario(self, etiqueta: str, perfil: str, empresas: list[str] | None = None) -> str:
		correo = self._correo(etiqueta)
		res = api.crear_usuario_despacho(
			first_name=f"Espacio {etiqueta}",
			last_name="Despacho",
			email=correo,
			perfil=perfil,
			empresas=empresas,
		)
		if correo not in self.fx.usuarios:
			self.fx.usuarios.append(correo)
		return res["usuario"]

	def _poblar_datos_a_y_b(self, semilla: int = 100) -> dict[str, str]:
		dte_c_a = api.ingestar_dte_compra(
			self.empresa_a,
			ccf_con_importes(semilla + 1, "2025-10-05", gravada="100.00", receptor_nit=NIT_EMPRESA_A),
		)["name"]
		dte_c_b = api.ingestar_dte_compra(
			self.empresa_b,
			ccf_con_importes(semilla + 2, "2025-10-06", gravada="200.00", receptor_nit=NIT_EMPRESA_B),
		)["name"]
		dte_v_a = ingesta_venta.ingestar_dte_venta(
			self.empresa_a,
			construir_ccf_venta(semilla + 3, NIT_EMPRESA_A, fecha="2025-10-07"),
		)["name"]
		dte_v_b = ingesta_venta.ingestar_dte_venta(
			self.empresa_b,
			construir_ccf_venta(semilla + 4, NIT_EMPRESA_B, fecha="2025-10-08"),
		)["name"]
		per_a = frappe.db.get_value("KontaFlow DTE Compra", dte_c_a, "periodo")
		per_b = frappe.db.get_value("KontaFlow DTE Compra", dte_c_b, "periodo")
		desc_a = registrar_descarga_anexo(
			periodo=per_a, company=self.empresa_a, anexo="3", contenido=b"a", filas=1
		)["name"]
		desc_b = registrar_descarga_anexo(
			periodo=per_b, company=self.empresa_b, anexo="3", contenido=b"b", filas=1
		)["name"]
		proveedor = frappe.db.get_value("KontaFlow DTE Compra", dte_c_a, "proveedor")
		return {
			"dte_c_a": dte_c_a,
			"dte_c_b": dte_c_b,
			"dte_v_a": dte_v_a,
			"dte_v_b": dte_v_b,
			"per_a": per_a,
			"per_b": per_b,
			"desc_a": desc_a,
			"desc_b": desc_b,
			"proveedor": proveedor,
		}

	def test_1_sin_empresa_de_trabajo_contador_ve_a_y_b(self):
		datos = self._poblar_datos_a_y_b(100)
		contador = self._crear_usuario("c1", PERFIL_CONTADOR, [self.empresa_a, self.empresa_b])

		frappe.set_user(contador)
		ctx = api.contexto_trabajo()
		self.assertIsNone(ctx["company"])
		self.assertIsNone(ctx["periodo"])
		self.assertTrue(ctx["requiere_eleccion"])

		self.assertEqual(
			set(frappe.get_list("KontaFlow DTE Compra", pluck="name")),
			{datos["dte_c_a"], datos["dte_c_b"]},
		)
		self.assertEqual(
			set(frappe.get_list("KontaFlow DTE Venta", pluck="name")),
			{datos["dte_v_a"], datos["dte_v_b"]},
		)
		self.assertEqual(
			set(frappe.get_list("KontaFlow Periodo", pluck="name")),
			{datos["per_a"], datos["per_b"]},
		)
		self.assertEqual(
			set(frappe.get_list(DOCTYPE_DESCARGA_ANEXO, pluck="name")),
			{datos["desc_a"], datos["desc_b"]},
		)

	def test_2_con_empresa_de_trabajo_a_cierre_estricto_y_excepciones(self):
		datos = self._poblar_datos_a_y_b(200)
		contador = self._crear_usuario("c2", PERFIL_CONTADOR, [self.empresa_a, self.empresa_b])

		cuenta_gasto_b = frappe.db.get_value(
			"Account",
			{"company": self.empresa_b, "root_type": "Expense", "is_group": 0, "disabled": 0},
			"name",
		)
		self.assertTrue(cuenta_gasto_b)

		frappe.set_user(contador)
		api.fijar_empresa_trabajo(self.empresa_a)

		# 1) get_list de los cuatro DocTypes solo trae A.
		self.assertEqual(frappe.get_list("KontaFlow DTE Compra", pluck="name"), [datos["dte_c_a"]])
		self.assertEqual(frappe.get_list("KontaFlow DTE Venta", pluck="name"), [datos["dte_v_a"]])
		self.assertEqual(frappe.get_list("KontaFlow Periodo", pluck="name"), [datos["per_a"]])
		self.assertEqual(frappe.get_list(DOCTYPE_DESCARGA_ANEXO, pluck="name"), [datos["desc_a"]])

		# 2) has_permission de los cuatro DocTypes de B es falso y abrirlos da PermissionError.
		for dt, doc_a, doc_b in (
			("KontaFlow DTE Compra", datos["dte_c_a"], datos["dte_c_b"]),
			("KontaFlow DTE Venta", datos["dte_v_a"], datos["dte_v_b"]),
			("KontaFlow Periodo", datos["per_a"], datos["per_b"]),
			(DOCTYPE_DESCARGA_ANEXO, datos["desc_a"], datos["desc_b"]),
		):
			with self.subTest(doctype=dt):
				self.assertFalse(frappe.has_permission(dt, "read", doc=doc_b))
				self.assertTrue(frappe.has_permission(dt, "read", doc=doc_a))
				with self.assertRaises(frappe.PermissionError):
					frappe.get_doc(dt, doc_b).check_permission("read")

		# 3) Bandeja, vista previa de partida, libros, anexos, exportaciones, subida y período de B
		#    dan PermissionError con el texto de §8.
		with self.assertRaises(frappe.PermissionError) as ctx_band:
			api.cambiar_estado_dte(datos["dte_c_b"], ESTADO_EN_REVISION)
		self.assertIn(self.empresa_b, str(ctx_band.exception))
		self.assertIn("Cambie la empresa de trabajo", str(ctx_band.exception))

		with self.assertRaises(frappe.PermissionError) as ctx_part:
			api.vista_previa_partida_compra(datos["dte_c_b"])
		self.assertIn("Cambie la empresa de trabajo", str(ctx_part.exception))

		with self.assertRaises(frappe.PermissionError) as ctx_part_v:
			api.vista_previa_partida_venta(datos["dte_v_b"])
		self.assertIn("Cambie la empresa de trabajo", str(ctx_part_v.exception))

		with self.assertRaises(frappe.PermissionError) as ctx_lc:
			consultar_dte_libro(self.empresa_b, datos["per_b"], MODO_BORRADOR)
		self.assertIn("Cambie la empresa de trabajo", str(ctx_lc.exception))

		with self.assertRaises(frappe.PermissionError) as ctx_lce:
			generar_libro_compras(self.empresa_b, datos["per_b"], MODO_BORRADOR)
		self.assertIn("Cambie la empresa de trabajo", str(ctx_lce.exception))

		with self.assertRaises(frappe.PermissionError) as ctx_lv:
			consultar_dte_libro_ventas(self.empresa_b, datos["per_b"], MODO_BORRADOR)
		self.assertIn("Cambie la empresa de trabajo", str(ctx_lv.exception))

		with self.assertRaises(frappe.PermissionError) as ctx_lve:
			generar_libro_ventas(self.empresa_b, datos["per_b"], MODO_BORRADOR, LIBRO_CONTRIBUYENTES)
		self.assertIn("Cambie la empresa de trabajo", str(ctx_lve.exception))

		with self.assertRaises(frappe.PermissionError) as ctx_an:
			consultar_anexo_f07(self.empresa_b, datos["per_b"], "3")
		self.assertIn("Cambie la empresa de trabajo", str(ctx_an.exception))

		with self.assertRaises(frappe.PermissionError) as ctx_ane:
			generar_anexo_f07(self.empresa_b, datos["per_b"], "3", "csv")
		self.assertIn("Cambie la empresa de trabajo", str(ctx_ane.exception))

		with self.assertRaises(frappe.PermissionError) as ctx_sub:
			api.ingestar_dte_compra(
				self.empresa_b,
				ccf_con_importes(299, "2025-10-09", gravada="50.00", receptor_nit=NIT_EMPRESA_B),
			)
		self.assertIn("Cambie la empresa de trabajo", str(ctx_sub.exception))

		contenido_b64 = base64.b64encode(b"{}").decode("ascii")
		with self.assertRaises(frappe.PermissionError) as ctx_lote:
			api.ingestar_lote_dte_compra(
				self.empresa_b,
				[{"nombre": "uno.json", "contenido_base64": contenido_b64}],
			)
		self.assertIn("Cambie la empresa de trabajo", str(ctx_lote.exception))

		with self.assertRaises(frappe.PermissionError) as ctx_per:
			api.cambiar_estado_periodo(datos["per_b"], PERIODO_EN_REVISION)
		self.assertIn("Cambie la empresa de trabajo", str(ctx_per.exception))

		with self.assertRaises(frappe.PermissionError) as ctx_per_de:
			periodo_servicio.periodo_de(self.empresa_b, 2025, 11)
		self.assertIn(self.empresa_b, str(ctx_per_de.exception))
		self.assertIn("Cambie la empresa de trabajo", str(ctx_per_de.exception))

		# 4) El panel del despacho (incluidos impuestos) sigue mostrando A y B.
		panel = api.panel_despacho("2025-10")
		self.assertEqual({f["company"] for f in panel["filas"]}, {self.empresa_a, self.empresa_b})
		imp_b = api.panel_despacho_impuestos(datos["per_b"])
		self.assertEqual(imp_b["company"], self.empresa_b)

		# 5) Asignar cuenta de gasto de un proveedor para B sigue funcionando (proveedor compartido).
		res_prov = api.asignar_cuenta_gasto_proveedor(datos["proveedor"], self.empresa_b, cuenta_gasto_b)
		self.assertEqual(res_prov["cuenta_gasto"], cuenta_gasto_b)

		# 6) empresa_de_documento revela B al contador (tiene acceso) y no revela una empresa ajena.
		self.assertEqual(
			api.empresa_de_documento("KontaFlow DTE Compra", datos["dte_c_b"])["company"],
			self.empresa_b,
		)

	def test_3_fijar_empresa_trabajo_permisos_defaults_y_contexto(self):
		contador = self._crear_usuario("c3", PERFIL_CONTADOR, [self.empresa_a])

		frappe.set_user(contador)
		with self.assertRaises(frappe.PermissionError):
			api.fijar_empresa_trabajo(self.empresa_b)

		self.assertIsNone(frappe.defaults.get_defaults_for(contador).get(CLAVE_DEFAULT_EMPRESA))

		ctx = api.fijar_empresa_trabajo(self.empresa_a)
		self.assertEqual(ctx["company"], self.empresa_a)
		self.assertIn("periodo", ctx)
		self.assertIsNone(ctx["periodo"])
		self.assertFalse(ctx["requiere_eleccion"])

		defaults = frappe.defaults.get_defaults_for(contador)
		self.assertEqual(defaults.get(CLAVE_DEFAULT_EMPRESA), self.empresa_a)
		self.assertEqual(defaults.get(CLAVE_DEFAULT_COMPANY_ERPNEXT), self.empresa_a)

		# Con A ya fijada, rechazar una empresa no asignada conserva A en ambos defaults.
		with self.assertRaises(frappe.PermissionError):
			api.fijar_empresa_trabajo(self.empresa_b)

		defaults_tras_rechazo = frappe.defaults.get_defaults_for(contador)
		self.assertEqual(defaults_tras_rechazo.get(CLAVE_DEFAULT_EMPRESA), self.empresa_a)
		self.assertEqual(defaults_tras_rechazo.get(CLAVE_DEFAULT_COMPANY_ERPNEXT), self.empresa_a)

	def test_3b_origen_de_la_pestana_va_en_el_evento_y_se_valida(self):
		contador = self._crear_usuario("c3b", PERFIL_CONTADOR, [self.empresa_a, self.empresa_b])

		frappe.set_user(contador)
		with patch.object(frappe, "publish_realtime") as publicar:
			ctx = api.fijar_empresa_trabajo(self.empresa_a, origen="pestana1")
		self.assertNotIn("origen", ctx)
		eventos = [c for c in publicar.call_args_list if c.args and c.args[0] == EVENTO_CONTEXTO_TRABAJO]
		self.assertEqual(len(eventos), 1)
		self.assertEqual(eventos[0].args[1], {**ctx, "origen": "pestana1"})
		self.assertEqual(eventos[0].kwargs, {"user": contador, "after_commit": True})

		# Un identificador no válido se rechaza antes de guardar: sigue A.
		with self.assertRaises(frappe.ValidationError):
			api.fijar_empresa_trabajo(self.empresa_b, origen="<b>no</b>")
		self.assertEqual(api.contexto_trabajo()["company"], self.empresa_a)

	def test_3c_cache_de_defaults_con_valor_viejo_no_cambia_la_empresa_vigente(self):
		"""Simula, sin hilos, la lectura simultánea que repone el valor viejo antes de confirmar.

		Confirma la transacción: ``_limpiar_todo`` borra después el usuario, sus defaults y las empresas.
		"""
		contador = self._crear_usuario("c3c", PERFIL_CONTADOR, [self.empresa_a, self.empresa_b])
		clave = f"defaults::{contador}"

		frappe.set_user(contador)
		api.fijar_empresa_trabajo(self.empresa_a)
		frappe.db.commit()
		viejos = frappe._dict(frappe.defaults.get_defaults_for(contador))
		self.assertEqual(viejos.get(CLAVE_DEFAULT_EMPRESA), self.empresa_a)
		self.addCleanup(frappe.defaults.clear_defaults_cache, contador)

		# 1) Confirmar B limpia la caché que otra petición repuso con A.
		api.fijar_empresa_trabajo(self.empresa_b)
		frappe.client_cache.set_value(clave, viejos)
		self.assertEqual(
			frappe.defaults.get_defaults_for(contador).get(CLAVE_DEFAULT_EMPRESA), self.empresa_a
		)
		frappe.db.commit()
		defaults = frappe.defaults.get_defaults_for(contador)
		self.assertEqual(defaults.get(CLAVE_DEFAULT_EMPRESA), self.empresa_b)
		self.assertEqual(defaults.get(CLAVE_DEFAULT_COMPANY_ERPNEXT), self.empresa_b)

		# 2) Aunque el valor viejo se escriba después de esa limpieza, la empresa vigente es B.
		frappe.client_cache.set_value(clave, viejos)
		self.assertEqual(api.contexto_trabajo()["company"], self.empresa_b)
		self.assertEqual(empresa_trabajo_actual(), self.empresa_b)

		# 3) Revertir también limpia: la caché no conserva una empresa que no se guardó.
		api.fijar_empresa_trabajo(self.empresa_a)
		self.assertEqual(
			frappe.defaults.get_defaults_for(contador).get(CLAVE_DEFAULT_EMPRESA), self.empresa_a
		)
		frappe.db.rollback()
		self.assertEqual(
			frappe.defaults.get_defaults_for(contador).get(CLAVE_DEFAULT_EMPRESA), self.empresa_b
		)
		self.assertEqual(api.contexto_trabajo()["company"], self.empresa_b)

	def test_4_usuario_una_empresa_se_fija_sola_en_boot_session(self):
		contador = self._crear_usuario("c4", PERFIL_CONTADOR, [self.empresa_a])
		commit_previo = frappe.local.flags.get("commit")

		def _restaurar_commit():
			if commit_previo is None:
				frappe.local.flags.pop("commit", None)
			else:
				frappe.local.flags.commit = commit_previo

		self.addCleanup(_restaurar_commit)

		frappe.set_user(contador)
		frappe.local.flags.commit = False
		bootinfo = frappe._dict(user=frappe._dict(defaults={}))
		boot_session(bootinfo)

		self.assertTrue(frappe.local.flags.get("commit"))
		ctx = bootinfo.kf_contexto_trabajo
		self.assertEqual(ctx["company"], self.empresa_a)
		self.assertIsNone(ctx["periodo"])
		self.assertFalse(ctx["requiere_eleccion"])
		self.assertEqual(bootinfo.kf_paleta_empresas, PALETA_EMPRESAS)
		self.assertEqual(
			frappe.defaults.get_defaults_for(contador).get(CLAVE_DEFAULT_EMPRESA),
			self.empresa_a,
		)
		self.assertEqual(
			frappe.defaults.get_defaults_for(contador).get(CLAVE_DEFAULT_COMPANY_ERPNEXT),
			self.empresa_a,
		)

		# Segunda llamada sin escritura de defaults: no activa flags.commit.
		frappe.local.flags.commit = False
		bootinfo2 = frappe._dict(user=frappe._dict(defaults={}))
		boot_session(bootinfo2)
		self.assertFalse(frappe.local.flags.get("commit"))

	def test_5_perder_acceso_deja_company_none_y_pide_eleccion(self):
		contador = self._crear_usuario(
			"c5",
			PERFIL_CONTADOR,
			[self.empresa_a, self.empresa_b, self.empresa_c],
		)

		frappe.set_user(contador)
		api.fijar_empresa_trabajo(self.empresa_a)
		self.assertEqual(api.contexto_trabajo()["company"], self.empresa_a)

		# Administración quita acceso a empresa A.
		frappe.set_user("Administrator")
		api.asignar_empresa_usuario(contador, self.empresa_a, 0)

		frappe.set_user(contador)
		ctx = api.contexto_trabajo()
		self.assertIsNone(ctx["company"])
		self.assertIsNone(ctx["periodo"])
		self.assertTrue(ctx["requiere_eleccion"])
		self.assertEqual({e["company"] for e in ctx["empresas"]}, {self.empresa_b, self.empresa_c})

	def test_5b_perder_acceso_con_una_restante_fija_en_boot_session(self):
		contador = self._crear_usuario(
			"c5b",
			PERFIL_CONTADOR,
			[self.empresa_a, self.empresa_b],
		)

		frappe.set_user(contador)
		api.fijar_empresa_trabajo(self.empresa_a)
		self.assertEqual(
			frappe.defaults.get_defaults_for(contador).get(CLAVE_DEFAULT_EMPRESA),
			self.empresa_a,
		)

		# Administración quita acceso a empresa A; queda solo empresa B.
		frappe.set_user("Administrator")
		api.asignar_empresa_usuario(contador, self.empresa_a, 0)

		frappe.set_user(contador)
		bootinfo = frappe._dict(user=frappe._dict(defaults={}))
		boot_session(bootinfo)

		ctx = bootinfo.kf_contexto_trabajo
		self.assertEqual(ctx["company"], self.empresa_b)
		self.assertIsNone(ctx["periodo"])
		self.assertFalse(ctx["requiere_eleccion"])

		defaults = frappe.defaults.get_defaults_for(contador)
		self.assertEqual(defaults.get(CLAVE_DEFAULT_EMPRESA), self.empresa_b)
		self.assertEqual(defaults.get(CLAVE_DEFAULT_COMPANY_ERPNEXT), self.empresa_b)
		self.assertEqual(bootinfo.user["defaults"][CLAVE_DEFAULT_EMPRESA], self.empresa_b)
		self.assertEqual(bootinfo.user["defaults"][CLAVE_DEFAULT_COMPANY_ERPNEXT], self.empresa_b)

	def test_6_auxiliar_filtrado_por_empresa_de_trabajo(self):
		datos = self._poblar_datos_a_y_b(600)
		auxiliar = self._crear_usuario("aux6", PERFIL_AUXILIAR, [self.empresa_a, self.empresa_b])

		frappe.set_user(auxiliar)
		api.fijar_empresa_trabajo(self.empresa_a)

		self.assertEqual(frappe.get_list("KontaFlow DTE Compra", pluck="name"), [datos["dte_c_a"]])
		self.assertEqual(frappe.get_list("KontaFlow DTE Venta", pluck="name"), [datos["dte_v_a"]])
		self.assertEqual(frappe.get_list("KontaFlow Periodo", pluck="name"), [datos["per_a"]])
		self.assertEqual(frappe.get_list(DOCTYPE_DESCARGA_ANEXO, pluck="name"), [datos["desc_a"]])
		self.assertFalse(frappe.has_permission("KontaFlow DTE Compra", "read", doc=datos["dte_c_b"]))

	def test_7_administrator_con_default_manual_sigue_viendo_todo(self):
		datos = self._poblar_datos_a_y_b(700)

		frappe.set_user("Administrator")
		previo_admin = (frappe.defaults.get_defaults_for("Administrator") or {}).get(CLAVE_DEFAULT_EMPRESA)
		frappe.defaults.set_user_default(CLAVE_DEFAULT_EMPRESA, self.empresa_a, user="Administrator")
		self.addCleanup(self._restaurar_default_admin, previo_admin)

		ctx = api.contexto_trabajo()
		self.assertIsNone(ctx["company"])
		self.assertFalse(ctx["requiere_eleccion"])
		self.assertIsNone(ctx["periodo"])

		dtes = set(frappe.get_list("KontaFlow DTE Compra", pluck="name"))
		self.assertTrue({datos["dte_c_a"], datos["dte_c_b"]}.issubset(dtes))
		self.assertTrue(frappe.has_permission("KontaFlow DTE Compra", "read", doc=datos["dte_c_b"]))
		# Y puede operar sobre B sin bloqueo.
		res = periodo_servicio.periodo_de(self.empresa_b, 2025, 11)
		self.assertEqual(res["company"], self.empresa_b)

	def test_8_crear_empresa_sv_asigna_color_y_fija_empresa_y_migracion_respeta_existentes(self):
		admin = self._crear_usuario("adm8", PERFIL_ADMIN)
		default_company_inicial = frappe.db.get_single_value("Global Defaults", "default_company")

		# Limpiar el color de empresa_c para comprobar que la migración le asigna color
		# y no toca el color ya asignado en empresa_a.
		color_a_antes = frappe.db.get_value("Company", self.empresa_a, CAMPO_COLOR_EMPRESA)
		color_b_antes = frappe.db.get_value("Company", self.empresa_b, CAMPO_COLOR_EMPRESA)
		self.assertIn(color_a_antes, PALETA_EMPRESAS)
		frappe.db.set_value("Company", self.empresa_c, CAMPO_COLOR_EMPRESA, "", update_modified=False)

		color_c_esperado = elegir_color_libre([color_a_antes, color_b_antes])
		res_inst = instalar_campos_color_empresa(empresas=[self.empresa_a, self.empresa_b, self.empresa_c])
		self.assertIn(self.empresa_c, res_inst["colores_asignados"])
		self.assertEqual(
			frappe.db.get_value("Company", self.empresa_a, CAMPO_COLOR_EMPRESA),
			color_a_antes,
		)
		self.assertEqual(
			frappe.db.get_value("Company", self.empresa_c, CAMPO_COLOR_EMPRESA),
			color_c_esperado,
		)

		nombre_nueva = f"KF Alta Espacio {self.fx.token}"
		abbr_nueva = f"KAE{self.fx.token}"

		def _limpiar_empresa_nueva():
			frappe.set_user("Administrator")
			if frappe.db.exists("Company", nombre_nueva):
				borrar_periodos([nombre_nueva])
				borrar_accounting_periods([nombre_nueva])
				frappe.db.delete("Fiscal Year Company", {"company": nombre_nueva})
				frappe.delete_doc("Company", nombre_nueva, force=True, ignore_permissions=True)
			if (
				frappe.db.get_single_value("Global Defaults", "default_company") == nombre_nueva
				and default_company_inicial != nombre_nueva
			):
				gd = frappe.get_single("Global Defaults")
				gd.default_company = default_company_inicial or ""
				gd.save(ignore_permissions=True)

		self.addCleanup(_limpiar_empresa_nueva)

		colores_previos = frappe.get_all("Company", pluck=CAMPO_COLOR_EMPRESA, limit_page_length=0)
		color_esperado_nueva = elegir_color_libre(colores_previos)

		frappe.set_user(admin)
		res_crea = api.crear_empresa_sv(
			{
				"company_name": nombre_nueva,
				"abbr": abbr_nueva,
				"tax_id": "06140101900044",
			},
			confirmar=1,
		)
		self.assertTrue(res_crea["creada"])
		color_nueva = frappe.db.get_value("Company", nombre_nueva, CAMPO_COLOR_EMPRESA)
		self.assertEqual(color_nueva, color_esperado_nueva)

		ctx_admin = api.contexto_trabajo()
		self.assertEqual(ctx_admin["company"], nombre_nueva)
		self.assertEqual(ctx_admin["color"], color_nueva)
		self.assertIsNone(ctx_admin["periodo"])

	def test_9_cierre_estricto_rutas_adicionales_y_descarga_anexo(self):
		datos = self._poblar_datos_a_y_b(900)
		contador = self._crear_usuario("c9", PERFIL_CONTADOR, [self.empresa_a, self.empresa_b])

		frappe.set_user(contador)
		api.fijar_empresa_trabajo(self.empresa_a)

		# 1) _leer_cabecera_dte_autorizado (vía clasificar_dte_compra) y obtener_dte_original.
		with self.assertRaises(frappe.PermissionError) as ctx_clasif:
			api.clasificar_dte_compra(datos["dte_c_b"], *CLASIF_GASTO)
		self.assertIn(self.empresa_b, str(ctx_clasif.exception))
		self.assertIn("Cambie la empresa de trabajo", str(ctx_clasif.exception))

		with self.assertRaises(frappe.PermissionError) as ctx_orig:
			api.descargar_dte_original(datos["dte_c_b"])
		self.assertIn(self.empresa_b, str(ctx_orig.exception))
		self.assertIn("Cambie la empresa de trabajo", str(ctx_orig.exception))

		# _cargar_dte_autorizado (vía los períodos destino), en compras y en ventas.
		for listar_destinos, dte in (
			(api.periodos_destino_dte, datos["dte_c_b"]),
			(api.periodos_destino_dte_venta, datos["dte_v_b"]),
		):
			with self.subTest(dte=dte), self.assertRaises(frappe.PermissionError) as ctx_dest:
				listar_destinos(dte)
			self.assertIn("Cambie la empresa de trabajo", str(ctx_dest.exception))

		# 2) Lotes (util_lote): aprobar_lote_dte_compra y clasificar_lote_dte_compra con DTE de B.
		with self.assertRaises(frappe.PermissionError) as ctx_lote_apr:
			api.aprobar_lote_dte_compra([datos["dte_c_b"]])
		self.assertIn(self.empresa_b, str(ctx_lote_apr.exception))
		self.assertIn("Cambie la empresa de trabajo", str(ctx_lote_apr.exception))

		with self.assertRaises(frappe.PermissionError) as ctx_lote_clas:
			api.clasificar_lote_dte_compra([datos["dte_c_b"]], *CLASIF_GASTO)
		self.assertIn(self.empresa_b, str(ctx_lote_clas.exception))
		self.assertIn("Cambie la empresa de trabajo", str(ctx_lote_clas.exception))

		# 3) resumen_f07_periodo de B e ingesta de ventas (individual y en lote) con company=B.
		with self.assertRaises(frappe.PermissionError) as ctx_res_f07:
			resumen_f07_periodo(datos["per_b"])
		self.assertIn(self.empresa_b, str(ctx_res_f07.exception))
		self.assertIn("Cambie la empresa de trabajo", str(ctx_res_f07.exception))

		with self.assertRaises(frappe.PermissionError) as ctx_ing_v:
			ingesta_venta.ingestar_dte_venta(
				self.empresa_b,
				construir_ccf_venta(950, NIT_EMPRESA_B, fecha="2025-10-09"),
			)
		self.assertIn(self.empresa_b, str(ctx_ing_v.exception))
		self.assertIn("Cambie la empresa de trabajo", str(ctx_ing_v.exception))

		contenido_b64 = base64.b64encode(b"{}").decode("ascii")
		with self.assertRaises(frappe.PermissionError) as ctx_ing_lv:
			api.ingestar_lote_dte_venta(
				self.empresa_b,
				[{"nombre": "venta.json", "contenido_base64": contenido_b64}],
			)
		self.assertIn(self.empresa_b, str(ctx_ing_lv.exception))
		self.assertIn("Cambie la empresa de trabajo", str(ctx_ing_lv.exception))

		# 4) KontaFlow Descarga Anexo de B: has_permission falso y apertura con PermissionError.
		self.assertFalse(frappe.has_permission(DOCTYPE_DESCARGA_ANEXO, "read", doc=datos["desc_b"]))
		self.assertTrue(frappe.has_permission(DOCTYPE_DESCARGA_ANEXO, "read", doc=datos["desc_a"]))
		with self.assertRaises(frappe.PermissionError):
			frappe.get_doc(DOCTYPE_DESCARGA_ANEXO, datos["desc_b"]).check_permission("read")

	def test_10_empresa_de_documento_casos_borde_y_fijar_sin_rol_app(self):
		# DTE en empresa_a y en empresa_c (sin acceso para el contador).
		dte_c_a = api.ingestar_dte_compra(
			self.empresa_a,
			ccf_con_importes(989, "2025-10-05", gravada="100.00", receptor_nit=NIT_EMPRESA_A),
		)["name"]
		dte_c_c = api.ingestar_dte_compra(
			self.empresa_c,
			ccf_con_importes(990, "2025-10-05", gravada="100.00", receptor_nit="06140101900033"),
		)["name"]
		contador = self._crear_usuario("c10", PERFIL_CONTADOR, [self.empresa_a, self.empresa_b])

		frappe.set_user(contador)
		api.fijar_empresa_trabajo(self.empresa_a)

		# empresa_de_documento: empresa sin acceso -> None; DocType ajeno -> None; inexistente -> None.
		self.assertIsNone(api.empresa_de_documento("KontaFlow DTE Compra", dte_c_c)["company"])
		self.assertIsNone(api.empresa_de_documento("Company", self.empresa_a)["company"])
		self.assertIsNone(api.empresa_de_documento("KontaFlow DTE Compra", "NO-EXISTE-KF-29")["company"])

		# Usuario sin ningún rol de ROLES_ACCESO_APP pero con lectura de Company -> PermissionError y nada guardado.
		frappe.set_user("Administrator")
		correo_sin_rol = self._correo("sinrol10")
		usuario_doc = frappe.get_doc(
			{
				"doctype": "User",
				"email": correo_sin_rol,
				"first_name": "SinRol",
				"last_name": "Prueba",
				"enabled": 1,
				"user_type": "System User",
				"send_welcome_email": 0,
				"roles": [{"role": "Sales User"}],
			}
		)
		usuario_doc.insert(ignore_permissions=True)
		self.fx.usuarios.append(correo_sin_rol)
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": correo_sin_rol,
				"allow": "Company",
				"for_value": self.empresa_a,
			}
		).insert(ignore_permissions=True)

		frappe.set_user(correo_sin_rol)
		self.assertFalse(api.ROLES_ACCESO_APP.intersection(frappe.get_roles(correo_sin_rol)))
		self.assertTrue(frappe.has_permission("Company", "read", self.empresa_a))

		# Punto D: usuario con acceso a la empresa y sin roles de KontaFlow recibe None en empresa_de_documento.
		self.assertIsNone(api.empresa_de_documento("KontaFlow DTE Compra", dte_c_a)["company"])

		with self.assertRaises(frappe.PermissionError):
			api.fijar_empresa_trabajo(self.empresa_a)

		defaults_sin_rol = frappe.defaults.get_defaults_for(correo_sin_rol)
		self.assertIsNone(defaults_sin_rol.get(CLAVE_DEFAULT_EMPRESA))
		self.assertIsNone(defaults_sin_rol.get(CLAVE_DEFAULT_COMPANY_ERPNEXT))

	def test_11_usuario_ajeno_a_kontaflow_pasa_boot_session_sin_error(self):
		"""Punto C: un usuario de Desk sin roles de KontaFlow pasa boot_session sin consultar Company."""
		frappe.set_user("Administrator")
		correo_ajeno = self._correo("ajeno11")
		frappe.get_doc(
			{
				"doctype": "User",
				"email": correo_ajeno,
				"first_name": "Ajeno",
				"last_name": "Desk",
				"enabled": 1,
				"user_type": "System User",
				"send_welcome_email": 0,
				"roles": [{"role": "Website Manager"}],
			}
		).insert(ignore_permissions=True)
		self.fx.usuarios.append(correo_ajeno)

		commit_previo = frappe.local.flags.get("commit")

		def _restaurar_commit():
			if commit_previo is None:
				frappe.local.flags.pop("commit", None)
			else:
				frappe.local.flags.commit = commit_previo

		self.addCleanup(_restaurar_commit)

		frappe.set_user(correo_ajeno)
		self.assertFalse(api.ROLES_ACCESO_APP.intersection(frappe.get_roles(correo_ajeno)))

		frappe.local.flags.commit = False
		bootinfo = frappe._dict(user=frappe._dict(defaults={}))
		# «Desk User» lee Company en ERPNext v17: se simula la falta de permiso para comprobar que no se consulta.
		with patch(
			"kontaflow_sv.usuarios.espacio._empresas_accesibles_usuario",
			side_effect=frappe.PermissionError,
		) as consulta:
			boot_session(bootinfo)
		consulta.assert_not_called()

		self.assertEqual(
			bootinfo.kf_contexto_trabajo,
			{
				"company": None,
				"color": None,
				"periodo": None,
				"requiere_eleccion": False,
				"empresas": [],
			},
		)
		self.assertFalse(frappe.local.flags.get("commit"))

	def test_12_crear_empresa_sv_con_fallo_al_fijar_empresa_devuelve_advertencia(self):
		"""Punto I: si fijar_empresa_trabajo falla tras el alta, se crea igual y devuelve advertencia."""
		admin = self._crear_usuario("adm12", PERFIL_ADMIN)
		default_company_inicial = frappe.db.get_single_value("Global Defaults", "default_company")
		nombre_nueva = f"KF Alta Adv {self.fx.token}"
		abbr_nueva = f"KAA{self.fx.token}"

		def _limpiar_empresa_nueva():
			frappe.set_user("Administrator")
			if frappe.db.exists("Company", nombre_nueva):
				borrar_periodos([nombre_nueva])
				borrar_accounting_periods([nombre_nueva])
				frappe.db.delete("Fiscal Year Company", {"company": nombre_nueva})
				frappe.delete_doc("Company", nombre_nueva, force=True, ignore_permissions=True)
			if (
				frappe.db.get_single_value("Global Defaults", "default_company") == nombre_nueva
				and default_company_inicial != nombre_nueva
			):
				gd = frappe.get_single("Global Defaults")
				gd.default_company = default_company_inicial or ""
				gd.save(ignore_permissions=True)

		self.addCleanup(_limpiar_empresa_nueva)

		frappe.set_user(admin)
		with patch(
			"kontaflow_sv.usuarios.espacio.fijar_empresa_trabajo",
			side_effect=RuntimeError("fallo simulado"),
		):
			res_crea = api.crear_empresa_sv(
				{
					"company_name": nombre_nueva,
					"abbr": abbr_nueva,
					"tax_id": "06140101900055",
				},
				confirmar=1,
			)

		self.assertTrue(res_crea["creada"])
		self.assertIn(
			"La empresa se creó, pero no quedó como su empresa de trabajo. Elíjala en la franja.",
			res_crea["advertencias"],
		)

	def test_12b_crear_empresa_sv_fallo_segundo_default_no_deja_kf_empresa_trabajo_a_medias(self):
		"""Puntos T y V(2): si falla la escritura del segundo default, el savepoint revierte kf_empresa_trabajo."""
		admin = self._crear_usuario("adm12b", PERFIL_ADMIN)
		default_company_inicial = frappe.db.get_single_value("Global Defaults", "default_company")
		nombre_nueva = f"KF Alta SP {self.fx.token}"
		abbr_nueva = f"KAS{self.fx.token}"

		def _limpiar_empresa_nueva():
			frappe.set_user("Administrator")
			if frappe.db.exists("Company", nombre_nueva):
				borrar_periodos([nombre_nueva])
				borrar_accounting_periods([nombre_nueva])
				frappe.db.delete("Fiscal Year Company", {"company": nombre_nueva})
				frappe.delete_doc("Company", nombre_nueva, force=True, ignore_permissions=True)
			if (
				frappe.db.get_single_value("Global Defaults", "default_company") == nombre_nueva
				and default_company_inicial != nombre_nueva
			):
				gd = frappe.get_single("Global Defaults")
				gd.default_company = default_company_inicial or ""
				gd.save(ignore_permissions=True)

		self.addCleanup(_limpiar_empresa_nueva)

		frappe.set_user(admin)
		api.fijar_empresa_trabajo(self.empresa_a)
		self.assertEqual(
			frappe.defaults.get_defaults_for(admin).get(CLAVE_DEFAULT_EMPRESA),
			self.empresa_a,
		)

		set_user_default_real = frappe.defaults.set_user_default

		def _fallar_en_segundo_default(key, value, user=None):
			if key == CLAVE_DEFAULT_COMPANY_ERPNEXT and value == nombre_nueva:
				raise RuntimeError("fallo simulado en segundo default")
			return set_user_default_real(key, value, user=user)

		with patch.object(frappe.defaults, "set_user_default", side_effect=_fallar_en_segundo_default):
			res_crea = api.crear_empresa_sv(
				{
					"company_name": nombre_nueva,
					"abbr": abbr_nueva,
					"tax_id": "06140101900056",
				},
				confirmar=1,
			)

		self.assertTrue(res_crea["creada"])
		self.assertIn(
			"La empresa se creó, pero no quedó como su empresa de trabajo. Elíjala en la franja.",
			res_crea["advertencias"],
		)
		defaults_final = frappe.defaults.get_defaults_for(admin)
		self.assertNotEqual(defaults_final.get(CLAVE_DEFAULT_EMPRESA), nombre_nueva)
		self.assertEqual(defaults_final.get(CLAVE_DEFAULT_EMPRESA), self.empresa_a)
		self.assertEqual(defaults_final.get(CLAVE_DEFAULT_COMPANY_ERPNEXT), self.empresa_a)
		self.assertEqual(
			frappe.db.get_value(
				"DefaultValue",
				{"parent": admin, "defkey": CLAVE_DEFAULT_EMPRESA},
				"defvalue",
			),
			self.empresa_a,
		)

	def test_13_docshare_bloqueado_en_cuatro_doctypes_y_permitido_en_otros(self):
		"""Puntos J y S: DocShare impide compartir los 4 DocTypes de KontaFlow (incluso con ignore_share_permission) y permite otros."""
		datos = self._poblar_datos_a_y_b(1300)
		contador = self._crear_usuario("c13", PERFIL_CONTADOR, [self.empresa_a, self.empresa_b])
		mensaje_esperado = (
			"Los documentos de KontaFlow no se comparten uno por uno. "
			"Si quiere asignarlo a otra persona, esa persona debe tener la empresa "
			"en «Usuarios del despacho» y estar trabajando en ella."
		)

		frappe.set_user("Administrator")
		for dt, nombre in (
			("KontaFlow DTE Compra", datos["dte_c_b"]),
			("KontaFlow DTE Venta", datos["dte_v_b"]),
			("KontaFlow Periodo", datos["per_b"]),
			(DOCTYPE_DESCARGA_ANEXO, datos["desc_b"]),
		):
			with self.subTest(doctype=dt):
				with self.assertRaises(frappe.PermissionError) as ctx:
					frappe.share.add_docshare(
						dt,
						nombre,
						user=contador,
						read=1,
						flags={"ignore_share_permission": 1},
					)
				self.assertEqual(str(ctx.exception), mensaje_esperado)

		# Otro DocType (ToDo) se sigue pudiendo compartir sin bloqueo.
		todo = frappe.get_doc({"doctype": "ToDo", "description": f"KF DocShare {self.fx.token}"})
		todo.insert(ignore_permissions=True)

		def _limpiar_todo_doc():
			frappe.set_user("Administrator")
			frappe.share.remove("ToDo", todo.name, contador)
			if frappe.db.exists("ToDo", todo.name):
				frappe.delete_doc("ToDo", todo.name, force=True, ignore_permissions=True)

		self.addCleanup(_limpiar_todo_doc)

		share_doc = frappe.share.add_docshare(
			"ToDo",
			todo.name,
			user=contador,
			read=1,
			flags={"ignore_share_permission": 1},
		)
		self.assertEqual(share_doc.share_doctype, "ToDo")
		self.assertEqual(share_doc.share_name, todo.name)

	def test_13b_asignar_dte_a_usuario_en_otra_empresa_lanza_permission_error_sin_docshare(self):
		"""Puntos S y V(1): assign_to.add a un usuario con acceso a A que trabaja en B falla con el mensaje de S y sin DocShare."""
		datos = self._poblar_datos_a_y_b(1350)
		remitente = self._crear_usuario("rem13b", PERFIL_CONTADOR, [self.empresa_a, self.empresa_b])
		destinatario = self._crear_usuario("dst13b", PERFIL_CONTADOR, [self.empresa_a, self.empresa_b])
		mensaje_esperado = (
			"Los documentos de KontaFlow no se comparten uno por uno. "
			"Si quiere asignarlo a otra persona, esa persona debe tener la empresa "
			"en «Usuarios del despacho» y estar trabajando en ella."
		)

		def _limpiar_todos_y_shares():
			frappe.set_user("Administrator")
			frappe.db.delete(
				"ToDo",
				{"reference_type": "KontaFlow DTE Compra", "reference_name": datos["dte_c_a"]},
			)
			frappe.db.delete(
				"DocShare",
				{
					"share_doctype": "KontaFlow DTE Compra",
					"share_name": datos["dte_c_a"],
					"user": destinatario,
				},
			)

		self.addCleanup(_limpiar_todos_y_shares)

		frappe.set_user(destinatario)
		api.fijar_empresa_trabajo(self.empresa_b)

		frappe.set_user(remitente)
		api.fijar_empresa_trabajo(self.empresa_a)

		asignacion = {
			"assign_to": [destinatario],
			"doctype": "KontaFlow DTE Compra",
			"name": datos["dte_c_a"],
			"description": f"Asignación prueba {self.fx.token}",
		}
		# El Contador no puede compartir: Frappe lo detiene antes de llegar al gancho de KontaFlow.
		with self.assertRaises(frappe.PermissionError):
			assign_to.add(dict(asignacion))

		# Quien sí puede compartir recibe el mensaje de KontaFlow.
		frappe.set_user("Administrator")
		frappe.db.delete(
			"ToDo", {"reference_type": "KontaFlow DTE Compra", "reference_name": datos["dte_c_a"]}
		)
		with self.assertRaises(frappe.PermissionError) as ctx:
			assign_to.add(dict(asignacion))

		self.assertEqual(str(ctx.exception), mensaje_esperado)
		self.assertFalse(
			frappe.db.exists(
				"DocShare",
				{
					"share_doctype": "KontaFlow DTE Compra",
					"share_name": datos["dte_c_a"],
					"user": destinatario,
				},
			)
		)

	def test_14_instalar_campos_fiscales_conserva_kf_color_y_su_valor(self):
		"""Punto M.4: instalar_campos_fiscales() no borra kf_color ni altera el color de una empresa."""
		frappe.set_user("Administrator")
		color_antes = frappe.db.get_value("Company", self.empresa_a, CAMPO_COLOR_EMPRESA)
		self.assertIn(color_antes, PALETA_EMPRESAS)

		instalar_campos_fiscales()

		self.assertTrue(
			frappe.db.exists("Custom Field", {"dt": "Company", "fieldname": CAMPO_COLOR_EMPRESA}),
			f"instalar_campos_fiscales() eliminó el Custom Field {CAMPO_COLOR_EMPRESA} de Company.",
		)
		self.assertTrue(frappe.get_meta("Company").has_field(CAMPO_COLOR_EMPRESA))
		self.assertEqual(
			frappe.db.get_value("Company", self.empresa_a, CAMPO_COLOR_EMPRESA),
			color_antes,
		)

	def test_15_campos_kf_tras_after_migrate_estan_en_registro_vigente(self):
		"""Punto M.6: tras ejecutar instalar_*campos* de after_migrate, todo kf_* de Company/Supplier/Customer está en CAMPOS_KF_VIGENTES."""
		frappe.set_user("Administrator")
		rutas_campos = [ruta for ruta in hooks.after_migrate if "campos" in ruta.rsplit(".", 1)[-1]]
		self.assertIn("kontaflow_sv.configuracion.campos_fiscales.instalar_campos_fiscales", rutas_campos)
		self.assertIn("kontaflow_sv.usuarios.espacio.instalar_campos_color_empresa", rutas_campos)
		self.assertIn("kontaflow_sv.anexos_f07.servicio.instalar_campos_anexos_f07", rutas_campos)

		for ruta in rutas_campos:
			frappe.get_attr(ruta)()

		faltantes: list[str] = []
		for doctype in DOCTYPES_FISCALES:
			vigentes = CAMPOS_KF_VIGENTES.get(doctype, frozenset())
			existentes = frappe.get_all(
				"Custom Field",
				filters={"dt": doctype},
				pluck="fieldname",
				limit_page_length=0,
			)
			for campo in sorted(existentes):
				if str(campo).startswith("kf_") and campo not in vigentes:
					faltantes.append(f"{doctype}.{campo}")

		if faltantes:
			self.fail(
				"Los siguientes Custom Field kf_* no están en CAMPOS_KF_VIGENTES: " + ", ".join(faltantes)
			)

		faltantes_en_bd: list[str] = []
		for doctype, vigentes in sorted(CAMPOS_KF_VIGENTES.items()):
			existentes_dt = set(
				frappe.get_all(
					"Custom Field",
					filters={"dt": doctype},
					pluck="fieldname",
					limit_page_length=0,
				)
			)
			for campo in sorted(vigentes):
				if campo not in existentes_dt:
					faltantes_en_bd.append(f"{doctype}.{campo}")

		if faltantes_en_bd:
			self.fail(
				"Los siguientes campos de CAMPOS_KF_VIGENTES no existen como Custom Field: "
				+ ", ".join(faltantes_en_bd)
			)
