# 造境台 Studio · 3D Game Agent Harness Architecture (v2)

A restrained, modern desktop 3D Game Creation Harness built on **Electron + React/Vite/Tailwind + Python FastAPI Sidecar + Godot 4.4.1**.

## Core Philosophy

1. **Agent-Native Desktop Studio (Not a Form CRUD App)**
   - Inspired by modern Agent Desktops (Cursor, T3 Code, Claude Desktop) and **affectUI**'s refined dark-first AI component language (implemented with open-source **Radix UI + Tailwind CSS v4 + Lucide Icons + Motion + Three.js**).
   - Single-screen desktop workspace:
     - **Left collapsible sidebar**: Projects list, quick New Project, Asset Library shortcut, compact Settings & Cost status pill.
     - **Center conversation stream**: Clean chat + collapsible `ToolTraceGroup` (shows `Skill Loaded`, `Asset Imported`, `File Written`, `Godot Built`, `Visual QA Checked`), inline compact `PitchApprovalCard` (only when confirming initial direction or Meshy credits — never a 20-field form), floating `Composer` with drag/paste reference image + `@asset` mention picker.
     - **Right resizable Workbench pane**: Live **3D Stage** (embedded Godot WebGL playable viewport with auto-reload + 1-click **Native Godot Playtest** + **Open in Godot Editor** + Version Git Rollback + Export Web/Source ZIP), plus tabbed views for **Asset & Character Library** (with 3D orbit viewer), **Project Files & Git Diff**, and **Build Logs**.
2. **Real Tool-Use Agent Loop + On-Demand Domain Skills**
   - Supports **OpenAI-compatible** (`/chat/completions`) and **Anthropic** (`/v1/messages`) tool-use APIs with configurable `base_url`, `api_key`, `model`.
   - Agent edits actual Godot 4.4.1 `.gd` / `.tscn` files inside each project's Git-tracked `work/` directory, loads domain skills from `skills/*/SKILL.md` on demand, imports normalized CC0 models from `assets_library/` (or generates custom hero models via Meshy v2), builds via sandboxed Godot 4.4.1 (`bwrap`), and verifies via headless Chromium screenshot + console checks.
3. **Curated CC0 3D Character & Asset Library + User Vault**
   - Standardized self-contained `.glb` models from **KayKit (CC0)** and **Quaternius (CC0)** with uniform studio-lit PNG thumbnails and structured `catalog.json` metadata.
   - User-uploaded `.glb` models and Meshy-generated models automatically persist into the User Asset Vault for reuse across projects.

## Directory Structure

```text
.
├── ARCHITECTURE.md
├── assets_library/
│   ├── catalog.json          # Curated CC0 assets manifest
│   ├── LICENSE-CC0.txt
│   ├── models/*.glb          # Self-contained GLB files
│   └── thumbnails/*.png      # Rendered 3D studio thumbnails
├── skills/
│   ├── index.json            # Registry of available skills
│   └── <skill-name>/SKILL.md # On-demand Godot 4.4 / Meshy / Game Feel skills
├── templates/
│   ├── godot-base/           # Minimal Godot 4.4.1 project scaffold (Compatibility, Web preset, CJK font)
│   └── starters/             # Playable KayKit-based starter templates (adventure, driving, space)
├── backend/                  # Python FastAPI sidecar (port 8741, preview server port 8742)
│   ├── __init__.py
│   ├── __main__.py
│   ├── config.py             # Settings (LLM protocol/base_url/api_key/model, meshy_key/limit)
│   ├── assets.py             # Built-in CC0 catalog + User Vault (search, upload, save, import)
│   ├── skills.py             # Skill registry & reader
│   ├── git_store.py          # Per-project Git repo (init, commit, versions, diff, rollback)
│   ├── godot_builder.py      # Godot 4.4.1 + bwrap import/export + Playwright verify + screenshot + native launch
│   ├── meshy.py              # Meshy v2 Image-to-3D & Text-to-3D client + credit ledger
│   ├── llm.py                # Unified OpenAI-compatible + Anthropic tool-use client (+ mock test driver)
│   ├── tools.py              # Sandboxed tool schemas & execution handlers
│   ├── agent.py              # Tool-use agent loop with SSE event streaming & pitch card approval
│   ├── projects.py           # Project persistence, starters, messages, cost tracking
│   └── server.py             # FastAPI REST + SSE + static preview/asset serving
├── desktop/                  # Electron + React 19 + TypeScript + Vite + Tailwind v4
│   ├── package.json
│   ├── electron/             # Main process + preload bridge
│   └── src/                  # Studio UI components
├── scripts/
│   ├── install-godot.sh
│   ├── fetch_assets.py
│   └── render_thumbnails.py
├── tests/
└── legacy/                   # Archived v0.1 web harness
```

