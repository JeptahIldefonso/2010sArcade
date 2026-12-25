"""Ruffle AMF0/AMF3 wire-normalization shim for Empires & Allies (PyAMF/py3amf).

Addresses Ruffle AMF bugs (e.g. ruffle-rs/ruffle#24697, #22965) and AcidCaos/raisetheempires#49:
- Converts dense 0..n-1 AMF0 ECMA arrays (`pyamf.MixedArray`) sent by Ruffle into Python lists.
- Coerces whole-number IEEE-754 floats into Python ints while preserving non-integral floats,
  booleans, and non-finite numbers (`NaN`, `Inf`).
"""

from __future__ import annotations

import math
from typing import Any

import pyamf

MAX_AMF_DEPTH = 32
_MAX_SAFE_INT_FLOAT = float(2**53)


def _is_dense_int_keys(mapping: pyamf.MixedArray) -> bool:
    return all(isinstance(k, int) and not isinstance(k, bool) for k in mapping) and (
        sorted(mapping) == list(range(len(mapping)))
    )


def _is_dense_str_keys(mapping: pyamf.MixedArray) -> bool:
    for key in mapping:
        if not isinstance(key, str) or not key.isascii() or not key.isdigit():
            return False
        if str(int(key)) != key:
            return False
    return sorted(int(k) for k in mapping) == list(range(len(mapping)))


def normalize_ruffle_amf(
    value: Any,
    *,
    _depth: int = 0,
    _seen: set[int] | None = None,
) -> Any:
    """Recursively normalize decoded PyAMF values from Ruffle into Python-friendly types."""
    if _depth > MAX_AMF_DEPTH:
        raise ValueError(f"AMF payload nesting exceeds maximum depth {MAX_AMF_DEPTH}")

    if isinstance(value, bool):
        return value

    if isinstance(value, float):
        if math.isfinite(value) and value.is_integer() and abs(value) <= _MAX_SAFE_INT_FLOAT:
            return int(value)
        return value

    active = _seen if _seen is not None else set()
    obj_id = id(value)

    if isinstance(value, pyamf.MixedArray):
        if obj_id in active:
            raise ValueError("Cyclic reference detected in AMF MixedArray")
        active.add(obj_id)
        try:
            if _is_dense_int_keys(value):
                return [
                    normalize_ruffle_amf(value[i], _depth=_depth + 1, _seen=active)
                    for i in range(len(value))
                ]
            if _is_dense_str_keys(value):
                return [
                    normalize_ruffle_amf(value[str(i)], _depth=_depth + 1, _seen=active)
                    for i in range(len(value))
                ]
            return {
                k: normalize_ruffle_amf(v, _depth=_depth + 1, _seen=active)
                for k, v in value.items()
            }
        finally:
            active.discard(obj_id)

    if isinstance(value, dict):
        if obj_id in active:
            raise ValueError("Cyclic reference detected in AMF object")
        active.add(obj_id)
        try:
            normalized = {
                key: normalize_ruffle_amf(item, _depth=_depth + 1, _seen=active)
                for key, item in value.items()
            }
            if isinstance(value, pyamf.ASObject):
                return pyamf.ASObject(normalized)
            return normalized
        finally:
            active.discard(obj_id)

    if isinstance(value, list):
        if obj_id in active:
            raise ValueError("Cyclic reference detected in AMF list")
        active.add(obj_id)
        try:
            return [
                normalize_ruffle_amf(item, _depth=_depth + 1, _seen=active)
                for item in value
            ]
        finally:
            active.discard(obj_id)

    if isinstance(value, tuple):
        if obj_id in active:
            raise ValueError("Cyclic reference detected in AMF tuple")
        active.add(obj_id)
        try:
            return tuple(
                normalize_ruffle_amf(item, _depth=_depth + 1, _seen=active)
                for item in value
            )
        finally:
            active.discard(obj_id)

    return value
