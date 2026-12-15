"""Render six original, silent catalog demonstrations using Pillow and FFmpeg."""

import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

WIDTH, HEIGHT, FPS = 480, 320, 24
FRAMES = FPS * 4
OUTPUT = Path(__file__).resolve().parents[1] / "web" / "public" / "style-previews"


def motion_graphics(draw, angle):
    center = (240, 160)
    draw.ellipse((113, 33, 367, 287), outline="#a3acd0", width=2)
    draw.ellipse((147, 67, 333, 253), outline="#a3acd0", width=2)
    for index, color in enumerate(("#f8bd5e", "#e98187", "#9ec9b6")):
        rotation = angle + index * math.tau / 3
        x = center[0] + 115 * math.cos(rotation)
        y = center[1] + 115 * math.sin(rotation)
        draw.line((*center, x, y), fill="#8899c2", width=2)
        draw.ellipse((x - 18, y - 18, x + 18, y + 18), fill=color)
    side = 42 + 10 * math.sin(angle * 2)
    draw.rounded_rectangle((240 - side, 160 - side, 240 + side, 160 + side), 22, fill="#edebff")
    draw.arc((215, 135, 265, 185), angle * 180 / math.pi, angle * 180 / math.pi + 260, fill="#3f4574", width=5)


def mascot(draw, angle):
    bounce = 20 * max(0, math.sin(angle * 2))
    y = 154 - bounce
    draw.ellipse((122 + bounce * 0.35, 252, 358 - bounce * 0.35, 285), fill="#ddb9a7")
    for x, side in ((154, -1), (326, 1)):
        wing = 24 + 16 * math.sin(angle * 6) * side
        draw.ellipse((x - wing, y - 39, x + wing, y + 20), fill="#fff3c9", outline="#573e4a", width=4)
    draw.ellipse((153, y - 78, 327, y + 83), fill="#95b881", outline="#573e4a", width=5)
    draw.ellipse((182, y - 42, 298, y + 64), fill="#eff1ba")
    wink = 2 if math.sin(angle * 2) < -0.91 else 13
    for x in (210, 270):
        draw.ellipse((x - 10, y - wink, x + 10, y + wink), fill="#352e40")
        if wink > 2:
            draw.ellipse((x - 4, y - 8, x + 2, y - 2), fill="#fff")
    draw.arc((219, y + 8, 261, y + 34), 13, 167, fill="#573e4a", width=4)
    for x in (181, 279):
        draw.ellipse((x, y + 16, x + 20, y + 25), fill="#eca58f")
    draw.arc((199, y - 110, 241, y - 62), 105, 250, fill="#573e4a", width=4)
    draw.arc((239, y - 110, 281, y - 62), -70, 73, fill="#573e4a", width=4)


def doodle(draw, angle):
    for y in range(25, HEIGHT, 23):
        draw.line((0, y, WIDTH, y), fill="#e6decd", width=1)
    progress = min(1, angle / (math.tau * 0.66))
    color = "#344b4a"
    outline = [
        (215, 227),
        (215, 210),
        (185, 172),
        (178, 143),
        (181, 117),
        (197, 90),
        (223, 77),
        (252, 75),
        (281, 87),
        (301, 111),
        (306, 137),
        (298, 163),
        (267, 209),
        (266, 226),
        (215, 227),
    ]
    segments = len(outline) - 1
    drawn = min(segments, int(progress * (segments + 4)))
    if drawn:
        draw.line(outline[: drawn + 1], fill=color, width=5, joint="curve")
    if progress > 0.64:
        draw.line([(221, 194), (221, 157), (240, 170), (262, 153), (260, 192)], fill="#cc8651", width=4)
        draw.line([(219, 238), (262, 238), (251, 255), (231, 255)], fill=color, width=5)
    if progress > 0.82:
        for index in range(9):
            ray = math.pi + 0.3 + index * 0.35
            x, y = math.cos(ray), math.sin(ray)
            draw.line((240 + 94 * x, 141 + 94 * y, 240 + 117 * x, 141 + 117 * y), fill="#cc8651", width=4)


