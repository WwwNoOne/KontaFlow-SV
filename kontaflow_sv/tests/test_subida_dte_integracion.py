"""Pruebas de integración de la subida por lote de DTE de compra (KF-11).

``ingestar_lote_dte_compra`` confirma (``commit``) tras cada DTE válido, igual que las pruebas
concurrentes. Por eso los fixtures usan un token propio de la ejecución y toda limpieza se confirma
explícitamente en ``setUp`` y al finalizar la clase para no dejar restos en el sitio.
"""

from __future__ import annotations

import base64
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.ingesta import lote as modulo_lote
from kontaflow_sv.tests.fixtures import FixturesDePrueba
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte,
	borrar_periodos,
	borrar_proveedores_creados,
)
from kontaflow_sv.tests.utilidades import (
	NIT_EMPRESA_A,
	NIT_EMPRESA_B,
	NIT_PROVEEDOR,
	codigo,
	construir_ccf,
)

DOCTYPE = "KontaFlow DTE Compra"
MENSAJE_VENTA = (
	"Este DTE fue emitido por la empresa (es una venta). La carga de ventas aún no está disponible."
)


def _archivo(nombre: str, contenido: str | bytes) -> dict:
	crudo = contenido.encode("utf-8") if isinstance(contenido, str) else contenido
	return {
		"nombre": nombre,
		"contenido_base64": base64.b64encode(crudo).decode("ascii"),
	}


class TestSubidaDTEIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._retirar_fixtures)
		cls.fx.preparar()
		cls.fx.registrar_documentos_proveedor(NIT_PROVEEDOR)
		cls.empresa_a = cls.fx.empresa("A", NIT_EMPRESA_A)
		cls.empresa_b = cls.fx.empresa("B", NIT_EMPRESA_B)
		cls.usuario_a = cls.fx.usuario("u_a", cls.empresa_a.name, "Accounts User")
		cls.usuario_b = cls.fx.usuario("u_b", cls.empresa_b.name, "Accounts Manager")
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
		borrar_proveedores_creados(self.fx.documentos_proveedores, self.fx.proveedores_previos)

	def setUp(self):
		frappe.set_user("Administrator")
		self._limpiar_datos()
		frappe.db.commit()

	def tearDown(self):
		frappe.set_user("Administrator")
		self._limpiar_datos()
		frappe.db.commit()

	def test_lote_mixto_clasifica_cada_archivo_y_persiste_validos_tras_fallos(self):
		dte_valido = construir_ccf(
			101,
			receptor_nit=NIT_EMPRESA_A,
			**{"identificacion.fecEmi": "2025-03-10"},
		)
		dte_conflicto = construir_ccf(
			101,
			receptor_nit=NIT_EMPRESA_A,
			**{
				"identificacion.fecEmi": "2025-03-10",
				"cuerpoDocumento.0.descripcion": "Descripción modificada",
			},
		)
		dte_otra_empresa = construir_ccf(
			102,
			receptor_nit=NIT_EMPRESA_B,
			**{"identificacion.fecEmi": "2025-03-11"},
		)
		dte_venta = construir_ccf(
			103,
			receptor_nit=NIT_EMPRESA_B,
			**{
				"identificacion.fecEmi": "2025-03-12",
				"emisor.nit": NIT_EMPRESA_A,
			},
		)
		dte_valido_final = construir_ccf(
			104,
			receptor_nit=NIT_EMPRESA_A,
			**{"identificacion.fecEmi": "2025-03-15"},
		)

		lote = [
			_archivo("01_valido.json", dte_valido),
			_archivo("02_repetido.json", dte_valido),
			_archivo("03_conflicto.json", dte_conflicto),
			_archivo("04_json_invalido.json", "{esto no es json"),
			_archivo("05_otra_empresa.json", dte_otra_empresa),
			_archivo("06_venta.json", dte_venta),
			_archivo("07_no_utf8.json", b"\xff\xfe\x80\x81"),
			_archivo("08_vacio.json", b""),
			_archivo("09_valido_final.json", dte_valido_final),
		]

		resultados = api.ingestar_lote_dte_compra(self.empresa_a.name, lote)
		self.assertEqual(len(resultados), len(lote))
		self.assertEqual([r["nombre"] for r in resultados], [a["nombre"] for a in lote])
		self.assertEqual(getattr(frappe.local, "message_log", []), [])

		# 1. Válido -> creado
		r0 = resultados[0]
		self.assertEqual(r0["resultado"], "creado")
		self.assertIsNone(r0["motivo"])
		self.assertEqual(r0["dte"], f"{self.empresa_a.abbr}-{codigo(101)}")
		self.assertEqual(r0["codigo_generacion"], codigo(101))
		self.assertEqual(r0["tipo_dte"], "03")
		self.assertEqual(r0["fecha_emision"], "2025-03-10")
		self.assertEqual(r0["periodo"], f"{self.empresa_a.abbr}-2025-03")
		self.assertEqual(r0["periodo_titulo"], "Marzo 2025")
		self.assertFalse(r0["fuera_de_periodo"])
		self.assertEqual(r0["advertencias"], [])

		# 2. Repetido idéntico -> existente
		r1 = resultados[1]
		self.assertEqual(r1["resultado"], "existente")
		self.assertIsNone(r1["motivo"])
		self.assertEqual(r1["dte"], r0["dte"])

		# 3. Mismo código con contenido distinto -> rechazado
		self.assertEqual(resultados[2]["resultado"], "rechazado")
		self.assertIn("contenido distinto", resultados[2]["motivo"])

		# 4. JSON inválido -> rechazado
		self.assertEqual(resultados[3]["resultado"], "rechazado")
		self.assertIn("JSON inválido", resultados[3]["motivo"])

		# 5. NIT de otra empresa -> rechazado
		self.assertEqual(resultados[4]["resultado"], "rechazado")
		self.assertIn("receptor", resultados[4]["motivo"])

		# 6. Venta de la empresa -> rechazado con el mensaje específico de venta
		self.assertEqual(resultados[5]["resultado"], "rechazado")
		self.assertEqual(resultados[5]["motivo"], MENSAJE_VENTA)

		# 7. No UTF-8 -> rechazado
		self.assertEqual(resultados[6]["resultado"], "rechazado")
		self.assertIn("UTF-8", resultados[6]["motivo"])

		# 8. Vacío -> rechazado
		self.assertEqual(resultados[7]["resultado"], "rechazado")
		self.assertIn("JSON inválido", resultados[7]["motivo"])

		# 9. Válido posterior a fallos -> creado
		r8 = resultados[8]
		self.assertEqual(r8["resultado"], "creado")
		self.assertEqual(r8["dte"], f"{self.empresa_a.abbr}-{codigo(104)}")

		# Comprobar con una lectura fresca (tras rollback de cualquier transacción local) que
		# los válidos quedaron confirmados en MariaDB pese a los fallos intermedios.
		frappe.db.rollback()
		self.assertTrue(frappe.db.exists(DOCTYPE, r0["dte"]))
		self.assertTrue(frappe.db.exists(DOCTYPE, r8["dte"]))
		self.assertEqual(frappe.db.count(DOCTYPE, {"company": self.empresa_a.name}), 2)

	def test_dte_de_mes_cerrado_queda_fuera_de_periodo_en_mes_siguiente(self):
		periodo_marzo = api.periodo_de(self.empresa_a.name, 2025, 3)
		api.cambiar_estado_periodo(periodo_marzo["name"], "En revisión")
		api.cambiar_estado_periodo(periodo_marzo["name"], "Declarado")
		api.cambiar_estado_periodo(periodo_marzo["name"], "Cerrado")
		frappe.db.commit()

		dte_marzo = construir_ccf(
			201,
			receptor_nit=NIT_EMPRESA_A,
			**{"identificacion.fecEmi": "2025-03-20"},
		)
		resultados = api.ingestar_lote_dte_compra(
			self.empresa_a.name,
			[_archivo("marzo_tardio.json", dte_marzo)],
		)

		self.assertEqual(len(resultados), 1)
		r = resultados[0]
		self.assertEqual(r["resultado"], "creado")
		self.assertTrue(r["fuera_de_periodo"])
		self.assertEqual(r["periodo"], f"{self.empresa_a.abbr}-2025-04")
		self.assertEqual(r["periodo_titulo"], "Abril 2025")

	def test_usuario_sin_acceso_a_empresa_recibe_permission_error_y_no_crea_nada(self):
		dte = construir_ccf(301, receptor_nit=NIT_EMPRESA_A)
		frappe.set_user(self.usuario_b)
		with self.assertRaises(frappe.PermissionError):
			api.ingestar_lote_dte_compra(self.empresa_a.name, [_archivo("dte.json", dte)])

		frappe.set_user("Administrator")
		frappe.db.rollback()
		self.assertEqual(frappe.db.count(DOCTYPE, {"company": self.empresa_a.name}), 0)

	def test_accounts_user_limitado_a_su_empresa_puede_subir(self):
		dte = construir_ccf(
			302,
			receptor_nit=NIT_EMPRESA_A,
			**{"identificacion.fecEmi": "2025-05-08"},
		)
		frappe.set_user(self.usuario_a)
		resultados = api.ingestar_lote_dte_compra(
			self.empresa_a.name,
			[_archivo("propio.json", dte)],
		)
		self.assertEqual(len(resultados), 1)
		self.assertEqual(resultados[0]["resultado"], "creado")
		self.assertEqual(resultados[0]["periodo_titulo"], "Mayo 2025")

		frappe.set_user("Administrator")
		frappe.db.rollback()
		self.assertTrue(frappe.db.exists(DOCTYPE, resultados[0]["dte"]))

	def test_regla_de_venta_tambien_aplica_en_api_individual(self):
		dte_venta = construir_ccf(
			401,
			receptor_nit=NIT_EMPRESA_B,
			**{"emisor.nit": NIT_EMPRESA_A},
		)
		with self.assertRaises(frappe.ValidationError) as ctx:
			api.ingestar_dte_compra(self.empresa_a.name, dte_venta)
		self.assertEqual(str(ctx.exception), MENSAJE_VENTA)

	def _borrar_error_log(self, titulo: str):
		# Error Log es un DocType virtual guardado en la base de registros (SQLite), no en MariaDB:
		# se borra con la API de documentos, que confirma en esa base al momento.
		frappe.set_user("Administrator")
		for nombre in frappe.get_all("Error Log", filters={"method": titulo}, pluck="name"):
			frappe.delete_doc("Error Log", nombre, ignore_permissions=True)

	def test_error_inesperado_registra_error_log_y_deja_transaccion_limpia_tras_fallo_posterior(self):
		"""Verifica que el Error Log persiste (en la base de registros SQLite) y la transacción
		de MariaDB queda limpia sin documentos parciales aunque falle un archivo posterior.
		"""
		nombre_fallo = f"inesperado_{self.fx.token}.json"
		titulo_error = f"Error inesperado al ingestar DTE ({nombre_fallo})"[:140]
		self.addCleanup(self._borrar_error_log, titulo_error)

		ingesta_real = modulo_lote.ingestar_dte_compra

		def ingesta_con_error_inesperado(company, crudo):
			if crudo == b'{"disparar": "error"}':
				raise RuntimeError("Fallo inesperado simulado KF-11")
			return ingesta_real(company, crudo)

		lote = [
			_archivo(nombre_fallo, '{"disparar": "error"}'),
			_archivo("invalido_posterior.json", "{json roto"),
		]

		with patch.object(modulo_lote, "ingestar_dte_compra", side_effect=ingesta_con_error_inesperado):
			resultados = api.ingestar_lote_dte_compra(self.empresa_a.name, lote)

		self.assertEqual(len(resultados), 2)
		self.assertEqual(resultados[0]["resultado"], "rechazado")
		self.assertEqual(resultados[0]["motivo"], modulo_lote.MOTIVO_ERROR_INESPERADO)
		self.assertEqual(resultados[1]["resultado"], "rechazado")

		# Comprueba que el Error Log persiste (vive en la base de registros SQLite, que confirma
		# al insertar) y que la transacción de MariaDB quedó limpia sin registros parciales.
		frappe.db.rollback()
		self.assertTrue(frappe.get_all("Error Log", filters={"method": titulo_error}, pluck="name"))
		self.assertEqual(frappe.db.count(DOCTYPE, {"company": self.empresa_a.name}), 0)
