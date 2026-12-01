// Every open Issue: its step, who has it, how late. Overdue first.
frappe.query_reports["Issues in Progress"] = {
	filters: [
		{ fieldname: "complaints", label: __("Show"), fieldtype: "Select", options: ["", "Customer complaints", "Internal"] },
		{ fieldname: "person", label: __("With"), fieldtype: "Link", options: "User" },
	],
	formatter(value, row, column, data, default_formatter) {
		const html = default_formatter(value, row, column, data);
		if (data && column.fieldname === "late" && data.late > 0) return `<span class="indicator-pill red">${data.late}</span>`;
		return html;
	},
};
