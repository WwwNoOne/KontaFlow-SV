// Lista de DTE de venta (KontaFlow DTE Venta).
// Muestra fecha, tipo con nombre legible, número de control, cliente, total a pagar y estado.

const COLORES_ESTADO_DTE_VENTA_LISTA = {
	Recibido: "gray",
	"En revisión": "blue",
	Aprobado: "cyan",
	Contabilizado: "green",
	Descartado: "darkgrey",
};

const ETIQUETAS_TIPO_DTE_VENTA = {
	"01": "Factura",
	"03": "Crédito fiscal",
	"05": "Nota de crédito",
	"06": "Nota de débito",
	"11": "Exportación",
};

frappe.listview_settings["KontaFlow DTE Venta"] = {
	hide_name_column: true,
	add_fields: [
		"estado",
		"fecha_emision",
		"tipo_dte",
		"numero_control",
		"cliente",
		"total_pagar",
		"fuera_de_periodo",
		"advertencias",
	],

	get_indicator(doc) {
		const estado = doc.estado || "Recibido";
		const color = COLORES_ESTADO_DTE_VENTA_LISTA[estado] || "gray";
		return [__(estado), color, `estado,=,${estado}`];
	},

	formatters: {
		tipo_dte(value) {
			const codigo = String(value || "").trim();
			const etiqueta = ETIQUETAS_TIPO_DTE_VENTA[codigo] || codigo;
			const texto = frappe.utils.escape_html(__(etiqueta));
			const valor_filtro = frappe.utils.escape_html(codigo);
			return `<a class="filterable ellipsis" data-filter="tipo_dte,=,${valor_filtro}">${texto}</a>`;
		},

		cliente(value) {
			const valor = String(value || "").trim();
			if (!valor) {
				return '<span class="text-muted">—</span>';
			}
			const texto = frappe.utils.escape_html(valor);
			const url = frappe.utils.get_form_link("Customer", valor);
			return `<a class="ellipsis" href="${url}" title="${texto}">${texto}</a>`;
		},
	},

	onload(listview) {
		listview.can_create = false;
		frappe.ui.keys.off("ctrl+b", listview.page);

		listview.page_title = __("DTE de venta");
		listview.page.set_title(__("DTE de venta"));

		const abrir_subida = () => {
			frappe.set_route("subir-dte-venta");
		};

		listview.set_primary_action = () => {
			listview.page.set_primary_action(__("Subir DTE de venta"), abrir_subida);
		};
		listview.set_primary_action();

		listview.$frappe_list
			.off("click.kf_subir_dte_venta")
			.on("click.kf_subir_dte_venta", ".kf-ir-subir-dte-venta", abrir_subida);

		listview.get_no_result_message = () =>
			frappe.ui.empty_state.html({
				icon: "inbox",
				title: __("Aún no hay DTE de venta"),
				description: __(
					"Los DTE de venta se registran al subir sus archivos JSON; no se crean a mano."
				),
				actions: [
					{
						label: __("Subir DTE de venta"),
						css_class: "kf-ir-subir-dte-venta",
						icon: "upload",
						variant: "primary",
					},
				],
			});
	},

	refresh(listview) {
		listview.page.set_title(__("DTE de venta"));
	},
};
