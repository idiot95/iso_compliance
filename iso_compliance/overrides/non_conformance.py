# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""SOP-013: the Managing Director approves every NCR and its disposition
(Abdeali, 23 Dec 2026). Disposition Approved By is the signature, so only the
Managing Director can put their own name there, and an NCR is not resolved
without it. NCRs approved before this rule keep the name they carry."""

import frappe
from frappe import _

MD = "Managing Director"


def is_md(user):
	return bool(frappe.db.exists("Employee", {"user_id": user, "designation": MD, "status": "Active"}))


def validate(doc, method=None):
	if frappe.flags.in_patch or frappe.flags.in_migrate or frappe.flags.in_import:
		return
	user = frappe.session.user
	if doc.custom_approved_by and doc.has_value_changed("custom_approved_by") and user != "Administrator":
		if doc.custom_approved_by != user or not is_md(user):
			frappe.throw(_("Only the Managing Director approves an NCR, in their own name (SOP-013)."),
				title=_("Approval Not Allowed"))
	if doc.status == "Resolved" and doc.has_value_changed("status") and not doc.custom_approved_by:
		frappe.throw(_("The Managing Director has not approved this NCR and its disposition yet (SOP-013)."),
			title=_("Approval Missing"))
