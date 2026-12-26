# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Customer feedback (Abdeali, 26 Dec 2026): Adani and Suzlon are each managed centrally, so
each gets its own Customer Group and is asked as one. They stay together with the other wind
customers under a new parent, Wind Energy. The rounds already there learn whom each contact
speaks for."""

import frappe
from frappe.model.utils.rename_doc import update_linked_doctypes
from frappe.utils import now_datetime
from frappe.utils.fixtures import sync_fixtures

from iso_compliance import feedback
from iso_compliance.patches.qms_review_2026_12_23 import _stamp_authority
from iso_compliance.seed.controlled_documents import reseed_sop_text


SOP = "HCCPL/QMS/SOP-004"
WIND = "Wind Energy Producers"


def execute():
	start = now_datetime()
	sync_fixtures("iso_compliance")  # patches run before fixtures: Customer Group > Managed as One Company
	if frappe.db.exists("Customer Group", WIND):
		_groups()
	groups = feedback.company_groups()
	for name in frappe.get_all(feedback.DOCTYPE, pluck="name"):
		doc = frappe.get_doc(feedback.DOCTYPE, name)
		if doc.status in feedback.OPEN and doc.supplied_until:
			feedback.fill(doc)
			doc.save(ignore_permissions=True)
			continue
		covers = {}
		for r in doc.recipients:
			covers.setdefault(feedback.asked_as(r.customer, groups), {})[r.customer] = 1
		for r in doc.recipients:
			company = feedback.asked_as(r.customer, groups)
			r.db_set({"company": company, "covers": "\n".join(covers[company])}, update_modified=False)
	# where feedback_rounds has only just run, it wrote this text already
	if frappe.db.exists("Controlled Document", SOP) and "Managed as One" not in frappe.get_doc("Controlled Document", SOP).as_json():
		reseed_sop_text(names=[SOP], commit=False, note="Companies managed as one are asked for feedback as one.")
		_stamp_authority(start)


def _groups():
	wind = frappe.get_doc("Customer Group", WIND)
	if not frappe.db.exists("Customer Group", "Wind Energy"):
		frappe.get_doc({"doctype": "Customer Group", "customer_group_name": "Wind Energy", "is_group": 1,
			"parent_customer_group": wind.parent_customer_group}).insert(ignore_permissions=True)
		wind.parent_customer_group = "Wind Energy"
		wind.save(ignore_permissions=True)
	for name in ("Adani", "Suzlon"):
		if not frappe.db.exists("Customer Group", name):
			group = frappe.copy_doc(wind)  # with its accounts, payment terms and credit limits
			group.update({"customer_group_name": name, "custom_ask_as_one": 1})
			group.insert(ignore_permissions=True)
		for customer in frappe.get_all("Customer", filters={"customer_name": ["like", f"{name} %"]}, or_filters=[["customer_group", "=", WIND], ["customer_group", "is", "not set"]], pluck="name"):
			# not saved: an old customer may lack a field that is mandatory today. The rest is what saving does (Customer.update_customer_groups)
			frappe.db.set_value("Customer", customer, "customer_group", name)
			update_linked_doctypes("Customer", customer, "Customer Group", name, ["Lead", "Opportunity", "POS Profile", "Tax Rule", "Pricing Rule"])
