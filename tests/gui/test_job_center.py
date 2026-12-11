"""Focused contracts for the bounded application job center."""

# pylint: disable=no-name-in-module

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QLabel, QTabWidget

from src.gui.progress import ProgressManager
from src.i18n.translator import get_translator
from src.ui.processing_modal import ProcessingModal


class _Clock:
    def __init__(self) -> None:
        self.value = 100.0

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


def test_job_records_owner_and_returns_to_its_tool(qapp, monkeypatch):
    window = QTabWidget()
    first = QLabel("first")
    owner = QLabel("owner")
    window.addTab(first, "First")
    window.addTab(owner, "Owner")
    window.setCurrentWidget(first)
    manager = ProgressManager()

    job = manager.add_task("job-1", "Search", owner_name="File Searcher", owner=owner)

    assert job.owner_name == "File Searcher"
    assert job.state == "running"
    assert job.started_at is not None
    monkeypatch.setattr(owner, "setFocus", lambda: None)
    job.return_to_owner()
    assert window.currentWidget() is owner


def test_eta_requires_three_increasing_samples(qapp):
    clock = _Clock()
    manager = ProgressManager(clock=clock)
    job = manager.add_task("job-1", "Search")

    job.update_progress(1, 10, "one")
    clock.advance(1)
    job.update_progress(2, 10, "two")
    assert "ETA" not in job.stats_label.text()
    assert "Started" in job.stats_label.text()

    clock.advance(1)
    job.update_progress(3, 10, "three")
    assert "ETA" in job.stats_label.text()
    assert "Duration" in job.stats_label.text()


def test_running_job_cannot_be_discarded_and_terminal_history_is_bounded(qapp, monkeypatch):
    manager = ProgressManager(max_terminal_jobs=2)
    running = manager.add_task("running", "Running")

    running.btn_close.click()
    assert manager.get_task_widget("running") is running
    assert not manager.scroll_area.isVisible()

    monkeypatch.setattr(type(running), "_show_notification", lambda *args: None)
    for index in range(4):
        job = manager.add_task(f"done-{index}", f"Done {index}")
        job.set_complete(success=True)

    terminal_ids = [
        task_id for task_id, widget in manager.active_tasks.items()
        if widget.is_terminal
    ]
    assert terminal_ids == ["done-2", "done-3"]
    assert "running" in manager.active_tasks


def test_pause_cancel_and_shutdown_are_cooperative(qapp):
    pauses = []
    cancels = []
    manager = ProgressManager()
    job = manager.add_task(
        "job-1",
        "Search",
        pause_callback=pauses.append,
        cancel_callback=lambda: cancels.append("cancel"),
    )

    job.btn_pause.click()
    job.btn_cancel.click()
    assert pauses == [True]
    assert cancels == ["cancel"]
    assert job.state == "cancelling"

    second = manager.add_task(
        "job-2", "Replace", cancel_callback=lambda: cancels.append("shutdown")
    )
    manager.prepare_shutdown()
    assert cancels == ["cancel", "shutdown"]
    assert second.state == "cancelling"


def test_processing_window_can_continue_in_background_without_cancelling(qapp):
    modal = ProcessingModal(show_background=True)
    cancelled = []
    backgrounded = []
    modal.cancel_requested.connect(lambda: cancelled.append(True))
    modal.background_requested.connect(lambda: backgrounded.append(True))
    modal.show()

    modal.btn_background.click()

    assert not modal.isVisible()
    assert backgrounded == [True]
    assert cancelled == []


def test_job_center_retranslates_without_losing_jobs(qapp):
    translator = get_translator()
    original = translator.current_language
    manager = ProgressManager()
    manager.add_task("job-1", "Search")
    try:
        translator.switch_language("en")
        assert "Jobs:" in manager.header_label.text()
        translator.switch_language("pt_BR")
        assert "Tarefas:" in manager.header_label.text()
        assert manager.get_task_widget("job-1") is not None
    finally:
        translator.switch_language(original)
