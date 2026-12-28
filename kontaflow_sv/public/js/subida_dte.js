(function () {
	frappe.provide("kontaflow");

	const MAX_ARCHIVOS_TOTAL = 500;
	const MAX_BYTES_ARCHIVO = 2_000_000;
	const MAX_ARCHIVOS_TANDA = 10;
	const MAX_BYTES_TANDA = 5_000_000;

	function escapar(valor) {
		return frappe.utils.escape_html(valor == null ? "" : String(valor));
	}

	function bytes_a_base64(buffer) {
		const bytes = new Uint8Array(buffer);
		const tamano_bloque = 0x8000;
		const partes = [];
		for (let i = 0; i < bytes.length; i += tamano_bloque) {
			const bloque = bytes.subarray(i, i + tamano_bloque);
			partes.push(String.fromCharCode.apply(null, bloque));
		}
		return btoa(partes.join(""));
	}

	function formatear_tamano(bytes) {
		if (bytes >= 1_000_000) {
			return `${(bytes / 1_000_000).toFixed(2)} MB`;
		}
		if (bytes >= 1_000) {
			return `${(bytes / 1_000).toFixed(1)} KB`;
		}
		return `${bytes} B`;
	}

	function es_extension_json(nombre) {
		return typeof nombre === "string" && nombre.trim().toLowerCase().endsWith(".json");
	}

	function insignia_resultado(fila) {
		const tiene_advertencias = Array.isArray(fila.advertencias) && fila.advertencias.length > 0;
		if (fila.resultado === "rechazado") {
			return `<span class="indicator-pill red">${escapar(__("Rechazado"))}</span>`;
		}
		if (tiene_advertencias) {
			const texto =
				fila.resultado === "creado"
					? __("Creado con advertencias")
					: __("Ya existía (con advertencias)");
			return `<span class="indicator-pill orange">${escapar(texto)}</span>`;
		}
		if (fila.resultado === "creado") {
			return `<span class="indicator-pill green">${escapar(__("Creado"))}</span>`;
		}
		return `<span class="indicator-pill gray">${escapar(__("Ya existía"))}</span>`;
	}

	function renderizar_detalle_fila(fila) {
		if (fila.resultado === "rechazado") {
			return `<span class="kf-subida-motivo">${escapar(fila.motivo || __("Archivo rechazado."))}</span>`;
		}
		if (Array.isArray(fila.advertencias) && fila.advertencias.length > 0) {
			const items = fila.advertencias.map((adv) => `<li>${escapar(adv)}</li>`).join("");
			return `<ul class="kf-subida-lista-advertencias">${items}</ul>`;
		}
		return '<span class="text-muted">—</span>';
	}

	kontaflow.SubidaDTE = class SubidaDTE {
		constructor(page, opciones) {
			this.page = page;
			this.opciones = Object.assign(
				{
					ruta_pagina: "subir-dte-compra",
					metodo: "kontaflow_sv.api.ingestar_lote_dte_compra",
					doctype: "KontaFlow DTE Compra",
					texto_boton_lista: __("Ir a la bandeja de compras"),
					texto_introduccion: __(
						"Elija la empresa en el selector superior y cargue los archivos JSON de DTE de compra (hasta 500 archivos por envío y 2 MB por archivo)."
					),
					nota_formato: "",
				},
				opciones || {}
			);

			this.company = "";
			this.archivos = [];
			this.resultados = null;
			this.subiendo = false;
			this.procesados = 0;
			this.total = 0;
			this.aviso_local = "";
			this.error_envio = "";
			this._actualizando_selector = false;
			this._cancelado = false;
			this._id_subida = 0;

			this.$contenedor = $('<div class="kf-subida-contenedor"></div>').appendTo(this.page.main);
			this.configurar_cabecera();
			this.registrar_cancelacion_ruta();
			this.sincronizar_desde_ruta();
			this.renderizar();
		}

		configurar_cabecera() {
			this.campo_empresa = this.page.add_field({
				fieldname: "company",
				label: __("Empresa"),
				fieldtype: "Link",
				options: "Company",
				change: () => {
					if (this._actualizando_selector) {
						return;
					}
					const activa = window.kontaflow?.espacio_trabajo?.empresa_activa?.() || "";
					if (activa) {
						if (this.campo_empresa.get_value() !== activa) {
							this.seleccionar_empresa(activa, { actualizar_ruta: true });
						}
						return;
					}
					const valor = (this.campo_empresa.get_value() || "").trim();
					this.seleccionar_empresa(valor, { actualizar_ruta: true });
				},
			});
			if (this.campo_empresa && this.campo_empresa.$wrapper) {
				this.campo_empresa.$wrapper.removeClass("col-md-2").addClass("kf-subida-selector-empresa");
			}

			this.page.add_inner_button(this.opciones.texto_boton_lista, () => {
				frappe.set_route("List", this.opciones.doctype);
			});

			$(document)
				.off(`kf_contexto_trabajo_cambiado.${this.opciones.ruta_pagina}`)
				.on(`kf_contexto_trabajo_cambiado.${this.opciones.ruta_pagina}`, () => {
					this.aplicar_empresa_de_trabajo();
				});
		}

		aplicar_empresa_de_trabajo() {
			const espacio = window.kontaflow?.espacio_trabajo;
			const activa = espacio?.empresa_activa?.() || "";
			if (!this.campo_empresa) {
				return activa;
			}
			if (activa) {
				this.campo_empresa.df.read_only = 1;
				this.campo_empresa.df.description = __("Para subir a otra empresa, cámbiela en la franja.");
				this.campo_empresa.refresh();
				this.seleccionar_empresa(activa, { actualizar_ruta: true });
			} else {
				this.campo_empresa.df.read_only = 0;
				this.campo_empresa.df.description = "";
				this.campo_empresa.refresh();
			}
			return activa;
		}

		registrar_cancelacion_ruta() {
			if (frappe.router && typeof frappe.router.on === "function") {
				frappe.router.on("change", () => {
					const ruta = frappe.get_route ? frappe.get_route() : [];
					if (this.subiendo && ruta[0] !== this.opciones.ruta_pagina) {
						this._cancelado = true;
					}
				});
			}
		}

		leer_empresa_de_ruta() {
			if (frappe.route_options && frappe.route_options.company) {
				const valor = String(frappe.route_options.company).trim();
				delete frappe.route_options.company;
				return valor;
			}
			const params = frappe.utils.get_query_params();
			return params && params.company ? String(params.company).trim() : "";
		}

		es_pagina_activa() {
			const ruta = typeof frappe.get_route === "function" ? frappe.get_route() : [];
			return Array.isArray(ruta) && ruta[0] === this.opciones.ruta_pagina;
		}

		escribir_empresa_en_ruta(company) {
			if (!this.es_pagina_activa()) {
				return;
			}
			const url = new URL(window.location.href);
			if (company) {
				url.searchParams.set("company", company);
			} else {
				url.searchParams.delete("company");
			}
			const destino = `${url.pathname}${url.search}${url.hash}`;
			if (`${window.location.pathname}${window.location.search}${window.location.hash}` !== destino) {
				window.history.replaceState(null, "", destino);
			}
		}

		sincronizar_desde_ruta() {
			const empresa_ruta = this.leer_empresa_de_ruta();
			const espacio = window.kontaflow?.espacio_trabajo;
			const activa = espacio?.empresa_activa?.() || "";

			if (activa) {
				if (empresa_ruta && empresa_ruta !== activa && espacio?.mostrar_bloqueo_otra_empresa) {
					espacio.mostrar_bloqueo_otra_empresa({
						empresa: empresa_ruta,
						es_pantalla: true,
						al_cambiar: () => {
							this.aplicar_empresa_de_trabajo();
						},
						al_cancelar: () => {
							this.aplicar_empresa_de_trabajo();
						},
					});
					return;
				}
				this.aplicar_empresa_de_trabajo();
				return;
			}

			this.aplicar_empresa_de_trabajo();
			if (empresa_ruta) {
				this.seleccionar_empresa(empresa_ruta, { actualizar_ruta: true });
			}
		}

		seleccionar_empresa(company, { actualizar_ruta = true } = {}) {
			const limpia = (company || "").trim();
			if (actualizar_ruta) {
				this.escribir_empresa_en_ruta(limpia);
			}
			if (this.campo_empresa && this.campo_empresa.get_value() !== limpia) {
				this._actualizando_selector = true;
				this.campo_empresa.set_value(limpia).finally(() => {
					this._actualizando_selector = false;
				});
			}
			this.company = limpia;
			this.actualizar_boton_subir();
		}

		puede_subir() {
			return Boolean(this.company && this.archivos.length > 0 && !this.subiendo);
		}

		actualizar_boton_subir() {
			this.$contenedor.find('[data-accion="subir"]').prop("disabled", !this.puede_subir());
			this.$contenedor.find('[data-accion="elegir"]').prop("disabled", this.subiendo);
			this.$contenedor.find('[data-accion="limpiar"]').prop("disabled", this.subiendo);
		}

		agregar_archivos(lista_archivos) {
			if (this.subiendo) {
				return;
			}
			const nuevos = Array.from(lista_archivos || []);
			if (!nuevos.length) {
				return;
			}
			this.aviso_local = "";
			this.error_envio = "";
			this.resultados = null;
			this._cancelado = false;

			if (nuevos.length > MAX_ARCHIVOS_TOTAL) {
				this.archivos = [];
				this.aviso_local = __(
					"Puede subir hasta {0} archivos por envío. Elija una cantidad menor.",
					[MAX_ARCHIVOS_TOTAL]
				);
				this.renderizar();
				return;
			}

			this.archivos = nuevos;
			this.renderizar();
		}

		limpiar_seleccion() {
			if (this.subiendo) {
				return;
			}
			this.archivos = [];
			this.resultados = null;
			this.procesados = 0;
			this.total = 0;
			this.aviso_local = "";
			this.error_envio = "";
			this._cancelado = false;
			this.renderizar();
		}

		construir_tandas(entradas_validas) {
			const tandas = [];
			let tanda_actual = [];
			let bytes_tanda = 0;

			for (const entrada of entradas_validas) {
				const tamano_archivo = entrada.archivo?.size || 0;
				const tamano_envio = Math.ceil(tamano_archivo / 3) * 4;
				const excede_cantidad = tanda_actual.length >= MAX_ARCHIVOS_TANDA;
				const excede_tamano =
					tanda_actual.length > 0 && bytes_tanda + tamano_envio > MAX_BYTES_TANDA;

				if (excede_cantidad || excede_tamano) {
					tandas.push(tanda_actual);
					tanda_actual = [];
					bytes_tanda = 0;
				}
				tanda_actual.push(entrada);
				bytes_tanda += tamano_envio;
			}

			if (tanda_actual.length > 0) {
				tandas.push(tanda_actual);
			}
			return tandas;
		}

		async iniciar_subida() {
			if (!this.puede_subir()) {
				return;
			}

			const id_subida = ++this._id_subida;
			const empresa = this.company;
			const lista = this.archivos.slice();

			this.subiendo = true;
			this._cancelado = false;
			this.aviso_local = "";
			this.error_envio = "";
			this.total = lista.length;
			this.procesados = 0;
			this.resultados = new Array(lista.length).fill(null);

			const para_enviar = [];

			lista.forEach((archivo, idx) => {
				const nombre = archivo.name || __("Archivo sin nombre");
				if (!es_extension_json(nombre)) {
					this.resultados[idx] = {
						nombre,
						resultado: "rechazado",
						motivo: __("Solo se admiten archivos con extensión .json."),
						dte: null,
						codigo_generacion: null,
						tipo_dte: null,
						fecha_emision: null,
						periodo: null,
						periodo_titulo: null,
						fuera_de_periodo: false,
						advertencias: [],
					};
					this.procesados += 1;
					return;
				}
				if (archivo.size > MAX_BYTES_ARCHIVO) {
					this.resultados[idx] = {
						nombre,
						resultado: "rechazado",
						motivo: __("El archivo supera el tamaño máximo de 2 MB."),
						dte: null,
						codigo_generacion: null,
						tipo_dte: null,
						fecha_emision: null,
						periodo: null,
						periodo_titulo: null,
						fuera_de_periodo: false,
						advertencias: [],
					};
					this.procesados += 1;
					return;
				}
				para_enviar.push({ idx, nombre, archivo });
			});

			this.renderizar();

			try {
				const tandas = this.construir_tandas(para_enviar);

				for (const tanda of tandas) {
					if (this._cancelado || this._id_subida !== id_subida) {
						break;
					}
					const payload = [];
					const enviados = [];
					for (const item of tanda) {
						if (this._cancelado || this._id_subida !== id_subida) {
							break;
						}
						let buffer;
						try {
							buffer = await item.archivo.arrayBuffer();
						} catch {
							if (this._id_subida !== id_subida) {
								return;
							}
							this.resultados[item.idx] = {
								nombre: item.nombre,
								resultado: "rechazado",
								motivo: __("No se pudo leer el archivo desde su equipo."),
								dte: null,
								codigo_generacion: null,
								tipo_dte: null,
								fecha_emision: null,
								periodo: null,
								periodo_titulo: null,
								fuera_de_periodo: false,
								advertencias: [],
							};
							this.procesados += 1;
							this.actualizar_progreso();
							continue;
						}
						payload.push({
							nombre: item.nombre,
							contenido_base64: bytes_a_base64(buffer),
						});
						enviados.push(item);
					}
					if (this._cancelado || this._id_subida !== id_subida) {
						break;
					}
					if (!enviados.length) {
						continue;
					}

					const res = await frappe.call({
						method: this.opciones.metodo,
						type: "POST",
						args: {
							company: empresa,
							archivos: payload,
						},
					});

					if (this._id_subida !== id_subida) {
						return;
					}

					const respuesta = Array.isArray(res?.message) ? res.message : [];
					enviados.forEach((item, pos) => {
						const fila = respuesta[pos] || {
							nombre: item.nombre,
							resultado: "rechazado",
							motivo: __("No se recibió respuesta del servidor para este archivo."),
							dte: null,
							codigo_generacion: null,
							tipo_dte: null,
							fecha_emision: null,
							periodo: null,
							periodo_titulo: null,
							fuera_de_periodo: false,
							advertencias: [],
						};
						this.resultados[item.idx] = fila;
						this.procesados += 1;
					});

					this.actualizar_progreso();

					if (this._cancelado) {
						break;
					}
				}
			} catch {
				if (this._id_subida !== id_subida) {
					return;
				}
				this.error_envio = __(
					"Se detuvo la carga por un error del servidor. Los archivos ya procesados quedaron registrados."
				);
			} finally {
				if (this._id_subida === id_subida) {
					this.subiendo = false;
					this.resultados = (this.resultados || []).filter(Boolean);
					this.renderizar();
				}
			}
		}

		actualizar_progreso() {
			const porcentaje = this.total > 0 ? Math.round((this.procesados / this.total) * 100) : 0;
			this.$contenedor.find('[data-campo="progreso-texto"]').text(
				__("{0} de {1} archivos", [this.procesados, this.total])
			);
			this.$contenedor
				.find('[data-campo="progreso-barra"]')
				.css("width", `${porcentaje}%`)
				.attr("aria-valuenow", porcentaje);
		}

		renderizar_panel_carga() {
			const cantidad = this.archivos.length;
			const aviso_html = this.aviso_local
				? `<div class="kf-subida-alerta" role="alert">${escapar(this.aviso_local)}</div>`
				: "";

			const nota_formato_html = this.opciones.nota_formato
				? `<p class="text-muted small mb-3">${escapar(this.opciones.nota_formato)}</p>`
				: "";

			const texto_seleccion = cantidad
				? __("{0} archivos elegidos", [cantidad])
				: __("Ningún archivo elegido todavía.");

			const vista_archivos =
				cantidad > 0
					? `
						<div class="kf-subida-seleccion">
							<div class="kf-subida-seleccion-cabecera">
								<strong>${escapar(texto_seleccion)}</strong>
								<button type="button" class="btn btn-default btn-xs" data-accion="limpiar" ${this.subiendo ? "disabled" : ""}>
									${escapar(__("Quitar selección"))}
								</button>
							</div>
							<ul class="kf-subida-lista-previa">
								${this.archivos
									.slice(0, 12)
									.map(
										(f) => `
										<li>
											<span>${escapar(f.name)}</span>
											<span class="text-muted">${escapar(formatear_tamano(f.size))}</span>
										</li>
									`
									)
									.join("")}
								${
									cantidad > 12
										? `<li class="text-muted">${escapar(__("Y {0} archivos más...", [cantidad - 12]))}</li>`
										: ""
								}
							</ul>
						</div>
					`
					: "";

			const barra_progreso = this.subiendo
				? `
					<div class="kf-subida-progreso">
						<div class="kf-subida-progreso-texto" data-campo="progreso-texto">
							${escapar(__("{0} de {1} archivos", [this.procesados, this.total]))}
						</div>
						<div class="progress">
							<div
								class="progress-bar"
								role="progressbar"
								data-campo="progreso-barra"
								style="width: ${this.total > 0 ? Math.round((this.procesados / this.total) * 100) : 0}%"
								aria-valuemin="0"
								aria-valuemax="100"
								aria-valuenow="${this.total > 0 ? Math.round((this.procesados / this.total) * 100) : 0}"
							></div>
						</div>
					</div>
				`
				: "";

			return `
				<div class="kf-subida-panel">
					<p class="text-muted mb-3">
						${escapar(this.opciones.texto_introduccion)}
					</p>
					${nota_formato_html}
					${aviso_html}
					<div class="kf-subida-zona" data-area="zona-arrastre">
						<div class="kf-subida-zona-titulo">${escapar(__("Arrastre aquí los archivos JSON"))}</div>
						<p class="text-muted mb-3">${escapar(__("O elija varios archivos desde su equipo."))}</p>
						<button type="button" class="btn btn-default btn-sm" data-accion="elegir" ${this.subiendo ? "disabled" : ""}>
							${escapar(__("Elegir archivos"))}
						</button>
						<input
							type="file"
							class="kf-subida-input-oculto"
							data-campo="input-archivos"
							multiple
							accept=".json,application/json"
						/>
					</div>
					${vista_archivos}
					${barra_progreso}
					<div class="kf-subida-acciones">
						<button type="button" class="btn btn-primary btn-sm" data-accion="subir" ${this.puede_subir() ? "" : "disabled"}>
							${escapar(this.subiendo ? __("Subiendo...") : __("Subir"))}
						</button>
					</div>
				</div>
			`;
		}

		renderizar_resumen() {
			const filas = this.resultados || [];
			const creados = filas.filter((f) => f.resultado === "creado").length;
			const existentes = filas.filter((f) => f.resultado === "existente").length;
			const rechazados = filas.filter((f) => f.resultado === "rechazado").length;
			const con_advertencias = filas.filter(
				(f) => Array.isArray(f.advertencias) && f.advertencias.length > 0
			).length;
			const fuera_de_periodo = filas.filter((f) => Boolean(f.fuera_de_periodo)).length;

			const error_html = this.error_envio
				? `<div class="kf-subida-alerta" role="alert">${escapar(this.error_envio)}</div>`
				: "";

			const aviso_cancelado = this._cancelado
				? `<div class="kf-subida-alerta" role="alert">${escapar(
						__("Se canceló el envío restante al salir de la página. Lo ya enviado quedó registrado.")
					)}</div>`
				: "";

			const filas_html = filas
				.map((fila) => {
					const enlace_dte = fila.dte
						? frappe.utils.get_form_link(
								this.opciones.doctype,
								fila.dte,
								true,
								escapar(fila.dte)
							)
						: '<span class="text-muted">—</span>';
					const periodo = fila.periodo_titulo || fila.periodo || "";
					const marca_fuera = fila.fuera_de_periodo
						? `<span class="indicator-pill orange">${escapar(__("Fuera de período"))}</span>`
						: '<span class="text-muted">—</span>';

					return `
						<tr>
							<td class="kf-subida-celda-nombre">${escapar(fila.nombre)}</td>
							<td>${insignia_resultado(fila)}</td>
							<td>${enlace_dte}</td>
							<td>${periodo ? escapar(periodo) : '<span class="text-muted">—</span>'}</td>
							<td>${marca_fuera}</td>
							<td>${renderizar_detalle_fila(fila)}</td>
						</tr>
					`;
				})
				.join("");

			return `
				<div class="kf-subida-panel">
					<div class="kf-subida-resumen-cabecera">
						<h4 class="mb-0">${escapar(__("Resumen de la carga"))}</h4>
						<button type="button" class="btn btn-primary btn-sm" data-accion="subir-mas">
							${escapar(__("Subir más archivos"))}
						</button>
					</div>
					${error_html}
					${aviso_cancelado}
					<div class="kf-subida-contadores">
						<div class="kf-subida-contador kf-contador-creados">
							<div class="kf-subida-contador-valor">${creados}</div>
							<div class="kf-subida-contador-etiqueta">${escapar(__("Creados"))}</div>
						</div>
						<div class="kf-subida-contador kf-contador-existentes">
							<div class="kf-subida-contador-valor">${existentes}</div>
							<div class="kf-subida-contador-etiqueta">${escapar(__("Ya existían"))}</div>
						</div>
						<div class="kf-subida-contador kf-contador-rechazados">
							<div class="kf-subida-contador-valor">${rechazados}</div>
							<div class="kf-subida-contador-etiqueta">${escapar(__("Rechazados"))}</div>
						</div>
						<div class="kf-subida-contador kf-contador-advertencias">
							<div class="kf-subida-contador-valor">${con_advertencias}</div>
							<div class="kf-subida-contador-etiqueta">${escapar(__("Con advertencias"))}</div>
						</div>
						<div class="kf-subida-contador kf-contador-fuera">
							<div class="kf-subida-contador-valor">${fuera_de_periodo}</div>
							<div class="kf-subida-contador-etiqueta">${escapar(__("Fuera de período"))}</div>
						</div>
					</div>
					<div class="table-responsive">
						<table class="table table-bordered table-sm kf-subida-tabla">
							<thead>
								<tr>
									<th>${escapar(__("Archivo"))}</th>
									<th>${escapar(__("Resultado"))}</th>
									<th>${escapar(__("DTE"))}</th>
									<th>${escapar(__("Período"))}</th>
									<th>${escapar(__("Fuera de período"))}</th>
									<th>${escapar(__("Motivo o advertencias"))}</th>
								</tr>
							</thead>
							<tbody>${filas_html}</tbody>
						</table>
					</div>
				</div>
			`;
		}

		renderizar() {
			const mostrar_resumen = !this.subiendo && Array.isArray(this.resultados);
			this.$contenedor.html(
				mostrar_resumen ? this.renderizar_resumen() : this.renderizar_panel_carga()
			);

			if (mostrar_resumen) {
				this.$contenedor.find('[data-accion="subir-mas"]').on("click", () => {
					this.limpiar_seleccion();
				});
				return;
			}

			const $input = this.$contenedor.find('[data-campo="input-archivos"]');
			const $zona = this.$contenedor.find('[data-area="zona-arrastre"]');

			this.$contenedor.find('[data-accion="elegir"]').on("click", () => {
				if (!this.subiendo) {
					$input.trigger("click");
				}
			});

			$input.on("change", (e) => {
				this.agregar_archivos(e.target.files);
				e.target.value = "";
			});

			$zona
				.on("dragenter dragover", (e) => {
					e.preventDefault();
					e.stopPropagation();
					if (!this.subiendo) {
						$zona.addClass("kf-subida-zona-activa");
					}
				})
				.on("dragleave drop", (e) => {
					e.preventDefault();
					e.stopPropagation();
					$zona.removeClass("kf-subida-zona-activa");
				})
				.on("drop", (e) => {
					const archivos = e.originalEvent?.dataTransfer?.files;
					this.agregar_archivos(archivos);
				});

			this.$contenedor.find('[data-accion="limpiar"]').on("click", () => {
				this.limpiar_seleccion();
			});

			this.$contenedor.find('[data-accion="subir"]').on("click", () => {
				this.iniciar_subida();
			});
		}
	};
})();
