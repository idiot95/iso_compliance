app_name = "iso_compliance"
app_title = "ISO Compliance"
app_publisher = "Hatim Carbon Co. Pvt. Ltd."
app_description = "ISO 9001 document control, revision history and QMS records"
app_email = "da@alvazarat.org"
app_license = "mit"

# Apps
# ------------------

# Link fields on this app's DocTypes point at Supplier, Department, Designation,
# Asset and Quality Action, so a migrate without ERPNext fails on the first sync.
# Declaring it makes that a clear install-time error instead.
#
# hrms is deliberately NOT required. It owns four of the forty-two register
# mappings (training records and the competency matrix); without it those four
# registers are simply unmapped and the rest of the app is unaffected.
required_apps = ["erpnext"]

# The only records this app writes into another app's DocTypes, each one
# approved and logged in EXTERNAL_CHANGES.md first. Named explicitly so an
# export can never sweep up another app's custom fields.
# Everything this app writes into another app's DocTypes carries
# module = "ISO Compliance", so the module filter exports exactly the fields
# and setters this app owns and can never sweep up a user's own customisation.
fixtures = [
	{"dt": "Custom Field", "filters": [["module", "=", "ISO Compliance"]]},
	{
		"dt": "Property Setter",
		"filters": [
			[
				"name",
				"in",
				[
					"BOM-inspection_required-description",
					"Item-inspection_required_before_delivery-description",
					"Supplier-main-search_fields",
					"Non Conformance-procedure-reqd",
					# drawing-based inspection: re-tag a template on a submitted BOM
					"BOM-quality_inspection_template-allow_on_submit",
					# drawing-based inspection layout (2026-10-13): template rows grid,
					# BOM "Inspection Plan" tab
					"Item Quality Inspection Parameter-specification-columns",
					"Item Quality Inspection Parameter-value-columns",
					"Item Quality Inspection Parameter-min_value-columns",
					"Item Quality Inspection Parameter-max_value-columns",
					"Item Quality Inspection Parameter-numeric-in_list_view",
					"BOM-quality_inspection_template-depends_on",
					"Quality Inspection Template-item_quality_inspection_parameter-reqd",
					# NOT "BOM-main-field_order": that is the site's own Customize Form
					# order. qi.setup.ensure_qi_setup (after_migrate) moves two fields within it.
				],
			]
		],
	},
]

# Shows ISO Compliance on the desk apps screen, opening straight onto the dashboard.
add_to_apps_screen = [
	{
		"name": "iso_compliance",
		"logo": "/assets/iso_compliance/images/hcc-mark.png",
		"title": "ISO Compliance",
		"route": "/app/iso-compliance",
		"has_permission": "iso_compliance.api.permission.has_app_permission",
	}
]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/iso_compliance/css/iso_compliance.css"
# app_include_js = "/assets/iso_compliance/js/iso_compliance.js"
# Report Issue: the button on every saved record (EXTERNAL_CHANGES 2026-11-28).
# The ?v= is bumped with every change to the file so browsers drop their cached copy.
app_include_js = ["/assets/iso_compliance/js/report_issue.js?v=2026120102"]

# include js, css files in header of web template
# web_include_css = "/assets/iso_compliance/css/iso_compliance.css"
# web_include_js = "/assets/iso_compliance/js/iso_compliance.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "iso_compliance/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}

