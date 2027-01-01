"""Technical floor plan of the igloo (SVG): wall circles, every mat, and the measurements.

Drawn from above, like the 3D "Top" view: x to the right, z downwards (the 3D view's −z is
the top of the drawing), the entrance to the right. All numbers come from the IglooPlan, so
the drawing can be checked with a tape measure on site.
"""
import math

from iglu.config import IGLOO_MAT_FOOT_SHARE, IGLOO_SLEEPING_HEIGHT_M
from iglu.igloo import LAYOUTS, sleeping_space, to_floor

WIDTH = 900
INK = "#1F2937"
MUTED = "#6B7280"
WALL_FILL = "#E5E7EB"
MAT_FILL, MAT_EDGE = "#FDE7C4", "#B45309"
FIT = "#2563EB"
ALERT = "#DC2626"


def cm(metres):
    return f"{metres * 100:.0f}"


def mat_outline(width, length, foot):
    """Mat outline in its own frame (x across, y towards the head), like the 3D view."""
    hw, fw, hl = width / 2, width * foot / 2, length / 2
    r = min(0.12, hw)

    def curve(p0, p1, p2, steps=5):
        return [
            ((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1])
            for t in (i / steps for i in range(1, steps + 1))
        ]

    points = [(-fw + 0.05, -hl), (fw - 0.05, -hl)]
    points += curve((fw - 0.05, -hl), (fw, -hl), (fw, -hl + 0.05))
    points += [(hw, hl * 0.35), (hw, hl - r)]
    points += curve((hw, hl - r), (hw, hl), (hw - r, hl))
    points += [(-hw + r, hl)]
    points += curve((-hw + r, hl), (-hw, hl), (-hw, hl - r))
    points += [(-hw, hl * 0.35), (-fw, -hl + 0.05)]
    points += curve((-fw, -hl + 0.05), (-fw, -hl), (-fw + 0.05, -hl))
    return points


class Sheet:
    """Drawing in metres, centred on the igloo's middle, written as SVG in pixels."""

    def __init__(self, radius, side_px, top_px, bottom_px):
        """`radius` in metres fills the width except `side_px` on each side for labels;
        `top_px` and `bottom_px` are kept free above and below the circle."""
        self.scale = (WIDTH - 2 * side_px) / (2 * radius)
        self.cx = WIDTH / 2
        self.cy = top_px + radius * self.scale
        self.height = self.cy + radius * self.scale + bottom_px
        self.parts = []

    def px(self, x, z):
        return self.cx + x * self.scale, self.cy + z * self.scale

    def add(self, svg):
        self.parts.append(svg)

    def circle(self, radius, stroke=INK, width=1.2, dash="", fill="none"):
        dash = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<circle cx="{self.cx:.1f}" cy="{self.cy:.1f}" r="{radius * self.scale:.1f}" fill="{fill}" '
                 f'stroke="{stroke}" stroke-width="{width}"{dash}/>')

    def polygon(self, points, fill, stroke, width=1.2, dash=""):
        dash = f' stroke-dasharray="{dash}"' if dash else ""
        coordinates = " ".join(f"{x:.1f},{y:.1f}" for x, y in (self.px(*p) for p in points))
        self.add(f'<polygon points="{coordinates}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"{dash}/>')

    def line(self, a, b, stroke=INK, width=1, dash="", markers=""):
        (x1, y1), (x2, y2) = self.px(*a), self.px(*b)
        dash = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}" '
                 f'stroke-width="{width}"{dash}{markers}/>')

    def text(self, at, label, size=12, color=INK, anchor="middle", angle=0.0, weight="normal", halo="#FFFFFF"):
        x, y = self.px(*at)
        halo_style = f' paint-order="stroke" stroke="{halo}" stroke-width="3"' if halo else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" text-anchor="{anchor}" '
                 f'dominant-baseline="middle" font-weight="{weight}" transform="rotate({angle:.1f} {x:.1f} {y:.1f})"'
                 f'{halo_style}>{label}</text>')

    def dimension(self, a, b, label, offset=0.0, color=INK):
        """Dimension line between a and b (metres), moved `offset` metres sideways, with
        extension lines, arrows at both ends and the label along the line."""
        dx, dz = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dz)
        nx, nz = -dz / length, dx / length
        a2 = (a[0] + nx * offset, a[1] + nz * offset)
        b2 = (b[0] + nx * offset, b[1] + nz * offset)
        if offset:
            tip = 0.04 if offset > 0 else -0.04
            self.line(a, (a2[0] + nx * tip, a2[1] + nz * tip), stroke=color, width=0.6)
            self.line(b, (b2[0] + nx * tip, b2[1] + nz * tip), stroke=color, width=0.6)
        self.line(a2, b2, stroke=color, width=1, markers=f' marker-start="url(#arrow-{color[1:]})" '
                  f'marker-end="url(#arrow-{color[1:]})"')
        angle = math.degrees(math.atan2(dz, dx))
        if angle > 90 or angle < -90:
            angle -= 180
        middle = ((a2[0] + b2[0]) / 2, (a2[1] + b2[1]) / 2)
        # Label just above the line as read (the side the text leans towards).
        up = -1 if -90 <= math.degrees(math.atan2(dz, dx)) <= 90 else 1
        lift = 9 / self.scale
        self.text((middle[0] - nx * lift * up, middle[1] - nz * lift * up), label, size=11, color=color, angle=angle)

    def svg(self):
        arrows = "".join(
            f'<marker id="arrow-{color[1:]}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
            f'orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="{color}"/></marker>'
            for color in (INK, FIT, ALERT, MAT_EDGE)
        )
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {self.height:.0f}" width="{WIDTH}" '
            f'height="{self.height:.0f}" font-family="Helvetica, Arial, sans-serif">'
            f'<defs>{arrows}</defs><rect width="100%" height="100%" fill="#FFFFFF"/>'
            + "".join(self.parts) + "</svg>"
        )


