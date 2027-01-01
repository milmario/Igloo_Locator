"""The "Igloo builder" tab: size an igloo for a group and see every snow block in 3D.

Settings on the left; on the right a 3D model (three.js) with a build slider, cuts from the
front and the top, and details for each block under the mouse. The geometry is in
iglu/igloo.py; the building method follows iglubauer.ch.
"""
import json

import numpy as np
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from iglu.config import (
    IGLOO_ENTRANCE_BELOW_SLEEPING_M,
    IGLOO_ENTRANCE_HEIGHT_M,
    IGLOO_ENTRANCE_LENGTH_M,
    IGLOO_ENTRANCE_WIDTH_M,
    IGLOO_MAT_FOOT_SHARE,
    IGLOO_MAT_THICKNESS_M,
    IGLOO_MATS,
    IGLOO_MAX_GAP_TO_WALL_M,
    IGLOO_SITTING_HEIGHT_M,
    IGLOO_STANDING_HEIGHT_M,
)
from iglu.igloo import LAYOUTS, SHAPES, SPIRALS, IglooInput, plan_igloo
from iglu.ui.floor_plan import floor_plan_svg

GUIDE_URL = "https://iglubauer.ch/iglubau/bauanleitung-iglu/"
THREE_VERSION = "0.169.0"
VIEWER_HEIGHT = 640

NOTE_TEXT = {
    "ramp": "first round: cut into a ramp",
    "top cut": "cut flat at the top opening",
    "": "",
}


# A fragment: moving a slider here reruns only this tab, not the map.
@st.fragment
def render(minimum_snow_cm):
    """The whole tab. `minimum_snow_cm` is the map's snow filter, compared with what blocks need."""
    st.subheader("Igloo builder")
    st.caption(
        "How big an igloo your group needs, and every snow block it takes. Building method after "
        f"[iglubauer.ch]({GUIDE_URL}). A planning estimate, not a guarantee."
    )
    inputs_column, model_column = st.columns([1.25, 2.6], gap="large")
    with inputs_column:
        spec = render_inputs()
    plan = plan_igloo(spec)

    with model_column:
        render_summary(plan)
        for warning in plan.warnings:
            st.warning(warning)
        components.html(viewer_html(plan, spec), height=VIEWER_HEIGHT)
        st.caption(
            "Drag to turn, scroll to zoom, right-drag to move. Point at a block for its details; "
            "click it to keep them. The 3D view needs an internet connection (three.js from jsDelivr)."
        )
        st.markdown("**Floor plan**")
        drawing = floor_plan_svg(plan, spec)
        st.image(drawing)
        st.download_button("Download the floor plan (SVG)", drawing, file_name="igloo-floor-plan.svg",
                           mime="image/svg+xml", key="igloo_plan_download")

    render_snow(plan, spec, minimum_snow_cm)
    render_block_table(plan)
    render_tips()


# ---------------------------------------------------------------- inputs

