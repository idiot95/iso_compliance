# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Customer feedback, once a year per customer (SOP-004, Abdeali 25 Dec 2026).

    create_due_requests()  daily: drafts the requests that fall due, a few a day
    send()                 the Sales Executive sends it from their own Outlook
    submit()               the customer answers on /customer-feedback, without a login
    on_feedback()          an answer typed into ERPNext closes the request too

What the open page trusts, and what it does not:
- The link carries a 40-character random key. Only its hash is stored, so the database
  does not hold a working link; the copy of the email on the record has the link taken out.
- The key opens one customer's one request. It shows the items delivered to that customer,
  PO and order numbers, delivery notes, dates and the % delivered: no prices, people or
  other customers.
- It works once, for 60 days. A new send makes a new key and ends the old one.
- Every wrong, used or expired key gets the same answer.
- Ratings are checked against the template and comments are kept as plain text."""

import hashlib
import json

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import add_days, cint, escape_html, flt, formatdate, getdate, now_datetime, nowdate, strip_html

from iso_compliance.utils import close_tasks, give_task, holders

DOCTYPE = "Customer Feedback Request"
TEMPLATE = "Customer Feedback"
QUESTIONS = ("Product quality", "Delivery on time", "Packing", "Documents", "Response to your queries", "Price")
SALES = "Sales Executive"
PER_DAY = 3
DAYS_AFTER_DELIVERY = 30
LINK_DAYS = 60
MAX_DELIVERIES = 15
MAX_COMMENT = 1000
TOP = 6  # the scale is 1 to 6 (setup/install.py ensure_feedback_scale)
GOOD = 5
LOW = 2


# ------------------------------------------------------------------ what is due


def create_due_requests():
	"""Daily. A customer delivered to in the last year, the first delivery at least 30 days
	old, and not asked in the last year. A few a day, so the work and the answers spread."""
	year_ago = add_days(nowdate(), -365)
	asked = set(frappe.get_all(DOCTYPE, filters={"creation": [">=", year_ago]}, pluck="customer"))
	delivered = frappe.get_all("Delivery Note", filters=[["docstatus", "=", 1], ["is_return", "=", 0],
		["is_internal_customer", "=", 0], ["posting_date", ">=", year_ago],
		["posting_date", "<=", add_days(nowdate(), -DAYS_AFTER_DELIVERY)]], pluck="customer", order_by="posting_date asc")
	due = [c for c in dict.fromkeys(delivered) if c not in asked and not frappe.db.get_value("Customer", c, "disabled")]
	for customer in due[:PER_DAY]:
		doc = frappe.new_doc(DOCTYPE)
		doc.customer = customer
		doc.email = _email_of(customer)
		doc.assigned_to = _seller(customer)
		_fill_deliveries(doc)
		doc.flags.ignore_permissions = True
		doc.insert()
		if doc.assigned_to:
			give_task(doc.assigned_to, DOCTYPE, doc.name, _("Ask for feedback: {0}").format(customer), add_days(nowdate(), 7))


def _email_of(customer):
	from iso_compliance.issues.mail import customer_emails

	used = frappe.get_all("Delivery Note", filters={"customer": customer, "docstatus": 1, "contact_email": ["is", "set"]},
		pluck="contact_email", order_by="posting_date desc", limit=1)
	return (used or customer_emails(frappe._dict(customer=customer)) or [None])[0]


def _seller(customer):
	"""Who made the customer's latest order, if a Sales Executive; else the one with the fewest requests waiting."""
	sellers = holders(SALES)
	last = frappe.get_all("Sales Order", filters={"customer": customer, "docstatus": 1}, pluck="owner",
		order_by="transaction_date desc", limit=1)
	if last and last[0] in sellers:
		return last[0]
	return min(sellers, key=lambda u: frappe.db.count(DOCTYPE, {"assigned_to": u, "status": "To Send"})) if sellers else None


