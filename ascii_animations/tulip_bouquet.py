import math
import numpy as np
import pygame
from PIL import Image

# --- Render & Window Settings ---
GRID_W, GRID_H = 128, 164   # Low-res pixel buffer for the retro look
PIXEL_SCALE = 5             # Upscale factor (window = 640x820)
FPS = 30

# --- Color Palette (0..1 RGB) ---
PETAL_PALE = np.array([1.00, 0.85, 0.78])
PETAL_PINK = np.array([0.92, 0.45, 0.47])
PETAL_DEEP = np.array([0.70, 0.21, 0.27])
PETAL_BASE = np.array([0.95, 0.84, 0.52])

STEM_DARK  = np.array([0.22, 0.36, 0.20])
STEM_LIGHT = np.array([0.38, 0.54, 0.30])
LEAF_DARK  = np.array([0.24, 0.40, 0.22])
LEAF_LIGHT = np.array([0.46, 0.62, 0.35])

PAPER_LIGHT = np.array([0.78, 0.65, 0.51])
PAPER_DARK  = np.array([0.52, 0.40, 0.29])
RIBBON_COL  = np.array([0.46, 0.26, 0.28])


# --- Math Helpers ---
def smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0 + 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def smootherstep(edge0, edge1, x):
    """Quintic ease-in-out curve for silkier motion than cubic smoothstep."""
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


# --- Procedural Geometry Builders ---
def build_tulip_head(origin, axis, scale, rng, bloom_delay=0.0):
    """Build closed and opened 3D point clouds for a 6-petal tulip."""
    frame = make_frame(axis, rng.uniform(0, math.tau))
    knots = np.array([0.0, 0.14, 0.42, 0.75, 1.0])
    closed_prof = np.array([0.04, 0.25, 0.35, 0.27, 0.08])
    opened_prof = np.array([0.04, 0.23, 0.45, 0.43, 0.34])

    s = np.linspace(0.0, 1.0, 28)[:, None]
    u = np.linspace(-1.0, 1.0, 20)[None, :]
    outline = (np.sin(np.pi * (0.25 + 0.62 * s)) ** 0.65) * ((1.0 - s ** 6) ** 0.15)

    tulip_w = 0.42 * scale
    tulip_h = 0.62 * scale

    closed_pts, opened_pts = [], []
    closed_nrm, opened_nrm = [], []
    colors, delays = [], []

    for petal in range(6):
        outer = (petal % 2 == 0)
        turn = rng.uniform(-0.10, 0.10)
        tall = rng.uniform(0.94, 1.06)
        lean = rng.uniform(-0.04, 0.06)
        wave = rng.uniform(0, math.tau)

        angle = math.tau * petal / 6.0 + turn + math.radians(62.0) * outline * u
        grids = []
        for prof, flare in ((closed_prof, 0.0), (opened_prof, 0.9)):
            r = np.polyval(np.polyfit(knots, prof, 4), s) * tulip_w
            r = r * (1.06 if outer else 0.98) + 0.006 * u ** 2
            r = r + lean * flare * s ** 2 + 0.015 * np.exp(-(u / 0.32) ** 2) * np.sin(np.pi * s)
            r = r + 0.008 * np.cos(u * 11.0) * np.sin(np.pi * s) * scale
            r = r + (0.010 * np.sin(5.0 * u + wave) * np.abs(u) + 0.035 * flare * (1.0 - u ** 2)) * s ** 2 * scale

            h = tulip_h * tall * s * (1.0 if outer else 1.04) - 0.04 * flare * s ** 2 * scale
            local = np.stack([r * np.cos(angle), np.broadcast_to(h, r.shape), r * np.sin(angle)], axis=-1)
            world = local @ frame + origin
            grids.append(world)

        # Procedural petal shading (flame, veins, heart, base)
        border = 0.70 + 0.07 * np.sin(14.0 * s + wave) - 0.25 * smoothstep(0.55, 1.0, s)
        flame = smoothstep(border - 0.22, border + 0.22, np.abs(u))
        col = blend(PETAL_PALE, PETAL_PINK, flame * (0.55 + 0.45 * smoothstep(1.0, 0.6, s)))

        heart = np.exp(-((u / (0.42 + 0.20 * s)) ** 2)) * smoothstep(0.08, 0.65, s)
        col = blend(col, PETAL_DEEP, np.clip(0.68 * heart + 0.35 * flame, 0.0, 1.0))

        vein = (0.5 + 0.5 * np.cos(u * 30.0 + 0.4 * np.sin(5.0 * s + wave))) ** 3
        col = blend(col, PETAL_DEEP, 0.22 * vein * flame)
        col = blend(col, PETAL_BASE, 0.80 * smoothstep(0.24, 0.02, s))
        if not outer:
            col = col * 0.93

        c_flat = grids[0].reshape(-1, 3)
        closed_pts.append(c_flat)
        opened_pts.append(grids[1].reshape(-1, 3))
        closed_nrm.append(surface_normals(grids[0]).reshape(-1, 3))
        opened_nrm.append(surface_normals(grids[1]).reshape(-1, 3))
        colors.append(col.reshape(-1, 3))
        # Outer petals open slightly ahead of inner petals
        petal_delay = bloom_delay + (0.0 if outer else 0.08) + rng.uniform(0.0, 0.04)
        delays.append(np.full(len(c_flat), petal_delay, dtype=np.float64))

    return (
        np.concatenate(closed_pts),
        np.concatenate(opened_pts),
        np.concatenate(closed_nrm),
        np.concatenate(opened_nrm),
        np.concatenate(colors),
        np.concatenate(delays),
    )


