"""Curated Hermes Agent optional skills relevant to game creation and GM development."""
REPOSITORY = "NousResearch/hermes-agent"
BRANCH = "main"
SKILLS = [
("creative","comfyui","Generate images, video, and audio through diffusion workflows.","core"),
("creative","dream-loop","Iterative concept-art-to-3D-scene creation workflow.","high"),
("creative","heartmula","Generate music from lyrics and style tags.","high"),
("creative","hyperframes","Render video from HTML compositions.","high"),
("creative","pixel-art","Pixel art production with era-specific palettes.","core"),
("creative","draw-your-font","Create installable fonts from handwriting references.","medium"),
("creative","concept-diagrams","Create clear SVG diagrams for systems and documentation.","medium"),
("creative","excalidraw","Create editable hand-drawn architecture and flow diagrams.","medium"),
("creative","creative-ideation","Structured creative ideation methods.","core"),
("creative","baoyu-comic","Create sequential educational and narrative comics.","medium"),
("creative","ai-presenter-video","Create presenter videos from scripts and images.","medium"),
("creative","kanban-video-orchestrator","Coordinate multi-stage video production pipelines.","medium"),
("creative","tldraw-offline","Create and manipulate visual boards and diagrams offline.","medium"),
("creative","baoyu-article-illustrator","Create consistent illustrations for articles and narrative documentation.","medium"),
("creative","brag","Create project launch videos using a maintained video pipeline.","medium"),
("creative","brag-slim","Create lightweight project showcase videos.","medium"),
("creative","ip-as-logo","Design compact mascots and icon marks for game identity.","medium"),
("creative","mono-color","Create one- and two-ink poster-style graphics.","medium"),
("creative","system-atlas","Build explorable isometric architecture and system atlases.","medium"),
("creative","meme-generation","Generate template-based PNG memes and reaction assets.","optional"),
("devops","docker-management","Manage Docker containers, images, volumes, and Compose stacks.","high"),
("devops","inference-sh-cli","Run hosted image, video, and language-model applications.","medium"),
("devops","setup-wizard-generator","Generate guided setup wizards for local tools.","high"),
("mcp","fastmcp","Build, test, and deploy Python MCP servers.","core"),
("mcp","mcporter","Discover, authenticate, and call MCP servers and tools.","high"),
("mlops","llama-cpp","Run local GGUF models and discover models from Hugging Face.","core"),
("mlops","serving-llms-vllm","Serve local language models with high-throughput inference.","medium"),
("mlops","chroma","Vector database patterns for retrieval-augmented generation.","high"),
("mlops","dspy","Build and optimize declarative language-model programs and RAG.","medium"),
("mlops","evaluating-llms-harness","Benchmark language models on repeatable evaluation suites.","high"),
("mlops","segment-anything-model","Segment images using point and box prompts.","high"),
("mlops","faiss","Build high-performance vector similarity search indexes.","medium"),
("mlops","accelerate","Run PyTorch workloads across available accelerators.","medium"),
("mlops","peft","Fine-tune models efficiently with parameter-efficient methods.","medium"),
("mlops","flash-attention","Optimize attention kernels for supported model workloads.","optional"),
("mlops","axolotl","Fine-tune language models using LoRA, DPO, and related methods.","medium"),
("mlops","unsloth","Efficient LoRA and QLoRA fine-tuning workflows.","medium"),
("mlops","obliteratus","Research workflow for modifying refusal behavior in language models.","optional"),
("media","songsee","Generate audio spectrograms and acoustic feature visualizations.","medium"),
("media","gif-search","Search and retrieve GIF references for visual prototyping.","optional"),
("data-science","jupyter-notebook","Run iterative Python notebooks for analysis and prototyping.","medium"),
("research","qmd","Hybrid local search over notes, design documents, and transcripts.","high"),
("research","llm-wiki","Build and query an interlinked Markdown knowledge base.","high"),
("research","rss-feeds","Read and discover RSS, Atom, and JSON feeds.","medium"),
("research","blogwatcher","Monitor blogs and RSS feeds for updates.","medium"),
("software-development","ast-grep","Perform AST-aware code search and structural rewrites.","high"),
("software-development","code-wiki","Generate codebase documentation and architecture diagrams.","high"),
("software-development","grill-me","Run adversarial design interviews before implementation.","high"),
("software-development","hermes-agent-skill-authoring","Author and structure reusable SKILL.md packages.","high"),
("software-development","subagent-driven-development","Coordinate implementation and review across delegated agents.","medium"),
("software-development","rest-graphql-debug","Debug REST and GraphQL APIs using schemas and reproducible requests.","high"),
("software-development","python-debugpy","Debug Python services using pdb and debugpy.","high"),
]
BUNDLES = [
{"bundle_id":"game-art-studio","name":"Game Art Studio","description":"Visual production, sprites, 3D concepts, segmentation, audio, and video.","skills":["hermes-comfyui","hermes-pixel-art","hermes-dream-loop","hermes-segment-anything-model","hermes-draw-your-font","hermes-heartmula","hermes-hyperframes"]},
{"bundle_id":"worldbuilding-studio","name":"Worldbuilding Studio","description":"Ideation, lore knowledge management, diagrams, and narrative presentation.","skills":["hermes-creative-ideation","hermes-baoyu-comic","hermes-concept-diagrams","hermes-excalidraw","hermes-llm-wiki","hermes-qmd"]},
{"bundle_id":"local-ai-lab","name":"Local AI Lab","description":"Local inference, retrieval, evaluation, and model experimentation.","skills":["hermes-llama-cpp","hermes-serving-llms-vllm","hermes-chroma","hermes-dspy","hermes-evaluating-llms-harness","hermes-docker-management"]},
{"bundle_id":"gm-development-toolkit","name":"GM Development Toolkit","description":"MCP, codebase exploration, debugging, and implementation workflows.","skills":["hermes-fastmcp","hermes-mcporter","hermes-ast-grep","hermes-code-wiki","hermes-grill-me","hermes-rest-graphql-debug","hermes-python-debugpy","hermes-hermes-agent-skill-authoring"]},
]

def catalog():
    entries=[]
    for category,slug,description,relevance in SKILLS:
        path=f"optional-skills/{category}/{slug}"
        entries.append({"skill_id":f"hermes-{slug}","upstream_name":slug,"category":category,"description":description,"game_master_relevance":relevance,"repository":REPOSITORY,"branch":BRANCH,"upstream_path":path,"source_url":f"https://github.com/{REPOSITORY}/tree/{BRANCH}/{path}","installable":True,"license_status":"must_review_per_skill"})
    return {"repository":REPOSITORY,"branch":BRANCH,"catalog_source":f"https://github.com/{REPOSITORY}/blob/{BRANCH}/website/docs/reference/optional-skills-catalog.md","count":len(entries),"skills":entries,"recommended_bundles":BUNDLES}
