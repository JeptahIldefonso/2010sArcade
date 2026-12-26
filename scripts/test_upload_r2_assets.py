"""Frozen Slice 3A tests for scripts/upload_r2_assets.py."""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def test_cache_control_and_content_type_headers() -> None:
    import upload_r2_assets as mod

    assert mod.cache_control_for("social_empires/swf/game.swf") == (
        "public, max-age=31536000, immutable"
    )
    assert mod.cache_control_for("social_empires/buildingthumbs/house.png") == (
        "public, max-age=31536000, immutable"
    )
    assert mod.cache_control_for("social_empires/images_new/bg.jpg") == (
        "public, max-age=31536000, immutable"
    )
    assert mod.cache_control_for("social_empires/config/items.xml") == "public, max-age=3600"

    assert mod.content_type_for("swf/game.swf") == "application/x-shockwave-flash"
    assert mod.content_type_for("config/items.xml") == "application/xml"
    assert mod.content_type_for("img/sprite.png") == "image/png"


def test_build_cors_policy_uses_app_domain() -> None:
    import upload_r2_assets as mod

    policy = mod.build_cors_policy("arcade.example.com")
    assert len(policy) == 1
    rule = policy[0]
    assert rule["AllowedOrigins"] == ["https://arcade.example.com"]
    assert rule["AllowedMethods"] == ["GET", "HEAD"]


def test_preextract_and_deduplicate_directory_and_archive(tmp_path: Path) -> None:
    import upload_r2_assets as mod

    src_dir = tmp_path / "src"
    (src_dir / "swf").mkdir(parents=True)
    (src_dir / "xml").mkdir(parents=True)
    (src_dir / "swf" / "a.swf").write_bytes(b"identical-swf-bytes")
    (src_dir / "swf" / "a_copy.swf").write_bytes(b"identical-swf-bytes")
    (src_dir / "xml" / "cfg.xml").write_text("<root/>", encoding="utf-8")
    (src_dir / ".DS_Store").write_bytes(b"junk")

    stage_dir = tmp_path / "stage"
    manifest_path = tmp_path / "manifest.json"
    plan = mod.prepare_assets(
        source=src_dir,
        game_slug="social_empires",
        stage_dir=stage_dir,
        dedup_mode="manifest",
        manifest_path=manifest_path,
    )
    assert plan.total_files == 3
    assert plan.unique_files == 2
    assert len(plan.duplicates) == 1
    assert (stage_dir / "social_empires" / "swf" / "a.swf").is_file()
    assert (stage_dir / "social_empires" / "swf" / "a_copy.swf").is_file()
    assert not (stage_dir / "social_empires" / ".DS_Store").exists()
    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest_data["game_slug"] == "social_empires"
    assert manifest_data["unique_files"] == 2

    # Archive extraction deduplicates repeated archive entries and skips traversal.
    bundle = tmp_path / "bundle.zip"
    with zipfile.ZipFile(bundle, "w") as zf:
        zf.writestr("swf/one.swf", b"zip-swf")
        zf.writestr("swf/two.swf", b"zip-swf")
        zf.writestr("../evil.txt", b"nope")

    with pytest.raises(ValueError):
        mod.prepare_assets(
            source=bundle,
            game_slug="social_wars",
            stage_dir=tmp_path / "bad_stage",
            dedup_mode="content",
        )


def test_content_dedup_mode_uploads_unique_objects_only(tmp_path: Path) -> None:
    import upload_r2_assets as mod

    src_dir = tmp_path / "src"
    (src_dir / "swf").mkdir(parents=True)
    (src_dir / "swf" / "one.swf").write_bytes(b"shared-sprite")
    (src_dir / "swf" / "two.swf").write_bytes(b"shared-sprite")
    (src_dir / "swf" / "unique.swf").write_bytes(b"other-sprite")

    uploaded: list[tuple[str, str, str]] = []

    class FakeClient:
        def head_exists(self, key: str, expected_size: int) -> bool:
            return False

        def put_object(
            self,
            key: str,
            data: bytes,
            content_type: str,
            cache_control: str,
        ) -> None:
            uploaded.append((key, content_type, cache_control))

    plan = mod.prepare_assets(
        source=src_dir,
        game_slug="social_wars",
        dedup_mode="content",
    )
    summary = mod.upload_plan(plan, client=FakeClient(), dry_run=False, workers=1)
    assert summary["uploaded"] == 2
    assert summary["skipped"] == 0
    assert all(key.startswith("social_wars/") for key, _, _ in uploaded)
    assert all(ct == "application/x-shockwave-flash" for _, ct, _ in uploaded)
    assert all(cc == "public, max-age=31536000, immutable" for _, _, cc in uploaded)


