# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Customer feedback in rounds (SOP-004, Abdeali 25 and 26 Dec 2026).

A Customer Feedback Request is one round: its send date, its questions, its email, and one
row per contact of every customer supplied to since the round before. Customers with
the same Parent Company (Adani, Suzlon) are asked as one, and an address gets one email.

    run_due()       daily at 10: fills a round's list a week before its date, reminds the day before, sends on the day.
                    The very first round is sent by a person.
    fill()          the customers supplied to since the last round that was sent, with every contact's address
    schedule(), send(), stop(), resume()   the wizard's buttons. An ad hoc round says what happens to the next planned one.
    remind()        one more email to a contact that has not answered
    enter_answer()  an answer taken by phone, typed in by the Sales Executive
    submit()        a contact answers on /customer-feedback, without a login
    on_feedback()   an answer typed into ERPNext as Quality Feedback counts too
    results()       all answers put together, per contact, per customer and overall

The emails go through ERPNext's own Email Queue, from the Email Account of the shared no-reply
mailbox. A contact's row and its queued email are saved together, so nobody is emailed twice.
Once a round is sending, its rows are written only here, never by the form: a form left open
cannot undo an answer that arrived meanwhile.

What the open page trusts, and what it does not:
- Each contact's link carries its own 40-character key, made from the site's encryption key,
  so a reminder repeats the same link. Only the key's hash is stored, and the Email Queue
  blanks the email's text once it is sent, so the database holds no working link after that.
- The key opens one customer in one round. Before the first answer it shows that customer's
  totals: no items, order numbers, prices, people or other customers.
- It works for 30 days. After the first answer it shows no figures, and takes a few more
  answers, each with an email address not used before. Every wrong or expired key gets the same reply.
- The address the link was sent to is known. The address typed on the page is only what the
  person says: both are kept, and one from outside the customer's domains is flagged (results).
- Answers are checked against the round's questions and text is kept as plain text."""

import hashlib
import hmac
import json
import re

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import (
	add_days,
	add_months,
	add_to_date,
	cint,
	escape_html,
	flt,
	formatdate,
	getdate,
	now_datetime,
	nowdate,
	strip_html,
	validate_email_address,
)

from iso_compliance.utils import close_tasks, give_task, holders

DOCTYPE = "Customer Feedback Request"
RECIPIENT = "Customer Feedback Recipient"
NO_REPLY = "noreply@hatimcarbon.com"  # the shared mailbox; its Email Account in ERPNext sends the emails
OWN_DOMAIN = "@hatimcarbon.com"
TEMPLATE = "Customer Feedback"
QUESTIONS = ("Product quality", "Delivery on time", "Packing", "Documents", "Response to your queries", "Price")
SALES = "Sales Executive"
ROUND_OWNER = "Business Development Executive"
MANAGERS = ("System Manager", "Sales Manager")
FIRST_ROUND = "2026-12-08"  # 8 June and 8 December: December's answers are in before the January management review
REPEAT = {"Every 3 months": 3, "Every 4 months": 4, "Every 6 months": 6, "Every 12 months": 12}
OPEN = ("Draft", "Scheduled")
ASKED = ("Sending", "Paused", "Sent")
REVIEW_DAYS = 7  # to check addresses and untick customers before the emails go
ROUND_DAYS = 200
ANSWERS_PER_LINK = 5
# a match on one of these says nothing about who the person works for
FREE_MAIL = ("gmail.com", "yahoo.com", "yahoo.co.in", "yahoo.in", "hotmail.com", "outlook.com", "live.com", "rediffmail.com", "icloud.com")
BATCH, BATCH_MINUTES = 25, 5  # Exchange Online takes 30 messages a minute from one mailbox
LINK_DAYS = 30
FOLLOW_UP_DAYS = 7  # between two emails to one address
GREEN = "#456B33"  # the logo's green
LOGO = "hcc-wordmark.jpg"
MAX_COMMENT = 1000
MAX_ANSWERS = 40000  # characters, all lines together
TOP = 6  # the scale is 1 to 6 (setup/install.py ensure_feedback_scale)
GOOD = 5
LOW = 2


# ------------------------------------------------------------------ who is asked, and when


def _last_round(doc):
	"""The round sent before this one, planned or ad hoc."""
	last = frappe.get_all(DOCTYPE, filters={"status": ["in", ASKED], "name": ["!=", doc.name or ""]},
		fields=["name", "supplied_until"], order_by="supplied_until desc, sent_on desc", limit=1)
	return last[0] if last else None


def is_stale(doc):
	"""True where another round went out after this list was made."""
	last = _last_round(doc)
	return bool(last and doc.supplied_until and getdate(last.supplied_until) != getdate(doc.supplied_from))


def fill(doc):
	"""Every customer supplied to since the last round, up to yesterday (the first time: in a year).
	Customers with the same Parent Company are asked as one. An address is in the list once, whoever it buys for.
	What was already ticked, assigned or added for a customer that is still in the list stays."""
	last = _last_round(doc)
	until = add_days(nowdate(), -1)
	doc.supplied_from, doc.supplied_until = last.supplied_until if last else add_days(until, -365), until
	parents = parent_companies()
	kept, companies = {}, {}
	for row in doc.recipients:
		kept.setdefault(asked_as(row.customer, parents), {})[(row.email or "").lower()] = row
	for customer in supplied(doc.supplied_from, doc.supplied_until):
		companies.setdefault(asked_as(customer, parents), []).append(customer)
	doc.set("recipients", [])
	taken, recent = set(), emailed_lately(doc.name)
	for company, members in sorted(companies.items()):
		mine = kept.get(company, {})
		seller = next((r.assigned_to for r in mine.values() if r.assigned_to), None) or _seller(members, doc)
		of = {e: r.customer for e, r in mine.items() if e and r.customer in members}
		for customer in members:
			for email in _emails_of(customer):
				of.setdefault(email, customer)
		about = _about(company, members, doc, parents)
		for email in [e for e in of if e not in taken] or [""]:
			old = mine.get(email)
			taken.add(email)
			doc.append("recipients", {"company": company, "customer": of.get(email) or members[0], "email": email, "assigned_to": seller, **about,
				"send": old.send if old else int((not mine or any(r.send for r in mine.values())) and email not in recent)})


