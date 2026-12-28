"""Pruebas de integración (con MariaDB) de la sala de impuestos del período (KF-14.1 parte 2a).

Se ejecutan vía ``bench --site kf.localhost run-tests --module kontaflow_sv.tests.test_anexos_f07_sala_integracion``.
Usa ``FixturesDePrueba`` con token propio y limpia únicamente lo que crea.
"""

from __future__ import annotations

import hashlib
from decimal import Decimal

import frappe
from frappe.tests import IntegrationTestCase

from kontaflow_sv import api
from kontaflow_sv.anexos_f07.renta import CAMPO_RENTA_TIPO_INGRESO
from kontaflow_sv.anexos_f07.resumen import (
	DOCTYPE_F07_PRESENTADO,
	ESTADO_ANEXO_DESCARGADO,
	ESTADO_ANEXO_VACIO,
	ESTADO_ANEXO_VALIDO,
	ORIGEN_F07_PRESENTADO,
	ORIGEN_REMANENTE_MANUAL,
	ORIGEN_REMANENTE_PERIODO_ANTERIOR,
	resumen_f07_periodo,
)
from kontaflow_sv.anexos_f07.servicio import (
	DOCTYPE_DESCARGA_ANEXO,
	MENSAJE_HUELLA_ANEXO_CONGELADO,
	generar_anexo_f07,
)
from kontaflow_sv.ingesta import servicio as ingesta_compra
from kontaflow_sv.ingesta import servicio_venta as ingesta_venta
from kontaflow_sv.ingesta.dte_venta import DOCTYPE_DTE_VENTA
from kontaflow_sv.libro_compras.consulta import MODO_DEFINITIVO
from kontaflow_sv.libro_compras.vista_previa import vista_previa as vista_previa_compras
from kontaflow_sv.libro_ventas.vista_previa import (
	vista_previa_consumidor,
	vista_previa_contribuyentes,
)
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.tests.fixtures import (
	FixturesDePrueba,
	ccf_con_importes,
	marcar_dte_contabilizado_para_prueba,
	nc_con_importes,
)
from kontaflow_sv.tests.limpieza import (
	borrar_accounting_periods,
	borrar_dte,
	borrar_dte_venta,
	borrar_facturas_compra,
	borrar_facturas_venta,
	borrar_periodos,
)
from kontaflow_sv.tests.utilidades import NIT_EMPRESA_A, NIT_EMPRESA_B, NIT_PROVEEDOR
from kontaflow_sv.tests.utilidades_periodo import pdf_minimo_valido
from kontaflow_sv.tests.utilidades_venta import (
	CLAVES_CLIENTES_PRUEBA,
	construir_ccf_venta_con_percepcion_y_retenciones,
	construir_fe_v2,
	construir_nc_venta,
)

D = Decimal
DOCTYPE_PERIODO = "KontaFlow Periodo"
CLASIF_GASTO = (
	"1 - Gravada",
	"2 - Gasto",
	"2 - Comercio",
	"2 - Gastos de administración sin donación",
)
TIPO_ING_COMERCIAL = "3 - Actividades Comerciales"
PDF_VALIDO_1 = pdf_minimo_valido("Acuse F-07 prueba 1")
PDF_VALIDO_2 = pdf_minimo_valido("Acuse F-07 prueba 2 - reemplazo")


