import frappe

from kontaflow_sv.anexos_f07.servicio import (
	generar_anexo_f07,
	normalizar_anexo,
	normalizar_formato,
	normalizar_version_f07,
	registrar_descarga_anexo,
)
from kontaflow_sv.bandeja.servicio import (
	DOCTYPE_DTE_VENTA,
)
from kontaflow_sv.bandeja.servicio import (
	cambiar_estado_dte as _cambiar_estado_dte,
)
from kontaflow_sv.bandeja.servicio import (
	marcar_devolucion_dte_venta as _marcar_devolucion_dte_venta,
)
from kontaflow_sv.bandeja.servicio import (
	mover_dte_de_periodo as _mover_dte_de_periodo,
)
from kontaflow_sv.bandeja.servicio import (
	obtener_dte_original as _obtener_dte_original,
)
from kontaflow_sv.bandeja.servicio import (
	periodos_destino_dte as _periodos_destino_dte,
)
from kontaflow_sv.catalogo_cuentas.servicio import (
	importar_catalogo_cuentas as _importar_catalogo_cuentas,
)
from kontaflow_sv.clasificacion.lote import (
	aplicar_clasificacion_por_defecto_lote as _aplicar_clasificacion_por_defecto_lote,
)
from kontaflow_sv.clasificacion.lote import (
	clasificar_lote_dte_compra as _clasificar_lote_dte_compra,
)
from kontaflow_sv.clasificacion.servicio import (
	clasificar_dte_compra as _clasificar_dte_compra,
)
from kontaflow_sv.configuracion.alta_empresa import (
	aplicar_cuentas_operativas as _aplicar_cuentas_operativas,
)
from kontaflow_sv.configuracion.alta_empresa import (
	crear_empresa_sv as _crear_empresa_sv,
)
from kontaflow_sv.configuracion.alta_empresa import (
	estado_alta_empresa as _estado_alta_empresa,
)
from kontaflow_sv.configuracion.campos_fiscales import (
	listar_definicion_campos_fiscales as _listar_definicion_campos_fiscales,
)
from kontaflow_sv.configuracion.crear_cuenta_iva import (
	crear_cuenta_iva_credito as _crear_cuenta_iva_credito,
)
from kontaflow_sv.configuracion.cuentas_enlace import (
	aplicar_cuentas_enlace_empresa as _aplicar_cuentas_enlace,
)
from kontaflow_sv.configuracion.cuentas_enlace import (
	listar_papeles_cuentas_enlace as _listar_papeles_cuentas_enlace,
)
from kontaflow_sv.configuracion.cuentas_enlace import (
	obtener_propuesta_cuentas_enlace as _proponer_cuentas_enlace,
)
from kontaflow_sv.configuracion.impuestos_sv import (
	instalar_impuestos_sv as _instalar_impuestos_sv,
)
from kontaflow_sv.configuracion.inventario import (
	listar_metodos_valuacion as _listar_metodos_valuacion,
)
from kontaflow_sv.configuracion.sitio_sv import (
	configurar_sitio_sv as _configurar_sitio_sv,
)
from kontaflow_sv.factura_compra.lote import (
	aprobar_lote_dte_compra as _aprobar_lote_dte_compra,
)
from kontaflow_sv.factura_compra.servicio import (
	crear_factura_compra as _crear_factura_compra,
)
from kontaflow_sv.factura_venta.lote import (
	aprobar_lote_dte_venta as _aprobar_lote_dte_venta,
)
from kontaflow_sv.factura_venta.servicio import (
	crear_factura_venta as _crear_factura_venta,
)
from kontaflow_sv.ingesta.lote import ingestar_lote_dte_compra as _ingestar_lote_dte_compra
from kontaflow_sv.ingesta.lote import ingestar_lote_dte_venta as _ingestar_lote_dte_venta
from kontaflow_sv.ingesta.servicio import ingestar_dte_compra as _ingestar_dte_compra
from kontaflow_sv.libro_compras.consulta import MODO_DEFINITIVO
from kontaflow_sv.libro_compras.exportacion import generar_libro_compras
from kontaflow_sv.libro_ventas.exportacion import (
	LIBRO_CONTRIBUYENTES,
	generar_libro_ventas,
)
from kontaflow_sv.panel.servicio import (
	panel_despacho as _panel_despacho,
)
from kontaflow_sv.panel.servicio import (
	panel_despacho_impuestos as _panel_despacho_impuestos,
)
from kontaflow_sv.partida.servicio import (
	vista_previa_partida_compra as _vista_previa_partida_compra,
)
from kontaflow_sv.partida.servicio_venta import (
	vista_previa_partida_venta as _vista_previa_partida_venta,
)
from kontaflow_sv.periodo.reglas import (
	ESTADO_CERRADO,
)
from kontaflow_sv.periodo.reglas import (
	serializar_resumen_verificacion as _serializar_resumen_verificacion,
)
from kontaflow_sv.periodo.servicio import (
	DOCTYPE_PERIODO,
)
from kontaflow_sv.periodo.servicio import (
	cambiar_estado_periodo as _cambiar_estado_periodo,
)
from kontaflow_sv.periodo.servicio import (
	checklist_periodo as _checklist_periodo,
)
from kontaflow_sv.periodo.servicio import (
	estado_impuestos_periodo as _estado_impuestos_periodo,
)
from kontaflow_sv.periodo.servicio import (
	indicar_remanente_anterior as _indicar_remanente_anterior,
)
from kontaflow_sv.periodo.servicio import (
	periodo_de as _periodo_de,
)
from kontaflow_sv.periodo.servicio import (
	registrar_acuse_f07 as _registrar_acuse_f07,
)
from kontaflow_sv.periodo.servicio import (
	verificar_periodo as _verificar_periodo,
)
from kontaflow_sv.proveedores.servicio import (
	asignar_cuenta_gasto_proveedor as _asignar_cuenta_gasto_proveedor,
)
from kontaflow_sv.proveedores.servicio import (
	cuenta_gasto_proveedor as _cuenta_gasto_proveedor,
)
from kontaflow_sv.proveedores.servicio import (
	quitar_cuenta_gasto_proveedor as _quitar_cuenta_gasto_proveedor,
)
from kontaflow_sv.usuarios.espacio import (
	contexto_trabajo as _contexto_trabajo,
)
from kontaflow_sv.usuarios.espacio import (
	empresa_de_documento as _empresa_de_documento,
)
from kontaflow_sv.usuarios.espacio import (
	fijar_empresa_trabajo as _fijar_empresa_trabajo,
)
from kontaflow_sv.usuarios.reglas import ROL_AUXILIAR
from kontaflow_sv.usuarios.servicio import (
	asignar_empresa_usuario as _asignar_empresa_usuario,
)
from kontaflow_sv.usuarios.servicio import (
	cambiar_estado_usuario as _cambiar_estado_usuario,
)
from kontaflow_sv.usuarios.servicio import (
	cambiar_perfil_usuario as _cambiar_perfil_usuario,
)
from kontaflow_sv.usuarios.servicio import (
	crear_usuario_despacho as _crear_usuario_despacho,
)
from kontaflow_sv.usuarios.servicio import (
	generar_enlace_contrasena_usuario as _generar_enlace_contrasena_usuario,
)
from kontaflow_sv.usuarios.servicio import (
	listar_usuarios_despacho as _listar_usuarios_despacho,
)


