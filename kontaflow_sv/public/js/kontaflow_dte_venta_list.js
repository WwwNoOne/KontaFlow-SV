// Lista de DTE de venta (KontaFlow DTE Venta).
// Muestra fecha, tipo con nombre legible, número de control, cliente, total a pagar y estado,
// y ofrece la aprobación y contabilización en lote.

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

const MAX_DTE_VENTA_LOTE_SELECCION = 500;
const MAX_DTE_VENTA_LOTE_TANDA = 10;

const RESULTADOS_LOTE_VENTA = [
	{ clave: "contabilizado", etiqueta: "Contabilizado", plural: "Contabilizados: {0}", color: "green" },
	{ clave: "omitido", etiqueta: "Omitido", plural: "Omitidos: {0}", color: "gray" },
	{ clave: "rechazado", etiqueta: "Rechazado", plural: "Rechazados: {0}", color: "orange" },
	{ clave: "error", etiqueta: "Error", plural: "Errores: {0}", color: "red" },
];

function escapar_html_venta(valor) {
	return frappe.utils.escape_html(valor == null ? "" : String(valor));
}

function usuario_puede_revisar_dte_venta_lista() {
	return (
		frappe.session.user === "Administrator" ||
		frappe.user.has_role("Accounts User") ||
		frappe.user.has_role("Accounts Manager") ||
		frappe.user.has_role("System Manager")
	);
}

function extraer_mensaje_error_tanda_venta(err, mensaje_respaldo) {
	const server_messages = err?.responseJSON?._server_messages || err?._server_messages;
	if (window.kontaflow?.decodificar_mensajes_servidor && server_messages) {
		const mensajes = window.kontaflow.decodificar_mensajes_servidor(server_messages);
		if (mensajes.length) {
			return mensajes.join(" ");
		}
	}
	return (
		mensaje_respaldo ||
		__(
			"Se detuvo la aprobación en lote por un error de comunicación o de permisos. Se muestra lo procesado hasta este momento."
		)
	);
}

function renderizar_progreso_lote_venta(procesados, total) {
	const porcentaje = total > 0 ? Math.round((procesados / total) * 100) : 0;
	return (
		`<div class="kf-lote-progreso">` +
		`<p class="mb-2" data-campo="kf-lote-progreso-texto">${escapar_html_venta(
			__("Procesando {0} de {1} DTE...", [procesados, total])
		)}</p>` +
		`<div class="progress">` +
		`<div class="progress-bar" role="progressbar" data-campo="kf-lote-progreso-barra" ` +
		`style="width: ${porcentaje}%" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${porcentaje}"></div>` +
		`</div>` +
		`</div>`
	);
}

function insignia_resultado_lote_venta(resultado, mapa_resultados) {
	const info = mapa_resultados[resultado] || {
		etiqueta: resultado || "",
		color: "gray",
	};
	return `<span class="indicator-pill ${info.color}">${escapar_html_venta(__(info.etiqueta))}</span>`;
}

function celda_texto_o_guion_venta(valor) {
	return valor ? escapar_html_venta(valor) : '<span class="text-muted">—</span>';
}

