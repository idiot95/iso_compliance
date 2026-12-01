# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""REG-008, REG-009 and REG-018 open their live register report instead of a
plain list. The Department desks show a register's mapped report (hcc_erp_edits
iso_links), so they move to the Operations Desk, which carries Quality's items,
with this. Only the mapping changes, not the document's text; one already
mapped to something else is left alone."""

import frappe

REPORTS = {
	"HCCPL/QMS/REG-008": "Customer Complaint Register",
	"HCCPL/QMS/REG-009": "Nonconforming Product Register",
	"HCCPL/QMS/REG-018": "Corrective Action Records",
}


def execute():
	for name, report in REPORTS.items():
		if not frappe.db.exists("Controlled Document", name) or not frappe.db.exists("Report", report):
			continue
		if frappe.db.get_value("Controlled Document", name, "mapped_report"):
			continue
		frappe.db.set_value("Controlled Document", name, "mapped_report", report, update_modified=False)
