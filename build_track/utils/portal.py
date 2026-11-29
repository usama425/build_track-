"""Client portal helpers: login check and a dependency-free SVG S-curve."""

from html import escape

import frappe
from frappe import _

from build_track.utils.permissions import portal_projects

CURVES = (
	# key, label, colour, dashed
	("planned", "Planned", "#94a3b8", True),
	("earned", "Work done", "#2563eb", False),
	("certified", "Certified", "#16a34a", False),
)


def build_context(context, title: str):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=" + frappe.local.request.path
		raise frappe.Redirect
	context.no_cache = 1
	context.show_sidebar = True
	context.title = title
	context.project_names = portal_projects()
	return context


def s_curve_svg(labels: list[str], rows: list[dict], width: int = 680, height: int = 260) -> str:
	"""Planned / work done / certified cumulative % as an inline SVG line chart."""
	if len(rows) < 2:
		return ""
	left, right, top, bottom = 40, 12, 12, 34
	plot_w, plot_h = width - left - right, height - top - bottom
	step = plot_w / (len(rows) - 1)

	def x(i):
		return round(left + i * step, 1)

	def y(value):
		return round(top + (100 - max(min(float(value or 0), 100), 0)) / 100 * plot_h, 1)

	parts = [
		f'<svg class="bt-curve" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(_("S-curve"))}" xmlns="http://www.w3.org/2000/svg">'
	]
	for pct in (0, 25, 50, 75, 100):
		parts.append(
			f'<line x1="{left}" x2="{width - right}" y1="{y(pct)}" y2="{y(pct)}" stroke="#e5e7eb" stroke-width="1"/>'
			f'<text x="{left - 6}" y="{y(pct) + 4}" text-anchor="end" font-size="10" fill="#6b7280">{pct}%</text>'
		)
	every = max(1, len(labels) // 8)
	for i, label in enumerate(labels):
		if i % every == 0 or i == len(labels) - 1:
			parts.append(
				f'<text x="{x(i)}" y="{height - bottom + 16}" text-anchor="middle" font-size="10" fill="#6b7280">{escape(str(label))}</text>'
			)
	for key, _label, colour, dashed in CURVES:
		points = " ".join(f"{x(i)},{y(r[key])}" for i, r in enumerate(rows) if r.get(key) is not None)
		if points.count(",") < 2:
			continue
		dash = ' stroke-dasharray="5 4"' if dashed else ""
		parts.append(f'<polyline points="{points}" fill="none" stroke="{colour}" stroke-width="2.2"{dash}/>')
	parts.append("</svg>")
	legend = "".join(
		f'<span class="bt-legend__item"><i style="background:{colour}"></i>{escape(_(label))}</span>'
		for _key, label, colour, _dashed in CURVES
	)
	return "".join(parts) + f'<div class="bt-legend">{legend}</div>'
