"""Rules and thresholds of the igloo-spot search, in one place.

Every number that decides whether a place is shown lives here, with the reason for it.
Data-source details (endpoints, cache lifetimes) live in the modules under `sources/`.
"""
from pathlib import Path

# ---------------------------------------------------------------- shared settings

# Downloaded data is saved here (gitignored). Delete a file to force a fresh download.
CACHE_DIR = Path(__file__).resolve().parent.parent / "cache"

# Sent with every request. Overpass rejects the default python-requests User-Agent.
# Deliberately generic: no personal details go to outside services.
HTTP_HEADERS = {"User-Agent": "IgluDashboard/0.1 (local Streamlit app)"}

# GeoAdmin "identify" service, used for wildlife rest zones and winter accommodations.
IDENTIFY_URL = "https://api3.geo.admin.ch/rest/services/api/MapServer/identify"

# ---------------------------------------------------------------- top stations

# A cableway line end is matched to the nearest mapped OSM station within this distance.
STATION_MATCH_KM = 1.0

# Two top stations this close are the same place mapped twice in OpenStreetMap ...
DUPLICATE_STATION_M = 50
# ... and so are two with the same name this close (e.g. a gondola and a chairlift
# ending at one summit station).
DUPLICATE_SAME_NAME_M = 500

# Placeholder names that must not be used to merge two stations.
UNNAMED_STATION_NAMES = {"Cableway station", "Unnamed cableway station"}

# ---------------------------------------------------------------- snow

# Lower limits (cm) of the MeteoSwiss snow-height classes. The model only says which
# class a 1 km cell is in, so these are also the only selectable minimum depths.
SNOW_BANDS = [5, 20, 50, 80, 120, 200, 300, 400]

# The SLF snow map used for past dates has the same classes, except that the lowest one
# starts at 1 cm instead of 5 cm. That class counts as the 5 cm class, so on a past date
# "at least 5 cm" means "1 cm or more" on the SLF map.
SLF_LOWEST_CLASS_COUNTS_AS = 5

# ---------------------------------------------------------------- candidate grid

# Spacing of the candidate points around each top station.
CANDIDATE_SPACING_M = 250

# A point is removed if terrain steeper than 30° lies within this distance
# (avalanche and fall risk right at the spot).
STEEP_EXCLUSION_M = 50

# The share of steep terrain within this distance lowers the score.
STEEP_CONTEXT_M = 150

# ---------------------------------------------------------------- score (0 to 100)

# score = 100 * (closeness weight * closeness + snow weight * snow bonus + gentle weight * gentleness)
#   closeness  = 1 at the station, 0 at the edge of the radius (straight line)
#   snow bonus = 0 at the minimum depth, 1 at SNOW_BONUS_FULL_BANDS classes above it
#   gentleness = 1 minus the steep share within STEEP_CONTEXT_M
SCORE_WEIGHT_CLOSENESS = 0.4
SCORE_WEIGHT_SNOW = 0.3
SCORE_WEIGHT_GENTLE = 0.3
SNOW_BONUS_FULL_BANDS = 2

# ---------------------------------------------------------------- accommodation

# A top station "has accommodation" if a place to stay lies within this distance.
TOP_ACCOMMODATION_M = 300

# An OSM place this close to a swisstopo place is the same place listed twice.
ACCOMMODATION_DUPLICATE_M = 100

# ---------------------------------------------------------------- display

# Numbered candidate markers shown for the selected station (the rest are small dots).
TOP_CANDIDATES = 10

# ---------------------------------------------------------------- spot check (click anywhere on the map)

# Terrain profiles are sampled every PROFILE_STEP_M along 8 compass directions, out to
# SLOPE_ABOVE_SEARCH_M from the spot. The slope at the spot uses the points PROFILE_STEP_M * 2
# away on each side (a 40 m baseline, like a small igloo site).
PROFILE_STEP_M = 10
SLOPE_ABOVE_SEARCH_M = 500

