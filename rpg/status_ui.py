"""In-game Parchment Menu & Status Window UI (JRPG scroll aesthetic).

Features:
- Two linked parchment screens styled over the dimmed live town/battle map:
  1. Party Menu Overview (`view_mode == "menu"`): Left icon sidebar (`Status`,
     `Affinities`, `Skills`, `Formation`, play clock & Stat Points) alongside
     standing party portraits with Exp%, Lv, green HP bar, cyan Class Pool bar,
     and Vanguard / Rearguard role tags.
  2. Detailed Status Screen (`view_mode == "detail"`): Left standing portrait
     with bottom Lv/HP/Pool overlay card; `[1] Stats` featuring warm brown stat
     bars with icons + `[+]` point allocation, hexagonal spider radar web chart,
     right-hand `Affinity Ranks`, and bottom `Combat Params` with center mini sprite;
     plus `[2] Affinities` and `[3] Skills` tabs.
"""
from __future__ import annotations

import math

import pygame

from .player import Player
from .settings import VIEW_H, VIEW_W
from .sprites import CLASS_COLORS, PlayerSprites
from .status import (
    MAX_LEVEL,
    AffinityEntry,
    CharacterSheet,
    SkillEntry,
    StatEntry,
    format_percent,
)

TABS = ("Stats", "Affinities", "Skills")
MENU_ITEMS = ("Status", "Formation", "Close")

# Shared palette (kept exported for battle_ui.py & menus.py)
BG_OVERLAY = (6, 8, 12, 162)
PANEL_BG = (22, 26, 38)
PANEL_INNER = (30, 36, 52)
CARD_BG = (17, 21, 31)
ROW_HOVER = (42, 52, 76)
BORDER_OUTER = (112, 132, 174)
BORDER_INNER = (54, 66, 94)
TEXT_PRIMARY = (238, 242, 250)
TEXT_MUTED = (156, 168, 194)
TEXT_DIM = (112, 124, 148)
GOLD_ACCENT = (248, 206, 78)
ACCENT_BLUE = (96, 174, 246)
ACCENT_GREEN = (94, 204, 128)
ACCENT_AMBER = (240, 178, 72)
ACCENT_RED = (228, 96, 96)
ACCENT_PURPLE = (182, 124, 242)

# Parchment & sepia ink palette
PARCHMENT_LIGHT = (240, 228, 204)
PARCHMENT_MID = (228, 210, 180)
PARCHMENT_EDGE = (196, 168, 134)
INK_DARK = (46, 30, 20)
INK_MID = (92, 66, 46)
INK_MUTED = (126, 98, 72)
SEP_BORDER = (112, 78, 52)
BAR_BROWN = (154, 90, 40)
BAR_BROWN_HI = (188, 118, 56)
BAR_TRACK = (176, 166, 150)
HP_GREEN = (74, 204, 72)
POOL_CYAN = (64, 194, 232)
EXP_AMBER = (224, 154, 58)
VANGUARD_COL = (186, 62, 46)
REARGUARD_COL = (92, 178, 56)

STAT_BAR_COLORS = {
    "hp": (86, 196, 114),
    "might": (228, 112, 86),
    "agility": (94, 208, 174),
    "defence": (132, 168, 224),
    "luck": (246, 208, 92),
    "mana": (82, 168, 244),
    "rage": (228, 94, 72),
    "stealth": (156, 108, 214),
    "focus": (118, 212, 196),
    "aura": (236, 198, 92),
}

RANK_COLORS = {
    "F": (108, 92, 78),
    "E": (76, 86, 102),
    "D": (46, 138, 78),
    "C": (48, 110, 188),
    "B": (128, 66, 178),
    "A": (196, 108, 32),
    "S": (196, 146, 24),
}

_PARCHMENT_CACHE: dict[tuple[int, int, bool], pygame.Surface] = {}
_PORTRAIT_CACHE: dict[tuple[int, int, str, str], pygame.Surface] = {}


def _serif_font(size: int, italic: bool = False, bold: bool = False) -> pygame.font.Font:
    for name in ("georgia", "timesnewroman", "palatinolinotype", "garamond"):
        path = pygame.font.match_font(name, bold=bold, italic=italic)
        if path:
            return pygame.font.Font(path, size)
    f = pygame.font.Font(None, size)
    f.set_italic(italic)
    f.set_bold(bold)
    return f


def _draw_shadow_text(
    surface: pygame.Surface,
    font: pygame.font.Font,
    text: str,
    pos: tuple[int, int],
    color: tuple[int, int, int] = (246, 242, 234),
    shadow: tuple[int, int, int] = (22, 16, 12),
) -> pygame.Surface:
    sh = font.render(text, True, shadow)
    fg = font.render(text, True, color)
    surface.blit(sh, (pos[0] + 1, pos[1] + 2))
    surface.blit(fg, pos)
    return fg


