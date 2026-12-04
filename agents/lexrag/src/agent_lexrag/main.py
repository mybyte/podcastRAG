"""lexRAG: an Atlas Agent Engine ADK agent that answers questions from podcast transcripts."""

from __future__ import annotations

import logging

from dotenv import load_dotenv
from google.adk.agents import LlmAgent
from agent_engine_sdk_adk import App

from agent_lexrag.llm import build_llm
from agent_lexrag.system_message import SYSTEM_PROMPT
from agent_lexrag.tools import register

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(message)s")
logger = logging.getLogger(__name__)
load_dotenv()

app = App(app_name="lexRAG", app_version="1.0.0")

register(app)


@app.entrypoint
def build_agent() -> LlmAgent:
    """Build the ADK agent."""
    logger.info("Building lexRAG agent")
    return LlmAgent(
        name="lexrag",
        description="Answers questions about the Lex Fridman podcast from episode transcripts.",
        instruction=SYSTEM_PROMPT.strip(),
        model=app.llm(build_llm()),
        tools=app.tools(),
    )


def main() -> None:
    """Run the lexRAG agent."""
    app.run()


if __name__ == "__main__":
    main()
