# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""SOP-013: an NCR itself needs no approval. The Managing Director decides the
disposition, and only where it matters (Abdeali, 25 Dec 2026): scrap, a
concession, or a Critical issue. The Engineer decides the rest. Disposition
Approved By is the Managing Director's signature, so only they can put their own
name there, and such an NCR is not resolved without it. NCRs approved before
this rule keep the name they carry."""

import frappe
from frappe import _

from iso_compliance.issues.routes import md_decides

MD = "Managing Director"


def is_md(user):
	return bool(frappe.db.exists("Employee", {"user_id": user, "designation": MD, "status": "Active"}))


def needs_md(doc):
	severity = frappe.db.get_value("Issue", doc.custom_issue, "custom_severity") if doc.get("custom_issue") else None
	return md_decides(doc.get("custom_disposition"), severity)


def onload(doc, method=None):
	"""The form shows Approve Disposition only where the Managing Director decides."""
	doc.set_onload("md_decides", needs_md(doc))


def validate(doc, method=None):
	if frappe.flags.in_patch or frappe.flags.in_migrate or frappe.flags.in_import:
		return
	user = frappe.session.user
	if doc.custom_approved_by and doc.has_value_changed("custom_approved_by") and user != "Administrator":
		if doc.custom_approved_by != user or not is_md(user):
			frappe.throw(_("Only the Managing Director approves a disposition here, in their own name (SOP-013)."),
				title=_("Approval Not Allowed"))
	before = doc.get_doc_before_save()
	if before and before.custom_approved_by and doc.custom_approved_by == before.custom_approved_by \
			and doc.has_value_changed("custom_disposition") and not is_md(user):
		doc.custom_approved_by = None  # the approval was for the old disposition
	if doc.status == "Resolved" and doc.has_value_changed("status") and needs_md(doc) and not doc.custom_approved_by:
		frappe.throw(_("The Managing Director has not approved this disposition yet (SOP-013)."),
			title=_("Approval Missing"))
