from agriprix import chemins


def test_racine_a_plat(tmp_path):
    (tmp_path / "public").mkdir()
    (tmp_path / "agriprix").mkdir()
    f = tmp_path / "agriprix" / "x.py"
    f.write_text("")
    assert chemins.trouver_racine(f) == tmp_path.resolve()


def test_racine_disposition_equipe(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "src" / "agriprix").mkdir(parents=True)
    f = tmp_path / "src" / "agriprix" / "x.py"
    f.write_text("")
    assert chemins.trouver_racine(f) == tmp_path.resolve()


def test_racine_par_defaut_contient_les_ressources_du_projet():
    assert (chemins.RACINE / "public").is_dir() or (chemins.RACINE / "data").is_dir()
