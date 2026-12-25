# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""SOP-005's supplier-approval lock, run when a Purchase Order is submitted.

Only an Approved supplier can be ordered from. An urgent order to anyone
else needs an override: the order is ticked, a reason is written, and the
Managing Director submits it (SOP-005, Abdeali 23 Dec 2026) -- the name is stamped on
the order and the reason goes on its timeline, so every exception is
evidence rather than a quiet workaround. A Suspended supplier is never
overridden: suspension is a deliberate decision, reversed only by a new
evaluation (FRM-005). A supplier not ticked "Evaluate this supplier" is
outside SOP-005's control (ISO 9001 8.4: control matched to risk) and is
not locked, unless it is Suspended, or Not Approved by a submitted
evaluation: unticking does not undo a decision. An Approved supplier whose
re-approval is past is only warned about. A Purchase Receipt or Invoice with
no Purchase Order gets the same check (Abdeali, 05-12-2026). A Purchase
Order with a raw-material line ticks its supplier for evaluation.
"""

import frappe
from frappe import _
from frappe.utils import formatdate, getdate, today

from iso_compliance.iso_compliance.doctype.supplier_evaluation.supplier_evaluation import RAW_MATERIAL_GROUPS

#: Who may submit an order to a supplier that is not Approved: the Managing
#: Director, by Employee designation (as for NCR approval).
from iso_compliance.overrides.non_conformance import is_md


def tick_raw_material_supplier(doc, method=None):
	"""Purchase Order validate, and Purchase Receipt / Invoice validate when no line has a Purchase
	Order: a line from a raw-material group puts its supplier under SOP-005 (ticked, Critical if no
	category yet). db.set_value, so no Supplier validation runs."""
	if doc.doctype != "Purchase Order" and any(row.get("purchase_order") for row in doc.get("items") or []):
		return
	if not any(row.get("item_group") in RAW_MATERIAL_GROUPS for row in doc.get("items") or []):
		return
	required, category = frappe.db.get_value(
		"Supplier", doc.supplier, ["custom_evaluation_required", "custom_category"]
	) or (None, None)
	updates = {} if required else {"custom_evaluation_required": 1}
	if not category:
		updates["custom_category"] = "Critical"
	if not updates:
		return
	frappe.db.set_value("Supplier", doc.supplier, updates)
	if not required:
		frappe.msgprint(
			_("{0} supplies raw material and is now evaluated under SOP-005.").format(
				frappe.bold(doc.supplier_name or doc.supplier)
			),
			indicator="orange",
		)


def check_supplier_without_order(doc, method=None):
	"""Purchase Receipt and Purchase Invoice before_submit: with no Purchase Order on any line,
	the same check as the order's, with the same override. A return (goods back, debit note) is not
	buying, so it can go back to any supplier."""
	if doc.get("is_return") or any(row.get("purchase_order") for row in doc.get("items") or []):
		return
	check_supplier_approval(doc, method)


def check_supplier_approval(doc, method=None):
	status, required, due = frappe.db.get_value(
		"Supplier", doc.supplier, ["custom_approval_status", "custom_evaluation_required", "custom_reapproval_due"]
	) or (None, None, None)
	if not required and not (
		status == "Suspended"
		or (status == "Not Approved" and frappe.db.exists("Supplier Evaluation", {"supplier": doc.supplier, "docstatus": 1}))
	):
		return
	supplier = frappe.bold(doc.supplier_name or doc.supplier)
	# What the messages call the document: "order" on a Purchase Order, else its own name.
	noun = _("order") if doc.doctype == "Purchase Order" else _(doc.doctype)
	if status == "Approved":
		if due and getdate(due) < getdate(today()):
			frappe.msgprint(
				_(
					"Supplier {0}'s re-approval was due on {1} (REG-007). The {2} can go ahead; "
					"plan their re-evaluation (FRM-005)."
				).format(supplier, formatdate(due), noun),
				title=_("Re-approval Due"),
				indicator="orange",
			)
		return

	if status == "Suspended":
		frappe.throw(
			_(
				"Supplier {0} is <b>Suspended</b> on the Approved Suppliers Register "
				"(REG-007). No {1} can be {2}, override or not, until a new "
				"evaluation (FRM-005) restores approval."
			).format(supplier, noun, _("placed") if doc.doctype == "Purchase Order" else _("submitted")),
			title=_("Supplier Suspended"),
		)

	label = _(status) if status else _("not yet evaluated")
	if not doc.get("custom_supplier_override"):
		frappe.throw(
			_(
				"Supplier {0} is <b>{1}</b>, not Approved, on the Approved Suppliers "
				"Register (REG-007). Record a Supplier Evaluation (FRM-005) to approve them. "
				"For an urgent {2}, tick <b>Override supplier approval</b>, write the "
				"reason, and have the Managing Director submit it."
			).format(supplier, label, noun),
			title=_("Supplier Not Approved"),
		)

	if frappe.session.user != "Administrator" and not is_md(frappe.session.user):
		frappe.throw(
			_("Only the Managing Director can submit {0} with the supplier approval overridden.").format(
				_("an order") if doc.doctype == "Purchase Order" else _("a {0}").format(noun)
			),
			title=_("Override Not Permitted"),
		)
	reason = (doc.get("custom_supplier_override_reason") or "").strip()
	if not reason:
		frappe.throw(_("Write the reason for the override."), title=_("Override Reason Missing"))

	doc.custom_supplier_override_by = frappe.session.user
	doc.add_comment(
		"Comment",
		_("Supplier approval overridden ({0} supplier): {1}").format(label, reason),
	)