def parent_companies():
	"""{customer: its Parent Company}, for those that have one."""
	return dict(frappe.get_all("Customer", filters={"custom_parent_company": ["is", "set"]}, fields=["name", "custom_parent_company"], as_list=True))


def asked_as(customer, parents=None):
	"""Its Parent Company, else its own name. "Tata Steel Limited - 1" is our own numbering of the same company."""
	return (parent_companies() if parents is None else parents).get(customer) or re.sub(r" - \d+$", "", customer)


def _about(company, members, doc, parents=None):
	"""From when a company's figures count, and which customers they add up."""
	since = _figures_from(members, doc)
	parents = parent_companies() if parents is None else parents
	return {"stats_from": since, "covers": "\n".join(c for c in supplied(since, doc.supplied_until) if asked_as(c, parents) == company)}


def emailed_lately(name=None):
	"""Addresses that another round emailed while its links still work: they start unticked."""
	return {e.lower() for e in frappe.get_all(RECIPIENT, filters={"parenttype": DOCTYPE, "parent": ["!=", name or ""], "email": ["is", "set"],
		"sent_on": [">=", add_days(nowdate(), -LINK_DAYS)]}, pluck="email")}


def supplied(since, until):
	"""Customers with a delivery after `since` and up to `until`."""
	delivered = frappe.get_all("Delivery Note", filters=[["docstatus", "=", 1], ["is_return", "=", 0], ["is_internal_customer", "=", 0],
		["posting_date", ">", since], ["posting_date", "<=", until]], pluck="customer", distinct=True, order_by="customer")
	disabled = set(frappe.get_all("Customer", filters={"disabled": 1}, pluck="name"))
	return [c for c in delivered if c not in disabled]


def _figures_from(members, doc):
	"""The customer sees its supplies since the last round. If it did not answer that one, the
	rounds it left unanswered are added in, back to its last answer."""
	since = doc.supplied_from
	for r in frappe.get_all(DOCTYPE, filters={"status": ["in", ASKED], "name": ["!=", doc.name or ""]},
			fields=["name", "supplied_from"], order_by="supplied_until desc, sent_on desc"):
		if answered(r.name) & set(members):
			break
		since = min(getdate(since), getdate(r.supplied_from))
	return since


def answered(name):
	"""Customers with an answer in this round, however it came. One answer counts for the whole Parent Company."""
	got = set(frappe.get_all("Quality Feedback", filters={"custom_feedback_request": name, "document_type": "Customer"}, pluck="document_name"))
	for covers in frappe.get_all(RECIPIENT, filters={"parenttype": DOCTYPE, "parent": name}, pluck="covers", distinct=True):
		if got & set((covers or "").splitlines()):
			got |= set(covers.splitlines())
	return got


def _rows_of(name, customer):
	"""A round's contacts that speak for this customer."""
	return [r for r in frappe.get_all(RECIPIENT, filters={"parenttype": DOCTYPE, "parent": name or ""}, order_by="idx",
		fields=["name", "company", "customer", "covers", "assigned_to", "send"]) if customer == r.customer or customer in (r.covers or "").splitlines()]


def _emails_of(customer):
	"""Every address we have for the customer: its latest Delivery Notes, then its Contacts."""
	from iso_compliance.issues.mail import customer_emails

	used = frappe.get_all("Delivery Note", filters={"customer": customer, "docstatus": 1, "contact_email": ["is", "set"]},
		pluck="contact_email", order_by="posting_date desc", limit=20)
	emails = [e.strip().lower() for e in used] + customer_emails(frappe._dict(customer=customer), limit=20)
	return [e for e in dict.fromkeys(emails) if validate_email_address(e) and not e.endswith(OWN_DOMAIN)]


def _seller(members, doc=None):
	"""Who made the company's latest order, if a Sales Executive; else the one with the fewest customers in this round."""
	sellers = holders(SALES)
	last = frappe.get_all("Sales Order", filters={"customer": ["in", members], "docstatus": 1}, pluck="owner",
		order_by="transaction_date desc", limit=1)
	if last and last[0] in sellers:
		return last[0]
	given = [r.assigned_to for r in doc.recipients] if doc else []
	return min(sellers, key=given.count) if sellers else None


def summary(company, members, since, until):
	"""The company's supplies in numbers, for the email and the page: totals and quantity per item group."""
	rows = frappe.db.sql("""select i.item_code, i.item_group, i.uom, i.qty, i.against_sales_order, i.parent
		from `tabDelivery Note Item` i join `tabDelivery Note` d on d.name = i.parent
		where d.customer in %s and d.docstatus = 1 and d.is_return = 0 and d.posting_date > %s and d.posting_date <= %s""",
		(tuple(members), since, until), as_dict=True)
	groups = {}
	for r in rows:
		group = re.sub(r"\s*\[.*?\]| FG\b", "", r.item_group or "") or _("Other")
		groups[(group, r.uom)] = groups.get((group, r.uom), 0) + flt(r.qty)
	most = max(groups.values(), default=0) or 1
	totals = [(sum(groups.values()), _("item delivered"), _("items delivered")),
		(len({r.parent for r in rows}), _("delivery"), _("deliveries")),
		(len({r.against_sales_order for r in rows if r.against_sales_order}), _("order"), _("orders")),
		(len({r.item_code for r in rows}), _("product"), _("different products"))]
	return frappe._dict(
		customer=company,
		together=sorted(names) if len(names := {asked_as(c, {}) for c in members}) > 1 else [],
		period=_("{0} to {1}").format(formatdate(add_days(since, 1)), formatdate(until)),
		totals=[(number(n), one if n == 1 else many) for n, one, many in totals if n],
		groups=[frappe._dict(name=g, qty=number(q), uom=uom, width=max(2, round(100 * q / most)))
			for (g, uom), q in sorted(groups.items(), key=lambda x: -x[1])])


def figures(doc, row):
	return summary(row.company, row.covers.splitlines(), row.stats_from or doc.supplied_from, doc.supplied_until)


def number(value):
	return f"{flt(value):,.2f}".rstrip("0").rstrip(".")


