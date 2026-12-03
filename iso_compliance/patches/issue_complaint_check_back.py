# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""The effectiveness Check is back after Close on a complaint with a corrective
action (decided 1 Dec 2026, after it was briefly dropped). Open complaints that
lost their Check get it back as the last step."""

import json

import frappe


def execute():
	# A site that never had Report Issue has no steps field yet (iso_compliance's
	# after_migrate creates it after the patches run), so there is nothing to fix.
	if not frappe.db.has_column("Issue", "custom_steps"):
		return
	for name, raw in frappe.get_all("Issue", filters={"custom_steps": ["like", '%"close"%'], "status": ["!=", "Closed"]},
	                                fields=["name", "custom_steps"], as_list=True):
		steps = json.loads(raw)
		keys = [s["key"] for s in steps]
		if "rca" not in keys or "check" in keys or "closed" not in keys:
			continue
		steps.insert(keys.index("closed"), {"key": "check", "status": "pending"})
		frappe.db.set_value("Issue", name, "custom_steps", json.dumps(steps), update_modified=False)
