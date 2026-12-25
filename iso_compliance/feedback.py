# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Customer feedback, once a year per customer (SOP-004, Abdeali 25 Dec 2026).

    prepare_round()   daily, acts once a year: drafts one request per customer, with every contact's address
    send_round()      emails all of them together from the no-reply address, each contact on their own
    send()            the Sales Executive follows up one customer from their own Outlook
    submit()          a contact answers on /customer-feedback, without a login
    on_feedback()     an answer typed into ERPNext counts for the request too
    results()         all answers put together, per contact, per customer and overall

What the open page trusts, and what it does not:
- Each contact's link carries its own 40-character key, made from the site's encryption key,
  so a reminder repeats the same link. Only the key's hash is stored: the database does not
  hold a working link, and the copy of the email on the record has the link taken out.
- The key opens one customer's one request. It shows the items delivered to that customer,
  PO and order numbers, delivery notes, dates and the % delivered: no prices, people or
  other customers.
- It takes one answer, for 60 days. Every wrong, used or expired key gets the same reply.
- The address the link was sent to is known. The address typed on the page is only what the
  person says: both are kept.
- Ratings are checked against the template and comments are kept as plain text."""

import hashlib
import hmac
import json
import time

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import add_days, cint, escape_html, flt, formatdate, getdate, now_datetime, nowdate, strip_html, validate_email_address

from iso_compliance.utils import close_tasks, give_task, holders

DOCTYPE = "Customer Feedback Request"
RECIPIENT = "Customer Feedback Recipient"
NO_REPLY = "noreply@hatimcarbon.com"  # a shared mailbox the sender may Send As
OWN_DOMAIN = "@hatimcarbon.com"
TEMPLATE = "Customer Feedback"
QUESTIONS = ("Product quality", "Delivery on time", "Packing", "Documents", "Response to your queries", "Price")
SALES = "Sales Executive"
ROUND_OWNER = "Business Development Executive"
ROUND_DAYS = 350
SECONDS_BETWEEN = 2  # Exchange Online takes 30 messages a minute from one mailbox
DAYS_AFTER_DELIVERY = 30
LINK_DAYS = 60
MAX_DELIVERIES = 15
MAX_COMMENT = 1000
TOP = 6  # the scale is 1 to 6 (setup/install.py ensure_feedback_scale)
GOOD = 5
LOW = 2


# ------------------------------------------------------------------ what is due


def prepare_round():
	"""Daily, but once a year: a request for every customer delivered to in the last year, the
	first delivery at least 30 days old. Nothing is sent until a person presses Send to All."""
	if frappe.db.exists(DOCTYPE, {"creation": [">=", add_days(nowdate(), -ROUND_DAYS)]}):
		return
	delivered = frappe.get_all("Delivery Note", filters=[["docstatus", "=", 1], ["is_return", "=", 0],
		["is_internal_customer", "=", 0], ["posting_date", ">=", add_days(nowdate(), -365)],
		["posting_date", "<=", add_days(nowdate(), -DAYS_AFTER_DELIVERY)]], pluck="customer", order_by="posting_date asc")
	made = []
	for customer in dict.fromkeys(delivered):
		if frappe.db.get_value("Customer", customer, "disabled"):
			continue
		doc = frappe.new_doc(DOCTYPE)
		doc.customer = customer
		doc.assigned_to = _seller(customer)
		for email in _emails_of(customer):
			doc.append("recipients", {"email": email})
		_fill_deliveries(doc)
		doc.flags.ignore_permissions = True
		doc.insert()
		made.append(doc.name)
	for user in holders(ROUND_OWNER)[:1] if made else []:
		give_task(user, DOCTYPE, made[0], _("Yearly customer feedback: check the addresses of {0} customers, then Send to All").format(len(made)),
			add_days(nowdate(), 7))


def _emails_of(customer):
	"""Every address we have for the customer: its latest Delivery Notes, then its Contacts."""
	from iso_compliance.issues.mail import customer_emails

	used = frappe.get_all("Delivery Note", filters={"customer": customer, "docstatus": 1, "contact_email": ["is", "set"]},
		pluck="contact_email", order_by="posting_date desc", limit=20)
	emails = [e.strip().lower() for e in used] + customer_emails(frappe._dict(customer=customer), limit=20)
	return [e for e in dict.fromkeys(emails) if validate_email_address(e) and not e.endswith(OWN_DOMAIN)]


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
	if doc.status == "Skipped":
		frappe.throw(_("This request is already {0}.").format(_(doc.status)))
	return doc


def _waiting(doc):
	return [r for r in doc.recipients if r.status != "Answered"]


def _table(doc):
	head = "".join(f"<th style='text-align:left;padding:6px;border-bottom:1px solid #999'>{h}</th>"
		for h in (_("Item Group"), _("Item"), _("Your PO"), _("PO Date"), _("Order Delivered")))
	rows = "".join("<tr>" + "".join(f"<td style='padding:6px;border-bottom:1px solid #ddd'>{escape_html(str(v or '–'))}</td>" for v in (
		r.item_group, r.description, r.po_no, r.po_date and formatdate(r.po_date),
		f"{flt(r.per_delivered):.0f}%")) + "</tr>" for r in doc.deliveries)
	return f"<table style='border-collapse:collapse;font-size:13px'><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>"


def _greeting(contact):
	return _("Dear Customer,\n\nThank you for your orders. Once a year we ask how we are doing. "
		"Please rate us on the page below. It takes about a minute and needs no login.\n\nRegards,\n{0}").format(contact)


@frappe.whitelist()
def draft(name):
	from hcc_erp_edits import dispatch

	doc = _open_request(name)
	if not dispatch._is_connected():
		return {"connect_url": dispatch.connect_url(return_to=doc.get_url())}
	return {"to": ", ".join(r.email for r in _waiting(doc)), "table": _table(doc),
		"message": _greeting(frappe.utils.get_fullname(frappe.session.user) + "\nHatim Carbon Co. Pvt. Ltd.")}


@frappe.whitelist(methods=["POST"])
def send(name, message):
	"""One customer, from the sender's own Outlook: the follow-up, or a customer added later."""
	from hcc_erp_edits import dispatch

	doc = _open_request(name)
	if not _waiting(doc):
		frappe.throw(_("No address is waiting for an answer. Add one under Send To."))
	sent = _send_all(doc, dispatch._session(), "me", message)
	return {"sent": sent, "failed": len(_waiting(doc)) - sent}


