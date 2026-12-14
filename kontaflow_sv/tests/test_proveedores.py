"""Pruebas unitarias puras (sin MariaDB) para proveedores desde DTE y cuentas de gasto (KF-09)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import frappe

from kontaflow_sv.configuracion.registro_campos import CAMPOS_KF_VIGENTES, nombres_kf_obsoletos
from kontaflow_sv.kontaflow_sv.doctype.kontaflow_dte_compra.kontaflow_dte_compra import _CAMPOS_FLUJO
from kontaflow_sv.patches.v0_kf09_1_documento_normalizado_proveedor import planificar_relleno_documentos
from kontaflow_sv.proveedores import servicio as proveedores_servicio
from kontaflow_sv.proveedores.reglas import (
	MENSAJE_FALTA_GASTOS_POR_CLASIFICAR,
	advertencias_diferencias_proveedor,
	extraer_datos_adicionales_dte,
	mensaje_proveedores_sin_depurar,
	nombre_proveedor_disponible,
	normalizar_documento_proveedor,
	proveedores_pendientes_con_documento,
	recortar_complemento,
	resolver_catalogos_proveedor,
	resolver_cuenta_gasto_proveedor,
	resolver_documento_normalizado_manual,
	tipo_documento_desde_dte,
	validar_cuentas_gasto_proveedor,
)
from kontaflow_sv.tests import limpieza

RAIZ_APP = Path(__file__).resolve().parent.parent
RUTA_DT_DTE = RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_dte_compra" / "kontaflow_dte_compra.json"
RUTA_DT_PROVEEDOR_CUENTA = (
	RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_proveedor_cuenta" / "kontaflow_proveedor_cuenta.json"
)


class TestNormalizacionDocumento(unittest.TestCase):
	def test_normaliza_nit_y_dui_con_y_sin_guiones(self):
		self.assertEqual(normalizar_documento_proveedor("0614-123456-789-0"), "06141234567890")
		self.assertEqual(normalizar_documento_proveedor("06141234567890"), "06141234567890")
		self.assertEqual(normalizar_documento_proveedor("01234567-8"), "012345678")
		self.assertEqual(normalizar_documento_proveedor(" 012345678 "), "012345678")

	def test_rechaza_longitudes_invalidas_letras_o_digitos_no_ascii(self):
		no_ascii = "\uff10\uff11\uff12\uff13\uff14\uff15\uff16\uff17\uff18"
		for invalido in (
			None,
			"",
			"   ",
			"12345678",
			"1234567890",
			"061412345678901",
			"ABC123456789",
			no_ascii,
		):
			with self.subTest(valor=invalido):
				self.assertIsNone(normalizar_documento_proveedor(invalido))

	def test_tipo_documento_desde_dte_usa_cat022_o_largo(self):
		self.assertEqual(tipo_documento_desde_dte("13", "012345678"), "13")
		self.assertEqual(tipo_documento_desde_dte("36", "06141234567890"), "36")
		self.assertEqual(tipo_documento_desde_dte(None, "06141234567890"), "36")
		self.assertEqual(tipo_documento_desde_dte(None, "012345678"), "13")


class TestLecturaDireccionDTE(unittest.TestCase):
	def test_lee_direccion_ccf_v3_desde_emisor(self):
		dte = json.dumps(
			{
				"emisor": {
					"codActividad": "62010",
					"direccion": {
						"departamento": "06",
						"municipio": "23",
						"complemento": "Colonia Escalón, calle 1",
					},
				},
				"receptor": {"direccion": {"departamento": "01", "municipio": "13", "complemento": "Otro"}},
			}
		)
		datos = extraer_datos_adicionales_dte(dte, "03")
		self.assertEqual(datos["cod_actividad"], "62010")
		self.assertEqual(datos["departamento"], "06")
		self.assertEqual(datos["municipio"], "23")
		self.assertIsNone(datos["distrito"])
		self.assertEqual(datos["complemento"], "Colonia Escalón, calle 1")

	def test_lee_direccion_ccf_v4_con_distrito_y_sobre_dtejson(self):
		dte = json.dumps(
			{
				"dteJson": {
					"emisor": {
						"codActividad": "47111",
						"direccion": {
							"departamento": "06",
							"municipio": "23",
							"distrito": "14",
							"complemento": "Boulevard Los Próceres",
						},
					}
				}
			}
		)
		datos = extraer_datos_adicionales_dte(dte, "03")
		self.assertEqual(datos["cod_actividad"], "47111")
		self.assertEqual(datos["departamento"], "06")
		self.assertEqual(datos["municipio"], "23")
		self.assertEqual(datos["distrito"], "14")
		self.assertEqual(datos["complemento"], "Boulevard Los Próceres")

	def test_lee_direccion_fse_14_desde_receptor_no_emisor(self):
		dte = json.dumps(
			{
				"emisor": {
					"codActividad": "62020",
					"direccion": {"departamento": "01", "municipio": "13", "complemento": "Empresa emisora"},
				},
				"receptor": {
					"codActividad": "96099",
					"direccion": {
						"departamento": "05",
						"municipio": "26",
						"distrito": "01",
						"complemento": "Antiguo Cuscatlán",
					},
				},
			}
		)
		datos = extraer_datos_adicionales_dte(dte, "14")
		self.assertEqual(datos["cod_actividad"], "96099")
		self.assertEqual(datos["departamento"], "05")
		self.assertEqual(datos["municipio"], "26")
		self.assertEqual(datos["distrito"], "01")
		self.assertEqual(datos["complemento"], "Antiguo Cuscatlán")

	def test_recorta_complemento_al_maximo_admitido(self):
		largo = "A" * 300
		self.assertEqual(len(recortar_complemento(largo, max_largo=240)), 240)
		self.assertIsNone(recortar_complemento("   "))


class TestCatalogosDireccionProveedor(unittest.TestCase):
	def setUp(self):
		self.catalogo = {
			"CAT-022-36": {"name": "CAT-022-36", "catalogo": "CAT-022", "codigo": "36", "activo": 1},
			"CAT-019-62010": {"name": "CAT-019-62010", "catalogo": "CAT-019", "codigo": "62010", "activo": 1},
			"CAT-019-99999": {"name": "CAT-019-99999", "catalogo": "CAT-019", "codigo": "99999", "activo": 0},
			"CAT-012-06": {
				"name": "CAT-012-06",
				"catalogo": "CAT-012",
				"codigo": "06",
				"descripcion": "San Salvador",
				"activo": 1,
			},
			"CAT-012-00": {
				"name": "CAT-012-00",
				"catalogo": "CAT-012",
				"codigo": "00",
				"descripcion": "Otro (Para extranjeros)",
				"activo": 1,
			},
			"CAT-013-06-23": {
				"name": "CAT-013-06-23",
				"catalogo": "CAT-013",
				"codigo": "23",
				"departamento": "06",
				"descripcion": "San Salvador Centro",
				"activo": 1,
			},
			"CAT-013-00": {
				"name": "CAT-013-00",
				"catalogo": "CAT-013",
				"codigo": "00",
				"departamento": "",
				"descripcion": "Otro (Para extranjeros)",
				"activo": 1,
			},
			"CAT-008-06-14": {
				"name": "CAT-008-06-14",
				"catalogo": "CAT-008",
				"codigo": "14",
				"departamento": "06",
				"descripcion": "San Salvador",
				"activo": 1,
			},
			"CAT-008-06-99": {
				"name": "CAT-008-06-99",
				"catalogo": "CAT-008",
				"codigo": "99",
				"departamento": "05",
				"descripcion": "Incoherente",
				"activo": 1,
			},
		}

	def _buscar(self, nombre: str):
		return self.catalogo.get(nombre)

	def test_acepta_actividad_y_direccion_validas_y_coherentes(self):
		res = resolver_catalogos_proveedor(
			{"cod_actividad": "62010", "departamento": "06", "municipio": "23", "distrito": "14"},
			"36",
			self._buscar,
		)
		self.assertEqual(res["kf_tipo_documento"], "CAT-022-36")
		self.assertEqual(res["kf_actividad_economica"], "CAT-019-62010")
		self.assertEqual(res["kf_departamento"], "CAT-012-06")
		self.assertEqual(res["kf_municipio"], "CAT-013-06-23")
		self.assertEqual(res["kf_distrito"], "CAT-008-06-14")
		self.assertEqual(res["nombre_municipio"], "San Salvador Centro")

	def test_omite_actividad_inactiva_y_municipio_v3_anterior_a_reforma(self):
		res = resolver_catalogos_proveedor(
			{"cod_actividad": "99999", "departamento": "06", "municipio": "01", "distrito": "99"},
			"36",
			self._buscar,
		)
		self.assertIsNone(res["kf_actividad_economica"])
		self.assertEqual(res["kf_departamento"], "CAT-012-06")
		self.assertIsNone(res["kf_municipio"])
		self.assertIsNone(res["nombre_municipio"])
		self.assertIsNone(res["kf_distrito"])

	def test_omite_municipio_y_distrito_si_departamento_no_existe(self):
		res = resolver_catalogos_proveedor(
			{"departamento": "99", "municipio": "23", "distrito": "14"},
			"36",
			self._buscar,
		)
		self.assertIsNone(res["kf_departamento"])
		self.assertIsNone(res["kf_municipio"])
		self.assertIsNone(res["kf_distrito"])

	def test_acepta_extranjero_00_coherente(self):
		res = resolver_catalogos_proveedor(
			{"departamento": "00", "municipio": "00"},
			"36",
			self._buscar,
		)
		self.assertEqual(res["kf_departamento"], "CAT-012-00")
		self.assertEqual(res["kf_municipio"], "CAT-013-00")


class TestNombreYAdvertenciasProveedor(unittest.TestCase):
	def test_nombre_sin_choque_conserva_nombre_del_dte(self):
		self.assertEqual(
			nombre_proveedor_disponible("DISTRIBUIDORA SOL, S.A.", "06141234567890", lambda _: False),
			"DISTRIBUIDORA SOL, S.A.",
		)

	def test_nombre_con_choque_agrega_sufijo_documento_y_respeta_largo(self):
		self.assertEqual(
			nombre_proveedor_disponible("DISTRIBUIDORA SOL, S.A.", "06141234567890", lambda _: True),
			"DISTRIBUIDORA SOL, S.A. (06141234567890)",
		)
		largo = "X" * 160
		resultado = nombre_proveedor_disponible(largo, "06141234567890", lambda _: True, max_largo=140)
		self.assertLessEqual(len(resultado), 140)
		self.assertTrue(resultado.endswith(" (06141234567890)"))

	def test_sin_advertencias_cuando_nombre_y_nrc_coinciden(self):
		existente = {"supplier_name": "PROVEEDOR UNO", "kf_nrc": "123456"}
		self.assertEqual(advertencias_diferencias_proveedor(existente, "PROVEEDOR UNO", "12345-6"), [])

	def test_advierte_en_usted_si_nrc_difiere(self):
		existente = {"supplier_name": "PROVEEDOR UNO", "kf_nrc": "123456"}
		adv = advertencias_diferencias_proveedor(existente, "PROVEEDOR UNO", "999999")
		self.assertEqual(len(adv), 1)
		self.assertIn("999999", adv[0])
		self.assertIn("123456", adv[0])
		self.assertIn("Verifique", adv[0])

	def test_advierte_en_usted_si_nombre_difiere(self):
		existente = {"supplier_name": "PROVEEDOR UNO", "kf_nrc": "123456"}
		adv = advertencias_diferencias_proveedor(existente, "PROVEEDOR UNO MODIFICADO", "123456")
		self.assertEqual(len(adv), 1)
		self.assertIn("PROVEEDOR UNO MODIFICADO", adv[0])
		self.assertIn("PROVEEDOR UNO", adv[0])
		self.assertIn("Verifique", adv[0])

	def test_fse_sin_nrc_no_genera_advertencia_de_nrc(self):
		existente = {"supplier_name": "PROVEEDOR FSE", "kf_nrc": "123456"}
		self.assertEqual(advertencias_diferencias_proveedor(existente, "PROVEEDOR FSE", None), [])

	def test_no_advierte_si_guardado_tiene_sufijo_de_documento(self):
		"""Mutación que detecta: comparar solo contra ``nombre_dte`` crudo sin aceptar el sufijo ``(<documento>)``."""
		nit = "06141234567890"
		existente = {
			"supplier_name": f"DISTRIBUIDORA COMUN ({nit})",
			"kf_nrc": "123456",
			"kf_documento_normalizado": nit,
		}
		self.assertEqual(
			advertencias_diferencias_proveedor(existente, "DISTRIBUIDORA COMUN", "123456"),
			[],
		)

	def test_no_advierte_si_nombre_fue_recortado_a_140_caracteres(self):
		"""Mutación que detecta: no recortar ``nombre_dte`` a 140 caracteres al comparar en ``advertencias_diferencias_proveedor``."""
		nombre_largo = "PROVEEDOR MUY LARGO " + ("X" * 150)
		existente = {
			"supplier_name": nombre_largo[:140].strip(),
			"kf_nrc": "123456",
			"kf_documento_normalizado": "06141234567890",
		}
		self.assertEqual(
			advertencias_diferencias_proveedor(existente, nombre_largo, "123456"),
			[],
		)

	def test_no_advierte_si_nombre_fue_saneado_por_frappe(self):
		"""Mutación que detecta: omitir ``_sanear_nombre_frappe`` al comparar ``supplier_name`` y ``nombre_dte``."""
		from frappe.utils.html_utils import sanitize_html

		nombre_crudo = "ACME <script>alert(1)</script> S.A. DE C.V."
		nombre_guardado = sanitize_html(nombre_crudo, linkify=False)
		self.assertNotEqual(nombre_crudo, nombre_guardado)
		existente = {
			"supplier_name": nombre_guardado,
			"kf_nrc": "123456",
			"kf_documento_normalizado": "06141234567890",
		}
		self.assertEqual(
			advertencias_diferencias_proveedor(existente, nombre_crudo, "123456"),
			[],
		)

	def test_sigue_advirtiendo_cuando_el_nombre_difiere_de_verdad(self):
		"""Mutación que detecta: suprimir la advertencia de nombre al comparar con los candidatos."""
		existente = {
			"supplier_name": "ACME ORIGINAL (06141234567890)",
			"kf_nrc": "123456",
			"kf_documento_normalizado": "06141234567890",
		}
		adv = advertencias_diferencias_proveedor(existente, "RAZON SOCIAL DISTINTA", "123456")
		self.assertEqual(len(adv), 1)
		self.assertIn("RAZON SOCIAL DISTINTA", adv[0])
		self.assertIn("Verifique", adv[0])


class TestDocumentoNormalizadoManualYDuplicadosSinDepurar(unittest.TestCase):
	def test_rellena_documento_normalizado_desde_tax_id_cuando_esta_vacio(self):
		"""Mutación que detecta: no rellenar ``kf_documento_normalizado`` desde ``tax_id`` en ``resolver_documento_normalizado_manual``."""
		doc_norm, error = resolver_documento_normalizado_manual(
			None,
			"0614-010101-101-1",
			lambda _doc: None,
		)
		self.assertEqual(doc_norm, "06140101011011")
		self.assertIsNone(error)

	def test_rechaza_con_mensaje_en_usted_si_otro_supplier_ya_tiene_el_documento(self):
		"""Mutación que detecta: no verificar si otro proveedor ya usa el documento normalizado."""
		doc_norm, error = resolver_documento_normalizado_manual(
			"",
			"0614-010101-101-1",
			lambda _doc: "ACME EXISTENTE",
		)
		self.assertIsNone(doc_norm)
		self.assertIsNotNone(error)
		self.assertIn("ACME EXISTENTE", error)
		self.assertIn("06140101011011", error)
		self.assertIn("use ese registro", error)

	def test_tax_id_no_normalizable_deja_vacio_sin_error(self):
		"""Mutación que detecta: lanzar error cuando ``tax_id`` no tiene 9 o 14 dígitos."""
		doc_norm, error = resolver_documento_normalizado_manual(None, "PASAPORTE-123", lambda _doc: None)
		self.assertIsNone(doc_norm)
		self.assertIsNone(error)

	def test_filtra_proveedores_sin_depurar_y_arma_advertencia_en_usted(self):
		"""Mutación que detecta: no detectar proveedores con ``kf_documento_normalizado`` vacío y ``tax_id`` coincidente."""
		filas = [
			{"name": "PROV A", "tax_id": "0614-123456-789-0", "kf_documento_normalizado": None},
			{"name": "PROV B", "tax_id": "06141234567890", "kf_documento_normalizado": ""},
			{"name": "PROV OTRO", "tax_id": "0614-999999-999-9", "kf_documento_normalizado": None},
		]
		coinciden = proveedores_pendientes_con_documento(filas, "06141234567890")
		self.assertEqual(coinciden, ["PROV A", "PROV B"])
		mensaje = mensaje_proveedores_sin_depurar("06141234567890", coinciden)
		self.assertIn("Hay 2 proveedores", mensaje)
		self.assertIn("PROV A, PROV B", mensaje)
		self.assertIn("Depúrelos", mensaje)


class TestValidacionCuentasGastoProveedor(unittest.TestCase):
	def setUp(self):
		self.cuentas = {
			"5101 - Gasto A - E1": {
				"name": "5101 - Gasto A - E1",
				"company": "Empresa 1",
				"is_group": 0,
				"disabled": 0,
				"root_type": "Expense",
			},
			"5101 - Gasto B - E2": {
				"name": "5101 - Gasto B - E2",
				"company": "Empresa 2",
				"is_group": 0,
				"disabled": 0,
				"root_type": "Expense",
			},
			"51 - Grupo Gasto - E1": {
				"name": "51 - Grupo Gasto - E1",
				"company": "Empresa 1",
				"is_group": 1,
				"disabled": 0,
				"root_type": "Expense",
			},
			"5102 - Deshabilitada - E1": {
				"name": "5102 - Deshabilitada - E1",
				"company": "Empresa 1",
				"is_group": 0,
				"disabled": 1,
				"root_type": "Expense",
			},
			"1101 - Caja - E1": {
				"name": "1101 - Caja - E1",
				"company": "Empresa 1",
				"is_group": 0,
				"disabled": 0,
				"root_type": "Asset",
			},
		}

	def test_acepta_una_cuenta_expense_activa_por_empresa(self):
		errores = validar_cuentas_gasto_proveedor(
			[
				{"company": "Empresa 1", "cuenta_gasto": "5101 - Gasto A - E1"},
				{"company": "Empresa 2", "cuenta_gasto": "5101 - Gasto B - E2"},
			],
			self.cuentas.get,
		)
		self.assertEqual(errores, [])

	def test_rechaza_empresa_duplicada(self):
		errores = validar_cuentas_gasto_proveedor(
			[
				{"company": "Empresa 1", "cuenta_gasto": "5101 - Gasto A - E1"},
				{"company": "Empresa 1", "cuenta_gasto": "5101 - Gasto A - E1"},
			],
			self.cuentas.get,
		)
		self.assertEqual(len(errores), 1)
		self.assertIn("una sola fila por empresa", errores[0])

	def test_rechaza_cuenta_de_otra_empresa(self):
		errores = validar_cuentas_gasto_proveedor(
			[{"company": "Empresa 1", "cuenta_gasto": "5101 - Gasto B - E2"}],
			self.cuentas.get,
		)
		self.assertEqual(len(errores), 1)
		self.assertIn("pertenece a la empresa", errores[0])

	def test_rechaza_cuenta_de_grupo(self):
		errores = validar_cuentas_gasto_proveedor(
			[{"company": "Empresa 1", "cuenta_gasto": "51 - Grupo Gasto - E1"}],
			self.cuentas.get,
		)
		self.assertEqual(len(errores), 1)
		self.assertIn("es de grupo", errores[0])

	def test_rechaza_cuenta_deshabilitada(self):
		errores = validar_cuentas_gasto_proveedor(
			[{"company": "Empresa 1", "cuenta_gasto": "5102 - Deshabilitada - E1"}],
			self.cuentas.get,
		)
		self.assertEqual(len(errores), 1)
		self.assertIn("deshabilitada", errores[0])

	def test_rechaza_cuenta_que_no_es_expense(self):
		errores = validar_cuentas_gasto_proveedor(
			[{"company": "Empresa 1", "cuenta_gasto": "1101 - Caja - E1"}],
			self.cuentas.get,
		)
		self.assertEqual(len(errores), 1)
		self.assertIn("tipo Gastos", errores[0])


class TestResolverCuentaGastoProveedor(unittest.TestCase):
	def test_devuelve_cuenta_del_proveedor_si_esta_asignada(self):
		res = resolver_cuenta_gasto_proveedor("5101 - Alquiler - E1", "5199 - Por clasificar - E1")
		self.assertEqual(res, {"cuenta": "5101 - Alquiler - E1", "origen": "proveedor"})

	def test_devuelve_gastos_por_clasificar_si_el_proveedor_no_tiene_cuenta(self):
		res = resolver_cuenta_gasto_proveedor(None, "5199 - Por clasificar - E1")
		self.assertEqual(res, {"cuenta": "5199 - Por clasificar - E1", "origen": "por_clasificar"})

	def test_devuelve_none_y_mensaje_en_usted_si_la_empresa_tampoco_tiene_cuenta(self):
		res = resolver_cuenta_gasto_proveedor(None, None)
		self.assertIsNone(res["cuenta"])
		self.assertIsNone(res["origen"])
		self.assertEqual(res["mensaje"], MENSAJE_FALTA_GASTOS_POR_CLASIFICAR)
		self.assertIn("Asígnela", res["mensaje"])


class TestParcheRellenoDocumentos(unittest.TestCase):
	def test_rellena_unicos_y_excluye_duplicados_sin_tocar_ninguno(self):
		proveedores = [
			{"name": "Sup Valido", "tax_id": "0614-111111-111-1", "kf_documento_normalizado": None},
			{"name": "Sup Dup A", "tax_id": "0614-222222-222-2", "kf_documento_normalizado": ""},
			{"name": "Sup Dup B", "tax_id": "06142222222222", "kf_documento_normalizado": None},
			{"name": "Sup Ya Lleno", "tax_id": "01234567-8", "kf_documento_normalizado": "012345678"},
			{"name": "Sup Choca Existente", "tax_id": "012345678", "kf_documento_normalizado": None},
			{"name": "Sup Invalido", "tax_id": "ABC", "kf_documento_normalizado": None},
		]
		actualizar, duplicados = planificar_relleno_documentos(proveedores)
		self.assertEqual(actualizar, [("Sup Valido", "06141111111111")])
		self.assertEqual(duplicados["06142222222222"], ["Sup Dup A", "Sup Dup B"])
		self.assertEqual(duplicados["012345678"], ["Sup Ya Lleno", "Sup Choca Existente"])


class TestEstructuraMetadatosKF09(unittest.TestCase):
	def test_campos_proveedor_estan_en_registro_vigentes(self):
		vigentes = CAMPOS_KF_VIGENTES["Supplier"]
		for campo in ("kf_documento_normalizado", "kf_seccion_cuentas_gasto", "kf_cuentas_gasto"):
			self.assertIn(campo, vigentes)
		existentes = [{"name": f"Supplier-{c}", "fieldname": c} for c in vigentes]
		self.assertEqual(nombres_kf_obsoletos("Supplier", existentes), [])

	def test_campo_proveedor_en_dte_es_de_flujo_y_solo_lectura(self):
		self.assertIn("proveedor", _CAMPOS_FLUJO)
		meta = json.loads(RUTA_DT_DTE.read_text(encoding="utf-8"))
		campo = next(f for f in meta["fields"] if f["fieldname"] == "proveedor")
		self.assertEqual(campo["fieldtype"], "Link")
		self.assertEqual(campo["options"], "Supplier")
		self.assertEqual(campo["read_only"], 1)
		self.assertEqual(campo["in_list_view"], 1)

	def test_doctype_hijo_proveedor_cuenta_tiene_campos_requeridos(self):
		meta = json.loads(RUTA_DT_PROVEEDOR_CUENTA.read_text(encoding="utf-8"))
		self.assertEqual(meta["istable"], 1)
		campos = {f["fieldname"]: f for f in meta["fields"]}
		self.assertEqual(campos["company"]["options"], "Company")
		self.assertEqual(campos["cuenta_gasto"]["options"], "Account")
		self.assertEqual(campos["company"]["reqd"], 1)
		self.assertEqual(campos["cuenta_gasto"]["reqd"], 0)


class TestChoqueIndiceUnicoYLimpiezaAcotada(unittest.TestCase):
	def test_unique_validation_error_en_ingesta_revierte_y_lanza_conflicto(self):
		"""Mutación que detecta: quitar ``frappe.UniqueValidationError`` del except en ``proveedores/servicio.py``."""
		doc_falso = MagicMock()
		doc_falso.insert.side_effect = frappe.UniqueValidationError("Documento normalizado must be unique")

		frappe_falso = MagicMock()
		frappe_falso.DuplicateEntryError = frappe.DuplicateEntryError
		frappe_falso.UniqueValidationError = frappe.UniqueValidationError
		frappe_falso.QueryDeadlockError = frappe.QueryDeadlockError
		frappe_falso.db.get_value.return_value = None
		frappe_falso.db.sql.return_value = []
		frappe_falso.new_doc.return_value = doc_falso
		frappe_falso.throw.side_effect = lambda msg, **kw: (_ for _ in ()).throw(frappe.ValidationError(msg))

		datos = {
			"identificacion": {"tipo_dte": "03"},
			"emisor": {
				"nit": "06141234567890",
				"nombre": "PROVEEDOR DISTINTO B",
				"nrc": "123456",
				"tipo_documento": "36",
			},
		}

		with (
			patch.object(proveedores_servicio, "frappe", frappe_falso),
			patch.object(proveedores_servicio, "_", side_effect=lambda s: s),
			patch.object(
				proveedores_servicio,
				"mensaje_conflicto_concurrente",
				return_value="Conflicto concurrente simulado",
			),
			patch.object(proveedores_servicio, "_buscar_catalogo", return_value=None),
			patch.object(proveedores_servicio, "_existe_nombre_supplier", return_value=False),
			patch.object(
				proveedores_servicio, "_resolver_supplier_group", return_value="All Supplier Groups"
			),
			self.assertRaises(frappe.ValidationError) as ctx,
		):
			proveedores_servicio.resolver_o_crear_proveedor_desde_dte(datos, "{}")

		frappe_falso.db.rollback.assert_called_once_with()
		self.assertEqual(str(ctx.exception), "Conflicto concurrente simulado")

	def test_borrar_proveedores_creados_exige_alcance_y_previos(self):
		"""Mutación que detecta: permitir borrado sin documentos o sin conjunto de previos."""
		with self.assertRaises(ValueError):
			limpieza.borrar_proveedores_creados([], set())
		with self.assertRaises(ValueError):
			limpieza.borrar_proveedores_creados([""], set())
		with self.assertRaises(ValueError):
			limpieza.borrar_proveedores_creados(["06140101010001"], None)

	def test_borrar_proveedores_creados_nunca_toca_proveedores_previos(self):
		"""Mutación que detecta: omitir el filtro ``nombre not in excluidos`` en ``borrar_proveedores_creados``."""
		frappe_falso = MagicMock()
		frappe_falso.get_all.return_value = ["PROV PREEXISTENTE", "PROVEEDOR DE PRUEBA, S.A. DE C.V."]

		with (
			patch.object(limpieza, "frappe", frappe_falso),
			patch.object(limpieza, "borrar_proveedores", return_value=1) as mock_borrar,
		):
			borrados = limpieza.borrar_proveedores_creados(
				["06140101010001"],
				{"PROV PREEXISTENTE"},
			)

		self.assertEqual(borrados, 1)
		mock_borrar.assert_called_once_with(["PROVEEDOR DE PRUEBA, S.A. DE C.V."])

	def test_borrar_proveedores_creados_devuelve_cero_si_todos_eran_previos(self):
		frappe_falso = MagicMock()
		frappe_falso.get_all.return_value = ["PROV PREEXISTENTE"]

		with (
			patch.object(limpieza, "frappe", frappe_falso),
			patch.object(limpieza, "borrar_proveedores") as mock_borrar,
		):
			borrados = limpieza.borrar_proveedores_creados(["06140101010001"], {"PROV PREEXISTENTE"})

		self.assertEqual(borrados, 0)
		mock_borrar.assert_not_called()


class TestMenoresProveedoresKFM3(unittest.TestCase):
	"""Pruebas unitarias para los puntos 22, 23 y 24 de KF-M3."""

	def test_mensaje_proveedor_duplicado_explica_como_resolverlo(self):
		"""Mutación que detecta: omitir la instrucción de cómo depurar en el mensaje de proveedor duplicado."""
		from kontaflow_sv.proveedores.reglas import resolver_documento_normalizado_manual

		doc_norm, error = resolver_documento_normalizado_manual(
			None,
			"0614-123456-789-0",
			lambda _doc: "SUP-EXISTENTE",
		)
		self.assertIsNone(doc_norm)
		self.assertEqual(
			error,
			"Ya existe el proveedor «SUP-EXISTENTE» con el documento 06141234567890; use ese registro. "
			"Corrija el NIT o el documento del proveedor duplicado, o deshabilite uno de los dos, "
			"y vuelva a intentarlo.",
		)

	def test_cuenta_gasto_proveedor_mismo_error_si_no_existe_o_sin_permiso(self):
		"""Mutación que detecta: distinguir DoesNotExistError o un mensaje distinto cuando el proveedor no existe."""
		frappe_falso = MagicMock()
		frappe_falso.PermissionError = frappe.PermissionError
		frappe_falso.ValidationError = frappe.ValidationError
		frappe_falso.DoesNotExistError = frappe.DoesNotExistError
		frappe_falso.throw.side_effect = lambda msg, exc=frappe.ValidationError, **_kw: (_ for _ in ()).throw(
			exc(msg)
		)

		with (
			patch.object(proveedores_servicio, "frappe", frappe_falso),
			patch.object(proveedores_servicio, "_", side_effect=lambda s: s),
			patch.object(proveedores_servicio, "_tiene_acceso", return_value=True),
		):
			# Caso 1: proveedor no existe
			frappe_falso.db.exists.return_value = False
			frappe_falso.has_permission.return_value = True
			with self.assertRaises(frappe.PermissionError) as ctx_no_existe:
				proveedores_servicio.cuenta_gasto_proveedor("SUP-INEXISTENTE", "Empresa A")

			# Caso 2: proveedor existe pero sin permiso de lectura
			frappe_falso.db.exists.return_value = True
			frappe_falso.has_permission.return_value = False
			with self.assertRaises(frappe.PermissionError) as ctx_sin_permiso:
				proveedores_servicio.cuenta_gasto_proveedor("SUP-RESTRINGIDO", "Empresa A")

		self.assertEqual(str(ctx_no_existe.exception), "No tiene acceso al proveedor indicado.")
		self.assertEqual(str(ctx_no_existe.exception), str(ctx_sin_permiso.exception))

	def test_proveedores_sin_normalizar_filtra_por_documento_en_sql(self):
		"""Mutación que detecta: leer todos los proveedores pendientes sin filtrar por doc_norm en SQL."""
		frappe_falso = MagicMock()
		frappe_falso.db.sql.return_value = [
			{"name": "SUP-1", "tax_id": "0614-123456-789-0"},
		]
		with patch.object(proveedores_servicio, "frappe", frappe_falso):
			res = proveedores_servicio._proveedores_sin_normalizar_con_documento("06141234567890")

		self.assertEqual(res, ["SUP-1"])
		frappe_falso.db.sql.assert_called_once()
		sql, params = frappe_falso.db.sql.call_args.args
		self.assertIn("REGEXP_REPLACE(`tax_id`, '[^0-9]', '') = %(doc_norm)s", sql)
		self.assertEqual(params, {"doc_norm": "06141234567890"})
