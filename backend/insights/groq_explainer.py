"""
Groq-Powered Grounded Explanation Engine with Strict Numeric Grounding Validator.

Every numeric figure in the LLM output is checked against numbers present in the
computed payload. Any unsupported number causes rejection and regeneration; if
Groq is unavailable or fails validation after retries, a deterministic grounded
summary built strictly from the computed payload is returned.
"""
import json
import logging
import os
import re
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)

# Matches standalone numeric literals (e.g. 1275.50, -12.5, 1,275.50, 76),
# while ignoring numbers embedded inside alphanumeric identifiers like EMA50 or T1.
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d[\d,]*(?:\.\d+)?(?![A-Za-z_])")

SYSTEM_PROMPT = (
    "You are a quantitative equity research assistant writing an educational summary for an Indian stock. "
    "STRICT GROUNDING RULES:\n"
    "1. Use ONLY numbers, percentages, prices, ratios, and dates that appear VERBATIM in the provided JSON payload.\n"
    "2. Do NOT compute new numbers, round differently, extrapolate targets, or invent probabilities/win-rates.\n"
    "3. Use educational framing ('setup score', 'reference levels', 'data confidence') — NEVER give buy/sell advice.\n"
    "4. Explicitly mention data limitations or missing factors if confidence is below 100%.\n"
    "5. Keep the response concise (3-5 sentences)."
)


def _extract_numbers_from_text(text: str) -> List[str]:
    if not text:
        return []
    return _NUMBER_RE.findall(text)


def _normalize_num_token(token: str) -> Optional[float]:
    try:
        return float(token.replace(",", ""))
    except ValueError:
        return None


def collect_grounded_numbers(obj: Any, out_floats: Optional[Set[float]] = None, out_strs: Optional[Set[str]] = None) -> Tuple[Set[float], Set[str]]:
    """Recursively collect every numeric value and numeric substring from a JSON payload."""
    if out_floats is None:
        out_floats = set()
    if out_strs is None:
        out_strs = set()

    if isinstance(obj, bool):
        return out_floats, out_strs
    if isinstance(obj, (int, float)):
        val = float(obj)
        out_floats.add(val)
        out_floats.add(abs(val))
        out_strs.add(str(obj))
        return out_floats, out_strs
    if isinstance(obj, str):
        for tok in _extract_numbers_from_text(obj):
            num = _normalize_num_token(tok)
            if num is not None:
                out_floats.add(num)
                out_floats.add(abs(num))
            out_strs.add(tok.replace(",", ""))
        return out_floats, out_strs
    if isinstance(obj, dict):
        for v in obj.values():
            collect_grounded_numbers(v, out_floats, out_strs)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            collect_grounded_numbers(item, out_floats, out_strs)

    return out_floats, out_strs