# ------------------------------------------------------------------ the schedule


def next_planned(name=None):
	"""The planned round that goes out next, other than this one."""
	rows = frappe.get_all(DOCTYPE, filters={"kind": "Planned", "status": ["in", OPEN], "name": ["!=", name or ""], "send_on": ["is", "set"]},
		fields=["name", "title", "send_on", "repeat_every", "status"], order_by="send_on asc", limit=1)
	return rows[0] if rows else None


def round_title(date):
	return _("{0} feedback").format(getdate(date).strftime("%B %Y"))


def _after(date, repeat):
	"""The first date of the cycle that is still to come."""
	n, start = REPEAT[repeat], getdate(date)
	step = 1
	while getdate(add_months(start, n * step)) <= getdate():
		step += 1
	return getdate(add_months(start, n * step))


def _make_next(doc):
	"""A repeating round leaves the next one behind it, already scheduled."""
	if doc.kind != "Planned" or doc.repeat_every not in REPEAT or next_planned(doc.name):
		return
	on = _after(doc.send_on or nowdate(), doc.repeat_every)
	new = frappe.new_doc(DOCTYPE)
	new.update({"title": round_title(on), "kind": "Planned", "send_on": on, "repeat_every": doc.repeat_every,
		"subject": doc.subject, "message": doc.message})
	for q in usual_questions():
		new.append("questions", q)
	# the first round ever is sent by a person
	new.update({"use_for_later": 1, "status": "Scheduled" if frappe.db.exists(DOCTYPE, {"status": ["in", ASKED]}) else "Draft"})
	new.flags.by_system = True
	new.insert(ignore_permissions=True)
	return new


def _settle_next(doc, sends_on):
	"""An ad hoc round says what happens to the next planned one: keep its date, move it by its
	own cycle after this round, or another date."""
	nxt = next_planned(doc.name) if doc.kind == "Ad hoc" else None
	if not nxt:
		return
	if doc.next_round == "Keep":
		return
	if doc.next_round == "Move":
		on = getdate(add_months(sends_on, REPEAT.get(nxt.repeat_every, 6)))
	elif doc.next_round == "Other" and doc.next_round_date and getdate(doc.next_round_date) > getdate(sends_on):
		on = getdate(doc.next_round_date)
	else:
		frappe.throw(_("Say on the Review step what should happen to {0}, planned for {1}. Another date must be after this round.").format(
			nxt.title, formatdate(nxt.send_on)))
	title = round_title(on) if nxt.title == round_title(nxt.send_on) else nxt.title
	# its list is made again a week before the new date
	frappe.db.set_value(DOCTYPE, nxt.name, {"send_on": on, "title": title, "supplied_until": None})


def run_due():
	"""Daily at 10."""
	owner = holders(ROUND_OWNER)[:1]
	if not frappe.db.exists(DOCTYPE, {"kind": "Planned"}):
		_first_round()
	for r in frappe.get_all(DOCTYPE, filters={"status": ["in", OPEN], "send_on": ["<=", add_days(nowdate(), REVIEW_DAYS)]},
			fields=["name", "send_on", "supplied_until"]):
		# a list someone made earlier than a week before the date is made again: more was supplied since
		if r.supplied_until and getdate(r.supplied_until) >= getdate(add_days(r.send_on, -REVIEW_DAYS - 1)):
			continue
		name = r.name
		doc = frappe.get_doc(DOCTYPE, name)
		fill(doc)
		doc.save(ignore_permissions=True)
		sends = _("The emails go out on {0}.").format(formatdate(doc.send_on)) if doc.status == "Scheduled" else _("Then send it.")
		for user in owner if doc.kind == "Planned" else []:
			give_task(user, DOCTYPE, name, _("{0}: check the addresses of {1} customers and untick any that should not get it. {2}").format(
				doc.title, len({r.company for r in doc.recipients}), sends), max(getdate(doc.send_on), getdate()))
	frappe.db.commit()  # nosemgrep: a round that fails below must not undo the lists above
	if "staging" in frappe.utils.get_url():
		return  # a test site never emails customers by itself
	for r in frappe.get_all(DOCTYPE, filters={"status": "Scheduled", "send_on": add_days(nowdate(), 1)}, fields=["name", "title"]):
		for user in owner:
			_tell(user, r.name, _("{0} goes out tomorrow at 10.").format(r.title))
	for name in frappe.get_all(DOCTYPE, filters={"status": "Scheduled", "send_on": ["<=", nowdate()]}, pluck="name", order_by="send_on"):
		try:
			_start(name)
			frappe.db.commit()  # nosemgrep: one round does not undo another
		except Exception as e:
			frappe.db.rollback()
			frappe.log_error("Customer feedback round not sent", frappe.get_traceback(), DOCTYPE, name)
			for user in owner:
				_tell(user, name, _("{0} could not be sent: {1}").format(frappe.db.get_value(DOCTYPE, name, "title"), strip_html(str(e))))


def _tell(user, name, text):
	from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification

	enqueue_create_notification([user], {"type": "Alert", "document_type": DOCTYPE, "document_name": name, "subject": text,
		"from_user": "Administrator"})


def _first_round():
	"""A site with no planned round yet: December 2026, as a Draft that a person checks and sends."""
	doc = frappe.new_doc(DOCTYPE)
	doc.update({"title": round_title(FIRST_ROUND), "kind": "Planned", "send_on": FIRST_ROUND, "repeat_every": "Every 6 months", "use_for_later": 1})
	doc.insert(ignore_permissions=True)


# ------------------------------------------------------------------ the questions


def usual_questions():
	"""Those of the last round marked for later rounds too; else ERPNext's template, each rated."""
	last = frappe.get_all(DOCTYPE, filters={"status": ["in", ASKED], "use_for_later": 1}, pluck="name", order_by="sent_on desc", limit=1)
	if last:
		return [{f: q.get(f) for f in ("label", "question", "answer_type", "options", "required", "comment")}
			for q in frappe.get_doc(DOCTYPE, last[0]).questions]
	return [{"label": p.parameter, "question": p.parameter, "answer_type": "Rating", "required": 1, "comment": 1}
		for p in frappe.get_doc("Quality Feedback Template", TEMPLATE).parameters]