@frappe.whitelist(methods=["POST"])
def ingestar_dte_compra(company: str, dte_json: str) -> dict:
	"""Registra un DTE de compra (CCF v3/v4, NC/ND v4 o FSE v2 en JSON) como borrador de la empresa indicada.

	El tipo se toma de ``identificacion.tipoDte`` y la versión de ``identificacion.version``; cualquier otra combinación se rechaza.
	"""
	return _ingestar_dte_compra(company, dte_json)


@frappe.whitelist(methods=["POST"])
def ingestar_lote_dte_compra(company: str, archivos: list | str) -> list[dict]:
	"""Registra un lote de hasta 10 archivos JSON de DTE de compra para la empresa indicada."""
	return _ingestar_lote_dte_compra(company, archivos)


@frappe.whitelist(methods=["POST"])
def ingestar_lote_dte_venta(company: str, archivos: list | str) -> list[dict]:
	"""Registra un lote de hasta 10 archivos JSON de DTE de venta para la empresa indicada."""
	return _ingestar_lote_dte_venta(company, archivos)


@frappe.whitelist(methods=["POST"])
def exportar_libro_compras(company: str = "", periodo: str = "", modo: str = "") -> None:
	"""Descarga los DTE de los tipos 03, 05, 06 y 14 del período en un libro de Excel."""
	modo_efectivo = modo or MODO_DEFINITIVO
	nombre, contenido = generar_libro_compras(company, periodo, modo_efectivo)
	frappe.response.update(
		type="download",
		filename=nombre,
		filecontent=contenido,
		content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
	)


