// SOP-004: the feedback email, twice a year, to all customers together from the no-reply address.
frappe.listview_settings["Customer Feedback Request"] = {
	get_indicator(doc) {
		const colour = { "To Send": "orange", Sent: "blue", Answered: "green", Skipped: "gray" }[doc.status];
		return [__(doc.status), colour, `status,=,${doc.status}`];
	},
	onload(listview) {
		listview.page.add_inner_button(__("See Results"), () => frappe.set_route("query-report", "Customer Feedback Summary"));
		if (!["System Manager", "Sales Manager"].some((r) => frappe.user.has_role(r))) return;
		listview.page.add_inner_button(__("Send to All"), async () => {
			const { message: s } = await frappe.call("iso_compliance.feedback.round_status");
			const missing = s.no_email.length
				? `<p>${__("{0} customers have no email address and are left out:", [s.no_email.length])}</p><p>${s.no_email
						.map((c) => frappe.utils.escape_html(c))
						.join("<br>")}</p>`
				: "";
			if (!s.customers) {
				frappe.msgprint(`<p>${__("Nothing is ready to send.")}</p>${missing}`);
				return;
			}
			if (s.connect_url) {
				frappe.confirm(__("Connect your Outlook first. Open the sign-in page?"), () => {
					window.location.href = s.connect_url;
				});
				return;
			}
			frappe.confirm(
				`<p>${__("Send {0} emails to {1} customers from {2}?", [s.emails, s.customers, s.from])}</p>${missing}`,
				() =>
					frappe.call({ method: "iso_compliance.feedback.send_round", type: "POST" }).then(() =>
						frappe.show_alert({ message: __("Sending. You will be told when it is finished."), indicator: "blue" })
					)
			);
		});
	},
};
