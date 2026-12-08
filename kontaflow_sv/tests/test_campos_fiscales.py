"""Pruebas unitarias de los campos fiscales SV (definición y reglas de validación).

No requieren base de datos.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from kontaflow_sv.configuracion.campos_fiscales import (
	CAMPOS_ENLACE_CATALOGO,
	CAMPOS_FISCALES,
	CODIGO_DEPARTAMENTO_EXTRANJERO,
	DOCTYPE_CATALOGO,
	DOCTYPES_FISCALES,
	OPCIONES_TIPO_CONTRIBUYENTE,
	PREFIJO_REGISTRO_DEPARTAMENTO,
	ErrorValidacionFiscal,
	_nombres_kf_obsoletos,
	listar_definicion_campos_fiscales,
	normalizar_nrc,
	validar_campos_fiscales,
)

_RUTA_DOCTYPE_CATALOGO = (
	Path(__file__).resolve().parent.parent
	/ "kontaflow_sv"
	/ "doctype"
	/ "kontaflow_catalogo_hacienda"
	/ "kontaflow_catalogo_hacienda.json"
)
_RUTA_JS_ALTA_EMPRESA = (
	Path(__file__).resolve().parent.parent
	/ "kontaflow_sv"
	/ "page"
	/ "alta_empresa_sv"
	/ "alta_empresa_sv.js"
)


def _catalogo_en_memoria() -> dict[str, dict[str, Any]]:
	return {
		"CAT-022-36": {
			"name": "CAT-022-36",
			"catalogo": "CAT-022",
			"codigo": "36",
			"departamento": "",
			"activo": 1,
		},
		"CAT-022-13": {
			"name": "CAT-022-13",
			"catalogo": "CAT-022",
			"codigo": "13",
			"departamento": "",
			"activo": 1,
		},
		"CAT-022-03": {
			"name": "CAT-022-03",
			"catalogo": "CAT-022",
			"codigo": "03",
			"departamento": "",
			"activo": 1,
		},
		"CAT-019-01111": {
			"name": "CAT-019-01111",
			"catalogo": "CAT-019",
			"codigo": "01111",
			"departamento": "",
			"activo": 1,
		},
		"CAT-019-99999": {
			"name": "CAT-019-99999",
			"catalogo": "CAT-019",
			"codigo": "99999",
			"departamento": "",
			"activo": 0,
		},
		"CAT-012-00": {
			"name": "CAT-012-00",
			"catalogo": "CAT-012",
			"codigo": "00",
			"departamento": "",
			"activo": 1,
		},
		"CAT-012-06": {
			"name": "CAT-012-06",
			"catalogo": "CAT-012",
			"codigo": "06",
			"departamento": "",
			"activo": 1,
		},
		"CAT-012-08": {
			"name": "CAT-012-08",
			"catalogo": "CAT-012",
			"codigo": "08",
			"departamento": "",
			"activo": 1,
		},
		"CAT-013-00": {
			"name": "CAT-013-00",
			"catalogo": "CAT-013",
			"codigo": "00",
			"departamento": "",
			"activo": 1,
		},
		"CAT-013-06-23": {
			"name": "CAT-013-06-23",
			"catalogo": "CAT-013",
			"codigo": "23",
			"departamento": "06",
			"activo": 1,
		},
		"CAT-013-08-23": {
			"name": "CAT-013-08-23",
			"catalogo": "CAT-013",
			"codigo": "23",
			"departamento": "08",
			"activo": 1,
		},
		"CAT-008-00": {
			"name": "CAT-008-00",
			"catalogo": "CAT-008",
			"codigo": "00",
			"departamento": "",
			"activo": 1,
		},
		"CAT-008-06-14": {
			"name": "CAT-008-06-14",
			"catalogo": "CAT-008",
			"codigo": "14",
			"departamento": "06",
			"activo": 1,
		},
		"CAT-008-08-14": {
			"name": "CAT-008-08-14",
			"catalogo": "CAT-008",
			"codigo": "14",
			"departamento": "08",
			"activo": 1,
		},
	}


def _datos_validos(**cambios: Any) -> dict[str, Any]:
	base: dict[str, Any] = {
		"tax_id": "9999-010101-101-1",
		"kf_tipo_documento": "CAT-022-36",
		"kf_nrc": "123456-7",
		"kf_actividad_economica": "CAT-019-01111",
		"kf_tipo_contribuyente": "Mediano contribuyente",
		"kf_departamento": "CAT-012-06",
		"kf_municipio": "CAT-013-06-23",
		"kf_distrito": "CAT-008-06-14",
	}
	base.update(cambios)
	return base


class TestDefinicionCamposFiscales(unittest.TestCase):
	def test_ocho_campos_en_los_tres_doctypes_con_filtros_json_validos(self):
		self.assertEqual(tuple(CAMPOS_FISCALES.keys()), DOCTYPES_FISCALES)
		siete_campos = [
			"kf_tipo_documento",
			"kf_nrc",
			"kf_actividad_economica",
			"kf_tipo_contribuyente",
			"kf_departamento",
			"kf_municipio",
			"kf_distrito",
		]
		cabecera_esperada = {
			"Company": ("kf_seccion_fiscal", "Section Break", "reporting_currency"),
			"Supplier": ("kf_pestana_fiscal", "Tab Break", "tax_withholding_group"),
			"Customer": ("kf_pestana_fiscal", "Tab Break", "tax_withholding_category"),
		}
		for doctype in DOCTYPES_FISCALES:
			nombre_cabecera, tipo_cabecera, insert_after_cabecera = cabecera_esperada[doctype]
			campos = CAMPOS_FISCALES[doctype]
			self.assertEqual([c["fieldname"] for c in campos], [nombre_cabecera, *siete_campos])
			por_nombre = {c["fieldname"]: c for c in campos}
			cabecera = por_nombre[nombre_cabecera]
			self.assertEqual(cabecera["label"], "Datos fiscales SV")
			self.assertEqual(cabecera["fieldtype"], tipo_cabecera)
			self.assertEqual(cabecera["insert_after"], insert_after_cabecera)
			if doctype == "Company":
				self.assertEqual(cabecera["collapsible"], 1)
			else:
				self.assertNotIn("collapsible", cabecera)
			self.assertEqual(por_nombre["kf_tipo_documento"]["insert_after"], nombre_cabecera)
			self.assertEqual(
				por_nombre["kf_tipo_contribuyente"]["options"],
				"\n".join(OPCIONES_TIPO_CONTRIBUYENTE),
			)
			self.assertEqual(por_nombre["kf_municipio"]["depends_on"], "kf_departamento")
			self.assertEqual(por_nombre["kf_distrito"]["insert_after"], "kf_municipio")
			self.assertEqual(por_nombre["kf_distrito"]["depends_on"], "kf_departamento")

			for enlace in (
				"kf_tipo_documento",
				"kf_actividad_economica",
				"kf_departamento",
				"kf_municipio",
				"kf_distrito",
			):
				self.assertEqual(por_nombre[enlace]["fieldtype"], "Link")
				self.assertEqual(por_nombre[enlace]["options"], DOCTYPE_CATALOGO)
				filtros = json.loads(por_nombre[enlace]["link_filters"])
				self.assertIsInstance(filtros, list)
				self.assertTrue(all(isinstance(f, list) and len(f) == 4 for f in filtros))
				self.assertIn([DOCTYPE_CATALOGO, "activo", "=", 1], filtros)

			for campo_dep in ("kf_municipio", "kf_distrito"):
				filtros_dep = json.loads(por_nombre[campo_dep]["link_filters"])
				filtro_depto = [f for f in filtros_dep if f[1] == "departamento"]
				self.assertEqual(len(filtro_depto), 1)
				self.assertTrue(str(filtro_depto[0][3]).startswith("eval:"))

	def test_detecta_solo_custom_fields_kf_obsoletos_por_doctype(self):
		existentes_supplier = [
			{"name": "Supplier-kf_seccion_fiscal", "fieldname": "kf_seccion_fiscal"},
			{"name": "Supplier-kf_pestana_fiscal", "fieldname": "kf_pestana_fiscal"},
			{"name": "Supplier-kf_nrc", "fieldname": "kf_nrc"},
			{"name": "Supplier-custom_tercero", "fieldname": "custom_tercero"},
			{"name": "Supplier-kfx_otra_app", "fieldname": "kfx_otra_app"},
		]
		self.assertEqual(
			_nombres_kf_obsoletos("Supplier", existentes_supplier),
			["Supplier-kf_seccion_fiscal"],
		)
		self.assertEqual(
			_nombres_kf_obsoletos("Customer", existentes_supplier),
			["Supplier-kf_seccion_fiscal"],
		)
		self.assertEqual(
			_nombres_kf_obsoletos("Company", existentes_supplier),
			["Supplier-kf_pestana_fiscal"],
		)

	def test_catalogo_hacienda_muestra_titulo_legible_en_enlaces(self):
		meta = json.loads(_RUTA_DOCTYPE_CATALOGO.read_text(encoding="utf-8"))
		self.assertEqual(meta["title_field"], "descripcion")
		self.assertEqual(meta["show_title_field_in_link"], 1)
		self.assertEqual(meta["search_fields"], "codigo,descripcion")

	def test_listar_definicion_campos_fiscales_refleja_campos_y_filtros(self):
		definiciones = listar_definicion_campos_fiscales()
		esperados = [
			"kf_tipo_documento",
			"kf_nrc",
			"kf_actividad_economica",
			"kf_tipo_contribuyente",
			"kf_departamento",
			"kf_municipio",
			"kf_distrito",
		]
		self.assertEqual([d["fieldname"] for d in definiciones], esperados)
		por_nombre = {d["fieldname"]: d for d in definiciones}

		for campo, (catalogo, etiqueta) in CAMPOS_ENLACE_CATALOGO.items():
			item = por_nombre[campo]
			self.assertEqual(item["label"], etiqueta)
			self.assertEqual(item["fieldtype"], "Link")
			self.assertEqual(item["options"], DOCTYPE_CATALOGO)
			self.assertEqual(item["catalogo"], catalogo)
			self.assertEqual(item["filtros"], {"catalogo": catalogo, "activo": 1})

		self.assertIsNone(por_nombre["kf_tipo_documento"]["filtro_dependiente"])
		self.assertIsNone(por_nombre["kf_departamento"]["filtro_dependiente"])
		filtro_esperado = {
			"campo_origen": "kf_departamento",
			"campo_filtro": "departamento",
			"valor_vacio": CODIGO_DEPARTAMENTO_EXTRANJERO,
			"prefijo_a_quitar": PREFIJO_REGISTRO_DEPARTAMENTO,
		}
		for campo_dep in ("kf_municipio", "kf_distrito"):
			self.assertEqual(por_nombre[campo_dep]["depends_on"], "kf_departamento")
			self.assertEqual(por_nombre[campo_dep]["filtro_dependiente"], filtro_esperado)

		contrib = por_nombre["kf_tipo_contribuyente"]
		self.assertEqual(contrib["fieldtype"], "Select")
		self.assertEqual(contrib["options"], list(OPCIONES_TIPO_CONTRIBUYENTE))
		self.assertIsNone(contrib["catalogo"])
		self.assertIsNone(contrib["filtros"])

		nrc = por_nombre["kf_nrc"]
		self.assertEqual(nrc["fieldtype"], "Data")
		self.assertIsNone(nrc["options"])
		self.assertIsNone(nrc["catalogo"])
		self.assertIsNone(nrc["filtros"])

	def test_api_definicion_campos_fiscales_delega_y_exige_roles(self):
		import frappe

		from kontaflow_sv import api

		self.assertIn("GET", frappe.allowed_http_methods_for_whitelisted_func[api.definicion_campos_fiscales])
		with mock.patch("kontaflow_sv.api.frappe.only_for") as mock_only_for:
			respuesta = api.definicion_campos_fiscales()
		mock_only_for.assert_called_once_with(("Accounts Manager", "System Manager"))
		self.assertEqual(respuesta, listar_definicion_campos_fiscales())

	def test_js_dialogo_nueva_empresa_no_repite_catalogos_ni_opciones(self):
		contenido_js = _RUTA_JS_ALTA_EMPRESA.read_text(encoding="utf-8")
		self.assertIn("kontaflow_sv.api.definicion_campos_fiscales", contenido_js)
		for prohibido in (
			"CAT-022",
			"CAT-019",
			"CAT-012",
			"CAT-013",
			"CAT-008",
			"Gran contribuyente",
			"Mediano contribuyente",
			"Otro contribuyente",
		):
			self.assertNotIn(
				prohibido,
				contenido_js,
				f"alta_empresa_sv.js no debe repetir «{prohibido}» (debe tomarlo de definicion_campos_fiscales).",
			)


class TestReglasCamposFiscales(unittest.TestCase):
	def setUp(self):
		self.catalogo = _catalogo_en_memoria()
		self.buscar = self.catalogo.get

	def test_todo_vacio_pasa_sin_validar_tax_id(self):
		resultado = validar_campos_fiscales({}, self.buscar)
		self.assertEqual(resultado, {"kf_nrc": ""})

		resultado_con_tax_id = validar_campos_fiscales({"tax_id": "FORMATO-LIBRE"}, self.buscar)
		self.assertEqual(resultado_con_tax_id, {"kf_nrc": ""})

	def test_registro_completo_valido_normaliza_nrc_y_no_toca_tax_id(self):
		datos = _datos_validos()
		resultado = validar_campos_fiscales(datos, self.buscar)
		self.assertEqual(resultado, {"kf_nrc": "1234567"})
		self.assertEqual(datos["tax_id"], "9999-010101-101-1")

	def test_rechaza_catalogo_equivocado(self):
		datos = _datos_validos(kf_departamento="CAT-019-01111", kf_municipio="", kf_distrito="")
		with self.assertRaisesRegex(ErrorValidacionFiscal, "CAT-012"):
			validar_campos_fiscales(datos, self.buscar)

	def test_rechaza_registro_inactivo(self):
		datos = _datos_validos(kf_actividad_economica="CAT-019-99999")
		with self.assertRaisesRegex(ErrorValidacionFiscal, "inactivo"):
			validar_campos_fiscales(datos, self.buscar)

	def test_rechaza_registro_inexistente(self):
		datos = _datos_validos(kf_actividad_economica="CAT-019-NOEXISTE")
		with self.assertRaisesRegex(ErrorValidacionFiscal, "no existe"):
			validar_campos_fiscales(datos, self.buscar)

	def test_rechaza_municipio_sin_departamento(self):
		datos = _datos_validos(kf_departamento="", kf_municipio="CAT-013-06-23", kf_distrito="")
		with self.assertRaisesRegex(ErrorValidacionFiscal, "Departamento"):
			validar_campos_fiscales(datos, self.buscar)

	def test_rechaza_municipio_de_otro_departamento(self):
		datos = _datos_validos(kf_departamento="CAT-012-06", kf_municipio="CAT-013-08-23")
		with self.assertRaisesRegex(ErrorValidacionFiscal, "no pertenece al departamento"):
			validar_campos_fiscales(datos, self.buscar)

	def test_acepta_municipio_correcto_con_codigo_repetido_en_otro_departamento(self):
		datos = _datos_validos(kf_departamento="CAT-012-06", kf_municipio="CAT-013-06-23", kf_distrito="")
		self.assertEqual(validar_campos_fiscales(datos, self.buscar), {"kf_nrc": "1234567"})

		datos_la_paz = _datos_validos(
			kf_departamento="CAT-012-08", kf_municipio="CAT-013-08-23", kf_distrito=""
		)
		self.assertEqual(validar_campos_fiscales(datos_la_paz, self.buscar), {"kf_nrc": "1234567"})

	def test_extranjero_cero_cero_pasa_y_no_se_mezcla_con_departamento_local(self):
		datos_ext = _datos_validos(kf_departamento="CAT-012-00", kf_municipio="CAT-013-00", kf_distrito="")
		self.assertEqual(validar_campos_fiscales(datos_ext, self.buscar), {"kf_nrc": "1234567"})

		datos_mezcla = _datos_validos(kf_departamento="CAT-012-06", kf_municipio="CAT-013-00", kf_distrito="")
		with self.assertRaisesRegex(ErrorValidacionFiscal, "no pertenece al departamento"):
			validar_campos_fiscales(datos_mezcla, self.buscar)

	def test_rechaza_distrito_sin_departamento(self):
		datos = _datos_validos(kf_departamento="", kf_municipio="", kf_distrito="CAT-008-06-14")
		with self.assertRaisesRegex(ErrorValidacionFiscal, "Departamento"):
			validar_campos_fiscales(datos, self.buscar)

	def test_rechaza_distrito_de_otro_departamento(self):
		datos = _datos_validos(kf_departamento="CAT-012-06", kf_distrito="CAT-008-08-14")
		with self.assertRaisesRegex(ErrorValidacionFiscal, "no pertenece al departamento"):
			validar_campos_fiscales(datos, self.buscar)

	def test_acepta_distrito_correcto_con_codigo_repetido_en_otro_departamento(self):
		datos = _datos_validos(kf_departamento="CAT-012-06", kf_municipio="", kf_distrito="CAT-008-06-14")
		self.assertEqual(validar_campos_fiscales(datos, self.buscar), {"kf_nrc": "1234567"})

		datos_la_paz = _datos_validos(
			kf_departamento="CAT-012-08", kf_municipio="", kf_distrito="CAT-008-08-14"
		)
		self.assertEqual(validar_campos_fiscales(datos_la_paz, self.buscar), {"kf_nrc": "1234567"})

	def test_distrito_extranjero_cero_cero_pasa_y_no_se_mezcla_con_departamento_local(self):
		datos_ext = _datos_validos(
			kf_departamento="CAT-012-00", kf_municipio="CAT-013-00", kf_distrito="CAT-008-00"
		)
		self.assertEqual(validar_campos_fiscales(datos_ext, self.buscar), {"kf_nrc": "1234567"})

		datos_mezcla = _datos_validos(kf_departamento="CAT-012-06", kf_municipio="", kf_distrito="CAT-008-00")
		with self.assertRaisesRegex(ErrorValidacionFiscal, "no pertenece al departamento"):
			validar_campos_fiscales(datos_mezcla, self.buscar)

		datos_ext_con_local = _datos_validos(
			kf_departamento="CAT-012-00", kf_municipio="", kf_distrito="CAT-008-06-14"
		)
		with self.assertRaisesRegex(ErrorValidacionFiscal, "no pertenece al departamento"):
			validar_campos_fiscales(datos_ext_con_local, self.buscar)

	def test_nrc_normaliza_guiones_y_espacios(self):
		self.assertEqual(normalizar_nrc("123456-7"), "1234567")
		self.assertEqual(normalizar_nrc(" 123 456-7 "), "1234567")
		self.assertEqual(normalizar_nrc("12345678"), "12345678")
		self.assertEqual(normalizar_nrc(""), "")
		self.assertEqual(normalizar_nrc(None), "")

	def test_nrc_rechaza_letras_o_mas_de_ocho_digitos(self):
		with self.assertRaisesRegex(ErrorValidacionFiscal, "NRC"):
			validar_campos_fiscales(_datos_validos(kf_nrc="1234A6-7"), self.buscar)

		with self.assertRaisesRegex(ErrorValidacionFiscal, "NRC"):
			validar_campos_fiscales(_datos_validos(kf_nrc="123456789"), self.buscar)

	def test_nit_formatos_validos_e_invalido(self):
		for nit_valido in ("9999-010101-101-1", "99990101011011", "012345678"):
			datos = _datos_validos(kf_tipo_documento="CAT-022-36", tax_id=nit_valido)
			self.assertEqual(validar_campos_fiscales(datos, self.buscar), {"kf_nrc": "1234567"})

		datos_13 = _datos_validos(kf_tipo_documento="CAT-022-36", tax_id="9999010101101")
		with self.assertRaisesRegex(ErrorValidacionFiscal, "NIT"):
			validar_campos_fiscales(datos_13, self.buscar)

	def test_dui_formatos_validos_e_invalido(self):
		for dui_valido in ("12345678-9", "123456789"):
			datos = _datos_validos(kf_tipo_documento="CAT-022-13", tax_id=dui_valido)
			self.assertEqual(validar_campos_fiscales(datos, self.buscar), {"kf_nrc": "1234567"})

		datos_8 = _datos_validos(kf_tipo_documento="CAT-022-13", tax_id="12345678")
		with self.assertRaisesRegex(ErrorValidacionFiscal, "DUI"):
			validar_campos_fiscales(datos_8, self.buscar)

	def test_pasaporte_con_letras_no_se_valida(self):
		datos = _datos_validos(kf_tipo_documento="CAT-022-03", tax_id="AB1234567")
		self.assertEqual(validar_campos_fiscales(datos, self.buscar), {"kf_nrc": "1234567"})


if __name__ == "__main__":
	unittest.main()
