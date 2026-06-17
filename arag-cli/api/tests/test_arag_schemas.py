"""Arag-cli Schema validation tests."""

import pytest

from app.schemas.arag import (
    CacheRequest,
    HistoryParams,
    KeywordSearchRequest,
    LintRequest,
    NoteAddRequest,
    NoteExportRequest,
    NoteListRequest,
    NoteRemoveRequest,
    NoteShowRequest,
    PinCandidatesParams,
    PinRequest,
    ProfileParams,
    ReadChunkRequest,
    SearchRequest,
    SemanticSearchRequest,
    AragResponse,
)


class TestKeywordSearchRequest:
    def test_valid(self):
        req = KeywordSearchRequest(keywords=["warrior", "skill"])
        assert req.keywords == ["warrior", "skill"]
        assert req.top_k == 5

    def test_custom_top_k(self):
        req = KeywordSearchRequest(keywords=["a"], top_k=50)
        assert req.top_k == 50

    def test_empty_keywords_list(self):
        with pytest.raises(Exception):
            KeywordSearchRequest(keywords=[])

    def test_top_k_bounds(self):
        with pytest.raises(Exception):
            KeywordSearchRequest(keywords=["a"], top_k=0)
        with pytest.raises(Exception):
            KeywordSearchRequest(keywords=["a"], top_k=101)

    def test_whitespace_keywords(self):
        req = KeywordSearchRequest(keywords=["  warrior  ", "skill"])
        assert req.keywords == ["warrior", "skill"]

    def test_empty_string_keyword(self):
        with pytest.raises(Exception):
            KeywordSearchRequest(keywords=[""])


class TestSemanticSearchRequest:
    def test_valid(self):
        req = SemanticSearchRequest(query="warrior pathway")
        assert req.query == "warrior pathway"

    def test_empty_query(self):
        with pytest.raises(Exception):
            SemanticSearchRequest(query="")

    def test_whitespace_query(self):
        with pytest.raises(Exception):
            SemanticSearchRequest(query="   ")


class TestSearchRequest:
    def test_valid(self):
        req = SearchRequest(query="warrior")
        assert req.top_k == 10
        assert req.no_personalize is False

    def test_top_k_max(self):
        req = SearchRequest(query="a", top_k=20)
        assert req.top_k == 20

    def test_top_k_exceed_max(self):
        with pytest.raises(Exception):
            SearchRequest(query="a", top_k=21)


class TestReadChunkRequest:
    def test_single(self):
        req = ReadChunkRequest(chunk_ids=["42"])
        assert req.mode == "excerpt"

    def test_multiple(self):
        req = ReadChunkRequest(chunk_ids=["1", "2", "3"], mode="full")
        assert len(req.chunk_ids) == 3
        assert req.mode == "full"

    def test_empty_list(self):
        with pytest.raises(Exception):
            ReadChunkRequest(chunk_ids=[])

    def test_invalid_mode(self):
        with pytest.raises(Exception):
            ReadChunkRequest(chunk_ids=["1"], mode="invalid")


class TestNoteRequests:
    def test_add(self):
        req = NoteAddRequest(chunk_id="42", text="important reference")
        assert req.action == "add"

    def test_add_no_text(self):
        req = NoteAddRequest(chunk_id="42")
        assert req.text is None

    def test_show(self):
        req = NoteShowRequest(chunk_id="42")
        assert req.action == "show"

    def test_remove(self):
        req = NoteRemoveRequest(chunk_id="42")
        assert req.action == "remove"

    def test_list(self):
        req = NoteListRequest()
        assert req.action == "list"

    def test_export(self):
        req = NoteExportRequest()
        assert req.action == "export"

    def test_add_empty_chunk_id(self):
        with pytest.raises(Exception):
            NoteAddRequest(chunk_id="", text="test")


class TestPinRequest:
    def test_valid(self):
        req = PinRequest(query="warrior pathway", answer_content="# Answer")
        assert req.query == "warrior pathway"

    def test_empty_query(self):
        with pytest.raises(Exception):
            PinRequest(query="", answer_content="content")

    def test_empty_answer(self):
        with pytest.raises(Exception):
            PinRequest(query="query", answer_content="")


class TestLintRequest:
    def test_defaults(self):
        req = LintRequest()
        assert req.chunk_size == 500
        assert req.issues_only is False

    def test_custom(self):
        req = LintRequest(chunk_size=300, issues_only=True)
        assert req.chunk_size == 300
        assert req.issues_only is True


class TestCacheRequest:
    def test_stats(self):
        req = CacheRequest(action="stats")
        assert req.action == "stats"

    def test_invalid_action(self):
        with pytest.raises(Exception):
            CacheRequest(action="invalid")


class TestHistoryParams:
    def test_defaults(self):
        req = HistoryParams()
        assert req.last is None
        assert req.grep is None


class TestProfileParams:
    def test_defaults(self):
        req = ProfileParams()
        assert req.blind_spots is False


class TestAragResponse:
    def test_defaults(self):
        resp = AragResponse()
        assert resp.code == 200
        assert resp.data == {}
        assert resp.text == ""
        assert resp.message == "success"

    def test_with_data(self):
        resp = AragResponse(data={"results": []}, text="no results")
        assert resp.data == {"results": []}
        assert resp.text == "no results"