def comics(draw, angle):
    split = 205 + 25 * math.sin(angle)
    draw.polygon([(16, 18), (split + 25, 18), (split - 29, 302), (16, 302)], fill="#324b73", outline="#111830", width=5)
    draw.polygon(
        [(split + 37, 18), (464, 18), (464, 302), (split - 17, 302)], fill="#f4b77c", outline="#111830", width=5
    )
    for index in range(19):
        x = 34 + (index * 33) % 140
        y = 39 + (index * 29 + angle * 90) % 225
        draw.line((x, y, x - 9, y + 18), fill="#97b8d5", width=3)
    draw.polygon([(45, 237), (99, 191), (153, 235), (150, 282), (46, 282)], fill="#e5b85d", outline="#111830", width=5)
    draw.polygon([(64, 191), (79, 151), (119, 151), (138, 191), (105, 202)], fill="#111830")
    burst = [
        (
            332 + math.cos(i * math.pi / 8) * (99 if i % 2 else 51),
            140 + math.sin(i * math.pi / 8) * (99 if i % 2 else 51),
        )
        for i in range(16)
    ]
    draw.polygon(burst, fill="#fff3c8", outline="#111830", width=4)
    shift = 17 * math.sin(angle * 2)
    draw.ellipse((287 + shift, 105, 353 + shift, 171), outline="#111830", width=8)
    draw.line((342 + shift, 159, 389 + shift, 205), fill="#111830", width=11)


def documentary(draw, angle):
    draw.ellipse((359, 30, 411, 82), fill="#ffe9bb")
    for i, color in enumerate(("#637985", "#4f6874", "#3b5665")):
        base = 149 + i * 17
        offset = math.sin(angle) * (1 + i * 4)
        points = [(x, base + math.sin((x + offset) / (26 + i * 7)) * (11 + i * 3)) for x in range(0, WIDTH + 1, 8)]
        draw.polygon([*points, (WIDTH, HEIGHT), (0, HEIGHT)], fill=color)
    draw.polygon([(72, 270), (117, 217), (275, 215), (333, 275), (480, 320), (0, 320)], fill="#2c4045")
    draw.polygon([(151, 235), (169, 116), (215, 116), (236, 235)], fill="#e9d4ab")
    draw.polygon([(161, 177), (225, 177), (230, 205), (156, 205)], fill="#9c5147")
    draw.rectangle((163, 97, 221, 116), fill="#323f49")
    draw.polygon([(163, 97), (193, 74), (222, 97)], fill="#9c5147")
    sweep = 37 * math.sin(angle)
    draw.polygon([(193, 110), (480, 56 + sweep), (480, 105 + sweep)], fill="#f4d995")
    draw.ellipse((186, 103, 200, 117), fill="#fff5d1")


def custom(draw, angle):
    join = 150 + 93 * math.sin(angle)
    draw.line((240, 29, 240, 292), fill="#9eb0ad", width=2)
    for y in range(36, 294, 12):
        spread = max(0, y - join) * 0.35
        for side, color in ((-1, "#e0a547"), (1, "#75b7ad")):
            x = 240 + side * (17 + spread)
            draw.rounded_rectangle((x - 20, y - 4, x + 20, y + 4), 4, fill=color)
    draw.polygon(
        [(207, join - 27), (273, join - 27), (286, join + 29), (194, join + 29)],
        fill="#f0edde",
        outline="#415559",
        width=4,
    )
    draw.rounded_rectangle((226, join - 13, 254, join + 21), 5, outline="#415559", width=4)


STYLES = {
    "motion_graphics": ("#252c4b", motion_graphics),
    "mascot": ("#f6d8c5", mascot),
    "doodle": ("#fbf3dc", doodle),
    "comics": ("#f2e3c6", comics),
    "animated_documentary": ("#a8b9b8", documentary),
    "custom": ("#22383b", custom),
}


def render(identifier, background, paint):
    output = OUTPUT / f"{identifier}.mp4"
    command = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{WIDTH}x{HEIGHT}",
        "-r",
        str(FPS),
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-crf",
        "20",
        "-movflags",
        "+faststart",
        str(output),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        assert encoder.stdin is not None
        with encoder.stdin as frames:
            for frame in range(FRAMES):
                image = Image.new("RGB", (WIDTH, HEIGHT), background)
                paint(ImageDraw.Draw(image), frame * math.tau / FRAMES)
                if frame == FRAMES * 3 // 4:
                    image.save(OUTPUT / f"{identifier}.jpg", quality=86)
                frames.write(image.tobytes())
        if encoder.wait():
            raise RuntimeError(f"Failed to render {identifier} preview.")


if __name__ == "__main__":
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for style, (background, paint) in STYLES.items():
        render(style, background, paint)