def build_stem(p0, p1, p2, radius=0.028):
    """Quadratic Bezier tube for a flower stem."""
    t = np.linspace(0.0, 1.0, 26)[:, None]
    theta = np.linspace(0.0, math.tau, 10, endpoint=False)[None, :]

    center = ((1 - t) ** 2) * p0 + 2 * (1 - t) * t * p1 + (t ** 2) * p2
    tangent = normalize(2 * (1 - t) * (p1 - p0) + 2 * t * (p2 - p1))

    ref = np.array([1.0, 0.0, 0.0])
    side1 = normalize(np.cross(tangent, ref))
    side2 = normalize(np.cross(tangent, side1))

    offset = radius * (
        side1[:, None, :] * np.cos(theta)[..., None]
        + side2[:, None, :] * np.sin(theta)[..., None]
    )
    grid = center[:, None, :] + offset
    col = blend(STEM_DARK, STEM_LIGHT, np.broadcast_to(t, (26, 10)))
    return grid.reshape(-1, 3), surface_normals(grid).reshape(-1, 3), col.reshape(-1, 3)


def build_leaf(origin, angle, tilt, length, width):
    """Curved pointed tulip leaf."""
    s = np.linspace(0.0, 1.0, 28)[:, None]
    u = np.linspace(-1.0, 1.0, 10)[None, :]

    w = width * np.sin(np.pi * (s ** 0.72)) * (1.0 - 0.15 * s)
    arch = 0.28 * (s ** 1.8)
    cup = 0.04 * (u ** 2) * np.sin(np.pi * s)

    lx = u * w
    ly = s * length - 0.12 * (s ** 2) * length
    lz = arch + cup

    frame = make_frame([math.sin(tilt) * math.cos(angle), math.cos(tilt), math.sin(tilt) * math.sin(angle)], angle)
    grid = np.stack([lx, np.broadcast_to(ly, lx.shape), lz], axis=-1) @ frame + origin
    col = blend(LEAF_DARK, LEAF_LIGHT, 0.3 + 0.6 * s * (1.0 - 0.4 * np.abs(u)))
    return grid.reshape(-1, 3), surface_normals(grid).reshape(-1, 3), col.reshape(-1, 3)


