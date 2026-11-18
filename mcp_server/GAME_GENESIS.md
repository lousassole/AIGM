# Game Genesis Intake

Game Genesis is the project's starting-point specification workflow. It records the intended experience before downstream content generation begins.

## Guided interview workflow

1. `genesis_start_interview(profile_id)` creates a draft profile and interview session and returns the first question.
2. Present that question conversationally. Ask one core question at a time; let the user answer naturally.
3. If the answer is ambiguous or opens an important design branch, use `genesis_add_follow_up_question` to insert a focused clarification immediately after its parent.
4. Record the response with `genesis_answer_question`. Use `confidence="confirmed"` for explicit decisions and `confidence="assumption"` when the AI/user is treating an interpretation as provisional.
5. Use `genesis_skip_question` when the user wants to defer a topic. Do not invent an answer to fill a gap.
6. Continue with `genesis_get_next_question` until no questions remain.
7. Review the full result with `genesis_get_profile`. Resolve inconsistencies in conversation and revise choices with `genesis_revise_decision`.
8. Call `genesis_finalize_profile` to produce a GM-review-ready profile. The profile may retain unresolved items if `allow_unresolved=true`.

The 20 core topics are premise, player role, genre, setting, tone, art style, visual complexity, palette/atmosphere, camera, presentation mode, primary gameplay loop, secondary loops, conflict model, challenge/failure, progression, world simulation, factions/relationships, narrative structure, player freedom, and agents/World Director behavior.

## Prompt-to-Game workflow

The calling AI interprets the user's initial freeform prompt and supplies `parsed_profile` using the same section names as the saved profile. `genesis_start_from_prompt` stores that structured interpretation and asks only unanswered core topics. This module does not claim to parse natural language by itself; language understanding belongs to the AI orchestrator.

## Profile sections

- `concept`
- `genre_setting`
- `art_direction`
- `presentation`
- `gameplay_loops`
- `combat_conflict`
- `progression`
- `world_simulation`
- `narrative`
- `ai_configuration`
- `technical_requirements`

Every profile also includes `confirmed_decisions`, `assumptions`, `unresolved_questions`, and an append-only `decision_log`. Revising a decision increments `profile_version` and records the previous and new values.

## Safety and authority boundary

A finalized profile is a design specification, not permission to generate a complete game. No scenes, assets, scripts, entities, packages, or world state are created or overwritten by this workflow. The human GM reviews and approves the profile before any downstream generation system acts on it.
