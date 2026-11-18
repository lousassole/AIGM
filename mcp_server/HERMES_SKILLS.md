# Hermes Skill Ecosystem Integration

The Game Master exposes a curated import catalog based on the official Hermes Agent optional-skills catalog. It focuses on game creation, worldbuilding, creative production, local AI, MCP development, research, and maintaining the Game Master itself. It excludes unrelated personal-account, health, finance/trading, smart-home, and consumer workflows.

## Curated upstream skills (52)

| Area | Skills |
|---|---|
| Creative production | `comfyui`, `dream-loop`, `heartmula`, `hyperframes`, `pixel-art`, `draw-your-font`, `concept-diagrams`, `excalidraw`, `creative-ideation`, `baoyu-comic`, `ai-presenter-video`, `kanban-video-orchestrator`, `tldraw-offline`, `baoyu-article-illustrator`, `brag`, `brag-slim`, `ip-as-logo`, `mono-color`, `system-atlas`, `meme-generation` |
| Local AI and operations | `llama-cpp`, `serving-llms-vllm`, `inference-sh-cli`, `docker-management`, `setup-wizard-generator` |
| MCP development | `fastmcp`, `mcporter` |
| Model/RAG/vision | `chroma`, `dspy`, `evaluating-llms-harness`, `segment-anything-model`, `faiss`, `accelerate`, `peft`, `flash-attention`, `axolotl`, `unsloth`, `obliteratus` |
| Audio and research | `songsee`, `gif-search`, `jupyter-notebook`, `qmd`, `llm-wiki`, `rss-feeds`, `blogwatcher` |
| Software engineering | `ast-grep`, `code-wiki`, `grill-me`, `hermes-agent-skill-authoring`, `subagent-driven-development`, `rest-graphql-debug`, `python-debugpy` |

`obliteratus` is optional model research, not a default dependency. Fine-tuning, model modification, and inference workflows can have substantial hardware, licensing, and security implications.

## Recommended bundles

- **Game Art Studio:** ComfyUI, pixel art, Dream Loop, segmentation, font creation, music, and video.
- **Worldbuilding Studio:** creative ideation, comics, diagrams, Excalidraw, LLM Wiki, and QMD.
- **Local AI Lab:** llama.cpp, vLLM, Chroma, DSPy, model evaluation, and Docker.
- **GM Development Toolkit:** FastMCP, mcporter, AST-grep, code wiki, design interviews, API debugging, Python debugging, and skill authoring.

Bundles can be imported in one approved operation. Every imported skill remains individually disabled and retains its own license, instruction-content, and enablement gates.

## Import workflow

1. `skills_hermes_catalog` lists curated skills and recommended bundles.
2. `skills_hermes_preview` retrieves the upstream `SKILL.md` and top-level file inventory without installing anything.
3. `skills_hermes_import` or `skills_hermes_import_bundle` imports selected upstream content only after explicit `approve_untrusted=true`.
4. The importer resolves the upstream branch to a full commit SHA and pins all file fetches to that commit.
5. Original instructions and support files are preserved under `upstream/`. The root `SKILL.md` is a Game Master adapter notice that explains how Hermes-specific tools must be mapped to available GM tools; it does not claim the upstream skill is already fully ported.
6. Imports remain disabled until the GM records the exact license using `skills_review_license` and separately inspects/approves the instructions using `skills_review_content`.

The importer is restricted to curated paths in the official repository. It validates path segments, download host, symlinks, file counts, and file/total size limits. Scripts and installers are retained as inert files; importing, license acceptance, content approval, and enabling do not execute them. Any subprocess, custom node, external service, credential, or filesystem/network permission requires separate configuration and approval. An optional `GITHUB_TOKEN` environment variable is used only for GitHub API rate limits/authentication and is never stored in skill packages.

## MCP tools

- `skills_hermes_catalog`
- `skills_hermes_preview`
- `skills_hermes_import`
- `skills_hermes_import_bundle`
- `skills_review_license`
- `skills_review_content`

## Important distinction

This catalog does not claim every upstream skill is compatible with Godot. Some provide reusable creative procedures; others need Game Master-specific adaptation or external dependencies. The upstream source is preserved for attribution and review; the adapter entrypoint is the operational contract.

## Upstream references

- Repository: https://github.com/NousResearch/hermes-agent
- Skills system: https://github.com/NousResearch/hermes-agent/blob/main/website/docs/user-guide/features/skills.md
- Optional catalog: https://github.com/NousResearch/hermes-agent/blob/main/website/docs/reference/optional-skills-catalog.md
