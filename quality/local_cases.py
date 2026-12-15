"""Windows offline technical benchmark with authored fixture scenes and SAPI narration."""

import hashlib
import json
import math
import runpy
import subprocess
import textwrap
from pathlib import Path

import win32com.client
from PIL import Image, ImageDraw, ImageFont

root = Path(__file__).resolve().parents[1]
cases = runpy.run_path(str(root / "backend/studio/benchmark.py"))["BENCHMARK_CASES"]
out = root / ".studio-data/local-cases"
out.mkdir(exist_ok=True, parents=True)
scripts = {
    "mascot": [
        "Fireflies carry a tiny lantern.",
        "Oxygen meets luciferin inside the lantern.",
        "An enzyme helps the reaction release light.",
        "The flashing pattern can attract a mate.",
        "Watch the pauses between bright signals.",
    ],
    "doodle": [
        "Sunlight warms the water.",
        "Water evaporates and rises.",
        "Cool air turns vapor into droplets.",
        "Heavy drops fall back as rain.",
        "Streams carry water back to the sea.",
    ],
    "motion_comics": ["Rain hid the tracks.", "One clue remained.", "A golden ticket."],
    "animated_documentary": [
        "Before electric lamps, keepers tended flames.",
        "The tower lifted the light above the shore.",
        "A lens gathered light into a beam.",
        "Rotation created a repeating flash.",
        "Sailors could recognize its rhythm.",
        "Dense fog could hide the light.",
        "Sound signals helped in poor visibility.",
    ],
    "custom": ["Two rows of teeth.", "The slider guides them.", "The teeth interlock."],
    "narration_heavy": ["Weather changes daily.", "Climate describes patterns over decades."],
    "dense_captions": ["Ions cross the separator.", "Electrons take the outer circuit."],
    "complex_transitions": ["Follow the line.", "Find the platform.", "Board the night train."],
}
gold, teal, white = "#ffcb62", "#60e0ca", "#eef4fa"
font = ImageFont.truetype("arialbd.ttf", 22)
small = ImageFont.truetype("arial.ttf", 17)


