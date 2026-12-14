frappe.query_reports["Vista previa del Libro de Compras"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Empresa"),
			fieldtype: "Link",
			options: "Company",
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
		let exportando = false;
		report.page.add_inner_button(__("Exportar libro de compras (Excel)"), async () => {
			if (exportando) {
				return;
			}
			const { company, periodo, modo } = report.get_filter_values();
			if (!company || !periodo) {
				frappe.msgprint(__("Indique la empresa y el período para exportar el libro de compras."));
				return;
			}

			exportando = true;
			const mensajeError = __("No se pudo exportar el libro de compras.");
			try {
				const respuesta = await fetch("/api/method/kontaflow_sv.api.exportar_libro_compras", {
					method: "POST",
					headers: { "X-Frappe-CSRF-Token": frappe.csrf_token },
					body: new URLSearchParams({ company, periodo, modo: modo || "Definitivo" }),
				});
				if (!respuesta.ok) {
					const error = await respuesta.json().catch(() => ({}));
					const aviso =
						respuesta.status === 403
							? __("No tiene permiso para exportar el libro de compras.")
							: mensajeError;
					kontaflow.mostrar_mensajes_servidor(error, aviso);
					return;
				}

				const disposicion = respuesta.headers.get("Content-Disposition");
				const nombre = disposicion?.match(/;\s*filename\s*=\s*(?:"([^"]+)"|([^;]+))/i);
				if (!nombre) {
					frappe.msgprint(mensajeError);
					return;
				}

				const url = URL.createObjectURL(await respuesta.blob());
				const enlace = document.createElement("a");
				enlace.href = url;
				enlace.download = nombre[1] ?? nombre[2].trim();
				enlace.click();
				setTimeout(() => URL.revokeObjectURL(url), 1000);
			} catch {
				frappe.msgprint(mensajeError);
			} finally {
				exportando = false;
			}
		});
	},
	formatter(value, row, column, data, default_formatter) {
		if (column.fieldtype === "Data") {
			value = frappe.utils.escape_html(value ?? "");
		}
		const html = default_formatter(value, row, column, data);
		return column.fieldname === "advertencias" && value ? `<span class="text-danger">${html}</span>` : html;
	},
};
