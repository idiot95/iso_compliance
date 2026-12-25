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
- Duplicates are withdrawn, not deleted: each becomes Obsolete with Superseded
  By set, its successor's Supersedes points back, both Change Histories say so,
  and every row that cited the old number now cites the successor (SUCCESSOR).
- REG-014 lists every current form and register under its current number.
- Each unwritten WI names its parent procedure, so it prints in that SOP's pack.
- The SOPs are decluttered to the SOP writing rules, and the set goes from 17 to 15:
  SOP-007 merges into SOP-008 (Production Planning & Process Control), SOP-011 into
  SOP-006 (Receipt, Identification & Traceability), whose inspection steps move to SOP-012."""

import json

import frappe
from frappe.utils import now_datetime

from iso_compliance.seed.controlled_documents import (
	SEED_BATCH,
	_create_document,
	load_seed,
	reseed_sop_text,
)

PREPARER = "abdeali@hatimcarbon.com"
APPROVER = "hatim@hatimcarbon.com"

NEW_FORMS = [f"HCCPL/QMS/FRM-0{n}" for n in (43, 44, 45, 46, 47)]
#: withdrawn document -> the one that carries its record now, and why
SUCCESSOR = {
	"FRM-018": ("FRM-047", "Packing Checklist replaced by the Packing List printed from the Shipment."),
	"FRM-022": ("FRM-023", "Checklist and report are one Internal Audit record."),
	"FRM-040": ("FRM-030", "The 2.1 declaration is the Certificate of Conformity (since 25 Oct 2026)."),
	"REG-012": ("REG-027", "Training is recorded in the Training Attendance Register (and REG-023)."),
	"WI-003": ("SOP-008", "Material issue is covered by SOP-008 (FRM-008)."),
	"WI-010": ("SOP-013", "Control of nonconforming product is covered by SOP-013."),
	"WI-015": ("SOP-018", "Breakdown reporting is covered by SOP-018."),
	"SOP-007": ("SOP-008", "Production planning merged into SOP-008, Production Planning & Process Control."),
	"SOP-011": ("SOP-006", "Identification and traceability merged into SOP-006, Receipt, Identification & Traceability."),
}
#: SOPs whose title or clause changed in the merge (reseed_sop_text writes neither)
RETITLED = ("SOP-006", "SOP-008", "SOP-015")

#: One line per SOP for its Change History: what changed in this revision.
SOP_NOTES = {
	"SOP-001": "Decluttered to the SOP writing rules, and checked against how ERPNext is used: the job titles people hold, one action per step, plain wording, no contractions. Approval by the Managing Director; withdrawn documents kept, never deleted; requirement convention stated; REG-026 named Customer Drawing Register.",
	"SOP-002": "Decluttered to the SOP writing rules, and checked against how ERPNext is used: the job titles people hold, one action per step, plain wording, no contractions. Score bands stated; a High or Very High risk gets a corrective action.",
	"SOP-003": "Decluttered to the SOP writing rules, and checked against how ERPNext is used: the job titles people hold, one action per step, plain wording, no contractions. Business Development Manager runs induction and training; training records REG-023 and REG-027 (REG-012 withdrawn).",
	"SOP-004": "Decluttered to the SOP writing rules, and checked against how ERPNext is used: the job titles people hold, one action per step, plain wording, no contractions. Order Acknowledgement FRM-044 and Quotation FRM-046 linked; complaint reply times stated; MD decides declined enquiries.",
	"SOP-005": "Decluttered to the SOP writing rules, and checked against how ERPNext is used: the job titles people hold, one action per step, plain wording, no contractions. Purchase Order FRM-045; rating scale, rating guide, decision bands and evaluator's remarks; MD approves exceptions.",
	"SOP-006": "Decluttered to the SOP writing rules, and checked against how ERPNext is used: the job titles people hold, one action per step, plain wording, no contractions. Now Receipt, Identification & Traceability: takes in SOP-011 (withdrawn); its inspection steps move to SOP-012.",
	"SOP-008": "Decluttered to the SOP writing rules, and checked against how ERPNext is used: the job titles people hold, one action per step, plain wording, no contractions. Now Production Planning & Process Control: takes in SOP-007 (withdrawn); Work Orders made from the Sales Order (no Production Plan); change control by Document Change Request.",
	"SOP-010": "Decluttered to the SOP writing rules, and checked against how ERPNext is used: the job titles people hold, one action per step, plain wording, no contractions. Packing List FRM-047 (Shipment) replaces FRM-018; Dispatch Checklist FRM-019 on the Delivery Note.",
	"SOP-012": "Decluttered to the SOP writing rules, and checked against how ERPNext is used: the job titles people hold, one action per step, plain wording, no contractions. Takes in incoming and final inspection from SOP-006; release authority stated; Cpk reviewed at Management Review.",
	"SOP-013": "Decluttered to the SOP writing rules, and checked against how ERPNext is used: the job titles people hold, one action per step, plain wording, no contractions. The Managing Director approves every NCR and its disposition; the Sales Executive gets the customer's concession.",
	"SOP-014": "Decluttered to the SOP writing rules, and checked against how ERPNext is used: the job titles people hold, one action per step, plain wording, no contractions. Rules that raise a CAR stated in full; the Engineer finds the root cause.",
	"SOP-015": "Decluttered to the SOP writing rules, and checked against how ERPNext is used: the job titles people hold, one action per step, plain wording, no contractions. Internal audits recorded in Internal Audit (REG-010, FRM-023); FRM-022 withdrawn; auditor defined.",
	"SOP-016": "Decluttered to the SOP writing rules, and checked against how ERPNext is used: the job titles people hold, one action per step, plain wording, no contractions. Chaired by the Managing Director; changes to the QMS added to the decisions.",
	"SOP-017": "Decluttered to the SOP writing rules, and checked against how ERPNext is used: the job titles people hold, one action per step, plain wording, no contractions. Calibration at a traceable standard or accredited lab; damaged instruments reported at once.",
	"SOP-018": "Decluttered to the SOP writing rules, and checked against how ERPNext is used: the job titles people hold, one action per step, plain wording, no contractions. Isolation before maintenance (WARNING); machines, PM and repairs recorded in Asset, Asset Maintenance, FRM-027 and FRM-026.",
}



def execute():
	if not frappe.db.exists("DocType", "Controlled Document"):
		return
	start = now_datetime()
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

	for old, (new, why) in SUCCESSOR.items():
		_supersede(f"HCCPL/QMS/{old}", f"HCCPL/QMS/{new}", why)

	for name in frappe.get_all("Controlled Document", pluck="name"):
		frappe.db.set_value("Controlled Document", name, "approval_authority", "Managing Director", update_modified=False)

	for short, note in SOP_NOTES.items():
		reseed_sop_text(names=[f"HCCPL/QMS/{short}"], note=note, commit=False)

	_retitle(by_name)
	_link_parent_procedures(seed)
	_rewrite_retention_register(by_name["HCCPL/QMS/REG-014"])
	_stamp_authority(start)


def _supersede(old, new, why):
	"""Withdraw `old` in favour of `new` and keep the trail: Obsolete (never deleted),
	linked both ways, a Change History row on each, and every Records Generated or
	References row that cited `old` now cites `new`."""
	if not (frappe.db.exists("Controlled Document", old) and frappe.db.exists("Controlled Document", new)):
		return
	if frappe.db.get_value("Controlled Document", old, "superseded_by") == new:
		return  # already done
	o, n = old.split("/")[-1], new.split("/")[-1]
	today = now_datetime().date()
	for name, text in ((old, f"Withdrawn: superseded by {n}. {why}"), (new, f"Now also carries the record of {o}, withdrawn. {why}")):
		doc = frappe.get_doc("Controlled Document", name)
		doc.append("revisions", {
			"issue_number": doc.issue_number, "issue_date": doc.issue_date, "revision_number": doc.revision_number,
			"revision_date": today, "clause_section_affected": "All", "description_of_change": text,
		})
		for row in doc.revisions[-1:]:
			row.db_insert()
	frappe.db.set_value("Controlled Document", old, {"workflow_state": "Obsolete", "superseded_by": new}, update_modified=False)
	if not frappe.db.get_value("Controlled Document", new, "supersedes"):
		frappe.db.set_value("Controlled Document", new, "supersedes", old, update_modified=False)
	title = frappe.db.get_value("Controlled Document", new, "title")
	relabel = {
		"Document Link Item": ("document", {"document_title": title, "document_number": new}),
		"Document Reference": ("linked_document", {"reference": f"{n} \u2013 {title}"}),
	}
	for child, (field, labels) in relabel.items():
		for row in frappe.get_all(child, {"parenttype": "Controlled Document", field: old}, ["name", "parent"]):
			if row.parent == old:
				continue
			if frappe.db.exists(child, {"parenttype": "Controlled Document", "parent": row.parent, field: new}):
				frappe.db.delete(child, {"name": row.name})
			else:
				frappe.db.set_value(child, row.name, {field: new, **labels}, update_modified=False)


def _retitle(by_name):
	"""Title and clause of the merged SOPs, and the citations of them in other documents."""
	for short in RETITLED:
		name = f"HCCPL/QMS/{short}"
		if not frappe.db.exists("Controlled Document", name):
			continue
		entry = by_name[name]
		frappe.db.set_value("Controlled Document", name, {"title": entry["title"],
			"clause_reference": entry.get("clause_reference")}, update_modified=False)
		frappe.db.sql("update `tabDocument Reference` set reference=%s where linked_document=%s and parenttype='Controlled Document'",
			(f"{short} \u2013 {entry['title']}", name))
		frappe.db.sql("update `tabDocument Link Item` set document_title=%s where document=%s and parenttype='Controlled Document'",
			(entry["title"], name))
	# WI-002 (incoming inspection) now sits under SOP-012 only
	frappe.db.delete("Document Reference", {"parenttype": "Controlled Document", "parent": "HCCPL/QMS/WI-002",
		"linked_document": "HCCPL/QMS/SOP-006"})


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


def _stamp_authority(start):
	"""Prepared and reviewed by Abdeali, approved by Hatim Mogul, on every Active or Approved
	document that has no stamps yet, and on every Change History row this patch wrote (made
	since `start`). Older rows say their authority was not recorded, and stay so."""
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
	for row in frappe.get_all("Document Revision", {"parenttype": "Controlled Document", "creation": (">=", start),
		"approved_by": ("is", "not set")}, pluck="name"):
		frappe.db.set_value("Document Revision", row, stamps, update_modified=False)
