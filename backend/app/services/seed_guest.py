"""Seed realistic, clearly fictional sample conversations & a synthetic resume for new guest sessions.

Gives evaluators an immediately rich WhatsApp history and live SQL-aggregated Analytics dashboard
without exposing any real user's private records. Every KB fact matches Alumnx-AI-Labs-Overview.pdf.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..database import record_token_usage
from ..db_models import Conversation, JobRecommendation, Message, Resume, User


def _ago(hours: float) -> datetime:
    return datetime.now(timezone.utc) - timedelta(hours=hours)


def seed_guest_workspace(session: Session, user: User, settings: Settings | None = None) -> None:
    """Populate a brand-new isolated guest session with varied conversations, a synthetic resume, and token logs."""
    cfg = settings or get_settings()
    model = cfg.active_chat_model
    provider = cfg.ai_provider

    # 1. Conversation: Program Fees & Cohort Dates (Human Provided: happy)
    c1 = Conversation(
        id=str(uuid.uuid4()),
        user_id=user.id,
        title="Programs · Accelerator plans & fees",
        last_message_preview="Our AI FDE Accelerator offers Standard (₹20,060 incl. GST) and Placement Support (₹25,000).",
        category="Programs & Courses",
        human_feedback="happy",
        ai_sentiment="happy",
        ai_sentiment_reason="User explicitly rated the fee breakdown as Happy.",
        created_at=_ago(46),
        updated_at=_ago(45.5),
    )
    session.add(c1)
    session.flush()

    c1_u1 = Message(
        id=str(uuid.uuid4()),
        conversation_id=c1.id,
        role="user",
        content="What are the AI FDE Accelerator plans, fees, and cohort dates?",
        message_type="text",
        question_category="Programs & Courses",
        seq=1,
        created_at=_ago(46),
    )
    c1_a1 = Message(
        id=str(uuid.uuid4()),
        conversation_id=c1.id,
        role="assistant",
        content=(
            "Our **AI FDE Accelerator** is a live 6-week cohort running from **18 Jan to 26 Feb 2027** "
            "(Demo Day on **27 Feb 2027**) for engineers with 1 to 8 years of experience.\n\n"
            "- **Standard Plan:** ₹20,060 incl. GST\n"
            "- **Placement Support Plan:** ₹25,000 incl. GST\n\n"
            "Saturday sessions focus on building the **AI Orchard Agent** capstone project."
        ),
        message_type="kb_answer",
        citations_json=json.dumps([
            {
                "page_number": 5,
                "section_title": "3. Our programs and curriculum",
                "score": 0.84,
                "excerpt": "AI FDE Accelerator runs 18 Jan to 26 Feb 2027. Standard ₹20,060 incl. GST, Placement Support ₹25,000 incl. GST.",
            },
            {
                "page_number": 7,
                "section_title": "3. Our programs and curriculum",
                "score": 0.71,
                "excerpt": "Saturday capstone sessions focus on the AI Orchard Agent with Demo Day on 27 Feb 2027.",
            },
        ]),
        metadata_json=json.dumps({"category": "Programs & Courses", "grounded": True, "routed_by": "deterministic"}),
        question_category="Programs & Courses",
        human_feedback="happy",
        ai_sentiment="happy",
        ai_sentiment_reason="Clear, grounded answer covering fees and dates.",
        input_tokens=1180,
        cached_input_tokens=512,
        output_tokens=132,
        total_tokens=1312,
        estimated_cost_usd=0.000138,
        actual_cost_usd=0.0 if provider == "ollama" else 0.000138,
        seq=2,
        created_at=_ago(45.9),
    )
    session.add_all([c1_u1, c1_a1])
    session.flush()
    record_token_usage(
        session, conversation_id=c1.id, user_id=user.id, message_id=c1_a1.id,
        stage="rag_embed", provider=cfg.embedding_provider, model=cfg.active_embed_model,
        input_tokens=18, output_tokens=0, estimated_cost_usd=0.000001, actual_cost_usd=0.0, duration_ms=85,
    )
    record_token_usage(
        session, conversation_id=c1.id, user_id=user.id, message_id=c1_a1.id,
        stage="rag_answer", provider=provider, model=model,
        input_tokens=1162, cached_input_tokens=512, output_tokens=132,
        estimated_cost_usd=0.000137, actual_cost_usd=0.0 if provider == "ollama" else 0.000137, duration_ms=640,
    )

    # 2. Conversation: Synthetic Resume Upload & Ranked Jobs (AI Evaluated: happy)
    c2 = Conversation(
        id=str(uuid.uuid4()),
        user_id=user.id,
        title="Resume: Aarav Nair (Demo) · AI Engineer",
        last_message_preview="Matched 3 roles for Aarav_Nair_Demo_Resume.pdf",
        category="Job Opportunities",
        human_feedback=None,
        ai_sentiment="happy",
        ai_sentiment_reason="Candidate received ranked matching roles with clear skill-gap notes.",
        created_at=_ago(28),
        updated_at=_ago(27.8),
    )
    session.add(c2)
    session.flush()

    resume_id = str(uuid.uuid4())
    demo_profile = {
        "candidate_name": "Aarav Nair (Synthetic Demo)",
        "full_time_experience_years": 0.0,
        "internship_months": 6.0,
        "experience_years": 0.0,
        "experience_level": "fresher",
        "has_only_internship_experience": True,
        "experience_roles": [
            {"title": "AI Engineering Intern", "type": "internship", "duration_months": 6.0},
            {"title": "College Coding Club Lead", "type": "academic_project", "duration_months": 12.0},
        ],
        "skills": ["Python", "FastAPI", "React", "TypeScript", "RAG", "LangChain", "SQL", "Docker"],
        "target_roles": ["AI Engineer", "Full Stack Developer"],
        "education": ["B.Tech Computer Science (2026)"],
        "location": "Hyderabad, India",
        "summary": "Computer Science graduate with a 6-month AI engineering internship building Python RAG APIs and React interfaces. Seeking entry-level AI or full-stack engineering roles.",
    }
    session.add(
        Resume(
            id=resume_id,
            conversation_id=c2.id,
            user_id=user.id,
            filename="Aarav_Nair_Demo_Resume.pdf",
            file_size_bytes=84210,
            file_ext=".pdf",
            file_sha256="demo-synthetic-resume",
            storage_path="",
            raw_text="Synthetic demo resume for Aarav Nair. 6 month AI Engineering Intern. Python, FastAPI, React, TypeScript, RAG, LangChain, SQL, Docker.",
            structured_json=json.dumps(demo_profile),
            created_at=_ago(28),
        )
    )
    c2.active_resume_id = resume_id

    demo_jobs = [
        {
            "job_id": "demo-ai-intern",
            "title": "Junior AI Engineer",
            "company": "Sample Labs (Demo)",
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
            "source_tools": ["search_jobs_by_resume", "match_jobs"],
        },
        {
            "job_id": "demo-fullstack",
            "title": "Full Stack Developer (React + Python)",
            "company": "Sample Tech (Demo)",
            "mode": "remote",
            "location": "India",
            "experience_required": "Fresher",
            "skills_required": ["React", "TypeScript", "Python", "SQL", "Docker"],
            "portal_match_pct": 91,
            "fit_score": 90,
            "strengths": ["Matches all 5 listed core skills", "Fresher-friendly experience band"],
            "missing_qualifications": ["Highlight deployed full-stack projects"],
            "why_it_fits": "Direct alignment across frontend and backend skills.",
            "apply_url": "https://alumnx.com/jobs",
            "source_tools": ["search_jobs_by_keyword:Full Stack"],
        },
        {
            "job_id": "demo-senior-ai",
            "title": "AI Engineer",
            "company": "Enterprise Demo Corp",
            "mode": "office",
            "location": "Bengaluru, India",
            "experience_required": "2-5 yrs",
            "skills_required": ["Python", "LLM APIs", "RAG", "Kubernetes"],
            "portal_match_pct": 62,
            "fit_score": 56,
            "strengths": ["Matched skills: Python, RAG"],
            "missing_qualifications": ["Requires 2-5 yrs full-time (candidate has 0 yrs FT, 6 mo intern)", "Missing Kubernetes"],
            "why_it_fits": "Good skill overlap, stretch role on full-time experience.",
            "apply_url": "https://alumnx.com/jobs",
            "source_tools": ["match_jobs"],
        },
    ]

    c2_u1 = Message(
        id=str(uuid.uuid4()),
        conversation_id=c2.id,
        role="user",
        content="Looking for AI or Full Stack fresher roles in Hyderabad or remote",
        message_type="resume_upload",
        metadata_json=json.dumps({
            "filename": "Aarav_Nair_Demo_Resume.pdf",
            "file_size_bytes": 84210,
            "file_ext": ".pdf",
            "note": "Looking for AI or Full Stack fresher roles in Hyderabad or remote",
        }),
        question_category="Job Opportunities",
        seq=1,
        created_at=_ago(28),
    )
    c2_a1 = Message(
        id=str(uuid.uuid4()),
        conversation_id=c2.id,
        role="assistant",
        content=(
            "Thanks for sharing **Aarav_Nair_Demo_Resume.pdf**! I analyzed your profile "
            "(0 yrs full-time, 6 mo internship, 8 key skills) and ranked the top **3** sample opportunities below."
        ),
        message_type="job_recommendations",
        metadata_json=json.dumps({
            "resume_id": resume_id,
            "filename": "Aarav_Nair_Demo_Resume.pdf",
            "profile": demo_profile,
            "jobs": demo_jobs,
            "mcp_error": None,
        }),
        question_category="Job Opportunities",
        human_feedback=None,
        ai_sentiment="happy",
        ai_sentiment_reason="Successfully parsed synthetic resume and ranked roles.",
        input_tokens=2240,
        cached_input_tokens=768,
        output_tokens=390,
        total_tokens=2630,
        estimated_cost_usd=0.000350,
        actual_cost_usd=0.0 if provider == "ollama" else 0.000350,
        seq=2,
        created_at=_ago(27.8),
    )
    session.add_all([c2_u1, c2_a1])
    session.flush()
    session.add(
        JobRecommendation(
            id=str(uuid.uuid4()),
            conversation_id=c2.id,
            resume_id=resume_id,
            message_id=c2_a1.id,
            jobs_json=json.dumps(demo_jobs),
            created_at=_ago(27.8),
        )
    )
    record_token_usage(
        session, conversation_id=c2.id, user_id=user.id, message_id=c2_a1.id,
        stage="resume_extract", provider=provider, model=model,
        input_tokens=1380, cached_input_tokens=256, output_tokens=210,
        estimated_cost_usd=0.000220, actual_cost_usd=0.0 if provider == "ollama" else 0.000220, duration_ms=720,
    )
    record_token_usage(
        session, conversation_id=c2.id, user_id=user.id, message_id=c2_a1.id,
        stage="job_rank", provider=provider, model=model,
        input_tokens=860, cached_input_tokens=512, output_tokens=180,
        estimated_cost_usd=0.000130, actual_cost_usd=0.0 if provider == "ollama" else 0.000130, duration_ms=680, mcp_calls=3,
    )

    # 3. Conversation: Founder & Talent Hunt (Human Provided: neutral)
    c3 = Conversation(
        id=str(uuid.uuid4()),
        user_id=user.id,
        title="Admission · FDE Talent Hunt deadline",
        last_message_preview="Submissions close on 3 January 2027 at 23:59:59 IST.",
        category="Admission & Cohorts",
        human_feedback="neutral",
        ai_sentiment="neutral",
        ai_sentiment_reason="Informational deadline query.",
        created_at=_ago(14),
        updated_at=_ago(13.8),
    )
    session.add(c3)
    session.flush()
    c3_u1 = Message(
        id=str(uuid.uuid4()),
        conversation_id=c3.id,
        role="user",
        content="When is the FDE Talent Hunt deadline and what are the prizes?",
        message_type="text",
        question_category="Admission & Cohorts",
        seq=1,
        created_at=_ago(14),
    )
    c3_a1 = Message(
        id=str(uuid.uuid4()),
        conversation_id=c3.id,
        role="assistant",
        content=(
            "The **FDE Talent Hunt** runs through **3 January 2027, 23:59:59 IST** (architecture form due **2 January 2027**).\n\n"
            "- Top ranks earn paid internships or referrals from Vijender Pochampally\n"
            "- Top 10 participants receive interview calls\n"
            "- Every participant receives a certificate"
        ),
        message_type="kb_answer",
        citations_json=json.dumps([
            {
                "page_number": 16,
                "section_title": "FDE Talent Hunt",
                "score": 0.81,
                "excerpt": "FDE Talent Hunt runs until 3 Jan 2027 23:59:59 IST with internships, referrals, and interview calls.",
            }
        ]),
        metadata_json=json.dumps({"category": "Admission & Cohorts", "grounded": True}),
        question_category="Admission & Cohorts",
        human_feedback="neutral",
        ai_sentiment="neutral",
        ai_sentiment_reason="Standard factual inquiry.",
        input_tokens=980,
        cached_input_tokens=512,
        output_tokens=96,
        total_tokens=1076,
        estimated_cost_usd=0.000100,
        actual_cost_usd=0.0 if provider == "ollama" else 0.000100,
        seq=2,
        created_at=_ago(13.8),
    )
    session.add_all([c3_u1, c3_a1])
    session.flush()
    record_token_usage(
        session, conversation_id=c3.id, user_id=user.id, message_id=c3_a1.id,
        stage="rag_answer", provider=provider, model=model,
        input_tokens=980, cached_input_tokens=512, output_tokens=96,
        estimated_cost_usd=0.000100, actual_cost_usd=0.0 if provider == "ollama" else 0.000100, duration_ms=510,
    )

    # 4. Conversation: Grounded Off-Topic Refusal (AI Evaluated: neutral)
    c4 = Conversation(
        id=str(uuid.uuid4()),
        user_id=user.id,
        title="General · Marine biology degree check",
        last_message_preview="I don't have that information right now.",
        category="Others",
        human_feedback=None,
        ai_sentiment="neutral",
        ai_sentiment_reason="Out-of-scope inquiry politely declined.",
        created_at=_ago(5),
        updated_at=_ago(4.9),
    )
    session.add(c4)
    session.flush()
    c4_u1 = Message(
        id=str(uuid.uuid4()),
        conversation_id=c4.id,
        role="user",
        content="Does Alumnx offer a 4-year B.Sc in Marine Biology?",
        message_type="text",
        question_category="Others",
        seq=1,
        created_at=_ago(5),
    )
    c4_a1 = Message(
        id=str(uuid.uuid4()),
        conversation_id=c4.id,
        role="assistant",
        content=(
            "I don't have that information right now. I can help with Alumnx AI Labs programs, fees, curriculum, "
            "founder Vijender Pochampally, alumni success stories, the FDE Talent Hunt, or analyzing your resume for Alumnx Jobs."
        ),
        message_type="kb_answer",
        metadata_json=json.dumps({"category": "Others", "grounded": False}),
        question_category="Others",
        human_feedback=None,
        ai_sentiment="neutral",
        ai_sentiment_reason="Out-of-scope inquiry politely declined.",
        input_tokens=12,
        output_tokens=0,
        total_tokens=12,
        estimated_cost_usd=0.000001,
        actual_cost_usd=0.0,
        seq=2,
        created_at=_ago(4.9),
    )
    session.add_all([c4_u1, c4_a1])
    session.flush()
    record_token_usage(
        session, conversation_id=c4.id, user_id=user.id, message_id=c4_a1.id,
        stage="rag_embed", provider=cfg.embedding_provider, model=cfg.active_embed_model,
        input_tokens=12, output_tokens=0, estimated_cost_usd=0.000001, actual_cost_usd=0.0, duration_ms=55,
    )

    # 5. Conversation: Career Guidance & Success Stories (Human Provided: not_happy -> shows full sentiment spread!)
    c5 = Conversation(
        id=str(uuid.uuid4()),
        user_id=user.id,
        title="Career · Job guarantee question",
        last_message_preview="We do not offer a job guarantee, though Placement Support provides referrals and prep.",
        category="Career Guidance",
        human_feedback="not_happy",
        ai_sentiment="neutral",
        ai_sentiment_reason="User hoped for a job guarantee; assistant stated policy honestly.",
        created_at=_ago(2),
        updated_at=_ago(1.9),
    )
    session.add(c5)
    session.flush()
    c5_u1 = Message(
        id=str(uuid.uuid4()),
        conversation_id=c5.id,
        role="user",
        content="Is there a 100% job guarantee with the Placement Support plan?",
        message_type="text",
        question_category="Career Guidance",
        seq=1,
        created_at=_ago(2),
    )
    c5_a1 = Message(
        id=str(uuid.uuid4()),
        conversation_id=c5.id,
        role="assistant",
        content=(
            "We **do not offer a job guarantee**. The Placement Support plan (₹25,000 incl. GST) "
            "provides resume reviews, mock interviews, and referral support to help you stand out."
        ),
        message_type="kb_answer",
        citations_json=json.dumps([
            {
                "page_number": 7,
                "section_title": "3. Our programs and curriculum",
                "score": 0.78,
                "excerpt": "Alumnx AI Labs does not provide a job guarantee.",
            }
        ]),
        metadata_json=json.dumps({"category": "Career Guidance", "grounded": True}),
        question_category="Career Guidance",
        human_feedback="not_happy",
        ai_sentiment="neutral",
        ai_sentiment_reason="Policy stated honestly without inventing promises.",
        input_tokens=840,
        cached_input_tokens=384,
        output_tokens=64,
        total_tokens=904,
        estimated_cost_usd=0.000081,
        actual_cost_usd=0.0 if provider == "ollama" else 0.000081,
        seq=2,
        created_at=_ago(1.9),
    )
    session.add_all([c5_u1, c5_a1])
    session.flush()
    record_token_usage(
        session, conversation_id=c5.id, user_id=user.id, message_id=c5_a1.id,
        stage="rag_answer", provider=provider, model=model,
        input_tokens=840, cached_input_tokens=384, output_tokens=64,
        estimated_cost_usd=0.000081, actual_cost_usd=0.0 if provider == "ollama" else 0.000081, duration_ms=430,
    )
