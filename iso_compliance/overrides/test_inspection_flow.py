"""Lots in the stock unit: an item bought in Kg but stocked in Nos or Metre is
inspected and released by the sheets or metres (overrides/inspection_flow.py).

Plain unittest with the database mocked:
    cd sites && ../env/bin/python -m unittest iso_compliance.overrides.test_inspection_flow
"""

import unittest
from unittest import mock

import frappe

from iso_compliance.overrides import inspection_flow as flow

WH = "Inspection Required - HCCPL"


def receipt_row(**kw):
	"""14.27 kg of sheet, received as 10 sheets."""
	return frappe._dict({
		"name": "ROW-1", "idx": 1, "item_code": "ST100705", "item_name": "SS Sheet", "qty": 14.27, "uom": "Kg",
		"stock_uom": "Nos", "conversion_factor": 0.700770848, "stock_qty": 10, "warehouse": WH,
		"custom_release_warehouse": "Stores - HCCPL", **kw})


def manufacture_row(**kw):
	return frappe._dict({
		"name": "ROW-1", "idx": 1, "item_code": "FG-1", "item_name": "Brush", "qty": 2, "uom": "Box",
		"stock_uom": "Nos", "transfer_qty": 200, "t_warehouse": WH,
		"custom_release_warehouse": "Finished Goods - HCCPL", **kw})


def inspection(doctype="Purchase Receipt", **kw):
	return frappe._dict({
		"name": "QI-1", "docstatus": 0, "status": "Accepted", "reference_type": doctype, "reference_name": "DOC-1",
		"child_row_reference": "ROW-1", "item_code": "ST100705", **kw})


class TestLotInStockUnit(unittest.TestCase):
	def setUp(self):
		patches = (
			mock.patch.object(flow, "_is_inspection_warehouse", lambda w: w == WH),
			mock.patch.object(flow, "_warehouse", lambda company, base: f"{base} - HCCPL"),
			mock.patch.object(flow, "_row_batch", lambda row: None),
			mock.patch.object(flow, "_sync_pending", lambda *a: None),
			mock.patch.object(flow.frappe, "session", frappe._dict(user="ramiz"), create=True),
		)
		for p in patches:
			p.start()
			self.addCleanup(p.stop)

	def source(self, row):
		"""The row as the database returns it: only the fields asked for."""
		def get_value(doctype, filters, fields, as_dict=False):
			return frappe._dict({f: row[f] for f in fields})
		return mock.patch.object(flow.frappe.db, "get_value", side_effect=get_value)

	def test_receipt_lot_is_the_stock_quantity(self):
		with self.source(receipt_row()):
			doc = inspection()
			flow.qi_validate(doc)
		self.assertEqual(doc.custom_lot_qty, 10)

	def test_same_unit_is_unchanged(self):
		with self.source(receipt_row(qty=27, uom="Nos", conversion_factor=1, stock_qty=27)):
			doc = inspection()
			flow.qi_validate(doc)
		self.assertEqual(doc.custom_lot_qty, 27)

	def test_manufacture_lot_is_the_stock_quantity(self):
		with self.source(manufacture_row()):
			doc = inspection("Stock Entry")
			flow.qi_validate(doc)
		self.assertEqual(doc.custom_lot_qty, 200)

	def test_blank_quantities_accept_the_stock_quantity(self):
		with self.source(receipt_row()):
			doc = inspection()
			flow.qi_before_submit(doc)
		self.assertEqual((doc.custom_lot_qty, doc.custom_accepted_qty), (10, 10))

	def test_rejected_lot_is_the_stock_quantity(self):
		with self.source(receipt_row()):
			doc = inspection(status="Rejected")
			flow.qi_before_submit(doc)
		self.assertEqual((doc.custom_lot_qty, doc.custom_rejected_qty), (10, 10))

	def test_waiting_and_start_use_the_stock_quantity(self):
		from iso_compliance.qi import inspection as qi

		for doctype, row, lot in (("Purchase Receipt", receipt_row(), 10), ("Stock Entry", manufacture_row(), 200)):
			doc = frappe._dict(docstatus=1)
			doc["items"] = [row]
			parent = mock.Mock(wraps=doc, docstatus=1, get=doc.get)
			parent.items = [row]
			with mock.patch.object(flow.frappe, "has_permission", create=True), \
					mock.patch.object(flow.frappe, "get_doc", return_value=parent), \
					mock.patch.object(flow.frappe.db, "get_value", return_value=None), \
					mock.patch.object(qi, "default_sample", lambda q: q), \
					mock.patch.object(qi, "_check_can_inspect", lambda: None), \
					mock.patch.object(flow, "_wo_customer", lambda wo: None), \
					mock.patch.object(flow, "_open_inspection") as opened:
				w = flow.waiting(doctype, "DOC-1")[0]
				flow.start_inspection(doctype, "DOC-1", "ROW-1", 1)
			self.assertEqual((w["qty"], w["default_sample"], w["uom"]), (lot, lot, "Nos"))
			self.assertEqual(opened.call_args.kwargs["lot"], lot)


if __name__ == "__main__":
	unittest.main()
