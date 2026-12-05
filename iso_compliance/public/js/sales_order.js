// FRM-036 on the Sales Order form: a create button that opens the review
// pre-filled, and a banner when SOP-004's slabs demand one. The actual gate
// is server-side (overrides/sales_order.py); this file is convenience only.

frappe.ui.form.on("Sales Order", {
	refresh(frm) {
		if (frm.doc.__islocal) return;

		// A complaint is usually about a delivered order, so this shows on
		// submitted orders too. "Customer Complaint" is the QMS name for an
		// Issue raised against an order (FRM-028 / REG-008).
		if (frappe.model.can_create("Issue")) {
			frm.add_custom_button(
				__("Customer Complaint"),
				() => {
					frappe.route_options = {
						custom_sales_order: frm.doc.name,
						customer: frm.doc.customer,
					};
					frappe.new_doc("Issue");
				},
				__("Create")
			);
		}

		// Feedback, like complaints, usually concerns a delivered order.
		if (frappe.model.can_create("Quality Feedback")) {
			frm.add_custom_button(
				__("Customer Feedback"),
				() => {
					frappe.route_options = {
						document_type: "Customer",
						document_name: frm.doc.customer,
					};
					frappe.new_doc("Quality Feedback");
				},
				__("Create")
			);
		}

		if (frm.doc.docstatus !== 0) return;
		if (!frappe.model.can_create("Techno Commercial Review")) return;

		frm.add_custom_button(
			__("Techno-Commercial Review"),
			() => {
				frappe.route_options = { sales_order: frm.doc.name };
				frappe.new_doc("Techno Commercial Review");
			},
			__("Create")
		);

		// Slabs are rupee values: compare the company-currency total, not the
		// foreign-currency figure on an export order.
		const STANDARD_FROM = 500000;
		const DETAILED_FROM = 1000000;
		const value = frm.doc.base_grand_total || 0;
		if (value < STANDARD_FROM) return;
		const tier = value >= DETAILED_FROM ? __("Detailed") : __("Standard");

		// A review done on the quotation this order came from counts as the order's own.
		const quotations = [...new Set((frm.doc.items || []).map((row) => row.prevdoc_docname).filter(Boolean))];
		const or_filters = [["sales_order", "=", frm.doc.name]];
		if (quotations.length) or_filters.push(["quotation", "in", quotations]);
		frappe.db
			.get_list("Techno Commercial Review", {
				filters: { docstatus: 1 },
				or_filters,
				fields: ["name", "outcome"],
				limit: 1,
			})
			.then((rows) => {
				if (rows && rows.length) return;
				// Clear before setting: refresh fires more than once around a
				// save, and stacked intros show the banner twice.
				frm.set_intro("");
				frm.set_intro(
					__(
						"This order requires a {0} Techno-Commercial Review (FRM-036) before it can be submitted. Use Create → Techno-Commercial Review.",
						[tier]
					),
					"orange"
				);
			});
	},
});

// An order from an expired quotation (Abdeali, 05-12-2026): its review was done while the quotation
// was valid, so before submitting, confirm it was checked again (costing, terms), or start a new
// review on this order. Nothing is blocked: the tick is recorded with who and when.
frappe.ui.form.on("Sales Order", {
	refresh(frm) {
		if (frm.doc.docstatus !== 0 || frm.is_new()) return;
		frappe.xcall("iso_compliance.overrides.sales_order.expired_quotation_reviews_for", { sales_order: frm.doc.name }).then((rows) => {
			if (!rows || !rows.length || frm.doc.custom_tcr_rechecked) return;
			frm.dashboard.set_headline_alert(
				__("Quotation {0} has expired. Re-check its Techno-Commercial Review before submitting, or start a new review on this order.",
					[rows.map((r) => frappe.utils.escape_html(r.quotation)).join(", ")]),
				"orange"
			);
		});
	},
	before_submit(frm) {
		if (frm.doc.custom_tcr_rechecked || frm.__iso_expired_ok) return;
		return frappe.xcall("iso_compliance.overrides.sales_order.expired_quotation_reviews_for", { sales_order: frm.doc.name }).then((rows) => {
			if (!rows || !rows.length) return;
			frappe.validated = false; // asked first; submitted again from the dialog
			iso_expired_quotation_dialog(frm, rows);
		});
	},
});

function iso_expired_quotation_dialog(frm, rows) {
	const esc = frappe.utils.escape_html;
	const list = rows.map((r) => `<li>${__("Quotation {0}, valid till {1}: review {2}", [
		`<b>${esc(r.quotation)}</b>`, esc(frappe.datetime.str_to_user(r.valid_till)),
		`<a href="/app/techno-commercial-review/${encodeURIComponent(r.review)}" target="_blank">${esc(r.review)}</a>`])}</li>`).join("");
	const d = new frappe.ui.Dialog({
		title: __("Quotation Expired"),
		fields: [
			{ fieldtype: "HTML", options: `<p>${__("This order relies on a Techno-Commercial Review done while the quotation was valid:")}</p><ul>${list}</ul><p class="text-muted small">${__("Check the costing and terms again before accepting the order, or start a new review on it.")}</p>` },
			{ fieldname: "rechecked", fieldtype: "Check", label: __("I have re-checked the Techno-Commercial Review (costing and terms) for this order") },
		],
		primary_action_label: __("Submit Order"),
		primary_action: async (v) => {
			if (!v.rechecked) {
				frappe.msgprint(__("Tick that the review was re-checked, or start a new review on this order."));
				return;
			}
			d.hide();
			await frm.set_value("custom_tcr_rechecked", 1);
			frm.__iso_expired_ok = true;
			frm.savesubmit();
		},
		secondary_action_label: __("Start New Review on This Order"),
		secondary_action: () => {
			d.hide();
			frappe.route_options = { sales_order: frm.doc.name };
			frappe.new_doc("Techno Commercial Review");
		},
	});
	d.show();
}
