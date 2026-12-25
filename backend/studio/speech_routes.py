"""Speech provider discovery, voice browser, auditions, custom voices, and targeted regeneration routes."""

import base64
from typing import Any, Literal

from fastapi import Header, Request, Response
from pydantic import Field
from sqlalchemy import select

from .contracts import Error, Settings, Strict
from .db import CustomVoice, Project, Workspace, db, now
from .providers.http import ProviderError
from .providers.speech_base import MAX_AUDITION_TEXT_CHARS, SpeakerCastEntry, VoiceConfiguration
from .providers.speech_pricing import estimate_speech_cost, pricing_catalog
from .providers.speech_registry import (
    get_speech_adapter,
    resolve_speech_credentials,
    safe_speech_error_status,
    speech_capability_list,
)
from .speech_service import (
    create_cloned_custom_voice,
    create_designed_custom_voice,
    custom_voice_data,
    regenerate_job_narration,
    run_speech_audition,
    validate_custom_voice_access,
)
from .workflow import audit, scoped


class SpeechValidateRequest(Strict):
    provider_id: str = Field(min_length=1, max_length=40)
    model_id: str | None = Field(default=None, max_length=160)
    voice_id: str = Field(min_length=1, max_length=200)
    voice_config: VoiceConfiguration | None = None
    project_id: str | None = None


class SpeechAuditionRequest(Strict):
    provider_id: str = Field(min_length=1, max_length=40)
    model_id: str | None = Field(default=None, max_length=160)
    voice_id: str = Field(min_length=1, max_length=200)
    language: str = Field(default="en", min_length=2, max_length=30)
    text: str = Field(
        default="Follow the story as we bring a small idea to life.",
        min_length=1,
        max_length=MAX_AUDITION_TEXT_CHARS,
    )
    voice_config: VoiceConfiguration | None = None
    confirm_paid_preview: bool = False


class SpeechEstimateRequest(Strict):
    provider_id: str = Field(min_length=1, max_length=40)
    model_id: str | None = Field(default=None, max_length=160)
    text: str = Field(default="", max_length=12000)
    duration_seconds: float | None = Field(default=None, gt=0, le=600)
    is_preview: bool = False


class SpeechDefaultsInput(Strict):
    voice_config: VoiceConfiguration | None = None
    speaker_cast: dict[str, SpeakerCastEntry] = Field(default_factory=dict, max_length=12)


class FavoriteVoiceItem(Strict):
    provider_id: str = Field(min_length=1, max_length=40)
    voice_id: str = Field(min_length=1, max_length=200)
    model_id: str | None = Field(default=None, max_length=160)
    name: str | None = Field(default=None, max_length=160)
    language: str | None = Field(default=None, max_length=30)


class FavoritesInput(Strict):
    favorites: list[FavoriteVoiceItem] = Field(default_factory=list, max_length=100)


class CustomVoiceDesignInput(Strict):
    provider_id: str = Field(default="elevenlabs", min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=120)
    voice_description: str = Field(min_length=10, max_length=1000)
    sample_text: str = Field(
        default="Hello, this is a synthetic studio voice test designed for clear video narration.",
        min_length=10,
        max_length=500,
    )
    allowed_project_ids: list[str] = Field(default_factory=list, max_length=20)


