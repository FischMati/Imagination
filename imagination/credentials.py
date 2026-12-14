"""Keep credentials out of manifests, arguments, and MCP responses."""

from __future__ import annotations

import ctypes as ct
import getpass
import os
import sys
from typing import Any

SERVICE = b"io.github.FischMati.Imagination"
ACCOUNT = b"gemini"


class CredentialError(Exception):
    pass


def _security() -> Any:
    if sys.platform != "darwin":
        raise CredentialError("Set GEMINI_API_KEY in the server environment.")
    return ct.CDLL("/System/Library/Frameworks/Security.framework/Security")


def _valid(value: str) -> str:
    if (
        not 16 <= len(value) <= 1024
        or not value.isascii()
        or not value.isprintable()
        or " " in value
    ):
        raise CredentialError("Enter a single Gemini API key without spaces.")
    return value


def read_key() -> str:
    value = os.environ.get("GEMINI_API_KEY", "").strip()
    if value:
        return _valid(value)
    security = _security()
    length = ct.c_uint32()
    data = ct.c_void_p()
    status = security.SecKeychainFindGenericPassword(
        None,
        len(SERVICE),
        SERVICE,
        len(ACCOUNT),
        ACCOUNT,
        ct.byref(length),
        ct.byref(data),
        None,
    )
    if status:
        raise CredentialError(
            "Set GEMINI_API_KEY or add a key to the Imagination keychain entry."
        )
    try:
        return _valid(
            ct.string_at(data, length.value).decode("ascii", errors="replace")
        )
    finally:
        security.SecKeychainItemFreeContent(None, data)


def add_key(value: str) -> None:
    """Create only. The system refuses to overwrite an existing key."""
    raw = _valid(value.strip()).encode("ascii")
    status = _security().SecKeychainAddGenericPassword(
        None,
        len(SERVICE),
        SERVICE,
        len(ACCOUNT),
        ACCOUNT,
        len(raw),
        raw,
        None,
    )
    if status == -25299:
        raise CredentialError(
            "Imagination already has a key. Edit the entry in Keychain Access."
        )
    if status:
        raise CredentialError(
            "macOS could not save the key. Unlock the login keychain."
        )


def main() -> int:
    if len(sys.argv) != 1 or not sys.stdin.isatty():
        print("Run this command in a terminal without arguments.", file=sys.stderr)
        return 2
    try:
        add_key(getpass.getpass("Gemini API key (hidden): "))
    except (CredentialError, EOFError, KeyboardInterrupt) as exc:
        print(
            str(exc) if isinstance(exc, CredentialError) else "Canceled.",
            file=sys.stderr,
        )
        return 1
    print("Saved the Gemini API key in the macOS login keychain.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
