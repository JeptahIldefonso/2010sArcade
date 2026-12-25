#!/usr/bin/env python3
"""Measure and deduplicate FarmVille 1 runtime assets for Cloudflare R2 offload.

Read-only tool: never downloads WARCs or modifies source assets. Supports:
- Measuring logical vs unique `(md5, ext)` entries in `assethash.master.amf.gz`
- Measuring SHA-256 deduplicated runtime files in an extracted `assets/` directory
  while pruning non-runtime authoring files (`.fla`, `.psd`, `.tmp`, OS metadata).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import zlib
from pathlib import Path
from typing import Any

PRUNED_EXTENSIONS = frozenset({".fla", ".psd", ".ai", ".bak", ".tmp", ".log", ".warc", ".gz"})
IGNORED_FILENAMES = frozenset({".DS_Store", "Thumbs.db", "desktop.ini"})
ARCHIVE_ORG_WARC_STATS: dict[str, Any] = {
    "source": "https://archive.org/download/original-farmville/",
    "warc_files": 4,
    "compressed_bytes": 19_126_111_395,  # 17.81 GiB (exceeds R2 10 GB free tier)
    "r2_free_tier_bytes": 10_000_000_000,
}


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def measure_assethash(assethash_path: Path) -> dict[str, Any]:
    """Decode `assethash.master.amf.gz` and count unique `(md5, ext)` asset targets."""
    import pyamf

    raw = assethash_path.read_bytes()
    try:
        decompressed = zlib.decompress(raw)
    except zlib.error:
        decompressed = gzip.decompress(raw)

    decoded = pyamf.decode(decompressed, encoding=pyamf.AMF3).readElement()
    if not isinstance(decoded, dict):
        raise TypeError("Expected AMF3 dict at root of assethash.master.amf.gz")

    total_entries = 0
    unique_pairs: set[tuple[str, str]] = set()
    unique_md5: set[str] = set()
    runtime_pairs: set[tuple[str, str]] = set()
    ext_counts: dict[str, int] = {}

    for mapping in decoded.values():
        if not isinstance(mapping, dict):
            continue
        for logical_name, md5_hash in mapping.items():
            total_entries += 1
            ext = os.path.splitext(str(logical_name))[1].lower()
            ext_key = ext or "(none)"
            ext_counts[ext_key] = ext_counts.get(ext_key, 0) + 1
            pair = (str(md5_hash), ext)
            unique_pairs.add(pair)
            unique_md5.add(str(md5_hash))
            if ext not in PRUNED_EXTENSIONS:
                runtime_pairs.add(pair)

    return {
        "categories": len(decoded),
        "total_logical_entries": total_entries,
        "unique_md5_ext_files": len(unique_pairs),
        "unique_md5_only": len(unique_md5),
        "unique_runtime_md5_ext_files": len(runtime_pairs),
        "dedup_ratio": round(1.0 - (len(unique_pairs) / max(total_entries, 1)), 4),
        "top_extensions": dict(sorted(ext_counts.items(), key=lambda kv: -kv[1])[:12]),
    }


def measure_extracted_assets(assets_root: Path) -> dict[str, Any]:
    """Measure deduplicated runtime bytes inside an extracted FarmVille `assets/` folder."""
    total_files = 0
    runtime_files = 0
    pruned_files = 0
    total_bytes = 0
    runtime_bytes = 0
    seen_hashes: dict[str, int] = {}
    duplicate_files = 0
    duplicate_bytes_saved = 0

    for root, _dirs, files in os.walk(assets_root):
        for filename in sorted(files):
            if filename in IGNORED_FILENAMES:
                continue
            path = Path(root) / filename
            if not path.is_file():
                continue
            size = path.stat().st_size
            total_files += 1
            total_bytes += size

            ext = path.suffix.lower()
            if ext in PRUNED_EXTENSIONS:
                pruned_files += 1
                continue

            runtime_files += 1
            runtime_bytes += size
            digest = _sha256_file(path)
            if digest in seen_hashes:
                duplicate_files += 1
                duplicate_bytes_saved += size
            else:
                seen_hashes[digest] = size

    unique_runtime_bytes = sum(seen_hashes.values())
    return {
        "total_files": total_files,
        "total_bytes": total_bytes,
        "runtime_files": runtime_files,
        "runtime_bytes": runtime_bytes,
        "pruned_files": pruned_files,
        "unique_runtime_files": len(seen_hashes),
        "unique_runtime_bytes": unique_runtime_bytes,
        "duplicate_files": duplicate_files,
        "duplicate_bytes_saved": duplicate_bytes_saved,
        "fits_r2_free_tier": unique_runtime_bytes <= ARCHIVE_ORG_WARC_STATS["r2_free_tier_bytes"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure FarmVille 1 deduplicated runtime assets")
    parser.add_argument("--assethash", type=Path, help="Path to assethash.master.amf.gz")
    parser.add_argument("--assets-dir", type=Path, help="Path to extracted assets/ directory")
    args = parser.parse_args(argv)

    report: dict[str, Any] = {"archive": ARCHIVE_ORG_WARC_STATS}
    if args.assethash:
        report["assethash"] = measure_assethash(args.assethash)
    if args.assets_dir:
        report["extracted"] = measure_extracted_assets(args.assets_dir)

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
