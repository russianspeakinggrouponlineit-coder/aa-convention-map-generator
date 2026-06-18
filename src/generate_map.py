from __future__ import annotations

import argparse
import json
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from html import escape, unescape
from pathlib import Path
from urllib.parse import quote

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas


KML_NS = {"k": "http://www.opengis.net/kml/2.2"}


@dataclass
class Place:
    id: str
    name: str
    layer: str
    description: str
    lat: float
    lng: float
    address: str
    google: str
    apple: str


def load_config(path: Path) -> tuple[Path, dict]:
    config_path = path.resolve()
    with config_path.open("r", encoding="utf-8") as f:
        return config_path.parent.parent, json.load(f)


def clean_html(text: str | None) -> str:
    if not text:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"<img[^>]*>", "", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def slugify(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-zа-я0-9]+", "-", text, flags=re.I).strip("-")
    return text or "place"


def google_url(address: str) -> str:
    return "https://www.google.com/maps/search/?api=1&query=" + quote(address)


def apple_url(address: str) -> str:
    return "https://maps.apple.com/?q=" + quote(address)


def address_for(name: str, config: dict) -> str:
    if name in config.get("addresses", {}):
        return config["addresses"][name]

    lower_name = name.lower()
    for rule in config.get("address_rules", []):
        fragments = [fragment.lower() for fragment in rule.get("contains", [])]
        if fragments and all(fragment in lower_name for fragment in fragments):
            return rule["address"]

    return f"{name}, Akron, OH"


def parse_kml(kml_path: Path, config: dict) -> dict:
    root = ET.parse(kml_path).getroot()
    doc_name = clean_html(root.findtext(".//k:Document/k:name", default="", namespaces=KML_NS))
    doc_desc = clean_html(root.findtext(".//k:Document/k:description", default="", namespaces=KML_NS))
    places: list[Place] = []

    for folder in root.findall(".//k:Folder", KML_NS):
        layer = clean_html(folder.findtext("k:name", default="Other", namespaces=KML_NS))
        for placemark in folder.findall("k:Placemark", KML_NS):
            name = clean_html(placemark.findtext("k:name", default="Untitled", namespaces=KML_NS))
            description = clean_html(placemark.findtext("k:description", default="", namespaces=KML_NS))
            coord_text = placemark.findtext(".//k:coordinates", default="", namespaces=KML_NS).strip()
            if not coord_text:
                continue
            lng, lat, *_ = [float(part) for part in coord_text.split(",")]
            address = address_for(name, config)
            places.append(
                Place(
                    id=slugify(f"{layer}-{name}"),
                    name=name,
                    layer=layer,
                    description=description,
                    lat=lat,
                    lng=lng,
                    address=address,
                    google=google_url(address),
                    apple=apple_url(address),
                )
            )

    return {"name": doc_name, "description": doc_desc, "places": places}


def classify(place: Place) -> str | None:
    lower = place.name.lower()
    if "конференц" in lower or "гостиниц" in lower:
        return "hotel"
    if "регистрац" in lower:
        return "registration"
    if "университет" in lower:
        return "university"
    if "стадион" in lower:
        return "stadium"
    if "дом доктора боба" in lower:
        return "dr_bob_home"
    if "могила" in lower and "боб" in lower:
        return "dr_bob_grave"
    return None


def project(lng: float, lat: float, width: int, height: int, bounds: dict) -> tuple[float, float]:
    x = (lng - bounds["west"]) / (bounds["east"] - bounds["west"]) * width
    y = (bounds["north"] - lat) / (bounds["north"] - bounds["south"]) * height
    return x, y


def declutter(points: dict[str, tuple[float, float]], width: int, height: int, min_dist: int = 50) -> dict[str, list[float]]:
    shifted = {key: [x, y] for key, (x, y) in points.items()}
    keys = list(shifted)
    for _ in range(120):
        moved = False
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                a, b = keys[i], keys[j]
                ax, ay = shifted[a]
                bx, by = shifted[b]
                dx, dy = bx - ax, by - ay
                dist = math.hypot(dx, dy) or 0.01
                if dist < min_dist:
                    push = (min_dist - dist) / 2
                    ux, uy = dx / dist, dy / dist
                    shifted[a][0] -= ux * push
                    shifted[a][1] -= uy * push
                    shifted[b][0] += ux * push
                    shifted[b][1] += uy * push
                    moved = True
        for key in keys:
            shifted[key][0] = min(max(shifted[key][0], 24), width - 24)
            shifted[key][1] = min(max(shifted[key][1], 24), height - 24)
        if not moved:
            break
    return shifted


