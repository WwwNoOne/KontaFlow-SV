"""Pruebas unitarias (sin base de datos) para perfiles, roles y usuarios del despacho (KF-29.1)."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from kontaflow_sv.bandeja.reglas import (
	ACCION_DEVOLUCION_MARCADA,
	ESTADO_DESCARTADO,
	ESTADO_EN_REVISION,
	ESTADO_RECIBIDO,
	ROLES_CONTABILIZACION,
	ROLES_GESTION,
	ROLES_REVISION,
	ErrorPermisoDTE,
	validar_marca_devolucion_venta,
	validar_transicion_dte,
	validar_traslado_periodo,
)
from kontaflow_sv.bandeja.reglas import (
	ROL_AUXILIAR as ROL_AUXILIAR_BANDEJA,
)
from kontaflow_sv.periodo.reglas import (
	ROLES_GESTION as ROLES_GESTION_PERIODO,
)
from kontaflow_sv.periodo.reglas import (
	ROLES_REVISION as ROLES_REVISION_PERIODO,
)
from kontaflow_sv.usuarios.reglas import (
	MENSAJE_ADMIN_TODAS_EMPRESAS,
	MENSAJE_EMPRESA_OBLIGATORIA,
	MENSAJE_NO_AUTO_DESACTIVAR,
	MENSAJE_NO_AUTO_QUITAR_ADMIN,
	MENSAJE_ULTIMO_ADMIN,
	PERFIL_ADMIN,
	PERFIL_AUXILIAR,
	PERFIL_CONTADOR,
	PERFILES_DESPACHO,
	ROL_AUXILIAR,
	ErrorUsuarioDespacho,
	normalizar_correo,
	normalizar_empresas,
	parsear_booleano,
	perfil_requiere_empresas,
	planificar_cambio_una_empresa,
	planificar_permisos_empresa,
	roles_de_perfil,
	roles_difieren,
	validar_empresas_para_perfil,
	validar_no_auto_desactivacion,
	validar_no_auto_perdida_admin,
	validar_queda_otro_admin_activo,
)


class TestPerfilesYRoles(unittest.TestCase):
	def test_roles_de_cada_perfil(self):
		self.assertEqual(
			set(roles_de_perfil(PERFIL_ADMIN)),
			{"System Manager", "Accounts Manager", "Accounts User"},
		)
		self.assertEqual(
			set(roles_de_perfil(PERFIL_CONTADOR)),
			{"Accounts Manager", "Accounts User"},
		)
		self.assertEqual(
			set(roles_de_perfil(PERFIL_AUXILIAR)),
			{ROL_AUXILIAR},
		)
		# El Auxiliar nunca lleva Accounts User ni Accounts Manager.
		self.assertNotIn("Accounts User", PERFILES_DESPACHO[PERFIL_AUXILIAR])
		self.assertNotIn("Accounts Manager", PERFILES_DESPACHO[PERFIL_AUXILIAR])

	def test_perfil_desconocido_falla(self):
		with self.assertRaises(ErrorUsuarioDespacho):
			roles_de_perfil("Solo lectura")

	def test_roles_difieren(self):
		self.assertFalse(
			roles_difieren(["Accounts User", "Accounts Manager"], ("Accounts Manager", "Accounts User"))
		)
		self.assertTrue(roles_difieren(["Accounts User"], ("Accounts Manager", "Accounts User")))

	def test_auxiliar_puede_revisar_pero_no_contabilizar_ni_gestionar(self):
		self.assertEqual(ROL_AUXILIAR, ROL_AUXILIAR_BANDEJA)
		self.assertIn(ROL_AUXILIAR, ROLES_REVISION)
		self.assertNotIn(ROL_AUXILIAR, ROLES_CONTABILIZACION)
		self.assertNotIn(ROL_AUXILIAR, ROLES_GESTION)
		self.assertNotIn(ROL_AUXILIAR, ROLES_REVISION_PERIODO)
		self.assertNotIn(ROL_AUXILIAR, ROLES_GESTION_PERIODO)

		accion, _ = validar_transicion_dte(
			ESTADO_RECIBIDO,
			ESTADO_EN_REVISION,
			roles_usuario=[ROL_AUXILIAR],
		)
		self.assertEqual(accion, "Cambio de estado")

		with self.assertRaises(ErrorPermisoDTE):
			validar_transicion_dte(
				ESTADO_RECIBIDO,
				ESTADO_DESCARTADO,
				roles_usuario=[ROL_AUXILIAR],
				motivo="Duplicado",
			)

		# El Auxiliar no puede trasladar un DTE de período, pero sí marcar devolución de producto.
		with self.assertRaises(ErrorPermisoDTE):
			validar_traslado_periodo(
				estado_dte=ESTADO_RECIBIDO,
				fecha_emision="2025-10-05",
				periodo_actual="EMP-2025-10",
				estado_periodo_actual="Abierto",
				periodo_destino="EMP-2025-11",
				estado_periodo_destino="Abierto",
				anio_destino=2025,
				mes_destino=11,
				roles_usuario=[ROL_AUXILIAR],
				motivo="Intento auxiliar",
			)

		accion_dev = validar_marca_devolucion_venta(
			tipo_dte="05",
			lleva_inventario=True,
			estado_dte=ESTADO_RECIBIDO,
			roles_usuario=[ROL_AUXILIAR],
			nuevo_valor=True,
		)
		self.assertEqual(accion_dev, ACCION_DEVOLUCION_MARCADA)


class TestValidacionEmpresasYCorreo(unittest.TestCase):
	def test_normalizar_correo(self):
		self.assertEqual(normalizar_correo("  Ana@Despacho.SV "), "ana@despacho.sv")
		with self.assertRaises(ErrorUsuarioDespacho):
			normalizar_correo("")
		with self.assertRaises(ErrorUsuarioDespacho):
			normalizar_correo("sin-arroba")

	def test_normalizar_empresas_quita_duplicados_y_vacios(self):
		self.assertEqual(
			normalizar_empresas([" Emp A ", "", "Emp B", "Emp A", "  "]),
			["Emp A", "Emp B"],
		)

	def test_perfil_sin_empresas_falla_en_contador_y_auxiliar(self):
		self.assertFalse(perfil_requiere_empresas(PERFIL_ADMIN))
		self.assertTrue(perfil_requiere_empresas(PERFIL_CONTADOR))
		self.assertTrue(perfil_requiere_empresas(PERFIL_AUXILIAR))

		self.assertEqual(validar_empresas_para_perfil(PERFIL_ADMIN, ["Emp A"]), [])

		for perfil in (PERFIL_CONTADOR, PERFIL_AUXILIAR):
			with self.assertRaises(ErrorUsuarioDespacho) as ctx:
				validar_empresas_para_perfil(perfil, [])
			self.assertIn(MENSAJE_EMPRESA_OBLIGATORIA, str(ctx.exception))


class TestProteccionAdministracion(unittest.TestCase):
	def test_no_quitarse_propia_administracion(self):
		with self.assertRaises(ErrorUsuarioDespacho) as ctx:
			validar_no_auto_perdida_admin(
				"admin@despacho.sv",
				"admin@despacho.sv",
				PERFIL_ADMIN,
				PERFIL_CONTADOR,
			)
		self.assertEqual(str(ctx.exception), MENSAJE_NO_AUTO_QUITAR_ADMIN)

		# Otro administrador sí puede cambiar a un tercero.
		validar_no_auto_perdida_admin(
			"otro@despacho.sv",
			"admin@despacho.sv",
			PERFIL_ADMIN,
			PERFIL_CONTADOR,
		)

	def test_no_desactivarse_a_si_mismo(self):
		with self.assertRaises(ErrorUsuarioDespacho) as ctx:
			validar_no_auto_desactivacion("admin@despacho.sv", "admin@despacho.sv", False)
		self.assertEqual(str(ctx.exception), MENSAJE_NO_AUTO_DESACTIVAR)

		validar_no_auto_desactivacion("otro@despacho.sv", "admin@despacho.sv", False)

	def test_no_dejar_despacho_sin_administracion(self):
		with self.assertRaises(ErrorUsuarioDespacho) as ctx:
			validar_queda_otro_admin_activo(
				"unico@despacho.sv",
				["Administrator", "unico@despacho.sv"],
				True,
			)
		self.assertEqual(str(ctx.exception), MENSAJE_ULTIMO_ADMIN)

		# Si queda otro administrador activo (distinto de Administrator), se permite.
		validar_queda_otro_admin_activo(
			"uno@despacho.sv",
			["uno@despacho.sv", "dos@despacho.sv"],
			True,
		)


class TestPlanificacionUserPermissions(unittest.TestCase):
	def test_pasar_a_administracion_borra_todos_los_permisos(self):
		crear, borrar = planificar_permisos_empresa(
			PERFIL_ADMIN,
			["Emp B", "Emp A"],
			["Emp A"],
		)
		self.assertEqual(crear, [])
		self.assertEqual(borrar, ["Emp A", "Emp B"])

	def test_pasar_de_administracion_a_auxiliar_sin_empresas_falla(self):
		with self.assertRaises(ErrorUsuarioDespacho) as ctx:
			planificar_permisos_empresa(PERFIL_AUXILIAR, [], [])
		self.assertEqual(str(ctx.exception), MENSAJE_EMPRESA_OBLIGATORIA)

	def test_cambio_empresas_calcula_diferencia(self):
		crear, borrar = planificar_permisos_empresa(
			PERFIL_CONTADOR,
			["Emp A", "Emp B"],
			["Emp B", "Emp C"],
		)
		self.assertEqual(crear, ["Emp C"])
		self.assertEqual(borrar, ["Emp A"])

	def test_matriz_marcar_y_desmarcar_una_empresa(self):
		crear, borrar = planificar_cambio_una_empresa(PERFIL_CONTADOR, ["Emp A"], "Emp B", True)
		self.assertEqual(crear, ["Emp B"])
		self.assertEqual(borrar, [])

		crear, borrar = planificar_cambio_una_empresa(PERFIL_CONTADOR, ["Emp A", "Emp B"], "Emp B", False)
		self.assertEqual(crear, [])
		self.assertEqual(borrar, ["Emp B"])

		with self.assertRaises(ErrorUsuarioDespacho) as ctx:
			planificar_cambio_una_empresa(PERFIL_CONTADOR, ["Emp A"], "Emp A", False)
		self.assertEqual(str(ctx.exception), MENSAJE_EMPRESA_OBLIGATORIA)

		with self.assertRaises(ErrorUsuarioDespacho) as ctx_admin:
			planificar_cambio_una_empresa(PERFIL_ADMIN, [], "Emp A", True)
		self.assertEqual(str(ctx_admin.exception), MENSAJE_ADMIN_TODAS_EMPRESAS)


class TestParsearBooleano(unittest.TestCase):
	def test_acepta_booleanos_enteros_y_cadenas_validas(self):
		for verdadero in (True, 1, "1", "true", "TRUE", " True "):
			with self.subTest(valor=verdadero):
				self.assertTrue(parsear_booleano(verdadero))

		for falso in (False, 0, "0", "false", "FALSE", " False "):
			with self.subTest(valor=falso):
				self.assertFalse(parsear_booleano(falso))

	def test_rechaza_valores_no_booleanos(self):
		for invalido in ("abc", "", "   ", "2", 2, -1, None, []):
			with self.subTest(valor=invalido):
				with self.assertRaises(ErrorUsuarioDespacho):
					parsear_booleano(invalido)


class TestPermisoFilasCuentasGastoProveedor(unittest.TestCase):
	"""Pruebas unitarias puras del control de acceso por empresa en ``validar_proveedor_doc``."""

	def _doc_falso(self, filas_actuales: list[dict], filas_previas: list[dict] | None = None):
		antes = (
			SimpleNamespace(get=lambda k, d=None: filas_previas if k == "kf_cuentas_gasto" else d)
			if filas_previas is not None
			else None
		)
		return SimpleNamespace(
			is_new=lambda: filas_previas is None,
			get_doc_before_save=lambda: antes,
			get=lambda k, d=None: filas_actuales if k == "kf_cuentas_gasto" else d,
		)

	def _frappe_falso(self, usuario: str, roles: list[str]):
		import frappe

		return SimpleNamespace(
			PermissionError=frappe.PermissionError,
			session=SimpleNamespace(user=usuario),
			get_roles=lambda _u=None: roles,
			throw=lambda msg, exc=frappe.ValidationError, **_kw: (_ for _ in ()).throw(exc(msg)),
		)

	def test_rechaza_fila_nueva_o_modificada_de_empresa_ajena_y_permite_sin_cambios(self):
		"""Mutación que detecta: permitir añadir o modificar filas de otra empresa o bloquear filas intactas."""
		import frappe

		from kontaflow_sv.proveedores import servicio as prov_servicio

		ff = self._frappe_falso("pm@ejemplo.sv", ["Purchase Manager"])
		fila_b_orig = {"name": "ROW-B", "company": "Empresa B", "cuenta_gasto": "Gasto B"}
		fila_b_edit = {"name": "ROW-B", "company": "Empresa B", "cuenta_gasto": "Gasto B2"}
		fila_a_nueva = {"name": None, "company": "Empresa A", "cuenta_gasto": "Gasto A"}
		fila_b_nueva = {"name": None, "company": "Empresa B", "cuenta_gasto": "Gasto B"}

		with (
			patch.object(prov_servicio, "frappe", ff),
			patch.object(prov_servicio, "_", side_effect=lambda s: s),
			patch.object(prov_servicio, "_tiene_acceso", side_effect=lambda emp: emp == "Empresa A"),
		):
			# Añadir fila de B falla.
			with self.assertRaises(frappe.PermissionError) as ctx_add:
				prov_servicio._validar_permiso_filas_cuentas_gasto(self._doc_falso([fila_b_nueva], []))
			self.assertEqual(
				str(ctx_add.exception),
				"No tiene acceso a la empresa «Empresa B» de la fila 1 de cuentas de gasto.",
			)

			# Editar fila existente de B falla.
			with self.assertRaises(frappe.PermissionError) as ctx_edit:
				prov_servicio._validar_permiso_filas_cuentas_gasto(
					self._doc_falso([fila_b_edit], [fila_b_orig])
				)
			self.assertEqual(
				str(ctx_edit.exception),
				"No tiene acceso a la empresa «Empresa B» de la fila 1 de cuentas de gasto.",
			)

			# Guardar sin tocar la fila de B y añadiendo fila de A pasa.
			prov_servicio._validar_permiso_filas_cuentas_gasto(
				self._doc_falso([fila_b_orig, fila_a_nueva], [fila_b_orig])
			)
