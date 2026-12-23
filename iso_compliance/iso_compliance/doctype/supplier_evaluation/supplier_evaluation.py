# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""FRM-005: the supplier evaluation behind every approval on REG-007 (SOP-005).

The criteria come from the Supplier Evaluation Template of the supplier's
category -- Critical or Non-Critical -- which Quality maintains. Criteria the
system can measure (acceptance and on-time delivery) are pre-rated from the
last twelve months of Purchase Receipts, so the evaluator judges only what
genuinely needs judgment. The template also sets the re-evaluation interval,
so the next review date fills itself. Submitting writes the decision onto the
Supplier record: the evaluation is the evidence, the master carries the
state, and REG-007 reads the master.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, add_months, cint, flt, getdate, today

ACCEPTANCE = "Acceptance % from receipts"
ON_TIME = "On-time % from receipts"

#: Before templates were records, the two data-backed criteria were known by
#: name; evaluations from then still carry these rows without auto_rate.
LEGACY_AUTO = {
	"Quality of supplied product / service": ACCEPTANCE,
	"On-time delivery / service": ON_TIME,
}

#: The raw-material item groups whose suppliers are evaluated (Abdeali, 05-12-2026): ticked by the
#: supplier_evaluation_scope patch, and by any Purchase Order with a line from them (overrides/purchase_order.py).
RAW_MATERIAL_GROUPS = (
	"Carbon Block",
	"Terminal",
	"Copper Wire",
	"Sheet Metal",
	"Spring Assemblies",
	"Brush Holder",
)

#: Score-to-decision suggestion shown beside the evaluator's own choice.
DECISION_BANDS = ((80, "Approved"), (60, "Provisional"), (0, "Not Approved"))
#: Decisions from best to worst: one above the suggestion needs a reason.
DECISION_RANK = ("Suspended", "Not Approved", "Provisional", "Approved")

#: Percentage-to-rating bands for the computed criteria.
RATING_BANDS = ((95, "5"), (90, "4"), (80, "3"), (60, "2"), (0, "1"))


#: What each star means, per criterion (SOP-005; Abdeali, 23 Dec 2026). Index 0 is one star.
#: The two computed criteria follow RATING_BANDS; the rest are the evaluator's judgement
#: over the last 12 months (or the trial order for a new supplier).
RATING_GUIDE = {
	"Quality of supplied product / service": [
		"Below 60% accepted", "60-79% accepted", "80-89% accepted", "90-94% accepted", "95% or more accepted",
	],
	"On-time delivery / service": [
		"Below 60% on time", "60-79% on time", "80-89% on time", "90-94% on time", "95% or more on time",
	],
	"Technical capability": [
		"Cannot make to our drawing or specification",
		"Makes to drawing only after repeated clarification; tolerances often missed",
		"Makes to drawing; our incoming inspection still finds occasional errors",
		"Makes to drawing and tolerance; inspects key characteristics and sends results",
		"Makes to drawing and tolerance with own test equipment; suggests improvements",
	],
	"Price / commercial competitiveness": [
		"Well above market with no reason given, or prices change without notice",
		"More than 10% above the best comparable quote",
		"Within 10% of the best comparable quote",
		"Within 5% of the best comparable quote; terms as agreed",
		"Best or within 2% of the best quote; holds price for the agreed period",
	],
	"Capacity / resource availability": [
		"Cannot supply our normal monthly quantity",
		"Normal quantity only with part deliveries",
		"Normal quantity on time; peaks are late",
		"Normal quantity on time; peaks with notice",
		"Peaks at normal lead time, or keeps stock for us",
	],
	"Statutory / regulatory compliance": [
		"GST registration cancelled or not valid, or a required licence missing",
		"Repeated GST or e-way bill errors, or late filing that blocks our input credit",
		"Some document errors, corrected when asked",
		"One document error, corrected at once",
		"GST, e-invoice, e-way bill and licences correct; no issues",
	],
	"Management system / certifications": [
		"No quality checks",
		"Basic checks, few or no records",
		"No certificate, but documented inspection and test records",
		"ISO 9001 certificate, renewal pending or from a body that is not accredited",
		"Valid ISO 9001 (or IATF 16949) certificate from an accredited body",
	],
	"Communication & responsiveness": [
		"Does not respond",
		"Responds only after repeated follow-up",
		"Responds after a reminder",
		"Responds within 2 working days",
		"Responds the same working day; warns of delays before the due date",
	],
	"Corrective action effectiveness": [
		"No response to a complaint or CAR",
		"Responded, but the problem came back",
		"Responded late or without a root cause",
		"Root cause and fix within 30 days; no recurrence",
		"Root cause and fix within 15 days; no recurrence (or no complaint in 12 months)",
	],
}


