// La bandeja de compras no crea DTE a mano: se llenan al subir sus archivos JSON.
// Este listview sustituye el botón «Agregar» por «Subir DTE» y ofrece la misma acción
// como principal cuando la lista está vacía.

frappe.listview_settings["KontaFlow DTE Compra"] = {
	onload(listview) {
		listview.can_create = false;
		frappe.ui.keys.off("ctrl+b", listview.page);

		const abrir_subida = () => {
			frappe.set_route("subir-dte-compra");
		};

		listview.set_primary_action = () => {
			listview.page.set_primary_action(__("Subir DTE"), abrir_subida);
		};
		listview.set_primary_action();

		listview.$frappe_list
			.off("click.kf_subir_dte")
			.on("click.kf_subir_dte", ".kf-ir-subir-dte", abrir_subida)
			.off("click.kf_alta_empresa")
			.on("click.kf_alta_empresa", ".kf-ir-alta-empresa", () => {
				frappe.set_route("alta-empresa-sv");
			});

		listview.get_no_result_message = () =>
			frappe.ui.empty_state.html({
				icon: "inbox",
				title: __("Aún no hay DTE de compra"),
				description: __(
					"Los DTE de compra se registran al subir sus archivos JSON; no se crean a mano."
				),
				actions: [
					{
						label: __("Subir DTE"),
						css_class: "kf-ir-subir-dte",
						icon: "upload",
						variant: "primary",
					},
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
