"""Expressive animated NimoBot mascot faithfully styled after the user's reference design."""
from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from ..core.themes import get_theme
from ..services import win32
from .animations import rgb_chroma_color


@dataclass
class SparkParticle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    kind: str  # "dot", "heart", "z"


class NimoBotWidget(QWidget):
    """Plump white peeking Nimo bot with black visor, ear cups, little paws & reaction ticks."""

    petted = Signal(str)

    def __init__(self, size: int = 40, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._theme_id = "obsidian"
        self._mood_override = "auto"
        self._sleeping = False
        self._follow_cursor = True
        self._react_music = True
        self._is_playing_music = False
        self._is_gaming = False
        self._is_charging = False
        self._cpu_percent = 0.0
        self._hovered = False

        self._phase = random.uniform(0, 6.28)
        self._blink_timer = 2.6
        self._blink_progress = 0.0
        self._happy_timer = 0.0
        self._tick_pop = 0.0  # upper-right reaction rays intensity (0..1)
        self._squish = 0.0
        self._gaze_x = 0.0
        self._gaze_y = 0.0
        self._particles: list[SparkParticle] = []
        self._z_cooldown = 0.0
        self._note_cooldown = 0.0
        self.current_mood_label = "Ready"

        self._timer = QTimer(self)
        self._timer.setInterval(16)  # Buttery 60 FPS
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def apply_settings(
        self,
        theme_id: str,
        mood_override: str,
        sleeping: bool,
        follow_cursor: bool,
        react_music: bool,
    ) -> None:
        self._theme_id = theme_id
        self._mood_override = mood_override
        self._sleeping = sleeping or mood_override == "sleepy"
        self._follow_cursor = follow_cursor
        self._react_music = react_music
        self._compute_mood_label()
        self.update()

    def update_context(self, is_playing: bool, cpu_percent: float, is_charging: bool, is_gaming: bool) -> None:
        self._is_playing_music = is_playing
        self._cpu_percent = cpu_percent
        self._is_charging = is_charging
        self._is_gaming = is_gaming
        self._compute_mood_label()

    def _effective_mood(self) -> str:
        if self._sleeping:
            return "sleepy"
        if self._happy_timer > 0 or self._mood_override == "happy":
            return "happy"
        if self._mood_override == "gaming" or (self._mood_override == "auto" and self._is_gaming):
            return "gaming"
        if self._mood_override == "focused" or (self._mood_override == "auto" and self._cpu_percent >= 72):
            return "focused"
        if self._is_playing_music and self._react_music:
            return "music"
        if self._mood_override == "chill":
            return "chill"
        return "ready"

    def _compute_mood_label(self) -> None:
        labels = {
            "sleepy": "Snoozing",
            "happy": "Happy!",
            "gaming": "Game Mode",
            "focused": "Locked In",
            "music": "Jamming",
            "chill": "Chilling",
            "ready": "Ready",
        }
        self.current_mood_label = labels.get(self._effective_mood(), "Ready")

    def trigger_pet_burst(self) -> str:
        self._happy_timer = 2.2
        self._squish = 1.0
        self._tick_pop = 1.0
        cx, cy = self.width() / 2, self.height() / 2
        for _ in range(7):
            angle = random.uniform(-math.pi, 0)
            speed = random.uniform(18, 42)
            self._particles.append(
                SparkParticle(
                    x=cx + random.uniform(-6, 6),
                    y=cy - 4,
                    vx=math.cos(angle) * speed,
                    vy=math.sin(angle) * speed - 8,
                    life=0.0,
                    max_life=random.uniform(0.65, 1.05),
                    kind="heart" if random.random() < 0.45 else "dot",
                )
            )
        self._compute_mood_label()
        if self._sleeping:
            return random.choice(["zzZ… five more mins…", "mrrp~ cozy!", "sleepy boop!"])
        if self._is_gaming:
            return random.choice(["GLHF! Locked in!", "High FPS vibes!", "Focus up!"])
        return random.choice(["Boop! ✨", "Yay!!", "Let's build!", "Good vibes~", "You got this!"])

    def enterEvent(self, event) -> None:
        self._hovered = True
        self._tick_pop = max(self._tick_pop, 0.9)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            msg = self.trigger_pet_burst()
            self.petted.emit(msg)
            event.accept()
            return
        super().mousePressEvent(event)

    def _tick(self) -> None:
        dt = 0.016
        mood = self._effective_mood()
        speed = 1.6 if mood == "sleepy" else (7.0 if mood == "music" else (3.5 if mood == "gaming" else 2.5))
        self._phase += dt * speed

        if self._happy_timer > 0:
            self._happy_timer = max(0.0, self._happy_timer - dt)
            if self._happy_timer == 0:
                self._compute_mood_label()

        # Reaction ticks stay visible in Happy / Hover / Gaming / Music
        target_tick = 1.0 if (mood in ("happy", "gaming", "music") or self._hovered) else 0.0
        self._tick_pop += (target_tick - self._tick_pop) * 0.16

        if self._squish > 0:
            self._squish = max(0.0, self._squish - dt * 3.8)

        # Natural blink
        if mood not in ("sleepy", "happy"):
            self._blink_timer -= dt
            if self._blink_timer <= 0:
                self._blink_progress = 1.0
                self._blink_timer = random.uniform(2.5, 5.2)
            elif self._blink_progress > 0:
                self._blink_progress = max(0.0, self._blink_progress - dt * 6.8)
        else:
            self._blink_progress = 0.0

        # Sleep Zzz particles
        if mood == "sleepy":
            self._z_cooldown -= dt
            if self._z_cooldown <= 0:
                self._z_cooldown = 1.15
                self._particles.append(
                    SparkParticle(
                        x=self.width() * 0.72,
                        y=self.height() * 0.25,
                        vx=random.uniform(3, 8),
                        vy=-random.uniform(14, 22),
                        life=0.0,
                        max_life=1.2,
                        kind="z",
                    )
                )

        # Floating music notes while jamming!
        if mood == "music":
            self._note_cooldown -= dt
            if self._note_cooldown <= 0:
                self._note_cooldown = 0.85
                self._particles.append(
                    SparkParticle(
                        x=self.width() * random.uniform(0.22, 0.78),
                        y=self.height() * 0.28,
                        vx=random.uniform(-6, 8),
                        vy=-random.uniform(18, 28),
                        life=0.0,
                        max_life=1.05,
                        kind="note",
                    )
                )

        alive: list[SparkParticle] = []
        for p in self._particles:
            p.life += dt
            if p.life < p.max_life:
                p.x += p.vx * dt
                p.y += p.vy * dt
                if p.kind not in ("z", "note"):
                    p.vy += 40 * dt
                alive.append(p)
        self._particles = alive

        # Cursor-tracking gaze
        if self._follow_cursor and mood != "sleepy" and self.isVisible():
            try:
                cx, cy = win32.get_cursor_pos()
                gp = self.mapToGlobal(self.rect().center())
                dx = cx - gp.x()
                dy = cy - gp.y()
                dist = math.hypot(dx, dy)
                if dist > 4:
                    reach = min(1.0, dist / 280.0)
                    tx = (dx / dist) * reach * (self.width() * 0.055)
                    ty = (dy / dist) * reach * (self.height() * 0.042)
                    self._gaze_x += (tx - self._gaze_x) * 0.22
                    self._gaze_y += (ty - self._gaze_y) * 0.22
            except Exception:
                pass
        else:
            self._gaze_x *= 0.85
            self._gaze_y *= 0.85

        self.update()

    def _eye_color(self, mood: str) -> QColor:
        t = get_theme(self._theme_id)
        if t.is_rgb:
            return rgb_chroma_color(time.monotonic() * 0.28, 0.75, 1.0)
        if mood == "gaming":
            return QColor(t.accent_hex) if t.category == "Gaming" else QColor("#00F5FF")
        if mood == "focused":
            return QColor("#FBBF24")
        if mood == "music":
            return QColor("#6EE7B7")
        if mood == "sleepy":
            return QColor("#C7D2FE")
        # Iconic pure crisp white eyes matching the user's reference!
        return QColor("#FFFFFF")

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w, h = float(self.width()), float(self.height())
        s = min(w, h)
        mood = self._effective_mood()
        eye_col = self._eye_color(mood)
        ink = QColor("#08090C")
        outline_w = max(1.0, s * 0.030)

        # Gentle breathing / upbeat music bounce up & down + squish on click
        if mood == "music":
            bob = -abs(math.sin(self._phase * 1.35)) * (s * 0.115) + s * 0.03
            sx = 1.0 + math.sin(self._phase * 2.7) * 0.055 + self._squish * 0.18
            sy = 1.0 - math.sin(self._phase * 2.7) * 0.055 - self._squish * 0.14
        else:
            bob = math.sin(self._phase) * (s * 0.022)
            sx = 1.0 + math.sin(self._phase) * 0.022 + self._squish * 0.18
            sy = 1.0 - math.sin(self._phase) * 0.022 - self._squish * 0.14

        painter.save()
        # Slightly shift down so upper-right reaction rays have breathing room
        painter.translate(w * 0.48, h * 0.56 + bob)
        painter.scale(sx, sy)

        # Subtle soft aura glow behind Nimo in Gaming/Music/RGB modes
        if mood in ("gaming", "music", "happy") or get_theme(self._theme_id).is_rgb:
            aura_r = s * 0.52
            aura = QRadialGradient(QPointF(0, 0), aura_r)
            aura.setColorAt(0.0, QColor(eye_col.red(), eye_col.green(), eye_col.blue(), 88))
            aura.setColorAt(1.0, QColor(eye_col.red(), eye_col.green(), eye_col.blue(), 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(aura)
            painter.drawEllipse(QPointF(0, 0), aura_r, aura_r)

        # Helper: glossy plump white gradient (matches the soft cel-shaded reference!)
        def white_body_grad(rect: QRectF) -> QLinearGradient:
            g = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.bottom())
            g.setColorAt(0.0, QColor("#FFFFFF"))
            g.setColorAt(0.68, QColor("#F3F4F6"))
            g.setColorAt(1.0, QColor("#D5DAE2"))
            return g

        # ── 1. Two chubby rounded white ear cups (behind head sides) ──
        ear_bob = math.sin(self._phase * 2.0) * (s * 0.025) if mood == "music" else 0.0
        left_ear = QRectF(-s * 0.415, -s * 0.11 + ear_bob, s * 0.18, s * 0.25)
        right_ear = QRectF(s * 0.235, -s * 0.11 - ear_bob, s * 0.18, s * 0.25)
        painter.setPen(QPen(ink, outline_w))
        for ear_rect, tilt in ((left_ear, -12.0), (right_ear, 12.0)):
            painter.save()
            painter.translate(ear_rect.center())
            painter.rotate(tilt)
            local = QRectF(-ear_rect.width() / 2, -ear_rect.height() / 2, ear_rect.width(), ear_rect.height())
            painter.setBrush(white_body_grad(local))
            painter.drawEllipse(local)
            painter.restore()

        # ── 2. Plump marshmallow white bean head ──
        head = QRectF(-s * 0.34, -s * 0.29, s * 0.68, s * 0.56)
        painter.setBrush(white_body_grad(head))
        painter.setPen(QPen(ink, outline_w))
        painter.drawEllipse(head)

        # Soft bottom shadow crescent on head
        painter.save()
        clip_h = QPainterPath()
        clip_h.addEllipse(head.adjusted(outline_w * 0.5, outline_w * 0.5, -outline_w * 0.5, -outline_w * 0.5))
        painter.setClipPath(clip_h)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(180, 188, 204, 65))
        painter.drawEllipse(QRectF(-s * 0.34, s * 0.14, s * 0.68, s * 0.24))
        painter.restore()

        # ── 3. Iconic pitch-black rounded pill visor screen ──
        visor = QRectF(-s * 0.255, -s * 0.165, s * 0.51, s * 0.335)
        painter.setBrush(QColor("#050608"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(visor, s * 0.16, s * 0.16)

        # ── 4. Bold expressive eyes inside visor ──
        painter.save()
        painter.translate(self._gaze_x, self._gaze_y)
        ex_off = s * 0.108
        ey = -s * 0.005

        if mood == "happy":
            # EXACT bold rounded ^ ^ happy arcs from the user's reference!
            pen = QPen(eye_col, max(1.8, s * 0.056), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for side in (-1, 1):
                cx = side * ex_off
                arc = QPainterPath()
                arc.moveTo(cx - s * 0.068, ey + s * 0.032)
                arc.quadTo(cx, ey - s * 0.068, cx + s * 0.068, ey + s * 0.032)
                painter.drawPath(arc)

        elif mood == "sleepy":
            pen = QPen(eye_col, max(1.6, s * 0.048), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for side in (-1, 1):
                cx = side * ex_off
                arc = QPainterPath()
                arc.moveTo(cx - s * 0.058, ey + s * 0.005)
                arc.quadTo(cx, ey + s * 0.060, cx + s * 0.058, ey + s * 0.005)
                painter.drawPath(arc)

        elif mood == "music":
            # Happy singing/jamming arcs with gentle rhythm tilt
            pen = QPen(eye_col, max(1.7, s * 0.052), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            wiggle = math.sin(self._phase) * s * 0.015
            for side in (-1, 1):
                cx = side * ex_off
                arc = QPainterPath()
                arc.moveTo(cx - s * 0.060, ey + s * 0.025 + side * wiggle)
                arc.quadTo(cx, ey - s * 0.058, cx + s * 0.060, ey + s * 0.025 - side * wiggle)
                painter.drawPath(arc)

        elif mood in ("gaming", "focused"):
            # Sharp determined visor eyes with slight slant
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(eye_col)
            for side in (-1, 1):
                painter.save()
                painter.translate(side * ex_off, ey + s * 0.008)
                painter.rotate(side * 12.0)
                eh = s * 0.088 * max(0.2, 1.0 - self._blink_progress * 0.85)
                ew = s * 0.115
                painter.drawRoundedRect(QRectF(-ew / 2, -eh / 2, ew, eh), eh / 2, eh / 2)
                painter.restore()

        elif mood == "chill":
            pen = QPen(eye_col, max(1.7, s * 0.050), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            for side in (-1, 1):
                cx = side * ex_off
                painter.drawLine(QPointF(cx - s * 0.052, ey + s * 0.01), QPointF(cx + s * 0.052, ey + s * 0.01))

        else:
            # Friendly bold arched eyes / rounded pill eyes (blinks softly)
            if self._blink_progress > 0.35:
                pen = QPen(eye_col, max(1.6, s * 0.050), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                for side in (-1, 1):
                    cx = side * ex_off
                    painter.drawLine(QPointF(cx - s * 0.056, ey + s * 0.015), QPointF(cx + s * 0.056, ey + s * 0.015))
            else:
                pen = QPen(eye_col, max(1.7, s * 0.054), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                for side in (-1, 1):
                    cx = side * ex_off
                    arc = QPainterPath()
                    arc.moveTo(cx - s * 0.062, ey + s * 0.030)
                    arc.quadTo(cx, ey - s * 0.058, cx + s * 0.062, ey + s * 0.030)
                    painter.drawPath(arc)

        painter.restore()

        # ── 5. Two adorable plump little white paws peeking in front! ──
        paw_l_y = (math.sin(self._phase * 2.0) * s * 0.030) if mood == "music" else 0.0
        paw_r_y = (-math.sin(self._phase * 2.0) * s * 0.030) if mood == "music" else 0.0
        if mood == "sleepy":
            paw_l_y = paw_r_y = s * 0.025

        paw_w, paw_h = s * 0.24, s * 0.16
        left_paw = QRectF(-s * 0.295, s * 0.155 + paw_l_y, paw_w, paw_h)
        right_paw = QRectF(s * 0.055, s * 0.155 + paw_r_y, paw_w, paw_h)

        painter.setPen(QPen(ink, outline_w * 1.05))
        for paw_rect, tilt in ((left_paw, -6.0), (right_paw, 6.0)):
            painter.save()
            painter.translate(paw_rect.center())
            painter.rotate(tilt)
            local = QRectF(-paw_rect.width() / 2, -paw_rect.height() / 2, paw_rect.width(), paw_rect.height())
            painter.setBrush(white_body_grad(local))
            painter.drawEllipse(local)
            painter.restore()

        # ── 5b. Gaming Mode Gear: Over-ear Neon Headphones + Mini Controller ──
        if mood == "gaming":
            # Sleek over-ear headband
            hp_dark = QColor("#181C26")
            hp_glow = eye_col
            painter.setPen(QPen(ink, outline_w * 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            band_rect = QRectF(-s * 0.37, -s * 0.355, s * 0.74, s * 0.44)
            painter.drawArc(band_rect, 12 * 16, 156 * 16)
            painter.setPen(QPen(hp_dark, max(1.8, s * 0.058), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(band_rect, 12 * 16, 156 * 16)
            painter.setPen(QPen(hp_glow, max(1.0, s * 0.022), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(band_rect.adjusted(s * 0.015, s * 0.015, -s * 0.015, -s * 0.015), 25 * 16, 130 * 16)
            # Glowing earcups
            for side in (-1, 1):
                cup = QRectF(side * s * 0.345 - s * 0.085, -s * 0.135, s * 0.17, s * 0.255)
                painter.setPen(QPen(ink, outline_w))
                painter.setBrush(hp_dark)
                painter.drawRoundedRect(cup, s * 0.075, s * 0.075)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(hp_glow)
                painter.drawRoundedRect(cup.adjusted(s * 0.05, s * 0.055, -s * 0.05, -s * 0.055), s * 0.03, s * 0.03)
            # Mini wireless gaming controller tucked between Nimo's paws
            ctrl_y = s * 0.20 + math.sin(self._phase * 2.2) * s * 0.014
            ctrl = QRectF(-s * 0.22, ctrl_y - s * 0.075, s * 0.44, s * 0.19)
            painter.setPen(QPen(ink, outline_w * 0.95))
            painter.setBrush(QColor("#1F2430"))
            painter.drawRoundedRect(ctrl, s * 0.085, s * 0.085)
            # D-pad (left)
            dx, dy = -s * 0.105, ctrl_y + s * 0.02
            painter.setPen(QPen(QColor("#D1D5DB"), max(1.2, s * 0.032), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(dx - s * 0.032, dy), QPointF(dx + s * 0.032, dy))
            painter.drawLine(QPointF(dx, dy - s * 0.032), QPointF(dx, dy + s * 0.032))
            # ABXY dots (right)
            painter.setPen(Qt.PenStyle.NoPen)
            for ox, oy, col_hex in (
                (0.08, -0.02, "#34D399"),
                (0.125, 0.02, "#FB7185"),
                (0.08, 0.055, "#60A5FA"),
                (0.04, 0.02, "#FBBF24"),
            ):
                painter.setBrush(QColor(col_hex))
                painter.drawEllipse(QPointF(s * ox, ctrl_y + s * oy), max(1.0, s * 0.022), max(1.0, s * 0.022))

        # ── 6. Two iconic white reaction ticks popping off upper-right! ──
        if self._tick_pop > 0.04:
            sc = 0.65 + 0.35 * self._tick_pop
            alpha = int(max(0, min(255, self._tick_pop * 255)))
            tick_color = eye_col if mood in ("gaming", "music") else QColor(255, 255, 255)
            tick_color.setAlpha(alpha)
            painter.save()
            painter.translate(s * 0.29, -s * 0.29)
            painter.scale(sc, sc)
            painter.setPen(QPen(tick_color, max(2.2, s * 0.068), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            # Left vertical-ish tick
            painter.drawLine(QPointF(0, 0), QPointF(s * 0.030, -s * 0.105))
            # Right angled tick
            painter.drawLine(QPointF(s * 0.068, s * 0.034), QPointF(s * 0.158, -s * 0.022))
            painter.restore()

        painter.restore()

        # ── 7. Floating sparkle / heart / Zzz particles ──
        for p in self._particles:
            ratio = 1.0 - (p.life / p.max_life)
            alpha = int(max(0, min(255, ratio * 255)))
            if p.kind == "z":
                painter.setPen(QColor(220, 232, 255, alpha))
                painter.setFont(QFont("Segoe UI", max(7, int(s * 0.22)), QFont.Weight.Bold))
                painter.drawText(QPointF(p.x, p.y), "z")
            elif p.kind == "heart":
                painter.setPen(QColor(251, 113, 133, alpha))
                painter.setFont(QFont("Segoe UI", max(7, int(s * 0.22))))
                painter.drawText(QPointF(p.x, p.y), "♥")
            elif p.kind == "note":
                nc = QColor(eye_col.red(), eye_col.green(), eye_col.blue(), alpha)
                painter.setPen(nc)
                painter.setFont(QFont("Segoe UI", max(8, int(s * 0.24)), QFont.Weight.Bold))
                painter.drawText(QPointF(p.x, p.y), "♪")
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, alpha))
                r = max(1.2, s * 0.042 * ratio)
                painter.drawEllipse(QPointF(p.x, p.y), r, r)
