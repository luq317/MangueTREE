"""One fixed, distinct colour per species in every chart and report."""
from manguetree import calc, charts as ui
from manguetree.reports import theme
from manguetree.species import load_species_table

VALIDATION_SPECIES = [
    "Rhizophora apiculata", "Rhizophora mucronata", "Rhizophora stylosa", "Avicennia marina",
    "Avicennia alba", "Avicennia officinalis", "Bruguiera gymnorrhiza", "Bruguiera cylindrica",
    "Bruguiera sexangula", "Ceriops tagal", "Excoecaria agallocha", "Xylocarpus granatum",
    "Xylocarpus moluccensis", "Lumnitzera littorea", "Lumnitzera racemosa", "Aegiceras corniculatum",
    "Intsia bijuga", "Schinus terebinthifolius", "Myrsine cubana", "Ficus sp.", "Persea borbonia",
    "Annona glabra", "Baccharis sp.", "Sideroxylon foetidissimum"]
# the validation species are now in the built-in table; keep each name once
ALL = list(dict.fromkeys(list(load_species_table()["scientific_name"]) + VALIDATION_SPECIES))


def test_every_species_has_its_own_colour():
    colours = [calc.species_color(s) for s in ALL]
    assert len(set(colours)) == len(ALL) == 34
    assert calc.species_color("Rhizophora mangle") == "#2CA02C"
    assert calc.species_color("Laguncularia racemosa") == "#FF7F0E"
    assert calc.species_color("Avicennia schaueriana") == "#8C564B"


def test_charts_and_pdf_use_the_same_colour():
    for s in ALL:
        assert theme.species_color(s) == calc.species_color(s), s
        assert ui.species_colors([s])[s] == calc.species_color(s), s
