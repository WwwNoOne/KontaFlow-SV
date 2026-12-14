"""Pruebas unitarias puras (sin MariaDB) para clasificación F-07 de compras (KF-05-6.1)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from kontaflow_sv.bandeja.reglas import (
	ACCION_CLASIFICACION,
	ESTADO_CONTABILIZADO,
	ESTADO_DESCARTADO,
	ESTADO_RECIBIDO,
)
from kontaflow_sv.clasificacion.reglas import (
	CAMPOS_EMPRESA_CLASIFICACION,
	MENSAJE_CLASIFICACION_PARCIAL,
	MENSAJE_CLASIFICAR_DESCARTADO,
	MENSAJE_CODIGO_9_CONJUNTO,
	MENSAJE_LOTE_SIN_CLASIFICAR,
	OPCION_NO_DEDUCIBLE,
	ORIGEN_EMPRESA,
	ORIGEN_PROVEEDOR,
	ORIGEN_SIN_CLASIFICAR,
	codigo_clasificacion,
	esta_clasificada,
	formatear_motivo_clasificacion,
	motivo_no_clasificable,
	resolver_clasificacion,
	resumen_codigos_clasificacion,
	validar_clasificacion,
)
from kontaflow_sv.configuracion.registro_campos import CAMPOS_KF_VIGENTES, nombres_kf_obsoletos
from kontaflow_sv.factura_compra.reglas import (
	MENSAJE_LOTE_CON_ADVERTENCIAS,
	MENSAJE_LOTE_DESCARTADO,
	motivo_no_elegible,
)
from kontaflow_sv.kontaflow_sv.doctype.kontaflow_dte_compra.kontaflow_dte_compra import _CAMPOS_FLUJO
from kontaflow_sv.partida.reglas import ESTADO_CUADRADA, ESTADO_DESCUADRADA
from kontaflow_sv.periodo import servicio as periodo_servicio
from kontaflow_sv.proveedores.reglas import validar_cuentas_gasto_proveedor

RAIZ_APP = Path(__file__).resolve().parent.parent
RUTA_DT_DTE = RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_dte_compra" / "kontaflow_dte_compra.json"
RUTA_DT_BITACORA = (
	RAIZ_APP
	/ "kontaflow_sv"
	/ "doctype"
	/ "kontaflow_dte_compra_bitacora"
	/ "kontaflow_dte_compra_bitacora.json"
)
RUTA_DT_PROVEEDOR_CUENTA = (
	RAIZ_APP / "kontaflow_sv" / "doctype" / "kontaflow_proveedor_cuenta" / "kontaflow_proveedor_cuenta.json"
)


class TestCodigoClasificacion(unittest.TestCase):
	def test_extrae_digito_de_opcion_y_devuelve_none_en_vacio(self):
		"""Mutación que detecta: no extraer el código numérico o fallar con cadenas vacías/None."""
		self.assertEqual(codigo_clasificacion("1 - Gravada"), "1")
		self.assertEqual(codigo_clasificacion("4 - Servicios, profesiones, artes y oficios"), "4")
		self.assertEqual(codigo_clasificacion(OPCION_NO_DEDUCIBLE), "9")
		self.assertEqual(codigo_clasificacion("  7 - Mano de obra  "), "7")
		self.assertIsNone(codigo_clasificacion(""))
		self.assertIsNone(codigo_clasificacion("   "))
		self.assertIsNone(codigo_clasificacion(None))
		self.assertIsNone(codigo_clasificacion("Sin código"))


class TestValidarClasificacion(unittest.TestCase):
	def test_cuatro_vacias_es_valida(self):
		"""Mutación que detecta: rechazar «Sin clasificar» (cuatro vacías) en validar_clasificacion."""
		self.assertEqual(validar_clasificacion("", "", "", ""), [])
		self.assertEqual(validar_clasificacion(None, None, None, None), [])

	def test_completa_valida_gasto_y_costo(self):
		"""Mutación que detecta: rechazar combinaciones válidas de Gasto (T 1..3) o Costo (T 4..5)."""
		self.assertEqual(
			validar_clasificacion(
				"1 - Gravada",
				"2 - Gasto",
				"2 - Comercio",
				"2 - Gastos de administración sin donación",
			),
			[],
		)
		self.assertEqual(
			validar_clasificacion(
				"4 - Mixta",
				"1 - Costo",
				"3 - Agropecuaria",
				"5 - Costo artículos producidos/comprados interno",
			),
			[],
		)

	def test_parcial_devuelve_mensaje_exacto(self):
		"""Mutación que detecta: permitir clasificaciones incompletas (1, 2 o 3 columnas llenas)."""
		errores = validar_clasificacion("1 - Gravada", "2 - Gasto", "", "")
		self.assertEqual(errores, [MENSAJE_CLASIFICACION_PARCIAL])

	def test_costo_con_t_1_es_invalida_y_nombra_codigos(self):
		"""Mutación que detecta: permitir T de gasto (1..3) cuando R = 1 - Costo."""
		errores = validar_clasificacion(
			"1 - Gravada",
			"1 - Costo",
			"2 - Comercio",
			"1 - Gastos de venta sin donación",
		)
		self.assertEqual(len(errores), 1)
		self.assertIn("1 - Costo", errores[0])
		self.assertIn("4 o 5", errores[0])
		self.assertIn("1 - Gastos de venta sin donación", errores[0])

	def test_gasto_con_t_5_es_invalida_y_nombra_codigos(self):
		"""Mutación que detecta: permitir T de costo (4..7) cuando R = 2 - Gasto."""
		errores = validar_clasificacion(
			"1 - Gravada",
			"2 - Gasto",
			"1 - Industria",
			"5 - Costo artículos producidos/comprados interno",
		)
		self.assertEqual(len(errores), 1)
		self.assertIn("2 - Gasto", errores[0])
		self.assertIn("1, 2 o 3", errores[0])
		self.assertIn("5 - Costo artículos producidos/comprados interno", errores[0])

	def test_industria_con_costo_y_t_6_o_7_es_valida(self):
		"""Mutación que detecta: bloquear T = 6 o 7 cuando R = 1 - Costo y S = 1 - Industria."""
		for t in ("6 - Costos indirectos de fabricación", "7 - Mano de obra"):
			with self.subTest(t=t):
				self.assertEqual(
					validar_clasificacion("1 - Gravada", "1 - Costo", "1 - Industria", t),
					[],
				)

	def test_comercio_con_costo_y_t_6_es_invalida(self):
		"""Mutación que detecta: permitir T = 6 o 7 con R = 1 - Costo fuera del sector 1 - Industria."""
		errores = validar_clasificacion(
			"1 - Gravada",
			"1 - Costo",
			"2 - Comercio",
			"6 - Costos indirectos de fabricación",
		)
		self.assertEqual(len(errores), 1)
		self.assertIn("1 - Costo", errores[0])
		self.assertIn("2 - Comercio", errores[0])
		self.assertIn("1 - Industria", errores[0])
		self.assertIn("6 - Costos indirectos de fabricación", errores[0])

	def test_codigo_9_en_las_cuatro_es_valida(self):
		"""Mutación que detecta: rechazar el código 9 cuando está en las cuatro columnas."""
		self.assertEqual(
			validar_clasificacion(
				OPCION_NO_DEDUCIBLE,
				OPCION_NO_DEDUCIBLE,
				OPCION_NO_DEDUCIBLE,
				OPCION_NO_DEDUCIBLE,
			),
			[],
		)

	def test_codigo_9_en_una_sola_es_invalida(self):
		"""Mutación que detecta: permitir código 9 mezclado con otros códigos."""
		errores = validar_clasificacion(
			OPCION_NO_DEDUCIBLE,
			"2 - Gasto",
			"2 - Comercio",
			"2 - Gastos de administración sin donación",
		)
		self.assertEqual(errores, [MENSAJE_CODIGO_9_CONJUNTO])


class TestResolverClasificacion(unittest.TestCase):
	def setUp(self):
		self.prov_completa = {
			"tipo_operacion": "1 - Gravada",
			"clasificacion": "1 - Costo",
			"sector": "1 - Industria",
			"tipo_costo_gasto": "6 - Costos indirectos de fabricación",
		}
		self.emp_completa = {
			"kf_clasif_tipo_operacion": "2 - No gravada o exenta",
			"kf_clasif_clasificacion": "2 - Gasto",
			"kf_clasif_sector": "2 - Comercio",
			"kf_clasif_tipo_costo_gasto": "2 - Gastos de administración sin donación",
		}

	def test_proveedor_completo_gana_sobre_empresa(self):
		"""Mutación que detecta: priorizar la empresa sobre el proveedor o perder columnas del proveedor."""
		valores, origen = resolver_clasificacion(self.prov_completa, self.emp_completa)
		self.assertEqual(origen, ORIGEN_PROVEEDOR)
		self.assertEqual(valores, self.prov_completa)

	def test_proveedor_parcial_cae_a_empresa_sin_mezclar_columnas(self):
		"""Mutación que detecta: mezclar columnas del proveedor parcial con columnas de la empresa.

		Las columnas del proveedor se eligen para que la mezcla (1-2-2-2) sea una combinación válida:
		con una mezcla inválida, la mutación pasaría desapercibida porque caería igual a la empresa.
		"""
		prov_parcial = {
			"tipo_operacion": "1 - Gravada",
			"clasificacion": "2 - Gasto",
			"sector": "",
			"tipo_costo_gasto": "",
		}
		valores, origen = resolver_clasificacion(prov_parcial, self.emp_completa)
		self.assertEqual(origen, ORIGEN_EMPRESA)
		self.assertEqual(
			valores,
			{
				"tipo_operacion": "2 - No gravada o exenta",
				"clasificacion": "2 - Gasto",
				"sector": "2 - Comercio",
				"tipo_costo_gasto": "2 - Gastos de administración sin donación",
			},
		)

	def test_ninguno_completo_queda_sin_clasificar(self):
		"""Mutación que detecta: asignar origen Empresa/Proveedor cuando ninguno está completo."""
		valores, origen = resolver_clasificacion(None, {"kf_clasif_tipo_operacion": "1 - Gravada"})
		self.assertEqual(origen, ORIGEN_SIN_CLASIFICAR)
		self.assertEqual(
			valores,
			{
				"tipo_operacion": None,
				"clasificacion": None,
				"sector": None,
				"tipo_costo_gasto": None,
			},
		)


class TestMotivoNoElegibleClasificacion(unittest.TestCase):
	def test_sin_clasificar_devuelve_motivo_y_tapa_a_la_partida(self):
		"""Mutación que detecta: omitir la comprobación de clasificación en motivo_no_elegible o ponerla después de la partida."""
		motivo = motivo_no_elegible(
			estado=ESTADO_RECIBIDO,
			periodo="EMP-2026-10",
			estado_periodo="Abierto",
			advertencias="",
			clasificada=False,
			partida={"estado": ESTADO_DESCUADRADA, "problemas": ["Descuadre"], "avisos": []},
		)
		self.assertEqual(motivo, MENSAJE_LOTE_SIN_CLASIFICAR)

	def test_sin_clasificar_no_tapa_estado_ni_advertencias(self):
		"""Mutación que detecta: comprobar clasificada antes que estado o advertencias."""
		motivo_estado = motivo_no_elegible(
			estado=ESTADO_DESCARTADO,
			periodo="EMP-2026-10",
			estado_periodo="Abierto",
			advertencias="Con advertencia",
			clasificada=False,
			partida={"estado": ESTADO_CUADRADA, "problemas": [], "avisos": []},
		)
		self.assertEqual(motivo_estado, MENSAJE_LOTE_DESCARTADO)

		motivo_adv = motivo_no_elegible(
			estado=ESTADO_RECIBIDO,
			periodo="EMP-2026-10",
			estado_periodo="Abierto",
			advertencias="IVA distinto al 13 %",
			clasificada=False,
			partida={"estado": ESTADO_CUADRADA, "problemas": [], "avisos": []},
		)
		self.assertEqual(motivo_adv, MENSAJE_LOTE_CON_ADVERTENCIAS)


class TestProveedoresYMotivoBitacora(unittest.TestCase):
	def test_fila_proveedor_solo_con_clasificacion_valida_sin_cuenta(self):
		"""Mutación que detecta: seguir exigiendo cuenta_gasto cuando la fila tiene clasificación completa."""
		errores = validar_cuentas_gasto_proveedor(
			[
				{
					"company": "Empresa 1",
					"cuenta_gasto": "",
					"tipo_operacion": "1 - Gravada",
					"clasificacion": "2 - Gasto",
					"sector": "2 - Comercio",
					"tipo_costo_gasto": "2 - Gastos de administración sin donación",
				}
			],
			lambda _c: None,
		)
		self.assertEqual(errores, [])

	def test_fila_proveedor_sin_cuenta_ni_clasificacion_se_rechaza(self):
		"""Mutación que detecta: permitir una fila de proveedor vacía (sin cuenta ni clasificación)."""
		errores = validar_cuentas_gasto_proveedor(
			[{"company": "Empresa 1", "cuenta_gasto": ""}],
			lambda _c: None,
		)
		self.assertEqual(
			errores,
			[
				"La fila de «Empresa 1» no tiene cuenta de gasto ni clasificación; complete una o elimine la fila."
			],
		)

	def test_fila_proveedor_con_clasificacion_invalida_lleva_nombre_empresa_delante(self):
		"""Mutación que detecta: no validar la clasificación en validar_cuentas_gasto_proveedor o no anteponer la empresa."""
		errores = validar_cuentas_gasto_proveedor(
			[
				{
					"company": "Empresa Norte",
					"cuenta_gasto": "",
					"tipo_operacion": "1 - Gravada",
					"clasificacion": "2 - Gasto",
					"sector": "2 - Comercio",
					"tipo_costo_gasto": "5 - Costo artículos producidos/comprados interno",
				}
			],
			lambda _c: None,
		)
		self.assertEqual(len(errores), 1)
		self.assertTrue(errores[0].startswith("«Empresa Norte»:"))
		self.assertIn("2 - Gasto", errores[0])

	def test_formatear_motivo_bitacora_y_esta_clasificada(self):
		"""Mutación que detecta: alterar el formato Q-R-S-T de la bitácora o aceptar origen Sin clasificar."""
		nuevos = (
			"1 - Gravada",
			"2 - Gasto",
			"2 - Comercio",
			"1 - Gastos de venta sin donación",
		)
		anteriores = (
			"1 - Gravada",
			"1 - Costo",
			"2 - Comercio",
			"5 - Costo artículos producidos/comprados interno",
		)
		self.assertEqual(
			formatear_motivo_clasificacion(nuevos, ("", "", "", ""), ORIGEN_SIN_CLASIFICAR),
			"Q-R-S-T: 1-2-2-1 (antes: sin clasificar)",
		)
		self.assertEqual(
			formatear_motivo_clasificacion(nuevos, anteriores, ORIGEN_EMPRESA),
			"Q-R-S-T: 1-2-2-1 (antes: 1-1-2-5, origen Empresa)",
		)
		self.assertEqual(
			formatear_motivo_clasificacion(
				nuevos,
				("", "", "", ""),
				ORIGEN_SIN_CLASIFICAR,
				origen_nuevo=ORIGEN_EMPRESA,
			),
			"Q-R-S-T: 1-2-2-1 por defecto de la empresa (antes: sin clasificar)",
		)
		self.assertEqual(
			formatear_motivo_clasificacion(
				nuevos,
				anteriores,
				ORIGEN_EMPRESA,
				origen_nuevo=ORIGEN_PROVEEDOR,
			),
			"Q-R-S-T: 1-2-2-1 por defecto del proveedor (antes: 1-1-2-5, origen Empresa)",
		)
		self.assertEqual(resumen_codigos_clasificacion(*nuevos), "1-2-2-1")
		self.assertEqual(resumen_codigos_clasificacion("", "", "", ""), "")
		self.assertFalse(esta_clasificada(ORIGEN_SIN_CLASIFICAR, *nuevos))
		self.assertTrue(esta_clasificada(ORIGEN_EMPRESA, *nuevos))


class TestMotivoNoClasificable(unittest.TestCase):
	def test_estados_editables_devuelven_none(self):
		"""Mutación que detecta: bloquear estados válidos como Recibido o Contabilizado en período editable."""
		for estado in (ESTADO_RECIBIDO, ESTADO_CONTABILIZADO):
			with self.subTest(estado=estado):
				self.assertIsNone(motivo_no_clasificable(estado, "EMP-2026-10", "Abierto", "Octubre 2026"))

	def test_descartado_devuelve_mensaje_de_6_1(self):
		"""Mutación que detecta: permitir clasificar un DTE descartado o cambiar su mensaje."""
		motivo = motivo_no_clasificable(ESTADO_DESCARTADO, "EMP-2026-10", "Abierto", "Octubre 2026")
		self.assertEqual(motivo, MENSAJE_CLASIFICAR_DESCARTADO)

	def test_periodo_declarado_o_cerrado_devuelve_mensaje_de_periodo_editable(self):
		"""Mutación que detecta: omitir validar_periodo_editable o evaluar Descartado antes del período."""
		motivo_decl = motivo_no_clasificable(
			ESTADO_DESCARTADO,
			"EMP-2026-09",
			"Declarado",
			"Septiembre 2026",
		)
		self.assertIsNotNone(motivo_decl)
		self.assertIn("Septiembre 2026 (EMP-2026-09)", motivo_decl)
		self.assertIn("«Declarado»", motivo_decl)

		motivo_cerr = motivo_no_clasificable(
			ESTADO_RECIBIDO,
			"EMP-2026-08",
			"Cerrado",
			"Agosto 2026",
		)
		self.assertIsNotNone(motivo_cerr)
		self.assertIn("Agosto 2026 (EMP-2026-08)", motivo_cerr)
		self.assertIn("«Cerrado»", motivo_cerr)


class TestMetadatosYChecklistClasificacion(unittest.TestCase):
	def test_campos_flujo_y_registro_vigentes_y_checklist(self):
		"""Mutación que detecta: omitir campos clasif_* en _CAMPOS_FLUJO, registro_campos o VERIFICADORES_CHECKLIST."""
		for campo in (
			"clasif_tipo_operacion",
			"clasif_clasificacion",
			"clasif_sector",
			"clasif_tipo_costo_gasto",
			"clasif_origen",
		):
			self.assertIn(campo, _CAMPOS_FLUJO)

		vigentes_company = CAMPOS_KF_VIGENTES["Company"]
		for campo in CAMPOS_EMPRESA_CLASIFICACION:
			self.assertIn(campo, vigentes_company)
		existentes = [{"name": f"Company-{c}", "fieldname": c} for c in vigentes_company]
		self.assertEqual(nombres_kf_obsoletos("Company", existentes), [])

		lista = periodo_servicio.VERIFICADORES_CHECKLIST
		idx_adv = lista.index(periodo_servicio._verificar_dte_con_advertencias)
		idx_clasif = lista.index(periodo_servicio._verificar_dte_sin_clasificar)
		self.assertEqual(idx_clasif, idx_adv + 1)

		meta_bitacora = json.loads(RUTA_DT_BITACORA.read_text(encoding="utf-8"))
		campo_accion = next(f for f in meta_bitacora["fields"] if f["fieldname"] == "accion")
		self.assertIn(ACCION_CLASIFICACION, campo_accion["options"].splitlines())

		meta_dte = json.loads(RUTA_DT_DTE.read_text(encoding="utf-8"))
		campo_origen = next(f for f in meta_dte["fields"] if f["fieldname"] == "clasif_origen")
		self.assertEqual(campo_origen["default"], ORIGEN_SIN_CLASIFICAR)
		self.assertEqual(campo_origen["in_list_view"], 1)
		self.assertEqual(campo_origen["in_standard_filter"], 1)
		self.assertEqual(campo_origen["read_only"], 1)

		meta_prov = json.loads(RUTA_DT_PROVEEDOR_CUENTA.read_text(encoding="utf-8"))
		campos_prov = {f["fieldname"]: f for f in meta_prov["fields"]}
		self.assertEqual(campos_prov["cuenta_gasto"]["reqd"], 0)
		for nombre in ("tipo_operacion", "clasificacion", "sector", "tipo_costo_gasto"):
			self.assertIn(nombre, campos_prov)


if __name__ == "__main__":
	unittest.main()