def _fill_deliveries(doc):
	"""What was delivered to the customer lately: the item, their PO, our order and how much of it is delivered."""
	notes = frappe.get_all("Delivery Note", filters={"customer": doc.customer, "docstatus": 1, "is_return": 0,
		"posting_date": [">=", add_days(nowdate(), -365)]}, fields=["name", "posting_date"],
		order_by="posting_date desc, creation desc", limit=MAX_DELIVERIES)
	doc.set("deliveries", [])
	for note in notes:
		seen = set()
		for item in frappe.get_all("Delivery Note Item", filters={"parent": note.name, "against_sales_order": ["is", "set"]},
				fields=["item_code", "item_group", "item_name", "description", "against_sales_order"], order_by="idx"):
			order = item.against_sales_order
			if (item.item_code, order) in seen or len(doc.deliveries) >= MAX_DELIVERIES:
				continue
			seen.add((item.item_code, order))
			so = frappe.db.get_value("Sales Order", order, ["po_no", "po_date", "per_delivered"], as_dict=True)
			text = " ".join(strip_html(item.description or "").split()) or item.item_name
			doc.append("deliveries", {"item_group": item.item_group, "description": text[:140], "sales_order": order, "po_no": so.po_no, "po_date": so.po_date,
				"per_delivered": so.per_delivered, "delivery_note": note.name, "delivery_date": note.posting_date})


# ------------------------------------------------------------------ sending it


def _open_request(name):
	doc = frappe.get_doc(DOCTYPE, name)
	doc.check_permission("write")
	if doc.status in ("Answered", "Skipped"):
		frappe.throw(_("This request is already {0}.").format(_(doc.status)))
	return doc


def _table(doc):
	head = "".join(f"<th style='text-align:left;padding:6px;border-bottom:1px solid #999'>{h}</th>"
		for h in (_("Item Group"), _("Item"), _("Your PO"), _("PO Date"), _("Order Delivered")))
	rows = "".join("<tr>" + "".join(f"<td style='padding:6px;border-bottom:1px solid #ddd'>{escape_html(str(v or '–'))}</td>" for v in (
		r.item_group, r.description, r.po_no, r.po_date and formatdate(r.po_date),
		f"{flt(r.per_delivered):.0f}%")) + "</tr>" for r in doc.deliveries)
	return f"<table style='border-collapse:collapse;font-size:13px'><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>"


@frappe.whitelist()
def draft(name):
	from hcc_erp_edits import dispatch

	doc = _open_request(name)
	if not dispatch._is_connected():
		return {"connect_url": dispatch.connect_url(return_to=doc.get_url())}
	_fill_deliveries(doc)  # today's figures
	doc.save()
	return {"to": doc.email, "table": _table(doc), "message": _(
		"Dear Customer,\n\nThank you for your orders. Once a year we ask how we are doing. "
		"Please rate us on the page below. It takes about a minute and needs no login.\n\nRegards,\n{0}\nHatim Carbon Co. Pvt. Ltd."
	).format(frappe.utils.get_fullname(frappe.session.user))}


@frappe.whitelist(methods=["POST"])
def send(name, to, message):
	from hcc_erp_edits import dispatch

	doc = _open_request(name)
	recipients = dispatch._recipients(to)
	if not recipients:
		frappe.throw(_("Enter the customer's email address."))
	key = frappe.generate_hash(length=40)
	doc.update({"email": to, "status": "Sent", "sent_on": now_datetime(), "expires_on": add_days(nowdate(), LINK_DAYS),
		"key_hash": _hash(key)})
	doc.save()

	link = f"{frappe.utils.get_url('/customer-feedback')}?key={key}"
	button = f"<p><a href='{link}' style='display:inline-block;padding:12px 20px;background:#1f5d3f;color:#fff;text-decoration:none'>" \
		f"{_('Give feedback')}</a></p><p>{_('The link works until {0}.').format(formatdate(doc.expires_on))}</p>"
	text = escape_html(message).replace("\n", "<br>")
	subject = _("Your feedback on our supplies")
	frappe.get_doc({"doctype": "Communication", "communication_type": "Communication", "communication_medium": "Email",
		"sent_or_received": "Sent", "subject": subject, "sender": frappe.db.get_value("User", frappe.session.user, "email"),
		"content": f"<p>{text}</p><p>[{_('personal link, not kept here')}]</p>{_table(doc)}", "recipients": to,
		"reference_doctype": DOCTYPE, "reference_name": doc.name, "status": "Linked", "delivery_status": "Sent",
	}).insert(ignore_permissions=True)

	# last: nothing after it can fail and undo the link the customer has received
	session = dispatch._session()
	dispatch._graph(session, "POST", f"{dispatch._base('me')}/sendMail", json={"message": {
		"subject": subject, "body": {"contentType": "HTML", "content": f"<p>{text}</p>{button}{_table(doc)}"},
		"toRecipients": recipients}, "saveToSentItems": True})


