"""generate_answer returns only the answer, whatever the model answers in, and asks in the
model's own chat template.

Every memory fold, fact extraction and classifier call goes through it. Models
that think anyway wrote reasoning plus a stray closing tag (or `</assistant>`),
and all of it was stored as memory. A hand-written ChatML turn made Cydonia carry
on the story instead of answering (#94).
"""
import asyncio
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from services.kobold import KoboldClient  # noqa: E402


class _Resp:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        return None

    def json(self):
        return self.data


class _Client:
    def __init__(self, content, used=5):
        self.content, self.used, self.sent = content, used, {}

    async def post(self, url, json):
        self.sent = {"url": url, "json": json}
        return _Resp({"choices": [{"message": {"role": "assistant", "content": self.content},
                                   "finish_reason": "length"}],
                      "usage": {"completion_tokens": self.used}})


def _ask(raw: str, params=None, used=5):
    k = KoboldClient("http://unused")
    fake = _Client(raw, used)
    k._client = fake
    k._client.is_closed = False
    out = asyncio.run(k.generate_answer_full("Summarize.", params or {"max_length": 50}))
    return out, fake.sent


def _answer(raw: str) -> str:
    return _ask(raw)[0][0]


def test_reasoning_before_a_stray_close_tag_is_not_returned():
    raw = "I should keep it terse. DO NOT record Mira's replies.\n\n</thought>\n\n- Jonah has a cat"
    assert _answer(raw) == "- Jonah has a cat"


def test_stray_end_of_turn_tag_is_removed():
    assert _answer("- Eli plays bass\n\n</assistant>") == "- Eli plays bass"


def test_plain_answer_unchanged():
    assert _answer("joy") == "joy"


def test_asks_through_the_chat_endpoint_in_the_models_template():
    _, sent = _ask("ok", {"max_length": 40, "temperature": 0.3, "stop_sequence": ["\n\n"],
                          "genkey": "whimsy-mem-x"})
    assert sent["url"].endswith("/v1/chat/completions")
    body = sent["json"]
    assert body["messages"] == [{"role": "user", "content": "Summarize."}]
    assert "<|im_start|>" not in str(body) and "<think>" not in str(body)
    assert body["max_tokens"] == 40 and "max_length" not in body
    assert body["stop"] == ["\n\n"] and "stop_sequence" not in body
    assert body["genkey"] == "whimsy-mem-x" and body["temperature"] == 0.3
    assert body["stream"] is False


def test_truncated_comes_from_tokens_used_not_finish_reason():
    # KoboldCPP says "length" even when a stop ended the reply early.
    assert _ask("short", {"max_length": 50}, used=5)[0][1] is False
    assert _ask("long", {"max_length": 50}, used=50)[0][1] is True
