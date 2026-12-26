# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from iso_compliance import feedback
from iso_compliance.utils import close_tasks


class CustomerFeedbackRequest(Document):
	"""One round of customer feedback. The wizard edits it until it is sent; after that only feedback.py writes."""

	def before_insert(self):
		if not self.questions:
			for q in feedback.usual_questions():
				self.append("questions", q)
		self.message = self.message or feedback.default_message()

	def validate(self):
		if not self.flags.by_system:
			before = frappe.db.get_value(self.doctype, self.name, ["status", "sent_on", "expires_on"], as_dict=True) if not self.is_new() else None
			if before and before.status not in feedback.OPEN:
				frappe.throw(_("This round is {0}. It can no longer be changed.").format(_(before.status)))
			self.update(before or {"status": "Draft", "sent_on": None, "expires_on": None})  # changed by the buttons, not by saving
		if self.kind == "Ad hoc":
			self.repeat_every = "Does not repeat"
		if self.status == "Scheduled" and not self.send_on:
			frappe.throw(_("A scheduled round needs its Send On date. Press Back to Draft to take it off the schedule."))
		self._check_questions()
		if self.supplied_until and not self.flags.by_system:  # without a list yet, sending makes it
			self._check_recipients()

	def _check_questions(self):
		seen = set()
		for q in self.questions:
			q.question = " ".join((q.question or "").split())
			q.label = q.question[:140]  # what the results call it
			if q.label.lower() in seen:
				frappe.throw(_("The question {0} is in the list twice.").format(frappe.bold(q.label)))
			seen.add(q.label.lower())
			if q.answer_type == "Choose One" and len(set(feedback.choices(q))) < 2:
				frappe.throw(_("{0}: write at least two choices, one on each line.").format(frappe.bold(q.label)))

	def _check_recipients(self):
		"""Only customers supplied to since the last round, and every address once."""
		allowed = set(feedback.supplied(self.supplied_from, self.supplied_until))
		parents = feedback.parent_companies()
		known = {r.company: r for r in reversed(self.recipients) if r.company}
		seen = set()
		for r in self.recipients:
			if r.customer not in allowed:
				frappe.throw(_("Row {0}: nothing was supplied to {1} since the last round.").format(r.idx, frappe.bold(r.customer)))
			r.email = (r.email or "").strip().lower()
			if r.email and r.email in seen:
				frappe.throw(_("Row {0}: {1} is in the list twice. An address gets one email.").format(r.idx, frappe.bold(r.email)))
			seen.add(r.email)
			if not r.company or r.customer not in (r.covers or "").splitlines():  # added or changed by hand
				r.company = feedback.asked_as(r.customer, parents)
				if same := known.get(r.company):
					r.stats_from, r.covers, r.assigned_to = same.stats_from, same.covers, r.assigned_to or same.assigned_to
				else:
					r.update(feedback._about(r.company, [r.customer], self, parents))

	def check_ready(self):
		if not self.questions:
			frappe.throw(_("Add at least one question."))
		if self.supplied_until and not any(r.send and r.email for r in self.recipients):
			frappe.throw(_("No customer is ticked with an email address."))

	def on_trash(self):
		if self.status not in (*feedback.OPEN, "Cancelled"):
			frappe.throw(_("This round was sent. Its answers belong to it."))
		close_tasks(self.doctype, self.name)
