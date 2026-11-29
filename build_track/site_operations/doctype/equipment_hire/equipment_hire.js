// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Equipment Hire", {
	setup(frm) {
		frm.set_query("construction_project", () => ({ filters: { status: ["not in", ["Closed", "Cancelled"]] } }));
		frm.set_query("supplier", () => ({ filters: { disabled: 0 } }));
	},

	refresh(frm) {
		if (frm.doc.docstatus !== 1) return;
		if (frm.doc.status === "On Hire") {
			frm.add_custom_button(__("Off-Hire"), () =>
				frappe.prompt(
					[{ fieldname: "date", fieldtype: "Date", label: __("Off-Hire Date"), reqd: 1, default: frappe.datetime.get_today() }],
					(v) => frm.call("off_hire", { date: v.date }).then(() => frm.reload_doc()),
					__("Off-Hire {0}", [frm.doc.equipment_name]),
					__("Off-Hire")
				)
			);
		} else if (frm.doc.status === "Off-Hired") {
			frm.add_custom_button(__("Put Back on Hire"), () => frm.call("put_back_on_hire").then(() => frm.reload_doc()));
		}
		if (frm.doc.ownership === "Hired" && frm.doc.status !== "Cancelled") {
			frm.add_custom_button(__("Hire Invoice"), () => invoice_dialog(frm), __("Create"));
		}
		frm.add_custom_button(__("Utilisation"), () =>
			frappe.set_route("query-report", "Equipment Hire Utilisation", { construction_project: frm.doc.construction_project }), __("View")
		);
	},
});

function invoice_dialog(frm) {
	const d = new frappe.ui.Dialog({
		title: __("Invoice Hire Period"),
		fields: [
			{
				fieldname: "to_date",
				fieldtype: "Date",
				label: __("Invoice Up To"),
				reqd: 1,
				default: frm.doc.off_hire_date || frappe.datetime.get_today(),
				change: () => preview(),
			},
			{ fieldname: "preview", fieldtype: "HTML" },
		],
		primary_action_label: __("Create Purchase Invoice"),
		primary_action(values) {
			frm.call("create_invoice", { to_date: values.to_date }).then((r) => {
				d.hide();
				if (r.message) frappe.set_route("Form", "Purchase Invoice", r.message);
			});
		},
	});
	const preview = () => {
		const to_date = d.get_value("to_date");
		if (!to_date) return;
		frm.call("preview_invoice", { to_date }).then((r) => {
			const b = r.message;
			const extras = [b.mobilisation ? __("mobilisation") : "", b.demobilisation ? __("demobilisation") : ""].filter(Boolean).join(", ");
			d.get_field("preview").$wrapper.html(`<div class="bt-preview">
				<div>${__("Period")}: <b>${frappe.datetime.str_to_user(b.from_date)} – ${frappe.datetime.str_to_user(b.to_date)}</b></div>
				<div>${__("Billable")}: <b>${b.units} ${b.unit}</b> (${__("{0} day(s) logged in site reports", [b.days_logged])})</div>
				${extras ? `<div>${__("Includes")}: ${extras}</div>` : ""}
				<div class="bt-preview__total">${__("Amount")}: ${build_track.money(b.amount)}</div>
			</div>`);
		});
	};
	d.show();
	preview();
}