def render_inputs():
    with st.container(border=True):
        st.markdown("**Who sleeps here**")
        sleepers = render_sleepers()
        layout = st.radio(
            "Sleeping layout", list(LAYOUTS), format_func=LAYOUTS.get, key="igloo_layout",
            help="iglubauer.ch: everyone lies side by side, and the igloo is just big enough for that. "
            "For large groups a star (heads at the wall, feet to the middle) can need less room. "
            "Best fit takes whichever needs the smaller igloo.",
        )
        gap = st.slider("Space between mats (cm)", 0, 30, 5, 5, key="igloo_mat_gap")
        extra_length = st.slider(
            "Sleeping bag beyond the mat (cm)", 0, 40, 10, 5, key="igloo_extra_length",
            help="Head and feet together: the sleeping bag or a pillow usually reaches past the mat.",
        )
        extra = st.slider(
            "Gap to the wall (cm)", 0, 60, 10, 5, key="igloo_extra",
            help=f"Between the wall and the head or feet of the sleepers. iglubauer.ch: more than "
            f"{IGLOO_MAX_GAP_TO_WALL_M * 100:.0f} cm and the igloo is too big.",
        )

    with st.container(border=True):
        st.markdown("**Shape and spirals**")
        shape = st.radio(
            "Dome shape", list(SHAPES), format_func=SHAPES.get, key="igloo_shape",
            help="A catenary (the shape of a hanging chain, upside down) carries its own weight in "
            "pure compression, so it is the strongest. A dome is rounder but pushes outwards near the base.",
        )
        height_ratio = st.slider(
            "Height, as a share of the radius", 0.8, 1.5, 1.0, 0.05, key="igloo_ratio",
            help="1.0 makes the inside as high as it is wide from the middle to the wall. "
            "Higher gives more headroom but takes more blocks.",
        )
        spirals = st.radio(
            "Spirals", list(SPIRALS), format_func=SPIRALS.get, key="igloo_spirals", horizontal=True,
            help="iglubauer.ch cuts two ramps into the first course, each rising over half the circle, "
            "so two spirals of blocks wind up the wall side by side. With one spiral the ramp runs once round.",
        )

    with st.container(border=True):
        st.markdown("**Blocks and snow**")
        block_length = st.slider("Block length (cm)", 40, 100, 60, 5, key="igloo_block_length")
        block_height = st.slider("Block height (cm)", 20, 60, 45, 5, key="igloo_block_height",
                                 help="Up the wall. iglubauer.ch: about 60 × 45 × 15 cm, set by the snow saw.")
        block_thickness = st.slider("Block thickness = wall (cm)", 10, 40, 15, 5, key="igloo_block_thickness",
                                    help="Thicker blocks make the start easier (iglubauer.ch).")
        density = st.slider(
            "Snow density (kg/m³)", 200, 500, 300, 10, key="igloo_density",
            help="Good block snow is firm and wind-packed: about 250–400 kg/m³. Fresh powder does not hold.",
        )
        minutes = st.slider("Minutes per block (team of two)", 2, 15, 5, key="igloo_minutes",
                            help="One cuts, one lays. Beginners: closer to 8–10.")

    return IglooInput(
        sleepers=sleepers,
        layout=layout,
        mat_gap=gap / 100,
        extra_length=extra_length / 100,
        extra_space=extra / 100,
        shape=shape,
        height_ratio=height_ratio,
        spirals=spirals,
        block_length=block_length / 100,
        block_height=block_height / 100,
        block_thickness=block_thickness / 100,
        snow_density=density,
        minutes_per_block=minutes,
    )


def mat_label(mat):
    length, width, _ = IGLOO_MATS[mat]
    return f"{mat} · {length * 100:.0f}×{width * 100:.0f}"


MAT_BY_LABEL = {mat_label(mat): mat for mat in IGLOO_MATS}
DEFAULT_SLEEPERS = pd.DataFrame({"Name": ["Person 1", "Person 2"], "Mat": [mat_label("Regular")] * 2})


def render_sleepers():
    """Table of people and their mats; add or remove rows. Returns ((name, mat), ...)."""
    table = st.data_editor(
        DEFAULT_SLEEPERS,
        key="igloo_sleepers",
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "Name": st.column_config.TextColumn("Name", max_chars=20, default="", width="small"),
            "Mat": st.column_config.SelectboxColumn(
                "Mat (cm)", options=list(MAT_BY_LABEL), required=True, default=mat_label("Regular"),
                help="Length × width at the shoulders. Small, Regular and Large taper to the feet; "
                "the others are rectangular.",
            ),
        },
    )
    sleepers = []
    for index, row in enumerate(table.itertuples(index=False), start=1):
        name = str(row.Name).strip() if isinstance(row.Name, str) and row.Name.strip() else f"Person {index}"
        sleepers.append((name, MAT_BY_LABEL.get(row.Mat, "Regular")))
    if not sleepers:
        st.info("Add at least one person; showing one with a regular mat.")
        sleepers = [("Person 1", "Regular")]
    return tuple(sleepers)


# ---------------------------------------------------------------- results

def render_summary(plan):
    columns = st.columns(5)
    columns[0].metric("Inside diameter", f"{2 * plan.inner_radius:.2f} m",
                      help=f"Radius {plan.inner_radius:.2f} m (the string or ski pole from the middle). "
                      f"Layout: {LAYOUTS[plan.layout].lower()}.")
    columns[1].metric("Inside height", f"{plan.inner_height:.2f} m")
    columns[2].metric("Blocks", f"{plan.block_count}",
                      help=f"{len(plan.blocks)} wall blocks in {plan.rounds} rounds, plus the key block.")
    columns[3].metric("Snow in the wall", f"{plan.wall_mass / 1000:.1f} t",
                      help=f"{plan.wall_volume:.1f} m³. One full block weighs about {plan.block_mass:.0f} kg.")
    columns[4].metric("Build time", hours_text(plan.build_hours), help="For a team of two, without breaks.")


