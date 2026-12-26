# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Customer feedback, twice a year (SOP-004, Abdeali 25 and 26 Dec 2026).

    prepare_round()   daily, acts on 1 June and 1 December: drafts one request per customer, with every contact's address
    send_due_round()  daily: emails them a week later. The very first round is sent by a person.
    send_round()      the same, now: all together from the no-reply address, each contact on their own
    send()            the Sales Executive follows up one customer from their own Outlook
    submit()          a contact answers on /customer-feedback, without a login
    on_feedback()     an answer typed into ERPNext counts for the request too
    results()         all answers put together, per contact, per customer and overall

What the open page trusts, and what it does not:
- Each contact's link carries its own 40-character key, made from the site's encryption key,
  so a reminder repeats the same link. Only the key's hash is stored: the database does not
  hold a working link, and the copy of the email on the record has the link taken out.
- The key opens one customer's one request. Before the first answer it shows that customer's
  totals of the last 12 months: no items, order numbers, prices, people or other customers.
- It works for 30 days. After the first answer it shows no figures, and takes a few more
  answers, each with an email address not used before. Every wrong or expired key gets the same reply.
- The address the link was sent to is known. The address typed on the page is only what the
  person says: both are kept, and one from outside the customer's domains is flagged (results).
- Ratings are checked against the template and comments are kept as plain text."""

import base64
import hashlib
import hmac
import html
import json
import re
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
ROUNDS = ((6, 1), (12, 1))  # month, day: December's answers are in before the January management review
REVIEW_DAYS = 7  # to check addresses and skip customers before the emails go
ROUND_DAYS = 200
ANSWERS_PER_LINK = 5
# a match on one of these says nothing about who the person works for
FREE_MAIL = ("gmail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "hotmail.com", "outlook.com", "live.com", "rediffmail.com", "icloud.com")
SECONDS_BETWEEN = 2  # Exchange Online takes 30 messages a minute from one mailbox
DAYS_AFTER_DELIVERY = 30
LINK_DAYS = 30
GREEN = "#456B33"  # the logo's green
LOGO = "hcc-wordmark.jpg"
MAX_COMMENT = 1000
MAX_ANSWERS = 20000  # characters, all lines together
TOP = 6  # the scale is 1 to 6 (setup/install.py ensure_feedback_scale)
GOOD = 5
LOW = 2


# ------------------------------------------------------------------ what is due


def _round_start():
	"""The latest round date that has come."""
	today = getdate()
	return max(d for d in (today.replace(year=y, month=m, day=n) for y in (today.year - 1, today.year) for m, n in ROUNDS) if d <= today)


def prepare_round():
	"""Daily, acts once a round: a request for every customer delivered to since the round before
	(the first time: in the last year), the delivery at least 30 days old."""
	start = _round_start()
	if frappe.db.exists(DOCTYPE, {"creation": [">=", start]}):
		return
	last = frappe.get_all(DOCTYPE, fields=["creation"], order_by="creation desc", limit=1)
	since = add_days(getdate(last[0].creation), -DAYS_AFTER_DELIVERY) if last else add_days(nowdate(), -365)
	for name in frappe.get_all(DOCTYPE, filters={"status": "To Send"}, pluck="name"):
		frappe.db.set_value(DOCTYPE, name, "status", "Skipped")  # never sent in its own round
	delivered = frappe.get_all("Delivery Note", filters=[["docstatus", "=", 1], ["is_return", "=", 0],
		["is_internal_customer", "=", 0], ["posting_date", ">=", since],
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
	due = add_days(nowdate(), REVIEW_DAYS)
	text = _("Customer feedback: check the addresses of {0} customers and skip any that should not get it. The emails go out on {1}.").format(
		len(made), formatdate(due)) if frappe.db.exists(DOCTYPE, {"sent_on": ["is", "set"]}) else _("Customer feedback: check the addresses of {0} customers, then Send to All.").format(len(made))
	for user in holders(ROUND_OWNER)[:1] if made else []:
		give_task(user, DOCTYPE, made[0], text, due)


def send_due_round():
	"""Daily: the round goes out by itself a week after it was prepared, through the round owner's
	Outlook. Not the first one, which a person checks and sends, and never from a test site."""
	from hcc_erp_edits import dispatch

	start, owner = _round_start(), holders(ROUND_OWNER)[:1]
	if "staging" in frappe.utils.get_url() or not owner or not frappe.db.exists(DOCTYPE, {"sent_on": ["<", start]}):
		return
	ready = _round()[0]
	if not ready or getdate(frappe.db.get_value(DOCTYPE, ready[0], "creation")) > getdate(add_days(nowdate(), -REVIEW_DAYS)):
		return
	frappe.set_user(owner[0])
	try:
		if dispatch._is_connected():
			frappe.enqueue("iso_compliance.feedback.run_round", queue="long", timeout=3600, job_id="customer_feedback_round", deduplicate=True)
	finally:
		frappe.set_user("Administrator")
	# still waiting a day later: Outlook is not connected, or the no-reply mailbox refuses
	if getdate(frappe.db.get_value(DOCTYPE, ready[0], "creation")) < getdate(add_days(nowdate(), -REVIEW_DAYS)):
		give_task(owner[0], DOCTYPE, ready[0], _("Customer feedback emails could not be sent. Open the list and press Send to All to see why."), nowdate())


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


def _plain(description):
	"""The item's description on one line: each paragraph kept apart, no HTML."""
	text = strip_html(re.sub(r"</(p|div|li|h\d)>|<br[^>]*>", "\n", description or ""))
	lines = [" ".join(line.split()) for line in html.unescape(text).splitlines()]
	text = " · ".join(line for line in lines if line)
	return text if len(text) <= 140 else text[:139].rsplit(" ", 1)[0].rstrip(" ·,") + "…"


