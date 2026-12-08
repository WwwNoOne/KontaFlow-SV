// Formulario de Período contable (KontaFlow Periodo).
// Muestra el indicador de estado, botones de transición según rol y estado,
// el checklist calculado en vivo y la bitácora en solo lectura.

const COLORES_ESTADO_PERIODO = {
	Abierto: "gray",
	"En revisión": "blue",
	Declarado: "cyan",
	Cerrado: "green",
};

const COLORES_CHECKLIST = {
	ok: "green",
	aviso: "orange",
	pendiente: "gray",
};

const ETIQUETAS_CHECKLIST = {
	ok: "Correcto",
	aviso: "Con aviso",
	pendiente: "Pendiente",
};

function usuario_es_gestor() {
	return (
		frappe.session.user === "Administrator" ||
		frappe.user.has_role("Accounts Manager") ||
		frappe.user.has_role("System Manager")
	);
}

function usuario_puede_revisar() {
	return usuario_es_gestor() || frappe.user.has_role("Accounts User");
}

function ejecutar_transicion(frm, nuevo_estado, motivo) {
	frappe.call({
		method: "kontaflow_sv.api.cambiar_estado_periodo",
		args: {
			periodo: frm.doc.name,
			nuevo_estado: nuevo_estado,
			motivo: motivo || "",
		},
		freeze: true,
		freeze_message: __("Actualizando el estado del período..."),
		callback() {
			frm.reload_doc();
		},
	});
}

function abrir_dialogo_reapertura(frm) {
	const dialogo = new frappe.ui.Dialog({
		title: __("Reabrir período contable"),
		fields: [
			{
				fieldname: "motivo",
				fieldtype: "Small Text",
				label: __("Motivo de la reapertura"),
				description: __("Indique por qué necesita reabrir este período. Quedará registrado en la bitácora."),
				reqd: 1,
			},
		],
		primary_action_label: __("Reabrir"),
		primary_action(valores) {
			const motivo = (valores.motivo || "").trim();
			if (!motivo) {
				frappe.msgprint(__("Debe indicar un motivo para reabrir el período."));
				return;
			}
			dialogo.hide();
			ejecutar_transicion(frm, "En revisión", motivo);
		},
	});
	dialogo.show();
}

function renderizar_checklist(frm, elementos) {
	const campo = frm.fields_dict.checklist_html;
	if (!campo) {
		return;
	}
	if (!elementos || !elementos.length) {
		campo.$wrapper.html(
			`<p class="text-muted">${__("No hay elementos de verificación disponibles.")}</p>`
		);
		return;
	}

	const filas = elementos
		.map((item) => {
			const color = COLORES_CHECKLIST[item.estado] || "gray";
			const texto_estado = __(ETIQUETAS_CHECKLIST[item.estado] || item.estado);
			const etiqueta = frappe.utils.escape_html(String(item.etiqueta || ""));
			const valor = frappe.utils.escape_html(String(item.valor ?? ""));
			return `
				<tr>
					<td>${etiqueta}</td>
					<td class="text-right"><strong>${valor}</strong></td>
					<td class="text-right">
						<span class="indicator-pill ${color}">${frappe.utils.escape_html(texto_estado)}</span>
					</td>
				</tr>
			`;
		})
		.join("");

	campo.$wrapper.html(`
		<table class="table table-bordered table-sm" style="margin-bottom: 0;">
			<thead>
				<tr>
					<th>${__("Concepto")}</th>
					<th class="text-right">${__("Cantidad")}</th>
					<th class="text-right">${__("Estado")}</th>
				</tr>
			</thead>
			<tbody>${filas}</tbody>
		</table>
	`);
}

function cargar_checklist(frm) {
	const campo = frm.fields_dict.checklist_html;
	if (!campo) {
		return;
	}
	if (frm.is_new()) {
		campo.$wrapper.html(
			`<p class="text-muted">${__("Guarde el período para ver su lista de verificación.")}</p>`
		);
		return;
	}

	frappe.call({
		method: "kontaflow_sv.api.checklist_periodo",
		args: { periodo: frm.doc.name },
		callback(r) {
			if (r && Array.isArray(r.message)) {
				renderizar_checklist(frm, r.message);
			}
		},
	});
}

function configurar_botones(frm) {
	if (frm.is_new()) {
		return;
	}
	const estado = frm.doc.estado;
	const gestor = usuario_es_gestor();
	const revisor = usuario_puede_revisar();

	if (estado === "Abierto" && revisor) {
		frm.add_custom_button(__("Pasar a revisión"), () => {
			ejecutar_transicion(frm, "En revisión");
		});
	} else if (estado === "En revisión") {
		if (revisor) {
			frm.add_custom_button(__("Volver a abierto"), () => {
				ejecutar_transicion(frm, "Abierto");
			});
		}
		if (gestor) {
			frm.add_custom_button(__("Marcar como declarado"), () => {
				ejecutar_transicion(frm, "Declarado");
			});
		}
	} else if (estado === "Declarado" && gestor) {
		frm.add_custom_button(__("Cerrar período"), () => {
			ejecutar_transicion(frm, "Cerrado");
		});
		frm.add_custom_button(__("Reabrir"), () => {
			abrir_dialogo_reapertura(frm);
		});
	} else if (estado === "Cerrado" && gestor) {
		frm.add_custom_button(__("Reabrir"), () => {
			abrir_dialogo_reapertura(frm);
		});
	}
}

frappe.ui.form.on("KontaFlow Periodo", {
	refresh(frm) {
		const estado = frm.doc.estado || "Abierto";
		const color = COLORES_ESTADO_PERIODO[estado] || "gray";
		frm.page.set_indicator(__(estado), color);
		frm.set_df_property("bitacora", "read_only", 1);
		configurar_botones(frm);
		cargar_checklist(frm);
	},
});
