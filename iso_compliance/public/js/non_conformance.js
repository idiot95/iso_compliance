// SOP-013: the Managing Director approves the disposition with one tap, for scrap, a
// concession or a Critical issue. The server (overrides/non_conformance.py) decides and checks.
frappe.ui.form.on("Non Conformance", {
	refresh(frm) {
		const needed = frm.doc.__onload && frm.doc.__onload.md_decides;
		if (!needed || frm.is_new() || frm.doc.custom_approved_by || frm.doc.status !== "Open") return;
		frm.add_custom_button(__("Approve Disposition"), () => {
			frappe.confirm(__("Approve the disposition {0} in your name?", [__(frm.doc.custom_disposition).bold()]), () => {
				frm.set_value("custom_approved_by", frappe.session.user).then(() => frm.save());
			});
		}).addClass("btn-primary");
	},
});