@frappe.whitelist(methods=["POST"])
def exportar_libro_ventas(
	company: str = "",
	periodo: str = "",
	modo: str = "",
	libro: str = "",
) -> None:
	"""Descarga el Libro de Ventas (Contribuyentes o Consumidor final) del período en Excel."""
	modo_efectivo = modo or MODO_DEFINITIVO
	libro_efectivo = libro or LIBRO_CONTRIBUYENTES
	nombre, contenido, _filas = generar_libro_ventas(company, periodo, modo_efectivo, libro_efectivo)
	frappe.response.update(
		type="download",
		filename=nombre,
		filecontent=contenido,
		content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
	)


@frappe.whitelist(methods=["POST"])
def exportar_anexo_f07(
	company: str = "",
	periodo: str = "",
	anexo: str = "",
	formato: str = "csv",
	version: str | int | None = None,
) -> None:
	"""Descarga el anexo 1, 2, 3 o 5 del F-07 en formato CSV (portal) o Excel de revisión.

	``version`` pide el CSV tal como se presentó en esa versión del F-07.
	"""
	fmt = normalizar_formato(formato or "csv")
	nombre, contenido, filas = generar_anexo_f07(
		company, periodo, anexo, fmt, incluir_conteo=True, version=version
	)
	if fmt == "csv":
		datos_periodo = (
			frappe.db.get_value(DOCTYPE_PERIODO, periodo, ["estado", "acuse_f07"], as_dict=True) or {}
		)
		es_cerrado_legado = (
			datos_periodo.get("estado") == ESTADO_CERRADO
			and not (datos_periodo.get("acuse_f07") or "").strip()
		)
		if not es_cerrado_legado:
			registrar_descarga_anexo(
				periodo=periodo,
				company=company,
				anexo=normalizar_anexo(anexo),
				contenido=contenido,
				filas=filas,
				version_f07=normalizar_version_f07(version),
			)
	content_type = (
		"text/csv; charset=windows-1252"
		if fmt == "csv"
		else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
	)
	frappe.response.update(
		type="download",
		filename=nombre,
		filecontent=contenido,
		content_type=content_type,
	)


@frappe.whitelist(methods=["POST"])
def importar_catalogo_cuentas(
	company: str,
	file_url: str,
	mapa_clases: dict | str | None = None,
	excluir_clases: list | str | None = None,
	confirmar: int = 0,
) -> dict:
	"""Previsualiza (``confirmar=0``) o importa (``confirmar=1``) el catálogo de cuentas Excel de una empresa."""
	return _importar_catalogo_cuentas(
		company=company,
		file_url=file_url,
		mapa_clases=mapa_clases,
		excluir_clases=excluir_clases,
		confirmar=confirmar,
	)


@frappe.whitelist()
def papeles_cuentas_enlace() -> list[dict]:
	"""Devuelve la definición ordenada de todos los papeles de cuentas de enlace SV."""
	frappe.only_for(("Accounts Manager", "System Manager"))
	return _listar_papeles_cuentas_enlace()


@frappe.whitelist()
def definicion_campos_fiscales() -> list[dict]:
	"""Devuelve la definición de los campos fiscales SV (tipo, opciones, catálogo y filtros)."""
	frappe.only_for(("Accounts Manager", "System Manager"))
	return _listar_definicion_campos_fiscales()


@frappe.whitelist()
def metodos_valuacion_inventario() -> list[dict]:
	"""Devuelve los métodos de valuación de inventario válidos y sus etiquetas en español."""
	frappe.only_for(("Accounts Manager", "System Manager"))
	return _listar_metodos_valuacion()


@frappe.whitelist()
def proponer_cuentas_enlace(company: str) -> dict:
	"""Devuelve la propuesta automática de cuentas de enlace, las asignaciones actuales y los obligatorios faltantes."""
	return _proponer_cuentas_enlace(company=company)


