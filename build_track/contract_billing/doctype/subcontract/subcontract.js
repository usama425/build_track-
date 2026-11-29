// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Subcontract", {
	setup(frm) {
		frm.set_query("construction_project", () => ({ filters: { status: ["not in", ["Closed", "Cancelled"]] } }));
		frm.set_query("boq_item", "items", () => ({ filters: { construction_project: frm.doc.construction_project } }));
		frm.set_query("supplier", () => ({ filters: { disabled: 0 } }));
	},

	onload(frm) {
		if (!frm.is_new()) return;
		frappe.db.get_doc("BuildTrack Settings").then((s) => {
			["retention_percent", "retention_limit_percent", "advance_recovery_percent", "recovery_start_percent", "full_recovery_percent", "payment_terms_days"].forEach((f) => {
				if (frm.doc[f] == null && s[f] != null) frm.set_value(f, s[f]);
			});
		});
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0 && frm.doc.construction_project) {
			frm.add_custom_button(__("Add BOQ Items"), () => pick_boq_items(frm));
		}
		if (frm.doc.docstatus === 1) {
			if (["Active", "Completed"].includes(frm.doc.status)) {
				frm.add_custom_button(__("Payment Certificate"), () =>
					frappe.new_doc("Subcontract Payment Certificate", { subcontract: frm.doc.name }), __("Create")
				);
			}
			frm.add_custom_button(__("Retention Release"), () =>
				frappe.new_doc("Retention Release", {
					release_for: "Subcontractor",
					construction_project: frm.doc.construction_project,
					subcontract: frm.doc.name,
				}), __("Create")
			);
			const next = { Active: ["Completed"], Completed: ["Active", "Closed"] }[frm.doc.status] || [];
			next.forEach((status) =>
				frm.add_custom_button(__(status === "Active" ? "Reopen" : `Mark ${status}`), () =>
					frm.call("set_status", { status }).then(() => frm.reload_doc()), __("Status")
				)
			);
		}
	},
});

frappe.ui.form.on("Subcontract Item", {
	qty: line,
	rate: line,
	items_remove: totals,
	boq_item(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!row.boq_item) return;
		frappe.db.get_value("BOQ Item", row.boq_item, ["description", "uom", "rate"]).then((r) => {
			const item = r.message || {};
			frappe.model.set_value(cdt, cdn, { description: item.description, uom: item.uom, boq_rate: item.rate });
		});
	},
});

function line(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	frappe.model.set_value(cdt, cdn, "amount", flt(flt(row.qty) * flt(row.rate), 2));
	totals(frm);
}

function totals(frm) {
	frm.set_value("contract_value", flt((frm.doc.items || []).reduce((sum, r) => sum + flt(r.qty) * flt(r.rate), 0), 2));
}

function pick_boq_items(frm) {
	frappe.call("build_track.contract_billing.doctype.subcontract.subcontract.get_boq_items", {
		construction_project: frm.doc.construction_project,
	}).then((r) => {
		const present = new Set((frm.doc.items || []).map((i) => i.boq_item));
		const rows = (r.message || []).filter((i) => !present.has(i.name) && flt(i.open_qty) > 0);
		if (!rows.length) {
			frappe.msgprint(__("Every BOQ item of this project is already fully subcontracted or listed."));
			return;
		}
		const d = new frappe.ui.Dialog({
			title: __("Add BOQ Items"),
			size: "extra-large",
			fields: [
				{
					fieldname: "items",
					fieldtype: "Table",
					cannot_add_rows: 1,
					in_place_edit: 1,
					data: rows.map((i) => ({
						add: 0,
						boq_item: i.name,
						item_no: i.item_no,
						description: i.description,
						open_qty: i.open_qty,
						rate: i.suggested_rate,
					})),
					fields: [
						{ fieldname: "add", fieldtype: "Check", label: __("Add"), in_list_view: 1, columns: 1 },
						{ fieldname: "item_no", fieldtype: "Data", label: __("Item"), in_list_view: 1, read_only: 1, columns: 1 },
						{ fieldname: "description", fieldtype: "Data", label: __("Description"), in_list_view: 1, read_only: 1, columns: 4 },
						{ fieldname: "open_qty", fieldtype: "Float", label: __("Qty"), in_list_view: 1, columns: 2 },
						{ fieldname: "rate", fieldtype: "Currency", label: __("Subcontract Rate"), in_list_view: 1, columns: 2 },
						{ fieldname: "boq_item", fieldtype: "Data", hidden: 1 },
					],
				},
			],
			primary_action_label: __("Add Selected"),
			primary_action(values) {
				(values.items || []).filter((i) => i.add).forEach((i) => {
					frm.add_child("items", { boq_item: i.boq_item, description: i.description, qty: i.open_qty, rate: i.rate, amount: flt(flt(i.open_qty) * flt(i.rate), 2) });
				});
				frm.refresh_field("items");
				totals(frm);
				d.hide();
			},
		});
		d.show();
	});
}
