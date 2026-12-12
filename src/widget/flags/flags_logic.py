from __future__ import annotations

import math
import time
from typing import Any

from .flags_models import FlagAlert, FlagCar, FlagsSnapshot
from src.widget.base.config_defaults import config_bool
from src.widget.base.yellow import is_yellow_causer, yellow_marked

# Janela da bandeira azul definida pela Joana: os carros dando
# volta aparecem quando estao a 3 s do jogador.
BLUE_WINDOW_DEFAULT_S = 3.0
# Padrao de fabrica anterior: config salva com esse valor nao foi
# escolha dela, entao migra para o padrao novo.
_BLUE_WINDOW_OLD_FACTORY_S = 10.0


class FlagsLogic:
    """Transforma a telemetria real do LMU em dados para os widgets visuais."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        self._session_key = ""
        self._last_game_phase: int | None = None
        self._green_until = 0.0
        # Ultima posicao conhecida de cada carro: se uma amostra
        # vier sem posicao (fonte atrasada/ausente), o causador
        # identificado nao some do radar -- usa a ultima posicao
        # conhecida do mesmo carro por alguns segundos.
        self._last_known: dict[str, dict[str, Any]] = {}
        self._last_known_session = ""

    def update_config(self, config: dict[str, Any]) -> None:
        self.config = config

    def _config_float(
        self, key: str, default: float, minimum: float, maximum: float
    ) -> float:
        """Número da config com limites do editor.

        Config antiga pode trazer texto ou valor fora da faixa do
        editor (ex.: janela azul de 60 s): sem limite, a janela
        gigante fazia o radar mostrar carros fora da regra.
        """
        try:
            value = float(self.config.get(key, default))
        except (TypeError, ValueError):
            value = default
        if value != value or value in (float("inf"), float("-inf")):
            value = default
        return max(minimum, min(maximum, value))

    def reset(self) -> None:
        self._session_key = ""
        self._last_game_phase = None
        self._green_until = 0.0
        self._last_known = {}
        self._last_known_session = ""

    def update(self, session: Any) -> FlagsSnapshot:
        now = time.monotonic()
        session_key = self._make_session_key(session)
        if session_key != self._session_key:
            self._session_key = session_key
            self._last_game_phase = None
            self._green_until = 0.0

        # LMU: 1-4 = Practice, 5-8 = Qualifying e 10-13 = Race.
        # Test Day (0), Warmup (9) e estados sem sessão não exibem Flags.
        if not self._session_allows_flags(session):
            self._last_game_phase = self._int(session, "game_phase")
            return FlagsSnapshot()

        snapshot = FlagsSnapshot(
            yellow=(
                self.get_yellow_flag_car_info(session)
                if config_bool(self.config.get("show_yellow_flag", True), True)
                else FlagAlert()
            ),
            blue=(
                self.get_blue_flag_car_info(session)
                if config_bool(self.config.get("show_blue_flag", True), True)
                else FlagAlert()
            ),
            green_active=self._update_green(session, now),
        )
        self._last_game_phase = self._int(session, "game_phase")
        return snapshot


    # -- ultima posicao conhecida -------------------------------------
    @staticmethod
    def _identity(row: Any) -> str:
        slot = FlagsLogic._int(row, "slot_id")
        if slot > 0:
            return f"slot:{slot}"
        name = str(getattr(row, "driver_name", "") or "").strip().lower()
        return f"name:{name}" if name else ""

    def _position_absent(self, player: Any, row: Any) -> bool:
        """Amostra sem posicao utilizavel (fonte atrasada/ausente).

        lap_distance zerado com o jogador longe da linha e o carro
        em movimento nao e posicao real: e campo ausente. Perto da
        linha (jogador tambem no inicio) zero pode ser real.
        """
        if self._bool(row, "radar_position_valid"):
            return False
        if abs(self._float(row, "lap_distance_m")) > 0.001:
            return False
        return abs(self._float(player, "lap_distance_m")) > 100.0

    def _remember_positions(self, session: Any, player: Any) -> None:
        key = self._make_session_key(session)
        if key != self._last_known_session:
            self._last_known_session = key
            self._last_known = {}
        now = time.monotonic()
        for row in self._drivers(session):
            if self._bool(row, "is_player"):
                continue
            identity = self._identity(row)
            if not identity or self._position_absent(player, row):
                continue
            distance = self._signed_track_gap(session, player, row)
            pose = self._flag_radar_pose(player, row, distance)
            self._last_known[identity] = {
                "seen": now,
                "distance": distance,
                "pose": pose,
                "laps": self._int(row, "laps"),
                "laps_behind_leader": self._int(row, "laps_behind_leader"),
                "path_lateral_m": self._float(row, "path_lateral_m"),
                "track_edge_m": self._float(row, "track_edge_m"),
            }

    def _cached(self, row: Any) -> dict[str, Any] | None:
        cached = self._last_known.get(self._identity(row))
        if cached is None:
            return None
        if time.monotonic() - float(cached["seen"]) > 6.0:
            return None
        return cached

    def _effective_pose(
        self, session: Any, player: Any, row: Any
    ) -> tuple[float, tuple[float, float, float], dict[str, Any] | None]:
        """Distancia e pose do radar, com ultima conhecida se ausente."""
        if self._position_absent(player, row):
            cached = self._cached(row)
            if cached is not None:
                return (
                    float(cached["distance"]),
                    cached["pose"],
                    cached,
                )
        distance = self._signed_track_gap(session, player, row)
        return distance, self._flag_radar_pose(player, row, distance), None

    def get_yellow_flag_car_info(self, session: Any) -> FlagAlert:
        player = self._player_row(session)
        if player is None or self._in_paddock(player):
            return FlagAlert()
        self._remember_positions(session, player)

        player_speed = max(0.0, self._float(player, "speed_kmh"))
        phase = self._int(session, "game_phase")
        # O LMU pode conservar mYellowFlagState e os nomes vindos da API
        # durante transições. A fase 6 é a confirmação oficial de FCY
        # usada pela versão de referência e não permanece presa no menu.
        full_course_yellow = phase == 6
        sector_flags = tuple(getattr(session, "sector_flags", ()) or ())
        # Na memória real do LMU, 1 representa setor sob amarela. Valores
        # como 11 também aparecem durante pista verde e não são amarelas.
        any_sector_yellow = any(int(value or 0) == 1 for value in sector_flags)
        driver_local_yellow = any(
            self._int(row, "flag") in {1, 2}
            for row in self._drivers(session)
            if not self._in_paddock(row)
        )
        player_flagged_local_yellow = self._int(player, "flag") in {1, 2}

        # Alerta quando o LMU informa bandeira local/FCY OU quando ha
        # causador pela regra central do standings (carro muito lento
        # fora do pit/garagem): era esse fallback que o Flags nao
        # tinha e por isso perdia amarelas que o standings pegava.
        # Janela da amarela (regra da Joana): causador so conta
        # entre 2 s atras e 10 s a frente do jogador. Causador
        # fora da janela nao abre o alerta nem e apontado.
        # A lista de causadores e montada UMA vez, abaixo, e e a
        # mesma que abre o cartao e preenche o radar: antes quem
        # abria o cartao (any_causer, regra central) divergia de
        # quem entrava no radar (limites extras), e o causador
        # identificado sumia do radar.

        # Radar da amarela: SOMENTE o(s) causador(es) pela regra
        # central compartilhada com o standings (carro em ritmo de
        # perigo, abaixo de 28,8 km/h fora de pit/garagem, marcado ou
        # nao). Carro apenas marcado esta na ZONA (todos reduzem) e
        # nao entra, nem como "mais proximo" quando nao ha causador:
        # apontar um carro da zona como envolvido era o vazamento.
        # E so dentro da janela da Joana: de 2 s atras a 10 s a
        # frente do jogador. Em FCY a regra central ja exige
        # marcado E em ritmo de perigo (< 28,8 km/h): nenhum limite
        # extra aqui, senao o causador identificado pelo standings
        # some do radar.
        hazard_speed = self._config_float(
            "yellow_hazard_speed_kmh", 15.12, 1.0, 80.0
        )
        yellow_sectors = tuple(
            index + 1
            for index, value in enumerate(sector_flags)
            if int(value or 0) == 1
        )
        player_sector = self._int(player, "current_sector")
        player_sector_is_yellow = (
            1 <= player_sector <= len(sector_flags)
            and int(sector_flags[player_sector - 1] or 0) == 1
        )
        player_sector_unknown = not 1 <= player_sector <= len(sector_flags)
        player_hazard_speed_limit = max(
            hazard_speed,
            min(45.0, player_speed * 0.30),
        )
        candidates: list[FlagCar] = []

        for row in self._drivers(session):
            if self._bool(row, "is_player"):
                continue
            # Mesma identificacao do standings (regra central):
            # nenhum filtro extra de pit_state/classe aqui.
            if not is_yellow_causer(row, session):
                continue
            row_speed = max(0.0, self._float(row, "speed_kmh"))
            # Janela -2 s a +10 s em relacao ao jogador, com a
            # ultima posicao conhecida se a amostra vier sem
            # posicao: causador identificado nao some do radar.
            distance, pose, _cached = self._effective_pose(
                session, player, row
            )
            reference_ms = max(player_speed / 3.6, 10.0)
            gap_s = distance / reference_ms
            if not -2.0 <= gap_s <= 10.0:
                continue

            closing_speed_ms = (player_speed - row_speed) / 3.6
            tempo_gap = (
                distance / closing_speed_ms
                if distance >= 0.0 and closing_speed_ms > 0.1
                else 0.0
            )
            radar_x, radar_y, radar_orientation = pose
            candidates.append(
                self._to_flag_car(
                    row,
                    distance=distance,
                    tempo_gap=tempo_gap,
                    raw_pos_x=radar_x,
                    raw_pos_y=radar_y,
                    relative_orientation_rad=radar_orientation,
                    is_blue=False,
                    player=player,
                )
            )

        if not (
            full_course_yellow
            or any_sector_yellow
            or driver_local_yellow
            or candidates
        ):
            return FlagAlert()

        # Jogador lento/parado sob amarela de setor só é o perigo se
        # nenhum causador foi identificado: parado atrás do acidente
        # (ou em fila) não é ser o causador. Estar sob amarela local
        # (mFlag/mUnderYellow) só diz que o jogador está na zona;
        # causador é inferência de velocidade: praticamente parado
        # no setor amarelo e sem outro causador identificado.
        player_causing_local_yellow = (
            not full_course_yellow
            and not candidates
            and any_sector_yellow
            and player_speed < player_hazard_speed_limit
            and (
                player_sector_is_yellow
                or player_sector_unknown
            )
        )
        candidates.sort(key=lambda car: abs(car.distance))
        first_order = 2 if player_causing_local_yellow else 1
        for order, car in enumerate(candidates, start=first_order):
            car.radar_order = order
        if full_course_yellow:
            return FlagAlert(
                active=True,
                driver="FULL COURSE YELLOW",
                category="FCY",
                position=0,
                distance=0.0,
                tempo_gap=0.0,
                cars=candidates,
                yellow_sectors=yellow_sectors,
            )
        if player_causing_local_yellow:
            player_category = str(
                getattr(player, "vehicle_class", "") or "PERIGO LOCAL"
            ).upper()
            player_position = self._int(player, "position_in_class")
            if player_position <= 0:
                player_position = self._int(player, "position")
            return FlagAlert(
                active=True,
                driver="VOCÊ",
                category=player_category[:12],
                position=player_position,
                distance=0.0,
                tempo_gap=0.0,
                cars=candidates,
                player_is_hazard=True,
                sector=player_sector,
                yellow_sectors=yellow_sectors,
            )
        if not candidates:
            if player_flagged_local_yellow:
                # O jogador esta sob amarela local, mas nenhum causador
                # foi identificado pela regra central: o cartao avisa
                # sem apontar nenhum carro no radar (nunca o marcado
                # mais proximo, que so esta na zona).
                return FlagAlert(
                    active=True,
                    driver="BANDEIRA AMARELA",
                    category="AMARELA",
                    position=0,
                    distance=0.0,
                    tempo_gap=0.0,
                    cars=[],
                    sector=player_sector,
                    yellow_sectors=yellow_sectors,
                )
            # Igual à versão de referência/TinyPedal: uma amarela em
            # outro ponto da pista não abre o widget sem causador
            # identificado.
            return FlagAlert()

        target = candidates[0]
        return FlagAlert(
            active=True,
            driver=target.driver,
            category=target.category,
            position=target.position,
            distance=target.distance,
            tempo_gap=target.tempo_gap,
            cars=candidates,
            sector=target.sector,
            yellow_sectors=yellow_sectors,
        )

    def _blue_window_seconds(self) -> float:
        """Janela da azul: padrao 3 s (regra da Joana).

        Config antiga salva com o padrao de fabrica anterior
        (10 s) migra para 3 s: nao foi escolha dela. Outro valor
        ajustado no editor e respeitado, com os limites do editor
        (1-20 s) para janela gigante nao mostrar carro fora da
        regra.
        """
        raw = self.config.get(
            "blue_lookahead_seconds", BLUE_WINDOW_DEFAULT_S
        )
        # Migracao por valor nao pode proibir 10 s para sempre: se a
        # usuaria escolheu 10 s no editor (marcador user_set), o
        # valor e respeitado. Sem o marcador, 10 s e o padrao de
        # fabrica antigo e migra para o padrao dela (3 s).
        user_set = config_bool(
            self.config.get("blue_lookahead_user_set", False), False)
        try:
            if float(raw) == _BLUE_WINDOW_OLD_FACTORY_S and not user_set:
                return BLUE_WINDOW_DEFAULT_S
        except (TypeError, ValueError):
            pass
        return self._config_float(
            "blue_lookahead_seconds", BLUE_WINDOW_DEFAULT_S, 1.0, 20.0
        )

    def get_blue_flag_car_info(self, session: Any) -> FlagAlert:
        player = self._player_row(session)
        if player is None or self._in_paddock(player):
            return FlagAlert()
        self._remember_positions(session, player)

        # O TinyPedal usa exclusivamente mFlag == 6. O proprio plugin marca
        # mIndividualPhase == 11 como "not used".
        receiving_blue = self._int(player, "flag") == 6
        if not receiving_blue:
            return FlagAlert()

        player_speed = max(0.0, self._float(player, "speed_kmh"))
        blue_window_s = self._blue_window_seconds()
        # (carro, linha, cache) juntos: slot duplicado/zero nao pode
        # fazer um carro apagar o outro da lista do radar.
        entries: list[tuple[FlagCar, Any, dict[str, Any] | None]] = []
        for row in self._drivers(session):
            if self._bool(row, "is_player") or self._in_paddock(row):
                continue
            if self._int(row, "finish_status") != 0:
                continue

            distance, pose, cached = self._effective_pose(
                session, player, row
            )
            row_speed = max(0.0, self._float(row, "speed_kmh"))
            closing_speed_ms = (row_speed - player_speed) / 3.6
            if closing_speed_ms <= 0.1:
                if abs(distance) > 15.0:
                    continue
                tempo_gap = 0.0
            else:
                tempo_gap = abs(distance) / closing_speed_ms
            if tempo_gap > blue_window_s:
                continue
            radar_x, radar_y, radar_orientation = pose
            entries.append((
                self._to_flag_car(
                    row,
                    distance=distance,
                    tempo_gap=tempo_gap,
                    raw_pos_x=radar_x,
                    raw_pos_y=radar_y,
                    relative_orientation_rad=radar_orientation,
                    is_blue=True,
                    player=player,
                ),
                row,
                cached,
            ))

        # Janela da bandeira azul: aparecem TODOS os carros dentro da
        # janela de tempo (chegando atras para dar volta, tempo de
        # chegada ate o limite configurado), cada um na sua posicao
        # -- 0, 1 ou 2+. Fora da janela, nenhum entra no radar.
        # Causador e quem tem vantagem de volta sobre o jogador
        # (atras chegando ou a frente porque acabou de passar dando
        # a volta). Com dados de volta na fonte, carro sem vantagem
        # nao entra, mesmo atras e aproximando: e um carro da mesma
        # volta, nao o causador da azul. Sem dados de volta na fonte
        # (tudo zero), valem os que chegam atras dentro da janela,
        # pois a bandeira oficial ja confirma que alguem vem dando
        # volta; a frente sem vantagem identificavel nao entra.
        candidates: list[FlagCar] = []
        if entries:
            player_laps = self._int(player, "laps")
            player_behind = self._int(player, "laps_behind_leader")

            def _laps_of(entry: tuple[FlagCar, Any, Any]) -> tuple[int, int]:
                _car, row, cached = entry
                laps = self._int(row, "laps")
                behind = self._int(row, "laps_behind_leader")
                if cached is not None:
                    # Amostra sem posicao tambem pode vir sem voltas:
                    # vale a ultima conhecida do mesmo carro.
                    laps = max(laps, int(cached.get("laps", 0)))
                    if behind == 0:
                        behind = int(cached.get("laps_behind_leader", 0))
                return laps, behind

            def _lap_advantage(entry: tuple[FlagCar, Any, Any]) -> bool:
                laps, behind = _laps_of(entry)
                if laps > player_laps:
                    return True
                return player_behind > 0 and behind < player_behind

            lap_data_known = (
                player_laps > 0
                or player_behind > 0
                or any(
                    laps > 0 or behind > 0
                    for laps, behind in map(_laps_of, entries)
                )
            )
            if lap_data_known:
                entries = [e for e in entries if _lap_advantage(e)]
            else:
                entries = [e for e in entries if e[0].distance < 0.0]
            entries.sort(key=lambda e: e[0].tempo_gap)
            candidates = [car for car, _row, _c in entries]
        for order, car in enumerate(candidates, start=1):
            car.radar_order = order
        if not candidates:
            # A bandeira oficial continua valida mesmo quando nao e possivel
            # identificar com seguranca qual dos carros atras a provocou.
            return FlagAlert(
                active=True,
                driver="BANDEIRA AZUL",
                category="AZUL",
                position=0,
                distance=0.0,
                tempo_gap=0.0,
                cars=[],
            )

        target = candidates[0]
        return FlagAlert(
            active=True,
            driver=target.driver,
            category=target.category,
            position=target.position,
            distance=target.distance,
            tempo_gap=target.tempo_gap,
            cars=candidates,
            sector=target.sector,
        )

    def preview(self, mode: str = "yellow") -> FlagsSnapshot:
        yellow = FlagAlert(
            active=True,
            driver="EXEMPLO",
            category="LMGT3",
            position=1,
            distance=184.0,
            tempo_gap=3.2,
            sector=2,
            yellow_sectors=(2,),
            cars=[
                FlagCar(
                    slot_id=11,
                    driver="EXEMPLO",
                    category="LMGT3",
                    position=1,
                    distance=184.0,
                    tempo_gap=3.2,
                    raw_pos_x=-1.7,
                    raw_pos_y=-80.0,
                    speed_kmh=12.0,
                    radar_order=1,
                    sector=2,
                )
            ],
        )
        blue = FlagAlert(
            active=True,
            driver="EXEMPLO",
            category="HYPER",
            position=2,
            distance=-92.0,
            cars=[
                FlagCar(
                    slot_id=2,
                    driver="EXEMPLO",
                    category="HYPER",
                    position=2,
                    distance=-92.0,
                    raw_pos_x=1.2,
                    raw_pos_y=92.0,
                    speed_kmh=285.0,
                    is_blue_context=True,
                    radar_order=1,
                    sector=3,
                )
            ],
        )
        normalized = str(mode or "yellow").lower()
        if normalized == "blue":
            return FlagsSnapshot(blue=blue)
        if normalized == "green":
            return FlagsSnapshot(green_active=True)
        if normalized == "yellow_blue":
            return FlagsSnapshot(yellow=yellow, blue=blue)
        if normalized == "clear":
            return FlagsSnapshot()
        return FlagsSnapshot(yellow=yellow)

    def _signed_track_gap(self, session: Any, player: Any, row: Any) -> float:
        gap = self._float(row, "lap_distance_m") - self._float(
            player, "lap_distance_m"
        )
        track_length = max(0.0, self._float(session, "track_length_m"))
        if track_length > 100.0:
            half = track_length / 2.0
            gap = (gap + half) % track_length - half
        return gap

    def _relative_lateral(self, player: Any, row: Any) -> float:
        # mPathLateral acompanha o traçado e continua correto nas curvas;
        # projeção em coordenadas mundiais só funciona para carros muito
        # próximos e fazia o radar saltar centenas de metros lateralmente.
        return self._float(row, "path_lateral_m") - self._float(
            player, "path_lateral_m"
        )

    def _flag_radar_pose(
        self, player: Any, row: Any, track_distance: float
    ) -> tuple[float, float, float]:
        """Misma rotación de mPos/mOri del radar TinyPedal, para autos con bandera."""
        orientation = (
            self._float(row, "radar_orientation_yaw_rad")
            - self._float(player, "radar_orientation_yaw_rad")
        )
        if (
            self._bool(player, "radar_position_valid")
            and self._bool(row, "radar_position_valid")
            and abs(track_distance) <= 140.0
        ):
            delta_x = self._float(row, "radar_longitudinal_m") - self._float(
                player, "radar_longitudinal_m"
            )
            delta_y = self._float(row, "radar_lateral_m") - self._float(
                player, "radar_lateral_m"
            )
            yaw = self._float(player, "radar_orientation_yaw_rad") - 3.141592653589793
            cos_yaw, sin_yaw = math.cos(yaw), math.sin(yaw)
            return (
                cos_yaw * delta_x - sin_yaw * delta_y,
                cos_yaw * delta_y + sin_yaw * delta_x,
                orientation,
            )
        # Mantém o alcance maior usado pelos alertas de bandeira; para carros
        # fora do radar físico (140 m), conserva a posição por gap da pista.
        return self._relative_lateral(player, row), -track_distance, orientation

    def _update_green(self, session: Any, now: float) -> bool:
        if not config_bool(self.config.get("show_startlights", True), True):
            return False
        phase = self._int(session, "game_phase")
        duration = max(
            0.5,
            float(self.config.get("green_flag_duration_seconds", 3.0)),
        )
        changed_to_green = (
            self._last_game_phase is not None
            and self._last_game_phase != 5
            and phase == 5
        )
        initial_green = (
            self._last_game_phase is None
            and phase == 5
            and self._float(session, "current_time_s") <= 10.0
        )
        if changed_to_green or initial_green:
            self._green_until = now + duration
        return now <= self._green_until

    def _to_flag_car(
        self,
        row: Any,
        distance: float,
        tempo_gap: float,
        raw_pos_x: float,
        raw_pos_y: float,
        is_blue: bool,
        relative_orientation_rad: float = 0.0,
        player: Any | None = None,
    ) -> FlagCar:
        driver_name = str(getattr(row, "driver_name", "") or "").strip()
        parts = driver_name.split()
        driver = parts[-1].upper() if parts else "---"
        category = str(getattr(row, "vehicle_class", "") or "").strip()
        if not category:
            category = str(getattr(row, "vehicle_name", "") or "CARRO")
        position = self._int(row, "position_in_class")
        if position <= 0:
            position = self._int(row, "position")
        return FlagCar(
            slot_id=self._int(row, "slot_id"),
            driver=driver[:12],
            category=category[:12].upper(),
            position=position,
            distance=distance,
            tempo_gap=round(tempo_gap, 1),
            raw_pos_x=raw_pos_x,
            raw_pos_y=raw_pos_y,
            relative_orientation_rad=relative_orientation_rad,
            path_lateral_m=self._float(row, "path_lateral_m"),
            track_edge_m=self._float(row, "track_edge_m"),
            player_path_lateral_m=(
                self._float(player, "path_lateral_m") if player is not None else 0.0
            ),
            player_track_edge_m=(
                self._float(player, "track_edge_m") if player is not None else 0.0
            ),
            speed_kmh=self._float(row, "speed_kmh"),
            is_blue_context=is_blue,
            sector=self._int(row, "current_sector"),
        )

    @staticmethod
    def _in_paddock(row: Any) -> bool:
        return (
            bool(getattr(row, "in_pits", False))
            or bool(getattr(row, "in_garage", False))
            or int(getattr(row, "pit_state", 0) or 0) > 0
        )

    def _driver_has_local_yellow(self, row: Any) -> bool:
        # Mesma regra central do standings/mapa (base/yellow.py).
        return yellow_marked(row)

    @staticmethod
    def _drivers(session: Any) -> list[Any]:
        return list(getattr(session, "drivers", []) or [])

    def _race_position(self, row: Any) -> int:
        position = self._int(row, "position")
        return position if position > 0 else self._int(row, "position_in_class")

    def _player_row(self, session: Any) -> Any | None:
        return next(
            (row for row in self._drivers(session) if self._bool(row, "is_player")),
            None,
        )

    def _session_allows_flags(self, session: Any) -> bool:
        if not bool(getattr(session, "connected", True)):
            return False
        if bool(getattr(session, "telemetry_paused", False)):
            return False
        if self._int(session, "game_phase") in {0, 8, 9}:
            return False
        session_type = self._int(session, "session")
        return 1 <= session_type <= 8 or 10 <= session_type <= 13

    @staticmethod
    def _make_session_key(session: Any) -> str:
        return "|".join(
            [
                str(getattr(session, "track_name", "") or ""),
                str(getattr(session, "session", 0)),
                str(getattr(session, "max_laps", 0)),
            ]
        )

    @staticmethod
    def _int(source: Any, name: str) -> int:
        try:
            return int(getattr(source, name, 0) or 0)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _float(source: Any, name: str) -> float:
        try:
            return float(getattr(source, name, 0.0) or 0.0)
        except (TypeError, ValueError):
            return 0.0

    @staticmethod
    def _bool(source: Any, name: str) -> bool:
        return bool(getattr(source, name, False))