def render_snow(plan, spec, minimum_snow_cm):
    st.markdown("#### Snow to cut")
    columns = st.columns(3)
    columns[0].metric("Snow to cut", f"{plan.cut_volume:.1f} m³", help="Full blocks plus some breakage.")
    columns[1].metric("Quarry area", f"{plan.quarry_area:.0f} m²",
                      help=f"Cut one block ({spec.block_height * 100:.0f} cm) deep.")
    columns[2].metric(
        "Compact snow", f"≈ {plan.snow_depth_recommended * 100:.0f} cm",
        help=f"iglubauer.ch looks for about {plan.snow_depth_recommended:.0f} m of compact snow; with less, "
        f"stamp it down first. A block alone needs at least {plan.snow_depth_needed * 100:.0f} cm.",
    )
    share = plan.quarry_area / plan.floor_area
    st.caption(
        f"The floor inside is {plan.floor_area:.1f} m². Cutting blocks from inside the circle first lowers the floor "
        f"and gives more headroom; it yields about {min(share, 1) * 100:.0f} % of the blocks one block deep"
        + (", so cut the rest in a quarry beside the igloo." if share > 1 else ".")
        + " Check depth and firmness with an avalanche probe."
    )
    if minimum_snow_cm / 100 >= plan.snow_depth_recommended:
        st.success(
            f"The map's snow filter (≥ {minimum_snow_cm} cm) gives at least the recommended "
            f"{plan.snow_depth_recommended * 100:.0f} cm. Snow quality is not in the map: you need firm, "
            "compact snow, not powder."
        )
    elif minimum_snow_cm / 100 >= plan.snow_depth_needed:
        st.info(
            f"The map's snow filter (≥ {minimum_snow_cm} cm) is enough to cut "
            f"{spec.block_height * 100:.0f} cm blocks, but under the {plan.snow_depth_recommended * 100:.0f} cm "
            "iglubauer.ch recommends: stamp the snow down before cutting."
        )
    else:
        st.warning(
            f"The map's snow filter (≥ {minimum_snow_cm} cm) is less than the "
            f"{plan.snow_depth_needed * 100:.0f} cm needed to cut these blocks. Raise the minimum snow depth "
            "in the sidebar, or use lower blocks."
        )


def render_block_table(plan):
    with st.expander(f"All {plan.block_count} blocks, in build order"):
        rows = [{
            "Block": str(block.number),
            "Spiral": block.spiral,
            "Round": block.round,
            "Angle (°)": f"{block.angle_from:.0f}–{block.angle_to:.0f}",
            "Bed (m)": round(block.base_height, 2),
            "Top (m)": round(block.top_height, 2),
            "Ring Ø (m)": round(block.ring_diameter, 2),
            "Lean inwards (°)": round(block.lean_deg),
            "Note": NOTE_TEXT[block.note],
        } for block in plan.blocks]
        rows.append({
            "Block": "Key", "Spiral": None, "Round": None, "Angle (°)": "", "Bed (m)": round(plan.key_height, 2),
            "Top (m)": round(plan.inner_height, 2), "Ring Ø (m)": round(plan.key_opening, 2),
            "Lean inwards (°)": None, "Note": "closes the top opening",
        })
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption(
            "Heights are inside heights in the middle of the block. Angles run counter-clockwise seen from "
            "above, from where the first spiral starts."
        )