def _fill_deliveries(doc):
	"""Everything delivered to the customer in the last year: the item, quantity, their PO, our order and how much of it is delivered."""
	notes = frappe.get_all("Delivery Note", filters={"customer": doc.customer, "docstatus": 1, "is_return": 0,
		"posting_date": [">=", add_days(nowdate(), -365)]}, fields=["name", "posting_date"],
		order_by="posting_date desc, creation desc")
	doc.set("deliveries", [])
	for note in notes:
		lines = {}
		for item in frappe.get_all("Delivery Note Item", filters={"parent": note.name},
				fields=["item_code", "item_group", "item_name", "description", "qty", "uom", "against_sales_order"], order_by="idx"):
			key = (item.item_code, item.uom, item.against_sales_order)
			if key in lines:
				lines[key].qty += item.qty
				continue
			order = item.against_sales_order
			so = order and frappe.db.get_value("Sales Order", order, ["po_no", "po_date", "per_delivered"], as_dict=True) or frappe._dict()
			lines[key] = doc.append("deliveries", {"item_code": item.item_code, "item_group": item.item_group,
				"description": _plain(item.description) or item.item_name, "qty": item.qty, "uom": item.uom,
				"sales_order": order, "po_no": so.po_no, "po_date": so.po_date, "per_delivered": so.per_delivered,
				"delivery_note": note.name, "delivery_date": note.posting_date})


def summary(doc):
	"""The customer's year in numbers, for the email and the page: totals and quantity per item group."""
	groups = {}
	for r in doc.deliveries:
		group = re.sub(r"\s*\[.*?\]| FG\b", "", r.item_group or "") or _("Other")
		groups[(group, r.uom)] = groups.get((group, r.uom), 0) + flt(r.qty)
	most = max(groups.values(), default=0) or 1
	totals = [(sum(groups.values()), _("item delivered"), _("items delivered")),
		(len({r.delivery_note for r in doc.deliveries}), _("delivery"), _("deliveries")),
		(len({r.sales_order for r in doc.deliveries if r.sales_order}), _("order"), _("orders")),
		(len({r.item_code for r in doc.deliveries}), _("product"), _("different products"))]
	return frappe._dict(
		customer=re.sub(r" - \d+$", "", doc.customer),  # "Tata Steel Limited - 1" is our own numbering
		totals=[(number(n), one if n == 1 else many) for n, one, many in totals if n],
		groups=[frappe._dict(name=g, qty=number(q), uom=uom, width=max(2, round(100 * q / most)))
			for (g, uom), q in sorted(groups.items(), key=lambda x: -x[1])])