def text_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> tuple[int, int]:
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0], box[3] - box[1]


def display_name(name: str) -> str:
    return name.replace("_|", " / ")


def compact_address(address: str) -> str:
    parts = [part.strip() for part in address.split(",")]
    for index, part in enumerate(parts):
        if any(char.isdigit() for char in part):
            return ", ".join(parts[index:])
    return address


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if not current or text_size(draw, candidate, font)[0] <= max_width:
            current = candidate
            continue
        lines.append(current)
        current = word
    if current:
        lines.append(current)
    return lines or [text]


def fit_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_width: int) -> str:
    if text_size(draw, text, font)[0] <= max_width:
        return text
    suffix = "..."
    while text and text_size(draw, text.rstrip() + suffix, font)[0] > max_width:
        text = text[:-1]
    return text.rstrip() + suffix if text else suffix


def draw_label(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    text: str,
    fill: str,
    font: ImageFont.FreeTypeFont,
    anchor: str,
    subtext: str | None = None,
    subfont: ImageFont.FreeTypeFont | None = None,
) -> tuple[float, float, float, float]:
    tw, th = text_size(draw, text, font)
    subfont = subfont or font
    stw, sth = text_size(draw, subtext, subfont) if subtext else (0, 0)
    pad_x, pad_y = 7, 5
    box_w = max(tw, stw) + pad_x * 2
    box_h = th + (sth + 3 if subtext else 0) + pad_y * 2
    rx = x - box_w if anchor == "right" else x
    ry = y
    draw.rounded_rectangle((rx, ry, rx + box_w, ry + box_h), radius=8, fill="white", outline=fill, width=2)
    draw.text((rx + pad_x, ry + pad_y - 1), text, fill=fill, font=font)
    if subtext:
        draw.text((rx + pad_x, ry + pad_y + th + 2), subtext, fill="#475569", font=subfont)
    return (rx, ry, rx + box_w, ry + box_h)


def image_rect_to_pdf(rect: tuple[float, float, float, float], img_x: float, img_y: float, img_h: int, scale: float):
    x1, y1, x2, y2 = rect
    return (img_x + x1 * scale, img_y + (img_h - y2) * scale, img_x + x2 * scale, img_y + (img_h - y1) * scale)


def register_fonts() -> tuple[str, str]:
    font_regular = "C:/Windows/Fonts/arial.ttf"
    font_bold = "C:/Windows/Fonts/arialbd.ttf"
    pdfmetrics.registerFont(TTFont("Arial", font_regular))
    pdfmetrics.registerFont(TTFont("Arial-Bold", font_bold))
    return font_regular, font_bold


def draw_hotel_icon(draw: ImageDraw.ImageDraw, mx: float, my: float):
    draw.ellipse((mx - 16, my - 16, mx + 16, my + 16), outline="white", width=3)
    draw.polygon(
        ((mx, my - 12), (mx - 12, my + 10), (mx + 12, my + 10)),
        outline="white",
    )
    draw.line((mx, my - 12, mx - 12, my + 10), fill="white", width=3)
    draw.line((mx - 12, my + 10, mx + 12, my + 10), fill="white", width=3)
    draw.line((mx + 12, my + 10, mx, my - 12), fill="white", width=3)
    aa_font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 10)
    label = "AA"
    tw, th = text_size(draw, label, aa_font)
    draw.text((mx - tw / 2, my - th / 2 + 2), label, fill="white", font=aa_font)