def choices(q):
	return [_("Yes"), _("No")] if q.answer_type == "Yes or No" else [c.strip() for c in (q.options or "").splitlines() if c.strip()]


def _template(doc):
	"""ERPNext accepts an answer only to its template's questions, so each round has its own template."""
	name = f"{TEMPLATE} {doc.name}"
	template = frappe.get_doc("Quality Feedback Template", name) if frappe.db.exists("Quality Feedback Template", name) \
		else frappe.new_doc("Quality Feedback Template", template=name)
	template.set("parameters", [{"parameter": q.label} for q in doc.questions])
	template.save(ignore_permissions=True)
	if doc.use_for_later and (rated := [q.label for q in doc.questions if q.answer_type == "Rating"]):
		usual = frappe.get_doc("Quality Feedback Template", TEMPLATE)  # Sales Order > Customer Feedback starts from this one
		usual.set("parameters", [{"parameter": label} for label in rated])
		usual.save(ignore_permissions=True)


def default_message():
	return _("Dear Customer,\n\nThank you for your orders. We would like to know how we are doing. "
		"Please rate us below. It takes about a minute and needs no login.\n\nRegards,\nHatim Carbon Co. Pvt. Ltd.")


# ------------------------------------------------------------------ sending it


def mailbox():
	"""The no-reply mailbox's Email Account, if it can send."""
	return frappe.db.get_value("Email Account", {"email_id": NO_REPLY, "enable_outgoing": 1, "awaiting_password": 0}, "name")


def _may_email(email):
	return bool(email) and ("staging" not in frappe.utils.get_url() or email.lower().endswith(OWN_DOMAIN))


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


def _email(doc, year, message, link):
	"""The branded email. A number under the first rated question opens the page with that rating already chosen; nothing is sent until they press Send."""
	first = next((q for q in doc.questions if q.answer_type == "Rating"), None)
	link = escape_html(link)
	scale = "".join(f"<td width='{100 // TOP}%' style='padding:0 3px'><a href='{link}&amp;r={n}' style='display:block;padding:12px 0;border:1px solid {GREEN};"
		f"color:{GREEN};font-size:17px;font-weight:bold;text-align:center;text-decoration:none'>{n}</a></td>" for n in range(1, TOP + 1))
	rate = f"""<tr><td style='padding:16px 28px 0'><div style='font-size:18px;font-weight:bold'>{escape_html(_(first.question))}</div><div style='padding-bottom:10px;font-size:14px;color:#5b6157'>{_("Tap a number to start. 1 is poor, {0} is excellent.").format(TOP)}</div>
<table role='presentation' width='100%' cellpadding='0' cellspacing='0'><tr>{scale}</tr></table></td></tr>""" if first else ""
	totals = f"<tr><td style='padding:16px 28px 8px'><div style='padding-bottom:10px;font-size:18px;font-weight:bold'>{_('Your supplies from us')}<div style='font-size:14px;font-weight:normal;color:#5b6157'>{year.period}</div></div>{_totals(year)}</td></tr>" \
		if year.totals else ""
	groups = f"<tr><td style='padding:0 28px 28px'><div style='font-size:18px;font-weight:bold'>{_('What we delivered')}</div>{_groups(year)}</td></tr>" if year.totals else ""
	together = f"<div style='font-size:13px;line-height:18px'>{escape_html(', '.join(year.together))}</div>" if year.together else ""
	return f"""<!DOCTYPE html><html><body style='margin:0'><table role='presentation' width='100%' cellpadding='0' cellspacing='0' bgcolor='#f6f7f5'><tr><td align='center' style='padding:24px 8px'>
<table role='presentation' width='600' cellpadding='0' cellspacing='0' bgcolor='#ffffff' style='width:100%;max-width:600px;font-family:Segoe UI,Arial,sans-serif;font-size:16px;line-height:24px;color:#1f211d'>
<tr><td style='padding:20px 28px'><img embed='{LOGO}' width='206' height='60' alt='Hatim Carbon Company Private Limited' style='display:block;border:0'></td></tr>
<tr><td bgcolor='{GREEN}' style='padding:28px;color:#ffffff'><div style='font-size:28px;line-height:34px;font-weight:bold'>{_("How did we do?")}</div>
<div style='padding-top:6px'>{escape_html(year.customer)}</div>{together}</td></tr>
<tr><td style='padding:24px 28px 8px'>{escape_html(message).replace(chr(10), "<br>")}</td></tr>
{totals}{rate}
<tr><td style='padding:20px 28px 28px'><table role='presentation' cellpadding='0' cellspacing='0'><tr><td bgcolor='{GREEN}'><a href='{link}' style='display:inline-block;padding:14px 28px;color:#ffffff;font-weight:bold;text-decoration:none'>{_("Give feedback")}</a></td></tr></table></td></tr>
{groups}<tr><td bgcolor='#2b2b28' style='padding:18px 28px;font-size:13px;line-height:20px;color:#ffffff'>Hatim Carbon Co. Pvt. Ltd.<br>{_("This link is for your company only and works until {0}.").format(formatdate(doc.expires_on or add_days(nowdate(), LINK_DAYS)))}</td></tr>
</table></td></tr></table></body></html>"""


def _logo():
	"""Sent inside the email: Outlook blocks pictures that it would have to fetch."""
	with open(frappe.get_app_path("iso_compliance", "public", "images", LOGO), "rb") as f:
		return {"filename": LOGO, "filecontent": f.read()}


def _message(doc, seller, text=None):
	"""The round's text, and who to write to: the no-reply address is not read."""
	text = text or doc.message or default_message()
	who = frappe.db.get_value("User", seller, ["full_name", "email"], as_dict=True) if seller else None
	return text + ("\n\n" + _("Questions? {0}, {1}").format(who.full_name, who.email) if who else "")


