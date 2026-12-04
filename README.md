# lexRAG

lexRAG is a research assistant for the Lex Fridman podcast. It answers questions from the episode transcripts rather than from the model's own recollection, and cites every claim with the episode title, the speaker, the time offset where the passage starts, and a link to the episode. When long-term memory is enabled, it also remembers profile details about each user, such as favorite guests or topics, and uses them to personalize answers.

It is an [Atlas Agent Engine](https://www.mongodb.com/docs/agentengine) project built on Google ADK 2. The agent lives in [`agents/lexrag/`](agents/lexrag/), and project-level settings, such as memory extraction, are in [`project-config.yaml`](project-config.yaml).

## How It Works

The podcast data is in the `podcasts_demo` database on MongoDB Atlas:

- `posts` is the full episode catalog. Only about a quarter of the episodes have a transcript.
- `transcript_view` and `transcribed_episodes` are views over `posts` that contain only transcribed episodes, so the agent never sees episodes it can't search.
- `transcript_chunks` holds the transcript passages, with their speakers and start times.

Search uses Atlas Search's `vectorSearch` operator against an index named `default` on `transcript_chunks` and on `transcript_view`. Both indexes map their text as `autoEmbed` fields (`voyage-4-large`), so Atlas generates the embeddings and the agent has no embedding code. The definitions are in [Search Indexes](#search-indexes).

Tools never accept episode URLs from the model. Each episode in a tool result gets a short `episode_id` (1–999) that stays the same for the whole conversation, and `search_podcasts` rejects any ID that hasn't appeared in an earlier result. This stops the model from inventing episodes. The mapping is stored per session in `lexrag.session_episodes` on the platform MongoDB and expires 30 days after the session last saw a new episode.

## Tools

| Tool | What it does |
|---|---|
| `find_episodes` | Lists transcribed episodes, matching guest names by text and topics by meaning against episode summaries. With no arguments, it returns the most recent episodes. |
| `search_podcasts` | Finds the transcript passages closest in meaning to a query, optionally limited to one speaker or one episode. Each passage includes the episode title, URL, date, speakers, and start time. |
| `save_user_info` | Saves a fact about the user, such as their name or interests, to long-term memory. |
| `recall_user_info` | Retrieves what long-term memory holds about the current user. |

All four tools run in the tool sandbox, as configured in [`agents/lexrag/agent.yaml`](agents/lexrag/agent.yaml). The memory tools need `features.memory: true`, which is on in this project.

## Search Indexes

The agent needs two Atlas Search indexes in `podcasts_demo`, both named `default`, because the tools look up the index by that name. The definitions below match the indexes deployed on the demo cluster. Both use `"dynamic": false`, so only the listed fields are searchable.

### `transcript_chunks`

Used by `search_podcasts`.

```javascript
db.getSiblingDB("podcasts_demo").transcript_chunks.createSearchIndex("default", {
  mappings: {
    dynamic: false,
    fields: {
      chunk: [
        { type: "string" },
        { type: "autoEmbed", model: "voyage-4-large", modality: "text", similarity: "cosine" }
      ],
      date: { type: "date" },
      parent_id: { type: "token" },
      speakers: { type: "token" }
    }
  }
});
```

- `chunk` as `autoEmbed` is the field `search_podcasts` searches by meaning.
- `speakers` and `parent_id` must be `token` fields, because the speaker and episode filters use the `equals` operator. `parent_id` holds the episode URL.
- The `chunk` string mapping and `date` aren't used by the current tools.

### `transcript_view`

Used by `find_episodes`. This index is created on the `transcript_view` view rather than on `posts`, so it only covers episodes that have a transcript.

```javascript
db.getSiblingDB("podcasts_demo").transcript_view.createSearchIndex("default", {
  analyzer: "lucene.english",
  searchAnalyzer: "lucene.english",
  mappings: {
    dynamic: false,
    fields: {
      date: { type: "date" },
      description: { type: "string" },
      extracted_participants: {
        type: "document",
        fields: {
          name: { type: "string" },
          description: { type: "string" }
        }
      },
      participants: [{ type: "string" }, { type: "token" }],
      speakers: { type: "string" },
      summary: { type: "autoEmbed", model: "voyage-4-large", modality: "text", similarity: "cosine" }
    }
  }
});
```

- `summary` as `autoEmbed` is the field `find_episodes` searches when given a topic.
- `participants` and `extracted_participants.name` must be `string` fields, because guest lookups match them with the `text` operator, both on their own and as a filter on topic searches.
- `date`, `description`, `extracted_participants.description`, `speakers`, and the `participants` token mapping aren't used by the current tools. Listing the most recent episodes sorts on `date` without using the index.

## Getting Started

You need the [`agentengine` CLI](https://www.mongodb.com/docs/agentengine) and an Atlas cluster that holds the `podcasts_demo` database with the two [search indexes](#search-indexes).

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
