"""Game Genesis intake: guided interview and prompt-to-profile workflows.

The module stores versioned, reviewable profiles. It never generates or
replaces game content; it only records a specification for GM approval.
"""
from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1

# Roughly twenty high-value questions, asked one at a time. Questions are
# deliberately open-ended so an AI GM can keep the conversation natural.
QUESTIONS: list[dict[str, Any]] = [
    {"id": "premise", "section": "concept", "field": "premise", "prompt": "What is the core idea or premise of the game? What makes it interesting?", "why": "Establishes the creative foundation."},
    {"id": "player_role", "section": "concept", "field": "player_role", "prompt": "Who or what does the player become in this world?", "why": "Defines the player's identity and fantasy."},
    {"id": "genre", "section": "genre_setting", "field": "primary_genre", "prompt": "What genre best describes the experience? Are there secondary genre influences?", "why": "Guides mechanics, content, and presentation."},
    {"id": "setting", "section": "genre_setting", "field": "setting", "prompt": "Where and when does the game take place? Describe its world and setting.", "why": "Establishes the world context."},
    {"id": "tone", "section": "genre_setting", "field": "tone", "prompt": "What tone should the game have (for example hopeful, grim, comedic, mysterious, cozy, or a mix)?", "why": "Keeps writing, visuals, and systems tonally consistent."},
    {"id": "art_style", "section": "art_direction", "field": "style", "prompt": "What visual art style are you imagining? Feel free to combine references or describe something original.", "why": "Creates the initial art-direction target."},
    {"id": "visual_complexity", "section": "art_direction", "field": "complexity", "prompt": "How detailed should the visuals be: minimalist, stylized/simple, moderately detailed, or highly detailed?", "why": "Sets a practical visual production target."},
    {"id": "palette_atmosphere", "section": "art_direction", "field": "palette_atmosphere", "prompt": "What colors, lighting, and atmosphere should define the game?", "why": "Adds actionable art-direction detail."},
    {"id": "camera", "section": "presentation", "field": "camera_perspective", "prompt": "How should players see and navigate the world (top-down, isometric, side-scrolling, first-person, third-person, text-driven, or something else)?", "why": "Influences scenes, controls, and asset requirements."},
    {"id": "presentation", "section": "presentation", "field": "presentation_mode", "prompt": "Is the experience real-time, turn-based, tactical, menu-driven, narrative/text-first, or a hybrid?", "why": "Establishes the broad interaction model."},
    {"id": "primary_loop", "section": "gameplay_loops", "field": "primary", "prompt": "What should the player do repeatedly that makes the game fun? Describe the main gameplay loop in a few steps.", "why": "Defines the central play pattern."},
    {"id": "secondary_loops", "section": "gameplay_loops", "field": "secondary", "prompt": "What supporting activities should coexist with the main loop (crafting, building, diplomacy, exploration, investigation, survival, trading, etc.)?", "why": "Identifies secondary systems and their relationships."},
    {"id": "conflict", "section": "combat_conflict", "field": "model", "prompt": "How should conflict work? This could be action combat, tactical turns, social conflict, stealth, puzzles, no combat, or a blend.", "why": "Determines whether and how combat/conflict systems are needed."},
    {"id": "challenge", "section": "combat_conflict", "field": "challenge_and_failure", "prompt": "What creates challenge, and what happens when the player fails or loses?", "why": "Defines stakes, difficulty, and recovery."},
    {"id": "progression", "section": "progression", "field": "model", "prompt": "How should players grow or progress (skills, levels, gear, story, relationships, territory, knowledge, or something else)?", "why": "Guides rewards and long-term motivation."},
    {"id": "world_simulation", "section": "world_simulation", "field": "systems", "prompt": "How alive should the world feel? Which systems should continue changing around the player (time, weather, ecology, economy, settlements, schedules, etc.)?", "why": "Sets the desired simulation depth."},
    {"id": "factions", "section": "world_simulation", "field": "factions_and_relationships", "prompt": "Should factions, communities, or individual relationships matter? If so, how should they react to player actions?", "why": "Establishes social and political simulation."},
    {"id": "narrative", "section": "narrative", "field": "structure", "prompt": "What kind of story structure do you want: authored storyline, branching narrative, emergent stories, sandbox, episodic missions, or a mix?", "why": "Shapes quest and narrative architecture."},
    {"id": "freedom", "section": "narrative", "field": "player_freedom", "prompt": "How much freedom should players have to improvise, ignore objectives, change the world, or solve problems in unexpected ways?", "why": "Sets boundaries for agency and GM responsiveness."},
    {"id": "ai_direction", "section": "ai_configuration", "field": "agents_and_director", "prompt": "How should AI agents and the World Director participate? Which characters should have independent goals, and how proactive should the Director be?", "why": "Configures the AI-driven experience and GM oversight."},
]


