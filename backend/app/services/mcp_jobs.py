"""Server-side Alumnx Jobs MCP client and hybrid candidate-job ranking engine."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

import httpx

from ..config import Settings, estimate_cost_usd, get_settings
from ..db import log_token_usage
from .ollama_client import OllamaClient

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


def parse_mcp_jobs_text(raw_text: str, source_tool: str) -> list[dict[str, Any]]:
    """Parse structured markdown job entries returned by Alumnx Jobs MCP tools."""
    if not raw_text or "No jobs" in raw_text and "Apply:" not in raw_text:
        return []

    # Split entries starting with numbered markdown list items: "1. **Title**..."
    blocks = re.split(r"\n(?=\d+\.\s+\*\*)", raw_text.strip())
    jobs: list[dict[str, Any]] = []

    for block in blocks:
        header_match = re.match(r"^\d+\.\s+\*\*(.+?)\*\*(?:\s+at\s+([^\n]+))?", block.strip())
        if not header_match:
            continue

        title = header_match.group(1).strip()
        company = (header_match.group(2) or "").strip()

        apply_match = re.search(r"Apply:\s*(https?://\S+)", block)
        if not apply_match:
            continue
        apply_url = apply_match.group(1).strip()
        if not apply_url.startswith("https://alumnx.com/jobs/"):
            continue

        mode_match = re.search(r"Mode:\s*([^|\n]+)", block)
        loc_match = re.search(r"Location:\s*([^\n]+?)(?:\s*\|\s*(?:Experience:|Skills:|Match:)|$)", block)
        exp_match = re.search(r"Experience:\s*([^|\n]+)", block)
        skills_match = re.search(r"Skills:\s*([^\n]+)", block)
        pct_match = re.search(r"Match:\s*(\d+)%", block)

        skills = []
        if skills_match:
            skills = [s.strip() for s in skills_match.group(1).split(",") if s.strip()]

        jobs.append(
            {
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


def _parse_exp_bounds(exp_str: str) -> tuple[float, float] | None:
    """Convert portal experience text ('Fresher', '0-3 yrs', '5+ yrs') into numeric bounds."""
    s = exp_str.lower().strip()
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
    """Deterministically extract short role/skill/location keywords from a user's resume note."""
    if not note.strip():
        return []
    low = note.lower()
    # Expand common abbreviations like CSE -> Computer Science / Software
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


def compute_heuristic_fit(
    job: dict[str, Any],
    profile: dict[str, Any],
    preference_note: str = "",
) -> dict[str, Any]:
    """Compute transparent skill overlap, experience alignment, and base fit score."""
    cand_skills_raw = profile.get("skills") or []
    cand_skills_norm = {s.lower() for s in cand_skills_raw}
    cand_text_blob = " ".join(
        [profile.get("summary", ""), *cand_skills_raw, *(profile.get("target_roles") or [])]
    ).lower()

    req_skills = job.get("skills_required") or []
    matched_skills: list[str] = []
    missing_skills: list[str] = []

    for req in req_skills:
        req_l = req.lower()
        if req_l in cand_skills_norm or any(req_l in cs or cs in req_l for cs in cand_skills_norm) or req_l in cand_text_blob:
            matched_skills.append(req)
        else:
            missing_skills.append(req)

    # Also check title keywords against candidate profile
    title_words = [w for w in re.findall(r"[a-zA-Z0-9+#]+", job["title"]) if len(w) > 2]
    title_hits = sum(1 for w in title_words if w.lower() in cand_text_blob)
    title_score = (title_hits / max(1, len(title_words))) * 100.0

    if req_skills:
        skill_score = (len(matched_skills) / len(req_skills)) * 100.0
    elif job.get("portal_match_pct") is not None:
        skill_score = float(job["portal_match_pct"])
    else:
        skill_score = min(90.0, 45.0 + title_score * 0.45)

    # Experience alignment score (0-100)
    cand_exp = float(profile.get("experience_years") or 0.0)
    bounds = _parse_exp_bounds(job.get("experience_required", ""))
    exp_note = ""
    if bounds is None:
        exp_score = 75.0
    else:
        lo, hi = bounds
        if lo <= cand_exp <= hi:
            exp_score = 100.0
            exp_note = f"Experience ({cand_exp:g} yrs) matches {job['experience_required']}"
        elif cand_exp < lo:
            gap = lo - cand_exp
            exp_score = max(15.0, 85.0 - gap * 18.0)
            exp_note = f"Requires {job['experience_required']} (candidate has ~{cand_exp:g} yrs)"
        else:
            # Slightly over-qualified is less penalizing than heavily under-qualified
            exp_score = max(45.0, 90.0 - (cand_exp - hi) * 8.0)
            exp_note = f"Exceeds {job['experience_required']} ({cand_exp:g} yrs)"

    portal_pct = job.get("portal_match_pct")
    multi_source_bonus = 6.0 if len(job.get("source_tools", [])) > 1 else 0.0

    pref_bonus = 0.0
    if preference_note.strip():
        pref_terms = [w for w in re.findall(r"[a-z0-9+#]+", preference_note.lower()) if len(w) >= 2]
        job_blob = f"{job['title']} {job['company']} {job['location']} {job['mode']} {' '.join(req_skills)}".lower()
        pref_hits = sum(1 for t in pref_terms if t in job_blob)
        if pref_hits > 0:
            pref_bonus = min(14.0, pref_hits * 5.0)

    if portal_pct is not None:
        base_score = 0.40 * skill_score + 0.25 * exp_score + 0.25 * portal_pct + 0.10 * title_score + multi_source_bonus + pref_bonus
    else:
        base_score = 0.48 * skill_score + 0.30 * exp_score + 0.22 * title_score + multi_source_bonus + pref_bonus

    return {
        "heuristic_score": int(round(max(10.0, min(99.0, base_score)))),
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "exp_note": exp_note,
    }


