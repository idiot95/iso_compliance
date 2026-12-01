# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""REG-008 Customer Complaint Register: one row per customer complaint, read
from the Issue that carries it (Report Issue). Nothing is typed twice."""

import frappe
from frappe import _

from iso_compliance.issues import registers as r


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return columns(), data(filters)


def columns():
	return [
		{"label": _("Complaint No."), "fieldname": "name", "fieldtype": "Link", "options": "Issue", "width": 140},
		{"label": _("Date"), "fieldname": "opening_date", "fieldtype": "Date", "width": 95},
		{"label": _("Customer"), "fieldname": "customer", "fieldtype": "Link", "options": "Customer", "width": 160},
		{"label": _("Reference"), "fieldname": "reference", "fieldtype": "Dynamic Link", "options": "reference_type", "width": 150},
		{"label": _("Type"), "fieldname": "issue_type", "fieldtype": "Data", "width": 170},
		{"label": _("Severity"), "fieldname": "severity", "fieldtype": "Data", "width": 80},
		{"label": _("Complaint"), "fieldname": "complaint", "fieldtype": "Data", "width": 240},
		{"label": _("Owner"), "fieldname": "owner_name", "fieldtype": "Data", "width": 130},
		{"label": _("Step"), "fieldname": "step", "fieldtype": "Data", "width": 110},
		{"label": _("Due"), "fieldname": "due", "fieldtype": "Date", "width": 95},
		{"label": _("Days Open"), "fieldname": "days_open", "fieldtype": "Int", "width": 80},
		{"label": _("Justified"), "fieldname": "justified", "fieldtype": "Data", "width": 75},
		{"label": _("Disposition"), "fieldname": "disposition", "fieldtype": "Data", "width": 130},
		{"label": _("NCR"), "fieldname": "ncr", "fieldtype": "Link", "options": "Non Conformance", "width": 120},
		{"label": _("Corrective Action"), "fieldname": "ca", "fieldtype": "Link", "options": "Quality Action", "width": 120},
		{"label": _("Customer Confirmed"), "fieldname": "confirmed", "fieldtype": "Date", "width": 110},
		{"label": _("Closed On"), "fieldname": "closed_on", "fieldtype": "Date", "width": 95},
	]


def data(filters):
	where = {"custom_customer_complaint": 1, "custom_steps": ["is", "set"], **r.date_filter(filters, "opening_date")}
	for key in ("customer", "issue_type"):
		if filters.get(key):
			where[key] = filters[key]
	if filters.get("state") == "Open":
		where["status"] = ["!=", "Closed"]
	elif filters.get("state") == "Closed":
		where["status"] = "Closed"
	issues = frappe.get_all("Issue", filters=where, fields=r.ISSUE_FIELDS, order_by="opening_date desc, name desc",
	                        limit_page_length=0)
	who = r.names(i.custom_issue_owner for i in issues)
	return [{
		"name": i.name, "opening_date": i.opening_date, "customer": i.customer, "reference_type": i.custom_reported_doctype,
		"reference": i.custom_reported_name, "issue_type": i.issue_type, "severity": i.custom_severity,
		"complaint": r.plain(i.description), "owner_name": who.get(i.custom_issue_owner),
		"step": i.custom_step, "due": i.custom_step_due, "days_open": r.days_open(i),
		"justified": i.custom_justified, "disposition": i.custom_disposition, "ncr": i.custom_non_conformance,
		"ca": i.custom_quality_action, "confirmed": i.custom_customer_confirmed_on, "closed_on": r.closed_on(i),
	} for i in issues]
