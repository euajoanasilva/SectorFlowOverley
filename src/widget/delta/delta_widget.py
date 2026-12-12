from __future__ import annotations

import math
import time
from collections import deque
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QMouseEvent, QPaintEvent, QPainter
from PySide6.QtWidgets import QWidget

from .delta_animation import (
    FastestAnnouncementQueue,
    SmoothValue,
    TimedFade,
    config_bool,
    fastest_lap_enabled,
    sector_visible_until,
)
from src.widget.base.config_defaults import DELTA_DEFAULTS, delta_element_enabled
from src.widget.flags.flags_logic import FlagsLogic
from .delta_logo_manager import DeltaLogoManager
from .delta_models import DeltaViewData, FastestLapData, session_flag_state
from .delta_renderer import DeltaRenderer
from .delta_sector_tracker import DeltaSectorTracker
from .delta_session_tracker import DeltaSessionTracker
from .delta_personal_best import (
    completed_lap_delta,
    reference_delta,
    DeltaPositionSynchronizer,
)
from src.laps.archive import LapArchiveStore, local_owner_key
from src.laps.timing import current_lap_elapsed_s
from src.widget.standings.standings_logic import StandingsLogic


class DeltaWidget(QWidget):
    geometry_changed = Signal(
        str,
        float,
        float,
        float,
        float,
    )
    selected = Signal(str)

    def __init__(
        self,
        widget_id: str,
        config: dict[str, Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.widget_id = widget_id
        self.config = config
        self.project_root = (
            Path(__file__).resolve().parents[3]
        )

        self.logo_manager = DeltaLogoManager(
            self.project_root,
            str(
                config.get(
                    "logo_directory",
                    "images/logos",
                )
            ),
        )
        self.session_tracker = DeltaSessionTracker(
            self.logo_manager
        )
        self.sector_tracker = DeltaSectorTracker(
            tolerance_s=float(
                config.get(
                    "sector_tolerance_seconds",
                    0.001,
                )
            )
        )
        self.renderer = DeltaRenderer(
            self.logo_manager
        )
        # Mesma identificacao de bandeiras do Flags/standings para a
        # cor do bloco de sessao do cabecalho (amarela/azul/verde).
        # Config vazia: os interruptores do editor do Flags nao
        # desligam a cor aqui; valem as regras de identificacao.
        self._flags_logic = FlagsLogic({})
        self.lap_archive: LapArchiveStore | None = None
        self._personal_best_cache_key: tuple[str, ...] | None = None
        self._personal_best_trace: list[dict[str, float]] = []
        self._personal_best_lap_seconds = 0.0
        self._personal_best_sectors: tuple[float | None, float | None, float | None] = (
            None, None, None,
        )
        self._personal_best_lap_count: int | None = None
        self._completed_lap_delta: float | None = None
        self._completed_lap_delta_until = 0.0
        self._next_personal_best_check = 0.0
        self._delta_position_sync = DeltaPositionSynchronizer()

        self.view_data = DeltaViewData()
        self._target_delta = 0.0
        self._smooth_delta = SmoothValue(
            response=float(
                config.get(
                    "delta_smoothing",
                    12.0,
                )
            )
        )
        self._fastest_fade = TimedFade()
        self._fastest_queue = FastestAnnouncementQueue()
        self._fastest_data: list[FastestLapData] = []
        self._last_fastest_count = 0
        self._sector_visible_until = 0.0
        self._sector_show_seconds_applied = float(
            DELTA_DEFAULTS["sector_show_seconds"]
        )
        self._sector_was_visible = False
        self._delta_history: deque[float] = deque(
            maxlen=max(
                20,
                int(
                    config.get(
                        "history_points",
                        240,
                    )
                ),
            )
        )

        self.edit_mode = False
        self._dragging = False
        self._resizing = False
        self._drag_offset = QPoint()
        self._resize_start_global = QPoint()
        self._resize_start_size = None
        self._fitting_content = False
        self._last_tick = time.monotonic()
        self._last_painted_state: tuple | None = None

        # 420 px era exatamente a largura salva em telas 1920 px. Por isso o
        # usuário conseguia aumentar, mas nunca diminuir o Delta.
        self.setMinimumSize(180, 48)
        self.setAttribute(
            Qt.WidgetAttribute.WA_TranslucentBackground,
            True,
        )
        self.setWindowTitle(
            "Sector Flow Drive - Delta V2.1"
        )

        self._animation_timer = QTimer(self)
        self._animation_timer.timeout.connect(
            self._animate
        )
        self._animation_timer.start(33)

        self.apply_config()

    def apply_config(self) -> None:
        self.setWindowOpacity(
            float(
                self.config.get(
                    "opacity",
                    0.96,
                )
            )
        )
        self._smooth_delta.response = max(
            1.0,
            float(
                self.config.get(
                    "delta_smoothing",
                    12.0,
                )
            ),
        )

        history_points = max(
            20,
            int(
                self.config.get(
                    "history_points",
                    240,
                )
            ),
        )

        if (
            self._delta_history.maxlen
            != history_points
        ):
            self._delta_history = deque(
                self._delta_history,
                maxlen=history_points,
            )

        self.sector_tracker.tolerance_s = max(
            0.0001,
            float(
                self.config.get(
                    "sector_tolerance_seconds",
                    0.001,
                )
            ),
        )

        self.logo_manager.set_directory(
            str(
                self.config.get(
                    "logo_directory",
                    "images/logos",
                )
            )
        )
        self._fit_content_if_enabled()
        self.update()

    def apply_normalized_geometry(
        self,
        screen_geometry,
    ) -> None:
        position = self.config.get(
            "position",
            {},
        )
        size = self.config.get(
            "size",
            {},
        )
        scale = float(
            self.config.get(
                "scale",
                1.0,
            )
        )

        width = max(
            self.minimumWidth(),
            int(
                screen_geometry.width()
                * float(
                    size.get(
                        "width",
                        0.56,
                    )
                )
                * scale
            ),
        )
        configured_height = max(
            self.minimumHeight(),
            int(
                screen_geometry.height()
                * float(
                    size.get(
                        "height",
                        0.36,
                    )
                )
                * scale
            ),
        )
        height = (
            self.renderer.preferred_height(
                width,
                self.config,
                self._fastest_count(),
                self.view_data.sector_visible,
            )
            if config_bool(self.config.get("auto_fit_content", True), True)
            else configured_height
        )

        x = int(
            screen_geometry.left()
            + screen_geometry.width()
            * float(
                position.get(
                    "x",
                    0.22,
                )
            )
        )
        y = int(
            screen_geometry.top()
            + screen_geometry.height()
            * float(
                position.get(
                    "y",
                    0.18,
                )
            )
        )

        from src.widget.base.text_fit import clamp_geometry
        x, y, width, height = clamp_geometry(
            x, y, width,
            max(self.minimumHeight(), height),
            screen_geometry)
        self.setGeometry(x, y, width, height)

    def update_from_session(
        self,
        session: Any,
    ) -> None:
        if session is None:
            return

        # A sessao so existe nesta atualizacao de telemetria. Guardar o valor
        # aqui evita que o timer de animacao tente acessar uma variavel local
        # inexistente entre dois quadros.
        self.view_data.split_label = str(
            getattr(session, "split_label", "") or ""
        ).strip()

        player = getattr(
            session,
            "player",
            None,
        )
        raw_delta = (
            float(
                getattr(
                    player,
                    "delta_best_s",
                    0.0,
                )
                or 0.0
            )
            if player
            else 0.0
        )

        compare_personal = config_bool(
            self.config.get("compare_personal_best", True), True
        )
        if compare_personal:
            # Comparacao pessoal ligada: o delta do jogo (mDeltaBest)
            # NUNCA entra como reserva. Sem referencia valida o widget
            # mostra "--.---" em vez de ganho/perda de outra referencia.
            self._target_delta = 0.0
            self.view_data.delta_available = False
        else:
            self._target_delta = raw_delta
            self._smooth_delta.set_target(raw_delta)
            self._delta_history.append(raw_delta)
            self.view_data.delta_available = True

        result = self.session_tracker.update(
            session,
            announce_initial_fastest=config_bool(
                self.config.get(
                    "announce_initial_fastest",
                    False,
                )
            ),
            scope=str(
                self.config.get(
                    "fastest_lap_scope",
                    "all_classes",
                )
            ),
        )

        if result.session_changed:
            self._fastest_fade.reset()
            self._fastest_queue.reset()
            self._fastest_data = []
            self._delta_history.clear()
            self._smooth_delta.reset(
                raw_delta
            )
            self.sector_tracker.reset()
            self._personal_best_lap_count = None
            self._completed_lap_delta = None
            self._completed_lap_delta_until = 0.0
            self._delta_position_sync.reset()

        if compare_personal:
            personal_best_delta = self._personal_best_delta(session, player)
            if personal_best_delta is not None:
                self._target_delta = personal_best_delta
                self._smooth_delta.set_target(personal_best_delta)
                self._delta_history.append(personal_best_delta)
                self.view_data.delta_available = True
            else:
                self._smooth_delta.reset(0.0)
                self.view_data.delta_available = False

        always_visible = config_bool(
            self.config.get(
                "fastest_lap_always_visible",
                False,
            )
        )
        announcement_enabled = fastest_lap_enabled(self.config)

        if not announcement_enabled:
            # Elemento desligado no editor: nunca anuncia. O tracker já
            # registrou os tempos acima, então religar não dispara um
            # anúncio atrasado da volta que já existia.
            self._clear_fastest_announcement()

        elif result.new_announcements:
            # Uma volta mais rapida por categoria: todas disparam e
            # entram na fila, sem uma sobrescrever a outra quando duas
            # categorias baixam a volta quase juntas.
            self._fastest_queue.enqueue(
                result.new_announcements,
                visible_seconds=float(
                    self.config.get(
                        "fastest_lap_show_seconds",
                        5.0,
                    )
                ),
                fade_seconds=float(
                    self.config.get(
                        "fastest_lap_fade_seconds",
                        0.30,
                    )
                ),
                always_visible=always_visible,
            )
            current = self._fastest_queue.current
            self._fastest_data = [current] if current is not None else []

        elif (
            always_visible
            and result.current_fastest is not None
        ):
            if self._fastest_queue.current is None:
                self._fastest_queue.enqueue(
                    [result.current_fastest],
                    visible_seconds=float(
                        self.config.get(
                            "fastest_lap_show_seconds",
                            5.0,
                        )
                    ),
                    fade_seconds=float(
                        self.config.get(
                            "fastest_lap_fade_seconds",
                            0.30,
                        )
                    ),
                    always_visible=True,
                )
            current = self._fastest_queue.current
            self._fastest_data = [current] if current is not None else []

        self.view_data.session_key = (
            result.session_key
        )
        self.view_data.session_time_text = (
            self._format_duration(
                float(
                    getattr(
                        session,
                        "remaining_time_s",
                        0.0,
                    )
                    or 0.0
                )
            )
        )
        self.view_data.session_name = (
            self._session_name(
                int(
                    getattr(
                        session,
                        "session",
                        0,
                    )
                    or 0
                )
            )
        )
        self.view_data.track_state = (
            self._track_state(session)
        )
        self.view_data.flag_state = self._session_flag_state(session)
        # Mesma fonte/sessao, sem fonte nova: temperaturas e hora do dia
        # ja vem no objeto de sessao (shared memory/REST do LMU).
        self.view_data.air_temp_c = self._read_number(session, "ambient_temp_c")
        self.view_data.track_temp_c = self._read_number(session, "track_temp_c")
        self.view_data.time_of_day_s = self._read_number(session, "time_of_day")

        player_driver = next(
            (
                row for row in (getattr(session, "drivers", []) or [])
                if bool(getattr(row, "is_player", False))
            ),
            None,
        )
        outstanding = self._player_penalties(session)
        current, limit = self._track_limit_data(session, player_driver)

        self.view_data.penalties = outstanding
        self.view_data.penalties_current = current
        self.view_data.penalties_limit = limit
        self.view_data.track_limits_text = (
            StandingsLogic._driver_track_limits_text(
                player_driver, session, True
            )
            if player_driver is not None
            else "--"
        )
        sector_values = self.sector_tracker.update(
            session,
            result.session_key,
            # Comparacao pessoal ligada: o setor usa a MESMA volta
            # arquivada da linha do delta (tupla, mesmo vazia), nunca
            # o melhor setor isolado da sessao. Desligada: None e o
            # tracker volta ao melhor setor pessoal da sessao.
            personal_best_sectors=(
                self._personal_best_sectors
                if config_bool(self.config.get("compare_personal_best", True), True)
                else None
            ),
        )
        changed_index = self.sector_tracker.last_changed_index
        if changed_index is not None:
            self.view_data.sectors = [sector_values[changed_index]]
            self._sector_show_seconds_applied = self._sector_show_seconds()
            self._sector_visible_until = (
                time.monotonic() + self._sector_show_seconds_applied
            )
            self.view_data.sector_visible = True
            self._fit_content_if_enabled()

        self.update()

    def _personal_best_delta(self, session: Any, player: Any) -> float | None:
        if not config_bool(self.config.get("compare_personal_best", True), True) or player is None:
            return None
        driver = next(
            (row for row in (getattr(session, "drivers", []) or []) if bool(getattr(row, "is_player", False))),
            None,
        )
        if driver is None:
            return None

        track = str(getattr(session, "track_name", "") or "")
        category = str(getattr(driver, "vehicle_class", "") or "")
        model = str(getattr(driver, "vehicle_model", "") or "")
        filename = str(getattr(driver, "vehicle_filename", "") or "")
        scope = str(self.config.get("personal_best_scope", "category") or "category").casefold()
        if scope not in {"category", "model"}:
            scope = "category"
        owner = local_owner_key()
        track_length_key = int(round(float(getattr(session, "track_length_m", 0.0) or 0.0) / 50.0))
        cache_key = (owner, track.casefold(), str(track_length_key), category.casefold(), model.casefold(), filename.casefold(), scope)
        now = time.monotonic()
        cache_key_changed = cache_key != self._personal_best_cache_key
        if cache_key_changed:
            if self.lap_archive is None:
                self.lap_archive = LapArchiveStore()
            record = self.lap_archive.best(
                track, category, model, filename, scope, owner,
                track_length_m=float(getattr(session, "track_length_m", 0.0) or 0.0),
            )
            self._personal_best_trace = record.trace if record is not None else []
            self._personal_best_lap_seconds = (
                float(record.lap_seconds) if record is not None else 0.0
            )
            self._personal_best_sectors = (
                (
                    float(record.sector1) if record.sector1 > 0.0 else None,
                    float(record.sector2) if record.sector2 > 0.0 else None,
                    float(record.sector3) if record.sector3 > 0.0 else None,
                )
                if record is not None
                else (None, None, None)
            )
            self._personal_best_cache_key = cache_key
            self._next_personal_best_check = now + 0.25

        live = getattr(driver, "live_scoring", None)
        live = live if isinstance(live, dict) else {}
        scoring_laps = int(live.get("laps", getattr(driver, "laps", 0)) or 0)
        telemetry_laps = int(
            live.get("lap_number", getattr(driver, "lap_number", scoring_laps)) or 0
        )
        # The telemetry counter resets distance early, but mTotalLaps is the
        # counter paired with the official last_lap_s value. Keep those jobs
        # separate: the max value resets position sync, scoring_laps confirms
        # the completed time.
        lap_marker = max(scoring_laps, telemetry_laps)
        previous_lap_count = self._personal_best_lap_count

        if previous_lap_count is None:
            self._personal_best_lap_count = scoring_laps
        elif scoring_laps > previous_lap_count:
            self._completed_lap_delta = completed_lap_delta(
                getattr(driver, "last_lap_s", 0.0),
                self._personal_best_lap_seconds,
                invalidated=bool(getattr(driver, "last_lap_invalidated", False)),
            )
            self._completed_lap_delta_until = (
                now + 1.35 if self._completed_lap_delta is not None else 0.0
            )
            self._personal_best_lap_count = scoring_laps
        elif scoring_laps < previous_lap_count:
            self._personal_best_lap_count = scoring_laps
            self._completed_lap_delta = None
            self._completed_lap_delta_until = 0.0

        # Compare the lap that just crossed the line against the reference
        # that was active during that lap BEFORE refreshing a newly saved PB.
        # Otherwise the archive can replace the reference first and make a
        # record lap compare against itself (zero delta), or erase the delta
        # from the completed lap entirely.
        if not cache_key_changed and now >= self._next_personal_best_check:
            if self.lap_archive is None:
                self.lap_archive = LapArchiveStore()
            record = self.lap_archive.best(
                track, category, model, filename, scope, owner,
                track_length_m=float(getattr(session, "track_length_m", 0.0) or 0.0),
            )
            self._personal_best_trace = record.trace if record is not None else []
            self._personal_best_lap_seconds = (
                float(record.lap_seconds) if record is not None else 0.0
            )
            self._personal_best_sectors = (
                (
                    float(record.sector1) if record.sector1 > 0.0 else None,
                    float(record.sector2) if record.sector2 > 0.0 else None,
                    float(record.sector3) if record.sector3 > 0.0 else None,
                )
                if record is not None
                else (None, None, None)
            )
            self._next_personal_best_check = now + 0.25

        if (
            self._completed_lap_delta is not None
            and now < self._completed_lap_delta_until
        ):
            return self._completed_lap_delta
        if now >= self._completed_lap_delta_until:
            self._completed_lap_delta = None

        if bool(getattr(player, "current_lap_invalidated", False)):
            return None
        if (
            bool(getattr(driver, "in_pits", False))
            or bool(getattr(driver, "pitting", False))
            or bool(getattr(driver, "in_garage", False))
        ):
            # Pit/garagem nao e volta comparavel: sem numero errado.
            return None

        trace = self._personal_best_trace
        track_length = float(getattr(session, "track_length_m", 0.0) or 0.0)
        distance = float(
            live.get("lap_distance_m", getattr(driver, "lap_distance_m", 0.0)) or 0.0
        )
        elapsed = current_lap_elapsed_s(driver, session)
        if (
            not math.isfinite(track_length)
            or track_length <= 0.0
            or not math.isfinite(elapsed)
            or elapsed <= 0.3
            or not math.isfinite(distance)
            or len(trace) < 2
        ):
            return None
        synced_distance = self._delta_position_sync.update(
            raw_distance_m=distance,
            elapsed_s=elapsed,
            speed_kmh=float(getattr(player, "speed_kmh", 0.0) or 0.0),
            lap_marker=lap_marker,
            track_length_m=track_length,
        )
        if synced_distance is None:
            return None
        fraction = max(0.0, min(1.0, synced_distance / track_length))
        # Positivo = tempo perdido contra a melhor volta de referencia;
        # negativo = tempo ganho. Diferenca acumulada na MESMA distancia
        # da pista, com o traco normalizado (origem na linha e escala no
        # tempo oficial) — metodo do TinyPedal, sem usar o delta do jogo.
        return reference_delta(
            trace, fraction, elapsed, self._personal_best_lap_seconds
        )

    def _clear_fastest_announcement(self) -> None:
        self._fastest_fade.stop()
        self._fastest_queue.clear()
        self._fastest_data = []
        self.view_data.fastest_lap = None
        self.view_data.fastest_laps = []
        self.view_data.fastest_alpha = 0.0

    def _sector_show_seconds(self) -> float:
        return max(
            0.5,
            float(
                self.config.get(
                    "sector_show_seconds",
                    DELTA_DEFAULTS["sector_show_seconds"],
                )
            ),
        )

    def _reconfigure_sector_announcement(self, now: float | None = None) -> None:
        """Tempo do anúncio de setor mudou com ele na tela: recalcula.

        Mesmo comportamento do anúncio de melhor volta
        (``TimedFade.reconfigure``): a janela recomeça agora com o
        tempo novo, em vez de expirar pelo tempo antigo.
        """
        configured = self._sector_show_seconds()
        current = time.monotonic() if now is None else float(now)
        self._sector_visible_until = sector_visible_until(
            current,
            self._sector_visible_until,
            self._sector_show_seconds_applied,
            configured,
        )
        self._sector_show_seconds_applied = configured

    def update_config(
        self,
        config: dict[str, Any],
    ) -> None:
        self.config = config
        self._reconfigure_sector_announcement()
        # Ajustes do anúncio valem na hora, mesmo com ele na tela:
        # desligar o elemento some com o anúncio; desligar o "sempre
        # visível" ou mudar o tempo reconfigura o temporizador em
        # andamento (antes ele guardava o ajuste antigo e o anúncio
        # ficava direto, ignorando o editor).
        if not fastest_lap_enabled(config):
            self._clear_fastest_announcement()
        elif self._fastest_queue.active:
            self._fastest_queue.reconfigure(
                visible_seconds=float(
                    config.get("fastest_lap_show_seconds", 5.0)
                ),
                fade_seconds=float(
                    config.get("fastest_lap_fade_seconds", 0.30)
                ),
                always_visible=config_bool(
                    config.get("fastest_lap_always_visible", False)
                ),
            )
        self.apply_config()
        self._fit_content_if_enabled()
        self.update()

    def set_edit_mode(
        self,
        enabled: bool,
    ) -> None:
        self.edit_mode = bool(enabled)
        # Mantém o redimensionamento acessível mesmo se novos controles
        # filhos forem adicionados ao Delta no futuro.
        for child in self.findChildren(QWidget):
            child.setAttribute(
                Qt.WidgetAttribute.WA_TransparentForMouseEvents,
                self.edit_mode,
            )
        self.setCursor(
            Qt.CursorShape.SizeAllCursor
            if enabled
            else Qt.CursorShape.ArrowCursor
        )
        self.update()

    def closeEvent(self, event) -> None:
        self._animation_timer.stop()
        event.accept()

    def clear_history(self) -> None:
        self._delta_history.clear()
        self.update()

    def reset_session_state(self) -> None:
        self.session_tracker.reset()
        self.sector_tracker.reset()
        self._flags_logic.reset()
        self._personal_best_lap_count = None
        self._completed_lap_delta = None
        self._completed_lap_delta_until = 0.0
        self._delta_position_sync.reset()
        self._fastest_fade.reset()
        self._fastest_queue.reset()
        self._fastest_data = []
        self._delta_history.clear()
        self._smooth_delta.reset(0.0)
        self.view_data = DeltaViewData()
        self._fit_content_if_enabled()
        self.update()

    def paintEvent(
        self,
        event: QPaintEvent,
    ) -> None:
        del event

        painter = QPainter(self)
        self.renderer.draw(
            painter,
            QRectF(self.rect()),
            self.view_data,
            list(self._delta_history),
            self.config,
            self.edit_mode,
        )

        if self.edit_mode:
            self._draw_resize_handle(
                painter
            )

    def mousePressEvent(
        self,
        event: QMouseEvent,
    ) -> None:
        if (
            not self.edit_mode
            or event.button()
            != Qt.MouseButton.LeftButton
        ):
            event.ignore()
            return

        self.selected.emit(self.widget_id)

        if self._is_resize_zone(event.position()):
            self._resizing = True
            self._resize_start_global = (
                event.globalPosition().toPoint()
            )
            self._resize_start_size = (
                self.size()
            )
            self.setCursor(
                Qt.CursorShape.SizeFDiagCursor
            )
        else:
            self._dragging = True
            self._drag_offset = (
                event.globalPosition().toPoint()
                - self.frameGeometry().topLeft()
            )
            self.setCursor(
                Qt.CursorShape.ClosedHandCursor
            )

        event.accept()

    def mouseMoveEvent(
        self,
        event: QMouseEvent,
    ) -> None:
        if not self.edit_mode:
            event.ignore()
            return

        if (
            self._resizing
            and self._resize_start_size
            is not None
        ):
            delta = (
                event.globalPosition().toPoint()
                - self._resize_start_global
            )
            start_w = self._resize_start_size.width()
            start_h = max(1, self._resize_start_size.height())
            width_from_x = start_w + delta.x()
            width_from_y = start_w + delta.y() * (start_w / start_h)
            width = max(
                self.minimumWidth(),
                round(width_from_x if abs(delta.x()) >= abs(delta.y()) else width_from_y),
            )

            if config_bool(self.config.get("auto_fit_content", True), True):
                height = (
                    self.renderer.preferred_height(
                        width,
                        self.config,
                        self._fastest_count(),
                        self.view_data.sector_visible,
                    )
                )
            else:
                height = max(
                    self.minimumHeight(),
                    self._resize_start_size.height()
                    + delta.y(),
                )

            self.resize(width, height)
            event.accept()
            return

        if self._dragging:
            self.move(
                event.globalPosition().toPoint()
                - self._drag_offset
            )
            event.accept()
            return

        self.setCursor(
            Qt.CursorShape.SizeFDiagCursor
            if self._is_resize_zone(event.position())
            else Qt.CursorShape.SizeAllCursor
        )

    def mouseReleaseEvent(
        self,
        event: QMouseEvent,
    ) -> None:
        if (
            event.button()
            != Qt.MouseButton.LeftButton
        ):
            event.ignore()
            return

        changed = (
            self._dragging
            or self._resizing
        )
        self._dragging = False
        self._resizing = False
        self.setCursor(
            Qt.CursorShape.SizeAllCursor
            if self.edit_mode
            else Qt.CursorShape.ArrowCursor
        )

        if changed:
            self._emit_normalized_geometry()
            event.accept()
            return

        event.ignore()

    def _animate(self) -> None:
        now = time.monotonic()
        dt = now - self._last_tick
        self._last_tick = now

        self.view_data.delta_s = (
            self._smooth_delta.step(dt)
        )
        if not fastest_lap_enabled(self.config):
            self._clear_fastest_announcement()
            alpha = 0.0
        else:
            # Fila por categoria: o anuncio atual fica o tempo
            # configurado (com fade) e o proximo entra em seguida,
            # sem perder nem sobrepor. "Sempre visivel" mantem o
            # ultimo na tela depois de mostrar a fila.
            current, alpha = self._fastest_queue.tick(
                visible_seconds=float(
                    self.config.get("fastest_lap_show_seconds", 5.0)
                ),
                fade_seconds=float(
                    self.config.get("fastest_lap_fade_seconds", 0.30)
                ),
                always_visible=config_bool(
                    self.config.get(
                        "fastest_lap_always_visible",
                        False,
                    )
                ),
                now=now,
            )
            self._fastest_data = [current] if current is not None else []

        self.view_data.fastest_lap = (
            self._fastest_data[0]
            if self._fastest_data
            else None
        )
        self.view_data.fastest_laps = list(self._fastest_data)
        self.view_data.fastest_alpha = alpha
        self._reconfigure_sector_announcement(now)
        self.view_data.sector_visible = now < self._sector_visible_until
        if not self.view_data.sector_visible:
            self.view_data.sectors = []

        if self.view_data.sector_visible != self._sector_was_visible:
            self._sector_was_visible = self.view_data.sector_visible
            self._fit_content_if_enabled()

        visible_count = self._fastest_count()

        if visible_count != self._last_fastest_count:
            self._last_fastest_count = visible_count
            self._fit_content_if_enabled()

        # Repaint so quando algo visivel mudou: parado no pit/sem
        # variacao, o timer de 30 fps nao redesenha o painel inteiro.
        painted_state = (
            round(float(self.view_data.delta_s or 0.0), 3),
            round(float(alpha), 2),
            self.view_data.sector_visible,
            visible_count,
            (
                self._fastest_data[0].driver_name,
                self._fastest_data[0].vehicle_class,
                round(self._fastest_data[0].lap_time_s, 3),
            )
            if self._fastest_data
            else None,
            self.view_data.flag_state,
            self.view_data.session_name,
            self.isVisible(),
        )
        if painted_state != self._last_painted_state:
            self._last_painted_state = painted_state
            self.update()

    def _fastest_is_visible(self) -> bool:
        return (
            bool(self._fastest_data)
            and self.view_data.fastest_alpha
            > 0.001
        )

    def _fastest_count(self) -> int:
        return len(self._fastest_data) if self._fastest_is_visible() else 0

    def _fit_content_if_enabled(self) -> None:
        if (
            self._fitting_content
            or not config_bool(self.config.get("auto_fit_content", True), True)
        ):
            return

        if self.width() <= 0:
            return

        preferred = (
            self.renderer.preferred_height(
                self.width(),
                self.config,
                self._fastest_count(),
                self.view_data.sector_visible,
            )
        )
        preferred = max(
            self.minimumHeight(),
            preferred,
        )

        if abs(
            self.height() - preferred
        ) <= 2:
            return

        self._fitting_content = True
        self.resize(
            self.width(),
            preferred,
        )
        self._fitting_content = False

    def _draw_resize_handle(
        self,
        painter: QPainter,
    ) -> None:
        rect = self._resize_handle_rect()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(
            Qt.GlobalColor.white
        )
        painter.drawRect(rect)

    def _resize_handle_rect(
        self,
    ) -> QRectF:
        size = max(
            18,
            int(
                min(
                    self.width(),
                    self.height(),
                )
                * 0.045
            ),
        )

        return QRectF(
            self.width() - size - 3,
            self.height() - size - 3,
            size,
            size,
        )

    def _is_resize_zone(self, position) -> bool:
        """Área maior que o desenho para facilitar pegar a borda do Delta."""
        edge = max(28.0, min(self.width(), self.height()) * 0.10)
        return (
            position.x() >= self.width() - edge
            or position.y() >= self.height() - edge
        )

    def _emit_normalized_geometry(
        self,
    ) -> None:
        screen = self.screen()

        if screen is None:
            return

        rect = screen.geometry()

        self.geometry_changed.emit(
            self.widget_id,
            (
                self.x()
                - rect.left()
            )
            / rect.width(),
            (
                self.y()
                - rect.top()
            )
            / rect.height(),
            self.width()
            / rect.width(),
            self.height()
            / rect.height(),
        )

    def _track_limit_data(
        self,
        session: Any,
        player_driver: Any = None,
    ) -> tuple[float, float]:
        """
        Lê somente pontos/limite de pista, usando a mesma prioridade do STR.

        A quantidade ou o tipo de punição esportiva nunca é usado como
        substituto dos pontos de limite de pista.
        """
        current = self._read_number(
            player_driver,
            "track_limits_points",
        )
        if current is None:
            steps = self._read_number(
                player_driver,
                "track_limits_steps",
            )
            steps_per_point = self._read_number(
                session,
                "track_limits_steps_per_point",
            )
            if (
                steps is not None
                and steps_per_point is not None
                and steps_per_point > 0
            ):
                current = steps / steps_per_point

        if current is None:
            current = self._read_number(
                session,
                "track_limits_current",
            )

        limit = self._read_number(
            session,
            "track_limits_limit",
        )
        if limit is None or limit <= 0:
            steps_per_penalty = self._read_number(
                session,
                "track_limits_steps_per_penalty",
            )
            steps_per_point = self._read_number(
                session,
                "track_limits_steps_per_point",
            )
            if (
                steps_per_penalty is not None
                and steps_per_penalty > 0
                and steps_per_point is not None
                and steps_per_point > 0
            ):
                limit = steps_per_penalty / steps_per_point

        return (
            max(0.0, current or 0.0),
            max(0.0, limit or 0.0),
        )

    @staticmethod
    def _read_number(
        source: Any,
        name: str,
    ) -> float | None:
        if source is None:
            return None

        try:
            value = getattr(source, name)
        except AttributeError:
            return None

        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _player_penalties(
        session: Any,
    ) -> int:
        for row in (
            getattr(
                session,
                "drivers",
                [],
            )
            or []
        ):
            if bool(
                getattr(
                    row,
                    "is_player",
                    False,
                )
            ):
                return int(
                    getattr(
                        row,
                        "penalties",
                        0,
                    )
                    or 0
                )

        return 0

    @staticmethod
    def _format_duration(
        seconds: float,
    ) -> str:
        if seconds <= 0:
            return "--:--:--"

        total = int(seconds)
        hours, remainder = divmod(
            total,
            3600,
        )
        minutes, secs = divmod(
            remainder,
            60,
        )

        return (
            f"{hours:02d}:"
            f"{minutes:02d}:"
            f"{secs:02d}"
        )

    @staticmethod
    def _session_name(
        code: int,
    ) -> str:
        names = {
            0: "Test Day",
            1: "Practice",
            2: "Practice",
            3: "Practice",
            4: "Practice",
            5: "Qualifying",
            6: "Qualifying",
            7: "Qualifying",
            8: "Qualifying",
            9: "Warmup",
            10: "Race",
            11: "Race",
            12: "Race",
            13: "Race",
        }

        return names.get(
            code,
            "--",
        )

    def _session_flag_state(self, session: Any) -> str:
        """Bandeira ativa para a cor do bloco de sessao do cabecalho.

        Mesma identificacao do Flags (amarela pela regra central do
        standings/janela dela, azul so pelo sinal oficial do jogo
        para ela). So calcula quando o bloco de sessao esta visivel
        e e o destaque: widget sem cabecalho nao gasta processo.
        """
        elements = self.config.get("elements", {})
        if not (
            delta_element_enabled(elements, "header")
            and delta_element_enabled(elements, "session_type")
            and str(
                self.config.get("header_highlight_item", "session_type")
                or "session_type"
            ) == "session_type"
        ):
            return "green"
        snapshot = self._flags_logic.update(session)
        return session_flag_state(
            bool(snapshot.yellow.active),
            bool(snapshot.blue.active),
        )

    @staticmethod
    def _track_state(
        session: Any,
    ) -> str:
        raining = float(
            getattr(
                session,
                "raining",
                0.0,
            )
            or 0.0
        )
        wetness = float(
            getattr(
                session,
                "avg_path_wetness",
                0.0,
            )
            or 0.0
        )
        grip = int(
            getattr(
                session,
                "track_grip_level",
                0,
            )
            or 0
        )

        # O estado da pista deve seguir a quantidade de agua acumulada
        # na trajetoria informada pelo LMU, e nao apenas a intensidade
        # instantanea da chuva.
        if wetness >= 0.28:
            return "Wet"

        if wetness >= 0.02 or raining > 0.05:
            return "Damp"

        labels = {
            0: "Green",
            1: "Low Grip",
            2: "Medium Grip",
            3: "High Grip",
            4: "Saturated",
        }

        return labels.get(
            grip,
            "Dry",
        )
