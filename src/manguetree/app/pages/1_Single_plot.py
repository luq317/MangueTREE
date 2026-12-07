# -*- coding: utf-8 -*-
# MangueTREE: structural analysis of mangrove forest plots.
# Copyright (c) 2026 Lucas Silva Pereira, Laiza Lacerda Motta, Tatiane Costa da Matta,
# Filipe de Oliveira Chaves, Mário Luiz Gomes Soares.
#
# This program is free software: you can redistribute it and/or modify it under the
# terms of the GNU General Public License as published by the Free Software
# Foundation, either version 3 of the License, or (at your option) any later version.
# This program is distributed in the hope that it will be useful, but WITHOUT ANY
# WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A
# PARTICULAR PURPOSE. See the GNU General Public License for more details.
# You should have received a copy of the GNU General Public License along with this
# program. If not, see <https://www.gnu.org/licenses/>.
"""
Single plot analysis (MangueTREE): structural and phytosociological parameters of
one plot. All visible text comes from the catalogs (manguetree/locales).
"""
import re
import streamlit as st
import pandas as pd

from manguetree import calc as mc
from manguetree import charts as ui
from manguetree import exportar
from manguetree import io as mio
from manguetree import nomes
from manguetree import i18n
from manguetree.i18n import t
from manguetree.validation import validate

st.set_page_config(layout="wide", page_title=t("single.page_title"), page_icon=ui.PAGE_ICON)
LANG = i18n.language_selector(st.sidebar)        # first on every page (see i18n.py)
ui.sidebar_nav(st.sidebar, tab_icons=("inicio", "estrutura", "fitossociologia", "classes_dap", "altura", "mapa", "verificacao", "exportar"))
ui.topo(t("single.title"), t("single.subtitle"))
st.markdown(t("single.intro"))

# ---------------- SIDEBAR ----------------
ui.icon_heading(st.sidebar, "configuracoes", t("sidebar.settings"))
uploaded = st.sidebar.file_uploader(t("single.upload"),
                                    type=["xlsx", "csv", "txt"], key="upload_unico")
# A workbook can hold several plots (one per sheet): the user picks the sheet.
sheet, sheet_count = 0, 1
if uploaded and uploaded.name.lower().endswith(".xlsx"):
    try:
        sheet_names = ui.sheet_names(uploaded)
    except Exception as e:
        st.error(t("single.read_error", error=str(e)))
        st.stop()
    # the template's instructions sheet is never a plot
    sheet_names = [s for s in sheet_names if not ui.is_help_sheet(s)] or sheet_names
    sheet_count = len(sheet_names)
    sheet = sheet_names[0]
    if sheet_count > 1:
        sheet = st.sidebar.selectbox(t("single.sheet"), sheet_names,
                                     key=f"sheet_unica_{uploaded.name}_{uploaded.size}")
RESOLVER = ui.sidebar_species_settings(st.sidebar)
canopy_n = ui.sidebar_canopy(st.sidebar)
delimiter = st.sidebar.text_input(t("single.delimiter"), ";", key="delim_unico")
DEFAULT_AREA = 100.0
area_parcela = st.sidebar.number_input(t("single.plot_area"), min_value=1.0,
                                       value=DEFAULT_AREA, step=10.0, key="area_unica")
# only text files need it: a workbook carries its own plot area (or is flagged by the check)
area_confirmed = False
if uploaded and uploaded.name.lower().endswith((".csv", ".txt")):
    area_confirmed = st.sidebar.checkbox(t("single.area_confirm"), key="area_ok_unica",
                                         help=t("single.area_confirm_help"))
cell_area = st.sidebar.text_input(t("single.area_cell"), "", key="cell_unica",
                                  help=t("single.area_cell_help"))
st.sidebar.divider()
st.sidebar.subheader(t("sidebar.dbh_classes"))
c1 = st.sidebar.number_input(t("sidebar.cutoff1"), value=2.5, step=0.5, key="cut1_unica")
c2 = st.sidebar.number_input(t("sidebar.cutoff2"), value=10.0, step=1.0, key="cut2_unica")
limites = tuple(sorted([c1, c2]))
if limites[0] >= limites[1]:
    st.sidebar.error(t("sidebar.cutoffs_equal"))
    st.stop()

