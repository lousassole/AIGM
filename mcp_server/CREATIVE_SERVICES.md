# Multi-Model Creative Services

The Creative Services layer lets the Game Master route requests to external models and tools for image, texture, sprite, concept-art, 3D model, music, sound-effect, voice/audio, text-to-speech, and speech-transcription work.

## Architecture

```text
GM / AI Game Master
        |
        v
Creative Services MCP tools
        |
        +-- Capability catalog and provider registry
        +-- Persistent generation job queue and lifecycle
        +-- Trusted local provider adapter interface
        +-- Provider-neutral manual handoff adapter
        +-- Incoming artifact validation and GM review
        +-- Asset import + provenance sidecar
```

Providers advertise capabilities rather than being selected only by brand. The Game Master can choose a provider/model based on task requirements, configured preferences, output formats, and availability. Provider-specific adapters implement the local `ProviderAdapter.submit(provider, request, job_id)` contract and register through `creative_services.register_adapter`. Adapter code is trusted local integration code; downloaded community packages cannot register or execute adapters.

## Capabilities

- `image.generate`, `image.edit`, `image.texture`, `image.sprite`, `image.concept`
- `model.3d`
- `audio.music`, `audio.sfx`, `audio.voice`
- `voice.tts`, `speech.transcribe`

Each capability declares accepted output extensions. Add a new capability centrally when a new modality is supported.

## Provider setup and credentials

`creative_register_provider` saves provider metadata, supported capabilities, optional model IDs, adapter ID, and environment-variable *names* for credentials. It never accepts or stores secret values. Actual provider integrations should read credentials from the process environment or an OS secret manager and must not return them in job metadata or logs.

The included `manual_handoff` adapter does not call a provider API. It creates a provider-neutral handoff envelope that can be copied to an external service. A real vendor integration is added as a separately installed, reviewed local adapter; provider APIs are not assumed to be interchangeable.

## Job lifecycle

`queued -> submitted/running/awaiting_external_provider -> awaiting_review -> approved/rejected`

A job can also be cancelled before it reaches a terminal state. Provider-side cancellation is not implied by local cancellation.

1. Register a provider and its capabilities.
2. Create a job with prompt, optional negative prompt, model, parameters, input asset references, and output formats.
3. Submit through the provider adapter. The manual adapter returns a handoff package; real adapters can return provider job IDs and running states.
4. Place returned files under `godot_project/generated_resources/creative_services/incoming/` and complete the job with relative paths.
5. The validator checks path containment, symlinks, extension/capability match, and a 250 MiB per-file limit.
6. The GM explicitly approves or rejects. Approval copies files into `assets/images`, `assets/models`, or `assets/audio` and writes a `.provenance.json` sidecar.

Approval imports an asset into the project; it does not automatically attach it to an entity, activate community code, or load it into a running world.

## MCP tools

- `creative_list_capabilities`
- `creative_register_provider`
- `creative_list_providers`
- `creative_create_job`
- `creative_submit_job`
- `creative_get_job`
- `creative_list_jobs`
- `creative_complete_job`
- `creative_review_job`
- `creative_cancel_job`

## Provenance and rights

The provenance sidecar records the job, provider, adapter, capability, model ID, prompts, parameters, provider metadata, and approval timestamp. License status defaults to `not_verified`. The GM must check the selected provider/model's terms and the generated asset's rights before redistribution, Workshop publishing, or inclusion in a shared package. The framework does not infer that AI-generated content is automatically copyright-free or redistributable.

## Current boundary

This release establishes the provider registry, job lifecycle, trusted adapter interface, manual handoff, validation, GM review, and provenance. It does not ship live vendor API clients, credential vaulting, automatic polling/webhooks, billing/quota controls, or a Godot editor UI for browsing job queues. Those are follow-on adapter and UX tasks.