def build_parchment_surface(w: int, h: int, crest: bool = True) -> pygame.Surface:
    """Create and cache an aged parchment scroll texture with soft vignette & watermark."""
    key = (w, h, crest)
    cached = _PARCHMENT_CACHE.get(key)
    if cached is not None:
        return cached

    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    surf.fill(PARCHMENT_LIGHT)

    # Smooth warm parchment edge vignette (drawn on alpha layer then blitted)
    vig = pygame.Surface((w, h), pygame.SRCALPHA)
    for i in range(18):
        alpha = int(10 + (17 - i) * 3.2)
        pygame.draw.rect(vig, (*PARCHMENT_EDGE, alpha), pygame.Rect(i, i, w - 2 * i, h - 2 * i), 1)
    surf.blit(vig, (0, 0))

    # Subtle tea-stain clouds on right/center-right
    stain_surf = pygame.Surface((w, h), pygame.SRCALPHA)
    for cx, cy, rx, ry, a in (
        (int(w * 0.72), int(h * 0.48), int(w * 0.28), int(h * 0.36), 44),
        (int(w * 0.84), int(h * 0.26), int(w * 0.18), int(h * 0.22), 34),
        (int(w * 0.56), int(h * 0.72), int(w * 0.22), int(h * 0.22), 30),
        (int(w * 0.28), int(h * 0.20), int(w * 0.14), int(h * 0.12), 20),
    ):
        pygame.draw.ellipse(stain_surf, (176, 138, 96, a), (cx - rx, cy - ry, rx * 2, ry * 2))

    # Faint vintage dragon/compass watermark crest on parchment
    if crest:
        cx, cy = int(w * 0.62), int(h * 0.50)
        wm = (166, 132, 96, 48)
        pygame.draw.circle(stain_surf, wm, (cx, cy), min(w, h) // 3, 6)
        pygame.draw.circle(stain_surf, wm, (cx, cy), min(w, h) // 5, 3)
        for ang_deg in range(0, 360, 45):
            rad = math.radians(ang_deg)
            r_in = min(w, h) // 7
            r_out = int(min(w, h) * 0.36)
            pts = [
                (cx + r_in * math.cos(rad - 0.18), cy + r_in * math.sin(rad - 0.18)),
                (cx + r_out * math.cos(rad), cy + r_out * math.sin(rad)),
                (cx + r_in * math.cos(rad + 0.18), cy + r_in * math.sin(rad + 0.18)),
            ]
            pygame.draw.polygon(stain_surf, wm, pts)

    surf.blit(stain_surf, (0, 0))
    pygame.draw.rect(surf, SEP_BORDER, surf.get_rect(), 2, border_radius=4)
    pygame.draw.rect(surf, (162, 126, 92), surf.get_rect().inflate(-4, -4), 1, border_radius=3)
    _PARCHMENT_CACHE[key] = surf
    return surf


def build_hero_portrait(w: int, h: int, class_id: str, gender: str = "male") -> pygame.Surface:
    """Render an illustrated JRPG-style standing character portrait sized `(w, h)`."""
    key = (w, h, class_id, gender)
    cached = _PORTRAIT_CACHE.get(key)
    if cached is not None:
        return cached

    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    tunic, tunic_dark, accent = CLASS_COLORS.get(class_id, CLASS_COLORS["mage"])
    tunic_hi = tuple(min(255, c + 36) for c in tunic)
    skin = (246, 206, 174)
    skin_sh = (222, 174, 140)
    outline = (42, 28, 22)

    hair_palette = {
        ("mage", "male"):     ((216, 118, 48), (168, 78, 28)),
        ("mage", "female"):   ((212, 122, 54), (162, 82, 30)),
        ("warrior", "male"):  ((184, 58, 46),  (134, 36, 28)),
        ("warrior", "female"):((206, 98, 52),  (154, 62, 30)),
        ("rogue", "male"):    ((74, 64, 102),  (48, 40, 72)),
        ("rogue", "female"):  ((122, 76, 148), (82, 48, 106)),
        ("ranger", "male"):   ((92, 128, 62),  (58, 86, 38)),
        ("ranger", "female"): ((192, 134, 64), (144, 92, 38)),
        ("assassin", "male"): ((56, 60, 82),   (36, 38, 56)),
        ("tank", "male"):     ((126, 138, 152),(86, 96, 112)),
    }
    hair, hair_sh = hair_palette.get((class_id, gender), ((198, 112, 52), (148, 74, 30)))

    cx = w // 2
    s = min(w / 110.0, h / 260.0)

    def px(dx: float) -> int:
        return int(round(cx + dx * s))

    def py(dy: float) -> int:
        return int(round(12 + dy * s))

    def sc(v: float) -> int:
        return max(1, int(round(v * s)))

    # Soft aura/cast shadow behind hero
    pygame.draw.ellipse(surf, (140, 108, 78, 44), (px(-42), py(18), sc(84), sc(220)))

    # Cloak / long back hair
    if class_id in ("mage", "rogue", "ranger"):
        cloak_pts = [
            (px(-22), py(66)), (px(22), py(66)),
            (px(36), py(212)), (px(-36), py(212)),
        ]
        pygame.draw.polygon(surf, tunic_dark, cloak_pts)
        pygame.draw.polygon(surf, outline, cloak_pts, 1)
    if gender == "female":
        back_hair = [
            (px(-18), py(26)), (px(18), py(26)),
            (px(26), py(108)), (px(-26), py(108)),
        ]
        pygame.draw.polygon(surf, hair_sh, back_hair)

    # Weapon behind/beside silhouette
    if class_id == "mage":
        pygame.draw.line(surf, (118, 78, 42), (px(32), py(28)), (px(28), py(235)), max(2, sc(4)))
        pygame.draw.circle(surf, accent, (px(32), py(22)), sc(9))
        pygame.draw.circle(surf, (240, 250, 255), (px(30), py(20)), sc(4))
        pygame.draw.circle(surf, outline, (px(32), py(22)), sc(9), 1)
    elif class_id in ("warrior", "tank"):
        blade = [(px(22), py(18)), (px(34), py(14)), (px(28), py(118)), (px(18), py(118))]
        pygame.draw.polygon(surf, (206, 216, 228), blade)
        pygame.draw.polygon(surf, outline, blade, 1)
        pygame.draw.rect(surf, accent, (px(12), py(114), sc(22), sc(6)), border_radius=2)
    elif class_id == "ranger":
        pygame.draw.arc(surf, (132, 82, 42), (px(18), py(30), sc(26), sc(136)), -1.35, 1.35, max(2, sc(4)))
        pygame.draw.line(surf, (220, 212, 198), (px(31), py(32)), (px(31), py(164)), 1)
    elif class_id in ("rogue", "assassin"):
        d1 = [(px(-32), py(116)), (px(-24), py(116)), (px(-38), py(154))]
        d2 = [(px(24), py(116)), (px(32), py(116)), (px(38), py(154))]
        pygame.draw.polygon(surf, (206, 214, 226), d1)
        pygame.draw.polygon(surf, (206, 214, 226), d2)

    # Legs / boots
    for lx in (-16, 4):
        pygame.draw.rect(surf, (52, 58, 86), (px(lx), py(142), sc(13), sc(68)), border_radius=3)
        pygame.draw.rect(surf, (78, 52, 36), (px(lx - 1), py(194), sc(15), sc(42)), border_radius=3)
        pygame.draw.rect(surf, outline, (px(lx - 1), py(194), sc(15), sc(42)), 1, border_radius=3)

    # Torso & class outfit
    torso = [(px(-22), py(62)), (px(22), py(62)), (px(17), py(144)), (px(-17), py(144))]
    pygame.draw.polygon(surf, tunic, torso)
    pygame.draw.polygon(surf, tunic_hi, [(px(-16), py(64)), (px(6), py(64)), (px(4), py(132)), (px(-14), py(132))])
    pygame.draw.polygon(surf, outline, torso, 1)

    # Belt / cross-strap / armor shoulder
    pygame.draw.line(surf, (108, 72, 42), (px(-18), py(64)), (px(18), py(128)), max(2, sc(5)))
    pygame.draw.rect(surf, accent, (px(-18), py(128), sc(36), sc(7)), border_radius=2)
    pygame.draw.rect(surf, (132, 92, 54), (px(-28), py(60), sc(14), sc(14)), border_radius=5)
    pygame.draw.rect(surf, accent, (px(-28), py(60), sc(14), sc(14)), 1, border_radius=5)

    # Arms & hands
    pygame.draw.polygon(surf, skin, [(px(-26), py(72)), (px(-18), py(72)), (px(-24), py(126)), (px(-32), py(126))])
    pygame.draw.polygon(surf, skin, [(px(18), py(72)), (px(26), py(72)), (px(32), py(126)), (px(24), py(126))])
    pygame.draw.rect(surf, tunic_dark, (px(-33), py(104), sc(11), sc(24)), border_radius=3)
    pygame.draw.rect(surf, tunic_dark, (px(22), py(104), sc(11), sc(24)), border_radius=3)

    # Neck & head
    pygame.draw.rect(surf, skin_sh, (px(-6), py(48), sc(12), sc(16)))
    pygame.draw.ellipse(surf, skin, (px(-16), py(16), sc(32), sc(38)))
    pygame.draw.ellipse(surf, outline, (px(-16), py(16), sc(32), sc(38)), 1)

    # Anime eyes & subtle smile
    eye_col = accent if class_id != "tank" else (82, 152, 212)
    for ex in (-7, 7):
        pygame.draw.ellipse(surf, (250, 250, 252), (px(ex - 4), py(32), sc(8), sc(7)))
        pygame.draw.circle(surf, eye_col, (px(ex), py(36)), max(1, sc(2.6)))
        pygame.draw.circle(surf, outline, (px(ex), py(36)), max(1, sc(1.3)))
        pygame.draw.line(surf, outline, (px(ex - 4), py(31)), (px(ex + 4), py(31)), max(1, sc(1.5)))
    pygame.draw.line(surf, (166, 102, 86), (px(-3), py(45)), (px(3), py(45)), 1)

    # Hair crown & bangs
    crown = [(px(-19), py(28)), (px(-14), py(8)), (px(0), py(4)), (px(14), py(8)), (px(19), py(28)),
             (px(10), py(22)), (px(2), py(30)), (px(-6), py(22)), (px(-12), py(30))]
    pygame.draw.polygon(surf, hair, crown)
    pygame.draw.polygon(surf, hair_sh, [(px(-16), py(16)), (px(0), py(6)), (px(14), py(14)), (px(0), py(18))])
    pygame.draw.polygon(surf, outline, crown, 1)

    _PORTRAIT_CACHE[key] = surf
    return surf


def _draw_mini_icon(surface: pygame.Surface, kind: str, x: int, y: int, col: tuple[int, int, int]) -> None:
    """Draw a tiny crisp 12x12 hand-crafted RPG icon at `(x, y)`."""
    cx, cy = x + 6, y + 6
    if kind in ("hp", "heart"):
        pygame.draw.circle(surface, (186, 56, 56), (cx - 2, cy - 1), 3)
        pygame.draw.circle(surface, (186, 56, 56), (cx + 2, cy - 1), 3)
        pygame.draw.polygon(surface, (186, 56, 56), [(cx - 5, cy), (cx + 5, cy), (cx, cy + 5)])
    elif kind in ("might", "atk"):
        pygame.draw.line(surface, (148, 78, 36), (cx - 4, cy + 4), (cx + 4, cy - 4), 2)
        pygame.draw.polygon(surface, (192, 198, 210), [(cx + 1, cy - 5), (cx + 5, cy - 5), (cx + 5, cy - 1)])
    elif kind in ("agility", "move"):
        pygame.draw.polygon(surface, (52, 146, 128), [(cx - 4, cy + 2), (cx + 4, cy - 4), (cx + 2, cy + 4)])
    elif kind in ("defence", "def"):
        pts = [(cx - 4, cy - 4), (cx + 4, cy - 4), (cx + 4, cy + 1), (cx, cy + 5), (cx - 4, cy + 1)]
        pygame.draw.polygon(surface, (96, 122, 162), pts)
        pygame.draw.polygon(surface, INK_DARK, pts, 1)
    elif kind in ("luck", "crit"):
        pygame.draw.polygon(surface, (218, 166, 42), [(cx, cy - 5), (cx + 2, cy - 1), (cx + 5, cy),
                                                       (cx + 2, cy + 1), (cx, cy + 5), (cx - 2, cy + 1),
                                                       (cx - 5, cy), (cx - 2, cy - 1)])
    elif kind in ("clock",):
        pygame.draw.circle(surface, INK_MID, (cx, cy), 5, 1)
        pygame.draw.line(surface, INK_DARK, (cx, cy), (cx, cy - 3), 1)
        pygame.draw.line(surface, INK_DARK, (cx, cy), (cx + 3, cy), 1)
    elif kind in ("points",):
        pygame.draw.circle(surface, GOLD_ACCENT, (cx, cy), 5)
        pygame.draw.circle(surface, INK_DARK, (cx, cy), 5, 1)
    else:
        pygame.draw.circle(surface, col, (cx, cy), 4)
        pygame.draw.circle(surface, INK_DARK, (cx, cy), 4, 1)


def draw_rank_badge(
    surface: pygame.Surface,
    font: pygame.font.Font,
    pos: tuple[int, int],
    rank: str,
    proficiency: float | None = None,
    right_align: bool = False,
    dimmed: bool = False,
    on_parchment: bool = False,
) -> int:
    """Draw a compact Rank pill (`F..S`) with optional proficiency %, returning pixel width."""
    rk = rank.upper()
    col = (TEXT_DIM if not on_parchment else INK_MUTED) if dimmed else RANK_COLORS.get(rk, TEXT_PRIMARY)
    label = f"{rk} Rank" if proficiency is None else f"{rk} ({format_percent(proficiency)})"
    txt_surf = font.render(label, True, col)
    pad_x = 5
    w = txt_surf.get_width() + pad_x * 2
    h = txt_surf.get_height() + 3
    x = pos[0] - w if right_align else pos[0]
    y = pos[1] - 1
    rect = pygame.Rect(x, y, w, h)
    bg = (244, 234, 216) if on_parchment else (20, 26, 38)
    pygame.draw.rect(surface, bg, rect, border_radius=4)
    pygame.draw.rect(surface, col, rect, 1, border_radius=4)
    surface.blit(txt_surf, (rect.x + pad_x, rect.y + 2))
    return w


def _truncate(font: pygame.font.Font, text: str, max_width: int) -> str:
    if font.size(text)[0] <= max_width:
        return text
    ellipsis = "..."
    while text and font.size(text + ellipsis)[0] > max_width:
        text = text[:-1]
    return text + ellipsis


class StatusWindow:
    """Parchment JRPG Party Menu & Detailed Status Screen."""

    PANEL_RECT = pygame.Rect(22, 46, VIEW_W - 44, 396)   # 596 x 396 parchment sheet
    MENU_RECT = pygame.Rect(30, 48, VIEW_W - 60, 390)    # 580 x 390 menu parchment sheet
    CLOSE_RECT = pygame.Rect(VIEW_W - 48, 12, 24, 22)

    def __init__(self) -> None:
        self.is_open = False
        self.view_mode = "menu"         # "menu" -> "detail" ("Status" containing Stats/Affinities/Skills tabs)
        self.active_tab = 0             # 0=Stats, 1=Affinities, 2=Skills
        self.selected_index = 0
        self.menu_selected_idx = 0      # index inside MENU_ITEMS
        self.hero_index = 0             # index inside party roster
        self.scroll_offset = 0

        self._font_title = _serif_font(28, italic=True, bold=True)
        self._font_heading = _serif_font(19, italic=True, bold=True)
        self._font_name = _serif_font(21, italic=True, bold=True)
        self._font_lg = pygame.font.Font(None, 24)
        self._font_md = pygame.font.Font(None, 19)
        self._font_sm = pygame.font.Font(None, 16)

        self._tab_rects: list[pygame.Rect] = []
        self._row_rects: list[pygame.Rect] = []
        self._plus_rects: list[tuple[str, pygame.Rect]] = []
        self._menu_item_rects: list[pygame.Rect] = []
        self._hero_card_rects: list[pygame.Rect] = []
        self._hero_prev_rect = pygame.Rect(0, 0, 0, 0)
        self._hero_next_rect = pygame.Rect(0, 0, 0, 0)
        self._menu_btn_rect = pygame.Rect(0, 0, 0, 0)

    def toggle(self, view_mode: str = "menu") -> bool:
        if self.is_open and self.view_mode == view_mode:
            self.close()
        else:
            self.open(view_mode=view_mode)
        return self.is_open

    def open(self, view_mode: str = "menu") -> None:
        self.is_open = True
        self.view_mode = view_mode
        self.selected_index = 0
        self.scroll_offset = 0

    def close(self) -> None:
        self.is_open = False

    def set_tab(self, tab_index: int) -> None:
        self.active_tab = tab_index % len(TABS)
        self.selected_index = 0
        self.scroll_offset = 0

    def _active_sheet(self, fallback: CharacterSheet, roster: list[CharacterSheet] | None) -> CharacterSheet:
        if roster:
            return roster[self.hero_index % len(roster)]
        return fallback

    def _item_count(self, status: CharacterSheet) -> int:
        if self.active_tab == 0:
            return len(status.visible_stats())
        if self.active_tab == 1:
            return len(status.visible_affinities())
        return len(status.skills)

    def _visible_rows(self) -> int:
        if self.active_tab == 0:
            return 8
        return 6

    def _move_selection(self, delta: int, status: CharacterSheet) -> None:
        if self.view_mode == "menu":
            self.menu_selected_idx = (self.menu_selected_idx + delta) % len(MENU_ITEMS)
            return
        count = self._item_count(status)
        if count <= 0:
            self.selected_index = 0
            return
        self.selected_index = (self.selected_index + delta) % count
        visible = self._visible_rows()
        if self.selected_index < self.scroll_offset:
            self.scroll_offset = self.selected_index
        elif self.selected_index >= self.scroll_offset + visible:
            self.scroll_offset = self.selected_index - visible + 1

    def _allocate_selected(self, status: CharacterSheet) -> bool:
        if self.view_mode != "detail" or self.active_tab != 0:
            return False
        stats = status.visible_stats()
        if 0 <= self.selected_index < len(stats):
            return status.allocate_stat_point(stats[self.selected_index].id, 1)
        return False

    def _activate_menu_item(self, idx: int, roster: list[CharacterSheet] | None) -> None:
        item = MENU_ITEMS[idx]
        if item == "Status":
            self.view_mode = "detail"
            self.set_tab(0)
        elif item == "Formation":
            if roster:
                self.hero_index = (self.hero_index + 1) % len(roster)
        elif item == "Close":
            self.close()

    def handle_event(
        self,
        event: pygame.event.Event,
        status: CharacterSheet,
        roster: list[CharacterSheet] | None = None,
    ) -> bool:
        """Process input while open. Returns True if the event was consumed."""
        if not self.is_open:
            return False

        cur_sheet = self._active_sheet(status, roster)

        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_TAB, pygame.K_c):
                self.close()
                return True
            if event.key == pygame.K_ESCAPE:
                if self.view_mode == "detail":
                    self.view_mode = "menu"
                else:
                    self.close()
                return True
            if event.key == pygame.K_m:
                self.view_mode = "menu" if self.view_mode == "detail" else "detail"
                return True
            if event.key == pygame.K_q and roster:
                self.hero_index = (self.hero_index - 1) % len(roster)
                return True
            if event.key == pygame.K_e and roster:
                self.hero_index = (self.hero_index + 1) % len(roster)
                return True

            if self.view_mode == "menu":
                if event.key in (pygame.K_UP, pygame.K_w):
                    self._move_selection(-1, cur_sheet)
                elif event.key in (pygame.K_DOWN, pygame.K_s):
                    self._move_selection(1, cur_sheet)
                elif event.key in (pygame.K_LEFT, pygame.K_a) and roster:
                    self.hero_index = (self.hero_index - 1) % len(roster)
                elif event.key in (pygame.K_RIGHT, pygame.K_d) and roster:
                    self.hero_index = (self.hero_index + 1) % len(roster)
                elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
                    self._activate_menu_item(self.menu_selected_idx, roster)
                return True

            # Detail view controls
            if event.key in (pygame.K_LEFT, pygame.K_a):
                self.set_tab(self.active_tab - 1)
                return True
            if event.key in (pygame.K_RIGHT, pygame.K_d):
                self.set_tab(self.active_tab + 1)
                return True
            if event.key in (pygame.K_UP, pygame.K_w):
                self._move_selection(-1, cur_sheet)
                return True
            if event.key in (pygame.K_DOWN, pygame.K_s):
                self._move_selection(1, cur_sheet)
                return True
            if event.key in (pygame.K_1, pygame.K_2, pygame.K_3):
                self.set_tab(event.key - pygame.K_1)
                return True
            if event.key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS):
                self._allocate_selected(cur_sheet)
                return True
            return True

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            if self.CLOSE_RECT.collidepoint(pos):
                self.close()
                return True

            if self.view_mode == "menu":
                if not self.MENU_RECT.collidepoint(pos):
                    self.close()
                    return True
                for i, rect in enumerate(self._menu_item_rects):
                    if rect.collidepoint(pos):
                        self.menu_selected_idx = i
                        self._activate_menu_item(i, roster)
                        return True
                for i, rect in enumerate(self._hero_card_rects):
                    if rect.collidepoint(pos) and roster:
                        self.hero_index = i
                        self.view_mode = "detail"
                        self.set_tab(0)
                        return True
                return True

            if not self.PANEL_RECT.collidepoint(pos):
                if self._menu_btn_rect.collidepoint(pos):
                    self.view_mode = "menu"
                    return True
                if self._hero_prev_rect.collidepoint(pos) and roster:
                    self.hero_index = (self.hero_index - 1) % len(roster)
                    return True
                if self._hero_next_rect.collidepoint(pos) and roster:
                    self.hero_index = (self.hero_index + 1) % len(roster)
                    return True
                for i, rect in enumerate(self._tab_rects):
                    if rect.collidepoint(pos):
                        self.set_tab(i)
                        return True
                self.close()
                return True

            for i, rect in enumerate(self._tab_rects):
                if rect.collidepoint(pos):
                    self.set_tab(i)
                    return True
            for sid, rect in self._plus_rects:
                if rect.collidepoint(pos):
                    cur_sheet.allocate_stat_point(sid, 1)
                    return True
            for idx, rect in enumerate(self._row_rects):
                if rect.collidepoint(pos):
                    self.selected_index = self.scroll_offset + idx
                    return True
            return True

        if event.type == pygame.MOUSEWHEEL:
            self._move_selection(-event.y, cur_sheet)
            return True

        return False

    # -- rendering -----------------------------------------------------------
    def draw(
        self,
        surface: pygame.Surface,
        player: Player,
        sprites: PlayerSprites,
        world_name: str,
        roster: list[CharacterSheet] | None = None,
        play_time: float = 0.0,
    ) -> None:
        if not self.is_open:
            return

        overlay = pygame.Surface((VIEW_W, VIEW_H), pygame.SRCALPHA)
        overlay.fill(BG_OVERLAY)
        surface.blit(overlay, (0, 0))

        # Top & Bottom dark vignette bands
        top_band = pygame.Surface((VIEW_W, 44), pygame.SRCALPHA)
        top_band.fill((0, 0, 0, 128))
        surface.blit(top_band, (0, 0))
        bot_band = pygame.Surface((VIEW_W, 34), pygame.SRCALPHA)
        bot_band.fill((0, 0, 0, 148))
        surface.blit(bot_band, (0, VIEW_H - 34))

        if self.view_mode == "menu":
            party = roster or [player.status]
            self._draw_party_menu(surface, party, world_name, play_time)
            return

        status = self._active_sheet(player.status, roster)
        self._draw_status_detail(surface, player, status, sprites, world_name, roster)

    # -- Image 1: Party Menu View --------------------------------------------
    def _draw_party_menu(
        self,
        surface: pygame.Surface,
        party: list[CharacterSheet],
        world_name: str,
        play_time: float,
    ) -> None:
        _draw_shadow_text(surface, self._font_title, "Menu", (32, 8))
        area_s = self._font_heading.render(world_name, True, (242, 236, 224))
        _draw_shadow_text(surface, self._font_heading, world_name, (VIEW_W - 58 - area_s.get_width(), 13))
        self._draw_close_x(surface)

        r = self.MENU_RECT
        surface.blit(build_parchment_surface(r.width, r.height, crest=True), r.topleft)

        # Left navigation sidebar
        side_x = r.left + 8
        side_w = 114
        pygame.draw.line(surface, (164, 134, 102), (side_x + side_w + 4, r.top + 10), (side_x + side_w + 4, r.bottom - 10), 1)

        self._menu_item_rects = []
        icons = ("luck", "move", "def")
        for i, label in enumerate(MENU_ITEMS):
            item_r = pygame.Rect(side_x, r.top + 14 + i * 34, side_w, 28)
            self._menu_item_rects.append(item_r)
            sel = (i == self.menu_selected_idx)
            if sel:
                pill = pygame.Surface(item_r.size, pygame.SRCALPHA)
                pill.fill((252, 248, 240, 235))
                surface.blit(pill, item_r.topleft)
                pygame.draw.rect(surface, (182, 152, 118), item_r, 1, border_radius=4)
            _draw_mini_icon(surface, icons[i], item_r.x + 8, item_r.y + 8, INK_DARK)
            lbl = self._font_md.render(label, True, INK_DARK if sel else INK_MID)
            surface.blit(lbl, (item_r.right - lbl.get_width() - 8, item_r.y + 7))

        # Bottom of sidebar: clock & unspent Stat Points
        total_pts = sum(u.stat_points for u in party)
        lead_lv = party[self.hero_index % len(party)].level
        mins, secs = divmod(int(play_time), 60)
        hrs, mins = divmod(mins, 60)
        clock_str = f"{hrs:02d}:{mins:02d}:{secs:02d}"
        by = r.bottom - 52
        _draw_mini_icon(surface, "clock", side_x + 90, by, INK_MID)
        t_surf = self._font_sm.render(clock_str, True, INK_DARK)
        surface.blit(t_surf, (side_x + 84 - t_surf.get_width(), by + 1))

        pts_str = f"Lv{lead_lv}  +{total_pts} Pts"
        _draw_mini_icon(surface, "points", side_x + 90, by + 22, GOLD_ACCENT)
        p_surf = self._font_sm.render(pts_str, True, INK_DARK)
        surface.blit(p_surf, (side_x + 84 - p_surf.get_width(), by + 23))

        # Right side: up to 4 party portraits with bottom translucent Stat cards
        self._hero_card_rects = []
        area_x = side_x + side_w + 12
        area_w = r.right - area_x - 10
        cols = min(4, max(1, len(party)))
        col_w = area_w // cols

        for idx, member in enumerate(party[:4]):
            card_r = pygame.Rect(area_x + idx * col_w + 2, r.top + 10, col_w - 6, r.height - 20)
            self._hero_card_rects.append(card_r)
            is_sel = (idx == self.hero_index % len(party))
            if is_sel:
                pygame.draw.rect(surface, (186, 146, 98), card_r, 1, border_radius=4)

            portrait = build_hero_portrait(card_r.width - 4, card_r.height - 28, member.class_id, member.gender)
            surface.blit(portrait, (card_r.x + 2, card_r.y + 4))

            self._draw_portrait_stat_box(
                surface,
                pygame.Rect(card_r.x + 4, card_r.bottom - 104, card_r.width - 8, 98),
                member,
                show_role_tag=True,
            )

        # Bottom dark footer
        foot_l = self._font_sm.render("[Arrows] Select   [Enter] Status   [Esc] Close", True, TEXT_PRIMARY)
        foot_r = self._font_sm.render("Check party parameters.", True, TEXT_MUTED)
        surface.blit(foot_l, (28, VIEW_H - 24))
        surface.blit(foot_r, (VIEW_W - 28 - foot_r.get_width(), VIEW_H - 24))

    def _draw_portrait_stat_box(
        self,
        surface: pygame.Surface,
        box: pygame.Rect,
        member: CharacterSheet,
        show_role_tag: bool = False,
    ) -> None:
        # Dark translucent gradient overlay card at legs of portrait
        bg = pygame.Surface(box.size, pygame.SRCALPHA)
        bg.fill((18, 22, 32, 188))
        surface.blit(bg, box.topleft)
        pygame.draw.rect(surface, (82, 92, 118), box, 1, border_radius=3)

        # Italic white name overlapping top edge of dark card
        _draw_shadow_text(surface, self._font_name, member.name, (box.x + 6, box.y - 16))

        # Exp % + amber bar
        exp_pct = int(round(member.xp_ratio * 100)) if member.level < MAX_LEVEL else 100
        exp_txt = self._font_sm.render(f"{exp_pct}% Exp.", True, (226, 220, 206))
        surface.blit(exp_txt, (box.right - exp_txt.get_width() - 6, box.y + 5))
        eb = pygame.Rect(box.x + 6, box.y + 18, box.width - 12, 3)
        pygame.draw.rect(surface, (42, 46, 58), eb)
        if member.xp_ratio > 0:
            pygame.draw.rect(surface, EXP_AMBER, (eb.x, eb.y, max(2, int(eb.width * member.xp_ratio)), 3))

        # Lv X
        _draw_shadow_text(surface, self._font_heading, f"Lv {member.level}", (box.x + 6, box.y + 22))
        if member.stat_points > 0:
            pt_s = self._font_sm.render(f"+{member.stat_points}pt", True, GOLD_ACCENT)
            surface.blit(pt_s, (box.right - pt_s.get_width() - 6, box.y + 26))

        # HP green bar + cur/max
        hp = member.get_stat("hp")
        hp_cur = int(hp.current_units or 0) if hp else 0
        hp_max = int(hp.capacity_units) if hp else 1
        surface.blit(self._font_sm.render("HP", True, GOLD_ACCENT), (box.x + 6, box.y + 45))
        hp_num = self._font_sm.render(f"{hp_cur}/{hp_max}", True, TEXT_PRIMARY)
        surface.blit(hp_num, (box.right - hp_num.get_width() - 6, box.y + 44))
        hb = pygame.Rect(box.x + 6, box.y + 58, box.width - 12, 4)
        pygame.draw.rect(surface, (30, 42, 34), hb)
        if hp and hp.pool_ratio > 0:
            pygame.draw.rect(surface, HP_GREEN, (hb.x, hb.y, max(2, int(hb.width * hp.pool_ratio)), 4))

        # Class resource cyan bar + cur/max
        cstat = member.class_stats[0] if member.class_stats else None
        if cstat:
            c_cur = int(cstat.current_units or 0)
            c_max = int(cstat.capacity_units)
            short_c = cstat.name[:7]
            surface.blit(self._font_sm.render(short_c, True, GOLD_ACCENT), (box.x + 6, box.y + 64))
            c_num = self._font_sm.render(f"{c_cur}/{c_max}", True, TEXT_PRIMARY)
            surface.blit(c_num, (box.right - c_num.get_width() - 6, box.y + 63))
            cb = pygame.Rect(box.x + 6, box.y + 77, box.width - 12, 4)
            pygame.draw.rect(surface, (24, 38, 48), cb)
            if cstat.pool_ratio > 0:
                pygame.draw.rect(surface, POOL_CYAN, (cb.x, cb.y, max(2, int(cb.width * cstat.pool_ratio)), 4))

        if show_role_tag:
            is_front = member.class_id in ("warrior", "rogue", "assassin", "tank")
            role_lbl = "Vanguard" if is_front else "Rearguard"
            role_col = VANGUARD_COL if is_front else REARGUARD_COL
            rs = self._font_sm.render(role_lbl, True, role_col)
            surface.blit(rs, (box.centerx - rs.get_width() // 2, box.bottom - 14))

    # -- Image 2: Detailed Status View ---------------------------------------
    def _draw_status_detail(
        self,
        surface: pygame.Surface,
        player: Player,
        status: CharacterSheet,
        sprites: PlayerSprites,
        world_name: str,
        roster: list[CharacterSheet] | None,
    ) -> None:
        _draw_shadow_text(surface, self._font_title, "Status", (24, 7))

        # Top-right action pills: [1] Stats  [2] Affinities  [3] Skills  + [M] Menu + [Q/E] Hero
        self._tab_rects = []
        tx = 138
        for i, lbl in enumerate(TABS):
            tr = pygame.Rect(tx, 12, 86, 24)
            self._tab_rects.append(tr)
            act = (i == self.active_tab)
            pygame.draw.rect(surface, (236, 222, 194) if act else (36, 32, 30), tr, border_radius=4)
            pygame.draw.rect(surface, GOLD_ACCENT if act else (112, 86, 62), tr, 1, border_radius=4)
            t = self._font_sm.render(f"[{i + 1}] {lbl}", True, INK_DARK if act else TEXT_PRIMARY)
            surface.blit(t, (tr.centerx - t.get_width() // 2, tr.centery - t.get_height() // 2))
            tx += 92

        self._menu_btn_rect = pygame.Rect(422, 12, 74, 24)
        pygame.draw.rect(surface, (42, 36, 32), self._menu_btn_rect, border_radius=4)
        pygame.draw.rect(surface, (146, 112, 78), self._menu_btn_rect, 1, border_radius=4)
        mt = self._font_sm.render("[M] Menu", True, TEXT_PRIMARY)
        surface.blit(mt, (self._menu_btn_rect.centerx - mt.get_width() // 2, self._menu_btn_rect.centery - mt.get_height() // 2))

        self._hero_prev_rect = pygame.Rect(504, 12, 34, 24)
        self._hero_next_rect = pygame.Rect(542, 12, 34, 24)
        for rect, lbl in ((self._hero_prev_rect, "<Q"), (self._hero_next_rect, "E>")):
            pygame.draw.rect(surface, (42, 36, 32), rect, border_radius=4)
            pygame.draw.rect(surface, (112, 86, 62), rect, 1, border_radius=4)
            hs = self._font_sm.render(lbl, True, TEXT_MUTED if roster else TEXT_DIM)
            surface.blit(hs, (rect.centerx - hs.get_width() // 2, rect.centery - hs.get_height() // 2))

        self._draw_close_x(surface)

        # Main aged parchment card
        r = self.PANEL_RECT
        surface.blit(build_parchment_surface(r.width, r.height, crest=True), r.topleft)

        # Left standing hero portrait + dark overlay card (present across all 3 tabs)
        port_rect = pygame.Rect(r.left + 6, r.top + 8, 118, r.height - 16)
        pygame.draw.rect(surface, (192, 166, 134), port_rect, 1, border_radius=3)
        hero_art = build_hero_portrait(port_rect.width - 4, port_rect.height - 18, status.class_id, status.gender)
        surface.blit(hero_art, (port_rect.x + 2, port_rect.y + 4))
        self._draw_portrait_stat_box(
            surface,
            pygame.Rect(port_rect.x + 3, port_rect.bottom - 94, port_rect.width - 6, 90),
            status,
            show_role_tag=False,
        )

        # Reset interactive lists
        self._row_rects = []
        self._plus_rects = []

        body = pygame.Rect(port_rect.right + 10, r.top + 10, r.right - port_rect.right - 24, r.height - 20)
        if self.active_tab == 0:
            self._draw_stats_parchment(surface, body, status, sprites, world_name)
        elif self.active_tab == 1:
            self._draw_affinities_parchment(surface, body, status)
        else:
            self._draw_skills_parchment(surface, body, status)

        self._draw_footer(surface, status)

    def _draw_close_x(self, surface: pygame.Surface) -> None:
        pygame.draw.rect(surface, (42, 34, 30), self.CLOSE_RECT, border_radius=4)
        pygame.draw.rect(surface, (146, 112, 78), self.CLOSE_RECT, 1, border_radius=4)
        xl = self._font_md.render("X", True, TEXT_PRIMARY)
        surface.blit(xl, (self.CLOSE_RECT.centerx - xl.get_width() // 2, self.CLOSE_RECT.centery - xl.get_height() // 2))

    # -- Tab 0: Stats + Spider Web Radar + Affinity Ranks + Combat Params ----
    def _draw_stats_parchment(
        self,
        surface: pygame.Surface,
        body: pygame.Rect,
        status: CharacterSheet,
        sprites: PlayerSprites,
        world_name: str,
    ) -> None:
        # Top half split: [Stats bars] [Radar Web] [Affinity Ranks]
        stats = status.visible_stats()
        stats_col_w = 178
        surface.blit(self._font_heading.render("Stats", True, INK_DARK), (body.x, body.y))
        if status.stat_points > 0:
            pt_badge = self._font_sm.render(f"+{status.stat_points} Pts [Enter/+]", True, (24, 116, 46))
            surface.blit(pt_badge, (body.x + 62, body.y + 4))

        y = body.y + 24
        row_h = 26
        visible = self._visible_rows()
        for idx, st in enumerate(stats[self.scroll_offset:self.scroll_offset + visible]):
            actual_idx = self.scroll_offset + idx
            row_rect = pygame.Rect(body.x, y, stats_col_w, row_h - 2)
            self._row_rects.append(row_rect)
            self._draw_parchment_stat_row(
                surface, row_rect, st,
                selected=(actual_idx == self.selected_index),
                has_points=(status.stat_points > 0),
            )
            y += row_h

        # Center-right: Hexagonal Spider Radar Polygon Chart
        radar_cx = body.x + stats_col_w + 72
        radar_cy = body.y + 96
        self._draw_radar_chart(surface, (radar_cx, radar_cy), 48, stats)

        # Far-right column: Affinity Ranks (like "Performance" in Image 2)
        aff_x = radar_cx + 62
        surface.blit(self._font_heading.render("Affinities", True, INK_DARK), (aff_x, body.y))
        ay = body.y + 26
        for aff in status.affinities:
            pygame.draw.circle(surface, aff.color, (aff_x + 5, ay + 6), 4)
            pygame.draw.circle(surface, INK_DARK, (aff_x + 5, ay + 6), 4, 1)
            nc = INK_DARK if aff.is_trained else INK_MUTED
            surface.blit(self._font_sm.render(aff.name, True, nc), (aff_x + 14, ay + 1))
            rk_col = RANK_COLORS.get(aff.rank, INK_DARK) if aff.is_trained else INK_MUTED
            rk_txt = f"{aff.rank} {format_percent(aff.proficiency)}"
            rs = self._font_sm.render(rk_txt, True, rk_col)
            surface.blit(rs, (body.right - rs.get_width(), ay + 1))
            ay += 24

        # Bottom Section: Combat Params (like "Equipment Stats" in Image 2)
        bot_y = body.y + 194
        surface.blit(self._font_heading.render("Combat Params", True, INK_DARK), (body.x, bot_y))
        pygame.draw.line(surface, (152, 120, 88), (body.x, bot_y + 23), (body.right, bot_y + 23), 1)

        hp = status.get_stat("hp")
        might = status.get_stat("might")
        dfn = status.get_stat("defence")
        cstat = status.class_stats[0] if status.class_stats else None
        prim_aff = status.get_affinity(status.primary_affinity)

        atk_pwr = round((might.value if might else 10) * 1.4)
        left_params = [
            ("atk",   "Attack:",     f"{atk_pwr}"),
            ("crit",  "Crit%:",      f"{int(status.crit_chance)}%"),
            ("move",  "Move Tiles:", f"{status.move_range}"),
            ("points","Stat Pts:",   f"{status.stat_points}"),
        ]
        right_params = [
            ("def",   "Defense:",    f"{dfn.value if dfn else 0}"),
            ("hp",    "Max HP:",     f"{int(hp.capacity_units) if hp else 0}"),
            ("orb",   "Mastery:",    f"x{status.skill_mastery_speed():.2f} ({cstat.rank if cstat else 'F'})"),
            ("luck",  "Primary:",    f"{status.primary_affinity} ({prim_aff.rank if prim_aff else 'F'})"),
        ]

        py = bot_y + 32
        for icon_k, k_lbl, v_lbl in left_params:
            _draw_mini_icon(surface, icon_k, body.x + 2, py + 1, INK_MID)
            surface.blit(self._font_sm.render(k_lbl, True, INK_DARK), (body.x + 18, py + 2))
            vs = self._font_sm.render(v_lbl, True, INK_DARK)
            surface.blit(vs, (body.x + 162 - vs.get_width(), py + 2))
            py += 26

        # Center mini battle sprite in Combat Params (matching Nash's mini sprite!)
        mini_sheet_sprites = (
            sprites
            if sprites.class_id == status.class_id and sprites.gender == status.gender
            else PlayerSprites(gender=status.gender, class_id=status.class_id)
        )
        mini = pygame.transform.scale(mini_sheet_sprites.get("down", 0), (48, 48))
        surface.blit(mini, (body.x + 206, bot_y + 62))

        py = bot_y + 32
        rx = body.x + 278
        for icon_k, k_lbl, v_lbl in right_params:
            _draw_mini_icon(surface, icon_k, rx, py + 1, INK_MID)
            surface.blit(self._font_sm.render(k_lbl, True, INK_DARK), (rx + 16, py + 2))
            vs = self._font_sm.render(v_lbl, True, INK_DARK)
            surface.blit(vs, (body.right - vs.get_width(), py + 2))
            py += 26

    def _draw_parchment_stat_row(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        stat: StatEntry,
        selected: bool,
        has_points: bool,
    ) -> None:
        if selected:
            sel_s = pygame.Surface(rect.size, pygame.SRCALPHA)
            sel_s.fill((250, 242, 224, 190))
            surface.blit(sel_s, rect.topleft)
            pygame.draw.rect(surface, SEP_BORDER, rect, 1, border_radius=3)

        _draw_mini_icon(surface, stat.id, rect.x + 2, rect.y + 5, STAT_BAR_COLORS.get(stat.id, INK_MID))
        surface.blit(self._font_sm.render(f"{stat.name}:", True, INK_DARK), (rect.x + 16, rect.y + 5))

        # Warm brown bar (or affinity-like rank bar for class-unique rank-scaled stats)
        bar_rect = pygame.Rect(rect.x + 76, rect.y + 7, 56, 8)
        pygame.draw.rect(surface, BAR_TRACK, bar_rect, border_radius=2)
        if stat.value_ratio > 0:
            fw = max(2, int(bar_rect.width * stat.value_ratio))
            bar_col = RANK_COLORS.get(stat.rank, BAR_BROWN) if stat.rank_scaled else BAR_BROWN
            pygame.draw.rect(surface, bar_col, (bar_rect.x, bar_rect.y, fw, bar_rect.height), border_radius=2)
        pygame.draw.rect(surface, (118, 96, 76), bar_rect, 1, border_radius=2)

        if stat.rank_scaled:
            rk_col = RANK_COLORS.get(stat.rank, INK_DARK)
            rk_s = self._font_sm.render(f"{stat.rank} {format_percent(stat.proficiency)}", True, rk_col)
            surface.blit(rk_s, (rect.right - 2 - rk_s.get_width(), rect.y + 5))
            return

        val_right = rect.right - 2
        if has_points and not stat.is_maxed:
            plus_r = pygame.Rect(rect.right - 18, rect.y + 3, 16, 16)
            pygame.draw.rect(surface, (36, 118, 56), plus_r, border_radius=3)
            pygame.draw.rect(surface, (20, 74, 34), plus_r, 1, border_radius=3)
            pl = self._font_sm.render("+", True, (248, 252, 248))
            surface.blit(pl, (plus_r.centerx - pl.get_width() // 2, plus_r.centery - pl.get_height() // 2))
            self._plus_rects.append((stat.id, plus_r))
            val_right = plus_r.left - 4

        val_txt = f"{stat.value}"
        vs = self._font_sm.render(val_txt, True, INK_DARK)
        surface.blit(vs, (val_right - vs.get_width(), rect.y + 5))

    def _draw_radar_chart(
        self,
        surface: pygame.Surface,
        center: tuple[int, int],
        radius: int,
        stats: list[StatEntry],
    ) -> None:
        """Draw a white-web hexagonal radar chart with translucent burnt-orange polygon."""
        cx, cy = center
        axes = stats[:6]
        n = len(axes)
        if n < 3:
            return

        short_map = {
            "hp": "HP", "might": "Mgt", "agility": "Agl",
            "defence": "Def", "luck": "Lck", "mana": "Man",
            "rage": "Rag", "stealth": "Stl", "focus": "Foc", "aura": "Aur",
        }
        scale_ref = 100.0 if any(s.value > 50 for s in axes) else 50.0

        def vertex(i: int, r: float) -> tuple[float, float]:
            ang = -math.pi / 2.0 + 2.0 * math.pi * i / n
            return (cx + r * math.cos(ang), cy + r * math.sin(ang))

        # Concentric white web rings & radial axes
        for frac in (0.33, 0.66, 1.0):
            ring = [vertex(i, radius * frac) for i in range(n)]
            pygame.draw.polygon(surface, (248, 244, 236), ring, 1)
        for i in range(n):
            vx, vy = vertex(i, radius)
            pygame.draw.line(surface, (248, 244, 236), (cx, cy), (vx, vy), 1)

        # Stat value polygon
        poly_pts = [
            vertex(i, radius * max(0.14, min(1.0, st.value / scale_ref)))
            for i, st in enumerate(axes)
        ]
        poly_surf = pygame.Surface((radius * 2 + 12, radius * 2 + 12), pygame.SRCALPHA)
        off_x = cx - radius - 6
        off_y = cy - radius - 6
        local_pts = [(p[0] - off_x, p[1] - off_y) for p in poly_pts]
        pygame.draw.polygon(poly_surf, (158, 92, 38, 175), local_pts)
        surface.blit(poly_surf, (off_x, off_y))
        pygame.draw.polygon(surface, (112, 58, 20), poly_pts, 2)

        # Short axis labels around outer rim
        for i, st in enumerate(axes):
            lx, ly = vertex(i, radius + 12)
            lbl = short_map.get(st.id, st.name[:3])
            ls = self._font_sm.render(lbl, True, INK_DARK)
            surface.blit(ls, (int(round(lx)) - ls.get_width() // 2, int(round(ly)) - ls.get_height() // 2))

    # -- Tab 1: Affinities on Parchment -------------------------------------
    def _draw_affinities_parchment(
        self,
        surface: pygame.Surface,
        body: pygame.Rect,
        status: CharacterSheet,
    ) -> None:
        affs = status.visible_affinities()
        surface.blit(self._font_heading.render("Elemental Affinity Ranks (F -> S)", True, INK_DARK), (body.x, body.y))

        y = body.y + 28
        row_h = 38
        visible = self._visible_rows()
        for idx, aff in enumerate(affs[self.scroll_offset:self.scroll_offset + visible]):
            actual_idx = self.scroll_offset + idx
            rect = pygame.Rect(body.x, y, body.width, row_h - 4)
            self._row_rects.append(rect)
            sel = (actual_idx == self.selected_index)
            if sel:
                sel_s = pygame.Surface(rect.size, pygame.SRCALPHA)
                sel_s.fill((250, 242, 224, 210))
                surface.blit(sel_s, rect.topleft)
            pygame.draw.rect(surface, SEP_BORDER if sel else (164, 134, 102), rect, 1, border_radius=4)

            pygame.draw.circle(surface, aff.color, (rect.x + 14, rect.centery), 6)
            pygame.draw.circle(surface, INK_DARK, (rect.x + 14, rect.centery), 6, 1)
            surface.blit(self._font_md.render(aff.name, True, INK_DARK), (rect.x + 28, rect.y + 9))

            tag = "PRIMARY" if aff.is_primary else (f"Counters <-> {aff.opposing}" if aff.opposing else "Fusion")
            tag_col = (146, 86, 22) if aff.is_primary else INK_MUTED
            surface.blit(self._font_sm.render(tag, True, tag_col), (rect.x + 104, rect.y + 11))

            bar_r = pygame.Rect(rect.x + 236, rect.y + 12, 114, 10)
            pygame.draw.rect(surface, BAR_TRACK, bar_r, border_radius=3)
            if aff.proficiency_ratio > 0:
                pygame.draw.rect(surface, aff.color, (bar_r.x, bar_r.y, max(2, int(bar_r.width * aff.proficiency_ratio)), 10), border_radius=3)
            pygame.draw.rect(surface, (118, 96, 76), bar_r, 1, border_radius=3)

            draw_rank_badge(
                surface, self._font_md, (rect.right - 8, rect.y + 8),
                aff.rank, proficiency=aff.proficiency, right_align=True,
                dimmed=(not aff.is_trained), on_parchment=True,
            )
            y += row_h

    # -- Tab 2: Skills on Parchment -----------------------------------------
    def _draw_skills_parchment(
        self,
        surface: pygame.Surface,
        body: pygame.Rect,
        status: CharacterSheet,
    ) -> None:
        spd_pct = int(round((status.skill_mastery_speed() - 1.0) * 100))
        hdr = f"Known Skills ({len(status.skills)} | Mastery +{spd_pct}%)"
        surface.blit(self._font_heading.render(hdr, True, INK_DARK), (body.x, body.y))

        y = body.y + 28
        row_h = 38
        visible = self._visible_rows()
        for idx, sk in enumerate(status.skills[self.scroll_offset:self.scroll_offset + visible]):
            actual_idx = self.scroll_offset + idx
            rect = pygame.Rect(body.x, y, body.width, row_h - 4)
            self._row_rects.append(rect)
            avail = status.skill_status(sk, current_sp=3)
            sel = (actual_idx == self.selected_index)
            if sel:
                sel_s = pygame.Surface(rect.size, pygame.SRCALPHA)
                sel_s.fill((250, 242, 224, 210))
                surface.blit(sel_s, rect.topleft)
            pygame.draw.rect(surface, SEP_BORDER if sel else (164, 134, 102), rect, 1, border_radius=4)

            surface.blit(self._font_md.render(sk.name, True, INK_MUTED if avail.gated else INK_DARK), (rect.x + 8, rect.y + 8))
            surface.blit(self._font_sm.render(sk.base_action, True, INK_MUTED), (rect.x + 150, rect.y + 10))

            draw_rank_badge(
                surface, self._font_sm, (rect.x + 236, rect.y + 9),
                sk.rank, proficiency=sk.proficiency, dimmed=avail.gated, on_parchment=True,
            )

            cost_txt = f"{sk.sp_cost} SP"
            surface.blit(self._font_sm.render(cost_txt, True, INK_MID), (rect.x + 336, rect.y + 10))

            if avail.gated:
                b_txt = f"Req {avail.min_rank}" if avail.min_rank else "Locked"
                b_col = (176, 46, 46)
            elif not avail.affordable:
                b_txt = f"Need {sk.sp_cost} SP"
                b_col = (168, 98, 22)
            else:
                b_txt = "Ready"
                b_col = (34, 128, 62)
            bs = self._font_sm.render(b_txt, True, b_col)
            surface.blit(bs, (rect.right - bs.get_width() - 8, rect.y + 10))
            y += row_h

    # -- Bottom Dark Caption Strip -------------------------------------------
    def _draw_footer(self, surface: pygame.Surface, status: CharacterSheet) -> None:
        desc = f"{status.summary if hasattr(status, 'summary') else status.role}"
        if self.active_tab == 0:
            stats = status.visible_stats()
            if 0 <= self.selected_index < len(stats):
                st = stats[self.selected_index]
                if st.rank_scaled:
                    desc = f"{st.name} ({st.rank} Rank {format_percent(st.proficiency)}): {st.description}"
                else:
                    desc = f"{st.name} ({st.value}/100): {st.description}"
        elif self.active_tab == 1:
            affs = status.visible_affinities()
            if 0 <= self.selected_index < len(affs):
                af = affs[self.selected_index]
                desc = f"{af.name} ({af.rank} Rank): {af.identity}"
        else:
            if 0 <= self.selected_index < len(status.skills):
                sk = status.skills[self.selected_index]
                desc = f"{sk.name} ({sk.rank} Rank): {sk.description}"

        hint = "[Enter/+] +Stat  [M] Menu  [Esc] Close"
        hint_s = self._font_sm.render(hint, True, TEXT_MUTED)
        max_desc_w = VIEW_W - 48 - hint_s.get_width()
        desc_s = self._font_sm.render(_truncate(self._font_sm, desc, max(80, max_desc_w)), True, TEXT_PRIMARY)
        surface.blit(desc_s, (22, VIEW_H - 23))
        surface.blit(hint_s, (VIEW_W - 22 - hint_s.get_width(), VIEW_H - 23))
