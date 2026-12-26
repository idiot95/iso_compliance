"""The BOM of bought material, from the Sales Order line to the batch, the label
and the incoming inspection (overrides/line_bom.py).

Runs the real documents on a site with ERPNext, and rolls everything back:
    bench --site <test site> run-tests --module iso_compliance.overrides.test_line_bom
"""

from unittest.mock import patch

import frappe
from erpnext.buying.doctype.purchase_order.purchase_order import make_purchase_receipt
from erpnext.selling.doctype.sales_order.sales_order import make_purchase_order
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from iso_compliance.api import labels
from iso_compliance.overrides.inspection_flow import INSPECTION_WAREHOUSE, start_inspection
from iso_compliance.patches import purchase_order_bom
from iso_compliance.qi.inspection import start_receipt_inspection


class TestLineBom(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.company = frappe.get_all("Company", pluck="name", limit=1)[0]
		cls.stores = cls.warehouse("Stores")
		cls.waiting = cls.warehouse(INSPECTION_WAREHOUSE)
		cls.group = cls.make("Item Group", item_group_name="TLB Brushes", parent_item_group="All Item Groups", custom_qc_required=1)
		cls.raw = cls.make("Item", item_code="TLB-RAW", item_group="All Item Groups", stock_uom="Nos")
		cls.item = cls.brush("TLB-BRUSH")
		cls.other = cls.brush("TLB-OTHER")
		cls.supplier = cls.make("Supplier", supplier_name="TLB Supplier", supplier_group=cls.leaf("Supplier Group"))
		cls.customer = cls.make("Customer", customer_name="TLB Customer", customer_group=cls.leaf("Customer Group"),
		                        territory=cls.leaf("Territory"))
		# the default comes first; the customer's drawing is the other one
		cls.default_bom = cls.bom(cls.item, cls.plan("TLB default plan"), is_default=1)
		cls.drawing = cls.bom(cls.item, cls.plan("TLB drawing plan"), is_default=0)
		frappe.db.set_value("Item", cls.item, "quality_inspection_template", cls.plan("TLB item plan"))

	# ------------------------------------------------------------ records --

	@staticmethod
	def make(doctype, submit=False, **values):
		doc = frappe.get_doc({"doctype": doctype, **values}).insert(ignore_permissions=True)
		if submit:
			doc.submit()
		return doc.name

	@classmethod
	def warehouse(cls, name):
		return frappe.db.get_value("Warehouse", {"warehouse_name": name, "company": cls.company})

	@staticmethod
	def leaf(doctype):
		return frappe.get_all(doctype, filters={"is_group": 0}, pluck="name", limit=1)[0]

	@classmethod
	def brush(cls, code):
		return cls.make("Item", item_code=code, item_group=cls.group, stock_uom="Nos", has_batch_no=1, create_new_batch=1,
		                batch_number_series=f"{code}-.####")

	@classmethod
	def bom(cls, item, plan=None, **kw):
		bom = cls.make("BOM", submit=True, item=item, company=cls.company, quantity=1,
		               items=[{"item_code": cls.raw, "qty": 1, "rate": 1}], **kw)
		# the Inspection Plan tab sets it on the submitted BOM (qi.template.use_plan)
		frappe.db.set_value("BOM", bom, "quality_inspection_template", plan)
		return bom

	@classmethod
	def plan(cls, name):
		return cls.make("Quality Inspection Template", quality_inspection_template_name=name, custom_drawing_source="None",
		                custom_one_off=1)

	def sales_order(self, *boms):
		so = frappe.get_doc({"doctype": "Sales Order", "customer": self.customer, "company": self.company,
		                     "transaction_date": nowdate(), "delivery_date": add_days(nowdate(), 7),
		                     "items": [{"item_code": self.item, "qty": 5, "rate": 10, "warehouse": self.stores, "bom_no": bom}
		                               for bom in boms]}).insert()
		so.submit()
		# ERPNext puts the item's default BOM on a blank line; hcc_erp_edits keeps it blank on the site
		for row, bom in zip(so.items, boms):
			row.db_set("bom_no", bom)
		return so

	def purchase_order(self, so):
		return make_purchase_order(so.name, selected_items=[{"item_code": self.item, "supplier": self.supplier}])[0]

	def receipt(self, po, submit=True):
		if po.docstatus == 0:
			po.submit()
		pr = make_purchase_receipt(po.name)
		pr.update({"custom_check_quantity": 1, "custom_check_material": 1, "custom_check_visual": 1,
		           "custom_recevied_by": "Administrator"})
		pr.insert()
		if submit:
			pr.submit()
		return pr

	def batch(self, row):
		bundle = frappe.db.get_value("Purchase Receipt Item", row.name, "serial_and_batch_bundle")
		return frappe.db.get_value("Serial and Batch Entry", {"parent": bundle}, "batch_no")

	def boms(self, doc):
		return [row.custom_bom_no or None for row in doc.items]

	# -------------------------------------------------------------- tests --

	def test_purchase_order_takes_the_sales_order_lines_bom(self):
		po = self.purchase_order(self.sales_order(self.drawing, self.default_bom))
		self.assertEqual(self.boms(po), [self.drawing, self.default_bom])

	def test_receipt_takes_the_purchase_order_lines_bom(self):
		po = self.purchase_order(self.sales_order(self.drawing, self.default_bom))
		self.assertEqual([r.custom_bom_no for r in self.receipt(po, submit=False).items], [self.drawing, self.default_bom])

	def test_a_bom_chosen_on_the_purchase_order_reaches_the_receipt(self):
		po = self.purchase_order(self.sales_order(self.default_bom))
		po.items[0].custom_bom_no = self.drawing
		po.save()
		self.assertEqual(self.boms(self.receipt(po, submit=False)), [self.drawing])

	def test_no_bom_on_the_order_stays_blank_all_the_way(self):
		po = self.purchase_order(self.sales_order(None))
		self.assertEqual(self.boms(po), [None])
		pr = self.receipt(po)
		self.assertEqual(self.boms(pr), [None])
		self.assertFalse(frappe.db.get_value("Batch", self.batch(pr.items[0]), "custom_bom_no"))

	def test_a_purchase_order_without_a_sales_order_stays_blank(self):
		po = frappe.get_doc({"doctype": "Purchase Order", "supplier": self.supplier, "company": self.company,
		                     "schedule_date": add_days(nowdate(), 7),
		                     "items": [{"item_code": self.item, "qty": 5, "rate": 10, "warehouse": self.stores}]}).insert()
		self.assertEqual(self.boms(po), [None])

	def test_receipt_of_a_blank_purchase_order_line_stays_blank(self):
		po = self.purchase_order(self.sales_order(self.drawing))
		po.submit()
		po.items[0].db_set("custom_bom_no", None)
		self.assertEqual(self.boms(self.receipt(po, submit=False)), [None])

	def test_the_patch_fills_orders_made_before_their_lines_had_a_bom(self):
		po = self.purchase_order(self.sales_order(self.drawing, self.default_bom, None, self.drawing))
		po.submit()
		po.items[0].db_set("custom_bom_no", None)
		po.items[1].db_set("custom_bom_no", self.drawing)  # chosen by somebody
		po.items[3].db_set("custom_bom_no", None)
		held = self.purchase_order(self.sales_order(self.drawing))
		held.items[0].db_set("custom_bom_no", None)
		with patch.object(purchase_order_bom, "WRONG_ON_THE_ORDER", (held.name,)):
			purchase_order_bom.execute()
			purchase_order_bom.execute()
		po.reload()
		held.reload()
		self.assertEqual(self.boms(po), [self.drawing, self.drawing, None, self.drawing])
		self.assertEqual(self.boms(held), [None])

	def test_changing_the_item_removes_its_bom(self):
		po = frappe.get_doc({"doctype": "Purchase Order", "supplier": self.supplier, "company": self.company,
		                     "schedule_date": add_days(nowdate(), 7),
		                     "items": [{"item_code": self.other, "qty": 5, "rate": 10, "warehouse": self.stores,
		                                "custom_bom_no": self.drawing}]}).insert()
		self.assertEqual(self.boms(po), [None])

	def test_a_cancelled_bom_is_not_pulled(self):
		so = self.sales_order(self.drawing)
		frappe.db.set_value("BOM", self.drawing, "docstatus", 2)
		try:
			self.assertEqual(self.boms(self.purchase_order(so)), [None])
		finally:
			frappe.db.set_value("BOM", self.drawing, "docstatus", 1)

	def test_the_batch_and_its_labels_carry_the_bom(self):
		pr = self.receipt(self.purchase_order(self.sales_order(self.drawing, self.default_bom)))
		batches = [self.batch(row) for row in pr.items]
		self.assertEqual([frappe.db.get_value("Batch", b, "custom_bom_no") for b in batches], [self.drawing, self.default_bom])
		row = next(r for r in labels.get_label_rows(pr.doctype, pr.name) if r["batch_no"] == batches[0])
		stock = next(r for r in labels.stock_rows(warehouse=self.waiting, item_code=self.item) if r["batch_no"] == batches[0])
		for html in (labels.render_sheet(pr.doctype, pr.name, [row]), labels.render_stock([stock])):
			self.assertIn(f'<div class="hcc-bom" data-fit>{self.drawing}</div>', html)
			self.assertNotIn(self.default_bom, html)
			self.assertIn(labels.code128_svg(batches[0]), html)  # the batch number and nothing else

	def test_a_label_whose_bom_is_not_known_has_a_box_to_write_it_in(self):
		pr = self.receipt(self.purchase_order(self.sales_order(None)))
		html = labels.render_sheet(pr.doctype, pr.name, labels.get_label_rows(pr.doctype, pr.name))
		self.assertIn('class="hcc-band hcc-empty"', html)
		self.assertNotIn(self.default_bom, html)

	def test_a_label_of_an_item_without_boms_names_the_item(self):
		html = labels.render_stock([{"item_code": self.raw, "item_name": "Carbon block", "labels": 1}])
		self.assertIn('<div class="hcc-bom" data-fit>Carbon block</div>', html)
		self.assertNotIn('class="hcc-band hcc-empty"', html)

	def test_the_label_says_made_or_received(self):
		pr = self.receipt(self.purchase_order(self.sales_order(self.drawing)))
		wo = self.make("Work Order", submit=True, production_item=self.item, bom_no=self.drawing, qty=2, company=self.company,
		               fg_warehouse=self.stores, wip_warehouse=self.stores, skip_transfer=1)
		made = self.make("Batch", item=self.item, reference_doctype="Work Order", reference_name=wo)
		for batch, word in ((self.batch(pr.items[0]), "Received"), (made, "Made")):
			html = labels.render_stock([{"item_code": self.item, "batch_no": batch, "labels": 1}])
			self.assertIn(f"<small>{word}</small>", html)

	def test_a_batch_we_make_takes_its_work_orders_bom(self):
		wo = self.make("Work Order", submit=True, production_item=self.item, bom_no=self.drawing, qty=2, company=self.company,
		               fg_warehouse=self.stores, wip_warehouse=self.stores, skip_transfer=1)
		batch = self.make("Batch", item=self.item, reference_doctype="Work Order", reference_name=wo)
		self.assertEqual(frappe.db.get_value("Batch", batch, "custom_bom_no"), self.drawing)

	def test_every_incoming_inspection_uses_the_boms_plan(self):
		from erpnext.controllers.stock_controller import make_quality_inspections

		def by_button(pr, row):
			return start_inspection(pr.doctype, pr.name, row.name)

		def by_dialog(pr, row):
			return start_receipt_inspection(pr.name, row.name)

		def by_erpnext(pr, row):
			return make_quality_inspections(self.company, pr.doctype, pr.name, [
				{"item_code": row.item_code, "qty": 5, "sample_size": 1, "child_row_reference": row.name}], "Incoming")[0]

		for start in (by_button, by_dialog, by_erpnext):
			with self.subTest(start.__name__):
				pr = self.receipt(self.purchase_order(self.sales_order(self.drawing)))
				self.assertEqual(pr.items[0].warehouse, self.waiting)
				qi = frappe.get_doc("Quality Inspection", start(pr, pr.items[0]))
				self.assertEqual((qi.bom_no, qi.quality_inspection_template), (self.drawing, "TLB drawing plan"))

	def test_without_a_bom_the_inspection_uses_the_items_plan(self):
		pr = self.receipt(self.purchase_order(self.sales_order(None)))
		qi = frappe.get_doc("Quality Inspection", start_inspection(pr.doctype, pr.name, pr.items[0].name))
		self.assertEqual((qi.bom_no or None, qi.quality_inspection_template), (None, "TLB item plan"))
