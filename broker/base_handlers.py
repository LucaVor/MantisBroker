from .dock import make_request, get_client
from .config import BROKER_CHUNK_SIZE_BYTES, BROKER_MAX_INLINE_PAYLOAD_BYTES
import logging
import pickle
import traceback
import types
import asyncio
import math
import secrets
import hashlib

logger = logging.getLogger(__name__)

MESSAGE_HANDLERS = {}


async def _send_pickled(websocket, payload: dict):
    """Serialize the payload with pickle and push it through the websocket."""
    await websocket.send(pickle.dumps(payload))


def _prepare_headers(headers):
    """Return a mutable copy of the headers dict (or an empty one)."""
    if isinstance(headers, dict):
        return dict(headers)
    return {}


async def _send_chunked_response(
    websocket,
    reply_channel: str,
    response: dict,
    *,
    chunk_size: int,
    max_inline: int,
):
    """Send a large docker proxy response across multiple websocket frames."""
    content = response.get("content", b"") or b""

    if isinstance(content, memoryview):
        content = content.tobytes()

    elif not isinstance(content, (bytes, bytearray)):
        content = bytes(content)

    total_length = len(content)
    chunk_size = max(1, chunk_size)
    total_chunks = math.ceil(total_length / chunk_size) if total_length else 0

    headers = _prepare_headers(response.get("headers"))
    headers.setdefault("X-Mantis-Chunked", "true")
    headers["X-Mantis-Content-Length"] = str(total_length)

    message_id = secrets.token_hex(16)
    checksum = hashlib.sha256(content).hexdigest() if total_length else None

    metadata_message = {
        "reply_channel": reply_channel,
        "message": {
            key: value
            for key, value in response.items()
            if key != "content"
        }
    }

    metadata_message["message"].update(
        {
            "content": None,
            "chunked": True,
            "message_id": message_id,
            "total_chunks": total_chunks,
            "chunk_size": chunk_size,
            "content_length": total_length,
            "max_inline": max_inline,
            "checksum_sha256": checksum,
            "headers": headers,
        }
    )

    await _send_pickled(websocket, metadata_message)

    if total_chunks == 0:
        return

    for index in range(total_chunks):
        start = index * chunk_size
        end = start + chunk_size
        chunk_bytes = bytes(content[start:end])

        chunk_payload = {
            "reply_channel": reply_channel,
            "message": {
                "chunked": True,
                "message_id": message_id,
                "chunk_index": index,
                "is_last": index == total_chunks - 1,
                "data": chunk_bytes,
            },
        }

        await _send_pickled(websocket, chunk_payload)

        # yield control to avoid starving the event loop during very large transfers.
        if (index + 1) % 64 == 0:
            await asyncio.sleep(0)

def register_handler(message_type):
    """
    Decorator to register a handler for a specific message type.
    """
    def decorator(func):
        MESSAGE_HANDLERS[message_type] = func
        return func
    
    return decorator

async def handle_message(websocket, raw_message):
    """
    Parses a raw message (pickled bytes), identifies its type, and dispatches to the appropriate handler.
    """
    try:
        message_data = pickle.loads(raw_message)
        message_type = message_data.get("type")
        message_payload = message_data.get("message", {})

        if not message_type:
            logger.warning(f"Received message without 'type' field: {message_data}")
            await handle_unknown_type(websocket, message_payload)
            return

        handler = MESSAGE_HANDLERS.get(message_type)

        if handler:
            await handler(websocket, message_payload)
        else:
            await handle_default(websocket, message_type, message_payload)

        logger.info(f"Request of '{message_type}' type processed successfully")

    except pickle.UnpicklingError:
        logger.error(f"Could not unpickle message: {raw_message}")

    except Exception as e:
        logger.error(f"Error handling request. Exception: {e}")
        logger.debug (traceback.format_exc())

async def handle_default(websocket, message_type: str, message_data: dict):
    """
    Default handler for message types that don't have a specific handler.
    """
    logger.info(f"No specific handler for type '{message_type}'. Message: {message_data}")

