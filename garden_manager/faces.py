"""Little plant characters with faces that show how each plant is doing.

`icon(crop, status, size)` returns an inline SVG: a simple body shape in the
crop's colours with a face on it. Thriving plants grin with rosy cheeks and
sparkles; struggling ones look worried with a sweat drop; dormant ones snooze.

A crop picks its look in its YAML file:

    icon: {shape: round, color: "#e8503a", accent: "#3f9d4a"}

Shapes: round, pepper, leaf, flower, pod, tree. Without an `icon:` entry the
crop gets a shape from its kind.
"""

from __future__ import annotations

from markupsafe import Markup

INK = "#3b2f2a"
CHEEK = "#ff8fa3"
DEFAULTS = {
    "annual": ("leaf", "#6cc070", "#3f9d4a"),
    "flower": ("flower", "#ff9ec4", "#ffd34d"),
    "shrub": ("round", "#7cc576", "#3f9d4a"),
    "tree": ("tree", "#62b862", "#9a6b45"),
    "perennial": ("leaf", "#7cc576", "#3f9d4a"),
}


def _body(shape: str, color: str, accent: str) -> tuple[str, float, float, float]:
    """SVG for the body, where the face's centre goes, and how big the face is."""
    if shape == "round":
        return (
            f'<circle cx="50" cy="56" r="36" fill="{color}"/>'
            f'<path d="M50 22 l-12 -6 l8 10 l-14 2 l14 4 l-6 10 l10 -8 l10 8 l-6 -10 l14 -4 l-14 -2 l8 -10 z" fill="{accent}"/>'
            f'<ellipse cx="36" cy="42" rx="9" ry="5" fill="#fff" opacity=".35" transform="rotate(-30 36 42)"/>',
            50, 60, 1.35,
        )
    if shape == "pepper":
        return (
            f'<path d="M50 18 c4 -8 12 -10 14 -10" stroke="{accent}" stroke-width="5" fill="none" stroke-linecap="round"/>'
            f'<path d="M30 30 c10 -10 30 -10 40 0 c6 20 0 46 -20 62 c-8 6 -12 2 -12 -4 c0 -22 -14 -36 -8 -58 z" fill="{color}"/>'
            f'<path d="M34 28 q16 -8 32 0 q-16 6 -32 0" fill="{accent}"/>',
            49, 52, 1.05,
        )
    if shape == "leaf":
        return (
            f'<path d="M50 92 C14 76 12 34 50 10 C88 34 86 76 50 92 z" fill="{color}"/>'
            f'<path d="M50 90 L50 24" stroke="{accent}" stroke-width="3" stroke-linecap="round" opacity=".5"/>',
            50, 56, 1.2,
        )
    if shape == "flower":
        petals = "".join(
            f'<circle cx="{50 + 27 * c:.1f}" cy="{50 + 27 * s:.1f}" r="17" fill="{color}"/>'
            for c, s in [(1, 0), (0.309, 0.951), (-0.809, 0.588), (-0.809, -0.588), (0.309, -0.951)]
        )
        return petals + f'<circle cx="50" cy="50" r="25" fill="{accent}"/>', 50, 51, 1.0
    if shape == "pod":
        # a plump curved pod (banana, pea): rotated body with darker tips
        return (
            f'<g transform="rotate(-24 50 54)">'
            f'<circle cx="11" cy="54" r="5" fill="{accent}"/><circle cx="89" cy="54" r="5" fill="{accent}"/>'
            f'<ellipse cx="50" cy="54" rx="40" ry="25" fill="{color}"/>'
            f'<ellipse cx="38" cy="42" rx="12" ry="5" fill="#fff" opacity=".35"/></g>',
            50, 56, 1.05,
        )
    # tree: a round canopy on a little trunk
    return (
        f'<rect x="44" y="66" width="12" height="26" rx="4" fill="{accent}"/>'
        f'<circle cx="50" cy="44" r="34" fill="{color}"/>'
        f'<circle cx="30" cy="30" r="5" fill="#ffd34d"/><circle cx="72" cy="38" r="5" fill="#ffd34d"/>',
        50, 47, 1.3,
    )


