"""
* SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
* SPDX-License-Identifier: Apache-2.0
*
* Licensed under the Apache License, Version 2.0 (the "License");
* you may not use this file except in compliance with the License.
* You may obtain a copy of the License at
*
* https://www.apache.org/licenses/LICENSE-2.0
*
* Unless required by applicable law or agreed to in writing, software
* distributed under the License is distributed on an "AS IS" BASIS,
* WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
* See the License for the specific language governing permissions and
* limitations under the License.
"""

__all__ = ["extract_payload", "read_new_lines", "read_surface_image", "request_snapshot"]

import array
import ctypes
import itertools
import json
import os
import struct
import time
from ctypes import wintypes
from functools import lru_cache

# Wire contract with the RTX Remix runtime (dxvk-remix `documentation/AgenticRemix.md`). Renaming either side
# breaks the feature silently, so these are literals rather than settings.
_TRIGGER_WINDOW_CLASS = "RemixVisibleSetDump"
_TRIGGER_MESSAGE_NAME = "UWM_REMIX_VISIBLE_SET_DUMP"
_LOG_MARKER = "RemixVisibleSet"
_LOG_FILE_NAME = "remix-dxvk.log"

# The runtime writes its log under the game's working directory, a few levels above its executable
# (`<game>/bin/.trex/NvRemixBridge.exe` for bridged games). Bounded so the walk cannot wander.
_LOG_RELATIVE_DIR = ("rtx-remix", "logs")
_LOG_SEARCH_DEPTH = 5

_HWND_MESSAGE = -3
_ERROR_ACCESS_DENIED = 5
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_IMAGE_PATH_CHARS = 32768
_POLL_INTERVAL_S = 0.005

# The id travels as a uint32, in the low half of the message's WPARAM; 0 is skipped so a zeroed message cannot look
# like a request.
_MAX_REQUEST_ID = 0xFFFFFFFF
_request_ids = itertools.count(1)
# Request flags, sent in bits 32 to 39 of the WPARAM.
_FLAGS_SHIFT = 32
_IN_VIEW_ONLY = 1
_SAVE_IMAGE = 2
# The detail level, sent in bits 40 to 47. Standard is the lowest level that holds every field the tools read, and
# asking for it by number keeps the answer the same whatever `rtx.visibleSetDump.detailLevel` is set to.
_DETAIL_SHIFT = 40
_DETAIL_STANDARD = 2
# The surface-index image starts with its width and its height, then holds one surface index for each pixel.
_IMAGE_SIZE = struct.Struct("<II")


# The return type is a string because `ctypes.WinDLL` does not exist off Windows, where the docs build imports this.
@lru_cache(maxsize=1)
def _win32() -> "tuple[ctypes.WinDLL, ctypes.WinDLL] | None":
    """
    Bind the Win32 entry points the transport needs.

    Returns:
        The `(user32, kernel32)` DLLs with argtypes applied, or None on a platform without them.
    """
    if os.name != "nt":
        return None
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    # Without argtypes ctypes truncates an HWND to 32 bits on x64 and addresses the wrong window.
    user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterWindowMessageW.restype = wintypes.UINT
    user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowExW.restype = wintypes.HWND
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    return user32, kernel32


def _find_trigger_window() -> int | None:
    """
    Find the runtime's message-only request window.

    Returns:
        The window handle, or None when no game runs with `rtx.visibleSetDump.enable` set. The runtime creates the
        window only while the option is on, so the two cases cannot be told apart.
    """
    api = _win32()
    if api is None:
        return None
    user32, _ = api
    return user32.FindWindowExW(wintypes.HWND(_HWND_MESSAGE), None, _TRIGGER_WINDOW_CLASS, None) or None


def _post_request(hwnd: int, wparam: int) -> bool:
    """
    Ask the runtime for one snapshot.

    Args:
        hwnd: The runtime's request window.
        wparam: The request's id, flags and detail level, packed as the constants above say.

    Returns:
        True when Windows accepted the message; False when the window died between the lookup and the post.

    Raises:
        PermissionError: Windows refused to deliver the message, as it does from a process that is not elevated to
            one that is.
    """
    user32, _ = _win32()
    message_id = user32.RegisterWindowMessageW(_TRIGGER_MESSAGE_NAME)
    if not message_id:
        return False
    if user32.PostMessageW(wintypes.HWND(hwnd), message_id, wparam, 0):
        return True
    if ctypes.get_last_error() == _ERROR_ACCESS_DENIED:
        raise PermissionError
    return False


