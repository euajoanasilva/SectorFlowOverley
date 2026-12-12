from __future__ import annotations

from copy import deepcopy
import os
import sys
import threading
from typing import Any

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
    QTabWidget,
)

from src.ui.animated_toggle import AnimatedToggle as QCheckBox
from src.ui.widget_registry import WIDGET_DEFINITIONS
from src.i18n import tr
from src.widget.base.editor_layout import (
    add_editor_tab,
    fit_window_to_screen,
)
from src.widget.base.style import apply_editor_style
from src.widget.base.config_defaults import config_bool
from src.widget.url.network_share import (
    DIAGNOSTIC_STEPS,
    privacy_diagnostic_text,
    privacy_display_mode,
    privacy_enabled,
    privacy_url,
    dashboard_url,
    detect_network_hosts,
    effective_bind_host,
    probe_server,
    windows_network_profiles,
    qr_matrix,
    sharing_enabled,
    sorted_widget_ids,
    widget_url,
)
from src.widget.url.url_server_widget import _safe_int

AVAILABLE = tuple(
    definition.widget_id for definition in WIDGET_DEFINITIONS
    if definition.implemented and definition.widget_id != "url"
)
WIDGET_LABELS = {
    definition.widget_id: definition.title
    for definition in WIDGET_DEFINITIONS
    if definition.implemented and definition.widget_id != "url"
}