def floor_plan_svg(plan, spec):
    r, outer, fit = plan.inner_radius, plan.outer_radius, plan.fit_radius
    sheet = Sheet(radius=outer, side_px=190, top_px=45, bottom_px=210)

    # Wall footprint at the floor (grey ring), the wall at sleeping height (blue, dashed).
    sheet.add(
        f'<path d="M {sheet.cx - outer * sheet.scale:.1f},{sheet.cy:.1f} a {outer * sheet.scale:.1f},{outer * sheet.scale:.1f} 0 1,0 '
        f'{2 * outer * sheet.scale:.1f},0 a {outer * sheet.scale:.1f},{outer * sheet.scale:.1f} 0 1,0 {-2 * outer * sheet.scale:.1f},0 '
        f'M {sheet.cx - r * sheet.scale:.1f},{sheet.cy:.1f} a {r * sheet.scale:.1f},{r * sheet.scale:.1f} 0 1,0 {2 * r * sheet.scale:.1f},0 '
        f'a {r * sheet.scale:.1f},{r * sheet.scale:.1f} 0 1,0 {-2 * r * sheet.scale:.1f},0 Z" fill="{WALL_FILL}" fill-rule="evenodd"/>'
    )
    sheet.circle(outer, width=1.6)
    sheet.circle(r, width=1.6)
    sheet.circle(fit, stroke=FIT, width=1, dash="6 4")
    if plan.star_feet_radius:
        sheet.circle(plan.star_feet_radius, stroke=MUTED, width=0.8, dash="3 3")

    # Centre: where the string or ski pole for the radius is anchored.
    for a, b in (((-0.08, 0), (0.08, 0)), ((0, -0.08), (0, 0.08))):
        sheet.line(a, b, width=1.2)

    # Entrance, to the right, dug under the wall.
    sheet.polygon([(r - 0.2, -0.3), (outer + 0.55, -0.3), (outer + 0.55, 0.3), (r - 0.2, 0.3)],
                  fill="none", stroke=MUTED, width=1, dash="5 3")
    sheet.text((outer + 0.32, 0.0), "entrance", size=11, color=MUTED, angle=90)

    # Mats: sleeping space (mat plus bag, dashed), the mat, and its name and size.
    for placement in plan.sleepers:
        sheet.polygon(sleeping_space(placement), fill="none", stroke=MAT_EDGE, width=0.8, dash="4 3")
        outline = mat_outline(placement["width"], placement["length"],
                              IGLOO_MAT_FOOT_SHARE if placement["tapered"] else 1.0)
        sheet.polygon([to_floor(placement, x, y) for x, y in outline], fill=MAT_FILL, stroke=MAT_EDGE, width=1.2)

    if plan.layout == "side_by_side":
        draw_row_dimensions(sheet, plan, spec)
    else:
        draw_star_dimensions(sheet, plan)

    # Smallest gap between a sleeping space and the wall at sleeping height.
    corner = max((c for p in plan.sleepers for c in sleeping_space(p)), key=lambda c: math.hypot(*c))
    distance = math.hypot(*corner)

    # Radii from the centre cross, labelled outside the wall so no mat is covered. Pick
    # directions away from the gap line and the entrance.
    corner_angle = math.degrees(math.atan2(-corner[1], corner[0]))
    free = [a for a in (135, 45, 155, 25, 115, 65) if angle_apart(a, corner_angle) > 20]
    radius_callout(sheet, free[0], r, outer, f"r {cm(r)} cm inside, at the floor")
    radius_callout(sheet, free[1], fit, outer,
                   f"r {cm(fit)} cm at {cm(IGLOO_SLEEPING_HEIGHT_M)} cm height", color=FIT)

    # Wall thickness at the floor, lower left. Blocks lean inwards, so the footprint is a
    # little narrower than the block thickness.
    low = wall_direction = (-math.cos(math.radians(30)), math.sin(math.radians(30)))
    sheet.line((r * low[0], r * low[1]), (outer * low[0], outer * low[1]), width=1,
               markers=f' marker-start="url(#arrow-{INK[1:]})" marker-end="url(#arrow-{INK[1:]})"')
    label_at = ((outer + 0.06) * wall_direction[0], (outer + 0.06) * wall_direction[1])
    sheet.text(label_at, f"wall {cm(outer - r)} cm at the floor", size=11, anchor="end")
    sheet.text((label_at[0], label_at[1] + 15 / sheet.scale), f"({cm(spec.block_thickness)} cm blocks, leaning in)",
               size=10, color=MUTED, anchor="end")
    on_wall = (corner[0] / distance * fit, corner[1] / distance * fit)
    color = FIT if plan.clearance >= -0.005 else ALERT
    sheet.line(corner, on_wall, stroke=color, width=1.6)
    sheet.text(((corner[0] + on_wall[0]) / 2 + 0.16 * corner[0] / distance,
                (corner[1] + on_wall[1]) / 2 + 0.16 * corner[1] / distance),
               f"gap {cm(plan.clearance)} cm", size=11, color=color)

    # Diameters under the circle.
    sheet.dimension((-r, 0), (r, 0), f"Ø {cm(2 * r)} cm inside", offset=outer + 30 / sheet.scale)
    sheet.dimension((-outer, 0), (outer, 0), f"Ø {cm(2 * outer)} cm outside", offset=outer + 62 / sheet.scale)

    # Mat labels last, so the radius lines run under them.
    for placement in plan.sleepers:
        angle = -math.degrees(placement["rot"])
        head = to_floor(placement, 0, placement["length"] * 0.22)
        middle = to_floor(placement, 0, -placement["length"] * 0.02)
        foot = to_floor(placement, 0, -placement["length"] * 0.24)
        sheet.text(head, placement["name"], size=12, weight="bold", angle=angle, halo=MAT_FILL)
        sheet.text(middle, f'{cm(placement["length"])} × {cm(placement["width"])}', size=11, angle=angle,
                   halo=MAT_FILL)
        sheet.text(foot, placement["mat"].lower(), size=10, color=MUTED, angle=angle, halo=MAT_FILL)

    draw_title_block(sheet, plan, spec)
    return sheet.svg()


