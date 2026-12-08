// Formulario de DTE de compra (KontaFlow DTE Compra).
// Muestra el indicador de estado, botones de flujo según rol, estado y período,
// visor/descarga del JSON original y la bitácora en solo lectura.

const COLORES_ESTADO_DTE = {
	Recibido: "gray",
	"En revisión": "blue",
	Aprobado: "cyan",
	Contabilizado: "green",
	Descartado: "darkgrey",
};

const ESTADOS_PERIODO_BLOQUEADO = ["Declarado", "Cerrado"];
const ESTADOS_DTE_TRASLADABLES = ["Recibido", "En revisión"];

function usuario_es_gestor_dte() {
	return (
		frappe.session.user === "Administrator" ||
		frappe.user.has_role("Accounts Manager") ||
		frappe.user.has_role("System Manager")
	);
}

function usuario_puede_revisar_dte() {
	return usuario_es_gestor_dte() || frappe.user.has_role("Accounts User");
}

function ejecutar_cambio_estado_dte(frm, nuevo_estado, motivo) {
	frappe.call({
		method: "kontaflow_sv.api.cambiar_estado_dte",
		args: {
			dte: frm.doc.name,
			nuevo_estado: nuevo_estado,
			motivo: motivo || "",
		},
		freeze: true,
		freeze_message: __("Actualizando el estado del DTE..."),
		callback() {
			frm.reload_doc();
		},
	});
}

function abrir_dialogo_motivo_dte(frm, { titulo, etiqueta_motivo, descripcion, etiqueta_boton, nuevo_estado, mensaje_vacio }) {
	const dialogo = new frappe.ui.Dialog({
		title: titulo,
		fields: [
			{
				fieldname: "motivo",
				fieldtype: "Small Text",
				label: etiqueta_motivo,
				description: descripcion,
				reqd: 1,
			},
		],
		primary_action_label: etiqueta_boton,
		primary_action(valores) {
			const motivo = (valores.motivo || "").trim();
			if (!motivo) {
				frappe.msgprint(mensaje_vacio);
				return;
			}
			dialogo.hide();
			ejecutar_cambio_estado_dte(frm, nuevo_estado, motivo);
		},
	});
	dialogo.show();
}

function abrir_dialogo_mover_periodo(frm, destinos) {
	const opciones = destinos.map((p) => {
		const titulo = p.titulo || p.name;
		const texto = p.fuera_de_periodo ? `${titulo} (${__("fuera de período")})` : titulo;
		return {
			value: p.name,
			label: frappe.utils.escape_html(texto),
		};
	});

	const dialogo = new frappe.ui.Dialog({
		title: __("Mover DTE de período"),
		fields: [
			{
				fieldname: "periodo_destino",
				fieldtype: "Select",
				label: __("Período destino"),
				options: opciones,
				default: opciones[0]?.value || "",
				reqd: 1,
			},
			{
				fieldname: "motivo",
				fieldtype: "Small Text",
				label: __("Motivo del traslado"),
				description: __("Indique por qué traslada este DTE de período. Quedará registrado en la bitácora."),
				reqd: 1,
			},
		],
		primary_action_label: __("Mover de período"),
		primary_action(valores) {
			const periodo_destino = (valores.periodo_destino || "").trim();
			const motivo = (valores.motivo || "").trim();
			if (!periodo_destino) {
				frappe.msgprint(__("Seleccione el período destino."));
				return;
			}
			if (!motivo) {
				frappe.msgprint(__("Debe indicar un motivo para trasladar el DTE de período."));
				return;
			}
			dialogo.hide();
			frappe.call({
				method: "kontaflow_sv.api.mover_dte_de_periodo",
				args: {
					dte: frm.doc.name,
					periodo_destino: periodo_destino,
					motivo: motivo,
				},
				freeze: true,
				freeze_message: __("Trasladando el DTE de período..."),
				callback() {
					frm.reload_doc();
				},
			});
		},
	});
	dialogo.show();
}

