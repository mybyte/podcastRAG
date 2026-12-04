"""Tool definitions for lexRAG."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from functools import cache
from typing import Any

from agent_engine_runner_shared.context import get_current_session_id
from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError, PyMongoError

from agent_engine_sdk_adk import App

DATABASE = "podcasts_demo"
SEARCH_INDEX = "default"
MAX_RESULTS = 20
# transcript_view and transcribed_episodes are views over posts that contain only
# episodes with a transcript, so episodes without one never reach the agent.
EPISODES_VIEW = "transcript_view"
STATE_DATABASE = "lexrag"
MAX_EPISODE_ID = 999
SESSION_STATE_TTL_SECONDS = 30 * 24 * 3600


@cache
def _database() -> Database[dict[str, Any]]:
    uri = os.environ.get("DATA_MONGO_URI", "")
    if not uri:
        raise RuntimeError(f"DATA_MONGO_URI is missing; set it to the cluster that holds {DATABASE}")
    client: MongoClient[dict[str, Any]] = MongoClient(
        uri, appname="lexrag", serverSelectionTimeoutMS=10_000
    )
    return client[DATABASE]


@cache
def _session_episodes() -> Collection[dict[str, Any]]:
    """One document per session: episode ID n is the n-th URL in `episode_urls`."""
    uri = os.environ.get("MONGODB_URI", "")
    if not uri:
        raise RuntimeError("MONGODB_URI is missing; the platform sets it for session state")
    client: MongoClient[dict[str, Any]] = MongoClient(
        uri, appname="lexrag", serverSelectionTimeoutMS=10_000
    )
    collection = client[STATE_DATABASE]["session_episodes"]
    collection.create_index("updated_at", expireAfterSeconds=SESSION_STATE_TTL_SECONDS)
    return collection


def _session_id() -> str:
    session_id = get_current_session_id()
    if not session_id:
        raise RuntimeError("No session in context; episode IDs are scoped to a session")
    return session_id


def _assign_episode_ids(episode_urls: list[str]) -> dict[str, int]:
    """Return each URL's session episode ID, assigning the next free ID to new URLs."""
    session_id = _session_id()
    collection = _session_episodes()
    known = (collection.find_one({"_id": session_id}) or {}).get("episode_urls", [])
    for url in dict.fromkeys(episode_urls):
        if url in known:
            continue
        try:
            collection.update_one(
                {"_id": session_id, "episode_urls": {"$ne": url}},
                {
                    "$push": {"episode_urls": url},
                    "$set": {"updated_at": datetime.now(timezone.utc)},
                },
                upsert=True,
            )
        except DuplicateKeyError:
            # A concurrent call added this URL first, so the upsert collided on _id.
            pass
    known = (collection.find_one({"_id": session_id}) or {}).get("episode_urls", [])
    return {url: known.index(url) + 1 for url in episode_urls}


def _resolve_episode_id(episode_id: int) -> str | None:
    document = _session_episodes().find_one({"_id": _session_id()})
    known = (document or {}).get("episode_urls", [])
    return known[episode_id - 1] if 1 <= episode_id <= len(known) else None


