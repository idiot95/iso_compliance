# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Abdeali's decisions of 25 Dec 2026 on the QMS plans: the 2027 training calendar he
approved, customer feedback once a year, carrier and docket number on the Shipment, and the
yearly Management Review Meeting."""

import frappe
from frappe.utils import getdate, now_datetime
from frappe.utils.fixtures import sync_fixtures

from iso_compliance.feedback import QUESTIONS, TEMPLATE
from iso_compliance.patches import register_fixes_2026_12_25
from iso_compliance.patches.qms_review_2026_12_23 import _stamp_authority
from iso_compliance.seed.controlled_documents import reseed_sop_text
from iso_compliance.setup.install import ensure_management_review
from iso_compliance.utils import give_task, holders

REVIEW = "2027-01-05"
HOD_PROD, QM = "HOD Production & Stores", "HOD Quality Systems"
PRODUCTION = ("Technician", "Foreman", HOD_PROD)
# second Saturday of the month, 12:30 to 14:00, as in 2026: (date, topic, trainer, designations; none = everyone)
CALENDAR = (
	("2027-01-09", "New machine work instructions", "Foreman", ("Technician",)),
	("2027-02-13", "Reading drawings and inspection plans", "Engineer", ("Technician", "Foreman")),
	("2027-03-13", "Fire safety and first aid", HOD_PROD, ()),
	("2027-04-10", "Measuring instruments: use and care", "Engineer", ("Technician", "Storekeeper")),
	("2027-05-08", "5S refresher", HOD_PROD, PRODUCTION),
	("2027-06-12", "ISO 9001 awareness and raising an Issue", QM, ()),
	("2027-07-10", "Machine work instructions, second round", "Foreman", ("Technician",)),
	("2027-08-14", "Receiving checks and labelling", "Storekeeper", ("Storekeeper", *PRODUCTION)),
	("2027-09-11", "Machine safety and lock-out", HOD_PROD, PRODUCTION),
	("2027-10-09", "Customer complaints and NCRs", "Engineer", ("Sales Executive", *PRODUCTION)),
	("2027-11-13", "Standard Work", HOD_PROD, PRODUCTION),
	("2027-12-11", "Internal audit findings: what changed", QM, (HOD_PROD, QM, "HOD Accounts", "Managing Director")),
)
SOP_NOTES = {
	"SOP-003": "Trainings, planned and ad hoc, come up on My Work of the Business Development Executive.",
	"SOP-004": "Customer feedback once a year, on a link without a login or entered in ERPNext.",
	"SOP-010": "Carrier and docket, LR or airway bill number are required on the Shipment, not on the Delivery Note.",
	"SOP-016": "Management Review Meeting once a year; ERPNext drafts it, fills the agenda figures and turns decisions into Quality Actions.",
}


def execute():
	sync_fixtures("iso_compliance")  # patches run before fixtures: the review's agenda reads the new Quality Feedback fields
	_feedback_template()
	ensure_management_review()  # its fields, before the registers print them
	for name, created in frappe.get_all("Quality Meeting", filters={"custom_meeting_date": ["is", "not set"], "status": "Closed"},
			fields=["name", "creation"], as_list=True):
		frappe.db.set_value("Quality Meeting", name, "custom_meeting_date", getdate(created), update_modified=False)
	_next_review()
	if frappe.db.exists("DocType", "Training Event"):
		_calendar()
	if frappe.db.exists("DocType", "Controlled Document"):
		start = now_datetime()
		for short, note in SOP_NOTES.items():
			reseed_sop_text(names=[f"HCCPL/QMS/{short}"], note=note, commit=False)
		register_fixes_2026_12_25.execute()  # writes only what differs from the seed
		_stamp_authority(start)


def _next_review():
	"""The review Abdeali set for 5 Jan 2027: the open meeting gets the date, or is drafted."""
	name = frappe.db.exists("Quality Meeting", {"status": "Open"})
	if name:
		frappe.db.set_value("Quality Meeting", name, "custom_meeting_date", REVIEW, update_modified=False)
	else:
		doc = frappe.get_doc({"doctype": "Quality Meeting", "status": "Open", "custom_meeting_date": REVIEW})
		doc.insert(ignore_permissions=True)
		name = doc.name
	for user in holders(QM)[:1]:
		give_task(user, "Quality Meeting", name, "Hold the yearly Management Review Meeting", REVIEW)


def _feedback_template():
	if frappe.db.exists("Quality Feedback Template", "Customer Feeback") and not frappe.db.exists("Quality Feedback Template", TEMPLATE):
		frappe.rename_doc("Quality Feedback Template", "Customer Feeback", TEMPLATE, force=True)
	doc = frappe.get_doc("Quality Feedback Template", TEMPLATE) if frappe.db.exists("Quality Feedback Template", TEMPLATE) \
		else frappe.new_doc("Quality Feedback Template")
	doc.template = TEMPLATE
	doc.set("parameters", [{"parameter": q} for q in QUESTIONS])
	doc.save(ignore_permissions=True)


def _calendar():
	company = frappe.db.get_single_value("Global Defaults", "default_company") or frappe.get_all("Company", pluck="name", limit=1)[0]
	people = frappe.get_all("Employee", filters={"status": "Active"}, fields=["name", "employee_name", "department", "designation"],
		order_by="employee_name")
	for date, topic, trainer, designations in CALENDAR:
		event = f"{topic} - {date[:4]}"
		if frappe.db.exists("Training Event", event):
			continue
		if not frappe.db.exists("Training Program", topic):
			frappe.get_doc({"doctype": "Training Program", "training_program": topic, "company": company,
				"status": "Scheduled", "description": topic}).insert(ignore_permissions=True)
		frappe.get_doc({
			"doctype": "Training Event", "event_name": event, "training_program": topic, "event_status": "Scheduled",
			"type": "Seminar", "company": company, "location": "HCCPL Factory", "trainer_name": trainer,
			"start_time": f"{date} 12:30:00", "end_time": f"{date} 14:00:00", "introduction": topic,
			"employees": [{"employee": p.name, "employee_name": p.employee_name, "department": p.department, "status": "Open"}
				for p in people if not designations or p.designation in designations],
		}).insert(ignore_permissions=True)
