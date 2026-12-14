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

const ETIQUETAS_ESTADO_PARTIDA = {
	cuadrada: { etiqueta: "Cuadrada", color: "green" },
	descuadrada: { etiqueta: "Descuadrada", color: "red" },
	incompleta: { etiqueta: "Faltan cuentas", color: "orange" },
};

const OPCION_NO_DEDUCIBLE = "9 - No deducible o institución pública";

const OPCIONES_CLASIF_Q = [
	"",
	"1 - Gravada",
	"2 - No gravada o exenta",
	"3 - Excluido o no constituye renta",
	"4 - Mixta",
	OPCION_NO_DEDUCIBLE,
];

const OPCIONES_CLASIF_R = ["", "1 - Costo", "2 - Gasto", OPCION_NO_DEDUCIBLE];

const OPCIONES_CLASIF_S = [
	"",
	"1 - Industria",
	"2 - Comercio",
	"3 - Agropecuaria",
	"4 - Servicios, profesiones, artes y oficios",
	OPCION_NO_DEDUCIBLE,
];

const OPCIONES_CLASIF_T = [
	"",
	"1 - Gastos de venta sin donación",
	"2 - Gastos de administración sin donación",
	"3 - Gastos financieros sin donación",
	"4 - Costo artículos producidos/comprados importaciones/internaciones",
	"5 - Costo artículos producidos/comprados interno",
	"6 - Costos indirectos de fabricación",
	"7 - Mano de obra",
	OPCION_NO_DEDUCIBLE,
];

function codigo_opcion_clasif(valor) {
	const texto = String(valor || "").trim();
	if (!texto) {
		return "";
	}
	return texto.split(" - ", 1)[0].trim();
}

function opciones_t_para_r_y_s(clasificacion, sector) {
	const cr = codigo_opcion_clasif(clasificacion);
	const cs = codigo_opcion_clasif(sector);
	if (!cr) {
		return OPCIONES_CLASIF_T;
	}
	if (cr === "9") {
		return ["", OPCION_NO_DEDUCIBLE];
	}
	let permitidos = [];
	if (cr === "1") {
		permitidos = cs === "1" ? ["4", "5", "6", "7"] : ["4", "5"];
	} else if (cr === "2") {
		permitidos = ["1", "2", "3"];
	}
	return OPCIONES_CLASIF_T.filter(
		(opcion) => opcion === "" || permitidos.includes(codigo_opcion_clasif(opcion))
	);
}

function renderizar_indicador_clasificacion(frm) {
	const $wrapper = frm.fields_dict.clasif_indicador_html?.$wrapper;
	if (!$wrapper) {
		return;
	}
	const origen = String(frm.doc.clasif_origen || "Sin clasificar").trim() || "Sin clasificar";
	const es_sin_clasificar = origen === "Sin clasificar";
	const color = es_sin_clasificar ? "red" : "gray";
	const etiqueta = es_sin_clasificar
		? __("Sin clasificar")
		: __("Origen: {0}", [__(origen)]);
	$wrapper.html(
		`<div class="mb-2"><span class="indicator-pill ${color}">${frappe.utils.escape_html(
			etiqueta
		)}</span></div>`
	);
}