def _round():
	"""(requests ready to send, customers with no address)."""
	names = frappe.get_all(DOCTYPE, filters={"status": "To Send"}, fields=["name", "customer"], order_by="customer")
	with_email = set(frappe.get_all(RECIPIENT, filters={"parenttype": DOCTYPE, "parent": ["in", [r.name for r in names] or [""]]}, pluck="parent"))
	return [r.name for r in names if r.name in with_email], [r.customer for r in names if r.name not in with_email]


@frappe.whitelist()
def round_status():
	frappe.only_for(("System Manager", "Sales Manager"))
	from hcc_erp_edits import dispatch

	ready, no_email = _round()
	return {"customers": len(ready), "no_email": no_email, "from": NO_REPLY,
		"emails": frappe.db.count(RECIPIENT, {"parenttype": DOCTYPE, "parent": ["in", ready or [""]]}),
		"connect_url": None if dispatch._is_connected() else dispatch.connect_url(return_to="/desk/customer-feedback-request")}


@frappe.whitelist(methods=["POST"])
def send_round():
	"""All customers together. In the background: about two seconds an email."""
	frappe.only_for(("System Manager", "Sales Manager"))
	from hcc_erp_edits import dispatch

	dispatch._session()  # says so now if Outlook is not connected
	frappe.enqueue("iso_compliance.feedback.run_round", queue="long", timeout=3600, job_id="customer_feedback_round", deduplicate=True)


