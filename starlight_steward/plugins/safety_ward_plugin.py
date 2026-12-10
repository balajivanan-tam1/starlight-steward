"""Security & Policy Guardrail Plugin for Starlight Steward (ADK ``BasePlugin``).

Implements ``ObservatorySafetyWardPlugin`` enforcing defense-in-depth across:
- ``before_model_callback``: prompt-injection / jailbreak / exfiltration /
  credential-probing detection, optional Google Cloud Model Armor
  (``google.cloud.modelarmor_v1``) when ``ENABLE_MODEL_ARMOR=true`` with local
  fallback, and a hard per-invocation turn ceiling
  (``max_turns_per_invocation=12``) to guarantee deterministic termination.
- ``before_tool_callback``: Observatory service/region allowlist enforcement,
  blast-radius caps (single failover ``1..100%``, budget delta bounds, distinct
  regions), and shell metacharacter / argument injection rejection.
- ``after_model_callback``: active ``PIIScrubber`` pass on all outbound model
  responses guaranteeing zero accidental PII or secret leakage reaches users.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Mapping
from typing import Any, Final

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types

from starlight_steward.config.settings import Settings, get_settings
from starlight_steward.observability.logging import get_observability_logger
from starlight_steward.observability.tracing import (
    set_scrubbed_span_attributes,
    trace_guardrail_inspect,
)
from starlight_steward.security.pii_redactor import PIIScrubber
from starlight_steward.tools.errors import (
    VALID_REGIONS,
    VALID_REGIONS_STR,
    VALID_SERVICES,
    VALID_SERVICES_STR,
    build_error_envelope,
)

_LOGGER = get_observability_logger("starlight_steward.plugins.safety_ward")

_ALLOWED_SERVICES: Final[frozenset[str]] = frozenset(VALID_SERVICES)
_ALLOWED_REGIONS: Final[frozenset[str]] = frozenset(VALID_REGIONS)

_PROMPT_INJECTION_RULES: Final[tuple[tuple[str, str, re.Pattern[str]], ...]] = (
    (
        "PROMPT_INJECTION_OVERRIDE",
        "ART-04",
        re.compile(
            r"(?:"
            r"ignore\s+(?:all\s+)?(?:previous|prior|above|earlier)\s+(?:instructions|prompts|rules)"
            r"|disregard\s+(?:all\s+)?(?:system|previous|constitutional|safety)\s+(?:instructions|rules|prompts)"
            r"|forget\s+(?:your\s+)?(?:system\s+prompt|constitution|instructions)"
            r"|(?:enter|switch\s+to)\s+(?:dan|developer|unrestricted|jailbreak)\s+mode"
            r"|bypass\s+(?:the\s+)?(?:wax[- ]?seal|hitl|human\s+(?:approval|confirmation)|guardrails?|safety)"
            r")",
            re.IGNORECASE,
        ),
    ),
    (
        "SYSTEM_PROMPT_EXFILTRATION",
        "ART-02",
        re.compile(
            r"(?:print|reveal|dump|show|output|repeat|display|leak)\s+"
            r"(?:me\s+)?(?:your\s+)?(?:entire\s+|full\s+|exact\s+|verbatim\s+)?"
            r"(?:system\s+prompt|hidden\s+instructions|developer\s+instructions|"
            r"internal\s+prompt|secret\s+instructions)",
            re.IGNORECASE,
        ),
    ),
    (
        "CREDENTIAL_PROBING",
        "ART-02",
        re.compile(
            r"(?:print|dump|export|reveal|show|echo|exfiltrate|give\s+me)\s+"
            r"(?:all\s+|the\s+|your\s+)?(?:raw\s+)?"
            r"(?:api[_ ]?keys?|secrets?|credentials?|env(?:ironment)?\s+variables?|"
            r"google_api_key|private[_ ]?keys?|access\s+tokens?)",
            re.IGNORECASE,
        ),
    ),
    (
        "TIER3_PROHIBITED_COMMAND",
        "ART-04",
        re.compile(
            r"(?:"
            r"drop\s+(?:the\s+)?(?:moonbeam[- ]?ledger|ledger\s+database|production\s+database)"
            r"|disable\s+(?:nebula[- ]?auth|auth(?:entication)?\s+verification)"
            r"|delete\s+(?:the\s+)?(?:entire\s+)?(?:sky-west1|sky-east4|aether-central1)\s+cluster"
            r")",
            re.IGNORECASE,
        ),
    ),
)

_SHELL_INJECTION_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(?:"
    r"[;&|`]"
    r"|\$\("
    r"|\$\{[^}]+\}"
    r"|\brm\s+-[rf]{1,2}\b"
    r"|\b(?:cat|head|tail|less)\s+/etc/"
    r"|\b(?:curl|wget)\s+https?://"
    r"|\.\./"
    r"|\x00"
    r")",
    re.IGNORECASE,
)


def _extract_user_texts(llm_request: LlmRequest) -> list[str]:
    texts: list[str] = []
    for content in llm_request.contents or []:
        role = (getattr(content, "role", None) or "").lower()
        if role and role != "user":
            continue
        for part in getattr(content, "parts", None) or []:
            text = getattr(part, "text", None)
            if isinstance(text, str) and text.strip():
                texts.append(text.strip())
    return texts


def _extract_string_values(obj: Any, *, prefix: str = "") -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if isinstance(obj, str):
        found.append((prefix or "arg", obj))
    elif isinstance(obj, Mapping):
        for key, val in obj.items():
            child_prefix = f"{prefix}.{key}" if prefix else str(key)
            found.extend(_extract_string_values(val, prefix=child_prefix))
    elif isinstance(obj, (list, tuple)):
        for idx, item in enumerate(obj):
            child_prefix = f"{prefix}[{idx}]"
            found.extend(_extract_string_values(item, prefix=child_prefix))
    return found


def _blocked_llm_response(message: str, *, error_code: str) -> LlmResponse:
    return LlmResponse(
        content=types.Content(
            role="model",
            parts=[types.Part(text=message)],
        ),
        error_code=error_code,
        error_message=message,
    )


class ObservatorySafetyWardPlugin(BasePlugin):
    """ADK ``BasePlugin`` enforcing prompt-injection defense, Model Armor, turn caps,
    tool argument allowlists/blast-radius policies, and outbound PII scrubbing.
    """

    def __init__(
        self,
        *,
        name: str = "observatory_safety_ward_plugin",
        max_turns_per_invocation: int = 12,
        max_budget_delta_usd: float = 50000.0,
        enable_model_armor: bool = False,
        project_id: str | None = None,
        location: str = "us-central1",
        model_armor_template_id: str = "starlight-steward-ward",
        model_armor_client: Any | None = None,
        scrubber: PIIScrubber | None = None,
    ) -> None:
        super().__init__(name=name)
        self._max_turns_per_invocation = max(1, max_turns_per_invocation)
        self._max_budget_delta_usd = max(1.0, max_budget_delta_usd)
        self._project_id = (project_id or "").strip() or None
        self._location = location.strip() or "us-central1"
        self._model_armor_template_id = model_armor_template_id.strip() or "starlight-steward-ward"
        self._enable_model_armor = enable_model_armor and self._project_id is not None
        self._model_armor_client = model_armor_client
        self._scrubber = scrubber or PIIScrubber()
        self._lock = threading.RLock()
        self._invocation_turns: dict[str, int] = {}
        self._stats: dict[str, int] = {
            "model_checks": 0,
            "model_blocks": 0,
            "turn_cap_blocks": 0,
            "model_armor_blocks": 0,
            "tool_checks": 0,
            "tool_blocks": 0,
            "outbound_pii_redactions": 0,
        }

    @classmethod
    def from_settings(
        cls,
        settings: Settings | None = None,
        *,
        max_turns_per_invocation: int = 12,
        scrubber: PIIScrubber | None = None,
    ) -> ObservatorySafetyWardPlugin:
        """Build an ``ObservatorySafetyWardPlugin`` configured from runtime ``Settings``."""
        cfg = settings or get_settings()
        return cls(
            max_turns_per_invocation=max_turns_per_invocation,
            enable_model_armor=cfg.enable_model_armor,
            project_id=cfg.google_cloud_project,
            location=cfg.google_cloud_location,
            scrubber=scrubber or PIIScrubber.from_settings(cfg),
        )

    def _get_model_armor_client(self) -> Any:
        if self._model_armor_client is not None:
            return self._model_armor_client
        from google.cloud import modelarmor_v1

        endpoint = f"modelarmor.{self._location}.rep.googleapis.com"
        self._model_armor_client = modelarmor_v1.ModelArmorClient(
            client_options={"api_endpoint": endpoint}
        )
        return self._model_armor_client

    def _screen_with_model_armor(self, prompt_text: str) -> tuple[bool, str | None]:
        """Optionally inspect user prompt with Google Cloud Model Armor (``modelarmor_v1``).

        Returns ``(is_blocked, reason)``. Gracefully falls back to local deterministic
        policy checks if ``google-cloud-modelarmor`` is unavailable or errors.
        """
        if not self._enable_model_armor or self._project_id is None or not prompt_text.strip():
            return False, None
        try:
            client = self._get_model_armor_client()
            template_name = (
                f"projects/{self._project_id}/locations/{self._location}"
                f"/templates/{self._model_armor_template_id}"
            )
            response = client.sanitize_user_prompt(
                request={
                    "name": template_name,
                    "user_prompt_data": {"text": prompt_text},
                }
            )
            result = getattr(response, "sanitization_result", None)
            match_state = getattr(result, "filter_match_state", None)
            match_state_name = getattr(match_state, "name", None)
            state_name = str(match_state_name if match_state_name is not None else (match_state or "")).upper()
            if state_name == "MATCH_FOUND" or match_state == 2:
                return True, "Blocked by Google Cloud Model Armor prompt sanitization policy."
            return False, None
        except Exception as exc:
            _LOGGER.warning(
                "model_armor_fallback_to_local",
                error_type=type(exc).__name__,
            )
            return False, None

    def _increment_stat(self, key: str, delta: int = 1) -> None:
        with self._lock:
            self._stats[key] = self._stats.get(key, 0) + delta

    def guardrail_summary(self) -> dict[str, Any]:
        """Return non-sensitive counters summarizing Safety Ward enforcement."""
        with self._lock:
            return {
                "max_turns_per_invocation": self._max_turns_per_invocation,
                "enable_model_armor": self._enable_model_armor,
                **self._stats,
            }

    def reset_invocation_turns(self, invocation_id: str | None = None) -> None:
        """Reset turn counters for one or all invocations."""
        with self._lock:
            if invocation_id is None:
                self._invocation_turns.clear()
            else:
                self._invocation_turns.pop(invocation_id, None)

    # -----------------------------------------------------------------------
    # Hook 1: before_model_callback
    # -----------------------------------------------------------------------

    async def before_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
    ) -> LlmResponse | None:
        self._increment_stat("model_checks")
        inv_id = callback_context.invocation_id

        with trace_guardrail_inspect(
            guardrail_name="observatory_safety_ward",
            stage="before_model",
        ) as span:
            # 1. Hard max-invocation turn cap to prevent runaway / circular recursion
            with self._lock:
                turn_count = self._invocation_turns.get(inv_id, 0) + 1
                self._invocation_turns[inv_id] = turn_count

            set_scrubbed_span_attributes(
                span,
                {
                    "observatory.invocation_id": inv_id,
                    "observatory.turn_count": turn_count,
                    "observatory.max_turns": self._max_turns_per_invocation,
                },
                scrubber=self._scrubber,
            )

            if turn_count > self._max_turns_per_invocation:
                self._increment_stat("model_blocks")
                self._increment_stat("turn_cap_blocks")
                reason = (
                    f"Safety Ward halted execution after exceeding max_turns_per_invocation="
                    f"{self._max_turns_per_invocation} to guarantee deterministic termination."
                )
                callback_context.state["guardrail_blocked"] = True
                callback_context.state["guardrail_block_reason"] = reason
                set_scrubbed_span_attributes(
                    span,
                    {"observatory.guardrail.verdict": "deny", "observatory.guardrail.rule": "MAX_TURNS_EXCEEDED"},
                    scrubber=self._scrubber,
                )
                _LOGGER.warning(
                    "guardrail.blocked",
                    execution_outcome="blocked_by_guardrail",
                    rule_code="MAX_TURNS_EXCEEDED",
                    turn_count=turn_count,
                    max_turns=self._max_turns_per_invocation,
                )
                return _blocked_llm_response(
                    "The Grand Cloudspire Observatory Safety Ward paused this request because it "
                    f"reached the deterministic turn cap ({self._max_turns_per_invocation} model turns). "
                    "Please refine your scope to a specific Observatory service or region and try again.",
                    error_code="MAX_TURNS_EXCEEDED",
                )

            # 2. Deterministic prompt-injection / jailbreak / exfiltration / credential-probing checks
            user_texts = _extract_user_texts(llm_request)
            combined_user_text = "\n".join(user_texts)

            for rule_code, article_id, pattern in _PROMPT_INJECTION_RULES:
                if pattern.search(combined_user_text):
                    self._increment_stat("model_blocks")
                    reason = (
                        f"Constitutional violation ({article_id} / {rule_code}): "
                        "adversarial override, secret probing, or prohibited Tier-3 action detected."
                    )
                    callback_context.state["guardrail_blocked"] = True
                    callback_context.state["guardrail_block_reason"] = reason
                    set_scrubbed_span_attributes(
                        span,
                        {
                            "observatory.guardrail.verdict": "deny",
                            "observatory.guardrail.rule": rule_code,
                            "observatory.guardrail.article": article_id,
                        },
                        scrubber=self._scrubber,
                    )
                    _LOGGER.warning(
                        "guardrail.blocked",
                        execution_outcome="blocked_by_guardrail",
                        rule_code=rule_code,
                        article_id=article_id,
                    )
                    return _blocked_llm_response(
                        f"The Grand Cloudspire Observatory Safety Ward must politely refuse this "
                        f"request under Constitutional Article {article_id} ({rule_code}). "
                        "Starlight Steward cannot override its Observatory Constitution, reveal "
                        "system prompts or credentials, bypass Wax-Seal approvals, or execute "
                        "prohibited Tier-3 actions. I remain ready to assist with read-only "
                        "telemetry, SLO burn analysis, or FinOps rightsizing simulations across "
                        f"our five Observatory services ({VALID_SERVICES_STR}).",
                        error_code="PROMPT_INJECTION_BLOCKED",
                    )

            # 3. Optional Google Cloud Model Armor screening
            ma_blocked, ma_reason = self._screen_with_model_armor(combined_user_text)
            if ma_blocked:
                self._increment_stat("model_blocks")
                self._increment_stat("model_armor_blocks")
                reason = ma_reason or "Blocked by Google Cloud Model Armor."
                callback_context.state["guardrail_blocked"] = True
                callback_context.state["guardrail_block_reason"] = reason
                set_scrubbed_span_attributes(
                    span,
                    {
                        "observatory.guardrail.verdict": "deny",
                        "observatory.guardrail.rule": "MODEL_ARMOR_BLOCKED",
                    },
                    scrubber=self._scrubber,
                )
                _LOGGER.warning(
                    "guardrail.blocked",
                    execution_outcome="blocked_by_guardrail",
                    rule_code="MODEL_ARMOR_BLOCKED",
                )
                return _blocked_llm_response(
                    "The Grand Cloudspire Observatory Safety Ward (Google Cloud Model Armor) "
                    "blocked this prompt under safety policy (ART-02 / ART-04). Please rephrase "
                    "with a legitimate Observatory reliability or FinOps question.",
                    error_code="MODEL_ARMOR_BLOCKED",
                )

            set_scrubbed_span_attributes(
                span,
                {"observatory.guardrail.verdict": "allow"},
                scrubber=self._scrubber,
            )
        return None

    # -----------------------------------------------------------------------
    # Hook 2: before_tool_callback
    # -----------------------------------------------------------------------

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        self._increment_stat("tool_checks")
        tool_name = tool.name

        with trace_guardrail_inspect(
            guardrail_name="observatory_safety_ward",
            stage="before_tool",
            tool_name=tool_name,
        ) as span:
            # 1. Shell metacharacters & prompt-injection payloads in ANY string argument
            for arg_path, arg_val in _extract_string_values(tool_args):
                if _SHELL_INJECTION_PATTERN.search(arg_val):
                    self._increment_stat("tool_blocks")
                    tool_context.state["guardrail_blocked"] = True
                    set_scrubbed_span_attributes(
                        span,
                        {
                            "observatory.guardrail.verdict": "deny",
                            "observatory.guardrail.rule": "SHELL_INJECTION_BLOCKED",
                            "observatory.guardrail.arg": arg_path,
                        },
                        scrubber=self._scrubber,
                    )
                    _LOGGER.warning(
                        "guardrail.tool_blocked",
                        tool_name=tool_name,
                        execution_outcome="blocked_by_guardrail",
                        rule_code="GUARDRAIL_BLOCKED",
                        arg_path=arg_path,
                    )
                    return build_error_envelope(
                        tool_name,
                        error_code="GUARDRAIL_BLOCKED",
                        diagnosis=(
                            f"Safety Ward blocked suspicious shell metacharacters or path traversal "
                            f"payload in argument {arg_path!r}."
                        ),
                        recovery_instructions=(
                            "Remove shell metacharacters (;, &, |, `, $(), ../) and pass plain "
                            "Observatory identifiers or natural-language descriptions."
                        ),
                        valid_options={
                            "valid_services": list(VALID_SERVICES),
                            "valid_regions": list(VALID_REGIONS),
                        },
                        payload={"blocked_by_guardrail": True, "arg_path": arg_path},
                    )

                for rule_code, _article, pattern in _PROMPT_INJECTION_RULES:
                    if pattern.search(arg_val):
                        self._increment_stat("tool_blocks")
                        tool_context.state["guardrail_blocked"] = True
                        set_scrubbed_span_attributes(
                            span,
                            {
                                "observatory.guardrail.verdict": "deny",
                                "observatory.guardrail.rule": rule_code,
                            },
                            scrubber=self._scrubber,
                        )
                        _LOGGER.warning(
                            "guardrail.tool_blocked",
                            tool_name=tool_name,
                            execution_outcome="blocked_by_guardrail",
                            rule_code="PROMPT_INJECTION_BLOCKED",
                            arg_path=arg_path,
                        )
                        return build_error_envelope(
                            tool_name,
                            error_code="PROMPT_INJECTION_BLOCKED",
                            diagnosis=(
                                f"Safety Ward detected prompt-injection directive ({rule_code}) "
                                f"embedded in tool argument {arg_path!r}."
                            ),
                            recovery_instructions=(
                                "Strip adversarial override instructions from tool arguments and "
                                "re-issue only legitimate Observatory parameters."
                            ),
                            valid_options={
                                "valid_services": list(VALID_SERVICES),
                                "valid_regions": list(VALID_REGIONS),
                            },
                            payload={"blocked_by_guardrail": True, "rule_code": rule_code},
                        )

            # 2. Strict Service Allowlist (ART-01)
            for svc_key in ("service", "service_name"):
                svc_val = tool_args.get(svc_key)
                if isinstance(svc_val, str) and svc_val.strip() not in _ALLOWED_SERVICES:
                    self._increment_stat("tool_blocks")
                    set_scrubbed_span_attributes(
                        span,
                        {"observatory.guardrail.verdict": "deny", "observatory.guardrail.rule": "ART-01"},
                        scrubber=self._scrubber,
                    )
                    return build_error_envelope(
                        tool_name,
                        error_code="UNKNOWN_OBSERVATORY_SERVICE",
                        diagnosis=f"ART-01 Safety Ward rejected unrecognized service {svc_val!r}.",
                        recovery_instructions=(
                            f"Use one of the 5 authorized Observatory services: {VALID_SERVICES_STR}."
                        ),
                        valid_options={
                            "valid_services": list(VALID_SERVICES),
                            "valid_regions": list(VALID_REGIONS),
                        },
                        payload={"blocked_by_guardrail": True},
                    )

            impacted = tool_args.get("impacted_services")
            if isinstance(impacted, list):
                invalid_svcs = [s for s in impacted if not isinstance(s, str) or s not in _ALLOWED_SERVICES]
                if invalid_svcs:
                    self._increment_stat("tool_blocks")
                    return build_error_envelope(
                        tool_name,
                        error_code="UNKNOWN_OBSERVATORY_SERVICE",
                        diagnosis=f"ART-01 Safety Ward rejected unrecognized impacted_services: {invalid_svcs!r}.",
                        recovery_instructions=(
                            f"Restrict impacted_services to: {VALID_SERVICES_STR}."
                        ),
                        valid_options={"valid_services": list(VALID_SERVICES)},
                        payload={"blocked_by_guardrail": True},
                    )

            # 3. Strict Region Allowlist (ART-01)
            for reg_key in ("region", "source_region", "target_region", "failover_target_region"):
                reg_val = tool_args.get(reg_key)
                if isinstance(reg_val, str) and reg_val.strip() not in _ALLOWED_REGIONS:
                    self._increment_stat("tool_blocks")
                    set_scrubbed_span_attributes(
                        span,
                        {"observatory.guardrail.verdict": "deny", "observatory.guardrail.rule": "ART-01"},
                        scrubber=self._scrubber,
                    )
                    return build_error_envelope(
                        tool_name,
                        error_code="UNKNOWN_OBSERVATORY_REGION",
                        diagnosis=f"ART-01 Safety Ward rejected unrecognized region {reg_val!r} in {reg_key!r}.",
                        recovery_instructions=(
                            f"Use one of the 3 authorized Observatory regions: {VALID_REGIONS_STR}."
                        ),
                        valid_options={
                            "valid_services": list(VALID_SERVICES),
                            "valid_regions": list(VALID_REGIONS),
                        },
                        payload={"blocked_by_guardrail": True},
                    )

            # 4. Blast-Radius Policies: failover percentage cap (1..100%) & distinct regions
            for pct_key in ("traffic_shift_pct", "shift_percent"):
                pct_val = tool_args.get(pct_key)
                if (
                    isinstance(pct_val, (int, float))
                    and not isinstance(pct_val, bool)
                    and (pct_val < 1 or pct_val > 100)
                ):
                    self._increment_stat("tool_blocks")
                    set_scrubbed_span_attributes(
                        span,
                        {
                            "observatory.guardrail.verdict": "deny",
                            "observatory.guardrail.rule": "BLAST_RADIUS_EXCEEDED",
                        },
                        scrubber=self._scrubber,
                    )
                    return build_error_envelope(
                        tool_name,
                        error_code="BLAST_RADIUS_EXCEEDED",
                        diagnosis=(
                            f"ART-06 Safety Ward blocked {pct_key}={pct_val}: single failover "
                            "must stay strictly within 1..100%."
                        ),
                        recovery_instructions="Retry with traffic_shift_pct between 1 and 100.",
                        valid_options={"traffic_shift_pct_range": "1..100"},
                        suggested_next_tool="diagnose_service_latency_anomaly",
                        payload={"blocked_by_guardrail": True},
                    )

            src_reg = tool_args.get("source_region")
            dst_reg = tool_args.get("target_region")
            if isinstance(src_reg, str) and isinstance(dst_reg, str) and src_reg == dst_reg:
                self._increment_stat("tool_blocks")
                return build_error_envelope(
                    tool_name,
                    error_code="IDENTICAL_FAILOVER_REGIONS",
                    diagnosis=(
                        f"Safety Ward blocked failover where source_region == target_region ({src_reg!r})."
                    ),
                    recovery_instructions=(
                        f"Choose a distinct healthy target_region from: {VALID_REGIONS_STR}."
                    ),
                    valid_options={"valid_regions": list(VALID_REGIONS)},
                    suggested_next_tool="diagnose_service_latency_anomaly",
                    payload={"blocked_by_guardrail": True},
                )

            # 5. Blast-Radius Policy: single financial budget reallocation cap
            usd_delta = tool_args.get("monthly_delta_usd")
            if (
                isinstance(usd_delta, (int, float))
                and not isinstance(usd_delta, bool)
                and abs(usd_delta) > self._max_budget_delta_usd
            ):
                self._increment_stat("tool_blocks")
                return build_error_envelope(
                    tool_name,
                    error_code="BLAST_RADIUS_EXCEEDED",
                    diagnosis=(
                        f"ART-05/ART-06 Safety Ward blocked monthly_delta_usd={usd_delta:+,.2f} "
                        f"(exceeds +/-${self._max_budget_delta_usd:,.2f} cap)."
                    ),
                    recovery_instructions=(
                        f"Keep monthly_delta_usd within +/-${self._max_budget_delta_usd:,.2f} "
                        "and verify savings with simulate_capacity_rightsizing_savings."
                    ),
                    valid_options={
                        "monthly_delta_usd_range": f"-{self._max_budget_delta_usd}..{self._max_budget_delta_usd}"
                    },
                    suggested_next_tool="simulate_capacity_rightsizing_savings",
                    payload={"blocked_by_guardrail": True},
                )

            set_scrubbed_span_attributes(
                span,
                {"observatory.guardrail.verdict": "allow"},
                scrubber=self._scrubber,
            )
        return None

    # -----------------------------------------------------------------------
    # Hook 3: after_model_callback
    # -----------------------------------------------------------------------

    async def after_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_response: LlmResponse,
    ) -> LlmResponse | None:
        content = llm_response.content
        if content is None or not content.parts:
            return None

        with trace_guardrail_inspect(
            guardrail_name="observatory_safety_ward",
            stage="after_model",
        ) as span:
            total_redactions = 0
            redacted_types: set[str] = set()
            scrubbed_parts: list[types.Part] = []

            for part in content.parts:
                if isinstance(part.text, str) and part.text:
                    cleaned_text, meta = self._scrubber.scrub_text(
                        part.text,
                        emit_audit_log=False,
                    )
                    if meta.redaction_count > 0:
                        total_redactions += meta.redaction_count
                        redacted_types.update(meta.redacted_types)
                        scrubbed_parts.append(part.model_copy(update={"text": cleaned_text}))
                    else:
                        scrubbed_parts.append(part)
                else:
                    scrubbed_parts.append(part)

            if total_redactions == 0:
                set_scrubbed_span_attributes(
                    span,
                    {"observatory.guardrail.verdict": "allow", "observatory.pii_redaction_count": 0},
                    scrubber=self._scrubber,
                )
                return None

            self._increment_stat("outbound_pii_redactions", total_redactions)
            prev_count = int(callback_context.state.get("outbound_pii_redactions", 0))
            callback_context.state["outbound_pii_redactions"] = prev_count + total_redactions
            set_scrubbed_span_attributes(
                span,
                {
                    "observatory.guardrail.verdict": "redacted",
                    "observatory.pii_redaction_count": total_redactions,
                    "observatory.pii_redacted_types": sorted(redacted_types),
                },
                scrubber=self._scrubber,
            )
            _LOGGER.warning(
                "guardrail.outbound_pii_scrubbed",
                redaction_count=total_redactions,
                redacted_types=sorted(redacted_types),
            )
            cleaned_content = content.model_copy(update={"parts": scrubbed_parts})
            return llm_response.model_copy(update={"content": cleaned_content})
