// Decodificación y despliegue compartido de `_server_messages` de respuestas `fetch`.

frappe.provide("kontaflow");

kontaflow.decodificar_mensajes_servidor = function (server_messages) {
	let lista = [];
	if (Array.isArray(server_messages)) {
		lista = server_messages;
	} else if (typeof server_messages === "string" && server_messages.trim()) {
		try {
			const parsed = JSON.parse(server_messages);
			if (Array.isArray(parsed)) {
				lista = parsed;
			}
		} catch {
			return [];
		}
	}

	const mensajes = [];
	for (const elemento of lista) {
		let entrada = elemento;
		if (typeof entrada === "string") {
			try {
				entrada = JSON.parse(entrada);
			} catch {
				const texto = entrada.trim();
				if (texto) {
					mensajes.push(texto);
				}
				continue;
			}
		}
		if (entrada && typeof entrada === "object" && typeof entrada.message === "string") {
			const texto = entrada.message.trim();
			if (texto) {
				mensajes.push(texto);
			}
		} else if (typeof entrada === "string" && entrada.trim()) {
			mensajes.push(entrada.trim());
		}
	}
	return mensajes;
};

kontaflow.mostrar_mensajes_servidor = function (error, mensaje_respaldo) {
	const mensajes = kontaflow.decodificar_mensajes_servidor(error?._server_messages);
	if (!mensajes.length) {
		if (mensaje_respaldo) {
			frappe.msgprint(mensaje_respaldo);
		}
		return;
	}
	for (const mensaje of mensajes) {
		frappe.msgprint(mensaje);
	}
};
