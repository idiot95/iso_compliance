// SOP-004: all customer feedback together, with each contact's answer under their customer.
frappe.query_reports["Customer Feedback Summary"] = {
	filters: [
		{ fieldname: "round", label: __("Round"), fieldtype: "Link", options: "Customer Feedback Request" },
		{ fieldname: "from_date", label: __("From"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -12) },
		{ fieldname: "to_date", label: __("To"), fieldtype: "Date", default: frappe.datetime.get_today() },
	],
	tree: true,
	name_field: "who",
	initial_depth: 1,
	formatter(value, row, column, data, default_formatter) {
		const shown = default_formatter(value, row, column, data);
		if (column.fieldname === "check" && value) return `<span class="indicator-pill orange">${shown}</span>`;
		return data && data.bold ? `<b>${shown}</b>` : shown;
	},
};
