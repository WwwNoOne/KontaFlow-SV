// Renderizado compartido de la partida contable propuesta para DTE de compra y de venta.
// Se carga con frappe.require("/assets/kontaflow_sv/js/partida_propuesta.js", ...).

(function () {
	frappe.provide("kontaflow.partida_propuesta");

	const ETIQUETAS_ESTADO_PARTIDA = {
		cuadrada: { etiqueta: "Cuadrada", color: "green" },
		descuadrada: { etiqueta: "Descuadrada", color: "red" },
		incompleta: { etiqueta: "Faltan cuentas", color: "orange" },
	};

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

	function renderizar(frm, datos) {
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

	function mostrar_error(frm, mensaje) {
		const $wrapper = frm.fields_dict.partida_propuesta_html?.$wrapper;
		if (!$wrapper) {
			return;
		}
		$wrapper.html(`<div class="alert alert-danger mb-0">${frappe.utils.escape_html(mensaje)}</div>`);
	}

	function cargar(frm, { metodo, seq, dte }) {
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
			method: metodo,
			type: "GET",
			args: { dte: dte },
			silent: true,
			callback(r) {
				if (frm._kf_refresh_seq !== seq || !frm.doc || frm.doc.name !== dte) {
					return;
				}
				if (!r?.message) {
					mostrar_error(frm, mensaje_error);
					return;
				}
				renderizar(frm, r.message);
			},
			error() {
				if (frm._kf_refresh_seq !== seq || !frm.doc || frm.doc.name !== dte) {
					return;
				}
				mostrar_error(frm, mensaje_error);
			},
		});
	}

	kontaflow.partida_propuesta = {
		cargar,
		renderizar,
		mostrar_error,
	};
})();
