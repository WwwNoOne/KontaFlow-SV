"""Pruebas de integración (con MariaDB) de perfiles, usuarios del despacho y cuenta de gasto (KF-29.1).

Se ejecutan vía ``bench --site kf.localhost run-tests --module kontaflow_sv.tests.test_usuarios_integracion``.
Usa ``FixturesDePrueba`` con token propio y limpia únicamente lo que crea.

Nota sobre la cola en segundo plano: al borrar usuarios con ``frappe.delete_doc("User", ...)``,
Frappe encola ``create_contact`` (al insertar) y ``delete_dynamic_links`` (al borrar) en la cola
cuando no hay worker activo; los contactos creados sí se eliminan explícitamente con
``borrar_contactos_de_usuarios`` en ``FixturesDePrueba.limpiar()``.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import frappe
from frappe.core.doctype.user.user import update_password
from frappe.tests import IntegrationTestCase
from frappe.utils.password import check_password

from kontaflow_sv import api
from kontaflow_sv.anexos_f07.renta import CAMPO_RENTA_TIPO_INGRESO
from kontaflow_sv.bandeja.reglas import ESTADO_DESCARTADO, ESTADO_EN_REVISION
from kontaflow_sv.ingesta import servicio_venta as ingesta_venta
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.periodo.reglas import (
	ESTADO_CERRADO,
	ESTADO_DECLARADO,
)
from kontaflow_sv.periodo.reglas import (
	ESTADO_EN_REVISION as PERIODO_EN_REVISION,
)
from kontaflow_sv.proveedores.reglas import DOCTYPE_PROVEEDOR_CUENTA
from kontaflow_sv.tests.fixtures import FixturesDePrueba, ccf_con_importes, forzar_estado_periodo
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
from kontaflow_sv.usuarios.instalacion import instalar_perfiles_y_roles
from kontaflow_sv.usuarios.reglas import (
	DOCTYPES_SOLO_LECTURA_AUXILIAR,
	PERFIL_ADMIN,
	PERFIL_AUXILIAR,
	PERFIL_CONTADOR,
	PERFILES_DESPACHO,
	ROL_AUXILIAR,
)

CLASIF_GASTO = (
	"1 - Gravada",
	"2 - Gasto",
	"2 - Comercio",
	"2 - Gastos de administración sin donación",
)
TIPO_ING_COMERCIAL = "3 - Actividades Comerciales"


def _extraer_key_enlace(enlace: str) -> str:
	consulta = parse_qs(urlparse(enlace).query)
	claves = consulta.get("key") or []
	return claves[0] if claves else ""


class TestUsuariosDespachoIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		cls.fx.registrar_documentos_proveedor(NIT_PROVEEDOR)
		cls.fx.registrar_documentos_cliente(*CLAVES_CLIENTES_PRUEBA)

		instalar_perfiles_y_roles()

		a = cls.fx.empresa("USRA", NIT_EMPRESA_A, clasificacion=CLASIF_GASTO)
		b = cls.fx.empresa("USRB", NIT_EMPRESA_B, clasificacion=CLASIF_GASTO)
		cls.empresa_a = a.name
		cls.empresa_b = b.name
		cls.fx.asegurar_anio_fiscal(2025, cls.empresa_a)
		cls.fx.asegurar_anio_fiscal(2025, cls.empresa_b)
		frappe.db.set_value("Company", cls.empresa_a, CAMPO_RENTA_TIPO_INGRESO, TIPO_ING_COMERCIAL)
		frappe.db.set_value("Company", cls.empresa_b, CAMPO_RENTA_TIPO_INGRESO, TIPO_ING_COMERCIAL)

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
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
		return f"kf.usr.{etiqueta}.{self.fx.token.lower()}@example.com"

	def _crear_usuario_prueba(
		self,
		etiqueta: str,
		perfil: str,
		empresas: list[str] | None = None,
	) -> dict:
		correo = self._correo(etiqueta)
		res = api.crear_usuario_despacho(
			first_name=f"Prueba {etiqueta}",
			last_name="Despacho",
			email=correo,
			perfil=perfil,
			empresas=empresas,
		)
		if correo not in self.fx.usuarios:
			self.fx.usuarios.append(correo)
		return res

	def test_1_instalacion_idempotente_y_restauracion_de_perfiles(self):
		instalar_perfiles_y_roles()
		res_segunda = instalar_perfiles_y_roles()

		self.assertFalse(res_segunda["rol_auxiliar_creado"])
		self.assertEqual(res_segunda["perfiles_creados"], [])
		self.assertEqual(res_segunda["perfiles_restaurados"], [])
		self.assertEqual(res_segunda["custom_docperms_creados"], [])
		self.assertEqual(res_segunda["custom_docperms_restaurados"], [])

		self.assertTrue(frappe.db.exists("Role", ROL_AUXILIAR))
		for perfil, roles_esperados in PERFILES_DESPACHO.items():
			self.assertTrue(frappe.db.exists("Role Profile", perfil))
			doc = frappe.get_doc("Role Profile", perfil)
			self.assertEqual({r.role for r in doc.roles}, set(roles_esperados))

		# Comprobar que cada Custom DocPerm del Auxiliar es solo lectura y sin escritura.
		for doctype, _razon in DOCTYPES_SOLO_LECTURA_AUXILIAR:
			perms = frappe.get_all(
				"Custom DocPerm",
				filters={"parent": doctype, "role": ROL_AUXILIAR, "permlevel": 0, "if_owner": 0},
				fields=["read", "select", "write", "create", "delete", "submit", "cancel"],
			)
			self.assertEqual(len(perms), 1, f"Debe haber un solo Custom DocPerm para {doctype}")
			self.assertEqual(perms[0]["read"], 1)
			self.assertEqual(perms[0]["write"], 0)
			self.assertEqual(perms[0]["create"], 0)
			self.assertEqual(perms[0]["delete"], 0)

		# Mutar un perfil a mano y comprobar que la migración lo restaura.
		# bench migrate sin worker activo puede dejar encolado update_all_users y el perfil bloqueado
		# (DocumentLockedError al guardar); unlock() limpia el bloqueo antes de mutar y restaurar.
		doc_aux = frappe.get_doc("Role Profile", PERFIL_AUXILIAR)
		doc_aux.unlock()
		doc_aux.append("roles", {"role": "Accounts User"})
		doc_aux.save(ignore_permissions=True)
		doc_aux.unlock()

		res_restauracion = instalar_perfiles_y_roles()
		self.assertIn(PERFIL_AUXILIAR, res_restauracion["perfiles_restaurados"])
		doc_aux.reload()
		self.assertEqual({r.role for r in doc_aux.roles}, {ROL_AUXILIAR})

	def test_2_crear_usuario_contador_roles_permisos_y_enlace_un_solo_uso(self):
		res = self._crear_usuario_prueba("cont2", PERFIL_CONTADOR, [self.empresa_a, self.empresa_b])
		correo = res["usuario"]

		roles = set(frappe.get_roles(correo))
		self.assertTrue({"Accounts Manager", "Accounts User"}.issubset(roles))
		self.assertNotIn("System Manager", roles)

		permisos = frappe.get_all(
			"User Permission",
			filters={"user": correo, "allow": "Company"},
			fields=["for_value", "apply_to_all_doctypes"],
		)
		self.assertEqual({p["for_value"] for p in permisos}, {self.empresa_a, self.empresa_b})
		for p in permisos:
			self.assertEqual(p["apply_to_all_doctypes"], 1)

		enlace = res["enlace_contrasena"]
		key = _extraer_key_enlace(enlace)
		self.assertTrue(key, "El enlace de contraseña debe incluir la clave key=")

		# Primer uso del enlace: fija la contraseña correctamente.
		frappe.set_user("Guest")
		frappe.local.response = frappe._dict()
		gestor_login = SimpleNamespace(login_as=lambda u: frappe.set_user(u))
		with patch.object(frappe.local, "login_manager", gestor_login, create=True):
			respuesta_pwd = update_password(new_password="Kf!ClaveSegura2026#1", key=key)
		self.assertNotEqual(frappe.local.response.get("http_status_code"), 410)
		self.assertNotIn("invalid", str(respuesta_pwd).lower())
		self.assertEqual(check_password(correo, "Kf!ClaveSegura2026#1"), correo)

		# Segundo uso del mismo enlace: falla porque ya se consumió.
		frappe.set_user("Guest")
		frappe.local.response = frappe._dict()
		with patch.object(frappe.local, "login_manager", gestor_login, create=True):
			segundo_uso = update_password(new_password="Kf!ClaveSegura2026#2", key=key)
		self.assertEqual(frappe.local.response.get("http_status_code"), 410)
		self.assertIn("invalid", str(segundo_uso).lower())
		with self.assertRaises(frappe.AuthenticationError):
			check_password(correo, "Kf!ClaveSegura2026#2")

	def test_3_matriz_marcar_y_desmarcar_empresa_y_panel_despacho(self):
		res = self._crear_usuario_prueba("mat3", PERFIL_CONTADOR, [self.empresa_a])
		correo = res["usuario"]

		frappe.set_user(correo)
		panel_1 = api.panel_despacho("2025-10")
		self.assertEqual({f["company"] for f in panel_1["filas"]}, {self.empresa_a})

		# Marcar empresa B en la matriz.
		frappe.set_user("Administrator")
		api.asignar_empresa_usuario(correo, self.empresa_b, 1)

		frappe.set_user(correo)
		panel_2 = api.panel_despacho("2025-10")
		self.assertEqual({f["company"] for f in panel_2["filas"]}, {self.empresa_a, self.empresa_b})

		# Desmarcar empresa A en la matriz.
		frappe.set_user("Administrator")
		api.asignar_empresa_usuario(correo, self.empresa_a, 0)

		frappe.set_user(correo)
		panel_3 = api.panel_despacho("2025-10")
		self.assertEqual({f["company"] for f in panel_3["filas"]}, {self.empresa_b})

		# Desmarcar la última empresa restante falla.
		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):
			api.asignar_empresa_usuario(correo, self.empresa_b, 0)

	def test_4_cambios_de_perfil_borran_o_exigen_empresas(self):
		res = self._crear_usuario_prueba("perf4", PERFIL_CONTADOR, [self.empresa_a, self.empresa_b])
		correo = res["usuario"]

		# De Contador a Administración: borra todos sus User Permission de Company.
		api.cambiar_perfil_usuario(correo, PERFIL_ADMIN)
		permisos = frappe.get_all("User Permission", filters={"user": correo, "allow": "Company"})
		self.assertEqual(permisos, [])
		self.assertIn("System Manager", frappe.get_roles(correo))

		# Crear un segundo administrador para poder bajar al primero en la prueba.
		self._crear_usuario_prueba("perf4b", PERFIL_ADMIN)

		# De Administración a Auxiliar sin empresas falla.
		with self.assertRaises(frappe.ValidationError):
			api.cambiar_perfil_usuario(correo, PERFIL_AUXILIAR, [])

		# De Administración a Auxiliar con empresa A sí funciona y quita System Manager / Accounts User.
		api.cambiar_perfil_usuario(correo, PERFIL_AUXILIAR, [self.empresa_a])
		roles_aux = set(frappe.get_roles(correo))
		self.assertIn(ROL_AUXILIAR, roles_aux)
		self.assertNotIn("Accounts User", roles_aux)
		self.assertNotIn("System Manager", roles_aux)

	def test_5_seguridad_contador_auto_admin_y_ultimo_admin(self):
		contador = self._crear_usuario_prueba("segc5", PERFIL_CONTADOR, [self.empresa_a])["usuario"]
		admin_1 = self._crear_usuario_prueba("sega5a", PERFIL_ADMIN)["usuario"]
		admin_2 = self._crear_usuario_prueba("sega5b", PERFIL_ADMIN)["usuario"]

		# Un Contador recibe PermissionError en todos los endpoints de usuarios.
		frappe.set_user(contador)
		with self.assertRaises(frappe.PermissionError):
			api.listar_usuarios_despacho()
		with self.assertRaises(frappe.PermissionError):
			api.crear_usuario_despacho(
				"Otro", "User", self._correo("otro5"), PERFIL_AUXILIAR, [self.empresa_a]
			)
		with self.assertRaises(frappe.PermissionError):
			api.cambiar_perfil_usuario(admin_1, PERFIL_CONTADOR, [self.empresa_a])
		with self.assertRaises(frappe.PermissionError):
			api.asignar_empresa_usuario(contador, self.empresa_b, 1)
		with self.assertRaises(frappe.PermissionError):
			api.cambiar_estado_usuario(admin_1, 0)
		with self.assertRaises(frappe.PermissionError):
			api.generar_enlace_contrasena_usuario(admin_1)

		# Administrator y Guest son rechazados en los endpoints de usuarios.
		frappe.set_user("Administrator")
		for usuario_sistema in ("Administrator", "Guest"):
			with self.subTest(usuario_sistema=usuario_sistema):
				with self.assertRaises(frappe.ValidationError):
					api.cambiar_perfil_usuario(usuario_sistema, PERFIL_CONTADOR, [self.empresa_a])
				with self.assertRaises(frappe.ValidationError):
					api.asignar_empresa_usuario(usuario_sistema, self.empresa_a, 1)
				with self.assertRaises(frappe.ValidationError):
					api.cambiar_estado_usuario(usuario_sistema, 0)
				with self.assertRaises(frappe.ValidationError):
					api.generar_enlace_contrasena_usuario(usuario_sistema)

		# Valores booleanos: "true" es válido; "abc" produce ValidationError (no ValueError).
		res_bool_emp = api.asignar_empresa_usuario(contador, self.empresa_b, "true")
		self.assertTrue(res_bool_emp["asignada"])
		with self.assertRaises(frappe.ValidationError):
			api.asignar_empresa_usuario(contador, self.empresa_b, "abc")
		res_bool_est = api.cambiar_estado_usuario(contador, "true")
		self.assertEqual(res_bool_est["enabled"], 1)
		with self.assertRaises(frappe.ValidationError):
			api.cambiar_estado_usuario(contador, "abc")

		# Un administrador no puede quitarse a sí mismo el perfil Administración ni desactivarse.
		frappe.set_user(admin_1)
		with self.assertRaises(frappe.ValidationError):
			api.cambiar_perfil_usuario(admin_1, PERFIL_CONTADOR, [self.empresa_a])
		with self.assertRaises(frappe.ValidationError):
			api.cambiar_estado_usuario(admin_1, 0)

		# Regla «último administrador activo» sin tocar administradores reales del sitio:
		# se parchea _admins_activos para que la prueba sea determinista solo con los usuarios de prueba.
		frappe.set_user("Administrator")
		with patch("kontaflow_sv.usuarios.servicio._admins_activos", return_value=[admin_1]):
			with self.assertRaises(frappe.ValidationError):
				api.cambiar_estado_usuario(admin_1, 0)
			with self.assertRaises(frappe.ValidationError):
				api.cambiar_perfil_usuario(admin_1, PERFIL_CONTADOR, [self.empresa_a])

		# Con otro administrador de prueba activo, sí se permite degradar a admin_2.
		with patch("kontaflow_sv.usuarios.servicio._admins_activos", return_value=[admin_1, admin_2]):
			res_deg = api.cambiar_perfil_usuario(admin_2, PERFIL_CONTADOR, [self.empresa_a])
			self.assertEqual(res_deg["perfil"], PERFIL_CONTADOR)

	def test_6_auxiliar_permisos_y_limites(self):
		auxiliar = self._crear_usuario_prueba("aux6", PERFIL_AUXILIAR, [self.empresa_a])["usuario"]
		contador = self._crear_usuario_prueba("cont6", PERFIL_CONTADOR, [self.empresa_a])["usuario"]

		# Preparar períodos de empresa A (septiembre para pruebas de cierre/reapertura, noviembre destino de traslado).
		periodo_a = periodo_servicio.periodo_de(self.empresa_a, 2025, 9)["name"]
		periodo_nov = periodo_servicio.periodo_de(self.empresa_a, 2025, 11)["name"]
		forzar_estado_periodo(periodo_a, "En revisión")

		# Preparar cuenta de gasto de empresa A y DTE de venta de empresa A.
		cuenta_gasto_a = frappe.db.get_value(
			"Account",
			{"company": self.empresa_a, "root_type": "Expense", "is_group": 0, "disabled": 0},
			"name",
		)
		self.assertTrue(cuenta_gasto_a)
		dte_venta = ingesta_venta.ingestar_dte_venta(
			self.empresa_a,
			construir_ccf_venta(603, NIT_EMPRESA_A, fecha="2025-10-05"),
		)["name"]

		frappe.set_user(auxiliar)

		# Ve KontaFlow en la pantalla de aplicaciones y entra al panel viendo solo su empresa.
		self.assertTrue(api.tiene_acceso_app())
		panel = api.panel_despacho("2025-10")
		self.assertEqual({f["company"] for f in panel["filas"]}, {self.empresa_a})

		# No tiene acceso a endpoints de usuarios ni a asignar cuenta de gasto de proveedor.
		with self.assertRaises(frappe.PermissionError):
			api.listar_usuarios_despacho()
		with self.assertRaises(frappe.PermissionError):
			api.asignar_empresa_usuario(auxiliar, self.empresa_b, 1)

		# Sube un DTE de compra de su empresa y lo pasa a «En revisión».
		dte = api.ingestar_dte_compra(
			self.empresa_a,
			ccf_con_importes(601, "2025-10-05", gravada="100.00", receptor_nit=NIT_EMPRESA_A),
		)["name"]
		proveedor = frappe.db.get_value("KontaFlow DTE Compra", dte, "proveedor")
		self.assertTrue(proveedor)

		with self.assertRaises(frappe.PermissionError):
			api.asignar_cuenta_gasto_proveedor(proveedor, self.empresa_a, cuenta_gasto_a)

		res_rev = api.cambiar_estado_dte(dte, ESTADO_EN_REVISION)
		self.assertEqual(res_rev["estado"], ESTADO_EN_REVISION)

		# Clasifica el DTE sin guardar en proveedor (permitido), pero guardar_en_proveedor=1 falla.
		res_clasif = api.clasificar_dte_compra(dte, *CLASIF_GASTO, guardar_en_proveedor=0)
		self.assertEqual(res_clasif["origen"], "Manual")
		self.assertFalse(res_clasif["proveedor_actualizado"])
		with self.assertRaises(frappe.PermissionError) as ctx_prov:
			api.clasificar_dte_compra(dte, *CLASIF_GASTO, guardar_en_proveedor=1)
		self.assertIn("predeterminada del proveedor", str(ctx_prov.exception))
		self.assertFalse(
			frappe.db.exists(
				DOCTYPE_PROVEEDOR_CUENTA,
				{"parent": proveedor, "company": self.empresa_a},
			)
		)

		# No puede trasladar el DTE de período (cambia los libros del mes).
		with self.assertRaises(frappe.PermissionError):
			api.mover_dte_de_periodo(dte, periodo_nov, motivo="Intento auxiliar")

		# Un Contador sí puede trasladar el DTE de período.
		frappe.set_user(contador)
		res_traslado = api.mover_dte_de_periodo(dte, periodo_nov, motivo="Traslado contador")
		self.assertEqual(res_traslado["periodo"], periodo_nov)

		frappe.set_user(auxiliar)

		# No puede subir ni ver una empresa no asignada.
		with self.assertRaises(frappe.PermissionError):
			api.ingestar_dte_compra(
				self.empresa_b,
				ccf_con_importes(602, "2025-10-05", gravada="100.00", receptor_nit=NIT_EMPRESA_B),
			)

		# No puede crear facturas (compra ni venta), aprobar lotes ni descartar.
		with self.assertRaises(frappe.PermissionError):
			api.crear_factura_compra(dte)
		with self.assertRaises(frappe.PermissionError):
			api.aprobar_lote_dte_compra([dte])
		with self.assertRaises(frappe.PermissionError):
			api.crear_factura_venta(dte_venta)
		with self.assertRaises(frappe.PermissionError):
			api.aprobar_lote_dte_venta([dte_venta])
		with self.assertRaises(frappe.PermissionError):
			api.cambiar_estado_dte(dte, ESTADO_DESCARTADO, motivo="Intento auxiliar")

		# No puede declarar, cerrar ni reabrir un período.
		with self.assertRaises(frappe.PermissionError):
			api.cambiar_estado_periodo(periodo_a, ESTADO_DECLARADO)
		frappe.set_user("Administrator")
		forzar_estado_periodo(periodo_a, ESTADO_DECLARADO)
		frappe.set_user(auxiliar)
		with self.assertRaises(frappe.PermissionError):
			api.cambiar_estado_periodo(periodo_a, ESTADO_CERRADO)
		with self.assertRaises(frappe.PermissionError):
			api.cambiar_estado_periodo(periodo_a, PERIODO_EN_REVISION, motivo="Intento reabrir")
		frappe.set_user("Administrator")
		forzar_estado_periodo(periodo_a, ESTADO_CERRADO)
		frappe.set_user(auxiliar)
		with self.assertRaises(frappe.PermissionError):
			api.cambiar_estado_periodo(periodo_a, PERIODO_EN_REVISION, motivo="Intento reabrir cerrado")

	def test_7_contador_asigna_y_quita_cuenta_gasto_proveedor(self):
		# Crear proveedor vía ingesta de compra en empresa A.
		dte = api.ingestar_dte_compra(
			self.empresa_a,
			ccf_con_importes(701, "2025-10-05", gravada="100.00", receptor_nit=NIT_EMPRESA_A),
		)["name"]
		proveedor = frappe.db.get_value("KontaFlow DTE Compra", dte, "proveedor")
		self.assertTrue(proveedor)

		cuenta_gasto_a = frappe.db.get_value(
			"Account",
			{"company": self.empresa_a, "root_type": "Expense", "is_group": 0, "disabled": 0},
			"name",
		)
		cuenta_grupo_a = frappe.db.get_value(
			"Account",
			{"company": self.empresa_a, "root_type": "Expense", "is_group": 1},
			"name",
		)
		cuenta_gasto_b = frappe.db.get_value(
			"Account",
			{"company": self.empresa_b, "root_type": "Expense", "is_group": 0, "disabled": 0},
			"name",
		)
		self.assertTrue(cuenta_gasto_a and cuenta_grupo_a and cuenta_gasto_b)

		# Dejar preconfigurada una cuenta en empresa B para verificar que no se altera.
		api.asignar_cuenta_gasto_proveedor(proveedor, self.empresa_b, cuenta_gasto_b)

		contador_a = self._crear_usuario_prueba("cg7", PERFIL_CONTADOR, [self.empresa_a])["usuario"]
		frappe.set_user(contador_a)

		# Asigna la cuenta de gasto para su empresa.
		res = api.asignar_cuenta_gasto_proveedor(proveedor, self.empresa_a, cuenta_gasto_a)
		self.assertEqual(res["cuenta_gasto"], cuenta_gasto_a)
		self.assertEqual(
			api.cuenta_gasto_proveedor(proveedor, self.empresa_a)["cuenta"],
			cuenta_gasto_a,
		)

		# Falla con cuenta de otra empresa, con cuenta de grupo y con empresa no asignada.
		with self.assertRaises(frappe.ValidationError):
			api.asignar_cuenta_gasto_proveedor(proveedor, self.empresa_a, cuenta_gasto_b)
		with self.assertRaises(frappe.ValidationError):
			api.asignar_cuenta_gasto_proveedor(proveedor, self.empresa_a, cuenta_grupo_a)
		with self.assertRaises(frappe.PermissionError):
			api.asignar_cuenta_gasto_proveedor(proveedor, self.empresa_b, cuenta_gasto_b)

		# El proveedor no cambia en la empresa B.
		frappe.set_user("Administrator")
		self.assertEqual(
			api.cuenta_gasto_proveedor(proveedor, self.empresa_b)["cuenta"],
			cuenta_gasto_b,
		)

		# El contador puede quitar la cuenta de gasto de su empresa sin afectar empresa B.
		frappe.set_user(contador_a)
		api.quitar_cuenta_gasto_proveedor(proveedor, self.empresa_a)
		frappe.set_user("Administrator")
		self.assertEqual(
			api.cuenta_gasto_proveedor(proveedor, self.empresa_b)["cuenta"],
			cuenta_gasto_b,
		)

	def test_8_proveedor_compartido_visible_con_fila_en_otra_empresa(self):
		"""Un Contador limitado a A puede leer un Supplier que tiene fila kf_cuentas_gasto en B y asignar la suya en A."""
		dte = api.ingestar_dte_compra(
			self.empresa_a,
			ccf_con_importes(801, "2025-10-05", gravada="100.00", receptor_nit=NIT_EMPRESA_A),
		)["name"]
		proveedor = frappe.db.get_value("KontaFlow DTE Compra", dte, "proveedor")
		self.assertTrue(proveedor)

		cuenta_gasto_a = frappe.db.get_value(
			"Account",
			{"company": self.empresa_a, "root_type": "Expense", "is_group": 0, "disabled": 0},
			"name",
		)
		cuenta_gasto_b = frappe.db.get_value(
			"Account",
			{"company": self.empresa_b, "root_type": "Expense", "is_group": 0, "disabled": 0},
			"name",
		)
		self.assertTrue(cuenta_gasto_a and cuenta_gasto_b)

		# Preconfigurar una fila de cuenta de gasto en empresa B.
		api.asignar_cuenta_gasto_proveedor(proveedor, self.empresa_b, cuenta_gasto_b)

		contador_a = self._crear_usuario_prueba("comp8", PERFIL_CONTADOR, [self.empresa_a])["usuario"]
		frappe.set_user(contador_a)

		# ignore_user_permissions=1 en KontaFlow Proveedor Cuenta.company permite leer el proveedor compartido.
		self.assertTrue(frappe.has_permission("Supplier", "read", doc=proveedor))

		# Asigna la cuenta de gasto de su empresa A sin alterar la fila de B.
		res = api.asignar_cuenta_gasto_proveedor(proveedor, self.empresa_a, cuenta_gasto_a)
		self.assertEqual(res["cuenta_gasto"], cuenta_gasto_a)

		frappe.set_user("Administrator")
		self.assertEqual(
			api.cuenta_gasto_proveedor(proveedor, self.empresa_a)["cuenta"],
			cuenta_gasto_a,
		)
		self.assertEqual(
			api.cuenta_gasto_proveedor(proveedor, self.empresa_b)["cuenta"],
			cuenta_gasto_b,
		)

	def test_9_formulario_supplier_rechaza_editar_o_anadir_fila_de_otra_empresa(self):
		"""Mutación que detecta: omitir el control por empresa en validar_proveedor_doc permitiendo a un Purchase Manager limitado a A alterar filas de B en Supplier."""
		dte = api.ingestar_dte_compra(
			self.empresa_a,
			ccf_con_importes(901, "2025-10-05", gravada="100.00", receptor_nit=NIT_EMPRESA_A),
		)["name"]
		proveedor = frappe.db.get_value("KontaFlow DTE Compra", dte, "proveedor")
		self.assertTrue(proveedor)

		cuenta_gasto_a = frappe.db.get_value(
			"Account",
			{"company": self.empresa_a, "root_type": "Expense", "is_group": 0, "disabled": 0},
			"name",
		)
		cuenta_gasto_b = frappe.db.get_value(
			"Account",
			{"company": self.empresa_b, "root_type": "Expense", "is_group": 0, "disabled": 0},
			"name",
		)
		self.assertTrue(cuenta_gasto_a and cuenta_gasto_b)

		usuario_pm = self._crear_usuario_prueba("pm9", PERFIL_CONTADOR, [self.empresa_a])["usuario"]
		doc_usr = frappe.get_doc("User", usuario_pm)
		# En v17 los perfiles viven en la tabla ``role_profiles``: si no se vacía, al guardar el
		# usuario Frappe vuelve a dejar solo los roles del perfil y quita «Purchase Manager».
		doc_usr.role_profile_name = None
		doc_usr.set("role_profiles", [])
		doc_usr.append("roles", {"role": "Purchase Manager"})
		doc_usr.save(ignore_permissions=True)
		self.assertIn("Purchase Manager", frappe.get_roles(usuario_pm))

		# 1. No puede añadir una fila de la empresa B por doc.save().
		frappe.set_user(usuario_pm)
		sup = frappe.get_doc("Supplier", proveedor)
		sup.append("kf_cuentas_gasto", {"company": self.empresa_b, "cuenta_gasto": cuenta_gasto_b})
		with self.assertRaises(frappe.PermissionError) as ctx_add:
			sup.save()
		self.assertIn(self.empresa_b, str(ctx_add.exception))

		# Preconfigurar una fila para empresa B como Administrator.
		frappe.set_user("Administrator")
		api.asignar_cuenta_gasto_proveedor(proveedor, self.empresa_b, cuenta_gasto_b)

		# 2. No puede editar la fila existente de la empresa B por doc.save().
		frappe.set_user(usuario_pm)
		sup = frappe.get_doc("Supplier", proveedor)
		fila_b = next(f for f in sup.kf_cuentas_gasto if f.company == self.empresa_b)
		fila_b.tipo_operacion = CLASIF_GASTO[0]
		fila_b.clasificacion = CLASIF_GASTO[1]
		fila_b.sector = CLASIF_GASTO[2]
		fila_b.tipo_costo_gasto = CLASIF_GASTO[3]
		with self.assertRaises(frappe.PermissionError) as ctx_edit:
			sup.save()
		self.assertIn(self.empresa_b, str(ctx_edit.exception))

		# 3. Sí puede añadir la fila de su empresa A sin tocar la de B.
		sup = frappe.get_doc("Supplier", proveedor)
		sup.append("kf_cuentas_gasto", {"company": self.empresa_a, "cuenta_gasto": cuenta_gasto_a})
		sup.save()

		# 4. Puede guardar el proveedor editando otro campo sin tocar la fila de B.
		sup.reload()
		sup.website = "https://proveedor-kf9.ejemplo.sv"
		sup.save()

		frappe.set_user("Administrator")
		self.assertEqual(
			api.cuenta_gasto_proveedor(proveedor, self.empresa_a)["cuenta"],
			cuenta_gasto_a,
		)
		self.assertEqual(
			api.cuenta_gasto_proveedor(proveedor, self.empresa_b)["cuenta"],
			cuenta_gasto_b,
		)
		self.assertEqual(
			frappe.db.get_value("Supplier", proveedor, "website"),
			"https://proveedor-kf9.ejemplo.sv",
		)
