# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""A customer complaint now ends at Close, which closes the NCR and the
corrective action (issues/routes.py). Complaints already open drop the Check
step they had not reached yet."""

import json

import frappe


def execute():
	for name, raw in frappe.get_all("Issue", filters={"custom_steps": ["like", '%"check"%']},
	                                fields=["name", "custom_steps"], as_list=True):
		steps = json.loads(raw)
		keys = [s["key"] for s in steps]
		check = next((s for s in steps if s["key"] == "check"), None)
		if "close" not in keys or not check or check["status"] != "pending":
			continue
		steps.remove(check)
		frappe.db.set_value("Issue", name, "custom_steps", json.dumps(steps), update_modified=False)
