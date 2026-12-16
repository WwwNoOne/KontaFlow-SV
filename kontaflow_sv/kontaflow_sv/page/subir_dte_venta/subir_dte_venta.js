frappe.pages["subir-dte-venta"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Subir DTE de venta"),
		single_column: true,
	});

	frappe.require("/assets/kontaflow_sv/js/subida_dte.js", () => {
		wrapper.subir_dte_venta = new kontaflow.SubidaDTE(page, {
			ruta_pagina: "subir-dte-venta",
			metodo: "kontaflow_sv.api.ingestar_lote_dte_venta",
			doctype: "KontaFlow DTE Venta",
			texto_boton_lista: __("Ir a DTE de venta"),
			texto_introduccion: __(
				"Elija la empresa en el selector superior y cargue los archivos JSON de DTE de venta (hasta 500 archivos por envío y 2 MB por archivo)."
			),
			nota_formato: __(
				"Solo se admiten archivos .json. La carga desde Excel aún no está disponible."
			),
		});
	});
};

frappe.pages["subir-dte-venta"].refresh = function (wrapper) {
	wrapper.subir_dte_venta?.sincronizar_desde_ruta();
};
