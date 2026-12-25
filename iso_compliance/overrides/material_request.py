# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""SOP-005's requisition approval (Abdeali, 25 Dec 2026).

Anyone may raise a Material Request. Submitting it is approving it, and only a
Head of Department (designation "HOD ..."), the Buyer or the Managing Director
may do that. One exception approves itself: a purchase request whose every line
is a critical raw material (the same item groups SOP-005 evaluates suppliers
for) and whose estimated value is under AUTO_APPROVE_BELOW is submitted by the
system once saved, with a comment saying why.
"""

import frappe
from frappe import _
from frappe.utils import flt

from iso_compliance.iso_compliance.doctype.supplier_evaluation.supplier_evaluation import RAW_MATERIAL_GROUPS

AUTO_APPROVE_BELOW = 300_000  # INR, estimated value of the request
APPROVERS = ("Buyer", "Managing Director")


def can_approve(user: str) -> bool:
	if user == "Administrator":
		return True
	designation = frappe.db.get_value("Employee", {"user_id": user, "status": "Active"}, "designation") or ""
	return designation in APPROVERS or designation.startswith("HOD ")


def auto_approvable(doc) -> bool:
	"""Purchase request, every line a critical raw material with a rate, total under the limit."""
	items = doc.get("items") or []
	if doc.material_request_type != "Purchase" or not items:
		return False
	if any(row.item_group not in RAW_MATERIAL_GROUPS or not flt(row.amount) for row in items):
		return False
	return sum(flt(row.amount) for row in items) < AUTO_APPROVE_BELOW


def before_submit(doc, method=None):
	if doc.flags.auto_approved or can_approve(frappe.session.user):
		return
	frappe.throw(
		_("A Head of Department or the Buyer approves a Material Request by submitting it (SOP-005). "
		  "Save it and ask them to submit it."),
		title=_("Approval Needed"),
	)


def on_update(doc, method=None):
	"""A saved draft that qualifies is approved after the save commits."""
	if doc.docstatus == 0 and auto_approvable(doc):
		frappe.enqueue(auto_approve, name=doc.name, enqueue_after_commit=True, queue="short")


def auto_approve(name: str):
	doc = frappe.get_doc("Material Request", name)
	if doc.docstatus != 0 or not auto_approvable(doc):
		return
	doc.flags.auto_approved = True
	doc.flags.ignore_permissions = True
	doc.submit()
	doc.add_comment("Comment", _("Approved automatically: critical raw material under ₹{0} (SOP-005).").format(
		frappe.format_value(AUTO_APPROVE_BELOW, {"fieldtype": "Int"})))
