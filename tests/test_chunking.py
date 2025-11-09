import asyncio
import pickle

from broker.base_handlers import _send_chunked_response


class DummyWebSocket:
    def __init__(self):
        self.sent = []

    async def send(self, data):
        self.sent.append(data)


def _decode_message(payload):
    return pickle.loads(payload)


def test_send_chunked_response_splits_large_payload(tmp_path):
    websocket = DummyWebSocket()
    large_payload = b"a" * 1024

    response = {
        "status_code": 200,
        "headers": {},
        "content": large_payload,
    }

    asyncio.run(
        _send_chunked_response(
            websocket,
            reply_channel="reply",
            response=response,
            chunk_size=128,
            max_inline=64,
        )
    )

    assert len(websocket.sent) == 1 + 8

    metadata = _decode_message(websocket.sent[0])
    assert metadata["reply_channel"] == "reply"
    assert metadata["message"]["chunked"] is True
    assert metadata["message"]["total_chunks"] == 8
    assert metadata["message"]["content_length"] == len(large_payload)

    collected = bytearray()

    for expected_index, raw in enumerate(websocket.sent[1:]):
        chunk_message = _decode_message(raw)
        chunk = chunk_message["message"]

        assert chunk["message_id"] == metadata["message"]["message_id"]
        assert chunk["chunk_index"] == expected_index
        collected.extend(chunk["data"])

    assert collected == large_payload


def test_send_chunked_response_zero_length():
    websocket = DummyWebSocket()

    response = {
        "status_code": 204,
        "headers": {},
        "content": b"",
    }

    asyncio.run(
        _send_chunked_response(
            websocket,
            reply_channel="reply",
            response=response,
            chunk_size=128,
            max_inline=64,
        )
    )

    assert len(websocket.sent) == 1
    metadata = _decode_message(websocket.sent[0])
    assert metadata["message"]["total_chunks"] == 0
    assert metadata["message"]["content_length"] == 0