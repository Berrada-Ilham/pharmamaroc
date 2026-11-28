"""Tests automatiques de l'API (lancés par GitHub Actions à chaque modification).

Usage : python -m pytest -q
"""
import pytest
from fastapi.testclient import TestClient

from api.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:  # "with" déclenche le chargement du modèle et des données
        yield c


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    corps = r.json()
    assert corps["statut"] == "ok"
    assert corps["nb_medicaments"] > 5000
    assert corps["nb_etablissements"] > 3000


@pytest.mark.parametrize("requete,attendu", [
    ("doliprane", "DOLIPRANE"),
    ("dolipran", "DOLIPRANE"),          # faute phonétique
    ("ogmentin", "AUGMENTIN"),          # faute phonétique
    ("دوليبران", "DOLIPRANE"),           # écriture arabe
])
def test_search_trouve_le_bon_medicament(client, requete, attendu):
    r = client.get("/search", params={"q": requete, "k": 5})
    assert r.status_code == 200
    noms = [x["nom"] for x in r.json()["resultats"]]
    assert any(n.startswith(attendu) for n in noms), noms


def test_search_respecte_le_dosage(client):
    r = client.get("/search", params={"q": "doliprane 1000", "k": 3})
    premier = r.json()["resultats"][0]
    assert premier["nom"] == "DOLIPRANE"
    assert (premier["dosage"], premier["unite"]) == ("1", "G")


def test_search_contient_avertissement(client):
    r = client.get("/search", params={"q": "augmentin"})
    assert "médecin ou pharmacien" in r.json()["avertissement"]


def test_search_requete_vide_refusee(client):
    assert client.get("/search", params={"q": ""}).status_code == 422


def test_equivalents_omeprazole(client):
    code = client.get("/search", params={"q": "mopral 20", "k": 1}).json()["resultats"][0]["code"]
    r = client.get(f"/medicaments/{code}/equivalents")
    assert r.status_code == 200
    corps = r.json()
    assert corps["nb_equivalents"] >= 5
    assert corps["regle"].startswith("Même molécule")
    # tous les équivalents ont exactement la même molécule et la même forme
    assert {e["dci"] for e in corps["equivalents"]} == {corps["produit"]["dci"]}
    assert {e["forme"] for e in corps["equivalents"]} == {corps["produit"]["forme"]}
    assert corps["moins_cher"]["economie_par_unite"] > 0


def test_medicament_inconnu_404(client):
    assert client.get("/medicaments/CODE_INEXISTANT").status_code == 404


def test_etablissements_filtre_region(client):
    r = client.get("/etablissements", params={"region": "Rabat", "type": "Hôpital", "limit": 5})
    assert r.status_code == 200
    corps = r.json()
    assert corps["nb_resultats"] > 0
    assert all("Rabat" in e["region"] and e["type_etablissement"] == "Hôpital"
               for e in corps["etablissements"])


def test_feedback(client, tmp_path, monkeypatch):
    import api.main as m
    monkeypatch.setattr(m, "FEEDBACK_DIR", tmp_path)
    code = client.get("/search", params={"q": "tahor", "k": 1}).json()["resultats"][0]["code"]
    r = client.post("/feedback", json={"requete": "tahor", "code": code, "utile": True})
    assert r.status_code == 201
    assert (tmp_path / "feedback.csv").read_text(encoding="utf-8").count("\n") == 2


def test_search_respecte_k(client):
    assert len(client.get("/search", params={"q": "paracetamol", "k": 3}).json()["resultats"]) == 3


def test_site_web_servi(client):
    r = client.get("/")
    assert r.status_code == 200 and "PharmaMaroc" in r.text
    assert client.get("/static/app.js").status_code == 200


def test_metriques_prometheus(client):
    client.get("/search", params={"q": "doliprane"})
    texte = client.get("/metrics").text
    assert "pharmamaroc_recherches_total" in texte
    assert "pharmamaroc_modele_info" in texte