def run_round():
	from hcc_erp_edits import dispatch

	session, sent, failed = dispatch._session(), 0, 0
	for name in _round()[0]:
		doc = frappe.get_doc(DOCTYPE, name)
		if doc.status != "To Send":
			continue  # sent or skipped by someone since the round began
		seller = frappe.db.get_value("User", doc.assigned_to, ["full_name", "email"], as_dict=True) if doc.assigned_to else None
		contact = _("Hatim Carbon Co. Pvt. Ltd.")
		if seller:
			contact += "\n\n" + _("This address is not read. Questions: {0}, {1}").format(seller.full_name, seller.email)
		waiting = len(_waiting(doc))
		done = _send_all(doc, session, NO_REPLY, _greeting(contact), SECONDS_BETWEEN)
		sent, failed = sent + done, failed + waiting - done
		if failed and not sent:
			break  # the no-reply mailbox itself is refused: stop at the first customer
	frappe.publish_realtime("msgprint", _("Customer feedback: {0} emails sent, {1} failed.").format(sent, failed), user=frappe.session.user)


def _send_all(doc, session, mailbox, message, pause=0):
	"""Each contact gets their own email and link. Saved one by one, so a stop halfway never sends twice."""
	_fill_deliveries(doc)  # today's figures
	doc.expires_on = add_days(nowdate(), LINK_DAYS)
	doc.save(ignore_permissions=True)
	sent = 0
	for row in _waiting(doc):
		sent += _send_one(doc, row, session, mailbox, message)
		time.sleep(pause)
	if sent:
		if doc.status == "To Send":
			doc.db_set({"status": "Sent", "sent_on": now_datetime()})
			close_tasks(DOCTYPE, doc.name)
			if doc.assigned_to:
				give_task(doc.assigned_to, DOCTYPE, doc.name, _("Follow up for feedback: {0}").format(doc.customer), add_days(nowdate(), 7))
		frappe.db.commit()  # nosemgrep: the emails have left
	return sent


def _send_one(doc, row, session, mailbox, message):
	from hcc_erp_edits import dispatch

	key = _key(row.name)
	link = f"{frappe.utils.get_url('/customer-feedback')}?key={key}"
	button = f"<p><a href='{link}' style='display:inline-block;padding:12px 20px;background:#1f5d3f;color:#fff;text-decoration:none'>" \
		f"{_('Give feedback')}</a></p><p>{_('The link works until {0}.').format(formatdate(doc.expires_on))}</p>"
	text = escape_html(message).replace("\n", "<br>")
	subject = _("Your feedback on our supplies")
	row.db_set({"status": "Sent", "sent_on": now_datetime(), "key_hash": _hash(key), "error": None})
	frappe.db.commit()  # nosemgrep: before the email leaves, so it is never sent twice
	try:
		base = dispatch._base("me") if mailbox == "me" else f"{dispatch.GRAPH}/users/{mailbox}"
		dispatch._graph(session, "POST", f"{base}/sendMail", json={"message": {
			"subject": subject, "body": {"contentType": "HTML", "content": f"<p>{text}</p>{button}{_table(doc)}"},
			"toRecipients": dispatch._recipients(row.email)}, "saveToSentItems": True})
	except Exception as e:
		row.db_set({"status": "Failed", "error": strip_html(str(e))[:140]})
		frappe.log_error("Customer feedback email not sent", frappe.get_traceback(), DOCTYPE, doc.name)
		frappe.db.commit()  # nosemgrep
		return 0
	frappe.get_doc({"doctype": "Communication", "communication_type": "Communication", "communication_medium": "Email",
		"sent_or_received": "Sent", "subject": subject,
		"sender": frappe.db.get_value("User", frappe.session.user, "email") if mailbox == "me" else mailbox,
		"content": f"<p>{text}</p><p>[{_('personal link, not kept here')}]</p>{_table(doc)}", "recipients": row.email,
		"reference_doctype": DOCTYPE, "reference_name": doc.name, "status": "Linked", "delivery_status": "Sent",
	}).insert(ignore_permissions=True)
	return 1


