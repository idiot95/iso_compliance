"""Customer feedback in rounds (feedback.py).

Runs the real documents on a site with ERPNext, and rolls everything back:
    bench --site <test site> run-tests --module iso_compliance.test_feedback
"""

import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_months, getdate, nowdate, set_request

from iso_compliance import feedback
from iso_compliance.www import customer_feedback as page

DOCTYPE = feedback.DOCTYPE


class TestFeedback(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		self.addCleanup(frappe.db.rollback)
		frappe.db.delete(DOCTYPE)
		frappe.db.delete(feedback.RECIPIENT)
		if not frappe.db.exists("Quality Feedback Template", feedback.TEMPLATE):  # patches make it on our sites
			self.make("Quality Feedback Template", template=feedback.TEMPLATE, parameters=[{"parameter": q} for q in feedback.QUESTIONS])
		self.company = frappe.get_all("Company", pluck="name", limit=1)[0]
		frappe.db.delete("Email Account", {"email_id": feedback.NO_REPLY})
		self.make("Email Account", email_account_name="TF No Reply", email_id=feedback.NO_REPLY, enable_outgoing=1, enable_incoming=0,
			smtp_server="localhost", no_smtp_authentication=1, password="x")
		if not frappe.db.exists("Item", "TF-ITEM"):
			self.make("Item", item_code="TF-ITEM", item_group=self.leaf("Item Group"), stock_uom="Nos", is_stock_item=0)
		self.sellers = [self.user(n, "Sales User") for n in ("seller1", "seller2")]
		self.manager = self.user("manager", "Sales Manager")
		for p in (patch.object(feedback, "holders", lambda d: self.sellers if d == feedback.SALES else [self.manager]),
				patch.object(frappe.db, "commit")):
			p.start()
			self.addCleanup(p.stop)
		frappe.db.set_value("Delivery Note", {"docstatus": 1}, "docstatus", 0)
		self.a = self.customer("TF Alpha", "buyer@alpha.test", "works@alpha.test")
		self.b = self.customer("TF Beta", "buyer@beta.test")
		self.c = self.customer("TF Gamma")

	# ------------------------------------------------------------ records --

	def make(self, doctype, **values):
		return frappe.get_doc({"doctype": doctype, **values}).insert(ignore_permissions=True).name

	def leaf(self, doctype):
		return frappe.get_all(doctype, filters={"is_group": 0}, pluck="name", limit=1)[0]

	def user(self, name, role):
		return self.make("User", email=f"tf-{name}@example.com", first_name=name, send_welcome_email=0, roles=[{"role": role}])

	def customer(self, name, *emails):
		out = self.make("Customer", customer_name=name, customer_group=self.leaf("Customer Group"), territory=self.leaf("Territory"))
		for e in emails:
			self.make("Contact", first_name=e, email_ids=[{"email_id": e, "is_primary": 1}], links=[{"link_doctype": "Customer", "link_name": out}])
		return out

	def deliver(self, customer, days, qty=10, **values):
		"""A submitted delivery `days` ago. Only what the round reads: the stock side is not under test."""
		dn = frappe.get_doc({"doctype": "Delivery Note", "naming_series": "TF-DN-.####", "customer": customer, "company": self.company,
			"posting_date": add_days(nowdate(), -days), "docstatus": 1, **values,
			"items": [{"item_code": "TF-ITEM", "item_name": "x", "item_group": "Brushes [X]", "uom": "Nos", "qty": qty, "docstatus": 1}]})
		dn.set_new_name()
		dn.db_insert()
		for d in dn.items:
			d.parent = dn.name
			d.set_new_name()
			d.db_insert()
		return dn.name

	def round(self, fill=True, **values):
		doc = frappe.get_doc({"doctype": DOCTYPE, "title": "TF round", "kind": "Ad hoc", **values}).insert()
		if fill:
			feedback.refresh_list(doc.name)
		return doc.reload()

	def old_round(self, start, end, sent=None, customers=()):
		"""A round sent earlier; start, end: days ago."""
		doc = frappe.get_doc({"doctype": DOCTYPE, "title": f"TF {end}", "kind": "Planned", "status": "Sent", "sent_on": add_days(nowdate(), -end),
			"expires_on": add_days(nowdate(), 30 - end), "supplied_from": add_days(nowdate(), -start), "supplied_until": add_days(nowdate(), -end),
			"recipients": [{"customer": c, "email": "x@x.test"} for c in customers]})
		doc.flags.by_system = True
		doc.insert()
		feedback._template(doc)
		return doc

	def answers(self, doc, value="6", **by_label):
		return json.dumps({q.name: {"value": by_label.get(q.label, value), "comment": "fine"} for q in doc.questions})

	def key(self, row):
		return feedback._key(row.name)

	def queued(self, doc):
		return frappe.get_all("Email Queue", filters={"reference_doctype": DOCTYPE, "reference_name": doc.name}, fields=["name", "status", "send_after"], order_by="creation")

	# ------------------------------------------------------------ who is asked --

	def test_asks_the_customers_supplied_to_since_the_last_round(self):
		self.deliver(self.a, 10)
		self.deliver(self.b, 200)
		self.assertEqual({r.customer for r in self.round().recipients}, {self.a, self.b})
		self.old_round(465, 100, customers=[self.a])
		doc = self.round()
		self.assertEqual({r.customer for r in doc.recipients}, {self.a})
		self.assertEqual([getdate(doc.supplied_from), getdate(doc.supplied_until)], [getdate(add_days(nowdate(), -100)), getdate(add_days(nowdate(), -1))])
		self.assertEqual({r.email for r in doc.recipients}, {"buyer@alpha.test", "works@alpha.test"})

	def test_the_day_the_last_round_ended_is_not_asked_about_twice(self):
		self.old_round(465, 100)
		self.deliver(self.a, 100)
		self.deliver(self.b, 99)
		self.deliver(self.c, 0)  # today belongs to the next round
		self.assertEqual({r.customer for r in self.round().recipients}, {self.b})

	def test_returns_internal_and_disabled_customers_are_not_asked(self):
		self.deliver(self.a, 5, is_return=1)
		self.deliver(self.b, 5, is_internal_customer=1)
		self.deliver(self.c, 5)
		frappe.db.set_value("Customer", self.c, "disabled", 1)
		self.assertEqual(self.round().recipients, [])

	def test_a_customer_not_supplied_to_cannot_be_added(self):
		self.deliver(self.a, 10)
		doc = self.round()
		doc.append("recipients", {"customer": self.b, "email": "buyer@beta.test"})
		self.assertRaisesRegex(frappe.ValidationError, "nothing was supplied", doc.save)

	def test_refreshing_the_list_keeps_ticks_and_added_addresses(self):
		self.deliver(self.a, 10)
		self.deliver(self.c, 10)
		doc = self.round()
		for r in doc.recipients:
			if r.email == "works@alpha.test":
				r.send = 0
			if r.customer == self.c:
				r.email = "New@gamma.test"
		doc.save()
		feedback.refresh_list(doc.name)
		got = {r.email: r.send for r in doc.reload().recipients}
		self.assertEqual(got, {"buyer@alpha.test": 1, "works@alpha.test": 0, "new@gamma.test": 1})

	# ------------------------------------------------------------ the figures --

	def test_figures_go_back_to_the_last_answer(self):
		self.deliver(self.a, 300, qty=1)
		self.deliver(self.a, 150, qty=2)
		self.deliver(self.a, 10, qty=4)
		self.deliver(self.b, 150, qty=2)
		self.deliver(self.b, 10, qty=4)
		self.old_round(565, 200, customers=[self.a, self.b])
		last = self.old_round(200, 100, customers=[self.a, self.b])
		feedback._record(last, self.b, feedback.read_answers(last, self.answers(last)), "Phone")
		doc = self.round()
		row = {r.customer: r for r in doc.recipients}
		self.assertEqual(getdate(row[self.b].stats_from), getdate(add_days(nowdate(), -100)))
		self.assertEqual(getdate(row[self.a].stats_from), getdate(add_days(nowdate(), -565)))
		self.assertEqual(feedback.figures(doc, row[self.b]).totals[0][0], "4")
		self.assertEqual(feedback.figures(doc, row[self.a]).totals[0][0], "7")

	# ------------------------------------------------------------ sending --

	def test_every_ticked_contact_gets_one_email(self):
		self.deliver(self.a, 10)
		self.deliver(self.b, 10)
		doc = self.round()
		next(r for r in doc.recipients if r.customer == self.b).send = 0
		doc.save()
		self.assertEqual(feedback.send(doc.name), 2)
		doc.reload()
		self.assertEqual(doc.status, "Sending")
		self.assertEqual({r.email: r.status for r in doc.recipients}, {"buyer@alpha.test": "Queued", "works@alpha.test": "Queued", "buyer@beta.test": "To Send"})
		self.assertEqual(len(self.queued(doc)), 2)
		self.assertRaisesRegex(frappe.ValidationError, "already", feedback.send, doc.name)
		self.assertRaisesRegex(frappe.ValidationError, "no longer be changed", doc.save)

	def test_emails_are_paced(self):
		self.deliver(self.a, 10)
		doc = self.round()
		for i in range(30):
			doc.append("recipients", {"customer": self.a, "email": f"p{i}@alpha.test"})
		doc.save()
		feedback.send(doc.name)
		self.assertEqual(len([q for q in self.queued(doc) if q.send_after]), 32 - feedback.BATCH)

	def test_no_mailbox_no_sending(self):
		self.deliver(self.a, 10)
		doc = self.round()
		frappe.db.set_value("Email Account", {"email_id": feedback.NO_REPLY}, "enable_outgoing", 0)
		self.assertRaisesRegex(frappe.ValidationError, "not connected", feedback.send, doc.name)

	def test_a_test_site_emails_only_our_own_addresses(self):
		self.deliver(self.a, 10)
		doc = self.round()
		doc.recipients[0].email = "someone@hatimcarbon.com"
		doc.save()
		with patch("frappe.utils.get_url", lambda *a: "https://staging.example.com"):
			self.assertEqual(feedback.send(doc.name), 1)
			self.assertEqual({r.status for r in doc.reload().recipients}, {"Queued", "Failed"})
		planned = self.round(fill=False, kind="Planned", send_on=nowdate(), title="P")
		planned.db_set("status", "Scheduled")
		with patch("frappe.utils.get_url", lambda *a: "https://staging.example.com"):
			feedback.run_due()
		self.assertEqual(planned.reload().status, "Scheduled")

	def test_stop_and_resume_never_email_twice(self):
		self.deliver(self.a, 10)
		self.deliver(self.b, 10)
		doc = self.round()
		feedback.send(doc.name)
		gone = doc.reload().recipients[0]
		frappe.db.set_value("Email Queue", gone.email_queue, "status", "Sent")
		self.assertEqual(feedback.stop(doc.name), 2)
		self.assertEqual(len(self.queued(doc)), 1)
		feedback._sync(doc.name)
		self.assertEqual(doc.reload().status, "Paused")
		self.assertEqual(feedback.resume(doc.name), 2)
		self.assertEqual(len(self.queued(doc)), 3)
		frappe.db.set_value("Email Queue", {"reference_name": doc.name}, "status", "Sent")
		feedback._sync(doc.name)
		doc.reload()
		self.assertEqual((doc.status, {r.status for r in doc.recipients}), ("Sent", {"Sent"}))

	def test_a_failed_email_shows_why_and_can_be_sent_again(self):
		self.deliver(self.b, 10)
		doc = self.round()
		feedback.send(doc.name)
		frappe.db.set_value("Email Queue", {"reference_name": doc.name}, {"status": "Error", "error": "Traceback\nmailbox unavailable"})
		feedback._sync(doc.name)
		row = doc.reload().recipients[0]
		self.assertEqual((row.status, row.error), ("Failed", "mailbox unavailable"))
		self.assertEqual(feedback.resume(doc.name), 1)

	# ------------------------------------------------------------ the schedule --

	def test_the_first_round_waits_for_a_person(self):
		self.deliver(self.a, 10)
		feedback.run_due()
		doc = frappe.get_doc(DOCTYPE, {"kind": "Planned"})
		self.assertEqual((doc.title, doc.status, len(doc.recipients)), ("December 2026 feedback", "Draft", 2))
		self.assertTrue(frappe.db.exists("ToDo", {"reference_name": doc.name, "allocated_to": self.manager, "status": "Open"}))
		feedback.run_due()
		self.assertEqual(frappe.db.count(DOCTYPE), 1)
		self.assertEqual(doc.reload().status, "Draft")
		feedback.send(doc.name)
		self.assertFalse(frappe.db.exists("ToDo", {"reference_name": doc.name, "allocated_to": self.manager, "status": "Open"}))

	def test_a_planned_round_sends_itself_and_leaves_the_next(self):
		self.deliver(self.a, 10)
		doc = self.round(fill=False, kind="Planned", send_on=add_days(nowdate(), 7), repeat_every="Every 4 months", use_for_later=1)
		doc.questions[0].question = "Was the grade right?"
		doc.save()
		feedback.schedule(doc.name)
		feedback.run_due()
		self.assertEqual((doc.reload().status, len(doc.recipients)), ("Scheduled", 2))
		doc.db_set("send_on", nowdate())
		feedback.run_due()
		self.assertEqual(doc.reload().status, "Sending")
		nxt = frappe.get_doc(DOCTYPE, {"status": "Scheduled"})
		self.assertEqual(getdate(nxt.send_on), getdate(add_months(nowdate(), 4)))
		self.assertEqual((nxt.repeat_every, nxt.questions[0].question, nxt.recipients), ("Every 4 months", "Was the grade right?", []))
		feedback.run_due()
		self.assertEqual(len(self.queued(doc)), 2)

	def test_a_round_that_cannot_go_tells_its_owner(self):
		doc = self.round(fill=False, kind="Planned", send_on=nowdate())
		doc.db_set("status", "Scheduled")
		with patch.object(frappe.db, "rollback"), patch.object(feedback, "_tell") as told:
			feedback.run_due()
		self.assertIn("No customer", told.call_args[0][2])
		self.assertEqual(doc.reload().status, "Scheduled")

	def planned_and_ad_hoc(self):
		self.deliver(self.a, 10)
		nxt = self.round(fill=False, kind="Planned", send_on=add_days(nowdate(), 60), repeat_every="Every 6 months", title=feedback.round_title(add_days(nowdate(), 60)))
		feedback.schedule(nxt.name)
		return nxt, self.round()

	def test_an_ad_hoc_round_asks_about_the_planned_one(self):
		nxt, doc = self.planned_and_ad_hoc()
		self.assertRaisesRegex(frappe.ValidationError, "what should happen", feedback.send, doc.name)
		doc.next_round = "Keep"
		doc.save()
		feedback.send(doc.name)
		self.assertEqual(getdate(nxt.reload().send_on), getdate(add_days(nowdate(), 60)))

	def test_an_ad_hoc_round_moves_the_planned_one(self):
		nxt, doc = self.planned_and_ad_hoc()
		doc.next_round = "Move"
		doc.save()
		feedback.send(doc.name)
		on = getdate(add_months(nowdate(), 6))
		self.assertEqual((getdate(nxt.reload().send_on), nxt.title), (on, feedback.round_title(on)))

	def test_another_date_must_be_after_this_round(self):
		nxt, doc = self.planned_and_ad_hoc()
		doc.update({"next_round": "Other", "next_round_date": add_days(nowdate(), -1)})
		doc.save()
		self.assertRaises(frappe.ValidationError, feedback.send, doc.name)
		doc.next_round_date = add_days(nowdate(), 90)
		doc.save()
		feedback.send(doc.name)
		self.assertEqual(getdate(nxt.reload().send_on), getdate(add_days(nowdate(), 90)))

	def test_questions_for_later_rounds_reach_the_planned_one(self):
		nxt, doc = self.planned_and_ad_hoc()
		doc.next_round = "Keep"
		doc.questions = doc.questions[:1]
		doc.save()
		feedback.send(doc.name)
		self.assertEqual(len(nxt.reload().questions), 6)
		self.deliver(self.a, 1)
		doc = self.round(next_round="Keep", use_for_later=1, questions=[{"label": "Only one", "question": "Only one?", "answer_type": "Rating"}], fill=False)
		doc.db_set({"supplied_until": add_days(nowdate(), -1), "supplied_from": add_days(nowdate(), -1)})
		with patch.object(feedback, "supplied", lambda *a: [self.a]):
			feedback.refresh_list(doc.name)
			doc.reload()
			self.assertFalse(any(r.send for r in doc.recipients))  # emailed by the round before, a moment ago
			for r in doc.recipients:
				r.send = 1
			doc.save()
			feedback.send(doc.name)
		self.assertEqual([q.label for q in nxt.reload().questions], ["Only one?"])

	def test_a_list_made_before_another_round_is_checked_again(self):
		self.deliver(self.a, 10)
		doc = self.round()
		self.old_round(465, 5)
		self.assertRaisesRegex(frappe.ValidationError, "Refresh List", feedback.send, doc.name)

	def test_a_list_made_early_is_made_again_a_week_before(self):
		self.deliver(self.a, 10)
		doc = self.round(kind="Planned", send_on=add_days(nowdate(), 7))
		next(r for r in doc.recipients if r.email == "works@alpha.test").send = 0
		doc.save()
		doc.db_set("supplied_until", add_days(nowdate(), -9))
		self.deliver(self.b, 2)
		feedback.run_due()
		doc.reload()
		self.assertEqual({r.email: r.send for r in doc.recipients}, {"buyer@alpha.test": 1, "works@alpha.test": 0, "buyer@beta.test": 1})
		self.assertTrue(frappe.db.exists("ToDo", {"reference_name": doc.name, "allocated_to": self.manager}))

	def test_a_new_address_of_an_unticked_customer_stays_unticked(self):
		self.deliver(self.b, 10)
		doc = self.round()
		doc.recipients[0].send = 0
		doc.save()
		self.make("Contact", first_name="n", email_ids=[{"email_id": "new@beta.test", "is_primary": 1}], links=[{"link_doctype": "Customer", "link_name": self.b}])
		feedback.refresh_list(doc.name)
		self.assertEqual({r.email: r.send for r in doc.reload().recipients}, {"buyer@beta.test": 0, "new@beta.test": 0})

	def test_moving_a_round_that_has_its_list(self):
		nxt, doc = self.planned_and_ad_hoc()
		feedback.refresh_list(nxt.name)
		doc.update({"next_round": "Move", "use_for_later": 1})
		doc.save()
		feedback.send(doc.name)
		nxt.reload().save()  # can still be edited

	def test_a_scheduled_round_keeps_a_date(self):
		nxt, doc = self.planned_and_ad_hoc()
		nxt.reload().send_on = None
		self.assertRaisesRegex(frappe.ValidationError, "needs its Send On", nxt.save)

	def test_two_people_resuming_send_once(self):
		self.deliver(self.b, 10)
		doc = self.round()
		feedback.send(doc.name)
		feedback.stop(doc.name)
		stale = frappe.get_doc(DOCTYPE, doc.name)  # what the second person read before the first one was done
		feedback.resume(doc.name)
		self.assertEqual(feedback._queue_all(stale), 0)
		self.assertEqual(len(self.queued(doc)), 1)

	def test_an_address_gets_one_email_whoever_it_buys_for(self):
		self.make("Contact", first_name="shared", email_ids=[{"email_id": "Buyer@alpha.test", "is_primary": 1}], links=[{"link_doctype": "Customer", "link_name": self.b}])
		self.make("Contact", first_name="shared", email_ids=[{"email_id": "buyer@alpha.test", "is_primary": 1}], links=[{"link_doctype": "Customer", "link_name": self.c}])
		self.deliver(self.c, 10)
		doc = self.sent()
		self.assertEqual(sorted(r.email for r in doc.recipients), ["", "buyer@alpha.test", "buyer@beta.test", "works@alpha.test"])
		self.assertEqual(len(self.queued(doc)), 3)
		draft = self.round()
		draft.append("recipients", {"customer": self.b, "email": "BUYER@alpha.test"})
		draft.append("recipients", {"customer": self.a, "email": "buyer@alpha.test"})
		with patch.object(feedback, "supplied", lambda *a: [self.a, self.b]):
			self.assertRaisesRegex(frappe.ValidationError, "in the list twice", draft.save)

	def as_one(self, *customers):
		parent = self.make("Parent Company", company_name="TF Group")
		for c in customers:
			frappe.db.set_value("Customer", c, "custom_parent_company", parent)

	def test_customers_of_one_parent_company_are_asked_as_one(self):
		self.deliver(self.a, 10, qty=3)
		self.deliver(self.b, 10, qty=4)
		self.deliver(self.c, 10, qty=5)
		doc = self.round()
		self.assertEqual({r.company for r in doc.recipients}, {self.a, self.b, self.c})
		self.as_one(self.a, self.b)
		feedback.refresh_list(doc.name)
		doc.reload()
		group = [r for r in doc.recipients if r.company == "TF Group"]
		self.assertEqual({r.email: r.customer for r in group}, {"buyer@alpha.test": self.a, "works@alpha.test": self.a, "buyer@beta.test": self.b})
		self.assertEqual(len({r.assigned_to for r in group}), 1)
		year = feedback.figures(doc, group[0])
		self.assertEqual((year.customer, year.together, year.totals[0][0]), ("TF Group", [self.a, self.b], "7"))
		feedback.send(doc.name)
		row = next(r for r in group if r.email == "buyer@beta.test")
		feedback.submit(self.key(row), self.answers(doc), "buyer@beta.test")
		self.assertEqual(feedback.answered(doc.name), {self.a, self.b})
		self.assertRaisesRegex(frappe.ValidationError, "already have", feedback.submit, self.key(group[0]), self.answers(doc), "buyer@beta.test")
		feedback.submit(self.key(group[0]), self.answers(doc, "4"), "buyer@alpha.test")
		out = feedback.results(nowdate(), request=doc.name)[0]
		self.assertEqual([(c["customer"], len(c["answers"]), c["average"]) for c in out], [("TF Group", 2, 5.0)])
		# the next round: the whole group has answered, so its figures start after this one
		self.deliver(self.a, 0)
		nxt = frappe.get_doc({"doctype": DOCTYPE, "supplied_from": doc.supplied_until})
		self.assertEqual(getdate(feedback._figures_from([self.a], nxt)), getdate(doc.supplied_until))

	def test_the_patch_sets_adani_and_leaves_what_is_set(self):
		from iso_compliance.patches import parent_companies

		adani, other = self.customer("Adani TF One", "x@adani.test"), self.customer("Adanix TF", "x@wind.test")
		theirs = self.customer("Suzlon TF")
		frappe.db.set_value("Customer", theirs, "custom_parent_company", self.make("Parent Company", company_name="TF Other"))
		parent_companies._parents()
		parent_companies._parents()
		self.assertEqual([feedback.asked_as(c) for c in (adani, other, theirs)], ["Adani", "Adanix TF", "TF Other"])

	def test_the_results_of_a_round(self):
		doc = self.sent(questions=[{"question": "Grade", "answer_type": "Rating", "comment": 1}, {"question": "Again", "answer_type": "Yes or No"}, {"question": "Else", "answer_type": "Written", "required": 0}])
		grade, again, other = [q.name for q in doc.questions]
		rows = {r.email: r for r in doc.recipients}
		for email, rating, yes, text in (("buyer@alpha.test", "6", "Yes", ""), ("works@alpha.test", "2", "No", "Late"), ("buyer@beta.test", "6", "Yes", "")):
			said = json.dumps({grade: {"value": rating, "comment": "c"}, again: {"value": yes}, other: {"value": text}})
			feedback._record(doc, rows[email].customer, feedback.read_answers(doc, said), "Survey", email)
		got = feedback.round_results(doc.name)
		self.assertEqual((got["average"], got["answered"], got["asked"], got["answers"]), (5.0, 2, 2, 3))  # Alpha 4, Beta 6
		self.assertEqual((got["questions"][0]["average"], got["questions"][0]["low"]), (5.0, 1))
		self.assertEqual(got["questions"][1]["choices"], [["Yes", 2], ["No", 1]])
		self.assertEqual([(c["customer"], c["average"], c["low"]) for c in got["customers"]], [(self.a, 4.0, True), (self.b, 6.0, False)])
		self.assertEqual([c["text"] for c in got["comments"] if c["question"] == "Else"], ["Late"])
		self.assertEqual(got["comments"][0]["rating"], 2)

	def test_an_address_emailed_lately_starts_unticked(self):
		self.sent()
		self.deliver(self.b, 0)
		with patch.object(feedback, "supplied", lambda *a: [self.b]):
			doc = self.round()
			self.assertEqual([r.send for r in doc.recipients], [0])
			self.assertEqual(feedback.wizard(doc.name)["lately"], ["buyer@beta.test"])
		frappe.db.set_value(feedback.RECIPIENT, {"status": "Queued"}, "sent_on", add_days(nowdate(), -40))
		with patch.object(feedback, "supplied", lambda *a: [self.b]):
			self.assertEqual([r.send for r in self.round().recipients], [1])

	def test_no_follow_up_within_a_week_or_after_an_answer(self):
		doc = self.sent()
		frappe.db.set_value("Email Queue", {"reference_name": doc.name}, "status", "Sent")
		feedback._sync(doc.name)
		first, second = [r.name for r in doc.recipients if r.customer == self.a]
		self.assertRaisesRegex(frappe.ValidationError, "Wait 7 days", feedback.remind, doc.name, first, "Hello")
		frappe.db.set_value(feedback.RECIPIENT, {"parent": doc.name}, "sent_on", add_days(nowdate(), -7))
		feedback.remind(doc.name, first, "Hello")
		feedback.enter_answer(doc.name, first, self.answers(doc))
		self.assertRaisesRegex(frappe.ValidationError, "already answered", feedback.remind, doc.name, second, "Hello")

	def test_the_same_question_twice(self):
		doc = self.round(fill=False)
		doc.append("questions", {"question": " product  QUALITY", "answer_type": "Rating"})
		self.assertRaisesRegex(frappe.ValidationError, "in the list twice", doc.save)

	def test_skipping_a_round_still_makes_the_next(self):
		doc = self.round(fill=False, kind="Planned", send_on=add_days(nowdate(), 3), repeat_every="Every 3 months")
		feedback.cancel_round(doc.name)
		self.assertEqual(getdate(feedback.next_planned().send_on), getdate(add_months(add_days(nowdate(), 3), 3)))

	# ------------------------------------------------------------ answers --

	def sent(self, **values):
		self.deliver(self.a, 10)
		self.deliver(self.b, 10)
		doc = self.round(**values)
		feedback.send(doc.name)
		return doc.reload()

	def test_each_kind_of_question(self):
		doc = self.sent(questions=[
			{"label": "Grade", "question": "Grade?", "answer_type": "Rating", "required": 1, "comment": 1},
			{"label": "Again", "question": "Order again?", "answer_type": "Yes or No", "required": 1},
			{"label": "Which", "question": "Which?", "answer_type": "Choose One", "options": "Brushes\nHolders", "required": 0},
			{"label": "Else", "question": "Anything else?", "answer_type": "Written", "required": 0}])
		grade, again, which, other = [q.name for q in doc.questions]
		row = doc.recipients[0]
		def send(a):
			return feedback.submit(self.key(row), json.dumps(a), "buyer@alpha.test")
		for bad in ({}, {grade: {"value": "7"}, again: {"value": "Yes"}}, {grade: {"value": "6"}, again: {"value": "Maybe"}},
				{grade: {"value": "6"}, again: {"value": "Yes"}, which: {"value": "Coal"}}, [], None):
			self.assertRaises(frappe.ValidationError, send, bad)
		send({grade: {"value": "4", "comment": "<b>ok</b>"}, again: {"value": "Yes"}, other: {"value": "Good <script>x</script>"}})
		answer = frappe.get_doc("Quality Feedback", {"custom_feedback_request": doc.name})
		self.assertEqual([(p.parameter, p.rating or "", bool(p.custom_answer)) for p in answer.parameters],
			[("Grade?", "4", False), ("Order again?", "", True), ("Anything else?", "", True)])
		self.assertNotIn("<b>", answer.parameters[0].feedback)
		self.assertNotIn("<script", answer.parameters[2].custom_answer)
		out, ratings, average = feedback.results(nowdate(), request=doc.name)
		self.assertEqual((ratings, average), ({"Grade?": 4.0}, 4.0))
		self.assertIn("Order again?: Yes", out[0]["answers"][0].comments)

	def test_a_colleague_answers_on_the_same_link_with_another_address(self):
		doc = self.sent()
		row = doc.recipients[0]
		feedback.submit(self.key(row), self.answers(doc), "buyer@alpha.test")
		self.assertRaisesRegex(frappe.ValidationError, "already have", feedback.submit, self.key(row), self.answers(doc), "BUYER@alpha.test")
		feedback.submit(self.key(row), self.answers(doc, "4"), "x@elsewhere.test")
		row.reload()
		self.assertEqual((row.status, row.answers, row.answered_by), ("Answered", 2, "buyer@alpha.test"))
		answers = feedback.results(nowdate(), request=doc.name)[0][0]["answers"]
		self.assertEqual([bool(a.other_domain) for a in answers], [False, True])
		row.db_set("answers", feedback.ANSWERS_PER_LINK)
		self.assertRaises(frappe.PermissionError, feedback.submit, self.key(row), self.answers(doc), "y@alpha.test")

	def test_expired_and_wrong_links(self):
		doc = self.sent()
		key = self.key(doc.recipients[0])
		self.assertTrue(feedback.find(key))
		self.assertIsNone(feedback.find("0" * 40))
		self.assertIsNone(feedback.find(["x"]))
		doc.db_set("expires_on", add_days(nowdate(), -1))
		self.assertIsNone(feedback.find(key))

	def test_an_answer_during_sending_is_kept(self):
		doc = self.sent()
		row = doc.recipients[0]
		feedback.submit(self.key(row), self.answers(doc), "buyer@alpha.test")
		frappe.db.set_value("Email Queue", {"reference_name": doc.name}, "status", "Sent")
		feedback._sync(doc.name)
		self.assertEqual(row.reload().status, "Answered")

	def test_a_low_rating_opens_one_issue(self):
		doc = self.sent()
		mine = [r for r in doc.recipients if r.customer == self.a]
		for r, by in zip(mine, ("buyer@alpha.test", "works@alpha.test"), strict=True):
			feedback.submit(self.key(r), self.answers(doc, "2"), by)
			feedback.follow_up(frappe.db.get_value("Quality Feedback", {"custom_submitted_by": by}), doc.name)
		self.assertEqual(frappe.db.count("Issue", {"customer": self.a}), 1)
		self.assertTrue(all(r.reload().issue for r in mine))

	def test_the_follow_up_task_ends_when_all_have_answered(self):
		doc = self.sent()
		seller = doc.recipients[0].assigned_to
		def tasks():
			return frappe.db.count("ToDo", {"reference_name": doc.name, "allocated_to": seller, "status": "Open"})
		self.assertEqual(tasks(), 1)
		for customer in {r.customer for r in doc.recipients if r.assigned_to == seller}:
			row = next(r for r in doc.recipients if r.customer == customer)
			name = feedback.enter_answer(doc.name, row.name, self.answers(doc))
			feedback.follow_up(name, doc.name)
		self.assertEqual(tasks(), 0)

	def test_an_answer_typed_into_erpnext_counts(self):
		doc = self.sent()
		typed = frappe.get_doc({"doctype": "Quality Feedback", "template": feedback.TEMPLATE, "document_type": "Customer", "document_name": self.b,
			"parameters": [{"parameter": p.parameter, "rating": "5"} for p in frappe.get_doc("Quality Feedback Template", feedback.TEMPLATE).parameters]}).insert()
		self.assertEqual(typed.reload().custom_feedback_request, doc.name)
		self.assertIn(self.b, feedback.answered(doc.name))

	# ------------------------------------------------------------ who may do what --

	def test_only_managers_send_and_a_seller_follows_up_their_own(self):
		doc = self.sent()
		frappe.db.set_value("Email Queue", {"reference_name": doc.name}, "status", "Sent")
		feedback._sync(doc.name)
		frappe.db.set_value(feedback.RECIPIENT, {"parent": doc.name}, "sent_on", add_days(nowdate(), -7))
		row = doc.reload().recipients[0]
		other = next(s for s in self.sellers if s != row.assigned_to)
		frappe.set_user(other)
		self.assertRaises(frappe.PermissionError, feedback.stop, doc.name)
		self.assertRaises(frappe.PermissionError, feedback.send, doc.name)
		self.assertRaises(frappe.PermissionError, feedback.remind, doc.name, row.name, "Hello")
		frappe.set_user(row.assigned_to)
		feedback.progress(doc.name)
		feedback.remind(doc.name, row.name, "Hello")
		feedback.enter_answer(doc.name, row.name, self.answers(doc))
		frappe.set_user(self.manager)
		self.assertRaises(frappe.ValidationError, feedback.send, doc.name)

	def test_the_status_cannot_be_set_from_the_form(self):
		doc = self.round(fill=False)
		doc.status = "Sent"
		doc.save()
		self.assertEqual(doc.reload().status, "Draft")

	# ------------------------------------------------------------ the page --

	def open(self, **args):
		frappe.local.form_dict = frappe._dict(args)
		context = frappe._dict()
		page.get_context(context)
		return context

	def test_the_page_shows_totals_only_until_it_is_answered(self):
		doc = self.sent()
		set_request(path="/customer-feedback")
		frappe.local.request_ip = "127.0.0.1"
		frappe.set_user("Guest")
		row = doc.recipients[0]
		context = self.open(key=self.key(row))
		self.assertEqual((len(context.questions), context.year.totals[0][0]), (6, "10"))
		self.assertNotIn("DN", str(context.year))
		feedback.submit(self.key(row), self.answers(doc), "buyer@alpha.test")
		self.assertIsNone(self.open(key=self.key(row)).year)
		self.assertRaises(frappe.PermissionError, self.open, preview=doc.name)
		frappe.set_user(self.manager)
		self.assertTrue(self.open(preview=doc.name).year.totals)

	def test_a_test_email_goes_to_oneself(self):
		self.deliver(self.a, 10)
		doc = self.round()
		frappe.set_user(self.manager)
		self.assertEqual(feedback.send_test(doc.name), self.manager)
		self.assertEqual(len(self.queued(doc)), 1)
		self.assertEqual({r.status for r in doc.reload().recipients}, {"To Send"})