def build_wrapper():
    """Fluted kraft paper bouquet wrap + satin waist ribbon."""
    s = np.linspace(0.0, 1.0, 56)[:, None]
    theta = np.linspace(0.0, math.tau, 76, endpoint=False)[None, :]

    # Pinched at s=0.38 (ribbon waist), flared top collar & bottom skirt
    y = -1.35 + 1.55 * s
    waist = 0.38
    base_r = np.where(
        s < waist,
        0.16 + 0.24 * (np.maximum(waist - s, 0.0) / waist) ** 1.15,
        0.16 + 0.72 * (np.maximum(s - waist, 0.0) / (1.0 - waist)) ** 1.05,
    )
    folds = (0.045 * np.sin(7.0 * theta + 0.8 * s) + 0.025 * np.cos(13.0 * theta)) * smoothstep(waist, 1.0, s)
    # Taller collar at the back of the bouquet
    back_rise = 0.32 * np.maximum(0.0, -np.sin(theta)) * smoothstep(0.55, 1.0, s)

    r = base_r + folds
    grid = np.stack([r * np.cos(theta), y + back_rise, r * np.sin(theta)], axis=-1)

    crease = 0.5 + 0.5 * np.sin(7.0 * theta + 0.8 * s)
    paper_col = blend(PAPER_DARK, PAPER_LIGHT, 0.35 + 0.45 * crease + 0.2 * s)

    # Ribbon band around the waist
    rs = np.linspace(-0.045, 0.045, 10)[:, None]
    rtheta = np.linspace(0.0, math.tau, 56, endpoint=False)[None, :]
    ry = -1.35 + 1.55 * waist + rs
    rr = 0.178 + 0.008 * np.cos(rtheta * 2.0)
    rshape = np.broadcast_shapes(ry.shape, rr.shape)
    rgrid = np.stack(
        [
            np.broadcast_to(rr * np.cos(rtheta), rshape),
            np.broadcast_to(ry, rshape),
            np.broadcast_to(rr * np.sin(rtheta), rshape),
        ],
        axis=-1,
    )
    rcol = np.broadcast_to(RIBBON_COL, rgrid.shape)

    pts = np.concatenate([grid.reshape(-1, 3), rgrid.reshape(-1, 3)])
    nrm = np.concatenate([surface_normals(grid).reshape(-1, 3), surface_normals(rgrid).reshape(-1, 3)])
    col = np.concatenate([paper_col.reshape(-1, 3), rcol.reshape(-1, 3)])
    return pts, nrm, col


def build_scene(seed=42):
    """Assemble the full bouquet (tulips, stems, leaves, wrapper)."""
    rng = np.random.default_rng(seed)

    # (head_pos, tilt_axis, scale, bloom_delay)
    tulip_specs = [
        ([0.00, 0.82,  0.00], [ 0.04, 1.0,  0.02], 1.05, 0.00),
        ([-0.42, 0.68,  0.22], [-0.35, 1.0,  0.20], 0.98, 0.12),
        ([ 0.42, 0.70,  0.18], [ 0.35, 1.0,  0.18], 1.00, 0.18),
        ([ 0.02, 0.64,  0.46], [ 0.02, 1.0,  0.42], 0.95, 0.26),
        ([-0.38, 0.62, -0.28], [-0.32, 1.0, -0.25], 0.96, 0.22),
        ([ 0.38, 0.65, -0.26], [ 0.30, 1.0, -0.22], 0.98, 0.30),
        ([-0.04, 0.72, -0.44], [-0.04, 1.0, -0.36], 0.94, 0.34),
    ]

    closed_list, opened_list, cnrm_list, onrm_list, col_list, delay_list = [], [], [], [], [], []
    tie_pt = np.array([0.0, -0.76, 0.0])

    for pos, axis, sc, delay in tulip_specs:
        pos = np.array(pos, dtype=np.float64)
        cp, op, cn, on, c, d = build_tulip_head(pos, axis, sc, rng, bloom_delay=delay)
        closed_list.append(cp)
        opened_list.append(op)
        cnrm_list.append(cn)
        onrm_list.append(on)
        col_list.append(c)
        delay_list.append(d)

        # Stem from bottom through tie_pt to tulip base
        mid = np.array([pos[0] * 0.35, -0.15, pos[2] * 0.35])
        sp, sn, sc_col = build_stem(tie_pt, mid, pos + np.array([0, 0.05, 0]))
        closed_list.append(sp)
        opened_list.append(sp)
        cnrm_list.append(sn)
        onrm_list.append(sn)
        col_list.append(sc_col)
        delay_list.append(np.zeros(len(sp), dtype=np.float64))

    # Leaves fanning out around the tulips
    for i in range(9):
        ang = math.tau * i / 9.0 + rng.uniform(-0.15, 0.15)
        origin = np.array([0.12 * math.cos(ang), -0.45, 0.12 * math.sin(ang)])
        lp, ln, lc = build_leaf(origin, ang, rng.uniform(0.32, 0.55), rng.uniform(0.95, 1.25), 0.13)
        closed_list.append(lp)
        opened_list.append(lp)
        cnrm_list.append(ln)
        onrm_list.append(ln)
        col_list.append(lc)
        delay_list.append(np.zeros(len(lp), dtype=np.float64))

    # Kraft wrapper & ribbon
    wp, wn, wc = build_wrapper()
    closed_list.append(wp)
    opened_list.append(wp)
    cnrm_list.append(wn)
    onrm_list.append(wn)
    col_list.append(wc)
    delay_list.append(np.zeros(len(wp), dtype=np.float64))

    return (
        np.concatenate(closed_list),
        np.concatenate(opened_list),
        np.concatenate(cnrm_list),
        np.concatenate(onrm_list),
        np.concatenate(col_list),
        np.concatenate(delay_list),
    )


