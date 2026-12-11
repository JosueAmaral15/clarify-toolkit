"""One bounded, owner-aware job row used by the application job center."""

# pylint: disable=no-name-in-module,import-outside-toplevel,broad-exception-caught

from collections import deque
from datetime import datetime, timezone
from html import escape
import platform
import subprocess
import time
import weakref

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from src.i18n.translator import tr

from .progress_details_dialog import ProgressDetailsDialog


_TERMINAL_STATES = frozenset({"completed", "failed", "cancelled"})


def _format_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m {seconds % 60}s"
    return f"{seconds // 3600}h {(seconds % 3600) // 60}m"


class ProgressBarWidget(QWidget):
    """Display and control one background operation without owning its worker."""

    expand_requested = Signal(str)
    close_requested = Signal(str)
    cancel_requested = Signal(str)
    pause_requested = Signal(str, bool)
    background_requested = Signal(str)
    state_changed = Signal(str, str)

    def __init__(
        self,
        task_id: str,
        task_name: str,
        parent=None,
        *,
        owner_name: str = "",
        owner=None,
        clock=None,
    ):
        super().__init__(parent)
        self.task_id = task_id
        self.task_name = task_name
        self.owner_name = owner_name or tr("progress_bar.owner_application", "Application")
        self._owner_ref = weakref.ref(owner) if owner is not None else None
        self._clock = clock or time.monotonic
        self.started_at = datetime.now(timezone.utc)
        self.finished_at = None
        self._started_monotonic = self._clock()
        self._paused_at = None
        self._paused_seconds = 0.0
        self._samples = deque(maxlen=8)
        self._logs = deque(maxlen=200)
        self.state = "running"
        self.is_paused = False
        self.details_dialog = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(3)
        top_layout = QHBoxLayout()
        self.name_label = QLabel()
        top_layout.addWidget(self.name_label)
        top_layout.addStretch()

        self.btn_pause = self._icon_button("⏸", "progress_bar.tooltip_pause", "Pause job")
        self.btn_pause.setCheckable(True)
        self.btn_pause.clicked.connect(self._on_pause_clicked)
        top_layout.addWidget(self.btn_pause)
        self.btn_cancel = self._icon_button("■", "progress_bar.tooltip_cancel", "Cancel job")
        self.btn_cancel.clicked.connect(self.request_cancel)
        top_layout.addWidget(self.btn_cancel)
        self.btn_return = self._icon_button("↗", "progress_bar.tooltip_return", "Return to owner")
        self.btn_return.clicked.connect(self.return_to_owner)
        self.btn_return.setEnabled(self._owner_ref is not None)
        top_layout.addWidget(self.btn_return)
        self.btn_expand = self._icon_button("…", "progress_bar.tooltip_expand", "Show job details")
        self.btn_expand.clicked.connect(self._on_expand_clicked)
        top_layout.addWidget(self.btn_expand)
        self.btn_close = self._icon_button("↓", "progress_bar.tooltip_background", "Run in background")
        self.btn_close.clicked.connect(self._on_close_clicked)
        top_layout.addWidget(self.btn_close)
        layout.addLayout(top_layout)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        layout.addWidget(self.progress_bar)
        self.status_label = QLabel()
        layout.addWidget(self.status_label)
        self.stats_label = QLabel()
        layout.addWidget(self.stats_label)
        self.setStyleSheet(
            "ProgressBarWidget { border: 1px solid palette(mid); border-radius: 3px; }"
        )
        self._retranslate_ui()

    @staticmethod
    def _icon_button(text: str, key: str, fallback: str) -> QPushButton:
        button = QPushButton(text)
        button.setFixedSize(28, 28)
        button.setToolTip(tr(key, fallback))
        button.setAccessibleName(tr(key, fallback))
        return button

    @property
    def is_terminal(self) -> bool:
        return self.state in _TERMINAL_STATES

    def _active_elapsed(self) -> float:
        end = self._clock()
        paused = self._paused_seconds
        if self._paused_at is not None:
            paused += end - self._paused_at
        return max(0.0, end - self._started_monotonic - paused)

    def _retranslate_ui(self, _language=None) -> None:
        self.name_label.setText(
            f"<b>{escape(self.task_name)}</b> · {escape(self.owner_name)}"
        )
        pause_key = "tooltip_resume" if self.is_paused else "tooltip_pause"
        pause_default = "Resume job" if self.is_paused else "Pause job"
        self.btn_pause.setToolTip(tr(f"progress_bar.{pause_key}", pause_default))
        self.btn_cancel.setToolTip(tr("progress_bar.tooltip_cancel", "Cancel job"))
        self.btn_return.setToolTip(tr("progress_bar.tooltip_return", "Return to owner"))
        self.btn_expand.setToolTip(tr("progress_bar.tooltip_expand", "Show job details"))
        close_key = "tooltip_close" if self.is_terminal else "tooltip_background"
        close_default = "Remove job" if self.is_terminal else "Run in background"
        self.btn_close.setToolTip(tr(f"progress_bar.{close_key}", close_default))
        for button in (
            self.btn_pause,
            self.btn_cancel,
            self.btn_return,
            self.btn_expand,
            self.btn_close,
        ):
            button.setAccessibleName(button.toolTip())
        if self.state == "running" and not self.status_label.text():
            self.status_label.setText(tr("progress_bar.state_running", "Running"))

    def update_progress(self, current: int, total: int, message: str = "") -> None:
        """Update progress and derive ETA only from at least three real samples."""
        current = max(0, int(current))
        total = max(0, int(total))
        if total:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(min(current, total))
        else:
            self.progress_bar.setRange(0, 0)
        elapsed = self._active_elapsed()
        if not self._samples or current > self._samples[-1][1]:
            self._samples.append((elapsed, current))
        started = self.started_at.astimezone().strftime("%H:%M:%S")
        parts = [
            f"{tr('progress_bar.started', 'Started')}: {started}",
            f"{tr('progress_bar.duration', 'Duration')}: {_format_duration(elapsed)}",
        ]
        if len(self._samples) >= 3 and total > current:
            first_time, first_value = self._samples[0]
            last_time, last_value = self._samples[-1]
            delta_time = last_time - first_time
            delta_value = last_value - first_value
            if delta_time > 0 and delta_value > 0:
                eta = (total - current) / (delta_value / delta_time)
                parts.append(f"{tr('progress_bar.eta', 'ETA')}: {_format_duration(eta)}")
        self.stats_label.setText(" | ".join(parts))
        if message:
            self.status_label.setText(message if len(message) <= 80 else "..." + message[-77:])
        if self.details_dialog and self.details_dialog.isVisible():
            self.details_dialog.update_progress(
                current, total, message, self.stats_label.text(), self.state
            )

    def add_log(self, message: str) -> None:
        self._logs.append(message)
        if self.details_dialog and self.details_dialog.isVisible():
            self.details_dialog.add_log(message)

    def _set_state(self, state: str) -> None:
        if self.state == state:
            return
        self.state = state
        if state in _TERMINAL_STATES:
            self.finished_at = datetime.now(timezone.utc)
            self.btn_pause.setEnabled(False)
            self.btn_cancel.setEnabled(False)
            self.btn_close.setText("×")
        elif state == "cancelling":
            self.btn_pause.setEnabled(False)
            self.btn_cancel.setEnabled(False)
        self._retranslate_ui()
        self.state_changed.emit(self.task_id, state)
        if state in _TERMINAL_STATES:
            # Retained history rows must not retain owner lambdas or accept stale input.
            try:
                self.cancel_requested.disconnect()
            except RuntimeError:
                pass
            try:
                self.pause_requested.disconnect()
            except RuntimeError:
                pass

    def set_complete(self, success: bool = True) -> None:
        """Mark terminal; the operation owner still settles native worker lifetime."""
        if self.progress_bar.maximum() > 0:
            self.progress_bar.setValue(self.progress_bar.maximum())
        self._set_state("completed" if success else "failed")
        self.status_label.setText(
            tr("progress_bar.state_completed", "Completed")
            if success
            else tr("progress_bar.state_failed", "Failed or cancelled")
        )
        self.update_progress(self.progress_bar.value(), self.progress_bar.maximum())
        self._show_notification(
            tr("progress_bar.notification_complete", "Task complete")
            if success
            else tr("progress_bar.notification_failed", "Task failed"),
            self.task_name,
        )

    def request_cancel(self) -> None:
        if self.is_terminal or self.state == "cancelling":
            return
        self._set_state("cancelling")
        self.status_label.setText(tr("progress_bar.state_cancelling", "Cancelling"))
        self.cancel_requested.emit(self.task_id)

    def return_to_owner(self) -> bool:
        owner = self._owner_ref() if self._owner_ref is not None else None
        if owner is None or not isValid(owner):
            self.btn_return.setEnabled(False)
            return False
        window = owner.window()
        tabs = getattr(window, "tabs", None)
        if tabs is None and isinstance(window, QTabWidget):
            tabs = window
        if tabs is not None and tabs.indexOf(owner) >= 0:
            tabs.setCurrentWidget(owner)
        window.show()
        window.raise_()
        window.activateWindow()
        owner.setFocus()
        return True

    def _on_pause_clicked(self) -> None:
        if self.is_terminal or self.state == "cancelling":
            self.btn_pause.setChecked(self.is_paused)
            return
        self.is_paused = self.btn_pause.isChecked()
        now = self._clock()
        if self.is_paused:
            self._paused_at = now
            self._set_state("paused")
            self.btn_pause.setText("▶")
            self.status_label.setText(tr("progress_bar.state_paused", "Paused"))
        else:
            if self._paused_at is not None:
                self._paused_seconds += now - self._paused_at
            self._paused_at = None
            self._set_state("running")
            self.btn_pause.setText("⏸")
            self.status_label.setText(tr("progress_bar.state_running", "Running"))
        self.pause_requested.emit(self.task_id, self.is_paused)

    def _on_expand_clicked(self) -> None:
        if self.details_dialog is None:
            self.details_dialog = ProgressDetailsDialog(self.task_name, self)
            self.details_dialog.cancel_requested.connect(self.request_cancel)
            self.details_dialog.pause_requested.connect(self.btn_pause.setChecked)
            self.details_dialog.pause_requested.connect(self._on_pause_clicked)
            for entry in self._logs:
                self.details_dialog.add_log(entry)
        self.details_dialog.update_progress(
            self.progress_bar.value(),
            self.progress_bar.maximum(),
            self.status_label.text(),
            self.stats_label.text(),
            self.state,
        )
        self.details_dialog.show()
        self.details_dialog.raise_()
        self.details_dialog.activateWindow()
        self.expand_requested.emit(self.task_id)

    def _on_close_clicked(self) -> None:
        if self.is_terminal:
            self.close_requested.emit(self.task_id)
        else:
            self.background_requested.emit(self.task_id)

    @staticmethod
    def _show_notification(title: str, message: str) -> None:
        try:
            from plyer import notification

            notification.notify(title=title, message=message, app_name="Clarify", timeout=5)
        except ImportError:
            try:
                if platform.system() == "Linux":
                    subprocess.run(["notify-send", title, message], check=False)
            except Exception:
                pass