def number(value):
	return f"{flt(value):,.2f}".rstrip("0").rstrip(".")


# ------------------------------------------------------------------ sending it


def _open_request(name):
	doc = frappe.get_doc(DOCTYPE, name)
	doc.check_permission("write")
	if doc.status == "Skipped":
		frappe.throw(_("This request is already {0}.").format(_(doc.status)))
	return doc


def _waiting(doc):
	return [r for r in doc.recipients if r.status != "Answered"]


def _totals(year):
	"""The customer's year, as email HTML: tables and inline styles, because Outlook knows little else."""
	if not year.totals:
		return ""
	cells = "".join(f"<td width='{100 // len(year.totals)}%' valign='top' style='padding:16px 8px;text-align:center'>"
		f"<div style='font-size:24px;line-height:30px;font-weight:bold;color:{GREEN}'>{n}</div>"
		f"<div style='font-size:13px;line-height:18px;color:#5b6157'>{label}</div></td>" for n, label in year.totals)
	return f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0' bgcolor='#eef3ea'><tr>{cells}</tr></table>"


def _groups(year):
	"""Quantity per item group, the largest six."""
	bars = "".join(f"<tr><td style='padding:8px 0 2px;font-size:14px'>{escape_html(g.name)}</td>"
		f"<td align='right' style='padding:8px 0 2px;font-size:14px;font-weight:bold;white-space:nowrap'>{g.qty} {escape_html(g.uom or '')}</td></tr>"
		f"<tr><td colspan='2'><table role='presentation' width='{g.width}%' cellpadding='0' cellspacing='0'><tr>"
		f"<td bgcolor='{GREEN}' height='6' style='height:6px;font-size:1px;line-height:6px'>&nbsp;</td></tr></table></td></tr>" for g in year.groups[:6])
	return f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0'>{bars}</table>" if bars else ""


def _email(doc, message, link):
	"""The branded email. A number under the first question opens the page with that rating already chosen; nothing is sent until they press Send."""
	year, first = summary(doc), questions()[0]
	link = escape_html(link)
	scale = "".join(f"<td width='{100 // TOP}%' style='padding:0 3px'><a href='{link}&amp;r={n}' style='display:block;padding:12px 0;border:1px solid {GREEN};"
		f"color:{GREEN};font-size:17px;font-weight:bold;text-align:center;text-decoration:none'>{n}</a></td>" for n in range(1, TOP + 1))
	totals = f"<tr><td style='padding:16px 28px 8px'><div style='padding-bottom:10px;font-size:18px;font-weight:bold'>{_('Your last 12 months with us')}</div>{_totals(year)}</td></tr>" \
		if year.totals else ""
	groups = f"<tr><td style='padding:0 28px 28px'><div style='font-size:18px;font-weight:bold'>{_('What we delivered')}</div>{_groups(year)}</td></tr>" if year.totals else ""
	return f"""<table role='presentation' width='100%' cellpadding='0' cellspacing='0' bgcolor='#f6f7f5'><tr><td align='center' style='padding:24px 8px'>
<table role='presentation' width='600' cellpadding='0' cellspacing='0' bgcolor='#ffffff' style='width:100%;max-width:600px;font-family:Segoe UI,Arial,sans-serif;font-size:16px;line-height:24px;color:#1f211d'>
<tr><td style='padding:20px 28px'><img src='cid:logo' width='206' height='60' alt='Hatim Carbon Company Private Limited' style='display:block;border:0'></td></tr>
<tr><td bgcolor='{GREEN}' style='padding:28px;color:#ffffff'><div style='font-size:28px;line-height:34px;font-weight:bold'>{_("How did we do?")}</div>
<div style='padding-top:6px'>{escape_html(year.customer)}</div></td></tr>
<tr><td style='padding:24px 28px 8px'>{escape_html(message).replace(chr(10), "<br>")}</td></tr>
{totals}<tr><td style='padding:16px 28px 0'><div style='font-size:18px;font-weight:bold'>{_(first)}</div><div style='padding-bottom:10px;font-size:14px;color:#5b6157'>{_("Tap a number to start. 1 is poor, {0} is excellent.").format(TOP)}</div>
<table role='presentation' width='100%' cellpadding='0' cellspacing='0'><tr>{scale}</tr></table></td></tr>
<tr><td style='padding:20px 28px 28px'><table role='presentation' cellpadding='0' cellspacing='0'><tr><td bgcolor='{GREEN}'><a href='{link}' style='display:inline-block;padding:14px 28px;color:#ffffff;font-weight:bold;text-decoration:none'>{_("Give feedback")}</a></td></tr></table></td></tr>
{groups}<tr><td bgcolor='#2b2b28' style='padding:18px 28px;font-size:13px;line-height:20px;color:#ffffff'>Hatim Carbon Co. Pvt. Ltd.<br>{_("This link is for your company only and works until {0}.").format(formatdate(doc.expires_on))}</td></tr>
</table></td></tr></table>"""


