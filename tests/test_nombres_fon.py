import csv
from pathlib import Path

from agriprix import nombres_fon as nf

REF = Path(__file__).resolve().parent.parent / "corpus" / "nombres_a_traduire.csv"
# Écarts voulus : le fichier donne « afɔtɔ́n » pour 1000, trop proche de « afɔtɔ̀n » (15) ; on garde « akpó ».
VOULUS = {1000, 1001, 1500}


def test_generateur_suit_le_tableau():
    if not REF.exists():
        return
    for r in csv.DictReader(open(REF, encoding="utf-8")):
        if r["n"].isdigit() and int(r["n"]) not in VOULUS:
            assert nf.ecrire(int(r["n"])) == r["fon"], r["n"]


def test_akpo_et_bornes():
    assert nf.ecrire(1000) == "akpó"
    assert nf.ecrire(-1) is None
    assert nf.ecrire(10**9) is None
    assert nf.mot("virgule")
