// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Retention Release", {
	setup(frm) {
		frm.set_query("subcontract", () => ({ filters: { construction_project: frm.doc.construction_project, docstatus: 1 } }));
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0 && frm.doc.construction_project) {
			frm.add_custom_button(__("Get Retention Entries"), () => get_entries(frm)).addClass("btn-primary");
		}
		if (frm.doc.journal_entry) {
			frm.add_custom_button(__("Journal Entry"), () => frappe.set_route("Form", "Journal Entry", frm.doc.journal_entry), __("View"));
		}
	},

	release_for(frm) {
		if (frm.doc.release_for === "Client") frm.set_value("subcontract", null);
		frm.clear_table("items");
		frm.refresh_field("items");
		totals(frm);
	},

	release_percent(frm) {
		(frm.doc.items || []).forEach((r) => {
			r.release_amount = flt((flt(r.balance) * flt(frm.doc.release_percent)) / 100, 2);
		});
		frm.refresh_field("items");
		totals(frm);
	},
});

frappe.ui.form.on("Retention Release Item", {
	release_amount: totals,
	items_remove: totals,
});

function get_entries(frm) {
	if (frm.doc.release_for === "Subcontractor" && !frm.doc.subcontract) {
		frappe.msgprint(__("Select the subcontract first."));
		return;
	}
	frm.call("get_entries").then((r) => {
		frm.clear_table("items");
		(r.message || []).forEach((row) => frm.add_child("items", row));
		frm.refresh_field("items");
		totals(frm);
		if (!(r.message || []).length) frappe.msgprint(__("No retention left to release. Retention is booked when a certificate's invoice is submitted."));
	});
}

function totals(frm) {
	const sum = (f) => flt((frm.doc.items || []).reduce((s, r) => s + flt(r[f]), 0), 2);
	frm.set_value({
		total_retention: sum("retention_amount"),
		total_released_before: sum("released_before"),
		balance_before: sum("balance"),
		release_amount: sum("release_amount"),
	});
}
