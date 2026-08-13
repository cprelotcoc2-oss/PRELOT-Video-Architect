"""
PRELOT-Video-Architect - Chat panel
---------------------------------------
Reusable conversation widget used by the IDEA and SCRIPT steps.

The API call runs in a worker thread and streams back token by token,
so the window stays responsive while Claude is writing.
"""

from __future__ import annotations

import html as html_lib
from typing import Dict, List, Optional

import markdown as markdown_lib
from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QFont, QKeyEvent, QTextBlockFormat, QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from engine.claude_client import AVAILABLE_MODELS, DEFAULT_MODEL

USER_COLOR = "#65D1C7"
CLAUDE_COLOR = "#C9A227"
MUTED = "#9CA6B3"
TEXT = "#E8ECF1"
CODE_BG = "#171B22"
BORDER = "#2C3440"

# Applied automatically to every insertHtml() call on this document, so
# Claude's markdown (bold, lists, headings...) renders properly instead of
# showing up as raw "**text**" - and paragraphs get real breathing room.
CHAT_CSS = f"""
body {{ color: {TEXT}; font-family: 'Segoe UI'; font-size: 11pt; }}
p {{ margin: 2px 0 10px 0; line-height: 145%; }}
strong {{ color: #FFFFFF; }}
ul, ol {{ margin: 2px 0 10px 22px; }}
li {{ margin: 2px 0; line-height: 145%; }}
code {{ background-color: {CODE_BG}; padding: 1px 5px; border-radius: 3px; }}
pre {{ background-color: {CODE_BG}; padding: 8px; border-radius: 6px; }}
blockquote {{ border-left: 2px solid {BORDER}; margin: 4px 0 10px 0; padding-left: 10px; color: {MUTED}; }}
h1, h2, h3 {{ color: {TEXT}; margin: 6px 0 6px 0; }}
"""

# Gap before a new speaker turn vs. inside a single message.
TURN_GAP = 18
LINE_GAP = 0


def _render_markdown(text: str) -> str:
    return markdown_lib.markdown(text, extensions=["nl2br"])


class ChatWorker(QThread):
    chunk = Signal(str)
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, client, messages: List[Dict[str, str]], system: str, model: str):
        super().__init__()
        self.client = client
        self.messages = messages
        self.system = system
        self.model = model

    def run(self) -> None:
        try:
            text = self.client.chat(
                self.messages, system=self.system, on_text=self.chunk.emit, model=self.model
            )
            self.done.emit(text)
        except Exception as exc:  # surfaced in the transcript, not swallowed
            self.failed.emit(str(exc))


class MessageInput(QPlainTextEdit):
    """Enter sends, Shift+Enter makes a new line."""

    submitted = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (
            event.modifiers() & Qt.ShiftModifier
        ):
            self.submitted.emit()
            return
        super().keyPressEvent(event)


