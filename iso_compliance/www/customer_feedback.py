# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""/customer-feedback?key=...: the customer's page (iso_compliance/feedback.py). No login."""

import frappe

from iso_compliance import feedback

no_cache = 1


def get_context(context):
	context.no_cache = 1
	context.no_breadcrumbs = True
	context.show_sidebar = False
	context.title = frappe._("Your feedback")
	key = frappe.form_dict.get("key")
	name = feedback.find(key)
	if not name:
		return
	doc = frappe.get_doc(feedback.DOCTYPE, name)
	context.feedback_request = frappe._dict(customer=doc.customer, deliveries=doc.deliveries)
	context.questions = feedback.questions()
	context.top = feedback.TOP
