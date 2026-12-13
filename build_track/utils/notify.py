"""Desk notifications (with a realtime pop-up) and emails. Email is skipped when no outgoing account exists."""

import frappe


def can_send_email() -> bool:
	return bool(frappe.db.exists("Email Account", {"enable_outgoing": 1, "default_outgoing": 1}))


def send_email(recipients, subject, template, args, reference=(None, None)) -> bool:
	recipients = sorted({r for r in recipients or [] if r and r not in ("Administrator", "Guest")})
	if not recipients or not can_send_email():
		return False
	try:
		frappe.sendmail(
			recipients=recipients,
			subject=subject,
			template=template,
			args=args,
			reference_doctype=reference[0],
			reference_name=reference[1],
		)
	except Exception:
		frappe.log_error(title="BuildTrack: email failed")
		return False
	else:
		return True


def users_with_role(role: str) -> list[str]:
	users = frappe.get_all(
		"Has Role",
		filters={"role": role, "parenttype": "User", "parent": ("not in", ("Administrator", "Guest"))},
		pluck="parent",
		distinct=True,
	)
	return [u for u in users if frappe.db.get_value("User", u, "enabled")]


def project_people(construction_project: str, roles=("Project Manager", "Site Engineer")) -> list[str]:
	"""Project manager, site engineer and team members with one of `roles` on the project."""
	values = frappe.db.get_value(
		"Construction Project", construction_project, ["project_manager", "site_engineer"], as_dict=True
	)
	people = {values.project_manager, values.site_engineer} if values else set()
	people |= set(
		frappe.get_all(
			"Construction Project Team",
			filters={
				"parent": construction_project,
				"parenttype": "Construction Project",
				"team_role": ("in", roles),
			},
			pluck="user",
		)
	)
	return sorted(u for u in people if u and frappe.db.get_value("User", u, "enabled"))


def notify(users, subject: str, message: str, doctype: str | None = None, name: str | None = None):
	"""Notification Log entry plus an instant pop-up in the desk (see public/js/build_track.js)."""
	users = sorted({u for u in users or [] if u and u != "Guest"})
	if not users:
		return
	try:
		from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification

		enqueue_create_notification(
			users,
			{
				"type": "Alert",
				"subject": subject,
				"email_content": message,
				"document_type": doctype,
				"document_name": name,
				"from_user": frappe.session.user if frappe.session.user != "Guest" else "Administrator",
			},
		)
	except Exception:
		frappe.log_error(title="BuildTrack: notification failed")
	for user in users:
		frappe.publish_realtime(
			"buildtrack_alert",
			{"subject": subject, "doctype": doctype, "name": name},
			user=user,
			after_commit=True,
		)
