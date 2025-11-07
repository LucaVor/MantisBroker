import docker
from docker.errors import DockerException
import requests
import requests.exceptions
from typing import Dict, Tuple, Any
from .config import BROKER_QUERY_PATH
import io
import tarfile
import tempfile
import os
import logging

logger = logging.getLogger(__name__)

def get_client () -> docker.DockerClient:
    """
    Returns a Docker client instance connected to the Docker daemon.
    
    Raises:
        DockerException: If the Docker client cannot be initialized.
    """
    client = docker.from_env()
    return client

def healthy ():
    """
    Check if the Docker client can connect to the Docker daemon.
    Returns True if healthy, False otherwise.
    """
    try:
        response = make_request({
            'method': 'GET',
            'path': '/version/',
            'headers': {'Accept': 'application/json'},
            'GET': {},
            'POST': {},
            'body': b''
        })

        return response["status_code"] == 200

    except docker.errors.DockerException as e:
        logger.error (f"Docker health check failed due to DockerException: {e}")
        return False
    
    except Exception as e:
        logger.error (f"Docker health check failed due to an unexpected exception: {e}")
        return False
    
def make_request(representation: Dict[str, Any]) -> Tuple[int, Dict[str, str], bytes]:
    """
    Forwards an HTTP-like request to the Docker daemon API.

    Args:
        representation (Dict[str, Any]): A dictionary containing request details.
            Expected keys: 'method', 'path', 'headers', 
                           'GET' (params), 'POST' (data), 'body'.
                           Other keys like 'broker_token', 'FILES', 'reply_channel' are ignored.

    Returns:
        A tuple (status_code: int, headers: Dict[str, str], body_content: bytes)
        representing the Docker API's HTTP response.

    Raises:
        ConnectionError: If connection to Docker daemon or API fails during request.
        DockerException: If Docker client cannot be initialized.
        ValueError: If 'path' or 'method' is invalid or missing, or other inputs are malformed.
        RuntimeError: For other unexpected errors during request processing.
    """
    def validate_typing (value: Any, expected_type: type, name: str):
        if value is None or not isinstance(value, expected_type):
            raise ValueError(f"Expected '{name}' to be of type {expected_type.__name__}, got {type(value).__name__} instead.")

    try:
        client = get_client ().api
        logger.debug ("Initialized Docker API client successfully.")
        
    except DockerException as e:
        raise DockerException(f"Could not initialize Docker API client: {e}") from e

    method = representation.get('method')
    path = representation.get('path')
    req_headers = representation.get('headers', {})
    params = representation.get('GET', {})
    post_data = representation.get('POST', {})
    body_bytes = representation.get('body', b'')

    validate_typing (method, str, 'method')
    validate_typing (path, str, 'path')
    validate_typing (req_headers, dict, 'headers')
    validate_typing (params, dict, 'GET')
    validate_typing (post_data, dict, 'POST')
    validate_typing (body_bytes, bytes, 'body')

    logger.debug ("Validated request parameters successfully.")

    method = method.upper()

    path = os.path.normpath(path).lstrip('/')
    if not path.startswith('/'):
        path = '/' + path

    # values to send into request
    payload_json = None
    payload_data = None 

    # if body is provided, it is the primary payload
    if body_bytes is not None:
        payload_data = body_bytes

    # post data may be JSON or form data
    elif post_data is not None: 
        content_type = req_headers.get('Content-Type', '').lower()

        if content_type.startswith('application/json'):
            payload_json = post_data
        else:
            payload_data = post_data

    logger.debug ("Formatted payload for request.")
    
    # parse the path to ensure it's a valid Docker API endpoint
    try:
        target_url = client._url(path, versioned_api=False)
    except Exception as e: 
        raise ValueError(f"Invalid 'path' format for Docker API: {path}. Error: {e}") from e

    kwargs_for_request = {
        'params': params,
        'headers': req_headers,
        'timeout': client.timeout,
    }

    if payload_json is not None:
        kwargs_for_request['json'] = payload_json

    elif payload_data is not None:
        kwargs_for_request['data'] = payload_data

    # Assert that the method is allowed
    allowed_methods = ['GET', 'POST', 'PUT', 'DELETE', 'HEAD', 'OPTIONS', 'PATCH']
    if method not in allowed_methods:
        raise ValueError(f"Unsupported HTTP method: {method}")

    try:
        response = client.request(method.lower(),
                                  target_url,
                                  **kwargs_for_request)
        
        logger.info (f"Made request to Docker API endpoint '{path}' with method '{method}'.")

        return {
            'status_code': response.status_code,
            'headers': dict(response.headers),
            'content': response.content
        }

    except requests.exceptions.RequestException as e:
        raise ConnectionError(f"Request to Docker API endpoint '{path}' failed: {e}") from e
    
    except Exception as e:
        raise RuntimeError(f"An unexpected error occurred while making request to Docker API endpoint '{path}': {e}") from e
    