def _logo():
	"""Sent inside the email: Outlook blocks pictures that it would have to fetch."""
	with open(frappe.get_app_path("iso_compliance", "public", "images", LOGO), "rb") as f:
		content = base64.b64encode(f.read()).decode()
	return {"@odata.type": "#microsoft.graph.fileAttachment", "name": LOGO, "contentType": "image/jpeg",
		"contentBytes": content, "contentId": "logo", "isInline": True}


def _greeting(contact):
	return _("Dear Customer,\n\nThank you for your orders. Twice a year we ask how we are doing. "
		"Please rate us below. It takes about a minute and needs no login.\n\nRegards,\n{0}").format(contact)


@frappe.whitelist()
def draft(name):
	from hcc_erp_edits import dispatch

	doc = _open_request(name)
	if not dispatch._is_connected():
		return {"connect_url": dispatch.connect_url(return_to=doc.get_url())}
	year = summary(doc)
	return {"to": ", ".join(r.email for r in _waiting(doc)), "table": _totals(year) + _groups(year),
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

	key, year = _key(row.name), summary(doc)
	link = f"{frappe.utils.get_url('/customer-feedback')}?key={key}"
	subject = _("Your feedback on our supplies")
	row.db_set({"status": "Sent", "sent_on": now_datetime(), "key_hash": _hash(key), "error": None})
	frappe.db.commit()  # nosemgrep: before the email leaves, so it is never sent twice
	try:
		base = dispatch._base("me") if mailbox == "me" else f"{dispatch.GRAPH}/users/{mailbox}"
		dispatch._graph(session, "POST", f"{base}/sendMail", json={"message": {
			"subject": subject, "body": {"contentType": "HTML", "content": _email(doc, message, link)},
			"toRecipients": dispatch._recipients(row.email), "attachments": [_logo()]}, "saveToSentItems": True})
	except Exception as e:
		row.db_set({"status": "Failed", "error": strip_html(str(e))[:140]})
		frappe.log_error("Customer feedback email not sent", frappe.get_traceback(), DOCTYPE, doc.name)
		frappe.db.commit()  # nosemgrep
		return 0
	frappe.get_doc({"doctype": "Communication", "communication_type": "Communication", "communication_medium": "Email",
		"sent_or_received": "Sent", "subject": subject,
		"sender": frappe.db.get_value("User", frappe.session.user, "email") if mailbox == "me" else mailbox,
		"content": f"<p>{escape_html(message).replace(chr(10), '<br>')}</p><p>[{_('personal link, not kept here')}]</p>{_totals(year)}{_groups(year)}", "recipients": row.email,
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
	"""The contact this key belongs to {name, parent, email, status, answers}, or None. One answer for wrong and expired."""
	if not isinstance(key, str) or len(key) != 40:
		return None
	row = frappe.db.get_value(RECIPIENT, {"key_hash": _hash(key), "status": ["in", ["Sent", "Answered"]], "parenttype": DOCTYPE},
		["name", "parent", "email", "status", "answers"], as_dict=True, for_update=for_update)
	if row and frappe.db.get_value(DOCTYPE, {"name": row.parent, "status": ["!=", "Skipped"], "expires_on": [">=", nowdate()]}, "name"):
		return row


def questions():
	return [p.parameter for p in frappe.get_doc("Quality Feedback Template", TEMPLATE).parameters]


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60 * 60)
def submit(key=None, answers=None, email=None):
	link = find(key, for_update=True)
	if not link or cint(link.answers) >= ANSWERS_PER_LINK:
		frappe.throw(_("This link no longer works."), frappe.PermissionError)
	try:
		given = json.loads(answers) if len(answers) <= MAX_ANSWERS else None
		rows = [{"parameter": q, "rating": cint(given[i]["rating"]), "feedback": str(given[i].get("comment") or "").strip()[:MAX_COMMENT]}
			for i, q in enumerate(questions())]
	except (TypeError, ValueError, KeyError, IndexError, AttributeError):
		rows = []
	if not rows or any(not 1 <= r["rating"] <= TOP for r in rows):
		frappe.throw(_("Please rate every line from 1 to {0}.").format(TOP))
	email = validate_email_address(email.strip().lower()) if isinstance(email, str) and len(email) <= 140 else None
	if not email:
		frappe.throw(_("Please enter your email address."))
	if frappe.db.exists("Quality Feedback", {"custom_feedback_request": link.parent, "custom_submitted_by": email}):
		frappe.throw(_("We already have feedback from {0}. Please use another email address.").format(escape_html(email)))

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
	first = {} if link.status == "Answered" else {"status": "Answered", "answered_by": email, "quality_feedback": doc.name}
	frappe.db.set_value(RECIPIENT, link.name, {**first, "answers": cint(link.answers) + 1})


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
	A customer's contacts are averaged first, so each customer counts once however many of its people answered.
	An answer from an email outside the customer's own domains counts, with other_domain set."""
	until = until or nowdate()
	rows = frappe.get_all("Quality Feedback", filters=[["template", "=", TEMPLATE], ["document_type", "=", "Customer"],
		["creation", ">=", since], ["creation", "<", add_days(until, 1)]],
		fields=["name", "document_name", "creation", "owner", "custom_submitted_by", "custom_mode", "custom_feedback_request"], order_by="creation asc")
	given = {}
	for r in frappe.get_all("Quality Feedback Parameter", filters={"parenttype": "Quality Feedback", "parent": ["in", [r.name for r in rows] or [""]]},
			fields=["parent", "parameter", "rating", "feedback"], order_by="idx"):
		given.setdefault(r.parent, []).append(r)
	invited = {}
	for r in frappe.get_all(RECIPIENT, filters={"parenttype": DOCTYPE, "parent": ["in", [r.custom_feedback_request for r in rows if r.custom_feedback_request] or [""]]},
			fields=["parent", "email"]):
		invited.setdefault(r.parent, []).append(r.email)
	customers = {}
	for r in rows:
		r.other_domain = _other_domain(r.custom_submitted_by, invited.get(r.custom_feedback_request))
		points = given.get(r.name, [])
		r.ratings = {p.parameter: cint(p.rating) for p in points if cint(p.rating)}
		r.average = _mean(r.ratings.values())
		r.comments = "; ".join(f"{p.parameter}: {strip_html(p.feedback)}" for p in points if strip_html(p.feedback or "").strip())
		customers.setdefault(r.document_name, []).append(r)
	out = [_together({"customer": c, "answers": a}, a) for c, a in customers.items()]
	total = _together({}, out)
	return out, total["ratings"], total["average"]


def _other_domain(email, invited):
	"""True where the email typed on the page is not one we wrote to, nor from the same company's domain."""
	if not email or not invited or email.lower() in [e.lower() for e in invited]:
		return False
	domain = email.rsplit("@", 1)[-1].lower()
	return domain in FREE_MAIL or domain not in {e.rsplit("@", 1)[-1].lower() for e in invited}


def _mean(values):
	values = [v for v in values if v]
	return sum(values) / len(values) if values else None


def _together(row, parts):
	names = dict.fromkeys(q for p in parts for q in p["ratings"])
	row["ratings"] = {q: _mean(p["ratings"].get(q) for p in parts) for q in names}
	row["average"] = _mean(p["average"] for p in parts)
	return row