@frappe.whitelist(methods=["POST"])
def skip(name):
	doc = _open_request(name)
	doc.update({"status": "Skipped", "key_hash": None})
	doc.save()


# ------------------------------------------------------------------ the customer's page


def _hash(key):
	return hashlib.sha256(key.encode()).hexdigest()


def find(key, for_update=False):
	"""The open request this key belongs to, or None. One answer for wrong, used and expired."""
	if not isinstance(key, str) or len(key) != 40:
		return None
	return frappe.db.get_value(DOCTYPE, {"key_hash": _hash(key), "status": "Sent", "expires_on": [">=", nowdate()]},
		"name", for_update=for_update)


def questions():
	return [p.parameter for p in frappe.get_doc("Quality Feedback Template", TEMPLATE).parameters]


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60 * 60)
def submit(key=None, answers=None):
	name = find(key, for_update=True)
	if not name:
		frappe.throw(_("This link has expired or was already used."), frappe.PermissionError)
	try:
		given = json.loads(answers)
		rows = [{"parameter": q, "rating": cint(given[i]["rating"]), "feedback": str(given[i].get("comment") or "").strip()[:MAX_COMMENT]}
			for i, q in enumerate(questions())]
	except (TypeError, ValueError, KeyError, IndexError, AttributeError):
		rows = []
	if not rows or any(not 1 <= r["rating"] <= TOP for r in rows):
		frappe.throw(_("Please rate every line from 1 to {0}.").format(TOP))

	low = [r for r in rows if r["rating"] <= LOW]
	customer = frappe.db.get_value(DOCTYPE, name, "customer")
	doc = frappe.get_doc({
		"doctype": "Quality Feedback", "template": TEMPLATE, "document_type": "Customer", "document_name": customer,
		"custom_mode": "Survey", "custom_action_required": "Yes" if low else "No",
		"custom_feedback_type": "Complaint" if low else "Positive" if all(r["rating"] >= GOOD for r in rows) else "Suggestion",
		"parameters": [{**r, "rating": str(r["rating"]), "feedback": escape_html(r["feedback"]).replace("\n", "<br>")} for r in rows],
	})
	doc.flags.ignore_permissions = True
	doc.flags.feedback_request = name
	doc.insert()


# ------------------------------------------------------------------ after an answer, from either side


def on_feedback(doc, method=None):
	"""Quality Feedback after_insert: closes the customer's request; a low rating opens an Issue."""
	if doc.document_type != "Customer":
		return
	name = doc.flags.feedback_request or frappe.db.get_value(DOCTYPE,
		{"customer": doc.document_name, "status": ["in", ["To Send", "Sent"]]}, "name", order_by="creation desc")
	if name:
		frappe.db.set_value(DOCTYPE, name, {"status": "Answered", "quality_feedback": doc.name, "key_hash": None})
	# in the background: a problem there must never lose the customer's answer
	frappe.enqueue("iso_compliance.feedback.follow_up", feedback=doc.name, request=name, enqueue_after_commit=True)


def follow_up(feedback, request=None):
	frappe.set_user("Administrator")  # the customer has no login
	if request:
		close_tasks(DOCTYPE, request)
	doc = frappe.get_doc("Quality Feedback", feedback)
	low = [r for r in doc.parameters if cint(r.rating) and cint(r.rating) <= LOW]
	if not low:
		return
	lines = "".join(f"<li>{escape_html(r.parameter)}: {cint(r.rating)} of {TOP}. {r.feedback or ''}</li>" for r in low)
	issue = frappe.get_doc({"doctype": "Issue", "subject": _("Low feedback rating from {0}").format(doc.document_name)[:140],
		"customer": doc.document_name, "description": f"<p>{_('From Quality Feedback {0}:').format(doc.name)}</p><ul>{lines}</ul>"})
	issue.insert(ignore_permissions=True)
	seller = (request and frappe.db.get_value(DOCTYPE, request, "assigned_to")) or _seller(doc.document_name)
	if seller:
		give_task(seller, "Issue", issue.name, _("Low feedback rating: {0}").format(doc.document_name), getdate(add_days(nowdate(), 2)))