@frappe.whitelist(methods=["POST"])
def aplicar_cuentas_enlace(company: str, cuentas: dict | str, confirmar: int = 0) -> dict:
	"""Valida (``confirmar=0``) o guarda (``confirmar=1``) las cuentas de enlace de una empresa."""
	return _aplicar_cuentas_enlace(company=company, cuentas=cuentas, confirmar=confirmar)


@frappe.whitelist(methods=["POST"])
def crear_cuenta_iva_credito(
	company: str,
	forma: str,
	madre: str | None = None,
	confirmar: int = 0,
	asignar: int = 1,
) -> dict:
	"""Previsualiza (``confirmar=0``) o crea (``confirmar=1``) la cuenta «IVA crédito fiscal» de una empresa."""
	return _crear_cuenta_iva_credito(
		company=company,
		forma=forma,
		madre=madre,
		confirmar=confirmar,
		asignar=asignar,
	)


@frappe.whitelist(methods=["POST"])
def instalar_impuestos_sv(company: str, confirmar: int = 0) -> dict:
	"""Previsualiza (``confirmar=0``) o instala/actualiza (``confirmar=1``) las plantillas de impuestos SV de una empresa."""
	return _instalar_impuestos_sv(company=company, confirmar=confirmar)


@frappe.whitelist(methods=["POST"])
def configurar_sitio_sv(confirmar: int = 0, anio_inicial: int | None = None) -> dict:
	"""Previsualiza (``confirmar=0``) o aplica (``confirmar=1``) la configuración base SV del sitio."""
	return _configurar_sitio_sv(confirmar=confirmar, anio_inicial=anio_inicial)


@frappe.whitelist(methods=["POST"])
def crear_empresa_sv(datos: dict | str, confirmar: int = 0) -> dict:
	"""Previsualiza (``confirmar=0``) o crea (``confirmar=1``) una empresa SV."""
	return _crear_empresa_sv(datos=datos, confirmar=confirmar)


@frappe.whitelist()
def estado_alta_empresa(company: str) -> dict:
	"""Devuelve el estado de los 7 pasos del alta de una empresa SV."""
	return _estado_alta_empresa(company=company)


@frappe.whitelist(methods=["POST"])
def aplicar_cuentas_operativas(
	company: str,
	cuenta_redondeo: str | None = None,
	confirmar: int = 0,
) -> dict:
	"""Previsualiza (``confirmar=0``) o aplica (``confirmar=1``) redondeo, centro de costo y modos de pago."""
	return _aplicar_cuentas_operativas(
		company=company,
		cuenta_redondeo=cuenta_redondeo,
		confirmar=confirmar,
	)


@frappe.whitelist(methods=["POST"])
def cambiar_estado_periodo(
	periodo: str,
	nuevo_estado: str,
	motivo: str = "",
	confirmacion: str = "",
) -> dict:
	"""Cambia el estado de un período contable aplicando las reglas de transición y permisos."""
	return _cambiar_estado_periodo(
		periodo=periodo,
		nuevo_estado=nuevo_estado,
		motivo=motivo,
		confirmacion=confirmacion,
	)


@frappe.whitelist()
def verificar_periodo(periodo: str, nuevo_estado: str) -> dict:
	"""Verifica bloqueos, avisos y resumen del libro definitivo antes de declarar o cerrar el período."""
	resultado = _verificar_periodo(periodo=periodo, nuevo_estado=nuevo_estado)
	return {
		"bloqueos": list(resultado["bloqueos"]),
		"avisos": list(resultado["avisos"]),
		"resumen": _serializar_resumen_verificacion(resultado["resumen"]),
		"requiere_motivo": bool(resultado["requiere_motivo"]),
		"diferencias": list(resultado["diferencias"]),
	}


@frappe.whitelist()
def checklist_periodo(periodo: str) -> list[dict]:
	"""Calcula la lista de verificación del período contable indicado."""
	return _checklist_periodo(periodo=periodo)


@frappe.whitelist(methods=["POST"])
def periodo_de(company: str, anio: int | str, mes: int | str) -> dict:
	"""Devuelve el período contable de la empresa y mes indicados, creándolo abierto si no existe."""
	return _periodo_de(company=company, anio=anio, mes=mes)


