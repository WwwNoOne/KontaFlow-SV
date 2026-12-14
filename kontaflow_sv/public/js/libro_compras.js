// Descarga compartida del Libro de Compras (Excel) para el reporte y el diálogo del período.

frappe.provide("kontaflow");

kontaflow.descargar_libro_compras = async function ({ company, periodo, modo } = {}) {
	if (!company || !periodo) {
		frappe.msgprint(__("Indique la empresa y el período para exportar el libro de compras."));
		return false;
	}

	const mensaje_error = __("No se pudo exportar el libro de compras.");
	try {
		const respuesta = await fetch("/api/method/kontaflow_sv.api.exportar_libro_compras", {
			method: "POST",
			headers: { "X-Frappe-CSRF-Token": frappe.csrf_token },
			body: new URLSearchParams({ company, periodo, modo: modo || "Definitivo" }),
		});
		if (!respuesta.ok) {
			const error = await respuesta.json().catch(() => ({}));
			const aviso =
				respuesta.status === 403
					? __("No tiene permiso para exportar el libro de compras.")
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