function abrir_dialogo_clasificar(frm) {
	const tiene_proveedor = Boolean((frm.doc.proveedor || "").trim());

	const actualizar_opciones_t = (dialogo) => {
		const r = dialogo.get_value("clasificacion");
		const s = dialogo.get_value("sector");
		const permitidas = opciones_t_para_r_y_s(r, s);
		const campo_t = dialogo.get_field("tipo_costo_gasto");
		if (!campo_t) {
			return;
		}
		campo_t.df.options = permitidas.join("\n");
		campo_t.refresh();
		const actual_t = dialogo.get_value("tipo_costo_gasto") || "";
		if (actual_t && !permitidas.includes(actual_t)) {
			dialogo.set_value("tipo_costo_gasto", "");
		}
	};

	const dialogo = new frappe.ui.Dialog({
		title: __("Clasificar compra para los anexos"),
		fields: [
			{
				fieldname: "tipo_operacion",
				fieldtype: "Select",
				label: __("Tipo de operación (Q)"),
				options: OPCIONES_CLASIF_Q.join("\n"),
				default: frm.doc.clasif_tipo_operacion || "",
				reqd: 1,
			},
			{
				fieldname: "clasificacion",
				fieldtype: "Select",
				label: __("Clasificación (R)"),
				options: OPCIONES_CLASIF_R.join("\n"),
				default: frm.doc.clasif_clasificacion || "",
				reqd: 1,
				onchange() {
					actualizar_opciones_t(dialogo);
				},
			},
			{
				fieldname: "sector",
				fieldtype: "Select",
				label: __("Sector (S)"),
				options: OPCIONES_CLASIF_S.join("\n"),
				default: frm.doc.clasif_sector || "",
				reqd: 1,
				onchange() {
					actualizar_opciones_t(dialogo);
				},
			},
			{
				fieldname: "tipo_costo_gasto",
				fieldtype: "Select",
				label: __("Tipo de costo o gasto (T)"),
				options: opciones_t_para_r_y_s(
					frm.doc.clasif_clasificacion || "",
					frm.doc.clasif_sector || ""
				).join("\n"),
				default: frm.doc.clasif_tipo_costo_gasto || "",
				reqd: 1,
			},
			{
				fieldname: "guardar_en_proveedor",
				fieldtype: "Check",
				label: __("Usar para este proveedor en esta empresa"),
				default: 0,
				hidden: tiene_proveedor ? 0 : 1,
			},
		],
		primary_action_label: __("Guardar clasificación"),
		primary_action(valores) {
			dialogo.hide();
			frappe.call({
				method: "kontaflow_sv.api.clasificar_dte_compra",
				args: {
					dte: frm.doc.name,
					tipo_operacion: valores.tipo_operacion || "",
					clasificacion: valores.clasificacion || "",
					sector: valores.sector || "",
					tipo_costo_gasto: valores.tipo_costo_gasto || "",
					guardar_en_proveedor: valores.guardar_en_proveedor ? 1 : 0,
				},
				freeze: true,
				freeze_message: __("Guardando la clasificación..."),
				callback() {
					frm.reload_doc();
				},
			});
		},
	});
	dialogo.show();
	actualizar_opciones_t(dialogo);
}

function formatear_importe_partida(valor, moneda, ocultar_cero) {
	const numero = flt(valor);
	if (ocultar_cero && numero === 0) {
		return "";
	}
	return frappe.utils.escape_html(format_currency(numero, moneda, 2));
}

function renderizar_lista_mensajes_partida(mensajes, clase_alerta, titulo) {
	if (!Array.isArray(mensajes) || !mensajes.length) {
		return "";
	}
	const elementos = mensajes
		.map((msg) => `<li>${frappe.utils.escape_html(msg || "")}</li>`)
		.join("");
	return (
		`<div class="alert ${clase_alerta} mt-2 mb-0">` +
		`<div class="font-weight-bold mb-1">${frappe.utils.escape_html(titulo)}</div>` +
		`<ul class="mb-0 pl-3">${elementos}</ul>` +
		`</div>`
	);
}

function renderizar_partida_propuesta(frm, datos) {
	const $wrapper = frm.fields_dict.partida_propuesta_html?.$wrapper;
	if (!$wrapper) {
		return;
	}

	const moneda = datos.moneda || frm.doc.moneda || "USD";
	const info_estado = ETIQUETAS_ESTADO_PARTIDA[datos.estado] || {
		etiqueta: datos.estado || "",
		color: "gray",
	};
	const etiqueta_estado = frappe.utils.escape_html(__(info_estado.etiqueta));
	const lineas = Array.isArray(datos.lineas) ? datos.lineas : [];

	const filas_html = lineas.length
		? lineas
				.map((linea) => {
					const cuenta_html = linea.cuenta
						? frappe.utils.escape_html(linea.cuenta)
						: `<span class="text-danger">${frappe.utils.escape_html(__("Sin cuenta asignada"))}</span>`;
					const concepto_html = frappe.utils.escape_html(linea.concepto || "");
					const debe_html = formatear_importe_partida(linea.debe, moneda, true);
					const haber_html = formatear_importe_partida(linea.haber, moneda, true);
					return (
						`<tr>` +
						`<td>${cuenta_html}</td>` +
						`<td>${concepto_html}</td>` +
						`<td class="text-right text-nowrap">${debe_html}</td>` +
						`<td class="text-right text-nowrap">${haber_html}</td>` +
						`</tr>`
					);
				})
				.join("")
		: `<tr><td colspan="4" class="text-muted">${frappe.utils.escape_html(
				__("No hay líneas con importe distinto de cero.")
			)}</td></tr>`;

	const total_debe_html = formatear_importe_partida(datos.total_debe, moneda, false);
	const total_haber_html = formatear_importe_partida(datos.total_haber, moneda, false);
	const problemas_html = renderizar_lista_mensajes_partida(
		datos.problemas,
		"alert-danger",
		__("Problemas detectados")
	);
	const avisos_html = renderizar_lista_mensajes_partida(
		datos.avisos,
		"alert-warning",
		__("Avisos")
	);

	const html =
		`<div class="kf-partida-propuesta">` +
		`<div class="mb-2"><span class="indicator-pill ${info_estado.color}">${etiqueta_estado}</span></div>` +
		`<div class="table-responsive">` +
		`<table class="table table-bordered table-sm mb-0">` +
		`<thead><tr>` +
		`<th>${frappe.utils.escape_html(__("Cuenta"))}</th>` +
		`<th>${frappe.utils.escape_html(__("Concepto"))}</th>` +
		`<th class="text-right">${frappe.utils.escape_html(__("Debe"))}</th>` +
		`<th class="text-right">${frappe.utils.escape_html(__("Haber"))}</th>` +
		`</tr></thead>` +
		`<tbody>${filas_html}</tbody>` +
		`<tfoot><tr class="font-weight-bold">` +
		`<td colspan="2">${frappe.utils.escape_html(__("Totales"))}</td>` +
		`<td class="text-right text-nowrap">${total_debe_html}</td>` +
		`<td class="text-right text-nowrap">${total_haber_html}</td>` +
		`</tr></tfoot>` +
		`</table>` +
		`</div>` +
		`${problemas_html}` +
		`${avisos_html}` +
		`</div>`;

	$wrapper.html(html);
}