# Slope above the spot: terrain ≥ 30° higher up can release an avalanche. A rough screening
# rule (alpha angle): an avalanche from there can reach the spot if the line from the spot up
# to that terrain is at least this steep. Typical runouts stop around 20–30°; 20° is cautious.
# Not a replacement for judging the terrain on site.
SLOPE_ABOVE_ALPHA_DEG = 20

# How many nearby top stations, and how far to look for places to stay, in the spot check.
SPOT_CHECK_STATIONS = 3
SPOT_CHECK_ACCOMMODATION_M = 1000

# Some bulletin problems are bounded by "treeline" instead of metres; the spot check takes it
# as this height (the Swiss treeline is roughly 1800–2200 m).
BULLETIN_TREELINE_M = 2000

# ---------------------------------------------------------------- igloo builder (its own tab)
# Building method after iglubauer.ch (Bauanleitung Iglu): sleepers side by side, two spirals
# cut into the first course, blocks of about 60 × 45 × 15 cm.

# Sleeping mats to choose from: length, width (at the shoulders), and whether it tapers to the
# feet (mummy shape) or is rectangular. Common sizes of inflatable mats, all 10 cm thick.
IGLOO_MATS = {
    "Small": (1.68, 0.55, "tapered"),
    "Regular": (1.83, 0.55, "tapered"),
    "Regular wide": (1.83, 0.64, "rectangular"),
    "Large": (1.98, 0.64, "tapered"),
    "Large rectangular": (1.98, 0.64, "rectangular"),
}
IGLOO_MAT_THICKNESS_M = 0.1
# A tapered mat's foot end is about this share of its width (drawing only; the layout uses
# the full width, so a sleeping bag or an elbow still fits).
IGLOO_MAT_FOOT_SHARE = 0.7

# Head and feet of the sleepers must still fit at this height above the floor (a sleeping bag
# on a mat), where the wall has already curved inwards.
IGLOO_SLEEPING_HEIGHT_M = 0.2

# iglubauer.ch: if there are more than 20 cm between the wall and the sleepers' head or feet,
# the igloo is too big (it takes longer and gets harder to close).
IGLOO_MAX_GAP_TO_WALL_M = 0.2

# The blocks spiral up until the opening at the top is this narrow (inside diameter); the
# blocks that reach above it are cut flat there, and one key block closes the opening.
IGLOO_KEY_BLOCK_OPENING_M = 0.6

# Wedge-shaped ends of the spirals lower than this (at the start of the ramp and at the top
# opening) are not counted as blocks: they are filled with snow.
IGLOO_MIN_BLOCK_HEIGHT_M = 0.05

# Extra snow to cut for blocks that break or are trimmed while fitting.
IGLOO_BLOCK_WASTE = 1.15

# Blocks are cut standing in the snow, so the snow must be at least one block height deep,
# plus this much (the loose surface layer is no good for blocks).
IGLOO_SNOW_DEPTH_MARGIN_M = 0.1

# iglubauer.ch: look for about 1 m of compact snow; with less, stamp the snow down first.
IGLOO_RECOMMENDED_SNOW_DEPTH_M = 1.0

# Above this inside diameter a block dome gets hard to close; warn.
IGLOO_MAX_EASY_DIAMETER_M = 3.5

# Entrance (drawn in 3D): iglubauer.ch digs it so its top is 20 cm below the sleeping surface,
# so warm air stays inside. Its width, height and length are not given there; these are for
# the drawing only.
IGLOO_ENTRANCE_BELOW_SLEEPING_M = 0.2
IGLOO_ENTRANCE_WIDTH_M = 0.6
IGLOO_ENTRANCE_HEIGHT_M = 0.6
IGLOO_ENTRANCE_LENGTH_M = 1.5

# Headroom shown in the drawings: room to stand, and to sit up.
IGLOO_STANDING_HEIGHT_M = 1.8
IGLOO_SITTING_HEIGHT_M = 1.0
