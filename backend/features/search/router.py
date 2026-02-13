from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException

from .data import DOCUMENTS
from .integrations import search_documents
from .models import SearchEntry, SearchRequest, SearchResult

router = APIRouter(prefix="/search", tags=["search"])
SEARCH_HISTORY: list[SearchEntry] = []


@router.post("", response_model=list[SearchResult])
async def search(request: SearchRequest) -> list[SearchResult]:
    """Search over the in-memory DOCUMENTS collection.

    Returns the top ``request.top_k`` results sorted by score (highest first).
    """

    query = request.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Query must not be empty.")

    results = await search_documents(query, DOCUMENTS, request.top_k)

    # Record the query in the server-side history.
    SEARCH_HISTORY.append(
        SearchEntry(query=query, timestamp=datetime.now(tz=timezone.utc))
    )

    return results
