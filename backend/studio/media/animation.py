from __future__ import annotations

import math
import os
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

from .composition import ACCENTS, text_value

PALETTES = {
    "motion_graphics": ("#11152d", "#fbf5e9", "#282f54", "#363e65"),
    "mascot": ("#204338", "#fff2d9", "#325748", "#527765"),
    "doodle": ("#f3e4c7", "#30283b", "#e7d6b6", "#c7b999"),
    "comics": ("#301b42", "#fff4dc", "#532b61", "#734577"),
}


def font_source(bold: bool) -> str | None:
    family = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    candidates = [Path("/usr/share/fonts/truetype/dejavu") / family]
    if os.name == "nt":
        family = "arialbd.ttf" if bold else "arial.ttf"
        candidates.append(
            Path(os.environ.get("SystemRoot", "C:/Windows")) / "Fonts" / family
        )
    return next((str(path) for path in candidates if path.is_file()), None)


@lru_cache(maxsize=80)
def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    source = font_source(bold)
    return (
        ImageFont.truetype(source, size)
        if source
        else ImageFont.load_default(size=size)
    )


def wrap(draw: ImageDraw.ImageDraw, text: str, face, available: float) -> list[str]:
    lines: list[str] = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}" if line else word
        if line and draw.textlength(candidate, face) > available:
            lines.append(line)
            line = word
        else:
            line = candidate
        if draw.textlength(line, face) > available:
            remainder = line
            line = ""
            for character in remainder:
                if line and draw.textlength(line + character, face) > available:
                    lines.append(line)
                    line = ""
                line += character
    if line:
        lines.append(line)
    return lines