st.sidebar.divider()
largura_classe = st.sidebar.number_input(t("single.class_width"),
                                          min_value=1.0, value=5.0, step=1.0, key="width_unica")

st.sidebar.divider()
ui.icon_heading(st.sidebar, "estilo", t("sidebar.style"))
paleta_nome = st.sidebar.selectbox(t("sidebar.palette"), list(ui.PALETAS), key="pal_unica",
                                    format_func=lambda c: ui.palette_label(c, LANG))
ui.use_palette(paleta_nome)
show_seal = ui.seal_checkbox(st.sidebar)
estilos = ui.style_controls(st.sidebar, "unica", paleta_nome, show_seal)
ui.icon_heading(st.sidebar, "exportar", t("export.batch_title"), 3)
_dpi_lote = st.sidebar.select_slider(t("export.batch_dpi"), (150, 300, 450, 600), value=300, key="dpi_lote_unica")
_slot_lote = st.sidebar.container()      # filled once the plot name (file prefix) is known



# ---------------- CARGA ----------------
if not uploaded:
    ui.icon_note(st, "enviar", t("single.upload_prompt"))
    st.stop()

area_final = area_parcela
try:
    if uploaded.name.lower().endswith((".csv", ".txt")):
        df = mio.load_csv(uploaded, delimiter)
        # A text file has no plot area: the sidebar value is used, and the data check
        # warns until the user changes it from the default.
        df.attrs["area_value"] = float(area_parcela)
        if float(area_parcela) != DEFAULT_AREA or area_confirmed:
            df.attrs["area_source"] = "user"
    else:
        df, area_enc = mio.load_excel_sheet(uploaded, sheet, cell_area, area_parcela)
        if area_enc:
            area_final = area_enc
except Exception as e:
    st.error(t("single.read_error", error=str(e)))
    st.stop()

if df is None:
    st.error(t("single.no_header", names=mio.accepted_names(), rows=mio._HEADER_SCAN_ROWS))
    st.stop()
if not mio.has_required_columns(df):
    st.error(t("single.missing_columns_detail",
               missing=", ".join(ui.label(c, LANG) for c in mio.missing_columns(df)),
               names=mio.accepted_names(mio.missing_columns(df)), rows=mio._HEADER_SCAN_ROWS))
    st.stop()

if df.empty:
    st.error(t("single.no_rows"))
    st.stop()

# Linhas sem DAP seguem para a validação (o cálculo ignora DAP ausente ou <= 0).
# The plot is named after the file, unless the workbook holds one plot per sheet. A sheet
# named "Dados"/"Data" (template), "Sheet1" or a year (one survey per sheet) names no plot.
_stem = uploaded.name.rsplit(".", 1)[0]
_ano_aba = str(sheet) if re.fullmatch(r"(19|20)\d\d", str(sheet).strip()) else ""
if sheet_count > 1 and not ui.is_generic_sheet(sheet):
    plot_name = str(sheet)
else:
    plot_name = f"{_stem} ({_ano_aba})" if _ano_aba else _stem
st.caption(t("single.plot_label", name=plot_name))
# the year typed in the summary panel belongs to the plot it was typed for: one field per
# file and sheet (deleting the key alone left the old year on screen)
import hashlib as _hl
_KANO = "ano_painel_" + _hl.md5(repr((getattr(uploaded, "file_id", uploaded.name),
                                       str(sheet))).encode()).hexdigest()[:10]
nomes.definir(_stem if _ano_aba else plot_name,
              st.session_state.get(_KANO, "").strip() or _ano_aba)     # file names: H2_2009_...
