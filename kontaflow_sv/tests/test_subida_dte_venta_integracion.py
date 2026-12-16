"""Pruebas de integración de DTE de venta, clientes y subida por lote (KF-13.1a).

``ingestar_lote_dte_venta`` confirma (``commit``) tras cada archivo válido. Por eso los fixtures
usan un token propio de ejecución y toda limpieza se confirma explícitamente en ``setUp`` y al
finalizar la clase para no dejar restos en el sitio.
"""

from __future__ import annotations

import base64

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.clientes.reglas import CLAVE_CONSUMIDOR_FINAL
from kontaflow_sv.ingesta import servicio as ingesta_compra_servicio
from kontaflow_sv.ingesta import servicio_venta as ingesta_venta_servicio
from kontaflow_sv.tests.fixtures import FixturesDePrueba, forzar_estado_periodo, fse_con_importes
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_clientes_creados,
	borrar_dte,
	borrar_dte_venta,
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
from kontaflow_sv.tests.utilidades_venta import (
	DOC_EXTRANJERO,
	DUI_CLIENTE,
	NIT_CLIENTE,
	NIT_CLIENTE_2,
	construir_ccf_venta,
	construir_fe_v2,
	construir_fex_v3,
	construir_nc_venta,
	construir_nd_venta,
)

DOCTYPE_VENTA = "KontaFlow DTE Venta"


def _archivo(nombre: str, contenido: str | bytes) -> dict:
	crudo = contenido.encode("utf-8") if isinstance(contenido, str) else contenido
	return {
		"nombre": nombre,
		"contenido_base64": base64.b64encode(crudo).decode("ascii"),
	}


class TestSubidaDTEVentaIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._retirar_fixtures)
		cls.fx.preparar()
		cls.fx.registrar_documentos_proveedor(NIT_PROVEEDOR)
		cls.fx.registrar_documentos_cliente(
			NIT_CLIENTE,
			NIT_CLIENTE_2,
			DUI_CLIENTE.replace("-", ""),
			CLAVE_CONSUMIDOR_FINAL,
			f"EXT-9450-{DOC_EXTRANJERO.replace('-', '')}",
		)
		cls.empresa_a = cls.fx.empresa("VA", NIT_EMPRESA_A)
		cls.empresa_b = cls.fx.empresa("VB", NIT_EMPRESA_B)
		cls.usuario_a = cls.fx.usuario("vu_a", cls.empresa_a.name, "Accounts User")
		cls.usuario_b = cls.fx.usuario("vu_b", cls.empresa_b.name, "Accounts Manager")
		cls.usuario_solo_lectura = cls.fx.usuario("vu_ro", cls.empresa_a.name, "System Manager")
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
		self.fx.registrar_clientes_de_empresas()
		borrar_dte(empresas)
		borrar_dte_venta(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)
		if self.fx.documentos_proveedores:
			borrar_proveedores_creados(self.fx.documentos_proveedores, self.fx.proveedores_previos)
		if self.fx.documentos_clientes:
			borrar_clientes_creados(self.fx.documentos_clientes, self.fx.clientes_previos)

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.local.message_log = []
		self._limpiar_datos()
		frappe.db.commit()

	def tearDown(self):
		frappe.set_user("Administrator")
		self._limpiar_datos()
		frappe.db.commit()

	def test_crea_uno_por_cada_tipo_con_cliente_y_periodo(self):
		"""Mutación: romper la ingesta o la creación de cliente/período de cualquiera de los 5 tipos hace fallar esta prueba."""
		lote = [
			_archivo("01_fe.json", construir_fe_v2(201, emisor_nit=NIT_EMPRESA_A, fecha="2025-04-05")),
			_archivo(
				"03_ccf_v3.json",
				construir_ccf_venta(202, emisor_nit=NIT_EMPRESA_A, version_dte=3, fecha="2025-04-06"),
			),
			_archivo(
				"03_ccf_v4.json",
				construir_ccf_venta(203, emisor_nit=NIT_EMPRESA_A, version_dte=4, fecha="2025-04-07"),
			),
			_archivo("05_nc.json", construir_nc_venta(204, emisor_nit=NIT_EMPRESA_A, fecha="2025-04-08")),
			_archivo("06_nd.json", construir_nd_venta(205, emisor_nit=NIT_EMPRESA_A, fecha="2025-04-09")),
			_archivo("11_fex.json", construir_fex_v3(206, emisor_nit=NIT_EMPRESA_A, fecha="2025-04-10")),
		]

		resultados = api.ingestar_lote_dte_venta(self.empresa_a.name, lote)
		self.assertEqual(len(resultados), 6)
		for res in resultados:
			self.assertEqual(res["resultado"], "creado", f"Falló {res['nombre']}: {res['motivo']}")
			doc = frappe.get_doc(DOCTYPE_VENTA, res["dte"])
			self.assertEqual(doc.estado, "Recibido")
			self.assertEqual(doc.periodo, f"{self.empresa_a.abbr}-2025-04")
			self.assertTrue(doc.cliente)
			self.assertTrue(frappe.db.exists("Customer", doc.cliente))
			grupo = frappe.db.get_value("Customer", doc.cliente, "customer_group")
			self.assertEqual(frappe.db.get_value("Customer Group", grupo, "is_group"), 0)

		doc_fex = frappe.get_doc(DOCTYPE_VENTA, resultados[5]["dte"])
		self.assertEqual(
			frappe.db.get_value("Customer", doc_fex.cliente, "kf_documento_normalizado"),
			f"EXT-9450-{DOC_EXTRANJERO.replace('-', '')}",
		)

	def test_repetido_identico_devuelve_existente(self):
		"""Mutación: crear un duplicado o rechazar el reenvío idéntico en ``_existente`` hace fallar esta prueba."""
		dte_ok = construir_fe_v2(210, emisor_nit=NIT_EMPRESA_A, fecha="2025-04-11")
		resultados = api.ingestar_lote_dte_venta(
			self.empresa_a.name,
			[
				_archivo("primero.json", dte_ok),
				_archivo("repetido.json", dte_ok),
			],
		)
		self.assertEqual(resultados[0]["resultado"], "creado")
		self.assertEqual(resultados[1]["resultado"], "existente")
		self.assertEqual(resultados[1]["dte"], resultados[0]["dte"])

	def test_mismo_codigo_con_contenido_distinto_se_rechaza(self):
		"""Mutación: no comparar ``dte_sha256`` en ``_existente`` haría devolver ``existente`` en vez de rechazar."""
		dte_ok = construir_fe_v2(211, emisor_nit=NIT_EMPRESA_A, fecha="2025-04-11")
		dte_distinto = construir_fe_v2(
			211,
			emisor_nit=NIT_EMPRESA_A,
			fecha="2025-04-11",
			**{"cuerpoDocumento.0.descripcion": "Descripción alterada"},
		)
		resultados = api.ingestar_lote_dte_venta(
			self.empresa_a.name,
			[
				_archivo("primero.json", dte_ok),
				_archivo("conflicto.json", dte_distinto),
			],
		)
		self.assertEqual(resultados[0]["resultado"], "creado")
		self.assertEqual(resultados[1]["resultado"], "rechazado")
		self.assertIn("contenido distinto", resultados[1]["motivo"])

	def test_rechaza_emisor_ajeno(self):
		"""Mutación: omitir la validación de que ``emisor.nit`` coincida con la empresa hace fallar esta prueba."""
		dte_ajeno = construir_ccf_venta(
			220, emisor_nit=NIT_EMPRESA_B, receptor_nit=NIT_CLIENTE, fecha="2025-04-12"
		)
		resultados = api.ingestar_lote_dte_venta(self.empresa_a.name, [_archivo("ajeno.json", dte_ajeno)])
		self.assertEqual(resultados[0]["resultado"], "rechazado")
		self.assertEqual(
			resultados[0]["motivo"], "El emisor del DTE no corresponde a la empresa seleccionada."
		)

	def test_rechaza_dte_recibido_como_compra(self):
		"""Mutación: omitir la detección de DTE recibido (compra) en ``ingestar_dte_venta`` hace fallar esta prueba."""
		dte_compra = construir_ccf(
			221, receptor_nit=NIT_EMPRESA_A, version_dte=4, **{"identificacion.fecEmi": "2025-04-12"}
		)
		resultados = api.ingestar_lote_dte_venta(self.empresa_a.name, [_archivo("compra.json", dte_compra)])
		self.assertEqual(resultados[0]["resultado"], "rechazado")
		self.assertEqual(
			resultados[0]["motivo"],
			"Este DTE fue recibido por la empresa (es una compra). Súbalo en «Subir DTE de compra».",
		)

	def test_rechaza_fse_con_mensaje_de_compra(self):
		"""Mutación: omitir la rama ``TIPO_FSE`` en ``parsear_dte_venta`` hace fallar esta prueba."""
		dte_fse = fse_con_importes(222, emisor_nit=NIT_EMPRESA_A, fecha="2025-04-12")
		resultados = api.ingestar_lote_dte_venta(self.empresa_a.name, [_archivo("fse.json", dte_fse)])
		self.assertEqual(resultados[0]["resultado"], "rechazado")
		self.assertEqual(
			resultados[0]["motivo"],
			"Es una factura de sujeto excluido (compra). Súbala en «Subir DTE de compra».",
		)

	def test_mes_cerrado_asigna_fuera_de_periodo(self):
		"""Mutación: no llamar a ``asignar_periodo_para_dte`` o no guardar ``fuera_de_periodo`` hace fallar esta prueba."""
		dte_marzo = construir_fe_v2(230, emisor_nit=NIT_EMPRESA_A, fecha="2025-03-10")
		res1 = api.ingestar_lote_dte_venta(self.empresa_a.name, [_archivo("marzo.json", dte_marzo)])
		self.assertEqual(res1[0]["resultado"], "creado")
		forzar_estado_periodo(f"{self.empresa_a.abbr}-2025-03", "Cerrado")
		frappe.db.commit()

		dte_tardio = construir_fe_v2(231, emisor_nit=NIT_EMPRESA_A, fecha="2025-03-20")
		res2 = api.ingestar_lote_dte_venta(self.empresa_a.name, [_archivo("tardio.json", dte_tardio)])
		self.assertEqual(res2[0]["resultado"], "creado")
		self.assertTrue(res2[0]["fuera_de_periodo"])
		self.assertEqual(res2[0]["periodo"], f"{self.empresa_a.abbr}-2025-04")

	def test_usuario_sin_acceso_a_empresa_recibe_permission_error_y_no_crea_nada(self):
		"""Mutación: omitir ``_tiene_acceso`` en la ingesta por lote de ventas hace fallar esta prueba."""
		dte = construir_fe_v2(240, emisor_nit=NIT_EMPRESA_A, fecha="2025-04-15")
		frappe.set_user(self.usuario_b)
		with self.assertRaises(frappe.PermissionError):
			api.ingestar_lote_dte_venta(self.empresa_a.name, [_archivo("prohibido.json", dte)])

		frappe.set_user("Administrator")
		frappe.db.rollback()
		self.assertEqual(frappe.db.count(DOCTYPE_VENTA, {"company": self.empresa_a.name}), 0)
		self.assertEqual(frappe.db.count("KontaFlow Periodo", {"company": self.empresa_a.name}), 0)
		self.assertEqual(
			frappe.db.count("Customer", {"kf_documento_normalizado": DUI_CLIENTE.replace("-", "")}),
			0,
		)

	def test_usuario_con_acceso_a_empresa_sin_permiso_de_crear_recibe_permission_error(self):
		"""Mutación: quitar ``frappe.has_permission(DOCTYPE_VENTA, 'create', throw=True)`` permite subir al usuario de solo lectura."""
		dte = construir_fe_v2(241, emisor_nit=NIT_EMPRESA_A, fecha="2025-04-15")
		frappe.set_user(self.usuario_solo_lectura)
		with self.assertRaises(frappe.PermissionError):
			api.ingestar_lote_dte_venta(self.empresa_a.name, [_archivo("sin_crear.json", dte)])

		frappe.set_user("Administrator")
		frappe.db.rollback()
		self.assertEqual(frappe.db.count(DOCTYPE_VENTA, {"company": self.empresa_a.name}), 0)
		self.assertEqual(frappe.db.count("KontaFlow Periodo", {"company": self.empresa_a.name}), 0)
		self.assertEqual(
			frappe.db.count("Customer", {"kf_documento_normalizado": DUI_CLIENTE.replace("-", "")}),
			0,
		)

	def test_accounts_user_limitado_a_su_empresa_puede_subir(self):
		"""Mutación: restringir indebidamente la ingesta de ventas a ``Accounts Manager`` hace fallar esta prueba."""
		dte = construir_fe_v2(242, emisor_nit=NIT_EMPRESA_A, fecha="2025-04-15")
		frappe.set_user(self.usuario_a)
		res = api.ingestar_lote_dte_venta(self.empresa_a.name, [_archivo("permitido.json", dte)])
		self.assertEqual(res[0]["resultado"], "creado")
		self.assertTrue(frappe.db.exists(DOCTYPE_VENTA, f"{self.empresa_a.abbr}-{codigo(242)}"))

	def test_reutiliza_cliente_existente_por_documento_normalizado(self):
		"""Mutación: crear un cliente nuevo en vez de reutilizar el existente con el mismo documento normalizado hace fallar esta prueba."""
		ccf1 = construir_ccf_venta(
			250, emisor_nit=NIT_EMPRESA_A, receptor_nit=NIT_CLIENTE_2, version_dte=4, fecha="2025-04-16"
		)
		ccf2 = construir_ccf_venta(
			251, emisor_nit=NIT_EMPRESA_A, receptor_nit=NIT_CLIENTE_2, version_dte=4, fecha="2025-04-17"
		)
		res = api.ingestar_lote_dte_venta(
			self.empresa_a.name,
			[_archivo("ccf1.json", ccf1), _archivo("ccf2.json", ccf2)],
		)
		self.assertTrue(all(r["resultado"] == "creado" for r in res))

		d1 = frappe.get_doc(DOCTYPE_VENTA, res[0]["dte"])
		d2 = frappe.get_doc(DOCTYPE_VENTA, res[1]["dte"])
		self.assertEqual(d1.cliente, d2.cliente)
		self.assertEqual(
			frappe.db.count("Customer", {"kf_documento_normalizado": NIT_CLIENTE_2}),
			1,
		)

	def test_usa_unico_consumidor_final_para_01_sin_documento_valido(self):
		"""Mutación: crear clientes separados en vez de reutilizar un único «Consumidor final» hace fallar esta prueba."""
		fe_sin_rec = construir_fe_v2(252, emisor_nit=NIT_EMPRESA_A, receptor=None, fecha="2025-04-18")
		fe_pasaporte = construir_fe_v2(
			253,
			emisor_nit=NIT_EMPRESA_A,
			receptor={
				"tipoDocumento": "03",
				"numDocumento": "123456789",
				"nrc": None,
				"nombre": "TURISTA PRUEBA",
				"codActividad": None,
				"descActividad": None,
				"direccion": None,
				"telefono": None,
				"correo": None,
			},
			fecha="2025-04-19",
		)
		res = api.ingestar_lote_dte_venta(
			self.empresa_a.name,
			[_archivo("fe1.json", fe_sin_rec), _archivo("fe2.json", fe_pasaporte)],
		)
		self.assertTrue(all(r["resultado"] == "creado" for r in res))

		cf1 = frappe.get_doc(DOCTYPE_VENTA, res[0]["dte"])
		cf2 = frappe.get_doc(DOCTYPE_VENTA, res[1]["dte"])
		self.assertEqual(cf1.cliente, cf2.cliente)
		self.assertEqual(
			frappe.db.count("Customer", {"kf_documento_normalizado": CLAVE_CONSUMIDOR_FINAL}),
			1,
		)

	def test_cliente_existente_no_se_modifica_y_dte_lleva_advertencias_de_nombre_y_nrc(self):
		"""Mutación: sobrescribir ``Customer`` al ingestar un DTE o omitir las advertencias de diferencias hace fallar esta prueba."""
		ccf1 = construir_ccf_venta(
			255, emisor_nit=NIT_EMPRESA_A, receptor_nit=NIT_CLIENTE, version_dte=4, fecha="2025-04-19"
		)
		ccf2 = construir_ccf_venta(
			256,
			emisor_nit=NIT_EMPRESA_A,
			receptor_nit=NIT_CLIENTE,
			version_dte=4,
			fecha="2025-04-20",
			**{
				"receptor.nombre": "CLIENTE RENOMBRADO, S.A. DE C.V.",
				"receptor.nrc": "999999",
			},
		)
		r1 = ingesta_venta_servicio.ingestar_dte_venta(self.empresa_a.name, ccf1)
		r2 = ingesta_venta_servicio.ingestar_dte_venta(self.empresa_a.name, ccf2)
		frappe.db.commit()

		d1 = frappe.get_doc(DOCTYPE_VENTA, r1["name"])
		d2 = frappe.get_doc(DOCTYPE_VENTA, r2["name"])
		self.assertEqual(d1.cliente, d2.cliente)

		cliente = frappe.get_doc("Customer", d1.cliente)
		self.assertEqual(cliente.customer_name, "CLIENTE CONTRIBUYENTE, S.A. DE C.V.")
		self.assertEqual(cliente.kf_nrc, "300003")
		self.assertIn("nombre del cliente", d2.advertencias or "")
		self.assertIn("NRC del cliente", d2.advertencias or "")

	def test_customer_duplicado_a_mano_se_rechaza(self):
		"""Mutación: quitar ``validar_cliente_doc`` del hook ``Customer.validate`` hace fallar esta prueba."""
		dte = construir_ccf_venta(
			260, emisor_nit=NIT_EMPRESA_A, receptor_nit=NIT_CLIENTE, version_dte=4, fecha="2025-04-20"
		)
		r = ingesta_venta_servicio.ingestar_dte_venta(self.empresa_a.name, dte)
		frappe.db.commit()
		doc_venta = frappe.get_doc(DOCTYPE_VENTA, r["name"])
		cliente_original = frappe.get_doc("Customer", doc_venta.cliente)

		nit_con_guiones = f"{NIT_CLIENTE[:4]}-{NIT_CLIENTE[4:10]}-{NIT_CLIENTE[10:13]}-{NIT_CLIENTE[13:]}"
		duplicado = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": f"DUPLICADO {self.fx.token}",
				"customer_type": "Company",
				"customer_group": cliente_original.customer_group,
				"territory": cliente_original.territory,
				"tax_id": nit_con_guiones,
			}
		)
		with self.assertRaises(frappe.ValidationError) as ctx:
			duplicado.insert(ignore_permissions=True)
		self.assertIn("Ya existe el cliente", str(ctx.exception))
		self.assertIn(NIT_CLIENTE, str(ctx.exception))
		self.assertEqual(
			frappe.db.count("Customer", {"kf_documento_normalizado": NIT_CLIENTE}),
			1,
		)

	def test_mensaje_nuevo_de_venta_en_ingesta_de_compras(self):
		"""Mutación: revertir el mensaje de venta en ``ingesta/servicio.py`` hace fallar esta prueba."""
		dte_venta = construir_ccf(
			270,
			receptor_nit=NIT_EMPRESA_B,
			version_dte=4,
			**{"emisor.nit": NIT_EMPRESA_A, "identificacion.fecEmi": "2025-04-21"},
		)
		with self.assertRaises(frappe.ValidationError) as ctx:
			ingesta_compra_servicio.ingestar_dte_compra(self.empresa_a.name, dte_venta)
		self.assertEqual(
			str(ctx.exception),
			"Este DTE fue emitido por la empresa (es una venta). Súbalo en «Subir DTE de venta».",
		)
