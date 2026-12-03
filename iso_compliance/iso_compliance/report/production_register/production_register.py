# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""REG-016, read live from the Work Orders.

One row per submitted Work Order, with what an auditor checks of production
(ISO 9001 8.5.1, 8.5.2 and on-time delivery): which order and customer it was
for, which item, drawing revision and batch, how many were planned, made,
accepted and rejected, when it was planned and actually made, the final
inspection, and whether the customer got it by the promised date.

On time compares the date the order line was fully delivered with its promised
delivery date. The summary above the table gives the on-time rate for the
delivered rows in the filter, which is the OTD figure for the period.
"""

import frappe
from frappe import _
from frappe.utils import date_diff, flt, getdate, today


def execute(filters=None):
	filters = frappe._dict(filters or {})
	data = get_data(filters)
	return get_columns(), data, None, None, get_summary(data)


def get_columns():
	return [
		{"label": _("Work Order"), "fieldname": "name", "fieldtype": "Link", "options": "Work Order", "width": 150},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 90},
		{"label": _("Sales Order"), "fieldname": "sales_order", "fieldtype": "Link", "options": "Sales Order", "width": 140},
		{"label": _("Customer"), "fieldname": "customer_name", "fieldtype": "Data", "width": 160},
		{"label": _("Item"), "fieldname": "production_item", "fieldtype": "Link", "options": "Item", "width": 120},
		{"label": _("Item Name"), "fieldname": "item_name", "fieldtype": "Data", "width": 180},
		{"label": _("Drawing / Rev."), "fieldname": "drawing", "fieldtype": "Data", "width": 120},
		{"label": _("Batch"), "fieldname": "batch", "fieldtype": "Data", "width": 120},
		{"label": _("Planned"), "fieldname": "qty", "fieldtype": "Float", "width": 75},
		{"label": _("Produced"), "fieldname": "produced_qty", "fieldtype": "Float", "width": 75},
		{"label": _("Accepted"), "fieldname": "accepted_qty", "fieldtype": "Float", "width": 75},
		{"label": _("Rejected"), "fieldname": "rejected_qty", "fieldtype": "Float", "width": 75},
		{"label": _("Planned Start"), "fieldname": "planned_start", "fieldtype": "Date", "width": 95},
		{"label": _("Actual Start"), "fieldname": "actual_start", "fieldtype": "Date", "width": 95},
		{"label": _("Actual Finish"), "fieldname": "actual_end", "fieldtype": "Date", "width": 95},
		{"label": _("Final Inspection"), "fieldname": "final_inspection", "fieldtype": "Link", "options": "Quality Inspection", "width": 150},
		{"label": _("Result"), "fieldname": "result", "fieldtype": "Data", "width": 90},
		{"label": _("Promised"), "fieldname": "promised", "fieldtype": "Date", "width": 95},
		{"label": _("Delivered"), "fieldname": "delivered_on", "fieldtype": "Date", "width": 95},
		{"label": _("On Time"), "fieldname": "on_time", "fieldtype": "Data", "width": 90},
	]


def get_conditions(filters) -> dict:
	conditions = {"docstatus": 1}
	if filters.get("from_date") and filters.get("to_date"):
		conditions["planned_start_date"] = ("between", [filters.from_date, filters.to_date])
	elif filters.get("from_date"):
		conditions["planned_start_date"] = (">=", filters.from_date)
	elif filters.get("to_date"):
		conditions["planned_start_date"] = ("<=", filters.to_date)
	for key in ("sales_order", "production_item", "status"):
		if filters.get(key):
			conditions[key] = filters.get(key)
	return conditions


def get_data(filters):
	orders = frappe.get_all(
		"Work Order",
		filters=get_conditions(filters),
		fields=[
			"name", "status", "sales_order", "sales_order_item", "production_item", "item_name",
			"qty", "produced_qty", "process_loss_qty", "planned_start_date", "actual_start_date",
			"actual_end_date", "expected_delivery_date",
		],
		order_by="planned_start_date asc, name asc",
		limit_page_length=0,
	)
	if not orders:
		return []

	names = [o.name for o in orders]
	customers = _customers(orders)
	lines = _order_lines(orders)
	inspections = _inspections(names)
	batches = _batches(names)

	out = []
	for o in orders:
		customer = customers.get(o.sales_order) or {}
		if filters.get("customer") and customer.get("customer") != filters.customer:
			continue
		qis = inspections.get(o.name, [])
		final = [q for q in qis if q.custom_stage == "Final"]
		last = final[-1] if final else None
		line = lines.get(o.sales_order_item) or {}
		promised = line.get("delivery_date") or o.expected_delivery_date
		delivered_on = line.get("delivered_on")
		drawing = next((q for q in reversed(qis) if q.custom_drawing_no), None)

		out.append(frappe._dict(
			name=o.name,
			status=o.status,
			sales_order=o.sales_order,
			customer_name=customer.get("customer_name"),
			production_item=o.production_item,
			item_name=o.item_name,
			drawing=" / ".join(filter(None, [drawing.custom_drawing_no, drawing.custom_drawing_revision])) if drawing else "",
			batch=", ".join(batches.get(o.name, [])),
			qty=o.qty,
			produced_qty=o.produced_qty,
			accepted_qty=sum(flt(q.custom_accepted_qty) for q in final) if final else None,
			rejected_qty=(sum(flt(q.custom_rejected_qty) for q in qis) + flt(o.process_loss_qty)) or None,
			planned_start=getdate(o.planned_start_date) if o.planned_start_date else None,
			actual_start=getdate(o.actual_start_date) if o.actual_start_date else None,
			actual_end=getdate(o.actual_end_date) if o.actual_end_date else None,
			final_inspection=last.name if last else None,
			result=(last.custom_disposition or last.status) if last else "",
			promised=promised,
			delivered_on=delivered_on,
			on_time=_on_time(promised, delivered_on),
		))
	return out


def _on_time(promised, delivered_on) -> str:
	if not promised:
		return ""
	if delivered_on:
		late = date_diff(delivered_on, promised)
		return _("Yes") if late <= 0 else _("No (+{0} d)").format(late)
	return _("Late") if date_diff(today(), promised) > 0 else ""


def get_summary(data):
	delivered = [r for r in data if r.delivered_on and r.promised]
	if not delivered:
		return None
	on_time = sum(1 for r in delivered if date_diff(r.delivered_on, r.promised) <= 0)
	rate = round(100.0 * on_time / len(delivered), 1)
	return [
		{"label": _("Delivered orders"), "value": len(delivered), "datatype": "Int"},
		{"label": _("On time"), "value": on_time, "datatype": "Int"},
		{"label": _("On-time delivery"), "value": f"{rate}%", "datatype": "Data",
		 "indicator": "Green" if rate >= 95 else "Orange" if rate >= 85 else "Red"},
	]


def _customers(orders) -> dict:
	sos = {o.sales_order for o in orders if o.sales_order}
	if not sos:
		return {}
	return {
		s.name: s
		for s in frappe.get_all("Sales Order", filters={"name": ("in", sos)},
			fields=["name", "customer", "customer_name"], limit_page_length=0)
	}


def _order_lines(orders) -> dict:
	"""Promised date of each Sales Order line, and the day it was fully delivered."""
	rows = {o.sales_order_item for o in orders if o.sales_order_item}
	if not rows:
		return {}
	lines = {
		r.name: frappe._dict(delivery_date=r.delivery_date, complete=flt(r.delivered_qty) >= flt(r.qty) > 0)
		for r in frappe.get_all("Sales Order Item", filters={"name": ("in", rows)},
			fields=["name", "delivery_date", "qty", "delivered_qty"], parent_doctype="Sales Order",
			limit_page_length=0)
	}
	done = [n for n, l in lines.items() if l.complete]
	if done:
		for d in _deliveries(done):
			line = lines[d.so_detail]
			if not line.get("delivered_on") or d.posting_date > line.delivered_on:
				line.delivered_on = d.posting_date
	return lines


def _deliveries(so_details: list) -> list:
	return frappe.db.sql(
		"""select dni.so_detail, dn.posting_date
		from `tabDelivery Note Item` dni join `tabDelivery Note` dn on dn.name = dni.parent
		where dn.docstatus = 1 and dn.is_return = 0 and dni.so_detail in %(rows)s""",
		{"rows": tuple(so_details)},
		as_dict=True,
	)


def _inspections(work_orders: list) -> dict:
	out: dict[str, list] = {}
	for q in frappe.get_all(
		"Quality Inspection",
		filters={"custom_work_order": ("in", work_orders), "docstatus": 1},
		fields=["name", "custom_work_order", "custom_stage", "status", "custom_disposition",
			"custom_accepted_qty", "custom_rejected_qty", "custom_drawing_no", "custom_drawing_revision"],
		order_by="report_date asc, creation asc",
		limit_page_length=0,
	):
		out.setdefault(q.custom_work_order, []).append(q)
	return out


def _batches(work_orders: list) -> dict:
	"""Batch of the finished item, from the Work Order's Manufacture entries."""
	rows = frappe.db.sql(
		"""select se.work_order, sed.batch_no, sbe.batch_no as bundle_batch
		from `tabStock Entry Detail` sed
		join `tabStock Entry` se on se.name = sed.parent
		left join `tabSerial and Batch Entry` sbe on sbe.parent = sed.serial_and_batch_bundle
		where se.docstatus = 1 and se.purpose = 'Manufacture' and sed.is_finished_item = 1
		and se.work_order in %(wos)s""",
		{"wos": tuple(work_orders)},
		as_dict=True,
	)
	out: dict[str, list] = {}
	for r in rows:
		batch = r.batch_no or r.bundle_batch
		if batch and batch not in out.setdefault(r.work_order, []):
			out[r.work_order].append(batch)
	return out