ui.batch_png_button(_slot_lote, _dpi_lote)
# the panel validates with the same choice for stems without condition as the analysis
cond_faltante = st.session_state.get("mc_unica", "exclude")
issues_unica = {"": validate(df, RESOLVER, missing_condition=cond_faltante)}
ui.validation_banner(issues_unica, LANG)
res = mc.analyze(df, area_final, RESOLVER, dbh_limits=limites, canopy_n=canopy_n,
                 plot_name=plot_name,
                 class_width=largura_classe, missing_condition=cond_faltante)
res = ui.na_unidade(res)           # heights in the unit chosen in the sidebar (m or cm)
r = res["summary"]
if r["n_stems"] == 0:              # nothing left to calculate: show why instead of empty charts
    st.error(t("single.no_valid_stems"))
    st.dataframe(ui.issues_frame_by_unit(issues_unica, None, LANG), hide_index=True, width="stretch")
    st.stop()
st.success(t("single.processed", n=r["n_stems"], rows=len(df), area=float(area_final)))

# ---------------- DASHBOARD ----------------
N = lambda value, decimals: ui.num(value, decimals, LANG)      # decimal comma in Portuguese
tabs_all = st.tabs([t("single.tab.panel"), t("single.tab.structure"), t("single.tab.phyto"), t("single.tab.classes"),
                t("single.tab.height"), t("single.tab.map"), t("tab.check"), t("single.tab.export")])
tab_panel, tabs = tabs_all[0], tabs_all[1:]

# --- PAINEL RESUMO ---
with tab_panel:
    from manguetree import dashboard as dash
    cp1, cp2, cp3 = st.columns([1, 1, 1])
    with cp1:
        tema = st.radio(t("dashboard.theme"), ("light", "dark"), horizontal=True, key="tema_painel",
                        format_func=lambda k: t(f"dashboard.theme.{k}"))
    with cp2:
        ano_p = st.text_input(t("dashboard.year"), "", key=_KANO)
    with cp3:
        dpi_p = st.select_slider(t("dashboard.dpi"), (150, 200, 300, 450, 600), value=300, key="dpi_painel")
    partes = ([t("dashboard.data_of", year=ano_p.strip())] if ano_p.strip() else []) + [
        t("dashboard.subtitle", area=N(area_final, 0), n=r["n_species_live"])]
    sub_p = " · ".join(partes)
    cores_p = ui.species_colors(res["data"]["species_label"].unique())
    st.iframe('<body style="margin:0">' + dash.panel_html(res, tema, LANG, cores_p, sub_p) + "</body>",
              height=730)      # keeps the SVG figures and the hover values
    d1, d2 = st.columns(2)
    PANEL_PNG = dash.summary_panel(res, tema, LANG, cores_p, "png", min(dpi_p, 200), sub_p)   # also goes in the PDF
    d1.download_button(t("dashboard.png"), dash.summary_panel(res, tema, LANG, cores_p, "png", dpi_p, sub_p),
                       file_name=nomes.arquivo(t("file.panel")) + ".png", mime="image/png", type="primary")
    d2.download_button(t("dashboard.pdf"), dash.summary_panel(res, tema, LANG, cores_p, "pdf", 300, sub_p),
                       file_name=nomes.arquivo(t("file.panel")) + ".pdf", mime="application/pdf")