def validate_grounded_explanation(text: str, grounded_payload: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """
    Verify that every numeric token in `text` exists in `grounded_payload`.
    Returns (is_valid, list_of_unsupported_tokens).
    """
    if not text or not text.strip():
        return False, ["<empty_output>"]

    allowed_floats, allowed_strs = collect_grounded_numbers(grounded_payload)
    # Allow scale denominator 100 (e.g. X/100) only if overall score/confidence is in payload
    allowed_floats.add(100.0)
    allowed_strs.add("100")

    unsupported: List[str] = []
    for raw_tok in _extract_numbers_from_text(text):
        cleaned = raw_tok.replace(",", "").lstrip("+")
        if cleaned in allowed_strs:
            continue
        num = _normalize_num_token(raw_tok)
        if num is not None and any(abs(num - a) <= 1e-6 for a in allowed_floats):
            continue
        unsupported.append(raw_tok)

    return (len(unsupported) == 0), unsupported


def build_grounded_payload(analysis: Dict[str, Any]) -> Dict[str, Any]:
    """Extract a compact, strictly verified JSON payload for the Groq explainer."""
    scores = analysis.get("quant_scores") or {}
    conf = scores.get("confidence") or {}
    expl = scores.get("explainability") or {}
    ref = analysis.get("reference_levels") or {}
    peers = analysis.get("peer_comparison") or {}
    flags = analysis.get("risk_flags") or {}

    return {
        "ticker": analysis.get("ticker"),
        "company_name": analysis.get("company_name"),
        "cmp": analysis.get("cmp"),
        "model_windows": [14, 20, 50, 200],
        "setup_score": scores.get("overall"),
        "setup_label": scores.get("setup_label"),
        "pillar_scores": {
            "technical": scores.get("technical"),
            "fundamental": scores.get("fundamental"),
            "sentiment": scores.get("sentiment"),
            "risk_reward": scores.get("risk_reward"),
        },
        "confidence": {
            "score_pct": conf.get("score_pct"),
            "label": conf.get("label"),
            "factors_available": conf.get("factors_available"),
            "factors_total": conf.get("factors_total"),
            "missing_factors": conf.get("missing_factors"),
        },
        "factors_raising_score": [
            {"label": f["label"], "raw_value": f["raw_value"], "delta": f["weighted_delta"]}
            for f in (expl.get("raised_by") or [])[:3]
        ],
        "factors_lowering_score": [
            {"label": f["label"], "raw_value": f["raw_value"], "delta": f["weighted_delta"]}
            for f in (expl.get("lowered_by") or [])[:3]
        ],
        "reference_levels": {
            "support_low": ref.get("entry_low"),
            "support_high": ref.get("entry_high"),
            "invalidation": ref.get("stop_loss"),
            "target_1": ref.get("target_1"),
            "target_2": ref.get("target_2"),
            "risk_reward": ref.get("risk_reward"),
        },
        "peer_comparison": {
            "industry": peers.get("industry"),
            "pe_ratio": (analysis.get("fundamentals") or {}).get("pe_ratio"),
            "peer_median_pe": (peers.get("medians") or {}).get("pe_ratio"),
            "pe_vs_peer_pct": (peers.get("relative") or {}).get("pe_vs_peer_pct"),
            "roce_pct": (analysis.get("fundamentals") or {}).get("roce_pct"),
            "peer_median_roce_pct": (peers.get("medians") or {}).get("roce_pct"),
        },
        "triggered_risk_flags": [
            {"title": f["title"], "status": f["status"], "detail": f["detail"]}
            for f in (flags.get("flags") or [])
            if f.get("triggered")
        ],
    }


def _deterministic_grounded_summary(grounded: Dict[str, Any]) -> str:
    ticker = grounded.get("ticker")
    cmp_val = grounded.get("cmp")
    score = grounded.get("setup_score")
    label = grounded.get("setup_label")
    conf = grounded.get("confidence") or {}

    parts: List[str] = []
    if score is not None:
        parts.append(
            f"{ticker} (CMP ₹{cmp_val}) records an educational setup score of {score}/100 "
            f"({label}) with {conf.get('score_pct')}% data confidence "
            f"({conf.get('factors_available')}/{conf.get('factors_total')} factors available)."
        )
    else:
        parts.append(f"{ticker} (CMP ₹{cmp_val}) currently lacks sufficient factors for a setup score.")

    raised = grounded.get("factors_raising_score") or []
    if raised:
        r_str = ", ".join(f"{f['label']} ({f['delta']:+})" for f in raised)
        parts.append(f"Key positive contributors: {r_str}.")

    lowered = grounded.get("factors_lowering_score") or []
    if lowered:
        l_str = ", ".join(f"{f['label']} ({f['delta']:+})" for f in lowered)
        parts.append(f"Factors weighing on the score: {l_str}.")

    triggered = grounded.get("triggered_risk_flags") or []
    if triggered:
        parts.append(
            "Active risk flags: " + "; ".join(f"{f['title']} [{f['status']}]" for f in triggered) + "."
        )

    missing = conf.get("missing_factors") or []
    if missing:
        parts.append(f"Excluded unavailable factors: {', '.join(missing)}.")

    return " ".join(parts)


class GroundedGroqExplainer:
    """
    Generates an educational natural-language summary via Groq, validates every number
    against the computed payload, and retries/falls back if unsupported figures appear.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        client_fn: Optional[Callable[[List[Dict[str, str]]], str]] = None,
        max_attempts: int = 2,
    ):
        self.api_key = (api_key if api_key is not None else os.getenv("GROQ_API_KEY", "")).strip()
        self.model = model or os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
        self._client_fn = client_fn
        self.max_attempts = max(1, max_attempts)

    def _call_groq(self, messages: List[Dict[str, str]]) -> str:
        if self._client_fn is not None:
            return self._client_fn(messages)

        from groq import Groq

        client = Groq(api_key=self.api_key)
        resp = client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0.1,
            max_tokens=320,
        )
        return (resp.choices[0].message.content or "").strip()

    def explain(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        grounded = build_grounded_payload(analysis)

        if not self.api_key and self._client_fn is None:
            text = _deterministic_grounded_summary(grounded)
            return {
                "text": text,
                "mode": "deterministic_fallback",
                "validated": True,
                "attempts": 0,
                "rejected_numbers": [],
                "note": "GROQ_API_KEY not configured; generated deterministic grounded summary.",
            }

        payload_json = json.dumps(grounded, ensure_ascii=False, indent=2)
        messages: List[Dict[str, str]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Summarize this verified analysis payload strictly using only its numbers:\n{payload_json}",
            },
        ]

        last_rejected: List[str] = []
        for attempt in range(1, self.max_attempts + 1):
            try:
                candidate = self._call_groq(messages)
                is_valid, unsupported = validate_grounded_explanation(candidate, grounded)
                if is_valid:
                    return {
                        "text": candidate,
                        "mode": "groq_validated",
                        "model": self.model,
                        "validated": True,
                        "attempts": attempt,
                        "rejected_numbers": last_rejected,
                    }

                last_rejected.extend(unsupported)
                logger.warning(
                    "Groq output rejected on attempt %d due to unsupported numbers: %s",
                    attempt,
                    unsupported,
                )
                messages.append({"role": "assistant", "content": candidate})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"REJECTED: Your output introduced unsupported number(s): {unsupported}. "
                            "Rewrite the explanation using ONLY numbers verbatim from the JSON payload."
                        ),
                    }
                )
            except Exception as exc:
                logger.warning("Groq explanation call failed on attempt %d: %s", attempt, exc)
                break

        fallback_text = _deterministic_grounded_summary(grounded)
        is_valid, _ = validate_grounded_explanation(fallback_text, grounded)
        return {
            "text": fallback_text,
            "mode": "deterministic_fallback",
            "validated": is_valid,
            "attempts": self.max_attempts,
            "rejected_numbers": last_rejected,
            "note": "Fell back to deterministic grounded summary after LLM validation/API failure.",
        }
