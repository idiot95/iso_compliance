# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Document review of 19 Dec 2026, decisions of 23 Dec 2026 (Abdeali).

- Authority: every document is prepared and reviewed by Abdeali and approved by
  Hatim Mogul (Managing Director). Active documents get those stamps now, dated
  when this patch runs; Draft forms stay Draft until they are used.
- The Engineer is the Quality Manager; there is no separate Management
  Representative. The SOPs are reseeded with that role.
- No step says "Not yet in ERPNext": each names the record ERPNext holds.
- Forms the HCC print formats already carry get their controlled documents:
  FRM-043 Goods Receipt Note, FRM-044 Order Acknowledgement, FRM-045 Purchase
  Order, FRM-046 Quotation, FRM-047 Packing List.
- Duplicates go: FRM-018 (Packing Slip, replaced by FRM-047), FRM-022 (same
  Internal Audit record as FRM-023), FRM-040 (2.1 is printed as FRM-030 since
  25 Oct 2026), REG-012 (the training records are REG-023 and REG-027), and the
  empty WI-003, WI-010 and WI-015 (their steps are in SOP-006/008, SOP-013 and
  SOP-018).
- REG-014 lists every current form and register under its current number.
- Each unwritten WI names its parent procedure, so it prints in that SOP's pack."""

import json

import frappe
from frappe.utils import now_datetime

from iso_compliance.patches.retire_design_development import _retire
from iso_compliance.seed.controlled_documents import (
	SEED_BATCH,
	_create_document,
	load_seed,
	reseed_sop_text,
)

PREPARER = "abdeali@hatimcarbon.com"
APPROVER = "hatim@hatimcarbon.com"

NEW_FORMS = [f"HCCPL/QMS/FRM-0{n}" for n in (43, 44, 45, 46, 47)]
RETIRED = [f"HCCPL/QMS/{n}" for n in ("FRM-018", "FRM-022", "FRM-040", "REG-012", "WI-003", "WI-010", "WI-015")]

#: One line per SOP for its Change History: what changed in this revision.
SOP_NOTES = {
	"SOP-001": "Approval by the Managing Director; REG-026 named Customer Drawing Register; Quality Manager is the Engineer.",
	"SOP-002": "Quality Manager is the Engineer.",
	"SOP-003": "Training records are REG-023 and REG-027 (REG-012 withdrawn).",
	"SOP-004": "Order Acknowledgement FRM-044 and Quotation FRM-046 registered and linked; Quality Manager is the Engineer.",
	"SOP-005": "Purchase Order FRM-045 registered; supplier rating scale and decision bands written in; Quality Manager is the Engineer.",
	"SOP-006": "Goods Receipt Note FRM-043 registered and linked.",
	"SOP-007": "Change of process, material or specification recorded as a Document Change Request.",
	"SOP-010": "Packing List FRM-047 (Shipment) replaces FRM-018; Dispatch Checklist FRM-019 on the Delivery Note.",
	"SOP-011": "Quality Manager is the Engineer.",
	"SOP-012": "References to SOP-008, SOP-010, SOP-013 and SOP-017 linked; Quality Manager is the Engineer.",
	"SOP-013": "Quality Manager is the Engineer.",
	"SOP-014": "Quality Manager is the Engineer.",
	"SOP-015": "Internal audits recorded in Internal Audit (REG-010, FRM-023); FRM-022 withdrawn.",
	"SOP-016": "Quality Manager is the Engineer.",
	"SOP-017": "Quality Manager is the Engineer.",
	"SOP-018": "Machines, PM, PM log and repairs recorded in Asset, Asset Maintenance, FRM-027 and FRM-026; Engineer maintains.",
}


