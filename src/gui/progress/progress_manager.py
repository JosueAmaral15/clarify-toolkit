"""Bounded central job center for application-owned background operations."""

# pylint: disable=no-name-in-module

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from ...i18n.translator import get_translator, tr
from .progress_bar_widget import ProgressBarWidget


class ProgressManager(QWidget):
    """Track background jobs without taking ownership of native workers."""

    def __init__(self, parent=None, *, max_terminal_jobs: int = 10, clock=None):
        super().__init__(parent)
        self.active_tasks = {}
        self._callbacks = {}
        self._max_terminal_jobs = max(0, int(max_terminal_jobs))
        self._clock = clock or time.monotonic

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(5, 2, 5, 2)
        self.header_label = QLabel()
        header_layout.addWidget(self.header_label)
        header_layout.addStretch()
        self.btn_toggle = QPushButton("▼")
        self.btn_toggle.setFixedSize(24, 24)
        self.btn_toggle.clicked.connect(self._toggle_visibility)
        header_layout.addWidget(self.btn_toggle)
        layout.addLayout(header_layout)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setMaximumHeight(300)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.bars_container = QWidget()
        self.bars_layout = QVBoxLayout(self.bars_container)
        self.bars_layout.setSpacing(5)
        self.bars_layout.setContentsMargins(5, 5, 5, 5)
        self.bars_layout.addStretch()
        self.scroll_area.setWidget(self.bars_container)
        layout.addWidget(self.scroll_area)
        self.hide()

        get_translator().languageChanged.connect(self._retranslate_ui)
        self._retranslate_ui()

    def add_task(
        self,
        task_id: str,
        task_name: str,
        *,
        owner_name: str = "",
        owner=None,
        cancel_callback=None,
        pause_callback=None,
    ) -> ProgressBarWidget:
        """Register one job while preserving the legacy two-argument API."""
        if task_id in self.active_tasks:
            return self.active_tasks[task_id]
        widget = ProgressBarWidget(
            task_id,
            task_name,
            self,
            owner_name=owner_name,
            owner=owner,
            clock=self._clock,
        )
        widget.close_requested.connect(self.remove_task)
        widget.background_requested.connect(self._run_in_background)
        widget.cancel_requested.connect(self._on_cancel_requested)
        widget.pause_requested.connect(self._on_pause_requested)
        widget.state_changed.connect(self._on_state_changed)
        self.bars_layout.insertWidget(self.bars_layout.count() - 1, widget)
        self.active_tasks[task_id] = widget
        self._callbacks[task_id] = {"cancel": cancel_callback, "pause": pause_callback}
        self._update_header()
        self.show()
        self.scroll_area.show()
        return widget

    def remove_task(self, task_id: str, *, force: bool = False) -> bool:
        """Remove only settled jobs unless internal cleanup explicitly forces it."""
        widget = self.active_tasks.get(task_id)
        if widget is None or (not force and not widget.is_terminal):
            return False
        self.active_tasks.pop(task_id, None)
        self._callbacks.pop(task_id, None)
        self.bars_layout.removeWidget(widget)
        if widget.details_dialog is not None:
            widget.details_dialog.close()
        widget.deleteLater()
        self._update_header()
        if not self.active_tasks:
            self.hide()
        return True

    def get_task_widget(self, task_id: str):
        return self.active_tasks.get(task_id)

    def prepare_shutdown(self) -> None:
        """Request cooperative cancellation; ThreadManager owns final settlement."""
        for widget in tuple(self.active_tasks.values()):
            if not widget.is_terminal and widget.state != "cancelling":
                widget.request_cancel()

    def _on_cancel_requested(self, task_id: str) -> None:
        callback = self._callbacks.get(task_id, {}).get("cancel")
        if callback is not None:
            callback()

    def _on_pause_requested(self, task_id: str, paused: bool) -> None:
        callback = self._callbacks.get(task_id, {}).get("pause")
        if callback is not None:
            callback(paused)

    def _on_state_changed(self, _task_id: str, _state: str) -> None:
        if _state in {"completed", "failed", "cancelled"}:
            self._callbacks[_task_id] = {"cancel": None, "pause": None}
        self._prune_terminal_jobs()
        self._update_header()

    def _prune_terminal_jobs(self) -> None:
        terminal_ids = [
            task_id for task_id, widget in self.active_tasks.items() if widget.is_terminal
        ]
        while len(terminal_ids) > self._max_terminal_jobs:
            self.remove_task(terminal_ids.pop(0), force=True)

    def _run_in_background(self, _task_id: str) -> None:
        self.scroll_area.hide()
        self.btn_toggle.setText("▲")
        self._update_header()

    def _toggle_visibility(self) -> None:
        visible = self.scroll_area.isVisible()
        self.scroll_area.setVisible(not visible)
        self.btn_toggle.setText("▼" if not visible else "▲")

    def _update_header(self) -> None:
        active = sum(not widget.is_terminal for widget in self.active_tasks.values())
        total = len(self.active_tasks)
        template = tr(
            "progress_manager.header_jobs", "<b>Jobs: {active} active, {total} shown</b>"
        )
        self.header_label.setText(template.format(active=active, total=total))

    def _retranslate_ui(self, _language=None) -> None:
        self.btn_toggle.setToolTip(
            tr("progress_manager.tooltip_toggle", "Show or hide the job center")
        )
        self.btn_toggle.setAccessibleName(self.btn_toggle.toolTip())
        self.header_label.setAccessibleName(
            tr("progress_manager.accessible_name", "Job center")
        )
        for widget in self.active_tasks.values():
            widget._retranslate_ui()  # pylint: disable=protected-access
        self._update_header()

    def closeEvent(self, event):  # pylint: disable=invalid-name
        try:
            get_translator().languageChanged.disconnect(self._retranslate_ui)
        except (RuntimeError, TypeError):
            pass
        super().closeEvent(event)
