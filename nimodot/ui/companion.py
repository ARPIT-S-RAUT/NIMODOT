"""Brand-new expressive animated NimoBot face painted with crisp QPainter vectors."""
from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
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
    """Expressive animated bot companion living in the Dynamic Island & Settings Hub."""

    petted = Signal(str)

    def __init__(self, size: int = 38, parent: QWidget | None = None) -> None:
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
        self._blink_timer = 2.5
        self._blink_progress = 0.0  # 0 open, 1 closed
        self._happy_timer = 0.0
        self._squish = 0.0
        self._gaze_x = 0.0
        self._gaze_y = 0.0
        self._particles: list[SparkParticle] = []
        self._z_cooldown = 0.0
        self.current_mood_label = "Ready"

        self._timer = QTimer(self)
        self._timer.setInterval(33)  # ~30 FPS butter-smooth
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
        self._happy_timer = 1.9
        self._squish = 1.0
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
                    kind="heart" if random.random() < 0.4 else "dot",
                )
            )
        self._compute_mood_label()
        if self._sleeping:
            return random.choice(["zzZ… five more mins…", "mrrp~ cozy!", "sleepy boop!"])
        if self._is_gaming:
            return random.choice(["GLHF! Locked in!", "High FPS vibes!", "Focus up!"])
        return random.choice(["Boop! ✨", "Nimo loves that!", "Let's build!", "Good vibes~", "You got this!"])

    def enterEvent(self, event) -> None:
        self._hovered = True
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
        dt = 0.033
        mood = self._effective_mood()
        speed = 1.6 if mood == "sleepy" else (7.2 if mood == "music" else (3.6 if mood == "gaming" else 2.7))
        self._phase += dt * speed

        if self._happy_timer > 0:
            self._happy_timer = max(0.0, self._happy_timer - dt)
            if self._happy_timer == 0:
                self._compute_mood_label()

        if self._squish > 0:
            self._squish = max(0.0, self._squish - dt * 3.8)

        # Blink cycle
        if mood != "sleepy" and mood != "happy":
            self._blink_timer -= dt
            if self._blink_timer <= 0:
                self._blink_progress = 1.0
                self._blink_timer = random.uniform(2.3, 5.2)
            elif self._blink_progress > 0:
                self._blink_progress = max(0.0, self._blink_progress - dt * 6.5)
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
                        y=self.height() * 0.28,
                        vx=random.uniform(3, 8),
                        vy=-random.uniform(14, 22),
                        life=0.0,
                        max_life=1.2,
                        kind="z",
                    )
                )

        # Update particles
        alive: list[SparkParticle] = []
        for p in self._particles:
            p.life += dt
            if p.life < p.max_life:
                p.x += p.vx * dt
                p.y += p.vy * dt
                if p.kind != "z":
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
                    tx = (dx / dist) * reach * (self.width() * 0.085)
                    ty = (dy / dist) * reach * (self.height() * 0.065)
                    self._gaze_x += (tx - self._gaze_x) * 0.22
                    self._gaze_y += (ty - self._gaze_y) * 0.22
            except Exception:
                pass
        else:
            self._gaze_x *= 0.86
            self._gaze_y *= 0.86

        self.update()

    def _accent_for_mood(self, mood: str) -> QColor:
        t = get_theme(self._theme_id)
        if t.is_rgb:
            return rgb_chroma_color(time.monotonic() * 0.28, 0.9, 1.0)
        if mood == "happy":
            return QColor("#F472B6")
        if mood == "gaming":
            return QColor(t.accent_hex) if t.category == "Gaming" else QColor("#00F5FF")
        if mood == "focused":
            return QColor("#FBBF24")
        if mood == "music":
            return QColor("#34D399")
        if mood == "sleepy":
            return QColor("#818CF8")
        if self._is_charging:
            return QColor("#2DD4BF")
        return QColor(t.bot_eye_hex)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w, h = float(self.width()), float(self.height())
        s = min(w, h)
        mood = self._effective_mood()
        t = get_theme(self._theme_id)
        accent = self._accent_for_mood(mood)

        # Idle bounce + click squish
        bob = math.sin(self._phase) * (s * 0.032 if mood != "music" else s * 0.055)
        sx = 1.0 + math.sin(self._phase) * 0.025 + self._squish * 0.22
        sy = 1.0 - math.sin(self._phase) * 0.025 - self._squish * 0.16

        painter.save()
        painter.translate(w / 2.0, h / 2.0 + bob)
        painter.scale(sx, sy)

        # 1. Soft outer aura glow
        aura_r = s * 0.50
        aura = QRadialGradient(QPointF(0, 0), aura_r)
        aura.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 115 if (self._hovered or mood == "gaming") else 78))
        aura.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        painter.setBrush(aura)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(0, 0), aura_r, aura_r)

        # 2. Cute tiny bot ear/antenna nubs
        ear_w = s * 0.09
        ear_h = s * 0.20
        ear_y = -ear_h * 0.5
        painter.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 220))
        painter.drawRoundedRect(QRectF(-s * 0.43, ear_y, ear_w, ear_h), ear_w / 2, ear_w / 2)
        painter.drawRoundedRect(QRectF(s * 0.43 - ear_w, ear_y, ear_w, ear_h), ear_w / 2, ear_w / 2)

        # Tiny glowing top antenna dot (pulses with music / gaming)
        ant_h = s * 0.08
        painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 190), max(1.0, s * 0.032)))
        painter.drawLine(QPointF(0, -s * 0.30), QPointF(0, -s * 0.30 - ant_h))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent)
        dot_r = s * (0.048 if mood != "music" else 0.056 + 0.015 * math.sin(self._phase * 2))
        painter.drawEllipse(QPointF(0, -s * 0.30 - ant_h), dot_r, dot_r)

        # 3. Sleek rounded bot chassis shell (squircle pill!)
        body = QRectF(-s * 0.37, -s * 0.31, s * 0.74, s * 0.62)
        shell_grad = QLinearGradient(body.topLeft(), body.bottomRight())
        shell_grad.setColorAt(0.0, QColor("#334155") if not t.is_light else QColor("#E2E8F0"))
        shell_grad.setColorAt(0.6, QColor("#111827") if not t.is_light else QColor("#94A3B8"))
        shell_grad.setColorAt(1.0, QColor("#05080F") if not t.is_light else QColor("#64748B"))
        painter.setBrush(shell_grad)
        painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 220), max(1.1, s * 0.032)))
        painter.drawRoundedRect(body, s * 0.24, s * 0.24)

        # 4. Glossy inner visor screen
        visor = body.adjusted(s * 0.075, s * 0.085, -s * 0.075, -s * 0.085)
        painter.setBrush(QColor(t.bot_visor_hex))
        painter.setPen(QPen(QColor(255, 255, 255, 36), 0.75))
        painter.drawRoundedRect(visor, s * 0.16, s * 0.16)

        # Subtle diagonal visor reflection glint
        glint = QPainterPath()
        glint.moveTo(visor.left() + visor.width() * 0.12, visor.top() + visor.height() * 0.08)
        glint.lineTo(visor.left() + visor.width() * 0.45, visor.top() + visor.height() * 0.08)
        glint.lineTo(visor.left() + visor.width() * 0.22, visor.top() + visor.height() * 0.42)
        glint.lineTo(visor.left() + visor.width() * 0.08, visor.top() + visor.height() * 0.42)
        glint.closeSubpath()
        painter.setBrush(QColor(255, 255, 255, 26))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(glint)

        # 5. Expressive face (shifts subtly toward cursor)
        painter.translate(self._gaze_x, self._gaze_y)
        eye_x_off = visor.width() * 0.23
        eye_y = -visor.height() * 0.06
        eye_w = visor.width() * 0.20
        eye_h = visor.height() * 0.36

        if mood == "sleepy":
            # Soft closed curved sleep eyes
            pen = QPen(accent, max(1.4, s * 0.046), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for side in (-1, 1):
                ex = side * eye_x_off
                p = QPainterPath()
                p.moveTo(ex - eye_w * 0.55, eye_y + eye_h * 0.08)
                p.quadTo(ex, eye_y + eye_h * 0.34, ex + eye_w * 0.55, eye_y + eye_h * 0.08)
                painter.drawPath(p)

        elif mood == "happy":
            # Joyful ^ ^ eyes + blush cheeks + cute smile!
            pen = QPen(accent, max(1.5, s * 0.05), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for side in (-1, 1):
                ex = side * eye_x_off
                p = QPainterPath()
                p.moveTo(ex - eye_w * 0.6, eye_y + eye_h * 0.14)
                p.quadTo(ex, eye_y - eye_h * 0.42, ex + eye_w * 0.6, eye_y + eye_h * 0.14)
                painter.drawPath(p)
            # Blush cheeks
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(251, 113, 133, 165))
            painter.drawEllipse(QPointF(-eye_x_off * 1.15, eye_y + visor.height() * 0.26), s * 0.055, s * 0.032)
            painter.drawEllipse(QPointF(eye_x_off * 1.15, eye_y + visor.height() * 0.26), s * 0.055, s * 0.032)
            # Little smile
            painter.setPen(QPen(accent, max(1.1, s * 0.034), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            smile = QPainterPath()
            smile.moveTo(-visor.width() * 0.12, visor.height() * 0.18)
            smile.quadTo(0, visor.height() * 0.30, visor.width() * 0.12, visor.height() * 0.18)
            painter.drawPath(smile)

        else:
            # Crisp glowing pill eyes (narrowed for Gaming / Focused!)
            scale_y = max(0.14, 1.0 - self._blink_progress * 0.92)
            if mood == "gaming":
                scale_y *= 0.72
            elif mood == "focused":
                scale_y *= 0.78

            eh = eye_h * scale_y
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(accent))
            for side in (-1, 1):
                ex = side * eye_x_off
                painter.drawRoundedRect(QRectF(ex - eye_w / 2, eye_y - eh / 2, eye_w, eh), eye_w / 2, min(eh / 2, eye_w / 2))
                # Tiny bright glint inside each eye when open
                if scale_y > 0.45:
                    painter.setBrush(QColor(255, 255, 255, 210))
                    painter.drawEllipse(QPointF(ex - eye_w * 0.16, eye_y - eh * 0.20), eye_w * 0.18, eh * 0.14)
                    painter.setBrush(QBrush(accent))

            # Subtle angry-cute / laser-focused brows for Gaming & High-CPU!
            if mood in ("gaming", "focused"):
                brow_pen = QPen(accent, max(1.1, s * 0.036), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                painter.setPen(brow_pen)
                painter.drawLine(QPointF(-eye_x_off - eye_w * 0.45, eye_y - eye_h * 0.52), QPointF(-eye_x_off + eye_w * 0.4, eye_y - eye_h * 0.34))
                painter.drawLine(QPointF(eye_x_off + eye_w * 0.45, eye_y - eye_h * 0.52), QPointF(eye_x_off - eye_w * 0.4, eye_y - eye_h * 0.34))

            # Tiny subtle mouth line / smile
            mouth_pen = QPen(QColor(accent.red(), accent.green(), accent.blue(), 190), max(1.0, s * 0.03), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(mouth_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if mood == "music":
                painter.setBrush(accent)
                painter.drawEllipse(QPointF(0, visor.height() * 0.21), s * 0.042, s * 0.036)
            elif mood == "gaming":
                painter.drawLine(QPointF(-visor.width() * 0.10, visor.height() * 0.22), QPointF(visor.width() * 0.10, visor.height() * 0.20))
            else:
                smile = QPainterPath()
                smile.moveTo(-visor.width() * 0.09, visor.height() * 0.19)
                smile.quadTo(0, visor.height() * 0.27, visor.width() * 0.09, visor.height() * 0.19)
                painter.drawPath(smile)

        painter.restore()

        # 6. Floating sparkle / heart / Zzz particles
        for p in self._particles:
            ratio = 1.0 - (p.life / p.max_life)
            alpha = int(max(0, min(255, ratio * 255)))
            if p.kind == "z":
                painter.setPen(QColor(accent.red(), accent.green(), accent.blue(), alpha))
                painter.setFont(QFont("Segoe UI", max(7, int(s * 0.22)), QFont.Weight.Bold))
                painter.drawText(QPointF(p.x, p.y), "z")
            elif p.kind == "heart":
                painter.setPen(QColor(251, 113, 133, alpha))
                painter.setFont(QFont("Segoe UI", max(7, int(s * 0.22))))
                painter.drawText(QPointF(p.x, p.y), "♥")
            else:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(accent.red(), accent.green(), accent.blue(), alpha))
                r = max(1.2, s * 0.045 * ratio)
                painter.drawEllipse(QPointF(p.x, p.y), r, r)
