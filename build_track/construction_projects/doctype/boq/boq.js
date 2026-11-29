// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("BOQ", {
	refresh(frm) {
		if (frm.is_new()) return;
		const roles = frappe.user_roles;
		if (frm.doc.status === "Draft") {
			frm.add_custom_button(__("Add Item"), () => frappe.new_doc("BOQ Item", { boq: frm.doc.name }));
			frm.add_custom_button(__("Import Items"), () => {
				frappe.route_options = { reference_doctype: "BOQ Item", import_type: "Insert New Records" };
				frappe.set_route("Form", "Data Import", "new");
			});
			if (roles.some((r) => ["Construction Manager", "Quantity Surveyor", "System Manager"].includes(r))) {
				frm.add_custom_button(__("Approve BOQ"), () =>
					frappe.confirm(__("Approve the BOQ? Quantities and rates are then changed only through Variation Orders."), () =>
						frm.call("approve").then(() => frm.reload_doc())
					)
				).addClass("btn-primary");
			}
		} else if (frm.doc.status === "Approved") {
			frm.add_custom_button(__("Variation Order"), () =>
				frappe.new_doc("Variation Order", { construction_project: frm.doc.construction_project })
			);
			if (roles.some((r) => ["Construction Manager", "System Manager"].includes(r))) {
				frm.add_custom_button(__("Reopen as Draft"), () => frm.call("reopen").then(() => frm.reload_doc()), __("Status"));
			}
		}
		frm.add_custom_button(__("All Items"), () => frappe.set_route("List", "BOQ Item", { boq: frm.doc.name }), __("View"));
		frm.add_custom_button(__("Cost Variance"), () =>
			frappe.set_route("query-report", "BOQ Cost Variance", { construction_project: frm.doc.construction_project }), __("View")
		);
		frm.add_custom_button(__("Construction Project"), () =>
			frappe.set_route("Form", "Construction Project", frm.doc.construction_project), __("View")
		);
		render_items(frm);
	},
});

function render_items(frm) {
	const $wrapper = frm.get_field("items_html").$wrapper;
	$wrapper.html(`<div class="text-muted small">${__("Loading items...")}</div>`);
	frm.call("get_lines").then((r) => {
		const bills = r.message || [];
		if (!bills.some((b) => b.items.length)) {
			$wrapper.html(`<div class="text-muted small">${__("No items yet. Use Add Item or Import Items (one row per item, with its bill).")}</div>`);
			return;
		}
		const e = build_track.escape;
		const html = bills
			.map((bill) => {
				const rows = bill.items
					.map(
						(i) => `<tr data-name="${e(i.name)}">
							<td><a href="/desk/boq-item/${encodeURIComponent(i.name)}">${e(i.item_no)}</a>${i.is_variation ? ` <span class="indicator-pill purple">${__("VO")}</span>` : ""}</td>
							<td>${e(i.description)}</td><td>${e(i.uom)}</td>
							<td class="text-right">${format_number(i.qty, null, 3)}</td>
							<td class="text-right">${build_track.money(i.rate)}</td>
							<td class="text-right">${build_track.money(i.amount)}</td>
							<td class="text-right">${build_track.money(i.budget_amount)}</td>
							<td style="min-width: 90px">${build_track.progress_bar(i.progress_percent)}</td>
						</tr>`
					)
					.join("");
				return `<tr class="bt-boq__bill"><td colspan="5">${__("Bill {0}", [e(bill.bill_no)])} · ${e(bill.title)}</td>
						<td class="text-right">${build_track.money(bill.amount)}</td><td class="text-right">${build_track.money(bill.budget)}</td><td></td></tr>${rows}`;
			})
			.join("");
		$wrapper.html(`<div class="bt-boq"><table class="table table-sm">
			<thead><tr><th>${__("Item")}</th><th>${__("Description")}</th><th>${__("Unit")}</th><th class="text-right">${__("Qty")}</th>
			<th class="text-right">${__("Rate")}</th><th class="text-right">${__("Amount")}</th><th class="text-right">${__("Budget")}</th><th>${__("Done")}</th></tr></thead>
			<tbody>${html}</tbody></table></div>`);
	});
}
