import asyncio
import websockets
import logging
from .config import BROKER_HOST
from .base_handlers import handle_message
import traceback
from .utils import start_kernel_output_watcher

logger = logging.getLogger(__name__)

async def connect_to_broker(broker_token: str, user_id: str):
    """
    Connects to the broker websocket and dispatches received messages to handlers.
    """
    headers = {"broker-token": broker_token, "user-id": user_id}
    stop_event = start_kernel_output_watcher(broker_token)
    
    try:
        async with websockets.connect(
            BROKER_HOST,
            additional_headers=headers,
            max_size=100 * 1024 * 1024 * 1024,
            ping_interval=20,
            ping_timeout=None,
            close_timeout=None,
        ) as websocket:
            print (f"Connected to broker at {BROKER_HOST}")

            while True:
                raw_message = await websocket.recv()
                await handle_message(websocket, raw_message)

                # try again, maybe session is available now
                if stop_event is None:
                    stop_event = start_kernel_output_watcher(broker_token)

    except websockets.exceptions.ConnectionClosedError:
        logger.info("Connection to broker closed.")

    except Exception as e:
        logger.exception(f"Error connecting to broker: {e}")

    finally:
        if stop_event:
            stop_event.set()