# Convenience only (gates are server-side): create buttons, pre-fills and
# status banners on the transactional forms. All logged in EXTERNAL_CHANGES.md.
doctype_js = {
	"Sales Order": "public/js/sales_order.js",
	"Quotation": "public/js/quotation.js",
	"Supplier": "public/js/supplier.js",
	"Purchase Order": "public/js/purchase_order.js",
	# quality_inspection.js: SOP-005/006 one-click NCR. qi_inspection.js: drawing inspection.
	"Quality Inspection": ["public/js/quality_inspection.js", "public/js/qi_inspection.js"],
	"Work Order": ["public/js/inspection_waiting.js", "public/js/qi_work_order.js"],
	# SOP-006: what waits in Inspection Required, with its Inspect button.
	"Stock Entry": "public/js/inspection_waiting.js",
	# SOP-013: Approve Disposition (Managing Director), where needed.
	"Non Conformance": "public/js/non_conformance.js",
	"Job Card": "public/js/qi_job_card.js",
	# SOP-016: Refresh Agenda Figures on an open Management Review Meeting.
	"Quality Meeting": "public/js/quality_meeting.js",
	# Drawing-based inspection: Create › Inspection template (EXTERNAL_CHANGES §5).
	"BOM": "public/js/qi_start_template.js",
	"Item": "public/js/qi_start_template.js",
	# Drawing-based inspection template builder (pdf.js loaded on demand).
	"Quality Inspection Template": "public/js/qi_template.js",
	# SOP-006 material identification labels. material_labels.js holds the sheet
	# dialog both sides share; the per-doctype file only names the button.
	# purchase_order.js: the supplier's standing, also on a receipt or invoice without a PO (SOP-005).
	"Purchase Receipt": ["public/js/material_labels.js", "public/js/purchase_receipt.js", "public/js/qi_purchase_receipt.js",
	                     "public/js/inspection_waiting.js", "public/js/purchase_order.js"],
	"Purchase Invoice": "public/js/purchase_order.js",
	"Delivery Note": ["public/js/material_labels.js", "public/js/delivery_note.js"],
	# Report Issue: the steps of an Issue raised through it, drawn on the form.
	"Issue": "public/js/issue_steps.js",
}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "iso_compliance/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# The Certificate of Conformity resolves every inspection behind a delivered
# row (despatch, PDI, in-process) through the batch's own trace.
# Drawing-based inspection: "New from drawing" on the template list.
doctype_list_js = {"Quality Inspection Template": "public/js/qi_template_list.js"}

jinja = {
	"methods": [
		"iso_compliance.utils.coc_row_inspections",
		"iso_compliance.utils.coc_row_aggregate",
		# Sampling & Inspection Record (drawing inspections)
		"iso_compliance.qi.certificates.qi_record",
		"iso_compliance.qi.certificates.dn_records",
		"iso_compliance.qi.certificates.mtc_row",
		"iso_compliance.qi.certificates.en10204",
		"iso_compliance.qi.certificates.qi_en10204",
		# the company block shared by every report
		"iso_compliance.qi.certificates.letterhead",
		"iso_compliance.qi.certificates.report_fonts",
		# the NCR, RCA and CAPA report of an Issue
		"iso_compliance.issues.report.issue_report",
	],
}

# Installation
# ------------

# before_install = "iso_compliance.install.before_install"
after_install = "iso_compliance.setup.install.after_install"

# Idempotent and additive, so a routine upgrade brings the lifecycle states with
# it. Seed data is deliberately not here: a migrate must never write 93
# controlled documents into production by itself.
after_migrate = "iso_compliance.setup.install.after_migrate"

# Uninstallation
# ------------

# before_uninstall = "iso_compliance.uninstall.before_uninstall"
# after_uninstall = "iso_compliance.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "iso_compliance.utils.before_app_install"
# after_app_install = "iso_compliance.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "iso_compliance.utils.before_app_uninstall"
# after_app_uninstall = "iso_compliance.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "iso_compliance.build.after_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "iso_compliance.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------