# --- TAB 1: ESTRUTURA ---
with tabs[0]:
    ui.report_section(t("single.tab.structure"))
    L = lambda k: ui.label(k, LANG)
    st.subheader(t("single.structural"))
    # order asked by the lab: DBH, mean height, canopy, live density, live basal area;
    # every card has the same size (the SD sits on the value line, not below it)
    UN = "ha"                                   # structure is always in stems per hectare
    _dens_card = (L("density_live_ha"), N(r["density_live_ha"], 2))
    cards = ((L("mean_dbh_cm"), N(r["mean_dbh_cm"], 2)),
             (L("height_mean_m"), f"{N(r['height_mean_m'], 2)} ± {N(r['height_sd_m'], 2)}"),
             (L("canopy_height_m"), N(r["canopy_height_m"], 2)),
             _dens_card,
             (L("ba_live_ha"), N(r["ba_live_ha"], 2)),
             (L("ba_total_ha"), N(r["ba_total_ha"], 2)),
             (L("mortality_stems_pct"), N(r["mortality_stems_pct"], 2)),
             (L("mortality_ba_pct"), N(r["mortality_ba_pct"], 2)),
             (L("stems_per_tree"), N(r["stems_per_tree"], 2)),
             (L("complexity_2_5"), N(res["complexity"]["dbh_gt_2.5"]["ci"], 2)),
             (L("complexity_10"), N(res["complexity"]["dbh_gt_10"]["ci"], 2)),
             (L("n_species_live"), f"{r['n_species_live']}"))
    for linha in (cards[0:6], cards[6:12]):
        for col, (lab, val) in zip(st.columns(len(linha)), linha):
            # the live-density card carries the number of stems in the plot under its value
            sub = t("single.n_in_plot", n=int(r["n_live"])) if lab == _dens_card[0] else "\u00a0"
            col.metric(lab, val, delta=sub, delta_color="off", delta_arrow="off", border=True)
    st.caption(t("method.heights_live_only"))
    st.caption(t("method.mean_dbh"))

    st.divider()
    ui.show_jimenez(st, pd.DataFrame({"plot": [plot_name], "mean_dbh_cm": [r["mean_dbh_cm"]],
                                      "density_live_ha": [r["density_live_ha"]]}), estilos, "1_jim", LANG)

    st.divider()
    st.subheader(t("single.by_genus"))
    col_g, col_der = st.columns(2)
    d0 = res["data"]
    d0 = d0[d0["dbh"].notna() & (d0["dbh"] > 0)]
    ft = mc._ft(area_final)
    resumo_gen = []
    # genera come from the species table (via the resolver), in order of appearance
    for gen in d0["genus"].dropna().unique():
        sub = d0[d0["genus"] == gen]
        if sub.empty:
            continue
        resumo_gen.append({
            L("genus"): gen,
            (L("density_live_ha") if UN == "ha" else L("n_live")): len(sub[sub["live"]]) * (ft if UN == "ha" else 1),
            (L("density_dead_ha") if UN == "ha" else L("n_dead")): len(sub[~sub["live"]]) * (ft if UN == "ha" else 1),
            L("ba_live_ha"): sub[sub["live"]]["basal_area_m2"].sum() * ft,
            L("ba_dead_ha"): sub[~sub["live"]]["basal_area_m2"].sum() * ft,
        })
    if resumo_gen:
        tg = pd.DataFrame(resumo_gen).set_index(L("genus"))
        # contribution (%) of each genus next to each value
        cols = []
        for c_ in list(tg.columns):
            tot = tg[c_].sum()
            tg[c_ + " (%)"] = 100 * tg[c_] / tot if tot > 0 else 0.0
            cols += [c_, c_ + " (%)"]
        tg = tg[cols]
        st.dataframe(tg.style.format(lambda v: N(v, 2)), width="stretch")

    with st.expander(t("method.holdridge_title")):
        st.write(t("method.holdridge"))
        cx1, cx2 = st.columns(2)
        for col, key, lab in ((cx1, "dbh_gt_2.5", "complexity_2_5"),
                              (cx2, "dbh_gt_10", "complexity_10")):
            with col:
                st.caption(L(lab))
                cx = res["complexity"][key]
                st.table(pd.DataFrame({
                    t("home.col.column"): [t(f"complexity.{k}") for k in cx],
                    t("labels.value"): [round(v, 3) if isinstance(v, float) else v
                                        for v in cx.values()]}).set_index(t("home.col.column")))

