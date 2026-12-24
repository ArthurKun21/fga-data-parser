import logging
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory
from typing import Any

import httpx
import jiter
from pydantic_core import to_json

logger = logging.getLogger(__name__)

RETRY_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 1
HTTP_TIMEOUT = httpx.Timeout(30.0)


@contextmanager
def staged_cache(directory: Path) -> Iterator[Path]:
    """Promote staged inputs and outputs together, rolling back failed replacements."""
    with TemporaryDirectory(dir=directory) as tmp:
        staging = Path(tmp) / "new"
        staging.mkdir()
        yield staging

        with ExitStack() as rollback:
            for source in sorted(staging.iterdir()):
                target = directory / source.name
                if target.exists():
                    # Keep the old file readable until the atomic replacement.
                    backup = Path(tmp) / target.name
                    try:
                        backup.hardlink_to(target)
                    except OSError:
                        # Some output volumes do not support hard links.
                        copy2(target, backup)
                    source.replace(target)
                    rollback.callback(backup.replace, target)
                else:
                    source.replace(target)
                    rollback.callback(target.unlink, missing_ok=True)
            rollback.pop_all()


def download_data(
    file_path: Path,
    url: str,
    *,
    force: bool = False,
    check_error: Callable[[httpx.Response], None] | None = None,
) -> Path:
    """Download url to file_path unless a cached copy exists (or force is set).

    The response is streamed to a temp file and renamed into place, so an
    interrupted download never poisons the cache. Raises RuntimeError if all
    retry attempts fail.
    """
    if not force and file_path.exists():
        logger.debug("Using cached %s", file_path)
        return file_path

    tmp_path = file_path.with_name(f"{file_path.name}.tmp")
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        try:
            with httpx.stream("GET", url, timeout=HTTP_TIMEOUT) as response:
                if check_error and response.is_error:
                    check_error(response)
                response.raise_for_status()
                with tmp_path.open("wb") as f:
                    for chunk in response.iter_bytes():
                        f.write(chunk)
        except (httpx.HTTPError, OSError) as error:
            logger.warning(
                "Error downloading %s (attempt %d/%d): %s",
                url,
                attempt,
                RETRY_ATTEMPTS,
                error,
            )
            if attempt < RETRY_ATTEMPTS:
                time.sleep(RETRY_DELAY_SECONDS)
            continue
        tmp_path.replace(file_path)
        return file_path

    tmp_path.unlink(missing_ok=True)
    msg = f"Failed to download {url} after {RETRY_ATTEMPTS} attempts"
    raise RuntimeError(msg)


def read_data(file_path: Path) -> Any:
    """Read a JSON document from disk."""
    return jiter.from_json(file_path.read_bytes())


def write_data(file_path: Path, data: Any) -> None:
    """Serialize data to JSON at file_path, newline-terminated."""
    # pydantic-core never appends a newline; without this, CI commits of the
    # JSON outputs land without one because the pre-commit end-of-file-fixer
    # only runs on developer checkouts.
    file_path.write_bytes(to_json(data, indent=2) + b"\n")
    logger.debug("Wrote %s", file_path)


def write_bytes(file_path: Path, data: bytes) -> None:
    """Write raw bytes to file_path."""
    if file_path.exists():
        file_path.unlink(missing_ok=True)
    file_path.write_bytes(data)
    logger.debug("Wrote %s", file_path)
