"""Regressions for the central close-active-tab shortcut contract."""

# pylint: disable=no-name-in-module  # PySide6 exposes Qt classes dynamically.

from unittest.mock import Mock

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QDialog,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.app import MainWindow
from src.gui.menu_builder import MenuBuilder
from src.i18n import get_translator
from src.plugin_loader import PluginLoader
from src.settings_manager import SettingsManager
from src.shortcut_manager import ShortcutManager


def settle(qapp):
    """Flush deferred Qt cleanup without entering another event loop."""
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    qapp.processEvents()


class _CloseAwareTool(QWidget):
    """Tool page exposing the normal tab-close consultation contract."""

    def __init__(self, *, allow_close=True, parent=None):
        super().__init__(parent)
        self.allow_close = allow_close
        self.close_requests = 0
        layout = QVBoxLayout(self)
        self.field = QLineEdit(self)
        self.surface = QWidget(self)
        self.surface.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        layout.addWidget(self.field)
        layout.addWidget(self.surface)

    def request_tab_close(self):
        self.close_requests += 1
        return self.allow_close


class _EditorTool(QWidget):
    """Small Editor contract used to prove file/tool close precedence."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setProperty("clarify_tool_id", "editor")
        self.file_close_requests = 0
        layout = QVBoxLayout(self)
        self.document = QPlainTextEdit(self)
        layout.addWidget(self.document)

    def _close_current_tab(self):
        self.file_close_requests += 1
        return True

    def request_tab_close(self):
        return True


@pytest.fixture(autouse=True)
def reset_shortcuts():
    ShortcutManager.reset_all_custom_shortcuts()
    yield
    ShortcutManager.reset_all_custom_shortcuts()


@pytest.fixture
def window(qapp, tmp_path):
    result = MainWindow.__new__(MainWindow)
    QMainWindow.__init__(result)
    result.settings = SettingsManager(str(tmp_path / "settings.json"))
    result.settings.qsettings = QSettings(str(tmp_path / "qt.ini"), QSettings.IniFormat)
    result.translator = get_translator()
    result.translator.switch_language("en")
    result.tabs = QTabWidget(result)
    result.tabs.setTabsClosable(True)
    result.tabs.tabCloseRequested.connect(result._close_tab)
    result.setCentralWidget(result.tabs)
    result.tool_tabs = {}
    result.tab_search = None
    result.tab_insert = None
    result.layout_manager = Mock()
    result.plugin_loader = PluginLoader(result)
    result.plugin_loader.settings = QSettings(
        str(tmp_path / "plugins.ini"), QSettings.IniFormat
    )
    result.dock_history = None
    MenuBuilder.build_all_menus(result)
    result.show()
    result.activateWindow()
    qapp.processEvents()
    yield result
    result.hide()
    result.deleteLater()
    settle(qapp)
    get_translator().switch_language("en")


def _add_tool(window, tool, tool_id="test_tool"):
    tool.setProperty("clarify_tool_id", tool_id)
    return window._add_tool_tab(tool, tool_id, tool_id)


def _portable_shortcuts(action):
    return tuple(
        sequence.toString(QKeySequence.PortableText)
        for sequence in action.shortcuts()
    )


def test_central_close_action_is_registered_once(window):
    action = window.act_close_active_tab

    assert _portable_shortcuts(action) == ("Ctrl+W",)
    bindings = [
        item
        for item in ShortcutManager.get_registered_shortcuts(window)
        if item.action_name == "close_tab"
    ]
    assert len(bindings) == 1
    assert bindings[0].sequences == ("Ctrl+W",)


def test_ctrl_w_closes_active_tool_through_its_lifecycle(window, qapp, qtbot):
    first = _CloseAwareTool(parent=window)
    second = _CloseAwareTool(parent=window)
    _add_tool(window, first, "first")
    _add_tool(window, second, "second")
    second.surface.setFocus()

    qtbot.keyClick(second.surface, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()

    assert second.close_requests == 1
    assert window.tabs.indexOf(second) == -1
    assert window.tabs.indexOf(first) >= 0


def test_close_refusal_preserves_tool_and_focus(window, qapp, qtbot):
    tool = _CloseAwareTool(allow_close=False, parent=window)
    _add_tool(window, tool)
    tool.surface.setFocus()

    qtbot.keyClick(tool.surface, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()

    assert tool.close_requests == 1
    assert window.tabs.currentWidget() is tool
    assert tool.surface.hasFocus()


def test_editor_document_focus_closes_file_not_tool(window, qapp, qtbot):
    editor = _EditorTool(window)
    _add_tool(window, editor, "editor")
    editor.document.setFocus()

    qtbot.keyClick(editor.document, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()

    assert editor.file_close_requests == 1
    assert window.tabs.indexOf(editor) >= 0


def test_workspace_tab_bar_focus_closes_editor_tool(window, qapp, qtbot):
    editor = _EditorTool(window)
    _add_tool(window, editor, "editor")
    window.tabs.tabBar().setFocus()

    qtbot.keyClick(window.tabs.tabBar(), Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()

    assert editor.file_close_requests == 0
    assert window.tabs.indexOf(editor) == -1


def test_text_field_and_child_dialog_do_not_close_tool(window, qapp, qtbot):
    tool = _CloseAwareTool(parent=window)
    _add_tool(window, tool)
    tool.field.setFocus()

    qtbot.keyClick(tool.field, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()
    assert window.tabs.indexOf(tool) >= 0
    assert tool.close_requests == 0

    dialog = QDialog(window)
    dialog_field = QLineEdit(dialog)
    dialog.show()
    dialog.activateWindow()
    dialog_field.setFocus()
    qapp.processEvents()
    qtbot.keyClick(dialog_field, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()

    assert window.tabs.indexOf(tool) >= 0
    assert tool.close_requests == 0
    dialog.close()


def test_custom_shortcut_replaces_ctrl_w_without_duplicate_activation(
    window, qapp, qtbot
):
    tool = _CloseAwareTool(parent=window)
    _add_tool(window, tool)
    tool.surface.setFocus()
    ShortcutManager.set_custom_shortcut("close_tab", "Ctrl+Alt+W")
    qapp.processEvents()

    assert _portable_shortcuts(window.act_close_active_tab) == ("Ctrl+Alt+W",)
    qtbot.keyClick(tool.surface, Qt.Key.Key_W, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()
    assert tool.close_requests == 0

    qtbot.keyClick(
        tool.surface,
        Qt.Key.Key_W,
        Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier,
    )
    qapp.processEvents()
    assert tool.close_requests == 1
    assert window.tabs.indexOf(tool) == -1
