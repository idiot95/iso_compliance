// SOP-004: one feedback request per customer per year. The email goes from the sender's own Outlook.
frappe.ui.form.on("Customer Feedback Request", {
	refresh(frm) {
		if (frm.is_new() || ["Answered", "Skipped"].includes(frm.doc.status)) return;
		const call = (method, args) => frappe.call({ method: `iso_compliance.feedback.${method}`, args, freeze: true });

		frm.add_custom_button(frm.doc.status === "Sent" ? __("Send Again") : __("Send to Customer"), async () => {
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
					{ fieldname: "to", fieldtype: "Data", label: __("To"), reqd: 1, default: draft.to },
					{ fieldname: "message", fieldtype: "Small Text", label: __("Message"), reqd: 1, default: draft.message },
					{ fieldname: "deliveries", fieldtype: "HTML", options: draft.table },
				],
				primary_action_label: __("Send"),
				primary_action(values) {
					d.disable_primary_action();
					call("send", { name: frm.doc.name, to: values.to, message: values.message })
						.then(() => {
							d.hide();
							frappe.show_alert({ message: __("Sent to {0}", [frappe.utils.escape_html(values.to)]), indicator: "green" });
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
			});
		});
		frm.add_custom_button(__("Skip This Year"), () => {
			frappe.confirm(__("Skip {0} this year?", [frm.doc.customer.bold()]), () =>
				call("skip", { name: frm.doc.name }).then(() => frm.reload_doc()));
		});
	},
});
