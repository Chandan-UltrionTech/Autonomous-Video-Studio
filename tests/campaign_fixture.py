"""Real, synthetic AVS media. Generated in the pytest session directory only."""
import json

from studio.media.program_assembly import assemble_program, generate_fixture_chapter_mp4
from studio.program_plan import build_program_plan

L1_CHAPTERS = [
    ("ch1", "The problem", 0, 30_000, "#1e293b", 330),
    ("ch2", "Make a list", 30_000, 90_000, "#0f766e", 392),
    ("ch3", "Score them", 90_000, 210_000, "#1d4ed8", 440),
    ("ch4", "Choose one", 210_000, 300_000, "#6d28d9", 494),
    ("ch5", "Test it small", 300_000, 360_000, "#b45309", 523),
    ("ch6", "Next step", 360_000, 390_000, "#be123c", 587),
]


def contrast_probe():
    """A single black pixel for alpha/contrast tests. No brand artwork."""
    import base64
    import io

    from PIL import Image

    image = Image.new("RGBA", (4, 4))
    image.putpixel((1, 1), (0, 0, 0, 255))
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return base64.b64encode(stream.getvalue()).decode("ascii")


def _l1_raw_chapters():
    return [
        {
            "chapter_id": cid,
            "ordinal": idx,
            "label": label,
            "source_beats": [f"L1.beat.{idx}"],
            "start_ms": s,
            "end_ms": e,
            "transition_overlap_ms": 0,
            "narration_text": f"L1 chapter {idx}: {label}",
        }
        for idx, (cid, label, s, e, _color, _hz) in enumerate(L1_CHAPTERS, start=1)
    ]


def build_fixture(tmp_path):
    evidence_dir = tmp_path / "master"
    chapters_dir = tmp_path / "chapters"
    work_dir = tmp_path / "work"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    plan = build_program_plan(
        program_id="l1-offline-fixture",
        raw_chapters=_l1_raw_chapters(),
        fps=30,
        width=640,
        height=360,
    )

    chapter_media = {}
    for idx, (cid, _label, s_ms, e_ms, color, hz) in enumerate(L1_CHAPTERS, start=1):
        out = chapters_dir / f"{cid}.mp4"
        dur_s = (e_ms - s_ms) / 1000.0
        info = generate_fixture_chapter_mp4(out, width=640, height=360, fps=30, duration_seconds=dur_s, color=color, tone_hz=hz)
        if idx in (3, 4):
            import subprocess

            from PIL import Image, ImageDraw, ImageFont
            from studio.media.program_assembly import sha256_file

            panel = Image.new("RGB", (640, 360), "#102237")
            draw = ImageDraw.Draw(panel)
            for column, heading in enumerate(("Frequency", "Review time") if idx == 3 else ("Invoice", "Human check")):
                x = column*320
                draw.rounded_rectangle((x+12, 12, x+308, 348), 14, "#eff6ff")
                labels = (heading, "Daily" if not column else "10 minutes", "Offline example") if idx == 3 else (
                    heading, "Total" if not column else "Check amount", "Offline example")
                for line, label in enumerate(labels):
                    draw.text((x+160, 80+line*94), label, anchor="mm", fill=color, font=ImageFont.load_default(size=29))
            png = out.with_suffix(".png")
            panel.save(png)
            table = out.with_suffix(".table.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-loop", "1", "-framerate", "30", "-i", png,
                            "-i", out, "-map", "0:v", "-map", "1:a", "-t", str(dur_s), "-c:a", "copy",
                            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", table], check=True)
            info = {"path": str(table), "sha256": sha256_file(table)}
        chapter_media[cid] = {"ordinal": idx, "path": info["path"], "sha256": info["sha256"]}

    master_path = evidence_dir / "l1-390s-fixture.mp4"
    report = assemble_program(plan, chapter_media, master_path, work_dir=work_dir)
    assert master_path.is_file()
    assert report["total_frames"] == 11_700
    assert abs(report["video_duration_seconds"] - 390.0) <= 0.1
    assert report["av_delta_seconds"] <= 1 / plan.fps

    # Save report and plan artifact for P3/P4 evidence
    (evidence_dir / "l1-assembly-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (evidence_dir / "l1-program-plan.json").write_text(json.dumps(plan.to_dict(), indent=2), encoding="utf-8")

    return master_path, plan, chapter_media, report
