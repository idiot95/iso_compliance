// SOP-004: the rounds, past and to come.
frappe.listview_settings["Customer Feedback Request"] = {
	get_indicator(doc) {
		const colour = { Draft: "orange", Scheduled: "blue", Sending: "yellow", Paused: "red", Sent: "green", Cancelled: "gray" }[doc.status];
		return [__(doc.status), colour, `status,=,${doc.status}`];
	},
	onload(listview) {
		listview.page.add_inner_button(__("See Results"), () => frappe.set_route("query-report", "Customer Feedback Summary"));
	},
};