def register(app: App) -> None:
    @app.tool()
    def find_episodes(topic: str = "", guest: str = "", limit: int = 10) -> str:
        """Find podcast episodes that have a searchable transcript.

        Only transcribed episodes are returned; an episode missing from the results
        can't be searched with search_podcasts. Each result has an episode_id that
        search_podcasts accepts for the rest of this conversation. With no arguments,
        returns the most recent episodes.

        Args:
            topic: What the episode should be about, matched by meaning against
                episode summaries.
            guest: Name, or part of a name, of someone on the episode, such as
                "Altman".
            limit: Number of episodes to return, from 1 to 20.
        """
        limit = max(1, min(limit, MAX_RESULTS))
        guest_match = {
            "text": {"path": ["participants", "extracted_participants.name"], "query": guest}
        }
        if topic:
            vector_search: dict[str, Any] = {
                "path": "summary",
                "query": {"text": topic},
                "numCandidates": limit * 20,
                "limit": limit,
            }
            if guest:
                vector_search["filter"] = guest_match
            stages: list[dict[str, Any]] = [
                {"$search": {"index": SEARCH_INDEX, "vectorSearch": vector_search}}
            ]
        elif guest:
            stages = [{"$search": {"index": SEARCH_INDEX, **guest_match}}, {"$limit": limit}]
        else:
            stages = [{"$sort": {"date": -1}}, {"$limit": limit}]
        stages.append(
            {"$project": {"_id": 0, "episode_url": "$_id", "title": 1, "date": 1, "participants": 1}}
        )
        try:
            episodes = list(_database()[EPISODES_VIEW].aggregate(stages))
            episode_ids = _assign_episode_ids([episode["episode_url"] for episode in episodes])
        except (PyMongoError, RuntimeError) as exc:
            return json.dumps({"error": f"Episode lookup failed: {exc}"})

        for episode in episodes:
            episode["episode_id"] = episode_ids[episode["episode_url"]]
            if episode.get("date"):
                episode["date"] = episode["date"].date().isoformat()
        if not episodes:
            return json.dumps(
                {"results": [], "message": "No transcribed episodes match; none can be searched"}
            )
        return json.dumps({"results": episodes})

    @app.tool()
    def search_podcasts(query: str, speaker: str = "", episode_id: int = 0, limit: int = 5) -> str:
        """Search Lex Fridman podcast transcripts by meaning.

        Returns the transcript passages closest in meaning to the query, each with its
        episode_id, episode title, episode URL, release date, speakers, and the time
        offset (H:MM:SS) where the passage starts.

        Args:
            query: What to look for, phrased as a question or topic.
            speaker: Only return passages in which this person speaks. Must match the
                name exactly as it appears in earlier results, such as "Tim Sweeney".
            episode_id: Only return passages from this episode. Must be an episode_id
                from an earlier find_episodes or search_podcasts result in this
                conversation; 0 searches all episodes.
            limit: Number of passages to return, from 1 to 20.
        """
        if episode_id and not 1 <= episode_id <= MAX_EPISODE_ID:
            return json.dumps(
                {"error": f"episode_id must be between 1 and {MAX_EPISODE_ID}, or 0 for all"}
            )
        limit = max(1, min(limit, MAX_RESULTS))
        filters = []
        if speaker:
            filters.append({"equals": {"path": "speakers", "value": speaker}})
        if episode_id:
            try:
                episode_url = _resolve_episode_id(episode_id)
            except (PyMongoError, RuntimeError) as exc:
                return json.dumps({"error": f"Transcript search failed: {exc}"})
            if episode_url is None:
                return json.dumps(
                    {
                        "error": f"episode_id {episode_id} hasn't appeared in any result "
                        "in this conversation",
                        "hint": "Use an episode_id returned by find_episodes or search_podcasts.",
                    }
                )
            filters.append({"equals": {"path": "parent_id", "value": episode_url}})
        vector_search: dict[str, Any] = {
            "path": "chunk",
            "query": {"text": query},
            "numCandidates": limit * 20,
            "limit": limit,
        }
        if filters:
            vector_search["filter"] = {"compound": {"filter": filters}}
        pipeline = [
            {"$search": {"index": SEARCH_INDEX, "vectorSearch": vector_search}},
            {
                "$lookup": {
                    "from": "transcribed_episodes",
                    "localField": "parent_id",
                    "foreignField": "_id",
                    "pipeline": [{"$project": {"_id": 0, "title": 1}}],
                    "as": "episode",
                }
            },
            {
                "$project": {
                    "_id": 0,
                    "episode_title": {"$first": "$episode.title"},
                    "episode_url": "$parent_id",
                    "date": 1,
                    "speakers": 1,
                    "timestamp": 1,
                    "text": "$chunk",
                    "score": {"$meta": "searchScore"},
                }
            },
        ]
        try:
            passages = list(_database()["transcript_chunks"].aggregate(pipeline))
            episode_ids = _assign_episode_ids([passage["episode_url"] for passage in passages])
        except (PyMongoError, RuntimeError) as exc:
            return json.dumps({"error": f"Transcript search failed: {exc}"})

        for passage in passages:
            passage["episode_id"] = episode_ids[passage["episode_url"]]
            seconds = passage.pop("timestamp", None)
            if isinstance(seconds, (int, float)):
                hours, rest = divmod(int(seconds), 3600)
                passage["starts_at"] = f"{hours}:{rest // 60:02d}:{rest % 60:02d}"
            if passage.get("date"):
                passage["date"] = passage["date"].date().isoformat()
        if not passages:
            return json.dumps({"results": [], "message": "No matching passages found"})
        return json.dumps({"results": passages})

    @app.tool()
    def save_user_info(info_key: str, info_value: str) -> str:
        """Save a piece of information about the user to long-term memory.

        Args:
            info_key: What the information represents, such as name, location, or interests.
            info_value: The value to store.
        """
        user_id = app.get_current_user_id()
        result = app.memory.save_semantic(
            text=f"User {info_key}: {info_value}",
            label=f"{user_id}_{info_key}",
            source="agent_lexrag",
            metadata={"type": "user_info", "info_key": info_key},
            user_id=user_id,
        )
        if getattr(result, "acknowledged", result):
            return json.dumps({"status": "saved", "info_key": info_key})
        return json.dumps({"status": "error", "error": "Memory is not enabled"})

    @app.tool()
    def recall_user_info() -> str:
        """Recall stored information about the current user from long-term memory."""
        user_id = app.get_current_user_id()
        context = app.memory.build_context(
            query=f"user profile and information for user {user_id}",
            user_id=user_id,
        )
        formatted = getattr(context, "formatted_context", context)
        memory_context = formatted if isinstance(formatted, str) else ""
        if not memory_context:
            return json.dumps({"found": False, "message": "No stored information found"})
        return json.dumps({"found": True, "profile": memory_context})
