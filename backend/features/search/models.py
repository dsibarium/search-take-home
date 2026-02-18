from datetime import datetime

from langchain_core.documents import Document
from pydantic import BaseModel, Field


class SearchResult(BaseModel):
    document: Document
    score: float = Field(..., ge=0)
    reason: str | None = None


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(5, ge=1, le=50)


class SearchEntry(BaseModel):
    query: str = Field(..., min_length=1)
    timestamp: datetime


class CypherQuery(BaseModel):
    """Structured representation of a Cypher query over the medical knowledge graph.

    Ontology
    --------
    Entities : Disease, Symptom, Drug, Patient
    Relationships : TREATS, CAUSES, EXPERIENCING, SUFFERING_FROM
    """

    entity_type: str | None = Field(
        default=None,
        description="Source node label, e.g. 'Disease', 'Symptom', 'Drug', or 'Patient'.",
    )
    entity_name: str | None = Field(
        default=None,
        description="Name property of the source node, e.g. 'diabetes'.",
    )
    relationship: str | None = Field(
        default=None,
        description="Relationship type, e.g. 'TREATS', 'CAUSES', 'EXPERIENCING', or 'SUFFERING_FROM'.",
    )
    target_type: str | None = Field(
        default=None,
        description="Target node label, e.g. 'Disease', 'Symptom', 'Drug', or 'Patient'.",
    )
    target_name: str | None = Field(
        default=None,
        description="Name property of the target node, e.g. 'metformin'.",
    )

    def __str__(self) -> str:
        """Render the structured fields as a Cypher MATCH … RETURN query."""

        src_label = f":{self.entity_type}" if self.entity_type else ""
        src_props = f' {{name: "{self.entity_name}"}}' if self.entity_name else ""
        source = f"(a{src_label}{src_props})"

        tgt_label = f":{self.target_type}" if self.target_type else ""
        tgt_props = f' {{name: "{self.target_name}"}}' if self.target_name else ""
        target = f"(b{tgt_label}{tgt_props})"

        rel = f"[:{self.relationship}]" if self.relationship else "[]"

        return f"MATCH {source}-{rel}->{target} RETURN a, b"
