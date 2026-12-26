// SOP-004: one feedback request per customer, twice a year. All together from the no-reply address
// (list view); one customer at a time from the sender's own Outlook (here).
frappe.ui.form.on("Customer Feedback Request", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.status === "Skipped") return;
		const call = (method, args) => frappe.call({ method: `iso_compliance.feedback.${method}`, args, freeze: true });

		const waiting = (frm.doc.recipients || []).some((r) => r.status !== "Answered");
		if (waiting) frm.add_custom_button(frm.doc.status === "To Send" ? __("Send from My Outlook") : __("Follow Up"), async () => {
			if (frm.is_dirty()) await frm.save();
			const { message: draft } = await call("draft", { name: frm.doc.name });
			if (draft.connect_url) {
				frappe.confirm(__("Connect your Outlook first, so the email goes from your own mailbox. Open the sign-in page?"),
					() => { window.location.href = draft.connect_url; });
				return;
			}
			const d = new frappe.ui.Dialog({
				title: __("Send Feedback Request"),
				size: "large",
				fields: [
					{ fieldname: "to", fieldtype: "Data", label: __("To, one email each"), read_only: 1, default: draft.to },
					{ fieldname: "message", fieldtype: "Small Text", label: __("Message"), reqd: 1, default: draft.message },
					{ fieldname: "deliveries", fieldtype: "HTML", options: draft.table },
				],
				primary_action_label: __("Send"),
				primary_action(values) {
					d.disable_primary_action();
					call("send", { name: frm.doc.name, message: values.message })
						.then(({ message: r }) => {
							d.hide();
							frappe.show_alert({ message: __("{0} sent, {1} failed", [r.sent, r.failed]), indicator: r.failed ? "red" : "green" });
							frm.reload_doc();
						})
						.catch(() => d.enable_primary_action());
				},
			});
			d.show();
		}).addClass("btn-primary");

		// asked by phone or in person: the same form, filled in ERPNext
		frm.add_custom_button(__("Enter Answer"), () => {
			frappe.new_doc("Quality Feedback", {
				template: "Customer Feedback", document_type: "Customer", document_name: frm.doc.customer, custom_mode: "Phone",
				custom_feedback_request: frm.doc.name,
			});
		});
		if (frm.doc.status !== "Answered") frm.add_custom_button(__("Skip This Time"), () => {
			frappe.confirm(__("Skip {0} this time?", [frm.doc.customer.bold()]), () =>
				call("skip", { name: frm.doc.name }).then(() => frm.reload_doc()));
		});
	},
});
