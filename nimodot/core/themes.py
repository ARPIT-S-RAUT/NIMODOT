"""10 curated Liquid Glass + Gaming theme palettes."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GlassThemePalette:
    id: str
    name: str
    category: str  # "Classic" or "Gaming"
    base_rgb: tuple[int, int, int]
    secondary_rgb: tuple[int, int, int]
    accent_hex: str
    accent2_hex: str
    specular_top_rgba: tuple[int, int, int, int]
    specular_bottom_rgba: tuple[int, int, int, int]
    text_primary: str
    text_secondary: str
    sheen_rgba: tuple[int, int, int, int]
    chip_rgba: tuple[int, int, int, int]
    bot_visor_hex: str
    bot_eye_hex: str
    is_light: bool = False
    is_rgb: bool = False


THEMES: dict[str, GlassThemePalette] = {
    "obsidian": GlassThemePalette(
        id="obsidian",
        name="Obsidian",
        category="Classic",
        base_rgb=(14, 16, 24),
        secondary_rgb=(24, 28, 42),
        accent_hex="#7DD3FC",
        accent2_hex="#818CF8",
        specular_top_rgba=(255, 255, 255, 130),
        specular_bottom_rgba=(255, 255, 255, 42),
        text_primary="#F5F7FC",
        text_secondary="#B2BCD1",
        sheen_rgba=(255, 255, 255, 62),
        chip_rgba=(255, 255, 255, 34),
        bot_visor_hex="#0C111D",
        bot_eye_hex="#7DD3FC",
    ),
    "frosted_light": GlassThemePalette(
        id="frosted_light",
        name="Frosted Light",
        category="Classic",
        base_rgb=(238, 244, 255),
        secondary_rgb=(218, 229, 248),
        accent_hex="#2563EB",
        accent2_hex="#6366F1",
        specular_top_rgba=(255, 255, 255, 220),
        specular_bottom_rgba=(140, 165, 210, 95),
        text_primary="#111827",
        text_secondary="#4B5563",
        sheen_rgba=(255, 255, 255, 110),
        chip_rgba=(255, 255, 255, 120),
        bot_visor_hex="#1E293B",
        bot_eye_hex="#60A5FA",
        is_light=True,
    ),
    "aurora": GlassThemePalette(
        id="aurora",
        name="Aurora",
        category="Classic",
        base_rgb=(14, 22, 44),
        secondary_rgb=(36, 18, 60),
        accent_hex="#5EEAD4",
        accent2_hex="#C084FC",
        specular_top_rgba=(147, 232, 255, 150),
        specular_bottom_rgba=(192, 132, 252, 85),
        text_primary="#F3F7FF",
        text_secondary="#B8CBEB",
        sheen_rgba=(125, 249, 255, 72),
        chip_rgba=(255, 255, 255, 38),
        bot_visor_hex="#0B132B",
        bot_eye_hex="#5EEAD4",
    ),
    "crimson": GlassThemePalette(
        id="crimson",
        name="Crimson",
        category="Classic",
        base_rgb=(24, 12, 18),
        secondary_rgb=(46, 16, 28),
        accent_hex="#FB7185",
        accent2_hex="#F43F5E",
        specular_top_rgba=(255, 168, 184, 145),
        specular_bottom_rgba=(239, 68, 68, 72),
        text_primary="#FFF1F2",
        text_secondary="#E2B6C0",
        sheen_rgba=(251, 113, 133, 68),
        chip_rgba=(255, 255, 255, 34),
        bot_visor_hex="#1A0A10",
        bot_eye_hex="#FB7185",
    ),
    "emerald": GlassThemePalette(
        id="emerald",
        name="Emerald",
        category="Classic",
        base_rgb=(10, 24, 20),
        secondary_rgb=(16, 40, 32),
        accent_hex="#34D399",
        accent2_hex="#2DD4BF",
        specular_top_rgba=(167, 243, 208, 145),
        specular_bottom_rgba=(16, 185, 129, 72),
        text_primary="#ECFDF5",
        text_secondary="#A7DCC7",
        sheen_rgba=(110, 231, 183, 65),
        chip_rgba=(255, 255, 255, 34),
        bot_visor_hex="#071813",
        bot_eye_hex="#34D399",
    ),
    # ── Gaming Themes ────────────────────────────────────────────
    "cyber_neon": GlassThemePalette(
        id="cyber_neon",
        name="Cyber Neon",
        category="Gaming",
        base_rgb=(12, 10, 28),
        secondary_rgb=(36, 12, 48),
        accent_hex="#00F5FF",
        accent2_hex="#FF2BD6",
        specular_top_rgba=(0, 245, 255, 170),
        specular_bottom_rgba=(255, 43, 214, 120),
        text_primary="#F5F3FF",
        text_secondary="#C4B5FD",
        sheen_rgba=(0, 245, 255, 82),
        chip_rgba=(255, 43, 214, 42),
        bot_visor_hex="#09071A",
        bot_eye_hex="#00F5FF",
    ),
    "stealth_rgb": GlassThemePalette(
        id="stealth_rgb",
        name="Stealth RGB",
        category="Gaming",
        base_rgb=(10, 11, 14),
        secondary_rgb=(18, 20, 26),
        accent_hex="#38BDF8",
        accent2_hex="#A855F7",
        specular_top_rgba=(125, 211, 252, 165),
        specular_bottom_rgba=(168, 85, 247, 115),
        text_primary="#F8FAFC",
        text_secondary="#94A3B8",
        sheen_rgba=(168, 85, 247, 68),
        chip_rgba=(255, 255, 255, 30),
        bot_visor_hex="#07080B",
        bot_eye_hex="#38BDF8",
        is_rgb=True,
    ),
    "valorant_pulse": GlassThemePalette(
        id="valorant_pulse",
        name="Valorant Pulse",
        category="Gaming",
        base_rgb=(15, 25, 35),
        secondary_rgb=(28, 18, 28),
        accent_hex="#FF4655",
        accent2_hex="#ECE8E1",
        specular_top_rgba=(255, 70, 85, 185),
        specular_bottom_rgba=(236, 232, 225, 65),
        text_primary="#ECE8E1",
        text_secondary="#B8BCC4",
        sheen_rgba=(255, 70, 85, 76),
        chip_rgba=(255, 70, 85, 38),
        bot_visor_hex="#0D1620",
        bot_eye_hex="#FF4655",
    ),
    "matrix_acid": GlassThemePalette(
        id="matrix_acid",
        name="Matrix Acid",
        category="Gaming",
        base_rgb=(6, 16, 10),
        secondary_rgb=(10, 28, 14),
        accent_hex="#39FF14",
        accent2_hex="#00FF9F",
        specular_top_rgba=(57, 255, 20, 160),
        specular_bottom_rgba=(0, 255, 159, 75),
        text_primary="#E6FFE9",
        text_secondary="#86EFAC",
        sheen_rgba=(57, 255, 20, 68),
        chip_rgba=(57, 255, 20, 34),
        bot_visor_hex="#040D07",
        bot_eye_hex="#39FF14",
    ),
    "sunset_gold": GlassThemePalette(
        id="sunset_gold",
        name="Sunset Gold",
        category="Gaming",
        base_rgb=(26, 14, 20),
        secondary_rgb=(44, 22, 18),
        accent_hex="#FBBF24",
        accent2_hex="#F472B6",
        specular_top_rgba=(251, 191, 36, 165),
        specular_bottom_rgba=(244, 114, 182, 95),
        text_primary="#FFFBEB",
        text_secondary="#FCD34D",
        sheen_rgba=(251, 191, 36, 70),
        chip_rgba=(251, 191, 36, 36),
        bot_visor_hex="#180D12",
        bot_eye_hex="#FBBF24",
    ),
}


def get_theme(theme_id: str) -> GlassThemePalette:
    return THEMES.get(theme_id, THEMES["obsidian"])


def list_themes() -> list[dict]:
    return [
        {
            "id": t.id,
            "name": t.name,
            "category": t.category,
            "accent": t.accent_hex,
            "accent2": t.accent2_hex,
            "base": f"rgb{t.base_rgb}",
            "is_light": t.is_light,
            "is_rgb": t.is_rgb,
        }
        for t in THEMES.values()
    ]
