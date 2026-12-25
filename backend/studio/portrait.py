"""Trusted portrait composition. User strings never enter FFmpeg expressions."""
from PIL import Image, ImageDraw, ImageFont

from .contracts import Error


def card(text, width, height, action):
    for size in range(23, 15, -1):
        font = ImageFont.load_default(size=size)
        lines = [""]
        for word in text.split():
            proposed = (lines[-1] + " " + word).strip()
            if font.getlength(proposed) > width - 28:
                lines.append(word)
            else:
                lines[-1] = proposed
        if len(lines)*(size+6) <= height-10 and all(font.getlength(s) <= width-28 for s in lines):
            image = Image.new("RGBA", (width, height))
            draw = ImageDraw.Draw(image)
            draw.rounded_rectangle((0, 0, width-1, height-1), 12, "#acf2d7" if action else "#102237")
            draw.multiline_text((width//2, height//2), "\n".join(lines), font=font, anchor="mm",
                                align="center", fill="#102237" if action else "white")
            return image
    raise Error("CUT_TEXT_OVERFLOW", "Shorten the caption or closing action to fit the phone frame.", 422)


def portrait_filters(folder, w, h, fps, mode, cues, cta, duration, logo=None):
    graph = f"[0:v]setpts=PTS-STARTPTS,fps={fps},"
    if mode == "reflow_table":
        panel = h//6*2
        graph += (f"scale={2*w}:{panel}:force_original_aspect_ratio=decrease:force_divisible_by=4,"
                  f"split[a][b];[a]crop=iw/2:ih:0:0[top];[b]crop=iw/2:ih:iw/2:0[bottom];"
                  f"[top][bottom]vstack,pad={w}:{h}:(ow-iw)/2:48:color=0x102237,")
    else:
        graph += f"crop=ih*9/16:ih:(iw-ih*9/16)/2:0,scale={w}:{h},"
    graph += "setsar=1,format=yuv420p"
    inputs = []

    def overlay(image, y, start, end):
        nonlocal graph
        index = len(inputs)//2 + 1
        path = folder / f"{index}.png"
        image.save(path)
        inputs.extend(["-i", str(path)])
        graph += (f"[v{index}];[v{index}][{index}:v]overlay=(W-w)/2:{y}:"
                  f"enable='gte(t,{start})*lt(t,{end})'")

    if logo:
        overlay(logo_card(logo), 4, 0, duration)
    if len(cues) > 180:
        raise Error("CUT_CAPTION_INVALID", "Use fewer caption intervals.", 422)
    for a, b, text in cues:
        overlay(card(text, w-40, 78, False), h-168, a/1000, b/1000)
    if cta:
        overlay(card(cta, w-40, 72, True), h-86, duration-4, duration)
    return inputs, graph + ",format=yuv420p[out]"


def logo_card(encoded, *, source=False):
    import base64
    import io

    try:
        if not isinstance(encoded, str) or not 0 < len(encoded) <= 131072:
            raise ValueError
        with Image.open(io.BytesIO(base64.b64decode(encoded, validate=True)), formats=["PNG"]) as raw:
            if max(raw.size) > 2048 or raw.is_animated:
                raise ValueError
            logo = raw.convert("RGBA")
        if not logo.getbbox() or logo.getextrema()[3] != (0, 255):
            raise ValueError
        if any(a and max(r, g, b) > 40 for r, g, b, a in logo.get_flattened_data()):
            raise ValueError
        if source:
            logo.info.clear()
            return logo
        logo = logo.crop(logo.getbbox())
        logo.thumbnail((140, 32), Image.Resampling.LANCZOS)
        plate = Image.new("RGBA", (logo.width+16, 40), "white")
        plate.alpha_composite(logo, (8, (40-logo.height)//2))
        return plate
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise Error("CUT_LOGO_INVALID", "Supply a black transparent PNG up to 96 KiB and 2048 px.", 422) from exc


def canonical_logo(brand, encoded):
    import base64
    import hashlib
    import io

    if brand != "Ultrion Tech":
        raise Error("CUT_BRAND_INVALID", "Select an Ultrion Tech campaign.", 422)
    with io.BytesIO() as buffer:
        logo_card(encoded, source=True).save(buffer, "PNG")
        data = buffer.getvalue()
    if len(data) > 98304:
        raise Error("CUT_LOGO_INVALID", "Reduce PNG dimensions.", 422)
    return {"png": base64.b64encode(data).decode("ascii"), "sha256": hashlib.sha256(data).hexdigest()}


def overlay_brand(original, logo):
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from .media.audio import run_local

    if canonical_logo("Ultrion Tech", logo["png"]) != logo:
        raise Error("CUT_LOGO_INVALID", "Refresh the campaign logo.", 409)
    with TemporaryDirectory(dir=original.parent) as directory:
        plate = Path(directory) / "plate.png"
        logo_card(logo["png"]).save(plate)
        result = plate.with_suffix(".mp4")
        process = run_local(["ffmpeg", "-nostdin", "-v", "error", "-i", str(original), "-i", str(plate),
                             "-filter_complex", "[0:v][1:v]overlay=W-w-12:12[v]", "-map", "[v]", "-map", "0:a?",
                             "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p",
                             "-c:a", "copy", "-movflags", "+faststart", str(result)], timeout=600)
        if process.returncode:
            raise Error("CUT_LOGO_INVALID", "Campaign overlay failed.", 422)
        result.replace(original)
