# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Every open Issue raised through Report Issue: which step it is at, who has it
and how late it is. Overdue first."""

import frappe
from frappe import _
from frappe.utils import date_diff, nowdate

from iso_compliance.issues import registers as r


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return columns(), data(filters)


def columns():
	return [
		{"label": _("Issue"), "fieldname": "name", "fieldtype": "Link", "options": "Issue", "width": 130},
		{"label": _("Reported"), "fieldname": "opening_date", "fieldtype": "Date", "width": 95},
		{"label": _("Type"), "fieldname": "issue_type", "fieldtype": "Data", "width": 170},
		{"label": _("Customer or Area"), "fieldname": "who", "fieldtype": "Data", "width": 160},
		{"label": _("Severity"), "fieldname": "severity", "fieldtype": "Data", "width": 80},
		{"label": _("Step"), "fieldname": "step", "fieldtype": "Data", "width": 120},
		{"label": _("With"), "fieldname": "with_name", "fieldtype": "Data", "width": 140},
		{"label": _("Due"), "fieldname": "due", "fieldtype": "Date", "width": 95},
		{"label": _("Days Overdue"), "fieldname": "late", "fieldtype": "Int", "width": 95},
		{"label": _("Issue Owner"), "fieldname": "owner_name", "fieldtype": "Data", "width": 130},
	]


def data(filters):
	where = {"custom_steps": ["is", "set"], "status": ["!=", "Closed"]}
	if filters.get("complaints") == "Customer complaints":
		where["custom_customer_complaint"] = 1
	elif filters.get("complaints") == "Internal":
		where["custom_customer_complaint"] = 0
	if filters.get("person"):
		where["custom_step_owner"] = filters.person
	issues = frappe.get_all("Issue", filters=where, fields=r.ISSUE_FIELDS, limit_page_length=0)
	who = r.names([i.custom_step_owner for i in issues] + [i.custom_issue_owner for i in issues])
	out = [{
		"name": i.name, "opening_date": i.opening_date, "issue_type": i.issue_type,
		"who": i.customer_name or i.customer or i.custom_area, "severity": i.custom_severity, "step": i.custom_step,
		"with_name": who.get(i.custom_step_owner), "due": i.custom_step_due,
		"late": max(date_diff(nowdate(), i.custom_step_due), 0) if i.custom_step_due else 0,
		"owner_name": who.get(i.custom_issue_owner),
	} for i in issues]
	out.sort(key=lambda x: (-x["late"], str(x["due"] or "9999")))
	return out
