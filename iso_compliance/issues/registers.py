# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""What the Issue registers and worklists share (iso_compliance/report/*):
read straight from the Issue, the Non Conformance and the Quality Action, so
nobody keeps a register by hand."""

import json

import frappe
from frappe.utils import date_diff, getdate, nowdate, strip_html


def steps(issue):
	return json.loads(issue.custom_steps) if issue.get("custom_steps") else []


def closed_on(issue):
	"""The day the Issue reached Closed, or None."""
	done = [s for s in steps(issue) if s["key"] == "closed" and s["status"] == "done" and s.get("on")]
	return getdate(done[-1]["on"]) if done else None


def days_open(issue):
	start = getdate(issue.opening_date or issue.creation)
	return date_diff(closed_on(issue) or nowdate(), start)


def plain(html, length=140):
	text = " ".join(strip_html(html or "").split())
	return text if len(text) <= length else text[: length - 1] + "…"


def names(users):
	"""{user: full name} for every user in `users`, in one query."""
	users = {u for u in users if u}
	if not users:
		return {}
	return dict(frappe.get_all("User", filters={"name": ["in", list(users)]}, fields=["name", "full_name"], as_list=True))


def date_filter(filters, field):
	if filters.get("from_date") and filters.get("to_date"):
		return {field: ["between", [filters.from_date, filters.to_date]]}
	if filters.get("from_date"):
		return {field: [">=", filters.from_date]}
	if filters.get("to_date"):
		return {field: ["<=", filters.to_date]}
	return {}


ISSUE_FIELDS = ["name", "opening_date", "creation", "subject", "description", "issue_type", "custom_area", "customer",
                "customer_name", "custom_reported_doctype", "custom_reported_name", "custom_severity", "custom_issue_owner",
                "custom_step", "custom_step_owner", "custom_step_due", "custom_justified", "custom_disposition",
                "custom_non_conformance", "custom_quality_action", "custom_customer_confirmed_on", "custom_steps",
                "custom_customer_complaint", "status"]
