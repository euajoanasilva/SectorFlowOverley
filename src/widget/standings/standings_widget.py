# SectorFlow is an open-source overlay application for racing simulation.
# Copyright (C) 2022-2026 SectorFlow developers
# Based on the user-provided Standings Hybrid reference.
#
# This file is part of SectorFlow.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.


from __future__ import annotations

import copy
import math
import re
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QLineF, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QMouseEvent, QPaintEvent, QPainter, QPainterPath, QPen, QResizeEvent, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

from .standings_assets import (
    BadgeImageStore,
    BrandLogoStore,
    CountryFlagStore,
    badge_color,
    badge_text,
    brand_short,
    flag_emoji,
    publish_driver_country,
)
from .delta_history_store import DeltaHistoryStore
from .lmu_online_client import LMUOnlineIdentityClient
from .standings_layout import (
    COLUMN_LEGEND_LABELS,
    allocate_column_widths,
    badge_column_enabled,
    category_info_right,
    column_alignment,
    header_layout,
    header_measure_model,
    legend_column_keys,
    column_specs as _layout_column_specs,
    minimum_panel_width as _layout_minimum_panel_width,
    preferred_panel_width as _layout_preferred_panel_width,
    proportional_widths,
    resize_scale as _layout_resize_scale,
)
from .standings_logic import StandingsLogic, canonical_class, format_driver_name
from .position_animation import (
    MAX_BLEND,
    PositionChangeTracker,
    blend_hex,
)
from .standings_models import (
    CategoryBlock,
    DriverMetadata,
    StandingRow,
    StandingsView,
    best_cell_color,
    normalize_identity,
)
from .standings_online import LocalStandingsEnrichment
from src.widget.base.config_defaults import (
    config_bool,
    standings_default,
)
from src.widget.base.text_fit import measure_text_width
from src.widget.base.style import (
    BADGE_RADIUS,
    SPACING_SM,
    apply_tabular_numbers,
    category_cell_fill_bounds,
    category_cell_needs_shadow,
    category_cell_text_color,
    contrast_ratio,
    draw_class_stripe,
    draw_panel,
    resolve_tokens,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class StandingsWidget(QWidget):
    geometry_changed = Signal(str, float, float, float, float)
    selected = Signal(str)
    DESIGN_WIDTH = 1500.0
    DESIGN_HEIGHT = 820.0
    PLAYER_ROW_UNHIGHLIGHTED_COLUMNS = frozenset(
        {"position", "brand", "number", "delta"}
    )
    FINISH_FLAG_IN_STATUS_COLUMN = True
    BORROW_INACTIVE_PIT_FOR_DRIVER = True
    BRAND_CELL_BLACK_BACKGROUND = True
    BRAND_LOGO_FILL_WIDTH = True
    # Standings: legenda na mesma linha da categoria, de BEST em
    # diante. Relative nao tem linha de categoria e mantem a legenda
    # avulsa acima das linhas.
    LEGEND_IN_CATEGORY_HEADER = True

    BASE_COLUMNS = (
        ("position", 46.0),
        ("change", 60.0),
        ("flag", 62.5),
        ("badge", 60.0),
        # Mesmo padrão do editor (180px): com 105 aqui, abrir o editor
        # e tocar no controle fazia a largura saltar da base para o
        # valor exibido, e o nome nascia truncado sem largura manual.
        ("driver", 180.0),
        ("pit", 90.0),
        ("brand", 72.0),
        ("number", 58.0),
        ("laps", 70.0),
        ("best", 140.0),
        ("last", 140.0),
        ("interval", 100.0),
        ("delta", 90.0),
        ("gap", 100.0),
        ("tyre", 76.0),
        ("energy", 105.0),
        ("damage", 80.0),
        ("track_limits", 88.0),
        ("penalty", 90.0),
    )
    # Nome e imagens podem ceder espaco. As demais colunas carregam dados
    # numericos e conservam a largura medida para a fonte uniforme da linha.
    FLEXIBLE_COLUMNS = {"driver", "flag", "tyre", "badge", "brand", "pit"}
    FLEXIBLE_MIN_WIDTHS = {
        "driver": 72.0,
        "flag": 24.0,
        "tyre": 24.0,
        "badge": 24.0,
        "brand": 24.0,
        "pit": 48.0,
    }

    def __init__(
        self,
        widget_id: str,
        config: dict[str, Any],
        parent: QWidget | None = None,
        *,
        shared_enrichment: LocalStandingsEnrichment | None = None,
        shared_online_client: LMUOnlineIdentityClient | None = None,
    ) -> None:
        super().__init__(parent)
        self.widget_id = widget_id
        self.config = config
        self._tokens = resolve_tokens(config)
        delta_history_store = None
        if widget_id == "standings":
            configured_history_path = config.get("_delta_history_path")
            delta_history_store = DeltaHistoryStore(
                configured_history_path or None,
                debounce_s=float(config.get("_delta_history_debounce_s", 0.5)),
            )
        self.logic = StandingsLogic(
            config,
            delta_history_store=delta_history_store,
        )
        self._owns_enrichment = shared_enrichment is None
        self._owns_online_client = shared_online_client is None
        self.enrichment = shared_enrichment or LocalStandingsEnrichment(PROJECT_ROOT, config)
        self.online_client = shared_online_client or LMUOnlineIdentityClient(PROJECT_ROOT, config)
        self.logos = BrandLogoStore(PROJECT_ROOT, config)
        self.badge_images = BadgeImageStore(PROJECT_ROOT, config)
        self.flags = CountryFlagStore(PROJECT_ROOT, config, self)
        self._finish_flag_loaded = False
        self._finish_flag_source: QPixmap | None = None
        self._finish_flag_pixmaps: dict[tuple[int, int], QPixmap] = {}
        self._static_icon_pixmaps: dict[tuple[str, int, int], QPixmap] = {}
        self.view = StandingsView()
        self.session: Any | None = None
        # Animação de troca de posição no bloco da posição (pura/testada
        # em position_animation.py; aqui só observa e desenha).
        self._position_animation = PositionChangeTracker()
        self.edit_mode = False
        self._column_content_scale = 1.0
        self._layout_width_scale = 1.0
        self._drawing_driver_row = False
        self.preview_mode = False
        self._last_build = 0.0
        self._last_categories: list[CategoryBlock] = []
        self._last_categories_at = 0.0
        self._header_value_cache: dict[str, tuple[str, float]] = {}
        # Cache de layout por quadro (view+config): pintar 40 linhas nao
        # recalcula specs/colunas por linha. A referencia a view impede
        # reuso de id; config nova muda a assinatura e invalida.
        self._layout_cache_view: Any = None
        self._layout_cache_key: Any = None
        self._layout_cache_specs: Any = None
        self._layout_cache_enabled: Any = None
        self._scale = 1.0
        self._dragging = False
        self._resizing = False
        self._drag_offset = QPoint()
        self._resize_origin = QPoint()
        self._resize_width = 0
        self._resize_height = 0
        self._fitting_height = False
        self._fitting_width = False
        self._fitted_column_keys: tuple[str, ...] | None = None
        # Fator do arraste de redimensionamento: 1.0 = painel na
        # largura de referência (soma das colunas na escala interna).
        # Arrastar multiplica fonte/linhas/colunas/ícones junto.
        self._resize_factor = 1.0
        self._drag_reference_width = 0.0
        self.setWindowTitle("Sector Flow Drive - Standings")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        # O limite antigo de 800x280 impedia o redimensionamento pelo puxador.
        # A altura agora acompanha automaticamente o conteudo desenhado.
        self.setMinimumSize(420, 60)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(120)
        self.apply_config()

    @property
    def _is_relative(self) -> bool:
        return self.widget_id == "relative" or config_bool(
            self.config.get("relative_mode", False)
        )

    def _default(self, key: str) -> Any:
        return standings_default(key, self._is_relative)

    def _value(self, key: str) -> Any:
        return self.config.get(key, self._default(key))

    def _bool(self, key: str, default: Any = None) -> bool:
        fallback = self._default(key) if default is None else default
        return config_bool(self.config.get(key, fallback), bool(fallback))

    def apply_config(self, *, fit_width: bool = True) -> None:
        # Tokens genéricos da base visual (moldura/destaque); as cores
        # semânticas continuam lidas direto de config["colors"].
        self._tokens = resolve_tokens(self.config)
        self._position_animation.duration_seconds = max(
            0.5,
            min(
                10.0,
                float(self._value("position_animation_seconds") or 3.0),
            ),
        )
        self.logic.update_config(self.config)
        # Fonte única: o pipeline compartilhado é alimentado pela
        # config do Standings. O Relative não sobrescreve o serviço
        # com a config dele (antes quem editava por último vencia).
        if self.widget_id == "standings" or (
            self._owns_enrichment and self._owns_online_client
        ):
            self.enrichment.update_config(self.config)
            self.online_client.update_config(self.config)
        self.logos.update_config(self.config)
        self.badge_images.update_config(self.config)
        self.flags.update_config(self.config)
        self.setWindowOpacity(max(0.10, min(1.0, float(self._value("opacity")))))
        self._update_scale()
        self._rebuild(force=True)
        if fit_width:
            self._fit_width_to_columns()

    def update_config(self, config: dict[str, Any]) -> None:
        # Troca de perfil/editor: a próxima leitura só semeia as
        # posições, sem animar trocas que aconteceram fora da tela.
        self._position_animation.reset()
        if "column_width_reference_total" not in config:
            config["column_width_reference_total"] = self.column_width_total()
        self.config = config
        # A largura do painel é a soma das colunas (manuais exatas +
        # automáticas medidas) vezes a escala efetiva, no Standings e
        # no Relative, preservando o fator do arraste. Antes o painel
        # tinha largura própria e a diferença era despejada na coluna
        # do nome: alterar a largura manual só mudava o espaço ao
        # redor do nome. Ajustar o painel a cada config faz o editor
        # gravar X e a célula ser desenhada com X*escala_efetiva.
        self.apply_config(fit_width=True)

    @classmethod
    def configured_flexible_width_delta(
        cls,
        previous: dict[str, Any],
        current: dict[str, Any],
    ) -> float:
        """Soma a alteração configurada nas colunas que aceitam largura manual."""
        defaults = dict(cls.BASE_COLUMNS)
        previous_widths = previous.get("column_widths", {}) or {}
        current_widths = current.get("column_widths", {}) or {}
        delta = 0.0
        for key in cls.FLEXIBLE_COLUMNS:
            default = float(defaults.get(key, 24.0))
            try:
                old_width = float(previous_widths.get(key, default))
            except (TypeError, ValueError):
                old_width = default
            try:
                new_width = float(current_widths.get(key, default))
            except (TypeError, ValueError):
                new_width = default
            delta += new_width - old_width
        return delta

    def apply_normalized_geometry(self, screen_geometry) -> None:
        position = self.config.get("position", {})
        size = self.config.get("size", {})
        external_scale = max(0.35, float(self.config.get("scale", 1.0)))
        self._update_scale()
        # A fração de largura salva é o tamanho que a usuária deixou
        # ao arrastar: ela vira fator de escala sobre a referência
        # (soma das colunas na escala interna), e o conteúdo inteiro
        # — fonte, linhas, colunas manuais/automáticas, ícones —
        # escala na proporção para preencher esse tamanho, em
        # qualquer resolução. Sem fração salva, fator 1 (referência).
        reference = self._reference_panel_width()
        saved_width = (
            screen_geometry.width()
            * float(size.get("width", 0.0) or 0.0)
            * external_scale
        )
        if saved_width > 0.0:
            self._set_resize_factor_for_width(
                min(saved_width, screen_geometry.width()), reference
            )
        width = self._preferred_panel_width()
        width = min(width, max(1, screen_geometry.width()))
        _internal, minimum_scale, _maximum = self._scale_bounds()
        self.setMinimumWidth(
            min(
                self._minimum_panel_width(minimum_scale),
                max(1, screen_geometry.width()),
            )
        )
        self._fitted_column_keys = self._visible_column_keys()
        height = max(self.minimumHeight(), int(screen_geometry.height() * float(size.get("height", self._default("size")["height"])) * external_scale))
        x = int(screen_geometry.left() + screen_geometry.width() * float(position.get("x", self._default("position")["x"])))
        x = max(
            screen_geometry.left(),
            min(x, screen_geometry.right() - width + 1),
        )
        y = int(screen_geometry.top() + screen_geometry.height() * float(position.get("y", self._default("position")["y"])))
        height = min(height, max(1, screen_geometry.height()))
        y = max(
            screen_geometry.top(),
            min(y, screen_geometry.bottom() - height + 1),
        )
        self.resize(width, height)
        self.move(x, y)
        self._update_scale()

    def column_width_total(self) -> float:
        configured = self.config.get("column_widths", {})
        enabled = self._enabled_columns()
        total = 0.0
        for key, default_width in self.BASE_COLUMNS:
            if not enabled.get(key, True):
                continue
            total += self._effective_column_width(
                key,
                float(configured.get(key, default_width)),
            )
        return max(1.0, total)

    def _effective_column_width(self, key: str, configured_width: float) -> float:
        width = max(24.0, float(configured_width))
        if key in {"driver", "flag", "tyre", "badge", "brand", "pit"}:
            return width

        samples: dict[str, tuple[str, float]] = {
            "position": ("99", .76),
            "change": ("99 ▲", .62),
            "number": ("999", .68),
            "laps": ("999", .70),
            "pit": ("Pit 999s", .54),
            "best": ("9:59.999", .68),
            "last": ("9:59.999", .56),
            # INT e DELTA usam sinal e uma casa decimal. +99.9 representa
            # tres algarismos; valores reais maiores ampliam a coluna abaixo.
            "interval": ("+99.9", .68),
            "delta": ("+99.9", .68),
            "gap": ("+999.999", .68),
            "energy": ("~100.0 L", .68),
            "damage": ("100%", .68),
            "track_limits": ("99x/99x", .58),
            "penalty": ("+999", .62),
        }
        sample = samples.get(key)
        if sample is None:
            return width
        text, multiplier = sample
        live_samples: list[str] = []
        for category in self.view.categories:
            for row in category.rows:
                if key == "number":
                    live_samples.append(str(row.car_number or "--"))
                elif key == "best":
                    live_samples.append(format_lap(row.best_lap_s))
                elif key == "last":
                    live_samples.append(format_lap(row.last_lap_s))
                elif key == "interval":
                    live_samples.append(str(row.interval_text or "--"))
                elif key == "delta":
                    live_samples.append(str(row.rolling_delta_text or "--"))
                elif key == "gap":
                    live_samples.append(str(row.gap_text or "--"))
                elif key == "position":
                    live_samples.append(str(row.class_position or 0))
                elif key == "change":
                    live_samples.append(f"{abs(int(row.position_change or 0))} ▲")
                elif key == "laps":
                    live_samples.append(f"{int(row.display_lap or 0):02d}")
                elif key == "pit":
                    live_samples.append(
                        row.pit_status_label
                        if row.pit_status_label in {"GAR", "DNF"}
                        else f"{float(row.pit_time_s or 0.0):.0f} s"
                    )
                elif key == "track_limits":
                    live_samples.append(str(row.track_limits_text or "--"))
                elif key == "penalty":
                    live_samples.append(str(row.penalty_text or ""))
                elif key == "energy":
                    if row.fuel_liters is not None:
                        prefix = "~" if row.fuel_is_estimated else ""
                        live_samples.append(
                            f"{prefix}{max(0.0, float(row.fuel_liters)):.1f} L"
                        )
                    elif row.energy_percent is not None:
                        live_samples.append(f"{float(row.energy_percent):.1f}%")
                elif key == "damage" and row.damage_percent is not None:
                    live_samples.append(f"{float(row.damage_percent):.0f}%")
        # As linhas dos pilotos usam fonte uniforme. A largura automatica
        # precisa medir o texto com esse tamanho integral, sem os antigos
        # multiplicadores individuais de cada coluna.
        multiplier = 1.0
        row_height = max(14.0, float(self._value("row_height")))
        row_scale = max(.70, min(1.55, (row_height / 54.0) ** .5))
        pixel_size = min(
            float(self._value("font_size")) * multiplier * row_scale,
            row_height * .68,
        )
        font = QFont(str(self._value("font_name")))
        font.setBold(True)
        font.setPixelSize(max(3, round(pixel_size)))
        metrics = QFontMetrics(font)
        measured = max(
            [metrics.horizontalAdvance(text)]
            + [metrics.horizontalAdvance(value) for value in live_samples]
        )
        padding = max(6.0, pixel_size * .55)
        if key == "number":
            # Separa visualmente carros de três dígitos da coluna de voltas,
            # sem transformar a coluna em uma largura fixa.
            padding += max(6.0, pixel_size * .30)
        # Para colunas textuais, o conteúdo é a fonte da geometria.
        return max(24.0, float(measured) + padding)

    def update_from_session(self, session: Any) -> None:
        self.preview_mode = False
        self.session = session
        self.enrichment.use_live_mode()
        self.online_client.trigger_refresh(session)
        self._rebuild()

    def observe_session_lifecycle(self, session: Any) -> None:
        self.logic.observe_session_lifecycle(session)

    def set_preview_data(self, session: Any, metadata: list[DriverMetadata]) -> None:
        self.preview_mode = True
        self.session = session
        self.enrichment.set_test_metadata(metadata)
        self._rebuild(force=True)

    def set_edit_mode(self, enabled: bool) -> None:
        self.edit_mode = bool(enabled)
        self.setCursor(Qt.CursorShape.SizeAllCursor if self.edit_mode else Qt.CursorShape.ArrowCursor)
        self.show()
        self.update()

    def reset_session_state(self) -> None:
        self.session = None
        self._position_animation.reset()
        self.logic.reset()
        if self._owns_online_client:
            self.online_client.reset()
        self.view = StandingsView()
        self._last_categories = []
        self._last_categories_at = 0.0
        self._header_value_cache.clear()
        self.update()

    def closeEvent(self, event) -> None:
        self.timer.stop()
        self.logic.close()
        if self._owns_enrichment:
            self.enrichment.stop()
        self.flags.stop()
        event.accept()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_scale()
        self._fit_height_to_content()
        self.update()

    def _tick(self) -> None:
        self._rebuild()
        # Durante a animação de posição, repinta entre reconstruções
        # para a transição ser suave; fora dela, volta ao ritmo normal
        # para não competir com o jogo pela CPU.
        animating = self._position_animation.any_active(time.monotonic())
        interval = 40 if animating else 120
        if self.timer.interval() != interval:
            self.timer.setInterval(interval)
        if animating:
            self.update()

    def _rebuild(self, force: bool = False) -> None:
        now = time.monotonic()
        interval = max(0.05, float(self.config.get("render_interval_seconds", 0.20)))
        driver_count = len(getattr(self.session, "drivers", []) or [])
        interval = self._adaptive_render_interval(interval, driver_count)
        if not force and now - self._last_build < interval:
            return
        self._last_build = now
        drivers = list(getattr(self.session, "drivers", []) or [])
        driver_names = [
            str(getattr(driver, "driver_name", "") or "")
            for driver in drivers
        ]
        vehicle_names = [
            str(getattr(driver, "vehicle_name", "") or "")
            for driver in drivers
        ]
        metadata, source, _ = self.enrichment.snapshot(driver_names)
        snapshot = self.online_client.snapshot()
        metadata = self._merge_online_metadata(drivers, metadata)
        view = self.logic.build(
            self.session,
            metadata,
            source,
            self.enrichment.vehicle_catalog(vehicle_names),
        )
        hold_seconds = max(
            0.0,
            float(self.config.get("standings_data_hold_seconds", 2.0)),
        )
        if view.categories:
            self._last_categories = copy.deepcopy(view.categories)
            self._last_categories_at = now
            self._observe_position_animation(view, now)
        elif (
            self._last_categories
            and now - self._last_categories_at <= hold_seconds
        ):
            # O LMU pode publicar um quadro vazio entre duas atualizacoes ou
            # durante a troca de estado da sessao. Manter somente por um curto
            # periodo evita o piscar/recolhimento sem exibir dados antigos por
            # tempo indefinido.
            view.categories = copy.deepcopy(self._last_categories)
        self.view = view
        split_allowed = self.online_client.split_allowed_for_session(
            self.session,
            snapshot.session_online,
        )
        self.view.split_label = (
            snapshot.split_label
            or str(getattr(self.session, "split_label", "") or "")
        ) if split_allowed else ""
        if (
            split_allowed
            and self.session is not None
            and snapshot.split_label
        ):
            # Compartilha a descoberta online com Delta e demais overlays
            # que recebem o mesmo quadro de sessao.
            setattr(self.session, "split_label", snapshot.split_label)
        self._update_scale()
        # Colunas que dependem da sessão (INT/DELTA só em corrida)
        # entram/saem sem passar pelo editor: reajustar o painel à
        # nova soma, senão a coluna nova rouba largura do nome e a
        # largura manual deixa de ser a desenhada.
        if (
            self._fitted_column_keys is not None
            and self._visible_column_keys() != self._fitted_column_keys
        ):
            self._fit_width_to_columns()
        self._fit_height_to_content()
        self.update()

    @staticmethod
    def _position_identity(row: StandingRow) -> str:
        if int(row.slot_id or 0) > 0:
            return f"slot:{int(row.slot_id)}"
        return f"name:{normalize_identity(row.driver_name)}"

    def _observe_position_animation(
        self, view: StandingsView, now: float
    ) -> None:
        if self.preview_mode or not self._bool(
            "position_animation_enabled", True
        ):
            return
        session_number = getattr(self.session, "session", "")
        session_key = (
            f"{view.track_name}|{session_number}|{view.session_type}"
        )
        entries = [
            (
                self._position_identity(row),
                row.class_key or category.class_key,
                int(row.class_position or 0),
            )
            for category in view.categories
            for row in category.rows
        ]
        self._position_animation.observe(session_key, entries, now)

    @staticmethod
    def _adaptive_render_interval(base_interval: float, driver_count: int) -> float:
        """Mantém grids grandes legíveis sem reconstruções visuais excessivas."""
        interval = max(0.05, float(base_interval))
        # Em grids grandes, 4 ou 5 reconstruções completas por segundo não
        # melhoram a leitura do STR/Relative e competem com o jogo pela CPU.
        if driver_count > 50:
            return max(interval, 0.30)
        if driver_count > 30:
            return max(interval, 0.25)
        return interval

    def _merge_online_metadata(
        self,
        drivers: list[Any],
        metadata: dict[str, DriverMetadata],
    ) -> dict[str, DriverMetadata]:
        for driver in drivers:
            name = str(getattr(driver, "driver_name", "") or "").strip()
            if not name:
                continue
            identity = self.online_client.lookup(
                name,
                steam_id=str(getattr(driver, "steam_id", "") or ""),
            )
            if identity is None:
                continue
            key = normalize_identity(name)
            current = metadata.get(key, DriverMetadata(driver_name=name))
            current.driver_name = name
            current.username = identity.username or current.username
            current.steam_id = identity.steam_id or current.steam_id
            current.team_name = identity.team_name or current.team_name
            current.car_number = identity.car_number or current.car_number
            nationality = str(identity.nationality or "").strip()
            if nationality:
                current.nationality = nationality
                if len(nationality) in (2, 3):
                    current.country_code = nationality.upper()
            current.badge = identity.badge or current.badge
            current.source = identity.source or current.source
            metadata[key] = current
        for current in metadata.values():
            publish_driver_country(
                current.driver_name,
                current.nationality,
                current.country_code,
            )
        return metadata

    def _scale_bounds(self) -> tuple[float, float, float]:
        internal = max(0.40, float(self._value("internal_scale")))
        minimum = max(0.20, float(self.config.get("responsive_min_scale", 0.22)))
        maximum = max(minimum, float(self.config.get("responsive_max_scale", 2.25)))
        return internal, minimum, maximum

    def _update_scale(self) -> None:
        internal, minimum, maximum = self._scale_bounds()
        # Escala efetiva = escala interna do editor vezes o fator do
        # arraste. Tudo que desenha (fonte, altura das linhas,
        # cabeçalhos, colunas, ícones/badges) multiplica por _scale,
        # então redimensionar o widget escala o conteúdo junto, na
        # proporção, em vez de só redistribuir espaço entre colunas.
        self._scale = max(
            minimum, min(maximum, internal * self._resize_factor)
        )

    def _set_resize_factor_for_width(
        self, target_width: float, reference_width: float
    ) -> None:
        internal, minimum, maximum = self._scale_bounds()
        self._resize_factor, self._scale = _layout_resize_scale(
            target_width,
            reference_width,
            internal_scale=internal,
            minimum_scale=minimum,
            maximum_scale=maximum,
        )

    def _row_height(self) -> float:
        """Altura uniforme da linha (Standings e Relative)."""
        return max(14.0, float(self._value("row_height")) * self._scale)

    def _desired_content_height(self) -> int:
        margin = max(
            2.0,
            float(self._value("panel_margin")) * self._scale,
        )
        height = 2.0 * margin + 2.0
        if self._header_items():
            height += self._global_header_height()
            height += max(2.0, 4.0 * self._scale)
        if not self.view.categories:
            return max(self.minimumHeight(), round(max(100.0, height)))
        if self._bool("show_column_legend") and not self.LEGEND_IN_CATEGORY_HEADER:
            height += self._legend_height()
        category_height = self._category_header_height()
        row_height = max(
            14.0,
            float(self._value("row_height")) * self._scale,
        )
        for category in self.view.categories:
            height += category_height + len(category.rows) * row_height
            height += max(2.0, 7.0 * self._scale)
        return max(self.minimumHeight(), round(height))

    def _fit_height_to_content(self) -> None:
        if self._fitting_height or not self._bool("auto_fit_height"):
            return
        desired = self._desired_content_height()
        # Teto: altura automatica nunca passa da area util da tela
        # (muitas categorias/linhas empurravam o painel para fora).
        screen = self.screen()
        if screen is not None:
            available = screen.availableGeometry()
            room = available.bottom() - self.y() + 1
            desired = max(
                self.minimumHeight(),
                min(desired, available.height(), max(1, room)),
            )
        if abs(self.height() - desired) <= 1:
            return
        self._fitting_height = True
        try:
            self.resize(self.width(), desired)
        finally:
            self._fitting_height = False

    def _fit_width_to_columns(self) -> None:
        """Painel com a largura exata da soma das colunas visíveis.

        Manuais entram com o valor do editor vezes a escala efetiva
        (interna vezes fator de arraste) e as automáticas com a
        largura medida do texto/altura da linha, como promete o
        editor. O mínimo do arraste é o conteúdo na menor escala
        responsiva: encolher o painel escala o conteúdo para baixo
        em vez de travar na largura atual; abaixo disso o nome
        trunca antes dos números, sem cortar dados.
        """
        if self._fitting_width:
            return
        desired = self._preferred_panel_width()
        _internal, minimum_scale, _maximum = self._scale_bounds()
        minimum = self._minimum_panel_width(minimum_scale)
        screen = self.screen()
        available_rect = None
        if screen is not None:
            available_rect = screen.availableGeometry()
            desired = min(desired, available_rect.width())
            minimum = min(minimum, available_rect.width())
        # Sem piso fixo: desligar colunas estreita o painel ate a
        # soma das restantes e ligar alarga de volta; piso de 320
        # segurava largura fantasma e o cabecalho nao acompanhava.
        desired = max(1, desired)
        self.setMinimumWidth(max(1, minimum))
        self._fitted_column_keys = self._visible_column_keys()
        if abs(self.width() - desired) <= 1:
            return
        self._fitting_width = True
        try:
            self.resize(desired, self.height())
            if available_rect is not None:
                # Alargar ao ligar coluna nao empurra para fora.
                x = max(
                    available_rect.left(),
                    min(self.x(),
                        available_rect.right() - desired + 1),
                )
                if x != self.x():
                    self.move(x, self.y())
        finally:
            self._fitting_width = False

    def _visible_column_keys(self) -> tuple[str, ...]:
        enabled = self._enabled_columns()
        detach = self._bool("detach_penalty_column")
        return tuple(
            key
            for key, _width in self.BASE_COLUMNS
            if enabled.get(key, True) and not (detach and key == "penalty")
        )

    @staticmethod
    def _format_rank_percent(value: float, signed: bool = False) -> str:
        """Format one-decimal rank percentages without padding whole numbers."""
        try:
            number = float(value)
        except (TypeError, ValueError):
            return "--"
        if not math.isfinite(number):
            return "--"
        formatted = f"{number:.1f}".rstrip("0").rstrip(".")
        if signed and number > 0.0:
            formatted = "+" + formatted
        return formatted + "%"

    def _header_items(self) -> list[tuple[str, float, str]]:
        if not self._bool("show_global_header"):
            self._header_value_cache.clear()
            return []
        definitions = (
            ("show_header_session_type", self.view.session_type, 0.085, ""),
            ("show_header_session_time", self.view.session_time, 0.155, "cronometro.png"),
            ("show_header_server_time", self.view.server_time, 0.155, "relogio.png"),
            ("show_header_local_time", self.view.local_time, 0.145, "relogio.png"),
            ("show_header_grip", self.view.grip_text, 0.145, "pista.png"),
            ("show_header_track_limits", self.view.track_limits_text, 0.20, "⚠"),
            ("show_header_split", self._split_text(), 0.13, ""),
        )
        now = time.monotonic()
        hold_seconds = max(
            0.0,
            float(self.config.get("standings_data_hold_seconds", 2.0)),
        )
        items: list[tuple[str, float, str]] = []
        for key, text, fraction, icon in definitions:
            if not self._bool(key, True):
                continue
            value = str(text).strip()
            placeholders = {
                "show_header_session_type": {"", "AGUARDANDO"},
                "show_header_session_time": {"", "--:--"},
                "show_header_server_time": {"", "--:--"},
                "show_header_local_time": {"", "--:--"},
                "show_header_grip": {"", "--"},
                "show_header_track_limits": {"", "-- / --"},
                "show_header_split": {""},
            }
            is_placeholder = value in placeholders.get(key, {""})
            if value and not is_placeholder:
                self._header_value_cache[key] = (value, now)
            elif is_placeholder:
                cached = self._header_value_cache.get(key)
                if cached is not None and now - cached[1] <= hold_seconds:
                    value = cached[0]
            # Split so existe quando a sessao realmente o fornece. Os demais
            # campos configurados conservam a celula e usam marcador neutro.
            if not value and key == "show_header_split":
                continue
            items.append((value or "--", fraction, icon))
        return items

    def _split_text(self) -> str:
        value = str(self.view.split_label or "").strip()
        if not value:
            return ""
        return (
            value
            if "split" in value.casefold() or value.casefold().startswith("s ")
            else f"SPLIT {value}"
        )

    @staticmethod
    def _color_with_opacity(value: str, opacity: float) -> QColor:
        color = QColor(value)
        try:
            factor = max(0.0, min(1.0, float(opacity)))
        except (TypeError, ValueError):
            factor = 1.0
        color.setAlphaF(color.alphaF() * factor)
        return color

    def _normal_row_surface_color(
        self, row: StandingRow, colors: dict[str, Any]
    ) -> QColor:
        if row.in_pits or row.in_garage:
            background = colors.get("pit_row_background", "#27211A")
        elif int(row.class_position or 0) % 2 == 0:
            background = colors.get("alternate_row_background", "#191F26")
        else:
            background = colors.get("row_background", "#12171D")
        return self._color_with_opacity(
            background,
            self._value("row_opacity"),
        )

    def _row_surface_color(self, row: StandingRow, colors: dict[str, Any]) -> QColor:
        if row.is_player:
            return self._color_with_opacity(
                colors.get("player_background", "#B51B69"),
                self._value("player_opacity"),
            )
        return self._normal_row_surface_color(row, colors)

    @classmethod
    def _highlight_player_cell(cls, column: str) -> bool:
        return column not in cls.PLAYER_ROW_UNHIGHLIGHTED_COLUMNS

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        colors = self.config.get("colors", {})
        outer = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        popup_reserve = self._penalty_popup_reserve()
        visual_outer = QRectF(outer)
        visual_outer.setRight(max(outer.left(), outer.right() - popup_reserve))
        background_enabled = self._bool("background_enabled")
        if background_enabled:
            # Moldura padrão da base: painel arredondado com borda do token.
            # O conteúdo é recortado no mesmo raio para as faixas quadradas
            # não vazarem pelos cantos; a coluna externa de avisos (popup)
            # fica fora do recorte arredondado.
            try:
                panel_opacity = float(self._value("panel_opacity"))
            except (TypeError, ValueError):
                panel_opacity = 0.25
            draw_panel(
                painter,
                visual_outer,
                self._tokens,
                fill=colors.get("background", self._tokens.background),
                opacity=panel_opacity,
                # Borda legível mesmo com fundo bem transparente, mas
                # opacidade zero continua significando fundo invisível.
                border_opacity=(
                    max(0.35, panel_opacity) if panel_opacity > 0 else 0.0
                ),
                scale=self._scale,
            )
            clip = QPainterPath()
            radius = min(
                self._tokens.border_radius * self._scale,
                visual_outer.width() / 2.0,
                visual_outer.height() / 2.0,
            )
            clip.addRoundedRect(visual_outer, radius, radius)
            if popup_reserve > 0:
                clip.addRect(
                    QRectF(
                        visual_outer.right(),
                        outer.top(),
                        popup_reserve + 2.0,
                        outer.height(),
                    )
                )
            painter.save()
            painter.setClipPath(clip)
        margin = max(2.0, float(self._value("panel_margin")) * self._scale)
        content = visual_outer.adjusted(margin, margin, -margin, -margin)
        y = content.top()
        if self._header_items():
            header_height = self._global_header_height()
            self._draw_global_header(painter, QRectF(content.left(), y, content.width(), header_height))
            y += header_height + max(2.0, 4.0 * self._scale)
        used = self._draw_categories(painter, QRectF(content.left(), y, content.width(), content.bottom() - y))
        if used <= 0 and not self.view.connected:
            painter.setFont(self._font(0.95, True))
            painter.setPen(QColor(colors.get("muted", "#A7AFBA")))
            painter.drawText(
                QRectF(content.left(), y, content.width(), content.bottom() - y),
                Qt.AlignmentFlag.AlignCenter,
                "AGUARDANDO O LMU\nSTANDINGS SEM SIMHUB",
            )
        if background_enabled:
            painter.restore()
        if self.edit_mode:
            painter.setPen(QPen(QColor(colors.get("edit_border", self._tokens.accent)), max(1.0, 2.0 * self._scale), Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            radius = min(
                self._tokens.border_radius * self._scale,
                visual_outer.width() / 2.0,
                visual_outer.height() / 2.0,
            )
            painter.drawRoundedRect(visual_outer, radius, radius)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colors.get("edit_border", self._tokens.accent)))
            handle = self._resize_handle_rect()
            painter.drawRoundedRect(handle, 3.0 * self._scale, 3.0 * self._scale)

    def _draw_global_header(self, painter: QPainter, rect: QRectF) -> None:
        colors = self.config.get("colors", {})
        # Fundo quase opaco: com a opacidade das linhas o texto do jogo
        # atras do overlay vazava pelo cabecalho e parecia texto
        # sobreposto ao Quali/relogios. Opacidade zero continua
        # significando fundo invisivel, como no painel.
        try:
            row_opacity = float(self._value("row_opacity"))
        except (TypeError, ValueError):
            row_opacity = 0.78
        header_opacity = max(0.92, row_opacity) if row_opacity > 0 else 0.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(
            self._color_with_opacity(
                colors.get("header_background", "#080B10"),
                header_opacity,
            )
        )
        painter.drawRect(rect)
        items = self._header_items()
        if not items:
            return
        # Medir cada item (texto + icone + respiro) na fonte
        # configurada e dividir a largura proporcionalmente a essa
        # necessidade. As fracoes fixas antigas quebravam o cabecalho
        # ao ativar/desativar alguma coisa: desligar colunas estreita
        # o painel e ativar um item do cabecalho reparte a mesma
        # largura entre mais celulas, mas a fonte nao acompanhava --
        # relogios e estado da pista viravam "11:..." e "...".
        # Agora, se a soma medida nao couber, fonte, icone e respiro
        # encolhem todos pelo mesmo fator e nada e cortado.
        self._column_content_scale = 1.0
        prepared: list[dict[str, Any]] = []
        for index, (text, _fraction, icon) in enumerate(items):
            cell_probe = QRectF(rect.left(), rect.top(), rect.width(), rect.height())
            font = self._section_font(
                "global_header_font_size",
                20.0,
                cell_probe,
                1.0 if index == 0 else 0.86,
            )
            font.setBold(True)
            icon_path = PROJECT_ROOT / "images" / "incos01" / icon
            has_icon = bool(icon and icon_path.is_file())
            label = text if has_icon else f"{icon}  {text}".strip()
            icon_size = (
                min(rect.height() * 0.70, 28.0 * self._scale)
                if has_icon
                else 0.0
            )
            padding = 8.0 * self._scale
            # Medir um modelo estavel (digitos viram 8, estados curtos
            # reservam o maior) para os blocos nao oscilarem quando o
            # relogio muda de digito ou a pista seca/molha.
            # Comprimento maximo do item (88:88:88, 88x/88x) e largura
            # com overhang do boundingRect: medir so o texto atual
            # cortava quando o relogio/limite crescia ou a fonte
            # escolhida vazava alem do avanco.
            measure_label = header_measure_model(label)
            need = (
                measure_text_width(font, measure_label)
                + padding
                + (icon_size + 4.0 * self._scale if has_icon else 0.0)
            )
            prepared.append(
                {
                    "label": label,
                    "font": font,
                    "icon_path": icon_path,
                    "has_icon": has_icon,
                    "icon_size": icon_size,
                    "need": max(1.0, need),
                }
            )
        widths, factor = header_layout(
            [item["need"] for item in prepared], rect.width()
        )
        x = rect.left()
        for index, (item, width) in enumerate(zip(prepared, widths)):
            if index == len(prepared) - 1:
                width = rect.right() - x
            cell = QRectF(x, rect.top(), max(1.0, width), rect.height())
            x += width
            font = QFont(item["font"])
            font.setPixelSize(max(3, round(font.pixelSize() * factor)))
            painter.setFont(font)
            painter.setPen(QColor(colors.get("text", "#FFFFFF")))
            label = item["label"]
            icon_size = item["icon_size"] * factor
            gap = 4.0 * self._scale * factor if item["has_icon"] else 0.0
            # Arredondamento do tamanho da fonte nao pode empurrar o
            # texto para fora da celula.
            available_text = max(
                1.0,
                cell.width()
                - (icon_size + gap if item["has_icon"] else 0.0)
                - 4.0 * self._scale * factor,
            )
            while (
                font.pixelSize() > 3
                and measure_text_width(font, label) > available_text
            ):
                font.setPixelSize(font.pixelSize() - 1)
            painter.setFont(font)
            text_width = measure_text_width(font, label)
            group_width = min(
                cell.width(),
                (icon_size + gap if item["has_icon"] else 0.0) + text_width,
            )
            group_left = cell.center().x() - group_width / 2.0
            target = QRectF(
                group_left + (icon_size + gap if item["has_icon"] else 0.0),
                cell.top(),
                max(1.0, group_width - (icon_size + gap if item["has_icon"] else 0.0)),
                cell.height(),
            )
            painter.save()
            painter.setClipRect(cell)
            if item["has_icon"] and icon_size >= 1.0:
                pixmap = self._static_icon_pixmap(
                    item["icon_path"],
                    max(1, int(icon_size)),
                    max(1, int(icon_size)),
                )
                if pixmap is not None:
                    painter.drawPixmap(
                        int(group_left),
                        int(cell.center().y() - pixmap.height() / 2),
                        pixmap,
                    )
            # Sem elisao: o fator ja garantiu que o texto cabe. O
            # recorte da celula e so a ultima garantia contra
            # sobreposicao em largura extrema.
            painter.drawText(
                target,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                label,
            )
            painter.restore()
            if index < len(prepared) - 1:
                painter.setPen(
                    QPen(
                        self._color_with_opacity(
                            colors.get("header_separator", "#2A3540"),
                            header_opacity,
                        ),
                        max(0.7, 1.0 * self._scale),
                    )
                )
                painter.drawLine(cell.topRight(), cell.bottomRight())
        self._column_content_scale = 1.0
        painter.setPen(QPen(QColor(colors.get("header_line", "#175C9C")), max(1.0, 2.0 * self._scale)))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())

    @staticmethod
    def _allocate_category_row_counts(
        categories: list[CategoryBlock],
        row_capacity: int,
    ) -> list[int]:
        """Distribui espaço por todas as categorias antes de repetir linhas."""
        counts = [0] * len(categories)
        remaining = max(0, int(row_capacity))

        # Reserva primeiro uma linha para o jogador, caso a classe dele
        # esteja no fim da lista, e depois uma linha para cada outra classe.
        player_indices = [
            index
            for index, category in enumerate(categories)
            if any(row.is_player for row in category.rows)
        ]
        allocation_order = player_indices + [
            index for index in range(len(categories))
            if index not in player_indices
        ]
        for index in allocation_order:
            if remaining <= 0:
                break
            if categories[index].rows:
                counts[index] = 1
                remaining -= 1

        # As linhas adicionais são distribuídas em rodadas, respeitando o
        # limite de cada categoria e mantendo todas representadas.
        while remaining > 0:
            changed = False
            for index in allocation_order:
                if remaining <= 0:
                    break
                category = categories[index]
                if counts[index] < len(category.rows):
                    counts[index] += 1
                    remaining -= 1
                    changed = True
            if not changed:
                break
        return counts

    def _draw_categories(self, painter: QPainter, rect: QRectF) -> float:
        categories = self.view.categories
        if not categories:
            return 0.0

        original_scale = self._scale
        show_legend = (
            self._bool("show_column_legend")
            and not self.LEGEND_IN_CATEGORY_HEADER
        )
        minimum_scale_factor = 0.12

        def dimensions(scale_factor: float) -> tuple[float, float, float, float]:
            self._scale = original_scale * scale_factor
            row_height = self._row_height()
            category_height = self._category_header_height()
            legend_height = self._legend_height() if show_legend else 0.0
            category_gap = max(2.0, 7.0 * self._scale)
            return row_height, category_height, legend_height, category_gap

        def required_height(scale_factor: float) -> float:
            row_height, category_height, legend_height, category_gap = dimensions(
                scale_factor
            )
            return legend_height + sum(
                category_height
                + len(category.rows) * row_height
                + category_gap
                for category in categories
            )

        scale_factor = 1.0
        visible_counts = [len(category.rows) for category in categories]
        if required_height(scale_factor) > rect.height():
            if required_height(minimum_scale_factor) <= rect.height():
                # Reduz os elementos de forma proporcional antes de omitir
                # qualquer piloto. A escala final é a maior que cabe.
                low = minimum_scale_factor
                high = 1.0
                for _ in range(24):
                    middle = (low + high) / 2.0
                    if required_height(middle) <= rect.height():
                        low = middle
                    else:
                        high = middle
                scale_factor = low
            else:
                # Se nem a escala compacta comportar todas as linhas,
                # garante cabeçalho e representação de cada categoria e
                # distribui as linhas restantes por rodadas.
                scale_factor = minimum_scale_factor

        row_height, category_height, legend_height, category_gap = dimensions(
            scale_factor
        )
        if len(visible_counts) and required_height(scale_factor) > rect.height():
            fixed_height = (
                legend_height
                + len(categories) * (category_height + category_gap)
            )
            row_capacity = max(
                0,
                int((rect.height() - fixed_height + 1.0) // row_height),
            )
            visible_counts = self._allocate_category_row_counts(
                categories,
                row_capacity,
            )

        y = rect.top()
        if show_legend:
            # A legenda fica antes dos blocos: não pode separar o cabeçalho
            # da primeira classe das suas linhas nem interromper as demais.
            if y + legend_height <= rect.bottom() + 1.0:
                self._draw_legend(
                    painter,
                    QRectF(rect.left(), y, rect.width(), legend_height),
                )
                y += legend_height

        for category, visible_count in zip(categories, visible_counts):
            if y + category_height > rect.bottom() + 1.0:
                break
            self._draw_category_header(
                painter,
                QRectF(rect.left(), y, rect.width(), category_height),
                category,
            )
            y += category_height

            for row in category.rows[:visible_count]:
                if y + row_height > rect.bottom() + 1.0:
                    break
                self._draw_row(
                    painter,
                    QRectF(rect.left(), y, rect.width(), row_height),
                    row,
                    category,
                )
                y += row_height
            y += category_gap

        self._scale = original_scale
        return y - rect.top()

    def _draw_category_header(self, painter: QPainter, rect: QRectF, category: CategoryBlock) -> None:
        previous_content_scale = self._column_content_scale
        self._column_content_scale = max(
            0.70,
            min(
                1.60,
                (float(self._value("category_header_height")) / 50.0)
                ** 0.5,
            ),
        )
        color = QColor(category.color)
        colors = self.config.get("colors", {})
        gap = max(3.0, 6.0 * self._scale)
        # Legenda na mesma linha da categoria: nome/contagem/voltas
        # ocupam a area antes de BEST e as legendas de BEST em diante
        # caem exatamente sobre as suas colunas, em toda categoria.
        legend_cells: list[tuple[str, QRectF]] = []
        info_width = rect.width()
        if self.LEGEND_IN_CATEGORY_HEADER and self._bool(
            "show_column_legend"
        ):
            cells = self._column_rects(rect)
            keys = legend_column_keys(
                [key for key, _cell in cells], self.BASE_COLUMNS
            )
            legend_cells = [
                (key, cell) for key, cell in cells if key in keys
            ]
            info_right = category_info_right(
                [(key, cell.left(), cell.width()) for key, cell in cells],
                keys,
                rect.left(),
                rect.right(),
            )
            info_width = max(1.0, info_right - rect.left())
        definitions: list[tuple[str, str]] = [("class", category.class_name)]
        if category.show_count:
            definitions.append(
                ("count", f"{category.started}/{category.total}")
            )
        lap_label = f"🏁  {category.current_lap}/{category.total_laps_text}"
        definitions.append(("lap", lap_label))
        base_category_font = self._section_font(
            "category_header_font_size", 18.0, rect
        )
        base_category_font.setBold(True)
        # Blocos proporcionais ao texto medido (antes eram tercos iguais:
        # "HYPERCAR" cortava em painel estreito enquanto a contagem
        # sobrava). A fonte e uniforme e encolhe ate todos caberem;
        # nenhum bloco sobrepoe o vizinho nem corta o nome da classe.
        padding = 16.0 * self._scale
        icon_extra = 0.0
        if category.show_count:
            icon_extra = min(rect.height() * 0.68, 28.0 * self._scale) + 3.0 * self._scale
        font = QFont(base_category_font)
        # Desligar colunas antes de BEST estreita a area da
        # categoria; ligar legendas tambem. Medir na fonte real
        # (com overhang) e encolher fonte/respiro/icone pelo mesmo
        # fator, sem piso de 7px que elidia HYPERCAR/contagem.
        while True:
            needs = [
                measure_text_width(font, text) + padding
                + (icon_extra if key == "count" else 0.0)
                for key, text in definitions
            ]
            widths = proportional_widths(needs, info_width, gap=gap)
            usable = max(1.0, info_width - gap * (len(needs) - 1))
            factor = min(1.0, usable / max(1.0, sum(needs)))
            fits = all(
                need * factor <= width + 1.0
                for need, width in zip(needs, widths)
            )
            if fits and factor >= 1.0:
                break
            if font.pixelSize() <= 3:
                break
            font.setPixelSize(max(
                3, int(font.pixelSize() * min(0.95, factor))))
            padding *= min(0.95, factor)
            icon_extra *= min(0.95, factor)
            gap = max(1.0, gap * min(0.95, factor))
        boxes: list[tuple[QRectF, str]] = []
        x = rect.left()
        for (key, text), width in zip(definitions, widths):
            box = QRectF(
                x,
                rect.top(),
                max(1.0, width),
                rect.height() - 3 * self._scale,
            )
            boxes.append((box, text))
            x += width + gap
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(
            self._color_with_opacity(
                colors.get("category_header_background", "#151C24"),
                self._value("row_opacity"),
            )
        )
        painter.drawRect(rect.adjusted(0.0, 0.0, 0.0, -3.0 * self._scale))
        for index, ((key, _label), (box, text)) in enumerate(
            zip(definitions, boxes)
        ):
            if key == "class":
                # Fundo da celula do nome da categoria na cor
                # padronizada da categoria (a mesma do mapa e da
                # celula de posicao; category.color ja vem de
                # canonical_class com a personalizacao da config).
                # So este fundo muda: contagem, voltas, separadores e
                # a linha inferior continuam como estavam. Relative
                # herda este desenho.
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(
                    self._color_with_opacity(
                        color.name(), self._value("row_opacity")
                    )
                )
                # Cor ocupando 100% do fundo da celula: altura total
                # do cabecalho e ate a celula seguinte, sem margem
                # nem faixa sem cor ao redor.
                painter.drawRect(
                    QRectF(
                        *category_cell_fill_bounds(
                            box.left(),
                            box.width(),
                            gap,
                            rect.top(),
                            rect.height(),
                        )
                    )
                )
            if index > 0:
                painter.setPen(
                    QPen(
                        self._color_with_opacity(
                            colors.get("header_separator", "#2A3540"),
                            self._value("row_opacity"),
                        ),
                        max(0.7, 1.0 * self._scale),
                    )
                )
                painter.drawLine(box.topLeft(), box.bottomLeft())
            if key == "class":
                # Letras sempre brancas sobre a cor da categoria
                # (pedido da Joana; LMGT3 nao cai mais para preto).
                painter.setPen(
                    QColor(
                        category_cell_text_color(
                            color.name(),
                            colors.get("text", "#F4F6F8"),
                        )
                    )
                )
            else:
                painter.setPen(QColor(colors.get("text", "#F4F6F8")))
            inset = min(8 * self._scale, max(0.0, box.width() * 0.08))
            target = box.adjusted(inset, 0, -inset, 0)
            if key == "count":
                size = min(target.height() * .68, target.width() * .26)
                pixmap = self._static_icon_pixmap(
                    PROJECT_ROOT / "images" / "incos01" / "piloto.png",
                    max(1, int(size)),
                    max(1, int(size)),
                )
                if pixmap is not None:
                    painter.drawPixmap(int(target.left()), int(target.center().y() - pixmap.height() / 2), pixmap)
                    target.setLeft(target.left() + size + 3 * self._scale)
            painter.setFont(font)
            label = painter.fontMetrics().elidedText(
                text,
                Qt.TextElideMode.ElideRight,
                max(1, int(target.width())),
            )
            painter.save()
            painter.setClipRect(box)
            if key == "class" and category_cell_needs_shadow(
                color.name()
            ):
                # Cor clara demais para branco puro: sombra discreta
                # atras das letras brancas, sem trocar para preto.
                shadow_pen = painter.pen()
                painter.setPen(QColor(0, 0, 0, 140))
                offset = max(0.7, 1.0 * self._scale)
                painter.drawText(
                    target.translated(offset, offset),
                    Qt.AlignmentFlag.AlignCenter,
                    label,
                )
                painter.setPen(shadow_pen)
            painter.drawText(target, Qt.AlignmentFlag.AlignCenter, label)
            painter.restore()
        if legend_cells:
            self._draw_legend_labels(
                painter,
                rect,
                [
                    (
                        key,
                        QRectF(
                            cell.left(),
                            rect.top(),
                            cell.width(),
                            rect.height() - 3 * self._scale,
                        ),
                    )
                    for key, cell in legend_cells
                ],
                separator_before_first=True,
            )
        painter.setPen(QPen(color, max(1.5, 2.0 * self._scale)))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        self._column_content_scale = previous_content_scale

    def _humanize_total_calc(self, calc: str) -> str:
        if not calc:
            return ""
        c = str(calc)
        # formatos esperados:
        # - fixo=NN
        # - bad_fixed:NN
        # - lap_time_too_small:XXs
        # - ref=player/leader lap=XX.Xs rem=600s est=18.3
        # - ref=class_avg lap=XX.Xs rem=600s est=18.3
        try:
            if c.startswith("fixo="):
                return f"fixo {c.split('=',1)[1]}"
            if c.startswith("bad_fixed:"):
                return "fixo inválido"
            if c.startswith("lap_time_too_small"):
                return "volta inválida"
            if c in ("no_ref", "no_time"):
                return "—"
            if c in ("bad_estimate", "large_ratio"):
                return "estimativa inválida"
            # tenta extrair est (est=18.3)
            m = re.search(r"est=([0-9]+\.?[0-9]*)", c)
            if m:
                return f"est. {float(m.group(1)):.1f}"
            # fallback: limpar texto técnico e mostrar curto
            return re.sub(r"\s+", " ", c)
        except Exception:
            return str(calc)

    def _draw_legend(self, painter: QPainter, rect: QRectF) -> None:
        """Legenda avulsa (Relative, sem linha de categoria)."""
        colors = self.config.get("colors", {})
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(
            self._color_with_opacity(
                colors.get("legend_background", "#0E1319"),
                self._value("row_opacity"),
            )
        )
        painter.drawRect(rect)
        cells = self._column_rects(rect)
        keys = legend_column_keys(
            [key for key, _cell in cells],
            self.BASE_COLUMNS,
            category_line=False,
        )
        self._draw_legend_labels(
            painter, rect, [(key, cell) for key, cell in cells if key in keys]
        )

    def _draw_legend_labels(
        self,
        painter: QPainter,
        rect: QRectF,
        legend_cells: list[tuple[str, QRectF]],
        *,
        separator_before_first: bool = False,
    ) -> None:
        colors = self.config.get("colors", {})
        first_column_key = legend_cells[0][0] if legend_cells else ""
        for key, cell in legend_cells:
            base_width = dict(self.BASE_COLUMNS).get(key, cell.width())
            configured_width = float(self.config.get("column_widths", {}).get(key, base_width))
            effective_width = self._effective_column_width(key, configured_width)
            target_width = max(1.0, effective_width * self._scale)
            configured_scale = (
                configured_width / max(1.0, base_width)
                if key in {"driver", "flag", "tyre", "badge", "brand"}
                else 1.0
            )
            self._column_content_scale = max(
                0.20,
                min(3.0, configured_scale * cell.width() / target_width),
            )
            painter.save()
            painter.setClipRect(cell)
            legend_font = self._section_font("column_legend_font_size", 12.0, rect, letter_spacing=1.0)
            label = COLUMN_LEGEND_LABELS.get(key, key.upper())
            while (
                legend_font.pixelSize() > 3
                and measure_text_width(legend_font, label)
                > max(1.0, cell.width() - 2)
            ):
                legend_font.setPixelSize(legend_font.pixelSize() - 1)
            painter.setFont(legend_font)
            painter.setPen(QColor(colors.get("muted", "#A7AFBA")))
            label = painter.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, max(1, int(cell.width()-2)))
            if column_alignment(key) == "left":
                # Cabecalho do piloto acompanha o nome: esquerda, mesmo recuo.
                painter.drawText(
                    cell.adjusted(8 * self._scale, 0, -6 * self._scale, 0),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    label,
                )
            else:
                painter.drawText(cell, Qt.AlignmentFlag.AlignCenter, label)
            painter.restore()
            if key != first_column_key or separator_before_first:
                painter.setPen(
                    QPen(
                        self._color_with_opacity(
                            colors.get("header_separator", "#2A3540"),
                            self._value("row_opacity"),
                        ),
                        max(0.7, 1.0 * self._scale),
                    )
                )
                painter.drawLine(cell.topLeft(), cell.bottomLeft())
        self._column_content_scale = 1.0

    def _draw_row(self, painter: QPainter, rect: QRectF, row: StandingRow, category: CategoryBlock) -> None:
        colors = self.config.get("colors", {})
        cells = self._column_rects(rect)
        draw_cells = type(self)._row_cells_with_pit_borrow(cells, row)
        penalty_cell = next((cell for key, cell in cells if key == "penalty"), None)
        detached_penalty = self._bool("detach_penalty_column")
        penalty_gap = max(
            0.0,
            float(self.config.get("penalty_column_gap", 0.0)) * self._scale,
        ) if detached_penalty else 0.0
        main_right = (
            max(rect.left(), penalty_cell.left() - penalty_gap)
            if penalty_cell is not None and detached_penalty
            else rect.right()
        )
        main_rect = QRectF(
            rect.left(), rect.top(), main_right - rect.left(), rect.height()
        )
        if penalty_cell is not None and detached_penalty:
            # A coluna STS/de avisos fica fora do corpo da classificacao.
            # Limpa tambem o vao de separacao, inclusive sobre o fundo geral.
            painter.save()
            painter.setCompositionMode(
                QPainter.CompositionMode.CompositionMode_Clear
            )
            painter.fillRect(
                QRectF(
                    main_right,
                    rect.top(),
                    rect.right() - main_right,
                    rect.height(),
                ),
                Qt.GlobalColor.transparent,
            )
            painter.restore()
        painter.setPen(Qt.PenStyle.NoPen)
        base_color = (
            self._normal_row_surface_color(row, colors)
            if row.is_player
            else self._row_surface_color(row, colors)
        )
        painter.setBrush(base_color)
        painter.drawRect(main_rect)
        for cell_index, (key, cell) in enumerate(draw_cells):
            painter.save()
            painter.setClipRect(cell)
            if row.is_player and self._highlight_player_cell(key):
                painter.fillRect(cell, self._row_surface_color(row, colors))
            self._drawing_driver_row = True
            try:
                self._draw_cell(painter, key, cell, row, category)
            finally:
                self._drawing_driver_row = False
                painter.restore()
            if cell_index > 0:
                painter.setPen(
                    QPen(
                        self._color_with_opacity(
                            colors.get("column_separator", "#26303A"),
                            float(self._value("row_opacity")) * 0.55,
                        ),
                        max(0.5, 0.7 * self._scale),
                    )
                )
                painter.drawLine(cell.topLeft(), cell.bottomLeft())
        if (
            detached_penalty
            and self._bool("show_penalty_column", True)
        ):
            popup_gap = max(
                0.0,
                float(self.config.get("penalty_column_gap", 0.0)) * self._scale,
            )
            popup_width = max(
                18.0,
                self._effective_column_width(
                    "penalty",
                    float(
                        self.config.get("column_widths", {}).get(
                            "penalty", dict(self.BASE_COLUMNS).get("penalty", 90.0)
                        )
                    ),
                ) * self._scale,
            )
            popup = QRectF(
                rect.right() + popup_gap,
                rect.top(),
                popup_width,
                rect.height(),
            )
            painter.save()
            painter.setClipRect(popup)
            if row.is_player and self._highlight_player_cell("penalty"):
                painter.fillRect(popup, self._row_surface_color(row, colors))
            self._draw_cell(painter, "penalty", popup, row, category)
            painter.restore()
        self._column_content_scale = 1.0
        row_color = self._row_class_color(row, category)
        draw_class_stripe(painter, main_rect, row_color.name(), scale=self._scale)
        if row.is_player:
            # Destaque do piloto na cor de destaque já configurada.
            draw_class_stripe(
                painter,
                main_rect,
                colors.get("player_accent", self._tokens.accent),
                side="right",
                scale=self._scale,
            )
        painter.setPen(
            QPen(
                self._color_with_opacity(
                    colors.get("row_separator", "#35404A"),
                    self._value("row_opacity"),
                ),
                max(0.7, 1.0 * self._scale),
            )
        )
        if penalty_cell is None or not detached_penalty:
            painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        else:
            painter.drawLine(rect.bottomLeft(), QPointF(main_right, rect.bottom()))

    @classmethod
    def _row_cells_with_pit_borrow(
        cls,
        cells: list[tuple[str, QRectF]],
        row: StandingRow,
    ) -> list[tuple[str, QRectF]]:
        """Empresta ao nome o espaço do PIT nas linhas sem indicador ativo."""
        if not cls.BORROW_INACTIVE_PIT_FOR_DRIVER or bool(
            getattr(row, "pit_status_visible", False)
        ):
            return cells

        driver_index = next(
            (index for index, (key, _cell) in enumerate(cells) if key == "driver"),
            -1,
        )
        pit_index = next(
            (index for index, (key, _cell) in enumerate(cells) if key == "pit"),
            -1,
        )
        # O empréstimo só é seguro quando as duas células são vizinhas. Assim
        # nenhuma coluna intermediária pode ser coberta pelo nome.
        if driver_index < 0 or pit_index != driver_index + 1:
            return cells

        driver_rect = QRectF(cells[driver_index][1])
        driver_rect.setRight(cells[pit_index][1].right())
        return [
            (key, driver_rect if index == driver_index else cell)
            for index, (key, cell) in enumerate(cells)
            if index != pit_index
        ]

    def _row_class_color(self, row: StandingRow, category: CategoryBlock) -> QColor:
        """Return the car's own class color, including in the mixed-class Relative."""
        if row.class_key:
            _, _, color = canonical_class(row.class_key, self.config)
            return QColor(color)
        return QColor(category.color)

    def _driver_name_color(self, row: StandingRow, colors: dict[str, Any]) -> QColor:
        """Cor padrão do nome; widgets especializados podem sobrescrever."""
        return QColor(colors.get("text", "#FFFFFF"))

    def _draw_cell(self, painter: QPainter, key: str, rect: QRectF, row: StandingRow, category: CategoryBlock) -> None:
        colors = self.config.get("colors", {})
        row_color = self._row_class_color(row, category)
        if key == "position":
            fill = row_color
            text_color = QColor(colors.get("text", "#FFFFFF"))
            tracker = getattr(self, "_position_animation", None)
            if tracker is not None and config_bool(
                self.config.get("position_animation_enabled", True), True
            ):
                direction, intensity = tracker.highlight(
                    self._position_identity(row),
                    time.monotonic(),
                )
                if direction != 0 and intensity > 0.0:
                    target = colors.get(
                        "position_gain" if direction > 0 else "position_loss",
                        "#00FF88" if direction > 0 else "#FF3B45",
                    )
                    fill = QColor(
                        blend_hex(
                            row_color.name(),
                            str(target),
                            intensity * MAX_BLEND,
                        )
                    )
                    # Número sempre legível sobre a cor animada (o verde
                    # de ganho pede texto escuro; o vermelho, claro).
                    text_color = QColor(
                        max(
                            (
                                str(colors.get("text", "#FFFFFF")),
                                "#FFFFFF",
                                "#10151D",
                            ),
                            key=lambda candidate: contrast_ratio(
                                candidate, fill.name()
                            ),
                        )
                    )
            painter.fillRect(rect, fill)
            self._text(
                painter,
                rect,
                f"{row.class_position}",
                0.76,
                True,
                text_color,
            )
        elif key == "change":
            value = row.position_change
            if value > 0:
                text, color = f"{value} ▲", colors.get("position_gain", "#00A020")
            elif value < 0:
                text, color = f"{abs(value)} ▼", colors.get("position_loss", "#E52B35")
            else:
                text, color = "0  -", colors.get("muted", "#A7AFBA")
            self._text(painter, rect, text, 0.62, True, QColor(color))
        elif key == "flag":
            target = rect.adjusted(1, 1, -1, -1)
            max_width = max(1, int(target.width()))
            max_height = max(1, int(target.height()))
            pixmap = self.flags.pixmap(
                row.nationality,
                row.country_code,
                max_width,
                max_height,
                # Globinho na cor das letras do widget (tema/fonte).
                text_color=colors.get("text", "#FFFFFF"),
            )
            if pixmap is not None:
                fitted = QRectF(
                    target.center().x() - pixmap.width() / 2.0,
                    target.center().y() - pixmap.height() / 2.0,
                    pixmap.width(),
                    pixmap.height(),
                )
                painter.drawPixmap(fitted, pixmap, QRectF(pixmap.rect()))
            else:
                painter.setFont(self._font(0.70, False, emoji=True))
                painter.setPen(QColor(colors.get("text", "#FFFFFF")))
                painter.drawText(
                    rect,
                    Qt.AlignmentFlag.AlignCenter,
                    flag_emoji(row.nationality, row.country_code),
                )
        elif key == "badge":
            pixmap = self.badge_images.pixmap(
                row.badge,
                max(1, int(rect.width() * 0.90)),
                max(1, int(rect.height() * 0.84)),
            )
            if pixmap is not None:
                target = QRectF(
                    rect.center().x() - pixmap.width() / 2.0,
                    rect.center().y() - pixmap.height() / 2.0,
                    pixmap.width(),
                    pixmap.height(),
                )
                painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
            else:
                label = badge_text(row.badge)
                if not label:
                    return
                target = rect.adjusted(5 * self._scale, 10 * self._scale, -5 * self._scale, -10 * self._scale)
                color = QColor(badge_color(row.badge, colors))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(color)
                painter.drawRoundedRect(
                    target, BADGE_RADIUS * self._scale, BADGE_RADIUS * self._scale
                )
                self._text(painter, target, label, 0.42, True)
        elif key == "driver":
            target = rect.adjusted(8 * self._scale, 0, -6 * self._scale, 0)
            painter.setFont(self._row_font(row.is_player))
            painter.setPen(self._driver_name_color(row, colors))
            display_name = format_driver_name(
                row.driver_name,
                str(self._value("driver_name_format")),
            )
            text = painter.fontMetrics().elidedText(display_name, Qt.TextElideMode.ElideRight, max(1, int(target.width())))
            painter.drawText(target, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
        elif key == "brand":
            if self.BRAND_CELL_BLACK_BACKGROUND:
                painter.fillRect(rect, QColor("#000000"))
            pixmap = None
            # No STR a marca permanece visível mesmo depois da chegada;
            # Relative mantém a bandeira de chegada nesta célula.
            if self._is_finished(row) and not self.FINISH_FLAG_IN_STATUS_COLUMN:
                pixmap = self._finish_flag_pixmap(
                    max(1, int(rect.width() - 2)),
                    max(1, int(rect.height() - 2)),
                )
            if pixmap is None:
                logo_margin = 0 if self.BRAND_LOGO_FILL_WIDTH else 2
                pixmap = self.logos.pixmap(
                    row.manufacturer,
                    max(1, round(rect.width()) - logo_margin),
                    max(1, round(rect.height()) - logo_margin),
                )
            if pixmap is not None:
                if self.BRAND_LOGO_FILL_WIDTH:
                    target = self._brand_logo_target(
                        rect,
                        pixmap.width(),
                        pixmap.height(),
                    )
                    painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
                else:
                    x = rect.center().x() - pixmap.width() / 2
                    y = rect.center().y() - pixmap.height() / 2
                    painter.drawPixmap(int(x), int(y), pixmap)
            else:
                self._text(painter, rect, brand_short(row.manufacturer), 0.48, True, QColor(colors.get("brand_text", "#D8E1EA")))
        elif key == "number":
            horizontal_inset = max(
                0.75,
                3.0
                * self._scale
                * getattr(self, "_layout_width_scale", 1.0),
            )
            vertical_inset = max(
                0.5,
                2.0
                * self._scale
                * getattr(self, "_layout_width_scale", 1.0),
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(row_color)
            painter.drawRoundedRect(
                rect.adjusted(
                    horizontal_inset,
                    vertical_inset,
                    -horizontal_inset,
                    -vertical_inset,
                ),
                BADGE_RADIUS * self._scale,
                BADGE_RADIUS * self._scale,
            )
            self._row_text_fitted(
                painter,
                rect,
                row.car_number or "--",
                True,
                QColor(colors.get("text", "#FFFFFF")),
            )
        elif key == "laps":
            self._text(painter, rect, f"{row.display_lap:02d}", 0.70, True, alignment=Qt.AlignmentFlag.AlignCenter)
        elif key == "pit":
            if not row.pit_status_visible:
                return
            cell = rect.adjusted(
                3 * self._scale,
                5 * self._scale,
                -3 * self._scale,
                -5 * self._scale,
            )
            painter.setPen(Qt.PenStyle.NoPen)
            text = str(getattr(row, "pit_cell_text", "") or "")
            if not text:
                text = (
                    row.pit_status_label
                    if row.pit_status_label in {"GAR", "DNF"}
                    else f"{row.pit_time_s:.0f} s"
                )
            if row.pit_status_label == "GAR":
                background = QColor("#FF54B8")
            elif row.pit_status_label == "DNF":
                background = QColor(colors.get("invalid_lap", "#FF3B45"))
            else:
                background = QColor(
                    "#FF54B8" if row.is_class_fastest and row.in_pits else "#D95B00"
                )
            painter.setBrush(background)
            painter.drawRoundedRect(
                cell, BADGE_RADIUS * self._scale, BADGE_RADIUS * self._scale
            )
            # Fonte própria da célula de pit (editor), sem depender do
            # tamanho uniforme das linhas; encolhe só para não cortar.
            font = self._section_font("pit_font_size", 24.0, cell)
            while (
                font.pixelSize() > 6
                and QFontMetrics(font).horizontalAdvance(text)
                > max(1.0, cell.width())
            ):
                font.setPixelSize(font.pixelSize() - 1)
            painter.setFont(font)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(cell, Qt.AlignmentFlag.AlignCenter, text)
        elif key == "best":
            # Só as letras desta célula: azul para a volta mais rápida
            # da categoria; nenhuma outra célula/piloto é pintado.
            color = QColor(
                best_cell_color(row, colors, relative=self._is_relative)
            )
            self._row_text_fitted(
                painter, rect, format_lap(row.best_lap_s), True, color, alignment=Qt.AlignmentFlag.AlignCenter
            )
        elif key == "last":
            if (
                row.last_lap_invalidated
                and self._bool("show_invalid_lap_status", True)
            ):
                color = QColor(
                    colors.get("invalid_lap", "#FF3B45")
                )
                text = format_lap(row.last_lap_s)
                self._row_text_fitted(painter, rect, text, True, color, alignment=Qt.AlignmentFlag.AlignCenter)
                return
            if row.last_lap_s <= 0:
                color = QColor(colors.get("muted", "#A7AFBA"))
            elif (
                row.personal_best_highlight
                and row.best_lap_s > 0
                and row.last_lap_s <= row.best_lap_s + 0.001
            ):
                color = QColor(colors.get("personal_best", "#008E16"))
            else:
                color = QColor(colors.get("last_lap", "#FFFFFF"))
            self._row_text_fitted(
                painter, rect, format_lap(row.last_lap_s), True, color, alignment=Qt.AlignmentFlag.AlignCenter
            )
        elif key == "interval":
            self._text(painter, rect, row.interval_text, 0.68, True, alignment=Qt.AlignmentFlag.AlignCenter)
        elif key == "delta":
            value = row.rolling_delta_s
            if value is None:
                self._text(
                    painter,
                    rect,
                    "--",
                    0.68,
                    True,
                    QColor(colors.get("muted", "#A7AFBA")),
                )
                return
            if value != 0.0:
                background = QColor(
                    colors.get(
                        "delta_gain" if value > 0.0 else "delta_loss",
                        "#008E16" if value > 0.0 else "#E52B35",
                    )
                )
                background.setAlphaF(
                    max(0.0, min(1.0, float(self._value("delta_background_opacity"))))
                )
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(background)
                painter.drawRoundedRect(
                    rect.adjusted(
                        3 * self._scale,
                        3 * self._scale,
                        -3 * self._scale,
                        -3 * self._scale,
                    ),
                    BADGE_RADIUS * self._scale,
                    BADGE_RADIUS * self._scale,
                )
            self._text(painter, rect, row.rolling_delta_text, 0.68, True)
        elif key == "gap":
            self._text(painter, rect, row.gap_text, 0.68, True, alignment=Qt.AlignmentFlag.AlignCenter)
        elif key == "penalty":
            # Esta coluna nao herda o fundo da linha: quando nao ha aviso ela
            # fica realmente transparente, inclusive nas linhas vizinhas.
            painter.save()
            painter.setCompositionMode(
                QPainter.CompositionMode.CompositionMode_Clear
            )
            painter.fillRect(rect, Qt.GlobalColor.transparent)
            painter.restore()
            status = type(self)._automatic_status_kind(
                row,
                self._bool("show_invalid_lap_status", True)
                and not self._bool("detach_penalty_column"),
            )
            cell = rect.adjusted(
                3 * self._scale,
                5 * self._scale,
                -3 * self._scale,
                -5 * self._scale,
            )

            if status == "finish":
                pixmap = self._finish_flag_pixmap(
                    max(1, int(cell.width())),
                    max(1, int(cell.height())),
                )
                if pixmap is not None:
                    x = cell.center().x() - pixmap.width() / 2
                    y = cell.center().y() - pixmap.height() / 2
                    painter.drawPixmap(int(x), int(y), pixmap)
                    return
                # O texto mantém o estado legível se o recurso visual estiver
                # ausente em uma instalação incompleta.
                text, background, foreground = "FIN", QColor("#F4F4F4"), QColor("#101010")
            elif status == "garage":
                text, background, foreground = "GAR", QColor("#666666"), QColor("#FFFFFF")
            elif status == "pit":
                text = "PIT"
                background = QColor(
                    "#FF54B8"
                    if row.is_class_fastest and row.in_pits
                    else colors.get("pit", "#F97316")
                )
                foreground = QColor("#FFFFFF")
            elif status == "fastest":
                background = QColor("#FF54B8")
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(background)
                painter.drawRoundedRect(
                    cell, BADGE_RADIUS * self._scale, BADGE_RADIUS * self._scale
                )
                clock_path = PROJECT_ROOT / "images" / "incos01" / "relogio.png"
                clock = self._static_icon_pixmap(
                    clock_path,
                    max(1, int(cell.width() * 0.72)),
                    max(1, int(cell.height() * 0.82)),
                )
                if clock is not None:
                    target = QRectF(
                        cell.center().x() - clock.width() / 2.0,
                        cell.center().y() - clock.height() / 2.0,
                        clock.width(),
                        clock.height(),
                    )
                    painter.drawPixmap(target, clock, QRectF(clock.rect()))
                    return
                text, foreground = "BEST", QColor("#FFFFFF")
            elif status == "dnf":
                text, background, foreground = "DNF", QColor(colors.get("invalid_lap", "#FF3B45")), QColor("#FFFFFF")
            elif status == "dq":
                text, background, foreground = "DQ", QColor(colors.get("invalid_lap", "#FF3B45")), QColor("#FFFFFF")
            elif status == "invalid":
                text, background, foreground = "INV", QColor(colors.get("invalid_lap", "#FF3B45")), QColor("#FFFFFF")
            elif status == "yellow":
                text, background, foreground = "YEL", QColor("#FFD83D"), QColor("#101010")
            elif status == "penalty":
                text = row.penalty_text
                background = QColor(colors.get("invalid_lap", "#FF3B45"))
                foreground = QColor("#FFFFFF")
            else:
                return
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(background)
            painter.drawRoundedRect(
                cell, BADGE_RADIUS * self._scale, BADGE_RADIUS * self._scale
            )
            self._text(
                painter,
                cell,
                text,
                0.62,
                True,
                foreground,
            )
        elif key == "track_limits":
            self._text(
                painter,
                rect,
                row.track_limits_text or "--",
                0.58,
                True,
                QColor(colors.get("muted", "#A7AFBA")),
                alignment=Qt.AlignmentFlag.AlignCenter,
            )
        elif key == "tyre":
            compounds = row.tyre_compounds or (
                (row.tyre_compound,) * 4 if row.tyre_compound else ()
            )
            self._draw_tyre(painter, rect, compounds)
        elif key == "energy":
            if row.fuel_liters is not None:
                prefix = "~" if row.fuel_is_estimated else ""
                value = max(0.0, float(row.fuel_liters))
                color_value = row.fuel_percent
                colors = self.config.get("colors", {})
                if color_value is not None and color_value < 15.0:
                    color = QColor(colors.get("energy_low", "#E5222B"))
                elif color_value is not None and color_value < 35.0:
                    color = QColor(colors.get("energy_mid", "#E49127"))
                else:
                    color = QColor(colors.get("energy_high", "#FFFFFF"))
                self._text(painter, rect, f"{prefix}{value:.1f} L", 0.62, True, color, alignment=Qt.AlignmentFlag.AlignCenter)
            else:
                self._draw_percent(painter, rect, row.energy_percent, "energy")
        elif key == "damage":
            self._draw_percent(painter, rect, row.damage_percent, "damage")

    @staticmethod
    def _is_finished(row: StandingRow) -> bool:
        try:
            return int(getattr(row, "finish_status", 0) or 0) == 1
        except (TypeError, ValueError):
            return False

    @staticmethod
    def _brand_logo_target(
        rect: QRectF,
        source_width: int,
        source_height: int,
    ) -> QRectF:
        """Ocupa toda a largura da célula sem deformar o logo.

        Logos altos demais para a célula encolhem proporcionalmente em
        vez de serem cortados nas bordas.
        """
        width = max(1.0, rect.width())
        height = width * max(1, source_height) / max(1, source_width)
        if height > rect.height() and height > 0:
            width *= rect.height() / height
            height = rect.height()
        return QRectF(
            rect.center().x() - width / 2.0,
            rect.center().y() - height / 2.0,
            width,
            height,
        )

    @classmethod
    def _automatic_status_kind(
        cls,
        row: StandingRow,
        show_invalid_lap_status: bool = True,
    ) -> str:
        """Retorna o aviso vencedor conforme a prioridade da coluna STS."""
        if cls.FINISH_FLAG_IN_STATUS_COLUMN and cls._is_finished(row):
            return "finish"

        finish = str(getattr(row, "finish_state", "") or "").casefold()
        try:
            finish_status = int(getattr(row, "finish_status", 0) or 0)
        except (TypeError, ValueError):
            finish_status = 0
        if bool(getattr(row, "in_garage", False)):
            return "garage"
        if bool(getattr(row, "in_pits", False)):
            return "pit"
        if finish_status == 2 or finish in {"dnf", "didnotfinish", "2"}:
            return "dnf"
        if finish_status == 3 or finish in {"dq", "disqualified", "3"}:
            return "dq"
        if (
            bool(getattr(row, "current_lap_invalidated", False))
            and show_invalid_lap_status
        ):
            return "invalid"
        if bool(getattr(row, "under_yellow", False)) or int(
            getattr(row, "flag", 0) or 0
        ) in {1, 2}:
            return "yellow"
        if str(getattr(row, "penalty_text", "") or "") not in {"", "--"}:
            return "penalty"
        # O tempo residual de PIT fica em outra coluna; nao deve esconder
        # o relogio depois que o carro ja saiu dos boxes.
        # Enquanto estiver efetivamente no pit, o ramo "pit" acima tem prioridade.
        # Relogio e o ultimo estado: nunca substitui chegada, GAR/PIT, DNF/DQ,
        # volta invalidada, bandeira amarela ou penalidade.
        if bool(getattr(row, "is_class_fastest", False)):
            return "fastest"
        return ""

    def _finish_flag_pixmap(self, width: int, height: int) -> QPixmap | None:
        """Carrega a bandeira uma vez e reutiliza as versões redimensionadas."""
        width = max(1, int(width))
        height = max(1, int(height))
        if not self._finish_flag_loaded:
            self._finish_flag_loaded = True
            candidate = PROJECT_ROOT / "images" / "Flags" / "bandeira_chegada.png"
            if candidate.is_file():
                source = QPixmap(str(candidate))
                if not source.isNull():
                    self._finish_flag_source = source
        if self._finish_flag_source is None:
            return None

        key = (width, height)
        cached = self._finish_flag_pixmaps.get(key)
        if cached is not None:
            return cached
        pixmap = self._finish_flag_source.scaled(
            width,
            height,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        if len(self._finish_flag_pixmaps) >= 32:
            self._finish_flag_pixmaps.clear()
        self._finish_flag_pixmaps[key] = pixmap
        return pixmap

    def _static_icon_pixmap(
        self,
        path: Path,
        width: int,
        height: int,
    ) -> QPixmap | None:
        """Carrega e redimensiona ícones fixos uma única vez por tamanho."""
        width = max(1, int(width))
        height = max(1, int(height))
        key = (str(path), width, height)
        cached = self._static_icon_pixmaps.get(key)
        if cached is not None:
            return cached
        source = QPixmap(str(path))
        if source.isNull():
            return None
        pixmap = source.scaled(
            width,
            height,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        if len(self._static_icon_pixmaps) >= 64:
            self._static_icon_pixmaps.clear()
        self._static_icon_pixmaps[key] = pixmap
        return pixmap

    def _draw_driver_status(self, painter: QPainter, rect: QRectF, row: StandingRow) -> None:
        status = ""
        color = ""
        if row.finish_state.casefold() in {"dnf", "didnotfinish", "2"}:
            status, color = "DNF", "#E5222B"
        elif row.finish_state.casefold() in {"dq", "disqualified", "3"}:
            status, color = "DQ", "#E5222B"
        elif (
            row.current_lap_invalidated
            and self._bool("show_invalid_lap_status", True)
        ):
            status = "INV"
            color = str(
                self.config.get("colors", {}).get(
                    "invalid_lap",
                    "#FF3B45",
                )
            )
        elif row.in_garage:
            status, color = "GAR", "#666666"
        if not status:
            return
        painter.setFont(self._font(0.48, True))
        width = painter.fontMetrics().horizontalAdvance(status) + 14 * self._scale
        box = QRectF(rect.right() - width, rect.top() + 7 * self._scale, width, rect.height() - 14 * self._scale)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawRect(box)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, status)

    def _draw_percent(self, painter: QPainter, rect: QRectF, value: float | None, kind: str) -> None:
        colors = self.config.get("colors", {})
        if value is None:
            self._text(painter, rect, "--", 0.66, True, QColor(colors.get("muted", "#A7AFBA")))
            return
        value = max(0.0, min(100.0, float(value)))
        if kind == "energy":
            if value < 15.0:
                color = colors.get("energy_low", "#E5222B")
            elif value < 25.0:
                color = colors.get("energy_mid", "#E49127")
            else:
                color = colors.get("energy_high", "#FFFFFF")
        else:
            if value >= 40.0:
                color = colors.get("damage_high", "#E5222B")
            elif value >= 15.0:
                color = colors.get("damage_mid", "#E87531")
            else:
                color = colors.get("damage_low", "#FFFFFF")
        self._text(painter, rect, f"{value:.1f}%" if kind == "energy" else f"{value:.0f}%", 0.68, True, QColor(color), alignment=Qt.AlignmentFlag.AlignCenter)

    def _draw_tyre(
        self, painter: QPainter, rect: QRectF, compounds: tuple[str, ...]
    ) -> None:
        compound_colors = {
            "S": "#F2F2F2",
            "M": "#FFD32A",
            "H": "#E53935",
            "W": "#2196F3",
            "I": "#43A047",
        }
        tokens = list(tyre_position_tokens(compounds))
        available = [token for token in tokens if token]
        if not available:
            return

        fallback_color = self.config.get("colors", {}).get("tyre", "#C7B87A")
        icon_fill = tyre_icon_fill(self._value("tyre_icon_scale"))

        def draw_wheel(wheel_rect: QRectF, token: str) -> None:
            size = min(wheel_rect.width(), wheel_rect.height())
            tyre = QRectF(
                wheel_rect.center().x() - size / 2,
                wheel_rect.center().y() - size / 2,
                size,
                size,
            )
            color = QColor(compound_colors.get(token, fallback_color))
            if not token:
                color = QColor("#59616B")

            painter.setPen(QPen(QColor("#111317"), max(0.8, size * 0.14)))
            painter.setBrush(QColor("#25282D"))
            painter.drawEllipse(
                tyre.adjusted(size * .08, size * .08, -size * .08, -size * .08)
            )

            ring = tyre.adjusted(
                size * .10,
                size * .10,
                -size * .10,
                -size * .10,
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(
                QPen(
                    color,
                    max(1.0, size * .14),
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            painter.drawArc(ring, 0, 360 * 16)

            hub = tyre.adjusted(
                size * .33,
                size * .33,
                -size * .33,
                -size * .33,
            )
            painter.setPen(QPen(QColor("#8A9098"), max(0.7, size * .07)))
            painter.setBrush(QColor("#15171A"))
            painter.drawEllipse(hub)

        # Um composto nas quatro posições: uma roda grande. Com mais de um
        # composto: FL/FR na linha superior e RL/RR na inferior.
        if len(set(available)) == 1:
            maximum = min(rect.width(), rect.height()) * .92
            size = max(7.0, maximum * icon_fill)
            draw_wheel(
                QRectF(
                    rect.center().x() - size / 2,
                    rect.center().y() - size / 2,
                    size,
                    size,
                ),
                available[0],
            )
            return

        gap = max(1.0, 1.5 * self._scale)
        maximum = min((rect.width() - gap) / 2, (rect.height() - gap) / 2)
        size = max(4.0, maximum * icon_fill)
        group_width = size * 2 + gap
        group_height = size * 2 + gap
        left = rect.center().x() - group_width / 2
        top = rect.center().y() - group_height / 2
        for index, token in enumerate(tokens):
            column = index % 2
            row = index // 2
            draw_wheel(
                QRectF(
                    left + column * (size + gap),
                    top + row * (size + gap),
                    size,
                    size,
                ),
                token,
            )

    def _draw_clipped_notice(self, painter: QPainter, rect: QRectF) -> None:
        if not self.edit_mode:
            return
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 190))
        painter.drawRect(rect)
        self._text(painter, rect, "AUMENTE A ALTURA PARA MOSTRAR AS OUTRAS LINHAS", 0.48, True, QColor("#FFC42E"))

    def _column_rects(self, rect: QRectF) -> list[tuple[str, QRectF]]:
        columns = self._column_width_specs()
        penalty_gap = (
            max(0.0, float(self.config.get("penalty_column_gap", 0.0)))
            * self._scale
            if (
                self._bool("detach_penalty_column")
                and any(key == "penalty" for key, _w, _m, _f in columns)
            )
            else 0.0
        )
        usable_width = max(1.0, rect.width() - penalty_gap)
        # Largura manual é a largura real da célula vezes a escala;
        # automáticas acompanham o texto medido. Só com painel mais
        # estreito que a soma (tela/arraste) entra a prioridade de
        # encolhimento: nome trunca com reticências antes de qualquer
        # número ceder; imagens cedem depois; abaixo dos mínimos tudo
        # (fonte incluída) encolhe pelo mesmo fator.
        scaled_specs = [
            (key, width * self._scale, minimum * self._scale, manual)
            for key, width, minimum, manual in columns
        ]
        actual_widths, factor = allocate_column_widths(
            scaled_specs, usable_width
        )
        self._layout_width_scale = max(
            0.20, min(3.0, self._scale * factor)
        )

        x = rect.left()
        result: list[tuple[str, QRectF]] = []
        for index, ((key, _preferred, _minimum, _manual), actual) in enumerate(
            zip(columns, actual_widths)
        ):
            if key == "penalty":
                x += penalty_gap
            if index == len(columns) - 1:
                actual = rect.right() - x
            result.append((key, QRectF(x, rect.top(), actual, rect.height())))
            x += actual
        return result

    def _column_width_specs(self) -> list[tuple[str, float, float, bool]]:
        """(coluna, largura preferida, mínima, manual) na escala 1.0.

        Manual = valor gravado pelo editor em ``column_widths`` para
        coluna flexível (bandeira/badge/nome/marca/pneus): vale como
        px da célula na escala do widget, inclusive valores já salvos
        em configs antigas. Automáticas medem o texto/altura da linha.
        """
        cache_key = self._layout_cache_signature()
        if (
            self._layout_cache_view is self.view
            and self._layout_cache_key == cache_key
            and self._layout_cache_specs is not None
        ):
            return self._layout_cache_specs
        configured_widths = self.config.get("column_widths", {}) or {}
        measured = {
            key: self._effective_column_width(
                key, float(configured_widths.get(key, default_width))
            )
            for key, default_width in self.BASE_COLUMNS
            if key not in self.FLEXIBLE_COLUMNS
        }
        exclude = (
            ("penalty",)
            if self._bool("detach_penalty_column")
            else ()
        )
        specs = _layout_column_specs(
            self.BASE_COLUMNS,
            configured_widths,
            measured,
            flexible_columns=self.FLEXIBLE_COLUMNS,
            flexible_minimums=self.FLEXIBLE_MIN_WIDTHS,
            enabled=self._enabled_columns(),
            exclude=exclude,
        )
        self._layout_cache_view = self.view
        self._layout_cache_key = cache_key
        self._layout_cache_specs = specs
        return specs

    def _minimum_panel_width(self, scale: float | None = None) -> int:
        """Menor largura sem cortar dado, calculada das colunas visiveis."""
        effective = self._scale if scale is None else scale
        margin = max(
            2.0,
            float(self._value("panel_margin")) * effective,
        )
        return _layout_minimum_panel_width(
            self._column_width_specs(),
            scale=effective,
            margin=margin,
            reserve=self._penalty_popup_reserve(effective),
            floor=1.0,
        )

    def _preferred_panel_width(self, scale: float | None = None) -> int:
        """Largura do painel = soma das colunas na escala dada."""
        effective = self._scale if scale is None else scale
        margin = max(
            2.0,
            float(self._value("panel_margin")) * effective,
        )
        return max(
            self._minimum_panel_width(effective),
            _layout_preferred_panel_width(
                self._column_width_specs(),
                scale=effective,
                margin=margin,
                reserve=self._penalty_popup_reserve(effective),
            ),
        )

    def _reference_panel_width(self) -> int:
        """Largura de referência: soma das colunas na escala interna.

        É o denominador do fator de arraste — painel nesta largura
        desenha fonte/linhas/colunas exatamente como configurado
        (largura manual em px vezes a escala interna).
        """
        internal, minimum, maximum = self._scale_bounds()
        return self._preferred_panel_width(
            max(minimum, min(maximum, internal))
        )

    def _penalty_popup_reserve(self, scale: float | None = None) -> float:
        effective = self._scale if scale is None else scale
        if not (
            self._bool("detach_penalty_column")
            and self._bool("show_penalty_column", True)
        ):
            return 0.0
        configured = float(
            self.config.get("column_widths", {}).get(
                "penalty", dict(self.BASE_COLUMNS).get("penalty", 90.0)
            )
        )
        width = max(
            18.0,
            self._effective_column_width("penalty", configured) * effective,
        )
        gap = max(
            0.0,
            float(self.config.get("penalty_column_gap", 0.0)) * effective,
        )
        return width + gap

    def _layout_cache_signature(self) -> Any:
        # Tupla barata so do que afeta specs/colunas (sem serializar a
        # config inteira por linha pintada).
        widths = self.config.get("column_widths", {}) or {}
        return (
            tuple(sorted(widths.items())) if isinstance(widths, dict) else (),
            self._value("font_name"),
            self._value("font_size"),
            self._value("row_height"),
            tuple(
                self.config.get(key)
                for key in (
                    "show_position_change", "show_country_flag", "show_badge",
                    "show_brand_logo", "show_car_number", "show_laps",
                    "show_pit_status", "show_best_lap", "show_last_lap",
                    "show_interval", "show_delta", "show_gap",
                    "show_track_limits_column", "show_tyre", "show_energy",
                    "show_damage", "relative_mode",
                    "show_penalty_column", "detach_penalty_column",
                    "penalty_column_gap",
                )
            ),
        )

    def _enabled_columns(self) -> dict[str, bool]:
        cache_key = self._layout_cache_signature()
        if (
            self._layout_cache_view is self.view
            and self._layout_cache_key == cache_key
            and self._layout_cache_enabled is not None
        ):
            return self._layout_cache_enabled
        enabled = {
            "change": self._bool("show_position_change", True),
            "flag": self._bool("show_country_flag", True),
            # Badge: editor manda, mas sessao sem acesso as badges
            # (todas vazias) desativa a coluna sozinha nos dois
            # widgets; volta quando alguma badge aparecer. O
            # _rebuild reajusta a largura quando as colunas mudam,
            # entao as outras larguras e a legenda acompanham.
            "badge": badge_column_enabled(
                self._bool("show_badge", True),
                [
                    row.badge
                    for category in getattr(
                        getattr(self, "view", None), "categories", []
                    )
                    for row in category.rows
                ],
            ),
            "brand": self._bool("show_brand_logo", True),
            "number": self._bool("show_car_number", True),
            "laps": self._bool("show_laps", True),
            "pit": self._bool("show_pit_status", True),
            "best": self._bool("show_best_lap", True),
            "last": self._bool("show_last_lap", True),
            "interval": (
                self._bool("show_interval", True)
                and not self._is_relative
                and self.view.session_type == "Race"
            ),
            "delta": (
                self._bool("show_delta", False)
                and not self._is_relative
                and self.view.session_type == "Race"
            ),
            "gap": self._bool("show_gap", True),
            "penalty": self._bool("show_penalty_column", True),
            "track_limits": self._bool("show_track_limits_column", True),
            "tyre": self._bool("show_tyre", True),
            "energy": self._bool("show_energy", True),
            "damage": self._bool("show_damage", True),
        }
        if self._layout_cache_view is not self.view or self._layout_cache_key != cache_key:
            self._layout_cache_specs = None
        self._layout_cache_view = self.view
        self._layout_cache_key = cache_key
        self._layout_cache_enabled = enabled
        return enabled

    def _has_penalties(self) -> bool:
        return any(
            row.penalties > 0
            for category in self.view.categories
            for row in category.rows
        )

    def _text(
        self,
        painter: QPainter,
        rect: QRectF,
        text: str,
        multiplier: float,
        bold: bool,
        color: QColor | None = None,
        alignment: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignCenter,
    ) -> None:
        font = (
            self._row_font(bold)
            if self._drawing_driver_row
            else self._font(multiplier, bold)
        )
        if alignment & Qt.AlignmentFlag.AlignRight:
            rect = rect.adjusted(0, 0, -SPACING_SM * self._scale, 0)
        # Ultima garantia contra corte: valor ao vivo mais largo que a
        # amostra medida encolhe a fonte desta celula, nunca recorta.
        value = str(text)
        while (
            font.pixelSize() > 6
            and QFontMetrics(font).horizontalAdvance(value)
            > max(1.0, rect.width())
        ):
            font.setPixelSize(font.pixelSize() - 1)
        painter.setFont(font)
        painter.setPen(color or QColor(self.config.get("colors", {}).get("text", "#FFFFFF")))
        painter.drawText(rect, alignment, value)

    def _row_text_fitted(
        self,
        painter: QPainter,
        rect: QRectF,
        text: str,
        bold: bool,
        color: QColor,
        alignment: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignCenter,
    ) -> None:
        """Desenha dados com a mesma fonte uniforme de toda a linha."""
        font = self._row_font(bold)
        padding = max(
            0.75,
            3.0
            * getattr(self, "_layout_width_scale", 1.0),
        )
        right_padding = (
            SPACING_SM * self._scale
            if alignment & Qt.AlignmentFlag.AlignRight
            else padding
        )
        target = rect.adjusted(padding, 0, -right_padding, 0)
        value = str(text)
        while (
            font.pixelSize() > 6
            and QFontMetrics(font).horizontalAdvance(value)
            > max(1.0, target.width())
        ):
            font.setPixelSize(font.pixelSize() - 1)
        painter.setFont(font)
        painter.setPen(color)
        painter.drawText(target, alignment, value)

    def _row_font(self, bold: bool) -> QFont:
        """Fonte uniforme em negrito para todas as linhas de pilotos."""
        font = QFont(str(self._value("font_name")))
        # O argumento e mantido por compatibilidade com os chamadores antigos,
        # mas STR e Relative usam sempre peso em negrito para letras e numeros.
        font.setBold(True)
        row_scale = max(
            0.70,
            min(
                1.55,
                (float(self._value("row_height")) / 54.0) ** 0.5,
            ),
        )
        base_row_height = max(
            14.0,
            float(self._value("row_height")),
        )
        base_size = min(
            float(self._value("font_size")) * row_scale,
            base_row_height * 0.68,
        )
        font.setPixelSize(
            max(
                3,
                round(
                    base_size
                    * getattr(self, "_layout_width_scale", 1.0)
                ),
            )
        )
        return apply_tabular_numbers(font)

    def _font(self, multiplier: float, bold: bool, emoji: bool = False) -> QFont:
        family = "Segoe UI Emoji" if emoji else str(self._value("font_name"))
        font = QFont(family)
        # Mantem todas as informacoes do painel em negrito, inclusive chamadas
        # que historicamente pediam fonte normal (ex.: textos auxiliares).
        font.setBold(True)
        row_scale = max(
            0.70,
            min(1.55, (float(self._value("row_height")) / 54.0) ** 0.5),
        )
        # Em layouts compactos, o piso antigo de 6 px fazia várias
        # alterações de largura parecerem não afetar o texto. Um piso menor
        # preserva a escala linear; o recorte da célula evita sobreposição.
        requested = (
            float(self._value("font_size"))
            * multiplier * self._scale * row_scale
            * getattr(self, "_column_content_scale", 1.0)
        )
        row_height = max(
            14.0,
            float(self._value("row_height")) * self._scale,
        )
        font.setPixelSize(max(3, round(min(requested, row_height * .68))))
        return apply_tabular_numbers(font)

    def _section_font(self, config_key: str, default_size: float, rect: QRectF, multiplier: float = 1.0, letter_spacing: float = 0.0) -> QFont:
        """Fonte independente para cada faixa do cabeçalho.

        Sem a chave na config, vale o default de fábrica do widget
        (Standings e Relative têm tamanhos diferentes).
        """
        table_default = self._default(config_key)
        if table_default is not None:
            default_size = float(table_default)
        font = QFont(str(self._value("font_name")))
        font.setBold(True)
        requested = (
            float(self.config.get(config_key, default_size))
            * multiplier
            * self._scale
            * getattr(self, "_column_content_scale", 1.0)
        )
        font.setPixelSize(max(3, round(min(requested, max(3.0, rect.height() * .78)))))
        if letter_spacing:
            try:
                font.setLetterSpacing(
                    QFont.SpacingType.AbsoluteSpacing,
                    letter_spacing * self._scale,
                )
            except Exception:
                pass
        return apply_tabular_numbers(font)

    def _global_header_height(self) -> float:
        return max(
            18.0,
            float(self._value("global_header_height")) * self._scale,
            float(self._value("global_header_font_size")) * self._scale * 1.35,
        )

    def _category_header_height(self) -> float:
        return max(
            14.0,
            float(self._value("category_header_height")) * self._scale,
            float(self._value("category_header_font_size")) * self._scale * 1.35,
        )

    def _legend_height(self) -> float:
        return max(
            12.0,
            30.0 * self._scale,
            float(self._value("column_legend_font_size")) * self._scale * 1.45,
        )

    def _resize_handle_rect(self) -> QRectF:
        size = max(10.0, 15.0 * self._scale)
        return QRectF(self.width() - size - 4, self.height() - size - 4, size, size)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if not self.edit_mode or event.button() != Qt.MouseButton.LeftButton:
            event.ignore()
            return
        self.selected.emit(self.widget_id)
        if self._resize_handle_rect().contains(event.position()):
            self._resizing = True
            self._resize_origin = event.globalPosition().toPoint()
            self._resize_width = self.width()
            self._resize_height = self.height()
            # Referência fixa durante o arraste: fator = largura
            # alvo / referência, sem realimentação a cada movimento.
            self._drag_reference_width = float(
                self._reference_panel_width()
            )
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        else:
            self._dragging = True
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not self.edit_mode:
            event.ignore()
            return
        if self._resizing:
            delta = event.globalPosition().toPoint() - self._resize_origin
            width = max(self.minimumWidth(), self._resize_width + delta.x())
            # Arrastar escala o conteúdo junto: fonte, altura das
            # linhas, colunas (manuais em px da referência vezes o
            # fator) e ícones acompanham a nova largura. A altura
            # automática segue a escala via resizeEvent.
            reference = self._drag_reference_width or float(
                self._reference_panel_width()
            )
            self._set_resize_factor_for_width(width, reference)
            if self._bool("auto_fit_height"):
                self.resize(width, self.height())
            else:
                self.resize(
                    width,
                    max(
                        self.minimumHeight(),
                        self._resize_height + delta.y(),
                    ),
                )
            event.accept()
            return
        if self._dragging:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        self.setCursor(Qt.CursorShape.SizeFDiagCursor if self._resize_handle_rect().contains(event.position()) else Qt.CursorShape.SizeAllCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            event.ignore()
            return
        changed = self._dragging or self._resizing
        self._dragging = False
        self._resizing = False
        self.setCursor(Qt.CursorShape.SizeAllCursor if self.edit_mode else Qt.CursorShape.ArrowCursor)
        if changed:
            self._emit_geometry()
            event.accept()
        else:
            event.ignore()

    def _emit_geometry(self) -> None:
        screen = self.screen()
        if screen is None:
            return
        geometry = screen.geometry()
        self.geometry_changed.emit(
            self.widget_id,
            (self.x() - geometry.left()) / geometry.width(),
            (self.y() - geometry.top()) / geometry.height(),
            self.width() / geometry.width(),
            self.height() / geometry.height(),
        )


def format_lap(seconds: float) -> str:
    if seconds <= 0:
        return "--:--:---"
    minutes = int(seconds // 60)
    remainder = seconds - minutes * 60
    return f"{minutes}:{remainder:06.3f}"


def tyre_short(value: str) -> str:
    text = str(value or "").strip().upper()
    if not text:
        return ""
    aliases = (("SOFT", "S"), ("MEDIUM", "M"), ("HARD", "H"), ("WET", "W"), ("INTER", "I"))
    if "/" in text:
        tokens = []
        for part in text.split("/"):
            tokens.append(next((short for word, short in aliases if word in part), part[:1]))
        return "/".join(tokens)
    for word, short in aliases:
        if word in text:
            return short
    return text[:3]


def tyre_position_tokens(values: tuple[str, ...] | list[str]) -> tuple[str, str, str, str]:
    """Retorna FL, FR, RL e RR sem deslocar posições ainda desconhecidas."""
    tokens = [
        tyre_short(value).split("/", 1)[0] if str(value or "").strip() else ""
        for value in list(values or ())[:4]
    ]
    tokens.extend([""] * (4 - len(tokens)))
    return tokens[0], tokens[1], tokens[2], tokens[3]


def tyre_icon_fill(value: object) -> float:
    """Converte a escala editável (0,70–2,00) em ocupação segura da célula."""
    try:
        scale = float(value)
    except (TypeError, ValueError):
        scale = 1.25
    scale = max(0.70, min(2.00, scale))
    return max(0.50, min(1.00, 0.30 + 0.35 * scale))
