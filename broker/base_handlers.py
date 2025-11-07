from .dock import make_request, get_client
import logging
import pickle
import traceback
import types
import asyncio

logger = logging.getLogger(__name__)

MESSAGE_HANDLERS = {}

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
        print("Received message of type:", message_type)
        message_payload = message_data.get("message", {})
        print("Message payload:", message_payload)

        if not message_type:
            logger.warning(f"Received message without 'type' field: {message_data}")
            await handle_unknown_type(websocket, message_payload)
            return

        handler = MESSAGE_HANDLERS.get(message_type)

        if handler:
            print("Has specific handler for type:", message_type)
            await handler(websocket, message_payload)
        else:
            print("No specific handler for type:", message_type)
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
    print("Handling docker proxy message, reply channel:", reply_channel)
    
    loop = asyncio.get_event_loop()
    response = await loop.run_in_executor(None, make_request, message_data)
    
    print("Docker proxy response:", response)
    print("Docker proxy response type:", type(response))
    print("Docker proxy response content:", str(response))

    response_payload = {
        "reply_channel": reply_channel,
        "message": response
    }
    
    await websocket.send(pickle.dumps(response_payload))

@register_handler("broker.proxied.exec")
async def handle_exec_proxy(websocket, message_data: dict):
    """
    Handles messages of type 'broker.proxied.exec'.
    Sends the response using pickle serialization.
    Run in executor to prevent blocking the event loop.
    """
    reply_channel = message_data.get("reply_channel")
    
    loop = asyncio.get_event_loop()
    response = await loop.run_in_executor(
        None, 
        _execute_docker_command, 
        message_data
    )
    
    print(response)

    response_payload = {
        "reply_channel": reply_channel,
        "message": response
    }
    
    await websocket.send(pickle.dumps(response_payload))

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