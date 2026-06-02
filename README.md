# reminder_wayland

Desktop reminders with Pokémon sprite animations. Works on Ubuntu 24.04 / Wayland.

## Setup

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
```

## Configuration

Edit `config.yaml` to define your reminders:

```yaml
reminders:
  - name: stand_up
    interval_minutes: 30      # must be a multiple of 15
    fight_duration: 10        # seconds of exercise before dismissal
    sprite_sheet: animation_sprite.png
    messages:
      - "A wild REMINDER appeared!"
      - "MACHOP wants you to STAND UP!"

  - name: pelvic_floor
    interval_minutes: 60
    fight_duration: 5
    sprite_sheet: animation_sprite_eevee.png
    messages:
      - "A wild REMINDER appeared!"
      - "EEVEE wants you to MOVE!"
```

If two reminders collide, only the rarest (longest interval) fires.

Reminders are skipped automatically if your camera or screen is being shared.

## Enable the timer

```bash
systemctl --user enable --now machop-reminder.timer
```

Fires every 15 minutes and checks which reminders are due. Starts automatically on login.

```bash
# Check status
systemctl --user list-timers machop-reminder.timer

# Trigger immediately (for testing)
systemctl --user start machop-reminder.service

# Disable
systemctl --user disable --now machop-reminder.timer
```

## Run manually

```bash
DISPLAY=:0 venv/bin/python main.py

# Custom message and sheet
DISPLAY=:0 venv/bin/python main.py \
  --line1 "Time to move!" \
  --line2 "Stand up NOW" \
  --fight-duration 15 \
  --sprite-sheet animation_sprite_eevee.png

# Force a specific animation (for testing)
DISPLAY=:0 venv/bin/python main.py --anim anim_01
```

## Interaction

| Action | Effect |
|--------|--------|
| **FIGHT** | Starts exercise countdown, dismisses when done |
| **RUN** | 50% chance to escape; on failure the dialog shakes |
| **SNOOZE** | Shrinks to bottom-right corner for 5 minutes, then re-appears centered. One use only |
| Click during snooze | Brings it back immediately |
| Drag | Move the window anywhere |
| Auto-dismiss | Closes after 3 minutes if ignored |

## Adding sprite sheets

Drop any RPG-style sprite sheet PNG (same background colour as `animation_sprite.png`) into the project folder and reference it in `config.yaml`. Frames are auto-detected and cached in `frames/<sheet_name>/` on first run.