def _safe_id(value: str) -> str:
    value = str(value).strip()
    if not value or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", value):
        raise ValueError("ID must contain only letters, numbers, underscores, or hyphens (1-80 chars)")
    return value


def _base(root: Path) -> Path:
    return Path(root) / "content" / "game_genesis"


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def _session_path(root: Path, session_id: str) -> Path:
    return _base(root) / "sessions" / f"{_safe_id(session_id)}.json"


def _profile_path(root: Path, profile_id: str) -> Path:
    return _base(root) / "profiles" / f"{_safe_id(profile_id)}.json"


def _set_nested(target: dict[str, Any], section: str, field: str, value: Any) -> None:
    target.setdefault(section, {})[field] = value


def _get_nested(target: dict[str, Any], section: str, field: str) -> Any:
    return target.get(section, {}).get(field)


def _questions_for(session: dict[str, Any]) -> list[dict[str, Any]]:
    custom = session.get("custom_questions", [])
    combined = list(QUESTIONS)
    # Insert adaptive follow-ups immediately after their parent question.
    for extra in custom:
        parent = extra.get("parent_question_id")
        index = next((i for i, q in enumerate(combined) if q["id"] == parent), len(combined) - 1)
        while index + 1 < len(combined) and combined[index + 1].get("parent_question_id") == parent:
            index += 1
        combined.insert(index + 1, extra)
    return combined


def _question_for(session: dict[str, Any], question_id: str) -> dict[str, Any] | None:
    return next((q for q in _questions_for(session) if q["id"] == question_id), None)


def _next_question(session: dict[str, Any]) -> dict[str, Any] | None:
    answered = session.get("answers", {})
    skipped = set(session.get("skipped_questions", []))
    for q in _questions_for(session):
        if q["id"] not in answered and q["id"] not in skipped:
            return {k: q[k] for k in ("id", "section", "field", "prompt", "why")}
    return None


def _new_profile(profile_id: str, source: str) -> dict[str, Any]:
    return {"profile_id": profile_id, "schema_version": SCHEMA_VERSION, "profile_version": 1,
            "source": source, "source_prompt": None, "status": "draft", "concept": {}, "genre_setting": {},
            "art_direction": {}, "presentation": {}, "gameplay_loops": {}, "combat_conflict": {},
            "progression": {}, "world_simulation": {}, "narrative": {}, "ai_configuration": {},
            "technical_requirements": {}, "confirmed_decisions": [], "assumptions": [],
            "unresolved_questions": [], "decision_log": []}


def start_interview(root: Path, profile_id: str, session_id: str = "") -> dict[str, Any]:
    """Create a guided interview and its linked draft profile."""
    profile_id = _safe_id(profile_id)
    session_id = _safe_id(session_id or f"genesis_{uuid.uuid4().hex[:12]}")
    if _profile_path(root, profile_id).exists():
        raise FileExistsError(f"Game Genesis profile already exists: {profile_id}")
    if _session_path(root, session_id).exists():
        raise FileExistsError(f"Interview session already exists: {session_id}")
    profile = _new_profile(profile_id, "guided_interview")
    session = {"session_id": session_id, "profile_id": profile_id, "mode": "guided_interview",
               "status": "in_progress", "current_question_id": None, "answers": {},
               "skipped_questions": [], "custom_questions": [], "created_profile_version": 1}
    _write(_profile_path(root, profile_id), profile)
    _write(_session_path(root, session_id), session)
    return {"session": session, "profile": profile, "total_core_questions": len(QUESTIONS),
            "next_question": _next_question(session), "one_question_at_a_time": True}


def get_next_question(root: Path, session_id: str) -> dict[str, Any]:
    path = _session_path(root, session_id)
    if not path.exists():
        raise FileNotFoundError(f"Interview session not found: {session_id}")
    session = _read(path)
    question = _next_question(session)
    session["current_question_id"] = question["id"] if question else None
    if question is None:
        session["status"] = "ready_for_review"
    _write(path, session)
    return {"session_id": session_id, "status": session["status"], "question": question,
            "progress": {"answered": len(session.get("answers", {})),
                         "skipped": len(session.get("skipped_questions", [])),
                         "total": len(_questions_for(session))},
            "complete": question is None}


