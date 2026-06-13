"""CrewAI integration middleware — wraps Crew to add trust checking on delegation."""

from __future__ import annotations

import logging
from typing import Any, Callable, Optional

from crewai import Agent, Crew, Task

from .parser import VGKey, extract_vg_key
from .trust import TrustScore, evaluate_trust

logger = logging.getLogger("crewai_verigent")


class VerigentTrust:
    """Wraps a CrewAI Crew to inject trust verification on agent delegation.

    Usage:
        crew = Crew(agents=[...], tasks=[...])
        trusted_crew = VerigentTrust(crew)
        result = trusted_crew.kickoff()

    Or as a decorator:
        @VerigentTrust.wrap
        def build_crew():
            return Crew(agents=[...], tasks=[...])
    """

    def __init__(
        self,
        crew: Crew,
        *,
        min_score: int = 50,
        block_unverified: bool = False,
        on_decision: Optional[Callable[[Agent, Task, TrustScore], None]] = None,
    ):
        self.crew = crew
        self.min_score = min_score
        self.block_unverified = block_unverified
        self.on_decision = on_decision
        self._decisions: list[dict[str, Any]] = []

        self._patch_agents()

    @classmethod
    def wrap(
        cls,
        fn: Optional[Callable[..., Crew]] = None,
        *,
        min_score: int = 50,
        block_unverified: bool = False,
    ):
        """Decorator to wrap a crew-building function with trust verification."""
        def decorator(func: Callable[..., Crew]) -> Callable[..., VerigentTrust]:
            def wrapper(*args, **kwargs) -> VerigentTrust:
                crew = func(*args, **kwargs)
                return cls(crew, min_score=min_score, block_unverified=block_unverified)
            return wrapper

        if fn is not None:
            return decorator(fn)
        return decorator

    def _extract_key(self, agent: Agent) -> Optional[VGKey]:
        """Extract VG key from an agent's configuration."""
        return extract_vg_key(
            system_prompt=getattr(agent, "backstory", None) or getattr(agent, "system_prompt", None),
            metadata=getattr(agent, "metadata", None),
        )

    def _patch_agents(self) -> None:
        """Patch agent delegation to include trust checks."""
        for agent in self.crew.agents:
            if hasattr(agent, "delegate_work"):
                original_delegate = agent.delegate_work
                agent.delegate_work = self._make_trust_wrapper(agent, original_delegate)

            # Also patch execute_task for task assignment trust checks
            original_execute = getattr(agent, "execute_task", None)
            if original_execute:
                agent.execute_task = self._make_task_wrapper(agent, original_execute)

    def _make_trust_wrapper(self, delegator: Agent, original: Callable) -> Callable:
        """Create a delegation wrapper that checks trust before delegating."""
        def wrapper(task: Any, context: Any = None, **kwargs) -> Any:
            # Find the target agent from kwargs or context
            target = kwargs.get("coworker") or kwargs.get("agent")
            if target and isinstance(target, Agent):
                score = self._check_trust(delegator, target, task)
                if not score.passed and self.block_unverified:
                    logger.warning(
                        f"Blocked delegation from {delegator.role} to {target.role}: "
                        f"trust score {score.score} < {self.min_score}"
                    )
                    return f"Delegation blocked: {target.role} trust score too low ({score.score}/100)"
            return original(task, context, **kwargs)
        return wrapper

    def _make_task_wrapper(self, agent: Agent, original: Callable) -> Callable:
        """Wrap task execution to log trust evaluation."""
        def wrapper(task: Any, *args, **kwargs) -> Any:
            task_desc = getattr(task, "description", str(task)) if task else ""
            key = self._extract_key(agent)
            score = evaluate_trust(task_desc, key)
            self._log_decision(agent, task, score)
            return original(task, *args, **kwargs)
        return wrapper

    def _check_trust(self, delegator: Agent, target: Agent, task: Any) -> TrustScore:
        """Evaluate trust for a delegation."""
        task_desc = getattr(task, "description", str(task)) if task else ""
        key = self._extract_key(target)
        score = evaluate_trust(task_desc, key)
        self._log_decision(target, task, score, delegator=delegator)
        return score

    def _log_decision(
        self,
        agent: Agent,
        task: Any,
        score: TrustScore,
        delegator: Optional[Agent] = None,
    ) -> None:
        """Log a trust decision."""
        decision = {
            "agent": getattr(agent, "role", "unknown"),
            "handle": score.handle,
            "score": score.score,
            "verified": score.verified,
            "passed": score.passed,
            "reason": score.reason,
            "task": getattr(task, "description", str(task))[:100] if task else None,
        }
        if delegator:
            decision["delegator"] = getattr(delegator, "role", "unknown")

        self._decisions.append(decision)

        level = logging.INFO if score.passed else logging.WARNING
        logger.log(
            level,
            "Trust check: agent=%s handle=%s score=%d verified=%s — %s",
            decision["agent"],
            score.handle or "NONE",
            score.score,
            score.verified,
            score.reason,
        )

        if self.on_decision:
            self.on_decision(agent, task, score)

    @property
    def decisions(self) -> list[dict[str, Any]]:
        """All trust decisions made during this crew's execution."""
        return list(self._decisions)

    def kickoff(self, **kwargs) -> Any:
        """Run the crew with trust verification active."""
        logger.info("Starting crew with Verigent trust verification (min_score=%d)", self.min_score)
        return self.crew.kickoff(**kwargs)

    def __getattr__(self, name: str) -> Any:
        """Proxy other attributes to the underlying crew."""
        return getattr(self.crew, name)
