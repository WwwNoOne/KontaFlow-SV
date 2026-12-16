frappe.pages["subir-dte-compra"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Subir DTE de compra"),
		single_column: true,
	});

	frappe.require("/assets/kontaflow_sv/js/subida_dte.js", () => {
		wrapper.subir_dte_compra = new kontaflow.SubidaDTE(page, {
			ruta_pagina: "subir-dte-compra",
			metodo: "kontaflow_sv.api.ingestar_lote_dte_compra",
			doctype: "KontaFlow DTE Compra",
			texto_boton_lista: __("Ir a la bandeja de compras"),
			texto_introduccion: __(
				"Elija la empresa en el selector superior y cargue los archivos JSON de DTE de compra (hasta 500 archivos por envío y 2 MB por archivo)."
			),
		});
	});
};

frappe.pages["subir-dte-compra"].refresh = function (wrapper) {
	wrapper.subir_dte_compra?.sincronizar_desde_ruta();
};
