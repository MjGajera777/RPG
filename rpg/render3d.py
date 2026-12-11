"""Lightweight software 3D renderer for Pygame (camera, lighting, 3D meshes).

Uses right-handed world coordinates:
  +X = right (across columns), -Y = inward into the screen (enemy side),
  +Y = toward the camera (player side), +Z = up.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

import pygame

Vec3 = tuple[float, float, float]


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(v: Vec3) -> Vec3:
    mag = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if mag < 1e-9:
        return (0.0, 0.0, 1.0)
    return (v[0] / mag, v[1] / mag, v[2] / mag)


def _shade_color(
    color: tuple[int, int, int],
    factor: float,
) -> tuple[int, int, int]:
    return (
        max(0, min(255, round(color[0] * factor))),
        max(0, min(255, round(color[1] * factor))),
        max(0, min(255, round(color[2] * factor))),
    )


@dataclass(frozen=True)
class Face3D:
    verts: tuple[Vec3, ...]
    color: tuple[int, int, int]
    edge_color: tuple[int, int, int] | None = None
    unlit: bool = False
    double_sided: bool = False


def _clip_near_plane(pts_cam: list[Vec3], near_z: float = 0.35) -> list[Vec3]:
    """Clip a convex camera-space polygon against the near plane `z >= near_z`."""
    if not pts_cam:
        return []
    out: list[Vec3] = []
    n = len(pts_cam)
    for i in range(n):
        a = pts_cam[i]
        b = pts_cam[(i + 1) % n]
        a_in = a[2] >= near_z
        b_in = b[2] >= near_z
        if a_in and b_in:
            out.append(b)
        elif a_in and not b_in:
            t = (near_z - a[2]) / (b[2] - a[2])
            out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), near_z))
        elif not a_in and b_in:
            t = (near_z - a[2]) / (b[2] - a[2])
            out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), near_z))
            out.append(b)
    return out


class Camera3D:
    """Orbiting 3D perspective camera with target framing and near-plane clipping."""

    def __init__(
        self,
        yaw: float = 0.0,
        pitch: float = 0.64,
        distance: float = 12.6,
        fov: float = 470.0,
        center_x: float = 320.0,
        center_y: float = 200.0,
        target: Vec3 = (0.0, 0.0, 0.0),
    ) -> None:
        self.yaw = yaw
        self.pitch = pitch
        self.distance = distance
        self.fov = fov
        self.center_x = center_x
        self.center_y = center_y
        self.target = target
        self.light_dir: Vec3 = _norm((-0.42, 0.56, 0.78))
        self._pos: Vec3 = (0.0, 0.0, 1.0)
        self._forward: Vec3 = (0.0, -1.0, 0.0)
        self._right: Vec3 = (1.0, 0.0, 0.0)
        self._up: Vec3 = (0.0, 0.0, 1.0)
        self._update_basis()

    def _update_basis(self) -> None:
        cy = math.cos(self.yaw)
        sy = math.sin(self.yaw)
        cp = math.cos(self.pitch)
        sp = math.sin(self.pitch)
        offset = (-sy * cp * self.distance, cy * cp * self.distance, sp * self.distance)
        self._pos = (self.target[0] + offset[0], self.target[1] + offset[1], self.target[2] + offset[2])
        self._forward = _norm((-offset[0], -offset[1], -offset[2]))
        self._right = (cy, sy, 0.0)
        self._up = _cross(self._forward, self._right)

    def set_orbit(
        self,
        yaw: float | None = None,
        pitch: float | None = None,
        distance: float | None = None,
    ) -> None:
        if yaw is not None:
            self.yaw = yaw
        if pitch is not None:
            self.pitch = max(0.32, min(1.22, pitch))
        if distance is not None:
            self.distance = max(7.0, min(22.0, distance))
        self._update_basis()

    def set_pose(
        self,
        yaw: float | None = None,
        pitch: float | None = None,
        distance: float | None = None,
        fov: float | None = None,
        center_x: float | None = None,
        center_y: float | None = None,
        target: Vec3 | None = None,
    ) -> None:
        if yaw is not None:
            self.yaw = yaw
        if pitch is not None:
            self.pitch = max(0.18, min(1.28, pitch))
        if distance is not None:
            self.distance = max(2.0, min(24.0, distance))
        if fov is not None:
            self.fov = fov
        if center_x is not None:
            self.center_x = center_x
        if center_y is not None:
            self.center_y = center_y
        if target is not None:
            self.target = target
        self._update_basis()

    def _to_cam(self, p: Vec3) -> Vec3:
        rel = _sub(p, self._pos)
        return (_dot(rel, self._right), _dot(rel, self._up), _dot(rel, self._forward))

    def project(self, p: Vec3) -> tuple[float, float, float]:
        """Project world point `p` -> `(screen_x, screen_y, camera_depth)`."""
        vx, vy, raw_vz = self._to_cam(p)
        vz = max(0.25, raw_vz)
        scale = self.fov / vz
        return (self.center_x + vx * scale, self.center_y - vy * scale, vz)

    def project_poly(self, verts: list[Vec3], near_z: float = 0.35) -> tuple[list[tuple[float, float]], float]:
        """Project a world-space convex polygon with exact near-plane clipping."""
        clipped = _clip_near_plane([self._to_cam(v) for v in verts], near_z=near_z)
        if len(clipped) < 3:
            return ([], 0.0)
        avg_depth = sum(p[2] for p in clipped) / len(clipped)
        pts2d = [
            (self.center_x + p[0] * (self.fov / p[2]), self.center_y - p[1] * (self.fov / p[2]))
            for p in clipped
        ]
        return (pts2d, avg_depth)

    def render_faces(
        self,
        surface: pygame.Surface,
        faces: list[Face3D],
        offset_xy: tuple[float, float] = (0.0, 0.0),
    ) -> None:
        """Cull backfaces, near-clip, sort back-to-front by camera depth, shade and draw."""
        ox, oy = offset_xy
        draw_list: list[tuple[float, list[tuple[float, float]], tuple[int, int, int], tuple[int, int, int] | None]] = []

        for face in faces:
            verts = face.verts
            if len(verts) < 3:
                continue
            normal = _norm(_cross(_sub(verts[1], verts[0]), _sub(verts[2], verts[0])))
            center = (
                sum(v[0] for v in verts) / len(verts),
                sum(v[1] for v in verts) / len(verts),
                sum(v[2] for v in verts) / len(verts),
            )
            to_cam = _sub(self._pos, center)
            facing = _dot(normal, to_cam)
            if not face.double_sided and facing <= 0.0:
                continue
            if face.double_sided and facing < 0.0:
                normal = (-normal[0], -normal[1], -normal[2])

            clipped = _clip_near_plane([self._to_cam(v) for v in verts], near_z=0.35)
            if len(clipped) < 3:
                continue
            avg_depth = sum(p[2] for p in clipped) / len(clipped)
            pts2d = [
                (self.center_x + p[0] * (self.fov / p[2]) + ox,
                 self.center_y - p[1] * (self.fov / p[2]) + oy)
                for p in clipped
            ]

            if face.unlit:
                col = face.color
            else:
                shade = 0.44 + 0.56 * max(0.0, _dot(normal, self.light_dir))
                col = _shade_color(face.color, shade)
            draw_list.append((avg_depth, pts2d, col, face.edge_color))

        draw_list.sort(key=lambda item: item[0], reverse=True)
        for _, pts2d, col, edge in draw_list:
            pygame.draw.polygon(surface, col, pts2d)
            if edge is not None:
                pygame.draw.polygon(surface, edge, pts2d, 1)


# -- 3D Primitive Builders (all vertices wound CCW outward) ------------------
def box_faces(
    x0: float, y0: float, z0: float,
    x1: float, y1: float, z1: float,
    top_color: tuple[int, int, int],
    side_color: tuple[int, int, int] | None = None,
    edge_color: tuple[int, int, int] | None = None,
    include_bottom: bool = False,
) -> list[Face3D]:
    """Return outward-wound Face3D quads for an axis-aligned 3D box."""
    sc = side_color or _shade_color(top_color, 0.78)
    faces = [
        # Top (+Z)
        Face3D(((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)), top_color, edge_color),
        # Front (+Y)
        Face3D(((x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)), sc, edge_color),
        # Back (-Y)
        Face3D(((x1, y0, z0), (x1, y0, z1), (x0, y0, z1), (x0, y0, z0)), sc, edge_color),
        # Right (+X)
        Face3D(((x1, y1, z0), (x1, y1, z1), (x1, y0, z1), (x1, y0, z0)), sc, edge_color),
        # Left (-X)
        Face3D(((x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)), sc, edge_color),
    ]
    if include_bottom:
        faces.append(
            Face3D(((x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)), sc, edge_color)
        )
    return faces


def frustum_faces(
    cx: float, cy: float,
    z0: float, z1: float,
    r0: float, r1: float,
    sides: int,
    color: tuple[int, int, int],
    top_color: tuple[int, int, int] | None = None,
    cap_top: bool = True,
    edge_color: tuple[int, int, int] | None = None,
) -> list[Face3D]:
    """Return outward-wound 3D frustum/cylinder/cone faces centered at (cx, cy)."""
    faces: list[Face3D] = []
    ring0: list[Vec3] = []
    ring1: list[Vec3] = []
    for i in range(sides):
        ang = 2.0 * math.pi * i / sides
        ca, sa = math.cos(ang), math.sin(ang)
        ring0.append((cx + r0 * ca, cy + r0 * sa, z0))
        ring1.append((cx + r1 * ca, cy + r1 * sa, z1))

    for i in range(sides):
        j = (i + 1) % sides
        if r1 <= 1e-4:
            faces.append(Face3D((ring0[i], ring0[j], (cx, cy, z1)), color, edge_color))
        else:
            faces.append(Face3D((ring0[i], ring0[j], ring1[j], ring1[i]), color, edge_color))

    if cap_top and r1 > 1e-4:
        faces.append(Face3D(tuple(ring1), top_color or color, edge_color))
    return faces


def sphere_faces(
    cx: float, cy: float, cz: float,
    radius: float,
    color: tuple[int, int, int],
    sides: int = 8,
) -> list[Face3D]:
    """Build a low-poly 3D UV-banded head sphere."""
    z_bot = cz - radius
    z_low = cz - radius * 0.45
    z_hi = cz + radius * 0.45
    z_top = cz + radius
    r_mid = radius * 0.88
    faces: list[Face3D] = []
    # Bottom cap cone -> mid band -> top cone
    faces.extend(frustum_faces(cx, cy, z_low, z_bot, r_mid, 0.0, sides, color, cap_top=False))
    # Swap winding for downward cone by reversing? Instead use two upward frustums:
    faces.clear()
    # Bottom band (r=0.35 -> r_mid)
    faces.extend(frustum_faces(cx, cy, z_bot, z_low, radius * 0.35, r_mid, sides, color, cap_top=False))
    faces.extend(frustum_faces(cx, cy, z_low, z_hi, r_mid, r_mid, sides, color, cap_top=False))
    faces.extend(frustum_faces(cx, cy, z_hi, z_top, r_mid, 0.0, sides, color, cap_top=False))
    return faces


# -- True 3D RPG Chess Piece Models ------------------------------------------
PIECE_THEMES = {
    "mage":     ((68, 126, 232), (240, 206, 98),  (68, 78, 108)),
    "warrior":  ((208, 72, 62),  (234, 194, 88),  (74, 82, 106)),
    "rogue":    ((96, 78, 134),  (222, 78, 108),  (62, 68, 92)),
    "ranger":   ((62, 154, 92),  (234, 198, 84),  (68, 80, 102)),
    "assassin": ((78, 82, 114),  (212, 74, 96),   (56, 62, 84)),
    "tank":     ((112, 142, 162),(234, 196, 86),  (74, 86, 108)),
    "dummy":    ((182, 132, 82), (218, 68, 62),   (92, 70, 52)),
    "monster":  ((144, 58, 52),  (242, 206, 74),  (92, 44, 44)),
}


def build_chess_piece_faces(
    cx: float,
    cy: float,
    cz: float,
    class_id: str,
    is_dummy: bool = False,
    is_monster: bool = False,
    scale: float = 1.0,
) -> list[Face3D]:
    """Build a complete 3D chess-piece model standing at world `(cx, cy, cz)`."""
    key = "dummy" if is_dummy else ("monster" if is_monster else class_id)
    body_col, accent_col, ped_col = PIECE_THEMES.get(key, PIECE_THEMES["mage"])
    s = scale
    faces: list[Face3D] = []

    # 3D octagonal chess pedestal
    faces.extend(frustum_faces(cx, cy, cz, cz + 0.10 * s, 0.36 * s, 0.34 * s, 8, ped_col))
    faces.extend(frustum_faces(cx, cy, cz + 0.10 * s, cz + 0.18 * s, 0.30 * s, 0.27 * s, 8, accent_col))

    if is_dummy:
        # 3D wooden post, torso prism, crossbar arms, target box, and wooden head
        faces.extend(box_faces(cx - 0.06 * s, cy - 0.06 * s, cz + 0.18 * s,
                               cx + 0.06 * s, cy + 0.06 * s, cz + 0.42 * s, (124, 84, 48)))
        faces.extend(box_faces(cx - 0.30 * s, cy - 0.05 * s, cz + 0.62 * s,
                               cx + 0.30 * s, cy + 0.05 * s, cz + 0.70 * s, (154, 108, 62)))
        faces.extend(frustum_faces(cx, cy, cz + 0.36 * s, cz + 0.76 * s, 0.21 * s, 0.19 * s, 8, body_col))
        # Red bullseye plate on front (+Y)
        faces.extend(box_faces(cx - 0.08 * s, cy + 0.17 * s, cz + 0.48 * s,
                               cx + 0.08 * s, cy + 0.23 * s, cz + 0.64 * s, accent_col))
        faces.extend(sphere_faces(cx, cy, cz + 0.90 * s, 0.14 * s, (206, 158, 104)))
        return faces

    if is_monster:
        # 3D Goblin Raider: armored body, spiked club, green head, pointed ears & glowing eyes
        faces.extend(frustum_faces(cx, cy, cz + 0.18 * s, cz + 0.66 * s, 0.25 * s, 0.18 * s, 8, body_col))
        faces.extend(frustum_faces(cx, cy, cz + 0.38 * s, cz + 0.44 * s, 0.23 * s, 0.22 * s, 8, accent_col, cap_top=False))
        # Spiked club on right (+X)
        faces.extend(box_faces(cx + 0.21 * s, cy - 0.04 * s, cz + 0.24 * s,
                               cx + 0.31 * s, cy + 0.06 * s, cz + 0.86 * s, (122, 82, 48)))
        faces.extend(box_faces(cx + 0.19 * s, cy - 0.06 * s, cz + 0.70 * s,
                               cx + 0.33 * s, cy + 0.08 * s, cz + 0.84 * s, (176, 184, 198)))
        # Goblin head + pointed ears + yellow eye dots
        g_col = (94, 168, 74)
        faces.extend(sphere_faces(cx, cy, cz + 0.82 * s, 0.16 * s, g_col))
        faces.extend(box_faces(cx - 0.28 * s, cy - 0.03 * s, cz + 0.80 * s,
                               cx - 0.14 * s, cy + 0.03 * s, cz + 0.88 * s, g_col))
        faces.extend(box_faces(cx + 0.14 * s, cy - 0.03 * s, cz + 0.80 * s,
                               cx + 0.28 * s, cy + 0.03 * s, cz + 0.88 * s, g_col))
        faces.extend(box_faces(cx - 0.08 * s, cy + 0.13 * s, cz + 0.81 * s,
                               cx - 0.03 * s, cy + 0.17 * s, cz + 0.85 * s, accent_col))
        faces.extend(box_faces(cx + 0.03 * s, cy + 0.13 * s, cz + 0.81 * s,
                               cx + 0.08 * s, cy + 0.17 * s, cz + 0.85 * s, accent_col))
        return faces

    # Player class 3D chess pieces
    faces.extend(frustum_faces(cx, cy, cz + 0.18 * s, cz + 0.70 * s, 0.24 * s, 0.16 * s, 8, body_col))
    faces.extend(frustum_faces(cx, cy, cz + 0.40 * s, cz + 0.46 * s, 0.21 * s, 0.20 * s, 8, accent_col, cap_top=False))
    faces.extend(sphere_faces(cx, cy, cz + 0.83 * s, 0.14 * s, (238, 198, 158)))

    if class_id == "mage":
        # Brim + pointed 3D wizard hat + glowing orb staff
        faces.extend(frustum_faces(cx, cy, cz + 0.90 * s, cz + 0.94 * s, 0.24 * s, 0.24 * s, 8, body_col))
        faces.extend(frustum_faces(cx, cy, cz + 0.94 * s, cz + 1.24 * s, 0.16 * s, 0.0, 8, body_col))
        faces.extend(box_faces(cx + 0.22 * s, cy - 0.03 * s, cz + 0.18 * s,
                               cx + 0.27 * s, cy + 0.03 * s, cz + 1.04 * s, (132, 92, 54)))
        faces.extend(sphere_faces(cx + 0.245 * s, cy, cz + 1.09 * s, 0.07 * s, (144, 218, 255)))
    elif class_id == "warrior":
        # Knight helm crest + broadsword
        faces.extend(box_faces(cx - 0.15 * s, cy - 0.14 * s, cz + 0.84 * s,
                               cx + 0.15 * s, cy + 0.14 * s, cz + 0.98 * s, (186, 194, 212)))
        faces.extend(box_faces(cx - 0.03 * s, cy - 0.12 * s, cz + 0.98 * s,
                               cx + 0.03 * s, cy + 0.12 * s, cz + 1.12 * s, accent_col))
        faces.extend(box_faces(cx + 0.22 * s, cy - 0.03 * s, cz + 0.34 * s,
                               cx + 0.29 * s, cy + 0.03 * s, cz + 1.08 * s, (212, 220, 234)))
        faces.extend(box_faces(cx + 0.17 * s, cy - 0.04 * s, cz + 0.34 * s,
                               cx + 0.34 * s, cy + 0.04 * s, cz + 0.39 * s, accent_col))
    elif class_id in ("rogue", "assassin"):
        # Pointed cowl + twin daggers
        faces.extend(frustum_faces(cx, cy, cz + 0.88 * s, cz + 1.12 * s, 0.17 * s, 0.03 * s, 8, body_col))
        faces.extend(box_faces(cx - 0.28 * s, cy - 0.02 * s, cz + 0.38 * s,
                               cx - 0.22 * s, cy + 0.04 * s, cz + 0.72 * s, (204, 212, 226)))
        faces.extend(box_faces(cx + 0.22 * s, cy - 0.02 * s, cz + 0.38 * s,
                               cx + 0.28 * s, cy + 0.04 * s, cz + 0.72 * s, (204, 212, 226)))
    elif class_id == "ranger":
        # Hunter cap + quiver + 3D bow arc
        faces.extend(frustum_faces(cx, cy, cz + 0.90 * s, cz + 1.10 * s, 0.17 * s, 0.02 * s, 8, body_col))
        faces.extend(box_faces(cx - 0.24 * s, cy - 0.12 * s, cz + 0.42 * s,
                               cx - 0.14 * s, cy - 0.02 * s, cz + 0.78 * s, (124, 82, 48)))
        faces.extend(box_faces(cx + 0.22 * s, cy - 0.04 * s, cz + 0.30 * s,
                               cx + 0.29 * s, cy + 0.04 * s, cz + 0.92 * s, (158, 108, 58)))
    elif class_id == "tank":
        # Rook battlement crown + 3D tower shield
        faces.extend(frustum_faces(cx, cy, cz + 0.92 * s, cz + 1.08 * s, 0.17 * s, 0.17 * s, 8, (186, 198, 214)))
        faces.extend(box_faces(cx - 0.30 * s, cy - 0.08 * s, cz + 0.24 * s,
                               cx - 0.18 * s, cy + 0.18 * s, cz + 0.74 * s, (132, 162, 186), accent_col))
    return faces