@frappe.whitelist(methods=["POST"])
def indicar_remanente_anterior(
	periodo: str,
	monto: str | float | int | None = None,
	nota: str = "",
	excedente: str | float | int | None = None,
	usar_f07_anterior: int | str | bool = 0,
) -> dict:
	"""Indica el remanente de crédito fiscal y/o el excedente del mes anterior, o vuelve al F-07 presentado."""
	return _indicar_remanente_anterior(
		periodo=periodo,
		monto=monto,
		nota=nota,
		excedente=excedente,
		usar_f07_anterior=usar_f07_anterior,
	)


@frappe.whitelist(methods=["POST"])
def registrar_acuse_f07(
	periodo: str,
	file_url: str,
	numero_declaracion: str | int = "",
	fecha_presentacion: str | None = None,
	remanente_presentado: str | float | int | None = None,
	excedente_presentado: str | float | int | None = None,
	iva_a_pagar_presentado: str | float | int | None = None,
	nota: str = "",
	motivo: str = "",
) -> dict:
	"""Registra el acuse del F-07: guarda la versión presentada con sus anexos e importes."""
	return _registrar_acuse_f07(
		periodo=periodo,
		file_url=file_url,
		numero_declaracion=numero_declaracion,
		fecha_presentacion=fecha_presentacion,
		remanente_presentado=remanente_presentado,
		excedente_presentado=excedente_presentado,
		iva_a_pagar_presentado=iva_a_pagar_presentado,
		nota=nota,
		motivo=motivo,
	)


@frappe.whitelist()
def estado_impuestos_periodo(periodo: str) -> dict:
	"""Devuelve el resumen del F-07, los saldos, los anexos, el acuse y las versiones presentadas del período."""
	return _estado_impuestos_periodo(periodo=periodo)


@frappe.whitelist(methods=["POST"])
def cambiar_estado_dte(dte: str, nuevo_estado: str, motivo: str = "") -> dict:
	"""Cambia el estado de un DTE de compra aplicando las reglas de transición y permisos."""
	return _cambiar_estado_dte(dte=dte, nuevo_estado=nuevo_estado, motivo=motivo)


@frappe.whitelist(methods=["POST"])
def mover_dte_de_periodo(dte: str, periodo_destino: str, motivo: str) -> dict:
	"""Traslada un DTE de compra a otro período contable existente dentro del plazo admitido."""
	return _mover_dte_de_periodo(dte=dte, periodo_destino=periodo_destino, motivo=motivo)


@frappe.whitelist()
def periodos_destino_dte(dte: str) -> list[dict]:
	"""Devuelve los períodos contables existentes a los que puede trasladarse el DTE indicado."""
	return _periodos_destino_dte(dte=dte)


@frappe.whitelist()
def descargar_dte_original(dte: str) -> None:
	"""Descarga el archivo JSON original del DTE tal como fue recibido."""
	nombre, contenido = _obtener_dte_original(dte=dte)
	frappe.response.update(
		type="download",
		filename=nombre,
		filecontent=contenido,
		content_type="application/json",
	)


@frappe.whitelist(methods=["POST"])
def cambiar_estado_dte_venta(dte: str, nuevo_estado: str, motivo: str = "") -> dict:
	"""Cambia el estado de un DTE de venta aplicando las reglas de transición y permisos."""
	return _cambiar_estado_dte(
		dte=dte,
		nuevo_estado=nuevo_estado,
		motivo=motivo,
		doctype=DOCTYPE_DTE_VENTA,
	)


@frappe.whitelist(methods=["POST"])
def marcar_devolucion_dte_venta(dte: str, valor: int | bool) -> dict:
	"""Marca o desmarca la devolución de producto en una nota de crédito (05) de venta."""
	return _marcar_devolucion_dte_venta(dte=dte, valor=valor)


@frappe.whitelist(methods=["POST"])
def mover_dte_venta_de_periodo(dte: str, periodo_destino: str, motivo: str) -> dict:
	"""Traslada un DTE de venta a otro período contable existente dentro del plazo admitido."""
	return _mover_dte_de_periodo(
		dte=dte,
		periodo_destino=periodo_destino,
		motivo=motivo,
		doctype=DOCTYPE_DTE_VENTA,
	)


