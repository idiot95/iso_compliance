# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""SOP-004 (Abdeali, 26 Dec 2026): one Customer Feedback Request is one round with all its
customers. Until now it was one customer: those that were sent become one round, keeping
their contacts' rows (the emailed links are made from the rows' names) and their answers;
those never sent are removed, and the daily job makes the first round."""

import frappe
from frappe.utils import add_days, getdate, now_datetime

from iso_compliance import feedback
from iso_compliance.patches.qms_review_2026_12_23 import _stamp_authority
from iso_compliance.seed.controlled_documents import reseed_sop_text
from iso_compliance.setup.install import ensure_feedback_scale


def execute():
	start = now_datetime()
	ensure_feedback_scale()
	if frappe.db.has_column(feedback.DOCTYPE, "customer"):
		_one_round()
	frappe.delete_doc("DocType", "Customer Feedback Delivery", ignore_missing=True, force=True)
	request = "HCCPL/QMS/DCR-0005"
	covered = frappe.db.get_value("Document Change Request", request, "controlled_document") == "HCCPL/QMS/SOP-004"
	reseed_sop_text(names=["HCCPL/QMS/SOP-004"], commit=False, note="Feedback in rounds, planned or ad hoc." + (" (DCR-0005)" if covered else ""))
	_stamp_authority(start)


def _one_round():
	old = frappe.db.sql(f"""select name, customer, assigned_to, issue, sent_on, expires_on, creation from `tab{feedback.DOCTYPE}`
		where ifnull(customer, '') != '' and ifnull(title, '') = '' order by creation""", as_dict=True)
	sent = [r for r in old if r.sent_on]
	if sent:
		until = add_days(getdate(min(r.creation for r in sent)), -1)
		since = add_days(until, -365)
		whole = len(sent) == len(old)  # else the customers never asked must still come up in the first round
		doc = frappe.new_doc(feedback.DOCTYPE)
		doc.update({"title": feedback.round_title(sent[0].sent_on), "kind": "Planned" if whole else "Ad hoc", "status": "Sent", "repeat_every": "Every 6 months",
			"send_on": feedback.FIRST_ROUND, "sent_on": min(r.sent_on for r in sent), "expires_on": max(r.expires_on for r in sent),
			"supplied_from": since, "supplied_until": until if whole else since})
		doc.flags.by_system = True
		doc.insert(ignore_permissions=True)
		feedback._template(doc)
		n = 0
		for r in sent:
			for row in frappe.get_all(feedback.RECIPIENT, filters={"parenttype": feedback.DOCTYPE, "parent": r.name}, pluck="name", order_by="idx"):
				n += 1
				frappe.db.set_value(feedback.RECIPIENT, row, {"parent": doc.name, "idx": n, "send": 1, "customer": r.customer, "assigned_to": r.assigned_to,
					"issue": r.issue, "stats_from": doc.supplied_from}, update_modified=False)
			for answer in frappe.get_all("Quality Feedback", filters={"custom_feedback_request": r.name}, pluck="name"):
				frappe.db.set_value("Quality Feedback", answer, "custom_feedback_request", doc.name, update_modified=False)
		feedback._make_next(doc)  # only after a Planned one
	names = [r.name for r in old] or [""]
	frappe.db.set_value("Quality Feedback", {"custom_feedback_request": ["in", names]}, "custom_feedback_request", None, update_modified=False)
	frappe.db.delete("ToDo", {"reference_type": feedback.DOCTYPE, "reference_name": ["in", names]})
	frappe.db.delete(feedback.RECIPIENT, {"parenttype": feedback.DOCTYPE, "parent": ["in", names]})
	frappe.db.delete(feedback.DOCTYPE, {"name": ["in", names]})
