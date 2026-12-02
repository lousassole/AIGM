# DF Color Map
# Maps Dwarf Fortress color tokens to Hex codes for Godot.

COLOR_MAP = {
    "SAFFRON": "#F4C430",
    "TAUPE_MEDIUM": "#B3A394",
    "DARK_GRAY": "#555555",
    "GRAY": "#808080",
    "BLACK": "#000000",
    "WHITE": "#FFFFFF",
    "RED": "#FF0000",
    "BLUE": "#0000FF",
    "GREEN": "#00FF00",
    "YELLOW": "#FFFF00",
    "ORANGE": "#FFA500",
    "PURPLE": "#800080",
    "BROWN": "#A52A2A",
    "CYAN": "#00FFFF",
    "MAGENTA": "#FF00FF",
    "LIME": "#00FF00",
    "GOLD": "#FFD700",
    "SILVER": "#C0C0C0",
}

def get_hex_color(token: str) -> str:
    return COLOR_MAP.get(token.upper(), "#808080")
