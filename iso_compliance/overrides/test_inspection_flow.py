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
		"child_row_reference": "ROW-1", "item_code": "ST100705", "get_doc_before_save": lambda: None, **kw})


class TestLotInStockUnit(unittest.TestCase):
	def setUp(self):
		patches = (
			mock.patch.object(flow, "_is_inspection_warehouse", lambda w: w == WH),
			mock.patch.object(flow, "_warehouse", lambda company, base: f"{base} - HCCPL"),
			mock.patch.object(flow, "_row_batch", lambda row: None),
			mock.patch.object(flow, "_sync_pending", lambda *a: None),
			mock.patch.object(flow, "lot_units", lambda item, lot: {
				"inspection_uom": None, "count": None, "stock_uom": "Nos", "default_sample": lot}),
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
					mock.patch.object(qi, "_check_can_inspect", lambda: None), \
					mock.patch.object(flow, "_wo_customer", lambda wo: None), \
					mock.patch.object(flow, "_open_inspection") as opened:
				w = flow.waiting(doctype, "DOC-1")[0]
				flow.start_inspection(doctype, "DOC-1", "ROW-1", 1)
			self.assertEqual((w["qty"], w["default_sample"], w["uom"]), (lot, lot, "Nos"))
			self.assertEqual(opened.call_args.kwargs["lot"], lot)


def throw(msg, *a, **kw):
	raise ValueError(msg)


class TestInspectionUnit(unittest.TestCase):
	"""30 m of rod, bought as 148 kg, inspected as 10 rods."""

	def setUp(self):
		for p in (mock.patch.object(flow.frappe, "throw", throw), mock.patch.object(flow, "_", lambda s: s)):
			p.start()
			self.addCleanup(p.stop)

	def units(self, uom="Nos", factor=3, lot=30):
		from iso_compliance.qi import inspection as qi

		with mock.patch.object(flow.frappe, "get_cached_value", return_value=("Meter", uom), create=True), \
				mock.patch.object(flow.frappe.db, "get_value", return_value=factor), \
				mock.patch.object(qi, "default_sample", lambda q: q):
			return flow.lot_units("ST101552", lot)

	def doc(self, **kw):
		return frappe._dict({"custom_inspection_uom": "Nos", "custom_lot_count": 10, "custom_lot_qty": 30, **kw})

	def stock(self, doc, before=None):
		flow._counts_to_stock(doc, before)
		return (doc.custom_accepted_count, doc.custom_rejected_count, doc.custom_accepted_qty, doc.custom_rejected_qty)

	def test_lot_is_counted_in_the_inspection_unit(self):
		self.assertEqual(self.units()["count"], 10)
		self.assertEqual(self.units(lot=30.12)["count"], 10)

	def test_no_factor_asks_for_the_count(self):
		u = self.units(factor=None)
		self.assertEqual((u["inspection_uom"], u["count"], u["default_sample"]), ("Nos", None, 1))

	def test_no_inspection_unit_keeps_the_stock_unit(self):
		for uom in (None, "Meter"):
			self.assertIsNone(self.units(uom=uom)["inspection_uom"])

	def test_sample_is_limited_by_pieces_not_metres(self):
		short = self.units(factor=0.5, lot=2.5)  # five pieces of 0.5 m
		self.assertEqual(flow.lot_fields(short, 2.5, 5)["sample_size"], 5)
		with self.assertRaises(ValueError):
			flow.lot_fields(short, 2.5, 6)
		self.assertEqual(flow.lot_fields(short, 2.5, 6, 7)["custom_lot_count"], 7)  # counted on arrival

	def test_rejected_pieces_become_metres(self):
		self.assertEqual(self.stock(self.doc(custom_rejected_count=1)), (9, 1, 27, 3))
		self.assertEqual(self.stock(self.doc(custom_accepted_count=9)), (9, 1, 27, 3))

	def test_changed_count_recalculates(self):
		before = self.doc(custom_accepted_count=9, custom_rejected_count=1, custom_accepted_qty=27, custom_rejected_qty=3)
		self.assertEqual(self.stock(frappe._dict(before, custom_rejected_count=2), before), (8, 2, 24, 6))
		self.assertEqual(self.stock(frappe._dict(before, custom_rejected_count=0), before), (10, 0, 30, 0))
		self.assertEqual(self.stock(frappe._dict(before, custom_lot_count=15), before), (14, 1, 28, 2))

	def test_typed_metres_stay(self):
		before = self.doc()
		typed = self.doc(custom_rejected_count=1, custom_rejected_qty=2.4)
		self.assertEqual(self.stock(typed, before), (9, 1, 27.6, 2.4))
		self.assertEqual(self.stock(frappe._dict(typed), typed), (9, 1, 27.6, 2.4))

	def test_uneven_split_adds_up(self):
		d = self.doc(custom_lot_count=7, custom_rejected_count=2)
		self.stock(d)
		self.assertAlmostEqual(d.custom_accepted_qty + d.custom_rejected_qty, 30, places=6)

	def test_more_than_the_lot_is_refused(self):
		with self.assertRaises(ValueError):
			self.stock(self.doc(custom_rejected_count=11))

	def test_blank_counts_follow_the_verdict(self):
		for status, want in (("Accepted", (10, 0, 30, None)), ("Rejected", (0, 10, None, 30))):
			d = self.doc(status=status)
			with mock.patch.object(flow, "_source_row", return_value=frappe._dict(lot=30)), \
					mock.patch.object(flow.frappe, "session", frappe._dict(user="ramiz"), create=True):
				flow.qi_before_submit(d)
			self.assertEqual((d.custom_accepted_count, d.custom_rejected_count, d.custom_accepted_qty, d.custom_rejected_qty), want)


if __name__ == "__main__":
	unittest.main()
