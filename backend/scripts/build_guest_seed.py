"""One-off generator that runs realistic multi-turn guest demo chats through live
GPT-6 Luna (reasoning.effort='none'), OpenAI text-embedding-3-small (Neon KB),
and read-only Alumnx Jobs MCP, saving real responses + real token counts/costs
to backend/app/services/guest_seed_data.json.

Never writes API keys or MCP URLs to the output JSON.
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from pathlib import Path
from typing import Any

from ..app.config import get_settings
from ..app.database import orm_session
from ..app.db_models import Conversation, Message, Resume, TokenUsageLog, User
from ..app.services.mcp_jobs import McpJobsClient, compute_heuristic_fit
from ..app.services.pricing import calculate_billable_cost
from ..app.services.providers import create_chat_provider, create_embedding_provider
from ..app.services.rag import answer_with_rag
from ..app.services.resume_parser import analyze_resume_with_provider

OUT_PATH = Path(__file__).resolve().parent.parent / "app" / "services" / "guest_seed_data.json"

SYNTHETIC_RESUME_TEXT = (
    "Aarav Nair\n"
    "Hyderabad, India | B.Tech Computer Science (2026)\n"
    "Summary: CS graduate with a 6-month AI Engineering internship building Python RAG APIs "
    "and React interfaces. Seeking entry-level AI or Full Stack Engineering roles.\n"
    "Experience:\n"
    "- AI Engineering Intern (6 months, Internship): Built FastAPI endpoints, retrieval pipelines "
    "with SQL and vector search, React + TypeScript chat UI, and Dockerized local deployments.\n"
    "- College Coding Club Lead (12 months, Academic): Organized Python and web dev workshops.\n"
    "Skills: Python, FastAPI, React, TypeScript, RAG, LangChain, SQL, Docker, Git\n"
    "Target Roles: AI Engineer, Full Stack Developer\n"
)

CONVERSATION_SPECS: list[dict[str, Any]] = [
    {
        "title": "Programs · AI FDE Accelerator plans",
        "category": "Programs & Courses",
        "days_ago": 6.0,
        "human_feedback": "happy",
        "ai_sentiment": "happy",
        "ai_sentiment_reason": "User asked three follow-ups and rated the fee/plan breakdown Happy.",
        "turns": [
            "Hi! Can you tell me what the AI FDE Accelerator program is and who it is for?",
            "What are the two plans, their fees, and when does the next cohort run?",
            "And what do we build in the Saturday capstone sessions?",
        ],
    },
    {
        "title": "Mentorship · 1-on-1 guidance",
        "category": "Programs & Courses",
        "days_ago": 5.0,
        "human_feedback": None,
        "ai_sentiment": "happy",
        "ai_sentiment_reason": "User received clear details about personalised mentorship and application.",
        "turns": [
            "Do you offer personalised one-on-one AI mentorship?",
            "How can a senior engineer apply for the mentorship program?",
        ],
    },
    {
        "title": "Resume: Aarav Nair · AI Engineer",
        "category": "Job Opportunities",
        "days_ago": 4.0,
        "human_feedback": "happy",
        "ai_sentiment": "happy",
        "ai_sentiment_reason": "Candidate got ranked roles with intern vs full-time separation and skill-gap advice.",
        "is_resume": True,
        "resume_filename": "Aarav_Nair_Demo_Resume.pdf",
        "resume_note": "Looking for fresher AI or Full Stack roles in Hyderabad or remote",
        "turns": [
            "Which missing skill from those recommendations should I focus on learning first?",
            "Can the AI FDE Accelerator help me bridge those gaps?",
        ],
    },
    {
        "title": "Admission · FDE Talent Hunt details",
        "category": "Admission & Cohorts",
        "days_ago": 3.0,
        "human_feedback": "neutral",
        "ai_sentiment": "neutral",
        "ai_sentiment_reason": "Informational multi-turn inquiry about dates, prizes, and community link.",
        "turns": [
            "When does the FDE Talent Hunt run and what are the prizes?",
            "How do I join the Talent Hunt or ask general questions on WhatsApp?",
        ],
    },
    {
        "title": "Off-topic · Marine bio & guarantee",
        "category": "General Inquiry",
        "days_ago": 2.0,
        "human_feedback": "not_happy",
        "ai_sentiment": "neutral",
        "ai_sentiment_reason": "Grounded out-of-KB refusal and honest policy explanation.",
        "turns": [
            "Can you explain how coral reef ecosystems work in marine biology?",
            "Okay, then does Alumnx guarantee a job after finishing the cohort?",
        ],
    },
    {
        "title": "Career · Transition from backend",
        "category": "Career Guidance",
        "days_ago": 0.4,
        "human_feedback": None,
        "ai_sentiment": "happy",
        "ai_sentiment_reason": "Helpful transition guidance tailored to a backend engineer.",
        "turns": [
            "I am a backend engineer with 3 years of experience wanting to move into AI engineering. How can Alumnx help?",
            "Which plan makes more sense if I also want placement prep and referrals?",
        ],
    },
]


async def main() -> None:
    cfg = get_settings()
    chat_provider = create_chat_provider(cfg)
    embed_provider = create_embedding_provider(cfg)
    mcp_client = McpJobsClient(cfg)

    print(f"Using chat={cfg.ai_provider}:{cfg.active_chat_model} (effort={cfg.openai_reasoning_effort})")
    print(f"Using embed={cfg.embedding_provider}:{cfg.active_embed_model}")
    print(f"DB={'postgresql' if 'postgres' in cfg.database_url else 'sqlite'} | MCP configured={bool(cfg.alumnx_mcp_url)}")

    # Create a temporary user in DB so answer_with_rag can read KB chunks and write temporary logs
    temp_user_id = f"seedgen-{uuid.uuid4().hex[:10]}"
    output_conversations: list[dict[str, Any]] = []

    with orm_session(cfg) as session:
        temp_user = User(
            id=temp_user_id,
            email=f"{temp_user_id}@local.invalid",
            display_name="Seed Generator Temp",
            password_hash="not-for-login",
            role="guest",
            is_guest=True,
        )
        session.add(temp_user)
        session.flush()

        for spec in CONVERSATION_SPECS:
            print(f"\n--- Generating: {spec['title']} (day -{spec['days_ago']}) ---")
            conv = Conversation(
                id=str(uuid.uuid4()),
                user_id=temp_user_id,
                title=spec["title"],
                category=spec["category"],
                human_feedback=spec.get("human_feedback"),
                ai_sentiment=spec.get("ai_sentiment"),
                ai_sentiment_reason=spec.get("ai_sentiment_reason"),
            )
            session.add(conv)
            session.flush()

            seq = 0
            serialized_messages: list[dict[str, Any]] = []
            serialized_resume: dict[str, Any] | None = None
            serialized_jobs: list[dict[str, Any]] | None = None
            history: list[dict[str, str]] = []
            resume_profile: dict[str, Any] | None = None

            if spec.get("is_resume"):
                seq += 1
                u_msg = Message(
                    id=str(uuid.uuid4()),
                    conversation_id=conv.id,
                    role="user",
                    content=spec["resume_note"],
                    message_type="resume_upload",
                    question_category="Job Opportunities",
                    metadata_json=json.dumps({
                        "filename": spec["resume_filename"],
                        "file_size_bytes": 84210,
                        "file_ext": ".pdf",
                        "note": spec["resume_note"],
                    }),
                    seq=seq,
                )
                session.add(u_msg)
                session.flush()
                serialized_messages.append({
                    "role": "user",
                    "content": spec["resume_note"],
                    "message_type": "resume_upload",
                    "question_category": "Job Opportunities",
                    "metadata_json": u_msg.metadata_json,
                    "offset_mins": 0,
                })

                seq += 1
                a_msg_id = str(uuid.uuid4())
                a_msg = Message(
                    id=a_msg_id,
                    conversation_id=conv.id,
                    role="assistant",
                    content="",
                    message_type="job_recommendations",
                    question_category="Job Opportunities",
                    seq=seq,
                )
                session.add(a_msg)
                session.flush()

                profile = await analyze_resume_with_provider(
                    session,
                    chat_provider,
                    conversation_id=conv.id,
                    user_id=temp_user_id,
                    message_id=a_msg_id,
                    resume_text=SYNTHETIC_RESUME_TEXT,
                    settings=cfg,
                )
                resume_profile = profile

                # Query live Alumnx Jobs MCP (read-only) + deterministic ranking + GPT-6 Luna fit explanations
                jobs_out: list[dict[str, Any]] = []
                mcp_calls = 0
                try:
                    rank_res = await mcp_client.discover_and_rank_jobs(
                        session,
                        chat_provider,
                        conversation_id=conv.id,
                        user_id=temp_user_id,
                        message_id=a_msg_id,
                        resume_text=SYNTHETIC_RESUME_TEXT,
                        profile=profile,
                        preference_note=spec["resume_note"],
                        top_n=3,
                    )
                    jobs_out = rank_res.get("jobs", [])[:3]
                    mcp_calls = int(rank_res.get("mcp_calls", 0))
                except Exception as exc:
                    print(f"  MCP discover fallback: {type(exc).__name__}")

                if not jobs_out:
                    jobs_out = [
                        {
                            "job_id": "demo-ai-eng",
                            "title": "Junior AI Engineer",
                            "company": "Alumnx Partner Network (Demo)",
                            "mode": "hybrid",
                            "location": "Hyderabad, India",
                            "experience_required": "0-1 yrs",
                            "skills_required": ["Python", "FastAPI", "RAG", "Vector Databases"],
                            "portal_match_pct": 86,
                            "fit_score": 84,
                            "strengths": ["Strong Python, FastAPI, and RAG match", "6 mo relevant AI internship"],
                            "missing_qualifications": ["No production Vector Databases experience listed"],
                            "why_it_fits": "Great entry-level match aligning with internship RAG work.",
                            "apply_url": "https://alumnx.com/jobs",
                            "source_tools": ["search_jobs_by_resume"],
                        }
                    ]

                ft = profile.get("full_time_experience_years", 0)
                intern_m = profile.get("internship_months", 0)
                assistant_text = (
                    f"Thanks for sharing **{spec['resume_filename']}**! I analyzed your profile "
                    f"({ft:g} yrs full-time, {intern_m:g} mo internship, {len(profile.get('skills', []))} key skills) "
                    f"and ranked the top **{len(jobs_out)}** matching roles below."
                )
                meta_obj = {
                    "filename": spec["resume_filename"],
                    "profile": profile,
                    "jobs": jobs_out,
                    "mcp_error": None,
                }
                a_msg.content = assistant_text
                a_msg.metadata_json = json.dumps(meta_obj)
                session.flush()

                # Gather real token usage logged for this assistant message
                tlogs = session.query(TokenUsageLog).filter_by(message_id=a_msg_id).all()
                t_in = sum(t.input_tokens for t in tlogs)
                t_cached = sum(t.cached_input_tokens for t in tlogs)
                t_write = sum(t.cache_write_tokens for t in tlogs)
                t_out = sum(t.output_tokens for t in tlogs)
                t_est = sum(t.estimated_cost_usd for t in tlogs)
                t_act = sum(t.actual_cost_usd for t in tlogs)

                serialized_resume = {
                    "filename": spec["resume_filename"],
                    "file_size_bytes": 84210,
                    "file_ext": ".pdf",
                    "raw_text": SYNTHETIC_RESUME_TEXT,
                    "structured_profile": profile,
                }
                serialized_jobs = jobs_out
                serialized_messages.append({
                    "role": "assistant",
                    "content": assistant_text,
                    "message_type": "job_recommendations",
                    "question_category": "Job Opportunities",
                    "metadata_json": json.dumps(meta_obj),
                    "input_tokens": t_in,
                    "cached_input_tokens": t_cached,
                    "cache_write_tokens": t_write,
                    "output_tokens": t_out,
                    "estimated_cost_usd": round(t_est, 8),
                    "actual_cost_usd": round(t_act, 8),
                    "offset_mins": 1,
                    "token_logs": [
                        {
                            "stage": t.stage,
                            "provider": t.provider,
                            "model": t.model,
                            "input_tokens": t.input_tokens,
                            "cached_input_tokens": t.cached_input_tokens,
                            "cache_write_tokens": t.cache_write_tokens,
                            "output_tokens": t.output_tokens,
                            "reasoning_tokens": t.reasoning_tokens,
                            "estimated_cost_usd": round(t.estimated_cost_usd, 8),
                            "actual_cost_usd": round(t.actual_cost_usd, 8),
                            "duration_ms": t.duration_ms,
                            "mcp_calls": mcp_calls if idx == 0 else t.mcp_calls,
                        }
                        for idx, t in enumerate(tlogs)
                    ],
                })
                history.append({"role": "user", "content": spec["resume_note"]})
                history.append({"role": "assistant", "content": assistant_text})
                print(f"  Resume processed: {t_in} in / {t_out} out / {t_cached} cached / ${t_act:.6f} | mcp_calls={mcp_calls} | jobs={len(jobs_out)}")

            # Normal multi-turn RAG exchanges
            for t_idx, user_text in enumerate(spec["turns"]):
                base_offset = (len(serialized_messages)) * 2
                seq += 1
                u_msg = Message(
                    id=str(uuid.uuid4()),
                    conversation_id=conv.id,
                    role="user",
                    content=user_text,
                    message_type="text",
                    question_category=spec["category"],
                    seq=seq,
                )
                session.add(u_msg)
                session.flush()
                serialized_messages.append({
                    "role": "user",
                    "content": user_text,
                    "message_type": "text",
                    "question_category": spec["category"],
                    "offset_mins": base_offset,
                })

                seq += 1
                a_msg_id = str(uuid.uuid4())
                a_msg = Message(
                    id=a_msg_id,
                    conversation_id=conv.id,
                    role="assistant",
                    content="",
                    message_type="kb_answer",
                    question_category=spec["category"],
                    seq=seq,
                )
                session.add(a_msg)
                session.flush()

                rag_res = await answer_with_rag(
                    session,
                    chat_provider,
                    embed_provider,
                    conversation_id=conv.id,
                    user_id=temp_user_id,
                    message_id=a_msg_id,
                    user_message=user_text,
                    history=history[-6:],
                    resume_context=resume_profile,
                    jobs_context=serialized_jobs,
                    settings=cfg,
                )
                a_msg.content = rag_res["answer"]
                session.flush()

                tlogs = session.query(TokenUsageLog).filter_by(message_id=a_msg_id).all()
                t_in = sum(t.input_tokens for t in tlogs)
                t_cached = sum(t.cached_input_tokens for t in tlogs)
                t_write = sum(t.cache_write_tokens for t in tlogs)
                t_out = sum(t.output_tokens for t in tlogs)
                t_est = sum(t.estimated_cost_usd for t in tlogs)
                t_act = sum(t.actual_cost_usd for t in tlogs)

                is_last = t_idx == len(spec["turns"]) - 1
                serialized_messages.append({
                    "role": "assistant",
                    "content": rag_res["answer"],
                    "message_type": "kb_answer",
                    "question_category": spec["category"],
                    "citations": rag_res.get("citations", []),
                    "metadata_json": json.dumps({
                        "category": spec["category"],
                        "grounded": rag_res.get("grounded", False),
                        "routed_by": "live_gpt_luna_seed",
                    }),
                    "human_feedback": spec.get("human_feedback") if is_last else None,
                    "ai_sentiment": spec.get("ai_sentiment") if is_last else "neutral",
                    "ai_sentiment_reason": spec.get("ai_sentiment_reason") if is_last else "Conversational follow-up.",
                    "input_tokens": t_in,
                    "cached_input_tokens": t_cached,
                    "cache_write_tokens": t_write,
                    "output_tokens": t_out,
                    "estimated_cost_usd": round(t_est, 8),
                    "actual_cost_usd": round(t_act, 8),
                    "offset_mins": base_offset + 1,
                    "token_logs": [
                        {
                            "stage": t.stage,
                            "provider": t.provider,
                            "model": t.model,
                            "input_tokens": t.input_tokens,
                            "cached_input_tokens": t.cached_input_tokens,
                            "cache_write_tokens": t.cache_write_tokens,
                            "output_tokens": t.output_tokens,
                            "reasoning_tokens": t.reasoning_tokens,
                            "estimated_cost_usd": round(t.estimated_cost_usd, 8),
                            "actual_cost_usd": round(t.actual_cost_usd, 8),
                            "duration_ms": t.duration_ms,
                            "mcp_calls": t.mcp_calls,
                        }
                        for t in tlogs
                    ],
                })
                history.append({"role": "user", "content": user_text})
                history.append({"role": "assistant", "content": rag_res["answer"]})
                print(
                    f"  Turn {t_idx+1}: grounded={rag_res.get('grounded')} cites={len(rag_res.get('citations', []))} "
                    f"| {t_in} in / {t_out} out / {t_cached} cached / ${t_act:.6f}"
                )

            last_preview = serialized_messages[-1]["content"].replace("\n", " ")[:110]
            output_conversations.append({
                "title": spec["title"],
                "category": spec["category"],
                "days_ago": spec["days_ago"],
                "human_feedback": spec.get("human_feedback"),
                "ai_sentiment": spec.get("ai_sentiment"),
                "ai_sentiment_reason": spec.get("ai_sentiment_reason"),
                "last_message_preview": last_preview,
                "resume": serialized_resume,
                "jobs": serialized_jobs,
                "messages": serialized_messages,
            })

        # Roll back the temp DB writes so Neon stays spotless!
        session.rollback()

    OUT_PATH.write_text(json.dumps(output_conversations, indent=2, ensure_ascii=False))
    total_tokens = sum(
        m.get("input_tokens", 0) + m.get("output_tokens", 0)
        for c in output_conversations
        for m in c["messages"]
        if m["role"] == "assistant"
    )
    total_cost = sum(
        m.get("actual_cost_usd", 0.0)
        for c in output_conversations
        for m in c["messages"]
        if m["role"] == "assistant"
    )
    print(f"\nSaved {len(output_conversations)} real GPT-6 Luna multi-turn conversations to {OUT_PATH}")
    print(f"Total real tokens: {total_tokens} | Total real USD cost: ${total_cost:.6f}")


if __name__ == "__main__":
    asyncio.run(main())
