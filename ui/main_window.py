"""
PRELOT-Video-Architect - Main Window
----------------------------------------
Four steps, left to right:

    1 IDEE       - chat with Claude to find what the video is about
    2 SCRIPT     - chat again, this time cutting the story into seconds
    3 STORYBOARD - the beats become shot cards you order and illustrate
    4 PROMPTS    - each shot compiled into a prompt ready for Artlist

The whole thing is one StoryboardRequest, saved as JSON per project.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QThread, QUrl, Qt, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from continuity import ContinuityProfile
from engine.claude_client import ClaudeClient, MissingAPIKeyError
from engine.google_ai_client import (
    AVAILABLE_VOICES,
    DEFAULT_VOICE,
    IMAGE_MODEL,
    GoogleAIClient,
    MissingGoogleAIKeyError,
)
from engine.prompts import (
    EXTRACTION_PROMPT,
    IDEA_SYSTEM,
    SCRIPT_SYSTEM,
    SHOT_EXTRACTION_SCHEMA,
    THEME_PRESETS,
)
from prompt_architect import PromptArchitect
from storyboard import ShotBlock, SongContext, StoryboardRequest
from ui.chat_panel import ChatPanel
from ui.storyboard_canvas import StoryboardCanvas

PROJECTS_ROOT = Path(__file__).resolve().parent.parent / "projects"

STEPS = ["1  IDEE", "2  SCRIPT", "3  STORYBOARD", "4  PROMPTS"]

DARK_STYLESHEET = """
QMainWindow, QWidget { background-color: #0E1116; color: #E8ECF1; font-size: 12px; }
QGroupBox {
    border: 1px solid #2C3440; border-radius: 8px; margin-top: 14px;
    padding: 10px; font-weight: 600; color: #65D1C7;
}
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QComboBox {
    background-color: #171B22; border: 1px solid #2C3440; border-radius: 6px;
    padding: 5px 7px; color: #FFFFFF;
}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QComboBox:focus {
    border: 1px solid #65D1C7;
}
QPushButton {
    background-color: #171B22; border: 1px solid #2C3440; border-radius: 6px;
    padding: 6px 12px; color: #E8ECF1;
}
QPushButton:hover { border: 1px solid #65D1C7; color: #65D1C7; }
QPushButton:disabled { color: #5B6572; border: 1px solid #1F2732; }
QPushButton#primaryButton { background-color: #65D1C7; color: #0E1116; font-weight: 700; border: none; }
QPushButton#primaryButton:hover { background-color: #7EDCD3; }
QPushButton#stepButton {
    background-color: transparent; border: none; border-bottom: 2px solid #2C3440;
    border-radius: 0; padding: 10px 22px; color: #9CA6B3; font-weight: 600;
}
QPushButton#stepButton:hover { color: #E8ECF1; }
QPushButton#stepButton:checked { color: #65D1C7; border-bottom: 2px solid #65D1C7; }
QPushButton#themeButton { padding: 4px 10px; }
QPushButton#themeButton:checked { background-color: #65D1C7; color: #0E1116; border: 1px solid #65D1C7; font-weight: 700; }
QLabel#statusLabel { color: #9CA6B3; }
QLabel#titleLabel { color: #65D1C7; font-weight: 700; font-size: 14px; }
QScrollArea { border: none; }
"""


class ExtractWorker(QThread):
    """Turns the SCRIPT conversation into structured shot rows."""

    done = Signal(list)
    failed = Signal(str)

    def __init__(self, client, messages, model: str):
        super().__init__()
        self.client = client
        self.messages = messages
        self.model = model

    def run(self) -> None:
        try:
            payload = self.client.extract_json(
                self.messages, SHOT_EXTRACTION_SCHEMA, system=SCRIPT_SYSTEM, model=self.model
            )
            self.done.emit(payload.get("shots", []))
        except Exception as exc:
            self.failed.emit(str(exc))


class ThumbnailWorker(QThread):
    """Generates a single shot thumbnail via Google AI from its compiled prompt."""

    done = Signal(bytes)
    failed = Signal(str)

    def __init__(self, client: GoogleAIClient, prompt: str):
        super().__init__()
        self.client = client
        self.prompt = prompt

    def run(self) -> None:
        try:
            image_bytes = self.client.generate_image(self.prompt)
            self.done.emit(image_bytes)
        except Exception as exc:
            self.failed.emit(str(exc))


class SpeechWorker(QThread):
    """Turns a chunk of text into speech (WAV bytes) via Google AI."""

    done = Signal(bytes)
    failed = Signal(str)

    def __init__(self, client: GoogleAIClient, text: str, voice: str):
        super().__init__()
        self.client = client
        self.text = text
        self.voice = voice

    def run(self) -> None:
        try:
            wav_bytes = self.client.generate_speech(self.text, self.voice)
            self.done.emit(wav_bytes)
        except Exception as exc:
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PRELOT-Video-Architect")
        self.resize(1500, 920)
        self.setStyleSheet(DARK_STYLESHEET)

        self.shots: List[ShotBlock] = []
        self.current_index: Optional[int] = None
        self.architect = PromptArchitect()
        self.continuity = ContinuityProfile()
        self._loading = False
        self._saved_snapshot = ""
        self.extract_worker: Optional[ExtractWorker] = None
        self.thumbnail_worker: Optional[ThumbnailWorker] = None
        self.speech_worker: Optional[SpeechWorker] = None
        self.claude_client: Optional[ClaudeClient] = None
        self.google_client: Optional[GoogleAIClient] = None

        self.media_player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.media_player.setAudioOutput(self.audio_output)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        layout.addLayout(self._build_header())
        layout.addLayout(self._build_step_nav())

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_idea_page())
        self.stack.addWidget(self._build_script_page())
        self.stack.addWidget(self._build_storyboard_page())
        self.stack.addWidget(self._build_prompts_page())
        layout.addWidget(self.stack, 1)

        self.idea_chat.listen_requested.connect(self._speak_text)
        self.script_chat.listen_requested.connect(self._speak_text)

        self.setCentralWidget(root)

        self._connect_claude()
        self._connect_google_ai()
        self._mark_saved()

    # ------------------------------------------------------------------
    # Header + step navigation
    # ------------------------------------------------------------------
    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()

        title = QLabel("PRELOT-Video-Architect")
        title.setObjectName("titleLabel")
        row.addWidget(title)

        row.addSpacing(20)
        row.addWidget(QLabel("Projet"))
        self.project_name = QLineEdit()
        self.project_name.setFixedWidth(220)
        self.project_name.setPlaceholderText("sans-titre")
        row.addWidget(self.project_name)

        row.addStretch(1)

        row.addWidget(QLabel("Voix"))
        self.voice_combo = QComboBox()
        for name, style in AVAILABLE_VOICES.items():
            self.voice_combo.addItem(f"{name} ({style})", userData=name)
        default_index = self.voice_combo.findData(DEFAULT_VOICE)
        if default_index >= 0:
            self.voice_combo.setCurrentIndex(default_index)
        self.voice_combo.setMaximumWidth(160)
        row.addWidget(self.voice_combo)
        row.addSpacing(12)

        self.claude_status = QLabel("")
        self.claude_status.setObjectName("statusLabel")
        row.addWidget(self.claude_status)
        row.addSpacing(10)

        self.google_status = QLabel("")
        self.google_status.setObjectName("statusLabel")
        row.addWidget(self.google_status)
        row.addSpacing(10)

        self.tts_status = QLabel("")
        self.tts_status.setObjectName("statusLabel")
        row.addWidget(self.tts_status)
        row.addSpacing(12)

        new_button = QPushButton("Nouveau")
        save_button = QPushButton("Sauvegarder")
        save_button.setObjectName("primaryButton")
        load_button = QPushButton("Ouvrir")
        new_button.clicked.connect(self._new_project)
        save_button.clicked.connect(self._save_project)
        load_button.clicked.connect(self._load_project)
        for button in (new_button, save_button, load_button):
            row.addWidget(button)

        return row

    def _build_step_nav(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(0)
        self.step_group = QButtonGroup(self)
        self.step_group.setExclusive(True)

        for index, label in enumerate(STEPS):
            button = QPushButton(label)
            button.setObjectName("stepButton")
            button.setCheckable(True)
            button.setChecked(index == 0)
            button.clicked.connect(lambda _=False, i=index: self._go_to_step(i))
            self.step_group.addButton(button, index)
            row.addWidget(button)

        row.addStretch(1)
        return row

    def _go_to_step(self, index: int) -> None:
        if index == 3:
            self._compile_all_shots()
        self.stack.setCurrentIndex(index)
        button = self.step_group.button(index)
        if button is not None:
            button.setChecked(True)

    # ------------------------------------------------------------------
    # Step 1 - IDEE
    # ------------------------------------------------------------------
    def _build_idea_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(8)

        layout.addLayout(self._build_theme_bar())

        self.idea_chat = ChatPanel(
            system_prompt=IDEA_SYSTEM,
            placeholder="De quoi parle cette video ?  (Entree pour envoyer, Maj+Entree pour un saut de ligne)",
            intro="Etape 1 - on cherche l'idee. Raconte le projet : la chanson, l'ambiance, ce que tu vois.",
            default_model="claude-opus-5",
        )
        layout.addWidget(self.idea_chat, 1)

        row = QHBoxLayout()
        row.addStretch(1)

        self.validate_idea_status = QLabel("")
        self.validate_idea_status.setObjectName("statusLabel")
        row.addWidget(self.validate_idea_status)

        self.validate_idea_button = QPushButton("Valider le concept - passer au script  >")
        self.validate_idea_button.setObjectName("primaryButton")
        self.validate_idea_button.setToolTip(
            "Reprend le concept et lance directement le decoupage en secondes dans l'etape SCRIPT"
        )
        self.validate_idea_button.clicked.connect(self._validate_concept)
        row.addWidget(self.validate_idea_button)
        layout.addLayout(row)

        return page

    def _build_theme_bar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel("Theme"))

        self.theme_buttons: dict = {}
        for name in THEME_PRESETS:
            button = QPushButton(name)
            button.setObjectName("themeButton")
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, n=name: self._on_theme_button_clicked(n))
            row.addWidget(button)
            self.theme_buttons[name] = button

        self.custom_theme_toggle = QPushButton("Custom")
        self.custom_theme_toggle.setObjectName("themeButton")
        self.custom_theme_toggle.setCheckable(True)
        self.custom_theme_toggle.clicked.connect(self._on_theme_changed)
        row.addWidget(self.custom_theme_toggle)

        self.custom_theme_input = QLineEdit()
        self.custom_theme_input.setPlaceholderText("ton influence perso...")
        self.custom_theme_input.setMaximumWidth(180)
        self.custom_theme_input.textChanged.connect(self._on_theme_changed)
        row.addWidget(self.custom_theme_input)

        row.addStretch(1)
        return row

    def _on_theme_changed(self) -> None:
        hints = [THEME_PRESETS[name] for name, button in self.theme_buttons.items() if button.isChecked()]
        if self.custom_theme_toggle.isChecked():
            custom_text = self.custom_theme_input.text().strip()
            if custom_text:
                hints.append(custom_text)
        self.idea_chat.system_prompt_extra = "\n".join(f"- {h}" for h in hints)

    def _on_theme_button_clicked(self, name: str) -> None:
        self._on_theme_changed()

        button = self.theme_buttons[name]
        just_checked = button.isChecked()
        conversation_empty = not self.idea_chat.messages

        # Only auto-start the discussion the first time a theme is picked -
        # adding a second theme mid-conversation just reorients the next
        # reply (via system_prompt_extra above), it doesn't resend anything.
        if just_checked and conversation_empty and not self.idea_chat.is_busy():
            self._seed_idea_conversation(name)

    def _seed_idea_conversation(self, theme_name: str) -> None:
        hint = THEME_PRESETS[theme_name]
        seed = (
            f'Je veux partir sur une piste "{theme_name}" pour cette video ({hint}). '
            "Propose-moi 2 ou 3 angles concrets pour demarrer, avec pour chacun une "
            "image d'ouverture forte."
        )
        self.idea_chat.input.setPlainText(seed)
        self.idea_chat.send()

    # ------------------------------------------------------------------
    # Step 2 - SCRIPT
    # ------------------------------------------------------------------
    def _build_script_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(8)

        self.script_chat = ChatPanel(
            system_prompt=SCRIPT_SYSTEM,
            placeholder="Decoupe l'histoire en secondes...  (Entree pour envoyer)",
            intro="Etape 2 - on decoupe en secondes. Colle le concept de l'etape 1 ou repars de zero.",
            default_model="claude-sonnet-5",
        )
        layout.addWidget(self.script_chat, 1)

        row = QHBoxLayout()
        self.import_idea_button = QPushButton("< Reprendre le concept de l'etape 1")
        self.import_idea_button.clicked.connect(self._import_idea_into_script)
        row.addWidget(self.import_idea_button)

        row.addStretch(1)

        self.extract_status = QLabel("")
        self.extract_status.setObjectName("statusLabel")
        row.addWidget(self.extract_status)

        self.extract_button = QPushButton("Generer le storyboard  >")
        self.extract_button.setObjectName("primaryButton")
        self.extract_button.clicked.connect(self._generate_storyboard)
        row.addWidget(self.extract_button)
        layout.addLayout(row)

        return page

    def _concept_recap_message(self) -> Optional[str]:
        """The last thing Claude said in step 1, framed as a SCRIPT-step prompt."""
        last = next(
            (m for m in reversed(self.idea_chat.messages) if m["role"] == "assistant"),
            None,
        )
        if last is None:
            return None
        return (
            "Voici le concept qu'on a arrete a l'etape precedente :\n\n"
            f"{last['content']}\n\n"
            "Decoupe-le en beats timees."
        )

    def _import_idea_into_script(self) -> None:
        """Carry the last thing Claude said in step 1 over into step 2."""
        message = self._concept_recap_message()
        if message is None:
            self.extract_status.setText("Rien a reprendre - l'etape 1 est vide.")
            return
        self.script_chat.input.setPlainText(message)
        self.extract_status.setText("Concept repris - relis et envoie.")

    def _validate_concept(self) -> None:
        """One click: take the IDEE concept, jump to SCRIPT, and have Claude
        start the timed breakdown right away instead of leaving it as a
        message the user still has to send by hand."""
        if self.idea_chat.is_busy():
            self.validate_idea_status.setText("Attends que Claude finisse d'ecrire.")
            return

        message = self._concept_recap_message()
        if message is None:
            self.validate_idea_status.setText("Discute d'abord de l'idee avant de valider.")
            return

        self.script_chat.input.setPlainText(message)
        self._go_to_step(1)
        self.script_chat.send()

    def _generate_storyboard(self) -> None:
        if self.script_chat.client is None:
            self.extract_status.setText("Pas de cle API configuree.")
            return
        if not self.script_chat.messages:
            self.extract_status.setText("La conversation de l'etape 2 est vide.")
            return
        if self.extract_worker is not None and self.extract_worker.isRunning():
            return

        messages = list(self.script_chat.messages)
        messages.append({"role": "user", "content": EXTRACTION_PROMPT})

        self.extract_button.setEnabled(False)
        self.extract_status.setText("Claude construit les plans...")
        self.extract_worker = ExtractWorker(
            self.script_chat.client, messages, self.script_chat.model_combo.currentText()
        )
        self.extract_worker.done.connect(self._on_shots_extracted)
        self.extract_worker.failed.connect(self._on_extract_failed)
        self.extract_worker.start()

    def _on_shots_extracted(self, rows: list) -> None:
        self.extract_button.setEnabled(True)
        if not rows:
            self.extract_status.setText("Aucun plan n'est ressorti de la conversation.")
            return

        self.shots = [
            ShotBlock(
                shot_id=row.get("shot_id", f"shot_{i + 1:02d}"),
                subject=row.get("subject", ""),
                environment=row.get("environment", ""),
                action=row.get("action", ""),
                composition=row.get("composition", ""),
                camera=row.get("camera", ""),
                lighting=row.get("lighting", ""),
                style=row.get("style", ""),
                fx=row.get("fx", ""),
                physics=row.get("physics", ""),
                negative=row.get("negative", ""),
                duration=int(row.get("duration", 8)),
            )
            for i, row in enumerate(rows)
        ]
        self.current_index = 0
        self._load_shot_into_form(self.shots[0])
        self._refresh_canvas()
        self.extract_status.setText(f"{len(self.shots)} plans generes.")
        self._go_to_step(2)

    def _on_extract_failed(self, message: str) -> None:
        self.extract_button.setEnabled(True)
        self.extract_status.setText(f"Erreur : {message}")

    # ------------------------------------------------------------------
    # Step 3 - STORYBOARD
    # ------------------------------------------------------------------
    def _build_storyboard_page(self) -> QWidget:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(12)

        # Canvas column
        canvas_column = QVBoxLayout()
        header = QHBoxLayout()
        header.addWidget(QLabel("Plans"))
        header.addStretch(1)

        add_button = QPushButton("+ Plan")
        remove_button = QPushButton("- Retirer")
        left_button = QPushButton("< Deplacer")
        right_button = QPushButton("Deplacer >")
        add_button.clicked.connect(self._new_shot)
        remove_button.clicked.connect(self._remove_current_shot)
        left_button.clicked.connect(lambda: self._move_current_shot(-1))
        right_button.clicked.connect(lambda: self._move_current_shot(1))
        for button in (left_button, right_button, remove_button, add_button):
            header.addWidget(button)
        canvas_column.addLayout(header)

        self.canvas = StoryboardCanvas()
        self.canvas.shot_selected.connect(self._on_shot_selected)
        self.canvas.thumbnail_requested.connect(self._pick_thumbnail)
        canvas_column.addWidget(self.canvas, 1)
        layout.addLayout(canvas_column, 1)

        # Inspector column
        inspector = QScrollArea()
        inspector.setWidgetResizable(True)
        inspector.setWidget(self._build_shot_editor_group())
        inspector.setFixedWidth(430)
        layout.addWidget(inspector)

        return page

    def _build_shot_editor_group(self) -> QGroupBox:
        group = QGroupBox("Plan selectionne")
        form = QFormLayout(group)

        self.shot_id = QLineEdit()
        self.shot_subject = QLineEdit()
        self.shot_environment = QLineEdit()
        self.shot_action = QLineEdit()
        self.shot_composition = QLineEdit()
        self.shot_camera = QLineEdit()
        self.shot_lighting = QLineEdit()
        self.shot_style = QLineEdit()
        self.shot_fx = QLineEdit()
        self.shot_physics = QLineEdit()
        self.shot_negative = QLineEdit()

        self.shot_duration = QSpinBox()
        self.shot_duration.setRange(1, 60)
        self.shot_duration.setValue(8)

        self.shot_aspect_ratio = QComboBox()
        self.shot_aspect_ratio.addItems(["9:16", "16:9", "1:1"])

        self.shot_resolution = QComboBox()
        self.shot_resolution.addItems(["1080p", "2K", "4K"])

        self.shot_mode = QComboBox()
        self.shot_mode.addItems(["text_to_video", "image_to_video", "image_to_image"])

        form.addRow("shot_id", self.shot_id)
        form.addRow("SUBJECT", self.shot_subject)
        form.addRow("ENVIRONMENT", self.shot_environment)
        form.addRow("ACTION", self.shot_action)
        form.addRow("COMPOSITION", self.shot_composition)
        form.addRow("CAMERA", self.shot_camera)
        form.addRow("LIGHTING", self.shot_lighting)
        form.addRow("STYLE", self.shot_style)
        form.addRow("FX", self.shot_fx)
        form.addRow("PHYSICS", self.shot_physics)
        form.addRow("NEGATIVE", self.shot_negative)
        form.addRow("Duree (s)", self.shot_duration)
        form.addRow("Ratio", self.shot_aspect_ratio)
        form.addRow("Resolution", self.shot_resolution)
        form.addRow("Mode", self.shot_mode)

        self.generate_thumbnail_button = QPushButton("Generer la miniature (IA)")
        self.generate_thumbnail_button.setObjectName("primaryButton")
        self.generate_thumbnail_button.clicked.connect(self._generate_thumbnail_ai)
        form.addRow(self.generate_thumbnail_button)

        self.thumbnail_status = QLabel("")
        self.thumbnail_status.setObjectName("statusLabel")
        self.thumbnail_status.setWordWrap(True)
        form.addRow(self.thumbnail_status)

        for field in (self.shot_id, self.shot_subject, self.shot_action, self.shot_camera):
            field.textChanged.connect(self._on_card_field_edited)
        self.shot_duration.valueChanged.connect(self._on_card_field_edited)
        self.shot_aspect_ratio.currentTextChanged.connect(self._on_card_field_edited)

        return group

    # ------------------------------------------------------------------
    # Step 4 - PROMPTS
    # ------------------------------------------------------------------
    def _build_prompts_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(8)

        row = QHBoxLayout()
        row.addWidget(QLabel("Prompts compiles - a coller dans Artlist Studio"))
        row.addStretch(1)

        self.prompt_status = QLabel("")
        self.prompt_status.setObjectName("statusLabel")
        row.addWidget(self.prompt_status)

        recompile_button = QPushButton("Recompiler")
        recompile_button.clicked.connect(self._compile_all_shots)
        row.addWidget(recompile_button)

        copy_button = QPushButton("Copier tout")
        copy_button.setObjectName("primaryButton")
        copy_button.clicked.connect(self._copy_prompts)
        row.addWidget(copy_button)
        layout.addLayout(row)

        self.output_text = QPlainTextEdit()
        self.output_text.setReadOnly(True)
        layout.addWidget(self.output_text, 1)

        return page

    def _copy_prompts(self) -> None:
        text = self.output_text.toPlainText()
        if not text:
            return
        self.window().windowHandle()  # no-op, keeps the call site explicit
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(text)
        self.prompt_status.setText("Copie dans le presse-papier.")

    # ------------------------------------------------------------------
    # Claude wiring
    # ------------------------------------------------------------------
    def _set_status(self, label: QLabel, ok: bool, text: str) -> None:
        dot = "#65D1C7" if ok else "#FF5A61"
        label.setText(f'<span style="color:{dot};">&#9679;</span> {text}')

    def _connect_claude(self) -> None:
        try:
            self.claude_client = ClaudeClient()
        except MissingAPIKeyError:
            self._set_status(self.claude_status, False, "Claude : pas de cle API")
            return
        except Exception as exc:
            self._set_status(self.claude_status, False, f"Claude : {exc}")
            return

        self.idea_chat.set_client(self.claude_client)
        self.script_chat.set_client(self.claude_client)
        self.idea_chat.conversation_changed.connect(self._refresh_claude_status)
        self.script_chat.conversation_changed.connect(self._refresh_claude_status)
        self.idea_chat.error_occurred.connect(self._on_claude_error)
        self.script_chat.error_occurred.connect(self._on_claude_error)
        self._set_status(self.claude_status, True, f"Claude : {self.claude_client.model}")

    def _refresh_claude_status(self) -> None:
        if self.claude_client is None:
            return
        rate_limit = self.claude_client.last_rate_limit
        text = f"Claude : {self.claude_client.model}"
        if rate_limit:
            text += f" - {rate_limit['percent']}% du debit/min restant"
        self._set_status(self.claude_status, True, text)

    def _on_claude_error(self, message: str) -> None:
        self._set_status(self.claude_status, False, f"Claude : {message}")

    def _connect_google_ai(self) -> None:
        try:
            self.google_client = GoogleAIClient()
        except MissingGoogleAIKeyError:
            self._set_status(self.google_status, False, "Google AI : pas de cle API")
            return
        except Exception as exc:
            self._set_status(self.google_status, False, f"Google AI : {exc}")
            return

        self._set_status(self.google_status, True, f"Google AI : {IMAGE_MODEL}")

    def _on_google_error(self, message: str) -> None:
        self._set_status(self.google_status, False, f"Google AI : {message}")

    # ------------------------------------------------------------------
    # Text-to-speech
    # ------------------------------------------------------------------
    def _speak_text(self, text: str) -> None:
        if self.google_client is None:
            self.tts_status.setText("TTS : pas de cle Google AI")
            return
        if self.speech_worker is not None and self.speech_worker.isRunning():
            return

        voice = self.voice_combo.currentData() or DEFAULT_VOICE
        self.speech_worker = SpeechWorker(self.google_client, text, voice)
        self.speech_worker.done.connect(self._on_speech_ready)
        self.speech_worker.failed.connect(self._on_speech_failed)
        self.speech_worker.start()

    def _on_speech_ready(self, wav_bytes: bytes) -> None:
        cache_dir = PROJECTS_ROOT / "_tts_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        path = cache_dir / f"speech_{int(time.time())}.wav"
        path.write_bytes(wav_bytes)

        self.tts_status.setText("")
        self.media_player.setSource(QUrl.fromLocalFile(str(path)))
        self.media_player.play()

    def _on_speech_failed(self, message: str) -> None:
        self.tts_status.setText(f"TTS : {message}")
        self._on_google_error(message)

    # ------------------------------------------------------------------
    # Shot <-> form sync
    # ------------------------------------------------------------------
    def _read_form_into_shot(self, shot: ShotBlock) -> None:
        shot.shot_id = self.shot_id.text().strip() or shot.shot_id
        shot.subject = self.shot_subject.text()
        shot.environment = self.shot_environment.text()
        shot.action = self.shot_action.text()
        shot.composition = self.shot_composition.text()
        shot.camera = self.shot_camera.text()
        shot.lighting = self.shot_lighting.text()
        shot.style = self.shot_style.text()
        shot.fx = self.shot_fx.text()
        shot.physics = self.shot_physics.text()
        shot.negative = self.shot_negative.text()
        shot.duration = self.shot_duration.value()
        shot.aspect_ratio = self.shot_aspect_ratio.currentText()
        shot.resolution = self.shot_resolution.currentText()
        shot.mode = self.shot_mode.currentText()

    def _load_shot_into_form(self, shot: ShotBlock) -> None:
        self._loading = True
        try:
            self.shot_id.setText(shot.shot_id)
            self.shot_subject.setText(shot.subject)
            self.shot_environment.setText(shot.environment)
            self.shot_action.setText(shot.action)
            self.shot_composition.setText(shot.composition)
            self.shot_camera.setText(shot.camera)
            self.shot_lighting.setText(shot.lighting)
            self.shot_style.setText(shot.style)
            self.shot_fx.setText(shot.fx)
            self.shot_physics.setText(shot.physics)
            self.shot_negative.setText(shot.negative)
            self.shot_duration.setValue(shot.duration)
            self.shot_aspect_ratio.setCurrentText(shot.aspect_ratio)
            self.shot_resolution.setCurrentText(shot.resolution)
            self.shot_mode.setCurrentText(shot.mode)
        finally:
            self._loading = False

    def _flush_form(self) -> None:
        if self.current_index is not None and 0 <= self.current_index < len(self.shots):
            self._read_form_into_shot(self.shots[self.current_index])

    def _on_card_field_edited(self) -> None:
        if self._loading:
            return
        self._flush_form()
        self.canvas.refresh()

    def _refresh_canvas(self) -> None:
        self.canvas.set_shots(self.shots, self.current_index)

    def _on_shot_selected(self, index: int) -> None:
        if index == self.current_index:
            return
        self._flush_form()
        if 0 <= index < len(self.shots):
            self.current_index = index
            self._load_shot_into_form(self.shots[index])
        else:
            self.current_index = None
        self._refresh_canvas()

    def _new_shot(self) -> None:
        self._flush_form()
        shot = ShotBlock(shot_id=f"shot_{len(self.shots) + 1:02d}")
        self.shots.append(shot)
        self.current_index = len(self.shots) - 1
        self._load_shot_into_form(shot)
        self._refresh_canvas()

    def _remove_current_shot(self) -> None:
        if self.current_index is None or not (0 <= self.current_index < len(self.shots)):
            return
        del self.shots[self.current_index]
        if self.shots:
            self.current_index = min(self.current_index, len(self.shots) - 1)
            self._load_shot_into_form(self.shots[self.current_index])
        else:
            self.current_index = None
            self._load_shot_into_form(ShotBlock(shot_id=""))
        self._refresh_canvas()

    def _move_current_shot(self, delta: int) -> None:
        if self.current_index is None:
            return
        target = self.current_index + delta
        if not (0 <= target < len(self.shots)):
            return
        self._flush_form()
        self.shots[self.current_index], self.shots[target] = (
            self.shots[target],
            self.shots[self.current_index],
        )
        self.current_index = target
        self._refresh_canvas()

    def _pick_thumbnail(self, index: int) -> None:
        if not (0 <= index < len(self.shots)):
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Choisir une image", str(PROJECTS_ROOT), "Images (*.png *.jpg *.jpeg *.webp)"
        )
        if not path:
            return
        self.shots[index].thumbnail_path = path
        self._refresh_canvas()

    def _generate_thumbnail_ai(self) -> None:
        if self.google_client is None:
            self.thumbnail_status.setText("Pas de cle Google AI configuree.")
            return
        if self.current_index is None or not (0 <= self.current_index < len(self.shots)):
            self.thumbnail_status.setText("Aucun plan selectionne.")
            return
        if self.thumbnail_worker is not None and self.thumbnail_worker.isRunning():
            return

        self._flush_form()
        shot = self.shots[self.current_index]
        compiled = self.architect.compile_prompt(shot, self.continuity)

        self.generate_thumbnail_button.setEnabled(False)
        self.thumbnail_status.setText("Generation en cours...")

        self.thumbnail_worker = ThumbnailWorker(self.google_client, compiled.text)
        self.thumbnail_worker.done.connect(
            lambda data, index=self.current_index: self._on_thumbnail_generated(index, data)
        )
        self.thumbnail_worker.failed.connect(self._on_thumbnail_failed)
        self.thumbnail_worker.start()

    def _on_thumbnail_generated(self, index: int, image_bytes: bytes) -> None:
        self.generate_thumbnail_button.setEnabled(True)

        if not (0 <= index < len(self.shots)):
            self.thumbnail_status.setText("Le plan a change pendant la generation - ignore.")
            return

        thumbnails_dir = PROJECTS_ROOT / "_thumbnails_cache"
        thumbnails_dir.mkdir(parents=True, exist_ok=True)
        shot_id = self.shots[index].shot_id or f"shot_{index + 1:02d}"
        path = thumbnails_dir / f"{shot_id}_{int(time.time())}.jpg"
        path.write_bytes(image_bytes)

        self.shots[index].thumbnail_path = str(path)
        self._refresh_canvas()
        self.thumbnail_status.setText(f"Miniature generee : {path.name}")

    def _on_thumbnail_failed(self, message: str) -> None:
        self.generate_thumbnail_button.setEnabled(True)
        self.thumbnail_status.setText(f"Erreur : {message}")
        self._on_google_error(message)

    # ------------------------------------------------------------------
    # Compile
    # ------------------------------------------------------------------
    def _compile_all_shots(self) -> None:
        self._flush_form()
        if not self.shots:
            self.output_text.setPlainText("")
            self.prompt_status.setText("Aucun plan a compiler.")
            return

        compiled = self._build_storyboard().compile_all(self.architect)
        lines = []
        over_limit = 0
        for c in compiled:
            if not c.is_within_limit:
                over_limit += 1
            status = "OK" if c.is_within_limit else "DEPASSEMENT"
            flag = "  [TRONQUE]" if c.truncated else ""
            lines.append(f"--- {c.shot_id}   [{status} {c.length}/{c.max_length} car.]{flag} ---")
            lines.append(c.text)
            lines.append("")
        self.output_text.setPlainText("\n".join(lines))

        summary = f"{len(compiled)} plan(s) compile(s)"
        if over_limit:
            summary += f" - {over_limit} au-dessus de la limite"
        self.prompt_status.setText(summary)

    # ------------------------------------------------------------------
    # Project persistence
    # ------------------------------------------------------------------
    def _build_storyboard(self) -> StoryboardRequest:
        return StoryboardRequest(
            song_context=SongContext(project=self.project_name.text().strip()),
            continuity=self.continuity,
            shots=list(self.shots),
        )

    def _mark_saved(self) -> None:
        self._flush_form()
        self._saved_snapshot = self._build_storyboard().to_json()

    def _is_dirty(self) -> bool:
        self._flush_form()
        return self._build_storyboard().to_json() != self._saved_snapshot

    def _confirm_discard(self) -> bool:
        if not self._is_dirty():
            return True

        box = QMessageBox(self)
        box.setWindowTitle("Modifications non sauvegardees")
        box.setText("Ce projet a des modifications non sauvegardees.")
        box.setInformativeText("Sauvegarder avant de continuer ?")
        save_button = box.addButton("Sauvegarder", QMessageBox.AcceptRole)
        box.addButton("Ne pas sauvegarder", QMessageBox.DestructiveRole)
        cancel_button = box.addButton("Annuler", QMessageBox.RejectRole)
        box.setDefaultButton(save_button)
        box.exec()

        clicked = box.clickedButton()
        if clicked is cancel_button:
            return False
        if clicked is save_button:
            return self._save_project()
        return True

    def _new_project(self) -> None:
        if not self._confirm_discard():
            return
        self.shots.clear()
        self.current_index = None
        self.continuity = ContinuityProfile()
        self.project_name.clear()
        self.idea_chat.clear()
        self.script_chat.clear()
        self.output_text.clear()
        self.prompt_status.setText("")
        self.extract_status.setText("")
        self._load_shot_into_form(ShotBlock(shot_id=""))
        self._refresh_canvas()
        self._go_to_step(0)
        self._mark_saved()

    def _save_project(self) -> bool:
        self._flush_form()
        storyboard = self._build_storyboard()
        project = storyboard.song_context.project or "sans-titre"
        project_dir = PROJECTS_ROOT / project
        project_dir.mkdir(parents=True, exist_ok=True)

        path, _ = QFileDialog.getSaveFileName(
            self, "Sauvegarder le projet", str(project_dir / "storyboard.json"), "JSON (*.json)"
        )
        if not path:
            return False

        Path(path).write_text(storyboard.to_json(), encoding="utf-8")
        self._mark_saved()
        self.prompt_status.setText(f"Sauvegarde : {path}")
        return True

    def _load_project(self) -> None:
        if not self._confirm_discard():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Ouvrir un projet", str(PROJECTS_ROOT), "JSON (*.json)"
        )
        if not path:
            return
        try:
            storyboard = StoryboardRequest.from_json(Path(path).read_text(encoding="utf-8"))
        except Exception as exc:
            QMessageBox.critical(self, "Ouverture impossible", str(exc))
            return

        self.shots = storyboard.shots
        self.continuity = storyboard.continuity
        self.project_name.setText(storyboard.song_context.project)
        self.current_index = 0 if self.shots else None
        if self.shots:
            self._load_shot_into_form(self.shots[0])
        self._refresh_canvas()
        self._mark_saved()
        self._go_to_step(2)

    def closeEvent(self, event) -> None:
        if self._confirm_discard():
            event.accept()
        else:
            event.ignore()
