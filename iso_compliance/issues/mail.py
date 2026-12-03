# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Email on an Issue goes into the customer's own Outlook conversation.

The customer's complaint arrives in Outlook, not in ERPNext, so the reply is
made the way the Shipment's dispatch email is made (hcc_erp_edits/dispatch.py,
whose Microsoft Graph helpers this file borrows): the sender's own Outlook
token, the customer's thread found by their contacts and PO number, and
Graph's createReplyAll, so the reply carries the thread's headers and sits in
the sender's Sent Items. The Issue remembers the conversation; the Outcome
step replies into the same one.

Nobody is asked for the customer's email address up front: a reply goes to
everyone on the thread. Only a brand-new email (no thread picked) asks for To.

Where Outlook is not set up (the local copy, or hcc_erp_edits missing) the
message is recorded on the Issue as a Communication, and sent only if the site
has a default outgoing email account.
"""

import json

import frappe
from frappe import _
from frappe.utils import escape_html

from iso_compliance.issues import routes


def _dispatch():
	try:
		return frappe.get_module("hcc_erp_edits.dispatch")
	except Exception:
		return None


def status():
	d = _dispatch()
	outlook = bool(d and d._connected_app_name())
	return {"outlook": outlook, "connected": bool(outlook and d._is_connected()),
	        "outgoing": bool(frappe.db.exists("Email Account", {"enable_outgoing": 1, "default_outgoing": 1}))}


@frappe.whitelist()
def connect_url(issue):
	return _dispatch().connect_url(return_to=f"/app/issue/{issue}")


def customer_emails(doc, limit=6):
	emails = [doc.custom_customer_email] if doc.get("custom_customer_email") else []
	if doc.get("customer"):
		emails.append(frappe.db.get_value("Customer", doc.customer, "email_id"))
		links = frappe.get_all("Dynamic Link", pluck="parent",
		                       filters={"parenttype": "Contact", "link_doctype": "Customer", "link_name": doc.customer})
		if links:
			emails += frappe.get_all("Contact Email", filters={"parent": ["in", links]}, pluck="email_id",
			                         order_by="is_primary desc")
	return list(dict.fromkeys(e.strip().lower() for e in emails if e and e.strip()))[:limit]


def references(doc):
	"""What the customer's emails are likely to quote: their PO numbers and our document."""
	refs = []
	for dt, name in ((doc.get("custom_reported_doctype"), doc.get("custom_reported_name")),
	                 ("Sales Order", doc.get("custom_sales_order"))):
		if dt and name and frappe.get_meta(dt).has_field("po_no"):
			po = frappe.db.get_value(dt, name, "po_no")
			if po:
				refs.append((f'"{po}"', _("PO {0}").format(po)))
	if doc.get("custom_reported_name"):
		refs.append((f'"{doc.custom_reported_name}"', doc.custom_reported_name))
	return list(dict.fromkeys(refs))


@frappe.whitelist()
def find_threads(issue, query=None):
	"""The customer's conversations in the sender's own and the shared mailboxes,
	newest first. Same shape as the dispatch email's thread search."""
	doc = frappe.get_doc("Issue", issue)
	doc.check_permission("read")
	d = _dispatch()
	session = d._session()
	query = (query or "").replace('"', " ").strip()
	if query:
		queries = [(f'"{query}"', query)]
	else:
		queries = references(doc) + [(f'"participants:{e}"', e) for e in customer_emails(doc)]
	mailboxes, merged = [], {}
	for mailbox, label, address in d._mailboxes():
		found, state = d._search(session, mailbox, queries) if queries else ({}, "ok")
		mailboxes.append({"mailbox": mailbox, "label": label, "address": address, "status": state, "count": len(found)})
		for conv, thread in found.items():
			thread["mailbox_label"] = label
			have = merged.get(conv)
			if not have or thread["received"] > have["received"]:
				merged[conv] = thread
	threads = sorted(merged.values(), key=lambda t: t["received"], reverse=True)[:20]
	for t in threads:
		t["last_used"] = bool(doc.custom_thread_conversation and t["conversation_id"] == doc.custom_thread_conversation)
	return {"threads": threads, "mailboxes": mailboxes, "searched_for": [m for _q, m in queries], "custom": bool(query)}