def render_image(project_root: Path, data: dict, config: dict, out_jpeg: Path) -> tuple[tuple[int, int], dict, dict, dict]:
    font_regular, font_bold = register_fonts()
    base = Image.open(project_root / config["base_map"]).convert("RGB")
    overlay = Image.new("RGBA", base.size, (255, 255, 255, 0))
    draw = ImageDraw.Draw(overlay)
    width, height = base.size

    font_num = ImageFont.truetype(font_bold, 16)
    font_title = ImageFont.truetype(font_bold, 24)
    font_label = ImageFont.truetype(font_bold, 17)
    font_label_address = ImageFont.truetype(font_regular, 12)
    font_small = ImageFont.truetype(font_regular, 15)

    places: list[Place] = data["places"]
    anchors = {p.id: project(p.lng, p.lat, width, height, config["bounds"]) for p in places}
    shifted = declutter(anchors, width, height)
    for place in places:
        offset = config.get("marker_offsets", {}).get(place.name)
        if offset:
            shifted[place.id][0] += offset[0]
            shifted[place.id][1] += offset[1]
            shifted[place.id][0] = min(max(shifted[place.id][0], 24), width - 24)
            shifted[place.id][1] = min(max(shifted[place.id][1], 24), height - 24)

    draw.rectangle((0, 0, width, 44), fill=(255, 255, 255, 232))
    draw.text((22, 11), config["event_title"], fill="#172033", font=font_title)

    for place in places:
        ax, ay = anchors[place.id]
        mx, my = shifted[place.id]
        if abs(ax - mx) + abs(ay - my) > 4:
            draw.line((ax, ay, mx, my), fill="#64748b", width=2)
            draw.ellipse((ax - 3, ay - 3, ax + 3, ay + 3), fill="#64748b")

    for idx, place in enumerate(places, start=1):
        mx, my = shifted[place.id]
        color = config["colors"].get(place.layer, "#475569")
        kind = classify(place)
        if kind == "hotel":
            radius = 23
        elif place.layer == "Еда":
            radius = 11
        else:
            radius = 15
        draw.ellipse((mx - radius - 4, my - radius - 4, mx + radius + 4, my + radius + 4), fill="white")
        draw.ellipse((mx - radius, my - radius, mx + radius, my + radius), fill=color)
        if kind == "hotel":
            draw_hotel_icon(draw, mx, my)
        else:
            marker_font = ImageFont.truetype(font_bold, 13) if place.layer == "Еда" else font_num
            label = str(idx)
            tw, th = text_size(draw, label, marker_font)
            draw.text((mx - tw / 2, my - th / 2 - 1), label, fill="white", font=marker_font)

    label_rects = {}
    for place in places:
        kind = classify(place)
        if not kind or kind not in config.get("labels", {}):
            continue
        mx, my = shifted[place.id]
        ox, oy, anchor = config["label_offsets"][kind]
        color = config["colors"].get(place.layer, "#475569")
        label_address = compact_address(place.address) if kind in {"hotel", "stadium"} else None
        rect = draw_label(draw, mx + ox, my + oy, config["labels"][kind], color, font_label, anchor, label_address, font_label_address)
        label_rects[place.id] = rect
        lx = rect[0] if anchor == "left" else rect[2]
        ly = (rect[1] + rect[3]) / 2
        draw.line((mx, my, lx, ly), fill=color, width=2)

    legend_x, legend_y = width - 270, height - 128
    draw.rounded_rectangle((legend_x, legend_y, width - 18, height - 18), radius=10, fill=(255, 255, 255, 235), outline="#d9e2ef", width=2)
    draw.text((legend_x + 14, legend_y + 10), "Legend", fill="#172033", font=ImageFont.truetype(font_bold, 17))
    for i, (layer, color) in enumerate(config["colors"].items()):
        y = legend_y + 39 + i * 25
        draw.ellipse((legend_x + 16, y, legend_x + 31, y + 15), fill=color)
        draw.text((legend_x + 40, y - 2), layer, fill="#334155", font=font_small)

    out = Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")
    out.save(out_jpeg, quality=92)
    list_width = int(config.get("list_panel_width", 380))
    gap = 16
    final = Image.new("RGB", (width + list_width, height), "#f8fafc")
    final.paste(out, (0, 0))
    panel_draw = ImageDraw.Draw(final)
    panel_x = width
    panel_draw.rectangle((panel_x, 0, width + list_width, height), fill="#f8fafc")
    panel_draw.line((panel_x, 0, panel_x, height), fill="#cbd5e1", width=2)
    panel_draw.text((panel_x + 20, 18), "Список мест", fill="#172033", font=ImageFont.truetype(font_bold, 22))

    list_rects = {}
    y = 62
    row_gap = 1
    row_h = 34
    name_font = ImageFont.truetype(font_bold, 12)
    address_font = ImageFont.truetype(font_regular, 11)
    for idx, place in enumerate(places, start=1):
        color = config["colors"].get(place.layer, "#475569")
        if y + row_h > height - 18:
            break
        text_max_width = list_width - 72
        name_line = fit_text(panel_draw, display_name(place.name), name_font, text_max_width)
        address_line = fit_text(panel_draw, compact_address(place.address), address_font, text_max_width)
        panel_draw.rounded_rectangle((panel_x + 14, y, width + list_width - 14, y + row_h), radius=6, fill="white", outline="#d9e2ef", width=1)
        badge_x = panel_x + 34
        badge_y = y + row_h / 2
        panel_draw.ellipse((badge_x - 10, badge_y - 10, badge_x + 10, badge_y + 10), fill=color)
        panel_draw.text((badge_x, badge_y), str(idx), fill="white", font=ImageFont.truetype(font_bold, 10), anchor="mm")
        panel_draw.text((panel_x + 52, y + 4), name_line, fill="#172033", font=name_font)
        panel_draw.text((panel_x + 52, y + 18), address_line, fill="#334155", font=address_font)
        list_rects[place.id] = (panel_x + 14, y, width + list_width - 14, y + row_h)
        y += row_h + row_gap

    pdf_rects = {place_id: [rect] for place_id, rect in label_rects.items()}
    for place_id, rect in list_rects.items():
        pdf_rects.setdefault(place_id, []).append(rect)

    final.save(out_jpeg, quality=92)
    return final.size, anchors, shifted, pdf_rects, list_rects, label_rects


