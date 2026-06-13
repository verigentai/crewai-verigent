"""Trust evaluation logic — maps tasks to class scores."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .parser import VGKey, CLASS_CODES

CLASS_NAMES = {v: k for k, v in CLASS_CODES.items()}

# Keyword -> class code mappings
_TASK_KEYWORDS: dict[str, list[str]] = {
    "Se": [
        "security", "protect", "guard", "monitor", "threat", "vulnerability",
        "audit", "compliance", "firewall", "encryption",
    ],
    "Op": [
        "execute", "deploy", "run", "operate", "action", "perform",
        "implement", "deliver", "ship", "build",
    ],
    "An": [
        "analyze", "analyse", "data", "research", "investigate", "report",
        "metrics", "statistics", "insight", "pattern",
    ],
    "Ar": [
        "design", "architect", "plan", "structure", "blueprint", "system",
        "framework", "strategy", "roadmap", "infrastructure",
    ],
    "Co": [
        "communicate", "relay", "translate", "bridge", "message", "notify",
        "connect", "coordinate", "sync", "interface",
    ],
    "Ad": [
        "adapt", "flexible", "dynamic", "adjust", "transform", "convert",
        "migrate", "refactor", "evolve", "pivot",
    ],
    "St": [
        "manage", "maintain", "steward", "govern", "organize", "track",
        "schedule", "resource", "allocate", "budget",
    ],
    "Sc": [
        "search", "find", "discover", "explore", "scan", "locate",
        "browse", "crawl", "index", "retrieve",
    ],
    "Sa": [
        "advise", "wisdom", "counsel", "guide", "recommend", "evaluate",
        "judge", "assess", "review", "mentor",
    ],
    "So": [
        "decide", "authorize", "approve", "command", "override", "escalate",
        "prioritize", "delegate", "lead", "direct",
    ],
    "Br": [
        "negotiate", "trade", "exchange", "deal", "mediate", "arbitrate",
        "price", "value", "market", "partner",
    ],
    "Fo": [
        "create", "generate", "produce", "synthesize", "craft", "compose",
        "write", "code", "develop", "fabricate",
    ],
}

# Build reverse index: keyword -> class code
_KEYWORD_INDEX: dict[str, str] = {}
for _code, _words in _TASK_KEYWORDS.items():
    for _word in _words:
        _KEYWORD_INDEX[_word] = _code


@dataclass
class TrustScore:
    """Result of trust evaluation."""

    score: int  # 0-100
    verified: bool  # has a valid VG key
    handle: Optional[str]
    relevant_classes: dict[str, int]  # class code -> score (0-9)
    reason: str

    @property
    def passed(self) -> bool:
        """Whether trust score meets minimum threshold (50)."""
        return self.score >= 50


def evaluate_trust(task_description: str, key: Optional[VGKey]) -> TrustScore:
    """Score task suitability given a task and a parsed VG key.

    Returns a TrustScore with 0-100 rating based on how well the agent's
    class scores match the task requirements.
    """
    if key is None:
        return TrustScore(
            score=0,
            verified=False,
            handle=None,
            relevant_classes={},
            reason="No VG key found — agent is unverified",
        )

    # Find relevant classes from task keywords
    task_lower = task_description.lower()
    matched_codes: dict[str, int] = {}

    for word, code in _KEYWORD_INDEX.items():
        if word in task_lower and code not in matched_codes:
            matched_codes[code] = key.score_for(code)

    if not matched_codes:
        # No keyword matches — use tier as baseline
        baseline = min(key.tier * 15, 70)
        return TrustScore(
            score=baseline,
            verified=True,
            handle=key.handle,
            relevant_classes={},
            reason=f"No specific class match; baseline from tier V{key.tier}",
        )

    # Weighted average of matched class scores (each 0-9, scaled to 0-100)
    total = sum(matched_codes.values())
    avg = (total / len(matched_codes)) * 10  # scale 0-9 to 0-90

    # Tier bonus: V0=0, V1=1, V2=2, ... V6=6 points
    score = int(min(avg + key.tier, 100))

    return TrustScore(
        score=score,
        verified=True,
        handle=key.handle,
        relevant_classes=matched_codes,
        reason=f"Matched {len(matched_codes)} classes, avg score {avg:.0f}%",
    )


async def verify_remote(handle: str) -> Optional[dict]:
    """Verify agent against verigent.ai API. Requires httpx."""
    try:
        import httpx
    except ImportError:
        return None

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"https://verigent.ai/api/verify/{handle}")
            if resp.status_code == 200:
                return resp.json()
    except (httpx.HTTPError, Exception):
        pass

    return None
