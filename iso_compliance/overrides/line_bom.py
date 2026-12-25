# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""The BOM travels with bought material: Sales Order → Purchase Order →
Purchase Receipt → Batch → label and incoming inspection.

An item code here is a generic shape; the BOM is the customer's drawing, and one
item can have fourteen. So the BOM is only ever the one on the order the line
came from, or one somebody chose. **The item's default BOM is never filled in**:
a line whose order names no BOM stays blank (Abdeali, 25-12-2026).

ERPNext's own `bom` field on these lines cannot hold it: BuyingController
empties it on every save of a document that is not old-style subcontracting.

`Batch.custom_bom_no` is the one answer to "which BOM is this batch":
made here, from its Work Order (overrides/batch.py); bought, from its receipt
line; otherwise somebody picks it on the Batch. Read that field, do not derive it.
"""

import frappe
from frappe import _

FIELD = "custom_bom_no"
MODULE = "ISO Compliance"


def _bom_filter(item_field):
	return frappe.as_json([["BOM", "item", "=", f"eval:doc.{item_field}"], ["BOM", "docstatus", "=", 1],
	                       ["BOM", "is_active", "=", 1]], indent=None)


def _field(insert_after, item_field, **kw):
	return dict(fieldname=FIELD, fieldtype="Link", options="BOM", label="BOM", insert_after=insert_after,
	            link_filters=_bom_filter(item_field), module=MODULE, **kw)


def create_fields():
	from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

	# not printed: a BOM number can carry a customer's name, and these go to suppliers
	create_custom_fields({
		"Purchase Order Item": [_field("item_name", "item_code", print_hide=1,
		                               description="From the Sales Order line, or chosen here. Never the item's default.")],
		"Purchase Receipt Item": [_field("item_name", "item_code", print_hide=1,
		                                 description="From the Purchase Order line, or chosen here. The incoming inspection uses its plan.")],
		"Batch": [_field("item_name", "item", in_standard_filter=1,
		                 description="From the Work Order or the Purchase Receipt. Choose it here if it is blank. Printed on the stock label.")],
	}, update=True)


# ------------------------------------------- Purchase Order and Receipt --


def pull_from_order(doc, method=None):
	"""Blank lines take the BOM of the order line they came from."""
	for row in doc.get("items") or []:
		if row.get(FIELD) and not _belongs(row.get(FIELD), row.item_code):
			# the picker offers only the item's BOMs, so the item was changed afterwards
			frappe.msgprint(_("Row {0}: BOM {1} is not for item {2}, so it was removed.").format(
				row.idx, frappe.bold(row.get(FIELD)), frappe.bold(row.item_code)), indicator="orange", title=_("BOM"))
			row.set(FIELD, None)
		if not row.get(FIELD):
			row.set(FIELD, _order_bom(row))


def _order_bom(row) -> str | None:
	"""The Purchase Order line's BOM, else the Sales Order line's (which also
	covers a Purchase Order made before its lines carried a BOM)."""
	for doctype, link, field in (("Purchase Order Item", "purchase_order_item", FIELD),
	                             ("Sales Order Item", "sales_order_item", "bom_no")):
		bom = row.get(link) and frappe.db.get_value(doctype, row.get(link), field)
		if bom and _belongs(bom, row.item_code, submitted=True):
			return bom
	return None


def _belongs(bom, item_code, submitted=False) -> bool:
	"""The BOM is for this item. `submitted`: and not cancelled since the order
	was placed, which would stop the document from saving."""
	b = frappe.db.get_value("BOM", bom, ["item", "docstatus"], as_dict=True)
	if not b or (submitted and b.docstatus != 1):
		return False
	return b.item in (item_code, frappe.get_cached_value("Item", item_code, "variant_of"))


# ----------------------------------------------------------------- Batch --


def receipt_to_batches(doc, method=None):
	"""The batches a receipt line brought in take its BOM. A batch that already
	has one keeps it: it was made here, or somebody chose it."""
	if doc.get("is_return"):
		return
	for row in doc.get("items") or []:
		if not row.get(FIELD):
			continue
		# the bundle is made while the receipt posts, so read it from the database
		bundle = frappe.db.get_value("Purchase Receipt Item", row.name, "serial_and_batch_bundle")
		batches = {row.get("batch_no")}
		if bundle:
			batches.update(frappe.get_all("Serial and Batch Entry", filters={"parent": bundle}, pluck="batch_no"))
		for batch in filter(None, batches):
			if not frappe.db.get_value("Batch", batch, FIELD):
				frappe.db.set_value("Batch", batch, FIELD, row.get(FIELD))


def batch_boms(batches) -> dict[str, str]:
	"""{batch: BOM} for the batches that have one."""
	batches = [b for b in batches if b]
	if not batches:
		return {}
	return dict(frappe.get_all("Batch", filters={"name": ("in", batches), FIELD: ("is", "set")},
	                           fields=["name", FIELD], as_list=True))


# ------------------------------------------------------------ Inspection --


def receipt_bom(receipt, item_code, row=None) -> str | None:
	"""The BOM of the receipt line an inspection is for. Without the line, only
	when every line of the item has the same one."""
	filters = {"parent": receipt, "item_code": item_code, **({"name": row} if row else {})}
	boms = set(frappe.get_all("Purchase Receipt Item", filters=filters, pluck=FIELD))
	return boms.pop() if len(boms) == 1 else None
