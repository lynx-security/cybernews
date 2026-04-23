"""Relevance scoring and content filtering for offensive security news."""

import re
from dataclasses import dataclass, field
from typing import Optional

import nltk
from thefuzz import fuzz

from app.config import BASE_DIR
from app.models import RiskLevel
from app.sources.config import KeywordConfig, SourcesConfig, get_keywords_dict
from app.sources.parser import Article
from app.utils.logging import get_logger

logger = get_logger(__name__)

# Download NLTK data (run once)
try:
    nltk.data.find("tokenizers/punkt")
except LookupError:
    nltk.download("punkt", quiet=True)

try:
    nltk.data.find("corpora/stopwords")
except LookupError:
    nltk.download("stopwords", quiet=True)


@dataclass
class ScoredContent:
    """Content with relevance scoring."""

    article: Article
    relevance_score: float
    risk_level: RiskLevel
    matched_keywords: dict[str, int] = field(default_factory=dict)
    exclusion_matches: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    why_matters: Optional[str] = None


class RelevanceFilter:
    """Filter and score content based on offensive security relevance."""

    # Minimum score to be considered relevant
    MIN_RELEVANCE_SCORE = 15.0

    # Maximum exclusion score before filtering out
    MAX_EXCLUSION_TOLERANCE = 2

    # Risk level thresholds
    CRITICAL_THRESHOLD = 80
    HIGH_THRESHOLD = 60
    MEDIUM_THRESHOLD = 40
    LOW_THRESHOLD = 25

    def __init__(self, config: SourcesConfig):
        self.config = config
        self.keywords = get_keywords_dict(config)
        self.exclusion_keywords = [kw.lower() for kw in config.exclusion_keywords]
        self.stemmer = nltk.PorterStemmer()

        # Compile keyword patterns for faster matching
        self.keyword_patterns: dict[str, re.Pattern] = {}
        for term in self.keywords.keys():
            # Create word boundary pattern
            pattern = re.compile(r'\b' + re.escape(term) + r'\b', re.IGNORECASE)
            self.keyword_patterns[term] = pattern

        # CVE pattern
        self.cve_pattern = re.compile(r'CVE-\d{4}-\d{4,}', re.IGNORECASE)

    def score_content(self, article: Article) -> ScoredContent:
        """Calculate relevance score for an article."""
        # Combine all text fields
        all_text = self._combine_text(article)
        all_text_lower = all_text.lower()

        # Track matched keywords and scores
        matched_keywords: dict[str, int] = {}
        total_score = 0.0

        # Score based on title (higher weight)
        title_lower = (article.title or "").lower()
        title_score = self._score_text(title_lower, weight_multiplier=2.5)
        matched_keywords.update(title_score[1])
        total_score += title_score[0]

        # Score based on summary
        if article.summary:
            summary_lower = article.summary.lower()
            summary_score = self._score_text(summary_lower, weight_multiplier=1.5)
            matched_keywords.update(summary_score[1])
            total_score += summary_score[0]

        # Score based on full content (if available)
        if article.content:
            content_lower = article.content.lower()
            content_score = self._score_text(content_lower, weight_multiplier=1.0)
            matched_keywords.update(content_score[1])
            total_score += content_score[0]

        # Check for exclusion keywords
        exclusion_matches = []
        for ex_kw in self.exclusion_keywords:
            if ex_kw in all_text_lower:
                exclusion_matches.append(ex_kw)
                # Reduce score for exclusion matches
                total_score *= 0.8

        # Boost score for source priority
        source_boost = self._get_source_boost(article.source_name)
        total_score *= source_boost

        # Determine risk level
        risk_level = self._determine_risk_level(total_score, matched_keywords)

        # Extract tags
        tags = self._extract_tags(matched_keywords, article.tags)

        # Generate "why it matters" explanation
        why_matters = self._generate_why_matters(matched_keywords, article)

        # Extract CVE mentions
        cves = self.cve_pattern.findall(all_text)
        if cves:
            tags.extend([cve.upper() for cve in cves])
            total_score += len(cves) * 5  # CVE bonus

        return ScoredContent(
            article=article,
            relevance_score=round(total_score, 2),
            risk_level=risk_level,
            matched_keywords=matched_keywords,
            exclusion_matches=exclusion_matches,
            tags=list(set(tags)),
            why_matters=why_matters,
        )

    def _combine_text(self, article: Article) -> str:
        """Combine all article text fields."""
        parts = [article.title or ""]
        if article.summary:
            parts.append(article.summary)
        if article.content:
            parts.append(article.content[:3000])  # Limit content length
        return " ".join(parts)

    def _score_text(self, text: str, weight_multiplier: float = 1.0) -> tuple[float, dict[str, int]]:
        """Score text against keywords and return (score, matched_keywords)."""
        total_score = 0.0
        matched: dict[str, int] = {}

        for term, weight in self.keywords.items():
            pattern = self.keyword_patterns.get(term)
            if not pattern:
                continue

            matches = len(pattern.findall(text))
            if matches > 0:
                # Score with diminishing returns for repeated matches
                term_score = weight * min(matches, 3) * weight_multiplier
                total_score += term_score
                matched[term] = matches

        return total_score, matched

    def _get_source_boost(self, source_name: str) -> float:
        """Get relevance boost based on source reputation."""
        boost_map = {
            "PortSwigger Research": 1.3,
            "SpecterOps": 1.3,
            "TrustedSec": 1.3,
            "Bishop Fox": 1.3,
            "Exploit Database": 1.4,
            "CISA Alerts": 1.3,
            "Red Canary": 1.2,
            "Krebs on Security": 1.2,
        }
        return boost_map.get(source_name, 1.0)

    def _determine_risk_level(
        self,
        score: float,
        matched_keywords: dict[str, int],
    ) -> RiskLevel:
        """Determine risk level based on score and matched keywords."""
        # Check for critical keywords
        critical_terms = {"zero-day", "0day", "rce", "remote code execution", "exploit", "c2", "beacon"}
        has_critical = any(kw.lower() in critical_terms for kw in matched_keywords.keys())

        if score >= self.CRITICAL_THRESHOLD or (has_critical and score >= self.HIGH_THRESHOLD):
            return RiskLevel.CRITICAL
        elif score >= self.HIGH_THRESHOLD:
            return RiskLevel.HIGH
        elif score >= self.MEDIUM_THRESHOLD:
            return RiskLevel.MEDIUM
        elif score >= self.LOW_THRESHOLD:
            return RiskLevel.LOW
        else:
            return RiskLevel.INFO

    def _extract_tags(
        self,
        matched_keywords: dict[str, int],
        existing_tags: list[str],
    ) -> list[str]:
        """Extract tags from matched keywords."""
        tags: list[str] = []

        # Map keywords to category tags
        category_map = {
            "pentest": "Pentesting",
            "red team": "Red Team",
            "exploit": "Exploitation",
            "zero-day": "Zero-Day",
            "rce": "RCE",
            "c2": "C2",
            "persistence": "Persistence",
            "privilege escalation": "PrivEsc",
            "lateral movement": "Lateral Movement",
            "credential theft": "Credentials",
            "phishing": "Phishing",
            "active directory": "Active Directory",
            "kerberos": "Kerberos",
            "malware": "Malware",
            "cloud": "Cloud",
            "container": "Containers",
        }

        for keyword in matched_keywords.keys():
            kw_lower = keyword.lower()
            for key, tag in category_map.items():
                if key in kw_lower or kw_lower in key:
                    tags.append(tag)

        # Add existing tags if relevant
        for tag in existing_tags:
            tag_lower = tag.lower()
            if any(kw in tag_lower for kw in ["exploit", "vulnerability", "attack", "threat"]):
                tags.append(tag)

        return list(set(tags))

    def _generate_why_matters(
        self,
        matched_keywords: dict[str, int],
        article: Article,
    ) -> str:
        """Generate explanation of why this matters to offensive operators."""
        if not matched_keywords:
            return "General security news item."

        # Build explanation based on top keywords
        top_keywords = sorted(
            matched_keywords.items(),
            key=lambda x: x[1],
            reverse=True,
        )[:3]

        reasons = []
        for kw, count in top_keywords:
            reason_map = {
                "pentest": "Contains penetration testing techniques or tools.",
                "red team": "Relevant to adversary simulation and red team operations.",
                "exploit": "Discusses exploit techniques or proof-of-concepts.",
                "zero-day": "Covers zero-day vulnerabilities - immediate operator attention required.",
                "rce": "Remote Code Execution vulnerability - high weaponization potential.",
                "c2": "Command and Control framework or technique discussion.",
                "persistence": "Persistence mechanisms for maintaining access.",
                "privilege escalation": "Privilege escalation techniques.",
                "lateral movement": "Lateral movement techniques for network pivoting.",
                "credential theft": "Credential theft or harvesting methods.",
                "phishing": "Phishing tradecraft or social engineering.",
                "active directory": "Active Directory attack techniques.",
                "kerberos": "Kerberos attacks (Golden/Silver tickets, AS-REP roasting).",
                "evasion": "Evasion or bypass techniques.",
                "payload": "Payload development or delivery methods.",
                "cloud": "Cloud attack paths or abuse techniques.",
                "container": "Container escape or Kubernetes attacks.",
                "supply chain": "Supply chain attack techniques.",
            }

            reason = reason_map.get(kw.lower())
            if reason:
                reasons.append(reason)

        if not reasons:
            return f"Contains offensive security keywords: {', '.join([k for k, _ in top_keywords])}."

        return " ".join(reasons[:2])

    def should_include(self, scored: ScoredContent) -> bool:
        """Determine if content should be included in the feed."""
        # Skip if relevance too low
        if scored.relevance_score < self.MIN_RELEVANCE_SCORE:
            return False

        # Skip if too many exclusion matches (likely off-topic)
        if len(scored.exclusion_matches) > self.MAX_EXCLUSION_TOLERANCE:
            logger.debug(
                f"Filtered out due to exclusion matches: {scored.article.title[:50]}"
            )
            return False

        # Skip if no offensive keywords matched
        if not scored.matched_keywords:
            return False

        return True

    def filter_articles(self, articles: list[Article]) -> list[ScoredContent]:
        """Filter and score a list of articles."""
        scored_items: list[ScoredContent] = []

        for article in articles:
            scored = self.score_content(article)
            if self.should_include(scored):
                scored_items.append(scored)

        # Sort by relevance score (highest first)
        scored_items.sort(key=lambda x: x.relevance_score, reverse=True)

        logger.info(f"Filtered {len(articles)} articles to {len(scored_items)} relevant items")
        return scored_items

    def detect_immediate_attention(self, scored_items: list[ScoredContent]) -> list[ScoredContent]:
        """Identify items requiring immediate operator attention."""
        immediate: list[ScoredContent] = []

        for item in scored_items:
            # Critical criteria
            is_critical = item.risk_level in (RiskLevel.CRITICAL, RiskLevel.HIGH)
            has_exploit = any(
                kw in ["exploit", "zero-day", "0day", "rce", "weaponized"]
                for kw in item.matched_keywords.keys()
            )
            has_c2 = any(
                kw in ["c2", "beacon", "persistence"]
                for kw in item.matched_keywords.keys()
            )

            if is_critical and (has_exploit or has_c2 or item.relevance_score >= 70):
                immediate.append(item)

        return immediate
