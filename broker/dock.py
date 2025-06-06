import docker
from docker.errors import DockerException
import requests.exceptions
from typing import Dict, Tuple, Any
from .config import BROKER_QUERY_PATH
import io
import tarfile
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
    Archives a file into a Docker container.

    Args:
        container_id (str): The ID of the Docker container.
        file_path (str): The path to the file on the host machine.
        target_path (str): The destination path inside the container.

    Raises:
        DockerException: If the Docker client cannot be initialized or if the operation fails.
    """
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

    # Use /tmp as the target directory, which exists in most containers
    target_path = os.path.join('/tmp', target_path.lstrip('/'))
    target_path = os.path.normpath(target_path)
    if not target_path.startswith('/'):
        target_path = '/' + target_path

    # get docker information
    client = get_client()
    container = client.containers.get(container_id)

    # dump information into tar stream and send it to the container
    tarstream = io.BytesIO()
    with tarfile.open(fileobj=tarstream, mode='w') as tar:
        tar.add(file_path, arcname=os.path.basename(target_path))
    
    tarstream.seek(0)

    success = container.put_archive(path=os.path.dirname(target_path), data=tarstream)

    if success:
        print (f"Archived file '{file_path}' into container '{container_id}' at '{target_path}'.")
    else:
        logger.error(f"Failed to archive file '{file_path}' into container '{container_id}' at '{target_path}'.")