// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("BOQ Item", {
	setup(frm) {
		frm.set_query("labour_trade", "resources", () => ({ filters: { is_active: 1 } }));
		frm.set_query("item_code", "resources", () => ({ filters: { disabled: 0 } }));
	},

	onload(frm) {
		load_bills(frm);
	},

	boq(frm) {
		load_bills(frm);
	},

	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("BOQ"), () => frappe.set_route("Form", "BOQ", frm.doc.boq), __("View"));
		frm.add_custom_button(__("Cost Variance"), () =>
			frappe.set_route("query-report", "BOQ Cost Variance", { construction_project: frm.doc.construction_project }), __("View")
		);
		if ((frm.doc.resources || []).some((r) => r.resource_type === "Material" && r.item_code)) {
			frm.add_custom_button(__("Material Request"), () =>
				frm.call("make_material_request").then((r) => r.message && frappe.set_route("Form", "Material Request", r.message)), __("Create")
			);
		}
		if (frm.doc.variation_order) {
			frm.set_intro(__("Added by Variation Order {0}.", [frm.doc.variation_order.bold()]), "purple");
		}
	},

	original_qty: calculate,
	rate: calculate,
});

frappe.ui.form.on("BOQ Item Resource", {
	qty_per_unit: calculate,
	rate: calculate,
	wastage_percent: calculate,
	resource_type: calculate,
	resources_remove: calculate,

	item_code(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.item_code) return;
		frappe.db.get_value("Item", row.item_code, ["item_name", "stock_uom", "valuation_rate", "last_purchase_rate"]).then((r) => {
			const item = r.message || {};
			frappe.model.set_value(cdt, cdn, {
				description: row.description || item.item_name,
				uom: item.stock_uom,
				rate: row.rate || item.last_purchase_rate || item.valuation_rate || 0,
			});
		});
	},

	labour_trade(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.labour_trade) return;
		frappe.db.get_value("Labour Trade", row.labour_trade, "hourly_rate").then((r) => {
			frappe.model.set_value(cdt, cdn, {
				description: row.description || row.labour_trade,
				rate: row.rate || (r.message && r.message.hourly_rate) || 0,
			});
		});
	},
});

function load_bills(frm) {
	if (!frm.doc.boq) return;
	frappe.db.get_doc("BOQ", frm.doc.boq).then((boq) => {
		frm.set_df_property("bill_no", "options", (boq.bills || []).map((b) => ({ label: `${b.bill_no} · ${b.title}`, value: b.bill_no })));
		const locked = boq.status !== "Draft" && !frm.is_new();
		["bill_no", "description", "uom", "original_qty", "rate", "item_type"].forEach((f) => frm.set_df_property(f, "read_only", locked ? 1 : 0));
		if (locked && !frm.doc.variation_order) {
			frm.set_intro(__("The BOQ is approved: quantities and rates change through Variation Orders. The cost build-up and schedule stay editable."), "blue");
		}
	});
}

// Live totals while editing (the server recalculates everything on save)
function calculate(frm) {
	const qty = flt(frm.doc.original_qty) + flt(frm.doc.variation_qty);
	let rate = 0;
	const by_type = { Material: 0, Labour: 0, Equipment: 0, Subcontract: 0, Other: 0 };
	(frm.doc.resources || []).forEach((row) => {
		const per_unit = flt(row.qty_per_unit) * flt(row.rate) * (1 + flt(row.wastage_percent) / 100);
		row.amount_per_unit = flt(per_unit, 2);
		row.total_qty = flt(flt(row.qty_per_unit) * qty * (1 + flt(row.wastage_percent) / 100), 3);
		row.total_amount = flt(per_unit * qty, 2);
		by_type[row.resource_type in by_type ? row.resource_type : "Other"] += row.total_amount;
		rate += per_unit;
	});
	frm.refresh_field("resources");
	const budget = Object.values(by_type).reduce((a, b) => a + b, 0);
	const amount = flt(qty * flt(frm.doc.rate), 2);
	frm.set_value({
		qty,
		amount,
		budget_rate: flt(rate, 2),
		budget_amount: flt(budget, 2),
		margin_amount: flt(amount - budget, 2),
		margin_percent: amount ? flt(((amount - budget) / amount) * 100, 2) : 0,
		material_budget: flt(by_type.Material, 2),
		labour_budget: flt(by_type.Labour, 2),
		equipment_budget: flt(by_type.Equipment, 2),
		subcontract_budget: flt(by_type.Subcontract, 2),
		other_budget: flt(by_type.Other, 2),
	});
}
