"""In-game Status Window overlay (Pygame UI).

Renders the player's avatar status following the design's 7-star + percent
language, showing Class, Stats (fixed, class, and unlocked hidden stats),
Affinities (base and unlocked fusions), and Skills with live cast availability.
"""
from __future__ import annotations

import math

import pygame

from .player import Player
from .settings import VIEW_H, VIEW_W
from .sprites import PlayerSprites
from .status import AffinityEntry, CharacterSheet, SkillEntry, StatEntry, format_percent

TABS = ("Stats", "Affinities", "Skills")

# Palette
BG_OVERLAY = (0, 0, 0, 155)
PANEL_BG = (22, 26, 38)
PANEL_INNER = (30, 36, 52)
CARD_BG = (17, 21, 31)
ROW_HOVER = (42, 52, 76)
BORDER_OUTER = (112, 132, 174)
BORDER_INNER = (54, 66, 94)
TEXT_PRIMARY = (238, 242, 250)
TEXT_MUTED = (156, 168, 194)
TEXT_DIM = (112, 124, 148)
STAR_GOLD = (248, 206, 78)
ACCENT_BLUE = (96, 174, 246)
ACCENT_GREEN = (94, 204, 128)
ACCENT_AMBER = (240, 178, 72)
ACCENT_RED = (228, 96, 96)
ACCENT_PURPLE = (182, 124, 242)

STAT_BAR_COLORS = {
    "hp": (86, 196, 114),
    "might": (228, 112, 86),
    "agility": (94, 208, 174),
    "defence": (132, 168, 224),
    "sense": (236, 206, 102),
    "stamina": (236, 182, 68),
    "mana": (82, 168, 244),
    "rage": (228, 94, 72),
    "focus": (118, 212, 196),
    "guard": (124, 178, 204),
}


def draw_star_polygon(
    surface: pygame.Surface,
    cx: int,
    cy: int,
    outer_r: float = 5.5,
    color: tuple[int, int, int] = STAR_GOLD,
) -> None:
    """Draw a crisp 5-pointed star polygon centered at (cx, cy)."""
    inner_r = outer_r * 0.44
    points: list[tuple[float, float]] = []
    for i in range(10):
        angle = -math.pi / 2 + i * (math.pi / 5)
        r = outer_r if i % 2 == 0 else inner_r
        points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    pygame.draw.polygon(surface, color, points)


def draw_star_text(
    surface: pygame.Surface,
    font: pygame.font.Font,
    pos: tuple[int, int],
    star: int,
    percent: float,
    color: tuple[int, int, int] = TEXT_PRIMARY,
    star_color: tuple[int, int, int] = STAR_GOLD,
    right_align: bool = False,
) -> int:
    """Render `<star><star-icon> <percent>` and return total pixel width."""
    num_surf = font.render(str(star), True, color)
    pct_surf = font.render(f" {format_percent(percent)}", True, color)
    star_w = 12
    total_w = num_surf.get_width() + star_w + pct_surf.get_width()

    x = pos[0] - total_w if right_align else pos[0]
    y = pos[1]
    surface.blit(num_surf, (x, y))
    star_cx = x + num_surf.get_width() + star_w // 2 + 1
    star_cy = y + num_surf.get_height() // 2 - 1
    draw_star_polygon(surface, star_cx, star_cy, outer_r=5.0, color=star_color)
    surface.blit(pct_surf, (x + num_surf.get_width() + star_w, y))
    return total_w


def _truncate(font: pygame.font.Font, text: str, max_width: int) -> str:
    if font.size(text)[0] <= max_width:
        return text
    ellipsis = "..."
    while text and font.size(text + ellipsis)[0] > max_width:
        text = text[:-1]
    return text + ellipsis