def render_tips():
    with st.expander("Building steps (after iglubauer.ch)"):
        st.markdown(
            "1. **Site and quarry:** flat, little wind. Check the snow with an avalanche probe (about 1 m of "
            "compact snow; with less, stamp it). Start the quarry as a pit.\n"
            "2. **Blocks:** saw them as even as possible, about 60 × 45 × 15 cm. Test one: hold it at arm's "
            "length, toss it up a little and catch it. If it holds, the snow is good. Don't carry blocks by the corners.\n"
            "3. **Floor circle:** lie down side by side to mark it, then stamp the foundation hard so the blocks "
            "don't sink. Mark the radius with a string or ski pole from the middle.\n"
            "4. **Spirals:** lay the first round, then kneel in the middle and cut it into ramps (two ramps, each "
            "over half the circle). Right-handers: let the spiral rise counter-clockwise.\n"
            "5. **Block on block:** each block rests on its two lower corners and leans with its upper corner "
            "against the block before. Saw the contact faces to fit: the more you saw off, the more it leans in. "
            "Check the radius with every block, or it turns into a cooling tower.\n"
            "6. **Walls up:** before the opening is too small to pass blocks in, put enough blocks inside for the "
            "builder to finish alone, plus a shovel.\n"
            "7. **Close the top:** lift the last blocks through the hole on edge, turn them flat and trim them to fit.\n"
            "8. **Entrance:** its top must be below the sleeping surface, so warm air stays in. Dig down from "
            "inside at the edge of the sleeping area, and in from outside about "
            f"{IGLOO_ENTRANCE_BELOW_SLEEPING_M * 100:.0f} cm below the sleeping surface. No blocks are needed for it.\n"
            "9. **Gaps and drips:** fill holes with wedges and packed snow; smooth corners inside so meltwater "
            "runs down the wall instead of dripping.\n\n"
            "Keep a vent hole open near the top, and check the site for avalanche terrain above it "
            f"(the map's *Check a spot*). Full guide: [iglubauer.ch]({GUIDE_URL})."
        )


def hours_text(hours):
    whole = int(hours)
    minutes = round((hours - whole) * 60)
    if minutes == 60:
        whole, minutes = whole + 1, 0
    return f"{whole}:{minutes:02d} h" if whole else f"{minutes} min"


# ---------------------------------------------------------------- 3D viewer

def block_label(block, total):
    note = NOTE_TEXT[block.note]
    return (
        f"<b>Block {block.number} of {total}</b> · spiral {block.spiral}, round {block.round}<br>"
        f"{block.base_height:.2f}–{block.top_height:.2f} m above the floor · ring Ø {block.ring_diameter:.2f} m<br>"
        f"leans {block.lean_deg:.0f}° inwards" + (f" · {note}" if note else "")
    )


def viewer_data(plan, spec):
    total = plan.block_count
    sleepers = [{
        "x": mat["x"], "z": mat["z"], "rot": mat["rot"], "l": mat["length"], "w": mat["width"],
        "foot": IGLOO_MAT_FOOT_SHARE if mat["tapered"] else 1.0, "name": mat["name"],
        "info": f"<b>{mat['name']}</b><br>{mat_label(mat['mat'])}",
    } for mat in plan.sleepers]
    # Headroom rings: how wide the inside is at sitting and standing height.
    profile_x, profile_z = plan.profile
    levels = [
        {"y": level, "r": float(np.interp(level, profile_z, profile_x)), "label": label}
        for level, label in ((IGLOO_SITTING_HEIGHT_M, "sit"), (IGLOO_STANDING_HEIGHT_M, "stand"))
        if level < plan.inner_height
    ]
    return {
        "radius": plan.inner_radius,
        "height": plan.inner_height,
        "thickness": plan.thickness,
        "blocks": [
            {"sp": block.spiral, "v": block.vertices, "f": block.faces, "info": block_label(block, total)}
            for block in plan.blocks
        ],
        "key": {
            "v": plan.key_mesh[0], "f": plan.key_mesh[1],
            "info": (
                f"<b>Key block ({total} of {total})</b><br>closes the last {plan.key_opening * 100:.0f} cm opening, "
                f"{plan.key_height:.2f} m above the floor<br>lift it through the hole on edge, turn it flat, trim to fit"
            ),
        },
        "sleepers": sleepers,
        "matThickness": IGLOO_MAT_THICKNESS_M,
        "entrance": {
            "top": -IGLOO_ENTRANCE_BELOW_SLEEPING_M, "height": IGLOO_ENTRANCE_HEIGHT_M,
            "width": IGLOO_ENTRANCE_WIDTH_M, "length": IGLOO_ENTRANCE_LENGTH_M,
        },
        "levels": levels,
        "total": total,
    }


def viewer_html(plan, spec):
    data = json.dumps(viewer_data(plan, spec), separators=(",", ":"))
    return (
        VIEWER_TEMPLATE.replace("__DATA__", data)
        .replace("__THREE__", THREE_VERSION)
        .replace("__HEIGHT__", str(VIEWER_HEIGHT - 10))
    )


