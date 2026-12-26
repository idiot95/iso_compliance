# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Customer feedback (Abdeali, 26 Dec 2026): Adani and Suzlon are each managed centrally, so
each is a Parent Company and is asked as one. The rounds already there learn whom each contact
speaks for."""

import frappe
from frappe.utils import now_datetime
from frappe.utils.fixtures import sync_fixtures

from iso_compliance import feedback
from iso_compliance.patches.qms_review_2026_12_23 import _stamp_authority
from iso_compliance.seed.controlled_documents import reseed_sop_text

SOP = "HCCPL/QMS/SOP-004"


def execute():
	start = now_datetime()
	sync_fixtures("iso_compliance")  # patches run before fixtures: Customer > Parent Company
	_parents()
	parents = feedback.parent_companies()
	for name in frappe.get_all(feedback.DOCTYPE, pluck="name"):
		doc = frappe.get_doc(feedback.DOCTYPE, name)
		if doc.status in feedback.OPEN and doc.supplied_until:
			feedback.fill(doc)
			doc.save(ignore_permissions=True)
			continue
		covers = {}
		for r in doc.recipients:
			covers.setdefault(feedback.asked_as(r.customer, parents), {})[r.customer] = 1
		for r in doc.recipients:
			company = feedback.asked_as(r.customer, parents)
			r.db_set({"company": company, "covers": "\n".join(covers[company])}, update_modified=False)
	# where feedback_rounds has only just run, it wrote this text already
	if frappe.db.exists("Controlled Document", SOP) and "same Parent Company" not in frappe.get_doc("Controlled Document", SOP).as_json():
		reseed_sop_text(names=[SOP], commit=False, note="Customers with the same Parent Company are asked for feedback as one.")
		_stamp_authority(start)


def _parents():
	for name in ("Adani", "Suzlon"):
		if not frappe.db.exists("Parent Company", name):
			frappe.get_doc({"doctype": "Parent Company", "company_name": name}).insert(ignore_permissions=True)
		frappe.db.set_value("Customer", {"customer_name": ["like", f"{name} %"], "custom_parent_company": ["is", "not set"]}, "custom_parent_company", name)
