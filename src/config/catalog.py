"""Content catalog: dashboard categories, their channels and the minimum tier for each.

Access rules are hierarchical: a higher tier includes everything from the tiers below.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from src.models import Tier

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Feature:
    category: str
    key: str
    min_tier: Tier

    @property
    def id(self) -> str:
        return f"{self.category}:{self.key}"

    @property
    def label_key(self) -> str:
        return f"feat_{self.category}_{self.key}"


CATEGORIES: dict[str, tuple[Feature, ...]] = {
    "crypto": (
        Feature("crypto", "spot", Tier.PRO),
        Feature("crypto", "futures", Tier.PRO),
        Feature("crypto", "cfd", Tier.PRO),
        Feature("crypto", "news", Tier.BASIC),
    ),
    "forex": (
        Feature("forex", "currency", Tier.BASIC),
        Feature("forex", "gold", Tier.PRO),
        Feature("forex", "indices", Tier.PRO),
        Feature("forex", "oil", Tier.PREMIUM),
    ),
    "stocks": (
        Feature("stocks", "trend", Tier.PRO),
        Feature("stocks", "cfd", Tier.PRO),
        Feature("stocks", "trading", Tier.PRO),
        Feature("stocks", "halal", Tier.PREMIUM),
        Feature("stocks", "news", Tier.BASIC),
    ),
    "investment": (
        Feature("investment", "tips", Tier.BASIC),
        Feature("investment", "portfolio", Tier.BASIC),
        Feature("investment", "longterm", Tier.BASIC),
    ),
    "news": (
        Feature("news", "latest", Tier.BASIC),
        Feature("news", "trending", Tier.BASIC),
        Feature("news", "calendar", Tier.BASIC),
    ),
}


def get_feature(category: str, key: str) -> Feature | None:
    return next((f for f in CATEGORIES.get(category, ()) if f.key == key), None)


def has_access(tier: Tier | None, feature: Feature) -> bool:
    return tier is not None and tier >= feature.min_tier


def load_channel_links(path: Path | None) -> dict[str, str]:
    """Load optional ``{"crypto:spot": "https://t.me/..."}`` invite links.

    Invalid entries are skipped with a warning; a missing file yields no links.
    """
    if path is None:
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        log.warning("Channels file not found: %s", path.name)
        return {}
    except (OSError, json.JSONDecodeError) as exc:
        log.error("Channels file could not be read: %s", exc.__class__.__name__)
        return {}
    if not isinstance(raw, dict):
        log.error("Channels file must contain a JSON object")
        return {}

    valid_ids = {f.id for features in CATEGORIES.values() for f in features}
    links: dict[str, str] = {}
    for feature_id, url in raw.items():
        if feature_id not in valid_ids:
            log.warning("Unknown channel id in channels file: %s", feature_id)
        elif not isinstance(url, str) or urlparse(url).scheme != "https":
            log.warning("Channel link for %s must be an https:// URL", feature_id)
        else:
            links[feature_id] = url
    return links
