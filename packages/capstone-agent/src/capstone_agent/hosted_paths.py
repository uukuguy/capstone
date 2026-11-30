"""Resource paths shared by hosted applications."""

import os
from pathlib import Path


def hosted_application_root() -> Path:
    """Resolve the host resource tree for source checkouts and wheel installs."""
    configured = os.environ.get("CAPSTONE_REPO_ROOT")
    if configured:
        return Path(configured).resolve()
    source = Path(__file__).resolve().parents[4]
    packaged = Path("/app")
    if not (source / "configs/runtime").is_dir() and (packaged / "configs/runtime").is_dir():
        return packaged
    return source
