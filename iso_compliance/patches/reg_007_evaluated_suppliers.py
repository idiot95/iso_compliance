# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""REG-007, the Approved Suppliers Register, lists the suppliers under SOP-005 only: those ticked
"Evaluate this supplier", and those with an approval status (Abdeali, 05-12-2026). It listed every
enabled supplier. The same filter is in seed_data/controlled_documents.json."""

import frappe

FILTERS = '{"disabled": 0, "or": [["custom_evaluation_required", "=", 1], ["custom_approval_status", "is", "set"]]}'


def execute():
	if frappe.db.exists("Controlled Document", "HCCPL/QMS/REG-007"):
		frappe.db.set_value("Controlled Document", "HCCPL/QMS/REG-007", "mapped_filters", FILTERS, update_modified=False)