def angle_apart(a, b):
    return abs((a - b + 180) % 360 - 180)


def radius_callout(sheet, angle, radius, outer, label, color=INK):
    """Radius from the centre to `radius` at `angle` (degrees, counter-clockwise from the
    entrance side), with a thin leader out of the wall and the label there."""
    direction = (math.cos(math.radians(angle)), -math.sin(math.radians(angle)))
    end = (direction[0] * radius, direction[1] * radius)
    beyond = (direction[0] * (outer + 0.12), direction[1] * (outer + 0.12))
    sheet.line((0, 0), end, stroke=color, width=1.1, markers=f' marker-end="url(#arrow-{color[1:]})"')
    sheet.line(end, beyond, stroke=color, width=0.6, dash="2 2")
    anchor = "start" if direction[0] >= 0 else "end"
    nudge = 0.04 if direction[0] >= 0 else -0.04
    sheet.text((beyond[0] + nudge, beyond[1]), label, size=12, color=color, anchor=anchor, weight="bold")


def draw_row_dimensions(sheet, plan, spec):
    """Chain of widths above the row of mats, the total width, and each sleeping length."""
    mats = sorted(plan.sleepers, key=lambda p: p["x"])
    top = -max((p["length"] + p["bag"]) / 2 for p in mats)
    level = top - 0.12
    for index, p in enumerate(mats):
        left, right = p["x"] - p["width"] / 2, p["x"] + p["width"] / 2
        sheet.dimension((left, level), (right, level), cm(p["width"]), color=MAT_EDGE)
        if index + 1 < len(mats) and spec.mat_gap >= 0.04:
            sheet.text(((right + mats[index + 1]["x"] - mats[index + 1]["width"] / 2) / 2, level - 0.07),
                       cm(spec.mat_gap), size=9, color=MUTED)
    left_edge = mats[0]["x"] - mats[0]["width"] / 2
    right_edge = mats[-1]["x"] + mats[-1]["width"] / 2
    sheet.dimension((left_edge, level - 0.2), (right_edge, level - 0.2),
                    f"{cm(right_edge - left_edge)} cm across all mats", color=MAT_EDGE)
    # Sleeping length (mat + bag) of the outermost mats, where the fit is tightest.
    # Drawn so the label sits on the outer side, away from the mat.
    for p, side in ((mats[0], -1), (mats[-1], 1)):
        x = p["x"] + side * (p["width"] / 2 + 0.1)
        half = (p["length"] + p["bag"]) / 2
        a, b = ((x, -half), (x, half)) if side < 0 else ((x, half), (x, -half))
        sheet.dimension(a, b, f"{cm(2 * half)} with bag", color=MAT_EDGE)


