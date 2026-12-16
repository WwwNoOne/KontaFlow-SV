"""Pruebas unitarias puras (sin MariaDB) de las reglas de clientes desde DTE de venta (KF-13.1a)."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

import frappe

from kontaflow_sv.clientes import servicio as clientes_servicio
from kontaflow_sv.clientes.reglas import (
	CLAVE_CONSUMIDOR_FINAL,
	advertencias_diferencias_cliente,
	clave_emparejamiento_cliente,
	normalizar_clave_extranjero,
	resolver_documento_normalizado_cliente,
)
from kontaflow_sv.patches import v0_kf13_1a_documento_normalizado_cliente as parche_clientes


class TestReglasClientes(unittest.TestCase):
	"""Reglas puras de emparejamiento, consumidor final, exportación y duplicados."""

	def test_clave_por_tipo_03_05_06_y_01_normalizable(self):
		"""Mutación: devolver el documento sin quitar guiones o usar la clave equivocada por tipo hace fallar esta prueba."""
		self.assertEqual(
			clave_emparejamiento_cliente("03", {"nit": "0614-010190-101-2"}),
			("06140101901012", False),
		)
		self.assertEqual(
			clave_emparejamiento_cliente("05", {"num_documento": "01234567-8"}),
			("012345678", False),
		)
		self.assertEqual(
			clave_emparejamiento_cliente("06", {"num_documento": "0614-010190-101-2"}),
			("06140101901012", False),
		)
		self.assertEqual(
			clave_emparejamiento_cliente("01", {"tipo_documento": "13", "num_documento": "01234567-8"}),
			("012345678", False),
		)
		self.assertEqual(
			clave_emparejamiento_cliente(
				"01", {"tipo_documento": "36", "num_documento": "0614-010190-101-2"}
			),
			("06140101901012", False),
		)

	def test_consumidor_final_en_01_sin_receptor_o_sin_documento(self):
		"""Mutación: devolver ``None`` en vez de ``CONSUMIDOR-FINAL`` para 01 sin receptor/documento hace fallar esta prueba."""
		self.assertEqual(clave_emparejamiento_cliente("01", None), (CLAVE_CONSUMIDOR_FINAL, True))
		self.assertEqual(clave_emparejamiento_cliente("01", {}), (CLAVE_CONSUMIDOR_FINAL, True))
		self.assertEqual(
			clave_emparejamiento_cliente("01", {"num_documento": ""}),
			(CLAVE_CONSUMIDOR_FINAL, True),
		)

	def test_01_con_documento_no_normalizable_va_a_consumidor_final(self):
		"""Mutación: intentar usar un pasaporte o texto corto como clave en 01 en vez de ``CONSUMIDOR-FINAL`` hace fallar esta prueba."""
		self.assertEqual(
			clave_emparejamiento_cliente("01", {"tipo_documento": "03", "num_documento": "PA-123456"}),
			(CLAVE_CONSUMIDOR_FINAL, True),
		)
		self.assertEqual(
			clave_emparejamiento_cliente("01", {"tipo_documento": "13", "num_documento": "12345"}),
			(CLAVE_CONSUMIDOR_FINAL, True),
		)

	def test_01_con_pasaporte_numerico_de_9_digitos_va_a_consumidor_final(self):
		"""Mutación: omitir la comprobación de ``tipo_documento in ("36", "13")`` en tipo 01 emparejaría un pasaporte de 9 dígitos como DUI."""
		self.assertEqual(
			clave_emparejamiento_cliente("01", {"tipo_documento": "03", "num_documento": "123456789"}),
			(CLAVE_CONSUMIDOR_FINAL, True),
		)

	def test_clave_exportacion_11_normaliza_mayusculas_y_alfanumerico(self):
		"""Mutación: conservar guiones/espacios o minúsculas en la clave de exportación hace fallar esta prueba."""
		self.assertEqual(
			clave_emparejamiento_cliente("11", {"cod_pais": "9450", "num_documento": "us-tax 99/88a"}),
			("EXT-9450-USTAX9988A", False),
		)
		self.assertIsNone(normalizar_clave_extranjero("9450", "---"))

	def test_validar_documento_duplicado_devuelve_mensaje_en_usted(self):
		"""Mutación: omitir la búsqueda de duplicado en ``resolver_documento_normalizado_cliente`` hace fallar esta prueba."""
		doc_norm, error = resolver_documento_normalizado_cliente(
			None,
			"0614-010190-101-2",
			lambda _doc: "CLIENTE EXISTENTE",
		)
		self.assertIsNone(doc_norm)
		self.assertIsNotNone(error)
		self.assertIn("CLIENTE EXISTENTE", error)
		self.assertIn("Corrija", error)

	def test_advertencias_diferencias_cliente_nombre_y_nrc(self):
		"""Mutación: omitir la comparación de nombre o NRC en ``advertencias_diferencias_cliente`` hace fallar esta prueba."""
		existente = {
			"customer_name": "CLIENTE ORIGINAL, S.A.",
			"kf_nrc": "123456",
			"kf_documento_normalizado": "00000000000004",
		}
		self.assertEqual(
			advertencias_diferencias_cliente(existente, "CLIENTE ORIGINAL, S.A.", "12345-6"),
			[],
		)
		advs = advertencias_diferencias_cliente(existente, "OTRO NOMBRE, S.A.", "999999")
		self.assertEqual(len(advs), 2)
		self.assertIn("nombre del cliente", advs[0])
		self.assertIn("NRC del cliente", advs[1])


class TestResolucionGrupoYTerritorioCliente(unittest.TestCase):
	"""Pruebas unitarias (con ``frappe.db`` simulado) de elección de grupo hoja y territorio."""

	def _frappe_simulado(
		self,
		*,
		selling_group: str | None = None,
		selling_territory: str | None = None,
		grupos: dict[str, int] | None = None,
		territorios: dict[str, int] | None = None,
	):
		grupos = grupos if grupos is not None else {}
		territorios = territorios if territorios is not None else {}
		ff = MagicMock()
		ff.ValidationError = frappe.ValidationError
		ff.throw.side_effect = lambda msg, exc=frappe.ValidationError, **_kw: (_ for _ in ()).throw(exc(msg))

		def get_single_value(doctype, field):
			if doctype == "Selling Settings" and field == "customer_group":
				return selling_group
			if doctype == "Selling Settings" and field == "territory":
				return selling_territory
			return None

		def exists(doctype, filtro):
			mapa = grupos if doctype == "Customer Group" else territorios if doctype == "Territory" else {}
			if isinstance(filtro, dict):
				nombre = filtro.get("name")
				if nombre not in mapa:
					return None
				if "is_group" in filtro and mapa[nombre] != filtro["is_group"]:
					return None
				return nombre
			return filtro if filtro in mapa else None

		def get_value(doctype, filtro, _field, order_by=None):
			mapa = grupos if doctype == "Customer Group" else territorios if doctype == "Territory" else {}
			if isinstance(filtro, dict):
				for nombre, es_grupo in mapa.items():
					if "is_group" in filtro and es_grupo != filtro["is_group"]:
						continue
					return nombre
				return None
			return filtro if filtro in mapa else None

		ff.db.get_single_value.side_effect = get_single_value
		ff.db.exists.side_effect = exists
		ff.db.get_value.side_effect = get_value
		return ff

	def test_grupo_usa_selling_settings_si_existe_y_es_hoja(self):
		"""Mutación: ignorar el grupo hoja configurado en Selling Settings hace fallar esta prueba."""
		ff = self._frappe_simulado(
			selling_group="Government",
			grupos={"All Customer Groups": 1, "Commercial": 0, "Government": 0},
		)
		with patch.object(clientes_servicio, "frappe", ff):
			self.assertEqual(clientes_servicio._resolver_customer_group("Company"), "Government")

	def test_grupo_ignora_selling_settings_de_grupo_y_elige_por_tipo_cliente(self):
		"""Mutación: aceptar un grupo padre («All Customer Groups») o no distinguir Company/Individual hace fallar esta prueba."""
		ff = self._frappe_simulado(
			selling_group="All Customer Groups",
			grupos={"All Customer Groups": 1, "Commercial": 0, "Individual": 0},
		)
		with patch.object(clientes_servicio, "frappe", ff):
			self.assertEqual(clientes_servicio._resolver_customer_group("Company"), "Commercial")
			self.assertEqual(clientes_servicio._resolver_customer_group("Individual"), "Individual")

	def test_grupo_usa_primer_hoja_si_faltan_commercial_e_individual(self):
		"""Mutación: no hacer fallback al primer grupo hoja cuando faltan Commercial e Individual hace fallar esta prueba."""
		ff = self._frappe_simulado(
			selling_group=None,
			grupos={"All Customer Groups": 1, "Non Profit": 0},
		)
		with patch.object(clientes_servicio, "frappe", ff):
			self.assertEqual(clientes_servicio._resolver_customer_group("Company"), "Non Profit")

	def test_grupo_rechaza_si_no_hay_ningun_grupo_hoja(self):
		"""Mutación: devolver un grupo padre o ``None`` cuando no hay ningún grupo hoja hace fallar esta prueba."""
		ff = self._frappe_simulado(
			selling_group="All Customer Groups",
			grupos={"All Customer Groups": 1},
		)
		with (
			patch.object(clientes_servicio, "frappe", ff),
			patch.object(clientes_servicio, "_", side_effect=lambda s: s),
			self.assertRaises(frappe.ValidationError) as ctx,
		):
			clientes_servicio._resolver_customer_group("Company")
		self.assertEqual(
			str(ctx.exception),
			"No hay ningún grupo de clientes disponible. Cree uno en Grupos de clientes y vuelva a intentarlo.",
		)

	def test_territorio_usa_selling_settings_si_existe_y_es_hoja(self):
		"""Mutación: ignorar el territorio hoja de Selling Settings hace fallar esta prueba."""
		ff = self._frappe_simulado(
			selling_territory="Centroamérica",
			territorios={"All Territories": 1, "El Salvador": 0, "Centroamérica": 0},
		)
		with patch.object(clientes_servicio, "frappe", ff):
			self.assertEqual(clientes_servicio._resolver_territory("01"), "Centroamérica")

	def test_territorio_ignora_grupo_y_elige_segun_tipo_dte(self):
		"""Mutación: devolver «All Territories» o no distinguir tipo 11 («Rest Of The World») del resto («El Salvador») hace fallar esta prueba."""
		ff = self._frappe_simulado(
			selling_territory="All Territories",
			territorios={"All Territories": 1, "El Salvador": 0, "Rest Of The World": 0},
		)
		with patch.object(clientes_servicio, "frappe", ff):
			self.assertEqual(clientes_servicio._resolver_territory("11"), "Rest Of The World")
			self.assertEqual(clientes_servicio._resolver_territory("01"), "El Salvador")
			self.assertEqual(clientes_servicio._resolver_territory("03"), "El Salvador")

	def test_territorio_usa_primer_hoja_o_raiz_si_no_hay_hojas(self):
		"""Mutación: omitir el fallback al primer territorio hoja o a «All Territories» hace fallar esta prueba."""
		ff_hoja = self._frappe_simulado(
			selling_territory=None,
			territorios={"All Territories": 1, "Norteamérica": 0},
		)
		with patch.object(clientes_servicio, "frappe", ff_hoja):
			self.assertEqual(clientes_servicio._resolver_territory("11"), "Norteamérica")

		ff_raiz = self._frappe_simulado(
			selling_territory=None,
			territorios={"All Territories": 1},
		)
		with patch.object(clientes_servicio, "frappe", ff_raiz):
			self.assertEqual(clientes_servicio._resolver_territory("03"), "All Territories")


class TestParcheDocumentoNormalizadoCliente(unittest.TestCase):
	"""Pruebas del patch ``v0_kf13_1a_documento_normalizado_cliente``."""

	def test_parche_rellena_unicos_y_excluye_duplicados_sin_tocar_ninguno(self):
		"""Mutación: rellenar clientes con ``tax_id`` duplicado o que chocan con uno ya normalizado hace fallar esta prueba."""
		clientes = [
			{"name": "Cli Valido", "tax_id": "0614-111111-111-1", "kf_documento_normalizado": None},
			{"name": "Cli Dup A", "tax_id": "0614-222222-222-2", "kf_documento_normalizado": ""},
			{"name": "Cli Dup B", "tax_id": "06142222222222", "kf_documento_normalizado": None},
			{"name": "Cli Ya Lleno", "tax_id": "01234567-8", "kf_documento_normalizado": "012345678"},
			{"name": "Cli Choca Existente", "tax_id": "012345678", "kf_documento_normalizado": None},
			{"name": "Cli Invalido", "tax_id": "ABC", "kf_documento_normalizado": None},
		]
		actualizar, duplicados = parche_clientes.planificar_relleno_documentos_cliente(clientes)
		self.assertEqual(actualizar, [("Cli Valido", "06141111111111")])
		self.assertEqual(duplicados["06142222222222"], ["Cli Dup A", "Cli Dup B"])
		self.assertEqual(duplicados["012345678"], ["Cli Ya Lleno", "Cli Choca Existente"])

	def test_execute_actualiza_unicos_registra_duplicados_y_confirma(self):
		"""Mutación: omitir ``set_value``, ``log_error`` o ``commit`` en ``execute`` hace fallar esta prueba."""
		ff = MagicMock()
		ff.get_all.return_value = [
			{"name": "Cli Unico", "tax_id": "0614-333333-333-3", "kf_documento_normalizado": None},
			{"name": "Cli Dup 1", "tax_id": "0614-444444-444-4", "kf_documento_normalizado": None},
			{"name": "Cli Dup 2", "tax_id": "06144444444444", "kf_documento_normalizado": ""},
		]
		with (
			patch.object(parche_clientes, "frappe", ff),
			patch.object(parche_clientes, "instalar_campos_fiscales") as mock_fiscales,
			patch.object(parche_clientes, "instalar_campos_cliente") as mock_cliente,
		):
			parche_clientes.execute()

		mock_fiscales.assert_called_once_with()
		mock_cliente.assert_called_once_with()
		ff.db.set_value.assert_called_once_with(
			"Customer",
			"Cli Unico",
			"kf_documento_normalizado",
			"06143333333333",
			update_modified=False,
		)
		ff.log_error.assert_called_once()
		self.assertIn("06144444444444", ff.log_error.call_args.kwargs["title"])
		ff.db.commit.assert_called_once_with()


if __name__ == "__main__":
	unittest.main()
