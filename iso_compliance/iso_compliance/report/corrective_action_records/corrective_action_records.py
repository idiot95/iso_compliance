# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""REG-018 Corrective Action Records: one row per action, under the corrective
action it belongs to, with its root cause and whether it worked."""

import frappe
from frappe import _

from iso_compliance.issues import registers as r


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return columns(), data(filters)


def columns():
	return [
		{"label": _("Corrective Action"), "fieldname": "name", "fieldtype": "Link", "options": "Quality Action", "width": 130},
		{"label": _("Date"), "fieldname": "date", "fieldtype": "Date", "width": 95},
		{"label": _("Source"), "fieldname": "source", "fieldtype": "Data", "width": 140},
		{"label": _("Issue"), "fieldname": "issue", "fieldtype": "Link", "options": "Issue", "width": 130},
		{"label": _("NCR"), "fieldname": "ncr", "fieldtype": "Link", "options": "Non Conformance", "width": 120},
		{"label": _("Root Cause"), "fieldname": "root_cause", "fieldtype": "Data", "width": 220},
		{"label": _("No."), "fieldname": "idx", "fieldtype": "Int", "width": 50},
		{"label": _("Action"), "fieldname": "action", "fieldtype": "Data", "width": 240},
		{"label": _("Responsible"), "fieldname": "responsible", "fieldtype": "Data", "width": 130},
		{"label": _("Complete By"), "fieldname": "complete_by", "fieldtype": "Date", "width": 95},
		{"label": _("Action Status"), "fieldname": "action_status", "fieldtype": "Data", "width": 95},
		{"label": _("Overdue"), "fieldname": "overdue", "fieldtype": "Check", "width": 70},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 85},
		{"label": _("Effective"), "fieldname": "effective", "fieldtype": "Data", "width": 80},
		{"label": _("Verified On"), "fieldname": "verified", "fieldtype": "Date", "width": 95},
	]


def data(filters):
	where = {**r.date_filter(filters, "date")}
	if filters.get("status"):
		where["status"] = filters.status
	actions = frappe.get_all("Quality Action", filters=where, order_by="date desc, name desc", limit_page_length=0, fields=[
		"name", "date", "custom_source", "custom_issue", "custom_non_conformance", "custom_root_cause", "status",
		"custom_effectiveness_verified", "custom_verification_date"])
	if not actions:
		return []
	rows = frappe.get_all("Quality Action Resolution", filters={"parent": ["in", [a.name for a in actions]]},
	                      fields=["parent", "idx", "problem", "responsible", "completion_by", "status"],
	                      parent_doctype="Quality Action", order_by="idx asc", limit_page_length=0)
	by_parent = {}
	for row in rows:
		by_parent.setdefault(row.parent, []).append(row)
	who = r.names(row.responsible for row in rows)
	today = frappe.utils.getdate()
	out = []
	for a in actions:
		for row in by_parent.get(a.name) or [frappe._dict()]:
			if filters.get("responsible") and row.get("responsible") != filters.responsible:
				continue
			out.append({
				"name": a.name, "date": a.date, "source": a.custom_source, "issue": a.custom_issue,
				"ncr": a.custom_non_conformance, "root_cause": r.plain(a.custom_root_cause), "idx": row.get("idx"),
				"action": r.plain(row.get("problem")), "responsible": who.get(row.get("responsible")),
				"complete_by": row.get("completion_by"), "action_status": row.get("status"),
				"overdue": int(bool(row.get("completion_by") and row.get("status") != "Completed"
				                    and frappe.utils.getdate(row.completion_by) < today)),
				"status": a.status, "effective": a.custom_effectiveness_verified, "verified": a.custom_verification_date,
			})
	return out