def answer_question(root: Path, session_id: str, question_id: str, answer: Any,
                    confidence: str = "confirmed", notes: str = "") -> dict[str, Any]:
    if confidence not in {"confirmed", "assumption"}:
        raise ValueError("confidence must be 'confirmed' or 'assumption'")
    sp = _session_path(root, session_id)
    if not sp.exists():
        raise FileNotFoundError(f"Interview session not found: {session_id}")
    session = _read(sp)
    q = _question_for(session, question_id)
    if q is None:
        raise ValueError(f"Unknown question: {question_id}")
    if answer is None or answer == "" or answer == [] or answer == {}:
        raise ValueError("Answer cannot be empty; use skip_question for unanswered items")
    if session.get("status") != "in_progress":
        raise ValueError("Interview is not accepting answers")
    # Allow the conversational orchestrator to submit an answer to a prior
    # question, but never silently overwrite a decision: use revise_decision.
    if question_id in session.get("answers", {}):
        raise ValueError("Question already answered; use revise_decision to change it")
    pp = _profile_path(root, session["profile_id"])
    profile = _read(pp)
    _set_nested(profile, q["section"], q["field"], answer)
    record = {"question_id": question_id, "section": q["section"], "field": q["field"],
              "answer": answer, "confidence": confidence, "notes": notes}
    session.setdefault("answers", {})[question_id] = record
    session["current_question_id"] = None
    profile["decision_log"].append({**record, "action": "answered"})
    if confidence == "confirmed":
        profile["confirmed_decisions"].append({"question_id": question_id, "section": q["section"], "field": q["field"], "value": answer})
    else:
        profile["assumptions"].append({"question_id": question_id, "section": q["section"], "field": q["field"], "value": answer, "notes": notes})
    _write(sp, session); _write(pp, profile)
    return {"saved": True, "question_id": question_id, "confidence": confidence,
            "progress": {"answered": len(session["answers"]), "skipped": len(session.get("skipped_questions", [])), "total": len(_questions_for(session))},
            "next_question": _next_question(session)}


def add_follow_up_question(root: Path, session_id: str, parent_question_id: str,
                           prompt: str, section: str, field: str, why: str = "") -> dict[str, Any]:
    """Add an AI-authored adaptive follow-up without changing the 20 core questions."""
    allowed_sections = {"concept", "genre_setting", "art_direction", "presentation", "gameplay_loops",
        "combat_conflict", "progression", "world_simulation", "narrative", "ai_configuration", "technical_requirements"}
    if section not in allowed_sections:
        raise ValueError(f"Unsupported profile section: {section}")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Follow-up prompt cannot be empty")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", str(field)):
        raise ValueError("Follow-up field must be a safe identifier")
    sp = _session_path(root, session_id)
    if not sp.exists():
        raise FileNotFoundError(f"Interview session not found: {session_id}")
    session = _read(sp)
    if _question_for(session, parent_question_id) is None:
        raise ValueError(f"Parent question not found: {parent_question_id}")
    follow_id = f"followup_{uuid.uuid4().hex[:10]}"
    question = {"id": follow_id, "section": section, "field": field, "prompt": prompt.strip(),
                "why": why, "parent_question_id": parent_question_id, "adaptive": True}
    session.setdefault("custom_questions", []).append(question)
    _write(sp, session)
    return {"added": True, "question": question, "next_question": _next_question(session),
            "adaptive_follow_up": True}


def skip_question(root: Path, session_id: str, question_id: str, reason: str = "") -> dict[str, Any]:
    sp = _session_path(root, session_id)
    if not sp.exists():
        raise FileNotFoundError(f"Interview session not found: {session_id}")
    session = _read(sp)
    if _question_for(session, question_id) is None:
        raise ValueError(f"Unknown question: {question_id}")
    if question_id in session.get("answers", {}):
        raise ValueError("Answered questions cannot be skipped; use revise_decision")
    if question_id not in session.setdefault("skipped_questions", []):
        session["skipped_questions"].append(question_id)
    session.setdefault("skip_reasons", {})[question_id] = reason
    session["current_question_id"] = None
    _write(sp, session)
    return {"skipped": True, "question_id": question_id, "next_question": _next_question(session)}


def revise_decision(root: Path, profile_id: str, question_id: str, value: Any,
                    reason: str = "") -> dict[str, Any]:
    q = next((x for x in QUESTIONS if x["id"] == question_id), None)
    pp = _profile_path(root, profile_id)
    if not pp.exists():
        raise FileNotFoundError(f"Profile not found: {profile_id}")
    profile = _read(pp)
    if q is None:
        prior = next((x for x in reversed(profile.get("decision_log", [])) if x.get("question_id") == question_id), None)
        if prior:
            q = {"id": question_id, "section": prior.get("section"), "field": prior.get("field")}
    if q is None or q.get("section") not in {"concept", "genre_setting", "art_direction", "presentation", "gameplay_loops", "combat_conflict", "progression", "world_simulation", "narrative", "ai_configuration", "technical_requirements"}:
        raise ValueError(f"Unknown question: {question_id}")
    old = _get_nested(profile, q["section"], q["field"])
    _set_nested(profile, q["section"], q["field"], value)
    profile["confirmed_decisions"] = [x for x in profile.get("confirmed_decisions", []) if x.get("question_id") != question_id]
    profile["assumptions"] = [x for x in profile.get("assumptions", []) if x.get("question_id") != question_id]
    profile["confirmed_decisions"].append({"question_id": question_id, "section": q["section"], "field": q["field"], "value": value})
    profile["decision_log"].append({"question_id": question_id, "section": q["section"], "field": q["field"],
                                    "previous_value": old, "value": value, "confidence": "confirmed",
                                    "action": "revised", "reason": reason})
    profile["profile_version"] = int(profile.get("profile_version", 1)) + 1
    profile["status"] = "draft"
    _write(pp, profile)
    return {"revised": True, "profile_id": profile_id, "profile_version": profile["profile_version"],
            "question_id": question_id, "previous_value": old, "value": value}