@frappe.whitelist()
def periodos_destino_dte_venta(dte: str) -> list[dict]:
	"""Devuelve los períodos contables existentes a los que puede trasladarse el DTE de venta indicado."""
	return _periodos_destino_dte(dte=dte, doctype=DOCTYPE_DTE_VENTA)


@frappe.whitelist()
def descargar_dte_venta_original(dte: str) -> None:
	"""Descarga el archivo JSON original del DTE de venta tal como fue recibido."""
	nombre, contenido = _obtener_dte_original(dte=dte, doctype=DOCTYPE_DTE_VENTA)
	frappe.response.update(
		type="download",
		filename=nombre,
		filecontent=contenido,
		content_type="application/json",
	)


@frappe.whitelist()
def cuenta_gasto_proveedor(proveedor: str, company: str) -> dict:
	"""Devuelve la cuenta de gasto por defecto del proveedor en la empresa indicada."""
	return _cuenta_gasto_proveedor(proveedor=proveedor, company=company)


@frappe.whitelist(methods=["POST"])
def asignar_cuenta_gasto_proveedor(supplier: str, company: str, cuenta_gasto: str) -> dict:
	"""Asigna la cuenta de gasto por defecto del proveedor para una empresa sin abrir escritura sobre Supplier."""
	return _asignar_cuenta_gasto_proveedor(
		supplier=supplier,
		company=company,
		cuenta_gasto=cuenta_gasto,
	)


@frappe.whitelist(methods=["POST"])
def quitar_cuenta_gasto_proveedor(supplier: str, company: str) -> dict:
	"""Quita la cuenta de gasto por defecto del proveedor para una empresa."""
	return _quitar_cuenta_gasto_proveedor(supplier=supplier, company=company)


@frappe.whitelist()
def vista_previa_partida_compra(dte: str) -> dict:
	"""Devuelve la vista previa de la partida contable propuesta para el DTE de compra indicado."""
	return _vista_previa_partida_compra(dte=dte)


@frappe.whitelist()
def vista_previa_partida_venta(dte: str) -> dict:
	"""Devuelve la vista previa de la partida contable propuesta para el DTE de venta indicado."""
	return _vista_previa_partida_venta(dte=dte)


@frappe.whitelist(methods=["POST"])
def crear_factura_compra(dte: str) -> dict:
	"""Crea la factura de compra de ERPNext en borrador a partir del DTE de compra indicado."""
	return _crear_factura_compra(dte=dte)


@frappe.whitelist(methods=["POST"])
def aprobar_lote_dte_compra(dtes: list | str) -> list[dict]:
	"""Aprueba y contabiliza en lote hasta 10 DTE de compra elegibles."""
	return _aprobar_lote_dte_compra(dtes=dtes)


@frappe.whitelist(methods=["POST"])
def crear_factura_venta(dte: str) -> dict:
	"""Crea la factura de venta de ERPNext en borrador a partir del DTE de venta indicado."""
	return _crear_factura_venta(dte=dte)


@frappe.whitelist(methods=["POST"])
def aprobar_lote_dte_venta(dtes: list | str) -> list[dict]:
	"""Aprueba y contabiliza en lote hasta 10 DTE de venta elegibles."""
	return _aprobar_lote_dte_venta(dtes=dtes)


@frappe.whitelist(methods=["POST"])
def clasificar_dte_compra(
	dte: str,
	tipo_operacion: str,
	clasificacion: str,
	sector: str,
	tipo_costo_gasto: str,
	guardar_en_proveedor: int = 0,
) -> dict:
	"""Asigna la clasificación F-07 a un DTE de compra y, opcionalmente, al proveedor en esa empresa."""
	return _clasificar_dte_compra(
		dte=dte,
		tipo_operacion=tipo_operacion,
		clasificacion=clasificacion,
		sector=sector,
		tipo_costo_gasto=tipo_costo_gasto,
		guardar_en_proveedor=guardar_en_proveedor,
	)


@frappe.whitelist(methods=["POST"])
def clasificar_lote_dte_compra(
	dtes: list | str,
	tipo_operacion: str,
	clasificacion: str,
	sector: str,
	tipo_costo_gasto: str,
) -> list[dict]:
	"""Asigna manualmente la clasificación F-07 en lote hasta a 10 DTE de compra."""
	return _clasificar_lote_dte_compra(
		dtes=dtes,
		tipo_operacion=tipo_operacion,
		clasificacion=clasificacion,
		sector=sector,
		tipo_costo_gasto=tipo_costo_gasto,
	)


