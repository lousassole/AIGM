# Community Content Packages — v1 foundation

The first Community Content Manager milestone is platform-independent. It creates and validates portable `.gmpackage` archives, installs them locally as inactive/untrusted content, indexes installed packages, reports dependency status, and protects dependencies during uninstall. Steam Workshop is not yet connected.

## Package layout

A `.gmpackage` is a ZIP archive containing `gm_package.json` plus the declared content files. The manifest records:

- `package_format_version`, `package_id`, `version`, title, description, author
- categories and tags
- Godot/framework compatibility declarations
- dependencies (`package_id` plus an exact version or `*`)
- license/attribution metadata, preview references, changelog
- file paths, byte sizes, and SHA-256 hashes
- trust metadata; packages are untrusted by default

Paths are project-relative POSIX paths. The manifest is authoritative: every archive file must be declared, and every declared file must exist and match its hash.

## MCP operations

| Tool | Purpose |
|---|---|
| `workshop_create_package` | Build a package from selected project-relative files |
| `workshop_validate_package` | Validate archive structure, paths, hashes, JSON, and size limits |
| `workshop_install` | Install locally into `content/community_packages/<id>/<version>` |
| `workshop_list_installed` | List installed packages and trust/activation state |
| `workshop_search` | Search the local catalog by text, category, and tags |
| `workshop_get_dependencies` | Report whether declared dependencies are installed |
| `workshop_uninstall` | Remove a version unless another installed package depends on it |

Package paths supplied to MCP tools are relative to the Godot project root. Package creation writes to `exports/community_packages/`.

## Safety model

- Reject path traversal, absolute paths, duplicate entries, symbolic links, undeclared files, missing files, invalid hashes, invalid JSON, and oversized archives/files.
- Source files must resolve inside the project root.
- Installation validates first, extracts into a staging directory, then atomically moves the completed package into the local package store.
- Installed content is inactive and untrusted by default. Installing never executes GDScript, Python, shell scripts, native libraries, or other code.
- Scripts/native binaries are flagged in the validation report for review. Activation, sandboxing, scene/script inspection, and capability permissions are future work.
- Uninstall is blocked when another installed package declares a dependency on the selected package version.
- Package license metadata is preserved; the tool does not grant rights to redistribute source assets.

## Current limitations / next steps

Implemented locally: package validation and staging, trust and activation gating, semantic version constraints, curated collections with dependency resolution, and metadata-ranked recommendations.

Not implemented: remote discovery, Steam authentication, Workshop upload and subscription, asset import automation, embedding-based recommendations, and an executable-content sandbox. The activation flag is package-manager metadata and does not import content into a running world.

## Trust review and activation

Packages are installed as `untrusted` and inactive. Inspect before approval:

- `workshop_inspect_package(package_id, version="")` — returns package metadata, license, compatibility declarations, dependencies, file inventory, script/binary warnings, integrity checks, and current trust state.
- `workshop_set_package_trust_state(package_id, action, version="", reason="")` — explicit GM action. Supported actions:
  - `approve_activate`: rechecks installed-file hashes and JSON, requires all declared dependencies, then marks the package approved and active.
  - `disable`: turns off activation but preserves the approved trust state.
  - `quarantine`: turns off activation and marks the package quarantined.

Re-activating quarantined content requires an explicit `approve_activate` action. Trust history records the action and optional reason. The activation flag is currently package-manager metadata; it does not yet auto-import content into a running world. None of these actions execute scripts or binaries; approval only changes content trust/activation metadata. Executable community code remains unsupported until a separate sandbox/capability system exists.

## Curated collections (v18)
A curated collection is a versioned JSON manifest stored under `content/community_collections/`. It references package IDs and version constraints rather than copying package files. Each entry can be required or optional and can declare a role. Example: `examples/ashen_kingdom.collection.json`.

Supported package version constraints use semantic `X.Y.Z` versions with `*`, exact versions, `^X.Y.Z`, `~X.Y.Z`, and comma-separated comparisons such as `>=1.2.0,<2.0.0`. Resolution walks transitive package dependencies, detects missing packages, version conflicts, and cycles, and reports trust/activation eligibility. It selects the highest installed compatible version deterministically. The result is a review plan only: no download, install, activation, execution, or runtime import occurs.

MCP tools: `workshop_create_collection`, `workshop_list_collections`, `workshop_get_collection`, `workshop_resolve_collection`, and `workshop_compare_collection_update`. Update comparison is read-only and marks approval as required; it does not apply the proposed revision.


## Advisory content discovery (v20)
`workshop_recommend_content` ranks locally installed package manifests against a Game Genesis Profile and optional free-text query. It returns explainable matched tags/categories/terms, a bounded ranking score, dependency declarations, trust/activation state, and compatibility findings when project versions and supported components are provided. `workshop_explain_content_match` provides the same reasoning for one installed package.

This is deterministic metadata matching, not an LLM or semantic search service. It also ranks locally defined curated collections as bundles, using collection metadata and available installed member metadata. It does not search remote providers, download, install, activate, execute, or import packages. Untrusted/inactive packages are flagged and may be excluded. Recommendations are advisory only; the GM must inspect and approve content.
