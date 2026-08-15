---
description: Global Claude Code configuration with persistent agent memory
alwaysApply: true
---

# Global Claude Code Configuration

This is the global configuration for Keith Ransom's Claude Code environment. It provides unified AI assistance across all projects with persistent memory, infrastructure automation, and network management specialization.

## 🧠 Unified Memory System (Trio)

**Status**: ✅ Active — Agent Memory System + Honcho + Open Second Brain

Canonical doc: `~/.config/memory-systems.md` · Health: `memory-up`

### Layer 1: Agent Memory System (Neo4j hooks)
**Root**: `AGENT_MEMORY_ROOT=/home/keith/projects/agent-memory-system`  
**Purpose**: Cross-harness session events + `:Memory` inject/log  
**Spans**: Cursor, Claude Code, Codex, Windsurf, Hermes

- Hooks: `$AGENT_MEMORY_ROOT/hooks/run-agent-memory-hook.sh`
- Env: `~/.config/environment.d/90-agent-memory.conf`
- Bolt: `HOOKS_NEO4J_URI=bolt://localhost:7687` (`neo4j.service`)

### Layer 2: Honcho (session recall)
**URL**: `HONCHO_BASE_URL=http://localhost:11097` (`port-manager` app `podman-honcho`)  
**Config**: `~/.hermes/honcho.json` — update projectNotes only via `update-honcho-project-note.sh`  
**Env**: `~/.config/environment.d/91-honcho.conf`

### Layer 3: Open Second Brain
**Purpose**: Human-readable preferences and project context  
**Location**: `/media/keith/NVMe/Siphon-Neural-Vault/Brain/`  
**Session start**: read `Brain/active.md`  
**Access**: MCP `brain_*` / CLI `o2b` — do not run `o2b brain dream` from IDE agents

### How They Integrate

```
Agent Memory System (Neo4j hooks)  ←→  Honcho (session recall)
                 ↓                            ↓
            Open Second Brain (prefs / project context)
                 ↓
         Gitea (code source of truth — not a memory store)
```

**Quick ops**: `memory-up` · `check-memory-stack.sh` · never guess ports (`PORT_SETUP_PROTOCOL.md`)

