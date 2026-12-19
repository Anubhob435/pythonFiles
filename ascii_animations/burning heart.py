import math
import numpy as np
import pygame
from PIL import Image

# --- Render & Window Settings ---
GRID_W, GRID_H = 140, 160   # Low-res pixel buffer for the retro aesthetic
PIXEL_SCALE = 5             # Upscale factor (window = 700x800)
FPS = 30

# --- Color Palette (0..1 RGB) ---
HEART_CORE  = np.array([0.82, 0.08, 0.14])
HEART_DEEP  = np.array([0.34, 0.02, 0.06])
HEART_EMBER = np.array([1.00, 0.42, 0.12])

ROSE_OUTER  = np.array([0.52, 0.04, 0.11])
ROSE_MID    = np.array([0.86, 0.12, 0.22])
ROSE_INNER  = np.array([1.00, 0.38, 0.42])

LEAF_DARK   = np.array([0.10, 0.26, 0.14])
LEAF_LIGHT  = np.array([0.28, 0.50, 0.26])
STEM_COL    = np.array([0.16, 0.30, 0.15])

BG_TOP      = np.array([0.045, 0.015, 0.025])
BG_BOT      = np.array([0.015, 0.006, 0.012])
BG_GLOW_COL = np.array([0.22, 0.045, 0.025])

FLAME_WHITE  = np.array([1.00, 0.96, 0.76])
FLAME_YELLOW = np.array([1.00, 0.70, 0.20])
FLAME_ORANGE = np.array([0.96, 0.32, 0.06])
FLAME_RED    = np.array([0.48, 0.05, 0.03])


# --- Math Helpers ---
def smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0 + 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def smootherstep(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0 + 1e-8), 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def blend(c1, c2, t):
    t = np.asarray(t)[..., None]
    return c1 * (1.0 - t) + c2 * t


def normalize(v):
    norm = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(norm, 1e-8)


def make_frame(axis, twist=0.0):
    """Build a 3x3 orthonormal basis where row 1 is the local up (axis)."""
    up = normalize(np.asarray(axis, dtype=np.float64))
    ref = np.array([1.0, 0.0, 0.0]) if abs(up[0]) < 0.9 else np.array([0.0, 0.0, 1.0])
    right = normalize(np.cross(up, ref))
    fwd = normalize(np.cross(right, up))
    c, s = math.cos(twist), math.sin(twist)
    r_rot = right * c + fwd * s
    f_rot = -right * s + fwd * c
    return np.stack([r_rot, up, f_rot], axis=0)


def surface_normals(grid):
    """Compute per-point normals for a parametric (Ns, Nu, 3) surface grid."""
    ds = np.gradient(grid, axis=0)
    du = np.gradient(grid, axis=1)
    return normalize(np.cross(du, ds))


def heartbeat_pulse(t):
    """Gentle organic lub-dub double heartbeat curve in [0, 1]."""
    phase = (t * 0.72) % 1.0
    lub = math.exp(-((phase - 0.14) / 0.075) ** 2)
    dub = 0.55 * math.exp(-((phase - 0.30) / 0.065) ** 2)
    return lub + dub


def flame_color_ramp(temp):
    """Map normalized temperature [0=cool/tip, 1=hot/base] to fire RGB."""
    temp = np.clip(temp, 0.0, 1.0)
    col = blend(BG_TOP, FLAME_RED, smoothstep(0.0, 0.25, temp))
    col = blend(col, FLAME_ORANGE, smoothstep(0.18, 0.52, temp))
    col = blend(col, FLAME_YELLOW, smoothstep(0.45, 0.78, temp))
    col = blend(col, FLAME_WHITE, smoothstep(0.75, 1.0, temp))
    return col


# --- Procedural 3D Geometry ---
def heart_outline(u, scale=0.056):
    """Classic 2D parametric heart curve."""
    x = 16.0 * (np.sin(u) ** 3)
    y = (
        13.0 * np.cos(u)
        - 5.0 * np.cos(2.0 * u)
        - 2.0 * np.cos(3.0 * u)
        - np.cos(4.0 * u)
    )
    return x * scale, (y + 1.8) * scale


