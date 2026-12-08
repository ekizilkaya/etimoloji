"""
Köken dilleri için aydınlık ve karanlık tema uyumlu renk paleti.

Renk öncelikle dil ailesini kodlar; aile içindeki diller aynı tonun
açıklık basamaklarıyla ayrılır. En kalabalık 5 aileye birbirinden ve
renk körlüğü açısından rahatça ayrışan 5 belirgin ton verilir; diğer
aileler nötr gri-arduvaz tonlarında gösterilir.

Her iki tema için ayrı kalibre edilmiş tonlar üretilir:
  - Aydınlık tema yüzeyi (#f8f9fb): derin, doygun mürekkep tonları
  - Karanlık tema yüzeyi (#0b0e14): yüksek kontrastlı, parlak ama göz
    yormayan tonlar
"""

from __future__ import annotations

# Aydınlık tema (#f8f9fb) için kategorik tonlar
HUE_HEX: dict[str, str] = {
    "amber": "#d97706",
    "violet": "#7c3aed",
    "teal": "#0d9488",
    "rose": "#e11d48",
    "blue": "#2563eb",
}

# Karanlık tema (#0b0e14) için kategorik tonlar
HUE_HEX_DARK: dict[str, str] = {
    "amber": "#f59e0b",
    "violet": "#a78bfa",
    "teal": "#2dd4bf",
    "rose": "#fb7185",
    "blue": "#60a5fa",
}

# En kalabalık 5 aile -> ton eşleşmesi
FAMILY_HUE: dict[str, str] = {
    "Arapça": "amber",
    "Farsça / İran dilleri": "violet",
    "Roman dilleri": "teal",
    "Türk dilleri": "rose",
    "Yunanca": "blue",
}

# Nötr aileler (aydınlık tema)
NEUTRAL: dict[str, str] = {
    "Ermenice": "#475569",
    "Slav dilleri": "#64748b",
    "Cermen dilleri": "#78869a",
    "Kafkas dilleri": "#334155",
    "Diğer Sami dilleri": "#8b98ab",
    "Diğer": "#8b98ab",
    "Bilinmiyor (??)": "#a3b1c2",
}

# Nötr aileler (karanlık tema)
NEUTRAL_DARK: dict[str, str] = {
    "Ermenice": "#94a3b8",
    "Slav dilleri": "#8292a8",
    "Cermen dilleri": "#708098",
    "Kafkas dilleri": "#a8b6c8",
    "Diğer Sami dilleri": "#64748b",
    "Diğer": "#64748b",
    "Bilinmiyor (??)": "#536278",
}

SURFACE = "#f8f9fb"
SURFACE_DARK = "#0b0e14"
INK = "#0f172a"
INK_2 = "#475569"
MUTED = "#64748b"
GRID = "#e2e8f0"

# Aile içi açıklık kayması: ton korunur, yalnız açıklık ince ayarlanır.
_WITHIN = [0.0, -0.09, 0.09, -0.05, 0.05, -0.13, 0.13, -0.02, 0.02]


def _hex_to_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore


def _rgb_to_hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c * 255))):02x}" for c in rgb)


def _shift_lightness(hex_color: str, amount: float) -> str:
    """Rengi beyaza/siyaha doğru kaydırır (hue korunur)."""
    r, g, b = _hex_to_rgb(hex_color)
    if amount >= 0:
        out = tuple(c + (1.0 - c) * amount for c in (r, g, b))
    else:
        out = tuple(c * (1.0 + amount) for c in (r, g, b))
    return _rgb_to_hex(out)


def family_color(family: str, dark: bool = False) -> str:
    hue = FAMILY_HUE.get(family)
    if dark:
        return HUE_HEX_DARK[hue] if hue else NEUTRAL_DARK.get(family, "#64748b")
    return HUE_HEX[hue] if hue else NEUTRAL.get(family, "#8b98ab")


def build(languages_by_family: dict[str, list[str]], dark: bool = False) -> dict[str, str]:
    """{dil kısaltması: hex}. Diller sıklık sırasına göre verilmeli."""
    out: dict[str, str] = {}
    for family, langs in languages_by_family.items():
        base = family_color(family, dark=dark)
        for i, lang in enumerate(langs):
            out[lang] = _shift_lightness(base, _WITHIN[i % len(_WITHIN)])
    return out


def ordinal_ramp(family: str, n: int, dark: bool = False) -> list[str]:
    """Bir aile yalnızlaştırıldığında dilleri için tek-ton rampa."""
    base = family_color(family, dark=dark)
    if n <= 1:
        return [base]
    return [_shift_lightness(base, -0.22 + 0.5 * i / (n - 1)) for i in range(n)]