function mostrar_error_partida_propuesta(frm, mensaje) {
	const $wrapper = frm.fields_dict.partida_propuesta_html?.$wrapper;
	if (!$wrapper) {
		return;
	}
	$wrapper.html(`<div class="alert alert-danger mb-0">${frappe.utils.escape_html(mensaje)}</div>`);
}

function cargar_vista_previa_partida(frm, seq, dte_actual) {
	const $wrapper = frm.fields_dict.partida_propuesta_html?.$wrapper;
	if (!$wrapper) {
		return;
	}

	if (frm.doc.estado === "Descartado") {
		$wrapper.html(
			`<p class="text-muted mb-0">${frappe.utils.escape_html(
				__("El DTE está descartado: no tiene partida.")
			)}</p>`
		);
		return;
	}

	$wrapper.html(
		`<p class="text-muted mb-0">${frappe.utils.escape_html(
			__("Calculando la partida propuesta...")
		)}</p>`
	);

	const mensaje_error = __(
		"No se pudo cargar la partida propuesta. Recargue el documento o intente de nuevo."
	);

	frappe.call({
		method: "kontaflow_sv.api.vista_previa_partida_compra",
		type: "GET",
		args: { dte: dte_actual },
		silent: true,
		callback(r) {
			if (frm._kf_refresh_seq !== seq || !frm.doc || frm.doc.name !== dte_actual) {
				return;
			}
			if (!r?.message) {
				mostrar_error_partida_propuesta(frm, mensaje_error);
				return;
			}
			renderizar_partida_propuesta(frm, r.message);
		},
		error() {
			if (frm._kf_refresh_seq !== seq || !frm.doc || frm.doc.name !== dte_actual) {
				return;
			}
			mostrar_error_partida_propuesta(frm, mensaje_error);
		},
	});
}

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
			kontaflow.mostrar_mensajes_servidor(error, mensaje_error);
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

function crear_factura_compra_dte(frm) {
	frappe.call({
		method: "kontaflow_sv.api.crear_factura_compra",
		args: { dte: frm.doc.name },
		freeze: true,
		freeze_message: __("Creando la factura de compra..."),
		callback(r) {
			const datos = r?.message;
			if (!datos?.factura) {
				frm.reload_doc();
				return;
			}
			frappe.show_alert({
				message: __("Se creó la factura de compra {0}.", [
					frappe.utils.escape_html(datos.factura),
				]),
				indicator: "green",
			});
			frappe.set_route("Form", "Purchase Invoice", datos.factura);
		},
	});
}

function agregar_acciones_lectura(frm) {
	if (frm.doc.factura_compra) {
		frm.add_custom_button(__("Ver factura de compra"), () => {
			frappe.set_route("Form", "Purchase Invoice", frm.doc.factura_compra);
		});
	}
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

	if (revisor && estado !== "Descartado") {
		frm.add_custom_button(__("Clasificar"), () => {
			abrir_dialogo_clasificar(frm);
		});
	}

	if (revisor && !frm.doc.factura_compra && ESTADOS_DTE_TRASLADABLES.includes(estado)) {
		frm.add_custom_button(__("Crear factura de compra"), () => {
			crear_factura_compra_dte(frm);
		});
	}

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
			frm.fields_dict.clasif_indicador_html?.$wrapper?.empty();
			frm.fields_dict.partida_propuesta_html?.$wrapper?.empty();
			return;
		}

		renderizar_indicador_clasificacion(frm);
		agregar_acciones_lectura(frm);

		const dte_actual = frm.doc.name;
		cargar_vista_previa_partida(frm, seq, dte_actual);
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