def _game_image_path(hwnd: int) -> str | None:
    """
    Get the executable path of the process that owns a window.

    Args:
        hwnd: The window to look up.

    Returns:
        The executable path, or None when the process cannot be queried.
    """
    user32, kernel32 = _win32()
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    if not pid.value:
        return None
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return None
    try:
        buffer = ctypes.create_unicode_buffer(_IMAGE_PATH_CHARS)
        size = wintypes.DWORD(_IMAGE_PATH_CHARS)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return None
        return buffer.value or None
    finally:
        kernel32.CloseHandle(handle)


def _find_log_path(hwnd: int) -> str | None:
    """
    Locate the log the runtime names its answer in.

    `DXVK_LOG_PATH` wins when a log is there, because the runtime then writes there and the default location may hold
    a stale log. The variable is read from the Toolkit's environment, which may not be the game's, so without a log
    there it is ignored. Otherwise the log is searched for above the game's executable.

    Args:
        hwnd: The runtime's request window, used to identify the game process.

    Returns:
        The log file path, or None when no candidate exists.
    """
    override = os.environ.get("DXVK_LOG_PATH")
    if override and os.path.isfile(os.path.join(override, _LOG_FILE_NAME)):
        return os.path.join(override, _LOG_FILE_NAME)
    image = _game_image_path(hwnd)
    if not image:
        return None
    directory = os.path.dirname(image)
    for _ in range(_LOG_SEARCH_DEPTH):
        candidate = os.path.join(directory, *_LOG_RELATIVE_DIR, _LOG_FILE_NAME)
        if os.path.isfile(candidate):
            return candidate
        parent = os.path.dirname(directory)
        if parent == directory:
            break
        directory = parent
    return None


def read_new_lines(path: str, offset: int) -> tuple[list[str], int]:
    """
    Read the complete lines written to a log past an offset.

    Args:
        path: The log being tailed.
        offset: The byte position returned by the previous call.

    Returns:
        The new lines and the offset to resume from. A partial last line is left for the next call, and a log that
        shrank is read from the start, because the runtime truncates its log when the game launches.
    """
    try:
        size = os.path.getsize(path)
    except OSError:
        return [], offset
    if size < offset:
        offset = 0
    if size == offset:
        return [], offset
    try:
        with open(path, "rb") as handle:
            handle.seek(offset)
            chunk = handle.read(size - offset)
    except OSError:
        return [], offset
    end = chunk.rfind(b"\n")
    if end < 0:
        return [], offset
    return chunk[: end + 1].decode("utf-8", errors="replace").splitlines(), offset + end + 1


def extract_payload(line: str, request_id: int) -> str | None:
    """
    Get the JSON part of a log line that answers a request.

    Args:
        line: A line of the runtime log, including the logger's timestamp and level prefix.
        request_id: The id the answer must carry.

    Returns:
        The JSON that names the snapshot file, or None when the line does not answer this request.
    """
    # The trailing space stops `id=4` from accepting the answer to request 42.
    marker = f"{_LOG_MARKER} id={request_id} "
    index = line.find(marker)
    if index < 0:
        return None
    return line[index + len(marker) :]


def _read_snapshot(payload: str, request_id: int) -> tuple[dict | None, str | None]:
    """
    Read the snapshot file a log line names.

    Args:
        payload: The JSON part of the answering log line, from `extract_payload`.
        request_id: The id the snapshot must answer.

    Returns:
        The snapshot and None on success, or None and a reason a person can act on.
    """
    try:
        answer = json.loads(payload)
    except json.JSONDecodeError:
        answer = None
    if not isinstance(answer, dict):
        return None, f"The game's answer does not name a snapshot file: {payload}"
    path = answer.get("file")
    if not isinstance(path, str) or not path:
        return None, f"The game could not write its snapshot: {answer.get('error', payload)}"
    try:
        # The runtime finishes the file before it logs the line that names it.
        with open(path, encoding="utf-8") as handle:
            snapshot = json.load(handle)
    except OSError as e:
        return None, f"The game's snapshot file could not be read: {e}"
    except ValueError as e:
        # Text that is not UTF-8 raises a ValueError too.
        return None, f"The game's snapshot is not valid JSON: {e}"
    if not isinstance(snapshot, dict):
        return None, "The game's snapshot is not valid JSON: it is not an object"
    # The runtime writes every answer to the same file, so a request from anyone else replaces this one's.
    if snapshot.get("requestId") != request_id:
        return None, "Another request replaced the game's snapshot before it was read. Ask again."
    return snapshot, None


