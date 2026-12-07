// La bandeja de compras no crea DTE a mano: se llenan por ingesta.
// Este listview quita el botón «Agregar» (que llevaba a un formulario que el
// servidor rechaza) y explica cómo entrar los documentos.

frappe.listview_settings["KontaFlow DTE Compra"] = {
	onload(listview) {
		listview.can_create = false;
		listview.page.clear_primary_action();
		frappe.ui.keys.off("ctrl+b", listview.page);

		listview.$frappe_list
			.off("click.kf_alta_empresa")
			.on("click.kf_alta_empresa", ".kf-ir-alta-empresa", () => {
				frappe.set_route("alta-empresa-sv");
			});

		listview.get_no_result_message = () =>
			frappe.ui.empty_state.html({
				icon: "inbox",
				title: __("Aún no hay DTE de compra"),
				description: __(
					"Los DTE de compra se registran al cargar sus archivos JSON; no se crean a mano. Envíelos desde el servicio de carga o use la subida web cuando esté disponible."
				),
				actions: [
					{
						label: __("Ir al alta de empresa"),
						css_class: "kf-ir-alta-empresa",
						icon: "building",
						variant: "outline",
					},
				],
			});
	},
};