function renderizar_resumen_lote_venta(resultados, error_tanda) {
	const filas = Array.isArray(resultados) ? resultados : [];
	const mapa_resultados = {};
	for (const def of RESULTADOS_LOTE_VENTA) {
		mapa_resultados[def.clave] = def;
	}

	const columnas = [
		{
			etiqueta: __("Número de control"),
			th_attr: 'style="white-space: nowrap"',
			td_attr: 'style="white-space: nowrap"',
			render: (fila) => {
				const etiqueta_control = fila.numero_control || fila.dte || "";
				return fila.dte
					? frappe.utils.get_form_link(
							"KontaFlow DTE Venta",
							fila.dte,
							true,
							escapar_html_venta(etiqueta_control)
						)
					: escapar_html_venta(etiqueta_control);
			},
		},
		{
			etiqueta: __("Cliente"),
			th_attr: "",
			td_attr: "",
			render: (fila) => celda_texto_o_guion_venta(fila.cliente),
		},
		{
			etiqueta: __("Resultado"),
			th_attr: "",
			td_attr: 'class="text-nowrap"',
			render: (fila) => insignia_resultado_lote_venta(fila.resultado, mapa_resultados),
		},
		{
			etiqueta: __("Factura"),
			th_attr: "",
			td_attr: 'class="text-nowrap"',
			render: (fila) =>
				fila.factura
					? frappe.utils.get_form_link(
							"Sales Invoice",
							fila.factura,
							true,
							escapar_html_venta(fila.factura)
						)
					: '<span class="text-muted">—</span>',
		},
		{
			etiqueta: __("Motivo"),
			th_attr: 'style="min-width: 22rem"',
			td_attr: 'style="min-width: 22rem"',
			render: (fila) => celda_texto_o_guion_venta(fila.motivo),
		},
	];

	const alerta_error = error_tanda
		? `<div class="alert alert-danger mb-3" role="alert">${escapar_html_venta(error_tanda)}</div>`
		: "";

	const contadores_html =
		`<div class="d-flex flex-wrap mb-3" style="gap: 8px;">` +
		RESULTADOS_LOTE_VENTA.map((def) => {
			const total = filas.filter((f) => f.resultado === def.clave).length;
			return `<span class="indicator-pill ${def.color}">${escapar_html_venta(
				__(def.plural, [total])
			)}</span>`;
		}).join("") +
		`</div>`;

	const cuerpo_html = filas.length
		? filas
				.map(
					(fila) =>
						`<tr>` +
						columnas.map((col) => `<td ${col.td_attr}>${col.render(fila)}</td>`).join("") +
						`</tr>`
				)
				.join("")
		: `<tr><td colspan="${columnas.length}" class="text-muted">${escapar_html_venta(
				__("No se procesó ningún DTE.")
			)}</td></tr>`;

	const encabezados_html = columnas
		.map((col) => `<th ${col.th_attr}>${escapar_html_venta(col.etiqueta)}</th>`)
		.join("");

	return (
		`${alerta_error}` +
		`${contadores_html}` +
		`<div style="max-height: 55vh; overflow-y: auto; overflow-x: auto;">` +
		`<table class="table table-bordered table-sm mb-0">` +
		`<thead><tr>${encabezados_html}</tr></thead>` +
		`<tbody>${cuerpo_html}</tbody>` +
		`</table>` +
		`</div>`
	);
}

async function ejecutar_lote_venta(listview, dtes, titulo) {
	listview._kf_ejecutando_lote_venta = true;

	let dialogo;
	try {
		dialogo = new frappe.ui.Dialog({
			title: escapar_html_venta(titulo || __("Aprobar en lote")),
			size: "extra-large",
			static: true,
			fields: [
				{
					fieldname: "contenido_lote",
					fieldtype: "HTML",
				},
			],
			primary_action_label: __("Cerrar"),
			primary_action() {
				dialogo.hide();
			},
			on_hide() {
				listview.refresh();
			},
		});

		const $wrapper = dialogo.fields_dict.contenido_lote.$wrapper;
		$wrapper.html(renderizar_progreso_lote_venta(0, dtes.length));
		dialogo.get_primary_btn().prop("disabled", true);
		dialogo.show();
		dialogo.get_close_btn().hide();

		const resultados = [];
		let procesados = 0;
		let error_tanda = "";

		try {
			for (let i = 0; i < dtes.length; i += MAX_DTE_VENTA_LOTE_TANDA) {
				const tanda = dtes.slice(i, i + MAX_DTE_VENTA_LOTE_TANDA);
				const res = await frappe.call({
					method: "kontaflow_sv.api.aprobar_lote_dte_venta",
					type: "POST",
					args: { dtes: tanda },
					silent: true,
				});
				const filas = Array.isArray(res?.message) ? res.message : [];
				resultados.push(...filas);
				procesados = Math.min(dtes.length, procesados + tanda.length);
				$wrapper.html(renderizar_progreso_lote_venta(procesados, dtes.length));
			}
		} catch (err) {
			error_tanda = extraer_mensaje_error_tanda_venta(err);
		} finally {
			$wrapper.html(renderizar_resumen_lote_venta(resultados, error_tanda));
			dialogo.get_primary_btn().prop("disabled", false);
			dialogo.get_close_btn().show();
		}
	} finally {
		listview._kf_ejecutando_lote_venta = false;
	}
}