def _queue(doc, row, after=None, text=None):
	"""Puts one contact's email in ERPNext's Email Queue. The row is saved with it, in one transaction."""
	if not _claim(row, row.status, "Queued"):
		return 0  # someone else is sending it at this moment
	key = _key(row.name)
	link = f"{frappe.utils.get_url('/customer-feedback')}?key={key}"
	try:
		if not _may_email(row.email):
			raise frappe.ValidationError(_("This is the test site: it emails only {0} addresses.").format(OWN_DOMAIN))
		queued = _mail(row.email, doc, _email(doc, figures(doc, row), _message(doc, row.assigned_to, text), link), row.assigned_to, after)
		if not queued:
			raise frappe.ValidationError(_("ERPNext does not accept this address, or it has unsubscribed."))
	except frappe.ValidationError as e:
		row.db_set({"status": "Failed", "error": strip_html(str(e))[:500]}, update_modified=False)
		return 0
	row.db_set({"status": "Queued", "sent_on": now_datetime(), "key_hash": _hash(key), "email_queue": queued.name, "error": None}, update_modified=False)
	return 1


def _claim(row, old, new):
	"""Moves a contact from one status to another, unless it has moved meanwhile."""
	frappe.db.sql(f"update `tab{RECIPIENT}` set status = %s where name = %s and status = %s", (new, row.name, old))
	if frappe.db._cursor.rowcount != 1:
		return False
	row.status = new
	return True


def _mail(to, doc, html, seller=None, after=None):
	return frappe.sendmail(recipients=[to], sender=NO_REPLY, subject=doc.subject or _("Your feedback on our supplies"), message=html, raw_html=True, add_css=False,
		inline_images=[_logo()], reply_to=frappe.db.get_value("User", seller, "email") if seller else None, reference_doctype=DOCTYPE, reference_name=doc.name,
		send_after=after, redact_message_after_send=True, add_unsubscribe_link=0)