def test_load_r2_config_requires_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    import upload_r2_assets as mod

    for var in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(RuntimeError):
        mod.load_r2_config()

    monkeypatch.setenv("R2_ACCOUNT_ID", "acct123")
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "key123")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "secret123")
    monkeypatch.setenv("R2_BUCKET", "arcade-assets")
    cfg = mod.load_r2_config()
    assert cfg.account_id == "acct123"
    assert cfg.bucket == "arcade-assets"


def test_sigv4_headers_include_required_fields() -> None:
    import upload_r2_assets as mod

    cfg = mod.R2Config(
        account_id="acct123",
        access_key_id="AKIAEXAMPLE",
        secret_access_key="SECRETEXAMPLE",
        bucket="arcade-assets",
    )
    headers: dict[str, Any] = mod.sign_r2_request(
        cfg=cfg,
        method="PUT",
        object_key="social_empires/swf/test.swf",
        body=b"FWS",
        extra_headers={
            "Content-Type": "application/x-shockwave-flash",
            "Cache-Control": "public, max-age=31536000, immutable",
        },
        amz_date="20261225T120000Z",
    )
    assert headers["Host"] == "acct123.r2.cloudflarestorage.com"
    assert headers["Authorization"].startswith(
        "AWS4-HMAC-SHA256 Credential=AKIAEXAMPLE/20261225/auto/s3/aws4_request"
    )
    assert "x-amz-content-sha256" in headers
    assert "x-amz-date" in headers
    assert "SECRETEXAMPLE" not in headers["Authorization"]


def test_load_r2_config_supports_custom_s3_endpoint_and_b2_region() -> None:
    import upload_r2_assets as mod

    cfg = mod.load_r2_config(
        {
            "S3_ENDPOINT": "https://s3.us-west-004.backblazeb2.com/",
            "R2_ACCESS_KEY_ID": "key123",
            "R2_SECRET_ACCESS_KEY": "secret123",
            "R2_BUCKET": "2010s-arcade-assets",
        }
    )
    assert cfg.endpoint == "https://s3.us-west-004.backblazeb2.com"
    assert cfg.host == "s3.us-west-004.backblazeb2.com"
    assert cfg.region == "us-west-004"
    assert cfg.bucket == "2010s-arcade-assets"

    headers = mod.sign_r2_request(
        cfg=cfg,
        method="PUT",
        object_key="social_empires/config/game_config_20120826.json",
        body=b"{}",
        extra_headers={"Content-Type": "application/json"},
        amz_date="20261226T120000Z",
    )
    assert headers["Host"] == "s3.us-west-004.backblazeb2.com"
    assert headers["Authorization"].startswith(
        "AWS4-HMAC-SHA256 Credential=key123/20261226/us-west-004/s3/aws4_request"
    )

    cfg_override = mod.load_r2_config(
        {
            "S3_ENDPOINT": "https://s3.custom.example.com",
            "S3_REGION": "eu-central-1",
            "R2_ACCESS_KEY_ID": "key123",
            "R2_SECRET_ACCESS_KEY": "secret123",
            "R2_BUCKET": "arcade-assets",
        }
    )
    assert cfg_override.region == "eu-central-1"
    assert cfg_override.host == "s3.custom.example.com"


def test_load_r2_config_rejects_invalid_s3_endpoint() -> None:
    import upload_r2_assets as mod

    for bad in (
        "http://s3.us-west-004.backblazeb2.com",
        "https://s3.us-west-004.backblazeb2.com/bucket",
        "https://s3.us-west-004.backblazeb2.com?foo=1",
    ):
        with pytest.raises(RuntimeError, match="Invalid S3_ENDPOINT"):
            mod.load_r2_config(
                {
                    "S3_ENDPOINT": bad,
                    "R2_ACCESS_KEY_ID": "k",
                    "R2_SECRET_ACCESS_KEY": "s",
                    "R2_BUCKET": "b",
                }
            )