def read_surface_image(saved: dict | None) -> tuple[int, int, array.array] | None:
    """
    Read the surface-index image the runtime saved with a snapshot.

    Args:
        saved: The snapshot's `surfaceImage`, which names the file and the size of the header before its first pixel,
            or None when the runtime saved no image.

    Returns:
        The image's width, its height and its pixels, row by row from the top left, each the surface index of the
        instance the pixel shows. None when there is no image, when the snapshot does not name it by a text path and a
        whole header size, or when its file cannot be read or does not hold width times height pixels.
    """
    if not isinstance(saved, dict):
        return None
    path, header_bytes = saved.get("path"), saved.get("headerBytes")
    # `open()` also takes the descriptor of an open file, which it closes afterwards, so only text is a path. A
    # header size that is not a whole number, such as the infinity JSON reads `1e309` as, is not one either.
    if not isinstance(path, str) or type(header_bytes) is not int or header_bytes < _IMAGE_SIZE.size:
        return None
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except (OSError, ValueError):
        return None
    if len(data) < _IMAGE_SIZE.size:
        return None
    width, height = _IMAGE_SIZE.unpack_from(data)
    # Read as written: the game answers only on Windows, where a pixel is four little-endian bytes for both sides.
    pixels = array.array("I")
    if not width or not height or len(data) - header_bytes != pixels.itemsize * width * height:
        return None
    pixels.frombytes(data[header_bytes:])
    return width, height, pixels


def request_snapshot(timeout_s: float) -> tuple[dict | None, str | None]:
    """
    Ask the running game for one snapshot of what its camera sees and wait for its answer.

    Args:
        timeout_s: How long to wait for the game to answer.

    Returns:
        The snapshot and None on success, or None and a reason a person can act on.
    """
    hwnd = _find_trigger_window()
    if hwnd is None:
        return None, (
            "No running game answered. Start the game with the RTX Remix runtime and set "
            "`rtx.visibleSetDump.enable = True` in its rtx.conf."
        )
    log_path = _find_log_path(hwnd)
    if log_path is None:
        return None, "The game is running, but its RTX Remix log (rtx-remix/logs/remix-dxvk.log) could not be found."
    request_id = next(_request_ids) % _MAX_REQUEST_ID + 1
    # The tool's one request: what the game's camera can see, with the image that says which instance each pixel
    # shows.
    wparam = _DETAIL_STANDARD << _DETAIL_SHIFT | (_IN_VIEW_ONLY | _SAVE_IMAGE) << _FLAGS_SHIFT | request_id
    # Measured before posting, so only a line written after the request can match.
    try:
        offset = os.path.getsize(log_path)
    except OSError:
        offset = 0
    try:
        posted = _post_request(hwnd, wparam)
    except PermissionError:
        return None, (
            "Windows blocked the request because the game runs as administrator and the Toolkit does not. "
            "Start both the same way."
        )
    if not posted:
        return None, "The game closed while the request was being sent."
    deadline = time.monotonic() + timeout_s
    while True:
        lines, offset = read_new_lines(log_path, offset)
        for line in lines:
            payload = extract_payload(line, request_id)
            if payload is not None:
                return _read_snapshot(payload, request_id)
        if time.monotonic() >= deadline:
            return None, (
                f"The game did not answer within {timeout_s:g} seconds. It answers a few ray-traced frames after "
                f"the request, so it may be paused, minimized or loading. Answers are named in {log_path}."
            )
        time.sleep(_POLL_INTERVAL_S)
