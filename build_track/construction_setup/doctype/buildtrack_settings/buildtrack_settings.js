// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("BuildTrack Settings", {
	setup(frm) {
		const company = () => frm.doc.company;
		frm.set_query("retention_receivable_account", () => ({ filters: { company: company(), account_type: "Receivable", is_group: 0 } }));
		frm.set_query("retention_payable_account", () => ({ filters: { company: company(), account_type: "Payable", is_group: 0 } }));
		["works_item", "subcontract_item", "equipment_hire_item"].forEach((f) =>
			frm.set_query(f, () => ({ filters: { is_stock_item: 0, disabled: 0 } }))
		);
		frm.set_query("material_warehouse", () => ({ filters: { company: company(), is_group: 0 } }));
		frm.set_query("sales_taxes_template", () => ({ filters: { company: company() } }));
		frm.set_query("purchase_taxes_template", () => ({ filters: { company: company() } }));
	},

	refresh(frm) {
		frm.add_custom_button(__("Create Default Accounts and Items"), () => {
			if (!frm.doc.company) {
				frappe.msgprint(__("Select a Company first."));
				return;
			}
			frm.call("setup_defaults").then((r) => {
				const created = r.message || [];
				frappe.msgprint(
					created.length
						? __("Created:") + "<br>" + created.map((c) => frappe.utils.escape_html(c)).join("<br>")
						: __("Everything was already set up.")
				);
				frm.reload_doc();
			});
		});
		const missing = ["works_item", "retention_receivable_account", "retention_payable_account"].filter((f) => !frm.doc[f]);
		if (missing.length) {
			frm.set_intro(__("Billing is not fully set up yet. Click Create Default Accounts and Items."), "orange");
		}
	},
});