def build_particles(count=75, seed=7):
    """Floating retro pixel-petal particles drifting around the bouquet."""
    rng = np.random.default_rng(seed)
    return {
        "angle": rng.uniform(0, math.tau, count),
        "radius": rng.uniform(0.75, 1.55, count),
        "y": rng.uniform(-1.3, 1.3, count),
        "speed": rng.uniform(0.18, 0.42, count),
        "phase": rng.uniform(0, math.tau, count),
        "color": blend(PETAL_PINK, PETAL_PALE, rng.uniform(0.0, 1.0, count)),
    }


# Precomputed subtle warm twilight background gradient (GRID_H, GRID_W, 3)
def _make_background():
    y = np.linspace(0.0, 1.0, GRID_H)[:, None]
    x = np.linspace(-1.0, 1.0, GRID_W)[None, :]
    vignette = np.clip(1.0 - 0.35 * (x ** 2 + (y - 0.45) ** 2), 0.55, 1.0)
    top = np.array([0.055, 0.040, 0.068])
    bot = np.array([0.025, 0.020, 0.032])
    bg = (top * (1.0 - y[..., None]) + bot * y[..., None]) * vignette[..., None]
    return bg


BG_FLOAT = _make_background()
BG_UINT8 = np.clip(BG_FLOAT * 255.0, 0, 255).astype(np.uint8)
BG_PARTICLE_FADE = np.array([0.04, 0.03, 0.05])


def compute_bloomed_geometry(closed_p, opened_p, closed_n, opened_n, delays, bloom_t, t):
    """Interpolate closed->opened geometry with staggered petal unfolding and gentle breath."""
    local_bloom = smootherstep(delays, delays + 0.55, bloom_t)
    breath = 0.04 * np.sin(t * 1.15 + delays * 6.0) * local_bloom
    b = np.clip(local_bloom + breath, 0.0, 1.0)[:, None]
    pts = closed_p * (1.0 - b) + opened_p * b
    nrm = normalize(closed_n * (1.0 - b) + opened_n * b)
    return pts, nrm


# --- Vectorized 3D -> 2D Pixel Renderer ---
def render_frame(pts, nrm, col, particles, yaw, pitch, t):
    """Project 3D points with soft breeze sway, diffuse lighting & fading particles."""
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)

    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    rot = ry @ rx

    # Gentle breeze sway anchored at the ribbon waist (y = -0.76) + soft float
    sway_mask = np.clip((pts[:, 1] + 0.76) / 1.6, 0.0, 1.25) ** 1.6
    p_swayed = pts.copy()
    p_swayed[:, 0] += 0.048 * math.sin(t * 0.72) * sway_mask
    p_swayed[:, 2] += 0.034 * math.cos(t * 0.56 + 0.6) * sway_mask
    p_swayed[:, 1] += 0.028 * math.sin(t * 0.85)

    p_rot = p_swayed @ rot
    n_rot = nrm @ rot

    # Gracefully drifting pixel particles with smooth fade-in / fade-out
    life = ((particles["y"] + t * particles["speed"] + 1.3) % 2.6) / 2.6
    p_y = life * 2.6 - 1.3
    p_ang = particles["angle"] + t * 0.18 + 0.14 * np.sin(t * 0.8 + particles["phase"])
    p_rad = particles["radius"] + 0.10 * np.sin(t * 0.95 + particles["phase"])
    p_pos = np.stack([p_rad * np.cos(p_ang), p_y, p_rad * np.sin(p_ang)], axis=-1) @ rot
    p_alpha = (np.sin(np.pi * life) ** 0.85)[:, None]
    p_col = BG_PARTICLE_FADE * (1.0 - p_alpha) + particles["color"] * p_alpha

    # Lighting (key light top-left + soft warm fill)
    light_dir = normalize(np.array([-0.45, 0.72, -0.52]))
    ndotl = np.sum(n_rot * light_dir, axis=-1)
    # Two-sided shading keeps thin petals & leaves softly lit from both sides
    diffuse = 0.45 * np.abs(ndotl) + 0.55 * np.maximum(ndotl, 0.0)
    shade = np.clip(0.34 + 0.76 * diffuse, 0.0, 1.25)[:, None]
    lit_col = np.clip(col * shade, 0.0, 1.0)

    all_pts = np.concatenate([p_rot, p_pos], axis=0)
    all_col = np.concatenate([lit_col, p_col], axis=0)

    # Perspective projection
    cam_z = 4.9
    fov = 162.0
    z = all_pts[:, 2] + cam_z
    valid = z > 0.5

    px = np.round(GRID_W * 0.5 + all_pts[valid, 0] * fov / z[valid]).astype(np.int32)
    py = np.round(GRID_H * 0.52 - all_pts[valid, 1] * fov / z[valid]).astype(np.int32)
    z_v = z[valid]
    c_v = all_col[valid]

    in_bounds = (px >= 0) & (px < GRID_W) & (py >= 0) & (py < GRID_H)
    px, py, z_v, c_v = px[in_bounds], py[in_bounds], z_v[in_bounds], c_v[in_bounds]

    # Depth sort back-to-front (painter's algorithm)
    order = np.argsort(-z_v)
    canvas = BG_UINT8.copy()
    canvas[py[order], px[order]] = (c_v[order] * 255).astype(np.uint8)
    return canvas


