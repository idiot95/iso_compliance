# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Clause 8.3 Design and development is out of the QMS (3 Dec 2026): HCCPL
makes to customer drawings and does not design products.

- SOP-009, its forms FRM-011..017 and register REG-017 go. Never approved
  ones are deleted; an approved one is made Obsolete so its history stays.
- QM-001 gets the scope and the 8.3 justification, if it has no text yet.
- REG-026 becomes the Customer Drawing Register under clause 7.5.
- SOP-001 (customer drawings) and SOP-004 (drawing approval) take the new text.
- The risk and the issue that asked for the 8.3 decision record it."""

import frappe

from iso_compliance.seed.controlled_documents import load_seed, reseed_sop_text

GONE = [f"HCCPL/QMS/{n}" for n in (
	"SOP-009", "FRM-011", "FRM-012", "FRM-013", "FRM-014", "FRM-015", "FRM-016", "FRM-017", "REG-017",
)]
DECISION = (
	"Decided 3 Dec 2026: clause 8.3 is not applicable. We make to customer drawings; when only a sample "
	"is sent, Engineering draws it and the customer approves the drawing before production (SOP-004). "
	"Justification in QM-001."
)


def execute():
	if not frappe.db.exists("DocType", "Controlled Document"):
		return
	for name in GONE:
		_retire(name)

	seed = {d["name"]: d for d in load_seed()}
	qm = "HCCPL/QMS/QM-001"
	if frappe.db.exists("Controlled Document", qm) and not frappe.db.get_value("Controlled Document", qm, "body_content"):
		frappe.db.set_value("Controlled Document", qm, "body_content", seed[qm]["body_content"])

	reg = "HCCPL/QMS/REG-026"
	if frappe.db.exists("Controlled Document", reg):
		frappe.db.set_value("Controlled Document", reg, {
			"title": seed[reg]["title"], "clause_reference": seed[reg]["clause_reference"],
		})

	reseed_sop_text(
		names=["HCCPL/QMS/SOP-001", "HCCPL/QMS/SOP-004"],
		note="Clause 8.3 not applicable: customer drawings controlled (SOP-001) and approved by the customer (SOP-004).",
		commit=False,
	)

	for name in frappe.get_all("Risk and Opportunity", {"title": "Customer-driven design without defined control"}, pluck="name"):
		frappe.db.set_value("Risk and Opportunity", name, "action_required", f"<p>{DECISION}</p>")
	for name in frappe.get_all("Internal External Issue", {"issue_title": "Design and development capability"}, pluck="name"):
		frappe.db.set_value("Internal External Issue", name, "action_taken", DECISION)


def _retire(name):
	if not frappe.db.exists("Controlled Document", name):
		return
	state, approved = frappe.db.get_value("Controlled Document", name, ["workflow_state", "approved_by"])
	if approved or state in ("Active", "Approved"):
		frappe.db.set_value("Controlled Document", name, "workflow_state", "Obsolete")
		return
	# Rows in other documents that point at it (records generated, references).
	for child, field in (("Document Link Item", "document"), ("Document Reference", "linked_document")):
		frappe.db.delete(child, {field: name})
	frappe.delete_doc("Controlled Document", name, force=True, ignore_permissions=True)