class UrlEditor(QDialog):
    config_changed = Signal(dict)
    restore_requested = Signal()
    _probe_done = Signal(dict)
    _profiles_done = Signal(list)

    def __init__(
        self, config: dict[str, Any], parent=None, status_provider=None
    ) -> None:
        self._status_provider = status_provider
        super().__init__(parent)
        self.config = deepcopy(config)
        self.url_rows: dict[str, tuple[QLineEdit, QPushButton]] = {}
        self.dashboard_line: QLineEdit | None = None
        self.dashboard_copy: QPushButton | None = None
        self.status_label: QLabel | None = None
        self.toggle_button: QPushButton | None = None
        self.qr_label: QLabel | None = None
        self.qr_caption: QLabel | None = None
        self.selftest_label: QLabel | None = None
        self._probe_done.connect(self._show_probe_result)
        self._profiles_done.connect(self._show_network_profiles)
        self.network_label: QLabel | None = None
        self.privacy_link_line: QLineEdit | None = None
        self.privacy_status_label: QLabel | None = None
        self.setWindowTitle("Compartilhamento de widgets na rede")
        fit_window_to_screen(self, 860, 720)
        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs, 1)

        connection_page = add_editor_tab(tabs, "Rede local")
        intro = QLabel(
            "Este servidor compartilha os overlays com celulares e computadores "
            "conectados à mesma rede Wi-Fi ou por cabo. Abra o link do painel no "
            "outro dispositivo para escolher um widget."
        )
        intro.setWordWrap(True)
        connection_page.addWidget(intro)
        # Sem senha: quem esta na mesma rede abre os links. Por isso
        # instalacao/config nova nasce com o servidor DESLIGADO (ver
        # url_defaults.json/widgets.json); ligar e sempre ato explicito.
        # Config existente de quem ja usa nao e desligada a forca.
        warning = QLabel(tr(
            "Sem senha: com o compartilhamento ligado, qualquer aparelho "
            "na mesma rede pode abrir os links e ver os overlays. Numa "
            "instalação nova ele nasce desligado; ligue só quando for usar."
        ))
        warning.setWordWrap(True)
        connection_page.addWidget(warning)
        # Estado impossivel de confundir: foi o que faltou no teste da
        # Joana (link aberto no celular com o compartilhamento
        # DESATIVADO no menu -> tempo esgotado sem explicacao).
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.toggle_button = QPushButton()
        self.toggle_button.clicked.connect(self._toggle_sharing)
        status_row = QWidget()
        status_layout = QHBoxLayout(status_row)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.addWidget(self.status_label, 1)
        status_layout.addWidget(self.toggle_button)
        connection_page.addWidget(status_row)
        self.selftest_label = QLabel()
        self.selftest_label.setWordWrap(True)
        selftest_button = QPushButton("Autoteste do servidor")
        selftest_button.clicked.connect(self._run_selftest)
        selftest_row = QWidget()
        selftest_layout = QHBoxLayout(selftest_row)
        selftest_layout.setContentsMargins(0, 0, 0, 0)
        selftest_layout.addWidget(self.selftest_label, 1)
        selftest_layout.addWidget(selftest_button)
        connection_page.addWidget(selftest_row)
        connection = QGroupBox("Servidor de compartilhamento")
        form = QFormLayout(connection)
        host = QLineEdit(str(self.config.get("bind_host", "0.0.0.0")))
        host.editingFinished.connect(
            lambda: self._set("bind_host", host.text().strip() or "0.0.0.0")
        )
        form.addRow("Endereço de escuta:", host)
        port = QSpinBox()
        port.setRange(1024, 65535)
        port.setValue(_safe_int(self.config.get("port", 8765), 8765))
        port.valueChanged.connect(lambda value: self._set("port", value))
        form.addRow("Porta:", port)
        fps = QSpinBox()
        fps.setRange(1, 30)
        fps.setValue(_safe_int(self.config.get("fps", 10), 10))
        fps.valueChanged.connect(lambda value: self._set("fps", value))
        form.addRow("Atualizações por segundo:", fps)
        connection_page.addWidget(connection)

        links = QGroupBox("Link para outros dispositivos")
        links_form = QFormLayout(links)
        self.dashboard_line = QLineEdit()
        self.dashboard_line.setReadOnly(True)
        self.dashboard_copy = QPushButton("Copiar")
        self.dashboard_copy.clicked.connect(self._copy_dashboard_url)
        dashboard_row = QWidget()
        dashboard_layout = QHBoxLayout(dashboard_row)
        dashboard_layout.setContentsMargins(0, 0, 0, 0)
        dashboard_layout.addWidget(self.dashboard_line, 1)
        dashboard_layout.addWidget(self.dashboard_copy)
        links_form.addRow("Painel compartilhado:", dashboard_row)
        test_button = QPushButton("Testar neste PC")
        test_button.clicked.connect(self._test_dashboard)
        refresh_button = QPushButton("Atualizar IP")
        refresh_button.clicked.connect(self._refresh_links)
        buttons_row = QWidget()
        buttons_layout = QHBoxLayout(buttons_row)
        buttons_layout.setContentsMargins(0, 0, 0, 0)
        buttons_layout.addWidget(test_button)
        buttons_layout.addWidget(refresh_button)
        buttons_layout.addStretch(1)
        links_form.addRow("", buttons_row)
        self.qr_label = QLabel()
        self.qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr_caption = QLabel(
            "Aponte a câmera do celular para o QR code para abrir o "
            "painel sem digitar o link."
        )
        self.qr_caption.setWordWrap(True)
        self.qr_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        links_form.addRow(self.qr_label)
        links_form.addRow(self.qr_caption)
        connection_page.addWidget(links)
        diagnostic = QGroupBox("Se o link não abrir no celular ou no OBS")
        diagnostic_layout = QVBoxLayout(diagnostic)
        for step in DIAGNOSTIC_STEPS:
            label = QLabel(step)
            label.setWordWrap(True)
            diagnostic_layout.addWidget(label)
        # Ajuda guiada do bloqueio PC->celular (servidor de pe, link
        # abre no PC e nao no celular): categoria da rede do Windows,
        # liberacao no firewall na rede privada e isolamento do
        # roteador. Nada elevado e executado sem ela confirmar.
        self.network_label = QLabel()
        self.network_label.setWordWrap(True)
        diagnostic_layout.addWidget(self.network_label)
        firewall_help = QLabel()
        firewall_help.setWordWrap(True)
        firewall_help.setText(tr(
            "Se abre no PC e não no celular: no Windows, deixe a rede "
            "Wi-Fi como Privada (Configurações > Rede e Internet > "
            "Wi-Fi > sua rede > Tipo de perfil de rede: Privada). "
            "Depois, no firewall, permita o SectorFlow na rede privada "
            "ou libere a entrada TCP da porta {port}. Se ainda não "
            "abrir, desligue o isolamento de clientes/AP isolation do "
            "roteador e evite a rede de convidados, que isola os "
            "aparelhos uns dos outros.",
            port=_safe_int(self.config.get("port", 8765), 8765),
        ))
        diagnostic_layout.addWidget(firewall_help)
        firewall_button = QPushButton("Abrir firewall do Windows")
        firewall_button.clicked.connect(self._open_windows_firewall)
        diagnostic_layout.addWidget(firewall_button)
        connection_page.addWidget(diagnostic)
        # Tela de protecao para streamer: na garagem mexendo no setup,
        # a tela compartilhada mostra so uma imagem. O jogo informa
        # que o carro esta na garagem, nao em qual aba ela esta: o
        # gatilho e estar na garagem, dito sem prometer detectar a aba.
        privacy = QGroupBox(tr("Proteção para transmissão"))
        privacy_form = QFormLayout(privacy)
        privacy_hint = QLabel(tr(
            "Sempre que você estiver na sessão e na garagem, a tela "
            "compartilhada (OBS/celular) mostra só uma imagem, "
            "escondendo o setup da transmissão. Ao sair da garagem "
            "ou pegar o controle do carro, os widgets voltam "
            "sozinhos. Na sua tela nada muda. O jogo informa que o "
            "carro está na garagem, mas não em qual aba você está: "
            "a proteção vale enquanto estiver na garagem."
        ))
        privacy_hint.setWordWrap(True)
        privacy_form.addRow(privacy_hint)
        self.privacy_toggle = QCheckBox(tr("Esconder setup na transmissão"))
        self.privacy_toggle.setChecked(privacy_enabled(self.config))
        self.privacy_toggle.toggled.connect(
            lambda value: self._set("hide_setup_in_garage", bool(value))
        )
        privacy_form.addRow(self.privacy_toggle)
        self.privacy_image_line = QLineEdit(
            str(self.config.get("privacy_image_path", "") or "")
        )
        self.privacy_image_line.setReadOnly(True)
        self.privacy_image_line.setPlaceholderText(tr(
            "Sem imagem escolhida: usa a imagem padrão do programa"
        ))
        choose_image = QPushButton(tr("Escolher imagem…"))
        choose_image.clicked.connect(self._choose_privacy_image)
        clear_image = QPushButton(tr("Usar padrão"))
        clear_image.clicked.connect(self._clear_privacy_image)
        image_row = QWidget()
        image_layout = QHBoxLayout(image_row)
        image_layout.setContentsMargins(0, 0, 0, 0)
        image_layout.addWidget(self.privacy_image_line, 1)
        image_layout.addWidget(choose_image)
        image_layout.addWidget(clear_image)
        privacy_form.addRow(tr("Imagem de proteção:"), image_row)
        self.privacy_mode_combo = QComboBox()
        self.privacy_mode_combo.addItem(
            tr("Centralizada (60% da tela)"), "centered"
        )
        self.privacy_mode_combo.addItem(tr("Tela cheia"), "fullscreen")
        mode_index = self.privacy_mode_combo.findData(
            privacy_display_mode(self.config)
        )
        self.privacy_mode_combo.setCurrentIndex(max(0, mode_index))
        self.privacy_mode_combo.currentIndexChanged.connect(
            lambda _index: self._set(
                "privacy_display_mode",
                self.privacy_mode_combo.currentData(),
            )
        )
        privacy_form.addRow(tr("Exibição da imagem:"), self.privacy_mode_combo)
        # Link direto da tela de protecao: fonte separada para colar
        # no navegador/OBS, mostrando so a imagem de protecao.
        self.privacy_link_line = QLineEdit()
        self.privacy_link_line.setReadOnly(True)
        self.privacy_link_line.setToolTip(tr(
            "Cole no navegador ou no OBS como fonte separada: "
            "mostra só a imagem de proteção, nunca o setup."
        ))
        privacy_copy = QPushButton(tr("Copiar link"))
        privacy_copy.clicked.connect(self._copy_privacy_url)
        privacy_link_row = QWidget()
        privacy_link_layout = QHBoxLayout(privacy_link_row)
        privacy_link_layout.setContentsMargins(0, 0, 0, 0)
        privacy_link_layout.addWidget(self.privacy_link_line, 1)
        privacy_link_layout.addWidget(privacy_copy)
        privacy_form.addRow(tr("Link da tela de proteção:"), privacy_link_row)
        # Status ao vivo: sem isto, "nao aparece no OBS" vira
        # adivinhacao entre sessao, garagem, servidor e cache.
        self.privacy_status_label = QLabel()
        self.privacy_status_label.setWordWrap(True)
        privacy_form.addRow(self.privacy_status_label)
        # Diagnostico copiavel: se a imagem nao aparecer no OBS,
        # ela cola este texto na conversa e o elo quebrado aparece
        # sem adivinhacao (estado/motivo/sessao/garagem/servidor/rota).
        self.privacy_diagnostic_button = QPushButton(
            tr("Copiar diagnóstico da proteção")
        )
        self.privacy_diagnostic_button.clicked.connect(
            self._copy_privacy_diagnostic
        )
        privacy_form.addRow(self.privacy_diagnostic_button)
        self._privacy_status_timer = QTimer(self)
        self._privacy_status_timer.timeout.connect(
            lambda: (self._refresh_status(),
                     self._refresh_privacy_status())
        )
        self._privacy_status_timer.start(500)
        connection_page.addWidget(privacy)
        connection_page.addStretch(1)

        widgets_page = add_editor_tab(tabs, "Widgets compartilhados")
        widgets_hint = QLabel(
            "Ative os widgets que deseja compartilhar. Cada link pode ser aberto "
            "separadamente no celular, em outro PC ou como fonte de navegador no OBS."
        )
        widgets_hint.setWordWrap(True)
        widgets_page.addWidget(widgets_hint)
        group = QGroupBox("Publicação individual")
        widgets_form = QFormLayout(group)
        chosen = set(self.config.get("published_widgets", []))
        # Ordem alfabetica pelo nome exibido no idioma atual, igual
        # a lista do painel web.
        ordered = sorted_widget_ids(
            AVAILABLE, {key: tr(WIDGET_LABELS.get(key, key)) for key in AVAILABLE}
        )
        for key in ordered:
            box = QCheckBox("Compartilhar")
            box.setChecked(key in chosen)
            box.toggled.connect(lambda value, current=key: self._toggle(current, value))
            widgets_form.addRow(WIDGET_LABELS.get(key, key.replace("_", " ").title()) + ":", box)
            url_line = QLineEdit()
            url_line.setReadOnly(True)
            copy_button = QPushButton(tr("Copiar link"))
            copy_button.clicked.connect(
                lambda _checked=False, current=key: self._copy_url(current)
            )
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 6)
            row_layout.addWidget(url_line, 1)
            row_layout.addWidget(copy_button)
            widgets_form.addRow("Link:", row)
            self.url_rows[key] = (url_line, copy_button)
        widgets_page.addWidget(group)
        widgets_page.addStretch(1)

        actions = QHBoxLayout()
        restore = QPushButton("Restaurar padrão")
        close = QPushButton("Fechar")
        restore.clicked.connect(self.restore_requested.emit)
        close.clicked.connect(self.accept)
        actions.addWidget(restore)
        actions.addStretch()
        actions.addWidget(close)
        root.addLayout(actions)
        self._tokens = apply_editor_style(self, self.config)
        self._refresh_links()

    def _set_status_object_name(self, name: str) -> None:
        # Verde/vermelho semantico do status vem da folha
        # compartilhada do editor (QLabel#statusOn/statusOff em
        # widget/base/style.py), nao de stylesheet fixo aqui: assim
        # o editor segue o tema como os demais.
        if self.status_label is None:
            return
        self.status_label.setObjectName(name)
        style = self.status_label.style()
        style.unpolish(self.status_label)
        style.polish(self.status_label)

    def _set(self, key: str, value: Any) -> None:
        self.config[key] = value
        self.config_changed.emit(deepcopy(self.config))
        self._refresh_links()

    def _toggle(self, key: str, value: bool) -> None:
        selected = [item for item in self.config.get("published_widgets", []) if item != key]
        if value:
            selected.append(key)
        self._set("published_widgets", selected)

    def _choose_privacy_image(self) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self,
            tr("Escolher imagem de proteção"),
            str(self.config.get("privacy_image_path", "") or ""),
            tr("Imagens (*.png *.jpg *.jpeg *.webp *.gif *.bmp)"),
        )
        if path:
            self.privacy_image_line.setText(path)
            self._set("privacy_image_path", path)

    def _clear_privacy_image(self) -> None:
        self.privacy_image_line.clear()
        self._set("privacy_image_path", "")

    def _toggle_sharing(self) -> None:
        # Ativar aqui mesmo sobe o servidor pelo mesmo caminho do menu
        # (config_changed -> update_widget_config -> UrlServerWidget).
        self._set("enabled", not sharing_enabled(self.config))

    def _test_dashboard(self) -> None:
        if self.dashboard_line is not None and self.dashboard_line.text():
            QDesktopServices.openUrl(QUrl(self.dashboard_line.text()))

    def _base_urls(self) -> list[str]:
        # IP detectado na hora, nunca um IP velho salvo: se o roteador
        # trocou o IP do PC, o link e o QR acompanham ao abrir/atualizar.
        port = _safe_int(self.config.get("port", 8765), 8765)
        bases = [f"http://{host}:{port}" for host in detect_network_hosts()]
        mdns_url = f"http://sectorflow.local:{port}"
        if mdns_url not in bases:
            bases.append(mdns_url)
        return bases

    def _server_status(self) -> dict[str, Any]:
        if self._status_provider is None:
            return {}
        try:
            return dict(self._status_provider() or {})
        except Exception:
            return {}

    def _refresh_status(self) -> None:
        enabled = sharing_enabled(self.config)
        # LIGADO de verdade: ativado nao basta, o servidor precisa
        # estar ouvindo; se nao subiu, mostra o erro em vez de
        # prometer que o link abre.
        status = self._server_status()
        listening = config_bool(status.get("server_listening"), False)
        if self.status_label is not None:
            if enabled and listening:
                self.status_label.setText(
                    "● SERVIDOR LIGADO — o link abaixo já abre no "
                    "celular e no OBS."
                )
                self._set_status_object_name("statusOn")
            elif enabled:
                error = str(status.get("last_error") or "").strip()
                self.status_label.setText(
                    "● ATIVADO, MAS O SERVIDOR NÃO SUBIU — o link "
                    "abaixo ainda NÃO abre."
                    + (f" Erro: {error}" if error else
                       " Aguarde alguns segundos ou desative e "
                       "ative de novo.")
                )
                self._set_status_object_name("statusOff")
            else:
                self.status_label.setText(
                    "● SERVIDOR DESLIGADO — o link abaixo NÃO vai abrir "
                    "no celular nem no OBS até ativar o compartilhamento."
                )
                self._set_status_object_name("statusOff")
        if self.toggle_button is not None:
            self.toggle_button.setText(
                "Desativar compartilhamento" if enabled
                else "Ativar compartilhamento"
            )

    def _refresh_qr(self, url: str) -> None:
        if self.qr_label is None:
            return
        try:
            matrix = qr_matrix(url)
        except ValueError:
            self.qr_label.clear()
            return
        quiet = 2
        scale = 6
        size = (len(matrix) + 2 * quiet) * scale
        image = QImage(size, size, QImage.Format.Format_RGB32)
        image.fill(QColor("#ffffff"))
        painter = QPainter(image)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#000000"))
        for y, row in enumerate(matrix):
            for x, dark in enumerate(row):
                if dark:
                    painter.drawRect(
                        (x + quiet) * scale, (y + quiet) * scale, scale, scale
                    )
        painter.end()
        self.qr_label.setPixmap(QPixmap.fromImage(image))

    def _open_windows_firewall(self) -> None:
        # So abre a tela do firewall; quem confirma qualquer
        # liberacao e a usuaria, na tela do Windows.
        if sys.platform == "win32":
            try:
                os.startfile("wf.msc")  # type: ignore[attr-defined]
                return
            except OSError:
                pass
        QDesktopServices.openUrl(QUrl("ms-settings:windowsdefender"))

    def _load_network_profiles(self) -> None:
        def work() -> None:
            self._profiles_done.emit(windows_network_profiles())

        threading.Thread(target=work, name="SectorFlow-netprofile", daemon=True).start()

    def _show_network_profiles(self, profiles: list) -> None:
        if self.network_label is None:
            return
        if not profiles:
            self.network_label.setText(tr(
                "Rede do Windows: não foi possível detectar se está "
                "pública ou privada. Confira em Configurações > Rede "
                "e Internet: para o celular acessar, ela deve estar "
                "como Privada."
            ))
            return
        parts = []
        for profile in profiles:
            category = str(profile.get("category", ""))
            label = (
                tr("Privada") if category.lower().startswith("priv")
                else tr("Pública") if category.lower().startswith("pub")
                else category
            )
            parts.append(f"{profile.get('name')}: {label}")
        text = tr("Rede do Windows: {profiles}.", profiles=", ".join(parts))
        if any(str(p.get("category", "")).lower().startswith("pub") for p in profiles):
            text += " " + tr(
                "Rede pública bloqueia o celular: mude para Privada "
                "nas configurações do Wi-Fi."
            )
        self.network_label.setText(text)

    def _run_selftest(self) -> None:
        if self.selftest_label is not None:
            self.selftest_label.setText(tr("Autoteste: verificando se o servidor responde neste PC…"))
        port = self.config.get("port", 8765)

        def work() -> None:
            self._probe_done.emit(probe_server(port))

        threading.Thread(target=work, name="SectorFlow-selftest", daemon=True).start()

    def _show_probe_result(self, result: dict) -> None:
        if self.selftest_label is None:
            return
        port = result.get("port", 8765)
        bind = effective_bind_host(self.config.get("bind_host", "0.0.0.0"))
        if not sharing_enabled(self.config):
            text = tr(
                "Autoteste: servidor DESLIGADO (não responde, como esperado). "
                "Ative o compartilhamento para o celular carregar."
            )
        elif result.get("ok"):
            text = tr(
                "Autoteste: servidor RESPONDENDO neste PC em {bind}:{port}. "
                "Se o celular não carregar, libere o SectorFlow no firewall "
                "do Windows (entrada TCP porta {port}) e confira o IP do link.",
                bind=bind, port=port,
            )
        else:
            text = tr(
                "Autoteste: servidor NÃO respondeu em {address} "
                "({error}). Causas prováveis: porta {port} "
                "ocupada por outro programa ou firewall do Windows "
                "bloqueando. Libere a entrada TCP {port} para o SectorFlow "
                "no firewall ou troque a porta acima.",
                address=result.get("address"), error=result.get("error"), port=port,
            )
        self.selftest_label.setText(text)

    def _refresh_links(self) -> None:
        self._refresh_status()
        self._refresh_privacy_status()
        QTimer.singleShot(700, self._run_selftest)
        QTimer.singleShot(700, self._load_network_profiles)
        bases = self._base_urls()
        primary = bases[0]
        url = dashboard_url(self.config, [primary.split("//", 1)[1].rsplit(":", 1)[0]])
        if self.dashboard_line is not None:
            self.dashboard_line.setText(url)
            self.dashboard_line.setToolTip("Links alternativos: " + ", ".join(bases[1:]))
        self._refresh_qr(url)
        selected = set(self.config.get("published_widgets", []))
        host = primary.split("//", 1)[1].rsplit(":", 1)[0]
        if self.privacy_link_line is not None:
            # IP atual e porta configurada, igual aos outros links:
            # mudou IP/porta, o link da protecao acompanha.
            self.privacy_link_line.setText(privacy_url(self.config, [host]))
        for key, (line, button) in self.url_rows.items():
            # Link direto de cada widget, com IP atual e porta
            # configurada, sempre copiavel para colar no
            # navegador/OBS sem navegar pelo painel.
            line.setText(widget_url(self.config, key, [host]))
            active = key in selected
            line.setEnabled(True)
            button.setEnabled(True)
            line.setToolTip(
                tr("URL ativa para OBS") if active
                else tr("Ative Publicar para liberar esta URL")
            )

    def _refresh_privacy_status(self) -> None:
        if self.privacy_status_label is None:
            return
        status: dict[str, Any] = {}
        if self._status_provider is not None:
            try:
                status = dict(self._status_provider() or {})
            except Exception:
                status = {}
        reason = str(status.get("reason", "waiting_garage"))
        texts = {
            "active_garage": tr("Proteção agora: ATIVA — na garagem"),
            "driving": tr("Proteção agora: inativa — dentro do carro"),
            "outside_session": tr(
                "Proteção agora: inativa — fora da sessão"
            ),
            "disabled": tr("Proteção agora: inativa — opção desligada"),
            "waiting_garage": tr(
                "Proteção agora: inativa — aguardando sessão/garagem"
            ),
        }
        text = texts.get(reason, texts["waiting_garage"])
        if status:
            age = status.get("privacy_screen_last_age_s")
            if age is None:
                access = tr("OBS ainda não acessou a tela de proteção")
            else:
                access = tr(
                    "OBS acessou a tela de proteção há {seconds}s",
                    seconds=max(0, round(float(age))),
                )
            text += "\n" + tr(
                "Servidor: {server} · porta {port} · {access}",
                server=(
                    tr("respondendo")
                    if status.get("server_listening")
                    else tr("parado")
                ),
                port=status.get("listening_port")
                or _safe_int(self.config.get("port", 8765), 8765),
                access=access,
            )
        self.privacy_status_label.setText(text)
        self._set_status_object_name_for(
            self.privacy_status_label,
            "statusOn" if reason == "active_garage" else "statusOff",
        )

    @staticmethod
    def _set_status_object_name_for(label: QLabel, name: str) -> None:
        label.setObjectName(name)
        style = label.style()
        style.unpolish(label)
        style.polish(label)

    def _copy_dashboard_url(self) -> None:
        if self.dashboard_line is None:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.dashboard_line.text())

    def _copy_privacy_diagnostic(self) -> None:
        status: dict[str, Any] = {}
        if self._status_provider is not None:
            try:
                status = dict(self._status_provider() or {})
            except Exception:
                status = {}
        link = (
            self.privacy_link_line.text()
            if self.privacy_link_line is not None else ""
        )
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(privacy_diagnostic_text(status, link))
        self.privacy_diagnostic_button.setText(
            tr("Diagnóstico copiado — cole na conversa")
        )

    def _copy_privacy_url(self) -> None:
        if self.privacy_link_line is None:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.privacy_link_line.text())

    def _copy_url(self, key: str) -> None:
        line, _button = self.url_rows[key]
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(line.text())
