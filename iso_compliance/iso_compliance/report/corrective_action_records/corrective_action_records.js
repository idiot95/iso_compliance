// REG-018: every corrective action, one row per action.
frappe.query_reports["Corrective Action Records"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -12) },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date" },
		{ fieldname: "status", label: __("Status"), fieldtype: "Select", options: ["", "Open", "Completed"] },
		{ fieldname: "responsible", label: __("Responsible"), fieldtype: "Link", options: "User" },
	],
	formatter(value, row, column, data, default_formatter) {
		const html = default_formatter(value, row, column, data);
		if (data && data.overdue && column.fieldname === "complete_by") return `<span class="text-danger">${html}</span>`;
		return html;
	},
};
