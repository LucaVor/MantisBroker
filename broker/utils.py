import logging
import threading
import requests

logger = logging.getLogger(__name__)

def start_kernel_output_watcher(broker_token: str, file_path: str = "/tmp/kernel_output.log", interval: float = 1.0) -> threading.Event:
    """
    Watches a log file inside a Docker container and prints new content.
    
    Args:
        broker_token: The broker token to identify the container
        file_path: Path to the log file inside the container
        interval: Polling interval in seconds
    
    Returns:
        A threading.Event that can be set to stop the watcher
    """
    from .dock import get_client
    from .config import BROKER_QUERY_PATH
    
    stop_event = threading.Event()

    try:
        container_request = requests.get(BROKER_QUERY_PATH.rstrip('/') + f"/{broker_token}/containerid/")
        
        if container_request.status_code != 200 and container_request.status_code != 404:
            logger.error(f"Failed to get container ID for kernel output watcher: {container_request.status_code}")
            return
        
        container_id = container_request.json().get('container_id')

        if not container_id:
            return
        
    except Exception as e:
        logger.error(f"Error fetching container ID for kernel output watcher: {e}")
        return
    
    def _watch(container_id):
        last_size = 0
        missing_logged = False

        try:
            client = get_client()
            container = client.containers.get(container_id)

        except Exception as e:
            logger.error(f"Failed to get container {container_id}: {e}")
            return
        
        while not stop_event.is_set():
            try:
                stat_result = container.exec_run(f"sh -c 'stat -c %s {file_path} 2>/dev/null || echo -1'")
                
                if stat_result.exit_code != 0:
                    current_size = -1

                else:
                    try:
                        current_size = int(stat_result.output.decode('utf-8').strip())
                    except ValueError:
                        current_size = -1

                if current_size == -1:
                    if not missing_logged:
                        logger.debug("Kernel output log '%s' not found in container yet.", file_path)
                        missing_logged = True

                    last_size = 0

                else:
                    missing_logged = False
                    
                    if current_size < last_size:
                        last_size = 0

                    if current_size > last_size:
                        bytes_to_read = current_size - last_size
                        read_cmd = f"tail -c {bytes_to_read} {file_path}"
                        read_result = container.exec_run(read_cmd)

                        if read_result.exit_code == 0 and read_result.output:
                            print(read_result.output.decode("utf-8", errors="replace"), end="", flush=True)
                            last_size = current_size

            except Exception as e:
                logger.debug("Kernel output watcher encountered an error: %s", e, exc_info=True)

            if stop_event.wait(interval):
                break

    threading.Thread(target=_watch, name="KernelOutputWatcher", daemon=True, args=(container_id,)).start()
    
    return stop_event
