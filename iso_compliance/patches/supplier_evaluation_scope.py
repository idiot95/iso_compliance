# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""Evaluate only the suppliers of raw material (Abdeali, 05-12-2026).

Until now the daily job drafted an FRM-005 evaluation for every supplier whose
re-approval came due, so 957 suppliers produced 842 untouched drafts, and every
Purchase Order to an unevaluated supplier was locked. From here a supplier is
evaluated only if "Evaluate this supplier" is ticked (custom_evaluation_required).

Set once, idempotent, then the ticks are Purchase's and Quality's to change:

1. Tick every supplier with a submitted Purchase Order in the last 12 months
   carrying an item from the raw-material groups below, and make them Critical.
   A Critical supplier whose re-approval was set two years out by a Non-Critical
   evaluation is brought forward to its approval date plus the Critical interval.
2. Delete the draft evaluations of every supplier left unticked. They were made
   by the job and never filled in. Submitted evaluations stay as the record, and
   so does any draft an Issue links to.
"""

import frappe
from frappe.utils import add_days, add_months, cint, getdate, today

RAW_MATERIAL_GROUPS = (
	"Carbon Block",
	"Terminal",
	"Copper Wire",
	"Sheet Metal",
	"Spring Assemblies",
	"Brush Holder",
)


def execute():
	# Migrate syncs fixtures after post_model_sync patches; the fields this
	# patch writes arrive in that sync (see sop_006_incoming_inspection).
	from frappe.utils.fixtures import sync_fixtures

	sync_fixtures("iso_compliance")

	suppliers = raw_material_suppliers()
	tick(suppliers)
	delete_unticked_drafts()


def raw_material_suppliers():
	return frappe.db.sql_list(
		"""
		select distinct po.supplier
		from `tabPurchase Order` po
		join `tabPurchase Order Item` poi on poi.parent = po.name
		where po.docstatus = 1
			and po.transaction_date >= %(since)s
			and poi.item_group in %(groups)s
		""",
		{"since": add_days(today(), -365), "groups": RAW_MATERIAL_GROUPS},
	)


def tick(suppliers):
	months = cint(frappe.db.get_value("Supplier Evaluation Template", "Critical", "review_months")) or 12
	for name in suppliers:
		row = frappe.db.get_value(
			"Supplier", name, ["custom_evaluation_required", "custom_approved_on", "custom_reapproval_due"], as_dict=True
		)
		if not row or row.custom_evaluation_required:
			continue
		updates = {"custom_evaluation_required": 1, "custom_category": "Critical"}
		if row.custom_approved_on and row.custom_reapproval_due:
			due = add_months(row.custom_approved_on, months)
			if getdate(row.custom_reapproval_due) > getdate(due):
				updates["custom_reapproval_due"] = due
		frappe.db.set_value("Supplier", name, updates, update_modified=False)
	print(f"iso_compliance: {len(suppliers)} raw-material suppliers ticked for evaluation")


def delete_unticked_drafts():
	linked = ""
	if frappe.db.has_column("Issue", "custom_supplier_evaluation"):
		linked = "and not exists (select 1 from `tabIssue` i where i.custom_supplier_evaluation = ev.name)"
	drafts = frappe.db.sql_list(
		f"""
		select ev.name
		from `tabSupplier Evaluation` ev
		join `tabSupplier` s on s.name = ev.supplier
		where ev.docstatus = 0 and ifnull(s.custom_evaluation_required, 0) = 0
			{linked}
		"""
	)
	for name in drafts:
		frappe.delete_doc("Supplier Evaluation", name, ignore_permissions=True, force=True)
	print(f"iso_compliance: {len(drafts)} draft evaluations of unticked suppliers deleted")