# --- TAB 2: FITOSSOCIOLOGIA ---
with tabs[1]:
    ui.report_section(t("single.tab.phyto"))
    st.subheader(t("single.phyto_table"))
    ivi = res["importance"]
    if ivi is not None and not ivi.empty:
        st.dataframe(ui.estilo2(ui.for_display(ivi, lang=LANG), LANG),
                     width="stretch")
        if "ivi" not in ivi.columns:
            st.caption(t("method.ivi_needs_units"))
        bar = ui.barra(st)
        pct_f = bar.checkbox(t("single.as_pct"), value=False, key="pct_fito")
        fig = ui.fig_phyto_100(ivi, estilos, LANG) if pct_f else ui.fig_ivi(ivi, estilos, LANG)
        if fig:
            ui.show(st, fig, "1_1", estilos, barra=bar)
        st.caption(t("phyto.legend"))
    st.divider()
    st.subheader(t("single.ba_composition"))
    bar = ui.barra(st)
    tipo = bar.selectbox(t("single.chart_type"), ("pie", "treemap"), key="tipo_ba_unica", width=200,
                         format_func=lambda k: t(f"single.chart_type.{k}", LANG))
    fig_c = ui.fig_composicao_ba(res, estilos, tipo, LANG)
    if fig_c:
        ui.show(st, fig_c, "1_2", estilos, barra=bar)
        st.caption(t("single.note.composition"))

# --- TAB 3: CLASSES DE DAP ---
with tabs[2]:
    ui.report_section(t("single.tab.classes"))
    st.subheader(t("single.dbh_distribution"))
    st.caption(t("method.dbh_classes"))
    bar = ui.barra(st)
    metrica = bar.selectbox(t("single.metric"), ("density", "basal_area"), key="metrica_unica",
                            width=200, format_func=lambda k: t(f"metric.{k}", LANG))
    pct_c = bar.checkbox(t("single.as_pct"), value=False, key="pct_classes")
    UN_c = "ha"
    dens_cl = res["dbh_density"] if UN_c == "ha" else res["dbh_density"] * (area_final / 10000.0)
    fig_cl = ui.fig_classes_dap(dens_cl, res["dbh_ba"], estilos, metrica, LANG, pct=pct_c)
    if fig_cl is not None and UN_c == "count":
        fig_cl.update_layout(yaxis_title=ui.label("n_live", LANG))
    if fig_cl:
        ui.show(st, fig_cl, "1_3", estilos, barra=bar)
        st.caption(t("single.note.classes"))
    c1_, c2_ = st.columns(2)
    with c1_:
        st.caption(ui.label("density_ha", LANG))
        st.dataframe(ui.estilo2(ui.for_display(res["dbh_density"], lang=LANG), LANG),
                     width="stretch")
    with c2_:
        st.caption(ui.label("ba_ha", LANG))
        st.dataframe(ui.estilo2(ui.for_display(res["dbh_ba"], lang=LANG), LANG),
                     width="stretch")
    st.divider()
    fig_h = ui.fig_hist_dap(res, estilos, LANG)
    if fig_h:
        ui.show(st, fig_h, "1_4", estilos)
        st.caption(t("single.note.hist"))

    st.divider()
    st.subheader(t("single.diameter_q"))
    dist = res["diameter_dist"]
    info = res["diameter_info"]
    fig_j = ui.fig_distribuicao_diametrica(dist, estilos, LANG)
    if fig_j is not None:
        ui.show(st, fig_j, "1_5", estilos)
        cq1, cq2 = st.columns([2, 1])
        with cq1:
            st.dataframe(ui.for_display(dist, lang=LANG).style.format({
                         ui.label("midpoint_cm", LANG): "{:.2f}",
                         ui.label("density_ha", LANG): "{:.2f}",
                         ui.label("q", LANG): "{:.2f}"}, na_rep="-"),
                         width="stretch")
        with cq2:
            if info.get("q_mean") is not None:
                st.metric(t("single.q_mean"), N(info["q_mean"], 2))
            st.caption(t("method.q_note"))
    else:
        st.info(t("single.no_live_for_dist"))