function empresas_de_seleccion_lote_venta(listview, dtes) {
	const por_nombre = new Map();
	for (const fila of listview.data || []) {
		if (fila && fila.name && fila.company) {
			por_nombre.set(fila.name, String(fila.company).trim());
		}
	}
	return [...new Set(dtes.map((n) => por_nombre.get(n)).filter(Boolean))];
}

function iniciar_aprobacion_lote_venta(listview) {
	if (listview._kf_ejecutando_lote_venta) {
		return;
	}
	const seleccionados = listview.get_checked_items(true) || [];
	const dtes = [...new Set(seleccionados.filter(Boolean))];
	if (!dtes.length) {
		frappe.msgprint(__("Seleccione al menos un DTE para aprobar y contabilizar."));
		return;
	}
	if (dtes.length > MAX_DTE_VENTA_LOTE_SELECCION) {
		frappe.msgprint(
			__("Puede seleccionar hasta {0} DTE por lote. Elija una cantidad menor.", [
				MAX_DTE_VENTA_LOTE_SELECCION,
			])
		);
		return;
	}

	const empresas = empresas_de_seleccion_lote_venta(listview, dtes);
	const titulo_lote =
		empresas.length === 1
			? __("Aprobar y contabilizar DTE de {0}", [empresas[0]])
			: __("Aprobar en lote");
	const encabezado_empresa =
		empresas.length === 1
			? `<p class="mb-2"><strong>${escapar_html_venta(__("Empresa: {0}", [empresas[0]]))}</strong></p>`
			: empresas.length > 1
				? `<p class="mb-2"><strong>${escapar_html_venta(__("Empresas: {0}", [empresas.join(", ")]))}</strong></p>`
				: "";
	const cantidad = Number.parseInt(dtes.length, 10) || 0;
	const cantidad_html = escapar_html_venta(cantidad);
	const cuerpo =
		cantidad === 1
			? __(
					"Se creará y validará la factura de venta para el DTE seleccionado si no tiene advertencias y su partida cuadra. Si no cumple, se saltará. ¿Continuar?"
				)
			: __(
					"Se crearán y validarán las facturas de venta de los {0} DTE seleccionados que no tengan advertencias y cuya partida cuadre. Los demás se saltarán. ¿Continuar?",
					[cantidad_html]
				);
	const mensaje = `${encabezado_empresa}${cuerpo}`;

	listview._kf_ejecutando_lote_venta = true;
	try {
		frappe.confirm(
			mensaje,
			() => {
				try {
					ejecutar_lote_venta(listview, dtes, titulo_lote);
				} catch (err) {
					listview._kf_ejecutando_lote_venta = false;
					throw err;
				}
			},
			() => {
				listview._kf_ejecutando_lote_venta = false;
			}
		);
	} catch (err) {
		listview._kf_ejecutando_lote_venta = false;
		throw err;
	}
}

frappe.listview_settings["KontaFlow DTE Venta"] = {
	hide_name_column: true,
	add_fields: [
		"company",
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

		if (usuario_puede_revisar_dte_venta_lista()) {
			listview.page.add_actions_menu_item(__("Aprobar en lote"), () => {
				iniciar_aprobacion_lote_venta(listview);
			});
		}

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
