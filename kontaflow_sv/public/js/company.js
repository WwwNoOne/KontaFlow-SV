frappe.ui.form.on("Company", {
	kf_departamento(frm) {
		if (frm.doc.kf_municipio) {
			frm.set_value("kf_municipio", "");
		}
		if (frm.doc.kf_distrito) {
			frm.set_value("kf_distrito", "");
		}
	},

	refresh(frm) {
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
