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
	link = feedback.find(key)
	if not link:
		return
	doc = frappe.get_doc(feedback.DOCTYPE, link.parent)
	# a used link shows no figures and asks for another person's email
	context.answered = link.status == "Answered"
	context.more = frappe.utils.cint(link.answers) < feedback.ANSWERS_PER_LINK
	context.feedback_request = frappe._dict(email="" if context.answered else link.email)
	context.year = None if context.answered else feedback.summary(doc)
	context.questions = feedback.questions()
	context.top = feedback.TOP