def export_gif(closed_p, opened_p, closed_n, opened_n, col, delays, particles, path="bouquet.gif"):
    """Export a 120-frame smoothly looping bloom + sway + rotation GIF using Pillow."""
    frames = []
    n_frames = 120
    for i in range(n_frames):
        u = i / n_frames
        t = u * 8.0
        yaw = u * math.tau
        pitch = 0.14 + 0.045 * math.sin(u * math.tau)
        bloom_t = smootherstep(0.0, 0.42, u) * (1.0 - smootherstep(0.72, 1.0, u))
        pts, nrm = compute_bloomed_geometry(closed_p, opened_p, closed_n, opened_n, delays, bloom_t, t)

        raw = render_frame(pts, nrm, col, particles, yaw, pitch, t)
        img = Image.fromarray(raw).resize(
            (GRID_W * 4, GRID_H * 4), resample=Image.Resampling.NEAREST
        )
        frames.append(img)

    frames[0].save(path, save_all=True, append_images=frames[1:], duration=42, loop=0)
    print(f"Saved {path}")


def main():
    pygame.init()
    screen = pygame.display.set_mode((GRID_W * PIXEL_SCALE, GRID_H * PIXEL_SCALE))
    pygame.display.set_caption("Procedural 3D Tulip Bouquet (NumPy + Pygame)")
    clock = pygame.time.Clock()
    small_surf = pygame.Surface((GRID_W, GRID_H))

    closed_p, opened_p, closed_n, opened_n, col, delays = build_scene()
    particles = build_particles()

    yaw, base_pitch = 0.0, 0.14
    yaw_vel = 0.24
    t = 0.0
    bloom_t = 0.0
    dragging = False
    last_mouse = (0, 0)

    running = True
    while running:
        dt = min(clock.tick(FPS) / 1000.0, 0.05)
        t += dt
        bloom_t = min(1.0, bloom_t + dt * 0.18)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_SPACE:
                    bloom_t = 0.0  # Replay staggered bloom wave
                elif event.key == pygame.K_g:
                    export_gif(closed_p, opened_p, closed_n, opened_n, col, delays, particles)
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
                base_pitch = float(np.clip(base_pitch + dy * 0.01, -0.8, 0.8))
                last_mouse = event.pos

        if not dragging:
            # Smoothly ease angular velocity back toward gentle idle rotation
            target_vel = 0.24
            yaw_vel += (target_vel - yaw_vel) * min(1.0, dt * 2.2)
            yaw += yaw_vel * dt

        # Subtle living nod on top of the user's chosen pitch angle
        pitch = float(np.clip(base_pitch + 0.04 * math.sin(t * 0.62), -0.8, 0.8))
        pts, nrm = compute_bloomed_geometry(closed_p, opened_p, closed_n, opened_n, delays, bloom_t, t)

        frame = render_frame(pts, nrm, col, particles, yaw, pitch, t)
        pygame.surfarray.blit_array(small_surf, np.transpose(frame, (1, 0, 2)))
        pygame.transform.scale(small_surf, screen.get_size(), screen)
        pygame.display.flip()

    pygame.quit()


if __name__ == "__main__":
    main()