"""Diagnostico temporario CI painel standings."""
import os, sys, copy, json
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.getcwd())
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFontDatabase
app = QApplication.instance() or QApplication([])
fails=[]
def check(name, cond, detail=""):
    print(("OK " if cond else "FAIL ")+name, detail)
    if not cond:
        fails.append(name); print(f"::error title=diag::{name} {detail}")
from src.widget.standings.standings_widget import StandingsWidget
from src.widget.standings.standings_models import CategoryBlock, StandingRow
ROOT=Path.cwd()
factory=json.loads((ROOT/"src/config/widgets.json").read_text(encoding="utf-8"))["widgets"]["standings"]
families=QFontDatabase.families()
preferred=[n for n in ("DejaVu Sans Mono","Liberation Serif","DejaVu Sans","Liberation Sans") if n in families]
family=(preferred[:3] or families[:3])[0]
print("family", family, "first families", families[:5])
widget=StandingsWidget("standings", copy.deepcopy(factory))
TOGGLES=("show_position_change","show_country_flag","show_badge","show_pit_status","show_brand_logo","show_car_number","show_laps","show_best_lap","show_last_lap","show_interval","show_delta","show_gap","show_tyre","show_energy","show_damage","show_track_limits_column","show_penalty_column")
def apply(overrides):
    config=copy.deepcopy(factory); config.update(overrides)
    config["font_size"],config["global_header_font_size"],config["category_header_font_size"],config["column_legend_font_size"],config["internal_scale"]=(25,20,18,12,1.0)
    config["font_name"]=family
    config["show_delta"]=overrides.get("show_delta",True)
    widget.update_config(config)
    v=widget.view; v.session_type="Race"; v.session_time="8:88"; v.server_time="23:59:59"; v.local_time="23:59:59"; v.grip_text="Damp"; v.track_limits_text="8x/8x"
    v.categories=[CategoryBlock(class_name="HYPERCAR",class_key="HYPERCAR",started=88,total=88,current_lap=888,total_laps_text="888",show_count=True,rows=[StandingRow(driver_name="Piloto Teste",badge="PRO")])]
    widget._layout_cache_enabled=None; widget._layout_cache_specs=None; widget._fit_width_to_columns()
apply({}); full=widget._preferred_panel_width(); print("full",full,widget.width())
for key in TOGGLES:
    if key in ("show_badge","show_interval","show_delta"): continue
    apply({key:False}); w=widget._preferred_panel_width()
    check("narrow_"+key, w<full, f"{w} vs {full}")
apply({k:False for k in TOGGLES}); narrow=widget._preferred_panel_width()
print("narrow",narrow,widget.width(),widget.minimumWidth())
check("narrow_lt_320", narrow<320, str(narrow))
check("width_eq_narrow", widget.width()==narrow, f"{widget.width()} vs {narrow}")
apply({}); check("full_again", widget._preferred_panel_width()==full, f"{widget._preferred_panel_width()} vs {full}")
raise SystemExit(1 if fails else 0)
