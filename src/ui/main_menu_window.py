from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QCloseEvent, QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.ui.flow_layout import FlowLayout
from src.widget.base.editor_layout import fit_window_to_screen
from src.ui.layout_logic import columns_for_width
from src.ui.config_io import atomic_write_json, read_json_object
from src.ui.layout_transfer import DEFAULT_LAYOUT_FILENAMES
from src.ui.menu_row import MenuRow
from src.ui.performance import normalize_fps
from src.ui.presets import preset_items, preset_theme, preset_widget_states
from src.ui.theme import (
    build_editor_stylesheet,
    build_menu_stylesheet,
    get_theme,
    theme_items,
)
from src.ui.widget_registry import WIDGET_DEFINITIONS
from src.version import VERSION
from src.i18n import LANGUAGES, app_language, set_app_language, tr
from src.widget.delta.delta_editor import DeltaEditor
from src.widget.driver_panel.driver_panel_editor import DriverPanelEditor
from src.widget.flags.flags_editor import FlagsEditor
from src.widget.tyres.tyres_editor import TyresEditor
from src.widget.weather.weather_editor import WeatherEditor
from src.widget.battery.battery_editor import BatteryEditor
from src.widget.damage.damage_editor import DamageEditor
from src.widget.relative.relative_editor import RelativeEditor
from src.widget.map.map_editor import MapEditor
from src.widget.standings.standings_editor import StandingsEditor
from src.widget.fuel_time.fuel_time_editor import FuelTimeEditor
from src.widget.lap_timer.lap_timer_editor import LapTimerEditor
from src.widget.url.url_editor import UrlEditor
from src.widget.radar.radar_editor import RadarEditor
from src.laps.archive import LapRecorder
from src.ui.lap_archive_page import LapArchivePage
from src.widget.base.config_defaults import config_bool


