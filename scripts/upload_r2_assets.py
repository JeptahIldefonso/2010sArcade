#!/usr/bin/env python3
"""Pre-extract, deduplicate, and upload static game assets to Cloudflare R2.

Uses only the Python standard library (S3-compatible AWS Signature V4 over HTTPS).
Never scrapes external CDNs at runtime.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import hmac
import json
import mimetypes
import os
import re
import shutil
import sys
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

IMMUTABLE_CACHE_CONTROL = "public, max-age=31536000, immutable"
MUTABLE_CACHE_CONTROL = "public, max-age=3600"

IMMUTABLE_EXTENSIONS = frozenset(
    {
        ".swf",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".svg",
        ".ico",
        ".mp3",
        ".ogg",
        ".wav",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".bin",
        ".dat",
    }
)

MIME_OVERRIDES = {
    ".swf": "application/x-shockwave-flash",
    ".xml": "application/xml",
    ".json": "application/json",
    ".webp": "image/webp",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".wav": "audio/wav",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
}

IGNORED_FILENAMES = frozenset({".DS_Store", "Thumbs.db", "desktop.ini"})
GAME_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
CHUNK_SIZE = 1024 * 1024
REQUIRED_R2_ENV = (
    "R2_ACCOUNT_ID",
    "R2_ACCESS_KEY_ID",
    "R2_SECRET_ACCESS_KEY",
    "R2_BUCKET",
)
_B2_ENDPOINT_RE = re.compile(r"^s3\.([a-z0-9-]+)\.backblazeb2\.com$", re.IGNORECASE)


@dataclass(frozen=True)
class R2Config:
    account_id: str
    access_key_id: str
    secret_access_key: str
    bucket: str
    endpoint_url: str = ""
    region: str = "auto"

    @property
    def host(self) -> str:
        if self.endpoint_url:
            return urllib.parse.urlsplit(self.endpoint_url).netloc
        return f"{self.account_id}.r2.cloudflarestorage.com"

    @property
    def endpoint(self) -> str:
        if self.endpoint_url:
            return self.endpoint_url.rstrip("/")
        return f"https://{self.host}"


@dataclass(frozen=True)
class AssetEntry:
    object_key: str
    rel_path: str
    sha256: str
    size: int
    content_type: str
    cache_control: str
    source_path: Path | None = None
    inline_bytes: bytes | None = None

    def read_bytes(self) -> bytes:
        if self.inline_bytes is not None:
            return self.inline_bytes
        if self.source_path is None:
            raise ValueError(f"No data source for asset {self.object_key}")
        return self.source_path.read_bytes()


@dataclass
class AssetPlan:
    game_slug: str
    prefix: str
    dedup_mode: str
    total_files: int
    unique_files: int
    total_bytes: int
    unique_bytes: int
    entries: list[AssetEntry] = field(default_factory=list)
    duplicates: dict[str, list[str]] = field(default_factory=dict)
    aliases: dict[str, str] = field(default_factory=dict)

    def to_manifest(self) -> dict[str, Any]:
        return {
            "game_slug": self.game_slug,
            "prefix": self.prefix,
            "dedup_mode": self.dedup_mode,
            "total_files": self.total_files,
            "unique_files": self.unique_files,
            "total_bytes": self.total_bytes,
            "unique_bytes": self.unique_bytes,
            "saved_bytes": self.total_bytes - self.unique_bytes,
            "upload_count": len(self.entries),
            "duplicates": self.duplicates,
            "aliases": self.aliases,
        }


class ObjectStoreClient(Protocol):
    def head_exists(self, key: str, expected_size: int) -> bool: ...

    def put_object(
        self,
        key: str,
        data: bytes,
        content_type: str,
        cache_control: str,
    ) -> None: ...


def validate_game_slug(game_slug: str) -> str:
    slug = game_slug.strip()
    if not GAME_SLUG_RE.fullmatch(slug):
        raise ValueError(f"Invalid game slug: {game_slug!r}")
    return slug


def normalize_rel_path(raw_path: str) -> str:
    normalized = raw_path.replace("\\", "/")
    parts = [part for part in normalized.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise ValueError(f"Unsafe relative asset path: {raw_path!r}")
    return "/".join(parts)


def cache_control_for(path: str) -> str:
    ext = Path(path).suffix.lower()
    if ext in IMMUTABLE_EXTENSIONS:
        return IMMUTABLE_CACHE_CONTROL
    return MUTABLE_CACHE_CONTROL


def content_type_for(path: str) -> str:
    ext = Path(path).suffix.lower()
    if ext in MIME_OVERRIDES:
        return MIME_OVERRIDES[ext]
    guessed, _ = mimetypes.guess_type(path)
    return guessed or "application/octet-stream"


def build_cors_policy(app_domain: str) -> list[dict[str, Any]]:
    domain = app_domain.strip()
    if not domain:
        raise ValueError("APP_DOMAIN must be non-empty")
    if domain.startswith(("http://", "https://")):
        origin = domain.rstrip("/")
    else:
        origin = f"https://{domain.rstrip('/')}"
    return [
        {
            "AllowedOrigins": [origin],
            "AllowedMethods": ["GET", "HEAD"],
            "AllowedHeaders": ["*"],
            "ExposeHeaders": ["ETag", "Content-Length", "Content-Type"],
            "MaxAgeSeconds": 86400,
        }
    ]


def _normalize_s3_endpoint(raw_endpoint: str) -> str:
    endpoint = raw_endpoint.strip().rstrip("/")
    parsed = urllib.parse.urlsplit(endpoint)
    if parsed.scheme != "https" or not parsed.netloc or parsed.path or parsed.query or parsed.fragment:
        raise RuntimeError(
            f"Invalid S3_ENDPOINT (expected https://<host> with no path/query): {raw_endpoint!r}"
        )
    return f"{parsed.scheme}://{parsed.netloc}"


def load_r2_config(env: dict[str, str] | None = None) -> R2Config:
    source = os.environ if env is None else env
    raw_endpoint = source.get("S3_ENDPOINT", "").strip()
    endpoint_url = _normalize_s3_endpoint(raw_endpoint) if raw_endpoint else ""

    required = (
        ("R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
        if endpoint_url
        else REQUIRED_R2_ENV
    )
    missing = [name for name in required if not source.get(name, "").strip()]
    if missing:
        raise RuntimeError(f"Missing required R2/S3 environment variables: {', '.join(missing)}")

    region = source.get("S3_REGION", "").strip()
    if not region and endpoint_url:
        host = urllib.parse.urlsplit(endpoint_url).hostname or ""
        match = _B2_ENDPOINT_RE.match(host)
        region = match.group(1) if match else "auto"
    if not region:
        region = "auto"

    account_id = source.get("R2_ACCOUNT_ID", "").strip() or region
    return R2Config(
        account_id=account_id,
        access_key_id=source["R2_ACCESS_KEY_ID"].strip(),
        secret_access_key=source["R2_SECRET_ACCESS_KEY"].strip(),
        bucket=source["R2_BUCKET"].strip(),
        endpoint_url=endpoint_url,
        region=region,
    )


def _sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _iter_source_items(source: Path) -> list[tuple[str, int, str, Path | None, bytes | None]]:
    """Return sorted (rel_path, size, sha256, source_path, inline_bytes) tuples."""
    if not source.exists():
        raise FileNotFoundError(f"Asset source does not exist: {source}")

    items: dict[str, tuple[str, int, str, Path | None, bytes | None]] = {}
    if source.is_dir():
        root = source.resolve()
        for file_path in sorted(root.rglob("*")):
            if not file_path.is_file():
                continue
            if file_path.name in IGNORED_FILENAMES:
                continue
            resolved = file_path.resolve()
            resolved.relative_to(root)  # Reject symlinks escaping source root.
            rel_path = normalize_rel_path(resolved.relative_to(root).as_posix())
            sha256, size = _sha256_file(resolved)
            items[rel_path] = (rel_path, size, sha256, resolved, None)
    elif source.suffix.lower() == ".zip":
        with zipfile.ZipFile(source, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                if Path(info.filename).name in IGNORED_FILENAMES:
                    continue
                rel_path = normalize_rel_path(info.filename)
                if rel_path in items:
                    continue
                data = zf.read(info.filename)
                sha256 = hashlib.sha256(data).hexdigest()
                items[rel_path] = (rel_path, len(data), sha256, None, data)
    elif tarfile.is_tarfile(source):
        with tarfile.open(source, "r:*") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                if Path(member.name).name in IGNORED_FILENAMES:
                    continue
                rel_path = normalize_rel_path(member.name)
                if rel_path in items:
                    continue
                extracted = tf.extractfile(member)
                if extracted is None:
                    continue
                data = extracted.read()
                sha256 = hashlib.sha256(data).hexdigest()
                items[rel_path] = (rel_path, len(data), sha256, None, data)
    else:
        raise ValueError(f"Unsupported asset source (expected directory, zip, or tar): {source}")

    return [items[key] for key in sorted(items)]


def prepare_assets(
    *,
    source: Path,
    game_slug: str,
    prefix: str | None = None,
    stage_dir: Path | None = None,
    dedup_mode: str = "manifest",
    manifest_path: Path | None = None,
) -> AssetPlan:
    """Pre-extract, hash, deduplicate, and optionally stage static assets under `<prefix>/`."""
    slug = validate_game_slug(game_slug)
    resolved_prefix = (prefix or slug).strip("/")
    if not resolved_prefix:
        raise ValueError("Prefix must be non-empty")
    if dedup_mode not in ("manifest", "content"):
        raise ValueError(f"Unsupported dedup_mode: {dedup_mode!r}")

    items = _iter_source_items(source)
    canonical_by_hash: dict[str, str] = {}
    groups_by_hash: dict[str, list[str]] = {}
    entries: list[AssetEntry] = []
    aliases: dict[str, str] = {}
    total_bytes = 0
    unique_bytes = 0

    for rel_path, size, sha256, source_path, inline_bytes in items:
        total_bytes += size
        groups_by_hash.setdefault(sha256, []).append(rel_path)
        is_first = sha256 not in canonical_by_hash
        if is_first:
            canonical_by_hash[sha256] = rel_path
            unique_bytes += size
        canonical_rel = canonical_by_hash[sha256]
        aliases[rel_path] = f"{resolved_prefix}/{canonical_rel}"

        if dedup_mode == "content" and not is_first:
            continue

        object_key = f"{resolved_prefix}/{rel_path}"
        entries.append(
            AssetEntry(
                object_key=object_key,
                rel_path=rel_path,
                sha256=sha256,
                size=size,
                content_type=content_type_for(rel_path),
                cache_control=cache_control_for(object_key),
                source_path=source_path,
                inline_bytes=inline_bytes,
            )
        )

    duplicates = {h: paths for h, paths in groups_by_hash.items() if len(paths) > 1}
    plan = AssetPlan(
        game_slug=slug,
        prefix=resolved_prefix,
        dedup_mode=dedup_mode,
        total_files=len(items),
        unique_files=len(canonical_by_hash),
        total_bytes=total_bytes,
        unique_bytes=unique_bytes,
        entries=entries,
        duplicates=duplicates,
        aliases=aliases,
    )

    if stage_dir is not None:
        stage_root = stage_dir.resolve()
        for entry in plan.entries:
            target = (stage_root / entry.object_key).resolve()
            target.relative_to(stage_root)
            target.parent.mkdir(parents=True, exist_ok=True)
            if entry.inline_bytes is not None:
                target.write_bytes(entry.inline_bytes)
            elif entry.source_path is not None:
                shutil.copy2(entry.source_path, target)

    if manifest_path is not None:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(plan.to_manifest(), indent=2), encoding="utf-8")

    return plan


def _hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _sigv4_signing_key(secret_key: str, date_stamp: str, region: str, service: str) -> bytes:
    k_date = _hmac_sha256(f"AWS4{secret_key}".encode(), date_stamp)
    k_region = _hmac_sha256(k_date, region)
    k_service = _hmac_sha256(k_region, service)
    return _hmac_sha256(k_service, "aws4_request")


def sign_r2_request(
    *,
    cfg: R2Config,
    method: str,
    object_key: str,
    body: bytes = b"",
    extra_headers: dict[str, str] | None = None,
    amz_date: str | None = None,
    query_params: dict[str, str] | None = None,
) -> dict[str, str]:
    """Build AWS Signature Version 4 headers for R2 or custom S3 endpoints (service='s3')."""
    now_str = amz_date or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now_str[:8]
    payload_hash = hashlib.sha256(body).hexdigest()

    headers: dict[str, str] = {
        "Host": cfg.host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": now_str,
    }
    if extra_headers:
        headers.update(extra_headers)

    stripped_key = object_key.lstrip("/")
    raw_uri = f"{cfg.bucket}/{stripped_key}" if stripped_key else cfg.bucket
    canonical_uri = "/" + urllib.parse.quote(raw_uri, safe="/")
    canonical_query = ""
    if query_params:
        canonical_query = "&".join(
            f"{urllib.parse.quote(k, safe='')}={urllib.parse.quote(v, safe='')}"
            for k, v in sorted(query_params.items())
        )
    lower_headers = {k.lower(): " ".join(v.strip().split()) for k, v in headers.items()}
    sorted_keys = sorted(lower_headers)
    canonical_headers = "".join(f"{k}:{lower_headers[k]}\n" for k in sorted_keys)
    signed_headers = ";".join(sorted_keys)

    canonical_request = (
        f"{method.upper()}\n{canonical_uri}\n{canonical_query}\n"
        f"{canonical_headers}\n{signed_headers}\n{payload_hash}"
    )
    credential_scope = f"{date_stamp}/{cfg.region}/s3/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            now_str,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )
    signing_key = _sigv4_signing_key(cfg.secret_access_key, date_stamp, cfg.region, "s3")
    signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    headers["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={cfg.access_key_id}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return headers


_RETRYABLE_HTTP_CODES = frozenset({429, 500, 502, 503, 504})
_S3_NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}


class R2HttpClient:
    """Minimal S3-compatible HTTPS client for R2 and Backblaze B2 with retries."""

    def __init__(self, cfg: R2Config, timeout_s: int = 180, max_retries: int = 5) -> None:
        self._cfg = cfg
        self._timeout_s = timeout_s
        self._max_retries = max_retries

    def _object_url(self, key: str) -> str:
        stripped = key.lstrip("/")
        raw = f"{self._cfg.bucket}/{stripped}" if stripped else self._cfg.bucket
        encoded_path = urllib.parse.quote(raw, safe="/")
        return f"{self._cfg.endpoint}/{encoded_path}"

    def _sleep_backoff(self, attempt: int) -> None:
        time.sleep(min(2.0**attempt, 16.0))

    def list_objects(self, prefix: str) -> dict[str, int]:
        """Return {key: size} for all objects under prefix via ListObjectsV2."""
        found: dict[str, int] = {}
        continuation_token: str | None = None
        while True:
            params: dict[str, str] = {"list-type": "2", "prefix": prefix}
            if continuation_token:
                params["continuation-token"] = continuation_token
            qs = "&".join(
                f"{urllib.parse.quote(k, safe='')}={urllib.parse.quote(v, safe='')}"
                for k, v in sorted(params.items())
            )
            url = f"{self._object_url('')}?{qs}"
            xml_bytes = b""
            for attempt in range(self._max_retries + 1):
                headers = sign_r2_request(
                    cfg=self._cfg,
                    method="GET",
                    object_key="",
                    query_params=params,
                )
                req = urllib.request.Request(url, headers=headers, method="GET")
                try:
                    with urllib.request.urlopen(req, timeout=self._timeout_s) as resp:
                        xml_bytes = resp.read()
                    break
                except urllib.error.HTTPError as exc:
                    if exc.code in _RETRYABLE_HTTP_CODES and attempt < self._max_retries:
                        self._sleep_backoff(attempt)
                        continue
                    raise
                except (urllib.error.URLError, TimeoutError, OSError):
                    if attempt < self._max_retries:
                        self._sleep_backoff(attempt)
                        continue
                    raise
            root = ET.fromstring(xml_bytes)
            for item in root.findall("s3:Contents", _S3_NS):
                key = item.findtext("s3:Key", "", _S3_NS)
                size_str = item.findtext("s3:Size", "0", _S3_NS)
                if key:
                    found[key] = int(size_str)
            is_truncated = root.findtext("s3:IsTruncated", "false", _S3_NS).lower() == "true"
            if not is_truncated:
                break
            continuation_token = root.findtext("s3:NextContinuationToken", None, _S3_NS)
            if not continuation_token:
                break
        return found

    def head_exists(self, key: str, expected_size: int) -> bool:
        for attempt in range(self._max_retries + 1):
            headers = sign_r2_request(cfg=self._cfg, method="HEAD", object_key=key)
            req = urllib.request.Request(self._object_url(key), headers=headers, method="HEAD")
            try:
                with urllib.request.urlopen(req, timeout=self._timeout_s) as resp:
                    content_length = resp.headers.get("Content-Length")
                    return content_length is not None and int(content_length) == expected_size
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    return False
                if exc.code in _RETRYABLE_HTTP_CODES and attempt < self._max_retries:
                    self._sleep_backoff(attempt)
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, OSError):
                if attempt < self._max_retries:
                    self._sleep_backoff(attempt)
                    continue
                raise
        return False

    def put_object(
        self,
        key: str,
        data: bytes,
        content_type: str,
        cache_control: str,
    ) -> None:
        for attempt in range(self._max_retries + 1):
            headers = sign_r2_request(
                cfg=self._cfg,
                method="PUT",
                object_key=key,
                body=data,
                extra_headers={
                    "Content-Type": content_type,
                    "Cache-Control": cache_control,
                    "Content-Length": str(len(data)),
                },
            )
            req = urllib.request.Request(
                self._object_url(key),
                data=data,
                headers=headers,
                method="PUT",
            )
            try:
                with urllib.request.urlopen(req, timeout=self._timeout_s) as resp:
                    if resp.status not in (200, 201, 204):
                        raise RuntimeError(f"Unexpected R2 upload status {resp.status} for {key}")
                    return
            except urllib.error.HTTPError as exc:
                if exc.code in _RETRYABLE_HTTP_CODES and attempt < self._max_retries:
                    self._sleep_backoff(attempt)
                    continue
                raise
            except (urllib.error.URLError, TimeoutError, OSError):
                if attempt < self._max_retries:
                    self._sleep_backoff(attempt)
                    continue
                raise


def upload_plan(
    plan: AssetPlan,
    *,
    client: ObjectStoreClient | None = None,
    dry_run: bool = False,
    skip_existing: bool = False,
    workers: int = 4,
) -> dict[str, int]:
    """Upload all planned entries to R2 (or simulate in dry-run mode)."""
    if dry_run:
        return {
            "planned": len(plan.entries),
            "uploaded": 0,
            "skipped": 0,
            "total_bytes": sum(e.size for e in plan.entries),
        }
    if client is None:
        raise ValueError("ObjectStoreClient is required when dry_run=False")

    existing_sizes: dict[str, int] | None = None
    if skip_existing:
        list_fn = getattr(client, "list_objects", None)
        if callable(list_fn):
            raw_existing = list_fn(f"{plan.prefix}/")
            if isinstance(raw_existing, dict):
                existing_sizes = raw_existing
                print(
                    f"[upload] Found {len(existing_sizes)} existing objects under {plan.prefix}/",
                    file=sys.stderr,
                    flush=True,
                )

    def _process(entry: AssetEntry) -> str:
        if skip_existing:
            if existing_sizes is not None:
                if existing_sizes.get(entry.object_key) == entry.size:
                    return "skipped"
            elif client.head_exists(entry.object_key, entry.size):
                return "skipped"
        client.put_object(
            entry.object_key,
            entry.read_bytes(),
            entry.content_type,
            entry.cache_control,
        )
        return "uploaded"

    uploaded = 0
    skipped = 0
    done = 0
    total_entries = len(plan.entries)
    max_workers = max(1, workers)
    if max_workers == 1:
        for entry in plan.entries:
            result = _process(entry)
            done += 1
            if result == "skipped":
                skipped += 1
            else:
                uploaded += 1
            if done % 250 == 0 or done == total_entries:
                print(
                    f"[upload] {done}/{total_entries} (uploaded={uploaded}, skipped={skipped})",
                    file=sys.stderr,
                    flush=True,
                )
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
            for result in pool.map(_process, plan.entries):
                done += 1
                if result == "skipped":
                    skipped += 1
                else:
                    uploaded += 1
                if done % 250 == 0 or done == total_entries:
                    print(
                        f"[upload] {done}/{total_entries} (uploaded={uploaded}, skipped={skipped})",
                        file=sys.stderr,
                        flush=True,
                    )

    return {
        "planned": len(plan.entries),
        "uploaded": uploaded,
        "skipped": skipped,
        "total_bytes": sum(e.size for e in plan.entries),
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Pre-extract, deduplicate, and upload static game assets to Cloudflare R2."
    )
    parser.add_argument("--game-slug", help="Game slug prefix (e.g. social_empires)")
    parser.add_argument(
        "--source",
        type=Path,
        help="Pre-extracted asset directory or local archive (.zip/.tar/.tar.gz/.tgz)",
    )
    parser.add_argument("--prefix", help="Optional bucket prefix override (defaults to game slug)")
    parser.add_argument(
        "--dedup-mode",
        choices=("manifest", "content"),
        default="manifest",
        help="manifest keeps all logical paths (safe default); content uploads unique blobs only",
    )
    parser.add_argument(
        "--stage-dir",
        type=Path,
        help="Optional local directory to stage pre-extracted <prefix>/ assets",
    )
    parser.add_argument(
        "--dedup-manifest",
        type=Path,
        help="Optional JSON output path for SHA-256 deduplication manifest",
    )
    parser.add_argument("--skip-existing", action="store_true", help="Skip matching existing keys")
    parser.add_argument("--dry-run", action="store_true", help="Plan only; do not upload to R2")
    parser.add_argument("--workers", type=int, default=4, help="Concurrent upload workers")
    parser.add_argument(
        "--print-cors-policy",
        action="store_true",
        help="Print Cloudflare R2 CORS JSON policy for APP_DOMAIN and exit",
    )
    parser.add_argument(
        "--app-domain",
        default=os.environ.get("APP_DOMAIN", ""),
        help="Origin domain for CORS policy (defaults to APP_DOMAIN env var)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.print_cors_policy:
        print(json.dumps(build_cors_policy(args.app_domain), indent=2))
        return 0

    if not args.game_slug or not args.source:
        print("Error: --game-slug and --source are required unless --print-cors-policy is set.",
              file=sys.stderr)
        return 2

    plan = prepare_assets(
        source=args.source,
        game_slug=args.game_slug,
        prefix=args.prefix,
        stage_dir=args.stage_dir,
        dedup_mode=args.dedup_mode,
        manifest_path=args.dedup_manifest,
    )

    client: R2HttpClient | None = None
    if not args.dry_run:
        cfg = load_r2_config()
        client = R2HttpClient(cfg)

    summary = upload_plan(
        plan,
        client=client,
        dry_run=args.dry_run,
        skip_existing=args.skip_existing,
        workers=args.workers,
    )
    report = {
        "game_slug": plan.game_slug,
        "prefix": plan.prefix,
        "dedup_mode": plan.dedup_mode,
        "total_files": plan.total_files,
        "unique_files": plan.unique_files,
        "duplicate_groups": len(plan.duplicates),
        "saved_bytes": plan.total_bytes - plan.unique_bytes,
        **summary,
        "dry_run": args.dry_run,
    }
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
