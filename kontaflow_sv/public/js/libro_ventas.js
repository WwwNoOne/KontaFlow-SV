// Descarga compartida de los Libros de Ventas (Excel) para ambos reportes.

frappe.provide("kontaflow");

kontaflow.descargar_libro_ventas = async function ({ company, periodo, modo, libro } = {}) {
	if (!company || !periodo) {
		frappe.msgprint(__("Indique la empresa y el período para descargar el libro de ventas."));
		return false;
	}

	const mensaje_error = __("No se pudo descargar el libro de ventas.");
	try {
		const respuesta = await fetch("/api/method/kontaflow_sv.api.exportar_libro_ventas", {
			method: "POST",
			headers: { "X-Frappe-CSRF-Token": frappe.csrf_token },
			body: new URLSearchParams({
				company,
				periodo,
				modo: modo || "Definitivo",
				libro: libro || "Contribuyentes",
			}),
		});
		if (!respuesta.ok) {
			const error = await respuesta.json().catch(() => ({}));
			const aviso =
				respuesta.status === 403
					? __("No tiene permiso para descargar el libro de ventas.")
					: mensaje_error;
			kontaflow.mostrar_mensajes_servidor(error, aviso);
			return false;
		}

		const disposicion = respuesta.headers.get("Content-Disposition");
		const nombre = disposicion?.match(/;\s*filename\s*=\s*(?:"([^"]+)"|([^;]+))/i);
		if (!nombre) {
			frappe.msgprint(mensaje_error);
			return false;
		}

		const url = URL.createObjectURL(await respuesta.blob());
		const enlace = document.createElement("a");
		enlace.href = url;
		enlace.download = nombre[1] ?? nombre[2].trim();
		enlace.click();
		setTimeout(() => URL.revokeObjectURL(url), 1000);
		return true;
	} catch {
		frappe.msgprint(mensaje_error);
		return false;
	}
};