async def handle_unknown_type(websocket, message_data: dict):
    """
    Handler for messages where the 'type' field is missing.
    """
    logger.warning(f"Received message with no 'type' field: {message_data}")

@register_handler("broker.proxied.docker")
async def handle_docker_proxy(websocket, message_data: dict):
    """
    Handles messages of type 'broker.proxied.docker'.
    Sends the response using pickle serialization.
    Run in executor to prevent blocking the event loop.
    """
    reply_channel = message_data.get("reply_channel")
    
    loop = asyncio.get_event_loop()
    response = await loop.run_in_executor(None, make_request, message_data)

    content = response.get("content", b"") or b""
    inline_limit = BROKER_MAX_INLINE_PAYLOAD_BYTES

    if isinstance(content, (bytes, bytearray, memoryview)) and len(content) > inline_limit:
        await _send_chunked_response(
            websocket,
            reply_channel,
            response,
            chunk_size=BROKER_CHUNK_SIZE_BYTES,
            max_inline=inline_limit,
        )
        return

    response_payload = {
        "reply_channel": reply_channel,
        "message": response
    }

    await _send_pickled(websocket, response_payload)



@register_handler("broker.proxied.exec")
async def handle_exec_proxy(websocket, message_data: dict):
    """
    Handles messages of type 'broker.proxied.exec'.
    Sends the response using pickle serialization, with chunking for large payloads.
    Run in executor to prevent blocking the event loop.
    """
    reply_channel = message_data.get("reply_channel")
    
    loop = asyncio.get_event_loop()
    response = await loop.run_in_executor(
        None, 
        _execute_docker_command, 
        message_data
    )
    
    response_payload = {
        "reply_channel": reply_channel,
        "message": response
    }
    
    pickled_payload = pickle.dumps(response_payload)
    inline_limit = BROKER_MAX_INLINE_PAYLOAD_BYTES
    
    if len(pickled_payload) > inline_limit:
        exit_code, output = response
        
        if isinstance(output, str):
            output_bytes = output.encode('utf-8')
        elif isinstance(output, list):
            output_bytes = ''.join(output).encode('utf-8')
        elif isinstance(output, (bytes, bytearray)):
            output_bytes = bytes(output)
        else:
            output_bytes = str(output).encode('utf-8')
        
        chunked_response = {
            "exit_code": exit_code,
            "content": output_bytes,
            "headers": {"X-Mantis-Exec": "true"},
        }
        
        await _send_chunked_response(
            websocket,
            reply_channel,
            chunked_response,
            chunk_size=BROKER_CHUNK_SIZE_BYTES,
            max_inline=inline_limit,
        )
        return
    
    await _send_pickled(websocket, response_payload)

def _execute_docker_command(message_data: dict):
    """
    Synchronous helper function to execute Docker commands.
    Runs in thread pool via run_in_executor.
    """
    client = get_client()
    
    # run command in the specified container
    container = client.containers.get(message_data.get("container_id"))
    result = container.exec_run(*message_data.get("args", []),
                                **message_data.get("kwargs", {}))
    
    result_output = result.output

    if result_output is None:
        result_output = ""
    elif isinstance(result_output, (bytes, bytearray)):
        result_output = result_output.decode('utf-8', errors='replace')
    elif isinstance(result_output, str):
        pass
    elif isinstance(result_output, types.GeneratorType) or (hasattr(result_output, '__iter__') and not isinstance(result_output, (bytes, bytearray, str))):
        stream_obj = result_output
        collected_chunks = []

        for chunk in stream_obj:
            if isinstance(chunk, (bytes, bytearray)):
                chunk = chunk.decode('utf-8', errors='replace')

            collected_chunks.append(chunk)

        if hasattr(stream_obj, 'close'):
            try:
                stream_obj.close()
            except Exception:
                logger.debug("Failed to close exec stream.", exc_info=True)

        result_output = collected_chunks
        
    else:
        result_output = str(result_output)

    return [result.exit_code, result_output]