# --- TAB 4: ALTURA & PERFIL ---
with tabs[3]:
    ui.report_section(t("single.tab.height"))
    st.subheader(t("single.height_dbh"))
    esp_disp = ui.ordem_especies(res["data"].loc[res["data"]["live"], "species_label"].dropna())
    bar = ui.barra(st)
    with bar.popover(t("single.regression_species"), icon=":material/filter_list:"):
        esp_sel = st.multiselect(t("single.regression_species"), esp_disp, default=esp_disp,
                                 key="esp_regressao", label_visibility="collapsed",
                                 format_func=lambda v: ui.species_name(v, LANG))
    fig_s, det = ui.fig_altura_dap(res, estilos, LANG, species=esp_sel)
    if fig_s:
        cg_, cd_ = st.columns([3, 2])
        ui.show(cg_, fig_s, "1_6", estilos, barra=bar)
        cg_.caption(t("single.note.height_dbh"))
        if det:
            with cd_:
                st.markdown("**" + t("single.regression_details") + "**")
                st.dataframe(pd.DataFrame(det), width="stretch", hide_index=True)
    else:
        st.warning(t("single.not_enough_height"))
    st.divider()
    st.subheader(t("single.vertical_profile"))
    bar = ui.barra(st)
    kind = bar.selectbox(t("single.profile_kind"), ui.PROFILE_KINDS, key="perfil_tipo", width=260,
                         format_func=lambda k: t(f"single.profile.{k}"))
    _fh = 100.0 if ui.altura_unidade() == "cm" else 1.0
    largura_h = bar.number_input(t("single.strata_width", u=ui.altura_unidade()), min_value=0.25 * _fh,
                                 value=1.0 * _fh, step=0.25 * _fh, width=170,
                                 key=f"perfil_largura_{ui.altura_unidade()}") if kind == "strata" else 1.0 * _fh
    fig_p = ui.fig_perfil_vertical(res, estilos, LANG, kind=kind, strata_width=largura_h)
    if fig_p:
        ui.show(st, fig_p, "1_7", estilos, barra=bar)
        st.caption(t("single.note.profile"))
    else:
        st.info(t("single.no_profile"))

# --- TAB 5: MAPA ---
d0 = res["data"]
with tabs[4]:
    st.subheader(t("single.location"))
    mp = d0[["lat", "lon"]].dropna() if {"lat", "lon"} <= set(d0.columns) else None
    if mp is not None and not mp.empty:
        ui.location_map(st, mp.assign(plot=str(res["plot_name"])), LANG)
    else:
        st.info(t("map.no_coordinates"))

# --- TAB 6: VERIFICAÇÃO DOS DADOS ---
with tabs[5]:
    ui.validation_panel(issues_unica, key="mc_unica", lang=LANG)

# --- TAB 7: EXPORTAÇÃO ---
with tabs[6]:
    st.subheader(t("single.export"))
    nome = res["plot_name"]
    # PDF report: prepared on click, with the charts as they are on screen
    sig = ("unica", getattr(uploaded, "file_id", uploaded.name), sheet, nome,
           round(area_final, 2), limites, largura_classe,
           ui.settings_signature(), cond_faltante, LANG, show_seal)
    from manguetree import report as rep
    _coords = mp.drop_duplicates().assign(plot=nome) if mp is not None and not mp.empty else None
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**" + t("export.pdf_title") + "**")
        ui.pdf_block(st, "unica", lambda figs: rep.single_plot_report(
            res, lang=LANG, seal=show_seal, figures=figs, panel_png=PANEL_PNG, coords=_coords),
            nomes.arquivo(t("file.report")) + ".pdf", sig)
    with c2:
        exportar.botoes(st, None, nomes.arquivo(t("file.tables")), "exp_single_all", LANG,
                        tabelas=ui.tabelas_exportacao(res, LANG),
                        titulo=t("export.all_tables"), lado_a_lado=False,
                        nota=t("export.all_tables_note"))
    with c3:
        exportar.botoes(st, ui.tabela_por_especie(res, LANG), nomes.arquivo(t("file.by_species")),
                        "exp_single_sp", LANG, titulo=t("export.by_species_csv"),
                        lado_a_lado=False)
    st.caption(t("export.single_note"))
    st.divider()
    st.subheader(t("single.loaded_data"))
    st.dataframe(ui.for_display(d0, data_table=True, lang=LANG), width="stretch")