def build_heart():
    """Build an inflated glossy 3D heart point cloud + flame emitter contour."""
    u = np.linspace(0.0, math.tau, 96, endpoint=False)[:, None]
    # v goes from -pi/2 (back) through 0 (rim) to +pi/2 (front)
    v = np.linspace(-math.pi * 0.495, math.pi * 0.495, 38)[None, :]

    hx, hy = heart_outline(u)
    cv = np.cos(v)
    sv = np.sin(v)

    # Smoothly rounded cushion profile that tapers gracefully toward the tip
    pinch = np.clip((hy + 0.92) / 1.75, 0.12, 1.0) ** 0.38
    thickness = 0.48 * pinch
    # Slight radial rounding so the front/back domes look plush
    r_scale = cv ** 0.88
    x = hx * r_scale
    y = hy * r_scale
    z = thickness * sv

    grid = np.stack([x, y, z], axis=-1)
    nrm = surface_normals(grid)
    # Ensure normals point outward from heart center
    center_dir = normalize(grid - np.array([0.0, 0.05, 0.0]))
    flip = np.sum(nrm * center_dir, axis=-1, keepdims=True) < 0.0
    nrm = np.where(flip, -nrm, nrm)

    # Rich ruby body with glowing ember-orange heat near the upper lobes & cleft
    top_heat = smoothstep(0.18, 0.82, y)
    rim_heat = (1.0 - np.abs(sv)) ** 2.0 * smoothstep(-0.1, 0.65, y)
    cleft_heat = np.exp(-((x / 0.28) ** 2)) * smoothstep(0.15, 0.65, y)

    col = blend(HEART_DEEP, HEART_CORE, 0.35 + 0.65 * smoothstep(-0.85, 0.55, y))
    col = blend(col, HEART_EMBER, np.clip(0.55 * top_heat + 0.42 * rim_heat + 0.5 * cleft_heat, 0.0, 0.92))

    # Build emitter points along the upper ridge of the heart for the 3D flames
    eu = np.linspace(-math.pi * 0.62, math.pi * 0.62, 180)
    ex, ey = heart_outline(eu)
    # Bias emitters toward upper lobes and cleft
    keep = ey > 0.08
    emit_pts = np.stack([ex[keep], ey[keep], np.zeros(np.sum(keep))], axis=-1)

    return (
        grid.reshape(-1, 3),
        nrm.reshape(-1, 3),
        col.reshape(-1, 3),
        np.ones(grid.shape[0] * grid.shape[1], dtype=np.float64),  # is_heart mask
        emit_pts,
    )


