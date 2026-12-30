"""Web remote theme preference resolution (light/dark dual-mode blocks + dynamic wallpaper support)."""
import json
import os
import plistlib

import config


def _resolve_theme_dict(theme_dict, theme_id, use_24h):
    name = theme_dict.get("displayName") or theme_dict.get("name") or "Custom Palette"
    accent = theme_dict.get("primaryAccentHex") or theme_dict.get("accent") or "#D69438"
    accent2 = theme_dict.get("secondaryAccentHex") or theme_dict.get("accent2") or "#BD7A52"
    surface = theme_dict.get("primarySurfaceHex") or theme_dict.get("surface") or "#171719"
    card_border = theme_dict.get("cardBorderHex") or theme_dict.get("cardBorder") or theme_dict.get("card_border") or "rgba(255, 255, 255, 0.10)"
    badge_fill = theme_dict.get("badgeFillHex") or theme_dict.get("badgeFill") or theme_dict.get("badge_fill") or "rgba(255, 255, 255, 0.06)"

    shape = theme_dict.get("shapeStyle") or theme_dict.get("shape") or "soft"
    if shape == "sharp":
        default_card_r, default_ctrl_r = 4, 4
    elif shape == "native":
        default_card_r, default_ctrl_r = 10, 8
    else:
        default_card_r, default_ctrl_r = 20, 18

    card_radius = theme_dict.get("cardRadius") or theme_dict.get("card_radius") or default_card_r
    control_radius = theme_dict.get("controlRadius") or theme_dict.get("control_radius") or default_ctrl_r
    shadow = theme_dict.get("shadowStrength") or theme_dict.get("shadow_strength") or theme_dict.get("shadow", 1.0)
    label_style = theme_dict.get("labelStyle") or theme_dict.get("label_style") or "caps"
    mono = bool(theme_dict.get("isMonochrome") or theme_dict.get("mono", False))

    light_ov = theme_dict.get("lightOverrides") or theme_dict.get("light") or {}
    dark_ov = theme_dict.get("darkOverrides") or theme_dict.get("dark") or {}

    text_color = theme_dict.get("textColorHex") or theme_dict.get("textHex") or theme_dict.get("text")
    light_text = light_ov.get("textHex") or light_ov.get("text") or text_color or "#14151a"
    dark_text = dark_ov.get("textHex") or dark_ov.get("text") or text_color or "#ffffff"

    light_block = {
        "canvas": light_ov.get("canvasHex") or light_ov.get("canvas") or "#f5f5f5",
        "sidebar": light_ov.get("sidebarHex") or light_ov.get("sidebar") or "#fafafa",
        "card": light_ov.get("cardHex") or light_ov.get("card") or "#ffffff",
        "border": light_ov.get("borderHex") or light_ov.get("border") or "#e5e5e5",
        "badge_fill": light_ov.get("badgeFillHex") or light_ov.get("badge_fill") or "rgba(0, 0, 0, 0.045)",
        "well": light_ov.get("wellHex") or light_ov.get("well") or theme_dict.get("wellWashHex") or theme_dict.get("well") or "rgba(0, 0, 0, 0.045)",
        "accent": light_ov.get("accentHex") or light_ov.get("accent") or accent,
        "text": light_text,
    }

    dark_block = {
        "canvas": dark_ov.get("canvasHex") or dark_ov.get("canvas") or "#0a0a0b",
        "sidebar": dark_ov.get("sidebarHex") or dark_ov.get("sidebar") or "#111113",
        "card": dark_ov.get("cardHex") or dark_ov.get("card") or theme_dict.get("primarySurfaceHex") or theme_dict.get("surface") or "#171719",
        "border": dark_ov.get("borderHex") or dark_ov.get("border") or theme_dict.get("cardBorderHex") or theme_dict.get("cardBorder") or theme_dict.get("card_border") or "rgba(255, 255, 255, 0.10)",
        "badge_fill": dark_ov.get("badgeFillHex") or dark_ov.get("badge_fill") or theme_dict.get("badgeFillHex") or theme_dict.get("badgeFill") or theme_dict.get("badge_fill") or "rgba(255, 255, 255, 0.06)",
        "well": dark_ov.get("wellHex") or dark_ov.get("well") or theme_dict.get("wellWashHex") or theme_dict.get("well") or "rgba(0, 0, 0, 0.30)",
        "accent": dark_ov.get("accentHex") or dark_ov.get("accent") or accent,
        "text": dark_text,
    }

    return {
        "success": True,
        "theme_id": theme_id,
        "name": name,
        "accent": accent,
        "accent2": accent2,
        "surface": surface,
        "card_border": card_border,
        "badge_fill": badge_fill,
        "text": text_color,
        "use_24h": use_24h,
        "shape": shape,
        "card_radius": card_radius,
        "control_radius": control_radius,
        "shadow": shadow,
        "label_style": label_style,
        "mono": mono,
        "light": light_block,
        "dark": dark_block,
    }


