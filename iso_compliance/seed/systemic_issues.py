# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""The process problems HCCPL found and fixed in 2026, as Process Nonconformance Issues with
their Corrective Action (SOP-014, Abdeali 25 Dec 2026).

Logged after the event, and each Issue says so. Who reported a problem, and when, is read
from the NCR they raised at the time; where no NCR shows it, the Issue says that no earlier
report is on record and names the department concerned, never a person. Each stops at the effectiveness check, which needs evidence, not a tick.

Run once, by the HOD Quality Systems, after the fixes are live:
POST /api/method/iso_compliance.seed.systemic_issues.log_all"""

import frappe
from frappe import _
from frappe.utils import escape_html, formatdate, get_fullname, getdate, nowdate

from iso_compliance.issues import engine

# (problem, where it was reported, more NCRs of the same kind, severity, root cause, change made, date in the code or None = 25 Dec release)
DEPARTMENT = {"HCCPL/QMS/SOP-004": "Sales", "HCCPL/QMS/SOP-017": "Engineering & Quality", "HCCPL/QMS/SOP-005": "Purchase"}
PROBLEMS = (
	("Material ordered from suppliers with repeated quality failures", "QA-NC-00010",
		("QA-NC-00002", "QA-NC-00003", "QA-NC-00007", "QA-NC-00008", "QA-NC-00009"), "Major",
		"Nothing on the Purchase Order checked the supplier's evaluation or past rejections.",
		"Suppliers of critical material are evaluated. ERPNext blocks a Purchase Order to a Suspended supplier; only the Managing Director can order outside the approved list, with a written reason.", "2026-12-05"),
	("Order accepted without settling the scope and drawing with the customer", "QA-NC-00011", (), "Major",
		"There was no review of the customer's drawing against ours before the order was accepted.",
		"Techno Commercial Review on the Quotation and Sales Order: technical, costing and commercial checks before ERPNext submits either.", "2026-11-23"),
	("Defective bought material got past incoming inspection", "QA-NC-00015", (), "Major",
		"Received material had no hold location, and the inspection did not list what to verify for the part.",
		"Material of the critical item groups posts into Inspection Required and leaves it only through its Quality Inspection.", "2026-10-14"),
	("Critical dimension out of tolerance found by the customer", "QA-NC-00006", (), "Major",
		"Measuring every sample on a critical dimension was optional.",
		"ERPNext does not submit an inspection until every sample of a CTQ row is measured.", "2026-10-13"),
	("Drawing on the Work Order did not match the BOM", "QA-NC-00029", (), "Major",
		"Drawings were attached in more than one place and inspection plans were typed by hand.",
		"Inspection plans are built on the BOM's own drawing. BOMs still on an old plan are converted as they come up; the effectiveness check counts what is left.", "2026-10-13"),
	("Nonconforming parts accepted on a verbal decision, with no signature", "QA-NC-00008", ("QA-NC-00007",), "Major",
		"The NCR did not say who decides the disposition.",
		"The Engineer decides the disposition. For scrap, a concession or a Critical issue the Managing Director approves it on the NCR, and ERPNext does not close it without that (SOP-013).", None),
	("Wrong BOM selected, so the wrong configuration was made", "QA-NC-00047", (), "Major",
		"The BOM was picked by hand when the Work Order was made, and anyone could create an item code or BOM.",
		"Item Code and BOM approval requests from the Sales Order; the approved BOM on the order goes to the Work Order.", "2026-11-26"),
	("Sales Order could be made from an expired quotation without a fresh review", "HCCPL/QMS/SOP-004", (), "Minor",
		"ERPNext did not compare the quotation's validity date with the order.",
		"A Sales Order from an expired quotation has its review checked again, or a new one started.", "2026-12-05"),
	("An instrument past its calibration date could be used for inspection", "HCCPL/QMS/SOP-017", (), "Minor",
		"Nothing showed the calibration date where the instrument is chosen.",
		"The Quality Inspection warns when an instrument's calibration is overdue, and calibration has its own plan and tasks.", "2026-12-05"),
	("Purchase requests had no owner", "HCCPL/QMS/SOP-005", (), "Minor",
		"A Material Request was not assigned to anyone when it was raised.",
		"An HOD or the Buyer approves each Material Request, and it is assigned to the Buyer.", None),
)


@frappe.whitelist(methods=["POST"])
def log_all():
	frappe.only_for("System Manager")
	made, skipped = [], []
	for problem in PROBLEMS:
		ncrs = [n for n in (problem[1], *problem[2]) if n.startswith("QA-NC-")]
		if frappe.db.count("Non Conformance", {"name": ["in", ncrs or [""]]}) < len(ncrs):
			skipped.append(problem[1])  # never logged without its evidence
		elif not frappe.db.exists("Issue", {"issue_type": "Process Nonconformance", "subject": ["like", f"{_short(problem[0])}%"]}):
			made.append(_log(*problem))
	return {"logged": made, "ncr_not_found": skipped}


def _short(text):
	return text[:60]


def _said(ncr):
	r = frappe.db.get_value("Non Conformance", ncr, ["owner", "creation"], as_dict=True)
	return f"{get_fullname(r.owner)}, {ncr}, {formatdate(getdate(r.creation))}"


def _log(problem, source, more, severity, cause, change, live_on):
	from_ncr = source.startswith("QA-NC-")
	lines = [problem + "."]
	if from_ncr:
		lines.append("Reported by: " + "; ".join(
			_said(n) for n in sorted({source, *more}, key=lambda n: frappe.db.get_value("Non Conformance", n, "creation"))) + ".")
	else:
		lines.append(f"Department concerned: {DEPARTMENT[source]}. No earlier report is on record.")
	lines.append(f"Logged on {formatdate(nowdate())} by {get_fullname(frappe.session.user)}, after the process was changed.")
	doctype = "Non Conformance" if from_ncr else "Controlled Document"
	name = engine.report_issue(doctype, source, {"issue_type": "Process Nonconformance", "custom_severity": severity,
		"description": "\n".join(lines), "custom_controlled_document": None if from_ncr else source})
	raised_by = frappe.db.get_value("Non Conformance", source, "owner") if from_ncr else frappe.session.user
	frappe.db.set_value("Issue", name, {"subject": f"{problem} ({source})"[:140], "raised_by": raised_by}, update_modified=False)

	me, on = frappe.session.user, live_on or nowdate()
	engine.complete_step(name, "assign", {"custom_action_owner": me})
	engine.complete_step(name, "rca", {"custom_rca_method": "Process Review", "custom_target_date": on,
		"custom_root_cause_analysis": f"<p>{escape_html(cause)}</p>",
		"custom_actions": [{"problem": change, "resolution": f"<p>{_('In ERPNext.')}</p>", "responsible": me, "completion_by": on, "status": "Completed"}]})
	engine.complete_step(name, "actions")
	engine.complete_step(name, "complete")
	return name