class MainMenuWindow(QMainWindow):
    DISCORD_URL = "https://discord.gg/A6ekfH7GBr"
    RELEASES_URL = "https://github.com/RomarioSantos-Oficial/SectorFlowOverley/releases"

    @property
    def edit_mode_manager(self):
        return getattr(self, "_edit_mode_manager", None)

    @edit_mode_manager.setter
    def edit_mode_manager(self, manager) -> None:
        # O runner cria o menu antes do EditModeManager e atribui depois;
        # ligar o sinal aqui garante que F11/bandeja reflitam no botão
        # independentemente da ordem de construção.
        previous = getattr(self, "_edit_mode_manager", None)
        if previous is not None and previous is not manager:
            try:
                previous.edit_mode_changed.disconnect(
                    self._sync_edit_mode_button
                )
            except (AttributeError, TypeError, RuntimeError):
                pass
        self._edit_mode_manager = manager
        if manager is not None:
            try:
                manager.edit_mode_changed.connect(
                    self._sync_edit_mode_button
                )
            except (AttributeError, TypeError, RuntimeError):
                pass
            self._sync_edit_mode_button(bool(getattr(manager, "enabled", False)))

    def __init__(self, overlay_manager, edit_mode_manager, parent=None) -> None:
        super().__init__(parent)
        self.overlay_manager = overlay_manager
        self.edit_mode_manager = edit_mode_manager
        self.rows: dict[str, MenuRow] = {}
        self.editors: dict[str, QWidget] = {}
        self._lmu_connected = False
        self._lmu_status_text = "conexão"

        self.setWindowTitle("SectorFlow Overley")
        self.setMinimumSize(640, 520)
        fit_window_to_screen(self, 1120, 780)
        self._grid_columns = 4

        # Cabeçalho (logo, nome, subtítulo, Versão/Notas e
        # Apoie/Doações) FIXO no topo e rodapé FIXO embaixo, os dois
        # fora da rolagem e sempre visíveis. Só o miolo rola, numa
        # rolagem única: grupos de controle
        # (Perfil/Aparência/Execução/Desempenho) e abas com a grade
        # de cartões juntos.
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        # Referências explícitas + altura fixa: cabeçalho e rodapé são
        # irmãos da QScrollArea no layout raiz, nunca filhos da página
        # rolável. Sem isso, qualquer regressão de layout voltaria a
        # fazê-los rolar junto com o miolo (verificação da Joana).
        self._menu_header = self._build_header()
        self._menu_header.setProperty("menuRegion", "header")
        self._menu_header.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        root.addWidget(self._menu_header, 0)
        page_scroll = QScrollArea()
        page_scroll.setObjectName("menuPageScroll")
        page_scroll.setWidgetResizable(True)
        page_scroll.setFrameShape(QFrame.Shape.NoFrame)
        page_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._page_scroll = page_scroll
        page = QWidget()
        page.setObjectName("menuPage")
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(16, 12, 16, 14)
        page_layout.setSpacing(12)
        page_layout.addWidget(self._build_toolbar())
        self.content_tabs = QTabWidget()
        self.content_tabs.setObjectName("menuTabs")
        self.content_tabs.addTab(self._build_widget_grid(), tr("Overlays"))
        self.lap_archive_page = LapArchivePage(self)
        # Altura mínima para a tabela de voltas continuar usável dentro
        # da rolagem única da página.
        self.lap_archive_page.setMinimumHeight(440)
        self.content_tabs.addTab(self.lap_archive_page, tr("Voltas"))
        self.lap_recorder = LapRecorder(self.lap_archive_page.store)
        self.lap_recorder.set_owner_key(self.lap_archive_page.owner_key)
        self.lap_archive_page.reference_deleted.connect(
            self.lap_recorder.discard_pending_lap
        )
        page_layout.addWidget(self.content_tabs)
        page_layout.addStretch(1)
        page_scroll.setWidget(page)
        root.addWidget(page_scroll, 1)
        # Rodapé fora da área de rolagem: fixo embaixo, sempre
        # visível, sem rolar junto com o conteúdo.
        self._menu_footer = self._build_footer()
        self._menu_footer.setProperty("menuRegion", "footer")
        self._menu_footer.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        root.addWidget(self._menu_footer, 0)
        self._apply_style()
        # Troca de tema (menu, preset ou qualquer chamador) reestiliza o
        # menu e os editores abertos imediatamente.
        theme_changed = getattr(self.overlay_manager, "theme_changed", None)
        if theme_changed is not None:
            try:
                theme_changed.connect(self._apply_style)
            except (AttributeError, TypeError, RuntimeError):
                pass
        # Restore (de qualquer chamador) fecha o editor aberto daquele
        # widget e atualiza a linha: sem isso a próxima edição emitia o
        # snapshot antigo do editor e desfazia o padrão restaurado.
        widget_restored = getattr(self.overlay_manager, "widget_restored", None)
        if widget_restored is not None:
            try:
                widget_restored.connect(self._on_widget_restored)
            except (AttributeError, TypeError, RuntimeError):
                pass
        # Modo edição mudado fora do botão (F11 via EditModeManager ou
        # bandeja via overlay) reflete no botão sem disparar toggled.
        overlay_edit_mode = getattr(
            self.overlay_manager, "edit_mode_changed", None
        )
        if overlay_edit_mode is not None:
            try:
                overlay_edit_mode.connect(self._sync_edit_mode_button)
            except (AttributeError, TypeError, RuntimeError):
                pass
        self._check_update_async()
        self._register_hotkeys()
        from PySide6.QtCore import QTimer

        QTimer.singleShot(600, self._maybe_welcome)
        self.overlay_manager.profile_changed.connect(self._profile_applied)

    def _build_header(self) -> QWidget:
        box = QFrame()
        box.setObjectName("headerBox")
        layout = QHBoxLayout(box)
        # Fora da rolagem, o cabeçalho carrega as próprias margens
        # (antes vinham da página): mesmo respiro de antes.
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(14)
        logo_path = Path(__file__).resolve().parents[2] / "images" / "logo" / "Logo.png"
        if logo_path.is_file():
            logo = QLabel()
            logo.setObjectName("headerLogo")
            pixmap = QPixmap(str(logo_path))
            if not pixmap.isNull():
                logo.setPixmap(pixmap.scaled(
                    48, 48,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                ))
                layout.addWidget(logo)
        identity = QVBoxLayout()
        identity.setSpacing(2)
        title = QLabel("SectorFlow Overley")
        title.setObjectName("mainTitle")
        subtitle = QLabel("Ative, desative e personalize os overlays.")
        subtitle.setObjectName("subtitle")
        subtitle.setWordWrap(True)
        title.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        identity.addWidget(title)
        identity.addWidget(subtitle)
        layout.addLayout(identity, 1)

        header_config = self._load_header_config()
        update_box = QFrame()
        update_box.setObjectName("headerInfoBox")
        update_layout = QVBoxLayout(update_box)
        update_layout.setContentsMargins(14, 2, 0, 2)
        update_layout.setSpacing(6)
        update_box.setMinimumWidth(180)
        self.version_label = QLabel(f"{tr('Versão')} {header_config['version']}")
        self.version_label.setProperty("sectorflowVersion", header_config["version"])
        self.version_label.setObjectName("versionLabel")
        notes_button = QPushButton("Notas da versão")
        notes_button.setObjectName("updateNotesButton")
        notes_button.clicked.connect(
            lambda: self._open_update_notes(header_config)
        )
        update_layout.addWidget(self.version_label)
        update_layout.addWidget(notes_button)
        layout.addWidget(update_box)

        donation_box = QFrame()
        donation_box.setObjectName("headerInfoBox")
        donation_layout = QVBoxLayout(donation_box)
        donation_layout.setContentsMargins(14, 2, 0, 2)
        donation_layout.setSpacing(6)
        donation_box.setMinimumWidth(180)
        donation_title = QLabel(header_config["donation_label"])
        donation_title.setObjectName("donationLabel")
        donation_button = QPushButton("Doações")
        donation_button.setObjectName("donationButton")
        donation_button.clicked.connect(
            lambda: self._open_donation(header_config)
        )
        donation_layout.addWidget(donation_title)
        donation_layout.addWidget(donation_button)
        layout.addWidget(donation_box)
        return box

    @staticmethod
    def _load_header_config() -> dict[str, str]:
        defaults = {
            "version": VERSION,
            "update_note": "Novidades e correções da versão atual.",
            "update_note_key": "",
            "update_note_addendum": "",
            "update_note_addendum_key": "",
            "update_note_fix": "",
            "update_note_fix_key": "",
            "donation_label": "Apoie o desenvolvimento",
            "donation_url": "",
            "pix_key": "",
            "pix_qr_image": "images/pix/qrcode-pix.png",
        }
        path = Path(__file__).resolve().parents[1] / "config" / "menu_header.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return defaults
        return {
            key: str(data.get(key, value) or value)
            for key, value in defaults.items()
        }

    def _open_donation(self, config: dict[str, str]) -> None:
        pix_key = config.get("pix_key", "").strip()
        donation_url = config.get("donation_url", "").strip()
        dialog = QDialog(self)
        dialog.setWindowTitle("Doações")
        dialog.setMinimumWidth(380)
        layout = QVBoxLayout(dialog)

        title = QLabel("Apoie o desenvolvimento do SectorFlow Overley")
        title.setObjectName("donationDialogTitle")
        title.setWordWrap(True)
        layout.addWidget(title)

        qr_relative = config.get("pix_qr_image", "").strip()
        qr_path = Path(__file__).resolve().parents[2] / qr_relative
        if qr_relative and qr_path.is_file():
            pixmap = QPixmap(str(qr_path))
            if not pixmap.isNull():
                qr_label = QLabel()
                qr_label.setObjectName("pixQrCode")
                qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                qr_label.setPixmap(
                    pixmap.scaled(
                        260,
                        260,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                layout.addWidget(qr_label)

        if pix_key:
            key_label = QLabel(f"{tr('Chave PIX:')} {pix_key}")
            key_label.setObjectName("pixKeyLabel")
            key_label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            key_label.setWordWrap(True)
            layout.addWidget(key_label)
            copy_pix = QPushButton("Copiar chave PIX")
            copy_pix.clicked.connect(
                lambda: self._copy_pix_key(pix_key, copy_pix)
            )
            layout.addWidget(copy_pix)

        if donation_url:
            paypal = QPushButton("Doar com PayPal")
            paypal.setObjectName("paypalButton")
            paypal.clicked.connect(
                lambda: QDesktopServices.openUrl(QUrl(donation_url))
            )
            layout.addWidget(paypal)

        if not pix_key and not donation_url:
            layout.addWidget(QLabel("Destino de doação ainda não configurado."))

        close = QPushButton("Fechar")
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        dialog.exec()

    def _open_update_notes(self, config: dict[str, str]) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Notas da versão")
        dialog.setMinimumSize(480, 300)
        layout = QVBoxLayout(dialog)

        version = QLabel(f"SectorFlow Overley — {tr('Versão')} {config['version']}")
        version.setObjectName("updateDialogTitle")
        layout.addWidget(version)

        source_note = config.get("update_note", "").strip() or "Nenhuma nota cadastrada."
        translation_key = config.get("update_note_key", "").strip()
        translated_note = tr(translation_key) if translation_key else tr(source_note)
        if translation_key and translated_note == translation_key:
            translated_note = source_note
        addendum_source = config.get("update_note_addendum", "").strip()
        addendum_key = config.get("update_note_addendum_key", "").strip()
        translated_addendum = tr(addendum_key) if addendum_key else tr(addendum_source)
        if addendum_key and translated_addendum == addendum_key:
            translated_addendum = addendum_source
        if translated_addendum:
            translated_note = f"{translated_note}\n\n{translated_addendum}"
        fix_source = config.get("update_note_fix", "").strip()
        fix_key = config.get("update_note_fix_key", "").strip()
        translated_fix = tr(fix_key) if fix_key else tr(fix_source)
        if fix_key and translated_fix == fix_key:
            translated_fix = fix_source
        if translated_fix:
            translated_note = f"{translated_note}\n\n{translated_fix}"
        note = QLabel(translated_note)
        note.setObjectName("updateDialogNote")
        note.setWordWrap(True)
        note.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(note, 1)

        close = QPushButton("Fechar")
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        dialog.exec()

    @staticmethod
    def _copy_pix_key(pix_key: str, button: QPushButton) -> None:
        QApplication.clipboard().setText(pix_key)
        button.setText(tr("Chave PIX copiada!"))

    @staticmethod
    def _toolbar_group(title: str) -> tuple[QFrame, QHBoxLayout]:
        """Grupo da barra superior: título pequeno + controles alinhados.

        Agrupar por sentido (Perfil | Aparência | Execução |
        Desempenho) em vez de uma fileira única de controles soltos:
        cada grupo é uma unidade que o FlowLayout externo quebra para a
        linha seguinte inteira em janela estreita/escala alta, sem
        cortar nem desalinhar rótulos.
        """
        group = QFrame()
        group.setObjectName("toolbarGroup")
        outer = QVBoxLayout(group)
        # Sem caixa: separação por título, espaçamento e a linha
        # divisória discreta da folha de estilo. Nada de retângulo
        # escuro dentro de retângulo.
        outer.setContentsMargins(0, 2, 6, 8)
        outer.setSpacing(6)
        heading = QLabel(title)
        heading.setObjectName("toolbarGroupTitle")
        outer.addWidget(heading)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        outer.addLayout(controls)
        return group, controls

    @staticmethod
    def _labeled_field(label: str, field: QWidget) -> QWidget:
        """Rótulo pequeno sobre o campo, alinhado aos demais campos."""
        holder = QWidget()
        holder.setObjectName("toolbarField")
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        # Sem rótulo (o título do grupo já diz, ex.: Perfil): mantém a
        # altura da legenda para o campo alinhar com os vizinhos.
        caption = QLabel(label if label else " ")
        caption.setObjectName("toolbarFieldLabel")
        layout.addWidget(caption)
        layout.addWidget(field)
        return holder

    def _build_toolbar(self) -> QWidget:
        box = QFrame()
        box.setObjectName("toolbarBox")
        # FlowLayout: os GRUPOS quebram para a linha seguinte em vez de
        # estourar a largura (janela estreita / DPI alto no Windows).
        layout = FlowLayout(box, spacing=18)
        layout.setContentsMargins(0, 2, 0, 6)

        # --- Perfil -------------------------------------------------
        profile_group, profile_controls = self._toolbar_group("Perfil")
        self.profile_combo = QComboBox()
        # Nomes de perfil do usuário não são traduzidos item a item.
        self.profile_combo.setProperty("_sf_i18n_skip", True)
        self.profile_combo.setMinimumWidth(150)
        self._reload_profiles()
        self.profile_combo.currentIndexChanged.connect(self._switch_profile)
        profile_controls.addWidget(
            self._labeled_field("", self.profile_combo), 1
        )
        self.add_profile_button = QPushButton("Novo perfil")
        self.add_profile_button.clicked.connect(self._create_profile)
        self.rename_profile_button = QPushButton("Renomear")
        self.rename_profile_button.clicked.connect(self._rename_profile)
        self.delete_profile_button = QPushButton("Excluir")
        self.delete_profile_button.clicked.connect(self._delete_profile)
        self.export_layout_button = QPushButton("Exportar padrão")
        self.export_layout_button.setToolTip(
            "Salva posição, tamanho, fundo, cores e opções do perfil "
            "atual num arquivo. Colocando esse arquivo ao lado do "
            "programa (ou em src/config antes de gerar o instalador), "
            "quem abrir o SectorFlow pela primeira vez já nasce com "
            "esse layout."
        )
        self.export_layout_button.clicked.connect(self._export_layout)
        self.import_layout_button = QPushButton("Importar padrão")
        self.import_layout_button.setToolTip(
            "Importa um arquivo de layout como perfil novo, sem apagar "
            "nem sobrescrever os perfis que já existem."
        )
        self.import_layout_button.clicked.connect(self._import_layout)
        for button in (
            self.add_profile_button,
            self.rename_profile_button,
            self.delete_profile_button,
            self.export_layout_button,
            self.import_layout_button,
        ):
            button.setObjectName("toolbarButton")
            profile_controls.addWidget(
                button, 0, Qt.AlignmentFlag.AlignBottom
            )
        self._update_profile_buttons()
        layout.addWidget(profile_group)

        # --- Aparência: tema, idioma e preset -----------------------
        appearance_group, appearance_controls = self._toolbar_group(
            "Aparência"
        )
        self.theme_combo = QComboBox()
        for theme_id, theme_name in theme_items():
            self.theme_combo.addItem(theme_name, theme_id)
        current_theme = self.theme_combo.findData(self.overlay_manager.theme_id)
        self.theme_combo.setCurrentIndex(max(0, current_theme))
        self.theme_combo.setMinimumWidth(140)
        self.theme_combo.setToolTip(
            "Tema visual dos overlays e do menu. Ao escolher, as cores "
            "genéricas são recoloridas na hora; cores semânticas "
            "(pneus, freios, bandeiras) são preservadas."
        )
        self.theme_combo.currentIndexChanged.connect(self._change_theme)
        appearance_controls.addWidget(
            self._labeled_field("Tema:", self.theme_combo), 1
        )
        self.language_combo = QComboBox()
        # Nomes de idioma ficam sempre no próprio idioma.
        self.language_combo.setProperty("_sf_i18n_skip", True)
        for code, label in LANGUAGES.items():
            self.language_combo.addItem(label, code)
        current = self.language_combo.findData(app_language())
        self.language_combo.setCurrentIndex(max(0, current))
        self.language_combo.setMinimumWidth(150)
        self.language_combo.setToolTip("Idioma da interface")
        self.language_combo.currentIndexChanged.connect(self._change_language)
        appearance_controls.addWidget(
            self._labeled_field("Idioma:", self.language_combo), 1
        )
        self.preset_combo = QComboBox()
        self.preset_combo.addItem(tr("Escolher..."), "")
        for preset_id, preset_name in preset_items():
            self.preset_combo.addItem(tr(preset_name), preset_id)
        self.preset_combo.setMinimumWidth(128)
        self.preset_combo.setToolTip(
            "Aplica um conjunto de widgets e o tema do preset na hora, "
            "preservando geometria, cores manuais e cores semânticas."
        )
        saved_preset = self.preset_combo.findData(
            str(self.overlay_manager.config_data.get("layout_preset", "") or "")
        )
        if saved_preset >= 0:
            self.preset_combo.blockSignals(True)
            self.preset_combo.setCurrentIndex(saved_preset)
            self.preset_combo.blockSignals(False)
        # activated (não currentIndexChanged): permite reaplicar o preset
        # já selecionado, que é como ele abre quando já foi salvo.
        self.preset_combo.activated.connect(self._apply_preset)
        appearance_controls.addWidget(
            self._labeled_field("Preset:", self.preset_combo), 1
        )
        layout.addWidget(appearance_group)

        # --- Unidades: temperatura, velocidade e comprimento -----
        units_group, units_controls = self._toolbar_group("Unidades")
        saved_units = self.overlay_manager.config_data.get("units", {})
        if not isinstance(saved_units, dict):
            saved_units = {}
        self.unit_combos: dict[str, QComboBox] = {}
        for kind, label, options, fallback in (
            ("temperature", "Temperatura:",
             (("Celsius", "C"), ("Kelvin", "K"), ("Fahrenheit", "F")), "C"),
            ("speed", "Velocidade:",
             (("km/h", "km/h"), ("mph", "mph")), "km/h"),
            ("length", "Comprimento:",
             (("Metros", "m"), ("Polegadas", "in")), "m"),
        ):
            combo = QComboBox()
            for text, code in options:
                combo.addItem(text, code)
            combo.setCurrentIndex(max(0, combo.findData(
                str(saved_units.get(kind, fallback)))))
            combo.setToolTip(
                "Unidade usada em todo o overlay. Cada widget pode "
                "mudar a sua no próprio editor depois."
            )
            combo.currentIndexChanged.connect(
                lambda _index, current=kind, field=combo:
                self.overlay_manager.apply_units(
                    current, str(field.currentData() or ""))
            )
            self.unit_combos[kind] = combo
            units_controls.addWidget(
                self._labeled_field(label, combo), 1
            )
        layout.addWidget(units_group)

        # --- Execução: modo edição, salvar layout, demonstração -----
        run_group, run_controls = self._toolbar_group("Execução")
        self.edit_mode_button = QPushButton("Modo edição: DESLIGADO")
        self.edit_mode_button.setObjectName("toolbarButton")
        self.edit_mode_button.setCheckable(True)
        self.edit_mode_button.toggled.connect(self._set_edit_mode)
        self._sync_edit_mode_button(
            bool(getattr(self.edit_mode_manager, "enabled", False))
            or bool(getattr(self.overlay_manager, "edit_mode", False))
        )
        run_controls.addWidget(self._labeled_field("", self.edit_mode_button))
        self.save_layout_button = QPushButton("Salvar layout")
        self.save_layout_button.setObjectName("toolbarButton")
        self.save_layout_button.clicked.connect(
            self.overlay_manager.save_config
        )
        run_controls.addWidget(self._labeled_field("", self.save_layout_button))
        self.demo_button = QPushButton(tr("Demonstração"))
        self.demo_button.setObjectName("toolbarButton")
        self.demo_button.setCheckable(True)
        self.demo_button.setToolTip(
            "Telemetria falsa para montar o layout sem abrir o LMU."
        )
        self.demo_button.toggled.connect(self._toggle_demo)
        run_controls.addWidget(self._labeled_field("", self.demo_button))
        layout.addWidget(run_group)

        # --- Desempenho: modo e FPS ---------------------------------
        performance_group, performance_controls = self._toolbar_group(
            "Desempenho"
        )
        self.performance_combo = QComboBox()
        self.performance_combo.addItem("Padrão", "standard")
        self.performance_combo.addItem("Baixo consumo", "low")
        profile = str(self.overlay_manager.config_data.get("performance_profile", "standard"))
        self.performance_combo.setCurrentIndex(max(0, self.performance_combo.findData(profile)))
        self.performance_combo.setMinimumWidth(136)
        self.performance_combo.setToolTip("Reduz a frequência de leitura e atualização dos overlays.")
        self.performance_combo.currentIndexChanged.connect(self._set_performance_profile)
        performance_controls.addWidget(
            self._labeled_field("", self.performance_combo), 1
        )
        self.fps_combo = QComboBox()
        for fps in (30, 60, 120):
            self.fps_combo.addItem(str(fps), fps)
        # Valor inválido salvo à mão não pode quebrar a abertura do menu.
        current_fps = self.fps_combo.findData(
            normalize_fps(self.overlay_manager.config_data.get("fps_budget", 60))
        )
        self.fps_combo.setCurrentIndex(max(0, current_fps))
        self.fps_combo.setMinimumWidth(76)
        self.fps_combo.setMaximumWidth(92)
        self.fps_combo.setToolTip("Orçamento máximo de atualizações por segundo.")
        self.fps_combo.currentIndexChanged.connect(self._set_fps_budget)
        performance_controls.addWidget(
            self._labeled_field("FPS:", self.fps_combo)
        )
        layout.addWidget(performance_group)
        return box

    def _set_fps_budget(self, index: int) -> None:
        self.overlay_manager.config_data["fps_budget"] = normalize_fps(
            self.fps_combo.itemData(index)
        )
        self.overlay_manager.save_config()

    def _set_performance_profile(self, index: int) -> None:
        selected = str(self.performance_combo.itemData(index) or "standard")
        self.overlay_manager.config_data["performance_profile"] = selected
        self.overlay_manager.save_config()

    def _change_theme(self, index: int) -> None:
        theme_id = str(self.theme_combo.itemData(index) or "")
        if theme_id:
            # Escolha explícita: recolore as chaves genéricas de todos os
            # widgets do perfil ativo na hora, mesmo numa config antiga.
            resolved = self.overlay_manager.apply_theme(
                theme_id, explicit=True
            )
            self._apply_style(resolved)

    def _change_language(self, index: int) -> None:
        language = str(self.language_combo.itemData(index) or "pt_BR")
        set_app_language(language)
        self._refresh_dynamic_translations()

    def _refresh_dynamic_translations(self) -> None:
        """Reaplica textos que mudam depois que a janela foi traduzida."""
        version = str(self.version_label.property("sectorflowVersion") or VERSION)
        self.version_label.setText(f"{tr('Versão')} {version}")
        if hasattr(self, "discord_button"):
            self.discord_button.setToolTip(tr("Abrir servidor do Discord"))
        if hasattr(self, "releases_button"):
            info = getattr(self, "_update_notice", None)
            if info is not None:
                self._show_update_notice(info)
            else:
                self.releases_button.setText(tr("Atualizações"))
                self.releases_button.setToolTip(
                    tr("Ver atualizações do SectorFlow")
                )
        if hasattr(self, "lap_archive_page"):
            self.lap_archive_page.retranslate()
        self._reload_profiles()
        self.edit_mode_button.setText(
            tr("Modo edição: LIGADO")
            if self.edit_mode_button.isChecked()
            else tr("Modo edição: DESLIGADO")
        )
        for row in self.rows.values():
            source_title = str(row.property("sectorflowTitle") or "")
            if source_title:
                row.title_label.setText(tr(source_title))
            row._apply_enabled_status(row.toggle.isChecked())
        self.set_lmu_status(self._lmu_connected, self._lmu_status_text)

    def _reload_profiles(self, selected_id: str | None = None) -> None:
        if not hasattr(self, "profile_combo"):
            return
        selected_id = selected_id or self.overlay_manager.active_profile_id
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        selected_index = 0
        for index, (profile_id, name) in enumerate(
            self.overlay_manager.profile_items()
        ):
            # Nomes criados pelo usuário não são traduzidos. Somente os dois
            # perfis internos possuem nomes localizáveis.
            display_name = tr(name) if profile_id in {"standard", "engineer"} else name
            self.profile_combo.addItem(display_name, profile_id)
            if profile_id == selected_id:
                selected_index = index
        self.profile_combo.setCurrentIndex(selected_index)
        self.profile_combo.blockSignals(False)

    def _switch_profile(self, index: int) -> None:
        profile_id = self.profile_combo.itemData(index)
        if profile_id:
            self.overlay_manager.switch_profile(str(profile_id))
        self._update_profile_buttons()

    def _create_profile(self) -> None:
        name, accepted = self._translated_text_dialog(
            "Novo perfil", "Nome do perfil personalizado:"
        )
        if not accepted or not name.strip():
            return
        try:
            profile_id = self.overlay_manager.create_profile(name)
            self._reload_profiles(profile_id)
            self.overlay_manager.switch_profile(profile_id)
        except Exception as exc:
            QMessageBox.critical(self, tr("Erro ao criar perfil"), str(exc))

    def _rename_profile(self) -> None:
        profile_id = str(self.profile_combo.currentData() or "")
        if profile_id in {"standard", "engineer"}:
            return
        current_name = self.profile_combo.currentText()
        name, accepted = self._translated_text_dialog(
            "Renomear perfil",
            "Novo nome do perfil:",
            current_name,
        )
        if not accepted or not name.strip():
            return
        try:
            self.overlay_manager.rename_profile(profile_id, name)
        except Exception as exc:
            QMessageBox.critical(self, tr("Erro ao renomear perfil"), str(exc))

    def _translated_text_dialog(
        self, title: str, label: str, value: str = ""
    ) -> tuple[str, bool]:
        dialog = QInputDialog(self)
        dialog.setInputMode(QInputDialog.InputMode.TextInput)
        dialog.setWindowTitle(tr(title))
        dialog.setLabelText(tr(label))
        dialog.setTextValue(value)
        dialog.setOkButtonText(tr("OK"))
        dialog.setCancelButtonText(tr("Cancelar"))
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        return dialog.textValue(), accepted

    def _delete_profile(self) -> None:
        profile_id = str(self.profile_combo.currentData() or "")
        if profile_id in {"standard", "engineer"}:
            return
        name = self.profile_combo.currentText()
        message = QMessageBox(self)
        message.setIcon(QMessageBox.Icon.Question)
        message.setWindowTitle(tr("Excluir perfil"))
        message.setText(tr("Excluir permanentemente o perfil '{name}'?").format(name=name))
        message.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        message.setDefaultButton(QMessageBox.StandardButton.No)
        yes_button = message.button(QMessageBox.StandardButton.Yes)
        no_button = message.button(QMessageBox.StandardButton.No)
        if yes_button is not None:
            yes_button.setText(tr("Sim"))
        if no_button is not None:
            no_button.setText(tr("Não"))
        answer = QMessageBox.StandardButton(message.exec())
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.overlay_manager.delete_profile(profile_id)
        except Exception as exc:
            QMessageBox.critical(self, tr("Erro ao excluir perfil"), str(exc))

    def _export_layout(self) -> None:
        path, _filter = QFileDialog.getSaveFileName(
            self,
            tr("Exportar padrão para novos usuários"),
            DEFAULT_LAYOUT_FILENAMES[0],
            tr("Layout do SectorFlow (*.json)"),
        )
        if not path:
            return
        try:
            atomic_write_json(path, self.overlay_manager.export_layout())
        except Exception as exc:
            QMessageBox.critical(
                self, tr("Erro ao exportar padrão"), str(exc)
            )
            return
        QMessageBox.information(
            self,
            tr("Exportar padrão para novos usuários"),
            tr(
                "Layout salvo em {path}. Para um usuário novo já abrir "
                "com esse layout, coloque o arquivo ao lado do programa "
                "com o nome {filename} (no instalador, ele entra junto "
                "se estiver em src/config na hora de gerar). Quem já "
                "usa o programa pode importar pelo botão Importar "
                "padrão, sem perder o perfil atual."
            ).format(path=path, filename=DEFAULT_LAYOUT_FILENAMES[0]),
        )

    def _import_layout(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self,
            tr("Importar padrão"),
            "",
            tr("Layout do SectorFlow (*.json)"),
        )
        if not path:
            return
        data = read_json_object(path)
        if data is None:
            QMessageBox.critical(
                self,
                tr("Erro ao importar padrão"),
                tr("O arquivo não é um layout do SectorFlow."),
            )
            return
        try:
            profile_id = self.overlay_manager.import_layout(data)
        except Exception as exc:
            QMessageBox.critical(
                self, tr("Erro ao importar padrão"), str(exc)
            )
            return
        # Mostra o layout importado na hora; o perfil anterior continua
        # na lista, intacto, para voltar quando quiser.
        self._reload_profiles(profile_id)
        self.overlay_manager.switch_profile(profile_id)
        self._update_profile_buttons()

    def _update_profile_buttons(self) -> None:
        if not hasattr(self, "delete_profile_button"):
            return
        custom = str(self.profile_combo.currentData() or "") not in {
            "standard", "engineer", ""
        }
        self.rename_profile_button.setEnabled(custom)
        self.delete_profile_button.setEnabled(custom)

    def _profile_applied(self, profile_id: str) -> None:
        self._reload_profiles(profile_id)
        self._update_profile_buttons()
        # O combo mostra o tema que esta valendo apos a troca de
        # perfil (a troca reaplica o tema escolhido no novo perfil).
        theme_combo = getattr(self, "theme_combo", None)
        if theme_combo is not None:
            index = theme_combo.findData(self.overlay_manager.theme_id)
            if index >= 0 and index != theme_combo.currentIndex():
                theme_combo.blockSignals(True)
                theme_combo.setCurrentIndex(index)
                theme_combo.blockSignals(False)
        # Unidades importadas com um layout valem no combo também.
        units = self.overlay_manager.config_data.get("units", {})
        if isinstance(units, dict):
            for kind, combo in getattr(self, "unit_combos", {}).items():
                index = combo.findData(str(units.get(kind, "")))
                if index >= 0 and index != combo.currentIndex():
                    combo.blockSignals(True)
                    combo.setCurrentIndex(index)
                    combo.blockSignals(False)
        configs = self.overlay_manager.config_data.get("widgets", {})
        for widget_id, row in self.rows.items():
            row.set_enabled_state(
                config_bool(configs.get(widget_id, {}).get("enabled", False), False)
            )

    def _build_widget_grid(self) -> QWidget:
        # Sem QScrollArea própria: quem rola é o miolo do menu
        # (rolagem única entre cabeçalho e rodapé fixos), grupos e
        # cartões juntos.
        content = QWidget()
        content.setObjectName("widgetGridPage")
        grid = QGridLayout(content)
        grid.setContentsMargins(0, 4, 0, 8)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        configs = self.overlay_manager.config_data.setdefault("widgets", {})
        category_order = ["Corrida", "Carro", "Estratégia", "Sistema"]
        self._grid_definitions = sorted(
            WIDGET_DEFINITIONS,
            key=lambda d: category_order.index(d.category)
            if d.category in category_order else len(category_order),
        )
        self._category_headers: dict[str, QLabel] = {}
        for definition in self._grid_definitions:
            if definition.category not in self._category_headers:
                header = QLabel(tr(definition.category).upper())
                header.setObjectName("categoryHeader")
                self._category_headers[definition.category] = header
            enabled = config_bool(configs.get(definition.widget_id, {}).get("enabled", False), False)
            row = MenuRow(
                definition.widget_id,
                definition.title,
                enabled,
                definition.editable,
                definition.implemented,
            )
            row.setProperty("sectorflowTitle", definition.title)
            row.toggled.connect(self._toggle_widget)
            row.edit_requested.connect(self._open_editor)
            self.rows[definition.widget_id] = row
        self._widget_grid = grid
        self._layout_widget_grid(columns_for_width(1120 - 32))
        return content

    def _layout_widget_grid(self, columns: int) -> None:
        """Reposiciona cards/cabeçalhos; 4 colunas larga, 3/2/1 ao estreitar."""
        grid = getattr(self, "_widget_grid", None)
        if grid is None:
            return
        self._grid_columns = columns
        while grid.count():
            grid.takeAt(0)
        row_index = 0
        column = 0
        current_category = ""
        for definition in self._grid_definitions:
            if definition.category != current_category:
                if column:
                    row_index += 1
                    column = 0
                current_category = definition.category
                grid.addWidget(
                    self._category_headers[current_category],
                    row_index, 0, 1, columns,
                )
                row_index += 1
            grid.addWidget(
                self.rows[definition.widget_id], row_index, column
            )
            column += 1
            if column >= columns:
                column = 0
                row_index += 1
        for col in range(4):
            grid.setColumnStretch(col, 1 if col < columns else 0)
        # A altura da grade muda com o número de fileiras: avisa as
        # abas/página para a rolagem única recalcular o tamanho.
        tabs = getattr(self, "content_tabs", None)
        if tabs is not None:
            tabs.updateGeometry()

    def resizeEvent(self, event) -> None:  # noqa: N802 - API do Qt
        super().resizeEvent(event)
        scroll = getattr(self, "_page_scroll", None)
        viewport = scroll.viewport().width() if scroll is not None else self.width()
        # Largura útil = viewport menos as margens laterais da página.
        columns = columns_for_width(max(0, viewport - 32))
        if columns != getattr(self, "_grid_columns", 4):
            self._layout_widget_grid(columns)

    def _build_footer(self) -> QWidget:
        box = QFrame()
        box.setObjectName("footerBox")
        layout = QHBoxLayout(box)
        layout.setSpacing(10)
        # Rodapé fixo fora da rolagem: margens laterais iguais às da
        # página (16px) para alinhar com o conteúdo acima.
        layout.setContentsMargins(16, 10, 16, 12)
        # Botões criados antes da montagem da ordem do rodapé.
        self.discord_button = QPushButton("Discord")
        self.discord_button.setObjectName("communityLinkButton")
        self.discord_button.setToolTip(tr("Abrir servidor do Discord"))
        self.discord_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(self.DISCORD_URL))
        )
        self.releases_button = QPushButton(tr("Atualizações"))
        self.releases_button.setObjectName("communityLinkButton")
        self.releases_button.setToolTip(tr("Ver atualizações do SectorFlow"))
        self.releases_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(self.RELEASES_URL))
        )
        self.connection_label = QLabel("LMU: aguardando conexão")
        self.connection_label.setObjectName("connectionLabel")
        self.connection_label.setText(tr("LMU: Desconectado"))
        self.connection_label.setProperty("connected", False)
        shortcut_label = QLabel(tr("F11 alterna o modo de edição"))
        shortcut_label.setObjectName("footerHint")
        # LMU à esquerda; Discord, Atualizações e o aviso do modo
        # de edição (F11) no canto direito, nessa ordem.
        layout.addWidget(self.connection_label)
        layout.addStretch(1)
        layout.addWidget(self.discord_button)
        layout.addWidget(self.releases_button)
        self.update_dismiss_button = QPushButton("×")
        self.update_dismiss_button.setObjectName("communityLinkButton")
        self.update_dismiss_button.setToolTip(
            tr("Dispensar aviso desta atualização")
        )
        self.update_dismiss_button.setVisible(False)
        self.update_dismiss_button.clicked.connect(self._dismiss_update_notice)
        layout.addWidget(self.update_dismiss_button)
        layout.addWidget(shortcut_label)
        return box

    def _update_state(self) -> dict:
        config = getattr(self.overlay_manager, "config_data", None)
        if not isinstance(config, dict):
            return {}
        state = config.get("update_notice")
        if not isinstance(state, dict):
            state = {}
            config["update_notice"] = state
        return state

    def _save_update_state(self) -> None:
        try:
            self.overlay_manager.save_config()
        except Exception:
            pass

    def _show_update_notice(self, info) -> None:
        self._update_notice = info
        self.releases_button.setText(
            tr("Nova atualização disponível: v{version} ({source})").format(
                version=info.version, source=info.source
            )
        )
        self.releases_button.setToolTip(
            tr("Abrir página da atualização")
        )
        self.releases_button.setProperty("updateAvailable", True)
        self.releases_button.style().unpolish(self.releases_button)
        self.releases_button.style().polish(self.releases_button)
        if hasattr(self, "update_dismiss_button"):
            self.update_dismiss_button.setVisible(True)
        try:
            self.releases_button.clicked.disconnect()
        except Exception:
            pass
        self.releases_button.clicked.connect(
            lambda url=info.url or self.RELEASES_URL: QDesktopServices.openUrl(
                QUrl(url)
            )
        )

    def _dismiss_update_notice(self) -> None:
        info = getattr(self, "_update_notice", None)
        if info is not None:
            self._update_state()["dismissed_version"] = info.version
            self._save_update_state()
        self._update_notice = None
        self.releases_button.setText(tr("Atualizações"))
        self.releases_button.setProperty("updateAvailable", False)
        self.releases_button.style().unpolish(self.releases_button)
        self.releases_button.style().polish(self.releases_button)
        if hasattr(self, "update_dismiss_button"):
            self.update_dismiss_button.setVisible(False)
        try:
            self.releases_button.clicked.disconnect()
        except Exception:
            pass
        self.releases_button.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(self.RELEASES_URL))
        )

    def _check_update_async(self) -> None:
        """Consulta GitHub + Overtake em segundo plano; só avisa.

        Somente ao abrir o programa, com a versão dispensada
        lembrada: a mesma versão dispensada não volta a
        avisar; uma versão ainda mais nova avisa de novo. Offline ou
        erro = silêncio, rodapé como está.
        """
        import threading
        import time

        from PySide6.QtCore import QTimer

        from src.ui.update_check import UpdateInfo, is_newer

        self._update_notice = None
        state = self._update_state()
        cached = state.get("cached")
        if isinstance(cached, dict) and is_newer(str(cached.get("version", ""))):
            info = UpdateInfo(
                version=str(cached.get("version", "")),
                url=str(cached.get("url", "")),
                source=str(cached.get("source", "GitHub")),
            )
            if state.get("dismissed_version") != info.version:
                self._show_update_notice(info)

        def run_check() -> None:
            import time as _time

            result: dict = {"done": False, "info": None}

            def worker() -> None:
                try:
                    from src.ui.update_check import check_for_update

                    result["info"] = check_for_update()
                except Exception:
                    result["info"] = None
                result["done"] = True

            threading.Thread(
                target=worker, name="SectorFlowUpdateCheck", daemon=True
            ).start()
            timer = QTimer(self)
            timer.setInterval(500)

            def poll() -> None:
                if not result["done"]:
                    return
                timer.stop()
                st2 = self._update_state()
                st2["last_check"] = _time.time()
                info = result["info"]
                if info is not None:
                    st2["cached"] = {
                        "version": info.version,
                        "url": info.url,
                        "source": info.source,
                    }
                    self._save_update_state()
                    if st2.get("dismissed_version") != info.version:
                        self._show_update_notice(info)
                else:
                    st2.pop("cached", None)
                    self._save_update_state()

            timer.timeout.connect(poll)
            timer.start()

        run_check()

    def _apply_preset(self, index: int) -> None:
        preset_id = str(self.preset_combo.itemData(index) or "")
        if not preset_id:
            return
        for widget_id, enabled in preset_widget_states(preset_id).items():
            try:
                self.overlay_manager.set_widget_enabled(widget_id, enabled)
                if widget_id in self.rows:
                    self.rows[widget_id].set_enabled_state(enabled)
            except Exception:
                pass
        theme_id = preset_theme(preset_id)
        if theme_id:
            # Preset promete preservar personalizações: tema conservador
            # (linha de base). Só a troca manual de tema é explícita.
            resolved = self.overlay_manager.apply_theme(
                theme_id, explicit=False
            )
            self._apply_style(resolved)
            current = self.theme_combo.findData(theme_id)
            if current >= 0:
                self.theme_combo.blockSignals(True)
                self.theme_combo.setCurrentIndex(current)
                self.theme_combo.blockSignals(False)
        self.overlay_manager.config_data["layout_preset"] = preset_id
        self.overlay_manager.save_config()

    def _toggle_demo(self, enabled: bool) -> None:
        from PySide6.QtCore import QTimer

        if enabled:
            self._demo_tick = 0
            self.connection_label.setText("DEMO — telemetria falsa")
            timer = QTimer(self)
            timer.setInterval(100)

            def feed() -> None:
                from src.telemetry.demo import demo_session

                self._demo_tick += 1
                try:
                    self.overlay_manager.update_session_data(
                        demo_session(self._demo_tick)
                    )
                except Exception:
                    pass

            timer.timeout.connect(feed)
            timer.start()
            self._demo_timer = timer
        else:
            timer = getattr(self, "_demo_timer", None)
            if timer is not None:
                timer.stop()
            self.set_lmu_status(self._lmu_connected, self._lmu_status_text)

    def _maybe_welcome(self) -> None:
        """Boas-vindas simples na primeira abertura, sem bloquear o uso."""
        from src.telemetry.demo import needs_welcome

        config = self.overlay_manager.config_data
        if not needs_welcome(config):
            return
        config["welcome_done"] = True
        self.overlay_manager.save_config()
        QMessageBox.information(
            self,
            tr("Bem-vindo ao SectorFlow"),
            tr(
                "1. Abra o Le Mans Ultimate e entre na pista.\n"
                "2. Escolha um preset e um tema na barra superior.\n"
                "3. Use o Modo edição (F11) para mover os overlays.\n"
                "Sem o jogo aberto, use o botão Demonstração para montar "
                "o layout com telemetria falsa."
            ),
        )

    def _register_hotkeys(self) -> None:
        """Atalhos globais do Windows; silenciosos fora dele."""
        try:
            from src.ui.hotkeys import GlobalHotkeys

            self._hotkey_actions: list[str] = []
            hotkeys = GlobalHotkeys()
            hotkeys.register(1, "Ctrl+Shift+E", lambda: self._hotkey_actions.append("edit"))
            hotkeys.register(2, "Ctrl+Shift+H", lambda: self._hotkey_actions.append("menu"))
            if hotkeys.start():
                from PySide6.QtCore import QTimer

                timer = QTimer(self)
                timer.setInterval(150)

                def poll() -> None:
                    while self._hotkey_actions:
                        action = self._hotkey_actions.pop(0)
                        if action == "edit":
                            self.edit_mode_button.toggle()
                        elif action == "menu":
                            self.hide() if self.isVisible() else self.show()

                timer.timeout.connect(poll)
                timer.start()
                self._hotkeys = hotkeys
        except Exception:
            pass

    def set_lmu_status(self, connected: bool, text: str = "") -> None:
        self._lmu_connected = bool(connected)
        self._lmu_status_text = text
        message = tr("LMU: Ativo") if connected else tr("LMU: Desconectado")
        if self.connection_label.text() != message:
            self.connection_label.setText(message)

        # Reaplicar todo o estilo 20 vezes por segundo é caro. O estilo só
        # precisa ser recalculado quando o estado da conexão realmente muda.
        previous = self.connection_label.property("connected")
        if previous != connected:
            self.connection_label.setProperty("connected", connected)
            self.connection_label.style().unpolish(self.connection_label)
            self.connection_label.style().polish(self.connection_label)

    def observe_lap_session(self, session) -> None:
        """Record valid laps even while the overlay windows are hidden."""
        saved = self.lap_recorder.observe(session)
        if saved:
            self.lap_archive_page.refresh_local_records()

    def finish_lap_recording(self) -> None:
        self.lap_recorder.finish_session()

    def _toggle_widget(self, widget_id: str, enabled: bool) -> None:
        try:
            self.overlay_manager.set_widget_enabled(widget_id, enabled)
            self.rows[widget_id].set_enabled_state(enabled)
        except Exception as exc:
            QMessageBox.critical(self, tr("Erro ao controlar widget"), str(exc))
            self.rows[widget_id].set_enabled_state(False)

    def _open_editor(self, widget_id: str) -> None:
        if widget_id == "driver_panel":
            editor = DriverPanelEditor(
                deepcopy(self.overlay_manager.config_data["widgets"][widget_id]), None
            )
        elif widget_id == "delta":
            editor = DeltaEditor(
                deepcopy(self.overlay_manager.config_data["widgets"][widget_id]), None
            )
        elif widget_id == "flags":
            editor = FlagsEditor(
                deepcopy(self.overlay_manager.config_data["widgets"][widget_id]), None
            )
        elif widget_id == "tires":
            editor = TyresEditor(
                deepcopy(self.overlay_manager.config_data["widgets"][widget_id]), None
            )
        elif widget_id == "weather":
            editor = WeatherEditor(
                deepcopy(self.overlay_manager.config_data["widgets"][widget_id]), None
            )
        elif widget_id == "battery":
            editor = BatteryEditor(
                deepcopy(
                    self.overlay_manager.config_data["widgets"][widget_id]
                ),
                None,
            )
        elif widget_id == "damage":
            editor = DamageEditor(
                deepcopy(self.overlay_manager.config_data["widgets"][widget_id]),
                None,
            )
        elif widget_id == "fuel_time":
            editor = FuelTimeEditor(
                deepcopy(self.overlay_manager.config_data["widgets"][widget_id]), None
            )
        elif widget_id == "lap_timer":
            editor = LapTimerEditor(
                deepcopy(self.overlay_manager.config_data["widgets"][widget_id]), None
            )
        elif widget_id == "url":
            editor = UrlEditor(
                deepcopy(self.overlay_manager.config_data["widgets"][widget_id]),
                None,
                status_provider=self.overlay_manager.privacy_status,
            )
        elif widget_id == "relative":
            editor = RelativeEditor(
                deepcopy(self.overlay_manager.config_data["widgets"][widget_id]),
                None,
            )
        elif widget_id == "radar":
            editor = RadarEditor(
                deepcopy(self.overlay_manager.config_data["widgets"][widget_id]), None
            )
        elif widget_id == "map":
            editor = MapEditor(
                deepcopy(
                    self.overlay_manager.config_data["widgets"][widget_id]
                ),
                None,
            )
        elif widget_id == "standings":
            editor = StandingsEditor(
                deepcopy(
                    self.overlay_manager.config_data["widgets"][widget_id]
                ),
                None,
            )
        else:
            QMessageBox.information(
                self,
                tr("Editor ainda não criado"),
                tr("O editor de '{widget_id}' ainda não foi implementado.").format(
                    widget_id=widget_id
                ),
            )
            return

        editor.config_changed.connect(
            lambda config, current_id=widget_id:
            self._editor_config_changed(current_id, config)
        )
        if hasattr(editor, "geometry_changed"):
            editor.geometry_changed.connect(
                lambda section, key, value, current_id=widget_id: (
                    self._update_widget_geometry(
                        current_id, section, key, value
                    )
                )
            )
        editor.restore_requested.connect(
            lambda current_id=widget_id: self.overlay_manager.restore_widget_default(current_id)
        )
        editor.finished.connect(
            lambda _result, current_id=widget_id: self._editor_closed(
                current_id
            )
        )
        self.editors[widget_id] = editor
        # Editor já nasce no tema atual; na troca de tema, _apply_style
        # reaplica aos editores abertos.
        try:
            self._style_editor(
                editor, get_theme(self.overlay_manager.theme_id)
            )
        except Exception:
            pass
        self.hide()
        editor.show()
        editor.raise_()
        editor.activateWindow()

    def _update_widget_geometry(
        self,
        widget_id: str,
        section: str,
        key: str,
        value,
    ) -> None:
        """Aplica somente o campo geométrico editado sobre o estado atual.

        Sem emitir a config inteira do editor: os demais campos de
        geometria vêm do estado vigente, então um arraste feito com o
        editor aberto não é desfeito ao digitar outro campo.
        """
        widgets = self.overlay_manager.config_data.get("widgets", {})
        current = widgets.get(widget_id, {}) if isinstance(widgets, dict) else {}
        if not isinstance(current, dict):
            current = {}
        config = deepcopy(current)
        if section:
            section_config = config.get(section)
            if not isinstance(section_config, dict):
                section_config = {}
                config[section] = section_config
            section_config[key] = value
        else:
            config[key] = value
        self.overlay_manager.update_widget_config(
            widget_id,
            config,
            preserve_geometry=False,
        )

    def _update_driver_panel_geometry(
        self,
        section: str,
        key: str,
        value,
    ) -> None:
        MainMenuWindow._update_widget_geometry(
            self, "driver_panel", section, key, value
        )

    def _on_widget_restored(self, widget_id: str) -> None:
        """Fecha o editor aberto do widget restaurado e sincroniza a linha."""
        editor = self.editors.pop(widget_id, None)
        if editor is not None:
            # reject() emite finished -> _editor_closed volta ao menu.
            # O snapshot antigo morre com o editor: nenhuma edição
            # posterior pode desfazer o padrão restaurado.
            reject = getattr(editor, "reject", None)
            if callable(reject):
                reject()
            else:
                editor.close()
        row = self.rows.get(widget_id)
        if row is not None:
            widgets = self.overlay_manager.config_data.get("widgets", {})
            config = widgets.get(widget_id, {}) if isinstance(widgets, dict) else {}
            enabled = (
                config_bool(config.get("enabled", False), False)
                if isinstance(config, dict)
                else False
            )
            row.set_enabled_state(enabled)

    def _editor_config_changed(self, widget_id: str, config) -> None:
        self.overlay_manager.update_widget_config(widget_id, config)
        # Alternar pelo editor (ex.: URL) sincroniza o cartao do
        # menu na hora, sem fechar/reabrir.
        row = self.rows.get(widget_id)
        if row is not None and isinstance(config, dict):
            row.set_enabled_state(
                config_bool(config.get("enabled", False), False))

    def _editor_closed(self, widget_id: str) -> None:
        self.editors.pop(widget_id, None)
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event: QCloseEvent) -> None:
        if bool(getattr(self, "tray_mode_enabled", False)):
            event.ignore()
            self.hide()
            tray_icon = getattr(self, "tray_icon", None)
            if tray_icon is not None:
                tray_icon.showMessage(
                    "SectorFlow Overley",
                    tr("O programa continua na bandeja do Windows."),
                    QSystemTrayIcon.MessageIcon.Information,
                    2500,
                )
            return
        event.accept()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def _set_edit_mode(self, enabled: bool) -> None:
        if self.edit_mode_manager is not None:
            self.edit_mode_manager.set_enabled(enabled)
        else:
            self.overlay_manager.set_edit_mode(enabled)
        self._sync_edit_mode_button(enabled)

    def _sync_edit_mode_button(self, enabled: bool) -> None:
        """Reflete o estado real no botão sem reemitir toggled."""
        button = getattr(self, "edit_mode_button", None)
        if button is None:
            return
        enabled = bool(enabled)
        button.blockSignals(True)
        button.setChecked(enabled)
        button.blockSignals(False)
        button.setText(
            tr("Modo edição: LIGADO") if enabled else tr("Modo edição: DESLIGADO")
        )

    def _apply_style(self, theme_id: str | None = None) -> None:
        """Aplica ao menu (e aos editores abertos) o tema atual.

        A stylesheet é gerada dos tokens do tema escolhido
        (``src/config/themes.json`` via ``src/ui/theme.py``), nunca de
        cores fixas: trocar o tema no seletor reestiliza o menu na hora.
        Sem ``theme_id``, usa o tema salvo na config — assim o menu já
        abre no tema da usuária, e não sempre em Alto contraste.
        """
        try:
            theme = get_theme(
                theme_id
                if theme_id is not None
                else getattr(self.overlay_manager, "theme_id", None)
            )
        except Exception:
            theme = get_theme()
        self.setStyleSheet(build_menu_stylesheet(theme))
        for editor in list(getattr(self, "editors", {}).values()):
            # Editor já fechado/destruído não pode travar a troca.
            self._style_editor(editor, theme)

    @staticmethod
    def _style_editor(editor, theme) -> None:
        """Aplica o tema escolhido a um editor, substituindo a base.

        A folha do tema e completa e escopada em
        ``QDialog#sectorflowEditor``; ela SUBSTITUI a stylesheet que o
        editor montou da config do widget. Empilhar a folha do tema
        depois da base nao funcionava: os seletores da base (com o id
        do editor) sao mais especificos e venciam, entao um editor
        cuja config nao tem cores/tema -- o de Compartilhamento de
        rede -- ficava preto com amarelo (Alto contraste) mesmo com o
        menu em Broadcast. Reaplicar na troca de tema troca o editor
        aberto inteiro; botoes de cor semanticos mantem a stylesheet
        propria do controle.
        """
        try:
            editor.setObjectName("sectorflowEditor")
            editor.setStyleSheet(build_editor_stylesheet(theme))
        except Exception:
            pass
