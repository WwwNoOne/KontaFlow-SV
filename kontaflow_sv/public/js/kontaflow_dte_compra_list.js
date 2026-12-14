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

const MAX_DTE_LOTE_SELECCION = 500;
const MAX_DTE_LOTE_TANDA = 10;

const INSIGNIAS_RESULTADO_LOTE = {
	contabilizado: { etiqueta: "Contabilizado", color: "green" },
	omitido: { etiqueta: "Omitido", color: "gray" },
	rechazado: { etiqueta: "Rechazado", color: "orange" },
	error: { etiqueta: "Error", color: "red" },
};

function escapar_html(valor) {
	return frappe.utils.escape_html(valor == null ? "" : String(valor));
}

function usuario_puede_revisar_dte() {
	return (
		frappe.session.user === "Administrator" ||
		frappe.user.has_role("Accounts User") ||
		frappe.user.has_role("Accounts Manager") ||
		frappe.user.has_role("System Manager")
	);
}

function extraer_mensaje_error_tanda(err) {
	const server_messages = err?.responseJSON?._server_messages || err?._server_messages;
	if (window.kontaflow?.decodificar_mensajes_servidor && server_messages) {
		const mensajes = window.kontaflow.decodificar_mensajes_servidor(server_messages);
		if (mensajes.length) {
			return mensajes.join(" ");
		}
	}
	return __(
		"Se detuvo la aprobación en lote por un error de comunicación o de permisos. Se muestra lo procesado hasta este momento."
	);
}

function renderizar_progreso_lote(procesados, total) {
	const porcentaje = total > 0 ? Math.round((procesados / total) * 100) : 0;
	return (
		`<div class="kf-lote-progreso">` +
		`<p class="mb-2" data-campo="kf-lote-progreso-texto">${escapar_html(
			__("Procesando {0} de {1} DTE...", [procesados, total])
		)}</p>` +
		`<div class="progress">` +
		`<div class="progress-bar" role="progressbar" data-campo="kf-lote-progreso-barra" ` +
		`style="width: ${porcentaje}%" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${porcentaje}"></div>` +
		`</div>` +
		`</div>`
	);
}

function insignia_resultado_lote(resultado) {
	const info = INSIGNIAS_RESULTADO_LOTE[resultado] || {
		etiqueta: resultado || "",
		color: "gray",
	};
	return `<span class="indicator-pill ${info.color}">${escapar_html(__(info.etiqueta))}</span>`;
}

function renderizar_resumen_lote(resultados, error_tanda) {
	const filas = Array.isArray(resultados) ? resultados : [];
	const totales = {
		contabilizado: filas.filter((f) => f.resultado === "contabilizado").length,
		omitido: filas.filter((f) => f.resultado === "omitido").length,
		rechazado: filas.filter((f) => f.resultado === "rechazado").length,
		error: filas.filter((f) => f.resultado === "error").length,
	};

	const alerta_error = error_tanda
		? `<div class="alert alert-danger mb-3" role="alert">${escapar_html(error_tanda)}</div>`
		: "";

	const contadores_html =
		`<div class="d-flex flex-wrap mb-3" style="gap: 8px;">` +
		`<span class="indicator-pill green">${escapar_html(__("Contabilizados: {0}", [totales.contabilizado]))}</span>` +
		`<span class="indicator-pill gray">${escapar_html(__("Omitidos: {0}", [totales.omitido]))}</span>` +
		`<span class="indicator-pill orange">${escapar_html(__("Rechazados: {0}", [totales.rechazado]))}</span>` +
		`<span class="indicator-pill red">${escapar_html(__("Errores: {0}", [totales.error]))}</span>` +
		`</div>`;

	const cuerpo_html = filas.length
		? filas
				.map((fila) => {
					const etiqueta_control = fila.numero_control || fila.dte || "";
					const control_html = fila.dte
						? frappe.utils.get_form_link(
								"KontaFlow DTE Compra",
								fila.dte,
								true,
								escapar_html(etiqueta_control)
							)
						: escapar_html(etiqueta_control);
					const proveedor_html = fila.proveedor
						? escapar_html(fila.proveedor)
						: '<span class="text-muted">—</span>';
					const factura_html = fila.factura
						? frappe.utils.get_form_link(
								"Purchase Invoice",
								fila.factura,
								true,
								escapar_html(fila.factura)
							)
						: '<span class="text-muted">—</span>';
					const motivo_html = fila.motivo
						? escapar_html(fila.motivo)
						: '<span class="text-muted">—</span>';
					return (
						`<tr>` +
						`<td style="white-space: nowrap">${control_html}</td>` +
						`<td>${proveedor_html}</td>` +
						`<td class="text-nowrap">${insignia_resultado_lote(fila.resultado)}</td>` +
						`<td class="text-nowrap">${factura_html}</td>` +
						`<td style="min-width: 22rem">${motivo_html}</td>` +
						`</tr>`
					);
				})
				.join("")
		: `<tr><td colspan="5" class="text-muted">${escapar_html(
				__("No se procesó ningún DTE.")
			)}</td></tr>`;

	return (
		`${alerta_error}` +
		`${contadores_html}` +
		`<div style="max-height: 55vh; overflow-y: auto; overflow-x: auto;">` +
		`<table class="table table-bordered table-sm mb-0">` +
		`<thead><tr>` +
		`<th style="white-space: nowrap">${escapar_html(__("Número de control"))}</th>` +
		`<th>${escapar_html(__("Proveedor"))}</th>` +
		`<th>${escapar_html(__("Resultado"))}</th>` +
		`<th>${escapar_html(__("Factura"))}</th>` +
		`<th style="min-width: 22rem">${escapar_html(__("Motivo"))}</th>` +
		`</tr></thead>` +
		`<tbody>${cuerpo_html}</tbody>` +
		`</table>` +
		`</div>`
	);
}

