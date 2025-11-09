import asyncio
import pickle

from broker.base_handlers import handle_exec_proxy, _execute_docker_command


class DummyWebSocket:
    def __init__(self):
        self.sent = []

    async def send(self, data):
        self.sent.append(data)


def _decode_message(payload):
    return pickle.loads(payload)


def test_exec_response_chunks_large_output():
    """Test that large exec command outputs are chunked properly."""
    websocket = DummyWebSocket()
    
    # Mock large output (1 MB string)
    large_output = "A" * (1024 * 1024)
    
    # Mock message_data and patch _execute_docker_command
    message_data = {
        "reply_channel": "test-channel",
        "container_id": "fake-container",
        "args": [],
        "kwargs": {}
    }
    
    # Monkey patch _execute_docker_command to return large output
    original_exec = _execute_docker_command
    
    def mock_exec(msg_data):
        return [0, large_output]
    
    # Replace the function temporarily
    import broker.base_handlers as handlers
    handlers._execute_docker_command = mock_exec
    
    try:
        asyncio.run(handle_exec_proxy(websocket, message_data))
        
        # Should have metadata + multiple chunks
        assert len(websocket.sent) > 1, "Expected chunked response for large output"
        
        metadata = _decode_message(websocket.sent[0])
        assert metadata["reply_channel"] == "test-channel"
        assert metadata["message"]["chunked"] is True
        assert metadata["message"]["content"] is None
        assert metadata["message"]["exit_code"] == 0
        assert "message_id" in metadata["message"]
        
        # Collect chunks
        collected = bytearray()
        for raw in websocket.sent[1:]:
            chunk_message = _decode_message(raw)
            collected.extend(chunk_message["message"]["data"])
        
        # Verify reconstructed output
        assert collected.decode('utf-8') == large_output
        
    finally:
        # Restore original function
        handlers._execute_docker_command = original_exec


def test_exec_response_inline_small_output():
    """Test that small exec outputs are still sent inline."""
    websocket = DummyWebSocket()
    
    small_output = "Small output"
    
    message_data = {
        "reply_channel": "test-channel",
        "container_id": "fake-container",
        "args": [],
        "kwargs": {}
    }
    
    import broker.base_handlers as handlers
    original_exec = handlers._execute_docker_command
    
    def mock_exec(msg_data):
        return [0, small_output]
    
    handlers._execute_docker_command = mock_exec
    
    try:
        asyncio.run(handle_exec_proxy(websocket, message_data))
        
        # Should be inline (single message)
        assert len(websocket.sent) == 1
        
        response = _decode_message(websocket.sent[0])
        assert response["reply_channel"] == "test-channel"
        assert response["message"] == [0, small_output]
        assert "chunked" not in response["message"] or not response["message"].get("chunked")
        
    finally:
        handlers._execute_docker_command = original_exec