def fit(
    draw: ImageDraw.ImageDraw,
    text: str,
    size: int,
    bold: bool,
    width: float,
    max_lines: int,
):
    for point in range(size, max(8, size // 2) - 1, -1):
        face = font(point, bold)
        lines = wrap(draw, text, face, width)
        if len(lines) <= max_lines:
            return face, point, lines
    limited = lines[:max_lines]
    limited[-1] += "…"
    while draw.textlength(limited[-1], face) > width and len(limited[-1]) > 1:
        limited[-1] = limited[-1][:-2] + "…"
    return face, point, limited


def mix(first: str, second: str, factor: float) -> tuple[int, int, int]:
    return tuple(
        round(a + (b - a) * factor)
        for a, b in zip(ImageColor.getrgb(first), ImageColor.getrgb(second))
    )


def ellipse(
    draw: ImageDraw.ImageDraw, x: float, y: float, radius: float, **kwargs
) -> None:
    draw.ellipse((x - radius, y - radius, x + radius, y + radius), **kwargs)


def diagram(
    draw: ImageDraw.ImageDraw,
    motif: str,
    x: float,
    y: float,
    r: float,
    now: float,
    ink: str,
    accent: str,
    muted: str,
    style: str,
) -> None:
    speed = now * (1.7 if style == "comics" else 1.15)
    edge = max(2, round(r * 0.025))
    if motif == "orbit":
        for level in (0.44, 0.76, 1.0):
            ellipse(draw, x, y, r * level, outline=muted, width=edge)
        ellipse(draw, x, y, r * 0.22, fill=accent)
        for index, level in enumerate((0.44, 0.76, 1.0)):
            a = speed * (1 + index * 0.3) + index * 2.1
            ellipse(
                draw,
                x + r * level * math.cos(a),
                y + r * level * math.sin(a),
                r * (0.105 - index * 0.02),
                fill=ink if index == 2 else accent,
            )
    elif motif == "network":
        for index in range(7):
            a = index * math.tau / 7 + speed * 0.15
            radius = r * (0.72 + 0.13 * math.sin(speed * 2 + index))
            px, py = x + radius * math.cos(a), y + radius * math.sin(a)
            draw.line((x, y, px, py), fill=muted, width=edge)
            ellipse(draw, px, py, r * 0.077, fill=accent if index % 2 == 0 else ink)
        ellipse(draw, x, y, r * 0.18, fill=accent)
    elif motif == "signal":
        for row in range(4):
            offset = (row - 1.5) * r * 0.36
            points = [
                (
                    x + r * (index / 12 - 1),
                    y + offset + r * 0.13 * math.sin(index * 0.32 - speed * 2 + row),
                )
                for index in range(25)
            ]
            draw.line(
                points,
                fill=accent if row == 2 else muted,
                width=edge * (2 if row == 2 else 1),
            )
    elif motif == "comparison":
        for column in range(5):
            px = x + (column - 2) * r * 0.37
            height = (column * 0.2 + 0.34 + 0.12 * math.sin(speed * 2 + column)) * r
            draw.rounded_rectangle(
                (px - r * 0.09, y + r * 0.58 - height, px + r * 0.09, y + r * 0.58),
                radius=r * 0.08,
                fill=accent if column == 4 else muted,
            )
    elif motif == "timeline":
        draw.line((x - r * 0.9, y, x + r * 0.9, y), fill=muted, width=edge)
        for column in range(4):
            px = x + (column - 1.5) * r * 0.52
            level = r * (0.38 if column % 2 else -0.38)
            draw.line((px, y, px, y + level), fill=muted, width=edge)
            size = r * (0.1 + 0.03 * math.sin(speed * 3 - column))
            ellipse(draw, px, y + level, size, fill=accent if column % 2 else ink)
    else:
        for index in range(4):
            phase = (speed * 0.23 + index * 0.25) % 1
            ellipse(
                draw,
                x,
                y,
                r * (0.16 + phase * 0.84),
                outline=accent if index == 0 else muted,
                width=edge,
            )
        ellipse(draw, x, y, r * 0.11, fill=ink)


def mascot(
    draw: ImageDraw.ImageDraw,
    x: float,
    y: float,
    r: float,
    now: float,
    ink: str,
    accent: str,
    active: bool,
) -> None:
    y += math.sin(now * 2.8) * r * 0.085
    shadow = r * 0.55
    draw.ellipse((x - shadow, y + r * 0.82, x + shadow, y + r * 1.05), fill="#1a3229")
    for side in (-1, 1):
        px = x + side * r * 0.68
        hand = (px + side * r * 0.46, y - r * (0.05 + math.sin(now * 3 + side) * 0.24))
        draw.line((px, y + r * 0.25, *hand), fill=ink, width=max(2, round(r * 0.10)))
        ellipse(draw, *hand, r * 0.13, fill=accent)
        ellipse(draw, x + side * r * 0.44, y - r * 0.75, r * 0.27, fill=accent)
    draw.rounded_rectangle(
        (x - r * 0.77, y - r * 0.77, x + r * 0.77, y + r * 0.79),
        radius=r * 0.53,
        fill=accent,
    )
    for side in (-1, 1):
        eye_y = y - r * 0.12
        eye_x = x + side * r * 0.29
        blink = now % 3.4 < 0.10 and now > 1
        if blink:
            draw.line(
                (eye_x - r * 0.1, eye_y, eye_x + r * 0.1, eye_y),
                fill="#25302e",
                width=2,
            )
        else:
            ellipse(draw, eye_x, eye_y, r * 0.10, fill="#25302e")
    mouth = r * (0.07 + (0.1 * abs(math.sin(now * 19)) if active else 0))
    draw.ellipse(
        (x - r * 0.16, y + r * 0.27 - mouth, x + r * 0.16, y + r * 0.27 + mouth),
        fill="#25302e",
    )


class Animation:
    def __init__(self, width: int, height: int, style: str, title: str, topic: str):
        scale = min(1.0, 640 / min(width, height), 1024 / max(width, height))
        self.width = max(2, round(width * scale) // 2 * 2)
        self.height = max(2, round(height * scale) // 2 * 2)
        self.style = style
        self.title = text_value(title, 62)
        self.topic = text_value(topic, 70)
        self.background, self.ink, self.panel, self.muted = PALETTES[style]
        original = Image.new("RGB", (self.width, self.height), self.background)
        draw = ImageDraw.Draw(original)
        for y in range(self.height):
            color = mix(self.background, self.panel, 0.36 * (y / self.height) ** 2)
            draw.line((0, y, self.width, y), fill=color)
        step = max(12, round(min(self.width, self.height) * 0.052))
        for y in range(step // 2, self.height, step):
            for x in range(step // 2, self.width, step):
                draw.point((x, y), fill=self.muted)
        self.background_image = original

    def frame(
        self,
        scene: dict,
        index: int,
        scene_count: int,
        now: float,
        overall_progress: float,
        caption: str,
        speaking: bool,
    ) -> Image.Image:
        image = self.background_image.copy()
        draw = ImageDraw.Draw(image)
        w, h = image.size
        unit = min(w, h)
        margin = w * 0.085
        accent = ACCENTS[scene["accent"]]
        line_width = max(1, round(unit * 0.004))
        header = self.topic or self.title
        small, _, words = fit(draw, header, round(unit * 0.031), True, w * 0.65, 1)
        draw.text(
            (margin, h * 0.075), " ".join(words), font=small, fill=self.ink, anchor="lm"
        )
        draw.text(
            (w - margin, h * 0.075),
            f"{index + 1}/{scene_count}",
            font=small,
            fill=self.ink,
            anchor="rm",
        )
        draw.line(
            (margin, h * 0.107, w - margin, h * 0.107),
            fill=self.muted,
            width=line_width,
        )

        move = 1 - (1 - min(1, now * 4)) ** 3
        headline = text_value(scene["headline"], 72)
        face, size, lines = fit(draw, headline, round(unit * 0.077), True, w * 0.80, 2)
        top = h * 0.16 + (1 - move) * h * 0.019
        for row, line in enumerate(lines):
            draw.text(
                (margin, top + row * size * 1.13),
                line,
                font=face,
                fill=self.ink,
                anchor="lt",
            )

        panel = (margin, h * 0.35, w - margin, h * 0.72)
        radius = min(unit * 0.052, h * 0.09)
        center_x, center_y = w * 0.5, h * 0.535
        r = min(w * 0.275, h * 0.155)
        if self.style == "comics":
            offset = unit * 0.014
            draw.rectangle(tuple(pos + offset for pos in panel), fill=accent)
            draw.rectangle(
                panel, fill=self.panel, outline=self.ink, width=line_width * 2
            )
            for ray in range(12):
                angle = ray * math.tau / 12 + now * 0.11
                dx, dy = math.cos(angle) * r, math.sin(angle) * r
                draw.line(
                    (
                        center_x + dx * 1.00,
                        center_y + dy * 1.00,
                        center_x + dx * 1.15,
                        center_y + dy * 1.15,
                    ),
                    fill=accent,
                    width=line_width,
                )
        elif self.style == "doodle":
            draw.rounded_rectangle(
                panel,
                radius=radius,
                fill=self.panel,
                outline=self.ink,
                width=line_width,
            )
            inset = unit * 0.009
            draw.rounded_rectangle(
                (
                    panel[0] + inset,
                    panel[1] + inset,
                    panel[2] - inset,
                    panel[3] - inset,
                ),
                radius=radius,
                outline=self.muted,
                width=line_width,
            )
            accent = mix(accent, self.ink, 0.42)
        else:
            draw.rounded_rectangle(
                panel,
                radius=radius,
                fill=self.panel,
                outline=self.muted,
                width=line_width,
            )

        if self.style == "mascot":
            diagram(
                draw,
                scene["motif"],
                center_x + w * 0.13,
                center_y - r * 0.17,
                r * 0.65,
                now,
                self.ink,
                accent,
                self.muted,
                self.style,
            )
            mascot(
                draw,
                center_x - w * 0.13,
                center_y + r * 0.09,
                r * 0.62,
                now,
                self.ink,
                accent,
                speaking,
            )
        else:
            diagram(
                draw,
                scene["motif"],
                center_x,
                center_y,
                r,
                now,
                self.ink,
                accent,
                self.muted,
                self.style,
            )

        if caption:
            face, size, lines = fit(
                draw, caption, round(unit * 0.047), True, w * 0.72, 2
            )
            y = h * 0.815
            box_height = min(h * 0.15, len(lines) * size * 1.2 + unit * 0.045)
            draw.rounded_rectangle(
                (margin, y - box_height / 2, w - margin, y + box_height / 2),
                radius=min(unit * 0.028, box_height * 0.25),
                fill=self.ink,
            )
            for row, line in enumerate(lines):
                offset = (row - (len(lines) - 1) / 2) * size * 1.14
                draw.text(
                    (w / 2, y + offset),
                    line,
                    font=face,
                    fill=self.background,
                    anchor="mm",
                )

        track = (margin, h * 0.924, w - margin, h * 0.924 + line_width)
        draw.rectangle(track, fill=self.muted)
        draw.rectangle(
            (
                track[0],
                track[1],
                track[0] + (track[2] - track[0]) * overall_progress,
                track[3],
            ),
            fill=accent,
        )
        return image