## Backend API Contract (`http://127.0.0.1:8741`)

All errors return HTTP 4xx/5xx with `{"detail": "..."}`.

### System & Settings
- `GET /api/health` -> `{"ok": true, "version": "2.0.0", "preview_base": "http://127.0.0.1:8742"}`
- `GET /api/settings` -> redacted settings (`llm_protocol`, `llm_base_url`, `llm_model`, `has_llm_key`, `meshy_limit_credits`, `has_meshy_key`, `auto_approve_plan`, `theme`)
- `POST /api/settings` -> patch settings (secrets stored locally in `~/.local/share/zaojingtai-studio/settings.json` with `0600` perms, never echoed back)
- `POST /api/check` -> `{"godot": str, "template": str, "browser": str, "bwrap": bool, "llm_configured": bool, "meshy_configured": bool}`

### Skills & Asset Library
- `GET /api/skills` -> list of `{name, title, category, summary}`
- `GET /api/skills/{name}` -> `{name, title, content}`
- `GET /api/assets?q=&category=&theme=&source=` -> list of `AssetItem`:
  `{id, name, zh_name, category, theme, tags, source, file_url, thumbnail_url, license, animations, dimensions, description}`
- `POST /api/assets/upload` -> multipart or JSON base64 `.glb` upload into User Vault -> returns `AssetItem`
- `DELETE /api/assets/{asset_id}` -> deletes a user-uploaded vault asset
- `GET /api/assets/files/{path}` -> serves `.glb` models and `.png` thumbnails (with CORS headers for Three.js)
- `GET /api/starters` -> list of playable starter kits `{id, title, subtitle, theme, hero_asset_id, description, tags}`

### Projects & Git Versions
- `GET /api/projects` -> list of project summaries sorted by `updated_at` desc
- `POST /api/projects` -> `{title?, prompt?, starter_id?, reference_image_b64?, asset_ids?: []}` -> creates project (initializes `work/` from starter or `godot-base` + `git init` + initial commit)
- `GET /api/projects/{id}` -> full `ProjectState`:
  `{id, title, created_at, updated_at, status, running, pending_approval, messages, versions, current_version, preview_url, screenshot_url, cost, files, workdir, last_build}`
- `DELETE /api/projects/{id}` -> deletes project
- `GET /api/projects/{id}/files` -> file tree of `work/`
- `GET /api/projects/{id}/file?path=main.gd` -> `{path, content}`
- `GET /api/projects/{id}/diff?commit=<sha>` -> `{commit, diff}`
- `POST /api/projects/{id}/rollback` -> `{commit: str}` -> restores `work/` to commit, creates rollback commit, triggers rebuild
- `POST /api/projects/{id}/build` -> manually rebuilds `work/` (e.g. after editing in Godot)
- `POST /api/projects/{id}/native-play` -> launches local desktop Godot player directly on `work/`
- `POST /api/projects/{id}/open-godot` -> opens `work/project.godot` in Godot Editor
- `POST /api/projects/{id}/open-folder` -> opens `work/` in system file manager
- `GET /api/projects/{id}/export/source.zip` -> downloadable Godot source ZIP
- `GET /api/projects/{id}/export/web.zip` -> downloadable standalone WebGL ZIP
- `GET /api/projects/{id}/media/{filename}` -> serves project reference images & build screenshots

### Agent Conversation & SSE Stream
- `POST /api/projects/{id}/chat` -> `{message: str, image_b64?: str, asset_ids?: [str]}` -> starts background agent run, returns `{"run_id": str}`
- `POST /api/projects/{id}/approve` -> `{approved: bool, feedback?: str, selected_flavor?: str}` -> resumes a paused `PitchApprovalCard`
- `POST /api/projects/{id}/stop` -> cancels active agent run cleanly
- `GET /api/projects/{id}/events` -> Server-Sent Events (`text/event-stream`), emits JSON payloads with `type`:
  - `run_start` `{run_id}`
  - `status` `{stage}`
  - `assistant_delta` `{text}`
  - `tool_start` `{id, name, args, label}`
  - `tool_end` `{id, name, ok, summary, duration_ms, data?}`
  - `pitch_card` `{title, pitch, hero, kit, flavors, estimated_credits, requires_approval}`
  - `build_update` `{ok, web_ready, preview_url, screenshot_url, errors, version}`
  - `cost_update` `{llm_tokens, llm_usd_est, meshy_credits}`
  - `run_done` `{status, message}`
  - `error` `{detail}`

## Preview Server (`http://127.0.0.1:8742`)
Serves isolated Godot WebGL exports under `/<project_id>/<version>/index.html` with strict CSP + `Cross-Origin-Resource-Policy` safe headers and clean iframe embedding.
