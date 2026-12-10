import ast
import os
from pathlib import Path


def camera_url(env_name: str | None = None, config: Path | None = None) -> str:
    """Never execute a user's Python camera config or put credentials in CLI arguments."""
    value = os.environ.get(env_name or "CAMERA_RTSP_URL")
    if config is not None:
        tree = ast.parse(config.read_text())
        value = next((ast.literal_eval(node.value) for node in tree.body
                      if isinstance(node, ast.Assign) and any(
                          isinstance(target, ast.Name) and target.id == "RTSP_URL"
                          for target in node.targets)), None)
    if not isinstance(value, str) or not value.startswith(("rtsp://", "rtsps://")):
        raise ValueError("Provide an RTSP URL through the selected environment variable or camera config")
    return value
