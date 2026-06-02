"""
Runs every 15 minutes via systemd timer.
Fires any reminder whose interval aligns with the current 15-min slot.
"""
import subprocess
import sys
import os
import yaml
from datetime import datetime
from meeting_detect import in_meeting

CONFIG = os.path.join(os.path.dirname(__file__), "config.yaml")
PYTHON = os.path.join(os.path.dirname(__file__), "venv", "bin", "python")
MAIN = os.path.join(os.path.dirname(__file__), "main.py")


def current_slot():
    """Return how many 15-min slots have passed since midnight today."""
    now = datetime.now()
    minutes = now.hour * 60 + now.minute
    return minutes // 15


def should_fire(interval_minutes, slot):
    slots_per_interval = interval_minutes // 15
    return slot % slots_per_interval == 0


def main():
    with open(CONFIG) as f:
        cfg = yaml.safe_load(f)

    if in_meeting():
        print("Meeting detected (camera or screen share active), skipping.")
        return

    slot = current_slot()

    due = []
    for reminder in cfg.get("reminders", []):
        interval = reminder.get("interval_minutes", 60)
        if interval % 15 != 0:
            print(f"WARNING: {reminder['name']} interval {interval} not multiple of 15, skipping")
            continue
        if should_fire(interval, slot):
            due.append(reminder)

    if not due:
        return

    # If multiple reminders collide, show only the rarest (longest interval).
    chosen = max(due, key=lambda r: r.get("interval_minutes", 0))
    if len(due) > 1:
        skipped = [r["name"] for r in due if r is not chosen]
        print(f"Collision: skipping {skipped}, firing rarer: {chosen['name']}")

    msgs = chosen.get("messages", ["Reminder!", ""])
    line1 = msgs[0] if len(msgs) > 0 else "Reminder!"
    line2 = msgs[1] if len(msgs) > 1 else ""
    fight_duration = str(chosen.get("fight_duration", 30))
    sheet = chosen.get("sprite_sheet", "animation_sprite.png")
    if not os.path.isabs(sheet):
        sheet = os.path.join(os.path.dirname(CONFIG), sheet)
    print(f"Firing: {chosen['name']} (sheet: {os.path.basename(sheet)})")
    subprocess.Popen(
        [PYTHON, MAIN,
         "--line1", line1, "--line2", line2,
         "--fight-duration", fight_duration,
         "--sprite-sheet", sheet],
        start_new_session=True,
    )


if __name__ == "__main__":
    main()
