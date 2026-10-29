from conftest import chat_requests

ZH = "請用繁體中文回答。"
EN = "Please answer in English."


def test_answer_language_instruction_follows_the_question(make_stack):
    with make_stack() as stack:
        stack.chat(question="這篇在講什麼?", language="zh")
        stack.chat(question="What is this about?", language="en")

    zh, en = chat_requests(stack.cached)
    assert zh["messages"][-1]["content"] == f"這篇在講什麼?\n\n{ZH}"
    assert en["messages"][-1]["content"] == f"What is this about?\n\n{EN}"


def test_system_message_is_identical_across_languages(make_stack):
    with make_stack() as stack:
        stack.chat(question="Q", language="zh")
        stack.chat(question="Q", language="en")

    zh, en = chat_requests(stack.cached)
    assert zh["messages"][0] == en["messages"][0]


def test_switching_language_keeps_past_turns_as_sent(make_stack):
    history = {"cached": [{"question": "Q1", "language": "en", "answer": "A1"}]}
    with make_stack() as stack:
        stack.chat(question="Q2", language="zh", history=history)

    [request] = chat_requests(stack.cached)
    assert request["messages"][1]["content"] == f"Q1\n\n{EN}"
    assert request["messages"][3]["content"] == f"Q2\n\n{ZH}"
