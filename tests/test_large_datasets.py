"""Datasets without heights and with many plots (external validation, Everglades and Adyar)."""
import io
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from manguetree import calc, charts as ui, report, dashboard
from manguetree.species import SpeciesResolver, load_genus_defaults, load_species_table

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" / "manguetree" / "app"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
RES = SpeciesResolver(load_species_table(), "BR_S_SE", load_genus_defaults())


def _stems(height=None):
    return pd.DataFrame({"tree_id": [1, 2, 3, 4], "species": ["Rh", "Rh", "As", "Lg"],
                         "dbh": [5.0, 12.0, 9.0, 4.0], "height": [height] * 4,
                         "condition": ["v", "v", "v", "m"]})


def _res(height=None):
    return calc.analyze(_stems(height), 100.0, RES)


def test_live_stems_without_any_height_give_blank_heights_and_index_not_zero():
    r = _res()
    for col in ("height_mean_m", "height_sd_m", "height_min_m", "height_max_m", "canopy_height_m"):
        assert np.isnan(r["summary"][col]), col
    assert np.isnan(r["complexity"]["dbh_gt_2.5"]["ci"])
    assert np.isnan(r["complexity"]["dbh_gt_10"]["ci"])


@pytest.mark.parametrize("lang", ["pt", "en"])
def test_reports_and_dashboard_of_a_plot_without_heights(lang):
    r = _res()
    assert report.single_plot_report(r, lang=lang)
    assert dashboard.summary_panel(r, lang=lang, dpi=60)
    html = dashboard.panel_html(r, lang=lang)
    assert not __import__("re").search(r"(?<![a-z])nan(?![a-z])", html, __import__("re").I)


def _book(years):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for y in years:
            _stems().to_excel(w, sheet_name=str(y), index=False)
        _stems().assign(condition="m").to_excel(w, sheet_name="2002", index=False)  # all dead
    return buf.getvalue()


def test_temporal_page_with_several_plots_without_heights():
    at = AppTest.from_file(str(APP / "pages" / "3_Temporal.py"), default_timeout=300).run()
    at.file_uploader[0].set_value([("P1.xlsx", _book([2000, 2001]), XLSX_MIME),
                                   ("P2.xlsx", _book([2000, 2001]), XLSX_MIME)]).run()
    next(b for b in at.button if "Run" in b.label).click().run()
    assert not at.exception
    assert not at.warning
    esp = at.session_state["temp_esp"]
    assert esp["height_mean_m"].isna().all() and esp["canopy_height_m"].isna().all()
    assert at.session_state["temp_serie"]["height_mean_m"].isna().all()


@pytest.mark.parametrize("lang", ["pt", "en"])
def test_multiple_and_temporal_reports_without_heights_do_not_print_nan(lang):
    res = [_res(), _res()]
    for i, r in enumerate(res):
        r["plot_name"] = f"P{i}"
    param = pd.DataFrame([{"plot": r["plot_name"], **calc.plot_parameters(r)} for r in res])
    ivi = res[0]["importance"]
    esp = ui.dados_especies_parcelas(res, "area")
    assert report.multiple_plots_report(res, param, ivi, esp, lang=lang)
    serie = param.drop(columns="plot").assign(year=[2000, 2001])
    assert report.temporal_report(serie, None, lang=lang)


# --- many plots: charts stay readable ---------------------------------------
ESTILOS = {"paleta": ui.PALETAS["manguetree"], "height": 450, "bar_width": 0.8}
PLOTS = [f"S{i}-Q{j}" for i in range(1, 8) for j in range(1, 8)]          # 49 plots


def _esp(plots, species=("Rhizophora mangle", "Avicennia germinans")):
    rows = []
    for k, p in enumerate(plots):
        for y in (2000, 2001):
            for sp in (species if k else species[:1]):       # first plot lacks one species
                rows.append({"plot": p, "year": y, "species": sp,
                             **{m: 1.0 for m in calc.SPECIES_METRICS}})
    return pd.DataFrame(rows)


def _plot_px(fig):
    return fig.layout.height - fig.layout.margin.t - fig.layout.margin.b


def test_species_panels_of_many_plots_have_room_and_a_complete_legend():
    fig = ui.fig_species_by_plot_panels(_esp(PLOTS[:23]), ESTILOS, "live_dead_ba", "stack", lang="pt")
    dom = [fig.layout[a].domain for a in fig.layout if str(a).startswith("yaxis")]
    assert min(d[1] - d[0] for d in dom) * _plot_px(fig) >= 150          # each panel, in pixels
    tops = sorted({round(d[0], 4) for d in dom})
    gap = (tops[1] - tops[0]) - (dom[0][1] - dom[0][0])
    assert gap * _plot_px(fig) >= 70                                     # year labels + panel title
    assert fig.layout.meta["mt_min_height"] == fig.layout.height
    nomes_legenda = [t.name for t in fig.data if t.showlegend]
    assert len(nomes_legenda) == len(set(nomes_legenda)) == len({t.name for t in fig.data})


