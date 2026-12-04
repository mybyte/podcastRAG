# lexRAG

lexRAG is a research assistant for the Lex Fridman podcast. It answers questions from the episode transcripts rather than from the model's own recollection, and cites every claim with the episode title, the speaker, the time offset where the passage starts, and a link to the episode. When long-term memory is enabled, it also remembers profile details about each user, such as favorite guests or topics, and uses them to personalize answers.

It is an [Atlas Agent Engine](https://www.mongodb.com/docs/agentengine) project built on Google ADK 2. The agent lives in [`agents/lexrag/`](agents/lexrag/), and project-level settings, such as memory extraction, are in [`project-config.yaml`](project-config.yaml).

## How It Works

The podcast data is in the `podcasts_demo` database on MongoDB Atlas:

- `posts` is the full episode catalog. Only about a quarter of the episodes have a transcript.
- `transcript_view` and `transcribed_episodes` are views over `posts` that contain only transcribed episodes, so the agent never sees episodes it can't search.
- `transcript_chunks` holds the transcript passages, with their speakers and start times.

Search uses Atlas Search's `vectorSearch` operator against the `default` index. The index maps transcript chunks and episode summaries as `autoEmbed` fields (`voyage-4-large`), so Atlas generates the embeddings and the agent has no embedding code.

Tools never accept episode URLs from the model. Each episode in a tool result gets a short `episode_id` (1–999) that stays the same for the whole conversation, and `search_podcasts` rejects any ID that hasn't appeared in an earlier result. This stops the model from inventing episodes. The mapping is stored per session in `lexrag.session_episodes` on the platform MongoDB and expires 30 days after the session last saw a new episode.

## Tools

| Tool | What it does |
|---|---|
| `find_episodes` | Lists transcribed episodes, matching guest names by text and topics by meaning against episode summaries. With no arguments, it returns the most recent episodes. |
| `search_podcasts` | Finds the transcript passages closest in meaning to a query, optionally limited to one speaker or one episode. Each passage includes the episode title, URL, date, speakers, and start time. |
| `save_user_info` | Saves a fact about the user, such as their name or interests, to long-term memory. |
| `recall_user_info` | Retrieves what long-term memory holds about the current user. |

All four tools run in the tool sandbox, as configured in [`agents/lexrag/agent.yaml`](agents/lexrag/agent.yaml). The memory tools need `features.memory: true`, which is on in this project.

## Getting Started

You need the [`agentengine` CLI](https://www.mongodb.com/docs/agentengine) and an Atlas cluster that holds the `podcasts_demo` database.

```bash
cd agents/lexrag
[ -f .env ] || cp env.example .env
```

Fill in `.env`:

- `LLM_API_KEY`: the key for the LLM endpoint configured in `src/agent_lexrag/llm.py`.
- `DATA_MONGO_URI`: the connection string for the cluster that holds `podcasts_demo`.
- `VOYAGE_API_KEY`: required because memory is enabled.
- `MONGODB_URI`: leave empty for local development, so platform state stays in the local MongoDB container.

Then start the local stack and open the Playground at `http://localhost:3000`:

```bash
agentengine dev up
```

Stop it with `agentengine dev down`. For deployment, see [`agents/lexrag/README.md`](agents/lexrag/README.md).

## License

[MIT](LICENSE)