class StatusWindow:
    """Modal status window displaying the player avatar's current status."""

    PANEL_RECT = pygame.Rect(24, 24, VIEW_W - 48, VIEW_H - 48)   # 592 x 432
    CLOSE_RECT = pygame.Rect(PANEL_RECT.right - 32, PANEL_RECT.top + 10, 22, 22)
    TAB_Y = PANEL_RECT.top + 84
    TAB_H = 26
    BODY_TOP = TAB_Y + TAB_H + 8
    FOOTER_H = 48
    BODY_BOTTOM = PANEL_RECT.bottom - FOOTER_H - 8

    def __init__(self) -> None:
        self.is_open = False
        self.active_tab = 0
        self.selected_index = 0
        self.scroll_offset = 0
        self._font_lg = pygame.font.Font(None, 26)
        self._font_md = pygame.font.Font(None, 20)
        self._font_sm = pygame.font.Font(None, 17)
        self._tab_rects: list[pygame.Rect] = []
        self._row_rects: list[pygame.Rect] = []

    def toggle(self) -> bool:
        self.is_open = not self.is_open
        if self.is_open:
            self.selected_index = 0
            self.scroll_offset = 0
        return self.is_open

    def open(self) -> None:
        if not self.is_open:
            self.toggle()

    def close(self) -> None:
        self.is_open = False

    def set_tab(self, tab_index: int) -> None:
        self.active_tab = tab_index % len(TABS)
        self.selected_index = 0
        self.scroll_offset = 0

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

    def handle_event(self, event: pygame.event.Event, status: CharacterSheet) -> bool:
        """Process input while open. Returns True if the event was consumed."""
        if not self.is_open:
            return False

        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_TAB, pygame.K_c, pygame.K_ESCAPE):
                self.close()
                return True
            if event.key in (pygame.K_LEFT, pygame.K_a):
                self.set_tab(self.active_tab - 1)
                return True
            if event.key in (pygame.K_RIGHT, pygame.K_d):
                self.set_tab(self.active_tab + 1)
                return True
            if event.key in (pygame.K_UP, pygame.K_w):
                self._move_selection(-1, status)
                return True
            if event.key in (pygame.K_DOWN, pygame.K_s):
                self._move_selection(1, status)
                return True
            if event.key in (pygame.K_1, pygame.K_2, pygame.K_3):
                self.set_tab(event.key - pygame.K_1)
                return True
            return True

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            if self.CLOSE_RECT.collidepoint(pos) or not self.PANEL_RECT.collidepoint(pos):
                self.close()
                return True
            for i, rect in enumerate(self._tab_rects):
                if rect.collidepoint(pos):
                    self.set_tab(i)
                    return True
            for idx, rect in enumerate(self._row_rects):
                if rect.collidepoint(pos):
                    self.selected_index = self.scroll_offset + idx
                    return True
            return True

        if event.type == pygame.MOUSEWHEEL:
            self._move_selection(-event.y, status)
            return True

        return False

    # -- rendering -----------------------------------------------------------
    def draw(
        self,
        surface: pygame.Surface,
        player: Player,
        sprites: PlayerSprites,
        world_name: str,
    ) -> None:
        if not self.is_open:
            return

        status = player.status
        overlay = pygame.Surface((VIEW_W, VIEW_H), pygame.SRCALPHA)
        overlay.fill(BG_OVERLAY)
        surface.blit(overlay, (0, 0))

        # Main window frame
        pygame.draw.rect(surface, PANEL_BG, self.PANEL_RECT, border_radius=8)
        pygame.draw.rect(surface, BORDER_OUTER, self.PANEL_RECT, 2, border_radius=8)
        inner_rect = self.PANEL_RECT.inflate(-6, -6)
        pygame.draw.rect(surface, BORDER_INNER, inner_rect, 1, border_radius=6)

        self._draw_header(surface, status, sprites, world_name)
        self._draw_tabs(surface)
        self._row_rects = []

        if self.active_tab == 0:
            self._draw_stats_tab(surface, player, status)
        elif self.active_tab == 1:
            self._draw_affinities_tab(surface, status)
        else:
            self._draw_skills_tab(surface, status)

        self._draw_footer(surface, status)

    def _draw_header(
        self,
        surface: pygame.Surface,
        status: CharacterSheet,
        sprites: PlayerSprites,
        world_name: str,
    ) -> None:
        p = self.PANEL_RECT
        # Portrait box with 2x avatar sprite
        portrait_rect = pygame.Rect(p.left + 14, p.top + 12, 64, 64)
        pygame.draw.rect(surface, CARD_BG, portrait_rect, border_radius=6)
        pygame.draw.rect(surface, BORDER_INNER, portrait_rect, 1, border_radius=6)
        avatar = pygame.transform.scale(sprites.get("down", 0), (56, 56))
        surface.blit(avatar, (portrait_rect.x + 4, portrait_rect.y + 4))

        # Identity text
        tx = portrait_rect.right + 14
        ty = p.top + 12
        title = self._font_lg.render(
            f"{status.name}  -  {status.gender.title()} {status.class_name}  (Lv {status.level})",
            True, TEXT_PRIMARY,
        )
        surface.blit(title, (tx, ty))

        # Primary affinity badge & role
        prim = status.get_affinity(status.primary_affinity)
        prim_color = prim.color if prim else ACCENT_BLUE
        role_surf = self._font_md.render(f"{status.role}   |   Primary: ", True, TEXT_MUTED)
        surface.blit(role_surf, (tx, ty + 26))
        aff_surf = self._font_md.render(status.primary_affinity, True, prim_color)
        surface.blit(aff_surf, (tx + role_surf.get_width(), ty + 26))

        # Location & lean stats
        leans = ", ".join(status.leans_on) if status.leans_on else "-"
        sub = self._font_sm.render(
            f"Area: {world_name}   |   Leans on: {leans}   |   Status: {status.condition}",
            True, TEXT_DIM,
        )
        surface.blit(sub, (tx, ty + 48))

        # Close button [X]
        pygame.draw.rect(surface, CARD_BG, self.CLOSE_RECT, border_radius=4)
        pygame.draw.rect(surface, BORDER_INNER, self.CLOSE_RECT, 1, border_radius=4)
        x_lbl = self._font_md.render("X", True, TEXT_MUTED)
        surface.blit(
            x_lbl,
            (self.CLOSE_RECT.centerx - x_lbl.get_width() // 2,
             self.CLOSE_RECT.centery - x_lbl.get_height() // 2),
        )

    def _draw_tabs(self, surface: pygame.Surface) -> None:
        self._tab_rects = []
        x = self.PANEL_RECT.left + 14
        for i, label in enumerate(TABS):
            rect = pygame.Rect(x, self.TAB_Y, 118, self.TAB_H)
            active = (i == self.active_tab)
            bg = PANEL_INNER if active else CARD_BG
            border = ACCENT_BLUE if active else BORDER_INNER
            fg = TEXT_PRIMARY if active else TEXT_MUTED
            pygame.draw.rect(surface, bg, rect, border_top_left_radius=5, border_top_right_radius=5)
            pygame.draw.rect(surface, border, rect, 1, border_top_left_radius=5, border_top_right_radius=5)
            txt = self._font_md.render(f"[{i + 1}] {label}", True, fg)
            surface.blit(txt, (rect.centerx - txt.get_width() // 2,
                               rect.centery - txt.get_height() // 2))
            self._tab_rects.append(rect)
            x += rect.width + 6

        line_y = self.TAB_Y + self.TAB_H
        pygame.draw.line(
            surface, BORDER_INNER,
            (self.PANEL_RECT.left + 14, line_y),
            (self.PANEL_RECT.right - 14, line_y),
        )

    def _draw_stats_tab(
        self,
        surface: pygame.Surface,
        player: Player,
        status: CharacterSheet,
    ) -> None:
        left_x = self.PANEL_RECT.left + 14
        left_w = 326
        right_x = left_x + left_w + 10
        right_w = self.PANEL_RECT.right - 14 - right_x

        # Left column: selectable stats list with star + proficiency bar
        hdr = self._font_sm.render("STATS  (BAR = PROGRESS TO NEXT STAR)", True, TEXT_DIM)
        surface.blit(hdr, (left_x, self.BODY_TOP))

        stats = status.visible_stats()
        y = self.BODY_TOP + 17
        row_h = 27
        visible = self._visible_rows()
        for idx, stat in enumerate(stats[self.scroll_offset:self.scroll_offset + visible]):
            actual_idx = self.scroll_offset + idx
            row_rect = pygame.Rect(left_x, y, left_w, row_h - 2)
            self._row_rects.append(row_rect)
            self._draw_stat_row(surface, row_rect, stat, actual_idx == self.selected_index)
            y += row_h

        # Right column: Build summary card
        card_rect = pygame.Rect(right_x, self.BODY_TOP, right_w, self.BODY_BOTTOM - self.BODY_TOP)
        pygame.draw.rect(surface, CARD_BG, card_rect, border_radius=6)
        pygame.draw.rect(surface, BORDER_INNER, card_rect, 1, border_radius=6)

        cx = card_rect.left + 12
        cy = card_rect.top + 10
        surface.blit(self._font_sm.render("AFFINITY SPREAD", True, TEXT_DIM), (cx, cy))
        cy += 18

        for aff in status.affinities:
            pygame.draw.circle(surface, aff.color, (cx + 5, cy + 7), 4)
            name_txt = aff.name + (" *" if aff.is_primary else "")
            name_col = TEXT_PRIMARY if aff.units > 0 else TEXT_DIM
            surface.blit(self._font_sm.render(name_txt, True, name_col), (cx + 15, cy))
            star, pct = aff.star_and_percent
            draw_star_text(
                surface, self._font_sm, (card_rect.right - 12, cy),
                star, pct,
                color=TEXT_PRIMARY if aff.units > 0 else TEXT_DIM,
                star_color=STAR_GOLD if aff.units > 0 else TEXT_DIM,
                right_align=True,
            )
            cy += 18

        unlocked_fusions = [f for f in status.fusion_affinities if f.unlocked]
        if unlocked_fusions:
            cy += 4
            surface.blit(self._font_sm.render("UNLOCKED FUSIONS", True, ACCENT_PURPLE), (cx, cy))
            cy += 16
            for fus in unlocked_fusions[:2]:
                pygame.draw.circle(surface, fus.color, (cx + 5, cy + 7), 4)
                surface.blit(self._font_sm.render(fus.name, True, TEXT_PRIMARY), (cx + 15, cy))
                s, p = fus.star_and_percent
                draw_star_text(surface, self._font_sm, (card_rect.right - 12, cy), s, p, right_align=True)
                cy += 17

        # Bottom of summary card: XP progress & readiness
        divider_y = card_rect.bottom - 86
        pygame.draw.line(surface, BORDER_INNER, (cx, divider_y), (card_rect.right - 12, divider_y))
        sy = divider_y + 7
        xp_txt = f"LEVEL {status.level}   |   XP {status.xp} / {status.xp_to_next_level}"
        surface.blit(self._font_sm.render(xp_txt, True, STAR_GOLD), (cx, sy))
        xp_bar = pygame.Rect(cx, sy + 16, card_rect.width - 24, 6)
        pygame.draw.rect(surface, (14, 16, 24), xp_bar, border_radius=3)
        if status.xp_ratio > 0:
            fw = max(2, int(xp_bar.width * status.xp_ratio))
            pygame.draw.rect(surface, STAR_GOLD, (xp_bar.x, xp_bar.y, fw, 6), border_radius=3)
        pygame.draw.rect(surface, BORDER_INNER, xp_bar, 1, border_radius=3)

        sy += 27
        if status.pending_training:
            top_queued = ", ".join(k.title() for k in list(status.pending_training.keys())[:4])
            q_lbl = _truncate(self._font_sm, f"On Lv Up: +{top_queued}", card_rect.width - 24)
            surface.blit(self._font_sm.render(q_lbl, True, ACCENT_GREEN), (cx, sy))
        else:
            ready_count = sum(1 for sk in status.skills if status.skill_status(sk).affordable)
            gated_count = sum(1 for sk in status.skills if status.skill_status(sk).gated)
            surface.blit(
                self._font_sm.render(
                    f"Skills: {len(status.skills)} known ({ready_count} ready, {gated_count} gated)",
                    True, TEXT_MUTED,
                ),
                (cx, sy),
            )
        surface.blit(
            self._font_sm.render(
                f"Position: tile ({player.tile_x}, {player.tile_y}) facing {player.facing}",
                True, TEXT_DIM,
            ),
            (cx, sy + 18),
        )

    def _draw_stat_row(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        stat: StatEntry,
        selected: bool,
    ) -> None:
        bg = ROW_HOVER if selected else CARD_BG
        border = ACCENT_BLUE if selected else BORDER_INNER
        pygame.draw.rect(surface, bg, rect, border_radius=4)
        pygame.draw.rect(surface, border, rect, 1, border_radius=4)

        name_col = TEXT_PRIMARY
        if stat.category == "class":
            name_col = ACCENT_BLUE
        elif stat.category == "hidden":
            name_col = ACCENT_PURPLE
        surface.blit(self._font_md.render(stat.name, True, name_col), (rect.x + 7, rect.y + 4))

        # Proficiency bar toward the 100% star upgrade threshold
        bar_rect = pygame.Rect(rect.x + 82, rect.y + 6, 102, 9)
        pygame.draw.rect(surface, (14, 16, 24), bar_rect, border_radius=3)
        prof_ratio = stat.proficiency_ratio
        if prof_ratio > 0:
            fill_w = max(2, int(bar_rect.width * prof_ratio))
            bar_color = STAR_GOLD if stat.is_upgrade_ready else STAT_BAR_COLORS.get(stat.id, ACCENT_BLUE)
            pygame.draw.rect(
                surface, bar_color,
                pygame.Rect(bar_rect.x, bar_rect.y, fill_w, bar_rect.height),
                border_radius=3,
            )
        pygame.draw.rect(surface, STAR_GOLD if stat.is_upgrade_ready else BORDER_INNER, bar_rect, 1, border_radius=3)

        # Thin pool indicator directly beneath the proficiency bar for pooled stats
        if stat.is_pooled:
            pool_rect = pygame.Rect(bar_rect.x, bar_rect.bottom + 2, bar_rect.width, 3)
            pygame.draw.rect(surface, (14, 16, 24), pool_rect)
            if stat.pool_ratio > 0:
                pw = max(1, int(pool_rect.width * stat.pool_ratio))
                pygame.draw.rect(surface, ACCENT_GREEN, pygame.Rect(pool_rect.x, pool_rect.y, pw, 3))

        # Remaining % until upgrade quest (or Quest! badge at 100%)
        if stat.is_upgrade_ready:
            rem_surf = self._font_sm.render("Quest!", True, STAR_GOLD)
        elif stat.is_maxed:
            rem_surf = self._font_sm.render("MAX", True, STAR_GOLD)
        else:
            rem_surf = self._font_sm.render(
                f"{format_percent(stat.remaining_to_upgrade)} left", True, TEXT_DIM
            )
        surface.blit(rem_surf, (bar_rect.right + 6, rect.y + 5))

        # Star + percent on right
        star, pct = stat.star_and_percent
        draw_star_text(
            surface, self._font_md, (rect.right - 7, rect.y + 4),
            star, pct, color=TEXT_PRIMARY, right_align=True,
        )

    def _draw_affinities_tab(self, surface: pygame.Surface, status: CharacterSheet) -> None:
        left_x = self.PANEL_RECT.left + 14
        width = self.PANEL_RECT.width - 28
        affs = status.visible_affinities()
        hdr = self._font_sm.render(
            f"ELEMENTAL AFFINITIES  ({len(affs)} DISCOVERED)", True, TEXT_DIM,
        )
        surface.blit(hdr, (left_x, self.BODY_TOP))

        y = self.BODY_TOP + 18
        row_h = 37
        visible = self._visible_rows()
        for idx, aff in enumerate(affs[self.scroll_offset:self.scroll_offset + visible]):
            actual_idx = self.scroll_offset + idx
            rect = pygame.Rect(left_x, y, width, row_h - 4)
            self._row_rects.append(rect)
            self._draw_affinity_row(surface, rect, aff, actual_idx == self.selected_index)
            y += row_h

    def _draw_affinity_row(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        aff: AffinityEntry,
        selected: bool,
    ) -> None:
        bg = ROW_HOVER if selected else CARD_BG
        border = ACCENT_BLUE if selected else BORDER_INNER
        pygame.draw.rect(surface, bg, rect, border_radius=5)
        pygame.draw.rect(surface, border, rect, 1, border_radius=5)

        pygame.draw.circle(surface, aff.color, (rect.x + 14, rect.centery), 6)
        surface.blit(self._font_md.render(aff.name, True, TEXT_PRIMARY), (rect.x + 28, rect.y + 8))

        tag = ""
        tag_col = TEXT_DIM
        if aff.is_primary:
            opp = f"  (<-> {aff.opposing})" if aff.opposing else ""
            tag = f"PRIMARY{opp}"
            tag_col = STAR_GOLD
        elif aff.is_fusion:
            tag = "FUSION: " + "+".join(aff.ingredients)
            tag_col = ACCENT_PURPLE
        elif aff.opposing:
            tag = f"Counters <-> {aff.opposing}"
        if tag:
            surface.blit(self._font_sm.render(tag, True, tag_col), (rect.x + 112, rect.y + 10))

        # Star bar
        star, pct = aff.star_and_percent
        bar_rect = pygame.Rect(rect.x + 290, rect.y + 11, 165, 11)
        pygame.draw.rect(surface, (14, 16, 24), bar_rect, border_radius=3)
        if pct > 0:
            fill_w = max(2, int(bar_rect.width * min(1.0, pct / 100.0)))
            pygame.draw.rect(
                surface, aff.color,
                pygame.Rect(bar_rect.x, bar_rect.y, fill_w, bar_rect.height),
                border_radius=3,
            )
        pygame.draw.rect(surface, BORDER_INNER, bar_rect, 1, border_radius=3)

        draw_star_text(
            surface, self._font_md, (rect.right - 10, rect.y + 8),
            star, pct,
            color=TEXT_PRIMARY if aff.units > 0 else TEXT_DIM,
            star_color=STAR_GOLD if aff.units > 0 else TEXT_DIM,
            right_align=True,
        )

    def _draw_skills_tab(self, surface: pygame.Surface, status: CharacterSheet) -> None:
        left_x = self.PANEL_RECT.left + 14
        width = self.PANEL_RECT.width - 28
        hdr = self._font_sm.render(
            f"KNOWN SKILLS  ({len(status.skills)} EQUIPPED)", True, TEXT_DIM,
        )
        surface.blit(hdr, (left_x, self.BODY_TOP))

        y = self.BODY_TOP + 18
        row_h = 37
        visible = self._visible_rows()
        for idx, skill in enumerate(status.skills[self.scroll_offset:self.scroll_offset + visible]):
            actual_idx = self.scroll_offset + idx
            rect = pygame.Rect(left_x, y, width, row_h - 4)
            self._row_rects.append(rect)
            self._draw_skill_row(surface, rect, status, skill, actual_idx == self.selected_index)
            y += row_h

    def _draw_skill_row(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        status: CharacterSheet,
        skill: SkillEntry,
        selected: bool,
    ) -> None:
        avail = status.skill_status(skill)
        bg = ROW_HOVER if selected else CARD_BG
        border = ACCENT_BLUE if selected else BORDER_INNER
        pygame.draw.rect(surface, bg, rect, border_radius=5)
        pygame.draw.rect(surface, border, rect, 1, border_radius=5)

        name_col = TEXT_DIM if avail.gated else TEXT_PRIMARY
        surface.blit(self._font_md.render(skill.name, True, name_col), (rect.x + 10, rect.y + 8))

        aff_label = skill.affinity or "Neutral"
        meta = f"{skill.base_action}  |  {aff_label}"
        surface.blit(self._font_sm.render(meta, True, TEXT_MUTED), (rect.x + 160, rect.y + 10))

        # Cost: `<star><star-icon> <pct> <Stat>`
        cost_x = rect.x + 336
        w = draw_star_text(
            surface, self._font_sm, (cost_x, rect.y + 10),
            skill.cost_star, skill.cost_percent,
            color=TEXT_PRIMARY if not avail.gated else TEXT_DIM,
            star_color=STAR_GOLD if not avail.gated else TEXT_DIM,
        )
        stat_lbl = self._font_sm.render(f" {avail.stat_name}", True, TEXT_MUTED)
        surface.blit(stat_lbl, (cost_x + w, rect.y + 10))

        # Availability badge
        if avail.gated:
            badge_txt = "Gated"
            badge_col = ACCENT_RED
        elif not avail.affordable:
            badge_txt = f"Low {avail.stat_name}"
            badge_col = ACCENT_AMBER
        else:
            badge_txt = f"{avail.casts_possible} casts"
            badge_col = ACCENT_GREEN
        badge = self._font_sm.render(badge_txt, True, badge_col)
        surface.blit(badge, (rect.right - badge.get_width() - 10, rect.y + 10))

    def _draw_footer(self, surface: pygame.Surface, status: CharacterSheet) -> None:
        p = self.PANEL_RECT
        footer_rect = pygame.Rect(p.left + 14, p.bottom - self.FOOTER_H - 6, p.width - 28, self.FOOTER_H)
        pygame.draw.rect(surface, CARD_BG, footer_rect, border_radius=5)
        pygame.draw.rect(surface, BORDER_INNER, footer_rect, 1, border_radius=5)

        desc = ""
        sub_line = "[Up/Down] Inspect   [Left/Right or 1-3] Switch Tab   [Tab / Esc] Close"
        if self.active_tab == 0:
            stats = status.visible_stats()
            if 0 <= self.selected_index < len(stats):
                st = stats[self.selected_index]
                pool_info = ""
                if st.is_pooled:
                    pool_info = f" [Pool {round(st.pool_ratio * 100)}%]"
                if st.is_upgrade_ready:
                    prog = "100% - Quest needed to upgrade star!"
                elif st.is_maxed:
                    prog = "Maxed at 5-star 100%"
                else:
                    prog = f"{format_percent(st.remaining_to_upgrade)} left for upgrade"
                desc = f"{st.name}{pool_info}: {st.description} ({prog})"
                if st.training_hint:
                    sub_line = f"{st.training_hint}   |   [Tab/Esc] Close"
        elif self.active_tab == 1:
            affs = status.visible_affinities()
            if 0 <= self.selected_index < len(affs):
                af = affs[self.selected_index]
                desc = f"{af.name}: {af.identity}"
        else:
            if 0 <= self.selected_index < len(status.skills):
                sk = status.skills[self.selected_index]
                mods = ", ".join(sk.modifiers) if sk.modifiers else "None"
                desc = f"{sk.name} [{mods}]: {sk.description}"

        max_w = footer_rect.width - 20
        line1 = _truncate(self._font_sm, desc, max_w)
        line2 = _truncate(self._font_sm, sub_line, max_w)
        surface.blit(self._font_sm.render(line1, True, TEXT_PRIMARY), (footer_rect.x + 10, footer_rect.y + 7))
        surface.blit(self._font_sm.render(line2, True, TEXT_DIM), (footer_rect.x + 10, footer_rect.y + 26))
