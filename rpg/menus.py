"""Main menu, Avatar gender selection, and Class selection with random rolls."""
from __future__ import annotations

import pygame

from .settings import TITLE, VIEW_H, VIEW_W
from .sprites import PlayerSprites
from .status import CharacterSheet, ClassSummary, list_classes
from .status_ui import (
    ACCENT_GREEN,
    BAR_BROWN,
    BAR_TRACK,
    GOLD_ACCENT,
    INK_DARK,
    INK_MID,
    INK_MUTED,
    RANK_COLORS,
    SEP_BORDER,
    TEXT_DIM,
    TEXT_MUTED,
    TEXT_PRIMARY,
    build_hero_portrait,
    build_parchment_surface,
    draw_rank_badge,
)


def _draw_button(
    surface: pygame.Surface,
    font: pygame.font.Font,
    rect: pygame.Rect,
    label: str,
    selected: bool = False,
    accent: tuple[int, int, int] = SEP_BORDER,
) -> None:
    bg = (250, 242, 224) if selected else (216, 194, 162)
    border = accent if selected else (152, 122, 92)
    pygame.draw.rect(surface, bg, rect, border_radius=6)
    pygame.draw.rect(surface, border, rect, 2 if selected else 1, border_radius=6)
    txt = font.render(label, True, INK_DARK if selected else INK_MID)
    surface.blit(txt, (rect.centerx - txt.get_width() // 2,
                       rect.centery - txt.get_height() // 2))


def _wrap_text(font: pygame.font.Font, text: str, max_w: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if font.size(trial)[0] <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


class MainMenu:
    """Title screen with New Game and Quit."""

    OPTIONS = ("New Game", "Quit")

    def __init__(self) -> None:
        self.selected = 0
        self._font_title = pygame.font.Font(None, 46)
        self._font_sub = pygame.font.Font(None, 22)
        self._font_btn = pygame.font.Font(None, 26)
        self._font_sm = pygame.font.Font(None, 18)
        self._panel = pygame.Rect(140, 84, 360, 312)
        self._btn_rects = [
            pygame.Rect(200, 224, 240, 44),
            pygame.Rect(200, 282, 240, 44),
        ]

    def handle_event(self, event: pygame.event.Event) -> str | None:
        """Return 'new_game', 'quit', or None."""
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_UP, pygame.K_w):
                self.selected = (self.selected - 1) % len(self.OPTIONS)
            elif event.key in (pygame.K_DOWN, pygame.K_s):
                self.selected = (self.selected + 1) % len(self.OPTIONS)
            elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
                return "new_game" if self.selected == 0 else "quit"
            elif event.key == pygame.K_ESCAPE:
                return "quit"
        elif event.type == pygame.MOUSEMOTION:
            for i, r in enumerate(self._btn_rects):
                if r.collidepoint(event.pos):
                    self.selected = i
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for i, r in enumerate(self._btn_rects):
                if r.collidepoint(event.pos):
                    self.selected = i
                    return "new_game" if i == 0 else "quit"
        return None

    def draw(self, surface: pygame.Surface) -> None:
        overlay = pygame.Surface((VIEW_W, VIEW_H), pygame.SRCALPHA)
        overlay.fill((8, 10, 14, 165))
        surface.blit(overlay, (0, 0))

        surface.blit(build_parchment_surface(self._panel.width, self._panel.height, crest=True), self._panel.topleft)

        title = self._font_title.render(TITLE.upper(), True, INK_DARK)
        surface.blit(title, (self._panel.centerx - title.get_width() // 2, self._panel.top + 34))

        sub = self._font_sub.render("Tactical Rank & Build RPG", True, BAR_BROWN)
        surface.blit(sub, (self._panel.centerx - sub.get_width() // 2, self._panel.top + 84))

        pygame.draw.line(
            surface, SEP_BORDER,
            (self._panel.left + 40, self._panel.top + 118),
            (self._panel.right - 40, self._panel.top + 118),
        )

        for i, label in enumerate(self.OPTIONS):
            _draw_button(surface, self._font_btn, self._btn_rects[i], label, self.selected == i)

        hint = self._font_sm.render("[Up/Down] Select   [Enter] Confirm   [Esc] Quit", True, INK_MID)
        surface.blit(hint, (self._panel.centerx - hint.get_width() // 2, self._panel.bottom - 32))


class AvatarSelectMenu:
    """Step 1 of character creation: choose Male or Female avatar."""

    GENDERS = ("male", "female")

    def __init__(self) -> None:
        self.selected = 0
        self._font_lg = pygame.font.Font(None, 32)
        self._font_md = pygame.font.Font(None, 24)
        self._font_sm = pygame.font.Font(None, 18)
        self._panel = pygame.Rect(48, 36, VIEW_W - 96, VIEW_H - 72)
        self._card_rects = [
            pygame.Rect(88, 120, 212, 224),
            pygame.Rect(340, 120, 212, 224),
        ]
        self._back_rect = pygame.Rect(88, 376, 130, 38)
        self._next_rect = pygame.Rect(382, 376, 170, 38)
        self._previews = {
            "male": PlayerSprites(gender="male", class_id="mage"),
            "female": PlayerSprites(gender="female", class_id="mage"),
        }

    @property
    def chosen_gender(self) -> str:
        return self.GENDERS[self.selected]

    def handle_event(self, event: pygame.event.Event) -> str | None:
        """Return 'next', 'back', or None."""
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_LEFT, pygame.K_a, pygame.K_RIGHT, pygame.K_d):
                self.selected = 1 - self.selected
            elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
                return "next"
            elif event.key == pygame.K_ESCAPE:
                return "back"
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            for i, rect in enumerate(self._card_rects):
                if rect.collidepoint(pos):
                    self.selected = i
                    return None
            if self._back_rect.collidepoint(pos):
                return "back"
            if self._next_rect.collidepoint(pos):
                return "next"
        return None

    def draw(self, surface: pygame.Surface, t: float = 0.0) -> None:
        overlay = pygame.Surface((VIEW_W, VIEW_H), pygame.SRCALPHA)
        overlay.fill((8, 10, 14, 170))
        surface.blit(overlay, (0, 0))

        surface.blit(build_parchment_surface(self._panel.width, self._panel.height, crest=True), self._panel.topleft)

        title = self._font_lg.render("Step 1: Choose Your Avatar", True, INK_DARK)
        surface.blit(title, (self._panel.centerx - title.get_width() // 2, self._panel.top + 22))
        sub = self._font_sm.render("Select your avatar appearance, then proceed to choose a class.", True, INK_MID)
        surface.blit(sub, (self._panel.centerx - sub.get_width() // 2, self._panel.top + 54))

        labels = ("Male Avatar", "Female Avatar")
        descs = ("Short-cropped hair & tunic", "Flowing hair & flared tunic")

        for i, gender in enumerate(self.GENDERS):
            rect = self._card_rects[i]
            active = (i == self.selected)
            pygame.draw.rect(surface, (248, 238, 218) if active else (222, 202, 172), rect, border_radius=8)
            pygame.draw.rect(surface, SEP_BORDER if active else (164, 134, 102), rect, 2 if active else 1, border_radius=8)

            hero = build_hero_portrait(96, 136, "mage", gender)
            surface.blit(hero, (rect.centerx - 48, rect.top + 10))

            lbl = self._font_md.render(labels[i], True, INK_DARK if active else INK_MID)
            surface.blit(lbl, (rect.centerx - lbl.get_width() // 2, rect.bottom - 62))
            desc = self._font_sm.render(descs[i], True, INK_MID)
            surface.blit(desc, (rect.centerx - desc.get_width() // 2, rect.bottom - 42))

            if active:
                tag = self._font_sm.render("SELECTED", True, BAR_BROWN)
                surface.blit(tag, (rect.centerx - tag.get_width() // 2, rect.bottom - 22))

        _draw_button(surface, self._font_md, self._back_rect, "Back [Esc]", selected=False)
        _draw_button(surface, self._font_md, self._next_rect, "Choose Class ->", selected=True, accent=ACCENT_GREEN)


class ClassSelectMenu:
    """Step 2: Choose from Mage, Assassin, Warrior, or Tank and roll stats."""

    def __init__(self, gender: str = "male") -> None:
        self.gender = gender
        self.classes: list[ClassSummary] = list_classes()
        self.selected = 0
        self._font_lg = pygame.font.Font(None, 28)
        self._font_md = pygame.font.Font(None, 21)
        self._font_sm = pygame.font.Font(None, 17)
        self._panel = pygame.Rect(24, 20, VIEW_W - 48, VIEW_H - 40)
        self._class_rects: list[pygame.Rect] = [
            pygame.Rect(38, 86 + i * 74, 206, 66)
            for i in range(len(self.classes))
        ]
        self._back_rect = pygame.Rect(38, 404, 120, 38)
        self._reroll_rect = pygame.Rect(200, 404, 184, 38)
        self._start_rect = pygame.Rect(408, 404, 194, 38)
        self._rolled: dict[str, CharacterSheet] = {}
        self._sprites: dict[str, PlayerSprites] = {}
        self.reset_rolls(gender)

    def reset_rolls(self, gender: str) -> None:
        self.gender = gender
        self._rolled = {
            c.id: CharacterSheet.roll_for_class(c.id, gender=gender)
            for c in self.classes
        }
        self._sprites = {
            c.id: PlayerSprites(gender=gender, class_id=c.id)
            for c in self.classes
        }

    def reroll_current(self) -> CharacterSheet:
        cls_id = self.classes[self.selected].id
        sheet = CharacterSheet.roll_for_class(cls_id, gender=self.gender)
        self._rolled[cls_id] = sheet
        return sheet

    @property
    def current_sheet(self) -> CharacterSheet:
        return self._rolled[self.classes[self.selected].id]

    def handle_event(self, event: pygame.event.Event) -> str | None:
        """Return 'start', 'back', or None."""
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_UP, pygame.K_w):
                self.selected = (self.selected - 1) % len(self.classes)
            elif event.key in (pygame.K_DOWN, pygame.K_s):
                self.selected = (self.selected + 1) % len(self.classes)
            elif event.key == pygame.K_r:
                self.reroll_current()
            elif event.key in (pygame.K_RETURN, pygame.K_SPACE):
                return "start"
            elif event.key == pygame.K_ESCAPE:
                return "back"
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = event.pos
            for i, rect in enumerate(self._class_rects):
                if rect.collidepoint(pos):
                    self.selected = i
                    return None
            if self._reroll_rect.collidepoint(pos):
                self.reroll_current()
                return None
            if self._back_rect.collidepoint(pos):
                return "back"
            if self._start_rect.collidepoint(pos):
                return "start"
        return None

    def draw(self, surface: pygame.Surface) -> None:
        overlay = pygame.Surface((VIEW_W, VIEW_H), pygame.SRCALPHA)
        overlay.fill((8, 10, 14, 170))
        surface.blit(overlay, (0, 0))

        surface.blit(build_parchment_surface(self._panel.width, self._panel.height, crest=True), self._panel.topleft)

        title = self._font_lg.render(
            f"Step 2: Choose Class  ({self.gender.title()} Avatar)", True, INK_DARK
        )
        surface.blit(title, (38, 34))
        sub = self._font_sm.render(
            "Stats & affinity ranks are rolled to fit each class role.", True, INK_MID
        )
        surface.blit(sub, (38, 58))

        for i, cls_info in enumerate(self.classes[:4]):
            rect = self._class_rects[i]
            active = (i == self.selected)
            pygame.draw.rect(surface, (248, 240, 222) if active else (222, 202, 172), rect, border_radius=6)
            pygame.draw.rect(surface, SEP_BORDER if active else (164, 134, 102), rect, 2 if active else 1, border_radius=6)

            mini = pygame.transform.scale(self._sprites[cls_info.id].get("down", 0), (40, 40))
            surface.blit(mini, (rect.x + 8, rect.y + 13))

            name = self._font_md.render(cls_info.name, True, INK_DARK if active else INK_MID)
            role = self._font_sm.render(cls_info.role, True, INK_MID)
            cstat = self._font_sm.render(f"Class Stat: {cls_info.class_stat_name}", True, BAR_BROWN if active else INK_MUTED)
            surface.blit(name, (rect.x + 56, rect.y + 8))
            surface.blit(role, (rect.x + 56, rect.y + 28))
            surface.blit(cstat, (rect.x + 56, rect.y + 45))

        detail_rect = pygame.Rect(256, 86, 346, 302)
        pygame.draw.rect(surface, (238, 224, 198), detail_rect, border_radius=6)
        pygame.draw.rect(surface, (164, 134, 102), detail_rect, 1, border_radius=6)

        cls_info = self.classes[self.selected]
        sheet = self.current_sheet

        pbox = pygame.Rect(detail_rect.x + 12, detail_rect.y + 12, 64, 64)
        pygame.draw.rect(surface, (224, 204, 174), pbox, border_radius=6)
        pygame.draw.rect(surface, SEP_BORDER, pbox, 1, border_radius=6)
        avatar = build_hero_portrait(58, 62, cls_info.id, self.gender)
        surface.blit(avatar, (pbox.x + 3, pbox.y + 1))

        tx = pbox.right + 12
        surface.blit(self._font_lg.render(f"{cls_info.name}  ({self.gender.title()})", True, INK_DARK), (tx, detail_rect.y + 12))
        surface.blit(self._font_sm.render(f"Leans on: {', '.join(cls_info.leans_on)}", True, BAR_BROWN), (tx, detail_rect.y + 36))
        for li, line in enumerate(_wrap_text(self._font_sm, cls_info.summary, detail_rect.right - tx - 10)[:2]):
            surface.blit(self._font_sm.render(line, True, INK_MID), (tx, detail_rect.y + 52 + li * 15))

        pygame.draw.line(
            surface, (164, 134, 102),
            (detail_rect.x + 12, detail_rect.y + 86),
            (detail_rect.right - 12, detail_rect.y + 86),
        )

        sx = detail_rect.x + 14
        sy = detail_rect.y + 94
        surface.blit(self._font_sm.render("ROLLED STATS (0-100)", True, INK_MUTED), (sx, sy))
        sy += 18
        for st in sheet.visible_stats():
            col = BAR_BROWN if st.category == "class" else INK_DARK
            surface.blit(self._font_sm.render(st.name, True, col), (sx, sy))
            bar_r = pygame.Rect(sx + 68, sy + 3, 50, 7)
            pygame.draw.rect(surface, BAR_TRACK, bar_r, border_radius=2)
            if st.value_ratio > 0:
                pygame.draw.rect(surface, BAR_BROWN, (bar_r.x, bar_r.y, max(2, int(bar_r.width * st.value_ratio)), 7), border_radius=2)
            val_txt = f"{st.rank} {int(st.proficiency)}%" if st.rank_scaled else (f"{st.value}%" if st.id == "luck" else f"{st.value}")
            v_surf = self._font_sm.render(val_txt, True, INK_DARK)
            surface.blit(v_surf, (sx + 162 - v_surf.get_width(), sy))
            sy += 22

        ax = detail_rect.x + 188
        ay = detail_rect.y + 96
        surface.blit(self._font_sm.render("AFFINITY RANKS", True, INK_MUTED), (ax, ay))
        ay += 20
        for aff in sheet.affinities:
            pygame.draw.circle(surface, aff.color, (ax + 5, ay + 6), 4)
            lbl = aff.name + (" *" if aff.is_primary else "")
            col = INK_DARK if aff.is_trained else INK_MUTED
            surface.blit(self._font_sm.render(lbl, True, col), (ax + 14, ay))
            draw_rank_badge(
                surface, self._font_sm, (detail_rect.right - 14, ay),
                aff.rank, proficiency=aff.proficiency,
                right_align=True, dimmed=(not aff.is_trained), on_parchment=True,
            )
            ay += 22

        ay += 6
        surface.blit(self._font_sm.render(f"Starter Skills: {len(sheet.skills)}", True, INK_MID), (ax, ay))
        surface.blit(self._font_sm.render(f"Primary: {sheet.primary_affinity}", True, RANK_COLORS.get("A", BAR_BROWN)), (ax, ay + 18))

        _draw_button(surface, self._font_md, self._back_rect, "Back [Esc]", selected=False)
        _draw_button(surface, self._font_md, self._reroll_rect, "Reroll Stats [R]", selected=True, accent=BAR_BROWN)
        _draw_button(surface, self._font_md, self._start_rect, "Start Adventure [Enter]", selected=True, accent=ACCENT_GREEN)
