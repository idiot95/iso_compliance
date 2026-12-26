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
	if name := frappe.form_dict.get("preview"):  # from the wizard and its test email: for people with a login
		if frappe.session.user == "Guest" or not frappe.has_permission(feedback.DOCTYPE, "read", name):
			raise frappe.PermissionError
		doc = frappe.get_doc(feedback.DOCTYPE, name)
		context.preview = context.more = True
		context.feedback_request = frappe._dict(email="")
		context.year = feedback.sample_figures(doc)
		return _questions(context, doc)
	link = feedback.find(frappe.form_dict.get("key"))
	if not link:
		return
	doc = frappe.get_doc(feedback.DOCTYPE, link.parent)
	# a used link shows no figures and asks for another person's email
	context.answered = link.status == "Answered"
	context.more = frappe.utils.cint(link.answers) < feedback.ANSWERS_PER_LINK
	context.feedback_request = frappe._dict(email="" if context.answered else link.email)
	context.year = None if context.answered else feedback.figures(doc, link)
	_questions(context, doc)


def _questions(context, doc):
	scale = [str(n) for n in range(1, feedback.TOP + 1)]
	context.questions = [frappe._dict(name=q.name, text=frappe._(q.question), type=q.answer_type, required=q.required, comment=q.comment,
		choices=scale if q.answer_type == "Rating" else feedback.choices(q)) for q in doc.questions]
	context.rated = any(q.type == "Rating" for q in context.questions)