class CustomVoiceCloneInput(Strict):
    provider_id: str = Field(default="elevenlabs", min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    audio_base64: str = Field(min_length=64, max_length=15_000_000)
    filename: str = Field(default="consent-sample.wav", min_length=3, max_length=120)
    consent_verified: bool = False
    consent_reference: str | None = Field(default=None, max_length=240)
    rights_declaration: str | None = Field(default=None, max_length=2000)
    allowed_project_ids: list[str] = Field(default_factory=list, max_length=20)


class NarrationRegenerateInput(Strict):
    scope: Literal["scene", "speaker", "full"] = "scene"
    scene_ids: list[str] = Field(default_factory=list, max_length=36)
    speaker_id: str | None = Field(default=None, max_length=64)
    voice_config: VoiceConfiguration | None = None
    narration_overrides: dict[str, str] = Field(default_factory=dict, max_length=36)
    pronunciations: dict[str, str] = Field(default_factory=dict, max_length=64)


def register_speech(app, conf, Actor):
    from .api import BASE, claims, data

    @app.get(f"{BASE}/speech/providers")
    def speech_providers(request: Request, actor: Actor):
        with db(conf) as session:
            return data(request, speech_capability_list(session, conf, actor.workspace_id))

    @app.get(f"{BASE}/speech/providers/{{provider_id}}/models")
    def speech_models(request: Request, actor: Actor, provider_id: str):
        adapter = get_speech_adapter(provider_id)
        with db(conf) as session:
            try:
                _, _, creds, _ = resolve_speech_credentials(session, conf, actor.workspace_id, provider_id)
            except Error:
                creds = {}
        try:
            models = adapter.list_models(creds)
        except ProviderError as err:
            raise Error(err.code, str(err), safe_speech_error_status(err), err.retriable) from None
        return data(request, [m.to_dict() for m in models])

    @app.get(f"{BASE}/speech/voices")
    def speech_voices(
        request: Request,
        actor: Actor,
        provider_id: str | None = None,
        model_id: str | None = None,
        language: str | None = None,
        q: str | None = None,
        favorites_only: bool = False,
    ):
        with db(conf) as session:
            settings = Settings.model_validate(session.get(Workspace, actor.workspace_id).settings)
            fav_keys = {(f.get("provider_id"), f.get("voice_id")) for f in settings.favorite_voices}
            custom_rows = session.scalars(
                select(CustomVoice).where(
                    CustomVoice.workspace_id == actor.workspace_id,
                    CustomVoice.status == "ready",
                    CustomVoice.revoked_at.is_(None),
                )
            ).all()
            custom_by_key = {(c.provider_id, c.provider_voice_id): c for c in custom_rows}

            if provider_id:
                target_providers = [provider_id]
            else:
                # Discover from connected/ready providers plus local_system
                caps = speech_capability_list(session, conf, actor.workspace_id)
                target_providers = [
                    c["provider_id"]
                    for c in caps
                    if c["provider_id"] in {"local_system", "edge_tts"} or c.get("status") == "ready" or c.get("credential_source")
                ]

            voices: list[dict[str, Any]] = []
            errors: list[dict[str, str]] = []
            for pid in target_providers:
                try:
                    adapter = get_speech_adapter(pid)
                    _, _, creds, _ = resolve_speech_credentials(session, conf, actor.workspace_id, pid)
                    found = adapter.list_voices(creds, model_id=model_id, language=language, query=q)
                    for item in found:
                        row_dict = item.to_dict()
                        is_fav = (pid, item.voice_id) in fav_keys
                        if favorites_only and not is_fav:
                            continue
                        custom_rec = custom_by_key.get((pid, item.voice_id))
                        if custom_rec:
                            row_dict["is_custom"] = True
                            row_dict["custom_kind"] = custom_rec.kind
                            row_dict["custom_voice_record_id"] = custom_rec.id
                            row_dict["consent_status"] = custom_rec.consent_status
                        row_dict["favorite"] = is_fav
                        voices.append(row_dict)
                except (Error, ProviderError) as err:
                    errors.append({"provider_id": pid, "code": getattr(err, "code", "ERROR"), "message": str(err)})

        return data(request, {"voices": voices, "provider_errors": errors})

    @app.post(f"{BASE}/speech/validate")
    def validate_speech_selection(request: Request, actor: Actor, body: SpeechValidateRequest):
        adapter = get_speech_adapter(body.provider_id)
        with db(conf) as session:
            validate_custom_voice_access(session, actor.workspace_id, body.project_id, body.provider_id, body.voice_id)
            _, _, creds, _ = resolve_speech_credentials(session, conf, actor.workspace_id, body.provider_id)
        try:
            effective_model, voice = adapter.validate_compatibility(
                body.model_id, body.voice_id, body.voice_config, creds
            )
        except ProviderError as err:
            raise Error(err.code, str(err), safe_speech_error_status(err), err.retriable) from None
        return data(request, {"valid": True, "model_id": effective_model, "voice": voice.to_dict()})

    @app.post(f"{BASE}/speech/audition")
    def speech_audition_endpoint(request: Request, actor: Actor, body: SpeechAuditionRequest):
        result = run_speech_audition(
            conf,
            actor,
            provider_id=body.provider_id,
            model_id=body.model_id,
            voice_id=body.voice_id,
            language=body.language,
            voice_config=body.voice_config,
            text=body.text,
            confirm_paid_preview=body.confirm_paid_preview,
        )
        headers = {
            "Cache-Control": "private, max-age=3600",
            "X-AVS-Speech-Origin": result["origin"],
            "X-AVS-Speech-Duration": str(result["duration_seconds"]),
            "X-AVS-Speech-Sample-Rate": str(result["sample_rate"]),
            "X-AVS-Speech-Paid": "1" if result["is_paid"] else "0",
            "X-AVS-Speech-Cached": "1" if result["cached"] else "0",
            "X-AVS-Speech-Cost-Basis": str(result["cost_basis"]),
        }
        if result["estimated_cost_usd"] is not None:
            headers["X-AVS-Speech-Cost-USD"] = str(result["estimated_cost_usd"])
        return Response(result["audio_bytes"], media_type=result["mime"], headers=headers)

    @app.get(f"{BASE}/speech/pricing")
    def speech_pricing(request: Request, actor: Actor):
        return data(request, pricing_catalog())

    @app.post(f"{BASE}/speech/estimate")
    def speech_estimate(request: Request, actor: Actor, body: SpeechEstimateRequest):
        get_speech_adapter(body.provider_id)
        return data(
            request,
            estimate_speech_cost(
                body.provider_id,
                body.model_id,
                text=body.text,
                duration_seconds=body.duration_seconds,
                is_preview=body.is_preview,
            ),
        )

    @app.get(f"{BASE}/speech/defaults")
    def get_speech_defaults(request: Request, actor: Actor):
        with db(conf) as session:
            settings = Settings.model_validate(session.get(Workspace, actor.workspace_id).settings)
            return data(
                request,
                {
                    "voice_config": settings.speech_defaults.model_dump(mode="json") if settings.speech_defaults else None,
                    "speaker_cast": {k: v.model_dump(mode="json") for k, v in settings.speaker_cast_defaults.items()},
                },
            )

    @app.put(f"{BASE}/speech/defaults")
    def put_speech_defaults(request: Request, actor: Actor, body: SpeechDefaultsInput):
        claims(actor, "admin")
        payload = {
            "speech_defaults": body.voice_config.model_dump(mode="json") if body.voice_config else None,
            "speaker_cast_defaults": {k: v.model_dump(mode="json") for k, v in body.speaker_cast.items()},
        }
        with db(conf, write=True) as session:
            workspace = session.get(Workspace, actor.workspace_id)
            workspace.settings = workspace.settings | payload
            audit(session, workspace.id, actor.id, "speech_defaults.updated", workspace.id)
        return data(request, {"voice_config": payload["speech_defaults"], "speaker_cast": payload["speaker_cast_defaults"]})

    @app.get(f"{BASE}/speech/favorites")
    def get_speech_favorites(request: Request, actor: Actor):
        with db(conf) as session:
            settings = Settings.model_validate(session.get(Workspace, actor.workspace_id).settings)
            return data(request, settings.favorite_voices)

    @app.put(f"{BASE}/speech/favorites")
    def put_speech_favorites(request: Request, actor: Actor, body: FavoritesInput):
        claims(actor, "produce")
        items = [item.model_dump(mode="json", exclude_none=True) for item in body.favorites]
        with db(conf, write=True) as session:
            workspace = session.get(Workspace, actor.workspace_id)
            workspace.settings = workspace.settings | {"favorite_voices": items}
        return data(request, items)

    @app.get(f"{BASE}/speech/custom-voices")
    def list_custom_voices(request: Request, actor: Actor):
        with db(conf) as session:
            rows = session.scalars(
                select(CustomVoice)
                .where(CustomVoice.workspace_id == actor.workspace_id)
                .order_by(CustomVoice.created_at.desc())
            ).all()
            return data(request, [custom_voice_data(row) for row in rows])

    @app.post(f"{BASE}/speech/custom-voices/design", status_code=201)
    def design_custom_voice(request: Request, actor: Actor, body: CustomVoiceDesignInput):
        claims(actor, "produce")
        with db(conf) as session:
            for pid in body.allowed_project_ids:
                scoped(session, Project, pid, actor.workspace_id)
        return data(
            request,
            create_designed_custom_voice(
                conf,
                actor,
                provider_id=body.provider_id,
                name=body.name,
                voice_description=body.voice_description,
                sample_text=body.sample_text,
                allowed_project_ids=body.allowed_project_ids,
            ),
        )

    @app.post(f"{BASE}/speech/custom-voices/clone", status_code=201)
    def clone_custom_voice(request: Request, actor: Actor, body: CustomVoiceCloneInput):
        claims(actor, "admin")
        with db(conf) as session:
            for pid in body.allowed_project_ids:
                scoped(session, Project, pid, actor.workspace_id)
        try:
            raw_bytes = base64.b64decode(body.audio_base64, validate=True)
        except ValueError as exc:
            raise Error("INVALID_AUDIO_SAMPLE", "Audio sample must be valid base64 bytes.", 422) from exc
        return data(
            request,
            create_cloned_custom_voice(
                conf,
                actor,
                provider_id=body.provider_id,
                name=body.name,
                description=body.description,
                audio_sample_bytes=raw_bytes,
                filename=body.filename,
                consent_verified=body.consent_verified,
                consent_reference=body.consent_reference,
                rights_declaration=body.rights_declaration,
                allowed_project_ids=body.allowed_project_ids,
            ),
        )

    @app.post(f"{BASE}/speech/custom-voices/{{voice_record_id}}/revoke")
    def revoke_custom_voice(request: Request, actor: Actor, voice_record_id: str):
        claims(actor, "admin")
        with db(conf, write=True) as session:
            row = scoped(session, CustomVoice, voice_record_id, actor.workspace_id)
            row.consent_status = "revoked"
            row.status = "revoked"
            row.revoked_at = now()
            row.updated_at = now()
            audit(session, actor.workspace_id, actor.id, "custom_voice.revoked", row.id)
            return data(request, custom_voice_data(row))

    @app.delete(f"{BASE}/speech/custom-voices/{{voice_record_id}}")
    def delete_custom_voice(request: Request, actor: Actor, voice_record_id: str):
        claims(actor, "admin")
        with db(conf, write=True) as session:
            row = scoped(session, CustomVoice, voice_record_id, actor.workspace_id)
            provider_id = row.provider_id
            provider_voice_id = row.provider_voice_id
            try:
                _, _, creds, _ = resolve_speech_credentials(session, conf, actor.workspace_id, provider_id)
                adapter = get_speech_adapter(provider_id)
                if hasattr(adapter, "delete_voice"):
                    adapter.delete_voice(creds, provider_voice_id)
            except (Error, ProviderError):
                pass
            row.status = "deleted"
            row.revoked_at = row.revoked_at or now()
            row.updated_at = now()
            audit(session, actor.workspace_id, actor.id, "custom_voice.deleted", row.id)
            return data(request, custom_voice_data(row))

    @app.post(f"{BASE}/videos/{{identifier}}/narration/regenerate", status_code=202)
    def regenerate_narration(
        request: Request,
        actor: Actor,
        identifier: str,
        body: NarrationRegenerateInput,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "produce")
        if idempotency_key is not None and not idempotency_key.strip():
            raise Error("IDEMPOTENCY_KEY_REQUIRED", "Supply a valid Idempotency-Key.", 400)
        return data(
            request,
            regenerate_job_narration(
                conf,
                identifier,
                actor,
                scope=body.scope,
                scene_ids=body.scene_ids,
                speaker_id=body.speaker_id,
                voice_config=body.voice_config,
                narration_overrides=body.narration_overrides,
                pronunciations=body.pronunciations,
            ),
        )