def _face(status: str, x: float, y: float) -> str:
    eye_l, eye_r = x - 10, x + 10
    dot = lambda ex: f'<circle cx="{ex}" cy="{y - 4}" r="3.6" fill="{INK}"/><circle cx="{ex + 1.2}" cy="{y - 5.4}" r="1.2" fill="#fff"/>'
    cheeks = f'<ellipse cx="{x - 17}" cy="{y + 4}" rx="5" ry="3.2" fill="{CHEEK}" opacity=".75"/><ellipse cx="{x + 17}" cy="{y + 4}" rx="5" ry="3.2" fill="{CHEEK}" opacity=".75"/>'
    line = f'stroke="{INK}" stroke-width="3" fill="none" stroke-linecap="round"'
    if status == "thriving":
        return (
            f'<path d="M{eye_l - 5} {y - 3} q5 -7 10 0" {line}/><path d="M{eye_r - 5} {y - 3} q5 -7 10 0" {line}/>'
            f'<path d="M{x - 9} {y + 4} q9 12 18 0 z" fill="{INK}"/><path d="M{x - 4} {y + 8} q4 3 8 0" fill="#ff7b8a"/>'
            + cheeks
            + '|' + '<path d="M86 14 l2 6 l6 2 l-6 2 l-2 6 l-2 -6 l-6 -2 l6 -2 z" fill="#ffd34d"/>'
            + '<path d="M12 70 l1.5 4 l4 1.5 l-4 1.5 l-1.5 4 l-1.5 -4 l-4 -1.5 l4 -1.5 z" fill="#ffd34d"/>'
        )
    if status in ("ok", "planned"):
        return dot(eye_l) + dot(eye_r) + f'<path d="M{x - 7} {y + 5} q7 7 14 0" {line}/>' + cheeks
    if status == "watch":
        return dot(eye_l) + dot(eye_r) + f'<path d="M{x - 6} {y + 7} q3 -2 6 0 q3 2 6 0" {line}/>'
    if status == "struggling":
        return (
            f'<path d="M{eye_l - 6} {y - 10} l9 -4" {line}/><path d="M{eye_r + 6} {y - 10} l-9 -4" {line}/>'
            + dot(eye_l) + dot(eye_r)
            + f'<path d="M{x - 7} {y + 10} q7 -7 14 0" {line}/>'
            + '|' + '<path d="M80 18 q-5 8 0 10 q5 -2 0 -10 z" fill="#5fb7f5"/>'
        )
    if status == "dormant":
        return (
            f'<path d="M{eye_l - 5} {y - 4} q5 5 10 0" {line}/><path d="M{eye_r - 5} {y - 4} q5 5 10 0" {line}/>'
            f'<circle cx="{x}" cy="{y + 8}" r="3" fill="{INK}"/>|'
            f'<text x="74" y="22" font-size="16" font-weight="700" fill="#9b59b6" font-family="sans-serif">z</text>'
            f'<text x="84" y="12" font-size="11" font-weight="700" fill="#9b59b6" font-family="sans-serif">z</text>'
        )
    # done
    return f'<path d="M{eye_l - 5} {y - 4} q5 5 10 0" {line}/><path d="M{eye_r - 5} {y - 4} q5 5 10 0" {line}/><path d="M{x - 6} {y + 6} q6 4 12 0" {line}/>'


def icon(crop, status: str, size: int = 48, label: str = "") -> Markup:
    look = getattr(crop, "icon", None) or {}
    shape, color, accent = DEFAULTS.get(getattr(crop, "kind", "annual"), DEFAULTS["annual"])
    shape = look.get("shape", shape)
    color = look.get("color", color)
    accent = look.get("accent", accent)
    body, fx, fy, k = _body(shape, color, accent)
    face, _, extras = _face(status, fx, fy).partition("|")
    face = f'<g transform="translate({fx} {fy}) scale({k}) translate({-fx} {-fy})">{face}</g>{extras}'
    faded = ' opacity=".7"' if status in ("planned", "done") else ""
    title = f"<title>{label}</title>" if label else ""
    return Markup(
        f'<svg class="buddy" width="{size}" height="{size}" viewBox="0 0 100 100" role="img" aria-label="{label}"{faded}>'
        f"{title}{body}{face}</svg>"
    )


def sun(mood: str, size: int = 56) -> Markup:
    """A sunny face for the page header, in the garden's overall mood."""
    rays = "".join(
        f'<rect x="47" y="2" width="6" height="14" rx="3" fill="#ffb800" transform="rotate({a} 50 50)"/>' for a in range(0, 360, 45)
    )
    return Markup(
        f'<svg class="buddy" width="{size}" height="{size}" viewBox="0 0 100 100" aria-hidden="true">{rays}'
        f'<circle cx="50" cy="50" r="30" fill="#ffd34d"/>{_face(mood, 50, 52).replace("|", "")}</svg>'
    )
