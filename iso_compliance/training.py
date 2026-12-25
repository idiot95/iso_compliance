# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""The training calendar on My Work (SOP-003, Abdeali 25 Dec 2026).

The calendar is the list of Training Events. Each Scheduled one, planned or ad hoc,
becomes a task for the Business Development Executive two weeks before it starts,
and stays until the event is marked Completed or Cancelled."""

import frappe
from frappe import _
from frappe.utils import add_days, getdate, nowdate

from iso_compliance.utils import close_tasks, give_task, holders

BDE = "Business Development Executive"
DAYS_BEFORE = 14


def _in_window(event):
	return event.event_status == "Scheduled" and event.docstatus < 2 \
		and getdate(event.start_time) <= getdate(add_days(nowdate(), DAYS_BEFORE))


def _give(event):
	for user in holders(BDE)[:1]:
		give_task(user, "Training Event", event.name, _("Run the training and mark attendance: {0}").format(event.event_name),
			getdate(event.start_time))


def assign_due():
	"""Daily."""
	for event in frappe.get_all("Training Event", filters={"event_status": "Scheduled", "docstatus": ["<", 2],
			"start_time": ["<", add_days(nowdate(), DAYS_BEFORE + 1)]},
			fields=["name", "event_name", "event_status", "docstatus", "start_time"]):
		_give(event)


def on_change(doc, method=None):
	"""An ad hoc training entered for this week is on My Work at once; a finished one leaves it."""
	if _in_window(doc):
		_give(doc)
	elif doc.event_status != "Scheduled" or doc.docstatus == 2:
		close_tasks("Training Event", doc.name)
