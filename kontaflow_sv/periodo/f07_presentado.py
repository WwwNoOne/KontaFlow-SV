"""Versiones presentadas del F-07: guardado, copia en el período, comparación y protección (KF-14.3b).

Cada declaración queda como una fila de ``KontaFlow F07 Presentado``. La última versión de un período es
la vigente y de ella sale el arrastre al mes siguiente; los campos ``f07_*``, ``anexo{n}_*`` y
``acuse_f07*`` del período son solo una copia de esa versión.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from kontaflow_sv.anexos_f07.formato import CERO
from kontaflow_sv.anexos_f07.resumen import (
	DOCTYPE_F07_PRESENTADO,
	LINEAS_DESDE_REGLA_2,
	LINEAS_F07,
	ORIGEN_REMANENTE_MANUAL,
	REGLA_F07_ACTUAL,
	_decimal_desde_campo,
	comparar_anexos_f07,
	comparar_resumen_f07,
	ultima_version_f07,
)
from kontaflow_sv.anexos_f07.servicio import ANEXOS_VALIDOS
from kontaflow_sv.kontaflow_sv.doctype.kontaflow_f07_presentado.kontaflow_f07_presentado import (
	nombre_version_f07,
)
from kontaflow_sv.periodo.reglas import ESTADO_CERRADO

DOCTYPE_PERIODO = "KontaFlow Periodo"
TIPO_ORIGINAL = "Original"
TIPO_MODIFICATORIA = "Modificatoria"

_CAMPOS_ARCHIVO_VERSION: tuple[str, ...] = (
	"acuse_f07",
	*(f"anexo{codigo}_archivo" for codigo in ANEXOS_VALIDOS),
)
# Cambiar cualquiera de estos datos de un «File» movería o soltaría el archivo físico.
_CAMPOS_CONTENIDO_FILE: tuple[str, ...] = ("file_url", "is_private", "content_hash", "blob")
_CAMPOS_ADJUNTO_FILE: tuple[str, ...] = (
	"file_name",
	"attached_to_doctype",
	"attached_to_name",
	"attached_to_field",
)

RegistroArchivos = list[tuple[str | None, str | None]]


# ---------------------------------------------------------------------------
# Protección de los archivos presentados
# ---------------------------------------------------------------------------


def archivo_en_version_presentada(file_url: str | None) -> bool:
	"""Indica si alguna versión presentada del F-07 usa ``file_url`` como acuse o como anexo."""
	url = (file_url or "").strip()
	if not url:
		return False
	return bool(
		frappe.get_all(
			DOCTYPE_F07_PRESENTADO,
			or_filters={campo: url for campo in _CAMPOS_ARCHIVO_VERSION},
			pluck="name",
			limit_page_length=1,
		)
	)


def proteger_archivo_presentado(doc: Any, method: str | None = None) -> None:
	"""Hook ``File.before_validate``: impide cambiar un archivo de un F-07 presentado (incluye Administrator).

	Va antes de ``File.validate`` porque ahí Frappe ya mueve el archivo en disco al cambiar ``is_private``.
	Mira también la URL: Frappe comparte un mismo archivo físico entre los ``File`` de igual contenido, y
	hacer público uno cualquiera dejaría sin archivo a la versión presentada.
	"""
	if doc.is_new():
		if doc.get("attached_to_doctype") == DOCTYPE_F07_PRESENTADO and not doc.flags.registro_f07_autorizado:
			frappe.throw(
				_("No se pueden adjuntar archivos a un F-07 presentado."),
				title=_("Adjunto no permitido"),
			)
		return

	antes = frappe.db.get_value(
		"File", doc.name, [*_CAMPOS_CONTENIDO_FILE, *_CAMPOS_ADJUNTO_FILE], as_dict=True
	)
	if not antes:
		return
	if (
		doc.get("attached_to_doctype") == DOCTYPE_F07_PRESENTADO
		and antes.attached_to_doctype != DOCTYPE_F07_PRESENTADO
	):
		frappe.throw(
			_("No se pueden adjuntar archivos a un F-07 presentado."),
			title=_("Adjunto no permitido"),
		)

	campos = list(_CAMPOS_CONTENIDO_FILE)
	if antes.attached_to_doctype in (DOCTYPE_F07_PRESENTADO, DOCTYPE_PERIODO):
		campos.extend(_CAMPOS_ADJUNTO_FILE)
	if all(str(antes.get(campo) or "") == str(doc.get(campo) or "") for campo in campos):
		return
	if antes.attached_to_doctype == DOCTYPE_F07_PRESENTADO or archivo_en_version_presentada(antes.file_url):
		frappe.throw(
			_("Este archivo pertenece a un F-07 presentado y no se puede modificar."),
			title=_("Modificación no permitida"),
		)


# ---------------------------------------------------------------------------
# Lectura y comparación de versiones
# ---------------------------------------------------------------------------


def cargar_version_vigente(periodo: str) -> Any | None:
	"""Devuelve el documento de la última versión presentada de ``periodo`` o ``None``."""
	ultima = ultima_version_f07(periodo)
	return frappe.get_doc(DOCTYPE_F07_PRESENTADO, ultima["name"]) if ultima else None


def bloquear_versiones(periodo: str) -> str | None:
	"""Bloquea las versiones de ``periodo`` (``FOR UPDATE``) y devuelve el nombre de la última confirmada."""
	filas = frappe.db.sql(
		f"SELECT `name` FROM `tab{DOCTYPE_F07_PRESENTADO}` WHERE `periodo` = %(periodo)s "
		"ORDER BY `version` DESC FOR UPDATE",
		{"periodo": periodo},
	)
	return filas[0][0] if filas else None


def importes_calculados(version: Any) -> dict[str, Decimal | None]:
	"""Importes que calculó el sistema al presentar; ``None`` en las líneas que la regla de entonces no tenía."""
	regla = int(version.get("regla") or 0)
	return {
		linea: (
			None
			if regla < REGLA_F07_ACTUAL and linea in LINEAS_DESDE_REGLA_2 and linea != "iva_a_pagar"
			else _decimal_desde_campo(version.get(linea))
		)
		for linea, _etiqueta in LINEAS_F07
	}


def importes_presentados(version: Any) -> dict[str, Decimal | None]:
	"""Importes que el contador presentó; el excedente es ``None`` si no se conoce (no equivale a 0.00)."""
	return {
		"remanente": _decimal_desde_campo(version.get("remanente_siguiente_presentado")),
		"excedente": (
			_decimal_desde_campo(version.get("excedente_siguiente_presentado"))
			if int(version.get("excedente_presentado_conocido") or 0)
			else None
		),
		"iva_a_pagar": _decimal_desde_campo(version.get("iva_a_pagar_presentado")),
	}


def diferencias_desde_presentacion(
	version: Any,
	*,
	resumen_actual: Mapping[str, Any],
	anexos_actuales: Iterable[Mapping[str, Any]],
) -> list[dict[str, Any]]:
	"""Compara lo **calculado** al presentar ``version`` y sus anexos con los datos actuales del mes."""
	presentados = {
		codigo: {
			"filas": version.get(f"anexo{codigo}_filas"),
			"sha256": version.get(f"anexo{codigo}_sha256"),
		}
		for codigo in ANEXOS_VALIDOS
	}
	return [
		*comparar_resumen_f07(
			importes_calculados(version), resumen_actual, regla=int(version.get("regla") or 0)
		),
		*comparar_anexos_f07(presentados, anexos_actuales),
	]


def texto_diferencias(diferencias: Iterable[Mapping[str, Any]]) -> str:
	"""Resume las diferencias en una línea legible para avisos y bitácora."""
	return "; ".join(
		_("{0}: presentado {1}, actual {2}").format(d["etiqueta"], d["presentado"], d["actual"])
		for d in diferencias
	)


def aviso_f07_anterior(version: Any | None, referencia: Mapping[str, Any] | None) -> str | None:
	"""Avisa en un mes ya presentado que el F-07 del mes anterior cambió después (KF-14.3 §7).

	Los importes de este mes no se tocan. Si el mes anterior se presentó por primera vez después de este,
	solo se avisa cuando los saldos usados no coinciden con los presentados.
	"""
	if version is None or referencia is None or referencia.get("version") is None:
		return None
	posterior = get_datetime(referencia["registrado_en"]) > get_datetime(version.get("registrado_en"))

	def _saldo_distinto(saldo: str, conocido: bool) -> bool:
		if not conocido or referencia[saldo] is None:
			return False
		if not posterior and version.get(f"{saldo}_origen") == ORIGEN_REMANENTE_MANUAL:
			return False
		return _decimal_desde_campo(version.get(f"{saldo}_anterior")) != referencia[saldo]

	saldos_distintos = _saldo_distinto("remanente", True) or _saldo_distinto(
		"excedente", int(version.get("regla") or 0) >= REGLA_F07_ACTUAL
	)
	if posterior and referencia.get("tipo") == TIPO_ORIGINAL:
		if not saldos_distintos:
			return None
		return _(
			"El F-07 de {0} se presentó después de este: revise si corresponde una modificatoria."
		).format(referencia["titulo"])
	if posterior or saldos_distintos:
		return _(
			"El F-07 de {0} se modificó después de presentar este: revise si corresponde otra modificatoria."
		).format(referencia["titulo"])
	return None


def serializar_version(version: Any) -> dict[str, Any]:
	"""Serializa una versión presentada para la API (importes como texto de dos decimales)."""
	calculados = importes_calculados(version)
	presentados = importes_presentados(version)

	def _texto(valor: Decimal | None) -> str | None:
		return f"{valor:.2f}" if valor is not None else None

	fecha = version.get("fecha_presentacion")
	return {
		"name": version.get("name"),
		"version": int(version.get("version") or 0),
		"tipo": version.get("tipo") or "",
		"motivo": version.get("motivo") or "",
		"numero_declaracion": version.get("numero_declaracion") or "",
		"fecha_presentacion": str(fecha) if fecha else None,
		"usuario": version.get("usuario") or "",
		"registrado_en": str(version.get("registrado_en") or ""),
		"acuse": {
			"archivo": version.get("acuse_f07") or "",
			"nombre_archivo": version.get("acuse_f07_nombre") or "",
			"sha256": version.get("acuse_f07_sha256") or "",
		},
		"regla": int(version.get("regla") or 0),
		"calculado": {linea: _texto(valor) for linea, valor in calculados.items()},
		"remanente_siguiente_presentado": _texto(presentados["remanente"]),
		"excedente_siguiente_presentado": _texto(presentados["excedente"]),
		"iva_a_pagar_presentado": _texto(presentados["iva_a_pagar"]),
		"nota_diferencia": version.get("nota_diferencia") or "",
		"anexos": [
			{
				"anexo": codigo,
				"archivo": version.get(f"anexo{codigo}_archivo") or "",
				"sha256": version.get(f"anexo{codigo}_sha256") or "",
				"filas": int(version.get(f"anexo{codigo}_filas") or 0),
			}
			for codigo in ANEXOS_VALIDOS
		],
	}


def listar_versiones(periodo: str) -> list[dict[str, Any]]:
	"""Devuelve todas las versiones presentadas de ``periodo``, de la más reciente a la primera."""
	filas = frappe.get_all(
		DOCTYPE_F07_PRESENTADO,
		filters={"periodo": periodo},
		fields=["*"],
		order_by="version desc",
		limit_page_length=0,
	)
	return [serializar_version(fila) for fila in filas]


# ---------------------------------------------------------------------------
# Escritura
# ---------------------------------------------------------------------------


def adjuntar_copia(origen: Any, doctype: str, nombre: str, campo: str) -> None:
	"""Adjunta a ``(doctype, nombre, campo)`` el mismo archivo físico de ``origen``, sin leer ni escribir bytes."""
	destino = {
		"attached_to_doctype": doctype,
		"attached_to_name": nombre,
		"attached_to_field": campo,
		"file_url": origen.get("file_url"),
	}
	if frappe.db.exists("File", destino):
		return
	copia = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": origen.get("file_name"),
			"content_hash": origen.get("content_hash"),
			"file_size": origen.get("file_size"),
			"blob": origen.get("blob"),
			"is_private": 1,
			**destino,
		}
	)
	copia.flags.copy_from_existing_file = True
	copia.flags.registro_f07_autorizado = True
	copia.insert(ignore_permissions=True)


def _guardar_anexo(
	nombre_version: str,
	anexo: Mapping[str, Any],
	archivos_creados: RegistroArchivos,
) -> Any:
	"""Guarda el CSV de un anexo adjunto a la versión y comprueba en disco que es idéntico al generado."""
	archivo = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": anexo["nombre"],
			"attached_to_doctype": DOCTYPE_F07_PRESENTADO,
			"attached_to_name": nombre_version,
			"attached_to_field": f"anexo{anexo['anexo']}_archivo",
			"is_private": 1,
			"content": anexo["contenido"],
		}
	)
	archivo.flags.ignore_duplicate_entry_error = True
	archivo.flags.registro_f07_autorizado = True
	try:
		archivo.insert(ignore_permissions=True)
	finally:
		# También si la inserción falla después de escribir en disco: quien llama limpia el huérfano.
		if archivo.get("file_url"):
			archivos_creados.append((archivo.get_full_path(), archivo.file_url))
	# «get_content» devolvería lo que hay en memoria; la huella debe ser la del archivo guardado.
	en_disco = Path(archivo.get_full_path()).read_bytes()
	if hashlib.sha256(en_disco).hexdigest() != anexo["sha256"]:
		frappe.throw(
			_("No se pudo guardar el anexo {0} tal como se generó. No se registró el F-07.").format(
				anexo["anexo"]
			),
			title=_("Anexo no guardado"),
		)
	return archivo


def copiar_version_al_periodo(doc: Any, version: Any) -> None:
	"""Copia en el período los importes, anexos y acuse de ``version`` y la deja como vigente."""
	for linea, _etiqueta in LINEAS_F07:
		doc.set(f"f07_{linea}", version.get(linea))
	doc.f07_regla = version.get("regla")
	doc.f07_remanente_origen = version.get("remanente_origen") or ""
	doc.f07_excedente_origen = version.get("excedente_origen") or ""
	for codigo in ANEXOS_VALIDOS:
		doc.set(f"anexo{codigo}_archivo", version.get(f"anexo{codigo}_archivo") or None)
		doc.set(f"anexo{codigo}_sha256", version.get(f"anexo{codigo}_sha256") or None)
		doc.set(f"anexo{codigo}_filas", version.get(f"anexo{codigo}_filas") or 0)
	doc.acuse_f07 = version.get("acuse_f07")
	doc.acuse_f07_sha256 = version.get("acuse_f07_sha256")
	doc.acuse_f07_subido_por = version.get("usuario")
	doc.acuse_f07_subido_en = version.get("registrado_en")
	doc.f07_vigente = version.name


def _vaciar_f07_del_periodo(doc: Any) -> None:
	for linea, _etiqueta in LINEAS_F07:
		doc.set(f"f07_{linea}", CERO)
	doc.f07_regla = 0
	doc.f07_remanente_origen = ""
	doc.f07_excedente_origen = ""
	for codigo in ANEXOS_VALIDOS:
		doc.set(f"anexo{codigo}_archivo", None)
		doc.set(f"anexo{codigo}_sha256", None)
		doc.set(f"anexo{codigo}_filas", 0)
	doc.acuse_f07 = None
	doc.acuse_f07_sha256 = None
	doc.acuse_f07_subido_por = None
	doc.acuse_f07_subido_en = None
	doc.f07_vigente = None


def crear_version(
	doc: Any,
	*,
	numero_version: int,
	tipo: str,
	motivo: str,
	usuario: str,
	registrado_en: Any,
	acuse: Any,
	acuse_nombre: str,
	acuse_sha256: str,
	numero_declaracion: str,
	fecha_presentacion: Any,
	resumen: Mapping[str, Any],
	presentados: Mapping[str, Decimal],
	nota: str,
	anexos: Iterable[Mapping[str, Any]],
	archivos_creados: RegistroArchivos,
) -> Any:
	"""Guarda una versión nueva con sus archivos y la copia en ``doc`` (sin guardar el período).

	Debe llamarse dentro de un savepoint. Los archivos creados se anotan en ``archivos_creados`` para que
	quien llama los borre del disco si algo falla después.
	"""
	nombre = nombre_version_f07(doc.name, numero_version)
	datos: dict[str, Any] = {
		"doctype": DOCTYPE_F07_PRESENTADO,
		"periodo": doc.name,
		"company": doc.company,
		"version": numero_version,
		"tipo": tipo,
		"motivo": motivo,
		"numero_declaracion": numero_declaracion,
		"fecha_presentacion": fecha_presentacion,
		"usuario": usuario,
		"registrado_en": registrado_en,
		"acuse_f07": acuse.file_url,
		"acuse_f07_nombre": acuse_nombre,
		"acuse_f07_sha256": acuse_sha256,
		"regla": int(resumen["regla"]),
		"remanente_origen": resumen["remanente_origen"],
		"excedente_origen": resumen["excedente_origen"],
		"remanente_siguiente_presentado": presentados["remanente"],
		"excedente_siguiente_presentado": presentados["excedente"],
		"excedente_presentado_conocido": 1,
		"iva_a_pagar_presentado": presentados["iva_a_pagar"],
		"nota_diferencia": nota,
		**{linea: resumen[linea] for linea, _etiqueta in LINEAS_F07},
	}
	archivos: list[tuple[str, Any]] = [("acuse_f07", acuse)]
	for anexo in anexos:
		codigo = anexo["anexo"]
		datos[f"anexo{codigo}_filas"] = anexo["filas"]
		if anexo["filas"] > 0:
			archivo = _guardar_anexo(nombre, anexo, archivos_creados)
			datos[f"anexo{codigo}_archivo"] = archivo.file_url
			datos[f"anexo{codigo}_sha256"] = anexo["sha256"]
			archivos.append((f"anexo{codigo}_archivo", archivo))
	adjuntar_copia(acuse, DOCTYPE_F07_PRESENTADO, nombre, "acuse_f07")

	version = frappe.get_doc(datos)
	version.flags.registro_autorizado = True
	version.insert(ignore_permissions=True)

	# El período conserva sus propios adjuntos: el formulario y las descargas los buscan ahí.
	for campo, archivo in archivos:
		adjuntar_copia(archivo, DOCTYPE_PERIODO, doc.name, campo)
	copiar_version_al_periodo(doc, version)
	doc.f07_reabierto = 0
	return version


def corregir_acuse(
	version: Any,
	*,
	acuse: Any,
	acuse_nombre: str,
	acuse_sha256: str,
	numero_declaracion: str,
	fecha_presentacion: Any,
) -> None:
	"""Sustituye el acuse equivocado de ``version``; el archivo anterior queda guardado y adjunto."""
	adjuntar_copia(acuse, DOCTYPE_F07_PRESENTADO, version.name, "acuse_f07")
	adjuntar_copia(acuse, DOCTYPE_PERIODO, version.periodo, "acuse_f07")
	version.acuse_f07 = acuse.file_url
	version.acuse_f07_nombre = acuse_nombre
	version.acuse_f07_sha256 = acuse_sha256
	version.numero_declaracion = numero_declaracion
	version.fecha_presentacion = fecha_presentacion
	version.flags.correccion_acuse_autorizada = True
	try:
		version.save(ignore_permissions=True)
	finally:
		version.flags.correccion_acuse_autorizada = False


def retirar_version_del_periodo(version: Any) -> None:
	"""Al borrar una versión (solo System Manager), devuelve el período a la versión anterior o lo vacía."""
	usuario = frappe.session.user
	if usuario != "Administrator" and "System Manager" not in frappe.get_roles(usuario):
		frappe.throw(
			_("Solo un administrador del sistema puede eliminar un F-07 presentado."),
			frappe.PermissionError,
		)
	if not frappe.db.exists(DOCTYPE_PERIODO, version.periodo):
		return
	doc = frappe.get_doc(DOCTYPE_PERIODO, version.periodo, for_update=True)
	restantes = frappe.get_all(
		DOCTYPE_F07_PRESENTADO,
		filters={"periodo": doc.name, "name": ["!=", version.name]},
		fields=["name", "version"],
		order_by="version desc",
		limit_page_length=1,
	)
	era_vigente = not restantes or int(restantes[0]["version"]) < int(version.version)
	if era_vigente:
		if doc.estado == ESTADO_CERRADO:
			frappe.throw(
				_("Reabra el período antes de eliminar su F-07 presentado vigente."),
				title=_("Eliminación no permitida"),
			)
		if restantes:
			copiar_version_al_periodo(doc, frappe.get_doc(DOCTYPE_F07_PRESENTADO, restantes[0]["name"]))
			# Lo que sigue ya no es la corrección de un acuse: el próximo registro es otra modificatoria.
			doc.f07_reabierto = 1
		else:
			_vaciar_f07_del_periodo(doc)
			doc.f07_reabierto = 0
	doc.append(
		"bitacora",
		{
			"fecha": now_datetime(),
			"usuario": usuario,
			"estado_anterior": doc.estado,
			"estado_nuevo": doc.estado,
			"motivo": _("Se eliminó el F-07 presentado, versión {0} ({1}): acuse {2} (SHA-256 {3})").format(
				version.version,
				version.tipo,
				version.acuse_f07_nombre or Path(version.acuse_f07 or "").name,
				(version.acuse_f07_sha256 or "")[:12],
			),
		},
	)
	doc.flags.transicion_autorizada = True
	doc.save(ignore_permissions=True)
