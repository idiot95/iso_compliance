# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""REG-018 Corrective Action Records: one row per action, under the corrective
action it belongs to, with its root cause and whether it worked. With the
filter per_car (the printed register), one row per corrective action, its
actions listed in the one cell."""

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
		{"label": _("Source Ref."), "fieldname": "reference", "fieldtype": "Data", "width": 130},
		{"label": _("Problem"), "fieldname": "problem", "fieldtype": "Data", "width": 220},
		{"label": _("Root Cause"), "fieldname": "root_cause", "fieldtype": "Data", "width": 220},
		{"label": _("No."), "fieldname": "idx", "fieldtype": "Int", "width": 50},
		{"label": _("Action"), "fieldname": "action", "fieldtype": "Data", "width": 240},
		{"label": _("Responsible"), "fieldname": "responsible", "fieldtype": "Data", "width": 130},
		{"label": _("Complete By"), "fieldname": "complete_by", "fieldtype": "Date", "width": 95},
		{"label": _("Action Status"), "fieldname": "action_status", "fieldtype": "Data", "width": 95},
		{"label": _("Overdue"), "fieldname": "overdue", "fieldtype": "Check", "width": 70},
		{"label": _("Target Date"), "fieldname": "target", "fieldtype": "Date", "width": 95},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 85},
		{"label": _("Effective"), "fieldname": "effective", "fieldtype": "Data", "width": 80},
		{"label": _("Verified On"), "fieldname": "verified", "fieldtype": "Date", "width": 95},
	]


def data(filters):
	where = {**r.date_filter(filters, "date")}
	if filters.get("status"):
		where["status"] = filters.status
	actions = frappe.get_all("Quality Action", filters=where, order_by="date desc, name desc", limit_page_length=0, fields=[
		"name", "date", "custom_source", "custom_issue", "custom_non_conformance", "custom_related_reference",
		"custom_root_cause", "custom_target_date", "status", "custom_effectiveness_verified", "custom_verification_date"])
	if not actions:
		return []
	rows = frappe.get_all("Quality Action Resolution", filters={"parent": ["in", [a.name for a in actions]]},
	                      fields=["parent", "idx", "problem", "responsible", "completion_by", "status"],
	                      parent_doctype="Quality Action", order_by="idx asc", limit_page_length=0)
	by_parent = {}
	for row in rows:
		by_parent.setdefault(row.parent, []).append(row)
	who = r.names(row.responsible for row in rows)
	# The problem is the nonconformity or complaint the action answers.
	ncrs = {n.name: n for n in frappe.get_all("Non Conformance", fields=["name", "subject", "custom_findings"],
	        filters={"name": ["in", [a.custom_non_conformance for a in actions if a.custom_non_conformance] or [""]]})}
	issues = dict(frappe.get_all("Issue", fields=["name", "subject"], as_list=True,
	              filters={"name": ["in", [a.custom_issue for a in actions if a.custom_issue] or [""]]}))
	today = frappe.utils.getdate()
	out = []
	for a in actions:
		ncr = ncrs.get(a.custom_non_conformance)
		head = {
			"name": a.name, "date": a.date, "source": a.custom_source, "issue": a.custom_issue,
			"ncr": a.custom_non_conformance, "reference": a.custom_non_conformance or a.custom_issue or a.custom_related_reference,
			"problem": r.plain((ncr.custom_findings or ncr.subject) if ncr else issues.get(a.custom_issue)),
			"root_cause": r.plain(a.custom_root_cause), "status": a.status,
			"effective": a.custom_effectiveness_verified, "verified": a.custom_verification_date,
		}
		mine = [row for row in by_parent.get(a.name) or []
		        if not filters.get("responsible") or row.responsible == filters.responsible]
		if filters.get("per_car"):
			if filters.get("responsible") and not mine:
				continue
			dates = [row.completion_by for row in mine if row.completion_by]
			out.append({**head,
				"action": "; ".join(f"{row.idx}. {r.plain(row.problem)}" for row in mine) if len(mine) > 1
				          else r.plain(mine[0].problem) if mine else None,
				"responsible": ", ".join(dict.fromkeys(who.get(row.responsible) for row in mine if who.get(row.responsible))),
				"target": a.custom_target_date or (max(dates) if dates else None),
			})
			continue
		for row in mine or ([] if filters.get("responsible") else [frappe._dict()]):
			out.append({**head, "idx": row.get("idx"),
				"action": r.plain(row.get("problem")), "responsible": who.get(row.get("responsible")),
				"complete_by": row.get("completion_by"), "action_status": row.get("status"),
				"overdue": int(bool(row.get("completion_by") and row.get("status") != "Completed"
				                    and frappe.utils.getdate(row.completion_by) < today)),
				"target": a.custom_target_date,
			})
	return out