@frappe.whitelist()
def choose_thread(issue, thread=None):
	"""Remember the conversation to reply in (or none: a new email)."""
	from iso_compliance.issues import engine

	doc = frappe.get_doc("Issue", issue)
	engine.require_turn(doc, "email")
	t = frappe._dict(frappe.parse_json(thread) if thread else {})
	values = {
		"custom_thread_conversation": t.conversation_id,
		"custom_thread_mailbox": t.mailbox,
		"custom_thread_message": t.id,
		"custom_thread_subject": (t.subject or "")[:140] or None,
		"custom_thread_people": ", ".join(t.participants or []) or None,
		"custom_thread_user": frappe.session.user if t.conversation_id else None,
	}
	if t.get("from"):
		values["custom_customer_email"] = t["from"]
	frappe.db.set_value("Issue", issue, values, update_modified=False)
	return values


@frappe.whitelist()
def thread(issue):
	"""The conversation so far, oldest first, for the head of the Email Customer
	popup: the Outlook thread where it can be read, else the emails recorded on
	the Issue."""
	doc = frappe.get_doc("Issue", issue)
	doc.check_permission("read")
	rows = []
	if doc.get("custom_thread_conversation") and status()["connected"]:
		try:
			d = _dispatch()
			res = d._session().get(f"{d._base(doc.custom_thread_mailbox or 'me')}/messages", timeout=60, params={
				"$filter": f"conversationId eq '{doc.custom_thread_conversation}'",
				"$select": "from,receivedDateTime,bodyPreview,isDraft,hasAttachments", "$top": "50"})
			for m in (res.json().get("value", []) if res.status_code < 400 else []):
				if m.get("isDraft"):
					continue
				sender = (m.get("from") or {}).get("emailAddress") or {}
				rows.append({"from": sender.get("name") or sender.get("address") or "", "on": (m.get("receivedDateTime") or "")[:10],
				             "preview": (m.get("bodyPreview") or "")[:240], "files": bool(m.get("hasAttachments"))})
			rows.sort(key=lambda r: r["on"])
		except Exception:
			rows = []
		if rows:
			return {"source": "outlook", "messages": rows}
	for c in frappe.get_all("Communication", filters={"reference_doctype": "Issue", "reference_name": doc.name,
	                                                  "communication_medium": "Email"},
	                        fields=["sender", "sender_full_name", "creation", "content", "sent_or_received"], order_by="creation asc"):
		body = (c.content or "").split("<hr>")[0]
		rows.append({"from": c.sender_full_name or frappe.utils.get_fullname(c.sender) or c.sender or "",
		             "on": str(c.creation)[:10], "preview": " ".join(frappe.utils.strip_html(body).split())[:240],
		             "files": "<ul>" in (c.content or ""), "sent": c.sent_or_received == "Sent"})
	return {"source": "issue", "messages": rows}


@frappe.whitelist()
def signature(html=None):
	"""The user's own email signature: the User record's standard Email
	Signature, which ERPNext's own New Email box uses too. Pass `html` to save it."""
	user = frappe.session.user
	if html is not None:
		frappe.db.set_value("User", user, "email_signature", frappe.utils.sanitize_html(html))
		frappe.clear_cache(user=user)
	return frappe.db.get_value("User", user, "email_signature") or ""


