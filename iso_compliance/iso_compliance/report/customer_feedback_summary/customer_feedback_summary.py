# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""All customer feedback put together (SOP-004): every customer with the average of its
contacts, each contact's answer under it with the email it came from, and one line for all
customers, in which each customer counts once. An answer from an email outside the
customer's domains is counted and marked."""

import frappe
from frappe import _
from frappe.utils import add_years, flt, nowdate

from iso_compliance import feedback


def execute(filters=None):
	filters = frappe._dict(filters or {})
	since, until = filters.from_date or add_years(nowdate(), -1), filters.to_date or nowdate()
	answered, overall, average = feedback.results(since, until, filters.round)
	questions = list(overall)  # every rated question asked in the period
	asked = _asked(since, until, filters.round)

	line = lambda ratings, avg, **row: {**row, **{f"q{i}": _round(ratings.get(q)) for i, q in enumerate(questions)}, "average": _round(avg)}
	data = []
	for c in sorted(answered, key=lambda c: c["average"] or 0):  # the least satisfied first
		data.append(line(c["ratings"], c["average"], who=c["customer"], indent=0, bold=1, answers=len(c["answers"]), check=_("{0} from another domain").format(n) if (n := sum(bool(a.other_domain) for a in c["answers"])) else "", asked=asked.pop(c["customer"], 0)))
		for a in c["answers"]:
			by = a.custom_submitted_by or _("{0} (entered in ERPNext)").format(a.owner)
			data.append(line(a.ratings, a.average, who=by, indent=1, check=_("Other domain") if a.other_domain else "", on=a.creation.date(), feedback=a.name, comments=a.comments))
	data += [{"who": c, "indent": 0, "answers": 0, "asked": n} for c, n in sorted(asked.items())]
	if answered:
		data.append(line(overall, average, who=_("All customers ({0} answered)").format(len(answered)), indent=0, bold=1,
			answers=sum(len(c["answers"]) for c in answered)))
	chart = {"type": "bar", "data": {"labels": [_(q) for q in questions],
		"datasets": [{"name": _("Average of {0}").format(feedback.TOP), "values": [_round(overall.get(q)) or 0 for q in questions]}]}} if answered else None
	return _columns(questions), data, None, chart


def _round(value):
	return flt(value, 1) if value else None


def _asked(since, until, name=None):
	"""{customer: contacts emailed} for the rounds sent in the period."""
	rounds = [name] if name else frappe.get_all(feedback.DOCTYPE, filters=[["sent_on", ">=", since], ["sent_on", "<", frappe.utils.add_days(until, 1)]], pluck="name")
	out = {}
	parents = feedback.parent_companies()
	for customer in frappe.get_all(feedback.RECIPIENT, filters={"parent": ["in", rounds or [""]], "sent_on": ["is", "set"]}, pluck="customer"):
		customer = feedback.asked_as(customer, parents)
		out[customer] = out.get(customer, 0) + 1
	return out


def _columns(questions):
	col = lambda name, label, kind="Data", width=110, **more: {"fieldname": name, "label": label, "fieldtype": kind, "width": width, **more}
	return [col("who", _("Customer / Answered By"), width=280), col("asked", _("Emailed"), "Int", 80), col("answers", _("Answers"), "Int", 80), col("check", _("To Check"), width=170),
		*(col(f"q{i}", _(q), "Float", precision=1) for i, q in enumerate(questions)), col("average", _("Average"), "Float", 90, precision=1),
		col("on", _("Date"), "Date", 100), col("feedback", _("Quality Feedback"), "Link", 130, options="Quality Feedback"),
		col("comments", _("Comments"), width=400)]