def test_species_by_plot_legend_clears_plot_names_and_axis_title():
    long = pd.DataFrame([{"plot": p, "species": s, "condition": "live", "value": 2.0}
                         for p in PLOTS for s in ("Rhizophora mangle", "Avicennia germinans")])
    fig = ui.fig_species_plots_stacked(long, ESTILOS, "x", lang="pt")
    assert fig.layout.xaxis.tickangle == -90
    abaixo = -fig.layout.legend.y * _plot_px(fig)                        # px under the axis
    assert abaixo >= max(len(p) for p in PLOTS) * 6 + 35                 # names + axis title
    assert fig.layout.margin.b >= abaixo + 2 * 18
    assert _plot_px(fig) >= 300 and fig.layout.meta["mt_min_height"] == fig.layout.height


@pytest.mark.parametrize("chart", ["line", "markers", "bar"])
def test_series_of_many_plots_lists_all_of_them_below_and_distinguishes_them(chart):
    df = pd.DataFrame([{"plot": p, "year": y, "mean_dbh_cm": 5.0} for p in PLOTS[:23] for y in (2000, 2001)])
    fig = ui.fig_series(df, ESTILOS, "mean_dbh_cm", chart=chart, lang="pt")
    assert fig.layout.legend.orientation == "h" and fig.layout.legend.y < 0
    assert fig.layout.margin.b >= -fig.layout.legend.y * _plot_px(fig) + 3 * 18
    assert _plot_px(fig) >= 300
    if chart != "bar":
        looks = {(t.marker.color or t.line.color, t.marker.symbol) for t in fig.data}
        assert len(looks) == 23


def test_jimenez_drops_point_labels_when_there_are_many_points():
    df = pd.DataFrame({"plot": PLOTS, "mean_dbh_cm": np.linspace(3, 20, 49), "density_live_ha": 3000.0})
    fig = ui.fig_jimenez(df, ESTILOS, lang="pt")
    assert all(t.mode == "markers" for t in fig.data[1:])
    assert fig.data[1].hovertext is not None
    few = ui.fig_jimenez(df.head(5), ESTILOS, lang="pt")
    assert all(t.mode == "markers+text" for t in few.data[1:])


def test_show_keeps_the_height_a_large_figure_needs():
    def page():
        import pandas as pd
        from manguetree import charts as ui
        e = {"paleta": ui.PALETAS["manguetree"], "height": 450}
        df = pd.DataFrame([{"plot": f"P{i}", "year": y, "mean_dbh_cm": 5.0}
                           for i in range(23) for y in (2000, 2001)])
        import streamlit as st
        a = ui.show(st, ui.fig_series(df, e, "mean_dbh_cm"), "a", e)
        b = ui.show(st, ui.fig_series(df, e, "mean_dbh_cm"), "b", e, comum={"h": 450}, gid="b")
        c = ui.show(st, ui.fig_series(df, e, "mean_dbh_cm"), "c", e, comum={"h": 700}, gid="c")
        st.session_state["h"] = (a.layout.height, b.layout.height, c.layout.height,
                                 a.layout.meta["mt_min_height"])
    at = AppTest.from_function(page, default_timeout=120).run()
    assert not at.exception
    a, b, c, need = at.session_state["h"]
    assert need > 450 and a == need and b == need and c == 700       # a chosen height wins


# --- ZIP name and tab icons ---------------------------------------------------
def test_zip_name_carries_the_tab_name():
    import shutil, subprocess, json
    if not shutil.which("node"):
        pytest.skip("node not installed")
    fn = ui._ZIP_JS[ui._ZIP_JS.index("function slug("):ui._ZIP_JS.index("async function png(")]
    js = fn + 'console.log(JSON.stringify([zipName("P1_Figuras.zip","Espécies / parcela"),zipName("P1_Figuras.zip","")]))'
    out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
    assert out == ["P1_Figuras_Especies-parcela.zip", "P1_Figuras.zip"]
    assert "a.download=zipName(ZIPNAME," in ui._ZIP_JS


def test_tab_icons_also_work_on_older_streamlit_tabs():
    from manguetree import icons
    css = icons.css(tab_icons=("mapa", "exportar"), subtab_icons=("mapa",))
    assert '[data-testid="stTab"][data-key="1"] p::before' in css                      # current
    assert '[data-baseweb="tab-list"] button[data-testid="stTab"]:nth-of-type(2) p::before' in css


def test_temporal_species_chart_opens_stacked():
    at = AppTest.from_file(str(APP / "pages" / "3_Temporal.py"), default_timeout=300).run()
    at.file_uploader[0].set_value([("P1.xlsx", _book([2000, 2001]), XLSX_MIME)]).run()
    next(b for b in at.button if "Run" in b.label).click().run()
    assert at.selectbox(key="tipo_esp_temp").value == "stack"


def test_species_by_plot_names_the_species_even_when_there_is_only_one():
    long = pd.DataFrame([{"plot": p, "species": "Rhizophora stylosa", "condition": "live", "value": 2.0}
                         for p in PLOTS[:3]])
    assert ui.fig_species_plots_stacked(long, ESTILOS, "x", lang="pt").layout.showlegend is True