def get_profile(root: Path, profile_id: str) -> dict[str, Any]:
    pp = _profile_path(root, profile_id)
    if not pp.exists():
        raise FileNotFoundError(f"Profile not found: {profile_id}")
    return _read(pp)


def finalize_profile(root: Path, profile_id: str, allow_unresolved: bool = True) -> dict[str, Any]:
    pp = _profile_path(root, profile_id)
    if not pp.exists():
        raise FileNotFoundError(f"Profile not found: {profile_id}")
    profile = _read(pp)
    unresolved = []
    questions = list(QUESTIONS)
    sessions_dir = _base(root) / "sessions"
    if sessions_dir.exists():
        for session_path in sessions_dir.glob("*.json"):
            try:
                session = _read(session_path)
            except (OSError, ValueError):
                continue
            if session.get("profile_id") == profile_id:
                questions.extend(session.get("custom_questions", []))
    for q in questions:
        if _get_nested(profile, q["section"], q["field"]) is None:
            unresolved.append({"question_id": q["id"], "section": q["section"], "field": q["field"], "prompt": q["prompt"]})
    profile["unresolved_questions"] = unresolved
    if unresolved and not allow_unresolved:
        return {"finalized": False, "reason": "unresolved_questions", "unresolved_questions": unresolved}
    profile["status"] = "ready_for_gm_review"
    _write(pp, profile)
    return {"finalized": True, "profile": profile, "unresolved_count": len(unresolved),
            "assumption_count": len(profile.get("assumptions", [])), "gm_approval_required": True,
            "generation_authorized": False, "existing_content_modified": False}


def start_from_prompt(root: Path, profile_id: str, initial_prompt: str,
                      parsed_profile: dict[str, Any], session_id: str = "") -> dict[str, Any]:
    """Seed the same profile schema from an AI-parsed prompt, then ask gaps.

    parsed_profile is structured interpretation supplied by the calling AI;
    this deterministic module does not pretend to parse natural language.
    """
    profile_id = _safe_id(profile_id)
    session_id = _safe_id(session_id or f"genesis_{uuid.uuid4().hex[:12]}")
    if not isinstance(initial_prompt, str) or not initial_prompt.strip():
        raise ValueError("initial_prompt cannot be empty")
    if not isinstance(parsed_profile, dict):
        raise ValueError("parsed_profile must be an object")
    if _profile_path(root, profile_id).exists():
        raise FileExistsError(f"Game Genesis profile already exists: {profile_id}")
    if _session_path(root, session_id).exists():
        raise FileExistsError(f"Interview session already exists: {session_id}")
    profile = _new_profile(profile_id, "prompt_to_game")
    for section in ("concept", "genre_setting", "art_direction", "presentation", "gameplay_loops",
                    "combat_conflict", "progression", "world_simulation", "narrative", "ai_configuration", "technical_requirements"):
        value = parsed_profile.get(section, {})
        if value and not isinstance(value, dict):
            raise ValueError(f"parsed_profile.{section} must be an object")
        profile[section].update(value or {})
    profile["source_prompt"] = initial_prompt.strip()
    profile["confirmed_decisions"] = list(parsed_profile.get("confirmed_decisions", []))
    profile["assumptions"] = list(parsed_profile.get("assumptions", []))
    missing = []
    for q in QUESTIONS:
        value = _get_nested(profile, q["section"], q["field"])
        if value is not None:
            profile["decision_log"].append({"question_id": q["id"], "section": q["section"],
                "field": q["field"], "value": value, "confidence": "assumption", "action": "parsed_from_prompt"})
        else:
            missing.append(q["id"])
    session = {"session_id": session_id, "profile_id": profile_id, "mode": "prompt_to_game",
               "status": "in_progress", "current_question_id": None, "answers": {},
               "skipped_questions": [q["id"] for q in QUESTIONS if q["id"] not in missing],
               "custom_questions": [], "created_profile_version": 1}
    _write(_profile_path(root, profile_id), profile); _write(_session_path(root, session_id), session)
    return {"session": session, "profile": profile, "missing_question_count": len(missing),
            "next_question": _next_question(session), "one_question_at_a_time": True,
            "shared_profile_schema": True}