def _theme_pref():
    bundle_id = (os.environ.get("CADENCE_BUNDLE_ID") or "com.evilkittens.cadence").strip()
    plist_path = os.path.expanduser(f"~/Library/Preferences/{bundle_id}.plist")
    if not os.path.exists(plist_path):
        legacy_path = os.path.expanduser("~/Library/Preferences/com.antigravity.cadence.plist")
        if os.path.exists(legacy_path):
            plist_path = legacy_path
    theme_id = "cadenceSignature"
    use_24h = False
    if os.path.exists(plist_path):
        try:
            with open(plist_path, "rb") as f:
                pl = plistlib.load(f)
                theme_id = (
                    pl.get("CadenceActiveThemeId.host")
                    or pl.get("CadenceActiveThemeId.standalone")
                    or pl.get("CadenceActiveThemeId")
                    or "cadenceSignature"
                )
                use_24h = bool(pl.get("CadenceUse24HourTime", False))
        except Exception:
            pass

    active_theme_file = os.path.join(getattr(config, "APP_SUPPORT_DIR", ""), "active_theme.json")
    has_host_active_theme = False
    if os.path.exists(active_theme_file):
        try:
            with open(active_theme_file, "r", encoding="utf-8") as f:
                at = json.load(f)
            if isinstance(at, dict) and at.get("id"):
                theme_id = str(at["id"])
                has_host_active_theme = True
                if theme_id == "dynamic_wallpaper" and isinstance(at.get("palette"), dict):
                    return _resolve_theme_dict(at["palette"], theme_id, use_24h)
        except Exception:
            pass

    if not has_host_active_theme:
        synced_path = os.path.join(getattr(config, "APP_SUPPORT_DIR", ""), "state", "synced_theme.json")
        if os.path.exists(synced_path):
            try:
                with open(synced_path, "r", encoding="utf-8") as f:
                    synced = json.load(f)
                if (
                    isinstance(synced, dict)
                    and str(synced.get("theme_id") or "") != "dynamic_wallpaper"
                    and synced.get("accent")
                ):
                    if isinstance(synced.get("light"), dict) and isinstance(synced.get("dark"), dict):
                        return {**synced, "success": True}
                    return _resolve_theme_dict(
                        synced,
                        str(synced.get("theme_id") or "custom"),
                        bool(synced.get("use_24h", False)),
                    )
            except Exception:
                pass

    custom_themes_file = os.path.join(getattr(config, "APP_SUPPORT_DIR", ""), "custom_themes.json")
    if os.path.exists(custom_themes_file):
        try:
            with open(custom_themes_file, "r", encoding="utf-8") as f:
                for ct in json.load(f):
                    if ct.get("id") == theme_id:
                        return _resolve_theme_dict(ct, theme_id, use_24h)
        except Exception:
            pass

    themes_json_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "themes.json")
    if os.path.exists(themes_json_path):
        try:
            with open(themes_json_path, "r", encoding="utf-8") as f:
                for bt in json.load(f):
                    if bt.get("id") == theme_id:
                        return _resolve_theme_dict(bt, theme_id, use_24h)
        except Exception:
            pass

    return _resolve_theme_dict({
        "id": theme_id,
        "name": "Cadence Amber",
        "accent": "#D69438",
        "accent2": "#BD7A52",
        "surface": "#191512",
        "cardBorder": "#38291e",
        "badgeFill": "#291c13",
        "shape": "soft",
    }, theme_id, use_24h)
