# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""The BOM of Purchase Order lines made before they carried one, from their
Sales Order line (Abdeali, 26-12-2026). The same rule as for a new order
(overrides/line_bom.py): a submitted BOM of the line's own item, else blank.
Safe to run again; a line that has a BOM keeps it.
"""

import frappe

# Their Sales Order line names a BOM that is not the part it describes (checked
# line by line, 26-12-2026). Left blank for somebody to choose.
WRONG_ON_THE_ORDER = (
	"PUR-ORD-2025-00205",  # part 251.437130.0, order says Helwig 354.500650.0
	"PUR-ORD-2026-00327",  # drawing 23405868, order says HCC C5.A.041
	"PUR-ORD-2026-00328",  # drawing 25406138 - A, order says SGL TE 45
	"PUR-ORD-2026-00378",  # part 251.250062.1, order says Gerken GER 13638
)


def execute():
	frappe.db.sql(
		"""update `tabPurchase Order Item` po
			join `tabSales Order Item` so on so.name = po.sales_order_item
			join `tabBOM` bom on bom.name = so.bom_no and bom.docstatus = 1
			join `tabItem` item on item.name = po.item_code
		set po.custom_bom_no = so.bom_no
		where ifnull(po.custom_bom_no, '') = '' and po.docstatus < 2
			and bom.item in (item.name, ifnull(item.variant_of, ''))
			and po.parent not in %s""",
		(WRONG_ON_THE_ORDER,),
	)
