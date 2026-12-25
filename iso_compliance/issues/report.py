# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""What the Issue Report print format shows (templates/includes/issue_report.html).

One Issue prints as the NCR, the RCA or the CAPA report, or as all three in one
Customer Complaint Report. The layout is the shared report kit
(templates/includes/report.html); this file gathers the record trail an auditor
asks for: who did each step and when, the linked records, and what was emailed
to the customer.
"""

import json

import frappe
from frappe import _
from frappe.utils import formatdate, get_fullname, getdate, strip_html

from iso_compliance.issues import routes

#: part -> (title, the controlled form it is)
FORMS = {
	"ncr": ("Nonconformance Report", "HCCPL/QMS/FRM-020"),
	"rca": ("Root Cause Analysis", "HCCPL/QMS/FRM-021"),
	"capa": ("Corrective Action Report", "HCCPL/QMS/FRM-021"),
	"all": ("Customer Complaint Report", "HCCPL/QMS/FRM-028"),
}
PARTS = ("ncr", "rca", "capa")
#: the steps whose record belongs to each part
STEPS_OF = {
	"ncr": ("log", "email", "inspection", "ncr", "ncr_approve", "reinspect", "resolve"),
	"rca": ("rca", "fix"),
	"capa": ("rca", "actions", "complete", "check"),
}


def _revision(form_no):
	"""Issue and revision of the controlled form, from the Controlled Document."""
	row = frappe.db.get_value("Controlled Document", form_no, ["issue_number", "revision_number"], as_dict=True)
	if not row:
		return "Issue 01 / Rev 00"
	return "Issue {0} / Rev {1}".format(str(row.issue_number or 1).zfill(2), str(row.revision_number or 0).zfill(2))


def _day(value):
	return formatdate(getdate(value), "d MMM yyyy") if value else ""


def _who(steps, *keys):
	"""(name, date) of whoever filed the last of `keys` that is filed."""
	done = [s for s in steps if s["key"] in keys and s.get("by") and s["status"] == "done"]
	return (get_fullname(done[-1]["by"]), _day(done[-1].get("on"))) if done else ("", "")


def issue_report(doc, parts=None):
	"""Jinja method. `parts`: "ncr", "rca", "capa", a comma list, or nothing for all."""
	if isinstance(doc, str):
		doc = frappe.get_doc("Issue", doc)
	parts = [p for p in str(parts or "").split(",") if p in PARTS] or list(PARTS)
	one = parts[0] if len(parts) == 1 else "all"
	title, form_no = FORMS[one]
	if one == "all" and not doc.get("custom_customer_complaint"):
		title = "Issue Report"
	steps = json.loads(doc.custom_steps) if doc.get("custom_steps") else []
	keys = {k for p in parts for k in STEPS_OF[p]}

	trail = []
	for s in steps:
		if s["key"] == "closed" or (one != "all" and s["key"] not in keys):
			continue
		spec = routes.STEPS[s["key"]]
		filed = s["status"] == "done"
		trail.append({
			"step": _(spec["label"]),
			"by": get_fullname(s["by"]) if s.get("by") else ", ".join(get_fullname(u) for u in s.get("owners") or []),
			"on": _day(s.get("on")) if filed else "",
			"due": _day(s.get("due")),
			"status": _("Done") if filed else _("In progress") if s["status"] == "current" else _("Not started"),
		})

	emails = [{"on": _day(c.creation), "by": get_fullname(c.owner), "to": c.recipients or "", "subject": c.subject or "",
	           "files": ", ".join(frappe.get_all("File", pluck="file_name", filters={
	               "attached_to_doctype": "Communication", "attached_to_name": c.name})) or _attached(c.content)}
	          for c in frappe.get_all("Communication", filters={
	              "reference_doctype": "Issue", "reference_name": doc.name, "communication_medium": "Email",
	              "sent_or_received": "Sent"}, fields=["name", "creation", "owner", "recipients", "subject", "content"],
	              order_by="creation asc")]

	ncr = frappe.db.get_value("Non Conformance", doc.get("custom_non_conformance"), ["status", "custom_closure_date"],
	                          as_dict=True) if doc.get("custom_non_conformance") else None
	ca = frappe.db.get_value("Quality Action", doc.get("custom_quality_action"), ["status", "custom_verification_date"],
	                         as_dict=True) if doc.get("custom_quality_action") else None
	records = [(_("Issue"), doc.name, doc.status)]
	if doc.get("custom_reported_name"):
		records.append((_(doc.custom_reported_doctype), doc.custom_reported_name, ""))
	if ncr:
		records.append((_("Non Conformance"), doc.custom_non_conformance,
		                " · ".join(x for x in (ncr.status, ncr.custom_closure_date and _("closed {0}").format(_day(ncr.custom_closure_date))) if x)))
	if ca:
		records.append((_("Quality Action"), doc.custom_quality_action,
		                " · ".join(x for x in (ca.status, ca.custom_verification_date and _("verified {0}").format(_day(ca.custom_verification_date))) if x)))

	company = doc.get("company") or frappe.defaults.get_global_default("company")
	return frappe._dict(
		parts=parts, one=one, title=_(title), form_no=form_no, revision=_revision(form_no), company=company,
		date=_day(doc.opening_date), reported_by=get_fullname(doc.owner),
		owner=get_fullname(doc.custom_issue_owner) if doc.get("custom_issue_owner") else "",
		ncr_by=_who(steps, "ncr"), approve_by=_who(steps, "ncr_approve"),
		md_decides=any(s["key"] == "ncr_approve" for s in steps), rca_by=_who(steps, "rca", "fix"), check_by=_who(steps, "check"),
		complete_by=_who(steps, "complete", "actions"), close_by=_who(steps, "close"),
		trail=trail, emails=emails, records=records,
		printed=_day(frappe.utils.nowdate()), printed_by=get_fullname(frappe.session.user),
	)


def _attached(content):
	"""The attachment names a recorded email lists under 'Attached'."""
	if not content or "<ul>" not in content:
		return ""
	body = content.split("<ul>")[-1].split("</ul>")[0]
	return ", ".join(x.strip() for x in strip_html(body.replace("</li>", "\n")).split("\n") if x.strip())
