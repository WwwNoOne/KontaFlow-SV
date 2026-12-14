"""Pruebas unitarias puras (sin MariaDB) para aprobación en lote de DTE de compra (KF-10.3)."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe

from kontaflow_sv import util_lote
from kontaflow_sv.bandeja.reglas import (
	ESTADO_APROBADO,
	ESTADO_CONTABILIZADO,
	ESTADO_DESCARTADO,
	ESTADO_EN_REVISION,
	ESTADO_RECIBIDO,
)
from kontaflow_sv.factura_compra import lote as modulo_lote
from kontaflow_sv.factura_compra.reglas import (
	MAX_DTE_POR_TANDA,
	MENSAJE_LOTE_APROBADO_SIN_BORRADOR,
	MENSAJE_LOTE_CON_ADVERTENCIAS,
	MENSAJE_LOTE_DESCARTADO,
	MENSAJE_LOTE_ERROR_INESPERADO,
	MENSAJE_LOTE_GASTO_POR_CLASIFICAR,
	MENSAJE_LOTE_YA_CONTABILIZADO,
	RESULTADO_CONTABILIZADO,
	RESULTADO_ERROR,
	RESULTADO_OMITIDO,
	RESULTADO_RECHAZADO,
	ErrorLoteFactura,
	motivo_no_elegible,
	normalizar_lista_dtes_lote,
)
from kontaflow_sv.partida.reglas import (
	ESTADO_CUADRADA,
	ESTADO_DESCUADRADA,
	ESTADO_INCOMPLETA,
	MENSAJE_GASTO_POR_CLASIFICAR,
	MENSAJE_SIN_PROVEEDOR,
)
from kontaflow_sv.periodo import servicio as periodo_servicio


def _partida_ok() -> dict:
	return {
		"estado": ESTADO_CUADRADA,
		"problemas": [],
		"avisos": [],
	}


def _frappe_falso(*, roles: list[str] | None = None, user: str = "contador@example.com"):
	def _throw(msg, exc=frappe.ValidationError, title=None):
		if isinstance(local.message_log, list):
			local.message_log.append(json.dumps({"message": str(msg), "title": title}))
		raise exc(str(msg))

	local = SimpleNamespace(message_log=[])
	db = SimpleNamespace(
		commit=MagicMock(),
		rollback=MagicMock(),
		get_value=MagicMock(),
	)
	return SimpleNamespace(
		ValidationError=frappe.ValidationError,
		PermissionError=frappe.PermissionError,
		QueryDeadlockError=frappe.QueryDeadlockError,
		local=local,
		db=db,
		session=SimpleNamespace(user=user),
		get_roles=MagicMock(return_value=["Accounts User"] if roles is None else roles),
		has_permission=MagicMock(return_value=True),
		get_doc=MagicMock(),
		throw=_throw,
		log_error=MagicMock(),
		get_traceback=MagicMock(return_value="Traceback simulado"),
	)


class TestMotivoNoElegible(unittest.TestCase):
	"""Cubre cada motivo en el orden de la decisión 3 y los casos elegibles."""

	def test_recibido_elegible_devuelve_none(self):
		"""Mutación que detecta: rechazar DTE en «Recibido» o exigir factura previa en ese estado."""
		motivo = motivo_no_elegible(
			estado=ESTADO_RECIBIDO,
			periodo="EMP-2026-10",
			estado_periodo="Abierto",
			titulo_periodo="Octubre 2026",
			advertencias="",
			partida=_partida_ok(),
		)
		self.assertIsNone(motivo)

	def test_en_revision_elegible_devuelve_none(self):
		"""Mutación que detecta: excluir «En revisión» de los estados elegibles."""
		motivo = motivo_no_elegible(
			estado=ESTADO_EN_REVISION,
			periodo="EMP-2026-10",
			estado_periodo="En revisión",
			titulo_periodo="Octubre 2026",
			advertencias=None,
			partida=_partida_ok(),
		)
		self.assertIsNone(motivo)

	def test_aprobado_con_borrador_elegible_devuelve_none(self):
		"""Mutación que detecta: impedir que un DTE «Aprobado» con factura en borrador entre al lote."""
		motivo = motivo_no_elegible(
			estado=ESTADO_APROBADO,
			factura_compra="ACC-PINV-2026-00001",
			factura_docstatus=0,
			periodo="EMP-2026-10",
			estado_periodo="Abierto",
			titulo_periodo="Octubre 2026",
			advertencias="",
			partida=_partida_ok(),
		)
		self.assertIsNone(motivo)

	def test_contabilizado_devuelve_motivo_exacto(self):
		"""Mutación que detecta: aceptar «Contabilizado» o cambiar su mensaje."""
		motivo = motivo_no_elegible(
			estado=ESTADO_CONTABILIZADO,
			periodo="EMP-2026-10",
			estado_periodo="Cerrado",
			advertencias="Con advertencias",
			partida={"estado": ESTADO_DESCUADRADA, "problemas": ["Descuadre"], "avisos": []},
		)
		self.assertEqual(motivo, MENSAJE_LOTE_YA_CONTABILIZADO)

	def test_descartado_devuelve_motivo_exacto(self):
		"""Mutación que detecta: aceptar «Descartado» o comprobar período/advertencias antes que estado."""
		motivo = motivo_no_elegible(
			estado=ESTADO_DESCARTADO,
			periodo="EMP-2026-10",
			estado_periodo="Declarado",
			advertencias="Con advertencias",
			partida=None,
		)
		self.assertEqual(motivo, MENSAJE_LOTE_DESCARTADO)

	def test_aprobado_sin_borrador_no_es_elegible(self):
		"""Mutación que detecta: permitir «Aprobado» sin factura o con factura no borrador (docstatus != 0)."""
		for factura, docstatus in ((None, None), ("ACC-PINV-1", None), ("ACC-PINV-1", 1), ("ACC-PINV-1", 2)):
			with self.subTest(factura=factura, docstatus=docstatus):
				motivo = motivo_no_elegible(
					estado=ESTADO_APROBADO,
					factura_compra=factura,
					factura_docstatus=docstatus,
					periodo="EMP-2026-10",
					estado_periodo="Abierto",
					partida=_partida_ok(),
				)
				self.assertEqual(motivo, MENSAJE_LOTE_APROBADO_SIN_BORRADOR)

	def test_periodo_no_editable_devuelve_mensaje_de_validar_periodo_editable(self):
		"""Mutación que detecta: omitir la comprobación de período editable o evaluarla después de advertencias."""
		motivo = motivo_no_elegible(
			estado=ESTADO_RECIBIDO,
			periodo="EMP-2026-09",
			estado_periodo="Declarado",
			titulo_periodo="Septiembre 2026",
			advertencias="IVA distinto al 13 %",
			partida={"estado": ESTADO_DESCUADRADA, "problemas": ["Descuadre"], "avisos": []},
		)
		self.assertIn("Septiembre 2026 (EMP-2026-09)", motivo)
		self.assertIn("«Declarado»", motivo)

	def test_advertencias_devuelve_motivo_antes_que_partida(self):
		"""Mutación que detecta: omitir el filtro de advertencias o evaluar la partida antes."""
		motivo = motivo_no_elegible(
			estado=ESTADO_RECIBIDO,
			periodo="EMP-2026-10",
			estado_periodo="Abierto",
			advertencias="El IVA difiere del 13 %.",
			partida={"estado": ESTADO_DESCUADRADA, "problemas": ["Descuadre"], "avisos": []},
		)
		self.assertEqual(motivo, MENSAJE_LOTE_CON_ADVERTENCIAS)

	def test_partida_descuadrada_une_problemas_en_texto_plano(self):
		"""Mutación que detecta: aceptar una partida descuadrada o ignorar sus problemas."""
		motivo = motivo_no_elegible(
			estado=ESTADO_RECIBIDO,
			periodo="EMP-2026-10",
			estado_periodo="Abierto",
			partida={
				"estado": ESTADO_DESCUADRADA,
				"problemas": ["La partida no cuadra: Debe 100.00 y Haber 99.00.", "Revise el DTE."],
				"avisos": [MENSAJE_GASTO_POR_CLASIFICAR],
			},
		)
		self.assertEqual(motivo, "La partida no cuadra: Debe 100.00 y Haber 99.00. Revise el DTE.")

	def test_partida_incompleta_devuelve_problemas(self):
		"""Mutación que detecta: exigir solo estado != descuadrada en lugar de estado == cuadrada."""
		motivo = motivo_no_elegible(
			estado=ESTADO_RECIBIDO,
			periodo="EMP-2026-10",
			estado_periodo="Abierto",
			partida={
				"estado": ESTADO_INCOMPLETA,
				"problemas": ["Falta la cuenta «IVA crédito fiscal» de la empresa."],
				"avisos": [],
			},
		)
		self.assertEqual(motivo, "Falta la cuenta «IVA crédito fiscal» de la empresa.")

	def test_partida_con_gasto_por_clasificar_devuelve_mensaje_del_lote(self):
		"""Mutación que detecta: dejar pasar compras a «Gastos por clasificar» o no usar el mensaje de la decisión 3."""
		motivo = motivo_no_elegible(
			estado=ESTADO_RECIBIDO,
			periodo="EMP-2026-10",
			estado_periodo="Abierto",
			partida={
				"estado": ESTADO_CUADRADA,
				"problemas": [],
				"avisos": [MENSAJE_GASTO_POR_CLASIFICAR],
			},
		)
		self.assertEqual(motivo, MENSAJE_LOTE_GASTO_POR_CLASIFICAR)

	def test_partida_sin_proveedor_devuelve_aviso(self):
		"""Mutación que detecta: ignorar los avisos de la partida distintos de «Gastos por clasificar»."""
		motivo = motivo_no_elegible(
			estado=ESTADO_RECIBIDO,
			periodo="EMP-2026-10",
			estado_periodo="Abierto",
			partida={
				"estado": ESTADO_CUADRADA,
				"problemas": [],
				"avisos": [MENSAJE_SIN_PROVEEDOR],
			},
		)
		self.assertEqual(motivo, MENSAJE_SIN_PROVEEDOR)


class TestNormalizarListaDtesLote(unittest.TestCase):
	"""Cubre tope de 10, JSON, deduplicación y validación de entradas."""

	def test_acepta_hasta_10_y_deduplica_preservando_orden(self):
		"""Mutación que detecta: rechazar exactamente 10 DTE o alterar el orden al deduplicar."""
		diez = [f"DTE-{i}" for i in range(1, MAX_DTE_POR_TANDA + 1)]
		self.assertEqual(normalizar_lista_dtes_lote(diez), diez)
		self.assertEqual(
			normalizar_lista_dtes_lote(json.dumps(["DTE-2", "DTE-1", "DTE-2", " DTE-3 "])),
			["DTE-2", "DTE-1", "DTE-3"],
		)

	def test_rechaza_11_dte_con_mensaje_de_tope(self):
		"""Mutación que detecta: subir o eliminar el tope MAX_DTE_POR_TANDA = 10."""
		once = [f"DTE-{i}" for i in range(1, MAX_DTE_POR_TANDA + 2)]
		with self.assertRaises(ErrorLoteFactura) as ctx:
			normalizar_lista_dtes_lote(once)
		self.assertIn("10", str(ctx.exception))

	def test_rechaza_json_invalido_y_elementos_vacios(self):
		"""Mutación que detecta: aceptar payloads mal formados en el lote."""
		with self.assertRaises(ErrorLoteFactura) as ctx_json:
			normalizar_lista_dtes_lote("{no-es-json")
		self.assertIn("no es válida", str(ctx_json.exception))

		with self.assertRaises(ErrorLoteFactura) as ctx_vacio:
			normalizar_lista_dtes_lote(["DTE-1", "   "])
		self.assertIn("elemento 2", str(ctx_vacio.exception))


class TestAprobarLoteSimulado(unittest.TestCase):
	"""Verifica comportamiento del orquestador de lote sin MariaDB (tope, deadlock, permiso al validar y checklist)."""

	def test_tope_de_10_rechaza_tanda_sin_procesar_nada(self):
		"""Mutación que detecta: no validar el tope antes de consultar DTE."""
		ff = _frappe_falso()
		once = [f"DTE-{i}" for i in range(11)]
		with (
			patch.object(modulo_lote, "frappe", ff),
			patch.object(modulo_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(modulo_lote, "crear_factura_compra") as mock_crear,
		):
			with self.assertRaises(frappe.ValidationError) as ctx:
				modulo_lote.aprobar_lote_dte_compra(once)
			self.assertIn("10", str(ctx.exception))
			mock_crear.assert_not_called()
			ff.db.get_value.assert_not_called()

	def test_query_deadlock_devuelve_rechazado_con_mensaje_concurrente_y_rollback(self):
		"""Mutación que detecta: tratar QueryDeadlockError como error genérico o no hacer rollback."""
		ff = _frappe_falso()
		cabecera = frappe._dict(
			name="DTE-1",
			company="Emp A",
			numero_control="DTE-03-0001",
			emisor_nombre="Proveedor A",
			proveedor="Proveedor A",
		)
		doc_dte = frappe._dict(
			name="DTE-1",
			estado=ESTADO_RECIBIDO,
			periodo="EMP-2026-10",
			advertencias="",
			factura_compra=None,
			numero_control="DTE-03-0001",
			emisor_nombre="Proveedor A",
			proveedor="Proveedor A",
			clasif_origen="Empresa",
			clasif_tipo_operacion="1 - Gravada",
			clasif_clasificacion="2 - Gasto",
			clasif_sector="2 - Comercio",
			clasif_tipo_costo_gasto="2 - Gastos de administración sin donación",
		)
		info_periodo = frappe._dict(name="EMP-2026-10", estado="Abierto", titulo="Octubre 2026")

		def _get_value(doctype, name, fieldname=None, **_kw):
			if doctype == "KontaFlow DTE Compra" and name == "DTE-1":
				return cabecera
			if doctype == "KontaFlow Periodo" and name == "EMP-2026-10":
				return info_periodo
			return None

		ff.db.get_value.side_effect = _get_value
		ff.get_doc.return_value = doc_dte

		with (
			patch.object(modulo_lote, "frappe", ff),
			patch.object(modulo_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(util_lote, "frappe", ff),
			patch.object(util_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(util_lote, "_tiene_acceso", return_value=True),
			patch.object(modulo_lote, "calcular_partida_dte", return_value=(_partida_ok(), "USD")),
			patch.object(modulo_lote, "crear_factura_compra", side_effect=frappe.QueryDeadlockError()),
			patch.object(
				modulo_lote,
				"mensaje_conflicto_concurrente",
				return_value="Otro usuario modificó el período o sus DTE mientras se procesaba. Intente de nuevo.",
			),
		):
			salida = modulo_lote.aprobar_lote_dte_compra(["DTE-1"])

		self.assertEqual(len(salida), 1)
		self.assertEqual(salida[0]["resultado"], RESULTADO_RECHAZADO)
		self.assertIn("Otro usuario modificó", salida[0]["motivo"])
		ff.db.rollback.assert_called_once()
		ff.log_error.assert_not_called()

	def test_error_inesperado_hace_rollback_log_commit_y_continua(self):
		"""Mutación que detecta: detener el lote ante una excepción inesperada o no registrar Error Log."""
		ff = _frappe_falso()
		eventos: list[str] = []
		ff.db.rollback.side_effect = lambda: eventos.append("rollback")
		ff.log_error.side_effect = lambda **_kw: eventos.append("log_error")
		ff.db.commit.side_effect = lambda: eventos.append("commit")

		cab1 = frappe._dict(
			name="DTE-1",
			company="Emp A",
			numero_control="NC-1",
			emisor_nombre="Prov 1",
			proveedor="Prov 1",
		)
		cab2 = frappe._dict(
			name="DTE-2",
			company="Emp A",
			numero_control="NC-2",
			emisor_nombre="Prov 2",
			proveedor="Prov 2",
		)
		doc2 = frappe._dict(
			name="DTE-2",
			estado=ESTADO_CONTABILIZADO,
			periodo="EMP-2026-10",
			advertencias="",
			factura_compra="PINV-2",
			numero_control="NC-2",
			emisor_nombre="Prov 2",
			proveedor="Prov 2",
		)
		cabeceras_por_nombre = {"DTE-1": cab1, "DTE-2": cab2}

		def _get_value(doctype, name, fieldname=None, **_kw):
			if doctype == "KontaFlow DTE Compra":
				return cabeceras_por_nombre.get(name)
			return None

		def _get_doc(doctype, name):
			if doctype == "KontaFlow DTE Compra" and name == "DTE-1":
				raise RuntimeError("Fallo simulado")
			if doctype == "KontaFlow DTE Compra" and name == "DTE-2":
				return doc2
			raise AssertionError(f"get_doc inesperado: {doctype} {name}")

		ff.db.get_value.side_effect = _get_value
		ff.get_doc.side_effect = _get_doc

		with (
			patch.object(modulo_lote, "frappe", ff),
			patch.object(modulo_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(util_lote, "frappe", ff),
			patch.object(util_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(util_lote, "_tiene_acceso", return_value=True),
		):
			salida = modulo_lote.aprobar_lote_dte_compra(["DTE-1", "DTE-2"])

		self.assertEqual(salida[0]["resultado"], RESULTADO_ERROR)
		self.assertEqual(salida[0]["motivo"], MENSAJE_LOTE_ERROR_INESPERADO)
		self.assertEqual(salida[1]["resultado"], RESULTADO_OMITIDO)
		self.assertEqual(salida[1]["motivo"], MENSAJE_LOTE_YA_CONTABILIZADO)
		self.assertEqual(eventos, ["rollback", "log_error", "commit"])

	def test_submit_usa_permisos_sin_ignore_permissions(self):
		"""Mutación que detecta: llamar factura.submit(ignore_permissions=True) en el lote."""
		ff = _frappe_falso()
		cab = frappe._dict(
			name="DTE-1",
			company="Emp A",
			numero_control="NC-1",
			emisor_nombre="Prov 1",
			proveedor="Prov 1",
		)
		doc_dte = frappe._dict(
			name="DTE-1",
			estado=ESTADO_APROBADO,
			periodo="EMP-2026-10",
			advertencias="",
			factura_compra="PINV-1",
			numero_control="NC-1",
			emisor_nombre="Prov 1",
			proveedor="Prov 1",
			clasif_origen="Empresa",
			clasif_tipo_operacion="1 - Gravada",
			clasif_clasificacion="2 - Gasto",
			clasif_sector="2 - Comercio",
			clasif_tipo_costo_gasto="2 - Gastos de administración sin donación",
		)
		info_periodo = frappe._dict(name="EMP-2026-10", estado="Abierto", titulo="Octubre 2026")
		factura_mock = MagicMock()
		factura_mock.name = "PINV-1"

		def _get_value(doctype, name, fieldname=None, **_kw):
			if doctype == "KontaFlow DTE Compra" and name == "DTE-1":
				return cab
			if doctype == "KontaFlow Periodo" and name == "EMP-2026-10":
				return info_periodo
			if doctype == "Purchase Invoice" and name == "PINV-1" and fieldname == "docstatus":
				return 0
			return None

		def _get_doc(doctype, name):
			if doctype == "KontaFlow DTE Compra" and name == "DTE-1":
				return doc_dte
			if doctype == "Purchase Invoice" and name == "PINV-1":
				return factura_mock
			raise AssertionError(f"get_doc inesperado: {doctype} {name}")

		ff.db.get_value.side_effect = _get_value
		ff.get_doc.side_effect = _get_doc

		with (
			patch.object(modulo_lote, "frappe", ff),
			patch.object(modulo_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(util_lote, "frappe", ff),
			patch.object(util_lote, "_", side_effect=lambda s, *_a, **_kw: s),
			patch.object(util_lote, "_tiene_acceso", return_value=True),
			patch.object(modulo_lote, "calcular_partida_dte", return_value=(_partida_ok(), "USD")),
		):
			salida = modulo_lote.aprobar_lote_dte_compra(["DTE-1"])

		self.assertEqual(salida[0]["resultado"], RESULTADO_CONTABILIZADO)
		self.assertEqual(salida[0]["factura"], "PINV-1")
		factura_mock.submit.assert_called_once_with()

	def test_checklist_incluye_aprobados_sin_contabilizar_tras_por_revisar(self):
		"""Mutación que detecta: omitir o colocar en otro orden _verificar_dte_aprobados_sin_contabilizar."""
		lista = periodo_servicio.VERIFICADORES_CHECKLIST
		idx_revisar = lista.index(periodo_servicio._verificar_dte_por_revisar)
		idx_aprobados = lista.index(periodo_servicio._verificar_dte_aprobados_sin_contabilizar)
		self.assertEqual(idx_aprobados, idx_revisar + 1)


if __name__ == "__main__":
	unittest.main()