def build_rose(origin, axis, scale=1.0, rng=None, bloom_delay=0.0):
    """Build a multi-layered golden-angle spiral 3D rose."""
    if rng is None:
        rng = np.random.default_rng(0)
    frame = make_frame(axis, rng.uniform(0, math.tau))
    golden = math.pi * (3.0 - math.sqrt(5.0))
    n_petals = 14

    s = np.linspace(0.0, 1.0, 10)[:, None]
    u = np.linspace(-1.0, 1.0, 9)[None, :]

    closed_pts, opened_pts = [], []
    nrm_c_list, nrm_o_list = [], []
    cols, delays = [], []

    for i in range(n_petals):
        frac = i / (n_petals - 1)  # 0 = tight inner bud, 1 = wide outer petal
        ang = i * golden + rng.uniform(-0.08, 0.08)
        petal_w = (0.048 + 0.078 * frac) * scale
        petal_h = (0.095 + 0.085 * frac) * scale
        base_r = (0.015 + 0.078 * (frac ** 0.85)) * scale

        # Cup curvature and curled top lip
        cup = 0.028 * (1.0 - u ** 2) * np.sin(np.pi * s) * scale
        lip_curl = 0.032 * (s ** 2.4) * (0.6 + 0.4 * (1.0 - u ** 2)) * scale

        # Closed bud vs softly opened rose
        tilt_closed = 0.22 + 0.38 * frac
        tilt_opened = 0.34 + 0.88 * frac

        spread_ang = ang + u * (0.48 + 0.30 * frac) * np.sin(np.pi * (0.28 + 0.62 * s))
        grids = []
        for tilt in (tilt_closed, tilt_opened):
            r = base_r + petal_h * s * math.sin(tilt) + lip_curl * (s ** 1.4) * (1.0 + 0.8 * frac) - cup
            r = np.maximum(r, 0.008 * scale)
            h = petal_h * s * math.cos(tilt) - 0.025 * (s ** 2) * frac * scale
            lx = r * np.cos(spread_ang)
            lz = r * np.sin(spread_ang)
            local = np.stack([lx, np.broadcast_to(h, lx.shape), lz], axis=-1)
            grids.append(local @ frame + origin)

        # Shading: glowing scarlet/pink inside, velvety deep crimson on outer edges
        edge_t = smoothstep(0.55, 1.0, s) * 0.55 + (1.0 - frac) * 0.65
        col = blend(ROSE_OUTER, ROSE_MID, smoothstep(0.0, 0.65, 1.0 - frac * 0.65 + 0.35 * s))
        col = blend(col, ROSE_INNER, np.clip(edge_t * 0.65, 0.0, 1.0))
        col = col * (0.76 + 0.24 * smoothstep(0.0, 0.85, s))[..., None]
        col = np.broadcast_to(col, grids[0].shape)

        closed_pts.append(grids[0].reshape(-1, 3))
        opened_pts.append(grids[1].reshape(-1, 3))
        nrm_c_list.append(surface_normals(grids[0]).reshape(-1, 3))
        nrm_o_list.append(surface_normals(grids[1]).reshape(-1, 3))
        cols.append(col.reshape(-1, 3))
        d_val = bloom_delay + (1.0 - frac) * 0.22
        delays.append(np.full(grids[0].shape[0] * grids[0].shape[1], d_val, dtype=np.float64))

    return (
        np.concatenate(closed_pts),
        np.concatenate(opened_pts),
        np.concatenate(nrm_c_list),
        np.concatenate(nrm_o_list),
        np.concatenate(cols),
        np.concatenate(delays),
    )


def build_leaf(origin, axis, length=0.34, width=0.12, twist=0.0):
    """Curved pointed rose leaf."""
    s = np.linspace(0.0, 1.0, 18)[:, None]
    u = np.linspace(-1.0, 1.0, 8)[None, :]

    w = width * np.sin(np.pi * (s ** 0.7)) * (1.0 - 0.15 * s)
    arch = 0.14 * (s ** 1.7)
    cup = 0.025 * (u ** 2) * np.sin(np.pi * s)

    lx = u * w
    ly = s * length - 0.08 * (s ** 2) * length
    lz = arch + cup

    frame = make_frame(axis, twist)
    grid = np.stack([lx, np.broadcast_to(ly, lx.shape), lz], axis=-1) @ frame + origin
    col = blend(LEAF_DARK, LEAF_LIGHT, 0.25 + 0.65 * s * (1.0 - 0.35 * np.abs(u)))
    return grid.reshape(-1, 3), surface_normals(grid).reshape(-1, 3), col.reshape(-1, 3)


def build_stem_arc(p0, p1, p2, radius=0.022):
    """Thin quadratic Bezier vine stem hugging the heart's lower edge."""
    t = np.linspace(0.0, 1.0, 26)[:, None]
    theta = np.linspace(0.0, math.tau, 8, endpoint=False)[None, :]
    center = ((1 - t) ** 2) * p0 + 2 * (1 - t) * t * p1 + (t ** 2) * p2
    tangent = normalize(2 * (1 - t) * (p1 - p0) + 2 * t * (p2 - p1))
    ref = np.array([0.0, 0.0, 1.0])
    s1 = normalize(np.cross(tangent, ref))
    s2 = normalize(np.cross(tangent, s1))
    grid = center[:, None, :] + radius * (
        s1[:, None, :] * np.cos(theta)[..., None] + s2[:, None, :] * np.sin(theta)[..., None]
    )
    col = np.broadcast_to(STEM_COL, grid.shape)
    return grid.reshape(-1, 3), surface_normals(grid).reshape(-1, 3), col.reshape(-1, 3)


