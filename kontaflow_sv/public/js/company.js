function renderizar_muestra_color_empresa(frm) {
	const campo = frm.fields_dict && frm.fields_dict.kf_color;
	if (!campo || !campo.$wrapper) {
		return;
	}
	const es_admin =
		frappe.session?.user === "Administrator" || frappe.user?.has_role?.("System Manager");
	frm.set_df_property("kf_color", "read_only", es_admin ? 0 : 1);

	const clave = (frm.doc && frm.doc.kf_color) || "";
	const estilo = window.kontaflow?.espacio_trabajo?.estilo_color?.(clave) || null;
	campo.$wrapper.find(".kf-color-muestra-campo").remove();
	if (estilo) {
		const $muestra = $('<div class="kf-color-muestra-campo"></div>')
			.css({
				"background-color": estilo.fondo,
				color: estilo.texto,
			})
			.text(clave);
		campo.$wrapper.append($muestra);
	}
}

frappe.ui.form.on("Company", {
	kf_departamento(frm) {
		if (frm.doc.kf_municipio) {
			frm.set_value("kf_municipio", "");
		}
		if (frm.doc.kf_distrito) {
			frm.set_value("kf_distrito", "");
		}
	},

	kf_color(frm) {
		renderizar_muestra_color_empresa(frm);
	},

	refresh(frm) {
		renderizar_muestra_color_empresa(frm);
		if (frm.is_new() || !frm.doc || !frm.doc.name) {
			return;
		}
		if (!frappe.user || !frappe.user.has_role(["System Manager", "Accounts Manager"])) {
			return;
		}

		const empresa = frm.doc.name;
		frappe.call({
			method: "kontaflow_sv.api.estado_alta_empresa",
			type: "GET",
			args: { company: empresa },
			silent: true,
			error: () => {},
			callback: (res) => {
				if (!frm.doc || frm.doc.name !== empresa) {
					return;
				}
				const estado = res && res.message;
				if (!estado || estado.completa) {
					frm.dashboard.clear_headline();
					return;
				}
				const pasos = Array.isArray(estado.pasos) ? estado.pasos : [];
				const hechos = pasos.filter((p) => p.estado === "hecho").length;
				const total = pasos.length || 7;
				const url = `/app/alta-empresa-sv?company=${encodeURIComponent(empresa)}`;
				const texto = __("Alta SV: {0} de {1} pasos", [hechos, total]);
				const continuar = __("Continuar");

				frm.dashboard.set_headline(
					`${frappe.utils.escape_html(texto)} · <a href="${url}" class="font-weight-bold">${frappe.utils.escape_html(continuar)}</a>`,
					"orange"
				);
			},
		});
	},
});
