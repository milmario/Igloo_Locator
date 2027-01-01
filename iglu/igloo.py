"""Igloo builder: how big an igloo a group needs, and every snow block to build it.

Building method after iglubauer.ch (Bauanleitung Iglu):

1. Sleeping space: each person has a sleeping mat (IGLOO_MATS). The mats lie side by side,
   the longest in the middle (or in a star, feet to the middle, for large groups). The floor
   circle must hold every mat, plus the sleeping bag beyond it, at sleeping height
   (IGLOO_SLEEPING_HEIGHT_M), where the wall already leans in, plus a small gap to the wall
   (at most IGLOO_MAX_GAP_TO_WALL_M, or the igloo is too big).
2. Shape: a catenary (the Inuit shape; the blocks only press on each other, so it is the
   strongest) or a dome (half an ellipse; a hemisphere when height = radius).
3. Blocks: the first course is cut into ramps, one per spiral (iglubauer.ch: two, each rising
   over half the circle). Every block then sits on the spiral below and rises with it, one
   block height per turn of its spiral, until the top opening is IGLOO_KEY_BLOCK_OPENING_M
   wide; blocks reaching above it are cut flat, and one key block closes it.
   Each block is computed with its own shape, so it can be drawn and counted.
4. Snow: the blocks' volume (plus breakage), the quarry, and the snow depth needed.

Angles run counter-clockwise seen from above (easier for right-handers, says iglubauer.ch).
All lengths in metres. A planning estimate, not a construction guarantee.
"""
import math
from dataclasses import dataclass, field

import numpy as np

from iglu.config import (
    IGLOO_BLOCK_WASTE,
    IGLOO_KEY_BLOCK_OPENING_M,
    IGLOO_MAX_EASY_DIAMETER_M,
    IGLOO_MATS,
    IGLOO_MAT_FOOT_SHARE,
    IGLOO_MAX_GAP_TO_WALL_M,
    IGLOO_MIN_BLOCK_HEIGHT_M,
    IGLOO_RECOMMENDED_SNOW_DEPTH_M,
    IGLOO_SLEEPING_HEIGHT_M,
    IGLOO_SNOW_DEPTH_MARGIN_M,
    IGLOO_STANDING_HEIGHT_M,
)

LAYOUTS = {
    "auto": "Best fit",
    "side_by_side": "Side by side",
    "star": "Star (feet to the middle)",
}
SHAPES = {
    "catenary": "Catenary (Inuit, strongest)",
    "dome": "Dome (hemisphere-like)",
}
SPIRALS = {2: "Two spirals (iglubauer.ch)", 1: "One spiral"}


@dataclass(frozen=True)
class IglooInput:
    sleepers: tuple           # (name, key of IGLOO_MATS) per person
    layout: str               # key of LAYOUTS
    mat_gap: float            # m between neighbouring mats
    extra_length: float       # m of sleeping bag beyond the mat (head and feet together)
    extra_space: float        # m between the sleepers and the wall
    shape: str                # key of SHAPES
    height_ratio: float       # inside height / inside radius
    spirals: int              # key of SPIRALS
    block_length: float       # m, along the wall
    block_height: float       # m, up the wall
    block_thickness: float    # m, the wall thickness
    snow_density: float       # kg/m³ of the block snow
    minutes_per_block: float  # for a team of two: one cuts, one lays


@dataclass
class Block:
    number: int          # build order, from 1
    spiral: int          # from 1
    round: int           # turn of its spiral, from 1 (1 = the cut ramp)
    angle_from: float    # degrees, counter-clockwise from above, 0–360
    angle_to: float
    base_height: float   # inside height of the block's bed, in its middle
    top_height: float
    ring_diameter: float  # wall centre line, middle of the block
    lean_deg: float      # inward lean from vertical, middle of the block
    note: str            # "ramp" (first round, cut), "top cut" (cut flat at the opening) or ""
    # Mesh in metres, y up: flat [x, y, z, ...] and triangle indices.
    vertices: list = field(default_factory=list)
    faces: list = field(default_factory=list)


