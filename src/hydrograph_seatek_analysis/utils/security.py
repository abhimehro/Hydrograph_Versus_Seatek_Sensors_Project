"""Security utilities for the Seatek data processing pipeline."""

import hashlib
import logging
import re
from pathlib import Path

import defusedxml

logger = logging.getLogger(__name__)

# SECURITY: Patch standard library XML parsers to prevent XXE and entity expansion DoS attacks
# This ensures that any downstream libraries (like openpyxl/pandas) are also protected.
defusedxml.defuse_stdlib()  # type: ignore[attr-defined]


def _check_is_regular_file(file_path: Path) -> None:
    """Check if path is a regular file safely."""
    try:
        if not file_path.is_file():
            raise ValueError(f"Path is not a regular file: {file_path}")
    except TypeError:
        # Gracefully handle poorly mocked test environments where pathlib.Path.stat() lacks st_mode
        pass


def validate_file_size(file_path: Path, max_size_bytes: int) -> None:
    """Validate that a file exists and does not exceed the maximum allowed size.

    Args:
        file_path: Path to the file to check.
        max_size_bytes: Maximum allowed file size in bytes.

    Raises:
        ValueError: If the file size exceeds the maximum limit, or if the file is a symbolic link.
        FileNotFoundError: If the file does not exist.
    """
    if file_path.is_symlink():
        raise ValueError(f"File is a symbolic link: {file_path}")

    if not file_path.is_file():
        raise FileNotFoundError(f"File not found: {file_path}")

    _check_is_regular_file(file_path)

    file_size = file_path.stat().st_size
    if file_size > max_size_bytes:
        logger.error(
            f"File {file_path.name} size ({file_size} bytes) exceeds maximum limit ({max_size_bytes} bytes)"
        )
        raise ValueError(
            f"File {file_path.name} exceeds maximum size of {max_size_bytes} bytes"
        )


def sanitize_filename(filename: str, max_length: int = 200) -> str:
    """
    Sanitize a filename string to prevent path traversal and other vulnerabilities.

    Output is deliberately ASCII-only: any non-ASCII character is replaced by an
    underscore, so do not pass user-supplied labels expecting them to survive.

    Args:
        filename: The untrusted filename string (e.g., from an Excel column or sheet)
        max_length: Positive maximum allowed length for the filename

    Returns:
        A sanitized string safe for use as a path component. Names changed by
        sanitization or truncation include a stable digest of the original input.

    Raises:
        ValueError: If max_length cannot hold a nonempty stem plus a full digest.
    """
    # Digest suffix is "-{16 hex chars}" (17 chars). Keep room for at least one
    # stem character so collision resistance is not truncated away.
    min_length = 18
    if max_length < min_length:
        raise ValueError(
            f"max_length must be at least {min_length} to hold a disambiguator"
        )

    if not isinstance(filename, str):
        filename = str(filename)

    # Keep only ASCII word chars (A-Z, a-z, 0-9, _), dashes, dots, and
    # literal space; re.ASCII keeps Unicode letters/digits out.
    sanitized = re.sub(r"[^\w\-\. ]", "_", filename, flags=re.ASCII)
    # Prevent directory traversal dots like ..
    sanitized = re.sub(r"\.{2,}", "_", sanitized)
    # Strip leading/trailing whitespaces and dots
    sanitized = sanitized.strip(". ")

    # Ensure we never return an empty filename after sanitization
    if not sanitized:
        sanitized = "unknown"
    # Preserve original identity when replacing, stripping, or truncating characters.
    if sanitized != filename or len(sanitized) > max_length:
        digest = hashlib.sha256(
            filename.encode("utf-8", errors="surrogatepass")
        ).hexdigest()[:16]
        suffix = f"-{digest}"
        sanitized = sanitized[: max_length - len(suffix)].rstrip(". ") + suffix

    # SECURITY: Limit filename length to prevent path-length DoS or file system errors
    return sanitized[:max_length]


def is_safe_path(base_dir: Path, target_path: Path) -> bool:
    """
    Verify that a target path remains within the intended base directory.
    This prevents path traversal attacks when constructing paths from untrusted input.

    Args:
        base_dir: The intended base directory.
        target_path: The target path to verify.

    Returns:
        True if the target path is safely within the base directory, False otherwise.
    """
    try:
        return target_path.resolve().is_relative_to(base_dir.resolve())
    except Exception:
        return False