@frappe.whitelist(methods=["POST"])
def skip(name):
	doc = _open_request(name)
	doc.status = "Skipped"  # its links stop working (find)
	doc.save()


# ------------------------------------------------------------------ the customer's page


def _hash(key):
	return hashlib.sha256(key.encode()).hexdigest()


def _key(row):
	from frappe.utils.password import get_encryption_key

	return hmac.new(get_encryption_key().encode(), f"{RECIPIENT}:{row}".encode(), hashlib.sha256).hexdigest()[:40]


def find(key, for_update=False):
	"""The contact this key belongs to {name, parent, email}, or None. One answer for wrong, used and expired."""
	if not isinstance(key, str) or len(key) != 40:
		return None
	row = frappe.db.get_value(RECIPIENT, {"key_hash": _hash(key), "status": "Sent", "parenttype": DOCTYPE},
		["name", "parent", "email"], as_dict=True, for_update=for_update)
	if row and frappe.db.get_value(DOCTYPE, {"name": row.parent, "status": ["!=", "Skipped"], "expires_on": [">=", nowdate()]}, "name"):
		return row


def questions():
	return [p.parameter for p in frappe.get_doc("Quality Feedback Template", TEMPLATE).parameters]


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60 * 60)
def submit(key=None, answers=None, email=None):
	link = find(key, for_update=True)
	if not link:
		frappe.throw(_("This link has expired or was already used."), frappe.PermissionError)
	try:
		given = json.loads(answers)
		rows = [{"parameter": q, "rating": cint(given[i]["rating"]), "feedback": str(given[i].get("comment") or "").strip()[:MAX_COMMENT]}
			for i, q in enumerate(questions())]
	except (TypeError, ValueError, KeyError, IndexError, AttributeError):
		rows = []
	if not rows or any(not 1 <= r["rating"] <= TOP for r in rows):
		frappe.throw(_("Please rate every line from 1 to {0}.").format(TOP))
	email = validate_email_address(email.strip().lower()) if isinstance(email, str) and len(email) <= 140 else None
	if not email:
		frappe.throw(_("Please enter your email address."))

	low = [r for r in rows if r["rating"] <= LOW]
	customer = frappe.db.get_value(DOCTYPE, link.parent, "customer")
	doc = frappe.get_doc({
		"doctype": "Quality Feedback", "template": TEMPLATE, "document_type": "Customer", "document_name": customer,
		"custom_mode": "Survey", "custom_submitted_by": email, "custom_feedback_request": link.parent,
		"custom_action_required": "Yes" if low else "No",
		"custom_feedback_type": "Complaint" if low else "Positive" if all(r["rating"] >= GOOD for r in rows) else "Suggestion",
		"parameters": [{**r, "rating": str(r["rating"]), "feedback": escape_html(r["feedback"]).replace("\n", "<br>")} for r in rows],
	})
	doc.flags.ignore_permissions = True
	doc.insert()
	frappe.db.set_value(RECIPIENT, link.name, {"status": "Answered", "answered_by": email, "quality_feedback": doc.name})


# ------------------------------------------------------------------ after an answer, from either side


def on_feedback(doc, method=None):
	"""Quality Feedback after_insert: counts for the customer's request; a low rating opens an Issue."""
	if doc.document_type != "Customer":
		return
	name = doc.get("custom_feedback_request") or frappe.db.get_value(DOCTYPE,
		{"customer": doc.document_name, "status": ["!=", "Skipped"], "creation": [">=", add_days(nowdate(), -ROUND_DAYS)]},
		"name", order_by="creation desc")
	if name:
		if not doc.get("custom_feedback_request"):
			doc.db_set("custom_feedback_request", name, update_modified=False)
		# only the first answer writes: a second contact answering seconds later must not wait on this row
		if frappe.db.get_value(DOCTYPE, name, "status") != "Answered":
			frappe.db.set_value(DOCTYPE, name, "status", "Answered")
	# in the background: a problem there must never lose the customer's answer
	frappe.enqueue("iso_compliance.feedback.follow_up", feedback=doc.name, request=name, enqueue_after_commit=True)