function abrir_dialogo_original(frm) {
	const crudo = frm.doc.dte_original || "";
	let formateado = crudo;
	if (crudo) {
		try {
			formateado = JSON.stringify(JSON.parse(crudo), null, 2);
		} catch {
			formateado = crudo;
		}
	}
	const contenido_escapado = frappe.utils.escape_html(formateado);
	const dialogo = new frappe.ui.Dialog({
		title: __("DTE original (JSON)"),
		size: "large",
		fields: [
			{
				fieldname: "json_html",
				fieldtype: "HTML",
			},
		],
		primary_action_label: __("Cerrar"),
		primary_action() {
			dialogo.hide();
		},
	});
	dialogo.fields_dict.json_html.$wrapper.html(
		`<pre style="max-height: 65vh; overflow: auto; white-space: pre-wrap; word-break: break-word; margin-bottom: 0;">${contenido_escapado}</pre>`
	);
	dialogo.show();
}

async function descargar_original_dte(frm) {
	const mensaje_error = __("No se pudo descargar el archivo JSON original.");
	try {
		const url_metodo = `/api/method/kontaflow_sv.api.descargar_dte_original?dte=${encodeURIComponent(frm.doc.name)}`;
		const respuesta = await fetch(url_metodo, {
			method: "GET",
			credentials: "same-origin",
		});
		if (!respuesta.ok) {
			const error = await respuesta.json().catch(() => ({}));
			const mensajes = JSON.parse(error?._server_messages ?? "[]");
			frappe.msgprint(mensajes.length ? { message: mensajes } : mensaje_error);
			return;
		}

		const disposicion = respuesta.headers.get("Content-Disposition");
		const coincidencia = disposicion?.match(/;\s*filename\s*=\s*(?:"([^"]+)"|([^;]+))/i);
		const nombre_archivo =
			(coincidencia && (coincidencia[1] ?? coincidencia[2]?.trim())) ||
			`${frm.doc.codigo_generacion || frm.doc.name}.json`;

		const url_blob = URL.createObjectURL(await respuesta.blob());
		const enlace = document.createElement("a");
		enlace.href = url_blob;
		enlace.download = nombre_archivo;
		enlace.click();
		setTimeout(() => URL.revokeObjectURL(url_blob), 1000);
	} catch {
		frappe.msgprint(mensaje_error);
	}
}

function agregar_acciones_lectura(frm) {
	frm.add_custom_button(__("Ver original"), () => {
		abrir_dialogo_original(frm);
	});
	frm.add_custom_button(__("Descargar JSON"), () => {
		descargar_original_dte(frm);
	});
}

