# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""SOP-006 step 3: a batch of incoming material knows who supplied it.

ERPNext ships `Batch.supplier` and creates the batch itself during the goods
receipt, but never fills the field: of 355 batches born from Purchase Receipts,
not one recorded a supplier. The batch is how identity travels into production --
it is what a Stock Entry selects and what a traceability question starts from --
so a batch that cannot name its supplier breaks the chain at its first link.

The field is ERPNext's own; this only populates it, from the receipt the batch
already points at.
"""

import frappe


def before_insert(doc, method=None):
	set_supplier_from_source(doc)
	set_bom_from_work_order(doc)


def set_supplier_from_source(doc) -> bool:
	"""Copy the supplier off the source receipt. Returns True if it set anything."""
	if doc.get("supplier") or doc.get("reference_doctype") != "Purchase Receipt":
		return False
	if not doc.get("reference_name"):
		return False

	supplier = frappe.db.get_value("Purchase Receipt", doc.reference_name, "supplier")
	if not supplier:
		return False

	doc.supplier = supplier
	return True


def set_bom_from_work_order(doc):
	"""A batch we make is of its Work Order's BOM. A bought batch takes its
	receipt line's when the receipt posts (line_bom.receipt_to_batches)."""
	if doc.get("custom_bom_no") or doc.get("reference_doctype") != "Work Order" or not doc.get("reference_name"):
		return
	wo = frappe.db.get_value("Work Order", doc.reference_name, ["production_item", "bom_no"], as_dict=True)
	if wo and wo.production_item == doc.item:
		doc.custom_bom_no = wo.bom_no
