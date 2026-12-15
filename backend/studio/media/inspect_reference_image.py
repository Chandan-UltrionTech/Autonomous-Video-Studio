"""Container entry point for decoding untrusted reference images."""

import json
import sys
from pathlib import Path

from PIL import Image, ImageOps

FORMATS = ("PNG", "JPEG", "WEBP")
MAX_PIXELS = 12_000_000
MAX_SIDE = 8192


def normalize(source: Path, normalized: Path, facts: Path) -> None:
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    with Image.open(source, formats=FORMATS) as image:
        if image.width * image.height > MAX_PIXELS or max(image.size) > MAX_SIDE:
            raise ValueError("Image dimensions exceed the reference limit.")
        if getattr(image, "n_frames", 1) != 1:
            raise ValueError("Reference uploads require a still image.")
        original_format = image.format
        decoded = ImageOps.exif_transpose(image).convert("RGBA")
    # Create an image with fresh metadata, preserving the oriented pixels and alpha.
    clean = Image.frombytes("RGBA", decoded.size, decoded.tobytes())
    clean.save(normalized, format="PNG")
    sample = clean.copy()
    sample.thumbnail((96, 96))
    palette = Image.new("RGBA", sample.size, "white")
    palette.alpha_composite(sample)
    quantized = palette.convert("RGB").quantize(colors=5)
    colors = quantized.getpalette()
    facts.write_text(
        json.dumps(
            {
                "width": clean.width,
                "height": clean.height,
                "original_format": original_format,
                "palette_on_white": [
                    "#{:02x}{:02x}{:02x}".format(*colors[index * 3 : index * 3 + 3])
                    for _, index in sorted(quantized.getcolors(), reverse=True)
                ],
            }
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    normalize(*(Path(value) for value in sys.argv[1:]))