# A Sales Order row's chosen BOM survives into the Work Order made from it;
# ERPNext's own flow would silently substitute the item's default. And an
# order in SOP-004's review slabs cannot be submitted without its approved
# Techno-Commercial Review (FRM-036). Both logged in EXTERNAL_CHANGES.md.
doc_events = {
	# SOP-005: an HOD or the Buyer approves a Material Request; a critical raw material request
	# under 3 lakh approves itself.
	"Material Request": {
		"before_submit": "iso_compliance.overrides.material_request.before_submit",
		"on_update": "iso_compliance.overrides.material_request.on_update",
	},
	# SOP-013: the Managing Director signs the disposition for scrap, a concession or a Critical
	# issue, and such an NCR is not resolved unsigned.
	"Non Conformance": {
		"onload": "iso_compliance.overrides.non_conformance.onload",
		"validate": "iso_compliance.overrides.non_conformance.validate",
	},
	# Drawing-based inspection: limits from tolerances, balloon checks, lock.
	# Acts only on templates with drawing rows; legacy templates pass through.
	"Quality Inspection Template": {
		"validate": "iso_compliance.qi.template.validate",
		"on_update": "iso_compliance.qi.template.on_update",
	},
	# Drawing inspections: readings from the template, our own verdict per row,
	# disposition. Every handler returns at once unless the inspection is a draft
	# on a drawing template, so existing inspections behave as before.
	"Quality Inspection": {
		"before_validate": "iso_compliance.qi.inspection.before_validate",
		"validate": ["iso_compliance.qi.inspection.validate", "iso_compliance.overrides.inspection_flow.qi_validate"],
		"before_submit": ["iso_compliance.qi.inspection.before_submit", "iso_compliance.overrides.inspection_flow.qi_before_submit"],
		"on_submit": ["iso_compliance.qi.inspection.on_submit", "iso_compliance.overrides.inspection_flow.qi_on_submit"],
		"on_cancel": ["iso_compliance.qi.inspection.on_cancel", "iso_compliance.overrides.inspection_flow.qi_on_cancel"],
		"on_trash": "iso_compliance.qi.inspection.on_trash",
	},
	"Work Order": {
		"before_insert": "iso_compliance.overrides.work_order.apply_sales_order_bom",
	},
	"Sales Order": {
		"before_submit": "iso_compliance.overrides.sales_order.enforce_techno_commercial_review",
		# The quotation's review is linked to the order; an open review follows the order's value.
		"on_update": "iso_compliance.overrides.sales_order.refresh_open_reviews",
	},
	# The same review gate on a Quotation; a review done there carries to its Sales Order.
	"Quotation": {
		"before_submit": "iso_compliance.overrides.sales_order.enforce_quotation_review",
	},
	# SOP-005: warn when ordering from a supplier who is not Approved;
	# a Suspended supplier blocks.
	"Purchase Order": {
		# A raw-material line ticks the supplier for evaluation.
		# The line's BOM comes from its Sales Order line.
		"validate": ["iso_compliance.overrides.purchase_order.tick_raw_material_supplier",
			"iso_compliance.overrides.line_bom.pull_from_order"],
		"before_submit": "iso_compliance.overrides.purchase_order.check_supplier_approval",
	},
	# The same supplier check and raw-material tick when buying without a Purchase Order.
	"Purchase Invoice": {
		"validate": "iso_compliance.overrides.purchase_order.tick_raw_material_supplier",
		"before_submit": "iso_compliance.overrides.purchase_order.check_supplier_without_order",
	},
	# SOP-006: segregate rejected quantities, and warn when a consignment that
	# should carry a Material Test Certificate arrives without one.
	# SOP-006 (2026-10-14): QC rows post into Inspection Required after the
	# receiving checks; posting flags the receipt for Engineering's inspection.
	"Purchase Receipt": {
		"validate": ["iso_compliance.overrides.purchase_receipt.validate", "iso_compliance.overrides.inspection_flow.pr_validate",
			"iso_compliance.overrides.purchase_order.tick_raw_material_supplier",
			"iso_compliance.overrides.line_bom.pull_from_order"],
		"before_submit": ["iso_compliance.overrides.purchase_receipt.before_submit", "iso_compliance.overrides.inspection_flow.pr_before_submit",
			"iso_compliance.overrides.purchase_order.check_supplier_without_order"],
		"on_submit": ["iso_compliance.overrides.inspection_flow.pr_on_submit",
			"iso_compliance.overrides.line_bom.receipt_to_batches"],
	},
	# Finished goods of QC groups wait in Inspection Required; only their
	# inspection's transfer moves them out.
	"Stock Entry": {
		"before_validate": "iso_compliance.overrides.inspection_flow.se_before_validate",
		"validate": "iso_compliance.overrides.inspection_flow.se_validate",
		"before_submit": "iso_compliance.overrides.inspection_flow.se_before_submit",
		"on_submit": "iso_compliance.overrides.inspection_flow.se_on_submit",
		"on_cancel": "iso_compliance.overrides.inspection_flow.se_on_cancel",
	},
	"Delivery Note": {
		"validate": "iso_compliance.overrides.inspection_flow.dn_validate",
	},
	# The Item Group's QC rule drives the item's inspection flag; items
	# without batches get their item code as a barcode for the labels.
	"Item": {
		"validate": "iso_compliance.overrides.inspection_flow.item_validate",
	},
	# Ticking or unticking incoming inspection on a group reaches its items at once.
	"Item Group": {
		"on_update": "iso_compliance.overrides.inspection_flow.item_group_on_update",
	},
	# SOP-006 step 3: a batch born from a goods receipt records its supplier,
	# so identity can be traced back from the shop floor. A batch born from a
	# Work Order records its BOM.
	"Batch": {
		"before_insert": "iso_compliance.overrides.batch.before_insert",
	},
	# Report Issue: the current step's owner holds the Issue's one open
	# assignment. Returns at once for an Issue not raised through Report Issue.
	"Issue": {
		# a step's answers are changed only by its owner, on their turn
		"validate": "iso_compliance.issues.engine.guard",
		"after_insert": "iso_compliance.issues.engine.settle",
		"on_change": "iso_compliance.issues.engine.settle",
	},
	# SOP-003: a training due within two weeks is a task of the Business Development Executive.
	"Training Event": {"on_change": "iso_compliance.training.on_change"},
	# SOP-004: an answer counts for the customer's feedback request; a low rating opens an Issue.
	"Quality Feedback": {"after_insert": "iso_compliance.feedback.on_feedback"},
	# SOP-010: carrier and docket / LR / AWB number on an outgoing Shipment, copied to its Delivery Notes.
	"Shipment": {
		"before_submit": "iso_compliance.overrides.shipment.before_submit",
		"on_submit": "iso_compliance.overrides.shipment.on_submit",
	},
	# SOP-016: Management Review Meeting. Agenda filled on creation; decisions become Quality Actions on closing.
	"Quality Meeting": {
		"before_insert": "iso_compliance.overrides.management_review.before_insert",
		"validate": "iso_compliance.overrides.management_review.validate",
		"on_update": "iso_compliance.overrides.management_review.on_update",
	},
}