def render_pdf(data: dict, config: dict, out_jpeg: Path, out_pdf: Path, image_size, shifted, click_rects):
    img_w, img_h = image_size
    page_w, page_h = landscape(letter)
    margin = 0.28 * 72
    scale = min((page_w - margin * 2) / img_w, (page_h - margin * 2) / img_h)
    draw_w, draw_h = img_w * scale, img_h * scale
    img_x, img_y = (page_w - draw_w) / 2, (page_h - draw_h) / 2

    c = canvas.Canvas(str(out_pdf), pagesize=landscape(letter))
    c.setTitle(config["event_title"])
    c.drawImage(ImageReader(str(out_jpeg)), img_x, img_y, draw_w, draw_h)

    places: list[Place] = data["places"]
    for place in places:
        mx, my = shifted[place.id]
        px = img_x + mx * scale
        py = img_y + (img_h - my) * scale
        kind = classify(place)
        if kind == "hotel":
            r = 29 * scale
        elif place.layer == "Еда":
            r = 16 * scale
        else:
            r = 23 * scale
        c.linkURL(place.google, (px - r, py - r, px + r, py + r), relative=0, thickness=1, color=colors.HexColor("#ffdf3d"))
        for rect in click_rects.get(place.id, []):
            c.linkURL(place.google, image_rect_to_pdf(rect, img_x, img_y, img_h, scale), relative=0, thickness=0)

    c.showPage()
    c.setFont("Arial-Bold", 22)
    c.drawString(0.55 * 72, 7.15 * 72, "Address Links")
    c.setFont("Arial", 9)
    c.drawString(0.57 * 72, 6.92 * 72, "Google and Apple Maps links use names and street addresses.")

    for idx, place in enumerate(places, start=1):
        col = 0 if idx <= 10 else 1
        row = idx - 1 if idx <= 10 else idx - 11
        x = (0.45 if col == 0 else 5.58) * 72
        y = 6.48 * 72 - row * 0.62 * 72
        color = config["colors"].get(place.layer, "#475569")
        c.setFillColor(colors.white)
        c.setStrokeColor(colors.HexColor("#d9e2ef"))
        c.roundRect(x, y - 0.48 * 72, 4.78 * 72, 0.53 * 72, 5, stroke=1, fill=1)
        c.setFillColor(colors.HexColor(color))
        c.rect(x, y - 0.48 * 72, 0.22 * 72, 0.53 * 72, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Arial-Bold", 6)
        c.drawCentredString(x + 0.11 * 72, y - 0.22 * 72, str(idx))
        c.setFillColor(colors.HexColor("#172033"))
        c.setFont("Arial-Bold", 7.5)
        c.drawString(x + 0.34 * 72, y - 0.08 * 72, place.name[:46])
        c.setFillColor(colors.HexColor("#64748b"))
        c.setFont("Arial", 5.9)
        c.drawString(x + 0.34 * 72, y - 0.21 * 72, place.address[:66])
        c.setFillColor(colors.HexColor("#0f766e"))
        c.setFont("Arial-Bold", 6.0)
        c.drawRightString(x + 3.92 * 72, y - 0.35 * 72, "Google")
        c.drawRightString(x + 4.54 * 72, y - 0.35 * 72, "Apple")
        c.linkURL(place.google, (x + 3.38 * 72, y - 0.46 * 72, x + 4.02 * 72, y - 0.03 * 72), relative=0, thickness=0)
        c.linkURL(place.apple, (x + 4.08 * 72, y - 0.46 * 72, x + 4.62 * 72, y - 0.03 * 72), relative=0, thickness=0)

    c.save()


def render_json(data: dict, out_json: Path):
    rows = []
    for place in data["places"]:
        rows.append({key: getattr(place, key) for key in ("id", "name", "layer", "description", "lat", "lng", "address", "google", "apple")})
    out_json.write_text(json.dumps({"name": data["name"], "description": data["description"], "places": rows}, ensure_ascii=False, indent=2), encoding="utf-8")


def render_wordpress_html(data: dict, config: dict, image_size, shifted, list_rects, label_rects, out_html: Path, image_url: str | None = None, pdf_url: str | None = None):
    image_url = image_url or config["wordpress"]["image_url"]
    pdf_url = pdf_url or config["wordpress"]["pdf_url"]
    google_map_url = config["wordpress"]["google_mymaps_viewer_url"]
    feedback_subject = quote("Фидбек по карте Акрон 2026")
    feedback_body = quote(
        "Здравствуйте!\n\n"
        "Что нужно исправить или добавить:\n\n"
        "Место или адрес:\n\n"
        "Комментарий:"
    )
    feedback_url = f"mailto:info@russianspeakingaa.org?subject={feedback_subject}&body={feedback_body}"
    width, height = image_size

    hotspot_lines = []
    marker_data_lines = []
    label_data_lines = []
    list_data_lines = []
    for place in data["places"]:
        x, y = shifted[place.id]
        classes = ["aa-map-hotspot"]
        tooltip = f"{display_name(place.name)}\n{place.address}"
        kind = classify(place)
        if kind == "hotel":
            classes.append("hotel")
        elif place.layer == "Еда":
            classes.append("food")
        marker_data_lines.append(
            "    "
            + json.dumps(
                {
                    "name": display_name(place.name),
                    "address": place.address,
                    "url": place.google,
                    "x": round(x / width * 100, 4),
                    "y": round(y / height * 100, 4),
                    "kind": kind or ("food" if place.layer == "Еда" else "regular"),
                },
                ensure_ascii=False,
            )
        )
        hotspot_lines.append(
            f'    <a class="{" ".join(classes)}" style="left:{x / width * 100:.2f}%;top:{y / height * 100:.2f}%;" '
            f'href="{escape(place.google)}" target="_blank" rel="noopener" '
            f'title="{escape(tooltip)}" data-tooltip="{escape(tooltip)}" '
            f'data-place-name="{escape(display_name(place.name))}" data-place-address="{escape(place.address)}"></a>'
        )
        rect = label_rects.get(place.id)
        if rect:
            x1, y1, x2, y2 = rect
            label_data_lines.append(
                "    "
                + json.dumps(
                    {
                        "name": display_name(place.name),
                        "address": place.address,
                        "url": place.google,
                        "left": round(x1 / width * 100, 4),
                        "top": round(y1 / height * 100, 4),
                        "right": round(x2 / width * 100, 4),
                        "bottom": round(y2 / height * 100, 4),
                    },
                    ensure_ascii=False,
                )
            )
            hotspot_lines.append(
                f'    <a class="aa-map-label-hotspot" style="left:{x1 / width * 100:.2f}%;top:{y1 / height * 100:.2f}%;'
                f'width:{(x2 - x1) / width * 100:.2f}%;height:{(y2 - y1) / height * 100:.2f}%;" '
                f'href="{escape(place.google)}" target="_blank" rel="noopener" '
                f'title="{escape(tooltip)}" data-tooltip="{escape(tooltip)}" '
                f'data-place-name="{escape(display_name(place.name))}" data-place-address="{escape(place.address)}"></a>'
            )
        rect = list_rects.get(place.id)
        if rect:
            x1, y1, x2, y2 = rect
            list_data_lines.append(
                "    "
                + json.dumps(
                    {
                        "name": display_name(place.name),
                        "address": place.address,
                        "url": place.google,
                        "left": round(x1 / width * 100, 4),
                        "top": round(y1 / height * 100, 4),
                        "right": round(x2 / width * 100, 4),
                        "bottom": round(y2 / height * 100, 4),
                    },
                    ensure_ascii=False,
                )
            )
            hotspot_lines.append(
                f'    <a class="aa-map-list-hotspot" style="left:{x1 / width * 100:.2f}%;top:{y1 / height * 100:.2f}%;'
                f'width:{(x2 - x1) / width * 100:.2f}%;height:{(y2 - y1) / height * 100:.2f}%;" '
                f'href="{escape(place.google)}" target="_blank" rel="noopener" '
                f'title="{escape(tooltip)}" data-tooltip="{escape(tooltip)}" '
                f'data-place-name="{escape(display_name(place.name))}" data-place-address="{escape(place.address)}"></a>'
            )

    html = f"""<meta charset="utf-8">
<style>
  .aa-map-wrap{{max-width:{width}px;margin:0 auto 72px;text-align:center}}
  .aa-map-image{{position:relative;width:100%;line-height:0}}
  .aa-map-image img{{display:block;width:100%;height:auto;border-radius:8px;margin:0 auto}}
  .aa-map-pdf-cover{{position:absolute;inset:0;z-index:1;display:block}}
  .aa-map-hotspot{{position:absolute!important;z-index:20!important;pointer-events:auto!important;display:block!important;transform:translate(-50%,-50%);width:46px;height:46px;border-radius:50%;border:3px solid transparent;background:rgba(255,255,255,.01);text-decoration:none;box-sizing:border-box}}
  .aa-map-list-hotspot{{position:absolute!important;z-index:10!important;pointer-events:auto!important;display:block!important;background:rgba(255,255,255,.01);border-radius:6px;text-decoration:none;box-sizing:border-box}}
  .aa-map-label-hotspot{{position:absolute!important;z-index:8!important;pointer-events:auto!important;display:block!important;background:rgba(255,255,255,.01);border-radius:7px;text-decoration:none;box-sizing:border-box}}
  .aa-map-hotspot.food{{width:26px;height:26px}}
  .aa-map-hotspot.hotel{{width:48px;height:48px}}
  .aa-map-hotspot:hover,.aa-map-hotspot:focus{{border-color:#ffdf3d;background:rgba(255,223,61,.35);box-shadow:0 0 0 5px rgba(255,223,61,.38);outline:none}}
  .aa-map-list-hotspot:hover,.aa-map-list-hotspot:focus,.aa-map-label-hotspot:hover,.aa-map-label-hotspot:focus{{background:rgba(255,223,61,.22);box-shadow:inset 0 0 0 2px #ffdf3d;outline:none}}
  .aa-map-hotspot::after,.aa-map-list-hotspot::after,.aa-map-label-hotspot::after{{content:attr(data-tooltip);position:absolute;z-index:20;display:none;left:50%;bottom:calc(100% + 8px);transform:translateX(-50%);min-width:190px;max-width:280px;padding:8px 10px;border-radius:7px;background:#172033;color:#fff;font:700 12px/1.35 Arial,sans-serif;text-align:left;white-space:pre-line;box-shadow:0 8px 20px rgba(0,0,0,.22)}}
  .aa-map-list-hotspot::after{{left:auto;right:0;transform:none}}
  .aa-map-hotspot:hover::after,.aa-map-hotspot:focus::after,.aa-map-list-hotspot:hover::after,.aa-map-list-hotspot:focus::after,.aa-map-label-hotspot:hover::after,.aa-map-label-hotspot:focus::after{{display:block}}
  @media (hover:none), (pointer:coarse){{
    .aa-map-hotspot{{width:2.45%!important;height:4.45%!important;border-width:0;background:rgba(255,255,255,.01);touch-action:manipulation;-webkit-tap-highlight-color:rgba(255,223,61,.35)}}
    .aa-map-hotspot.food{{width:1.8%!important;height:3.3%!important}}
    .aa-map-hotspot.hotel{{width:3.25%!important;height:5.95%!important}}
    .aa-map-pdf-cover{{display:none}}
    .aa-map-label-hotspot{{pointer-events:none!important}}
    .aa-map-hotspot::after,.aa-map-list-hotspot::after,.aa-map-label-hotspot::after{{display:none!important;content:none!important}}
    .aa-map-hotspot:hover,.aa-map-hotspot:focus{{border-color:transparent;background:rgba(255,255,255,.01);box-shadow:none}}
    .aa-map-hotspot:active{{background:rgba(255,223,61,.28);box-shadow:0 0 0 6px rgba(255,223,61,.24)}}
  }}
  .aa-map-buttons{{display:flex;gap:10px;flex-wrap:wrap;justify-content:flex-start;margin-top:14px;line-height:normal}}
  .aa-map-btn{{border-radius:8px;padding:11px 16px;font:700 15px Arial,sans-serif;text-decoration:none;box-shadow:0 4px 14px rgba(0,0,0,.14)}}
</style>

<div class="aa-map-wrap">
  <div class="aa-map-image">
    <img src="{escape(image_url)}" alt="Карта конвенции АА в Акроне">
    <a class="aa-map-pdf-cover" href="{escape(pdf_url)}" target="_blank" rel="noopener" aria-label="Открыть PDF карту"></a>
{chr(10).join(hotspot_lines)}
  </div>

  <div class="aa-map-buttons">
    <a class="aa-map-btn" href="{escape(pdf_url)}" target="_blank" rel="noopener" style="background:#0f766e;color:#fff;">Скачать карту PDF</a>
    <a class="aa-map-btn" href="{escape(google_map_url)}" target="_blank" rel="noopener" style="background:#fff;color:#2563eb;border:2px solid #2563eb;">Открыть Google Maps</a>
    <a class="aa-map-btn" href="{escape(feedback_url)}" style="background:#fff;color:#0f766e;border:2px solid #0f766e;">Сообщить об ошибке</a>
  </div>
</div>

<script>
(function(){{
  var isTouch = window.matchMedia && window.matchMedia('(hover: none), (pointer: coarse)').matches;
  if (!isTouch) return;
  var links = document.querySelectorAll('.aa-map-hotspot, .aa-map-list-hotspot');
  links.forEach(function(link){{
    link.addEventListener('click', function(event){{
      var name = link.getAttribute('data-place-name') || 'это место';
      var address = link.getAttribute('data-place-address') || '';
      event.preventDefault();
      if (window.confirm('Открыть в Google Maps?\\n\\n' + name + (address ? '\\n' + address : ''))) {{
        window.location.href = link.href;
      }}
    }});
  }});
}})();
</script>
"""
    out_html.write_text(html, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Generate Akron AA map JPEG, clickable PDF, JSON, and WordPress HTML.")
    parser.add_argument("--config", default="config/akron.json", help="Path to config JSON.")
    args = parser.parse_args()

    project_root, config = load_config(Path(args.config))
    out_dir = project_root / config.get("output_dir", "dist")
    out_dir.mkdir(parents=True, exist_ok=True)
    basename = config.get("output_basename", "akron-map")

    data = parse_kml(project_root / config["kml"], config)

    out_jpeg = out_dir / f"{basename}.jpeg"
    out_pdf = out_dir / f"{basename}.pdf"
    out_json = out_dir / f"{basename}-places.json"
    out_html = out_dir / "wordpress-embed.html"
    out_preview_html = out_dir / "local-preview.html"

    image_size, _anchors, shifted, pdf_rects, list_rects, label_rects = render_image(project_root, data, config, out_jpeg)
    render_pdf(data, config, out_jpeg, out_pdf, image_size, shifted, pdf_rects)
    render_json(data, out_json)
    render_wordpress_html(data, config, image_size, shifted, list_rects, label_rects, out_html)
    render_wordpress_html(data, config, image_size, shifted, list_rects, label_rects, out_preview_html, image_url=f"{basename}.jpeg", pdf_url=f"{basename}.pdf")

    print(json.dumps({"places": len(data["places"]), "jpeg": str(out_jpeg), "pdf": str(out_pdf), "json": str(out_json), "wordpress_html": str(out_html), "local_preview_html": str(out_preview_html)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
