# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Customer complaints month by month, for the management review (ISO 9001
9.3.2 c): how many, how serious, how many were justified, how fast they were
closed, and the commonest type."""

from collections import Counter

import frappe
from frappe import _
from frappe.utils import add_months, getdate, nowdate

from iso_compliance.issues import registers as r


def execute(filters=None):
	filters = frappe._dict(filters or {})
	rows = data(filters)
	chart = {
		"data": {"labels": [x["month"] for x in rows], "datasets": [
			{"name": _("Complaints"), "values": [x["total"] for x in rows]},
			{"name": _("Justified"), "values": [x["justified"] for x in rows]}]},
		"type": "bar", "colors": ["#7c8b9a", "#d9822b"],
	}
	return columns(), rows, None, chart


def columns():
	return [
		{"label": _("Month"), "fieldname": "month", "fieldtype": "Data", "width": 100},
		{"label": _("Complaints"), "fieldname": "total", "fieldtype": "Int", "width": 100},
		{"label": _("Justified"), "fieldname": "justified", "fieldtype": "Int", "width": 90},
		{"label": _("Critical"), "fieldname": "critical", "fieldtype": "Int", "width": 80},
		{"label": _("Major"), "fieldname": "major", "fieldtype": "Int", "width": 80},
		{"label": _("Minor"), "fieldname": "minor", "fieldtype": "Int", "width": 80},
		{"label": _("Closed"), "fieldname": "closed", "fieldtype": "Int", "width": 80},
		{"label": _("Avg Days to Close"), "fieldname": "avg_days", "fieldtype": "Float", "precision": 1, "width": 130},
		{"label": _("Commonest Type"), "fieldname": "top_type", "fieldtype": "Data", "width": 200},
	]


def data(filters):
	start = getdate(filters.get("from_date") or add_months(nowdate(), -11)).replace(day=1)
	end = getdate(filters.get("to_date") or nowdate())
	issues = frappe.get_all("Issue", fields=r.ISSUE_FIELDS, limit_page_length=0, filters={
		"custom_customer_complaint": 1, "custom_steps": ["is", "set"], "opening_date": ["between", [start, end]]})
	months, month = [], start
	while month <= end:
		months.append(month)
		month = getdate(add_months(month, 1))
	out = []
	for m in months:
		rows = [i for i in issues if getdate(i.opening_date).replace(day=1) == m]
		closed = [i for i in rows if r.closed_on(i)]
		types = Counter(i.issue_type for i in rows).most_common(1)
		out.append({
			"month": m.strftime("%b %Y"), "total": len(rows),
			"justified": sum(1 for i in rows if i.custom_justified == "Yes"),
			"critical": sum(1 for i in rows if i.custom_severity == "Critical"),
			"major": sum(1 for i in rows if i.custom_severity == "Major"),
			"minor": sum(1 for i in rows if i.custom_severity == "Minor"),
			"closed": len(closed),
			"avg_days": round(sum(r.days_open(i) for i in closed) / len(closed), 1) if closed else None,
			"top_type": "{0} ({1})".format(*types[0]) if types else "",
		})
	return out