def build_scene(seed=17):
    """Assemble the burning heart, garland of 3D roses, leaves, and vines."""
    rng = np.random.default_rng(seed)

    hp, hn, hc, hmask, emit_pts = build_heart()

    closed_list = [hp]
    opened_list = [hp]
    cnrm_list = [hn]
    onrm_list = [hn]
    col_list = [hc]
    delay_list = [np.zeros(len(hp), dtype=np.float64)]
    heart_mask = [hmask]

    # Garland of 7 roses cradling the lower & side curves of the heart (front + back)
    rose_specs = [
        # (origin, outward_axis, scale, bloom_delay)
        ([ 0.00, -0.74,  0.34], [ 0.00, -0.35,  1.00], 1.15, 0.00),
        ([-0.38, -0.46,  0.42], [-0.45, -0.15,  0.90], 1.02, 0.08),
        ([ 0.38, -0.46,  0.42], [ 0.45, -0.15,  0.90], 1.02, 0.12),
        ([-0.68, -0.10,  0.34], [-0.75,  0.10,  0.75], 0.90, 0.18),
        ([ 0.68, -0.10,  0.34], [ 0.75,  0.10,  0.75], 0.90, 0.22),
        ([ 0.00, -0.68, -0.34], [ 0.00, -0.35, -1.00], 1.08, 0.14),
        ([ 0.34, -0.42, -0.40], [ 0.45, -0.15, -0.90], 0.94, 0.20),
        ([-0.34, -0.42, -0.40], [-0.45, -0.15, -0.90], 0.94, 0.24),
    ]

    for pos, axis, sc, delay in rose_specs:
        pos = np.array(pos, dtype=np.float64)
        rp_c, rp_o, rn_c, rn_o, rc, rd = build_rose(pos, axis, sc, rng, bloom_delay=delay)
        closed_list.append(rp_c)
        opened_list.append(rp_o)
        cnrm_list.append(rn_c)
        onrm_list.append(rn_o)
        col_list.append(rc)
        delay_list.append(rd)
        heart_mask.append(np.zeros(len(rp_c), dtype=np.float64))

        # Tuck two small curved leaves beside each rose
        for side in (-1.0, 1.0):
            la = np.array(axis, dtype=np.float64) + np.array([side * 0.65, 0.22, 0.12])
            lp, ln, lc = build_leaf(pos + np.array([side * 0.06, -0.02, 0.0]), la, 0.30 * sc, 0.11 * sc, rng.uniform(-0.4, 0.4))
            closed_list.append(lp)
            opened_list.append(lp)
            cnrm_list.append(ln)
            onrm_list.append(ln)
            col_list.append(lc)
            delay_list.append(np.zeros(len(lp), dtype=np.float64))
            heart_mask.append(np.zeros(len(lp), dtype=np.float64))

    # Vine stems sweeping along front and back of the lower heart
    for z_sign in (1.0, -1.0):
        sp, sn, sc_col = build_stem_arc(
            np.array([-0.74, -0.02, 0.28 * z_sign]),
            np.array([0.0, -0.98, 0.38 * z_sign]),
            np.array([0.74, -0.02, 0.28 * z_sign]),
        )
        closed_list.append(sp)
        opened_list.append(sp)
        cnrm_list.append(sn)
        onrm_list.append(sn)
        col_list.append(sc_col)
        delay_list.append(np.zeros(len(sp), dtype=np.float64))
        heart_mask.append(np.zeros(len(sp), dtype=np.float64))

    return (
        np.concatenate(closed_list),
        np.concatenate(opened_list),
        np.concatenate(cnrm_list),
        np.concatenate(onrm_list),
        np.concatenate(col_list),
        np.concatenate(delay_list),
        np.concatenate(heart_mask),
        emit_pts,
    )