def execute():
	if not frappe.db.exists("DocType", "Controlled Document"):
		return
	seed = load_seed()
	by_name = {d["name"]: d for d in seed}
	resolve = {d["legacy_document_number"]: d["name"] for d in seed}

	frappe.flags.in_import = True
	try:
		for name in NEW_FORMS:
			if not frappe.db.exists("Controlled Document", name):
				_create_document(by_name[name], resolve, SEED_BATCH)
				# The seed's baseline note says no source exists; these forms were already printed.
				for row in frappe.get_all("Document Revision", {"parent": name, "parenttype": "Controlled Document"}, pluck="name"):
					frappe.db.set_value("Document Revision", row, "description_of_change", "Registered 23 Dec 2026: the "
						"form was already printed by its HCC print format but had no controlled document.", update_modified=False)
	finally:
		frappe.flags.in_import = False
	# In use (printed every day), so Active; a site may already hold some of them as Draft.
	for name in NEW_FORMS:
		if frappe.db.get_value("Controlled Document", name, "workflow_state") == "Draft":
			frappe.db.set_value("Controlled Document", name, "workflow_state", "Active", update_modified=False)

	for name in RETIRED:
		_retire(name)

	for name in frappe.get_all("Controlled Document", pluck="name"):
		frappe.db.set_value("Controlled Document", name, "approval_authority", "Managing Director", update_modified=False)

	for short, note in SOP_NOTES.items():
		reseed_sop_text(names=[f"HCCPL/QMS/{short}"], note=note, commit=False)

	_link_parent_procedures(seed)
	_rewrite_retention_register(by_name["HCCPL/QMS/REG-014"])
	_stamp_authority(rows_of=NEW_FORMS + [f"HCCPL/QMS/{s}" for s in SOP_NOTES] + ["HCCPL/QMS/REG-014"])


def _link_parent_procedures(seed):
	"""A work instruction names its parent procedure in References, so it prints in that
	procedure's pack. The seed gives the parent of the WIs that are not yet written."""
	for entry in seed:
		parent = entry.get("parent_procedure")
		if not parent or not frappe.db.exists("Controlled Document", entry["name"]):
			continue
		parent = f"HCCPL/QMS/{parent}"
		doc = frappe.get_doc("Controlled Document", entry["name"])
		if any(r.linked_document == parent for r in doc.references):
			continue
		title = frappe.db.get_value("Controlled Document", parent, "title")
		doc.append("references", {"reference": f"{parent.split('/')[-1]} \u2013 {title}", "linked_document": parent})
		doc.flags.ignore_permissions = True
		doc.save()


def _rewrite_retention_register(entry):
	name = "HCCPL/QMS/REG-014"
	if not frappe.db.exists("Controlled Document", name):
		return
	doc = frappe.get_doc("Controlled Document", name)
	if doc.revision_number == entry["revision_number"]:
		return  # already done
	doc.static_table = json.dumps(entry["static_table"])
	doc.revision_number = entry["revision_number"]
	doc.revision_date = entry["revision_date"]
	doc.append("revisions", {
		"issue_number": doc.issue_number, "issue_date": doc.issue_date,
		"revision_number": doc.revision_number, "revision_date": doc.revision_date,
		"clause_section_affected": "All",
		"description_of_change": "Every current form and register under its current number; owners by job title; "
		"storage in ERPNext. The old rows cited a numbering no longer in use (FRM-040 to FRM-073).",
	})
	doc.flags.ignore_permissions = True
	frappe.flags.in_import = True
	try:
		doc.save()
	finally:
		frappe.flags.in_import = False


def _stamp_authority(rows_of):
	"""Prepared and reviewed by Abdeali, approved by Hatim Mogul, on every Active or Approved
	document that has no stamps yet. The Change History row is stamped only where this patch
	wrote it (`rows_of`): older rows say their authority was not recorded, and stay so."""
	if not (frappe.db.exists("User", PREPARER) and frappe.db.exists("User", APPROVER)):
		return
	names = {u: frappe.db.get_value("User", u, "full_name") for u in (PREPARER, APPROVER)}
	now = now_datetime()
	stamps = {
		"prepared_by": PREPARER, "prepared_by_name": names[PREPARER], "prepared_on": now,
		"reviewed_by": PREPARER, "reviewed_by_name": names[PREPARER], "reviewed_on": now,
		"approved_by": APPROVER, "approved_by_name": names[APPROVER], "approved_on": now,
	}
	for name in frappe.get_all("Controlled Document",
		{"workflow_state": ("in", ("Active", "Approved")), "approved_by": ("is", "not set")}, pluck="name"):
		frappe.db.set_value("Controlled Document", name, stamps, update_modified=False)
		if name not in rows_of:
			continue
		row = frappe.get_all("Document Revision", {"parent": name, "parenttype": "Controlled Document",
			"approved_by": ("is", "not set")}, pluck="name", order_by="idx desc", limit=1)
		if row:
			frappe.db.set_value("Document Revision", row[0], stamps, update_modified=False)
