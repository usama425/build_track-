// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Subcontract Payment Certificate", {
	setup(frm) {
		frm.set_query("subcontract", () => ({ filters: { docstatus: 1, status: ["in", ["Active", "Completed"]] } }));
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0 && frm.is_new() && !(frm.doc.items || []).length) {
			frm.set_intro(__("Choose the subcontract and valuation date and save: every subcontract line is added, starting from the last certificate."), "blue");
		}
		if (frm.doc.docstatus === 1) {
			if (!frm.doc.purchase_invoice && flt(frm.doc.gross_this_period) > 0) {
				frm.add_custom_button(__("Purchase Invoice"), () => frm.call("create_invoice").then(() => frm.reload_doc()), __("Create"));
			}
			if (frm.doc.purchase_invoice) {
				frm.add_custom_button(__("Purchase Invoice"), () => frappe.set_route("Form", "Purchase Invoice", frm.doc.purchase_invoice), __("View"));
			}
		}
		if (frm.doc.subcontract) {
			frm.add_custom_button(__("Subcontract"), () => frappe.set_route("Form", "Subcontract", frm.doc.subcontract), __("View"));
		}
	},
});

frappe.ui.form.on("Subcontract Payment Certificate Item", {
	cumulative_qty(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		const previous_amount = flt(flt(row.previous_qty) * flt(row.rate), 2);
		const cumulative_amount = flt(flt(row.cumulative_qty) * flt(row.rate), 2);
		frappe.model.set_value(cdt, cdn, {
			this_period_qty: flt(flt(row.cumulative_qty) - flt(row.previous_qty), 3),
			cumulative_amount,
			this_period_amount: flt(cumulative_amount - previous_amount, 2),
		});
	},
});
