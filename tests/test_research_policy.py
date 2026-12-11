from studio.research import public_link
from studio.story import narration_plan


def test_untrusted_addresses_never_become_clickable_source_urls():
    for entry in [
        "http://example.com/a",
        "https://169.254.169.254/a",
        "https://127.0.0.1/a",
        "https://[::1]/a",
        "https://safe.example@private.example/a",
        "https://service.internal/a",
        "https://example.com:8080/a",
    ]:
        assert public_link(entry) is None
    assert public_link("https://doi.org/10.1000/study") == "https://doi.org/10.1000/study"


def test_short_story_plan_gives_the_model_explicit_word_limits_per_cut():
    assert narration_plan(12) == [
        {"id": "scene-1", "start_seconds": 0, "end_seconds": 6, "maximum_spoken_words": 10},
        {"id": "scene-2", "start_seconds": 6, "end_seconds": 12, "maximum_spoken_words": 10},
    ]