def follow_up(feedback, request=None):
	frappe.set_user("Administrator")  # the customer has no login
	frappe.db.commit()  # nosemgrep: start clean, so the lock below sees what another contact's answer just saved
	known = request and frappe.db.get_value(DOCTYPE, request, "issue", for_update=True)
	if request:
		close_tasks(DOCTYPE, request)
	doc = frappe.get_doc("Quality Feedback", feedback)
	low = [r for r in doc.parameters if cint(r.rating) and cint(r.rating) <= LOW]
	if not low:
		return
	lines = "".join(f"<li>{escape_html(r.parameter)}: {cint(r.rating)} of {TOP}. {r.feedback or ''}</li>" for r in low)
	text = f"<p>{_('From Quality Feedback {0}, {1}:').format(doc.name, escape_html(doc.get('custom_submitted_by') or doc.owner))}</p><ul>{lines}</ul>"
	# a second unhappy contact of the same customer joins the Issue that is already open
	if known and frappe.db.get_value("Issue", known, "status") not in (None, "Closed", "Resolved"):
		frappe.get_doc("Issue", known).add_comment("Comment", text)
		return
	issue = frappe.get_doc({"doctype": "Issue", "subject": _("Low feedback rating from {0}").format(doc.document_name)[:140],
		"customer": doc.document_name, "description": text})
	issue.insert(ignore_permissions=True)
	if request:
		frappe.db.set_value(DOCTYPE, request, "issue", issue.name)
	seller = (request and frappe.db.get_value(DOCTYPE, request, "assigned_to")) or _seller(doc.document_name)
	if seller:
		give_task(seller, "Issue", issue.name, _("Low feedback rating: {0}").format(doc.document_name), getdate(add_days(nowdate(), 2)))


# ------------------------------------------------------------------ all answers together


def results(since, until=None):
	"""([{customer, answers: [{...}], ratings: {question: average}, average}], {question: average}, average).
	A customer's contacts are averaged first, so each customer counts once however many of its people answered."""
	until = until or nowdate()
	rows = frappe.get_all("Quality Feedback", filters=[["template", "=", TEMPLATE], ["document_type", "=", "Customer"],
		["creation", ">=", since], ["creation", "<", add_days(until, 1)]],
		fields=["name", "document_name", "creation", "owner", "custom_submitted_by", "custom_mode"], order_by="creation asc")
	given = {}
	for r in frappe.get_all("Quality Feedback Parameter", filters={"parenttype": "Quality Feedback", "parent": ["in", [r.name for r in rows] or [""]]},
			fields=["parent", "parameter", "rating", "feedback"], order_by="idx"):
		given.setdefault(r.parent, []).append(r)
	customers = {}
	for r in rows:
		points = given.get(r.name, [])
		r.ratings = {p.parameter: cint(p.rating) for p in points if cint(p.rating)}
		r.average = _mean(r.ratings.values())
		r.comments = "; ".join(f"{p.parameter}: {strip_html(p.feedback)}" for p in points if strip_html(p.feedback or "").strip())
		customers.setdefault(r.document_name, []).append(r)
	out = [_together({"customer": c, "answers": a}, a) for c, a in customers.items()]
	total = _together({}, out)
	return out, total["ratings"], total["average"]


def _mean(values):
	values = [v for v in values if v]
	return sum(values) / len(values) if values else None


def _together(row, parts):
	names = dict.fromkeys(q for p in parts for q in p["ratings"])
	row["ratings"] = {q: _mean(p["ratings"].get(q) for p in parts) for q in names}
	row["average"] = _mean(p["average"] for p in parts)
	return row
