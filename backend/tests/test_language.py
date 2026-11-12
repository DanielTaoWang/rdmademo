from conftest import chat_requests

# The UI language switch only changes the page; the model answers in the question's language.
INSTRUCTION = "Answer in the same language as the question. If it is in Chinese, use Traditional Chinese."


def test_the_answer_language_follows_the_question_not_the_ui(make_stack):
    with make_stack() as stack:
        stack.chat(question="這篇在講什麼?")
        stack.chat(question="What is this about?")

    zh, en = chat_requests(stack.cached)
    assert zh["messages"][-1]["content"] == f"這篇在講什麼?\n\n{INSTRUCTION}"
    assert en["messages"][-1]["content"] == f"What is this about?\n\n{INSTRUCTION}"


def test_a_ui_language_sent_by_an_older_page_is_ignored(make_stack):
    with make_stack() as stack:
        stack.chat(question="Q", language="zh")
        stack.chat(question="Q", language="en")

    zh, en = chat_requests(stack.cached)
    assert zh["messages"] == en["messages"]