@dataclass
class IglooPlan:
    layout: str
    fit_radius: float    # inside radius of the wall at sleeping height, where the mats must fit
    clearance: float     # smallest gap from a sleeping space to the wall at sleeping height
    outer_radius: float  # outside radius of the wall at the floor
    star_feet_radius: float  # star layout: radius of the circle the feet share (0 otherwise)
    sleepers: list       # placed mats: name, mat, x, z, rot (radians about y), length, width, tapered
    inner_radius: float
    inner_height: float
    thickness: float
    blocks: list         # Block, in build order (key block not included)
    rounds: int          # turns of each spiral
    key_opening: float   # inside diameter closed by the key block
    key_height: float    # inside height of that opening
    key_mesh: tuple      # (vertices, faces) of the key block
    block_count: int     # all blocks, key block included
    wall_volume: float   # m³ of snow in the finished wall
    cut_volume: float    # m³ of snow to cut (full blocks, plus breakage)
    wall_mass: float     # kg
    block_mass: float    # kg of one full block
    quarry_area: float   # m² of quarry, cut one block deep
    floor_area: float    # m² inside
    snow_depth_needed: float      # to cut one block
    snow_depth_recommended: float  # compact snow, after iglubauer.ch
    build_hours: float
    standing_diameter: float  # floor diameter with at least IGLOO_STANDING_HEIGHT_M headroom
    profile: tuple       # (x, z) of the inside surface, base to top
    warnings: list


# ---------------------------------------------------------------- step 1: sleeping space

def mat_size(mat):
    length, width, shape = IGLOO_MATS[mat]
    return length, width, shape == "tapered"


def to_floor(placement, local_x, local_y):
    """Floor point (x, z) of a point given in the mat's own frame (x across, y towards the head).

    Matches the 3D view: the head points to −z, then the mat turns by `rot` about the vertical.
    """
    rot = placement["rot"]
    return (
        placement["x"] + local_x * math.cos(rot) - local_y * math.sin(rot),
        placement["z"] - local_x * math.sin(rot) - local_y * math.cos(rot),
    )


