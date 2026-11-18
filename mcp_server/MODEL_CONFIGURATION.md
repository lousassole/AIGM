# User-Controlled Model Configuration

The Game Master does not require one fixed AI vendor. Users can register their own local or hosted OpenAI-compatible endpoints, list the model IDs available there, and assign a model independently to reasoning, World Director, agent dialogue, image, 3D, audio, TTS, and transcription capabilities.

## Bring Your Own Model

Use `models_register_endpoint` with one of:

- `local_openai_compatible`: local loopback endpoint (for example, an Ollama-compatible server).
- `hosted_openai_compatible`: a hosted endpoint the user controls or has permission to use.
- `custom_adapter`: a future trusted local adapter integration.

Credentials are referenced by environment-variable name only. Secret values are not persisted. The endpoint registration step does not test connectivity or send prompts. Set each capability route explicitly with `models_set_capability_route`.

## Recommended local model setup

A distribution may publish a recommended local-model setup manifest, including an immutable revision, HTTPS download URL, pinned SHA-256, license name and URL, runtime, and size. `models_create_local_setup_plan` stores this as a reviewable plan. `models_review_local_setup_plan` records explicit license acceptance and install confirmation.

**Current boundary:** this version does not download model weights, install runtimes, or execute model code. Approval prepares a handoff for a future trusted installer. That installer must verify the checksum, source, license, disk/RAM/VRAM requirements, and runtime compatibility before downloading. A model must never be fetched from an unverified or mutable URL without a pinned digest.

The project can recommend a model, but it must not silently download multi-gigabyte weights or accept a license on the user's behalf. Users may choose models with different moderation and content policies, subject to applicable law, model licenses, service terms, and the project's safety requirements.
