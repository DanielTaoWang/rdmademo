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


def test_the_default_document_is_listed_and_warmed_first(make_stack, documents_dir):
    write_document(documents_dir, "zz-datasheets", text="Datasheet text. " * 50)
    with make_stack(config_extra={"default_document": "zz-datasheets"}) as stack:
        stack.wait_ready("zz-datasheets")
        docs = httpx.get(f"{stack.base_url}/api/documents").json()

    assert [d["id"] for d in docs] == ["zz-datasheets", "doc1"]
    first_warmup = next(r for r in stack.cached.state.requests if r.get("max_tokens") == 1)
    assert first_warmup["messages"][0]["content"].startswith("Datasheet text.")


def test_a_document_lists_its_cache_size_when_meta_gives_one(make_stack, documents_dir):
    write_document(documents_dir, "doc2", cache_size_gb=18.5)
    with make_stack() as stack:
        docs = httpx.get(f"{stack.base_url}/api/documents").json()

    assert [d["cache_size_gb"] for d in docs] == [None, 18.5]
