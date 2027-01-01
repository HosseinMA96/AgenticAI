"""Offline tests for which pages count as read (D30)."""

from agent_framework import AgentResponse, Content, Message

from finsight.evidence import retrieved_pages, tool_log, unread_citations


def _response(*contents) -> AgentResponse:
    return AgentResponse(messages=[Message("tool", list(contents))])


def test_search_results_and_rendered_pages_count_as_read():
    r = AgentResponse(messages=[
        Message("assistant", [Content.from_function_call(call_id="2", name="render_page",
                                                        arguments='{"doc_name": "X", "page": 9}')]),
        Message("tool", [Content.from_function_result(call_id="1", result="[page 76]\na\n\n[page 77]\nb")]),
    ])
    assert retrieved_pages(r) == {9, 76, 77}


def test_citation_never_read_is_flagged():
    r = _response(Content.from_function_result(call_id="1", result="[page 76]\na"))
    assert unread_citations([76, 77], r) == [77]


def test_tool_log_pairs_each_call_with_its_pages():
    r = AgentResponse(messages=[
        Message("assistant", [
            Content.from_function_call(call_id="1", name="search_filings", arguments='{"query": "production rates"}'),
            Content.from_function_call(call_id="2", name="render_page", arguments='{"doc_name": "X", "page": 9}'),
            Content.from_function_call(call_id="3", name="render_page", arguments='{"doc_name": "X", "page": 999}'),
        ]),
        Message("tool", [
            Content.from_function_result(call_id="2", result="an image"),
            Content.from_function_result(call_id="1", result="[page 34]\na\n\n[page 9]\nb"),
            Content.from_function_result(call_id="3", result="Error: no such page"),
        ]),
    ])
    assert [(t["tool"], t["pages"]) for t in tool_log(r)] == [("search_filings", [34, 9]), ("render_page", [9]), ("render_page", [])]
    assert tool_log(r)[0]["args"] == {"query": "production rates"}