def frame(key, t, p, title, caption):
    im = Image.new("RGB", (360, 640), "#102138")
    d = ImageDraw.Draw(im)

    def circle(center, radius, color):
        x, y = center
        d.ellipse((x - radius, y - radius, x + radius, y + radius), color)

    wave = math.sin(t * 5)
    d.multiline_text((180, 84), textwrap.fill(title, 23), white, font, anchor="mm", align="center")
    if key == "mascot":
        y = 300 + 20 * wave
        for side in [-1, 1]:
            x = 180 + side * (64 + 15 * math.sin(18 * t))
            d.ellipse((x - 38, y - 48, x + 38, y + 23), teal)
        d.ellipse((134, y - 55, 226, y + 83), "#273c53")
        d.ellipse((145, y + 14, 215, y + 76), (255, int(178 + 70 * wave), 50))
        for x in (164, 196):
            circle((x, y - 23), 6, white)
        d.arc((166, y - 22, 194, y + wave * 7 + 6), 10, 170, white, 3)
    elif key == "doodle":
        d.line((35, 390, 325, 390), teal, 5)
        circle((77, 220), 32, gold)
        for x in range(138, 265, 24):
            circle((x, 227), 27, white)
        for i in range(6):
            y = (t * 45 + i * 28) % 148
            d.line((96, 380 - y, 96, 366 - y), gold, 4)
            if p > 0.4:
                d.line((240, 245 + y, 240, 254 + y), teal, 4)
    elif key == "motion_comics":
        for i in range(35):
            y = 180 + (i * 71 + t * 230) % 245
            d.line((i * 10, y, i * 10 - 7, y + 18), "#547899", 2)
        d.ellipse((77, 248, 158, 334), gold)
        d.polygon([(40, 417), (97, 310), (149, 310), (199, 417)], "#495973")
        d.rectangle((74, 211, 160, 265), "#344967")
        d.line((42, 265, 192, 265), white, 6)
        if p > 0.66:
            d.rectangle((216, 327, 315, 382), gold)
            d.text((265, 354), "09:17", "#102138", font, anchor="mm")
    elif key == "animated_documentary":
        d.polygon([(95, 225), (335, 225 + wave * 95), (335, 270 + wave * 95)], "#aa8a50")
        d.polygon([(60, 410), (82, 230), (119, 230), (144, 410)], white)
        d.rectangle((75, 197, 126, 242), gold)
        d.polygon([(65, 197), (101, 163), (136, 197)], "#db6661")
        for i in range(4):
            x = (t * 16 + i * 94) % 460 - 100
            d.line((x, 290 + i * 24, x + 129, 290 + i * 24), "#879eb4", 8)
        d.line((0, 415, 360, 415), teal, 8)
    elif key == "custom":
        y = 405 - 210 * p
        for i in range(19):
            a = 195 + i * 12
            offset = max(0, y - a) * 0.49
            x = 180 + (-1 if i % 2 else 1) * (14 + offset)
            d.rectangle((x - 24, a, x + 24, a + 9), teal if i % 2 else white)
        d.polygon([(141, y - 25), (219, y - 25), (201, y + 24), (159, y + 24)], gold)
    elif key == "narration_heavy":
        for i in range(28):
            x = 39 + i * 10
            d.line((x, 385, x, 304 - i * 2 + 45 * math.sin(i * 3.4 + t * (p < 0.5))), teal, 6)
        if p >= 0.5:
            d.line((35, 304, 315, 248), gold, 5)
    elif key == "dense_captions":
        for i, label in enumerate(["Anode", "Separator", "Cathode"]):
            x = 77 + i * 103
            d.rectangle((x - 28, 243, x + 28, 375), [teal, white, gold][i])
            d.text((x, 400), label, white, small, anchor="mm")
        d.line([(77, 240), (77, 184), (283, 184), (283, 240)], white, 4)
        circle((77 + 206 * (t % 1), 184), 8, gold)
        circle((77 + 206 * (t % 1), 310), 9, "#bf4456")
    elif key == "complex_transitions":
        d.line((0, 352, 360, 352), teal, 6)
        if p < 0.333:
            for x in (50, 180, 310):
                circle((x, 352), 12, white)
            circle((50 + p * 780, 352), 10, gold)
        elif p < 0.666:
            d.rectangle((108, 220, 252, 290), gold)
            d.text((180, 255), "TRACK 4", "#102138", font, anchor="mm")
        else:
            x = 360 - (p - 0.666) * 1760
            d.rounded_rectangle((x, 231, x + 340, 344), 22, white)
            for i in range(5):
                d.rectangle((x + 16 + i * 65, 248, x + 59 + i * 65, 294), "#395678")
    d.multiline_text((180, 510), textwrap.fill(caption, 21), white, font, anchor="mm", align="center", spacing=7)
    d.line((30, 585, 30 + 300 * p, 585), teal, 3)
    return im


def render(case):
    key = case["case_id"]
    lines = scripts[key]
    duration = case["duration_seconds"]
    voice = win32com.client.Dispatch("SAPI.SpVoice")
    voice.Rate = 3
    inputs, filters = [], []
    for index, line in enumerate(lines):
        audio = out / f"{key}-{index}.wav"
        stream = win32com.client.Dispatch("SAPI.SpFileStream")
        stream.Open(str(audio), 3)
        voice.AudioOutputStream = stream
        voice.Speak(line)
        stream.Close()
        inputs.extend(["-i", str(audio)])
        delay = round(index * duration * 1000 / len(lines))
        filters.append(f"[{index + 1}:a]adelay={delay}:all=1[a{index}]")
    filters.append("".join(f"[a{i}]" for i in range(len(lines))) + f"amix=inputs={len(lines)}:normalize=0,apad[a]")
    path = out / f"{key}.mp4"
    cmd = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "360x640",
        "-r",
        "24",
        "-i",
        "-",
        *inputs,
        "-filter_complex",
        ";".join(filters),
        "-map",
        "0:v",
        "-map",
        "[a]",
        "-t",
        str(duration),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        str(path),
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        for i in range(duration * 24):
            p = i / (duration * 24)
            proc.stdin.write(frame(key, i / 24, p, case["topic"], lines[int(p * len(lines))]).tobytes())
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError(key)
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-"], check=True)
    probe = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_name,width,height,duration,r_frame_rate",
            "-of",
            "json",
            str(path),
        ]
    )
    print(key, flush=True)
    return {
        "case": key,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "streams": json.loads(probe)["streams"],
    }


if __name__ == "__main__":
    results = [render(case) for case in cases]
    (out / "results.json").write_text(json.dumps(results, indent=2))
