"""Read only the two public, advisory gateway metadata resources."""

import asyncio
import json

from .gateway_discovery_map import DIRECTORY_FACTS_RESOURCE, DIRECTORY_FACTS_SCHEMA
from .gateway_instance_dossier import INSTANCE_PROFILE_RESOURCE, MAX_PROFILE_BYTES, normalize_instance_profile


def _unique_fields(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Ambiguous gateway metadata")
    return value


async def read_metadata(access, instance_id, *, directory=False, timeout=3):
    """None denotes an unavailable optional resource. Reject an invalid response with {}.

    The caller can still use workspace memory with older gateways that have no
    resource. A conflicting or malformed response must never select a prior.
    """
    from pydantic import AnyUrl

    client = getattr(access, "client", None)
    if not instance_id or client is None or not callable(getattr(client, "connect", None)):
        return None
    uri = DIRECTORY_FACTS_RESOURCE if directory else INSTANCE_PROFILE_RESOURCE
    # The profile is bounded again after normalization. Allow wire whitespace.
    limit = 1024 * 1024 if directory else 2 * MAX_PROFILE_BYTES
    try:
        async with asyncio.timeout(timeout):
            async with client.connect() as conn:
                live = getattr(conn, "instance_identity", None)
                if live is not None and (not isinstance(live, dict) or live.get("instance_id") != instance_id):
                    return {}
                result = await getattr(conn, "session", conn).read_resource(AnyUrl(uri))
    except Exception:
        return None

    try:
        parts = getattr(result, "contents", ())
        if len(parts) != 1 or str(getattr(parts[0], "uri", None)) != uri:
            return {}
        text = getattr(parts[0], "text", None)
        if not isinstance(text, str) or len(text) > limit or len(text.encode()) > limit:
            return {}
        raw = json.loads(text, object_pairs_hook=_unique_fields)
        if not isinstance(raw, dict) or raw.get("instance_id", instance_id) != instance_id:
            return {}
        # Do not let normalization drop or repair a supplied identity field.
        # Missing fields are allowed on older publications.
        for key in ("provider_id", "source_instance", "catalog_revision", "schema_fingerprint"):
            if key in raw:
                value = raw[key]
                if (not isinstance(value, str) or not 0 < len(value) <= 128
                        or value != value.strip() or not value.isprintable()):
                    return {}
        if directory:
            return raw if raw.get("schema") == DIRECTORY_FACTS_SCHEMA else {}
        profile = normalize_instance_profile(raw)
        return profile if profile and profile.get("instance_id") == instance_id else {}
    except (ValueError, TypeError, RecursionError):
        return {}
