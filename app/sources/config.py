"""Source configuration management."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, List, Optional

import yaml

from app.config import BASE_DIR


@dataclass
class KeywordConfig:
    """Keyword with weight for relevance scoring."""

    term: str
    weight: int
    variations: List[str] = field(default_factory=list)

    def all_terms(self) -> List[str]:
        """Get all variations of the keyword."""
        return [self.term] + self.variations


@dataclass
class SourceConfig:
    """Configuration for a news source."""

    name: str
    url: str
    type: str  # 'rss' or 'html'
    category: str
    priority: int = 5
    rss_url: Optional[str] = None
    selectors: Optional[dict] = None


@dataclass
class SourcesConfig:
    """Complete sources configuration."""

    sources: List[SourceConfig] = field(default_factory=list)
    keywords: List[KeywordConfig] = field(default_factory=list)
    exclusion_keywords: List[str] = field(default_factory=list)


def load_sources_config(config_path: Optional[Path] = None) -> SourcesConfig:
    """Load sources configuration from YAML file."""
    if config_path is None:
        config_path = BASE_DIR / "sources.yaml"

    if not config_path.exists():
        raise FileNotFoundError(f"Sources config not found: {config_path}")

    with open(config_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    sources = []
    for source_data in data.get("sources", []):
        sources.append(
            SourceConfig(
                name=source_data["name"],
                url=source_data["url"],
                type=source_data["type"],
                category=source_data.get("category", "general"),
                priority=source_data.get("priority", 5),
                rss_url=source_data.get("rss_url"),
                selectors=source_data.get("selectors"),
            )
        )

    keywords = []
    for kw_data in data.get("keywords", []):
        keywords.append(
            KeywordConfig(
                term=kw_data["term"],
                weight=kw_data.get("weight", 5),
                variations=kw_data.get("variations", []),
            )
        )

    exclusion_keywords = data.get("exclusion_keywords", [])

    return SourcesConfig(
        sources=sources,
        keywords=keywords,
        exclusion_keywords=exclusion_keywords,
    )


def get_keywords_dict(config: SourcesConfig) -> dict[str, int]:
    """Convert keywords to a simple term->weight dictionary."""
    result = {}
    for kw in config.keywords:
        for term in kw.all_terms():
            result[term.lower()] = kw.weight
    return result
