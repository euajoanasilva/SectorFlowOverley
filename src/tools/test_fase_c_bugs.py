"""Fase C: bugs importantes (rede, REST velho, perfil, instalador).

Testes puros; o teste de troca de perfil usa Qt offscreen quando
disponivel e e pulado sem PySide6.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.telemetry.lmu_rest_client import LMURestSnapshot
from src.telemetry.lmu_rest_enrichment import (
    LIVE_REST_MAX_AGE_S,
    apply_rest_snapshot,
)
from src.telemetry.models import DriverData, SessionData
from src.ui.config_migration import migrate_saved_config
from src.ui.theme import apply_theme_to_widgets, get_theme

ROOT = Path(__file__).resolve().parents[2]


def _json(relative: str):
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def _source(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


class NetworkShareDefaultTests(unittest.TestCase):
    def test_factory_config_is_born_disabled_everywhere(self) -> None:
        factory = _json("src/config/widgets.json")
        self.assertFalse(factory["widgets"]["url"]["enabled"])
        self.assertFalse(factory["defaults"]["url"]["enabled"])
        for profile in factory["profiles"].values():
            self.assertFalse(profile["widgets"]["url"]["enabled"])
        self.assertFalse(_json("src/config/url_defaults.json")["enabled"])

    def test_existing_user_config_is_not_turned_off(self) -> None:
        factory = _json("src/config/widgets.json")
        data = deepcopy(factory)
        # Joana ja usa: ligado nos widgets e nos perfis.
        data["widgets"]["url"]["enabled"] = True
        for profile in data["profiles"].values():
            profile["widgets"]["url"]["enabled"] = True
        migrate_saved_config(data, factory)
        self.assertTrue(data["widgets"]["url"]["enabled"])
        for profile in data["profiles"].values():
            self.assertTrue(profile["widgets"]["url"]["enabled"])
        # Defaults de fabrica sincronizam para o novo padrao desligado.
        self.assertFalse(data["defaults"]["url"]["enabled"])

    def test_missing_url_widget_is_born_disabled(self) -> None:
        factory = _json("src/config/widgets.json")
        data = deepcopy(factory)
        del data["widgets"]["url"]
        for profile in data["profiles"].values():
            del profile["widgets"]["url"]
        migrate_saved_config(data, factory)
        self.assertFalse(data["widgets"]["url"]["enabled"])
        for profile in data["profiles"].values():
            self.assertFalse(profile["widgets"]["url"]["enabled"])

    def test_no_password_warning_translated_in_eight_languages(self) -> None:
        key = (
            "Sem senha: com o compartilhamento ligado, qualquer aparelho "
            "na mesma rede pode abrir os links e ver os overlays. Numa "
            "instalação nova ele nasce desligado; ligue só quando for usar."
        )
        self.assertIn("Sem senha:", _source("src/widget/url/url_editor.py"))
        for language in ("en", "de", "es", "fr", "it", "ko", "pl", "zh_CN"):
            catalog = _json(f"src/i18n/locales/{language}.json")
            self.assertIn(key, catalog, language)
            self.assertNotEqual(catalog[key], key, language)


def _session_with_current_driver() -> SessionData:
    return SessionData(
        connected=True,
        sector_flags=(0, 0, 0),
        drivers=[
            DriverData(
                slot_id=7,
                driver_name="Atual",
                position=3,
                laps=10,
                current_sector=2,
                lap_distance_m=4200.0,
                path_lateral_m=1.5,
                time_into_lap_s=80.0,
                speed_kmh=250.0,
                gap_leader_s=5.0,
                gap_ahead_s=1.0,
                flag=0,
                under_yellow=False,
                in_garage=False,
            )
        ],
    )


_STALE_RECORD = {
    "slotID": 7,
    "driverName": "Atual",
    "carNumber": "51",
    "fullTeamName": "Equipe Nova",
    "position": 9,
    "lapsCompleted": 8,
    "sector": "SECTOR1",
    "lapDistance": 900.0,
    "pathLateral": -4.0,
    "timeIntoLap": 20.0,
    "carVelocity": {"velocity": 10.0},
    "bestLapTime": 121.5,
    "timeBehindLeader": 30.0,
    "timeBehindNext": 9.0,
    "flag": "YELLOW",
    "underYellow": True,
    "inGarageStall": True,
    "pitting": True,
}


class StaleRestTests(unittest.TestCase):
    def _snapshot(self, *, age: float, now: float) -> LMURestSnapshot:
        return LMURestSnapshot(
            payloads={
                "standings": [dict(_STALE_RECORD)],
                "session_info": {"sectorFlag": ["YELLOW", "GREEN", "GREEN"]},
            },
            updated_at={
                "standings": now - age,
                "session_info": now - age,
            },
            available=True,
            last_success_at=now - age,
        )

    def test_age_helper(self) -> None:
        snapshot = LMURestSnapshot(updated_at={"standings": 100.0})
        self.assertEqual(snapshot.age_s("standings", now=102.5), 2.5)
        self.assertIsNone(snapshot.age_s("session_info", now=102.5))

    def test_stale_rest_does_not_overwrite_live_fields(self) -> None:
        now = 1000.0
        session = _session_with_current_driver()
        apply_rest_snapshot(
            session, self._snapshot(age=2.4, now=now), now=now
        )
        driver = session.drivers[0]
        # Campos vivos ficam com a memoria compartilhada atual.
        self.assertEqual(driver.position, 3)
        self.assertEqual(driver.laps, 10)
        self.assertEqual(driver.current_sector, 2)
        self.assertEqual(driver.lap_distance_m, 4200.0)
        self.assertEqual(driver.path_lateral_m, 1.5)
        self.assertFalse(driver.api_spatial_position)
        self.assertFalse(driver.api_lateral_position)
        self.assertEqual(driver.time_into_lap_s, 80.0)
        self.assertEqual(driver.speed_kmh, 250.0)
        self.assertEqual(driver.gap_leader_s, 5.0)
        self.assertEqual(driver.gap_ahead_s, 1.0)
        self.assertEqual(driver.flag, 0)
        self.assertFalse(driver.under_yellow)
        self.assertFalse(driver.in_garage)
        self.assertFalse(driver.pitting)
        self.assertEqual(session.sector_flags, (0, 0, 0))
        # Metadado lento do mesmo payload continua enriquecendo.
        self.assertEqual(driver.car_number, "51")
        self.assertEqual(driver.team_name, "Equipe Nova")
        self.assertEqual(driver.best_lap_s, 121.5)

    def test_fresh_rest_still_applies_live_fields(self) -> None:
        now = 1000.0
        session = _session_with_current_driver()
        apply_rest_snapshot(
            session, self._snapshot(age=0.2, now=now), now=now
        )
        driver = session.drivers[0]
        self.assertEqual(driver.position, 9)
        self.assertEqual(driver.lap_distance_m, 900.0)
        self.assertTrue(driver.api_spatial_position)
        self.assertEqual(driver.flag, 1)
        self.assertTrue(driver.under_yellow)
        self.assertEqual(session.sector_flags, (1, 0, 0))

    def test_live_threshold_is_one_poll_cycle(self) -> None:
        # Consulta a cada 1 s: fresco cobre o ciclo normal, 2,5 s nao.
        self.assertGreater(LIVE_REST_MAX_AGE_S, 1.0)
        self.assertLess(LIVE_REST_MAX_AGE_S, 2.5)


class ProfileSwitchTests(unittest.TestCase):
    def test_theme_reapply_recolors_old_profile_colors(self) -> None:
        theme = get_theme("broadcast")
        widgets = {
            "delta": {
                "enabled": True,
                "colors": {
                    "background": "#654321",
                    "text": "#111111",
                    "fastest": "#A855F7",
                },
            }
        }
        themed, _ = apply_theme_to_widgets(widgets, theme, explicit=True)
        self.assertEqual(
            themed["delta"]["colors"]["background"],
            theme["colors"]["background"],
        )
        self.assertEqual(
            themed["delta"]["colors"]["text"], theme["colors"]["text"]
        )
        # Cor semantica (volta mais rapida) nao e recolora generica.
        self.assertEqual(themed["delta"]["colors"]["fastest"], "#A855F7")

    def test_switch_reuses_instances_and_reapplies_theme(self) -> None:
        manager_source = _source("src/ui/overlay_manager.py")
        switch = manager_source.split("def switch_profile", 1)[1].split(
            "\n    @staticmethod", 1
        )[0]
        self.assertNotIn("self.close_all()", switch)
        self.assertIn("apply_theme_to_widgets", switch)
        # Trocar de perfil nao apaga manual do destino: conservador.
        self.assertIn("explicit=False", switch)
        self.assertIn("update_widget_config", switch)
        self.assertIn("theme_changed.emit(self.theme_id)", switch)
        menu_source = _source("src/ui/main_menu_window.py")
        applied = menu_source.split("def _profile_applied", 1)[1].split(
            "\n    def ", 1
        )[0]
        self.assertIn("theme_combo.findData(self.overlay_manager.theme_id)", applied)

    def test_switch_keeps_widget_instance_and_history(self) -> None:
        try:
            from PySide6.QtWidgets import QApplication, QWidget
            from src.ui.overlay_manager import OverlayManager
        except Exception as exc:  # sem Qt/libEGL neste ambiente
            self.skipTest(f"Qt indisponivel: {exc}")
        app = QApplication.instance() or QApplication([])
        del app
        factory = _json("src/config/widgets.json")
        factory["theme"] = "broadcast"
        for section in [factory["widgets"]] + [
            profile["widgets"] for profile in factory["profiles"].values()
        ]:
            for widget_id, config in section.items():
                config["enabled"] = widget_id == "delta"
            section["delta"].setdefault("colors", {})["background"] = "#000000"
        # Manual generica no perfil de origem: trocar nao pode apagar.
        factory["profiles"]["standard"]["widgets"]["delta"]["colors"]["background"] = "#654321"
        factory["widgets"]["delta"]["colors"]["background"] = "#654321"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "widgets.json"
            path.write_text(json.dumps(factory), encoding="utf-8")
            manager = OverlayManager(path)

            class FakeWidget(QWidget):
                def __init__(self) -> None:
                    super().__init__()
                    self.config = {}
                    self.history = [1.0, 2.0, 3.0]

                def update_config(self, config) -> None:
                    self.config = deepcopy(config)

                def apply_normalized_geometry(self, _geometry) -> None:
                    pass

            fake = FakeWidget()
            manager.widgets["delta"] = fake
            manager.switch_profile("engineer")
            # Mesma instancia, historico intacto, cor do tema escolhido.
            self.assertIs(manager.widgets["delta"], fake)
            self.assertEqual(fake.history, [1.0, 2.0, 3.0])
            expected = get_theme("broadcast")["colors"]["background"]
            self.assertEqual(fake.config["colors"]["background"], expected)
            self.assertEqual(
                manager.config_data["widgets"]["delta"]["colors"]["background"],
                expected,
            )
            self.assertEqual(manager.theme_id, "broadcast")
            self.assertEqual(manager.active_profile_id, "engineer")
            # Voltar preserva a cor manual generica do destino
            # (antes a aplicacao explicita apagava).
            manager.switch_profile("standard")
            self.assertIs(manager.widgets["delta"], fake)
            self.assertEqual(fake.history, [1.0, 2.0, 3.0])
            self.assertEqual(fake.config["colors"]["background"], "#654321")


class InstallerTests(unittest.TestCase):
    def test_support_link_and_license(self) -> None:
        iss = _source("build/sectorflow_installer.iss")
        self.assertNotIn("Teste02", iss)
        self.assertIn(
            "https://github.com/RomarioSantos-Oficial/SectorFlowOverley",
            iss,
        )
        self.assertIn("AppSupportURL={#MyAppSupportURL}", iss)
        self.assertIn("/issues", iss)
        self.assertIn("LicenseFile=..\\LICENSE", iss)
        self.assertIn('Source: "..\\LICENSE"', iss)
        self.assertIn('Source: "..\\NOTICE.md"', iss)
        self.assertTrue((ROOT / "LICENSE").is_file())
        self.assertTrue((ROOT / "NOTICE.md").is_file())

    def test_upx_disabled_for_false_positives(self) -> None:
        spec = _source("build/SectorFlow.spec")
        self.assertNotIn("upx=True", spec)
        self.assertEqual(spec.count("upx=False"), 2)

    def test_signing_path_is_real_and_documented(self) -> None:
        sign = _source("build/sign.ps1")
        self.assertIn("signtool", sign)
        self.assertIn('"verify", "/pa"', sign.replace("verify /pa", '"verify", "/pa"'))
        self.assertIn("/tr", sign)
        self.assertIn("SECTORFLOW_CERT_PASSWORD", sign)
        self.assertIn("CertThumbprint", sign)
        build_all = _source("build/build_all.ps1")
        self.assertNotIn("CertPassword", build_all)
        self.assertNotIn(".\\sign.ps1", build_all)
        # Assina o dist antes da copia e o instalador depois do Inno.
        self.assertLess(
            build_all.index('Invoke-Signing -Files @("dist\\SectorFlow\\SectorFlow.exe")'),
            build_all.index('Copy-Item -Recurse -Force "dist\\SectorFlow"'),
        )
        self.assertLess(
            build_all.index("Inno Setup falhou"),
            build_all.index('Invoke-Signing -Files @("app\\SectorFlow_Setup_'),
        )
        for doc in ("build/README_BUILD.md", "docs/RELEASE.md"):
            text = _source(doc)
            self.assertIn("sign.ps1", text, doc)
            self.assertIn("UPX", text, doc)


if __name__ == "__main__":
    unittest.main()