def build_fire_particles(emit_pts, n_flames=2400, n_sparks=110, seed=99):
    """Build billowing 3D flame tongues & rising sparks anchored to the heart ridge."""
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(emit_pts), size=n_flames)
    base = emit_pts[idx].copy()
    # Slight jitter across thickness so the fire feels volumetric from every angle
    base[:, 2] += rng.normal(0.0, 0.085, size=n_flames)
    base[:, 0] += rng.normal(0.0, 0.025, size=n_flames)

    # Taller flames near the center cleft & lobe peaks
    peak_bias = 0.55 + 0.55 * np.clip(base[:, 1] / 0.72, 0.0, 1.0) + 0.35 * np.exp(-((base[:, 0] / 0.24) ** 2))
    flames = {
        "base": base,
        "phase": rng.uniform(0.0, 1.0, size=n_flames),
        "speed": rng.uniform(0.55, 1.15, size=n_flames),
        "height": rng.uniform(0.28, 0.85, size=n_flames) * peak_bias,
        "curl": rng.uniform(0.06, 0.19, size=n_flames),
        "freq": rng.uniform(2.5, 5.2, size=n_flames),
        "seed": rng.uniform(0.0, math.tau, size=n_flames),
        "heat_bias": rng.uniform(-0.08, 0.12, size=n_flames),
    }

    s_idx = rng.integers(0, len(emit_pts), size=n_sparks)
    s_base = emit_pts[s_idx].copy()
    s_base[:, 2] += rng.normal(0.0, 0.18, size=n_sparks)
    sparks = {
        "base": s_base,
        "phase": rng.uniform(0.0, 1.0, size=n_sparks),
        "speed": rng.uniform(0.20, 0.42, size=n_sparks),
        "height": rng.uniform(0.95, 1.75, size=n_sparks),
        "sway": rng.uniform(0.14, 0.38, size=n_sparks),
        "seed": rng.uniform(0.0, math.tau, size=n_sparks),
    }
    return flames, sparks


# --- Precomputed Warm Obsidian Vignette Background ---
def _make_background():
    y = np.linspace(0.0, 1.0, GRID_H)[:, None]
    x = np.linspace(-1.0, 1.0, GRID_W)[None, :]
    vignette = np.clip(1.0 - 0.42 * (x ** 2 + (y - 0.48) ** 2), 0.45, 1.0)
    dist2 = (x * 1.1) ** 2 + ((y - 0.40) * 1.25) ** 2
    glow = np.exp(-dist2 * 3.8)[..., None] * BG_GLOW_COL
    base = (BG_TOP * (1.0 - y[..., None]) + BG_BOT * y[..., None]) * vignette[..., None]
    return base, glow


BG_BASE, BG_GLOW = _make_background()


def compute_scene_pose(closed_p, opened_p, closed_n, opened_n, delays, heart_mask, bloom_t, t):
    """Apply staggered rose bloom + subtle lub-dub heartbeat pulse."""
    local_bloom = smootherstep(delays, delays + 0.50, bloom_t)
    breath = 0.035 * np.sin(t * 1.1 + delays * 5.0) * local_bloom
    b = np.clip(local_bloom + breath, 0.0, 1.0)[:, None]

    pts = closed_p * (1.0 - b) + opened_p * b
    nrm = normalize(closed_n * (1.0 - b) + opened_n * b)

    pulse = heartbeat_pulse(t)
    # Heart expands slightly more than the roses resting against it
    s_factor = 1.0 + (0.048 * heart_mask + 0.022 * (1.0 - heart_mask)) * pulse
    pts = pts * s_factor[:, None]
    return pts, nrm, pulse


