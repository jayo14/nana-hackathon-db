import json

import anthropic
import httpx2
import pytest

from app.discovery.base import ProviderError
from app.extraction.extractor import ClaudeExtractor, _chunks, keep_grounded
from app.extraction.schemas import EventCandidate, Extraction
from app.models import Candidate, Hackathon
from app.services import evidence, ingestion

PAGE = "Lagos Test Hack 2025\nheld   at Yaba."


def event(excerpt):
    return EventCandidate(name="Lagos Test Hack", year=2025, evidence_excerpt=excerpt)


def extractor(text: str, stop_reason: str = "end_turn", seen: list | None = None):
    def handler(request):
        if seen is not None:
            seen.append(json.loads(request.content))
        return httpx2.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "claude-opus-5-6",
                "content": [{"type": "text", "text": text}],
                "stop_reason": stop_reason,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )

    client = anthropic.Anthropic(
        api_key="test", http_client=httpx2.Client(transport=httpx2.MockTransport(handler))
    )
    return ClaudeExtractor("claude-opus-5-6", client)


def test_invented_evidence_is_dropped():
    extraction = Extraction(events=[event("held at Yaba."), event("won 2 million"), event(" ")])
    kept, dropped = keep_grounded(extraction, PAGE)
    assert len(kept.events) == 1 and dropped == 2


def test_long_pages_are_chunked_not_truncated():
    text = ("x" * 60_000 + "\n") * 3 + "y" * 250_000
    assert "".join(_chunks(text)) == text


def test_extraction_goes_to_candidates_only_and_rejections_stick(db):
    source = evidence.add_source(
        db, "https://host.ng/e", authority="independent", content_text=PAGE
    )
    reply = Extraction(events=[event("held at Yaba.")]).model_dump_json()
    seen: list = []
    result = ingestion.extract_source(db, extractor(reply, seen=seen), source.id)
    assert result["created"] == 1 and db.query(Hackathon).count() == 0
    assert seen[0]["output_config"]["format"]["type"] == "json_schema"
    assert seen[0]["fallbacks"] == "default"

    db.query(Candidate).one().state = "rejected"
    again = ingestion.extract_source(db, extractor(reply), source.id)
    assert again["created"] == 0
    assert db.query(Candidate).one().state == "rejected"


def test_refusal_is_an_error_not_an_empty_result():
    with pytest.raises(ProviderError):
        extractor("{}", stop_reason="refusal").extract(PAGE, "https://host.ng/e")
