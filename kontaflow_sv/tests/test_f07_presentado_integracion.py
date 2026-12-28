"""Pruebas de integración (con MariaDB) de las versiones presentadas del F-07 (KF-14.3b).

Se ejecutan vía ``bench --site kf.localhost run-tests --module kontaflow_sv.tests.test_f07_presentado_integracion``.
Usa ``FixturesDePrueba`` con token propio y limpia únicamente lo que crea.
"""

from __future__ import annotations

import hashlib
import os
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import frappe
import frappe.client
from frappe.core.doctype.file.file import File as FileDoc
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.anexos_f07.renta import CAMPO_RENTA_TIPO_INGRESO
from kontaflow_sv.anexos_f07.resumen import (
	DOCTYPE_F07_PRESENTADO,
	LINEAS_F07,
	ORIGEN_F07_PRESENTADO,
	ORIGEN_REMANENTE_MANUAL,
	ORIGEN_REMANENTE_PERIODO_ANTERIOR,
)
from kontaflow_sv.anexos_f07.servicio import generar_anexo_f07, obtener_ultima_descarga_anexo
from kontaflow_sv.ingesta import servicio as ingesta_compra
from kontaflow_sv.kontaflow_sv.doctype.kontaflow_f07_presentado.kontaflow_f07_presentado import (
	KontaFlowF07Presentado,
)
from kontaflow_sv.kontaflow_sv.doctype.kontaflow_periodo.kontaflow_periodo import KontaFlowPeriodo
from kontaflow_sv.patches.v0_kf14_3b_f07_presentado import execute as migrar_f07_presentados
from kontaflow_sv.periodo import f07_presentado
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
)
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B, NIT_PROVEEDOR
from kontaflow_sv.tests.utilidades_periodo import pdf_minimo_valido, registrar_acuse_prueba

D = Decimal
DOCTYPE_PERIODO = "KontaFlow Periodo"
CLASIF_GASTO = (
	"1 - Gravada",
	"2 - Gasto",
	"2 - Comercio",
	"2 - Gastos de administración sin donación",
)
CAMPOS_COPIA_PERIODO: tuple[str, ...] = (
	*(f"f07_{linea}" for linea, _etiqueta in LINEAS_F07),
	"f07_regla",
	"f07_vigente",
	"f07_reabierto",
	*(f"anexo{n}_{sufijo}" for n in ("1", "2", "3", "5") for sufijo in ("archivo", "sha256", "filas")),
	"acuse_f07",
	"acuse_f07_sha256",
	"acuse_f07_subido_por",
	"acuse_f07_subido_en",
)