def _latest(d, session, base, doc):
	"""The newest message of the Issue's conversation, so a later reply (the
	NCR report, the outcome) answers the customer's last word, not the first
	email. Someone other than the person who picked the thread finds it in
	their own mailbox, where it is once they have been copied on it."""
	rows = []
	try:
		res = session.get(f"{base}/messages", timeout=60, params={
			"$filter": f"conversationId eq '{doc.custom_thread_conversation}'",
			"$select": "id,receivedDateTime,isDraft", "$top": "50"})
		rows = [m for m in res.json().get("value", []) if not m.get("isDraft")] if res.status_code < 400 else []
	except Exception:
		pass
	if rows:
		return max(rows, key=lambda m: m["receivedDateTime"])["id"]
	picker = doc.get("custom_thread_user")
	if (doc.custom_thread_mailbox or "me") == "me" and picker and picker != frappe.session.user:
		frappe.throw(_("This email thread is not in your Outlook mailbox. Ask {0} to copy you on it, or to send this email.")
		             .format(frappe.utils.get_fullname(picker)))
	return doc.custom_thread_message


def documents(doc):
	"""What can be attached to an email to the customer, and whether each is
	filled yet. The NCR, RCA and CAPA reports are one print format, a part each."""
	ready = {
		"ncr": bool(doc.get("custom_findings")),
		"rca": bool(doc.get("custom_root_cause_analysis") or doc.get("custom_fix_cause")),
		"capa": bool(doc.get("custom_actions")),
	}
	return [{"key": key, "label": _(label), "about": _(about), "available": ready[key],
	         "file": f"{doc.name} {label}.pdf"} for key, label, about in routes.DOCUMENTS]


def chosen(doc, docs):
	"""`docs` (keys, or None for every one that is filled) as the rows to attach."""
	rows = [d for d in documents(doc) if d["available"]]
	return rows if docs is None else [d for d in rows if d["key"] in docs]


def document_pdf(doc, key):
	doc.report_parts = key
	try:
		fmt = routes.report_format()
		return frappe.get_print("Issue", doc.name, print_format=fmt, doc=doc, as_pdf=True,
		                        pdf_generator=frappe.db.get_value("Print Format", fmt, "pdf_generator") or None)
	finally:
		doc.report_parts = None


def _file(url):
	if not url:
		return None
	name = frappe.db.get_value("File", {"file_url": url}, "name", order_by="creation desc")
	if not name:
		return None
	file = frappe.get_doc("File", name)
	return file.file_name, file.get_content()


def send(doc, body, to=None, cc=None, attachment=None, docs=(), subject=None):
	"""Send `body` on the Issue's thread. `docs` names the reports to attach as
	PDFs (see documents; None for every one that is filled).
	Returns {"via", "sent", "subject", "attached"}."""
	body = body or ""
	state = status()
	reports = chosen(doc, docs)
	if not state["connected"]:
		return _fallback(doc, body, to, cc, attachment, subject, state, reports)
	files = [f for f in [_file(attachment)] if f]
	files += [(d["file"], document_pdf(doc, d["key"])) for d in reports]

	d = _dispatch()
	session = d._session()
	mailbox = doc.custom_thread_mailbox or "me"
	base = d._base(mailbox)
	if doc.custom_thread_conversation:
		draft = d._graph(session, "POST", f"{base}/messages/{_latest(d, session, base, doc)}/createReplyAll")
		patch = {"body": {"contentType": "HTML", "content": d._prepend(body, (draft.get("body") or {}).get("content", ""))}}
		if d._recipients(cc):
			patch["ccRecipients"] = (draft.get("ccRecipients") or []) + d._recipients(cc)
		d._graph(session, "PATCH", f"{base}/messages/{draft['id']}", json=patch)
	else:
		if not d._recipients(to):
			frappe.throw(_("Pick the customer's email thread, or enter To for a new email."))
		draft = d._graph(session, "POST", f"{base}/messages", json={
			"subject": subject or _("{0} ({1})").format(doc.subject, doc.name),
			"body": {"contentType": "HTML", "content": body},
			"toRecipients": d._recipients(to), "ccRecipients": d._recipients(cc)})
	for name, data in files:
		d._attach(session, base, draft["id"], name, data)
	view = d._graph(session, "GET", f"{base}/messages/{draft['id']}",
	                params={"$select": "subject,toRecipients,ccRecipients,from,conversationId"})
	d._graph(session, "POST", f"{base}/messages/{draft['id']}/send")

	addr = lambda rows: ", ".join(((r.get("emailAddress") or {}).get("address") or "") for r in rows or [])
	sender = ((view.get("from") or {}).get("emailAddress") or {}).get("address") or frappe.db.get_value("User", frappe.session.user, "email")
	_log(doc, view.get("subject"), body, sender, addr(view.get("toRecipients")), addr(view.get("ccRecipients")),
	     [n for n, _b in files], _("Sent from Outlook via ERPNext"), "Sent")
	if not doc.custom_thread_conversation:
		doc.custom_thread_conversation = view.get("conversationId")
		doc.custom_thread_mailbox = mailbox
		doc.custom_thread_subject = (view.get("subject") or "")[:140]
		doc.custom_thread_people = addr(view.get("toRecipients"))
		doc.custom_thread_user = frappe.session.user
	_remember(doc, addr(view.get("toRecipients")))
	return {"via": "outlook", "sent": True, "subject": view.get("subject"), "attached": [n for n, _b in files]}


