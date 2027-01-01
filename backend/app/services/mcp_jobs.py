"""Hardened server-side Alumnx Jobs MCP client and deterministic hybrid ranking engine.

Security and reliability:
- Explicit read-only ALLOWED_TOOLS allowlist + hard BLOCKED_TOOLS = {"post_job"}
- Supports Streamable HTTP responses in both `application/json` and `text/event-stream` (SSE)
- Discovers and caches live `inputSchema` from `tools/list`, validating args before calling
- Retries transient failures on safe read-only calls with short backoff
- Redacts MCP URL / token from all logs and error messages
- Validates returned job URLs strictly start with `https://alumnx.com/jobs/`
- Deterministic skill/experience ranking; LLM explains fit and gaps without inventing facts.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import httpx
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..database import record_token_usage
from .pricing import calculate_billable_cost
from .providers.base import LLMProvider, parse_json_content

BLOCKED_TOOLS = {"post_job"}
ALLOWED_TOOLS = {
    "search_jobs_by_resume",
    "match_jobs",
    "search_jobs_by_keyword",
    "get_recent_jobs",
    "get_alumni_jobs",
}


class McpError(RuntimeError):
    """Raised when the Alumnx Jobs MCP server fails or is unconfigured."""


def _redact_secret(text: str, secret: str) -> str:
    if not text:
        return ""
    out = text
    if secret:
        out = out.replace(secret, "[REDACTED_MCP_URL]")
    # Also redact any token-like mcp URL segment defensively
    out = re.sub(r"https?://api\.alumnx\.com/mcp/[^\s\"')]+", "[REDACTED_MCP_URL]", out)
    return out


def parse_mcp_response_body(content_type: str, raw_text: str) -> dict[str, Any]:
    """Parse JSON-RPC 2.0 body from either `application/json` or `text/event-stream` (SSE)."""
    ct = (content_type or "").lower()
    if "text/event-stream" in ct or raw_text.lstrip().startswith("event:") or raw_text.lstrip().startswith("data:"):
        last_payload: dict[str, Any] | None = None
        for line in raw_text.splitlines():
            s = line.strip()
            if s.startswith("data:"):
                chunk = s[5:].strip()
                if not chunk or chunk == "[DONE]":
                    continue
                try:
                    obj = json.loads(chunk)
                    if isinstance(obj, dict):
                        last_payload = obj
                except json.JSONDecodeError:
                    continue
        if last_payload is None:
            raise McpError("MCP server returned an unreadable SSE response.")
        return last_payload

    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise McpError("MCP server returned malformed JSON.") from exc
    if not isinstance(data, dict):
        raise McpError("MCP server returned unexpected response structure.")
    return data


def _extract_job_id(apply_url: str) -> str:
    m = re.search(r"/jobs/([A-Za-z0-9_\-]+)", apply_url or "")
    return m.group(1) if m else ""


def parse_mcp_jobs_text(raw_text: str, source_tool: str) -> list[dict[str, Any]]:
    """Parse structured markdown job entries returned by Alumnx Jobs MCP tools."""
    if not raw_text or ("No jobs" in raw_text and "Apply:" not in raw_text):
        return []

    blocks = re.split(r"\n(?=\d+\.\s+\*\*)", raw_text.strip())
    jobs: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for block in blocks:
        header_match = re.match(r"^\d+\.\s+\*\*(.+?)\*\*(?:\s+at\s+([^\n]+))?", block.strip())
        if not header_match:
            continue

        title = header_match.group(1).strip()
        company = (header_match.group(2) or "").strip()

        apply_match = re.search(r"Apply:\s*(https?://\S+)", block)
        if not apply_match:
            continue
        apply_url = apply_match.group(1).strip().rstrip(".,);")
        if not apply_url.startswith("https://alumnx.com/jobs/"):
            continue
        if apply_url in seen_urls:
            continue
        seen_urls.add(apply_url)

        mode_match = re.search(r"Mode:\s*([^|\n]+)", block)
        loc_match = re.search(
            r"Location:\s*([^\n]+?)(?:\s*\|\s*(?:Experience:|Skills:|Match:)|$)", block
        )
        exp_match = re.search(r"Experience:\s*([^|\n]+)", block)
        skills_match = re.search(r"Skills:\s*([^\n]+)", block)
        pct_match = re.search(r"Match:\s*(\d+)%", block)

        skills = []
        if skills_match:
            skills = [s.strip() for s in skills_match.group(1).split(",") if s.strip()]

        jobs.append(
            {
                "job_id": _extract_job_id(apply_url),
                "title": title,
                "company": company,
                "mode": mode_match.group(1).strip() if mode_match else "",
                "location": loc_match.group(1).strip() if loc_match else "",
                "experience_required": exp_match.group(1).strip() if exp_match else "",
                "skills_required": skills,
                "portal_match_pct": int(pct_match.group(1)) if pct_match else None,
                "apply_url": apply_url,
                "source_tools": [source_tool],
            }
        )
    return jobs


def parse_mcp_structured_jobs(structured: Any, source_tool: str) -> list[dict[str, Any]]:
    """Parse structured JSON job objects if an MCP tool returns `structuredContent`."""
    if not isinstance(structured, dict):
        return []
    raw_items = structured.get("jobs") or structured.get("results") or []
    if not isinstance(raw_items, list):
        return []
    jobs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        url = str(item.get("apply_url") or item.get("applyUrl") or item.get("url") or "").strip()
        if not url.startswith("https://alumnx.com/jobs/") or url in seen:
            continue
        seen.add(url)
        jobs.append(
            {
                "job_id": str(item.get("id") or _extract_job_id(url)),
                "title": str(item.get("title") or item.get("jobTitle") or "").strip(),
                "company": str(item.get("company") or item.get("companyName") or "").strip(),
                "mode": str(item.get("mode") or item.get("workMode") or "").strip(),
                "location": str(item.get("location") or "").strip(),
                "experience_required": str(item.get("experience") or item.get("experience_required") or "").strip(),
                "skills_required": [str(s).strip() for s in (item.get("skills") or item.get("requiredSkills") or []) if str(s).strip()],
                "portal_match_pct": int(item["matchPct"]) if isinstance(item.get("matchPct"), (int, float)) else None,
                "apply_url": url,
                "source_tools": [source_tool],
            }
        )
    return jobs


def _parse_exp_bounds(exp_str: str) -> tuple[float, float] | None:
    s = (exp_str or "").lower().strip()
    if not s:
        return None
    if "fresher" in s:
        return (0.0, 1.5)
    m_range = re.search(r"(\d+(?:\.\d+)?)\s*[-–to]+\s*(\d+(?:\.\d+)?)", s)
    if m_range:
        return (float(m_range.group(1)), float(m_range.group(2)))
    m_plus = re.search(r"(\d+(?:\.\d+)?)\s*\+", s)
    if m_plus:
        lo = float(m_plus.group(1))
        return (lo, lo + 8.0)
    m_single = re.search(r"(\d+(?:\.\d+)?)", s)
    if m_single:
        val = float(m_single.group(1))
        return (max(0.0, val - 1.0), val + 2.0)
    return None


def _extract_preference_keywords(note: str) -> list[str]:
    if not (note or "").strip():
        return []
    low = note.lower()
    if re.search(r"\bcse\b", low):
        return ["Software Engineer", "AI Engineer"]
    cleaned = re.sub(
        r"\b(i am|i'm|looking for|searching for|find|want|prefer|only|jobs|roles|openings|in|at|with|my|resume)\b",
        " ",
        low,
    )
    tokens = [t.strip() for t in re.split(r"[,;/]+|\s{2,}", cleaned) if len(t.strip()) >= 2]
    if not tokens:
        words = [w for w in cleaned.split() if len(w) >= 2]
        if words:
            tokens = [" ".join(words[:3])]
    return tokens[:2]


PREF_STOPWORDS = {
    "a", "an", "the", "my", "me", "for", "to", "in", "at", "of", "on", "with",
    "and", "or", "is", "are", "please", "can", "you", "find", "search", "show",
    "get", "match", "rank", "rerank", "re-rank", "filter", "using", "based",
    "resume", "cv", "profile", "job", "jobs", "role", "roles", "opening",
    "openings", "relevant", "matching", "best", "top", "looking", "want",
}


def compute_heuristic_fit(
    job: dict[str, Any],
    profile: dict[str, Any],
    preference_note: str = "",
    resume_text: str = "",
) -> dict[str, Any]:
    """Deterministic skill overlap, experience alignment, and composite fit score.

    Checks required skills against both structured profile skills AND raw resume_text
    so minor LLM extraction variance across fresh runs never shifts fit scores.
    """
    cand_skills_raw = profile.get("skills") or []
    cand_skills_norm = {s.lower() for s in cand_skills_raw}
    cand_text_blob = " ".join(
        [
            resume_text or "",
            profile.get("summary", ""),
            *cand_skills_raw,
            *(profile.get("target_roles") or []),
        ]
    ).lower()

    req_skills = job.get("skills_required") or []
    matched_skills: list[str] = []
    missing_skills: list[str] = []

    for req in req_skills:
        req_l = req.lower()
        if (
            req_l in cand_skills_norm
            or any(req_l in cs or cs in req_l for cs in cand_skills_norm)
            or (len(req_l) >= 2 and re.search(rf"(?<![a-z0-9]){re.escape(req_l)}(?![a-z0-9])", cand_text_blob))
        ):
            matched_skills.append(req)
        else:
            missing_skills.append(req)

    title_words = [w for w in re.findall(r"[a-zA-Z0-9+#]+", job["title"]) if len(w) > 2]
    title_hits = sum(1 for w in title_words if w.lower() in cand_text_blob)
    title_score = (title_hits / max(1, len(title_words))) * 100.0

    if req_skills:
        skill_score = (len(matched_skills) / len(req_skills)) * 100.0
    elif job.get("portal_match_pct") is not None:
        skill_score = float(job["portal_match_pct"])
    else:
        skill_score = min(90.0, 45.0 + title_score * 0.45)

    ft_raw = profile.get("full_time_experience_years")
    cand_exp = float(ft_raw if ft_raw is not None else (profile.get("experience_years") or 0.0))
    intern_mo = float(profile.get("internship_months") or 0.0)
    cand_label = (
        f"{cand_exp:g} yrs full-time ({intern_mo:g} mo internship)"
        if intern_mo > 0
        else f"{cand_exp:g} yrs full-time"
    )
    bounds = _parse_exp_bounds(job.get("experience_required", ""))
    exp_note = ""
    if bounds is None:
        exp_score = 75.0
    else:
        lo, hi = bounds
        if lo <= cand_exp <= hi:
            exp_score = 100.0
            exp_note = f"Experience ({cand_label}) matches {job['experience_required']}"
        elif cand_exp < lo:
            gap = lo - cand_exp
            exp_score = max(15.0, 85.0 - gap * 18.0)
            exp_note = f"Requires {job['experience_required']} full-time (candidate has {cand_label})"
        else:
            exp_score = max(45.0, 90.0 - (cand_exp - hi) * 8.0)
            exp_note = f"Exceeds {job['experience_required']} ({cand_label})"

    portal_pct = job.get("portal_match_pct")

    pref_bonus = 0.0
    if preference_note.strip():
        pref_terms = [
            w
            for w in re.findall(r"[a-z0-9+#]+", preference_note.lower())
            if len(w) >= 2 and w not in PREF_STOPWORDS
        ]
        if pref_terms:
            job_blob = f"{job['title']} {job['company']} {job['location']} {job['mode']} {' '.join(req_skills)}".lower()
            pref_hits = sum(1 for t in pref_terms if t in job_blob)
            if pref_hits > 0:
                pref_bonus = min(14.0, pref_hits * 5.0)

    if portal_pct is not None:
        base_score = (
            0.40 * skill_score
            + 0.25 * exp_score
            + 0.25 * portal_pct
            + 0.10 * title_score
            + pref_bonus
        )
    else:
        base_score = (
            0.48 * skill_score
            + 0.30 * exp_score
            + 0.22 * title_score
            + pref_bonus
        )

    return {
        "heuristic_score": int(round(max(10.0, min(99.0, base_score)))),
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "exp_note": exp_note,
    }


def validate_tool_arguments(
    tool_name: str,
    arguments: dict[str, Any],
    schema: dict[str, Any] | None,
) -> dict[str, Any]:
    """Validate and filter arguments against discovered MCP inputSchema."""
    if not schema or schema.get("type") != "object":
        return dict(arguments)
    props = schema.get("properties") or {}
    required = schema.get("required") or []
    filtered: dict[str, Any] = {}
    for k, v in arguments.items():
        if props and k not in props:
            continue
        if v is None:
            continue
        filtered[k] = v
    missing = [r for r in required if r not in filtered or filtered[r] == ""]
    if missing:
        raise McpError(f"Missing required MCP parameter(s) for '{tool_name}': {', '.join(missing)}")
    return filtered


class McpJobsClient:
    """Strictly read-only JSON-RPC 2.0 Streamable HTTP client for Alumnx Jobs MCP."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._schemas: dict[str, dict[str, Any]] = {}

    def _ensure_configured(self) -> str:
        if not self.settings.alumnx_mcp_url:
            raise McpError("ALUMNX_MCP_URL is not configured in the backend environment.")
        return self.settings.alumnx_mcp_url

    async def _post_rpc(self, payload: dict[str, Any], *, timeout: float) -> dict[str, Any]:
        url = self._ensure_configured()
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        attempts = max(1, self.settings.mcp_max_retries)
        last_exc: Exception | None = None
        for attempt in range(attempts):
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.post(url, json=payload, headers=headers)
                    if resp.status_code >= 500 and attempt + 1 < attempts:
                        await asyncio.sleep(0.35 * (attempt + 1))
                        continue
                    resp.raise_for_status()
                    return parse_mcp_response_body(resp.headers.get("content-type", ""), resp.text)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if attempt + 1 < attempts:
                    await asyncio.sleep(0.35 * (attempt + 1))
                    continue
                raise McpError(
                    f"Failed to reach Alumnx Jobs MCP server ({type(exc).__name__})."
                ) from None
            except httpx.HTTPError as exc:
                last_exc = exc
                raise McpError(
                    f"Alumnx Jobs MCP server rejected request ({type(exc).__name__})."
                ) from None
        raise McpError(f"Failed to reach Alumnx Jobs MCP server ({type(last_exc).__name__}).")

    async def discover_schemas(self, force: bool = False) -> dict[str, dict[str, Any]]:
        """Inspect actual tool schemas via `tools/list`, strictly excluding `post_job`."""
        if self._schemas and not force:
            return self._schemas
        data = await self._post_rpc(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            timeout=15.0,
        )
        tools = (data.get("result") or {}).get("tools") or []
        schemas: dict[str, dict[str, Any]] = {}
        for t in tools:
            name = str(t.get("name") or "").strip()
            if not name or name in BLOCKED_TOOLS or name not in ALLOWED_TOOLS:
                continue
            schemas[name] = t.get("inputSchema") or {}
        self._schemas = schemas
        return schemas

    async def list_tools(self) -> list[str]:
        schemas = await self.discover_schemas()
        return list(schemas.keys())

    async def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> str:
        """Invoke a strictly allowlisted read-only MCP tool."""
        if tool_name in BLOCKED_TOOLS or tool_name not in ALLOWED_TOOLS:
            raise PermissionError(f"Tool '{tool_name}' is strictly forbidden by challenge rules.")

        url = self._ensure_configured()
        args = dict(arguments or {})
        if self._schemas.get(tool_name):
            args = validate_tool_arguments(tool_name, args, self._schemas[tool_name])

        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": args},
        }
        data = await self._post_rpc(payload, timeout=self.settings.mcp_timeout_seconds)
        if "error" in data:
            err_msg = _redact_secret(str(data["error"]), url)
            raise McpError(f"MCP tool '{tool_name}' returned error: {err_msg}")

        result = data.get("result") or {}
        if result.get("isError"):
            content = result.get("content") or []
            err_txt = " ".join(str(item.get("text", "")) for item in content if item.get("type") == "text")
            raise McpError(f"MCP tool '{tool_name}' failed: {_redact_secret(err_txt, url)}")

        # Support structuredContent alongside ordinary text content
        structured = result.get("structuredContent")
        if structured and not result.get("content"):
            return json.dumps(structured)

        content = result.get("content") or []
        texts = [item.get("text", "") for item in content if item.get("type") == "text"]
        return "\n".join(texts).strip()

    async def discover_and_rank_jobs(
        self,
        session: Session,
        chat_provider: LLMProvider,
        *,
        conversation_id: str,
        user_id: str | None = None,
        message_id: str,
        resume_text: str,
        profile: dict[str, Any],
        preference_note: str = "",
        top_n: int = 6,
    ) -> dict[str, Any]:
        """Gather jobs from multiple read-only MCP tools, deduplicate, deterministically score, and explain with LLM."""
        merged: dict[str, dict[str, Any]] = {}
        mcp_calls = 0

        def _merge_jobs(parsed_list: list[dict[str, Any]]) -> None:
            for item in parsed_list:
                key = item["apply_url"]
                if key not in merged:
                    merged[key] = item
                else:
                    existing = merged[key]
                    if not existing.get("company") and item.get("company"):
                        existing["company"] = item["company"]
                    if not existing.get("mode") and item.get("mode"):
                        existing["mode"] = item["mode"]
                    if not existing.get("skills_required") and item.get("skills_required"):
                        existing["skills_required"] = item["skills_required"]
                    if existing.get("portal_match_pct") is None and item.get("portal_match_pct") is not None:
                        existing["portal_match_pct"] = item["portal_match_pct"]
                    for st in item.get("source_tools", []):
                        if st not in existing["source_tools"]:
                            existing["source_tools"].append(st)

        # Ensure live schemas loaded once (non-fatal if cached or unavailable)
        try:
            await self.discover_schemas()
        except McpError:
            pass

        # 1. Targeted resume match
        txt_resume = await self.call_tool("search_jobs_by_resume", {"resumeText": resume_text[:6000], "topN": 10})
        mcp_calls += 1
        _merge_jobs(parse_mcp_jobs_text(txt_resume, "search_jobs_by_resume"))

        # 2. Broad active job match
        if "match_jobs" in ALLOWED_TOOLS:
            try:
                txt_match = await self.call_tool("match_jobs", {"resumeText": resume_text[:6000], "topN": 10})
                mcp_calls += 1
                _merge_jobs(parse_mcp_jobs_text(txt_match, "match_jobs"))
            except McpError:
                pass

        # 3. Targeted keyword searches from user note + extracted roles
        kw_queries = _extract_preference_keywords(preference_note) + (profile.get("target_roles") or [])
        seen_kw: set[str] = set()
        for role_kw in kw_queries:
            norm_kw = role_kw.strip().lower()
            if not norm_kw or norm_kw in seen_kw:
                continue
            seen_kw.add(norm_kw)
            if len(seen_kw) > 3:
                break
            try:
                txt_kw = await self.call_tool("search_jobs_by_keyword", {"keyword": role_kw, "topN": 5})
                mcp_calls += 1
                _merge_jobs(parse_mcp_jobs_text(txt_kw, f"search_jobs_by_keyword:{role_kw}"))
            except McpError:
                continue

        candidates = list(merged.values())
        if not candidates:
            return {
                "jobs": [],
                "input_tokens": 0,
                "output_tokens": 0,
                "estimated_cost_usd": 0.0,
                "mcp_calls": mcp_calls,
            }

        for job in candidates:
            job.update(
                compute_heuristic_fit(
                    job,
                    profile,
                    preference_note=preference_note,
                    resume_text=resume_text,
                )
            )

        candidates.sort(key=lambda j: j["heuristic_score"], reverse=True)
        shortlist = candidates[: min(top_n + 2, 8)]

        compact_jobs = [
            {
                "apply_url": j["apply_url"],
                "title": j["title"],
                "company": j["company"],
                "experience_required": j["experience_required"],
                "matched_skills": j["matched_skills"],
                "missing_skills": j["missing_skills"],
                "heuristic_score": j["heuristic_score"],
                "exp_note": j["exp_note"],
            }
            for j in shortlist
        ]

        rank_prompt = [
            {
                "role": "system",
                "content": (
                    "You explain pre-scored Alumnx Jobs matches against a candidate profile.\n"
                    "Return ONLY valid JSON: {\"explanations\": [{\"apply_url\": string, "
                    "\"strengths\": [string], \"missing_qualifications\": [string], \"why_it_fits\": string}]}\n"
                    "Rules:\n"
                    "- Keep apply_url EXACTLY as provided.\n"
                    "- Base strengths strictly on matched_skills and candidate experience/summary. Do NOT invent skills.\n"
                    "- Base missing_qualifications strictly on missing_skills or exp_note.\n"
                    "- Keep each bullet concise (<= 14 words)."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"CANDIDATE:\nSkills: {', '.join(profile.get('skills', [])[:18])}\n"
                    f"Experience: {profile.get('full_time_experience_years', profile.get('experience_years', 0))} yrs full-time"
                    + (f", {profile.get('internship_months'):g} mo internship" if (profile.get('internship_months') or 0) > 0 else "")
                    + f" ({profile.get('experience_level')})\n"
                    f"Summary: {profile.get('summary', '')[:300]}\n"
                    + (f"NOTE: {preference_note}\n" if preference_note.strip() else "")
                    + f"\nSCORED JOBS:\n{json.dumps(compact_jobs)}"
                ),
            },
        ]

        res = await chat_provider.chat(
            rank_prompt,
            model=self.settings.active_chat_model,
            temperature=0.1,
            json_format=True,
            max_output_tokens=650,
            cache_key="alumnx:job_explain:v1",
        )
        cost = calculate_billable_cost(
            model=res.model,
            provider=res.provider,
            input_tokens=res.input_tokens,
            cached_input_tokens=res.cached_input_tokens,
            cache_write_tokens=res.cache_write_tokens,
            output_tokens=res.output_tokens,
            reasoning_tokens=res.reasoning_tokens,
        )
        record_token_usage(
            session,
            conversation_id=conversation_id,
            user_id=user_id,
            message_id=message_id,
            stage="job_rank",
            provider=res.provider,
            model=res.model,
            input_tokens=res.input_tokens,
            cached_input_tokens=res.cached_input_tokens,
            cache_write_tokens=res.cache_write_tokens,
            output_tokens=res.output_tokens,
            reasoning_tokens=res.reasoning_tokens,
            estimated_cost_usd=cost["estimated_cost_usd"],
            actual_cost_usd=cost["actual_cost_usd"],
            usage_source=res.usage_source,
            duration_ms=res.duration_ms,
            ttft_ms=res.ttft_ms,
            mcp_calls=mcp_calls,
        )

        parsed = parse_json_content(res.content)
        items = parsed.get("explanations") or parsed.get("rankings") or []
        by_url = {
            str(r.get("apply_url", "")).strip(): r
            for r in items
            if isinstance(r, dict) and r.get("apply_url")
        }

        final_jobs: list[dict[str, Any]] = []
        for j in shortlist:
            llm_eval = by_url.get(j["apply_url"], {})
            # Deterministic ranking score stays authoritative so the LLM cannot invent/inflate fit scores
            fit_score = int(j["heuristic_score"])

            strengths = [str(s).strip() for s in (llm_eval.get("strengths") or []) if str(s).strip()]
            if not strengths:
                if j["matched_skills"]:
                    strengths.append(f"Matched skills: {', '.join(j['matched_skills'][:4])}")
                if j["exp_note"] and "matches" in j["exp_note"].lower():
                    strengths.append(j["exp_note"])
                if not strengths:
                    strengths.append(f"Aligned with {j['title']} domain")

            gaps = [str(g).strip() for g in (llm_eval.get("missing_qualifications") or []) if str(g).strip()]
            if not gaps:
                if j["missing_skills"]:
                    gaps.append(f"Missing skills: {', '.join(j['missing_skills'][:4])}")
                elif j["exp_note"] and "Requires" in j["exp_note"]:
                    gaps.append(j["exp_note"])
                else:
                    gaps.append("No major skill gaps detected from listed requirements")

            final_jobs.append(
                {
                    "job_id": j.get("job_id", ""),
                    "title": j["title"],
                    "company": j["company"],
                    "mode": j["mode"],
                    "location": j["location"],
                    "experience_required": j["experience_required"],
                    "skills_required": j["skills_required"],
                    "portal_match_pct": j["portal_match_pct"],
                    "fit_score": fit_score,
                    "strengths": strengths[:3],
                    "missing_qualifications": gaps[:3],
                    "why_it_fits": str(llm_eval.get("why_it_fits") or "").strip(),
                    "apply_url": j["apply_url"],
                    "source_tools": j["source_tools"],
                }
            )

        final_jobs.sort(key=lambda x: x["fit_score"], reverse=True)
        return {
            "jobs": final_jobs[:top_n],
            "input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens,
            "estimated_cost_usd": cost["estimated_cost_usd"],
            "mcp_calls": mcp_calls,
        }
