from __future__ import annotations

import json
import logging

from langchain_community.embeddings import FakeEmbeddings
from langchain_community.llms import FakeListLLM
from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document

from .models import CypherQuery, SearchResult

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
_EMBEDDING_SIZE = 384

# ---------------------------------------------------------------------------
# DEVIATION 1 — FAISS Store Caching
# ---------------------------------------------------------------------------
#
# REQUIREMENT:
#   Use @lru_cache to cache the FAISS vector store so it is only built once.
#
# DEVIATION:
#   @lru_cache requires all arguments to be hashable. LangChain `Document`
#   objects are NOT hashable, so passing them as a list (or even a tuple)
#   raises `TypeError: unhashable type: 'Document'`.
#
# APPROACH TAKEN (Prototype):
#   A module-level singleton (`_faiss_store`). The store is built lazily on
#   the first call and reused for all subsequent calls.
#
# RECOMMENDED APPROACH:
#   Use FastAPI's `lifespan` event to build the store once at startup and
#   attach it to `app.state`. Then inject it via `Request`:
#
#   --- main.py ---
#   from contextlib import asynccontextmanager
#   from langchain_openai import OpenAIEmbeddings          # real embeddings
#
#   @asynccontextmanager
#   async def lifespan(app: FastAPI):
#       embeddings = OpenAIEmbeddings()
#       app.state.faiss_store = FAISS.from_documents(DOCUMENTS, embeddings)
#       yield
#
#   app = FastAPI(lifespan=lifespan)
#
#   --- router.py ---
#   from fastapi import Request
#
#   @router.post("")
#   async def search(request: SearchRequest, req: Request):
#       store = req.app.state.faiss_store          # injected, no global
#       ...
#
#   This approach is thread-safe, testable, and idiomatic FastAPI.
# ---------------------------------------------------------------------------
_faiss_store: FAISS | None = None


# ---------------------------------------------------------------------------
# DEVIATION 2 — text_to_cypher (LLM Structured Output)
# ---------------------------------------------------------------------------
#
# REQUIREMENT:
#   Use a LangChain LLM with `with_structured_output(CypherQuery)` to
#   convert natural language into a structured CypherQuery object.
#
# DEVIATION:
#   `FakeListLLM` does not implement `with_structured_output` — calling it
#   raises `NotImplementedError`. Therefore we cannot use the required
#   pattern directly with the fake LLM.
#
# APPROACH TAKEN (Prototype):
#   1. Pre-build a CypherQuery placeholder.
#   2. Serialize it to JSON and feed it to FakeListLLM as a canned response.
#   3. Invoke the LLM (returns the JSON string).
#   4. Parse it back with `CypherQuery.model_validate_json(...)`.
#   This simulates the full pipeline (LLM → JSON → Pydantic) without a key.
#
# RECOMMENDED APPROACH:
#   Replace FakeListLLM with a real chat model (e.g., ChatOpenAI) that
#   natively supports `with_structured_output`:
#
#   from langchain_openai import ChatOpenAI
#
#   async def text_to_cypher(text: str) -> str:
#       llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
#       structured_llm = llm.with_structured_output(CypherQuery)
#
#       result: CypherQuery = await structured_llm.ainvoke(
#           f"Convert this to a Cypher query over a medical knowledge graph "
#           f"(entities: Disease, Symptom, Drug, Patient; "
#           f"relationships: TREATS, CAUSES, EXPERIENCING, SUFFERING_FROM): "
#           f"{text}"
#       )
#       return str(result)
#
#   This is a direct one-line swap — the rest of the pipeline stays the same.
# ---------------------------------------------------------------------------


async def text_to_cypher(text: str) -> str:
    """Convert a natural-language query to a Cypher query string.

    Uses a LangChain LLM to produce a JSON payload, which is then parsed
    into a :class:`CypherQuery` Pydantic model and rendered via ``__str__``.

    Knowledge-graph ontology
    ------------------------
    Entities : Disease, Symptom, Drug, Patient
    Relationships : TREATS, CAUSES, EXPERIENCING, SUFFERING_FROM
    """

    # --- Prototype path (no API key) ---
    # Build a deterministic placeholder that the FakeListLLM will return.
    placeholder = CypherQuery(
        entity_type="Disease",
        entity_name=text[:60],
        relationship="TREATS",
        target_type="Drug",
    )
    fake_llm = FakeListLLM(responses=[json.dumps(placeholder.model_dump())])

    # Invoke the LLM (returns the pre-canned JSON string).
    raw_response: str = await fake_llm.ainvoke(text)

    # Parse the JSON into a validated CypherQuery and render as Cypher.
    cypher = CypherQuery.model_validate_json(raw_response)
    return str(cypher)


def load_FAISS(documents: list[Document]) -> FAISS:
    """Return a cached FAISS vector store, building it on the first call.

    Uses :class:`FakeEmbeddings` so no external API key is needed.
    """

    global _faiss_store  # noqa: PLW0603
    if _faiss_store is None:
        embeddings = FakeEmbeddings(size=_EMBEDDING_SIZE)
        _faiss_store = FAISS.from_documents(documents, embeddings)
        logger.info("FAISS index built with %d documents.", len(documents))
    return _faiss_store


def search_knowledgegraph(cypher_query: str) -> list[SearchResult]:
    """This is a mock function that will search the knowledge graph using a cypher query."""
    return [
        SearchResult(
            document=Document(page_content=cypher_query), score=0.9, reason="test"
        )
    ]


def _rerank_result(result: SearchResult) -> SearchResult:
    """Normalise the score to [0, 1].

    FAISS L2 distances are ≥ 0 (lower = better).  Convert to a similarity
    score in [0, 1] with a simple inverse transform.
    """

    normalised = 1.0 / (1.0 + result.score)
    return result.model_copy(update={"score": round(normalised, 4)})


async def search_documents(
    query: str,
    documents: list[Document],
    top_k: int = 5,
) -> list[SearchResult]:
    """Search the FAISS index *and* the knowledge graph, re-rank, and return.

    Steps
    -----
    1. Load (or reuse) the FAISS vector store.
    2. Convert the query to a Cypher string via ``text_to_cypher``.
    3. Search FAISS for similar documents.
    4. Search the mock knowledge graph with the Cypher query.
    5. Re-rank every result and return the top *k*, sorted descending.
    """

    # 1) Build / retrieve the FAISS store
    store = load_FAISS(documents)

    # 2) Natural language → Cypher
    cypher_query = await text_to_cypher(query)

    # 3) FAISS similarity search
    faiss_hits = store.similarity_search_with_score(query, k=top_k)
    faiss_results = [
        SearchResult(
            document=doc,
            score=float(score),
            reason="FAISS vector similarity",
        )
        for doc, score in faiss_hits
    ]

    # 4) Knowledge-graph search (mock)
    kg_results = search_knowledgegraph(cypher_query)

    combined = [_rerank_result(r) for r in faiss_results + kg_results]

    combined.sort(key=lambda r: r.score, reverse=True)
    return combined[:top_k]
