"""Pruebas de integración de la bandeja de DTE de compra (KF-27.1).

Se ejecutan contra MariaDB vía ``bench --site kf.localhost run-tests``.
Usa ``FixturesDePrueba`` con token propio, sin ``commit``, y limpia únicamente lo que crea.
"""

from __future__ import annotations

import hashlib
from decimal import Decimal
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import now_datetime

from kontaflow_sv import api
from kontaflow_sv.bandeja import servicio as bandeja_servicio
from kontaflow_sv.ingesta import servicio as ingesta_servicio
from kontaflow_sv.libro_compras import consulta as libro_consulta
from kontaflow_sv.libro_compras import exportacion as libro_exportacion
from kontaflow_sv.libro_compras import vista_previa as libro_vista_previa
from kontaflow_sv.patches import v0_kf27_1_estado_recibido_dte_compra
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.tests.fixtures import (
	FixturesDePrueba,
	ccf_con_importes,
	forzar_estado_periodo,
	marcar_dte_contabilizado_para_prueba,
)
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte,
	borrar_facturas_compra,
	borrar_periodos,
)
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B, codigo
from kontaflow_sv.tests.utilidades_periodo import indicar_remanente_cero, registrar_acuse_prueba

DOCTYPE_DTE = "KontaFlow DTE Compra"
DOCTYPE_PERIODO = "KontaFlow Periodo"
D = Decimal


class TestBandejaIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		a = cls.fx.empresa("BA", NIT_EMPRESA_A)
		b = cls.fx.empresa("BB", NIT_EMPRESA_B)
		cls.empresa_a, cls.abbr_a = a.name, a.abbr
		cls.empresa_b, cls.abbr_b = b.name, b.abbr
		cls.fx.asegurar_anio_fiscal(2025, cls.empresa_a)
		cls.manager_a = cls.fx.usuario("bma", cls.empresa_a, "Accounts Manager")
		cls.user_a = cls.fx.usuario("bua", cls.empresa_a, "Accounts User")
		cls.sys_a = cls.fx.usuario("bsm", cls.empresa_a, "System Manager")
		cls.compras_a = cls.fx.usuario("bpu", cls.empresa_a, "Purchase User")
		cls.manager_b = cls.fx.usuario("bmb", cls.empresa_b, "Accounts Manager")

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		cls.fx.limpiar()

	def setUp(self):
		frappe.set_user("Administrator")
		empresas = self.fx.nombres_de_empresas()
		borrar_facturas_compra(empresas)
		borrar_dte(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	def tearDown(self):
		frappe.set_user("Administrator")

	def _ingestar(self, n: int, fecha: str, *, empresa=None, **importes) -> str:
		empresa = empresa or self.empresa_a
		nit = NIT_EMPRESA_A if empresa == self.empresa_a else NIT_EMPRESA_B
		texto = ccf_con_importes(n, fecha, receptor_nit=nit, **importes)
		return ingesta_servicio.ingestar_dte_compra(empresa, texto)["name"]

	def _cerrar_periodo(self, periodo_nombre: str) -> None:
		forzar_estado_periodo(periodo_nombre, "Cerrado")

	# 1a. Recorrido de estados con su bitácora
	def test_recorrido_de_estados_registra_bitacora(self):
		"""Mutación que detecta: no registrar la bitácora o guardar acción/usuario/motivo incorrectos."""
		dte = self._ingestar(1, "2025-03-10", gravada="100.00")
		doc = frappe.get_doc(DOCTYPE_DTE, dte)
		self.assertEqual(doc.estado, "Recibido")
		self.assertEqual(len(doc.bitacora), 0)

		frappe.set_user(self.user_a)
		r1 = bandeja_servicio.cambiar_estado_dte(dte, "En revisión")
		self.assertEqual((r1["estado_anterior"], r1["estado"]), ("Recibido", "En revisión"))
		r2 = bandeja_servicio.cambiar_estado_dte(dte, "Recibido")
		self.assertEqual((r2["estado_anterior"], r2["estado"]), ("En revisión", "Recibido"))
		bandeja_servicio.cambiar_estado_dte(dte, "En revisión")

		frappe.set_user(self.manager_a)
		bandeja_servicio.cambiar_estado_dte(dte, "Descartado", motivo="Duplicado de papel")
		bandeja_servicio.cambiar_estado_dte(dte, "Recibido", motivo="Confirmado válido")

		recargado = frappe.get_doc(DOCTYPE_DTE, dte)
		self.assertEqual(recargado.estado, "Recibido")
		self.assertEqual(len(recargado.bitacora), 5)
		resumen = [
			(f.accion, f.estado_anterior, f.estado_nuevo, f.motivo or "", f.usuario)
			for f in recargado.bitacora
		]
		self.assertEqual(
			resumen,
			[
				("Cambio de estado", "Recibido", "En revisión", "", self.user_a),
				("Cambio de estado", "En revisión", "Recibido", "", self.user_a),
				("Cambio de estado", "Recibido", "En revisión", "", self.user_a),
				("Descarte", "En revisión", "Descartado", "Duplicado de papel", self.manager_a),
				("Restauración", "Descartado", "Recibido", "Confirmado válido", self.manager_a),
			],
		)
		for fila in recargado.bitacora:
			self.assertIsNotNone(fila.fecha)

	# 1b. Rechazo de estados futuros Aprobado y Contabilizado
	def test_transiciones_a_aprobado_y_contabilizado_se_rechazan(self):
		"""Mutación que detecta: habilitar transiciones hacia Aprobado o Contabilizado en KF-27.1."""
		dte = self._ingestar(1, "2025-03-10", gravada="100.00")
		frappe.set_user(self.manager_a)
		for destino in ("Aprobado", "Contabilizado"):
			with self.subTest(destino=destino):
				with self.assertRaises(frappe.ValidationError) as cm:
					bandeja_servicio.cambiar_estado_dte(dte, destino)
				self.assertIn("Recibido", str(cm.exception))
				self.assertIn(destino, str(cm.exception))
		recargado = frappe.get_doc(DOCTYPE_DTE, dte)
		self.assertEqual(recargado.estado, "Recibido")
		self.assertEqual(len(recargado.bitacora), 0)

	# 2. Accounts User no descarta ni restaura; System Manager y Accounts Manager sí
	def test_accounts_user_no_descarta_ni_restaura_y_aislamiento_entre_empresas(self):
		"""Mutación que detecta: permitir a Accounts User descartar/restaurar o no verificar _tiene_acceso."""
		dte = self._ingestar(2, "2025-03-11", gravada="80.00")

		frappe.set_user(self.user_a)
		with self.assertRaises(frappe.PermissionError):
			bandeja_servicio.cambiar_estado_dte(dte, "Descartado", motivo="Sin permiso")
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte, "estado"), "Recibido")

		# System Manager puede descartar
		frappe.set_user(self.sys_a)
		bandeja_servicio.cambiar_estado_dte(dte, "Descartado", motivo="Descarte por soporte")
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte, "estado"), "Descartado")

		# Accounts User no puede restaurar
		frappe.set_user(self.user_a)
		with self.assertRaises(frappe.PermissionError):
			bandeja_servicio.cambiar_estado_dte(dte, "Recibido", motivo="Intento sin permiso")
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte, "estado"), "Descartado")

		# Usuario de otra empresa no puede actuar sobre el DTE ni ver destinos
		frappe.set_user(self.manager_b)
		with self.assertRaises(frappe.PermissionError):
			bandeja_servicio.cambiar_estado_dte(dte, "Recibido", motivo="Empresa ajena")
		with self.assertRaises(frappe.PermissionError):
			bandeja_servicio.periodos_destino_dte(dte)

	# 3. Período Declarado o Cerrado bloquea transiciones y traslados
	def test_periodo_declarado_y_cerrado_bloquean_transiciones_y_traslados(self):
		"""Mutación que detecta: omitir la comprobación de estado del período del DTE."""
		dte = self._ingestar(3, "2025-03-12", gravada="100.00")
		marzo = f"{self.abbr_a}-2025-03"
		abril = periodo_servicio.periodo_de(self.empresa_a, 2025, 4)["name"]

		# Declarado bloquea
		forzar_estado_periodo(marzo, "Declarado")

		frappe.set_user(self.manager_a)
		with self.assertRaises(frappe.ValidationError) as cm_decl:
			bandeja_servicio.cambiar_estado_dte(dte, "En revisión")
		self.assertIn("Marzo 2025", str(cm_decl.exception))
		self.assertIn("Declarado", str(cm_decl.exception))

		with self.assertRaises(frappe.ValidationError) as cm_mov_decl:
			bandeja_servicio.mover_dte_de_periodo(dte, abril, "Intento en declarado")
		self.assertIn("Declarado", str(cm_mov_decl.exception))
		self.assertEqual(bandeja_servicio.periodos_destino_dte(dte), [])

		# Cerrado bloquea
		frappe.set_user("Administrator")
		forzar_estado_periodo(marzo, "Cerrado")

		frappe.set_user(self.manager_a)
		with self.assertRaises(frappe.ValidationError) as cm_cerr:
			bandeja_servicio.cambiar_estado_dte(dte, "Descartado", motivo="Intento en cerrado")
		self.assertIn("Marzo 2025", str(cm_cerr.exception))
		self.assertIn("Cerrado", str(cm_cerr.exception))

		with self.assertRaises(frappe.ValidationError) as cm_mov_cerr:
			bandeja_servicio.mover_dte_de_periodo(dte, abril, "Intento en cerrado")
		self.assertIn("Cerrado", str(cm_mov_cerr.exception))
		self.assertEqual(bandeja_servicio.periodos_destino_dte(dte), [])
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte, "periodo"), marzo)

	# 3b. En cambiar_estado_dte, rol y transición se validan antes del estado del período
	def test_cambiar_estado_valida_rol_y_transicion_antes_del_estado_del_periodo(self):
		"""Mutación que detecta: comprobar validar_periodo_editable antes de validar_transicion_dte."""
		dte = self._ingestar(31, "2025-03-13", gravada="100.00")
		marzo = f"{self.abbr_a}-2025-03"
		self._cerrar_periodo(marzo)

		frappe.set_user(self.user_a)
		with self.assertRaises(frappe.PermissionError):
			bandeja_servicio.cambiar_estado_dte(dte, "Descartado", motivo="Sin permiso")

		frappe.set_user(self.manager_a)
		with self.assertRaises(frappe.ValidationError) as cm:
			bandeja_servicio.cambiar_estado_dte(dte, "Aprobado")
		self.assertIn("Aprobado", str(cm.exception))
		self.assertNotIn("Cerrado", str(cm.exception))

	# 3c. Si el período del DTE cambia entre la lectura previa y el bloqueo, se rechaza
	def test_rechaza_si_periodo_del_dte_cambio_antes_del_bloqueo(self):
		"""Mutación que detecta: no comprobar coherencia de doc.periodo tras adquirir FOR UPDATE."""
		dte = self._ingestar(32, "2025-03-14", gravada="100.00")
		abril = periodo_servicio.periodo_de(self.empresa_a, 2025, 4)["name"]
		cabecera_obsoleta = frappe._dict(company=self.empresa_a, periodo=abril)

		with patch.object(bandeja_servicio, "_leer_cabecera_dte_autorizado", return_value=cabecera_obsoleta):
			with self.assertRaisesRegex(
				frappe.ValidationError,
				r"El DTE cambió mientras se procesaba\. Intente de nuevo\.",
			):
				bandeja_servicio.cambiar_estado_dte(dte, "En revisión")

			with self.assertRaisesRegex(
				frappe.ValidationError,
				r"El DTE cambió mientras se procesaba\. Intente de nuevo\.",
			):
				bandeja_servicio.mover_dte_de_periodo(dte, abril, "Motivo")

	# 4a. periodos_destino_dte filtra por empresa, estado y plazo
	def test_periodos_destino_dte_filtra_por_empresa_estado_y_plazo(self):
		"""Mutación que detecta: incluir períodos cerrados, de otra empresa o fuera del plazo [0, +3]."""
		dte = self._ingestar(4, "2025-11-15", gravada="120.00")
		periodo_servicio.periodo_de(self.empresa_a, 2025, 10)  # -1
		dic = periodo_servicio.periodo_de(self.empresa_a, 2025, 12)["name"]
		ene = periodo_servicio.periodo_de(self.empresa_a, 2026, 1)["name"]
		feb = periodo_servicio.periodo_de(self.empresa_a, 2026, 2)["name"]
		periodo_servicio.periodo_de(self.empresa_a, 2026, 3)  # +4
		periodo_servicio.periodo_de(self.empresa_b, 2025, 12)
		self._cerrar_periodo(ene)

		frappe.set_user(self.user_a)
		destinos = bandeja_servicio.periodos_destino_dte(dte)
		self.assertEqual([p["name"] for p in destinos], [dic, feb])
		self.assertTrue(all(p["fuera_de_periodo"] == 1 for p in destinos))

	# 4b. Traslado válido recalcula fuera_de_periodo y registra bitácora
	def test_traslado_valido_recalcula_fuera_de_periodo_y_registra_bitacora(self):
		"""Mutación que detecta: no actualizar periodo/fuera_de_periodo o no registrar bitácora."""
		dte = self._ingestar(4, "2025-11-15", gravada="120.00")
		nov = f"{self.abbr_a}-2025-11"
		feb = periodo_servicio.periodo_de(self.empresa_a, 2026, 2)["name"]

		frappe.set_user(self.user_a)
		res = bandeja_servicio.mover_dte_de_periodo(dte, feb, "Crédito aplicado en febrero")
		self.assertEqual(res["periodo_anterior"], nov)
		self.assertEqual(res["periodo"], feb)
		self.assertEqual(res["fuera_de_periodo"], 1)

		doc = frappe.get_doc(DOCTYPE_DTE, dte)
		self.assertEqual(doc.periodo, feb)
		self.assertEqual(doc.fuera_de_periodo, 1)
		self.assertEqual(len(doc.bitacora), 1)
		self.assertEqual(
			(
				doc.bitacora[0].accion,
				doc.bitacora[0].periodo_anterior,
				doc.bitacora[0].periodo_nuevo,
				doc.bitacora[0].motivo,
			),
			("Cambio de período", nov, feb, "Crédito aplicado en febrero"),
		)

		res_vuelta = bandeja_servicio.mover_dte_de_periodo(dte, nov, "Corrección al mes de emisión")
		self.assertEqual(res_vuelta["fuera_de_periodo"], 0)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte, "fuera_de_periodo"), 0)

	# 4c. Traslado rechaza destino cerrado
	def test_traslado_rechaza_destino_cerrado(self):
		"""Mutación que detecta: permitir trasladar un DTE hacia un período cerrado."""
		dte = self._ingestar(4, "2025-11-15", gravada="120.00")
		nov = f"{self.abbr_a}-2025-11"
		ene = periodo_servicio.periodo_de(self.empresa_a, 2026, 1)["name"]
		self._cerrar_periodo(ene)

		frappe.set_user(self.user_a)
		with self.assertRaises(frappe.ValidationError):
			bandeja_servicio.mover_dte_de_periodo(dte, ene, "Intento a cerrado")
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte, "periodo"), nov)

	# 4d. Traslado rechaza destino de otra empresa
	def test_traslado_rechaza_destino_de_otra_empresa(self):
		"""Mutación que detecta: no comprobar que el período destino pertenezca a la empresa del DTE."""
		dte = self._ingestar(4, "2025-11-15", gravada="120.00")
		nov = f"{self.abbr_a}-2025-11"
		dic_b = periodo_servicio.periodo_de(self.empresa_b, 2025, 12)["name"]

		frappe.set_user(self.user_a)
		with self.assertRaises(frappe.ValidationError):
			bandeja_servicio.mover_dte_de_periodo(dte, dic_b, "Intento a otra empresa")
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte, "periodo"), nov)

	# 4e. Traslado rechaza destino fuera de plazo (-1 y +4)
	def test_traslado_rechaza_destino_fuera_de_plazo(self):
		"""Mutación que detecta: no aplicar el plazo [0, +3] meses desde el mes de emisión."""
		dte = self._ingestar(4, "2025-11-15", gravada="120.00")
		nov = f"{self.abbr_a}-2025-11"
		oct_prev = periodo_servicio.periodo_de(self.empresa_a, 2025, 10)["name"]
		mar = periodo_servicio.periodo_de(self.empresa_a, 2026, 3)["name"]

		frappe.set_user(self.user_a)
		for destino_invalido in (oct_prev, mar):
			with self.subTest(destino=destino_invalido):
				with self.assertRaises(frappe.ValidationError):
					bandeja_servicio.mover_dte_de_periodo(dte, destino_invalido, "Fuera de plazo")
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte, "periodo"), nov)

	# 4f. Traslado rechaza destino inexistente sin crearlo
	def test_traslado_rechaza_destino_inexistente_sin_crearlo(self):
		"""Mutación que detecta: crear el período destino al trasladar."""
		dte = self._ingestar(4, "2025-11-15", gravada="120.00")
		nov = f"{self.abbr_a}-2025-11"
		inexistente = f"{self.abbr_a}-2026-01"

		frappe.set_user(self.user_a)
		with self.assertRaises(frappe.ValidationError):
			bandeja_servicio.mover_dte_de_periodo(dte, inexistente, "Destino no existe")
		self.assertFalse(frappe.db.exists(DOCTYPE_PERIODO, inexistente))
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte, "periodo"), nov)

	# 4g. DTE descartado no se puede trasladar
	def test_traslado_rechaza_dte_descartado(self):
		"""Mutación que detecta: permitir trasladar o listar destinos de un DTE descartado."""
		dte = self._ingestar(4, "2025-11-15", gravada="120.00")
		dic = periodo_servicio.periodo_de(self.empresa_a, 2025, 12)["name"]

		frappe.set_user(self.manager_a)
		bandeja_servicio.cambiar_estado_dte(dte, "Descartado", motivo="No aplica")
		with self.assertRaises(frappe.ValidationError):
			bandeja_servicio.mover_dte_de_periodo(dte, dic, "No debería moverse")
		self.assertEqual(bandeja_servicio.periodos_destino_dte(dte), [])

	# 5 y 6. doc.save() directo rechazado para estado/período/bitácora y el contenido sigue inmutable
	def test_save_directo_rechaza_cambios_de_flujo_bitacora_y_contenido(self):
		"""Mutación que detecta: olvidar protección de estado/periodo/fuera_de_periodo/bitacora o abrir _firma."""
		dte = self._ingestar(5, "2025-04-05", gravada="100.00")
		mayo = periodo_servicio.periodo_de(self.empresa_a, 2025, 5)["name"]
		bandeja_servicio.cambiar_estado_dte(dte, "En revisión")

		# Cambiar estado sin flag se rechaza
		doc = frappe.get_doc(DOCTYPE_DTE, dte)
		doc.estado = "Descartado"
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte, "estado"), "En revisión")

		# Cambiar período sin flag se rechaza
		doc = frappe.get_doc(DOCTYPE_DTE, dte)
		doc.periodo = mayo
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte, "periodo"), f"{self.abbr_a}-2025-04")

		# Cambiar fuera_de_periodo sin flag se rechaza
		doc = frappe.get_doc(DOCTYPE_DTE, dte)
		doc.fuera_de_periodo = 1
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte, "fuera_de_periodo"), 0)

		# Editar una fila de bitácora sin flag se rechaza
		doc = frappe.get_doc(DOCTYPE_DTE, dte)
		doc.bitacora[0].motivo = "Alterado"
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		self.assertEqual(frappe.get_doc(DOCTYPE_DTE, dte).bitacora[0].motivo or "", "")

		# Borrar una fila de bitácora sin flag se rechaza
		doc = frappe.get_doc(DOCTYPE_DTE, dte)
		doc.bitacora.pop()
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		self.assertEqual(len(frappe.get_doc(DOCTYPE_DTE, dte).bitacora), 1)

		# Añadir una fila de bitácora sin flag se rechaza
		doc = frappe.get_doc(DOCTYPE_DTE, dte)
		doc.append(
			"bitacora",
			{
				"fecha": now_datetime(),
				"usuario": "Administrator",
				"accion": "Cambio de estado",
				"estado_anterior": "En revisión",
				"estado_nuevo": "En revisión",
				"motivo": "Manual",
			},
		)
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		self.assertEqual(len(frappe.get_doc(DOCTYPE_DTE, dte).bitacora), 1)

		# El contenido fiscal sigue siendo inmutable incluso si se marca cambio_flujo_autorizado
		doc = frappe.get_doc(DOCTYPE_DTE, dte)
		doc.total_pagar = 1
		doc.flags.cambio_flujo_autorizado = True
		with self.assertRaises(frappe.ValidationError):
			doc.save()
		self.assertEqual(D(str(frappe.db.get_value(DOCTYPE_DTE, dte, "total_pagar"))), D("113"))

	# 7. El descartado no sale en el libro ni en los totales congelados, y sí en el checklist
	def test_descartado_excluido_de_libro_y_totales_y_contado_en_checklist(self):
		"""Mutación que detecta: incluir Descartado en libro/totales/conteos del checklist o no contar dte_por_revisar."""
		dte_recibido = self._ingestar(10, "2025-05-05", gravada="100.00")
		dte_en_revision = self._ingestar(11, "2025-05-06", gravada="50.00")
		dte_descartado = self._ingestar(12, "2025-05-07", gravada="200.00", iva="99.00")  # con advertencia
		mayo = f"{self.abbr_a}-2025-05"

		bandeja_servicio.cambiar_estado_dte(dte_en_revision, "En revisión")
		bandeja_servicio.cambiar_estado_dte(dte_descartado, "Descartado", motivo="No corresponde")

		# Consulta del libro incluye Recibido y En revisión, y excluye Descartado
		nombres_libro = [f.name for f in libro_consulta.consultar_borradores(self.empresa_a, mayo)]
		self.assertEqual(nombres_libro, [dte_recibido, dte_en_revision])

		# Vista previa excluye el descartado
		vp = libro_vista_previa.vista_previa(self.empresa_a, mayo)
		self.assertEqual([f["name"] for f in vp["filas"]], [dte_recibido, dte_en_revision])
		self.assertEqual(vp["totales"]["total_gravada"], D("150.00"))

		# Exportación Excel también excluye el descartado (usa consultar_borradores)
		nombre_xlsx, contenido_xlsx = libro_exportacion.generar_libro_compras(self.empresa_a, mayo)
		self.assertTrue(nombre_xlsx.endswith(".xlsx"))
		self.assertGreater(len(contenido_xlsx), 0)

		# Checklist: todos los conteos excluyen Descartado; dte_por_revisar = 2 (bloquea); dte_descartados = 1 (ok)
		items = {item["clave"]: item for item in periodo_servicio.checklist_periodo(mayo)}
		self.assertEqual(items["dte_compra_cargados"]["valor"], 2)
		self.assertEqual(items["dte_compra_cargados"]["estado"], "ok")
		self.assertEqual(items["dte_por_revisar"]["valor"], 2)
		self.assertEqual(items["dte_por_revisar"]["estado"], "bloquea")
		# La advertencia pertenecía solo al descartado, así que queda en 0 (ok)
		self.assertEqual(items["dte_con_advertencias"]["valor"], 0)
		self.assertEqual(items["dte_con_advertencias"]["estado"], "ok")
		self.assertEqual(items["dte_descartados"]["valor"], 1)
		self.assertEqual(items["dte_descartados"]["estado"], "ok")

		# Al cerrar el período con los no descartados contabilizados, los totales congelados excluyen el descartado
		marcar_dte_contabilizado_para_prueba(dte_recibido)
		marcar_dte_contabilizado_para_prueba(dte_en_revision)
		indicar_remanente_cero(mayo)
		periodo_servicio.cambiar_estado_periodo(mayo, "En revisión")
		periodo_servicio.cambiar_estado_periodo(mayo, "Declarado", confirmacion="Mayo 2025")
		registrar_acuse_prueba(mayo)
		periodo_servicio.cambiar_estado_periodo(mayo, "Cerrado", confirmacion="Mayo 2025")
		periodo_doc = frappe.get_doc(DOCTYPE_PERIODO, mayo)
		self.assertEqual(periodo_doc.cantidad_dte, 2)
		self.assertEqual(D(str(periodo_doc.total_gravado)), D("150"))
		self.assertEqual(D(str(periodo_doc.iva_credito)), D("19.5"))

	# 8. Parche de Borrador -> Recibido es idempotente y no toca otros estados
	def test_parche_borrador_a_recibido_es_idempotente(self):
		"""Mutación que detecta: no migrar Borrador, pisar otros estados o fallar en la segunda ejecución."""
		dte_borrador = self._ingestar(20, "2025-06-05", gravada="100.00")
		dte_revision = self._ingestar(21, "2025-06-06", gravada="50.00")
		bandeja_servicio.cambiar_estado_dte(dte_revision, "En revisión")

		# Simula un registro legado en estado Borrador sin pasar por validate
		frappe.db.sql(
			f"UPDATE `tab{DOCTYPE_DTE}` SET `estado` = 'Borrador' WHERE `name` = %(name)s",
			{"name": dte_borrador},
		)
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_borrador, "estado"), "Borrador")

		with patch.object(frappe.db, "commit"):
			v0_kf27_1_estado_recibido_dte_compra.execute()

		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_borrador, "estado"), "Recibido")
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_revision, "estado"), "En revisión")

		# Segunda ejecución: idempotente, no modifica modified
		modificado_antes = frappe.db.get_value(DOCTYPE_DTE, dte_borrador, "modified")
		with patch.object(frappe.db, "commit"):
			v0_kf27_1_estado_recibido_dte_compra.execute()
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_borrador, "estado"), "Recibido")
		self.assertEqual(frappe.db.get_value(DOCTYPE_DTE, dte_borrador, "modified"), modificado_antes)

	# 9a. descargar_dte_original devuelve bytes exactos (BOM incluido)
	def test_descargar_dte_original_devuelve_bytes_exactos_con_bom(self):
		"""Mutación que detecta: alterar los bytes/BOM, el content_type o el nombre de archivo."""
		crudo = b"\xef\xbb\xbf" + ccf_con_importes(30, "2025-07-10", gravada="100.00").encode("utf-8")
		dte = ingesta_servicio.ingestar_dte_compra(self.empresa_a, crudo)["name"]

		frappe.set_user(self.user_a)
		with patch.object(frappe.local, "response", frappe._dict()):
			api.descargar_dte_original(dte)
			self.assertEqual(frappe.response["type"], "download")
			self.assertEqual(frappe.response["content_type"], "application/json")
			self.assertEqual(frappe.response["filename"], f"{codigo(30)}.json")
			self.assertEqual(frappe.response["filecontent"], crudo)
			self.assertEqual(
				hashlib.sha256(frappe.response["filecontent"]).hexdigest(),
				frappe.db.get_value(DOCTYPE_DTE, dte, "dte_sha256"),
			)

	# 9b. descargar_dte_original rechaza usuario de otra empresa
	def test_descargar_dte_original_rechaza_otra_empresa(self):
		"""Mutación que detecta: omitir _tiene_acceso al descargar el JSON original."""
		dte = self._ingestar(30, "2025-07-10", gravada="100.00")
		frappe.set_user(self.manager_b)
		with self.assertRaises(frappe.PermissionError):
			api.descargar_dte_original(dte)

	# 9c. descargar_dte_original rechaza usuario sin permiso de lectura del DocType
	def test_descargar_dte_original_rechaza_sin_permiso_de_lectura(self):
		"""Mutación que detecta: omitir frappe.has_permission(read) al descargar el JSON original."""
		dte = self._ingestar(30, "2025-07-10", gravada="100.00")
		frappe.set_user(self.compras_a)
		with self.assertRaises(frappe.PermissionError):
			api.descargar_dte_original(dte)

	# 10. Contrato de endpoints en api.py
	def test_contrato_endpoints_api_bandeja(self):
		"""Mutación que detecta: olvidar @frappe.whitelist o permitir GET en endpoints de escritura."""
		self.assertIn(api.cambiar_estado_dte, frappe.whitelisted)
		self.assertEqual(
			frappe.allowed_http_methods_for_whitelisted_func[api.cambiar_estado_dte],
			("POST",),
		)
		self.assertIn(api.mover_dte_de_periodo, frappe.whitelisted)
		self.assertEqual(
			frappe.allowed_http_methods_for_whitelisted_func[api.mover_dte_de_periodo],
			("POST",),
		)
		self.assertIn(api.periodos_destino_dte, frappe.whitelisted)
		self.assertIn(api.descargar_dte_original, frappe.whitelisted)