def _queue_all(doc):
	"""Every ticked contact still to be sent, 25 every five minutes. Then the round is Sending."""
	todo = [r for r in doc.recipients if r.send and r.email and r.status == "To Send"]
	now = now_datetime()
	sent = sum(_queue(doc, row, add_to_date(now, minutes=BATCH_MINUTES * (i // BATCH)) if i >= BATCH else None) for i, row in enumerate(todo))
	doc.db_set("status", "Sending")
	return sent


def _start(name):
	"""Sends a round: all of its emails are queued, or none."""
	frappe.db.get_value(DOCTYPE, name, "status", for_update=True)  # two people pressing Send: the second waits here, and is refused below
	doc = frappe.get_doc(DOCTYPE, name)
	if doc.status not in OPEN:
		frappe.throw(_("This round is already {0}.").format(_(doc.status)))
	if not mailbox():
		frappe.throw(_("The mailbox {0} is not connected to ERPNext yet. Set it up under Email Account, with Enable Outgoing.").format(NO_REPLY))
	if not doc.supplied_until or is_stale(doc):
		fill(doc)
	supplied_to = set(supplied(doc.supplied_from, doc.supplied_until))  # a customer disabled since the list was made is left out
	doc.set("recipients", [r for r in doc.recipients if r.customer in supplied_to])
	doc.check_ready()
	doc.flags.by_system = True
	doc.update({"sent_on": now_datetime(), "expires_on": add_days(nowdate(), LINK_DAYS)})
	doc.save(ignore_permissions=True)
	_template(doc)
	sent = _queue_all(doc)
	nxt = next_planned(doc.name)
	if nxt and doc.use_for_later:
		later = frappe.get_doc(DOCTYPE, nxt.name)
		later.set("questions", usual_questions())
		later.flags.by_system = True
		later.save(ignore_permissions=True)
	_make_next(doc)
	close_tasks(DOCTYPE, doc.name)
	for seller in {r.assigned_to for r in doc.recipients if r.send and r.email and r.assigned_to}:
		n = len({r.company for r in doc.recipients if r.send and r.email and r.assigned_to == seller})
		give_task(seller, DOCTYPE, doc.name, _("{0}: follow up the customers that have not answered (yours: {1})").format(doc.title, n), add_days(nowdate(), 7))
	return sent


def _round(name, *statuses):
	frappe.only_for(MANAGERS)
	doc = frappe.get_doc(DOCTYPE, name)
	doc.check_permission("write")
	if doc.status not in statuses:
		frappe.throw(_("This round is already {0}.").format(_(doc.status)))
	return doc


@frappe.whitelist()
def new_round():
	"""What the wizard starts with."""
	frappe.only_for(MANAGERS)
	return {"questions": usual_questions(), "message": default_message()}


@frappe.whitelist()
def wizard(name=None):
	"""What the open form shows beside its own fields."""
	frappe.has_permission(DOCTYPE, "read", throw=True)
	nxt = next_planned(name)
	if nxt:
		nxt.months = REPEAT.get(nxt.repeat_every, 6)
	out = {"mailbox": mailbox(), "no_reply": NO_REPLY, "next": nxt, "manager": bool(set(MANAGERS) & set(frappe.get_roles()))}
	if name and frappe.db.exists(DOCTYPE, name):
		doc = frappe.get_doc(DOCTYPE, name)
		doc.check_permission("read")
		out["stale"] = doc.status in OPEN and is_stale(doc)
		out["answered"] = sorted(answered(name))
		lately = emailed_lately(name) if doc.status in OPEN else set()
		out["lately"] = sorted({r.email for r in doc.recipients if r.email and r.email.lower() in lately})
	return out


@frappe.whitelist(methods=["POST"])
def refresh_list(name):
	doc = _round(name, *OPEN)
	fill(doc)
	doc.save()
	return len({r.company for r in doc.recipients})


@frappe.whitelist(methods=["POST"])
def schedule(name):
	doc = _round(name, "Draft")
	if not doc.send_on or getdate(doc.send_on) <= getdate():
		frappe.throw(_("Choose a Send On date after today, or press Send Now."))
	doc.check_ready()
	_settle_next(doc, doc.send_on)
	doc.db_set("status", "Scheduled")


@frappe.whitelist(methods=["POST"])
def unschedule(name):
	_round(name, "Scheduled").db_set("status", "Draft")


@frappe.whitelist(methods=["POST"])
def send(name):
	doc = _round(name, *OPEN)
	if is_stale(doc) and doc.supplied_until:
		frappe.throw(_("Another round was sent after this list was made. Press Refresh List on the Customers step and check it again."))
	if doc.status == "Draft":  # a scheduled round has settled this already
		_settle_next(doc, nowdate())
	return _start(name)


@frappe.whitelist(methods=["POST"])
def cancel_round(name):
	"""Skips a round that has not gone out. The next one of a repeating round is made all the same."""
	doc = _round(name, *OPEN)
	doc.db_set("status", "Cancelled")
	close_tasks(DOCTYPE, name)
	new = _make_next(doc)
	return new and formatdate(new.send_on)


@frappe.whitelist(methods=["POST"])
def stop(name):
	"""Takes back every email that has not left yet."""
	doc = _round(name, "Sending")
	back = 0
	for row in doc.recipients:
		if row.status != "Queued" or not row.email_queue:
			continue
		frappe.db.sql("delete from `tabEmail Queue` where name = %s and status = 'Not Sent'", row.email_queue)
		if frappe.db._cursor.rowcount == 1:  # not picked up by the sender meanwhile
			frappe.db.delete("Email Queue Recipient", {"parent": row.email_queue})
			row.db_set({"status": "To Send", "sent_on": None, "email_queue": None}, update_modified=False)
			back += 1
	doc.db_set("status", "Paused")
	return back


@frappe.whitelist(methods=["POST"])
def resume(name):
	doc = _round(name, "Paused", "Sending", "Sent")
	if getdate(doc.expires_on) < getdate():
		frappe.throw(_("The links of this round stopped working on {0}.").format(formatdate(doc.expires_on)))
	if not mailbox():
		frappe.throw(_("The mailbox {0} is not connected to ERPNext yet.").format(NO_REPLY))
	for row in doc.recipients:
		if row.status == "Failed":
			_claim(row, "Failed", "To Send")
	return _queue_all(doc)


@frappe.whitelist(methods=["POST"])
def send_test(name):
	"""The round's email to yourself, with a link to a preview of the page."""
	doc = _round(name, *OPEN)
	if not mailbox():
		frappe.throw(_("The mailbox {0} is not connected to ERPNext yet.").format(NO_REPLY))
	to = frappe.db.get_value("User", frappe.session.user, "email")
	if not _may_email(to) or not _mail(to, doc, preview(name)):
		frappe.throw(_("ERPNext does not send to {0}. Put your own address on your User.").format(to))
	return to


@frappe.whitelist()
def preview(name):
	"""The email as the first customer of the list gets it."""
	doc = frappe.get_doc(DOCTYPE, name)
	doc.check_permission("read")
	row = _sample(doc)
	return _email(doc, sample_figures(doc), _message(doc, row and row.assigned_to), f"{frappe.utils.get_url('/customer-feedback')}?preview={doc.name}")


def _sample(doc):
	return next((r for r in doc.recipients if r.send and r.email), None)


def sample_figures(doc):
	row = _sample(doc)
	return figures(doc, row) if row and doc.supplied_until else frappe._dict(customer=_("Customer"), period="", together=[], totals=[], groups=[])


def sync():
	"""Every ten minutes while a round is sending: each row's status from its queued email."""
	for name in frappe.get_all(DOCTYPE, filters={"status": ["in", ["Sending", "Paused", "Sent"]], "expires_on": [">=", nowdate()]}, pluck="name"):
		_sync(name)


def _sync(name):
	rows = frappe.get_all(RECIPIENT, filters={"parenttype": DOCTYPE, "parent": name, "status": "Queued"}, fields=["name", "email_queue"])
	queue = {q.name: q for q in frappe.get_all("Email Queue", filters={"name": ["in", [r.email_queue for r in rows] or [""]]}, fields=["name", "status", "error"])}
	left = 0
	for r in rows:
		q = queue.get(r.email_queue)
		if q and q.status in ("Not Sent", "Sending", "Partially Sent"):
			left += 1
			continue
		failed = q and q.status == "Error"
		error = ((q.error or "").strip().splitlines() or [_("The mail server refused it.")])[-1][:500] if failed else None
		# only if still Queued: the contact may have answered a moment ago
		frappe.db.sql(f"update `tab{RECIPIENT}` set status = %s, error = %s where name = %s and status = 'Queued'",
			("Failed" if failed else "Sent", error, r.name))
	if not left and frappe.db.get_value(DOCTYPE, name, "status") == "Sending":
		frappe.db.set_value(DOCTYPE, name, "status", "Sent")


@frappe.whitelist()
def progress(name):
	"""The tracking screen: its rows, up to date."""
	frappe.get_doc(DOCTYPE, name).check_permission("read")
	_sync(name)
	rows = frappe.get_all(RECIPIENT, filters={"parenttype": DOCTYPE, "parent": name, "send": 1}, order_by="idx",
		fields=["name", "company", "customer", "email", "status", "assigned_to", "sent_on", "answered_by", "quality_feedback", "issue", "error"])
	wait = str(add_days(nowdate(), -FOLLOW_UP_DAYS))
	for r in rows:
		r.may_follow_up = r.status == "Failed" or (r.status == "Sent" and str(r.sent_on)[:10] <= wait)
	return {"status": frappe.db.get_value(DOCTYPE, name, "status"), "rows": rows, "answered": sorted(answered(name))}


@frappe.whitelist()
def round_results(name):
	"""The answers of one round put together, for the Results step."""
	doc = frappe.get_doc(DOCTYPE, name)
	doc.check_permission("read")
	customers, ratings, average = results(nowdate(), request=name)
	asked = {r.company for r in doc.recipients if r.send and r.email}
	questions = []
	for q in doc.questions:
		row = {"question": q.question, "type": q.answer_type, "average": ratings.get(q.label)}
		if q.answer_type == "Rating":
			given = [c["ratings"][q.label] for c in customers if c["ratings"].get(q.label)]
			row.update({"customers": len(given), "low": sum(any(a.ratings.get(q.label, TOP) <= LOW for a in c["answers"]) for c in customers)})
		elif q.answer_type != "Written":
			said = [p.custom_answer for c in customers for a in c["answers"] for p in a.points if p.parameter == q.label and p.custom_answer]
			row["choices"] = [[c, said.count(c)] for c in choices(q)]
		questions.append(row)
	comments = [{"customer": c["customer"], "by": a.custom_submitted_by or a.owner, "question": p.parameter, "rating": cint(p.rating), "feedback": a.name,
		"text": ". ".join(t for t in (written.get(p.parameter) and p.custom_answer, strip_html((p.feedback or "").replace("<br>", " ")).strip()) if t)}
		for written in [{q.label: q.answer_type == "Written" for q in doc.questions}] for c in customers for a in c["answers"] for p in a.points]
	return {
		"average": average, "answered": len(customers), "asked": len(asked | {c["customer"] for c in customers}), "answers": sum(len(c["answers"]) for c in customers),
		"questions": questions,
		"customers": [{"customer": c["customer"], "average": c["average"], "low": any(v <= LOW for a in c["answers"] for v in a.ratings.values()),
			"answers": [{"name": a.name, "by": a.custom_submitted_by or a.owner, "average": a.average, "phone": a.custom_mode == "Phone", "other_domain": a.other_domain} for a in c["answers"]]}
			for c in sorted(customers, key=lambda c: c["average"] or 0)],
		"comments": sorted((c for c in comments if c["text"]), key=lambda c: c["rating"] or TOP),
	}


def _contact(name, row):
	"""One row of a round that has gone out, for a manager or the Sales Executive it belongs to."""
	doc = frappe.get_doc(DOCTYPE, name)
	doc.check_permission("read")
	found = next((r for r in doc.recipients if r.name == row), None)
	if not found or doc.status not in ASKED:
		frappe.throw(_("This contact is not part of a round that was sent."))
	if found.assigned_to != frappe.session.user and not set(MANAGERS) & set(frappe.get_roles()):
		frappe.throw(_("{0} follows up this customer.").format(frappe.utils.get_fullname(found.assigned_to)), frappe.PermissionError)
	return doc, found


@frappe.whitelist(methods=["POST"])
def remind(name, row, message):
	doc, found = _contact(name, row)
	if doc.status == "Sending":
		frappe.throw(_("The round is still being sent. Follow up when it is done."))
	if found.status not in ("Sent", "Failed") or not found.email:
		frappe.throw(_("There is nothing to follow up here: {0}.").format(_(found.status)))
	if found.customer in answered(name):
		frappe.throw(_("{0} has already answered.").format(found.company))
	if found.status == "Sent" and getdate(found.sent_on) > getdate(add_days(nowdate(), -FOLLOW_UP_DAYS)):
		frappe.throw(_("{0} was emailed on {1}. Wait {2} days before the next email.").format(found.email, formatdate(found.sent_on), FOLLOW_UP_DAYS))
	if getdate(doc.expires_on) < getdate():
		frappe.throw(_("The links of this round stopped working on {0}.").format(formatdate(doc.expires_on)))
	if not mailbox():
		frappe.throw(_("The mailbox {0} is not connected to ERPNext yet.").format(NO_REPLY))
	if not _queue(doc, found, text=str(message)[:MAX_COMMENT * 2]):
		frappe.throw(found.error)


# ------------------------------------------------------------------ the customer's page


def _hash(key):
	return hashlib.sha256(key.encode()).hexdigest()


def _key(row):
	from frappe.utils.password import get_encryption_key

	return hmac.new(get_encryption_key().encode(), f"{RECIPIENT}:{row}".encode(), hashlib.sha256).hexdigest()[:40]


def find(key, for_update=False):
	"""The contact this key belongs to {name, parent, company, customer, covers, email, status, answers, stats_from}, or None. One answer for wrong and expired."""
	if not isinstance(key, str) or len(key) != 40:
		return None
	row = frappe.db.get_value(RECIPIENT, {"key_hash": _hash(key), "parenttype": DOCTYPE},
		["name", "parent", "company", "customer", "covers", "email", "status", "answers", "stats_from"], as_dict=True, for_update=for_update)
	if row and frappe.db.get_value(DOCTYPE, {"name": row.parent, "status": ["in", ASKED], "expires_on": [">=", nowdate()]}, "name"):
		return row


def read_answers(doc, answers):
	"""{question's row name: {value, comment}} checked against the round's questions, as Quality Feedback rows."""
	try:
		given = json.loads(answers) if len(answers) <= MAX_ANSWERS else None
		given = {k: (str(v.get("value") or "").strip(), str(v.get("comment") or "").strip()[:MAX_COMMENT]) for k, v in given.items()}
	except (TypeError, ValueError, AttributeError):
		given = {}
	rows = []
	for q in doc.questions:
		value, comment = given.get(q.name, ("", ""))
		comment = comment if q.comment else ""
		ok = value in [str(n) for n in range(1, TOP + 1)] if q.answer_type == "Rating" else bool(value) if q.answer_type == "Written" else value in choices(q)
		if (value and not ok) or (q.required and not value):
			frappe.throw(_("Please answer: {0}").format(escape_html(_(q.question))))
		if value or comment:
			rated = q.answer_type == "Rating"
			rows.append({"parameter": q.label, "rating": value if rated else "", "custom_answer": "" if rated else value[:MAX_COMMENT],
				"feedback": escape_html(comment).replace("\n", "<br>")})
	if not rows:
		frappe.throw(_("Please answer at least one question."))
	return rows


def _record(doc, customer, rows, mode, email=None):
	ratings = [cint(r["rating"]) for r in rows if r["rating"]]
	low = [r for r in ratings if r <= LOW]
	feedback = frappe.get_doc({
		"doctype": "Quality Feedback", "template": f"{TEMPLATE} {doc.name}", "document_type": "Customer", "document_name": customer,
		"custom_mode": mode, "custom_submitted_by": email, "custom_feedback_request": doc.name,
		"custom_action_required": "Yes" if low else "No",
		"custom_feedback_type": "Complaint" if low else "Positive" if ratings and min(ratings) >= GOOD else "Suggestion",
		"parameters": rows,
	})
	feedback.flags.ignore_permissions = True
	feedback.insert()
	return feedback.name


def _mark(row, feedback, by, answers):
	first = {} if row.status == "Answered" else {"status": "Answered", "answered_by": by, "quality_feedback": feedback, "error": None}
	frappe.db.set_value(RECIPIENT, row.name, {**first, "answers": answers}, update_modified=False)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60 * 60)
def submit(key=None, answers=None, email=None):
	link = find(key, for_update=True)
	if not link or cint(link.answers) >= ANSWERS_PER_LINK:
		frappe.throw(_("This link no longer works."), frappe.PermissionError)
	doc = frappe.get_doc(DOCTYPE, link.parent)
	rows = read_answers(doc, answers)
	email = validate_email_address(email.strip().lower()) if isinstance(email, str) and len(email) <= 140 else None
	if not email:
		frappe.throw(_("Please enter your email address."))
	if frappe.db.exists("Quality Feedback", {"custom_feedback_request": link.parent, "document_name": ["in", [link.customer, *(link.covers or "").splitlines()]], "custom_submitted_by": email}):
		frappe.throw(_("We already have feedback from {0}. Please use another email address.").format(escape_html(email)))
	_mark(link, _record(doc, link.customer, rows, "Survey", email), email, cint(link.answers) + 1)


@frappe.whitelist(methods=["POST"])
def enter_answer(name, row, answers):
	"""Asked by phone or in person."""
	doc, found = _contact(name, row)
	feedback = _record(doc, found.customer, read_answers(doc, answers), "Phone")
	_mark(found, feedback, _("{0} (by phone)").format(frappe.utils.get_fullname(frappe.session.user)), cint(found.answers) + 1)
	return feedback


# ------------------------------------------------------------------ after an answer, from either side


def on_feedback(doc, method=None):
	"""Quality Feedback after_insert: counts for the customer's latest round; a low rating opens an Issue."""
	if doc.document_type != "Customer":
		return
	name = doc.get("custom_feedback_request")
	if not name:
		rounds = frappe.get_all(DOCTYPE, filters={"status": ["in", ASKED], "sent_on": [">=", add_days(nowdate(), -ROUND_DAYS)]}, pluck="name", order_by="sent_on desc")
		name = next((r for r in rounds if any(row.send for row in _rows_of(r, doc.document_name))), None)
		if name:
			doc.db_set("custom_feedback_request", name, update_modified=False)
	# in the background: a problem there must never lose the customer's answer
	frappe.enqueue("iso_compliance.feedback.follow_up", feedback=doc.name, request=name, enqueue_after_commit=True)


def follow_up(feedback, request=None):
	frappe.set_user("Administrator")  # the customer has no login
	frappe.db.commit()  # nosemgrep: start clean, so the lock below sees what another contact's answer just saved
	doc = frappe.get_doc("Quality Feedback", feedback)
	rows = _rows_of(request, doc.document_name)
	# the company's first row stands for the company: its lock keeps two answers from opening two Issues
	known = rows and frappe.db.get_value(RECIPIENT, rows[0].name, "issue", for_update=True)
	seller = rows[0].assigned_to if rows else None
	if seller:
		_close_when_done(request, seller)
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
	for r in rows:
		frappe.db.set_value(RECIPIENT, r.name, "issue", issue.name, update_modified=False)
	seller = seller or _seller([doc.document_name])
	if seller:
		give_task(seller, "Issue", issue.name, _("Low feedback rating: {0}").format(doc.document_name), getdate(add_days(nowdate(), 2)))


def _close_when_done(name, seller):
	"""The Sales Executive's follow-up task ends when all their customers have answered."""
	from frappe.desk.form.assign_to import set_status

	asked = set(frappe.get_all(RECIPIENT, filters={"parenttype": DOCTYPE, "parent": name, "assigned_to": seller, "send": 1, "email": ["is", "set"]}, pluck="customer"))
	todo = frappe.db.get_value("ToDo", {"reference_type": DOCTYPE, "reference_name": name, "allocated_to": seller, "status": "Open"})
	if todo and asked <= answered(name):
		set_status(DOCTYPE, name, todo, seller, status="Closed", ignore_permissions=True)


# ------------------------------------------------------------------ all answers together


def results(since, until=None, request=None):
	"""([{customer, answers: [{...}], ratings: {question: average}, average}], {question: average}, average).
	A customer is a company, or a Parent Company. Its contacts are averaged first, so it counts once however many of its people answered.
	An answer from an email outside the customer's own domains counts, with other_domain set."""
	until = until or nowdate()
	rows = frappe.get_all("Quality Feedback", filters=[["template", "like", f"{TEMPLATE}%"], ["document_type", "=", "Customer"],
		*([["custom_feedback_request", "=", request]] if request else [["creation", ">=", since], ["creation", "<", add_days(until, 1)]])],
		fields=["name", "document_name", "creation", "owner", "custom_submitted_by", "custom_mode", "custom_feedback_request"], order_by="creation asc")
	given = {}
	for r in frappe.get_all("Quality Feedback Parameter", filters={"parenttype": "Quality Feedback", "parent": ["in", [r.name for r in rows] or [""]]},
			fields=["parent", "parameter", "rating", "feedback", "custom_answer"], order_by="idx"):
		given.setdefault(r.parent, []).append(r)
	invited, parents = {}, parent_companies()
	for r in frappe.get_all(RECIPIENT, filters={"parenttype": DOCTYPE, "parent": ["in", [r.custom_feedback_request for r in rows if r.custom_feedback_request] or [""]]},
			fields=["parent", "customer", "covers", "email"]):
		for customer in {r.customer, *(r.covers or "").splitlines()} if r.email else ():
			invited.setdefault((r.parent, customer), []).append(r.email)
	customers = {}
	for r in rows:
		r.other_domain = _other_domain(r.custom_submitted_by, invited.get((r.custom_feedback_request, r.document_name)))
		points = given.get(r.name, [])
		r.ratings = {p.parameter: cint(p.rating) for p in points if cint(p.rating)}
		r.average = _mean(r.ratings.values())
		said = [(p.parameter, ". ".join(t for t in ((p.custom_answer or "").strip(), strip_html(p.feedback or "").strip()) if t)) for p in points]
		r.comments = "; ".join(f"{q}: {text}" for q, text in said if text)
		r.points = points
		customers.setdefault(asked_as(r.document_name, parents), []).append(r)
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