def render_frame(pts, nrm, col, heart_mask, flames, sparks, yaw, pitch, t, pulse, flare=0.0):
    """Project the 3D burning heart, roses, flames, and sparks onto a retro RGB buffer."""
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    rot = ry @ rx

    bob_y = 0.032 * math.sin(t * 0.9) - 0.14
    p_rot = pts @ rot
    p_rot[:, 1] += bob_y
    n_rot = nrm @ rot

    # Dynamic fire flicker modulating lighting and aura glow
    flicker = 0.88 + 0.12 * math.sin(t * 7.3) + 0.08 * math.sin(t * 13.7 + 1.2) + 0.35 * flare

    # Key light from above-front + warm flickering flame rim light from the top
    key_dir = normalize(np.array([-0.38, 0.55, -0.74]))
    fire_dir = normalize(np.array([0.05 * math.sin(t * 5.1), 1.0, -0.15]))
    ndotl = np.sum(n_rot * key_dir, axis=-1)
    fire_ndotl = np.maximum(np.sum(n_rot * fire_dir, axis=-1), 0.0)

    diffuse = 0.42 * np.abs(ndotl) + 0.58 * np.maximum(ndotl, 0.0)
    shade = np.clip(0.30 + 0.72 * diffuse, 0.0, 1.2)[:, None]

    # Subtle glowing heartbeat + warm orange firelight cast onto heart and top roses
    ember_glow = (0.28 * fire_ndotl * flicker + 0.14 * pulse * heart_mask)[:, None]
    lit_col = np.clip(col * shade + FLAME_ORANGE * ember_glow * 0.65, 0.0, 1.0)

    # --- Vectorized 3D Flames ---
    f_life = (flames["phase"] + t * flames["speed"]) % 1.0
    f_rise = f_life * flames["height"] * (1.0 + 0.55 * flare)
    f_wave = np.sin(t * flames["freq"] + flames["seed"] + f_life * 5.5) * flames["curl"] * (f_life ** 1.2)
    f_swirl = np.cos(t * flames["freq"] * 0.85 + flames["seed"] + f_life * 4.5) * flames["curl"] * 0.7 * (f_life ** 1.2)
    # Taper inward toward the center as flame rises so it forms a graceful teardrop silhouette
    taper = 1.0 - 0.52 * (f_life ** 1.35)
    fx = flames["base"][:, 0] * taper + f_wave
    fy = flames["base"][:, 1] + f_rise
    fz = flames["base"][:, 2] * taper + f_swirl
    f_pts = np.stack([fx, fy, fz], axis=-1) * (1.0 + 0.03 * pulse)
    f_rot = f_pts @ rot
    f_rot[:, 1] += bob_y

    f_temp = np.clip((1.0 - f_life) ** 0.82 + flames["heat_bias"] + 0.12 * flare, 0.0, 1.0)
    f_col = flame_color_ramp(f_temp)

    # --- Vectorized Rising Sparks ---
    s_life = (sparks["phase"] + t * sparks["speed"]) % 1.0
    sx = sparks["base"][:, 0] * (1.0 - 0.25 * s_life) + np.sin(t * 2.1 + sparks["seed"] + s_life * 6.0) * sparks["sway"]
    sy_pos = sparks["base"][:, 1] + 0.25 + s_life * sparks["height"]
    sz = sparks["base"][:, 2] + np.cos(t * 1.8 + sparks["seed"] + s_life * 5.0) * sparks["sway"] * 0.75
    s_rot = np.stack([sx, sy_pos, sz], axis=-1) @ rot
    s_rot[:, 1] += bob_y
    s_alpha = (np.sin(math.pi * s_life) ** 0.75)[:, None]
    s_col = BG_TOP * (1.0 - s_alpha) + FLAME_YELLOW * s_alpha

    # Combine geometry + flames + sparks
    all_pts = np.concatenate([p_rot, f_rot, s_rot], axis=0)
    all_col = np.concatenate([lit_col, f_col, s_col], axis=0)

    # Perspective projection
    cam_z = 4.6
    fov = 165.0
    z = all_pts[:, 2] + cam_z
    valid = z > 0.5

    px = np.round(GRID_W * 0.5 + all_pts[valid, 0] * fov / z[valid]).astype(np.int32)
    py = np.round(GRID_H * 0.58 - all_pts[valid, 1] * fov / z[valid]).astype(np.int32)
    z_v = z[valid]
    c_v = all_col[valid]

    in_bounds = (px >= 0) & (px < GRID_W) & (py >= 0) & (py < GRID_H)
    px, py, z_v, c_v = px[in_bounds], py[in_bounds], z_v[in_bounds], c_v[in_bounds]

    # Pulsing warm background aura
    canvas_f = np.clip(BG_BASE + BG_GLOW * (flicker + 0.28 * pulse), 0.0, 1.0)
    order = np.argsort(-z_v)
    canvas_f[py[order], px[order]] = c_v[order]

    # Soft 1-pixel additive ember bloom around the hottest flame pixels
    bright = np.maximum(canvas_f[:, :, 0] - 0.72, 0.0) * (canvas_f[:, :, 1] > 0.28)
    bloom = np.zeros_like(canvas_f)
    bloom[1:, :, 0] += bright[:-1, :] * 0.30
    bloom[:-1, :, 0] += bright[1:, :] * 0.30
    bloom[:, 1:, 0] += bright[:, :-1] * 0.30
    bloom[:, :-1, 0] += bright[:, 1:] * 0.30
    bloom[1:, :, 1] += bright[:-1, :] * 0.14
    bloom[:-1, :, 1] += bright[1:, :] * 0.14
    bloom[:, 1:, 1] += bright[:, :-1] * 0.14
    bloom[:, :-1, 1] += bright[:, 1:] * 0.14
    canvas_f = np.clip(canvas_f + bloom, 0.0, 1.0)

    return (canvas_f * 255.0).astype(np.uint8)


