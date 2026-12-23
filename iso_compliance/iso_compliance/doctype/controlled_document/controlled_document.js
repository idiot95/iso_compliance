// Copyright (c) 2026, Hatim Carbon Co. Pvt. Ltd. and contributors
// For license information, please see license.txt

// The way into a revision. An Approved or Active document is edited in place,
// never cancelled and amended: raise a Document Change Request, have someone
// else approve it, then start the revision here. Saving moves the revision
// number, writes the history row and marks the request Implemented.

const CD_GUARDED = ["Approved", "Active", "Superseded", "Obsolete"];

frappe.ui.form.on("Controlled Document", {
	refresh(frm) {
		if (!frm.is_new()) {
			frm.add_custom_button(__("With related documents"), () => print_pack(frm), __("Print"));
			frm.add_custom_button(__("All {0}s", [frm.doc.document_type]), () => print_type(frm), __("Print"));
		}
		if (frm.is_new() || frm.doc.docstatus !== 0 || !CD_GUARDED.includes(frm.doc.workflow_state)) return;

		if (frm.doc.change_request) {
			frm.dashboard.set_headline_alert(
				__("Revising under {0}. Make the changes and save; the revision number moves on save.", [
					`<a href="/app/document-change-request/${encodeURIComponent(frm.doc.change_request)}">${frm.doc.change_request}</a>`,
				]),
				"blue"
			);
			return;
		}

		frappe.db
			.get_list("Document Change Request", {
				filters: { controlled_document: frm.doc.name, docstatus: 1, status: "Approved" },
				fields: ["name"],
				order_by: "creation desc",
				limit: 1,
			})
			.then((approved) => {
				const dcr = approved && approved[0];
				if (dcr) {
					frm.add_custom_button(__("Start revision"), () => {
						frm.set_value("change_request", dcr.name);
						frm.refresh();
					}).addClass("btn-primary");
					frm.dashboard.set_headline_alert(
						__("Change request {0} is approved. Press Start revision to edit.", [dcr.name]),
						"green"
					);
				} else {
					frm.add_custom_button(__("Request a change"), () => {
						frappe.new_doc("Document Change Request", {
							controlled_document: frm.doc.name,
							document_title: frm.doc.title,
							change_type: "Revision",
						});
					});
					frm.dashboard.set_headline_alert(
						__("Under change control. To change it, press Request a change; a different user approves the request."),
						"gray"
					);
				}
			});
	},
});

// The document, then the WIs, forms and registers it references or generates,
// in one PDF. A pack over 25 documents compiles in a worker (bulk_print.py).
function print_pack(frm) {
	frappe.call({
		method: "iso_compliance.api.bulk_print.preview_pack",
		args: { name: frm.doc.name },
		callback(r) {
			const count = (r.message && r.message.count) || 1;
			if (count <= 25) {
				window.open(
					`/api/method/iso_compliance.api.bulk_print.print_pack?name=${encodeURIComponent(frm.doc.name)}`
				);
				return;
			}
			frappe.call({
				method: "iso_compliance.api.bulk_print.print_pack",
				args: { name: frm.doc.name },
				callback() {
					frappe.show_alert({
						message: __("Compiling {0} documents. The download will start when ready.", [count]),
						indicator: "blue",
					});
				},
			});
		},
	});
}

// Every current document of this one's type (all SOPs, all forms ...), as Set by Type in the list.
function print_type(frm) {
	const args = { document_type: frm.doc.document_type, include_retired: 0 };
	frappe.call({
		method: "iso_compliance.api.bulk_print.preview_selection",
		args,
		callback(r) {
			const count = (r.message && r.message.count) || 0;
			if (count <= 25) {
				window.open(
					`/api/method/iso_compliance.api.bulk_print.print_all?${new URLSearchParams(args).toString()}`
				);
				return;
			}
			frappe.call({
				method: "iso_compliance.api.bulk_print.queue_print_all",
				args,
				callback() {
					frappe.show_alert({
						message: __("Compiling {0} documents. The download will start when ready.", [count]),
						indicator: "blue",
					});
				},
			});
		},
	});
}