function agregar_acciones_flujo(frm, seq, dte_actual) {
	const estado = frm.doc.estado;
	const gestor = usuario_es_gestor_dte();
	const revisor = usuario_puede_revisar_dte();

	if (estado === "Recibido") {
		if (revisor) {
			frm.add_custom_button(__("Pasar a revisión"), () => {
				ejecutar_cambio_estado_dte(frm, "En revisión");
			});
		}
		if (gestor) {
			frm.add_custom_button(__("Descartar"), () => {
				abrir_dialogo_motivo_dte(frm, {
					titulo: __("Descartar DTE"),
					etiqueta_motivo: __("Motivo del descarte"),
					descripcion: __("Indique por qué descarta este DTE. Quedará registrado en la bitácora."),
					etiqueta_boton: __("Descartar"),
					nuevo_estado: "Descartado",
					mensaje_vacio: __("Debe indicar un motivo para descartar el DTE."),
				});
			});
		}
	} else if (estado === "En revisión") {
		if (revisor) {
			frm.add_custom_button(__("Volver a recibido"), () => {
				ejecutar_cambio_estado_dte(frm, "Recibido");
			});
		}
		if (gestor) {
			frm.add_custom_button(__("Descartar"), () => {
				abrir_dialogo_motivo_dte(frm, {
					titulo: __("Descartar DTE"),
					etiqueta_motivo: __("Motivo del descarte"),
					descripcion: __("Indique por qué descarta este DTE. Quedará registrado en la bitácora."),
					etiqueta_boton: __("Descartar"),
					nuevo_estado: "Descartado",
					mensaje_vacio: __("Debe indicar un motivo para descartar el DTE."),
				});
			});
		}
	} else if (estado === "Descartado" && gestor) {
		frm.add_custom_button(__("Restaurar"), () => {
			abrir_dialogo_motivo_dte(frm, {
				titulo: __("Restaurar DTE"),
				etiqueta_motivo: __("Motivo de la restauración"),
				descripcion: __("Indique por qué restaura este DTE. Quedará registrado en la bitácora."),
				etiqueta_boton: __("Restaurar"),
				nuevo_estado: "Recibido",
				mensaje_vacio: __("Debe indicar un motivo para restaurar el DTE."),
			});
		});
	}

	if (revisor && ESTADOS_DTE_TRASLADABLES.includes(estado)) {
		frappe.call({
			method: "kontaflow_sv.api.periodos_destino_dte",
			type: "GET",
			args: { dte: dte_actual },
			silent: true,
			error: () => {},
			callback(r) {
				if (frm._kf_refresh_seq !== seq || !frm.doc || frm.doc.name !== dte_actual) {
					return;
				}
				const destinos = Array.isArray(r?.message) ? r.message : [];
				if (!destinos.length) {
					return;
				}
				frm.add_custom_button(__("Mover de período"), () => {
					abrir_dialogo_mover_periodo(frm, destinos);
				});
			},
		});
	}
}

function configurar_grid_items(frm) {
	const grid = frm.fields_dict.items?.grid;
	if (!grid) {
		return;
	}
	const esFse = frm.doc.tipo_dte === "14";
	grid.update_docfield_property("compra", "in_list_view", esFse ? 1 : 0);
	grid.update_docfield_property("venta_gravada", "in_list_view", esFse ? 0 : 1);
	grid.reset_grid();
}

frappe.ui.form.on("KontaFlow DTE Compra", {
	refresh(frm) {
		const seq = (frm._kf_refresh_seq || 0) + 1;
		frm._kf_refresh_seq = seq;

		configurar_grid_items(frm);

		const estado = frm.doc.estado || "Recibido";
		const color = COLORES_ESTADO_DTE[estado] || "gray";
		frm.page.set_indicator(__(estado), color);
		frm.set_df_property("bitacora", "read_only", 1);
		frm.dashboard.clear_headline();

		if (frm.is_new() || !frm.doc.name) {
			return;
		}

		agregar_acciones_lectura(frm);

		const dte_actual = frm.doc.name;
		const periodo_actual = frm.doc.periodo;
		if (!periodo_actual) {
			agregar_acciones_flujo(frm, seq, dte_actual);
			return;
		}

		frappe.db
			.get_value("KontaFlow Periodo", periodo_actual, ["titulo", "estado"])
			.then((r) => {
				if (frm._kf_refresh_seq !== seq || !frm.doc || frm.doc.name !== dte_actual) {
					return;
				}
				const info = r?.message || {};
				if (ESTADOS_PERIODO_BLOQUEADO.includes(info.estado)) {
					const etiqueta = info.titulo || periodo_actual;
					const mensaje =
						info.estado === "Declarado"
							? __("El período {0} está declarado: el DTE es de solo lectura.", [etiqueta])
							: __("El período {0} está cerrado: el DTE es de solo lectura.", [etiqueta]);
					frm.dashboard.set_headline(frappe.utils.escape_html(mensaje), "orange");
					return;
				}
				agregar_acciones_flujo(frm, seq, dte_actual);
			})
			.catch(() => {
				if (frm._kf_refresh_seq !== seq || !frm.doc || frm.doc.name !== dte_actual) {
					return;
				}
				agregar_acciones_flujo(frm, seq, dte_actual);
			});
	},
});
