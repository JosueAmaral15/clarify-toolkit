"""
Progress details dialog showing expanded information.
Extracted from app.py (v2.9.114).
"""
# pylint: disable=no-name-in-module  # Qt dynamic modules

from datetime import datetime
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QProgressBar, QTextEdit, QPushButton

from src.i18n.translator import tr


class ProgressDetailsDialog(QDialog):
    """
    Expanded dialog showing detailed progress information.
    Shown when user clicks the expand button on a progress bar.
    Enhanced with time estimation and statistics (v2.5.0+).
    """

    cancel_requested = Signal()
    pause_requested = Signal(bool)

    def __init__(self, task_name: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("progress_details.window_title").format(task_name=task_name))
        self.setModal(False)
        self.resize(600, 450)

        # Time tracking
        self.start_time = datetime.now()
        self.last_update_time = self.start_time

        layout = QVBoxLayout(self)

        # Task name label
        name_label = QLabel(f"<h3>{task_name}</h3>")
        layout.addWidget(name_label)

        # Progress bar (larger)
        self.progress_bar = QProgressBar()
        self.progress_bar.setMinimumHeight(30)
        layout.addWidget(self.progress_bar)

        # Status label with time estimation
        self.status_label = QLabel(tr("progress_details.lbl_initializing"))
        layout.addWidget(self.status_label)

        # Statistics label (NEW - v2.5.0+)
        self.stats_label = QLabel(tr("progress_details.lbl_speed"))
        self.stats_label.setStyleSheet("color: #666; font-size: 10px;")
        layout.addWidget(self.stats_label)

        # Details text (log area)
        details_label = QLabel(tr("progress_details.header_details"))
        layout.addWidget(details_label)

        self.details_text = QTextEdit()
        self.details_text.setReadOnly(True)
        self.details_text.setMaximumBlockCount(1000)  # Limit log size
        layout.addWidget(self.details_text)

        # Buttons
        btn_layout = QHBoxLayout()

        self.btn_minimize = QPushButton(tr("progress_details.btn_minimize"))
        self.btn_minimize.clicked.connect(self.hide)
        btn_layout.addWidget(self.btn_minimize)

        # Pause/Resume button (NEW - v2.5.0+)
        self.btn_pause = QPushButton(f"⏸ {tr('progress_details.btn_pause')}")
        self.btn_pause.setCheckable(True)
        self.btn_pause.toggled.connect(self.pause_requested)
        btn_layout.addWidget(self.btn_pause)

        self.btn_cancel = QPushButton(f"✖ {tr('progress_details.btn_cancel')}")
        self.btn_cancel.clicked.connect(self.cancel_requested)
        btn_layout.addWidget(self.btn_cancel)

        btn_layout.addStretch()
        layout.addLayout(btn_layout)

    def update_progress(
        self,
        current: int,
        total: int,
        message: str = "",
        statistics: str = "",
        state: str = "running",
    ):
        """Render owner-provided timing so this view never invents an ETA."""
        self.progress_bar.setMaximum(total)
        self.progress_bar.setValue(current)

        percent = (current / total * 100) if total > 0 else 0
        status = f"Progress: {current}/{total} ({percent:.1f}%)"

        now = datetime.now()
        self.stats_label.setText(statistics)
        self.btn_pause.setEnabled(state not in {"completed", "failed", "cancelled", "cancelling"})
        self.btn_cancel.setEnabled(state not in {"completed", "failed", "cancelled", "cancelling"})

        if message:
            status += f"\n{message}"

        self.status_label.setText(status)
        self.last_update_time = now

    def closeEvent(self, event):  # pylint: disable=invalid-name
        """Closing details keeps the underlying job running in the center."""
        self.hide()
        event.ignore()

    def add_log(self, message: str):
        """Add a log entry to details text."""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.details_text.append(f"[{timestamp}] {message}")