def export_gif(closed_p, opened_p, closed_n, opened_n, col, delays, heart_mask, flames, sparks, path="burning_heart.gif"):
    """Export a 96-frame looping burning heart + roses GIF."""
    frames = []
    n_frames = 96
    for i in range(n_frames):
        u = i / n_frames
        t = u * 6.0
        yaw = u * math.tau
        pitch = 0.10 + 0.05 * math.sin(u * math.tau)
        bloom_t = 0.65 + 0.35 * math.sin(u * math.tau)
        pts, nrm, pulse = compute_scene_pose(closed_p, opened_p, closed_n, opened_n, delays, heart_mask, bloom_t, t)
        raw = render_frame(pts, nrm, col, heart_mask, flames, sparks, yaw, pitch, t, pulse)
        img = Image.fromarray(raw).resize((GRID_W * 4, GRID_H * 4), resample=Image.Resampling.NEAREST)
        frames.append(img)

    frames[0].save(path, save_all=True, append_images=frames[1:], duration=42, loop=0)
    print(f"Saved {path}")


def main():
    pygame.init()
    screen = pygame.display.set_mode((GRID_W * PIXEL_SCALE, GRID_H * PIXEL_SCALE))
    pygame.display.set_caption("Burning Heart with Roses (NumPy + Pygame)")
    clock = pygame.time.Clock()
    small_surf = pygame.Surface((GRID_W, GRID_H))

    closed_p, opened_p, closed_n, opened_n, col, delays, heart_mask, emit_pts = build_scene()
    flames, sparks = build_fire_particles(emit_pts)

    yaw, base_pitch = 0.0, 0.10
    yaw_vel = 0.22
    t = 0.0
    bloom_t = 0.0
    flare = 0.0
    dragging = False
    last_mouse = (0, 0)

    running = True
    while running:
        dt = min(clock.tick(FPS) / 1000.0, 0.05)
        t += dt
        bloom_t = min(1.0, bloom_t + dt * 0.22)
        flare = max(0.0, flare - dt * 1.15)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_SPACE:
                    bloom_t = 0.0  # Replay rose bloom wave
                    flare = 0.9    # Trigger flame flare
                elif event.key == pygame.K_g:
                    export_gif(closed_p, opened_p, closed_n, opened_n, col, delays, heart_mask, flames, sparks)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                dragging = True
                last_mouse = event.pos
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                dragging = False
            elif event.type == pygame.MOUSEMOTION and dragging:
                dx = event.pos[0] - last_mouse[0]
                dy = event.pos[1] - last_mouse[1]
                yaw += dx * 0.01
                yaw_vel = (dx * 0.01) / max(dt, 1e-3)
                base_pitch = float(np.clip(base_pitch + dy * 0.01, -0.75, 0.75))
                last_mouse = event.pos

        if not dragging:
            target_vel = 0.22
            yaw_vel += (target_vel - yaw_vel) * min(1.0, dt * 2.2)
            yaw += yaw_vel * dt

        pitch = float(np.clip(base_pitch + 0.04 * math.sin(t * 0.6), -0.75, 0.75))
        pts, nrm, pulse = compute_scene_pose(closed_p, opened_p, closed_n, opened_n, delays, heart_mask, bloom_t, t)
        frame = render_frame(pts, nrm, col, heart_mask, flames, sparks, yaw, pitch, t, pulse, flare=flare)

        pygame.surfarray.blit_array(small_surf, np.transpose(frame, (1, 0, 2)))
        pygame.transform.scale(small_surf, screen.get_size(), screen)
        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()
