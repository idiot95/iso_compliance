# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Abdeali's SOP review of 25 Dec 2026.

- Abdeali is the Quality Manager, as HOD Quality Systems; the Engineer owns product
  quality (inspection plans, critical incoming and final inspection, NCR and RCA).
- Document change: the approved change request advances the revision and keeps the
  history, so SOP-001 has no "withdraw the old revision" step.
- SOP-010 becomes Packing, Dispatch & Traceability, with the dispatch checklist; storage
  moves to SOP-006.
- FRM-031 Training Evaluation & Effectiveness Record is withdrawn: training results are
  not recorded (Abdeali). Withdrawn, never deleted.
- REG-014 names record owners by the titles people hold."""

import json

import frappe
from frappe.utils import now_datetime, nowdate

from iso_compliance.patches.qms_review_2026_12_23 import _stamp_authority
from iso_compliance.seed.controlled_documents import load_seed, reseed_sop_text

SOP_NOTES = {
	"SOP-001": "No manual withdrawal step: the approved change request advances the revision and keeps the history. Wording rule and HOD list removed. Customer drawings are a rule pointing to SOP-012. The HOD Quality Systems runs document control.",
	"SOP-002": "Quality Manager is the HOD Quality Systems.",
	"SOP-003": "Onboarding starts when the Employee is created, on the department's template. Yearly training calendar. Training results are not recorded (FRM-031 withdrawn).",
	"SOP-004": "The Engineer confirms the inspection requirements in the technical check. Quarterly customer feedback link.",
	"SOP-005": "Any employee raises a Material Request; an HOD or the Buyer approves it; critical raw material under 3 lakh approves itself. Inbound shipment booked by the Buyer and tracked by the Storekeeper. Rating guide shows the template weights.",
	"SOP-006": "Rejections taken up by the Buyer (rate, documents), Storekeeper (quantity) and Engineer (quality). Storage moved in from SOP-010; dispatch and tracing moved to SOP-010.",
	"SOP-008": "The HOD Production & Stores plans in the Production Plan and makes the Work Orders from it. Check before start and material issue merged; First, Random and Last Check merged and done by Technicians too. Machine WIs listed. Change-the-process step removed.",
	"SOP-010": "Now Packing, Dispatch & Traceability: the dispatch checklist, dispatch and tracing, by the Sales Executive.",
	"SOP-012": "Receiving checks by the Storekeeper; incoming inspection of the critical item groups by the Engineer. Plan steps merged; decide and release merged; evidence and Cpk steps removed.",
	"SOP-013": "The Managing Director decides the disposition and approves every NCR; the Engineer closes the NCR.",
	"SOP-014": "NCR and root cause by the Engineer, then the CAR by the HOD Quality Systems. Check and close merged.",
	"SOP-015": "An external auditing firm may be the internal auditor.",
	"SOP-016": "Management Review Meeting; inputs include how well the actions on risks and opportunities worked; decisions get an owner and a date.",
	"SOP-017": "The Engineer keeps the register, sets the intervals and calibrates.",
	"SOP-018": "The HOD Quality Systems plans PM with the HOD Production & Stores. Review step removed.",
	"WI-001": "Responsible named by job title: Storekeeper.",
	"WI-002": "Responsible named by job title: Engineer.",
	"WI-009": "Responsible named by job title: Engineer, Storekeeper.",
}
RETITLED = ("SOP-010",)
WITHDRAWN = {"FRM-031": "Withdrawn 25 Dec 2026: training results are not recorded (SOP-003)."}


def execute():
	if not frappe.db.exists("DocType", "Controlled Document"):
		return
	start = now_datetime()
	by_name = {d["name"]: d for d in load_seed()}
	for short, note in SOP_NOTES.items():
		reseed_sop_text(names=[f"HCCPL/QMS/{short}"], note=note, commit=False)
	_retitle(by_name)
	_withdraw()
	_rewrite_retention_register(by_name["HCCPL/QMS/REG-014"])
	_stamp_authority(start)


def _retitle(by_name):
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


def _withdraw():
	for short, why in WITHDRAWN.items():
		name = f"HCCPL/QMS/{short}"
		if not frappe.db.exists("Controlled Document", name) or \
				frappe.db.get_value("Controlled Document", name, "workflow_state") == "Obsolete":
			continue
		doc = frappe.get_doc("Controlled Document", name)
		doc.append("revisions", {
			"issue_number": doc.issue_number, "issue_date": doc.issue_date, "revision_number": doc.revision_number,
			"revision_date": nowdate(), "clause_section_affected": "All", "description_of_change": why,
		})
		doc.revisions[-1].db_insert()
		frappe.db.set_value("Controlled Document", name, "workflow_state", "Obsolete", update_modified=False)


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
		"clause_section_affected": "Record Owner",
		"description_of_change": "Record owners named by the titles people hold (HOD Quality Systems, Engineer, Buyer, "
		"HOD Production & Stores, Business Development Executive); FRM-031 row removed (withdrawn).",
	})
	doc.flags.ignore_permissions = True
	frappe.flags.in_import = True
	try:
		doc.save()
	finally:
		frappe.flags.in_import = False
