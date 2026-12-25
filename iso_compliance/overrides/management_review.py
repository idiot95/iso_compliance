# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Management Review Meeting (SOP-016, ISO 9001 cl. 9.3): ERPNext's Quality Meeting, shown
under its own name. Held once a year (Abdeali, 25 Dec 2026).

A new meeting starts with the required inputs as its agenda, filled from ERPNext where
ERPNext holds the figure. Closing it turns every decision into a Quality Action."""

import frappe
from frappe import _
from frappe.utils import add_days, add_years, flt, getdate, nowdate

from iso_compliance.utils import close_tasks, give_task, holders

QM = "HOD Quality Systems"
DOCTYPE = "Quality Meeting"
TO_DISCUSS = "To discuss at the meeting."


def _by(doctype, field, filters=None):
	"""'3 Open, 12 Closed' for a doctype's status field."""
	counts = {}
	for value in frappe.get_all(doctype, filters=filters or {}, pluck=field):
		counts[value or _("Not set")] = counts.get(value or _("Not set"), 0) + 1
	return ", ".join(f"{n} {_(k)}" for k, n in sorted(counts.items())) or _("none")


def _feedback(since):
	names = frappe.get_all("Quality Feedback", filters={"document_type": "Customer", "creation": [">=", since]}, pluck="name")
	ratings = [flt(r) for r in frappe.get_all("Quality Feedback Parameter", filters={"parenttype": "Quality Feedback",
		"parent": ["in", names or [""]]}, pluck="rating") if r]
	if not ratings:
		return _("{0} answers").format(len(names))
	return _("{0} answers, average {1} of 5").format(len(names), round(sum(ratings) / len(ratings), 1))


def inputs(this=None):
	"""[(input, what ERPNext shows)], in the order of clause 9.3.2, for the last 12 months."""
	since = add_years(nowdate(), -1)
	recent = {"creation": [">=", since]}
	last = frappe.get_all(DOCTYPE, filters={"name": ["!=", this or ""]}, pluck="name", order_by="creation desc", limit=1)
	decided = frappe.get_all("Quality Meeting Minutes", filters={"parent": last[0] if last else "", "parenttype": DOCTYPE,
		"document_type": "Quality Action", "document_name": ["is", "set"]}, pluck="document_name")
	return [
		(_("Actions from the last review"), _by("Quality Action", "status", {"name": ["in", decided or [""]]})),
		(_("Changes in internal and external issues"), _by("Internal External Issue", "status")),
		(_("Customer feedback"), _feedback(since)),
		(_("Customer complaints"), _by("Issue", "status", {**recent, "custom_customer_complaint": 1})),
		(_("Quality objectives"), _("{0} goals set").format(frappe.db.count("Quality Goal"))),
		(_("Process performance and product conformity"), _("Final and incoming inspections: {0}").format(
			_by("Quality Inspection", "status", {**recent, "docstatus": 1}))),
		(_("Nonconformities"), _by("Non Conformance", "status", recent)),
		(_("Corrective actions"), _by("Quality Action", "status", recent)),
		(_("Audit results"), _("Audits: {0}. Findings: {1}").format(_by("Internal Audit", "audit_status", recent),
			_by("Audit Finding", "finding_status", {**recent, "parenttype": "Internal Audit"}))),
		(_("Supplier performance"), _by("Supplier", "custom_approval_status", {"custom_evaluation_required": 1, "disabled": 0})),
		(_("How well the actions on risks and opportunities worked"), _by("Risk and Opportunity", "status")),
		(_("Resources"), _(TO_DISCUSS)),
		(_("Opportunities for improvement"), _(TO_DISCUSS)),
	]


def _set_agenda(doc):
	doc.set("agenda", [])
	for title, figure in inputs(doc.name):
		doc.append("agenda", {"agenda": f"<p><b>{title}</b><br>{figure}</p>"})


def before_insert(doc, method=None):
	if not [r for r in doc.get("agenda") or [] if r.agenda]:
		_set_agenda(doc)


@frappe.whitelist()
def refresh_agenda(name):
	"""Today's figures, for a meeting drafted weeks ago."""
	doc = frappe.get_doc(DOCTYPE, name)
	doc.check_permission("write")
	if doc.status != "Open":
		frappe.throw(_("This meeting is closed."))
	_set_agenda(doc)
	doc.save()


def _undecided(doc):
	return [r for r in doc.get("minutes") or [] if r.document_type == "Quality Action" and not r.document_name]


def validate(doc, method=None):
	if doc.status != "Closed" or not doc.has_value_changed("status") or frappe.flags.in_patch or frappe.flags.in_migrate:
		return
	for row in _undecided(doc):
		if not (row.minute and row.get("custom_responsible") and row.get("custom_due_date")):
			frappe.throw(_("Decision {0}: fill Minute, Responsible and Due Date before closing the meeting.").format(row.idx))


def on_update(doc, method=None):
	if doc.status != "Closed":
		return
	for row in _undecided(doc):
		if not row.get("custom_responsible"):
			continue  # a meeting closed before decisions had an owner
		action = frappe.get_doc({
			"doctype": "Quality Action", "corrective_preventive": "Preventive", "custom_source": "Management Review",
			"custom_related_reference": doc.name, "custom_target_date": row.custom_due_date,
			"resolutions": [{"problem": frappe.utils.strip_html(row.minute), "responsible": row.custom_responsible,
				"completion_by": row.custom_due_date, "status": "Open"}],
		})
		action.flags.ignore_permissions = True
		action.insert()
		row.db_set("document_name", action.name)
		give_task(row.custom_responsible, "Quality Action", action.name,
			_("Management review decision: {0}").format(frappe.utils.strip_html(row.minute)[:100]), row.custom_due_date)
	close_tasks(DOCTYPE, doc.name)


def create_due_review():
	"""Daily: a month before the yearly review falls due, the meeting is drafted and the
	HOD Quality Systems gets the task."""
	if frappe.db.exists(DOCTYPE, {"status": "Open"}):
		return
	last = frappe.get_all(DOCTYPE, fields=["custom_meeting_date", "creation"], order_by="creation desc", limit=1)
	due = add_years(getdate(last[0].custom_meeting_date or last[0].creation), 1) if last else getdate(nowdate())
	if getdate(add_days(nowdate(), 30)) < getdate(due):
		return
	doc = frappe.get_doc({"doctype": DOCTYPE, "status": "Open", "custom_meeting_date": max(getdate(due), getdate(nowdate()))})
	doc.flags.ignore_permissions = True
	doc.insert()
	for user in holders(QM)[:1]:
		give_task(user, DOCTYPE, doc.name, _("Hold the yearly Management Review Meeting"), doc.custom_meeting_date)
