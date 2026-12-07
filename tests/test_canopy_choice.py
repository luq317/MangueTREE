"""Choice of how many of the tallest live trees make the canopy height (10 or 3)."""
import io
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from manguetree import calc as mc, charts as ui, io as mio
from manguetree.species import SpeciesResolver, load_genus_defaults, load_species_table

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" / "manguetree" / "app"
DATA = ROOT / "data" / "guaratiba_T2_2009.xlsx"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
LABEL = "Tallest trees in canopy height"


def _analyze(**kw):
    df, area = mio.load_excel_sheet(str(DATA), "F2", "", 100.0)
    resolver = SpeciesResolver(load_species_table(), "BR_S_SE", load_genus_defaults())
    return mc.analyze(df, area, resolver, **kw)


def _tallest_mean(res, n):
    d = res["data"]
    return d[d["live"] & (d["dbh"] > 0)]["height"].dropna().nlargest(n).mean()


def test_result_records_the_choice():
    assert _analyze()["canopy_n"] == 10
    assert _analyze(canopy_n=3)["canopy_n"] == 3


def test_species_canopy_height_follows_the_choice():
    res = _analyze(canopy_n=3)
    d = res["data"]
    sp = mc.species_parameters(res).set_index("species")
    for name, sub in d[d["live"] & (d["dbh"] > 0)].groupby("species_label"):
        expected = sub["height"].dropna().nlargest(3).mean()
        assert sp.loc[name, "canopy_height_m"] == pytest.approx(expected)


def test_single_plot_summary_export_states_the_choice():
    table = ui.resumo_para_df(_analyze(canopy_n=3), "en")
    row = table[table.iloc[:, 0] == LABEL]
    assert len(row) == 1 and int(float(row.iloc[0, 1])) == 3


def _page(page, data_file="guaratiba_T2_2009.xlsx"):
    at = AppTest.from_file(str(APP / "pages" / page), default_timeout=300).run()
    at.file_uploader[0].set_value((data_file, (ROOT / "data" / data_file).read_bytes(), XLSX_MIME))
    return at.run()


def _box(at):
    return next(s for s in at.sidebar.selectbox if s.label == LABEL)


@pytest.mark.parametrize("page", ["1_Single_plot.py", "2_Multiple_plots.py", "3_Temporal.py"])
def test_pages_offer_10_and_3_with_10_as_default(page):
    data = "guaratiba_H2_2003_2025.xlsx" if page.startswith("3") else "guaratiba_T2_2009.xlsx"
    box = _box(_page(page, data))
    assert box.options == ["10", "3"]
    assert box.value == 10


def test_multiple_plots_recomputes_when_the_choice_changes():
    at = _page("2_Multiple_plots.py")
    next(b for b in at.button if "Run" in b.label).click().run()
    _box(at).select(3).run()
    assert not at.exception
    res = at.session_state["multi_resultados"][0]
    assert res["canopy_n"] == 3
    assert res["summary"]["canopy_height_m"] == pytest.approx(_tallest_mean(res, 3))


def test_temporal_series_follows_the_choice():
    at = _page("3_Temporal.py", "guaratiba_H2_2003_2025.xlsx")
    next(b for b in at.button if "Run" in b.label).click().run()
    before = at.session_state["temp_serie"]["canopy_height_m"].sum()
    _box(at).select(3).run()
    assert not at.exception
    serie = at.session_state["temp_serie"]
    assert set(serie["canopy_n"]) == {3}
    assert serie["canopy_height_m"].sum() > before
    assert "canopy_n" not in mc.metric_columns(serie)
