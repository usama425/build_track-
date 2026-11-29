// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Variation Order", {
	setup(frm) {
		frm.set_query("construction_project", () => ({ filters: { status: ["not in", ["Closed", "Cancelled"]] } }));
		frm.set_query("boq_item", "items", () => ({ filters: { construction_project: frm.doc.construction_project } }));
	},

	refresh(frm) {
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("BOQ"), () => frappe.set_route("Form", "BOQ", frm.doc.boq), __("View"));
		}
		if (frm.doc.docstatus === 0 && !frm.is_new()) {
			frm.set_intro(__("Submitting approves the variation: new items are added to the BOQ and quantities are changed at their contract rates."), "blue");
		}
	},

	items_remove: totals,
});

frappe.ui.form.on("Variation Order Item", {
	change_type(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (row.change_type === "New Item") frappe.model.set_value(cdt, cdn, "boq_item", null);
	},

	boq_item(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.boq_item) return;
		frappe.db.get_value("BOQ Item", row.boq_item, ["item_no", "description", "uom", "rate", "budget_rate", "bill_no"]).then((r) => {
			const item = r.message || {};
			frappe.model.set_value(cdt, cdn, {
				item_no: item.item_no,
				description: item.description,
				uom: item.uom,
				rate: item.rate,
				budget_rate: item.budget_rate,
				bill_no: item.bill_no,
			});
		});
	},

	qty: line,
	rate: line,
	budget_rate: line,
});

function line(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	row.amount = flt(flt(row.qty) * flt(row.rate), 2);
	row.budget_amount = flt(flt(row.qty) * flt(row.budget_rate), 2);
	frm.refresh_field("items");
	totals(frm);
}

function totals(frm) {
	let additions = 0;
	let omissions = 0;
	let budget = 0;
	(frm.doc.items || []).forEach((r) => {
		if (flt(r.amount) >= 0) additions += flt(r.amount);
		else omissions -= flt(r.amount);
		budget += flt(r.budget_amount);
	});
	frm.set_value({
		total_additions: flt(additions, 2),
		total_omissions: flt(omissions, 2),
		net_change: flt(additions - omissions, 2),
		budget_impact: flt(budget, 2),
	});
}
