import sys
import random
import os
import argparse

# Force XWayland so move() and drag work correctly under Wayland compositors
os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

from PyQt6.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton,
    QVBoxLayout, QHBoxLayout, QFrame,
)
from PyQt6.QtCore import Qt, QPoint, QTimer
from PyQt6.QtGui import QPixmap, QFont

import sprite_extract

DEFAULT_SHEET  = os.path.join(os.path.dirname(__file__), "animation_sprite.png")
SNOOZE_MINUTES = 5

DIALOG_BG   = "#f8f8d0"
DIALOG_DARK = "#383828"
MENU_BG     = "#e8e8b0"
GB_FONT     = QFont("monospace", 13)


class SpriteLabel(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.frames: list[QPixmap] = []
        self._idx = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)

    def load(self, paths: list[str], fps: int = 10):
        self.frames = [QPixmap(p) for p in paths]
        self._idx = 0
        self._timer.setInterval(1000 // fps)
        if self.frames:
            max_w = max(p.width() for p in self.frames)
            self.setFixedHeight(self.frames[0].height())
            self.setMinimumWidth(max_w)
            self.setPixmap(self.frames[0])

    def start(self):
        if len(self.frames) > 1:
            self._timer.start()

    def stop(self):
        self._timer.stop()

    def _advance(self):
        self._idx = (self._idx + 1) % len(self.frames)
        self.setPixmap(self.frames[self._idx])


class DialogBox(QFrame):
    def __init__(self, line1: str, line2: str, parent=None):
        super().__init__(parent)
        self.setObjectName("dlg")
        self.setStyleSheet(f"""
            #dlg {{ background:{DIALOG_BG}; border:3px solid {DIALOG_DARK}; border-radius:4px; }}
        """)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(4)
        self._l1 = QLabel(line1)
        self._l2 = QLabel(line2)
        for lbl in (self._l1, self._l2):
            lbl.setFont(GB_FONT)
            lbl.setStyleSheet(f"color:{DIALOG_DARK}; background:transparent;")
            lbl.setWordWrap(True)
            lay.addWidget(lbl)

    def set_text(self, line1: str, line2: str = ""):
        self._l1.setText(line1)
        self._l2.setText(line2)


class BattleMenu(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("menu")
        self.setStyleSheet(f"""
            #menu {{ background:{MENU_BG}; border:3px solid {DIALOG_DARK}; border-radius:4px; }}
        """)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(8)
        btn_style = f"""
            QPushButton {{
                background:{DIALOG_BG}; border:2px solid {DIALOG_DARK}; border-radius:3px;
                font: bold 13pt monospace; color:{DIALOG_DARK};
                padding:4px 16px; min-width:80px;
            }}
            QPushButton:hover {{ background:#d0d098; }}
            QPushButton:pressed {{ background:#b8b880; }}
        """
        self.fight  = QPushButton("FIGHT")
        self.run    = QPushButton("RUN")
        self.snooze = QPushButton("SNOOZE")
        for b in (self.fight, self.run, self.snooze):
            b.setStyleSheet(btn_style)
            lay.addWidget(b)


class ReminderWindow(QWidget):
    def __init__(self, line1: str, line2: str, fight_duration: int, sheet: str):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self._line1 = line1
        self._line2 = line2
        self._fight_duration = fight_duration
        self._state = "idle"
        self._snooze_used = False

        self._drag_pos: QPoint | None = None
        self._drag_start: QPoint | None = None

        self._anim_sets = sprite_extract.load_anim_sets(sheet)
        self._forced_anim: str | None = None

        self._build_ui()
        self._pick_random_anim()

        # Auto-dismiss: quit if ignored for 3 minutes. Paused during snooze.
        self._auto_dismiss = QTimer(self)
        self._auto_dismiss.setSingleShot(True)
        self._auto_dismiss.setInterval(3 * 60 * 1000)
        self._auto_dismiss.timeout.connect(QApplication.quit)

        # Snooze wakeup: re-surface after SNOOZE_MINUTES.
        self._snooze_timer = QTimer(self)
        self._snooze_timer.setSingleShot(True)
        self._snooze_timer.setInterval(SNOOZE_MINUTES * 60 * 1000)
        self._snooze_timer.timeout.connect(self._unsnooze)

    def showEvent(self, event):
        super().showEvent(event)
        self._auto_dismiss.start()
        QTimer.singleShot(0, self._center_on_screen)

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.sprite = SpriteLabel()
        self.sprite.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.sprite, alignment=Qt.AlignmentFlag.AlignHCenter)

        self.dialog = DialogBox(self._line1, self._line2)
        root.addWidget(self.dialog)

        self.menu = BattleMenu()
        self.menu.fight.clicked.connect(self._on_fight)
        self.menu.run.clicked.connect(self._on_run)
        self.menu.snooze.clicked.connect(self._on_snooze)
        root.addWidget(self.menu)

        self._fight_tick = QTimer(self)
        self._fight_tick.setInterval(1000)
        self._fight_tick.timeout.connect(self._tick)
        self._seconds_left = 0

        self._shake_timer = QTimer(self)
        self._shake_timer.setInterval(40)
        self._shake_timer.timeout.connect(self._shake_step)
        self._shake_n = 0
        self._dialog_home: QPoint | None = None

    def _pick_random_anim(self, fps: int = 10):
        name = self._forced_anim or random.choice(list(self._anim_sets.keys()))
        self.sprite.load(self._anim_sets[name], fps=fps)
        self.sprite.start()

    def _center_on_screen(self):
        self.adjustSize()
        geo = QApplication.primaryScreen().availableGeometry()
        x = geo.x() + (geo.width()  - self.width())  // 2
        y = geo.y() + (geo.height() - self.height()) // 2
        self.move(x, y)

    def _move_to_bottom_right(self):
        self.adjustSize()
        geo = QApplication.primaryScreen().availableGeometry()
        x = geo.right()  - self.width()  - 20
        y = geo.bottom() - self.height() - 20
        self.move(x, y)

    # ── drag + click detection ─────────────────────────────────────────────
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos   = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._drag_start = event.globalPosition().toPoint()

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if (
                self._state == "snoozed"
                and self._drag_start is not None
                and (event.globalPosition().toPoint() - self._drag_start).manhattanLength() < 6
            ):
                self._unsnooze()
        self._drag_pos   = None
        self._drag_start = None

    # ── FIGHT ─────────────────────────────────────────────────────────────
    def _on_fight(self):
        if self._state != "idle":
            return
        self._state = "fight"
        self.menu.hide()
        self._seconds_left = self._fight_duration
        self._pick_random_anim(fps=6)
        self._update_countdown()
        self._fight_tick.start()

    def _tick(self):
        self._seconds_left -= 1
        if self._seconds_left <= 0:
            self._fight_tick.stop()
            self.dialog.set_text("Great work!", "Your Pokémon is proud!")
            QTimer.singleShot(1800, QApplication.quit)
        else:
            self._update_countdown()

    def _update_countdown(self):
        self.dialog.set_text("Exercise!", f"{self._seconds_left}s remaining")

    # ── RUN ───────────────────────────────────────────────────────────────
    def _on_run(self):
        if self._state != "idle":
            return
        if random.random() < 0.5:
            self.dialog.set_text("Got away safely!", "See you next time...")
            self.menu.hide()
            QTimer.singleShot(1200, QApplication.quit)
        else:
            self._state = "ran_fail"
            self.dialog.set_text("Can't escape!", "Your Pokémon blocks the way!")
            self._shake_n = 0
            self._dialog_home = self.dialog.pos()
            self._shake_timer.start()
            QTimer.singleShot(900, self._end_shake)

    def _shake_step(self):
        offsets = [(-12,0),(12,0),(-10,-5),(10,5),(-8,0),(8,0),(-5,3),(5,-3),(0,0)]
        ox, oy = offsets[self._shake_n % len(offsets)]
        if self._dialog_home is not None:
            self.dialog.move(self._dialog_home.x() + ox, self._dialog_home.y() + oy)
        self._shake_n += 1

    def _end_shake(self):
        self._shake_timer.stop()
        if self._dialog_home is not None:
            self.dialog.move(self._dialog_home)
        self._state = "idle"
        self.dialog.set_text(self._line1, self._line2)

    # ── SNOOZE ────────────────────────────────────────────────────────────
    def _on_snooze(self):
        if self._state != "idle" or self._snooze_used:
            return
        self._snooze_used = True
        self._state = "snoozed"

        # Stop the 3-min dismiss so it doesn't fire while we're snoozed.
        self._auto_dismiss.stop()

        self.dialog.hide()
        self.menu.hide()
        self.adjustSize()
        self._move_to_bottom_right()

        self._snooze_timer.start()

    def _unsnooze(self):
        self._snooze_timer.stop()
        self._state = "idle"

        self.dialog.set_text(self._line1, self._line2)
        self.dialog.show()
        # Snooze button stays hidden — one snooze only.
        self.menu.fight.show()
        self.menu.run.show()
        self.menu.snooze.hide()
        self.menu.show()

        self.adjustSize()
        self._center_on_screen()

        # Fresh 3-minute dismiss window from when they see it again.
        self._auto_dismiss.start()


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--line1", default="A wild REMINDER appeared!")
    p.add_argument("--line2", default="Time to STAND UP!")
    p.add_argument("--fight-duration", type=int, default=30)
    p.add_argument("--sprite-sheet", default=DEFAULT_SHEET)
    p.add_argument("--anim", default=None, help="force a specific animation (e.g. anim_02)")
    return p.parse_args()


def main():
    args = parse_args()
    sheet = args.sprite_sheet
    if not os.path.isabs(sheet):
        sheet = os.path.join(os.path.dirname(__file__), sheet)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)
    win = ReminderWindow(args.line1, args.line2, args.fight_duration, sheet)
    win._forced_anim = args.anim
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