class ChatPanel(QWidget):
    """A conversation with Claude, scoped to one step of the app."""

    conversation_changed = Signal()
    listen_requested = Signal(str)
    error_occurred = Signal(str)

    def __init__(
        self,
        system_prompt: str,
        placeholder: str = "",
        intro: str = "",
        default_model: str = DEFAULT_MODEL,
    ):
        super().__init__()
        self.system_prompt = system_prompt
        self.system_prompt_extra: str = ""  # theme presets, set by MainWindow
        self.messages: List[Dict[str, str]] = []
        self.client = None  # injected by MainWindow once the API key resolves
        self.worker: Optional[ChatWorker] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.transcript = QTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setFont(QFont("Segoe UI", 11))
        self.transcript.document().setDefaultStyleSheet(CHAT_CSS)
        layout.addWidget(self.transcript, 1)

        self._stream_start: int = 0
        self._stream_buffer: str = ""

        if intro:
            self._append_system_line(intro)

        self.input = MessageInput()
        self.input.setPlaceholderText(placeholder or "Ecris ici...  (Entree pour envoyer, Maj+Entree pour un saut de ligne)")
        self.input.setFixedHeight(90)
        self.input.submitted.connect(self.send)
        layout.addWidget(self.input)

        row = QHBoxLayout()
        self.status = QLabel("")
        self.status.setObjectName("statusLabel")
        row.addWidget(self.status, 1)

        self.model_combo = QComboBox()
        self.model_combo.addItems(AVAILABLE_MODELS)
        if default_model in AVAILABLE_MODELS:
            self.model_combo.setCurrentText(default_model)
        self.model_combo.setMaximumWidth(200)
        row.addWidget(self.model_combo)

        self.listen_button = QPushButton("Ecouter")
        self.listen_button.setToolTip("Lire a voix haute la derniere reponse de Claude")
        self.listen_button.clicked.connect(self._on_listen_clicked)
        row.addWidget(self.listen_button)

        self.clear_button = QPushButton("Effacer")
        self.clear_button.clicked.connect(self.clear)
        row.addWidget(self.clear_button)

        self.send_button = QPushButton("Envoyer")
        self.send_button.setObjectName("primaryButton")
        self.send_button.clicked.connect(self.send)
        row.addWidget(self.send_button)
        layout.addLayout(row)

    # ------------------------------------------------------------------
    # Transcript rendering
    #
    # QTextEdit's insertHtml() does not reliably start a new paragraph
    # between two back-to-back calls - consecutive <p> fragments can end
    # up merged onto the same line ("ChrisHello" instead of "Chris" then
    # "Hello" below it). Forcing an explicit cursor.insertBlock() before
    # each new line of the transcript sidesteps that and is reliable.
    # A bigger top margin on speaker labels (TURN_GAP) is what gives
    # each turn visible breathing room instead of everything looking glued
    # together.
    # ------------------------------------------------------------------
    def _new_line(self, top_margin: int = LINE_GAP) -> QTextCursor:
        cursor = self.transcript.textCursor()
        cursor.movePosition(QTextCursor.End)
        if self.transcript.document().characterCount() > 1:
            cursor.insertBlock()
        block_format = QTextBlockFormat(cursor.blockFormat())
        block_format.setTopMargin(top_margin)
        cursor.setBlockFormat(block_format)
        return cursor

    def _append_system_line(self, text: str) -> None:
        cursor = self._new_line(top_margin=TURN_GAP)
        cursor.insertHtml(f'<span style="color:{MUTED};font-style:italic;">{html_lib.escape(text)}</span>')
        self.transcript.setTextCursor(cursor)
        self.transcript.ensureCursorVisible()

    def _append_speaker(self, name: str, color: str) -> None:
        cursor = self._new_line(top_margin=TURN_GAP)
        cursor.insertHtml(f'<span style="color:{color};font-weight:700;font-size:12pt;">{name}</span>')
        self.transcript.setTextCursor(cursor)
        self.transcript.ensureCursorVisible()

    def _append_user_message(self, text: str) -> None:
        cursor = self._new_line()
        cursor.insertHtml(f"<p>{html_lib.escape(text).replace(chr(10), '<br>')}</p>")
        self.transcript.setTextCursor(cursor)
        self.transcript.ensureCursorVisible()

    def _begin_stream(self) -> None:
        cursor = self._new_line()
        self.transcript.setTextCursor(cursor)
        self._stream_start = cursor.position()
        self._stream_buffer = ""

    def _render_stream(self, full_text: str) -> None:
        """Re-render the whole in-progress assistant message as markdown.

        Cheaper than it sounds for chat-length replies, and it means a
        streamed "**bold" never sits half-raw on screen - each chunk just
        redraws the message with everything parsed so far.
        """
        cursor = self.transcript.textCursor()
        cursor.setPosition(self._stream_start)
        cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        cursor.insertHtml(_render_markdown(full_text))
        self.transcript.setTextCursor(cursor)
        self.transcript.ensureCursorVisible()

    def _append_stream_chunk(self, chunk: str) -> None:
        self._stream_buffer += chunk
        self._render_stream(self._stream_buffer)

    # ------------------------------------------------------------------
    # Sending
    # ------------------------------------------------------------------
    def set_client(self, client) -> None:
        self.client = client

    def is_busy(self) -> bool:
        return self.worker is not None and self.worker.isRunning()

    def send(self) -> None:
        if self.is_busy():
            return

        text = self.input.toPlainText().strip()
        if not text:
            return

        if self.client is None:
            self._append_system_line(
                "Pas de cle API configuree - voir config/secrets.example.json"
            )
            return

        self.input.clear()
        self.messages.append({"role": "user", "content": text})

        self._append_speaker("Chris", USER_COLOR)
        self._append_user_message(text)
        self._append_speaker("Claude", CLAUDE_COLOR)
        self._begin_stream()

        effective_system = self.system_prompt
        if self.system_prompt_extra:
            effective_system = (
                f"{self.system_prompt}\n\nOrientation demandee pour cette conversation :\n"
                f"{self.system_prompt_extra}"
            )

        self._set_busy(True)
        self.worker = ChatWorker(
            self.client, list(self.messages), effective_system, self.model_combo.currentText()
        )
        self.worker.chunk.connect(self._append_stream_chunk)
        self.worker.done.connect(self._on_done)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()

    def _on_done(self, text: str) -> None:
        self.messages.append({"role": "assistant", "content": text})
        # Final pass on the authoritative full text, in case a chunk
        # boundary ever left an unclosed ** mid-stream.
        self._render_stream(text)
        cursor = self.transcript.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.insertBlock()
        self.transcript.setTextCursor(cursor)
        self._set_busy(False)
        self.conversation_changed.emit()

    def _on_failed(self, message: str) -> None:
        self._append_system_line(f"Erreur : {message}")
        # Drop the user turn that never got an answer, so the history stays valid.
        if self.messages and self.messages[-1]["role"] == "user":
            self.messages.pop()
        self._set_busy(False)
        self.error_occurred.emit(message)

    def _on_listen_clicked(self) -> None:
        last_assistant = next(
            (m["content"] for m in reversed(self.messages) if m["role"] == "assistant"), None
        )
        if last_assistant:
            self.listen_requested.emit(last_assistant)

    def _set_busy(self, busy: bool) -> None:
        self.send_button.setEnabled(not busy)
        self.input.setEnabled(not busy)
        self.model_combo.setEnabled(not busy)
        self.status.setText("Claude ecrit..." if busy else "")

    def clear(self) -> None:
        if self.is_busy():
            return
        self.messages.clear()
        self.transcript.clear()
        self.status.setText("")
        self.conversation_changed.emit()