class TestF07PresentadoIntegracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		cls.fx.registrar_documentos_proveedor(NIT_PROVEEDOR)
		cls.empresa_a = cls.fx.empresa("F7PA", NIT_EMPRESA_A, clasificacion=CLASIF_GASTO).name
		cls.empresa_b = cls.fx.empresa("F7PB", NIT_EMPRESA_B, clasificacion=CLASIF_GASTO).name
		for empresa in (cls.empresa_a, cls.empresa_b):
			cls.fx.asegurar_anio_fiscal(2025, empresa)
			frappe.db.set_value("Company", empresa, CAMPO_RENTA_TIPO_INGRESO, "3 - Actividades Comerciales")
		cls.gerente_a = cls.fx.usuario("f7pga", cls.empresa_a, "Accounts Manager")
		cls.contador_a = cls.fx.usuario("f7pca", cls.empresa_a, "Accounts User")
		cls.sistema_a = cls.fx.usuario("f7psa", cls.empresa_a, "System Manager")
		cls.gerente_b = cls.fx.usuario("f7pgb", cls.empresa_b, "Accounts Manager")

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		cls.fx.limpiar()
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(self.fx.registrar_proveedores_de_empresas)
		self.addCleanup(frappe.set_user, "Administrator")
		self.fx.registrar_proveedores_de_empresas()
		empresas = self.fx.nombres_de_empresas()
		borrar_facturas_compra(empresas)
		borrar_dte(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	# ------------------------------------------------------------------
	# Auxiliares
	# ------------------------------------------------------------------

	def _periodo(self, anio: int, mes: int, *, empresa: str | None = None) -> str:
		return periodo_servicio.periodo_de(empresa or self.empresa_a, anio, mes)["name"]

	def _comprar(self, n: int, fecha: str, gravada: str = "100.00") -> str:
		"""Compra contabilizada: cada 100.00 gravados suman 13.00 de crédito fiscal."""
		nombre = ingesta_compra.ingestar_dte_compra(
			self.empresa_a, ccf_con_importes(n, fecha, gravada=gravada)
		)["name"]
		marcar_dte_contabilizado_para_prueba(nombre, clasificacion=CLASIF_GASTO)
		return nombre

	def _declarar(self, periodo: str) -> None:
		if frappe.db.get_value(DOCTYPE_PERIODO, periodo, "estado") == "Abierto":
			periodo_servicio.cambiar_estado_periodo(periodo, "En revisión")
		self._pasar(periodo, "Declarado")

	def _pasar(self, periodo: str, estado: str, motivo: str = "") -> dict:
		titulo = frappe.db.get_value(DOCTYPE_PERIODO, periodo, "titulo")
		return periodo_servicio.cambiar_estado_periodo(periodo, estado, motivo=motivo, confirmacion=titulo)

	def _reabrir(self, periodo: str) -> None:
		periodo_servicio.cambiar_estado_periodo(periodo, "En revisión", motivo="Corrección de prueba")

	def _presentar(
		self,
		periodo: str,
		*,
		remanente: str | None = "0.00",
		excedente: str | None = "0.00",
		titulo_pdf: str = "Acuse F-07 v1",
		**datos,
	) -> dict:
		"""Indica los saldos anteriores (salvo ``None``), declara y registra el acuse."""
		if remanente is not None or excedente is not None:
			periodo_servicio.indicar_remanente_anterior(periodo, remanente, "Inicio", excedente=excedente)
		self._declarar(periodo)
		return registrar_acuse_prueba(periodo, titulo_pdf=titulo_pdf, **datos)

	def _versiones(self, periodo: str) -> list:
		return frappe.get_all(
			DOCTYPE_F07_PRESENTADO,
			filters={"periodo": periodo},
			fields=["*"],
			order_by="version asc",
			limit_page_length=0,
		)

	def _leer_disco(self, file_url: str) -> bytes:
		return Path(frappe.get_site_path(file_url.lstrip("/"))).read_bytes()

	def _archivos_en_disco(self) -> set[str]:
		return set(os.listdir(frappe.get_site_path("private", "files")))

	def _copia_del_periodo(self, periodo: str) -> dict:
		return dict(frappe.db.get_value(DOCTYPE_PERIODO, periodo, list(CAMPOS_COPIA_PERIODO), as_dict=True))

	def _acuse_adjunto(self, periodo: str, titulo: str, nombre: str = "acuse_suelto.pdf"):
		archivo = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": nombre,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": periodo,
				"is_private": 1,
				"content": pdf_minimo_valido(titulo),
			}
		)
		return archivo.insert(ignore_permissions=True)

	def _verificar_archivos_intactos(self, version) -> None:
		"""Los archivos de ``version`` existen, son privados, siguen adjuntos y conservan su huella."""
		pares = [("acuse_f07", version.acuse_f07, version.acuse_f07_sha256)]
		pares += [
			(f"anexo{n}_archivo", version[f"anexo{n}_archivo"], version[f"anexo{n}_sha256"])
			for n in ("1", "2", "3", "5")
			if version[f"anexo{n}_filas"]
		]
		for campo, url, sha in pares:
			with self.subTest(version=version.name, campo=campo):
				self.assertEqual(hashlib.sha256(self._leer_disco(url)).hexdigest(), sha)
				self.assertEqual(
					frappe.db.get_value(
						"File",
						{
							"file_url": url,
							"attached_to_doctype": DOCTYPE_F07_PRESENTADO,
							"attached_to_name": version.name,
							"attached_to_field": campo,
						},
						"is_private",
					),
					1,
				)

	# ------------------------------------------------------------------
	# Registrar, cerrar y reabrir
	# ------------------------------------------------------------------

	def test_registrar_crea_version_1_con_anexos_y_resumen_y_cerrar_no_los_regenera(self):
		"""Mutación que detecta: no guardar anexos, resumen o copia al registrar, o volver a generarlos al cerrar."""
		marzo = self._periodo(2025, 3)
		self._comprar(1, "2025-03-05")
		res = self._presentar(
			marzo,
			remanente="4.00",
			excedente="5.00",
			numero_declaracion="  1234567890 ",
			fecha_presentacion="2025-04-10",
		)
		self.assertEqual((res["version"], res["tipo"], res["version_creada"]), (1, "Original", True))
		self.assertEqual(res["f07_vigente"], f"{marzo}-F07-1")

		(version,) = self._versiones(marzo)
		self.assertEqual(version.company, self.empresa_a)
		self.assertEqual(version.tipo, "Original")
		self.assertEqual(version.numero_declaracion, "1234567890")
		self.assertEqual(str(version.fecha_presentacion), "2025-04-10")
		self.assertEqual(version.usuario, "Administrator")
		self.assertEqual(version.regla, 2)
		self.assertEqual(D(str(version.credito_fiscal)), D("13.00"))
		self.assertEqual(D(str(version.remanente_siguiente)), D("17.00"))
		self.assertEqual(D(str(version.excedente_siguiente)), D("5.00"))
		self.assertEqual(D(str(version.remanente_siguiente_presentado)), D("17.00"))
		self.assertEqual(D(str(version.excedente_siguiente_presentado)), D("5.00"))
		self.assertEqual(version.excedente_presentado_conocido, 1)
		self.assertEqual((version.anexo3_filas, version.anexo1_filas), (1, 0))
		self.assertFalse(version.anexo1_archivo)
		self._verificar_archivos_intactos(version)

		copia = self._copia_del_periodo(marzo)
		self.assertEqual(copia["f07_vigente"], version.name)
		for linea, _etiqueta in LINEAS_F07:
			self.assertEqual(copia[f"f07_{linea}"], version[linea], linea)
		self.assertEqual(copia["anexo3_sha256"], version.anexo3_sha256)
		self.assertEqual(copia["acuse_f07_sha256"], version.acuse_f07_sha256)

		with (
			patch.object(
				periodo_servicio, "generar_anexo_f07", side_effect=AssertionError("anexo regenerado")
			),
			patch.object(periodo_servicio, "crear_version", side_effect=AssertionError("versión nueva")),
		):
			self._pasar(marzo, "Cerrado")
		cerrado = frappe.get_doc(DOCTYPE_PERIODO, marzo)
		self.assertEqual(cerrado.estado, "Cerrado")
		self.assertTrue(cerrado.libro_compras_sha256)
		self.assertEqual(self._copia_del_periodo(marzo), copia)
		self.assertEqual(self._versiones(marzo), [version])

	def test_cerrar_sin_acuse_registrado_se_rechaza_con_mensaje(self):
		"""Mutación que detecta: cerrar un período sin versión presentada, o aceptar un acuse sin versión."""
		marzo = self._periodo(2025, 3)
		periodo_servicio.indicar_remanente_anterior(marzo, "0.00", excedente="0.00")
		self._declarar(marzo)
		archivo = self._acuse_adjunto(marzo, "Acuse anterior a las versiones")
		frappe.db.set_value(
			DOCTYPE_PERIODO,
			marzo,
			{"acuse_f07": archivo.file_url, "acuse_f07_sha256": "a" * 64},
			update_modified=False,
		)
		with self.assertRaises(frappe.ValidationError) as ctx:
			self._pasar(marzo, "Cerrado")
		self.assertIn("Registre el acuse del F-07 antes de cerrar el período.", str(ctx.exception))
		self.assertFalse(api.estado_impuestos_periodo(marzo)["acuse"]["cargado"])

	def test_reabrir_y_volver_a_cerrar_sin_cambios_no_exige_otro_acuse(self):
		"""Mutación que detecta: vaciar el acuse o la versión al reabrir, o exigir otro acuse sin que nada cambiara."""
		marzo = self._periodo(2025, 3)
		self._comprar(1, "2025-03-05")
		self._presentar(marzo)
		self._pasar(marzo, "Cerrado")
		copia = self._copia_del_periodo(marzo)
		versiones = self._versiones(marzo)

		self._reabrir(marzo)
		reabierto = frappe.get_doc(DOCTYPE_PERIODO, marzo)
		self.assertFalse(reabierto.libro_compras_archivo)
		self.assertEqual(self._copia_del_periodo(marzo), {**copia, "f07_reabierto": 1})
		self.assertEqual(self._versiones(marzo), versiones)

		self._pasar(marzo, "Declarado")
		self._pasar(marzo, "Cerrado")
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, marzo, "estado"), "Cerrado")
		self.assertEqual(self._versiones(marzo), versiones)

	def test_cerrar_con_diferencias_exige_motivo_y_lo_deja_en_la_bitacora(self):
		"""Mutación que detecta: cerrar con diferencias sin motivo, comparar contra lo presentado en vez de lo calculado u omitir la bitácora."""
		marzo = self._periodo(2025, 3)
		abril = self._periodo(2025, 4)
		self._comprar(1, "2025-03-05")
		# Un importe presentado distinto del calculado no es un cambio posterior: no pide motivo por sí solo.
		self._presentar(marzo, remanente_presentado="12.99", nota="Redondeo del portal")
		self.assertEqual(api.verificar_periodo(marzo, "Cerrado")["diferencias"], [])
		self._reabrir(marzo)
		self._comprar(2, "2025-03-06")
		self._pasar(marzo, "Declarado")

		verificacion = api.verificar_periodo(marzo, "Cerrado")
		self.assertEqual(verificacion["bloqueos"], [])
		self.assertTrue(verificacion["requiere_motivo"])
		por_linea = {d["linea"]: d for d in verificacion["diferencias"]}
		self.assertEqual(
			(por_linea["credito_fiscal"]["presentado"], por_linea["credito_fiscal"]["actual"]),
			("13.00", "26.00"),
		)
		self.assertEqual(
			(por_linea["remanente_siguiente"]["presentado"], por_linea["remanente_siguiente"]["actual"]),
			("13.00", "26.00"),
		)
		self.assertIn("anexo3", por_linea)
		self.assertNotIn("anexo1", por_linea)

		with self.assertRaises(frappe.ValidationError) as ctx:
			self._pasar(marzo, "Cerrado")
		self.assertIn("Los datos del mes cambiaron desde el F-07 presentado", str(ctx.exception))
		self.assertIn("Crédito fiscal del mes: presentado 13.00, actual 26.00", str(ctx.exception))
		self.assertIn("Presente una modificatoria o explique la diferencia.", str(ctx.exception))
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, marzo, "estado"), "Declarado")

		self._pasar(marzo, "Cerrado", motivo="El CCF llegó tarde")
		cerrado = frappe.get_doc(DOCTYPE_PERIODO, marzo)
		self.assertEqual(cerrado.estado, "Cerrado")
		self.assertIn("El CCF llegó tarde", cerrado.bitacora[-1].motivo)
		self.assertIn("Crédito fiscal del mes: presentado 13.00, actual 26.00", cerrado.bitacora[-1].motivo)
		self.assertEqual(len(self._versiones(marzo)), 1)
		self.assertEqual(D(str(cerrado.f07_credito_fiscal)), D("13.00"))

		# Ya cerrado, el estado sigue mostrando la diferencia y abril usa lo presentado.
		estado = api.estado_impuestos_periodo(marzo)
		self.assertTrue(estado["cambio_desde_presentacion"])
		self.assertEqual(estado["resumen"]["credito_fiscal"], "13.00")
		self.assertIn("credito_fiscal", {d["linea"] for d in estado["diferencias"]})
		self.assertEqual(api.estado_impuestos_periodo(abril)["remanente"]["monto"], "12.99")

	# ------------------------------------------------------------------
	# Arrastre
	# ------------------------------------------------------------------

	def test_arrastre_desde_la_version_vigente_sin_mirar_el_estado_y_cruzando_el_anio(self):
		"""Mutación que detecta: exigir «Cerrado» para arrastrar, buscar el mes anterior sin cambiar de año o sumar el excedente al remanente."""
		diciembre = self._periodo(2025, 12)
		enero = self._periodo(2026, 1)
		otra_empresa = self._periodo(2026, 1, empresa=self.empresa_b)
		self._comprar(1, "2025-12-05")
		self.assertTrue(api.estado_impuestos_periodo(enero)["remanente"]["falta_indicar"])
		self._presentar(diciembre, remanente="0.00", excedente="5.00")

		def _comprobar(estado_diciembre: str) -> None:
			with self.subTest(estado=estado_diciembre):
				self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, diciembre, "estado"), estado_diciembre)
				estado = api.estado_impuestos_periodo(enero)
				self.assertEqual(estado["remanente"]["monto"], "13.00")
				self.assertEqual(estado["remanente"]["origen"], ORIGEN_F07_PRESENTADO)
				self.assertEqual(estado["excedente"]["monto"], "5.00")
				self.assertEqual(estado["excedente"]["origen"], ORIGEN_F07_PRESENTADO)
				self.assertEqual(estado["remanente"]["periodo_anterior"]["name"], diciembre)
				self.assertEqual(api.verificar_periodo(enero, "Declarado")["bloqueos"], [])

		_comprobar("Declarado")
		self._pasar(diciembre, "Cerrado")
		_comprobar("Cerrado")
		self._reabrir(diciembre)
		_comprobar("En revisión")
		self._comprar(2, "2025-12-06")
		_comprobar("En revisión")
		self.assertTrue(api.estado_impuestos_periodo(otra_empresa)["remanente"]["falta_indicar"])

	def test_importe_presentado_distinto_exige_nota_y_el_mes_siguiente_usa_el_presentado(self):
		"""Mutación que detecta: aceptar otro importe sin nota, o arrastrar lo calculado en vez de lo presentado."""
		marzo = self._periodo(2025, 3)
		abril = self._periodo(2025, 4)
		self._comprar(1, "2025-03-05")
		datos = {
			"remanente_presentado": "12.50",
			"excedente_presentado": "4.00",
			"iva_a_pagar_presentado": "0.00",
		}
		with self.assertRaises(frappe.ValidationError) as ctx:
			self._presentar(marzo, excedente="5.00", **datos)
		self.assertIn("Explique en la nota", str(ctx.exception))
		self.assertIn("presentado 12.50, calculado 13.00", str(ctx.exception))
		self.assertEqual(self._versiones(marzo), [])
		self.assertTrue(api.estado_impuestos_periodo(abril)["remanente"]["falta_indicar"])

		for invalido in ("-1", "1.001", "abc", "NaN", "Infinity", "1000000000000", True):
			with self.subTest(invalido=invalido), self.assertRaises(frappe.ValidationError):
				registrar_acuse_prueba(marzo, remanente_presentado=invalido, nota="x")
		with self.assertRaises(frappe.ValidationError):
			registrar_acuse_prueba(marzo, fecha_presentacion="2999-01-01")
		self.assertEqual(self._versiones(marzo), [])

		registrar_acuse_prueba(marzo, nota="Así quedó en el portal", **datos)
		(version,) = self._versiones(marzo)
		self.assertEqual(D(str(version.remanente_siguiente)), D("13.00"))
		self.assertEqual(D(str(version.remanente_siguiente_presentado)), D("12.50"))
		self.assertEqual(version.nota_diferencia, "Así quedó en el portal")
		estado = api.estado_impuestos_periodo(abril)
		self.assertEqual(estado["remanente"]["monto"], "12.50")
		self.assertEqual(estado["excedente"]["monto"], "4.00")
		self.assertEqual(estado["resumen"]["remanente_anterior"], "12.50")

	def test_valor_a_mano_por_encima_del_presentado_y_vuelta_atras(self):
		"""Mutación que detecta: ignorar lo indicado a mano, no pedir nota, no avisar la divergencia o no poder volver al presentado."""
		marzo = self._periodo(2025, 3)
		abril = self._periodo(2025, 4)
		self._comprar(1, "2025-03-05")
		# Un valor anotado antes de que marzo se presentara cede ante lo presentado.
		periodo_servicio.indicar_remanente_anterior(abril, "99.00", "Provisional", excedente="1.00")
		self._presentar(marzo, excedente="5.00")
		estado = api.estado_impuestos_periodo(abril)
		self.assertEqual((estado["remanente"]["monto"], estado["excedente"]["monto"]), ("13.00", "5.00"))
		self.assertIn(
			"El remanente indicado (99.00) no coincide con el F-07 presentado de Marzo 2025 (13.00).",
			estado["avisos"],
		)

		with self.assertRaises(frappe.ValidationError) as ctx:
			api.indicar_remanente_anterior(abril, "20.00")
		self.assertIn("Explique en la nota", str(ctx.exception))
		api.indicar_remanente_anterior(abril, "20.00", nota="Resolución de Hacienda")
		estado = api.estado_impuestos_periodo(abril)
		self.assertEqual(estado["remanente"]["monto"], "20.00")
		self.assertEqual(estado["remanente"]["origen"], ORIGEN_REMANENTE_MANUAL)
		self.assertEqual(estado["remanente"]["nota"], "Resolución de Hacienda")
		self.assertEqual(estado["remanente"]["monto_f07_anterior"], "13.00")
		self.assertEqual(estado["excedente"]["monto"], "5.00")
		aviso = "El remanente indicado (20.00) no coincide con el F-07 presentado de Marzo 2025 (13.00)."
		self.assertIn(aviso, estado["avisos"])
		self.assertIn(aviso, api.verificar_periodo(abril, "Declarado")["avisos"])
		api.indicar_remanente_anterior(abril, excedente="6.00", nota="Otra resolución")
		self.assertIn(
			"El excedente indicado (6.00) no coincide con el F-07 presentado de Marzo 2025 (5.00).",
			api.estado_impuestos_periodo(abril)["avisos"],
		)

		with self.assertRaises(frappe.ValidationError):
			api.indicar_remanente_anterior(abril, "1.00", nota="x", usar_f07_anterior=1)
		self.assertEqual(api.estado_impuestos_periodo(abril)["remanente"]["monto"], "20.00")
		with self.assertRaises(frappe.ValidationError):
			api.indicar_remanente_anterior(marzo, usar_f07_anterior=1)

		res = api.indicar_remanente_anterior(abril, usar_f07_anterior="1")
		self.assertEqual((res["remanente_anterior"], res["excedente_anterior"]), ("13.00", "5.00"))
		estado = api.estado_impuestos_periodo(abril)
		self.assertEqual(estado["remanente"]["origen"], ORIGEN_F07_PRESENTADO)
		self.assertEqual(estado["excedente"]["origen"], ORIGEN_F07_PRESENTADO)
		self.assertEqual(estado["avisos"], [])
		self.assertIn(
			"Remanente del F-07 presentado de Marzo 2025: 13.00",
			frappe.get_doc(DOCTYPE_PERIODO, abril).bitacora[-1].motivo,
		)

	def test_presentar_exige_saldos_anteriores_conocidos(self):
		"""Mutación que detecta: registrar con el excedente anterior desconocido y guardarlo como 0.00."""
		marzo = self._periodo(2025, 3)
		periodo_servicio.indicar_remanente_anterior(marzo, "0.00", excedente="0.00")
		self._declarar(marzo)
		frappe.db.set_value(DOCTYPE_PERIODO, marzo, "excedente_anterior_origen", "", update_modified=False)
		with self.assertRaises(frappe.ValidationError) as ctx:
			registrar_acuse_prueba(marzo)
		self.assertIn("Falta indicar el remanente o el excedente del mes anterior", str(ctx.exception))
		self.assertEqual(self._versiones(marzo), [])

	# ------------------------------------------------------------------
	# Modificatoria y corrección del acuse
	# ------------------------------------------------------------------

	def test_modificatoria_crea_version_2_y_conserva_la_1_intacta_con_sus_archivos(self):
		"""Mutación que detecta: sobrescribir la versión 1, registrar otra sin motivo, borrar sus archivos o seguir arrastrando la primera."""
		marzo = self._periodo(2025, 3)
		abril = self._periodo(2025, 4)
		self._comprar(1, "2025-03-05")
		self._presentar(marzo)
		self._pasar(marzo, "Cerrado")
		(v1,) = self._versiones(marzo)
		csv_v1 = self._leer_disco(v1.anexo3_archivo)

		self._reabrir(marzo)
		self._comprar(2, "2025-03-06")
		self._pasar(marzo, "Declarado")
		# Preparar la modificatoria no cambia todavía lo que hereda abril.
		self.assertEqual(api.estado_impuestos_periodo(abril)["remanente"]["monto"], "13.00")
		with self.assertRaises(frappe.ValidationError) as ctx:
			registrar_acuse_prueba(marzo, titulo_pdf="Acuse F-07 v2")
		self.assertIn("ya tiene un F-07 presentado (versión 1)", str(ctx.exception))
		self.assertEqual(self._versiones(marzo), [v1])

		res = registrar_acuse_prueba(marzo, titulo_pdf="Acuse F-07 v2", motivo="Faltaba un CCF")
		self.assertEqual((res["version"], res["tipo"]), (2, "Modificatoria"))
		v1_despues, v2 = self._versiones(marzo)
		self.assertEqual(v1_despues, v1)
		self.assertEqual(v2.motivo, "Faltaba un CCF")
		self.assertEqual(D(str(v2.credito_fiscal)), D("26.00"))
		self.assertNotEqual(v2.anexo3_archivo, v1.anexo3_archivo)
		self._verificar_archivos_intactos(v1)
		self._verificar_archivos_intactos(v2)

		self._pasar(marzo, "Cerrado")
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, marzo, "f07_vigente"), v2.name)
		self.assertEqual(api.estado_impuestos_periodo(abril)["remanente"]["monto"], "26.00")
		estado = api.estado_impuestos_periodo(marzo)
		self.assertEqual([v["version"] for v in estado["versiones"]], [2, 1])
		self.assertEqual(estado["f07_vigente"]["name"], v2.name)
		self.assertEqual(estado["versiones"][1]["calculado"]["credito_fiscal"], "13.00")
		self.assertFalse(estado["cambio_desde_presentacion"])
		self.assertEqual(generar_anexo_f07(self.empresa_a, marzo, "3", "csv", version=1)[1], csv_v1)
		self.assertEqual(
			generar_anexo_f07(self.empresa_a, marzo, "3", "csv")[1], self._leer_disco(v2.anexo3_archivo)
		)

	def test_corregir_un_acuse_equivocado_reemplaza_el_archivo_sin_crear_version(self):
		"""Mutación que detecta: crear versión por corregir el archivo, perder el acuse anterior o reemplazar en silencio otro importe presentado."""
		marzo = self._periodo(2025, 3)
		self._comprar(1, "2025-03-05")
		self._presentar(marzo, titulo_pdf="Acuse equivocado", numero_declaracion="111")
		(antes,) = self._versiones(marzo)

		# El mismo PDF con los mismos datos no deja rastro.
		entradas = len(frappe.get_doc(DOCTYPE_PERIODO, marzo).bitacora)
		res = registrar_acuse_prueba(marzo, titulo_pdf="Acuse equivocado")
		self.assertFalse(res["version_creada"])
		self.assertEqual(len(frappe.get_doc(DOCTYPE_PERIODO, marzo).bitacora), entradas)

		res = registrar_acuse_prueba(marzo, nombre_archivo="acuse_bueno.pdf", titulo_pdf="Acuse correcto")
		self.assertEqual((res["version"], res["version_creada"]), (1, False))
		(despues,) = self._versiones(marzo)
		self.assertNotEqual(despues.acuse_f07_sha256, antes.acuse_f07_sha256)
		self.assertEqual(despues.numero_declaracion, "111")
		cambiados = {campo for campo in antes if antes[campo] != despues[campo]}
		self.assertLessEqual(
			cambiados, {"acuse_f07", "acuse_f07_nombre", "acuse_f07_sha256", "modified", "modified_by"}
		)
		self._verificar_archivos_intactos(despues)
		self.assertEqual(
			hashlib.sha256(self._leer_disco(antes.acuse_f07)).hexdigest(), antes.acuse_f07_sha256
		)
		periodo = frappe.get_doc(DOCTYPE_PERIODO, marzo)
		self.assertEqual(periodo.acuse_f07_sha256, despues.acuse_f07_sha256)
		self.assertIn(
			f"Acuse del F-07 anterior: {antes.acuse_f07_nombre} (SHA-256 {antes.acuse_f07_sha256[:12]})",
			periodo.bitacora[-1].motivo,
		)

		# Otro importe presentado ya no es corregir el archivo: exige motivo y crea la versión 2.
		with self.assertRaises(frappe.ValidationError):
			registrar_acuse_prueba(marzo, titulo_pdf="Acuse 3", remanente_presentado="12.00", nota="Portal")
		self.assertEqual(self._versiones(marzo), [despues])
		res = registrar_acuse_prueba(
			marzo, titulo_pdf="Acuse 3", remanente_presentado="12.00", nota="Portal", motivo="Otro remanente"
		)
		self.assertEqual((res["version"], res["tipo"]), (2, "Modificatoria"))
		self.assertEqual(self._versiones(marzo)[0], despues)

		# Tras reabrir, aunque nada cambie, un acuse nuevo es otra declaración.
		self._reabrir(marzo)
		self._pasar(marzo, "Declarado")
		with self.assertRaises(frappe.ValidationError) as ctx:
			registrar_acuse_prueba(marzo, titulo_pdf="Acuse 4")
		self.assertIn("Indique el motivo de la modificatoria", str(ctx.exception))

	def test_aviso_en_el_mes_siguiente_ya_presentado_y_sus_importes_no_cambian(self):
		"""Mutación que detecta: recalcular el mes siguiente ya presentado o no avisar que cambió el F-07 anterior."""
		marzo = self._periodo(2025, 3)
		abril = self._periodo(2025, 4)
		self._comprar(1, "2025-03-05")
		self._presentar(marzo)
		self._presentar(abril, remanente=None, excedente=None, titulo_pdf="Acuse abril")
		copia_abril = self._copia_del_periodo(abril)
		versiones_abril = self._versiones(abril)
		self.assertEqual(api.estado_impuestos_periodo(abril)["avisos"], [])

		self._reabrir(marzo)
		self._comprar(2, "2025-03-06")
		self._pasar(marzo, "Declarado")
		self.assertEqual(api.estado_impuestos_periodo(abril)["avisos"], [])
		registrar_acuse_prueba(marzo, titulo_pdf="Acuse marzo 2", motivo="Faltaba un CCF")

		aviso = (
			"El F-07 de Marzo 2025 se modificó después de presentar este: "
			"revise si corresponde otra modificatoria."
		)
		estado = api.estado_impuestos_periodo(abril)
		self.assertIn(aviso, estado["avisos"])
		self.assertIn(aviso, api.verificar_periodo(abril, "Cerrado")["avisos"])
		self.assertTrue(estado["cambio_desde_presentacion"])
		self.assertEqual(self._copia_del_periodo(abril), copia_abril)
		self.assertEqual(self._versiones(abril), versiones_abril)

		self._pasar(abril, "Cerrado", motivo="Se modificará después")
		self.assertIn(aviso, api.estado_impuestos_periodo(abril)["avisos"])
		self.assertEqual(self._copia_del_periodo(abril), copia_abril)
		self.assertEqual(api.estado_impuestos_periodo(abril)["resumen"]["remanente_anterior"], "13.00")

	# ------------------------------------------------------------------
	# Atomicidad
	# ------------------------------------------------------------------

	def test_error_a_mitad_del_registro_no_deja_version_archivos_ni_campos(self):
		"""Mutación que detecta: registrar fuera del savepoint, no limpiar los CSV del disco o borrar un archivo que ya usaba otra versión."""
		# Mes que no usa otra prueba: Frappe borra del disco al confirmar, y aquí se compara la carpeta entera.
		septiembre = self._periodo(2025, 9)
		self._comprar(1, "2025-09-05")
		periodo_servicio.indicar_remanente_anterior(septiembre, "0.00", excedente="0.00")
		self._declarar(septiembre)

		insert_file = FileDoc.insert
		insert_version = KontaFlowF07Presentado.insert

		def file_falla_despues_de_escribir(archivo, *args, **kwargs):
			resultado = insert_file(archivo, *args, **kwargs)
			if archivo.attached_to_field == "anexo3_archivo":
				raise RuntimeError("Fallo simulado")
			return resultado

		def version_falla(version, *args, **kwargs):
			insert_version(version, *args, **kwargs)
			raise RuntimeError("Fallo simulado")

		def periodo_falla(periodo, *args, **kwargs):
			raise RuntimeError("Fallo simulado")

		puntos = {
			"anexo en disco": (FileDoc, "insert", file_falla_despues_de_escribir),
			"versión insertada": (KontaFlowF07Presentado, "insert", version_falla),
			"copia al período": (f07_presentado, "copiar_version_al_periodo", periodo_falla),
			"guardado del período": (KontaFlowPeriodo, "save", periodo_falla),
		}

		def _comprobar_fallos(titulo: str, **datos) -> None:
			archivo = self._acuse_adjunto(septiembre, titulo)
			antes = (
				self._versiones(septiembre),
				self._copia_del_periodo(septiembre),
				set(frappe.get_all("File", pluck="name", limit_page_length=0)),
				self._archivos_en_disco(),
				len(frappe.get_doc(DOCTYPE_PERIODO, septiembre).bitacora),
			)
			for punto, (objeto, atributo, reemplazo) in puntos.items():
				with self.subTest(punto=punto, titulo=titulo):
					with (
						patch.object(objeto, atributo, reemplazo),
						self.assertRaisesRegex(RuntimeError, "Fallo simulado"),
					):
						periodo_servicio.registrar_acuse_f07(septiembre, archivo.file_url, **datos)
					despues = (
						self._versiones(septiembre),
						self._copia_del_periodo(septiembre),
						set(frappe.get_all("File", pluck="name", limit_page_length=0)),
						self._archivos_en_disco(),
						len(frappe.get_doc(DOCTYPE_PERIODO, septiembre).bitacora),
					)
					self.assertEqual(despues, antes)

		_comprobar_fallos("Acuse v1")
		registrar_acuse_prueba(septiembre, titulo_pdf="Acuse v1")
		(v1,) = self._versiones(septiembre)

		# La modificatoria sin cambios en compras reutiliza el mismo archivo físico del anexo 3 de la versión 1.
		self._reabrir(septiembre)
		self._pasar(septiembre, "Declarado")
		_comprobar_fallos("Acuse v2", motivo="Otra declaración")
		self._verificar_archivos_intactos(v1)

		registrar_acuse_prueba(septiembre, titulo_pdf="Acuse v2", motivo="Otra declaración")
		self.assertEqual(len(self._versiones(septiembre)), 2)

	def test_fallo_al_cerrar_no_toca_la_version_ni_sus_archivos(self):
		"""Mutación que detecta: que la limpieza de huérfanos del cierre borre archivos presentados."""
		marzo = self._periodo(2025, 3)
		self._comprar(1, "2025-03-05")
		self._presentar(marzo)
		(version,) = self._versiones(marzo)
		disco = self._archivos_en_disco()
		with (
			patch.object(KontaFlowPeriodo, "save", side_effect=RuntimeError("Fallo simulado")),
			self.assertRaisesRegex(RuntimeError, "Fallo simulado"),
		):
			self._pasar(marzo, "Cerrado")
		self.assertEqual(self._archivos_en_disco(), disco)
		self.assertEqual(self._versiones(marzo), [version])
		# Aunque no quedara ningún «File», un archivo presentado no es un huérfano.
		ruta = frappe.get_site_path(version.anexo3_archivo.lstrip("/"))
		with patch.object(frappe.db, "exists", return_value=None):
			periodo_servicio._eliminar_archivo_huerfano(ruta, version.anexo3_archivo, marzo)
		self._verificar_archivos_intactos(version)

	def test_indice_unico_impide_dos_versiones_iguales_del_mismo_periodo(self):
		"""Mutación que detecta: quitar el índice único período + versión y confiar solo en el nombre."""
		marzo = self._periodo(2025, 3)
		self._presentar(marzo)
		(version,) = self._versiones(marzo)
		repetida = frappe.get_doc({**version, "doctype": DOCTYPE_F07_PRESENTADO, "name": None})
		repetida.flags.registro_autorizado = True
		frappe.db.savepoint("kf_prueba_unico")
		with self.assertRaises(frappe.UniqueValidationError):
			repetida.insert(ignore_permissions=True, set_name=f"{version.name}-otro")
		frappe.db.rollback(save_point="kf_prueba_unico")
		self.assertEqual(self._versiones(marzo), [version])

	# ------------------------------------------------------------------
	# Protección y permisos
	# ------------------------------------------------------------------

	def test_nadie_modifica_una_version_por_formulario_rest_ni_renombrado(self):
		"""Mutación que detecta: dar permiso de escritura, quitar la validación de la versión o permitir renombrarla o crearla a mano."""
		marzo = self._periodo(2025, 3)
		self._presentar(marzo)
		(version,) = self._versiones(marzo)
		nombre = version.name

		def _editar_y_guardar():
			doc = frappe.get_doc(DOCTYPE_F07_PRESENTADO, nombre)
			doc.remanente_siguiente_presentado = 999
			doc.save()

		def _guardar_por_rest():
			datos = frappe.get_doc(DOCTYPE_F07_PRESENTADO, nombre).as_dict()
			datos["motivo"] = "alterado"
			datos["flags"] = {"correccion_acuse_autorizada": True, "ignore_permissions": True}
			frappe.client.save(frappe.as_json(datos))

		def _crear_por_rest():
			frappe.client.insert(
				{
					"doctype": DOCTYPE_F07_PRESENTADO,
					"periodo": marzo,
					"company": self.empresa_a,
					"version": 9,
					"tipo": "Original",
					"flags": {"registro_autorizado": True},
				}
			)

		intentos = {
			"formulario": _editar_y_guardar,
			"set_value": lambda: frappe.client.set_value(
				DOCTYPE_F07_PRESENTADO, nombre, "remanente_siguiente_presentado", 999
			),
			"set_value del acuse": lambda: frappe.client.set_value(
				DOCTYPE_F07_PRESENTADO, nombre, "numero_declaracion", "999"
			),
			"save": _guardar_por_rest,
			"insert": _crear_por_rest,
			"rename": lambda: frappe.client.rename_doc(DOCTYPE_F07_PRESENTADO, nombre, f"{nombre}-X"),
		}
		for usuario in (self.gerente_a, self.contador_a, self.sistema_a, "Administrator"):
			frappe.set_user(usuario)
			for intento, accion in intentos.items():
				with (
					self.subTest(usuario=usuario, intento=intento),
					self.assertRaises((frappe.PermissionError, frappe.ValidationError)),
				):
					accion()
		for usuario in (self.gerente_a, self.contador_a):
			frappe.set_user(usuario)
			with self.subTest(usuario=usuario, intento="delete"), self.assertRaises(frappe.PermissionError):
				frappe.client.delete(DOCTYPE_F07_PRESENTADO, nombre)
		frappe.set_user("Administrator")
		self.assertEqual(self._versiones(marzo), [version])

		# Los campos del período que copian la versión tampoco se editan a mano.
		for campo, valor in (
			("f07_vigente", None),
			("f07_reabierto", 1),
			("remanente_anterior_sobre_f07", 1),
		):
			with self.subTest(campo=campo), self.assertRaises(frappe.ValidationError):
				doc = frappe.get_doc(DOCTYPE_PERIODO, marzo)
				doc.set(campo, valor)
				doc.save()
		with self.assertRaises(frappe.ValidationError):
			frappe.delete_doc(DOCTYPE_PERIODO, marzo)

	def test_nadie_borra_ni_altera_los_archivos_de_una_version(self):
		"""Mutación que detecta: quitar la protección de File al borrar, publicar, reenlazar o adjuntar a una versión."""
		marzo = self._periodo(2025, 3)
		self._comprar(1, "2025-03-05")
		self._presentar(marzo)
		(version,) = self._versiones(marzo)
		archivos = frappe.get_all(
			"File",
			filters={"file_url": ["in", [version.acuse_f07, version.anexo3_archivo]]},
			fields=["name", "attached_to_doctype", "attached_to_field"],
			limit_page_length=0,
		)
		# Acuse y anexo 3, adjuntos cada uno al período y a la versión.
		self.assertEqual({a.attached_to_doctype for a in archivos}, {DOCTYPE_PERIODO, DOCTYPE_F07_PRESENTADO})
		disco = self._archivos_en_disco()

		def _cambiar(nombre: str, campo: str, valor) -> None:
			doc = frappe.get_doc("File", nombre)
			doc.set(campo, valor)
			doc.save()

		for usuario in (self.gerente_a, self.sistema_a, "Administrator"):
			frappe.set_user(usuario)
			for archivo in archivos:
				intentos = {
					"borrar": lambda n=archivo.name: frappe.delete_doc("File", n),
					"publicar": lambda n=archivo.name: _cambiar(n, "is_private", 0),
					"soltar": lambda n=archivo.name: _cambiar(n, "attached_to_name", None),
					"otra URL": lambda n=archivo.name: _cambiar(n, "file_url", "/private/files/otro.pdf"),
				}
				for intento, accion in intentos.items():
					with (
						self.subTest(usuario=usuario, archivo=archivo, intento=intento),
						self.assertRaises((frappe.PermissionError, frappe.ValidationError)),
					):
						accion()
		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "File",
					"file_name": "intruso.pdf",
					"attached_to_doctype": DOCTYPE_F07_PRESENTADO,
					"attached_to_name": version.name,
					"is_private": 1,
					"content": pdf_minimo_valido("intruso"),
				}
			).insert()
		# Frappe escribe el archivo antes de validar y lo quita al revertir la petición, que aquí no ocurre.
		os.remove(frappe.get_site_path("private", "files", "intruso.pdf"))
		self.assertEqual(self._archivos_en_disco(), disco)
		self._verificar_archivos_intactos(version)

	def test_system_manager_borra_la_version_vigente_y_el_periodo_vuelve_a_la_anterior(self):
		"""Mutación que detecta: dejar el período apuntando a una versión borrada, borrar archivos de otra versión o permitirlo en un mes cerrado."""
		marzo = self._periodo(2025, 3)
		self._comprar(1, "2025-03-05")
		self._presentar(marzo)
		self._reabrir(marzo)
		self._pasar(marzo, "Declarado")
		registrar_acuse_prueba(
			marzo, titulo_pdf="Acuse v2", motivo="Duplicada", remanente_presentado="9.00", nota="Error"
		)
		self._pasar(marzo, "Cerrado")
		v1, v2 = self._versiones(marzo)
		self.assertEqual(v1.anexo3_archivo, v2.anexo3_archivo)

		frappe.set_user(self.sistema_a)
		with self.assertRaises(frappe.ValidationError):
			frappe.client.delete(DOCTYPE_F07_PRESENTADO, v2.name)
		frappe.set_user("Administrator")
		self._reabrir(marzo)
		frappe.set_user(self.sistema_a)
		frappe.client.delete(DOCTYPE_F07_PRESENTADO, v2.name)
		frappe.set_user("Administrator")

		self.assertEqual(self._versiones(marzo), [v1])
		self._verificar_archivos_intactos(v1)
		periodo = frappe.get_doc(DOCTYPE_PERIODO, marzo)
		self.assertEqual(periodo.f07_vigente, v1.name)
		self.assertEqual(periodo.acuse_f07_sha256, v1.acuse_f07_sha256)
		self.assertIn("Se eliminó el F-07 presentado, versión 2", periodo.bitacora[-1].motivo)
		self.assertEqual(api.estado_impuestos_periodo(self._periodo(2025, 4))["remanente"]["monto"], "13.00")

	def test_permisos_por_empresa_empresa_de_trabajo_y_rol(self):
		"""Mutación que detecta: no filtrar las versiones por empresa o empresa de trabajo, o dejar registrar a un rol sin permiso."""
		marzo_a = self._periodo(2025, 3)
		marzo_b = self._periodo(2025, 3, empresa=self.empresa_b)
		self._presentar(marzo_a)
		self._presentar(marzo_b, titulo_pdf="Acuse B")
		version_a = self._versiones(marzo_a)[0].name
		version_b = self._versiones(marzo_b)[0].name

		def _visibles() -> set[str]:
			return set(frappe.get_list(DOCTYPE_F07_PRESENTADO, pluck="name", limit_page_length=0))

		for usuario in (self.gerente_a, self.contador_a):
			with self.subTest(usuario=usuario):
				frappe.set_user(usuario)
				self.assertEqual(_visibles() & {version_a, version_b}, {version_a})
				self.assertTrue(frappe.has_permission(DOCTYPE_F07_PRESENTADO, "read", version_a))
				self.assertFalse(frappe.has_permission(DOCTYPE_F07_PRESENTADO, "read", version_b))
				self.assertFalse(frappe.has_permission(DOCTYPE_F07_PRESENTADO, "write", version_a))
				self.assertFalse(frappe.has_permission(DOCTYPE_F07_PRESENTADO, "delete", version_a))
				with self.assertRaises(frappe.PermissionError):
					generar_anexo_f07(self.empresa_b, marzo_b, "3", "csv", version=1)
				with self.assertRaises(frappe.PermissionError):
					api.registrar_acuse_f07(marzo_b, "/private/files/x.pdf")

		frappe.set_user(self.contador_a)
		with self.assertRaises(frappe.PermissionError):
			api.registrar_acuse_f07(marzo_a, "/private/files/x.pdf")

		# Con acceso a las dos empresas, la empresa de trabajo cierra el paso a la otra.
		frappe.set_user("Administrator")
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": self.contador_a,
				"allow": "Company",
				"for_value": self.empresa_b,
			}
		).insert(ignore_permissions=True)
		frappe.set_user(self.contador_a)
		self.assertEqual(_visibles() & {version_a, version_b}, {version_a, version_b})
		api.fijar_empresa_trabajo(self.empresa_b)
		self.assertEqual(_visibles() & {version_a, version_b}, {version_b})
		self.assertFalse(frappe.has_permission(DOCTYPE_F07_PRESENTADO, "read", version_a))
		self.assertTrue(frappe.has_permission(DOCTYPE_F07_PRESENTADO, "read", version_b))
		with self.assertRaises(frappe.PermissionError):
			api.estado_impuestos_periodo(marzo_a)

		frappe.set_user("Administrator")
		with self.assertRaises(frappe.PermissionError):
			frappe.share.add(DOCTYPE_F07_PRESENTADO, version_a, self.gerente_b, read=1)

	# ------------------------------------------------------------------
	# Descargas
	# ------------------------------------------------------------------

	def test_descargas_entregan_lo_presentado_o_el_csv_nuevo_segun_los_datos(self):
		"""Mutación que detecta: regenerar el anexo presentado sin cambios, entregar el viejo tras cambiar los datos o no verificar su huella."""
		marzo = self._periodo(2025, 3)
		self._comprar(1, "2025-03-05")
		self._presentar(marzo)
		(version,) = self._versiones(marzo)
		guardado = self._leer_disco(version.anexo3_archivo)
		self.assertEqual(generar_anexo_f07(self.empresa_a, marzo, "3", "csv")[1], guardado)

		self._reabrir(marzo)
		self.assertEqual(generar_anexo_f07(self.empresa_a, marzo, "3", "csv")[1], guardado)
		self._comprar(2, "2025-03-06")
		nuevo = generar_anexo_f07(self.empresa_a, marzo, "3", "csv")[1]
		self.assertNotEqual(nuevo, guardado)
		self.assertEqual(len(nuevo.splitlines()), 2)
		self.assertEqual(generar_anexo_f07(self.empresa_a, marzo, "3", "csv", version="1")[1], guardado)

		ultima = obtener_ultima_descarga_anexo(marzo, "3")
		api.exportar_anexo_f07(self.empresa_a, marzo, "3", "csv", version=1)
		self.assertEqual(frappe.response["filecontent"], guardado)
		self.assertEqual(obtener_ultima_descarga_anexo(marzo, "3"), ultima)
		api.exportar_anexo_f07(self.empresa_a, marzo, "3", "csv")
		self.assertEqual(
			obtener_ultima_descarga_anexo(marzo, "3")["sha256"], hashlib.sha256(nuevo).hexdigest()
		)

		for datos in ({"version": 2}, {"version": 0}, {"version": "abc"}, {"version": 1, "formato": "xlsx"}):
			with self.subTest(datos=datos), self.assertRaises(frappe.ValidationError):
				generar_anexo_f07(self.empresa_a, marzo, "3", **{"formato": "csv", **datos})

		ruta = Path(frappe.get_site_path(version.anexo3_archivo.lstrip("/")))
		ruta.write_bytes(guardado + b"alterado")
		try:
			with self.assertRaises(frappe.ValidationError):
				generar_anexo_f07(self.empresa_a, marzo, "3", "csv", version=1)
		finally:
			ruta.write_bytes(guardado)

	# ------------------------------------------------------------------
	# Migración
	# ------------------------------------------------------------------

	def _quitar_versiones(self, periodo: str, **campos) -> None:
		"""Deja ``periodo`` como antes de KF-14.3b: con sus campos ``f07_*`` pero sin versión guardada."""
		for version in self._versiones(periodo):
			frappe.db.delete(
				"File", {"attached_to_doctype": DOCTYPE_F07_PRESENTADO, "attached_to_name": version.name}
			)
		frappe.db.delete(DOCTYPE_F07_PRESENTADO, {"periodo": periodo})
		frappe.db.set_value(DOCTYPE_PERIODO, periodo, {"f07_vigente": None, **campos}, update_modified=False)

	def test_migracion_dos_veces_sin_duplicar_ni_inventar_datos(self):
		"""Mutación que detecta: duplicar versiones, tratar como 0.00 un excedente desconocido, tocar «modified» o versionar meses sin acuse."""
		marzo = self._periodo(2025, 3)
		abril = self._periodo(2025, 4)
		self._comprar(1, "2025-03-05")
		self._presentar(marzo)
		self._pasar(marzo, "Cerrado")
		# Cerrado con la regla anterior a KF-14.3a: no guardó su excedente.
		self._quitar_versiones(marzo, f07_regla=0)

		cerrado_sin_acuse = self._periodo(2025, 7)
		frappe.db.set_value(DOCTYPE_PERIODO, cerrado_sin_acuse, "estado", "Cerrado", update_modified=False)
		agosto = self._periodo(2025, 8)
		declarado = self._periodo(2025, 10)
		self._presentar(declarado, titulo_pdf="Acuse octubre")
		self._quitar_versiones(declarado)

		# Antes de migrar, el arrastre lee los campos «f07_*» del mes cerrado con acuse, y solo de ese.
		estado = api.estado_impuestos_periodo(abril)
		self.assertEqual(
			(estado["remanente"]["monto"], estado["remanente"]["origen"]),
			("13.00", ORIGEN_REMANENTE_PERIODO_ANTERIOR),
		)
		self.assertTrue(estado["excedente"]["falta_indicar"])
		self.assertTrue(api.estado_impuestos_periodo(agosto)["remanente"]["falta_indicar"])

		modificados = {
			p: frappe.db.get_value(DOCTYPE_PERIODO, p, "modified")
			for p in (marzo, cerrado_sin_acuse, declarado)
		}
		migrar_f07_presentados()
		(version,) = self._versiones(marzo)
		archivos = frappe.db.count("File", {"attached_to_doctype": DOCTYPE_F07_PRESENTADO})
		migrar_f07_presentados()
		self.assertEqual(self._versiones(marzo), [version])
		self.assertEqual(frappe.db.count("File", {"attached_to_doctype": DOCTYPE_F07_PRESENTADO}), archivos)
		for periodo, modificado in modificados.items():
			self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, periodo, "modified"), modificado)
		self.assertEqual(self._versiones(cerrado_sin_acuse), [])
		self.assertEqual(self._versiones(declarado), [])

		self.assertEqual((version.version, version.tipo, version.regla), (1, "Original", 0))
		self.assertEqual(version.excedente_presentado_conocido, 0)
		self.assertEqual(D(str(version.remanente_siguiente_presentado)), D("13.00"))
		self.assertEqual(frappe.db.get_value(DOCTYPE_PERIODO, marzo, "f07_vigente"), version.name)
		self._verificar_archivos_intactos(version)

		estado = api.estado_impuestos_periodo(abril)
		self.assertEqual(
			(estado["remanente"]["monto"], estado["remanente"]["origen"]), ("13.00", ORIGEN_F07_PRESENTADO)
		)
		self.assertTrue(estado["excedente"]["falta_indicar"])
		self.assertIsNone(estado["excedente"]["monto"])
		self.assertTrue(api.verificar_periodo(abril, "Declarado")["bloqueos"])
		vigente = api.estado_impuestos_periodo(marzo)["f07_vigente"]
		self.assertIsNone(vigente["excedente_siguiente_presentado"])
		self.assertIsNone(vigente["calculado"]["excedente_siguiente"])

		# El excedente indicado a mano se conserva al volver al F-07 anterior, que no lo conoce.
		api.indicar_remanente_anterior(abril, excedente="3.00", nota="Según declaración en papel")
		api.indicar_remanente_anterior(abril, usar_f07_anterior=1)
		self.assertEqual(api.estado_impuestos_periodo(abril)["excedente"]["monto"], "3.00")

		# El mes migrado se reabre, declara y cierra sin otro acuse porque nada cambió.
		self._reabrir(marzo)
		self._pasar(marzo, "Declarado")
		self._pasar(marzo, "Cerrado")
		self.assertEqual(self._versiones(marzo), [version])