# Scheduled Tasks
# ---------------

# A supplier whose re-approval date arrives gets a drafted FRM-005
# evaluation waiting in the worklist, and Purchase is notified.
scheduler_events = {
	"daily": [
		"iso_compliance.tasks.create_due_supplier_evaluations",
		"iso_compliance.training.assign_due",
		"iso_compliance.overrides.management_review.create_due_review",
	],
	# SOP-004: customer feedback rounds go out in working hours, and are followed while they are sending.
	"cron": {
		"0 10 * * *": ["iso_compliance.feedback.run_due"],
		"*/10 * * * *": ["iso_compliance.feedback.sync"],
	},
}

# scheduler_events = {
# 	"all": [
# 		"iso_compliance.tasks.all"
# 	],
# 	"daily": [
# 		"iso_compliance.tasks.daily"
# 	],
# 	"hourly": [
# 		"iso_compliance.tasks.hourly"
# 	],
# 	"weekly": [
# 		"iso_compliance.tasks.weekly"
# 	],
# 	"monthly": [
# 		"iso_compliance.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "iso_compliance.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "iso_compliance.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------

# The make-Work-Order and raw-material-request dialogs display and submit the
# Sales Order row's chosen BOM instead of the item default. The wrapper calls
# the core function first; only the BOM values are corrected.
override_whitelisted_methods = {
	"erpnext.selling.doctype.sales_order.sales_order.get_work_order_items": "iso_compliance.overrides.sales_order.get_work_order_items"
}
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# every filed step of a reported Issue shows as a card in the form's timeline
additional_timeline_content = {"Issue": ["iso_compliance.issues.engine.timeline"]}

override_doctype_dashboards = {
	"Sales Order": "iso_compliance.overrides.sales_order.get_dashboard_data",
}

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["iso_compliance.utils.before_request"]
# after_request = ["iso_compliance.utils.after_request"]

# Job Events
# ----------
# before_job = ["iso_compliance.utils.before_job"]
# after_job = ["iso_compliance.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"iso_compliance.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

