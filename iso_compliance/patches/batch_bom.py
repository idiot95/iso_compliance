# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""The BOM on Purchase Order lines, Purchase Receipt lines and Batches
(overrides/line_bom.py), and the BOM of every batch we made, from its Work Order.

Bought batches are left blank: their receipts recorded no BOM, and choosing one
for them would be a guess. Safe to run again; a batch that has a BOM keeps it.
"""

import frappe

from iso_compliance.overrides.line_bom import create_fields


def execute():
	create_fields()
	frappe.db.sql(
		"""update `tabBatch` b join `tabWork Order` wo
			on b.reference_doctype = 'Work Order' and b.reference_name = wo.name and wo.production_item = b.item
		set b.custom_bom_no = wo.bom_no
		where ifnull(b.custom_bom_no, '') = '' and ifnull(wo.bom_no, '') != ''"""
	)