async function ejecutar_aprobacion_lote(listview, dtes) {
	listview._kf_aprobando_lote = true;

	const dialogo = new frappe.ui.Dialog({
		title: __("Aprobar y contabilizar DTE"),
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
	$wrapper.html(renderizar_progreso_lote(0, dtes.length));
	dialogo.get_primary_btn().prop("disabled", true);
	dialogo.show();
	dialogo.get_close_btn().hide();

	const resultados = [];
	let procesados = 0;
	let error_tanda = "";

	try {
		for (let i = 0; i < dtes.length; i += MAX_DTE_LOTE_TANDA) {
			const tanda = dtes.slice(i, i + MAX_DTE_LOTE_TANDA);
			const res = await frappe.call({
				method: "kontaflow_sv.api.aprobar_lote_dte_compra",
				type: "POST",
				args: { dtes: tanda },
				silent: true,
			});
			const filas = Array.isArray(res?.message) ? res.message : [];
			resultados.push(...filas);
			procesados = Math.min(dtes.length, procesados + tanda.length);
			$wrapper.html(renderizar_progreso_lote(procesados, dtes.length));
		}
	} catch (err) {
		error_tanda = extraer_mensaje_error_tanda(err);
	} finally {
		listview._kf_aprobando_lote = false;
		$wrapper.html(renderizar_resumen_lote(resultados, error_tanda));
		dialogo.get_primary_btn().prop("disabled", false);
		dialogo.get_close_btn().show();
	}
}

function iniciar_aprobacion_lote(listview) {
	if (listview._kf_aprobando_lote) {
		return;
	}
	const seleccionados = listview.get_checked_items(true) || [];
	const dtes = [...new Set(seleccionados.filter(Boolean))];
	if (!dtes.length) {
		frappe.msgprint(__("Seleccione al menos un DTE para aprobar y contabilizar."));
		return;
	}
	if (dtes.length > MAX_DTE_LOTE_SELECCION) {
		frappe.msgprint(
			__("Puede seleccionar hasta {0} DTE por lote. Elija una cantidad menor.", [
				MAX_DTE_LOTE_SELECCION,
			])
		);
		return;
	}

	const mensaje = __(
		"Se crearán y validarán las facturas de los {0} DTE seleccionados que no tengan advertencias, estén clasificados, cuya partida cuadre y cuyo gasto ya esté clasificado. Los demás se saltarán. ¿Continuar?",
		[dtes.length]
	);
	listview._kf_aprobando_lote = true;
	frappe.confirm(
		mensaje,
		() => {
			ejecutar_aprobacion_lote(listview, dtes);
		},
		() => {
			listview._kf_aprobando_lote = false;
		}
	);
}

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

		if (usuario_puede_revisar_dte()) {
			listview.page.add_actions_menu_item(__("Aprobar y contabilizar"), () => {
				iniciar_aprobacion_lote(listview);
			});
		}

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
