"""Cotejo de los constructores de DTE de venta contra los JSON Schema oficiales de Hacienda.

Requiere ``KF_ESQUEMAS_ZIP`` (y ``KF_ESQUEMA_CCF_V3`` para CCF v3); si falta, las pruebas se omiten.
"""

from __future__ import annotations

import json
import os
import unittest
import zipfile
from decimal import Decimal

from kontaflow_sv.ingesta.dte_venta import parsear_dte_venta
from kontaflow_sv.tests.utilidades_venta import (
	construir_ccf_venta,
	construir_ccf_venta_con_percepcion_y_retenciones,
	construir_fe_v2,
	construir_fe_v2_con_fovial_y_cotrans,
	construir_fex_v3,
	construir_nc_venta,
	construir_nd_venta,
)

try:
	from jsonschema import Draft7Validator, FormatChecker
except ImportError:  # pragma: no cover
	Draft7Validator = None

RUTA_ZIP = os.environ.get("KF_ESQUEMAS_ZIP")
RUTA_CCF_V3 = os.environ.get("KF_ESQUEMA_CCF_V3")

MIEMBROS = {
	"01_v2": "svfe-json-schemas/v2/fe-f-v2.json",
	"03_v4": "svfe-json-schemas/v4/fe-ccf-v4.json",
	"05_v4": "svfe-json-schemas/v4/fe-nc-v4.json",
	"06_v4": "svfe-json-schemas/v4/fe-nd-v4.json",
	"11_v3": "svfe-json-schemas/v3/fe-fex-v3.json",
}


def _validar_con_esquema(esquema: dict, texto_json: str) -> list[str]:
	claves = set(esquema["properties"])
	doc = json.loads(texto_json, parse_float=Decimal)
	dte = {k: v for k, v in doc.items() if k in claves}
	validador = Draft7Validator(esquema, format_checker=FormatChecker())
	return [f"{list(e.absolute_path)}: {e.message}" for e in validador.iter_errors(dte)]