@frappe.whitelist(methods=["POST"])
def aplicar_clasificacion_por_defecto_lote(dtes: list | str) -> list[dict]:
	"""Aplica en lote la clasificación por defecto (proveedor o empresa) hasta a 10 DTE de compra."""
	return _aplicar_clasificacion_por_defecto_lote(dtes=dtes)


@frappe.whitelist()
def panel_despacho(mes: str | None = None) -> dict:
	"""Devuelve el resumen del despacho por empresa para el mes indicado."""
	return _panel_despacho(mes=mes)


@frappe.whitelist()
def panel_despacho_impuestos(periodo: str) -> dict:
	"""Devuelve el IVA del mes y el resumen de anexos del F-07 para el período indicado."""
	return _panel_despacho_impuestos(periodo=periodo)


@frappe.whitelist()
def listar_usuarios_despacho() -> dict:
	"""Devuelve los usuarios del despacho, sus perfiles y la matriz de empresas asignadas."""
	return _listar_usuarios_despacho()


@frappe.whitelist(methods=["POST"])
def crear_usuario_despacho(
	first_name: str,
	last_name: str = "",
	email: str = "",
	perfil: str = "",
	empresas: list | str | None = None,
) -> dict:
	"""Crea un usuario del despacho con su perfil, empresas y enlace de contraseña."""
	return _crear_usuario_despacho(
		first_name=first_name,
		last_name=last_name,
		email=email,
		perfil=perfil,
		empresas=empresas,
	)


@frappe.whitelist(methods=["POST"])
def cambiar_perfil_usuario(
	usuario: str,
	perfil: str,
	empresas: list | str | None = None,
) -> dict:
	"""Cambia el perfil de rol de un usuario del despacho y ajusta sus empresas."""
	return _cambiar_perfil_usuario(
		usuario=usuario,
		perfil=perfil,
		empresas=empresas,
	)


@frappe.whitelist(methods=["POST"])
def asignar_empresa_usuario(usuario: str, company: str, asignar: int | bool | str) -> dict:
	"""Asigna o quita una empresa para un usuario en la matriz del despacho."""
	return _asignar_empresa_usuario(
		usuario=usuario,
		company=company,
		asignar=asignar,
	)


@frappe.whitelist(methods=["POST"])
def cambiar_estado_usuario(usuario: str, enabled: int | bool | str) -> dict:
	"""Activa o desactiva un usuario del despacho."""
	return _cambiar_estado_usuario(usuario=usuario, enabled=enabled)


@frappe.whitelist(methods=["POST"])
def generar_enlace_contrasena_usuario(usuario: str) -> dict:
	"""Genera un nuevo enlace de un solo uso para que el usuario cree o restablezca su contraseña."""
	return _generar_enlace_contrasena_usuario(usuario=usuario)


@frappe.whitelist()
def contexto_trabajo() -> dict:
	"""Devuelve el contexto de trabajo del usuario en sesión (empresa, color, período y lista accesible)."""
	return _contexto_trabajo()


@frappe.whitelist(methods=["POST"])
def fijar_empresa_trabajo(company: str, origen: str | None = None) -> dict:
	"""Fija la empresa de trabajo del usuario en sesión y devuelve el contexto actualizado."""
	return _fijar_empresa_trabajo(company=company, origen=origen)


@frappe.whitelist()
def empresa_de_documento(doctype: str, name: str) -> dict:
	"""Devuelve la empresa de un documento de KontaFlow solo si el usuario tiene acceso a ella."""
	return _empresa_de_documento(doctype=doctype, name=name)


ROLES_ACCESO_APP: frozenset[str] = frozenset(
	{ROL_AUXILIAR, "System Manager", "Accounts Manager", "Accounts User"}
)


def tiene_acceso_app() -> bool:
	"""Indica si la persona usuaria en sesión tiene permiso para ver KontaFlow SV."""
	if getattr(frappe.session, "user", None) == "Administrator":
		return True
	return bool(ROLES_ACCESO_APP.intersection(frappe.get_roles()))
