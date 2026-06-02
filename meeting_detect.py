"""
Detect whether the user is likely in a meeting.

Two signals:
  - Camera in use: any /dev/video* device has an open file descriptor
    (works for any app: browser, Zoom, Teams, etc.)
  - Screen sharing: PipeWire has a non-camera Video/Source stream in
    streaming state (covers XDG portal screen share, OBS virtual cam, etc.)
"""

import glob
import json
import os
import subprocess


def _camera_active() -> bool:
    video_devs: set[str] = set()
    for dev in glob.glob("/dev/video*"):
        try:
            video_devs.add(os.path.realpath(dev))
        except OSError:
            pass
    if not video_devs:
        return False
    for fd_link in glob.glob("/proc/[0-9]*/fd/*"):
        try:
            target = os.path.realpath(os.readlink(fd_link))
            if target in video_devs:
                return True
        except OSError:
            pass
    return False


def _screen_sharing_active() -> bool:
    try:
        result = subprocess.run(
            ["pw-dump"],
            capture_output=True, text=True, timeout=3,
        )
        data = json.loads(result.stdout)
    except Exception:
        return False

    for obj in data:
        info  = obj.get("info", {})
        props = info.get("props", {})
        media_class = props.get("media.class", "")
        state       = info.get("state", "")
        node_name   = props.get("node.name", "")

        if media_class != "Video/Source":
            continue
        if state not in ("streaming", "running"):
            continue
        # v4l2_input nodes are physical cameras — handled by _camera_active.
        # Everything else streaming here is screen capture / virtual cam.
        if node_name.startswith("v4l2_input"):
            continue
        return True

    return False


def in_meeting() -> bool:
    return _camera_active() or _screen_sharing_active()
