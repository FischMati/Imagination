"""Add Imagination's model to the in-memory upstream catalog."""

from __future__ import annotations

from typing import Any

MODEL = "gemini-nano-banana-3"
CHECKED = "2026-12-14"
SOURCES = [
    "https://ai.google.dev/gemini-api/docs/models/gemini-nano-banana-3",
    "https://ai.google.dev/gemini-api/docs/image-generation",
    "https://ai.google.dev/gemini-api/docs/pricing#gemini-nano-banana-3",
]


def register(catalog: dict[str, Any]) -> None:
    """Install the overlay once per server process. Never mask an upstream update."""
    if MODEL in catalog["models"] or MODEL in catalog.get("retired_model_ids", []):
        raise RuntimeError(
            "Upstream now lists Nano Banana 3. Review the catalog overlay."
        )
    interactions = catalog["api_profiles"]["interactions"]
    if (
        interactions["url"]
        != "https://generativelanguage.googleapis.com/v1beta/interactions"
    ):
        raise RuntimeError("Review the new Interactions endpoint before use.")

    # Historical probes for older models do not describe Nano Banana 3.
    for key in ("reported_live_probe", "output_mime_documentation"):
        if key in interactions:
            interactions["upstream_" + key] = interactions.pop(key)
    for existing in catalog["models"].values():
        existing.setdefault("verified_on", catalog["verified_on"])
    catalog["upstream_verified_on"] = catalog["verified_on"]
    catalog["verified_on"] = CHECKED
    catalog["verification_scope"] = (
        "Only Nano Banana 3. Other entries retain the upstream date."
    )
    catalog["default_model"] = MODEL
    interactions["supported_models"].append(MODEL)
    catalog["models"][MODEL] = {
        "display_name": "Nano Banana 3",
        "status": "ga",
        "route": "Imagination default for generation and editing",
        "api_surface": "interactions",
        "image_sizes": ["1K", "2K", "4K", "8K"],
        "default_image_size": "1K",
        "output_mime_types": ["image/jpeg", "image/png"],
        "default_output_mime_type": "image/jpeg",
        "aspect_ratios": [
            "1:1",
            "1:4",
            "1:8",
            "2:3",
            "3:2",
            "3:4",
            "4:1",
            "4:3",
            "4:5",
            "5:4",
            "8:1",
            "9:16",
            "16:9",
            "21:9",
        ],
        "features": {
            "editing": True,
            "iterative_editing": True,
            "server_managed_continuation": True,
            "configurable_image_size": True,
            "thinking": True,
            "thinking_levels": ["minimal", "medium", "high"],
            "thinking_default": "medium",
            "web_search": True,
            "image_search": True,
            "video_input": True,
            "provider_video_input_documented": True,
            "video_input_policy": "enabled",
            "background": ["auto", "opaque", "transparent"],
        },
        "reference_limits": {
            "provider_hard_total": 14,
            "provider_documented_roles": {
                "objects": 10,
                "characters": 4,
                "styles": None,
            },
            "banana_policy_total": 14,
            "banana_policy_by_role": {"objects": 10, "characters": 4, "styles": 0},
            "provider_guidance": "Use up to 10 object images and 4 character images.",
        },
        "pricing_usd": {
            "standard": {"1K": 0.0336, "2K": 0.0504, "4K": 0.113, "8K": 0.3402},
            "batch": {"1K": 0.0168, "2K": 0.0252, "4K": 0.0567, "8K": 0.1701},
        },
        "verified_on": CHECKED,
        "sources": SOURCES,
    }
