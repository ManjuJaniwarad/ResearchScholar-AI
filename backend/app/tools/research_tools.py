"""Domain-Grounded Research Tools callable by Specialist AI Agents via Ollama Tool Calling."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from pymongo import ASCENDING
from pymongo.database import Database

from backend.app.models.agent_rag import (
    AGENT_MESSAGES_COLLECTION,
    DOCUMENT_CHUNKS_COLLECTION,
    new_agent_message_doc,
)
from backend.app.rag.rag_service import RAGService, get_rag_service

AGENT_TOOL_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "rag_search",
            "description": "Search indexed academic paper chunks inside the local FAISS vector database for grounded quotes and findings.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Semantic search query"},
                    "top_k": {"type": "integer", "description": "Max chunks to return (1-10)"},
                    "paper_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Optional list of paper_id values to restrict retrieval",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_paper_chunks",
            "description": "Inspect sequential indexed chunks for a specific paper_id including page numbers and sections.",
            "parameters": {
                "type": "object",
                "properties": {
                    "paper_id": {"type": "string"},
                    "limit": {"type": "integer"},
                },
                "required": ["paper_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "verify_quote_in_source",
            "description": "Check whether a candidate verbatim quote appears in indexed source text for a paper_id.",
            "parameters": {
                "type": "object",
                "properties": {
                    "paper_id": {"type": "string"},
                    "quote": {"type": "string"},
                },
                "required": ["paper_id", "quote"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_project_corpus",
            "description": "List indexed papers and chunk counts currently stored in the project RAG corpus.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


class ResearchToolContext:
    """Executes tool calls deterministically inside a single research project boundary."""

    def __init__(
        self,
        project_id: str,
        user_id: Optional[str] = None,
        db: Optional[Database] = None,
        rag_service: Optional[RAGService] = None,
        sender_agent: str = "Specialist Agent",
    ) -> None:
        self.project_id = str(project_id)
        self.user_id = str(user_id) if user_id is not None else None
        self.db = db
        self.rag = rag_service or get_rag_service()
        self.sender_agent = sender_agent
        self.tools_used: List[str] = []
        self.emitted_messages: List[Dict[str, Any]] = []

    async def execute(self, tool_name: str, arguments: Dict[str, Any]) -> Any:
        if tool_name not in self.tools_used:
            self.tools_used.append(tool_name)

        if tool_name == "rag_search":
            query = str(arguments.get("query") or "").strip()
            top_k = max(1, min(10, int(arguments.get("top_k") or 5)))
            paper_ids = arguments.get("paper_ids")
            hits = await self.rag.retrieve(
                db=self.db,
                project_id=self.project_id,
                query=query,
                top_k=top_k,
                paper_ids=paper_ids if isinstance(paper_ids, list) else None,
            )
            return {
                "query": query,
                "count": len(hits),
                "chunks": [
                    {
                        "chunk_id": h.get("chunk_id"),
                        "paper_id": h.get("paper_id"),
                        "title": h.get("title"),
                        "page": h.get("page"),
                        "section": h.get("section"),
                        "score": h.get("score"),
                        "citation_ref": h.get("citation_ref"),
                        "text": h.get("text"),
                    }
                    for h in hits
                ],
            }

        if tool_name == "read_paper_chunks":
            paper_id = str(arguments.get("paper_id") or "")
            limit = max(1, min(20, int(arguments.get("limit") or 8)))
            if self.db is not None:
                rows = list(
                    self.db[DOCUMENT_CHUNKS_COLLECTION]
                    .find({"project_id": self.project_id, "paper_id": paper_id}, {"_id": 0})
                    .sort("chunk_index", ASCENDING)
                    .limit(limit)
                )
                return {
                    "paper_id": paper_id,
                    "chunks": [
                        {
                            "chunk_id": r["chunk_id"],
                            "page": r.get("page"),
                            "section": r.get("section"),
                            "content_scope": r.get("content_scope"),
                            "text": r.get("chunk_text"),
                        }
                        for r in rows
                    ],
                }
            return {"paper_id": paper_id, "chunks": []}

        if tool_name == "verify_quote_in_source":
            paper_id = str(arguments.get("paper_id") or "")
            quote = re.sub(r"\s+", " ", str(arguments.get("quote") or "").strip().lower())
            if self.db is not None and quote:
                rows = list(
                    self.db[DOCUMENT_CHUNKS_COLLECTION].find(
                        {"project_id": self.project_id, "paper_id": paper_id},
                        {"_id": 0, "chunk_text": 1, "page": 1, "section": 1},
                    )
                )
                for r in rows:
                    if quote in re.sub(r"\s+", " ", (r.get("chunk_text") or "").lower()):
                        return {
                            "verified": True,
                            "paper_id": paper_id,
                            "page": r.get("page"),
                            "section": r.get("section"),
                        }
            return {"verified": False, "paper_id": paper_id}

        if tool_name == "list_project_corpus":
            return self.rag.store.get_stats(self.project_id)

        if tool_name == "emit_agent_message":
            recipient = str(arguments.get("recipient_agent") or "Agent Coordinator")
            msg_type = str(arguments.get("message_type") or "observation")
            payload = dict(arguments.get("payload") or {})
            msg_record = {
                "sender_agent": self.sender_agent,
                "recipient_agent": recipient,
                "message_type": msg_type,
                "payload": payload,
            }
            self.emitted_messages.append(msg_record)
            if self.db is not None and self.user_id:
                msg_doc = new_agent_message_doc(
                    project_id=self.project_id,
                    user_id=self.user_id,
                    sender_agent=self.sender_agent,
                    recipient_agent=recipient,
                    message_type=msg_type,
                    payload_json=payload,
                    status="delivered",
                )
                self.db[AGENT_MESSAGES_COLLECTION].insert_one(dict(msg_doc))
            return {"delivered": True, **msg_record}

        return {"error": f"Unknown tool '{tool_name}'"}
