import httpx

from conftest import chat_requests, write_document


def test_documents_list_titles_and_preset_questions(make_stack, documents_dir):
    write_document(documents_dir, "doc2", questions=[{"zh": "問一", "en": "Ask one"}, {"zh": "問二", "en": "Ask two"}])
    with make_stack() as stack:
        docs = httpx.get(f"{stack.base_url}/api/documents").json()

    assert [d["id"] for d in docs] == ["doc1", "doc2"]
    assert docs[1]["title"] == {"zh": "doc2 中文標題", "en": "doc2 English title"}
    assert docs[1]["questions"] == [{"zh": "問一", "en": "Ask one"}, {"zh": "問二", "en": "Ask two"}]
    assert "text" not in docs[1]


def test_question_uses_the_chosen_document(make_stack, documents_dir):
    write_document(documents_dir, "doc2", text="Second document body.")
    with make_stack() as stack:
        stack.wait_ready("doc2")
        stack.chat(document_id="doc2", question="Q")

    [request] = chat_requests(stack.cached)
    assert request["messages"][0]["content"] == "Second document body."


def test_unknown_document_is_rejected(make_stack):
    with make_stack() as stack:
        r, _ = stack.chat(document_id="nope", question="Q")

    assert r.status_code == 404
