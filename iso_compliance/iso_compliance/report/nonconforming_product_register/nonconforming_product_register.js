// REG-009: every NCR, from a complaint or from an inspection.
frappe.query_reports["Nonconforming Product Register"] = {
	filters: [
		{ fieldname: "from_date", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -12) },
		{ fieldname: "to_date", label: __("To Date"), fieldtype: "Date" },
		{ fieldname: "source", label: __("Source"), fieldtype: "Select",
			options: ["", "Incoming", "In-Process", "Final Inspection", "Customer Complaint"] },
		{ fieldname: "status", label: __("Status"), fieldtype: "Select", options: ["", "Open", "Resolved", "Cancelled"] },
		{ fieldname: "item", label: __("Item"), fieldtype: "Link", options: "Item" },
	],
};
