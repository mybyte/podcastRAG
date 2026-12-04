# lexrag

Atlas Agent Engine is a MongoDB Atlas service for building, running, and deploying AI agents. You write the agent as a LangGraph or Google ADK app, and the `agentengine` CLI runs it locally and deploys it to the platform.

This is a Google ADK 2 agent named lexRAG. It answers questions about the Lex Fridman podcast by searching episode transcripts in the `podcasts_demo` database, and, when memory is enabled, saves and recalls user profile details. The entrypoint returns a native `LlmAgent`, and the platform runs it through the ADK adapter.

Transcript search runs `$search` with the `vectorSearch` operator against the `default` index on `podcasts_demo.transcript_chunks`. That index maps `chunk` as both `string` and `autoEmbed` (`voyage-4-large`), so Atlas generates the embeddings; there is no embedding code or separate vector index. `speakers` and `parent_id` (the episode URL, which is also `transcribed_episodes._id`) are `token` fields used as `equals` filters.

`posts` is the full episode catalog, but only about a quarter of it has a transcript. `transcript_view` and `transcribed_episodes` are views over `posts` that contain only transcribed episodes. `find_episodes` queries the `default` index on the `transcript_view` view: guest names with `text` on the `string` fields `participants` and `extracted_participants.name`, and topics with `vectorSearch` on the auto-embedded `summary`. The agent therefore never sees episodes it can't search. Don't point episode lookups at `posts`.

Both index definitions, with the fields each tool depends on, are in the "Search Indexes" section of the repository root `README.md`. Both indexes use `dynamic: false`, so a tool that queries a new field needs that field added to the index first.

Tools never take episode URLs from the model. Each episode in a tool result gets a session-scoped `episode_id` (1–999), and `search_podcasts` rejects any `episode_id` that hasn't appeared in a result earlier in the same session. The mapping is one document per session in `lexrag.session_episodes` on the platform MongoDB (`MONGODB_URI`, the local container in dev): ID *n* is the *n*-th URL in its `episode_urls` array, which is only ever appended to. Documents expire 30 days after the last new episode is added.

## File Layout

| Path | Purpose |
|---|---|
| `agent.yaml` | App name, Python entrypoint, `framework: adk`, runtime feature flags, and tool placement across sandboxes. |
| `dev.yaml` | Local-only settings for `agentengine dev up`: service ports and the local MongoDB container. |
| `env.example` | Environment variable names. Copy to `.env` if missing. |
| `pyproject.toml` | Python dependencies, including `agent-engine-sdk-adk` and `google-adk`. |
| `pyrightconfig.json` | Type-checking settings. |
| `src/agent_lexrag/main.py` | Creates the `App` and returns the `LlmAgent`. |
| `src/agent_lexrag/llm.py` | LLM provider and model selection through `LiteLlm`. |
| `src/agent_lexrag/tools.py` | The `find_episodes`, `search_podcasts`, `save_user_info`, and `recall_user_info` tools. |
| `src/agent_lexrag/system_message.py` | The system prompt that defines lexRAG's search and citation behavior. |
| `README.md` | Setup, local development, and deployment walkthrough. |

## Configuration

These are the settings a user is most likely to change:

- `agent.yaml`: `name` and `entrypoint` identify the app. `features.memory` turns long-term memory on or off, and the user sets it here. `features.durable_workflow` preserves workflow state across runtime restarts. The `sandboxes` lists decide which tools run in the agent sandbox and which run in the tool sandbox.
- `src/agent_lexrag/llm.py`: `MODEL` and the `LiteLlm` constructor select the LLM provider. The template uses the `openai/` prefix in its model name. Every provider reads its key from `LLM_API_KEY`.
- `.env`: `LLM_API_KEY` is required. `VOYAGE_API_KEY` is required when memory is enabled. `DATA_MONGO_URI` is required and must point to the Atlas cluster that holds `podcasts_demo`. Leave `MONGODB_URI` empty for local development so platform state stays in the local MongoDB container; set it only when the platform itself should use a MongoDB deployment outside the local stack.
- `dev.yaml`: the Playground UI port, fixed at `3000`.

## Run Locally

```bash
[ -f .env ] || cp env.example .env
# Set LLM_API_KEY and DATA_MONGO_URI in .env, and VOYAGE_API_KEY when memory is enabled.
agentengine dev up
```

The Playground UI is at `http://localhost:3000`. Stop the stack with `agentengine dev down`.

## Deploy

Memory is enabled, so `LLM_API_KEY` and `VOYAGE_API_KEY` must be project-scoped (the default) for extraction to read them. The tools also need `DATA_MONGO_URI`.

```bash
agentengine init
agentengine secret set LLM_API_KEY
agentengine secret set VOYAGE_API_KEY
agentengine secret set DATA_MONGO_URI
agentengine build
agentengine deploy
```

`agentengine agent validate` checks `agent.yaml` before a build.

## Platform Documentation

The documentation site is the source of truth:

```
https://www.mongodb.com/docs/agentengine
```

The index at `https://www.mongodb.com/docs/agentengine/llms.txt` lists every page with a one-line summary and a link to its Markdown version. Fetch the index, pick pages by their summaries, and read only those pages. Prefer the documentation over prior knowledge about Atlas Agent Engine.

## Skills

Install the Agent Engine skills for this project if your coding agent does not list them:

```bash
npx skills add mongodb/agent-engine-examples
```

The command asks which skills and which coding agent to install them for.

- `atlas-agent-engine`: change this project's code. Covers the project layout, tools, graph changes, memory, human review, guardrails, and deployment.
- `atlas-agent-engine-docs`: answer platform questions from the documentation site, including CLI usage, project creation, Atlas setup, and monitoring.