@unittest.skipUnless(
	RUTA_ZIP and os.path.exists(RUTA_ZIP) and Draft7Validator,
	"Defina KF_ESQUEMAS_ZIP con la ruta de JSON-Schemas-Hacienda.zip (y tenga jsonschema instalado)",
)
class TestEsquemasDTEVenta(unittest.TestCase):
	"""Valida cada constructor de ``utilidades_venta`` contra su esquema oficial del ZIP."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.esquemas: dict[str, dict] = {}
		with zipfile.ZipFile(RUTA_ZIP) as zip_hacienda:
			for clave, miembro in MIEMBROS.items():
				contenido = zip_hacienda.read(miembro)
				cls.esquemas[clave] = json.loads(contenido.decode("utf-8"), parse_float=Decimal)

	def test_fe_v2_valida_contra_esquema(self):
		"""Mutación: cambiar ``identificacion.version`` a 1 en ``construir_fe_v2`` hace fallar el esquema."""
		errores = _validar_con_esquema(self.esquemas["01_v2"], construir_fe_v2())
		self.assertEqual(errores, [], f"Errores de esquema 01 v2: {errores}")

	def test_fe_v2_sin_receptor_valida_contra_esquema(self):
		"""Mutación: omitir la clave ``receptor`` en lugar de ponerla en ``None`` hace fallar el esquema."""
		errores = _validar_con_esquema(self.esquemas["01_v2"], construir_fe_v2(receptor=None))
		self.assertEqual(errores, [], f"Errores de esquema 01 v2 sin receptor: {errores}")

	def test_fe_v2_con_fovial_y_cotrans_valida_esquema_y_parser(self):
		"""Mutación que detecta: desajustar ``cuerpoDocumento`` o ``resumen.tributos`` en FE 01 con FOVIAL/COTRANS."""
		texto = construir_fe_v2_con_fovial_y_cotrans()
		errores = _validar_con_esquema(self.esquemas["01_v2"], texto)
		self.assertEqual(errores, [], f"Errores de esquema 01 v2 con FOVIAL/COTRANS: {errores}")
		dte = parsear_dte_venta(texto)
		self.assertEqual(dte["resumen"]["total_gravada"], Decimal("45.20"))
		self.assertEqual(dte["resumen"]["iva"], Decimal("5.20"))
		self.assertEqual(dte["resumen"]["monto_total_operacion"], Decimal("48.20"))
		self.assertEqual(dte["resumen"]["total_pagar"], Decimal("48.20"))
		self.assertEqual([t["codigo"] for t in dte["tributos"]], ["D1", "C8"])

	def test_ccf_v4_venta_valida_contra_esquema(self):
		"""Mutación: usar nombres de resumen v3 (``ivaRete1``) en v4 hace fallar el esquema."""
		errores = _validar_con_esquema(self.esquemas["03_v4"], construir_ccf_venta(version_dte=4))
		self.assertEqual(errores, [], f"Errores de esquema 03 v4: {errores}")

	def test_nc_v4_venta_valida_contra_esquema(self):
		"""Mutación: dejar ``documentoRelacionado`` en ``None`` en 05 v4 hace fallar el esquema."""
		errores = _validar_con_esquema(self.esquemas["05_v4"], construir_nc_venta())
		self.assertEqual(errores, [], f"Errores de esquema 05 v4: {errores}")

	def test_nd_v4_venta_valida_contra_esquema(self):
		"""Mutación: quitar ``resumen.numPagoElectronico`` en 06 v4 hace fallar el esquema."""
		errores = _validar_con_esquema(self.esquemas["06_v4"], construir_nd_venta())
		self.assertEqual(errores, [], f"Errores de esquema 06 v4: {errores}")

	def test_fex_v3_venta_valida_contra_esquema(self):
		"""Mutación: quitar ``receptor.codPais`` en 11 v3 hace fallar el esquema."""
		errores = _validar_con_esquema(self.esquemas["11_v3"], construir_fex_v3())
		self.assertEqual(errores, [], f"Errores de esquema 11 v3: {errores}")


@unittest.skipUnless(
	RUTA_CCF_V3 and os.path.exists(RUTA_CCF_V3) and Draft7Validator,
	"Defina KF_ESQUEMA_CCF_V3 con la ruta del esquema CCF v3 (y tenga jsonschema instalado)",
)
class TestEsquemaCCFv3Venta(unittest.TestCase):
	"""Valida el constructor de CCF v3 de venta contra ``KF_ESQUEMA_CCF_V3``."""

	def test_ccf_v3_venta_valida_contra_esquema(self):
		"""Mutación: usar ``ivaRete`` en lugar de ``ivaRete1`` en v3 hace fallar el esquema."""
		with open(RUTA_CCF_V3, encoding="utf-8") as archivo:
			esquema = json.loads(archivo.read(), parse_float=Decimal)
		errores = _validar_con_esquema(esquema, construir_ccf_venta(version_dte=3))
		self.assertEqual(errores, [], f"Errores de esquema 03 v3: {errores}")

	def test_ccf_v3_con_percepcion_y_retenciones_valida_esquema_y_parser(self):
		"""Mutación que detecta: desajustar ``totalGravada``, percepción o retenciones en CCF 03 v3."""
		with open(RUTA_CCF_V3, encoding="utf-8") as archivo:
			esquema = json.loads(archivo.read(), parse_float=Decimal)
		texto = construir_ccf_venta_con_percepcion_y_retenciones()
		errores = _validar_con_esquema(esquema, texto)
		self.assertEqual(errores, [], f"Errores de esquema 03 v3 con percepción/retenciones: {errores}")
		dte = parsear_dte_venta(texto)
		self.assertEqual(dte["resumen"]["total_gravada"], Decimal("200.00"))
		self.assertEqual(dte["resumen"]["iva"], Decimal("26.00"))
		self.assertEqual(dte["resumen"]["iva_percibido"], Decimal("2.00"))
		self.assertEqual(dte["resumen"]["iva_retenido"], Decimal("2.00"))
		self.assertEqual(dte["resumen"]["retencion_renta"], Decimal("20.00"))
		self.assertEqual(dte["resumen"]["monto_total_operacion"], Decimal("226.00"))
		self.assertEqual(dte["resumen"]["total_pagar"], Decimal("206.00"))


if __name__ == "__main__":
	unittest.main()
