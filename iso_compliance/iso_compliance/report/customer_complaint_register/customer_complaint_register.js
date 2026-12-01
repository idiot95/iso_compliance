// REG-008: every customer complaint, from the Issue that carries it.
frappe.query_reports["Customer Complaint Register"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -12) },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date" },
		{ fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer" },
		{ fieldname: "issue_type", label: __("Type"), fieldtype: "Link", options: "Issue Type" },
		{ fieldname: "state", label: __("Open or Closed"), fieldtype: "Select", options: ["", "Open", "Closed"] },
	],
	formatter(value, row, column, data, default_formatter) {
		const html = default_formatter(value, row, column, data);
		if (data && column.fieldname === "severity" && value) {
			return `<span class="indicator-pill ${{ Critical: "red", Major: "orange" }[value] || "gray"}">${frappe.utils.escape_html(value)}</span>`;
		}
		return html;
	},
};