def archive_file_into(broker_token: str, file_path: str, target_path: str) -> None:
    """
    Archives a file into a Docker container by sending it in chunks,
    then reconstructing it inside the container.

    Args:
        broker_token (str): The broker token to identify the container.
        file_path (str): The path to the file on the host machine.
        target_path (str): The destination path inside the container.

    Raises:
        DockerException: If the Docker client cannot be initialized or if the operation fails.
    """
    import time
    import gc
    
    CHUNK_SIZE = 5 * 1024 * 1024
    DELAY_BETWEEN_CHUNKS = 0.05
    
    # get the container id from the broker API
    container_request = requests.get(BROKER_QUERY_PATH.rstrip('/') + f"/{broker_token}/containerid/")
    if container_request.status_code != 200:
        logger.error(f"Failed to retrieve container ID for broker token '{broker_token}': {container_request.text}")
        return

    # validate the response
    container_id = container_request.json().get('container_id')
    if not isinstance(container_id, str) or not container_id:
        logger.error(f"Invalid container ID retrieved for broker token '{broker_token}': {container_id}")
        return

    # file_path must be an absolute, normalized path
    file_path = os.path.abspath(os.path.normpath(file_path))
    
    if not os.path.isfile(file_path):
        logger.error(f"File not found: {file_path}")
        return
    
    file_size = os.path.getsize(file_path)
    file_name = os.path.basename(file_path)
    
    # Use /tmp as the target directory, which exists in most containers
    target_path = os.path.join('/tmp', target_path.lstrip('/'))
    target_path = os.path.normpath(target_path)
    if not target_path.startswith('/'):
        target_path = '/' + target_path

    # get docker information
    client = get_client()
    container = client.containers.get(container_id)
    
    print(f"Uploading '{file_name}' ({file_size:,} bytes) to container '{container_id[:12]}'...")
    
    chunk_prefix = f"mantis_chunk_{int(time.time())}_{os.getpid()}"
    chunk_dir = "/tmp"
    
    chunk_num = 0
    bytes_sent = 0
    last_progress_print = 0
    
    try:
        with open(file_path, 'rb') as f:
            while True:
                chunk_data = f.read(CHUNK_SIZE)
                if not chunk_data:
                    break
                
                chunk_size = len(chunk_data)
                chunk_name = f"{chunk_prefix}.part{chunk_num:04d}"
                
                tar_buffer = io.BytesIO()
                with tarfile.open(fileobj=tar_buffer, mode='w') as tar:
                    tarinfo = tarfile.TarInfo(name=chunk_name)
                    tarinfo.size = chunk_size
                    tar.addfile(tarinfo, io.BytesIO(chunk_data))
                
                tar_buffer.seek(0)
                tar_data = tar_buffer.read()
                
                max_retries = 3
                for attempt in range(max_retries):
                    try:
                        container.put_archive(path=chunk_dir, data=tar_data)
                        break

                    except Exception as e:
                        if attempt == max_retries - 1:
                            raise

                        logger.warning(f"Retry {attempt + 1}/{max_retries} for chunk {chunk_num}: {e}")
                        time.sleep(0.5)
                
                tar_buffer.close()
                del tar_data
                del chunk_data
                
                bytes_sent += chunk_size
                chunk_num += 1
                
                progress = (bytes_sent / file_size) * 100
                if progress - last_progress_print >= 1.0 or bytes_sent == file_size:
                    print(f"  Progress: {progress:.1f}% ({bytes_sent:,} / {file_size:,} bytes) - Chunk {chunk_num}")
                    last_progress_print = progress
                
                time.sleep(DELAY_BETWEEN_CHUNKS)
                
                if chunk_num % 50 == 0:
                    gc.collect()
    
    except Exception as e:
        logger.error(f"Failed to upload chunks: {e}")

        try:
            cleanup_cmd = f"rm -f {chunk_dir}/{chunk_prefix}.part*"
            container.exec_run(cleanup_cmd, detach=True)
        except:
            pass

        raise
    
    print(f"Upload complete. Sent {chunk_num} chunks.")
    print(f"Reconstructing file in container at '{target_path}'...")
    
    # Construct the reconstruction command
    reconstruct_cmd = (
        f"sh -c '"
        f"mkdir -p \"$(dirname \"{target_path}\")\" && "
        f"cat {chunk_dir}/{chunk_prefix}.part* > \"{target_path}\" && "
        f"rm -f {chunk_dir}/{chunk_prefix}.part* && "
        f"echo \"File reconstructed successfully at {target_path}\"'"
    )
    
    # Execute the reconstruction command
    try:
        exec_result = container.exec_run(reconstruct_cmd, detach=False)
        
        if exec_result.exit_code == 0:
            print(f"✓ File successfully archived to '{target_path}' in container '{container_id[:12]}'")
            if exec_result.output:
                output_str = exec_result.output.decode('utf-8', errors='replace').strip()
                if output_str:
                    print(f"  Container output: {output_str}")

        else:
            logger.error(f"Failed to reconstruct file in container. Exit code: {exec_result.exit_code}")
            if exec_result.output:
                error_output = exec_result.output.decode('utf-8', errors='replace').strip()
                logger.error(f"  Error output: {error_output}")
                
    except Exception as e:
        logger.error(f"Failed to reconstruct file: {e}")
        raise