VIEWER_TEMPLATE = r"""
<div id="wrap">
  <div id="view"></div>
  <div id="panel">
    <div class="row"><b>Build</b>
      <button id="prev" title="One block back">◀</button>
      <input id="build" type="range" min="0" step="1">
      <button id="next" title="One block on">▶</button>
      <button id="play" title="Play the build">▶ Play</button>
      <span id="buildText"></span></div>
    <div class="row"><b>Cut</b>
      <label>front <input id="cutFront" type="range" min="0" max="100" value="0"></label>
      <label>top <input id="cutTop" type="range" min="0" max="100" value="0"></label>
      <label><input id="ghost" type="checkbox" checked> blocks still to lay</label>
      <label><input id="people" type="checkbox" checked> mats</label>
      <label><input id="entrance" type="checkbox" checked> entrance</label>
      <label><input id="levels" type="checkbox" checked> headroom</label></div>
    <div class="row"><b>View</b>
      <button data-view="angle">3D</button><button data-view="side">Side</button>
      <button data-view="top">Top</button><button data-view="inside">Inside</button></div>
  </div>
  <div id="info"></div>
  <div id="tip"></div>
  <div id="error"></div>
</div>
<style>
  body { margin: 0; font-family: "Source Sans Pro", sans-serif; color: #E6EDF3; background: #0E1117; }
  #wrap { position: relative; height: __HEIGHT__px; border: 1px solid #30363D; border-radius: 8px; overflow: hidden; }
  #view { position: absolute; inset: 0; }
  #panel { position: absolute; left: 8px; top: 8px; right: 8px; background: rgba(14,17,23,0.82);
           border: 1px solid #30363D; border-radius: 6px; padding: 6px 10px; font-size: 13px; }
  .row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin: 2px 0; }
  .row b { width: 38px; color: #8B98A9; font-weight: 600; }
  #build { flex: 1; min-width: 160px; }
  input[type=range] { accent-color: #3BC9DB; vertical-align: middle; }
  button { background: #1A1F2B; color: #E6EDF3; border: 1px solid #30363D; border-radius: 4px;
           padding: 2px 8px; cursor: pointer; font-size: 12px; }
  button:hover { border-color: #3BC9DB; }
  #info { position: absolute; left: 8px; bottom: 8px; right: 8px; background: rgba(14,17,23,0.82);
          border: 1px solid #30363D; border-radius: 6px; padding: 6px 10px; font-size: 13px; min-height: 18px; }
  #tip { position: absolute; pointer-events: none; display: none; background: #1A1F2B; border: 1px solid #FFD43B;
         border-radius: 4px; padding: 4px 8px; font-size: 12px; max-width: 320px; }
  #error { position: absolute; inset: 40% 10% auto 10%; text-align: center; color: #F59F00; display: none; }
  .legend { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin: 0 3px 0 8px; }
  .label { position: absolute; font-size: 11px; color: #8B98A9; pointer-events: none; }
</style>
<script type="importmap">
{ "imports": {
    "three": "https://cdn.jsdelivr.net/npm/three@__THREE__/build/three.module.js",
    "three/addons/": "https://cdn.jsdelivr.net/npm/three@__THREE__/examples/jsm/" } }
</script>
<script>
  // Shown if the module below never starts (no internet, script blocked).
  setTimeout(() => { if (!window.iglooStarted) {
    const e = document.getElementById("error"); e.style.display = "block";
    e.textContent = "The 3D view could not load three.js from cdn.jsdelivr.net. Check the internet connection.";
  } }, 8000);
</script>
<script type="module">
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
window.iglooStarted = true;

const D = __DATA__;
const R = D.radius, H = D.height, T = D.thickness, TOTAL = D.total;
const COLORS = { built: [0xEAF2F8, 0xA9C7E3], current: 0x3BC9DB, hover: 0xFFD43B, picked: 0xF59F00,
                 edge: 0x4F6B88, ghost: 0x8B98A9 };
const $ = id => document.getElementById(id);

// ---- state kept across reruns of the Streamlit tab (new settings rebuild this page)
const STORE = "iglooViewer";
let saved = {};
try { saved = JSON.parse(sessionStorage.getItem(STORE) || "{}"); } catch (e) {}
function save(extra) {
  try { sessionStorage.setItem(STORE, JSON.stringify(Object.assign(saved, extra))); } catch (e) {}
}

// ---- scene
const view = $("view");
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(window.devicePixelRatio);
renderer.localClippingEnabled = true;
view.appendChild(renderer.domElement);
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x0E1117);
const camera = new THREE.PerspectiveCamera(40, 1, 0.05, 100);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
scene.add(new THREE.HemisphereLight(0xffffff, 0x334455, 1.6));
const sun = new THREE.DirectionalLight(0xffffff, 1.6);
sun.position.set(4, 8, 5);
scene.add(sun);

// Cuts: keep z ≤ front.constant (the camera side is +z) and y ≤ top.constant.
const front = new THREE.Plane(new THREE.Vector3(0, 0, -1), 100);
const top = new THREE.Plane(new THREE.Vector3(0, -1, 0), 100);
const clipping = [front, top];

// Ground with a 1 m grid.
const outer = R + T;
const size = 2 * Math.ceil(outer + 2.5);
scene.add(new THREE.Mesh(
  new THREE.CircleGeometry(outer + 2.5, 64).rotateX(-Math.PI / 2),
  new THREE.MeshStandardMaterial({ color: 0x1A2330, transparent: true, opacity: 0.8, depthWrite: false })));
const grid = new THREE.GridHelper(size, size, 0x2D3A4A, 0x243040);
grid.position.y = 0.002;
scene.add(grid);

function geometry(v, f) {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(v, 3));
  g.setIndex(f);
  g.computeVertexNormals();
  return g;
}

// ---- blocks, then the key block
const pieces = D.blocks.map(b => Object.assign({}, b)).concat([Object.assign({ sp: 0 }, D.key)]);
pieces.forEach((p, i) => {
  p.n = i + 1;
  const g = geometry(p.v, p.f);
  p.material = new THREE.MeshStandardMaterial({ color: COLORS.built[0], flatShading: true, side: THREE.DoubleSide,
    clippingPlanes: clipping, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
  p.mesh = new THREE.Mesh(g, p.material);
  p.mesh.userData.piece = p;
  p.edges = new THREE.LineSegments(new THREE.EdgesGeometry(g, 25),
    new THREE.LineBasicMaterial({ color: COLORS.edge, clippingPlanes: clipping, transparent: true }));
  scene.add(p.mesh, p.edges);
});
function baseColor(p) { return p.sp === 2 ? COLORS.built[1] : COLORS.built[0]; }

// ---- sleepers, entrance, headroom
// Mats: outline in the x (width) / y (length, head at +y) plane, extruded to their thickness,
// then laid flat (head towards −z before turning by s.rot), with the person's name above.
const people = new THREE.Group(), mats = [];
function matShape(w, l, foot) {
  const hw = w / 2, fw = (w * foot) / 2, r = Math.min(0.12, hw), hl = l / 2;
  const shape = new THREE.Shape();
  shape.moveTo(-fw + 0.05, -hl);
  shape.lineTo(fw - 0.05, -hl);
  shape.quadraticCurveTo(fw, -hl, fw, -hl + 0.05);
  shape.lineTo(hw, hl * 0.35);  // widest at the shoulders, a third below the head end
  shape.lineTo(hw, hl - r);
  shape.quadraticCurveTo(hw, hl, hw - r, hl);
  shape.lineTo(-hw + r, hl);
  shape.quadraticCurveTo(-hw, hl, -hw, hl - r);
  shape.lineTo(-hw, hl * 0.35);
  shape.lineTo(-fw, -hl + 0.05);
  shape.quadraticCurveTo(-fw, -hl, -fw + 0.05, -hl);
  return shape;
}
function nameLabel(text) {
  const canvas = document.createElement("canvas");
  canvas.width = 256; canvas.height = 64;
  const c = canvas.getContext("2d");
  c.font = "bold 34px sans-serif"; c.textAlign = "center"; c.textBaseline = "middle";
  c.fillStyle = "rgba(14,17,23,0.75)"; c.fillRect(0, 8, 256, 48);
  c.fillStyle = "#FFD8A8"; c.fillText(text, 128, 33);
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(canvas), depthTest: false }));
  sprite.scale.set(0.56, 0.14, 1);
  return sprite;
}
D.sleepers.forEach(s => {
  const geometry = new THREE.ExtrudeGeometry(matShape(s.w, s.l, s.foot), { depth: D.matThickness, bevelEnabled: false })
    .rotateX(-Math.PI / 2);
  const mat = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color: 0xF59F00, roughness: 0.8 }));
  mat.position.set(s.x, 0, s.z);
  mat.rotation.y = s.rot;
  mat.userData.info = s.info;
  mats.push(mat);
  const label = nameLabel(s.name);
  label.position.set(s.x, D.matThickness + 0.18, s.z);
  people.add(mat, label);
});
scene.add(people);

// Entrance (iglubauer.ch: top below the sleeping surface): a shaft down at the edge of the
// floor, and a tunnel out under the wall. Size for the drawing only.
const E = D.entrance;
const entrance = new THREE.Group();
const purple = () => new THREE.MeshStandardMaterial({ color: 0x7048E8, transparent: true, opacity: 0.5 });
const tunnel = new THREE.Mesh(new THREE.BoxGeometry(E.length + 0.5, E.height, E.width), purple());
tunnel.position.set(R - 0.45 + (E.length + 0.5) / 2, E.top - E.height / 2, 0);
const shaft = new THREE.Mesh(new THREE.BoxGeometry(0.5, -E.top + E.height, E.width), purple());
shaft.position.set(R - 0.2, (E.top - E.height) / 2, 0);
entrance.add(tunnel, shaft);
scene.add(entrance);

const levels = new THREE.Group();
D.levels.forEach(level => {
  const points = [];
  for (let i = 0; i <= 96; i++) {
    const a = (i / 96) * Math.PI * 2;
    points.push(new THREE.Vector3(level.r * Math.cos(a), level.y, level.r * Math.sin(a)));
  }
  const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(points),
    new THREE.LineDashedMaterial({ color: 0x8B98A9, dashSize: 0.08, gapSize: 0.06, clippingPlanes: clipping }));
  line.computeLineDistances();
  levels.add(line);
});
scene.add(levels);

// ---- controls
const build = $("build"), cutFront = $("cutFront"), cutTop = $("cutTop");
build.max = TOTAL;
build.value = saved.done || saved.build === undefined ? TOTAL : Math.min(saved.build, TOTAL);
cutFront.value = saved.cutFront || 0;
cutTop.value = saved.cutTop || 0;
["ghost", "people", "entrance", "levels"].forEach(id => { if (saved[id] !== undefined) $(id).checked = saved[id]; });

let hovered = null, picked = null;

function update() {
  const shown = Number(build.value);
  const ghost = $("ghost").checked;
  pieces.forEach(p => {
    const laid = p.n <= shown;
    p.mesh.visible = laid;
    p.edges.visible = laid || ghost;
    p.edges.material.opacity = laid ? 1 : 0.25;
    p.edges.material.color.setHex(laid ? COLORS.edge : COLORS.ghost);
    let color = baseColor(p);
    if (p.n === shown) color = COLORS.current;
    if (p === picked) color = COLORS.picked;
    if (p === hovered) color = COLORS.hover;
    p.material.color.setHex(color);
  });
  people.visible = $("people").checked;
  entrance.visible = $("entrance").checked;
  levels.visible = $("levels").checked;
  front.constant = (outer + 0.05) - (Number(cutFront.value) / 100) * 2 * (outer + 0.05);
  top.constant = (H + T + 0.05) - (Number(cutTop.value) / 100) * (H + T + 0.05);
  $("buildText").textContent = shown === 0 ? "floor marked" : `${shown} of ${TOTAL} blocks`;
  const focus = picked || (shown > 0 ? pieces[shown - 1] : null);
  $("info").innerHTML = (focus ? focus.info : "Mark the floor circle and stamp the foundation before the first block.")
    + '<br><span style="color:#8B98A9">'
    + '<span class="legend" style="background:#EAF2F8"></span>spiral 1'
    + (D.blocks.some(b => b.sp === 2) ? '<span class="legend" style="background:#A9C7E3"></span>spiral 2' : "")
    + '<span class="legend" style="background:#3BC9DB"></span>last block laid'
    + '<span class="legend" style="background:#FFD43B"></span>under the mouse'
    + '<span class="legend" style="background:#F59F00"></span>sleeping mats, picked block'
    + '<span class="legend" style="background:#7048E8"></span>entrance'
    + (D.levels.length ? ' · dashed rings: room to sit (1.0 m) and stand (1.8 m)' : "") + "</span>";
  save({ build: shown, done: shown === TOTAL, cutFront: cutFront.value, cutTop: cutTop.value,
         ghost, people: $("people").checked, entrance: $("entrance").checked, levels: $("levels").checked });
}
[build, cutFront, cutTop, $("ghost"), $("people"), $("entrance"), $("levels")]
  .forEach(el => el.addEventListener("input", update));
$("prev").onclick = () => { build.value = Math.max(0, Number(build.value) - 1); update(); };
$("next").onclick = () => { build.value = Math.min(TOTAL, Number(build.value) + 1); update(); };
let timer = null;
function stop() { clearInterval(timer); timer = null; $("play").textContent = "▶ Play"; }
$("play").onclick = () => {
  if (timer) return stop();
  if (Number(build.value) >= TOTAL) build.value = 0;
  $("play").textContent = "❚❚ Pause";
  timer = setInterval(() => {
    build.value = Number(build.value) + 1; update();
    if (Number(build.value) >= TOTAL) stop();
  }, 180);
};

const VIEWS = {
  angle: [[R * 2.9, R * 2.5, R * 3.4], [0, H * 0.3, 0]],
  side: [[0, H * 0.55, R * 5], [0, H * 0.4, 0]],
  top: [[0, R * 6, 0.001], [0, 0, 0]],
  inside: [[R * 0.2, 0.9, R * 0.35], [-R, H * 0.55, -R * 0.4]],
};
function setView(name) {
  const [position, target] = VIEWS[name];
  camera.position.set(...position);
  controls.target.set(...target);
  controls.update();
  save({ camera: camera.position.toArray(), target: controls.target.toArray(), radius: R });
}
document.querySelectorAll("[data-view]").forEach(b => b.onclick = () => setView(b.dataset.view));
if (saved.camera && saved.radius && Math.abs(saved.radius - R) < 0.6) {
  camera.position.fromArray(saved.camera);
  controls.target.fromArray(saved.target);
  controls.update();
} else {
  setView("angle");
}
controls.addEventListener("end", () => save({ camera: camera.position.toArray(), target: controls.target.toArray(), radius: R }));

// ---- pointing at blocks
const ray = new THREE.Raycaster(), pointer = new THREE.Vector2(), tip = $("tip");
function blockAt(event) {
  const box = renderer.domElement.getBoundingClientRect();
  pointer.set(((event.clientX - box.left) / box.width) * 2 - 1, -((event.clientY - box.top) / box.height) * 2 + 1);
  ray.setFromCamera(pointer, camera);
  const hits = ray.intersectObjects(pieces.filter(p => p.mesh.visible).map(p => p.mesh));
  // Skip hits in the cut-away part.
  const hit = hits.find(h => front.distanceToPoint(h.point) >= 0 && top.distanceToPoint(h.point) >= 0);
  return hit ? hit.object.userData.piece : null;
}
function matAt(event) {
  if (!people.visible) return null;
  const hit = ray.intersectObjects(mats)[0];  // ray was just set by blockAt
  return hit ? hit.object : null;
}
renderer.domElement.addEventListener("pointermove", event => {
  const p = blockAt(event);
  if (p !== hovered) { hovered = p; update(); }
  const mat = p ? null : matAt(event);
  if (p || mat) {
    const box = view.getBoundingClientRect();
    tip.style.display = "block";
    tip.innerHTML = p ? p.info : mat.userData.info;
    tip.style.left = Math.max(0, Math.min(event.clientX - box.left + 14, box.width - 330)) + "px";
    tip.style.top = (event.clientY - box.top + 14) + "px";
  } else {
    tip.style.display = "none";
  }
});
renderer.domElement.addEventListener("pointerleave", () => { hovered = null; tip.style.display = "none"; update(); });
let downAt = null;
renderer.domElement.addEventListener("pointerdown", event => { downAt = [event.clientX, event.clientY]; });
renderer.domElement.addEventListener("pointerup", event => {
  if (!downAt || Math.hypot(event.clientX - downAt[0], event.clientY - downAt[1]) > 4) return;  // a drag
  picked = blockAt(event);
  update();
});

// ---- run
function resize() {
  const w = view.clientWidth, h = view.clientHeight;
  renderer.setSize(w, h);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
window.addEventListener("resize", resize);
resize();
update();
renderer.setAnimationLoop(() => { controls.update(); renderer.render(scene, camera); });
</script>
"""
