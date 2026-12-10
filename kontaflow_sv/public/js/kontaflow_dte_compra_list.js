// Bandeja de compras (lista de KontaFlow DTE Compra).
// Muestra indicadores por estado, marcas de advertencias y fuera de período,
// sustituye «Agregar» por «Subir DTE» y ofrece un estado vacío con acciones.

const COLORES_ESTADO_BANDEJA = {
	Recibido: "gray",
	"En revisión": "blue",
	Aprobado: "cyan",
	Contabilizado: "green",
	Descartado: "darkgrey",
};

const ETIQUETAS_TIPO_DTE = {
	"03": "03 · CCF",
	"05": "05 · NC",
	"06": "06 · ND",
	"14": "14 · FSE",
};

frappe.listview_settings["KontaFlow DTE Compra"] = {
	hide_name_column: true,
	add_fields: [
		"estado",
		"periodo",
		"fuera_de_periodo",
		"advertencias",
		"tipo_dte",
		"fecha_emision",
		"proveedor",
		"emisor_nombre",
		"monto_total_operacion",
	],

	get_indicator(doc) {
		const estado = doc.estado || "Recibido";
		const color = COLORES_ESTADO_BANDEJA[estado] || "gray";
		return [__(estado), color, `estado,=,${estado}`];
	},

	formatters: {
		tipo_dte(value) {
			const codigo = String(value || "").trim();
			const etiqueta = ETIQUETAS_TIPO_DTE[codigo] || codigo;
			const texto = frappe.utils.escape_html(etiqueta);
			const valor_filtro = frappe.utils.escape_html(codigo);
			return `<a class="filterable ellipsis" data-filter="tipo_dte,=,${valor_filtro}">${texto}</a>`;
		},

		periodo(value, df, doc) {
			const valor = String(value || "").trim();
			const etiqueta = doc.periodo_titulo || valor;
			const texto = frappe.utils.escape_html(etiqueta);
			const valor_filtro = frappe.utils.escape_html(valor);
			const enlace = valor
				? `<a class="filterable ellipsis" data-filter="periodo,=,${valor_filtro}">${texto}</a>`
				: "";
			const marca_fuera = doc.fuera_de_periodo
				? `<span class="indicator-pill orange" style="margin-left: 6px;">${frappe.utils.escape_html(__("Fuera de período"))}</span>`
				: "";
			return `<span class="ellipsis" title="${texto}">${enlace}${marca_fuera}</span>`;
		},

		proveedor(value, df, doc) {
			const valor = String(value || "").trim();
			if (!valor) {
				return frappe.utils.escape_html(String(doc.emisor_nombre || "").trim());
			}
			const texto = frappe.utils.escape_html(valor);
			const url = frappe.utils.get_form_link("Supplier", valor);
			return `<a class="ellipsis" href="${url}" title="${texto}">${texto}</a>`;
		},

		advertencias(value) {
			const texto = String(value || "").trim();
			if (!texto) {
				return "";
			}
			const detalle = frappe.utils.escape_html(texto);
			const etiqueta = frappe.utils.escape_html(__("Con advertencias"));
			return `<span class="indicator-pill amber" title="${detalle}">${etiqueta}</span>`;
		},
	},

	onload(listview) {
		listview.can_create = false;
		frappe.ui.keys.off("ctrl+b", listview.page);

		listview.page_title = __("Bandeja de compras");
		listview.page.set_title(__("Bandeja de compras"));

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

	refresh(listview) {
		listview.page.set_title(__("Bandeja de compras"));
	},
};
