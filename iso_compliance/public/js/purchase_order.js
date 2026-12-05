// Supplier approval standing shown as soon as a supplier is picked on a
// Purchase Order, and the override box offered only when it is needed.
// The same on a Purchase Receipt or Invoice with no Purchase Order on any line.
// Enforcement is server-side (overrides/purchase_order.py).

const HCC_OVERRIDE_FIELDS = [
	"custom_supplier_override",
	"custom_supplier_override_reason",
	"custom_supplier_override_by",
];

function hcc_show_supplier_standing(frm) {
	// A receipt or invoice against an order was checked on the order.
	const against_order = frm.doctype !== "Purchase Order" && (frm.doc.items || []).some((row) => row.purchase_order);
	if (!frm.doc.supplier || against_order) {
		frm.toggle_display(HCC_OVERRIDE_FIELDS, false);
		return;
	}
	Promise.all([
		frappe.db.get_value("Supplier", frm.doc.supplier, [
			"custom_approval_status",
			"custom_score",
			"custom_reapproval_due",
			"custom_evaluation_required",
		]),
		frappe.db.count("Supplier Evaluation", { filters: { supplier: frm.doc.supplier, docstatus: 1 } }),
	]).then(([r, evaluations]) => {
		const s = r && r.message;
		if (!s) return;
		const status = s.custom_approval_status;
		// A supplier not ticked for evaluation is outside SOP-005: no lock, unless
		// Suspended, or Not Approved by a submitted evaluation (blocked whatever the tick).
		const blocked = status === "Suspended" || (status === "Not Approved" && evaluations > 0);
		const checked = s.custom_evaluation_required || blocked;
		const approved = status === "Approved" || !checked;
		// The override is only meaningful for a supplier that needs one;
		// a submitted order keeps showing it if it was used.
		frm.toggle_display("custom_supplier_override", !approved && status !== "Suspended" && (frm.doc.docstatus === 0 || frm.doc.custom_supplier_override));
		frm.toggle_display("custom_supplier_override_reason", !!frm.doc.custom_supplier_override);
		frm.toggle_display("custom_supplier_override_by", !!frm.doc.custom_supplier_override_by);

		if (frm.doc.docstatus !== 0) return;
		frm.set_intro("");
		const noun = frm.doctype === "Purchase Order" ? __("order") : __(frm.doctype);
		const score = s.custom_score ? ` — ${(s.custom_score / 20).toFixed(1)}★` : "";
		if (!checked) {
			return;
		} else if (approved && s.custom_reapproval_due && s.custom_reapproval_due < frappe.datetime.get_today()) {
			frm.set_intro(
				__("Supplier is Approved{0}, but their re-approval was due on {1} (REG-007). Plan their re-evaluation (FRM-005).", [
					score,
					frappe.datetime.str_to_user(s.custom_reapproval_due),
				]),
				"orange"
			);
		} else if (approved) {
			frm.set_intro(__("Supplier is Approved{0} (REG-007).", [score]), "green");
		} else if (status === "Suspended") {
			frm.set_intro(__("Supplier is Suspended: this {0} can't be submitted (SOP-005).", [noun]), "red");
		} else {
			frm.set_intro(
				__(
					"Supplier is {0}, not Approved: this {1} can't be submitted. Approve the supplier with a Supplier Evaluation (FRM-005), or for an urgent {1} tick Override supplier approval and have a Purchase Manager or Quality Manager submit it.",
					[status ? __(status) : __("not yet evaluated"), noun]
				),
				"red"
			);
		}
	});
}

["Purchase Order", "Purchase Receipt", "Purchase Invoice"].forEach((doctype) => {
	frappe.ui.form.on(doctype, {
		refresh: hcc_show_supplier_standing,
		supplier: hcc_show_supplier_standing,
		custom_supplier_override: hcc_show_supplier_standing,
	});
});