class McpJobsClient:
    """Client for the Alumnx Jobs MCP server (strictly read-only job discovery)."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _ensure_configured(self) -> str:
        if not self.settings.alumnx_mcp_url:
            raise McpError("ALUMNX_MCP_URL is not configured in the backend environment.")
        return self.settings.alumnx_mcp_url

    async def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> str:
        """Invoke a read-only MCP tool via JSON-RPC 2.0 over HTTP."""
        if tool_name in BLOCKED_TOOLS or tool_name not in ALLOWED_TOOLS:
            raise PermissionError(f"Tool '{tool_name}' is strictly forbidden by challenge rules.")

        url = self._ensure_configured()
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments or {}},
        }
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                resp = await client.post(url, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPError as exc:
            # Never include the secret MCP URL in exception messages
            raise McpError(f"Failed to reach Alumnx Jobs MCP server ({type(exc).__name__}).") from exc

        if "error" in data:
            raise McpError(f"MCP tool '{tool_name}' returned error: {data['error']}")

        content = (data.get("result") or {}).get("content") or []
        texts = [item.get("text", "") for item in content if item.get("type") == "text"]
        return "\n".join(texts).strip()

    async def list_tools(self) -> list[str]:
        """Discover available MCP tool names (excluding forbidden tools from usage)."""
        url = self._ensure_configured()
        payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    url,
                    json=payload,
                    headers={"Content-Type": "application/json", "Accept": "application/json"},
                )
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPError as exc:
            raise McpError(f"Failed to list MCP tools ({type(exc).__name__}).") from exc
        tools = (data.get("result") or {}).get("tools") or []
        return [t.get("name", "") for t in tools if t.get("name") and t.get("name") not in BLOCKED_TOOLS]

    async def discover_and_rank_jobs(
        self,
        conn: sqlite3.Connection,
        ollama: OllamaClient,
        *,
        conversation_id: str,
        message_id: str,
        resume_text: str,
        profile: dict[str, Any],
        preference_note: str = "",
        top_n: int = 6,
    ) -> dict[str, Any]:
        """Gather jobs from multiple MCP tools, deduplicate, score, and explain gaps with Ollama."""
        merged: dict[str, dict[str, Any]] = {}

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

        # 1. Targeted skill/experience match
        txt_resume = await self.call_tool("search_jobs_by_resume", {"resumeText": resume_text[:6000], "topN": 10})
        _merge_jobs(parse_mcp_jobs_text(txt_resume, "search_jobs_by_resume"))

        # 2. Broad active job match
        txt_match = await self.call_tool("match_jobs", {"resumeText": resume_text[:6000], "topN": 10})
        _merge_jobs(parse_mcp_jobs_text(txt_match, "match_jobs"))

        # 3. Targeted keyword searches from user's explicit preference note + extracted target roles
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
                _merge_jobs(parse_mcp_jobs_text(txt_kw, f"search_jobs_by_keyword:{role_kw}"))
            except McpError:
                continue

        candidates = list(merged.values())
        if not candidates:
            return {"jobs": [], "input_tokens": 0, "output_tokens": 0, "estimated_cost_usd": 0.0}

        # Deterministic pre-scoring
        for job in candidates:
            h = compute_heuristic_fit(job, profile, preference_note=preference_note)
            job.update(h)

        candidates.sort(key=lambda j: j["heuristic_score"], reverse=True)
        shortlist = candidates[:8]

        # 4. Ollama reasoning for match strengths & missing qualifications
        compact_jobs = [
            {
                "apply_url": j["apply_url"],
                "title": j["title"],
                "company": j["company"],
                "experience_required": j["experience_required"],
                "skills_required": j["skills_required"],
                "heuristic_score": j["heuristic_score"],
                "matched_skills": j["matched_skills"],
                "missing_skills": j["missing_skills"],
                "exp_note": j["exp_note"],
            }
            for j in shortlist
        ]

        rank_prompt = [
            {
                "role": "system",
                "content": (
                    "You are an FDE career advisor ranking Alumnx Jobs against a candidate profile.\n"
                    "Return ONLY valid JSON: {\"rankings\": [{\"apply_url\": string, \"fit_score\": integer, "
                    "\"strengths\": [string], \"missing_qualifications\": [string], \"why_it_fits\": string}]}\n"
                    "Rules:\n"
                    "- Keep apply_url EXACTLY as provided.\n"
                    "- fit_score must be 1-99 based on actual skill & experience alignment.\n"
                    "- strengths: 2-3 concise points backed by candidate skills/experience.\n"
                    "- missing_qualifications: 1-3 honest skill or experience gaps (or [\"Strong overall alignment\"] if none).\n"
                    "- Do not invent job facts."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"CANDIDATE PROFILE:\nSkills: {', '.join(profile.get('skills', []))}\n"
                    f"Experience: {profile.get('experience_years', 0)} years ({profile.get('experience_level')})\n"
                    f"Summary: {profile.get('summary', '')}\n"
                    + (f"USER PREFERENCE NOTE: {preference_note}\n" if preference_note.strip() else "")
                    + f"\nCANDIDATE JOBS:\n{json.dumps(compact_jobs, indent=2)}"
                ),
            },
        ]

        res = await ollama.chat(rank_prompt, temperature=0.1, json_format=True)
        cost = estimate_cost_usd(res.input_tokens, res.output_tokens, model=res.model, settings=self.settings)
        log_token_usage(
            conn,
            conversation_id=conversation_id,
            message_id=message_id,
            stage="job_rank",
            model=res.model,
            input_tokens=res.input_tokens,
            output_tokens=res.output_tokens,
            estimated_cost_usd=cost,
            duration_ms=res.duration_ms,
        )

        parsed = OllamaClient.parse_json_content(res.content)
        by_url = {
            str(r.get("apply_url", "")).strip(): r
            for r in (parsed.get("rankings") or [])
            if isinstance(r, dict) and r.get("apply_url")
        }

        final_jobs: list[dict[str, Any]] = []
        for j in shortlist:
            llm_eval = by_url.get(j["apply_url"], {})
            try:
                fit_score = int(llm_eval.get("fit_score") or j["heuristic_score"])
            except (TypeError, ValueError):
                fit_score = j["heuristic_score"]
            fit_score = max(1, min(99, fit_score))

            strengths = [str(s).strip() for s in (llm_eval.get("strengths") or []) if str(s).strip()]
            if not strengths:
                if j["matched_skills"]:
                    strengths.append(f"Matched skills: {', '.join(j['matched_skills'][:4])}")
                if j["exp_note"]:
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
            "estimated_cost_usd": cost,
        }