def _fallback(doc, body, to, cc, attachment, subject, state, reports=()):
	to = to or (customer_emails(doc) or [None])[0]
	if not to:
		frappe.throw(_("Enter To: the customer's email address."))
	subject = subject or _("Re: {0} ({1})").format(doc.custom_thread_subject or doc.subject, doc.name)
	own = _file(attachment)
	names = ([own[0]] if own else []) + [d["file"] for d in reports]
	if state["outgoing"]:
		from frappe.core.doctype.communication.email import make

		file = frappe.db.get_value("File", {"file_url": attachment}, "name") if attachment else None
		attachments = [file] if file else []
		attachments += [{"fname": d["file"], "fcontent": document_pdf(doc, d["key"])} for d in reports]
		make(doctype="Issue", name=doc.name, content=body, subject=subject, recipients=to, cc=cc,
		     send_email=True, attachments=attachments or None)
	else:
		_log(doc, subject, body, frappe.db.get_value("User", frappe.session.user, "email"), to, cc,
		     names, _("Recorded only: this site cannot send email"), "")
	_remember(doc, to)
	return {"via": "frappe" if state["outgoing"] else "record", "sent": bool(state["outgoing"]), "subject": subject,
	        "attached": names}


def _remember(doc, recipients):
	"""ERPNext fills Raised By with whoever typed the Issue; once we have written
	to the customer, it is the customer."""
	first = (recipients or "").replace(";", ",").split(",")[0].strip()
	if first and not doc.get("custom_customer_email"):
		doc.custom_customer_email = first
	if doc.get("custom_customer_email"):
		doc.raised_by = doc.custom_customer_email


def _log(doc, subject, body, sender, to, cc, filenames, note, delivery):
	listing = "".join(f"<li>{escape_html(n)}</li>" for n in filenames)
	attached = f"<p><b>{_('Attached')}:</b></p><ul>{listing}</ul>" if listing else ""
	comm = frappe.get_doc({
		"doctype": "Communication", "communication_type": "Communication", "communication_medium": "Email",
		"sent_or_received": "Sent", "subject": subject or doc.subject,
		"content": f"{body}<hr>{attached}<p class='text-muted'>{note}</p>",
		"sender": sender, "recipients": to, "cc": cc,
		"reference_doctype": "Issue", "reference_name": doc.name, "status": "Linked",
		"delivery_status": delivery,
	})
	if doc.get("custom_sales_order"):
		comm.append("timeline_links", {"link_doctype": "Sales Order", "link_name": doc.custom_sales_order})
	comm.flags.ignore_permissions = True
	comm.insert(ignore_permissions=True)