class TestSalaImpuestosF07Integracion(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.fx = FixturesDePrueba()
		cls.addClassCleanup(cls._limpiar_todo)
		cls.fx.preparar()
		cls.fx.registrar_documentos_cliente(*CLAVES_CLIENTES_PRUEBA)
		cls.fx.registrar_documentos_proveedor(NIT_PROVEEDOR, "000000001")
		a = cls.fx.empresa("SF7A", NIT_EMPRESA_A, clasificacion=CLASIF_GASTO)
		b = cls.fx.empresa("SF7B", NIT_EMPRESA_B, clasificacion=CLASIF_GASTO)
		cls.empresa_a = a.name
		cls.empresa_b = b.name
		cls.fx.asegurar_anio_fiscal(2025, cls.empresa_a)
		cls.fx.asegurar_anio_fiscal(2025, cls.empresa_b)
		frappe.db.set_value("Company", cls.empresa_a, CAMPO_RENTA_TIPO_INGRESO, TIPO_ING_COMERCIAL)
		frappe.db.set_value("Company", cls.empresa_b, CAMPO_RENTA_TIPO_INGRESO, TIPO_ING_COMERCIAL)
		cls.gerente_a = cls.fx.usuario("sf7ga", cls.empresa_a, "Accounts Manager")
		cls.contador_a = cls.fx.usuario("sf7ca", cls.empresa_a, "Accounts User")
		cls.sistema_a = cls.fx.usuario("sf7sa", cls.empresa_a, "System Manager")
		cls.gerente_b = cls.fx.usuario("sf7gb", cls.empresa_b, "Accounts Manager")

	@classmethod
	def _limpiar_todo(cls):
		frappe.set_user("Administrator")
		cls.fx.limpiar()
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(self.fx.registrar_proveedores_de_empresas)
		self.addCleanup(self.fx.registrar_clientes_de_empresas)
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.db.set_value("Company", self.empresa_a, CAMPO_RENTA_TIPO_INGRESO, TIPO_ING_COMERCIAL)
		self.fx.registrar_proveedores_de_empresas()
		self.fx.registrar_clientes_de_empresas()
		empresas = self.fx.nombres_de_empresas()
		borrar_facturas_compra(empresas)
		borrar_facturas_venta(empresas)
		borrar_dte(empresas)
		borrar_dte_venta(empresas)
		borrar_periodos(empresas)
		borrar_accounting_periods(empresas)

	def _periodo(self, anio: int, mes: int, *, empresa: str | None = None) -> str:
		return periodo_servicio.periodo_de(empresa or self.empresa_a, anio, mes)["name"]

	def _marcar_venta_contabilizada(self, dte_name: str) -> str:
		dte = frappe.db.get_value(
			DOCTYPE_DTE_VENTA,
			dte_name,
			["company", "cliente", "fecha_emision"],
			as_dict=True,
		)
		company = dte.company
		debit_to = frappe.db.get_value(
			"Account",
			{"company": company, "root_type": "Asset", "account_type": "Receivable", "is_group": 0},
			"name",
		)
		income_account = frappe.db.get_value(
			"Account",
			{"company": company, "root_type": "Income", "is_group": 0},
			"name",
		)
		cost_center = frappe.db.get_value("Company", company, "cost_center") or frappe.db.get_value(
			"Cost Center", {"company": company, "is_group": 0}, "name"
		)
		si = frappe.get_doc(
			{
				"doctype": "Sales Invoice",
				"company": company,
				"customer": dte.cliente,
				"posting_date": dte.fecha_emision,
				"set_posting_time": 1,
				"debit_to": debit_to,
				"update_stock": 0,
				"ignore_pricing_rule": 1,
				"items": [
					{
						"item_name": "Venta de prueba",
						"uom": "Nos",
						"qty": 1,
						"rate": 10,
						"income_account": income_account,
						"cost_center": cost_center,
					}
				],
			}
		)
		si.insert(ignore_permissions=True)
		si.submit()
		frappe.db.set_value(
			DOCTYPE_DTE_VENTA,
			dte_name,
			{"estado": "Contabilizado", "factura_venta": si.name},
			update_modified=False,
		)
		return si.name

	def _ingestar_venta_contabilizada(self, texto_json: str) -> str:
		nombre = ingesta_venta.ingestar_dte_venta(self.empresa_a, texto_json)["name"]
		self._marcar_venta_contabilizada(nombre)
		return nombre

	def _ingestar_compra_contabilizada(self, texto_json: str) -> str:
		nombre = ingesta_compra.ingestar_dte_compra(self.empresa_a, texto_json)["name"]
		marcar_dte_contabilizado_para_prueba(nombre, clasificacion=CLASIF_GASTO)
		return nombre

	def _adjuntar_archivo_doc(
		self,
		periodo: str,
		file_name: str,
		content: bytes,
		*,
		is_private: int = 1,
	):
		archivo = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": file_name,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": periodo,
				"is_private": is_private,
				"content": content,
			}
		)
		archivo.insert(ignore_permissions=True)
		return archivo

	def _adjuntar_archivo_periodo(
		self,
		periodo: str,
		file_name: str,
		content: bytes,
		*,
		is_private: int = 1,
	) -> str:
		return self._adjuntar_archivo_doc(periodo, file_name, content, is_private=is_private).file_url

	def _declarar_y_cerrar(
		self,
		periodo: str,
		*,
		remanente: str | None = "0.00",
		excedente: str | None = "0.00",
	) -> None:
		titulo = frappe.db.get_value(DOCTYPE_PERIODO, periodo, "titulo")
		if remanente is not None or excedente is not None:
			api.indicar_remanente_anterior(
				periodo,
				monto=remanente,
				nota="Preparación de prueba",
				excedente=excedente,
			)
		periodo_servicio.cambiar_estado_periodo(periodo, "En revisión")
		periodo_servicio.cambiar_estado_periodo(periodo, "Declarado", confirmacion=titulo)
		url_acuse = self._adjuntar_archivo_periodo(periodo, f"acuse_{periodo}.pdf", PDF_VALIDO_1)
		api.registrar_acuse_f07(periodo, url_acuse)
		periodo_servicio.cambiar_estado_periodo(periodo, "Cerrado", confirmacion=titulo)

	def _simular_presentado_con_regla_anterior(
		self, periodo: str, *, remanente_siguiente: str, iva_a_pagar: str
	) -> None:
		"""Deja ``periodo`` y su versión como un mes cerrado con la regla anterior y ya migrado."""
		frappe.db.set_value(
			DOCTYPE_PERIODO,
			periodo,
			{
				"f07_regla": 0,
				"f07_iva_mes": D(iva_a_pagar),
				"f07_iva_a_pagar": D(iva_a_pagar),
				"f07_remanente_siguiente": D(remanente_siguiente),
				"f07_excedente_siguiente": D("0.00"),
			},
			update_modified=False,
		)
		frappe.db.set_value(
			DOCTYPE_F07_PRESENTADO,
			{"periodo": periodo},
			{
				"regla": 0,
				"iva_mes": D(iva_a_pagar),
				"iva_a_pagar": D(iva_a_pagar),
				"iva_a_pagar_presentado": D(iva_a_pagar),
				"remanente_siguiente": D(remanente_siguiente),
				"remanente_siguiente_presentado": D(remanente_siguiente),
				"excedente_siguiente_presentado": D("0.00"),
				"excedente_presentado_conocido": 0,
			},
			update_modified=False,
		)

	def test_resumen_f07_coincide_con_libros_definitivos_con_notas_de_credito(self):
		"""Mutación que detecta: desalinear el resumen del F-07 respecto a los libros definitivos o mal aplicar el signo de las 05."""
		# Ventas: FE (iva=3.25), CCF (iva=26.00, ret=2.00, perc=2.00), NC 05 (iva=-13.00)
		self._ingestar_venta_contabilizada(construir_fe_v2(1, NIT_EMPRESA_A, fecha="2025-03-04"))
		self._ingestar_venta_contabilizada(
			construir_ccf_venta_con_percepcion_y_retenciones(2, NIT_EMPRESA_A, fecha="2025-03-05")
		)
		self._ingestar_venta_contabilizada(construir_nc_venta(3, NIT_EMPRESA_A, fecha="2025-03-06"))

		# Compras: CCF (iva=26.00, perc=2.00, ret=1.00), NC 05 (iva=-6.50)
		self._ingestar_compra_contabilizada(
			ccf_con_importes(
				10,
				"2025-03-05",
				gravada="200.00",
				iva="26.00",
				**{
					"resumen.ivaPerci1": D("2.00"),
					"resumen.ivaRete1": D("1.00"),
					"resumen.totalPagar": D("227.00"),
				},
			)
		)
		self._ingestar_compra_contabilizada(
			nc_con_importes(11, NIT_EMPRESA_A, fecha="2025-03-06", gravada="50.00", iva="6.50")
		)

		marzo = self._periodo(2025, 3)
		api.indicar_remanente_anterior(marzo, "5.00", "Saldo inicial", excedente="0.00")

		vp_contrib = vista_previa_contribuyentes(self.empresa_a, marzo, MODO_DEFINITIVO)
		vp_cons = vista_previa_consumidor(self.empresa_a, marzo, MODO_DEFINITIVO)
		vp_comp = vista_previa_compras(self.empresa_a, marzo, MODO_DEFINITIVO)

		resumen = resumen_f07_periodo(marzo)
		self.assertEqual(resumen["debito_contribuyentes"], vp_contrib["totales"]["debito_fiscal"])
		self.assertEqual(resumen["debito_consumidor"], vp_cons["iva_01"])
		self.assertEqual(
			resumen["debito_total"],
			vp_contrib["totales"]["debito_fiscal"] + vp_cons["iva_01"],
		)
		self.assertEqual(resumen["credito_fiscal"], vp_comp["totales"]["iva"])
		# Paso 1: débito (26 - 13 + 3.25 = 16.25) - crédito (26 - 6.50 = 19.50) - remanente 5.00 = -8.25
		# -> impuesto determinado 0.00, remanente siguiente 8.25
		self.assertEqual(resumen["iva_mes"], D("-8.25"))
		self.assertEqual(resumen["impuesto_determinado"], D("0.00"))
		self.assertEqual(resumen["remanente_siguiente"], D("8.25"))
		# Paso 2: retención 2.00 + percepción 2.00 + excedente ant 0.00 = 4.00 -> IVA a pagar 0.00, excedente sig 4.00
		self.assertEqual(resumen["iva_retenido_a_favor"], D("2.00"))
		self.assertEqual(resumen["iva_percibido_a_favor"], D("2.00"))
		self.assertEqual(resumen["total_a_favor"], D("4.00"))
		self.assertEqual(resumen["iva_a_pagar"], D("0.00"))
		self.assertEqual(resumen["excedente_siguiente"], D("4.00"))
		# Paso 3: percibido a clientes 2.00 + retenido a proveedores 1.00 = 3.00 -> total a pagar 3.00
		self.assertEqual(resumen["iva_percibido_por_pagar"], D("2.00"))
		self.assertEqual(resumen["iva_retenido_por_pagar"], D("1.00"))
		self.assertEqual(resumen["iva_terceros"], D("3.00"))
		self.assertEqual(resumen["total_a_pagar"], D("3.00"))

	def test_remanente_manual_validaciones_permisos_y_herencia_del_f07_anterior(self):
		"""Mutación que detecta: permitir indicar remanente con rol indebido, monto negativo, en Declarado o, con un F-07 anterior presentado, sin nota."""
		marzo = self._periodo(2025, 3)
		self._ingestar_compra_contabilizada(ccf_con_importes(20, "2025-03-05", gravada="100.00", iva="13.00"))

		# Accounts User no puede indicar remanente ni excedente
		frappe.set_user(self.contador_a)
		with self.assertRaises(frappe.PermissionError) as cm_rol:
			api.indicar_remanente_anterior(marzo, "0.00")
		self.assertIn("el remanente o el excedente", str(cm_rol.exception))

		# Accounts Manager con monto negativo o fuera del rango de Currency rechazado
		frappe.set_user(self.gerente_a)
		with self.assertRaises(frappe.ValidationError):
			api.indicar_remanente_anterior(marzo, "-1.00")
		with self.assertRaises(frappe.ValidationError) as cm_max:
			api.indicar_remanente_anterior(marzo, 1e20)
		self.assertIn("excede el monto máximo permitido", str(cm_max.exception))

		# Indicar 0.00 válido y queda en bitácora nombrando ambos saldos (excedente sin indicar, no 0.00)
		res_ind = api.indicar_remanente_anterior(marzo, "0.00", "Primer mes en KontaFlow")
		self.assertEqual(res_ind["remanente_anterior"], "0.00")
		self.assertEqual(res_ind["origen"], ORIGEN_REMANENTE_MANUAL)

		doc_marzo = frappe.get_doc(DOCTYPE_PERIODO, marzo)
		motivo_ini = doc_marzo.bitacora[-1].motivo
		self.assertTrue(motivo_ini.startswith("Remanente del mes anterior indicado: 0.00"))
		self.assertIn("excedente del mes anterior: sin indicar", motivo_ini)
		self.assertIn("Primer mes en KontaFlow", motivo_ini)

		api.indicar_remanente_anterior(marzo, excedente="0.00")

		# Pasar a Declarado y verificar que indicar remanente o excedente ya no se permite
		periodo_servicio.cambiar_estado_periodo(marzo, "En revisión")
		periodo_servicio.cambiar_estado_periodo(marzo, "Declarado", confirmacion="Marzo 2025")
		with self.assertRaises(frappe.ValidationError) as cm_estado:
			api.indicar_remanente_anterior(marzo, "10.00")
		self.assertIn("el remanente o el excedente", str(cm_estado.exception))

		# Cerrar marzo (crédito 13.00, débito 0.00 -> remanente siguiente 13.00)
		url_acuse = self._adjuntar_archivo_periodo(marzo, "acuse_marzo.pdf", PDF_VALIDO_1)
		api.registrar_acuse_f07(marzo, url_acuse)
		periodo_servicio.cambiar_estado_periodo(marzo, "Cerrado", confirmacion="Marzo 2025")

		# Abril hereda 13.00 del F-07 presentado de marzo; otro valor exige nota (KF-14.3 §6)
		abril = self._periodo(2025, 4)
		estado_abril = api.estado_impuestos_periodo(abril)
		self.assertEqual(estado_abril["remanente"]["monto"], "13.00")
		self.assertEqual(estado_abril["remanente"]["origen"], ORIGEN_F07_PRESENTADO)
		self.assertTrue(estado_abril["remanente"]["puede_indicar_manual"])

		with self.assertRaises(frappe.ValidationError) as cm:
			api.indicar_remanente_anterior(abril, "5.00")
		self.assertIn("Explique en la nota", str(cm.exception))
		self.assertIn("Marzo 2025 (13.00)", str(cm.exception))
		self.assertEqual(api.estado_impuestos_periodo(abril)["remanente"]["monto"], "13.00")

	def test_descarga_csv_registra_bitacora_y_detecta_cambio_tras_nuevo_dte(self):
		"""Mutación que detecta: no registrar descarga CSV, registrar descarga Excel o dejar «Descargado» al cambiar los DTE."""
		self._ingestar_compra_contabilizada(ccf_con_importes(30, "2025-04-05", gravada="100.00", iva="13.00"))
		abril = self._periodo(2025, 4)

		estado_inicial = api.estado_impuestos_periodo(abril)
		anexo3_ini = next(a for a in estado_inicial["anexos"] if a["anexo"] == "3")
		self.assertEqual(anexo3_ini["estado"], ESTADO_ANEXO_VALIDO)
		self.assertIsNone(anexo3_ini["ultima_descarga"])

		# Descargar Excel de revisión NO registra descarga
		api.exportar_anexo_f07(self.empresa_a, abril, "3", "xlsx")
		self.assertEqual(frappe.db.count(DOCTYPE_DESCARGA_ANEXO, {"periodo": abril, "anexo": "3"}), 0)

		# Descargar CSV registra descarga y pasa a «Descargado»
		api.exportar_anexo_f07(self.empresa_a, abril, "3", "csv")
		self.assertEqual(frappe.db.count(DOCTYPE_DESCARGA_ANEXO, {"periodo": abril, "anexo": "3"}), 1)

		estado_desc = api.estado_impuestos_periodo(abril)
		anexo3_desc = next(a for a in estado_desc["anexos"] if a["anexo"] == "3")
		self.assertEqual(anexo3_desc["estado"], ESTADO_ANEXO_DESCARGADO)
		self.assertIsNotNone(anexo3_desc["ultima_descarga"])
		self.assertEqual(anexo3_desc["ultima_descarga"]["filas"], 1)

		# Un DTE nuevo contabilizado devuelve el anexo a «Válido» con la nota de cambio
		self._ingestar_compra_contabilizada(ccf_con_importes(31, "2025-04-10", gravada="50.00", iva="6.50"))
		estado_cambio = api.estado_impuestos_periodo(abril)
		anexo3_cambio = next(a for a in estado_cambio["anexos"] if a["anexo"] == "3")
		self.assertEqual(anexo3_cambio["estado"], ESTADO_ANEXO_VALIDO)
		self.assertIn("Cambió desde la última descarga", anexo3_cambio["nota"])

	def test_declarar_bloqueado_por_error_anexo_y_falta_remanente_y_aviso_pendiente_descarga(self):
		"""Mutación que detecta: permitir declarar con errores en anexos o sin remanente, u omitir el aviso de anexo sin descargar."""
		self._ingestar_venta_contabilizada(
			construir_ccf_venta_con_percepcion_y_retenciones(40, NIT_EMPRESA_A, fecha="2025-05-05")
		)
		mayo = self._periodo(2025, 5)
		periodo_servicio.cambiar_estado_periodo(mayo, "En revisión")

		# Quitar tipo de ingreso de empresa -> error en anexo 1 + falta remanente + falta excedente
		frappe.db.set_value("Company", self.empresa_a, CAMPO_RENTA_TIPO_INGRESO, "")
		verif = api.verificar_periodo(mayo, "Declarado")
		self.assertTrue(any("anexo 1 del F-07 tiene errores" in b for b in verif["bloqueos"]))
		self.assertTrue(any("remanente de crédito fiscal" in b for b in verif["bloqueos"]))
		self.assertTrue(any("excedente de retenciones y percepciones" in b for b in verif["bloqueos"]))
		with self.assertRaises(frappe.ValidationError):
			periodo_servicio.cambiar_estado_periodo(mayo, "Declarado", confirmacion="Mayo 2025")

		# Corregir tipo de ingreso e indicar remanente y excedente -> sin bloqueos, pero aviso de anexo 1 no descargado
		frappe.db.set_value("Company", self.empresa_a, CAMPO_RENTA_TIPO_INGRESO, TIPO_ING_COMERCIAL)
		api.indicar_remanente_anterior(mayo, "0.00", excedente="0.00")
		verif2 = api.verificar_periodo(mayo, "Declarado")
		self.assertEqual(verif2["bloqueos"], [])
		self.assertTrue(any("anexo 1 no se ha descargado" in a for a in verif2["avisos"]))

	def test_acuse_validaciones_registro_y_reemplazo(self):
		"""Mutación que detecta: aceptar acuse fuera de Declarado, no PDF, >10 MB, de otro período o empresa, sin rol o sin bitácora de reemplazo con nombre y huella."""
		junio = self._periodo(2025, 6)
		otro_periodo = self._periodo(2025, 7)
		periodo_otra_empresa = self._periodo(2025, 6, empresa=self.empresa_b)
		api.indicar_remanente_anterior(junio, "0.00", excedente="0.00")
		periodo_servicio.cambiar_estado_periodo(junio, "En revisión")

		# Rechazado fuera de Declarado
		url_pdf = self._adjuntar_archivo_periodo(junio, "acuse1.pdf", PDF_VALIDO_1)
		with self.assertRaises(frappe.ValidationError) as cm:
			api.registrar_acuse_f07(junio, url_pdf)
		self.assertIn("declarado", str(cm.exception).lower())

		periodo_servicio.cambiar_estado_periodo(junio, "Declarado", confirmacion="Junio 2025")

		# Rechazado sin ROLES_GESTION (Accounts User)
		frappe.set_user(self.contador_a)
		with self.assertRaises(frappe.PermissionError):
			api.registrar_acuse_f07(junio, url_pdf)
		frappe.set_user(self.gerente_a)

		# Rechazado por extensión no PDF (contenido único para no compartir URL por deduplicación)
		url_txt = self._adjuntar_archivo_periodo(junio, "acuse.txt", b"Acuse en texto plano no valido")
		with self.assertRaises(frappe.ValidationError) as cm:
			api.registrar_acuse_f07(junio, url_txt)
		self.assertIn("PDF de hasta 10 MB", str(cm.exception))

		# Rechazado por contenido que no empieza con %PDF: Frappe analiza los .pdf al insertarlos, así que
		# se sube como .txt (contenido único) y se renombra en la base a .pdf; el archivo en disco no cambia.
		archivo_falso = self._adjuntar_archivo_doc(
			junio,
			"falso.txt",
			b"NO ES PDF - contenido unico de prueba",
		)
		frappe.db.set_value("File", archivo_falso.name, "file_name", "falso.pdf", update_modified=False)
		url_falso = archivo_falso.file_url
		with self.assertRaises(frappe.ValidationError) as cm:
			api.registrar_acuse_f07(junio, url_falso)
		self.assertIn("PDF de hasta 10 MB", str(cm.exception))

		# Rechazado por tamaño > 10 MB comprobado antes de leer (file_size)
		archivo_grande = self._adjuntar_archivo_doc(
			junio,
			"grande.pdf",
			pdf_minimo_valido("Acuse grande de prueba"),
		)
		frappe.db.set_value(
			"File",
			archivo_grande.name,
			"file_size",
			periodo_servicio.MAX_BYTES_ACUSE_PDF + 1,
			update_modified=False,
		)
		with self.assertRaises(frappe.ValidationError) as cm:
			api.registrar_acuse_f07(junio, archivo_grande.file_url)
		self.assertIn("PDF de hasta 10 MB", str(cm.exception))

		# Rechazado si el File está adjunto a otro período de la misma empresa
		url_ajeno = self._adjuntar_archivo_periodo(
			otro_periodo, "ajeno.pdf", pdf_minimo_valido("Acuse otro periodo")
		)
		with self.assertRaises(frappe.ValidationError):
			api.registrar_acuse_f07(junio, url_ajeno)

		# Rechazado si el File está adjunto a un período de otra empresa
		frappe.set_user("Administrator")
		url_otra_empresa = self._adjuntar_archivo_periodo(
			periodo_otra_empresa,
			"ajeno_otra_empresa.pdf",
			pdf_minimo_valido("Acuse otra empresa"),
		)
		frappe.set_user(self.gerente_a)
		with self.assertRaises(frappe.ValidationError):
			api.registrar_acuse_f07(junio, url_otra_empresa)

		# Rechazado si el File es público (no privado)
		url_publico = self._adjuntar_archivo_periodo(
			junio, "publico.pdf", pdf_minimo_valido("Acuse publico"), is_private=0
		)
		with self.assertRaises(frappe.ValidationError):
			api.registrar_acuse_f07(junio, url_publico)

		# Aceptado en Declarado con huella y bitácora
		sha1 = hashlib.sha256(PDF_VALIDO_1).hexdigest()
		res1 = api.registrar_acuse_f07(junio, url_pdf)
		self.assertEqual(res1["sha256"], sha1)
		doc_junio = frappe.get_doc(DOCTYPE_PERIODO, junio)
		self.assertEqual(doc_junio.acuse_f07_sha256, sha1)
		self.assertIn(sha1[:12], doc_junio.bitacora[-1].motivo)

		# Reemplazo permitido mientras siga Declarado; guarda nombre y huella anterior en bitácora
		url_pdf2 = self._adjuntar_archivo_periodo(junio, "acuse2.pdf", PDF_VALIDO_2)
		sha2 = hashlib.sha256(PDF_VALIDO_2).hexdigest()
		res2 = api.registrar_acuse_f07(junio, url_pdf2)
		self.assertEqual(res2["sha256"], sha2)
		doc_junio = frappe.get_doc(DOCTYPE_PERIODO, junio)
		self.assertEqual(doc_junio.acuse_f07_sha256, sha2)
		motivo_reemplazo = doc_junio.bitacora[-1].motivo
		self.assertIn("acuse2.pdf", motivo_reemplazo)
		self.assertIn(sha2[:12], motivo_reemplazo)
		self.assertIn("acuse1.pdf", motivo_reemplazo)
		self.assertIn(sha1[:12], motivo_reemplazo)

	def test_cerrar_bloqueado_sin_acuse_congelado_descarga_y_reapertura(self):
		"""Mutación que detecta: cerrar sin acuse, regenerar en vez de servir el congelado, no validar huella o vaciar lo presentado al reabrir."""
		self._ingestar_compra_contabilizada(ccf_con_importes(50, "2025-08-05", gravada="100.00", iva="13.00"))
		agosto = self._periodo(2025, 8)
		api.indicar_remanente_anterior(agosto, "4.00", "Remanente previo manual", excedente="0.00")
		periodo_servicio.cambiar_estado_periodo(agosto, "En revisión")
		periodo_servicio.cambiar_estado_periodo(agosto, "Declarado", confirmacion="Agosto 2025")

		# Cerrar bloqueado sin acuse
		with self.assertRaises(frappe.ValidationError) as cm:
			periodo_servicio.cambiar_estado_periodo(agosto, "Cerrado", confirmacion="Agosto 2025")
		self.assertIn("acuse", str(cm.exception).lower())

		# Subir acuse y cerrar
		url_acuse = self._adjuntar_archivo_periodo(agosto, "acuse_agosto.pdf", PDF_VALIDO_1)
		api.registrar_acuse_f07(agosto, url_acuse)
		periodo_servicio.cambiar_estado_periodo(agosto, "Cerrado", confirmacion="Agosto 2025")

		cerrado = frappe.get_doc(DOCTYPE_PERIODO, agosto)
		self.assertEqual(cerrado.estado, "Cerrado")
		# Anexo 3 tiene 1 fila y archivo congelado; anexo 1 tiene 0 filas y sin archivo
		self.assertEqual(cerrado.anexo3_filas, 1)
		self.assertTrue(cerrado.anexo3_archivo)
		self.assertTrue(cerrado.anexo3_sha256)
		self.assertEqual(cerrado.anexo1_filas, 0)
		self.assertFalse(cerrado.anexo1_archivo)
		# Resumen congelado: crédito 13.00 + remanente 4.00 -> IVA mes -17.00, remanente siguiente 17.00
		self.assertEqual(D(str(cerrado.f07_credito_fiscal)), D("13.00"))
		self.assertEqual(D(str(cerrado.f07_remanente_anterior)), D("4.00"))
		self.assertEqual(D(str(cerrado.f07_iva_mes)), D("-17.00"))
		self.assertEqual(D(str(cerrado.f07_iva_a_pagar)), D("0.00"))
		self.assertEqual(D(str(cerrado.f07_remanente_siguiente)), D("17.00"))

		# Descarga CSV con período cerrado es idéntica byte a byte al archivo congelado
		archivo_cong = frappe.get_doc(
			"File",
			{
				"file_url": cerrado.anexo3_archivo,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": agosto,
			},
		)
		bytes_congelados = archivo_cong.get_content(encodings=())
		self.assertIsInstance(bytes_congelados, bytes)
		_nombre, bytes_descargados = generar_anexo_f07(self.empresa_a, agosto, "3", "csv")
		self.assertEqual(bytes_descargados, bytes_congelados)
		self.assertEqual(cerrado.f07_remanente_origen, ORIGEN_REMANENTE_MANUAL)

		# Con huella alterada, la descarga falla
		sha_original = cerrado.anexo3_sha256
		frappe.db.set_value(DOCTYPE_PERIODO, agosto, "anexo3_sha256", "0" * 64, update_modified=False)
		with self.assertRaises(frappe.ValidationError) as cm:
			generar_anexo_f07(self.empresa_a, agosto, "3", "csv")
		self.assertIn(MENSAJE_HUELLA_ANEXO_CONGELADO, str(cm.exception))
		frappe.db.set_value(DOCTYPE_PERIODO, agosto, "anexo3_sha256", sha_original, update_modified=False)

		# Checklist incluye anexos y acuse
		items = {i["clave"]: i for i in api.checklist_periodo(agosto)}
		for clave in ("anexo_f07_1", "anexo_f07_2", "anexo_f07_3", "anexo_f07_5", "acuse_f07"):
			self.assertIn(clave, items)
		self.assertEqual(items["anexo_f07_1"]["valor"], ESTADO_ANEXO_VACIO)
		self.assertEqual(items["acuse_f07"]["estado"], "ok")

		# Reabrir conserva anexos, resumen y acuse presentados (KF-14.3 §7) y el remanente manual
		sha_acuse = cerrado.acuse_f07_sha256
		periodo_servicio.cambiar_estado_periodo(agosto, "En revisión", motivo="Rectificación F-07")
		reabierto = frappe.get_doc(DOCTYPE_PERIODO, agosto)
		self.assertEqual(reabierto.estado, "En revisión")
		self.assertEqual(reabierto.anexo3_archivo, cerrado.anexo3_archivo)
		self.assertEqual(reabierto.anexo3_sha256, sha_original)
		self.assertEqual(reabierto.anexo3_filas, 1)
		self.assertEqual(D(str(reabierto.f07_credito_fiscal)), D("13.00"))
		self.assertEqual(D(str(reabierto.f07_remanente_siguiente)), D("17.00"))
		self.assertEqual(reabierto.f07_remanente_origen, ORIGEN_REMANENTE_MANUAL)
		self.assertEqual(reabierto.acuse_f07, cerrado.acuse_f07)
		self.assertEqual(reabierto.acuse_f07_sha256, sha_acuse)
		self.assertEqual(reabierto.acuse_f07_subido_por, cerrado.acuse_f07_subido_por)
		self.assertEqual(reabierto.acuse_f07_subido_en, cerrado.acuse_f07_subido_en)
		self.assertEqual(reabierto.f07_vigente, cerrado.f07_vigente)
		# Remanente indicado a mano se conserva
		self.assertEqual(D(str(reabierto.remanente_anterior)), D("4.00"))
		self.assertEqual(reabierto.remanente_anterior_origen, ORIGEN_REMANENTE_MANUAL)
		# La bitácora nombra la versión que se conserva y la huella de su acuse
		ultimo_motivo = reabierto.bitacora[-1].motivo
		self.assertIn("Se conserva el F-07 presentado, versión 1 (Original)", ultimo_motivo)
		self.assertIn(sha_acuse[:12], ultimo_motivo)

	def test_anexo_congelado_con_enie_y_tildes_identico_byte_a_byte(self):
		"""Mutación que detecta: decodificar un CSV cp1252 con «Ñ»/«ñ» y tildes mediante ``get_content()`` sin ``encodings=()`` (corrompe cp1252 como windows-1250)."""
		self._ingestar_compra_contabilizada(
			ccf_con_importes(
				60,
				"2025-09-05",
				gravada="100.00",
				iva="13.00",
				**{"emisor.nombre": "Compañía Peñaloza y Diseño de Ñuñez, S.A."},
			)
		)
		septiembre = self._periodo(2025, 9)
		_nombre_antes, bytes_antes = generar_anexo_f07(self.empresa_a, septiembre, "3", "csv")
		self.assertIn(b"\xd1", bytes_antes)  # Ñ en cp1252
		self.assertIn(b"\xf1", bytes_antes)  # ñ en cp1252
		self.assertIn(b"\xed", bytes_antes)  # í en cp1252

		self._declarar_y_cerrar(septiembre, remanente="0.00")

		_nombre_despues, bytes_despues = generar_anexo_f07(self.empresa_a, septiembre, "3", "csv")
		self.assertEqual(bytes_despues, bytes_antes)

	def test_resumen_cerrado_sale_de_campos_congelados_y_origen_remanente(self):
		"""Mutación que detecta: usar ``or`` sobre ``f07_remanente_anterior`` en 0.00, no congelar ``f07_remanente_origen`` al heredar del mes previo o recalcular en vivo un cerrado."""
		# (a) Cerrado con f07_remanente_anterior=0.00 y remanente_anterior manual=10.00 -> devuelve 0.00
		octubre = self._periodo(2025, 10)
		self._declarar_y_cerrar(octubre, remanente="0.00")
		frappe.db.set_value(
			DOCTYPE_PERIODO,
			octubre,
			{
				"remanente_anterior": D("10.00"),
				"remanente_anterior_origen": ORIGEN_REMANENTE_MANUAL,
			},
			update_modified=False,
		)
		res_oct = resumen_f07_periodo(octubre)
		est_oct = api.estado_impuestos_periodo(octubre)
		self.assertEqual(res_oct["remanente_anterior"], D("0.00"))
		self.assertEqual(est_oct["resumen"]["remanente_anterior"], "0.00")
		self.assertEqual(est_oct["remanente"]["monto"], "0.00")

		# (b) Diciembre tiene manual 4.00; luego se cierra noviembre con remanente siguiente 7.00;
		# al presentar diciembre congela 7.00 y origen «F-07 presentado» conservando manual 4.00.
		diciembre = self._periodo(2025, 12)
		api.indicar_remanente_anterior(diciembre, "4.00", "Remanente manual previo", excedente="0.00")

		dte_nov = self._ingestar_compra_contabilizada(
			ccf_con_importes(61, "2025-11-05", gravada="53.85", iva="7.00")
		)
		noviembre = self._periodo(2025, 11)
		# Octubre tiene F-07 presentado con regla 2: noviembre hereda su remanente y su excedente.
		self._declarar_y_cerrar(noviembre, remanente=None, excedente=None)
		doc_nov = frappe.get_doc(DOCTYPE_PERIODO, noviembre)
		self.assertEqual(D(str(doc_nov.f07_remanente_siguiente)), D("7.00"))

		self._declarar_y_cerrar(diciembre, remanente=None, excedente=None)
		doc_dic = frappe.get_doc(DOCTYPE_PERIODO, diciembre)
		self.assertEqual(D(str(doc_dic.f07_remanente_anterior)), D("7.00"))
		self.assertEqual(doc_dic.f07_remanente_origen, ORIGEN_F07_PRESENTADO)
		self.assertEqual(D(str(doc_dic.remanente_anterior)), D("4.00"))
		self.assertEqual(doc_dic.remanente_anterior_origen, ORIGEN_REMANENTE_MANUAL)

		res_dic = resumen_f07_periodo(diciembre)
		est_dic = api.estado_impuestos_periodo(diciembre)
		self.assertEqual(res_dic["remanente_anterior"], D("7.00"))
		self.assertEqual(res_dic["remanente_origen"], ORIGEN_F07_PRESENTADO)
		self.assertEqual(est_dic["resumen"]["remanente_anterior"], "7.00")
		self.assertEqual(est_dic["remanente"]["monto"], "7.00")
		self.assertEqual(est_dic["remanente"]["origen"], ORIGEN_F07_PRESENTADO)

		# (c) Cambiar un dato en vivo del DTE no cambia el resumen del período cerrado (sale de f07_*)
		frappe.db.set_value(
			"KontaFlow DTE Compra",
			dte_nov,
			"iva",
			D("999.00"),
			update_modified=False,
		)
		res_nov = resumen_f07_periodo(noviembre)
		est_nov = api.estado_impuestos_periodo(noviembre)
		self.assertEqual(res_nov["credito_fiscal"], D("7.00"))
		self.assertEqual(res_nov["remanente_siguiente"], D("7.00"))
		self.assertEqual(est_nov["resumen"]["credito_fiscal"], "7.00")
		self.assertEqual(est_nov["resumen"]["remanente_siguiente"], "7.00")

	def test_periodo_cerrado_legado_sin_acuse_descarga_y_resume_en_vivo(self):
		"""Mutación que detecta: devolver CSV vacío o resumen en cero para un período cerrado antes de la parte 2a (sin ``acuse_f07`` ni anexos congelados)."""
		self._ingestar_compra_contabilizada(ccf_con_importes(62, "2025-01-05", gravada="100.00", iva="13.00"))
		enero = self._periodo(2025, 1)
		frappe.db.set_value(
			DOCTYPE_PERIODO,
			enero,
			{
				"estado": "Cerrado",
				"acuse_f07": "",
				"acuse_f07_sha256": "",
				"anexo3_archivo": "",
				"anexo3_sha256": "",
				"anexo3_filas": 0,
			},
			update_modified=False,
		)

		_nombre, contenido, filas = generar_anexo_f07(self.empresa_a, enero, "3", "csv", incluir_conteo=True)
		self.assertEqual(filas, 1)
		self.assertTrue(len(contenido) > 0)

		api.exportar_anexo_f07(self.empresa_a, enero, "3", "csv")
		self.assertEqual(frappe.response["filecontent"], contenido)
		self.assertEqual(frappe.db.count(DOCTYPE_DESCARGA_ANEXO, {"periodo": enero, "anexo": "3"}), 0)

		res_enero = resumen_f07_periodo(enero)
		est_enero = api.estado_impuestos_periodo(enero)
		self.assertEqual(res_enero["credito_fiscal"], D("13.00"))
		self.assertEqual(est_enero["resumen"]["credito_fiscal"], "13.00")

	def test_proteccion_eliminacion_acuse_y_anexo_congelado_en_cerrado(self):
		"""Mutación que detecta: permitir borrar el ``File`` del acuse o de un anexo congelado en un período cerrado."""
		self._ingestar_compra_contabilizada(ccf_con_importes(63, "2025-02-05", gravada="100.00", iva="13.00"))
		febrero = self._periodo(2025, 2)
		self._declarar_y_cerrar(febrero, remanente="0.00")

		cerrado = frappe.get_doc(DOCTYPE_PERIODO, febrero)
		nombre_acuse = frappe.db.get_value(
			"File",
			{
				"file_url": cerrado.acuse_f07,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": febrero,
			},
			"name",
		)
		nombre_anexo3 = frappe.db.get_value(
			"File",
			{
				"file_url": cerrado.anexo3_archivo,
				"attached_to_doctype": DOCTYPE_PERIODO,
				"attached_to_name": febrero,
			},
			"name",
		)
		self.assertTrue(nombre_acuse)
		self.assertTrue(nombre_anexo3)

		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):
			frappe.delete_doc("File", nombre_acuse, force=True, ignore_permissions=True)
		with self.assertRaises(frappe.ValidationError):
			frappe.delete_doc("File", nombre_anexo3, force=True, ignore_permissions=True)

	def test_validate_rechaza_edicion_manual_campos_f07_anexos_acuse_y_remanente_en_cerrado(self):
		"""Mutación que detecta: quitar la protección en ``validate`` de ``anexo*``, ``f07_*``, ``acuse_f07*`` o ``remanente_anterior*`` en un período cerrado."""
		self._ingestar_compra_contabilizada(ccf_con_importes(64, "2025-02-10", gravada="100.00", iva="13.00"))
		febrero = self._periodo(2025, 2)
		self._declarar_y_cerrar(febrero, remanente="5.00")

		mutaciones = (
			("anexo3_sha256", "a" * 64),
			("f07_regla", 99),
			("f07_credito_fiscal", D("999.00")),
			("f07_impuesto_determinado", D("111.00")),
			("f07_total_a_favor", D("222.00")),
			("f07_excedente_anterior", D("333.00")),
			("f07_excedente_origen", "Otro origen"),
			("f07_excedente_siguiente", D("444.00")),
			("f07_total_a_pagar", D("555.00")),
			("f07_remanente_origen", "Otro origen"),
			("acuse_f07_sha256", "b" * 64),
			("remanente_anterior", D("123.45")),
			("excedente_anterior", D("67.89")),
			("excedente_anterior_origen", ORIGEN_REMANENTE_PERIODO_ANTERIOR),
			("excedente_anterior_nota", "Nota alterada"),
		)
		for campo, valor in mutaciones:
			with self.subTest(campo=campo):
				doc = frappe.get_doc(DOCTYPE_PERIODO, febrero)
				setattr(doc, campo, valor)
				with self.assertRaises(frappe.ValidationError):
					doc.save(ignore_permissions=True)

	# ------------------------------------------------------------------
	# Pruebas de integración KF-14.3a §2 (excedente anterior y f07_regla)
	# ------------------------------------------------------------------

	def test_congelado_al_presentar_y_conservado_al_reabrir_campos_excedente_y_regla_2(self):
		"""Mutación que detecta: no guardar f07_regla=2 o los campos de excedente/total al presentar, o vaciarlos al reabrir."""
		# Venta CCF con IVA 26.00, retención a favor 2.00 y percepción por pagar 2.00
		self._ingestar_venta_contabilizada(
			construir_ccf_venta_con_percepcion_y_retenciones(70, NIT_EMPRESA_A, fecha="2025-03-05")
		)
		# Compra CCF con IVA 13.00 y percepción a favor 1.00
		self._ingestar_compra_contabilizada(
			ccf_con_importes(
				71,
				"2025-03-06",
				gravada="100.00",
				iva="13.00",
				**{"resumen.ivaPerci1": D("1.00"), "resumen.totalPagar": D("114.00")},
			)
		)
		marzo = self._periodo(2025, 3)
		# Remanente ant 0.00 -> impuesto determinado 13.00
		# Excedente ant 15.00 + ret 2.00 + perc 1.00 = total a favor 18.00 -> IVA a pagar 0.00, excedente sig 5.00
		# IVA de terceros = 2.00 -> total a pagar = 2.00
		self._declarar_y_cerrar(marzo, remanente="0.00", excedente="15.00")

		cerrado = frappe.get_doc(DOCTYPE_PERIODO, marzo)
		self.assertEqual(cerrado.f07_regla, 2)
		self.assertEqual(D(str(cerrado.f07_impuesto_determinado)), D("13.00"))
		self.assertEqual(D(str(cerrado.f07_excedente_anterior)), D("15.00"))
		self.assertEqual(cerrado.f07_excedente_origen, ORIGEN_REMANENTE_MANUAL)
		self.assertEqual(D(str(cerrado.f07_total_a_favor)), D("18.00"))
		self.assertEqual(D(str(cerrado.f07_iva_a_pagar)), D("0.00"))
		self.assertEqual(D(str(cerrado.f07_excedente_siguiente)), D("5.00"))
		self.assertEqual(D(str(cerrado.f07_total_a_pagar)), D("2.00"))

		# Reabrir conserva los importes presentados y f07_regla (KF-14.3 §7), y el excedente manual
		periodo_servicio.cambiar_estado_periodo(marzo, "En revisión", motivo="Ajuste de excedente")
		reabierto = frappe.get_doc(DOCTYPE_PERIODO, marzo)
		self.assertEqual(reabierto.f07_regla, 2)
		self.assertEqual(D(str(reabierto.f07_impuesto_determinado)), D("13.00"))
		self.assertEqual(D(str(reabierto.f07_excedente_anterior)), D("15.00"))
		self.assertEqual(reabierto.f07_excedente_origen, ORIGEN_REMANENTE_MANUAL)
		self.assertEqual(D(str(reabierto.f07_total_a_favor)), D("18.00"))
		self.assertEqual(D(str(reabierto.f07_excedente_siguiente)), D("5.00"))
		self.assertEqual(D(str(reabierto.f07_total_a_pagar)), D("2.00"))
		self.assertEqual(D(str(reabierto.excedente_anterior)), D("15.00"))
		self.assertEqual(reabierto.excedente_anterior_origen, ORIGEN_REMANENTE_MANUAL)

	def test_arrastre_excedente_desde_mes_presentado_con_regla_2_y_nota_para_indicar_otro(self):
		"""Mutación que detecta: no arrastrar el excedente presentado con regla 2 o permitir indicar otro sin nota."""
		self._ingestar_venta_contabilizada(
			construir_ccf_venta_con_percepcion_y_retenciones(72, NIT_EMPRESA_A, fecha="2025-04-05")
		)
		abril = self._periodo(2025, 4)
		# Débito 26.00, crédito 0.00, remanente 0.00 -> imp det 26.00; ret 2.00 + exc ant 30.00 = 32.00 -> exc sig 6.00
		self._declarar_y_cerrar(abril, remanente="0.00", excedente="30.00")

		mayo = self._periodo(2025, 5)
		estado_mayo = api.estado_impuestos_periodo(mayo)
		self.assertEqual(estado_mayo["excedente"]["monto"], "6.00")
		self.assertEqual(estado_mayo["excedente"]["origen"], ORIGEN_F07_PRESENTADO)
		self.assertFalse(estado_mayo["excedente"]["falta_indicar"])
		self.assertTrue(estado_mayo["excedente"]["puede_indicar_manual"])
		self.assertEqual(estado_mayo["resumen"]["excedente_anterior"], "6.00")

		with self.assertRaises(frappe.ValidationError) as cm:
			api.indicar_remanente_anterior(mayo, excedente="1.00")
		self.assertIn("Explique en la nota", str(cm.exception))
		self.assertIn("Abril 2025 (6.00)", str(cm.exception))
		self.assertEqual(api.estado_impuestos_periodo(mayo)["excedente"]["monto"], "6.00")

	def test_mes_cerrado_con_regla_anterior_deja_excedente_falta_indicar_y_permite_indicarlo(self):
		"""Mutación que detecta: tratar f07_excedente_siguiente=0 de un mes cerrado con regla 0/vacía como 0.00 real en vez de «Falta indicar»."""
		junio = self._periodo(2025, 6)
		self._declarar_y_cerrar(junio, remanente="0.00", excedente="0.00")
		# Simula un período cerrado antes de KF-14.3a (f07_regla = 0) tal como lo deja la migración
		self._simular_presentado_con_regla_anterior(junio, remanente_siguiente="11.00", iva_a_pagar="0.00")

		julio = self._periodo(2025, 7)
		estado_julio = api.estado_impuestos_periodo(julio)
		# El remanente sí se hereda de junio cerrado, pero el excedente queda como «Falta indicar»
		self.assertEqual(estado_julio["remanente"]["monto"], "11.00")
		self.assertFalse(estado_julio["remanente"]["falta_indicar"])
		self.assertTrue(estado_julio["remanente"]["puede_indicar_manual"])
		self.assertIsNone(estado_julio["excedente"]["monto"])
		self.assertTrue(estado_julio["excedente"]["falta_indicar"])
		self.assertTrue(estado_julio["excedente"]["puede_indicar_manual"])
		self.assertEqual(estado_julio["resumen"]["excedente_anterior_texto"], "Falta indicar")
		self.assertIsNone(estado_julio["resumen"]["iva_a_pagar"])
		self.assertEqual(estado_julio["resumen"]["iva_a_pagar_texto"], "—")

		# El contador puede indicar solo el excedente (sin tocar el remanente heredado)
		res_exc = api.indicar_remanente_anterior(julio, nota="Tomado de F-07 previo", excedente="9.50")
		self.assertEqual(res_exc["excedente_anterior"], "9.50")
		self.assertEqual(res_exc["excedente_origen"], ORIGEN_REMANENTE_MANUAL)
		self.assertEqual(res_exc["nota"], "")
		self.assertEqual(res_exc["excedente_nota"], "Tomado de F-07 previo")
		doc_julio = frappe.get_doc(DOCTYPE_PERIODO, julio)
		self.assertIn("Junio 2025", doc_julio.bitacora[-1].motivo)
		self.assertIn("11.00", doc_julio.bitacora[-1].motivo)
		self.assertIn("9.50", doc_julio.bitacora[-1].motivo)

		estado_julio_despues = api.estado_impuestos_periodo(julio)
		self.assertEqual(estado_julio_despues["excedente"]["monto"], "9.50")
		self.assertFalse(estado_julio_despues["excedente"]["falta_indicar"])

	def test_bloqueo_verificacion_por_falta_excedente_al_declarar_y_cerrar(self):
		"""Mutación que detecta: omitir el bloqueo por falta de excedente en verificar_periodo al declarar o al cerrar."""
		agosto = self._periodo(2025, 8)
		api.indicar_remanente_anterior(agosto, "0.00")
		periodo_servicio.cambiar_estado_periodo(agosto, "En revisión")

		esperado = "Indique el excedente de retenciones y percepciones del mes anterior (0.00 si no tiene)."
		verif_dec = api.verificar_periodo(agosto, "Declarado")
		self.assertIn(esperado, verif_dec["bloqueos"])
		with self.assertRaises(frappe.ValidationError) as cm:
			periodo_servicio.cambiar_estado_periodo(agosto, "Declarado", confirmacion="Agosto 2025")
		self.assertIn(esperado, str(cm.exception))

		verif_cer = api.verificar_periodo(agosto, "Cerrado")
		self.assertIn(esperado, verif_cer["bloqueos"])

		# Al indicar excedente 0.00 (distinto de vacío por el campo de origen), desaparece el bloqueo
		api.indicar_remanente_anterior(agosto, excedente="0.00")
		verif_dec_ok = api.verificar_periodo(agosto, "Declarado")
		self.assertNotIn(esperado, verif_dec_ok["bloqueos"])

	def test_indicar_remanente_sin_excedente_no_cambia_excedente_y_bitacora_nombra_ambos(self):
		"""Mutación que detecta: sobrescribir excedente_anterior con 0.00 cuando se llama indicar_remanente_anterior sin excedente, u omitir ambos montos en la bitácora."""
		septiembre = self._periodo(2025, 9)
		# Indicar ambos a la vez -> bitácora nombra los dos montos
		api.indicar_remanente_anterior(septiembre, "12.50", "Saldos iniciales", excedente="7.25")
		doc = frappe.get_doc(DOCTYPE_PERIODO, septiembre)
		self.assertEqual(D(str(doc.remanente_anterior)), D("12.50"))
		self.assertEqual(D(str(doc.excedente_anterior)), D("7.25"))
		self.assertIn("12.50", doc.bitacora[-1].motivo)
		self.assertIn("7.25", doc.bitacora[-1].motivo)
		self.assertIn("Saldos iniciales", doc.bitacora[-1].motivo)

		# Indicar solo remanente (sin excedente) -> el excedente permanece intacto en 7.25 y la bitácora nombra ambos
		res_solo_rem = api.indicar_remanente_anterior(septiembre, "14.00", "Corrección de remanente")
		doc = frappe.get_doc(DOCTYPE_PERIODO, septiembre)
		self.assertEqual(D(str(doc.remanente_anterior)), D("14.00"))
		self.assertEqual(D(str(doc.excedente_anterior)), D("7.25"))
		self.assertEqual(doc.excedente_anterior_origen, ORIGEN_REMANENTE_MANUAL)
		self.assertEqual(doc.excedente_anterior_nota, "Saldos iniciales")
		self.assertEqual(res_solo_rem["nota"], "Corrección de remanente")
		self.assertEqual(res_solo_rem["excedente_nota"], "Saldos iniciales")
		motivo_2 = doc.bitacora[-1].motivo
		self.assertTrue(motivo_2.startswith("Remanente del mes anterior indicado: 14.00"))
		self.assertIn("7.25", motivo_2)
		self.assertIn("sin cambio", motivo_2)
		self.assertIn("Corrección de remanente", motivo_2)

		# Indicar solo excedente -> la nota devuelta sigue siendo la del remanente y la bitácora nombra ambos
		res_solo_exc = api.indicar_remanente_anterior(
			septiembre, nota="Ajuste de excedente", excedente="9.00"
		)
		self.assertEqual(res_solo_exc["nota"], "Corrección de remanente")
		self.assertEqual(res_solo_exc["excedente_nota"], "Ajuste de excedente")
		doc = frappe.get_doc(DOCTYPE_PERIODO, septiembre)
		motivo_3 = doc.bitacora[-1].motivo
		self.assertIn("14.00", motivo_3)
		self.assertIn("sin cambio", motivo_3)
		self.assertIn("9.00", motivo_3)
		self.assertIn("Ajuste de excedente", motivo_3)

	def test_reabrir_cambiar_excedente_y_volver_a_cerrar_actualiza_campos_f07(self):
		"""Mutación que detecta: conservar importes viejos o no recalcular los campos f07_* de §2 y f07_regla=2 al cerrar tras reabrir y cambiar el excedente."""
		self._ingestar_venta_contabilizada(
			construir_ccf_venta_con_percepcion_y_retenciones(73, NIT_EMPRESA_A, fecha="2025-03-05")
		)
		self._ingestar_compra_contabilizada(
			ccf_con_importes(
				74,
				"2025-03-06",
				gravada="100.00",
				iva="13.00",
				**{"resumen.ivaPerci1": D("1.00"), "resumen.totalPagar": D("114.00")},
			)
		)
		marzo = self._periodo(2025, 3)
		self._declarar_y_cerrar(marzo, remanente="0.00", excedente="15.00")

		periodo_servicio.cambiar_estado_periodo(marzo, "En revisión", motivo="Corrección de excedente")
		api.indicar_remanente_anterior(marzo, nota="Excedente corregido", excedente="4.00")
		periodo_servicio.cambiar_estado_periodo(marzo, "Declarado", confirmacion="Marzo 2025")
		url_acuse2 = self._adjuntar_archivo_periodo(marzo, "acuse_marzo_v2.pdf", PDF_VALIDO_2)
		api.registrar_acuse_f07(marzo, url_acuse2, motivo="Excedente anterior mal indicado")
		periodo_servicio.cambiar_estado_periodo(marzo, "Cerrado", confirmacion="Marzo 2025")

		cerrado = frappe.get_doc(DOCTYPE_PERIODO, marzo)
		# imp_det 13.00; total_a_favor = 2 + 1 + 4 = 7.00 -> iva_a_pagar 6.00, exc_sig 0.00; terceros 2.00 -> total 8.00
		self.assertEqual(cerrado.f07_regla, 2)
		self.assertEqual(D(str(cerrado.f07_impuesto_determinado)), D("13.00"))
		self.assertEqual(D(str(cerrado.f07_excedente_anterior)), D("4.00"))
		self.assertEqual(cerrado.f07_excedente_origen, ORIGEN_REMANENTE_MANUAL)
		self.assertEqual(D(str(cerrado.f07_total_a_favor)), D("7.00"))
		self.assertEqual(D(str(cerrado.f07_iva_a_pagar)), D("6.00"))
		self.assertEqual(D(str(cerrado.f07_excedente_siguiente)), D("0.00"))
		self.assertEqual(D(str(cerrado.f07_total_a_pagar)), D("8.00"))

	def test_validate_rechaza_periodo_nuevo_con_campos_excedente_o_f07_nuevos(self):
		"""Mutación que detecta: permitir insertar un período nuevo con excedente_anterior*, f07_regla o cualquiera de los campos f07_* de §2."""
		campos_prohibidos = (
			("excedente_anterior", D("10.00")),
			("excedente_anterior_origen", ORIGEN_REMANENTE_MANUAL),
			("excedente_anterior_nota", "Nota no permitida"),
			("f07_regla", 2),
			("f07_impuesto_determinado", D("10.00")),
			("f07_total_a_favor", D("10.00")),
			("f07_excedente_anterior", D("10.00")),
			("f07_excedente_origen", ORIGEN_REMANENTE_MANUAL),
			("f07_excedente_siguiente", D("10.00")),
			("f07_total_a_pagar", D("10.00")),
		)
		for campo, valor in campos_prohibidos:
			with self.subTest(campo=campo):
				nuevo = frappe.new_doc(DOCTYPE_PERIODO)
				nuevo.update({"company": self.empresa_a, "anio": 2025, "mes": 1, campo: valor})
				with self.assertRaises(frappe.ValidationError):
					nuevo.insert(ignore_permissions=True)

	def test_mes_cerrado_con_regla_0_conserva_iva_historico_y_muestra_guion(self):
		"""Mutación que detecta: recalcular un mes cerrado con regla 0 o mostrar «Falta indicar» en vez de «—» en excedente_anterior_texto y los campos que no existían."""
		junio = self._periodo(2025, 6)
		self._declarar_y_cerrar(junio, remanente="0.00", excedente="0.00")
		self._simular_presentado_con_regla_anterior(junio, remanente_siguiente="0.00", iva_a_pagar="42.50")

		est = api.estado_impuestos_periodo(junio)
		res = est["resumen"]
		self.assertEqual(res["regla"], 0)
		self.assertEqual(res["iva_mes"], "42.50")
		self.assertEqual(res["iva_a_pagar"], "42.50")
		self.assertEqual(res["remanente_siguiente"], "0.00")
		self.assertFalse(est["excedente"]["falta_indicar"])
		for campo in (
			"impuesto_determinado",
			"excedente_anterior",
			"total_a_favor",
			"excedente_siguiente",
			"total_a_pagar",
		):
			self.assertIsNone(res[campo])
			self.assertEqual(res[f"{campo}_texto"], "—")

		panel = api.panel_despacho_impuestos(junio)
		self.assertEqual(panel["iva_texto"], "A pagar $42.50")
		self.assertEqual(panel["iva_nivel"], "normal")
		self.assertEqual(panel["resumen"]["excedente_anterior_texto"], "—")
		self.assertEqual(panel["resumen"]["total_a_pagar_texto"], "—")
