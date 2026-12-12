"""Battery sem fundo: so bateria + porcentagem, transparente.

Print da Joana: modelo porcentagem com caixa preta ao redor. A
opcao ja existia na aba Aparencia, mas a config antiga dela nao
tinha a chave (nascia ligada) e o interruptor ficava longe do
modelo. Agora ele tambem fica em Geral > Exibicao, sincronizado,
e desligar nao deixa caixa/painel repintado atras do desenho.
"""
from __future__ import annotations

import json
import os
import unittest
from copy import deepcopy
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
except ImportError:  # ambiente sem Qt: CI com PySide6 roda de verdade
    QApplication = None

ROOT = Path(__file__).resolve().parents[2]


@unittest.skipIf(QApplication is None, "PySide6 indisponivel")
class BatteryBackgroundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _config(self, **overrides):
        config = json.loads(
            (ROOT / "src/config/battery_defaults.json").read_text(
                encoding="utf-8"))
        config.update(enabled=True, always_show=True,
                      display_model="percent")
        config.update(overrides)
        return config

    def _widget(self, config):
        from src.widget.battery.battery_widget import BatteryWidget

        widget = BatteryWidget("battery", deepcopy(config))
        widget.move(80, 80)
        widget.resize(140, 220)
        widget.show()
        for _ in range(6):
            self.app.processEvents()
        self.addCleanup(widget.close)
        return widget

    def test_background_off_leaves_only_battery_and_percent(self):
        for value in (False, "false", 0, "off"):
            widget = self._widget(self._config(
                background_enabled=value,
                # Painel ligado nao pode repintar caixa no compacto.
                panel_background_enabled=True,
            ))
            image = widget.grab().toImage()
            width, height = image.width(), image.height()
            for x, y in ((1, 1), (width // 2, 1), (1, height // 2),
                         (width - 2, height // 2),
                         (width // 2, height - 2),
                         (width - 2, height - 2)):
                self.assertEqual(
                    image.pixelColor(x, y).alpha(), 0,
                    f"{value!r} pintou fundo em {(x, y)}")
            # A bateria em si continua desenhada no centro.
            self.assertGreater(
                image.pixelColor(width // 2, height // 3).alpha(), 0)
            self.assertLessEqual(
                widget.main_layout.contentsMargins().left(), 4)
            widget.close()

    def test_old_config_without_key_shows_toggle_on_and_can_turn_off(self):
        from src.widget.battery.battery_editor import BatteryEditor

        config = self._config()
        config.pop("background_enabled", None)
        config.pop("panel_background_enabled", None)
        editor = BatteryEditor(config)
        self.addCleanup(editor.close)
        controls = editor._toggle_controls["background_enabled"]
        # Geral > Exibicao (perto do modelo) + Aparencia.
        self.assertEqual(len(controls), 2)
        self.assertTrue(all(control.isChecked() for control in controls))
        emitted = []
        editor.config_changed.connect(emitted.append)
        controls[0].setChecked(False)
        self.assertFalse(editor.config["background_enabled"])
        self.assertTrue(all(
            not control.isChecked() for control in controls))
        self.assertFalse(emitted[-1]["background_enabled"])
        # E o widget com essa config fica transparente.
        widget = self._widget(emitted[-1])
        image = widget.grab().toImage()
        self.assertEqual(
            image.pixelColor(image.width() // 2, 1).alpha(), 0)

    def test_no_background_still_drags_and_resizes_in_edit_mode(self):
        widget = self._widget(self._config(background_enabled=False))
        widget.set_edit_mode(True)
        self.app.processEvents()
        start = widget.pos()
        center = QPoint(widget.width() // 2, widget.height() // 2)
        QTest.mousePress(widget, Qt.MouseButton.LeftButton, pos=center)
        QTest.mouseMove(widget, center + QPoint(35, 25))
        QTest.mouseRelease(
            widget, Qt.MouseButton.LeftButton, pos=center + QPoint(35, 25))
        self.app.processEvents()
        self.assertNotEqual(widget.pos(), start)

        width = widget.width()
        handle = widget._resize_handle_rect().center().toPoint()
        QTest.mousePress(widget, Qt.MouseButton.LeftButton, pos=handle)
        QTest.mouseMove(widget, handle + QPoint(40, 40))
        QTest.mouseRelease(
            widget, Qt.MouseButton.LeftButton, pos=handle + QPoint(40, 40))
        self.app.processEvents()
        self.assertGreater(widget.width(), width)


if __name__ == "__main__":
    unittest.main()
