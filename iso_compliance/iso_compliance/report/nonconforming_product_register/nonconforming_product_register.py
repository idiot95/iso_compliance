# Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
# For license information, please see license.txt

"""REG-009 Nonconforming Product Register: every NCR, whether it came from a
customer complaint (Report Issue) or a failed inspection (Raise NCR)."""

import frappe
from frappe import _

from iso_compliance.issues import registers as r


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return columns(), data(filters)


def columns():
	return [
		{"label": _("NCR No."), "fieldname": "name", "fieldtype": "Link", "options": "Non Conformance", "width": 130},
		{"label": _("Date"), "fieldname": "date", "fieldtype": "Date", "width": 95},
		{"label": _("Source"), "fieldname": "source", "fieldtype": "Data", "width": 130},
		{"label": _("Item"), "fieldname": "item", "fieldtype": "Link", "options": "Item", "width": 130},
		{"label": _("Item Name"), "fieldname": "item_name", "fieldtype": "Data", "width": 180},
		{"label": _("Batch / WO"), "fieldname": "batch", "fieldtype": "Data", "width": 110},
		{"label": _("Customer / Supplier"), "fieldname": "party", "fieldtype": "Data", "width": 160},
		{"label": _("Qty"), "fieldname": "qty", "fieldtype": "Float", "width": 70},
		{"label": _("Findings"), "fieldname": "findings", "fieldtype": "Data", "width": 240},
		{"label": _("Disposition"), "fieldname": "disposition", "fieldtype": "Data", "width": 130},
		{"label": _("Approved By"), "fieldname": "approved_by", "fieldtype": "Data", "width": 130},
		{"label": _("CAR No."), "fieldname": "car", "fieldtype": "Link", "options": "Quality Action", "width": 130},
		{"label": _("Re-inspection"), "fieldname": "reinspection", "fieldtype": "Data", "width": 120},
		{"label": _("Status"), "fieldname": "status", "fieldtype": "Data", "width": 85},
		{"label": _("Closed On"), "fieldname": "closed", "fieldtype": "Date", "width": 95},
		{"label": _("Issue"), "fieldname": "issue", "fieldtype": "Link", "options": "Issue", "width": 130},
		{"label": _("Inspection"), "fieldname": "qi", "fieldtype": "Link", "options": "Quality Inspection", "width": 140},
		{"label": _("Supplier"), "fieldname": "supplier", "fieldtype": "Link", "options": "Supplier", "width": 140},
	]


def data(filters):
	where = {**r.date_filter(filters, "creation")}
	for key, field in (("source", "custom_source"), ("status", "status"), ("item", "custom_item")):
		if filters.get(key):
			where[field] = filters[key]
	rows = frappe.get_all("Non Conformance", filters=where, order_by="creation desc", limit_page_length=0, fields=[
		"name", "creation", "custom_source", "custom_item", "custom_batch_wo", "custom_work_order", "custom_qty",
		"custom_findings", "subject", "custom_disposition", "custom_approved_by", "custom_reinspection", "status",
		"custom_closure_date", "custom_issue", "custom_delivery_note", "custom_quality_inspection", "custom_supplier"])
	if not rows:
		return []
	# The register names the party and the corrective action, which live on the
	# Issue, the Delivery Note and the Quality Action: one query each.
	issues = {i.name: i for i in frappe.get_all("Issue", filters={"name": ["in", [n.custom_issue for n in rows if n.custom_issue] or [""]]},
	                                           fields=["name", "customer_name", "custom_quality_action"])}
	dn_customer = dict(frappe.get_all("Delivery Note", filters={"name": ["in", [n.custom_delivery_note for n in rows if n.custom_delivery_note] or [""]]},
	                                  fields=["name", "customer_name"], as_list=True))
	item_name = dict(frappe.get_all("Item", filters={"name": ["in", [n.custom_item for n in rows if n.custom_item] or [""]]},
	                                fields=["name", "item_name"], as_list=True))
	car = {}
	for a in frappe.get_all("Quality Action", filters={"custom_non_conformance": ["in", [n.name for n in rows]]},
	                        fields=["name", "custom_non_conformance"], order_by="date asc, name asc"):
		car.setdefault(a.custom_non_conformance, a.name)
	who = r.names(n.custom_approved_by for n in rows)
	out = []
	for n in rows:
		issue = issues.get(n.custom_issue) or frappe._dict()
		out.append({
			"name": n.name, "date": n.creation.date(), "source": n.custom_source, "item": n.custom_item,
			"item_name": item_name.get(n.custom_item), "batch": n.custom_batch_wo or n.custom_work_order,
			"party": issue.customer_name or dn_customer.get(n.custom_delivery_note) or n.custom_supplier,
			"qty": n.custom_qty, "findings": r.plain(n.custom_findings or n.subject),
			"disposition": n.custom_disposition, "approved_by": who.get(n.custom_approved_by),
			"car": car.get(n.name) or issue.custom_quality_action, "reinspection": n.custom_reinspection, "status": n.status,
			"closed": n.custom_closure_date, "issue": n.custom_issue, "qi": n.custom_quality_inspection, "supplier": n.custom_supplier,
		})
	return out