def sleeping_space(placement):
    """Corners (x, z) of the space one person needs: the mat's width, and its length plus the
    sleeping bag beyond it (half at each end)."""
    half_width, half_length = placement["width"] / 2, (placement["length"] + placement["bag"]) / 2
    return [to_floor(placement, sx * half_width, sy * half_length) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def reach(placements):
    """Distance from the middle to the farthest corner of anyone's sleeping space."""
    return max(math.hypot(x, z) for placement in placements for x, z in sleeping_space(placement))


def side_by_side(sleepers, gap, extra_length):
    """Mats side by side along z, longest in the middle. Returns (radius needed, placements)."""
    ordered = sorted(sleepers, key=lambda sleeper: -mat_size(sleeper[1])[0])
    row = []
    for index, sleeper in enumerate(ordered):  # longest first, then alternately right and left
        row.insert(0, sleeper) if index % 2 else row.append(sleeper)
    total = sum(mat_size(mat)[1] for _, mat in row) + gap * (len(row) - 1)
    placements, left = [], -total / 2
    for name, mat in row:
        length, width, tapered = mat_size(mat)
        placements.append({"name": name, "mat": mat, "x": left + width / 2, "z": 0.0, "rot": 0.0,
                           "length": length, "width": width, "tapered": tapered, "bag": extra_length})
        left += width + gap
    return reach(placements), placements


def star(sleepers, gap, extra_length):
    """Heads at the wall, feet to the middle. The feet share a small circle, so it takes the
    width at the feet (narrower for tapered mats). Returns (radius needed, placements)."""
    feet = [mat_size(mat)[1] * (IGLOO_MAT_FOOT_SHARE if mat_size(mat)[2] else 1) + gap for _, mat in sleepers]
    inner = max(0.1, sum(feet) / (2 * math.pi))
    placements, angle = [], 0.0
    for (name, mat), foot in zip(sleepers, feet):
        length, width, tapered = mat_size(mat)
        angle += math.pi * foot / sum(feet)  # to the middle of this mat's share of the circle
        middle = inner + (length + extra_length) / 2
        placements.append({"name": name, "mat": mat, "x": middle * math.cos(angle), "z": -middle * math.sin(angle),
                           # Length along the radius, head outwards.
                           "rot": angle - math.pi / 2, "length": length, "width": width, "tapered": tapered,
                           "bag": extra_length})
        angle += math.pi * foot / sum(feet)
    return reach(placements), placements


def sleeping_radius(sleepers, layout, gap, extra_length):
    """Radius of the smallest circle holding everyone's mat, the layout used, and the placements."""
    options = {"side_by_side": side_by_side(sleepers, gap, extra_length), "star": star(sleepers, gap, extra_length)}
    if layout == "auto":
        layout = min(options, key=lambda name: options[name][0])
    needed, placements = options[layout]
    return needed, layout, placements


# ---------------------------------------------------------------- step 2: shape

def catenary_a(radius, height):
    """Parameter a of the catenary z = h − a(cosh(x/a) − 1) through (±radius, 0) and (0, height)."""
    low, high = radius / 40, radius * 1e4  # a(cosh(r/a) − 1) falls as a grows
    for _ in range(200):
        a = math.sqrt(low * high)
        if a * (math.cosh(radius / a) - 1) > height:
            low = a
        else:
            high = a
    return math.sqrt(low * high)


def radius_at_height(shape, radius, height, z):
    """Inside radius of the wall at height z above the floor."""
    if z >= height:
        return 0.0
    if shape == "dome":
        return radius * math.sqrt(1 - (z / height) ** 2)
    a = catenary_a(radius, height)
    return a * math.acosh(1 + (height - z) / a)


def inner_profile(shape, radius, height, points=1500):
    """(x, z) arrays of the inside surface from the base (radius, 0) to the top (0, height)."""
    if shape == "dome":
        angle = np.linspace(0, np.pi / 2, points)
        return radius * np.cos(angle), height * np.sin(angle)
    a = catenary_a(radius, height)
    # Even steps in both x and z, so the steep foot and the flat top are both smooth.
    xs = np.linspace(radius, 0, points)
    zs = np.linspace(0, height, points)
    x = np.concatenate([xs, a * np.arccosh(1 + (height - zs) / a)])
    z = np.concatenate([height - a * (np.cosh(xs / a) - 1), zs])
    order = np.argsort(z, kind="stable")
    x, z = np.clip(x[order], 0, radius), np.clip(z[order], 0, height)
    keep = np.concatenate([[True], np.hypot(np.diff(x), np.diff(z)) > 1e-6])
    return x[keep], z[keep]


def fit_inner_radius(shape, height_ratio, needed):
    """Smallest inside radius whose wall still clears `needed` at sleeping height."""
    low, high = needed, needed * 4
    for _ in range(60):
        radius = (low + high) / 2
        if radius_at_height(shape, radius, radius * height_ratio, IGLOO_SLEEPING_HEIGHT_M) >= needed:
            high = radius
        else:
            low = radius
    return high


# ---------------------------------------------------------------- step 3: the blocks

class Wall:
    """The wall's cross-section, looked up by s, the distance up the wall's centre line."""

    def __init__(self, shape, radius, height, thickness):
        x, z = inner_profile(shape, radius, height)
        dx, dz = np.gradient(x), np.gradient(z)
        length = np.hypot(dx, dz)
        nx, nz = dz / length, -dx / length  # outward normal
        self.x, self.z, self.dx, self.dz = x, z, dx, dz
        self.ox, self.oz = x + nx * thickness, z + nz * thickness
        self.cx, cz = x + nx * thickness / 2, z + nz * thickness / 2
        self.s = np.concatenate([[0], np.cumsum(np.hypot(np.diff(self.cx), np.diff(cz)))])
        self.top = float(self.s[-1])
        self.thickness = thickness

    def at(self, values, s):
        return np.interp(s, self.s, values)

    def s_where_opening(self, diameter):
        """s where the inside opening is `diameter` wide (x falls as s grows)."""
        return float(np.interp(diameter / 2, self.x[::-1], self.s[::-1]))

    def point(self, s, angle, outer):
        """3D point (x, y up, z) on the inside or outside of the wall."""
        radius = self.at(self.ox if outer else self.x, s)
        height = self.at(self.oz if outer else self.z, s)
        # Counter-clockwise from above, with y up and the camera looking down −y.
        return radius * math.cos(angle), height, -radius * math.sin(angle)

    def lean(self, s):
        """Inward lean of the wall from vertical, degrees."""
        return 90 - math.degrees(math.atan2(self.at(self.dz, s), -self.at(self.dx, s)))


def piece_mesh(wall, angle_from, angle_to, bed, top, angle_steps=6, height_steps=3):
    """Mesh of one curved block: between two angles, from bed(angle) to top(angle) up the wall.

    `bed` and `top` give s for an angle. Returns flat vertices [x, y, z, ...] and triangles.
    """
    angles = np.linspace(angle_from, angle_to, angle_steps + 1)
    grid = {}  # (i, k, side) → vertex index
    vertices = []
    for i, angle in enumerate(angles):
        for k, s in enumerate(np.linspace(bed(angle), top(angle), height_steps + 1)):
            for side in (0, 1):
                grid[i, k, side] = len(vertices) // 3
                vertices.extend(round(value, 4) for value in wall.point(s, angle, outer=side == 1))

    faces = []

    def quad(a, b, c, d):
        faces.extend([grid[a], grid[b], grid[c], grid[a], grid[c], grid[d]])

    last_i, last_k = angle_steps, height_steps
    for i in range(last_i):
        for k in range(last_k):
            quad((i, k, 0), (i, k + 1, 0), (i + 1, k + 1, 0), (i + 1, k, 0))  # inside
            quad((i, k, 1), (i + 1, k, 1), (i + 1, k + 1, 1), (i, k + 1, 1))  # outside
        quad((i, 0, 0), (i + 1, 0, 0), (i + 1, 0, 1), (i, 0, 1))  # bed
        quad((i, last_k, 0), (i, last_k, 1), (i + 1, last_k, 1), (i + 1, last_k, 0))  # top
    for k in range(last_k):
        quad((0, k, 0), (0, k, 1), (0, k + 1, 1), (0, k + 1, 0))  # start face
        quad((last_i, k, 0), (last_i, k + 1, 0), (last_i, k + 1, 1), (last_i, k, 1))  # end face
    return vertices, faces


def lay_blocks(wall, spirals, block_length, block_height, key_s):
    """Every block of every spiral, in build order.

    Spiral j starts at angle 2πj/spirals. Along it (phi from 0), the block bed lies at
    s = block_height · (spirals · phi / 2π − 1): below the ground for the first stretch,
    which is the ramp cut into the first course. Each spiral rises one block height while
    going round 2π/spirals, so it rests on the spiral laid there before.
    """
    turn = 2 * math.pi / spirals
    found = []
    for spiral in range(spirals):
        start_angle = spiral * turn

        def bed_s(phi):
            return min(max(block_height * (phi / turn - 1), 0.0), key_s)

        def top_s(phi):
            return min(max(block_height * (phi / turn), 0.0), key_s)

        phi = 0.0
        while bed_s(phi) < key_s - 1e-6:
            middle_s = (bed_s(phi) + top_s(phi)) / 2
            ring = max(float(wall.at(wall.cx, middle_s)), 0.05)
            end = phi + block_length / ring
            # Height of the block at its middle; ramp and top wedges can be very low.
            mid = (phi + end) / 2
            if max(top_s(phi) - bed_s(phi), top_s(end) - bed_s(end), top_s(mid) - bed_s(mid)) >= IGLOO_MIN_BLOCK_HEIGHT_M:
                note = "ramp" if phi < turn else ("top cut" if top_s(end) >= key_s - 1e-6 else "")
                vertices, faces = piece_mesh(
                    wall, start_angle + phi, start_angle + end,
                    lambda a, s0=start_angle: bed_s(a - s0), lambda a, s0=start_angle: top_s(a - s0),
                )
                found.append((bed_s(phi), spiral, phi, end, mid, note, vertices, faces, start_angle))
            phi = end

    # Build order: always the lowest open place next, which goes round and round.
    found.sort(key=lambda item: (round(item[0], 4), item[2] + item[8]))
    blocks = []
    for number, (_, spiral, phi, end, mid, note, vertices, faces, start_angle) in enumerate(found, start=1):
        bed_mid = min(max(block_height * (mid / turn - 1), 0), key_s)
        top_mid = min(max(block_height * mid / turn, 0), key_s)
        middle_s = (bed_mid + top_mid) / 2
        blocks.append(Block(
            number=number,
            spiral=spiral + 1,
            round=int(mid // turn) + 1,
            angle_from=math.degrees(start_angle + phi) % 360,
            angle_to=math.degrees(start_angle + end) % 360,
            base_height=float(wall.at(wall.z, bed_mid)),
            top_height=float(wall.at(wall.z, top_mid)),
            ring_diameter=float(2 * wall.at(wall.cx, middle_s)),
            lean_deg=float(wall.lean(middle_s)),
            note=note,
            vertices=vertices,
            faces=faces,
        ))
    rounds = max((block.round for block in blocks), default=0)
    return blocks, rounds


# ---------------------------------------------------------------- all steps

def plan_igloo(spec: IglooInput) -> IglooPlan:
    sleep_radius, layout, placements = sleeping_radius(spec.sleepers, spec.layout, spec.mat_gap, spec.extra_length)
    radius = fit_inner_radius(spec.shape, spec.height_ratio, sleep_radius + spec.extra_space)
    height = radius * spec.height_ratio
    t = spec.block_thickness
    wall = Wall(spec.shape, radius, height, t)

    key_s = wall.s_where_opening(IGLOO_KEY_BLOCK_OPENING_M)
    blocks, rounds = lay_blocks(wall, spec.spirals, spec.block_length, spec.block_height, key_s)
    key_mesh = piece_mesh(wall, 0, 2 * math.pi, lambda a: key_s, lambda a: wall.top, angle_steps=36, height_steps=4)

    block_count = len(blocks) + 1
    block_volume = spec.block_length * spec.block_height * t
    # Volume of the wall turned around the axis (Pappus): ring length × thickness × arc step.
    wall_volume = float(np.sum(2 * np.pi * (wall.cx[:-1] + wall.cx[1:]) / 2 * np.diff(wall.s) * t))
    cut_volume = block_count * block_volume * IGLOO_BLOCK_WASTE
    standing = 2 * radius_at_height(spec.shape, radius, height, IGLOO_STANDING_HEIGHT_M)

    warnings = []
    if 2 * radius > IGLOO_MAX_EASY_DIAMETER_M:
        warnings.append(
            f"{2 * radius:.1f} m inside is more than {IGLOO_MAX_EASY_DIAMETER_M:.1f} m: hard to close with "
            "blocks alone. Consider two igloos, or fewer people per igloo."
        )
    if spec.extra_space > IGLOO_MAX_GAP_TO_WALL_M:
        warnings.append(
            f"More than {IGLOO_MAX_GAP_TO_WALL_M * 100:.0f} cm between the sleepers and the wall makes the igloo "
            "too big (iglubauer.ch): it takes longer and gets harder to close."
        )
    if spec.shape == "dome" and spec.height_ratio < 0.9:
        warnings.append("A flat dome pushes outwards at the base; it can sag or collapse. Build it higher.")
    if t < 0.15:
        warnings.append("Walls under 15 cm get weak and let the cold through.")
    if spec.block_height > spec.block_length:
        warnings.append("Blocks are usually longer than they are high; tall blocks tip over while you lay them.")
    if IGLOO_KEY_BLOCK_OPENING_M > spec.block_length + 0.05:
        warnings.append("The top opening is wider than a block: cut one extra-large key block.")

    fit_radius = radius_at_height(spec.shape, radius, height, IGLOO_SLEEPING_HEIGHT_M)
    return IglooPlan(
        layout=layout,
        fit_radius=fit_radius,
        clearance=fit_radius - reach(placements),
        outer_radius=float(wall.ox[0]),
        star_feet_radius=(
            min(math.hypot(p["x"], p["z"]) - (p["length"] + p["bag"]) / 2 for p in placements) if layout == "star" else 0.0
        ),
        sleepers=placements,
        inner_radius=radius,
        inner_height=height,
        thickness=t,
        blocks=blocks,
        rounds=rounds,
        key_opening=IGLOO_KEY_BLOCK_OPENING_M,
        key_height=float(wall.at(wall.z, key_s)),
        key_mesh=key_mesh,
        block_count=block_count,
        wall_volume=wall_volume,
        cut_volume=cut_volume,
        wall_mass=wall_volume * spec.snow_density,
        block_mass=block_volume * spec.snow_density,
        quarry_area=cut_volume / spec.block_height,
        floor_area=math.pi * radius ** 2,
        snow_depth_needed=spec.block_height + IGLOO_SNOW_DEPTH_MARGIN_M,
        snow_depth_recommended=IGLOO_RECOMMENDED_SNOW_DEPTH_M,
        build_hours=block_count * spec.minutes_per_block / 60,
        standing_diameter=standing,
        profile=(wall.x, wall.z),
        warnings=warnings,
    )