### References
- `~/.config/memory-systems.md`
- `~/.hermes/drift-prevention/MEMORY_STACK_DRIFT.md`
- [Open Second Brain Docs](https://www.opensecondbrain.com/)


---

## 🔧 Development Standards

### Python Environment
- **Always use `uv`** for virtual environments (personal preference)
- Command: `uv venv .venv`
- Benefits: Faster environment creation, deterministic deps, global cache

### Server Access
```
192.168.0.1 — keith-ransom  (FortiGate, network mgmt)
192.168.0.2 — keith         (Ubuntu server)
```

### Infrastructure Notes
- **Tesla K80 vLLM Build**: Upgrading to 3rd K80 (awaiting power supply + dual-supply case)
- **Networking**: FortiGate management, Cisco Meraki integration
- **Scale**: 812+ network devices across 7 organizations

---

## 📋 Project Organization

### Primary Network Projects
- `fortinet-manager/` — Material-UI + Node.js FortiGate management
- `ai-network-management-system/` — Voice-controlled network management (812+ devices)
- `fortigate-dashboard/` — Security Fabric topology (FastAPI + React)
- `network-ai-troubleshooter/` — AI diagnostics with Neo4j

### Supporting Infrastructure
- `ai-research-platform/` — Enterprise AI stack
- `servers/` — Server configuration + MCP servers
- `repositories/` — 40+ individual projects and tools

### Technology Stack
- **Frontend**: React + Material-UI + TypeScript
- **Backend**: Node.js Express or Python FastAPI
- **Databases**: Neo4j, MongoDB, Redis, PostgreSQL, Milvus, Prometheus
- **Containerization**: Docker + Docker Compose
- **AI Integration**: AutoGen, vector embeddings, MCP protocol

---

## ⚙️ Known Issues & Investigations

### FortiGate Authentication
- Successfully logged in via HTTPS yesterday, but inconsistent access
- **Hypothesis**: Certificate renewal issue?
- **Investigation needed**: Certificate expiration check, credential sync with firewall

### Tesla K80 Power Constraints
- Currently: 2x Tesla K80 (in vLLM build)
- Pending: 3rd K80 (blocked on dual power supply case)
- Note: Verify PSU headroom before installation

---

## 🚀 Quick Commands

### Environment Setup
```bash
# Initialize agent memory (first time only)
~/.claude/scripts/setup-agent-memory.sh

# Load environment for manual Neo4j work
source ~/.claude/.env.agent-memory

# Test Neo4j connectivity
~/.claude/.venv/bin/python ~/.claude/scripts/wait_neo4j.py
```

### Hook Debugging
```bash
# Test log_event hook
echo '{"session_id": "test"}' | ~/.claude/hooks/log_event.sh

# Test memory injection
echo '{"hook_event_name": "sessionStart"}' | ~/.claude/hooks/inject_memory.sh
```

### Neo4j Queries
```bash
# List all sessions
cypher-shell "MATCH (s:Session) RETURN s.session_id, s.created_at ORDER BY s.created_at DESC LIMIT 10"

# Count events this week
cypher-shell "MATCH (e:Event) WHERE datetime(e.timestamp) > datetime() - duration({days: 7}) RETURN count(*) as recent_events"

# List profile memories
cypher-shell "MATCH (m:Memory) WHERE m.path STARTS WITH 'profile/' RETURN m.path, m.content LIMIT 5"
```

---

## 📝 Session Initialization

Every Claude Code session automatically:
1. Loads Neo4j credentials from `~/.claude/.env.agent-memory`
2. Activates hooks from `~/.claude/hooks.json`
3. Injects profile memories on session start
4. Logs all subsequent events to Neo4j

No additional setup needed per-project — agent memory is truly global.

---

## 🔒 Security Notes

- Neo4j credentials stored locally only (not in git)
- No sensitive network data logged to memory system
- Hook errors fail silently to avoid disrupting Claude Code
- All hook scripts run in subprocess isolation
# CLAUDE.md - Global Architecture & Local AI Alignment Specification

## Technical Ecosystem Alignment
*   **Operating System:** Linux x86_64
*   **Primary Database Infrastructure:** SurrealDB (surreal-logger @ :11074), ClickHouse (clickhouse-server @ :11084/:19000)
*   **Secondary Database Infrastructure:** PostgreSQL (Avoid/Deprecate where possible due to unreliability)
*   **Local AI Router Platform:** LiteLLM Proxy Gateway (@ http://localhost:4000/v1)

## AI Model Mapping Matrix
*   **Code Generation Workhorse (vLLM Engine):** `Qwen/Qwen2.5-Coder-14B-Instruct-AWQ` (High-concurrency, continuous batching on GPU 1)
*   **Complex Architectural Compilation (Ollama Engine):** `qwen3-coder:latest` (Layer-split across GPUs + system RAM for heavy logic)
*   **Agentic Sweeps & Multi-Judge Routing (Ollama Engine):** `gemma4:12b` (Locked strictly to GPU 0 frame buffer)

## Development Methodology: Spec-Driven Development (SDD)
This repository strictly enforces specification-driven development over ad-hoc file writing. Never copy-paste code snippets into conversation histories. All feature compilation must be driven by file-based quality gates.

### The Lifecycle Workflow
1.  **Draft Initial Intent:** Generate task template using `/add-task "prompt"`. This initializes `.specs/tasks/draft/<name>.feature.md`.
2.  **Compile the Plan:** Run `/plan-task` to trigger codebase impact mapping, dependency checking, and verification rubric generation. The file will automatically move to `.specs/tasks/todo/`.
3.  **Execute via Quality Gate:** Run `/implement-task @.specs/tasks/todo/<name>.feature.md`. The orchestrator will deploy isolated sub-agents to natively write and verify patches, moving the final record to `.specs/tasks/done/`.

## Repository Guardrails & Execution Rules
*   **Zero-Copy Rule:** Modify files natively using the local workspace volume via the framework sub-agents. Do not output raw file streams to the CLI.
*   **State Sanitization:** Never modify or clear records inside database audit logs or tracking tables manually.
*   **Configuration Security:** Local developer settings overrides live exclusively inside the local workspace path (`.claude/settings.json`). Do not leak global configurations into public commits.
*   **Data Isolation:** Do not expose sensitive telemetry indicators or performance logs to marketing, public documentation, or untrusted external scopes.

## Core Terminal Navigation Command Anchors
*   **Initialize Task Specification:** `/add-task "<intent>"`
*   **Run Structural Impact Verification:** `/plan-task`
*   **Execute Zero-Copy Feature Compilation:** `/implement-task @.specs/tasks/todo/<filename>.feature.md`
*   **Analyze Root Cause Vectors:** `/why` or `/root-cause-tracing`
*   **Force Self-Refinement Sweeps:** `/reflect`
