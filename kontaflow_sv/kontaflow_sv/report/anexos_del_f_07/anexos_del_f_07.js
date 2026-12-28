frappe.query_reports["Anexos del F-07"] = {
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
			fieldname: "anexo",
			label: __("Anexo"),
			fieldtype: "Select",
			options: [
				"1 - Ventas a contribuyentes",
				"2 - Ventas a consumidor final",
				"3 - Compras",
				"5 - Compras a sujetos excluidos",
			].join("\n"),
			default: "1 - Ventas a contribuyentes",
			reqd: 1,
		},
	],
	onload(report) {
		window.kontaflow?.espacio_trabajo?.configurar_filtro_empresa_reporte?.(report);
		let exportando = false;

		const descargar = async (formato) => {
			if (exportando) {
				return;
			}
			const { company, periodo, anexo } = report.get_filter_values();
			if (!company || !periodo || !anexo) {
				frappe.msgprint(__("Indique la empresa, el período y el anexo para descargar el archivo."));
				return;
			}
			exportando = true;
			try {
				await kontaflow.descargar_anexo_f07({
					company,
					periodo,
					anexo,
					formato,
				});
			} finally {
				exportando = false;
			}
		};

		report.page.add_inner_button(__("Descargar CSV"), () => descargar("csv"));
		report.page.add_inner_button(__("Descargar Excel de revisión"), () => descargar("xlsx"));
	},
	formatter(value, row, column, data, default_formatter) {
		if (column.fieldtype === "Data") {
			value = frappe.utils.escape_html(value ?? "");
		}
		return default_formatter(value, row, column, data);
	},
};