def _pct_to_rating(pct):
	for floor, rating in RATING_BANDS:
		if flt(pct) >= floor:
			return rating
	return "1"


class SupplierEvaluation(Document):
	def onload(self):
		self.set_onload("rating_guide", RATING_GUIDE)

	def validate(self):
		self.default_category()
		self.seed_criteria()
		self.compute_metrics()
		self.suggest_ratings()
		self.compute_score()
		self.default_next_review()

	def before_submit(self):
		if not self.approval_status:
			frappe.throw(
				_("Record the evaluation decision (approval status) before submitting."),
				title=_("Decision Missing"),
			)
		unrated = [row.criterion for row in self.criteria if not row.rating]
		if unrated:
			frappe.throw(
				_("Rate every criterion (1-5) before submitting. Unrated: {0}").format(
					frappe.bold(len(unrated))
				),
				title=_("Evaluation Incomplete"),
			)
		if not (self.summary or "").strip():
			frappe.throw(
				_("Write the evaluator's remarks: what you saw that supports these ratings and the decision."),
				title=_("Remarks Missing"),
			)
		if (
			self.recommended_status in DECISION_RANK
			and DECISION_RANK.index(self.approval_status) > DECISION_RANK.index(self.recommended_status)
			and not (self.summary or "").strip()
		):
			frappe.throw(_("Give the reason for approving above the score"), title=_("Reason Missing"))

	def on_submit(self):
		self.write_to_supplier()

	def on_cancel(self):
		"""If the supplier shows this evaluation's decision, it goes back to the latest evaluation still
		submitted, or to none. Cancelling one it does not show leaves the supplier as it is."""
		shown = frappe.db.get_value(
			"Supplier", self.supplier, ["custom_approval_status", "custom_score", "custom_reapproval_due"], as_dict=True
		)
		if not shown or (shown.custom_approval_status, flt(shown.custom_score), shown.custom_reapproval_due) != (
			self.approval_status, flt(self.overall_score), getdate(self.next_review_date) if self.next_review_date else None
		):
			return
		latest = frappe.get_all(
			"Supplier Evaluation",
			filters={"supplier": self.supplier, "docstatus": 1, "name": ["!=", self.name]},
			pluck="name",
			order_by="evaluation_date desc, creation desc",
			limit=1,
		)
		if latest:
			frappe.get_doc("Supplier Evaluation", latest[0]).write_to_supplier(restoring=True)
			return
		frappe.db.set_value(
			"Supplier",
			self.supplier,
			{
				"custom_approval_status": None,
				"custom_score": 0,
				"custom_rating": 0,
				"custom_approved_on": None,
				"custom_approved_by": None,
				"custom_reapproval_due": None,
			},
		)

	def default_category(self):
		if not self.category and self.supplier:
			self.category = frappe.db.get_value("Supplier", self.supplier, "custom_category")
		if not self.category:
			frappe.throw(_("Choose the supplier category (Critical or Non-Critical)."), title=_("Category Missing"))

	def _template(self):
		if not frappe.db.exists("Supplier Evaluation Template", self.category):
			frappe.throw(
				_("No Supplier Evaluation Template exists for {0} suppliers. Quality must create one first.").format(
					frappe.bold(_(self.category))
				),
				title=_("Template Missing"),
			)
		return frappe.get_cached_doc("Supplier Evaluation Template", self.category)

	def seed_criteria(self):
		"""Load the criteria of the category's template. On a draft, a change
		of category swaps templates; recorded ratings for the old template do
		not carry over, and the pre-rated rows recompute. A submitted
		evaluation keeps the criteria it was scored on."""
		if self.docstatus != 0:
			return
		template = self._template()
		self.template = template.name
		current = [(row.criterion, flt(row.weight)) for row in self.criteria]
		expected = [(row.criterion, flt(row.weight)) for row in template.criteria]
		if current == expected:
			return
		if current and any(row.rating for row in self.criteria):
			frappe.msgprint(
				_("Criteria reloaded from the {0} template; check the ratings again.").format(_(self.category))
			)
		self.set("criteria", [])
		for row in template.criteria:
			self.append(
				"criteria", {"criterion": row.criterion, "weight": row.weight, "auto_rate": row.auto_rate}
			)

	def compute_metrics(self):
		"""Acceptance and on-time percentages from the last 12 months of
		submitted Purchase Receipts. Absent data leaves the fields empty and
		the matching criteria to human judgment."""
		self.on_time_delivery_pct = None
		self.acceptance_pct = None
		self.metrics_basis = None
		if not self.supplier or self.docstatus != 0:
			return
		rows = frappe.db.sql(
			"""
			select pri.qty, pri.received_qty, pri.rejected_qty,
				pr.posting_date, po_item.schedule_date
			from `tabPurchase Receipt Item` pri
			join `tabPurchase Receipt` pr on pr.name = pri.parent
			left join `tabPurchase Order Item` po_item on po_item.name = pri.purchase_order_item
			where pr.docstatus = 1 and pr.supplier = %s and pr.posting_date >= %s
			""",
			(self.supplier, add_days(today(), -365)),
			as_dict=True,
		)
		if not rows:
			self.metrics_basis = _("No submitted Purchase Receipts in the last 12 months")
			return
		received = sum(flt(r.received_qty) or flt(r.qty) for r in rows)
		rejected = sum(flt(r.rejected_qty) for r in rows)
		if received:
			self.acceptance_pct = (received - rejected) / received * 100
		scheduled = [r for r in rows if r.schedule_date]
		if scheduled:
			on_time = len([r for r in scheduled if r.posting_date <= r.schedule_date])
			self.on_time_delivery_pct = on_time / len(scheduled) * 100
		self.metrics_basis = _("{0} receipt lines, last 12 months").format(len(rows))

	def suggest_ratings(self):
		"""Pre-rate the two data-backed criteria from the computed metrics.
		Only empty ratings are filled; an evaluator's override stands."""
		for row in self.criteria:
			if row.rating:
				continue
			source = row.auto_rate or LEGACY_AUTO.get(row.criterion)
			if source == ACCEPTANCE and self.acceptance_pct is not None:
				row.rating = _pct_to_rating(self.acceptance_pct)
				if not row.remarks:
					row.remarks = _("auto: {0}% accepted, last 12 months").format(
						round(flt(self.acceptance_pct), 1)
					)
			elif source == ON_TIME and self.on_time_delivery_pct is not None:
				row.rating = _pct_to_rating(self.on_time_delivery_pct)
				if not row.remarks:
					row.remarks = _("auto: {0}% on time, last 12 months").format(
						round(flt(self.on_time_delivery_pct), 1)
					)

	def compute_score(self):
		total = 0.0
		for row in self.criteria:
			row.weighted_score = flt(row.weight) * cint(row.rating) / 5 if row.rating else 0
			total += row.weighted_score
		self.overall_score = total
		self.recommended_status = None
		if self.criteria and all(row.rating for row in self.criteria):
			self.recommended_status = next(status for floor, status in DECISION_BANDS if total >= floor)

	def default_next_review(self):
		"""Always the evaluation date plus the supplier's own interval if set,
		else the template's, so the date on the form is the one the supplier
		will carry."""
		if self.docstatus != 0:
			return
		months = (
			cint(frappe.db.get_value("Supplier", self.supplier, "custom_evaluation_every"))
			or cint(frappe.db.get_value("Supplier Evaluation Template", self.category, "review_months"))
			or 12
		)
		self.next_review_date = add_months(self.evaluation_date or today(), months)

	def write_to_supplier(self, restoring=False):
		"""The submitted decision becomes the supplier's state. db.set_value,
		because the evaluator's authority over the evaluation is the approval;
		they need no write permission on the Supplier master itself. Put back
		on cancelling a later one (on_cancel), it keeps its own approval: when and
		by whom it was submitted, as Frappe recorded it (Version)."""
		approved_on, approved_by = today(), frappe.session.user
		if restoring:
			submitted = frappe.get_all(
				"Version",
				filters={"ref_doctype": self.doctype, "docname": self.name, "data": ["like", '%"docstatus",0,1%']},
				fields=["creation", "owner"],
				order_by="creation desc",
				limit=1,
			)
			approved_on, approved_by = (
				(getdate(submitted[0].creation), submitted[0].owner) if submitted else (self.evaluation_date, self.owner)
			)
		updates = {
			"custom_approval_status": self.approval_status,
			"custom_score": self.overall_score,
			"custom_rating": flt(self.overall_score) / 100,
			"custom_approved_on": approved_on,
			"custom_approved_by": approved_by,
			"custom_reapproval_due": self.next_review_date,
		}
		if self.category:
			updates["custom_category"] = self.category
		frappe.db.set_value("Supplier", self.supplier, updates)
