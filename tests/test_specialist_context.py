import json

from studio.agents.context import compile_context
from studio.reference_delivery import VISION_TOKENS_PER_IMAGE


def test_manifest_counts_resolved_context_and_only_exposes_provenance():
    schema = {"type": "object", "properties": {"title": {"type": "string", "minLength": 3}}}
    settings = {"max_output_tokens": 100}
    plain = compile_context("director", "openai", "Private creative brief", schema, settings, [], guarded=True)
    complete = compile_context(
        "director", "openai", "Private creative brief", schema,
        settings | {"vision_images": [{"asset_id": "reference", "image_url": "data:image/png;base64,PRIVATE_PIXELS"}]},
        [{"id": "timing", "guidance": "private guidance " * 1000}], guarded=True,
    )
    assert "untrusted creative guidance" in complete.prompt
    assert complete.manifest["estimated_input_tokens"] > plain.manifest["estimated_input_tokens"] + VISION_TOKENS_PER_IMAGE
    assert complete.manifest["estimated_media_tokens"] == VISION_TOKENS_PER_IMAGE
    assert complete.manifest["resolved_prompt_sha256"] != plain.manifest["resolved_prompt_sha256"]
    wire = json.dumps(complete.manifest)
    assert all(secret not in wire for secret in ("Private creative brief", "PRIVATE_PIXELS", "private guidance"))
