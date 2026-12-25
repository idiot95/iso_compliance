// SOP-016: the agenda holds the required inputs with ERPNext's figures; this brings them up to date.
frappe.ui.form.on("Quality Meeting", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.status !== "Open") return;
		frm.add_custom_button(__("Refresh Agenda Figures"), () => {
			frappe.confirm(__("Replace the agenda with today's figures? Text typed into the agenda is lost."), () => {
				frappe.call("iso_compliance.overrides.management_review.refresh_agenda", { name: frm.doc.name })
					.then(() => frm.reload_doc());
			});
		});
	},
});
