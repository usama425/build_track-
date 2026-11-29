// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Interim Payment Certificate", {
	setup(frm) {
		frm.set_query("construction_project", () => ({ filters: { status: ["in", ["In Progress", "On Hold", "Practical Completion"]] } }));
		frm.set_query("boq_item", "items", () => ({ filters: { construction_project: frm.doc.construction_project } }));
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			if (frm.is_new() && !(frm.doc.items || []).length) {
				frm.set_intro(__("Choose the project and valuation date and save: the measured items are filled from the site reports and earlier certificates."), "blue");
			}
			if (!frm.is_new()) {
				frm.add_custom_button(__("Refill from Site Progress"), () =>
					frappe.confirm(__("Replace the quantities with the latest site progress?"), () => {
						frm.clear_table("items");
						frm.save();
					})
				);
			}
		}
		if (frm.doc.docstatus === 1) {
			if (!frm.doc.sales_invoice && flt(frm.doc.gross_this_period) > 0) {
				frm.add_custom_button(__("Sales Invoice"), () =>
					frm.call("create_invoice").then((r) => {
						frm.reload_doc();
						r.message && frappe.show_alert({ message: __("Sales Invoice {0} created", [r.message]), indicator: "green" });
					}), __("Create")
				);
			}
			if (frm.doc.sales_invoice) {
				frm.add_custom_button(__("Sales Invoice"), () => frappe.set_route("Form", "Sales Invoice", frm.doc.sales_invoice), __("View"));
			}
			if (frm.doc.retention_journal_entry) {
				frm.add_custom_button(__("Retention Entry"), () => frappe.set_route("Form", "Journal Entry", frm.doc.retention_journal_entry), __("View"));
			}
		}
		if (frm.doc.construction_project) {
			frm.add_custom_button(__("IPC Register"), () =>
				frappe.set_route("query-report", "Construction IPC Register", { construction_project: frm.doc.construction_project }), __("View")
			);
		}
	},
});

// Live line amounts (the valuation summary is recalculated on save)
frappe.ui.form.on("Interim Payment Certificate Item", {
	cumulative_qty: build_track_certificate_line,
});

function build_track_certificate_line(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	const previous_amount = flt(flt(row.previous_qty) * flt(row.rate), 2);
	const cumulative_amount = flt(flt(row.cumulative_qty) * flt(row.rate), 2);
	frappe.model.set_value(cdt, cdn, {
		this_period_qty: flt(flt(row.cumulative_qty) - flt(row.previous_qty), 3),
		cumulative_amount,
		this_period_amount: flt(cumulative_amount - previous_amount, 2),
		percent_complete: flt(row.contract_qty) ? flt((flt(row.cumulative_qty) / flt(row.contract_qty)) * 100, 2) : 0,
	});
}
