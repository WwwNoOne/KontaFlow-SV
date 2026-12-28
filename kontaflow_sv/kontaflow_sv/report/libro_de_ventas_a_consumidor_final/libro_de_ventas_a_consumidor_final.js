frappe.query_reports["Libro de Ventas a Consumidor Final"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Empresa"),
			fieldtype: "Link",
			options: "Company",
			default:
				window.kontaflow?.espacio_trabajo?.empresa_activa?.() ||
				frappe.defaults.get_user_default("company") ||
				"",
			reqd: 1,
			on_change() {
				frappe.query_report.set_filter_value("periodo", "");
			},
		},
		{
			fieldname: "periodo",
			label: __("Período"),
			fieldtype: "Link",
			options: "KontaFlow Periodo",
			reqd: 1,
			get_query() {
				const company = frappe.query_report.get_filter_value("company");
				return {
					filters: {
						company: company || "",
					},
				};
			},
		},
		{
			fieldname: "modo",
			label: __("Modo"),
			fieldtype: "Select",
			options: "Definitivo\nBorrador",
			default: "Definitivo",
			reqd: 1,
		},
	],
	onload(report) {
		window.kontaflow?.espacio_trabajo?.configurar_filtro_empresa_reporte?.(report);
		let exportando = false;
		report.page.add_inner_button(__("Descargar Excel"), async () => {
			if (exportando) {
				return;
			}
			const { company, periodo, modo } = report.get_filter_values();
			if (!company || !periodo) {
				frappe.msgprint(__("Indique la empresa y el período para descargar el libro de ventas."));
				return;
			}

			exportando = true;
			try {
				await kontaflow.descargar_libro_ventas({
					company,
					periodo,
					modo: modo || "Definitivo",
					libro: "Consumidor final",
				});
			} finally {
				exportando = false;
			}
		});
	},
	formatter(value, row, column, data, default_formatter) {
		if (column.fieldtype === "Data") {
			value = frappe.utils.escape_html(value ?? "");
		}
		return default_formatter(value, row, column, data);
	},
};
