"""Pruebas de la consulta de borradores por empresa y período contable (KF-04.1 / KF-25.2). Datos ficticios."""

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv.ingesta import servicio
from kontaflow_sv.libro_compras import consulta
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.tests.fixtures import FixturesDePrueba, fse_con_importes, nc_con_importes, nd_con_importes
from kontaflow_sv.tests.limpieza import borrar_accounting_periods, borrar_dte, borrar_periodos
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B, construir_ccf

DOCTYPE = "KontaFlow DTE Compra"


class TestConsultaDeBorradores(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		# Empresas y usuarios propios de esta ejecución; al terminar se elimina solo lo creado aquí.
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls.fx.limpiar)
		cls.fx.preparar()
		cls.empresa_a = cls.fx.empresa("A", NIT_EMPRESA_A).name
		cls.empresa_b = cls.fx.empresa("B", NIT_EMPRESA_B).name
		cls.gerente_a = cls.fx.usuario("gerente", cls.empresa_a, "Accounts Manager")
		cls.contador_a = cls.fx.usuario("contador", cls.empresa_a, "Accounts User")
		cls.sistema_a = cls.fx.usuario("sistema", cls.empresa_a, "System Manager")
		# Puede leer la empresa (ERPNext lo concede a Purchase User) pero no el DocType de los DTE
		cls.compras_a = cls.fx.usuario("compras", cls.empresa_a, "Purchase User")

	def setUp(self):
		frappe.set_user("Administrator")
		empresas = self.fx.nombres_de_empresas()
		borrar_dte(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	def tearDown(self):
		frappe.set_user("Administrator")

	def _ingestar(self, n: int, fecha: str, empresa=None, version: int = 3) -> str:
		empresa = empresa or self.empresa_a
		nit = NIT_EMPRESA_A if empresa == self.empresa_a else NIT_EMPRESA_B
		texto = construir_ccf(n, receptor_nit=nit, version_dte=version, **{"identificacion.fecEmi": fecha})
		return servicio.ingestar_dte_compra(empresa, texto)["name"]

	def _periodo(self, anio: int, mes: int, empresa=None) -> str:
		return periodo_servicio.periodo_de(empresa or self.empresa_a, anio, mes)["name"]

	def _periodo_del_dte(self, nombre: str) -> str:
		return frappe.db.get_value(DOCTYPE, nombre, "periodo")

	def _cerrar_periodo(self, periodo_nombre: str) -> None:
		periodo_servicio.cambiar_estado_periodo(periodo_nombre, "En revisión")
		periodo_servicio.cambiar_estado_periodo(periodo_nombre, "Declarado")
		periodo_servicio.cambiar_estado_periodo(periodo_nombre, "Cerrado")

	def _nombres(self, empresa, periodo) -> list[str]:
		return [f.name for f in consulta.consultar_borradores(empresa, periodo)]

	# --- período
	def test_limites_del_mes_en_la_base_de_datos(self):
		self._ingestar(1, "2026-08-31")
		primero = self._ingestar(2, "2026-09-01")
		ultimo = self._ingestar(3, "2026-09-30")
		self._ingestar(4, "2026-10-01")
		septiembre = self._periodo_del_dte(primero)
		self.assertEqual(self._nombres(self.empresa_a, septiembre), [primero, ultimo])

	def test_diciembre_no_incluye_enero_del_anio_siguiente(self):
		diciembre = self._ingestar(1, "2026-12-31")
		enero = self._ingestar(2, "2027-01-01")
		self.assertEqual(self._nombres(self.empresa_a, self._periodo_del_dte(diciembre)), [diciembre])
		self.assertEqual(self._nombres(self.empresa_a, self._periodo_del_dte(enero)), [enero])

	def test_dte_de_mes_cerrado_sale_en_periodo_siguiente_y_no_en_su_mes(self):
		marzo = self._periodo(2025, 3)
		self._cerrar_periodo(marzo)
		dte = self._ingestar(1, "2025-03-15")
		abril = self._periodo_del_dte(dte)
		self.assertNotEqual(abril, marzo)
		self.assertEqual(abril, self._periodo(2025, 4))

		self.assertEqual(consulta.consultar_borradores(self.empresa_a, marzo), [])
		filas = consulta.consultar_borradores(self.empresa_a, abril)
		self.assertEqual([f.name for f in filas], [dte])
		self.assertEqual(filas[0].fuera_de_periodo, 1)

	def test_periodo_vacio(self):
		self._ingestar(1, "2026-09-15")
		julio = self._periodo(2026, 7)
		self.assertEqual(consulta.consultar_borradores(self.empresa_a, julio), [])

	def test_periodo_obligatorio(self):
		self._ingestar(1, "2026-09-15")
		for periodo in (None, "", "   ", 202609):
			with self.subTest(periodo=periodo):
				with self.assertRaises(frappe.ValidationError):
					consulta.consultar_borradores(self.empresa_a, periodo)

	def test_periodo_ajeno_o_inexistente_da_el_mismo_error(self):
		periodo_b = self._periodo(2026, 9, empresa=self.empresa_b)
		inexistente = f"NO-EXISTE-{self.fx.token}"
		mensajes = set()
		for usuario in (self.gerente_a, self.contador_a, self.sistema_a):
			frappe.set_user(usuario)
			for periodo in (periodo_b, inexistente):
				with self.subTest(usuario=usuario, periodo=periodo):
					with self.assertRaises(frappe.ValidationError) as cm:
						consulta.consultar_borradores(self.empresa_a, periodo)
					self.assertNotIsInstance(cm.exception, frappe.PermissionError)
					mensajes.add(str(cm.exception))
		self.assertEqual(mensajes, {"El período indicado no corresponde a la empresa."})

	def test_empresa_obligatoria(self):
		septiembre = self._periodo(2026, 9)
		for empresa in ("", None):
			with self.subTest(empresa=empresa):
				with self.assertRaises(frappe.ValidationError) as cm:
					consulta.consultar_borradores(empresa, septiembre)
				self.assertNotIsInstance(cm.exception, frappe.PermissionError)

	# --- contenido y orden
	def test_incluye_v3_y_v4(self):
		v3 = self._ingestar(1, "2026-09-10", version=3)
		v4 = self._ingestar(2, "2026-09-11", version=4)
		filas = consulta.consultar_borradores(self.empresa_a, self._periodo_del_dte(v3))
		self.assertEqual([(f.name, f.version) for f in filas], [(v3, 3), (v4, 4)])
		for fila in filas:
			self.assertEqual(fila.company, self.empresa_a)
			self.assertEqual(fila.tipo_dte, "03")
			self.assertEqual(fila.fuera_de_periodo, 0)
			self.assertEqual(set(fila), set(consulta.CAMPOS))

	def test_orden_y_filtros_con_los_cuatro_tipos(self):
		tarde = servicio.ingestar_dte_compra(self.empresa_a, nc_con_importes(1, fecha="2026-09-30"))["name"]
		nd = servicio.ingestar_dte_compra(self.empresa_a, nd_con_importes(4, fecha="2026-09-01"))["name"]
		nc = servicio.ingestar_dte_compra(self.empresa_a, nc_con_importes(3, fecha="2026-09-01"))["name"]
		ccf = self._ingestar(2, "2026-09-01")
		fse = servicio.ingestar_dte_compra(self.empresa_a, fse_con_importes(5, fecha="2026-09-01"))["name"]
		frappe.db.set_value(DOCTYPE, self._ingestar(6, "2026-09-01"), "tipo_dte", "99")
		servicio.ingestar_dte_compra(self.empresa_a, fse_con_importes(7, fecha="2026-08-31"))
		servicio.ingestar_dte_compra(self.empresa_a, fse_con_importes(8, fecha="2026-10-01"))
		servicio.ingestar_dte_compra(self.empresa_b, nd_con_importes(9, NIT_EMPRESA_B))
		septiembre = self._periodo_del_dte(ccf)
		frappe.set_user(self.contador_a)
		filas = consulta.consultar_borradores(self.empresa_a, septiembre)
		self.assertEqual(
			[(f.name, f.tipo_dte) for f in filas],
			[
				(ccf, "03"),
				(nc, "05"),
				(nd, "06"),
				(fse, "14"),
				(tarde, "05"),
			],
		)

	def test_sin_limite_de_filas(self):
		nombres = [self._ingestar(n, "2026-09-15") for n in range(1, 26)]
		septiembre = self._periodo_del_dte(nombres[0])
		self.assertEqual(self._nombres(self.empresa_a, septiembre), sorted(nombres))

	def test_la_consulta_no_modifica_registros(self):
		nombre = self._ingestar(1, "2026-09-15")
		septiembre = self._periodo_del_dte(nombre)
		antes = frappe.db.get_value(DOCTYPE, nombre, ["modified", "dte_sha256"])
		consulta.consultar_borradores(self.empresa_a, septiembre)
		self.assertEqual(frappe.db.get_value(DOCTYPE, nombre, ["modified", "dte_sha256"]), antes)
		self.assertEqual(frappe.db.count(DOCTYPE, {"company": self.empresa_a}), 1)

	# --- aislamiento y permisos
	def test_aislamiento_entre_empresas(self):
		propio = self._ingestar(1, "2026-09-15")
		ajeno = self._ingestar(1, "2026-09-15", empresa=self.empresa_b)  # mismo código, otra empresa
		self.assertEqual(self._nombres(self.empresa_a, self._periodo_del_dte(propio)), [propio])
		self.assertEqual(self._nombres(self.empresa_b, self._periodo_del_dte(ajeno)), [ajeno])

	def test_usuarios_autorizados_ven_su_empresa(self):
		nombre = self._ingestar(1, "2026-09-15")
		self._ingestar(2, "2026-09-15", empresa=self.empresa_b)
		septiembre = self._periodo_del_dte(nombre)
		for usuario in (self.gerente_a, self.contador_a, self.sistema_a):
			with self.subTest(usuario=usuario):
				frappe.set_user(usuario)
				self.assertEqual(self._nombres(self.empresa_a, septiembre), [nombre])

	def test_empresa_ajena_o_inexistente_da_el_mismo_error_de_permiso(self):
		ajeno = self._ingestar(1, "2026-09-15", empresa=self.empresa_b)
		periodo_b = self._periodo_del_dte(ajeno)
		mensajes = set()
		for usuario in (self.gerente_a, self.contador_a, self.sistema_a):
			frappe.set_user(usuario)
			for empresa in (self.empresa_b, "Empresa que no existe"):
				with self.subTest(usuario=usuario, empresa=empresa):
					with self.assertRaises(frappe.PermissionError) as cm:
						consulta.consultar_borradores(empresa, periodo_b)
					mensajes.add(str(cm.exception))
		self.assertEqual(len(mensajes), 1)

	def test_sin_permiso_sobre_el_doctype(self):
		nombre = self._ingestar(1, "2026-09-15")
		septiembre = self._periodo_del_dte(nombre)
		frappe.set_user(self.compras_a)
		self.assertTrue(frappe.has_permission("Company", "read", self.empresa_a))
		with self.assertRaises(frappe.PermissionError):
			consulta.consultar_borradores(self.empresa_a, septiembre)
