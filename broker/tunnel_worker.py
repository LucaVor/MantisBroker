import asyncio
import websockets
import logging
from .config import BROKER_HOST
from .base_handlers import handle_message
import traceback

logger = logging.getLogger(__name__)

async def connect_to_broker(broker_token: str, user_id: str):
    """
    Connects to the broker websocket and dispatches received messages to handlers.
    """
    headers = {"broker-token": broker_token, "user-id": user_id}
    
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

    except websockets.exceptions.ConnectionClosedError:
        logger.info("Connection to broker closed.")

    except Exception as e:
        logger.exception(f"Error connecting to broker: {e}")