import asyncio

import pytest

from astrbot.api.message_components import Plain, Reply
from astrbot.core.platform.sources.weixin_oc.weixin_oc_adapter import WeixinOCAdapter


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reference", "expected"),
    [
        pytest.param(
            {"msg_id": 42, "create_time_ms": 1_800_000_002_000},
            ("42", "user", "CCC", "exact-message-id"),
            id="exact-id-beats-nearer-bot-message",
        ),
        pytest.param(
            {"message_id": "42"},
            ("42", "user", "CCC", "exact-message-id"),
            id="exact-id-without-timestamp",
        ),
        pytest.param(
            {"msg_id": "unavailable", "create_time_ms": 1_800_000_002_000},
            ("bot-b", "bot", "response B", "nearest-message-by-timestamp"),
            id="timestamp-fallback-when-id-not-cached",
        ),
        pytest.param(
            {"create_time_ms": 1_800_000_002_000},
            ("bot-b", "bot", "response B", "nearest-message-by-timestamp"),
            id="legacy-timestamp-only-reference",
        ),
        pytest.param(
            {"msg_id": "other-room"},
            None,
            id="no-cross-session-lookup",
        ),
        pytest.param(
            {"msg_id": 42, "text_item": {"text": "direct quoted text"}},
            ("42", "unknown", "direct quoted text", "direct-ref-msg"),
            id="direct-text-remains-authoritative",
        ),
    ],
)
async def test_weixin_quote_resolves_identity_before_timestamp(reference, expected):
    queue = asyncio.Queue()
    adapter = WeixinOCAdapter(
        {"id": "test-weixin", "type": "weixin_oc"}, {"settings": {}}, queue
    )
    await adapter._handle_inbound_message(
        {
            "from_user_id": "user",
            "msg_id": 42,
            "create_time_ms": 1_800_000_000_388,
            "item_list": [{"type": 1, "text_item": {"text": "CCC"}}],
        }
    )
    queue.get_nowait()
    adapter._cache_recent_message(
        "user",
        message_id="bot-b",
        sender_id="bot",
        sender_nickname="bot",
        timestamp=1_800_000_000,
        timestamp_ms=1_800_000_000_812,
        components=[Plain("response B")],
        message_str="response B",
    )
    adapter._cache_recent_message(
        "other-user",
        message_id="other-room",
        sender_id="other-user",
        sender_nickname="other-user",
        timestamp=1_800_000_001,
        timestamp_ms=1_800_000_001_990,
        components=[Plain("other conversation")],
        message_str="other conversation",
    )
    await adapter._handle_inbound_message(
        {
            "from_user_id": "user",
            "msg_id": "quote",
            "create_time_ms": 1_800_000_003_000,
            "item_list": [
                {
                    "type": 1,
                    "text_item": {"text": "/help"},
                    "ref_msg": {"message_item": {"type": 1, **reference}},
                },
            ],
        }
    )
    message = queue.get_nowait().message_obj
    replies = [part for part in message.message if isinstance(part, Reply)]
    if expected is None:
        assert replies == []
        assert not message.is_reply
    else:
        assert len(replies) == 1
        reply = replies[0]
        assert (
            reply.id,
            reply.sender_id,
            reply.message_str,
            message.reply_to["strategy"],
        ) == expected
        assert message.is_reply
    assert message.message_str == "/help"
