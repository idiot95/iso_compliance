// SOP-013: the Managing Director approves the NCR and its disposition with one tap.
// The server (overrides/non_conformance.py) checks it is the Managing Director.
frappe.ui.form.on("Non Conformance", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.custom_approved_by || frm.doc.status !== "Open") return;
		frm.add_custom_button(__("Approve NCR and Disposition"), () => {
			frappe.confirm(__("Approve this NCR and its disposition in your name?"), () => {
				frm.set_value("custom_approved_by", frappe.session.user).then(() => frm.save());
			});
		}).addClass("btn-primary");
	},
});