def draw_star_dimensions(sheet, plan):
    """Radius of the feet circle and the reach of each sleeping space."""
    sheet.text((0, plan.star_feet_radius + 0.08), f"feet circle r {cm(plan.star_feet_radius)}", size=10, color=MUTED)
    for p in plan.sleepers:
        distance = math.hypot(p["x"], p["z"])
        direction = (p["x"] / distance, p["z"] / distance)
        outer_end = distance + (p["length"] + p["bag"]) / 2
        side = (direction[1] * (p["width"] / 2 + 0.08), -direction[0] * (p["width"] / 2 + 0.08))
        sheet.dimension((side[0], side[1]), (direction[0] * outer_end + side[0], direction[1] * outer_end + side[1]),
                        f"{cm(outer_end)}", color=MAT_EDGE)


def draw_title_block(sheet, plan, spec):
    """Key facts, the legend and a 1 m scale bar under the drawing."""
    y = sheet.height - 98
    left = 30
    facts = [
        f"<tspan font-weight='bold'>Igloo floor plan</tspan> · {LAYOUTS[plan.layout].lower()} · "
        f"{len(plan.sleepers)} {'person' if len(plan.sleepers) == 1 else 'people'}",
        f"Inside Ø {cm(2 * plan.inner_radius)} cm at the floor, height {cm(plan.inner_height)} cm · "
        f"wall {cm(spec.block_thickness)} cm · {plan.block_count} blocks · gap to wall {cm(plan.clearance)} cm",
        "Grey: wall at the floor. Blue dashed: wall at sleeping height, where the mats must fit.",
        "Orange dashed: mat plus sleeping bag. Measure from the centre cross."
        + (" Orange numbers along the mats: centre to the end of the bag." if plan.layout == "star" else ""),
    ]
    for index, fact in enumerate(facts):
        sheet.add(f'<text x="{left}" y="{y + index * 18:.1f}" font-size="12" fill="{INK if index < 2 else MUTED}">{fact}</text>')
    # Scale bar: 1 m in 10 cm steps.
    bar_y = y + 72
    for step in range(10):
        x0 = left + step * 0.1 * sheet.scale
        fill = INK if step % 2 == 0 else "#FFFFFF"
        sheet.add(f'<rect x="{x0:.1f}" y="{bar_y:.1f}" width="{0.1 * sheet.scale:.1f}" height="6" fill="{fill}" '
                  f'stroke="{INK}" stroke-width="0.8"/>')
    sheet.add(f'<text x="{left}" y="{bar_y + 20:.1f}" font-size="11" fill="{INK}">0</text>'
              f'<text x="{left + sheet.scale:.1f}" y="{bar_y + 20:.1f}" font-size="11" fill="{INK}" '
              f'text-anchor="middle">1 m</text>')
