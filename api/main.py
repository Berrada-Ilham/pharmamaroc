"""
PharmaMaroc - API REST (phase 4).

Le site web et l'application mobile n'accèdent jamais directement aux données ni au modèle :
ils passent par cette API.

Lancement local (à la racine du projet) :
    uvicorn api.main:app --reload
Documentation interactive : http://127.0.0.1:8000/docs

Variables d'environnement :
    MODEL_URI   modèle MLflow à charger (défaut : models/champion,
                ou "models:/pharmamaroc-recherche@champion" pour lire le registre)
    DATA_DIR    dossier des données nettoyées (défaut : data/processed)
    FEEDBACK_DIR dossier où enregistrer les 👍/👎 (défaut : data/feedback)
"""
from __future__ import annotations

import csv
import json
import os
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))

from api.schemas import (Equivalent, Etablissement, Feedback, Medicament,  # noqa: E402
                         ReponseEquivalents, ReponseEtablissements, ReponseRecherche,
                         ResultatRecherche, Sante)

MODEL_URI = os.getenv("MODEL_URI", str(RACINE / "models" / "champion"))
DATA_DIR = Path(os.getenv("DATA_DIR", RACINE / "data" / "processed"))
FEEDBACK_DIR = Path(os.getenv("FEEDBACK_DIR", RACINE / "data" / "feedback"))

ETAT: dict = {}


def _propre(v):
    """NaN / NA -> None, pour un JSON valide."""
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v


def _medicament(r: pd.Series) -> dict:
    return {
        "code": str(r["code"]), "nom": r["nom"], "dci": _propre(r.get("dci")),
        "dosage": _propre(r.get("dosage_norm")) or None, "unite": _propre(r.get("unite_norm")) or None,
        "forme": _propre(r.get("forme")), "type": _propre(r.get("type_libelle")),
        "ppv": None if r.get("ppv_manquant", False) else _propre(r.get("ppv")),
        "ph": None if r.get("ph_manquant", False) else _propre(r.get("ph")),
        "presentation": _propre(r.get("presentation")),
        "taux_remboursement": int(r["taux_remb"]) if _propre(r.get("taux_remb")) is not None else None,
        "conditionnement": (_propre(r.get("type_unite")) or "").lower() or None,
    }


def _infos_modele(uri: str) -> dict:
    fichier = Path(uri) / "champion.json"
    if fichier.exists():
        return json.loads(fichier.read_text(encoding="utf-8"))
    return {"uri": uri}


@asynccontextmanager
async def lifespan(app: FastAPI):
    import mlflow.pyfunc
    if MODEL_URI.startswith("models:/"):
        import mlflow
        mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI",
                                          f"sqlite:///{(RACINE / 'mlflow.db').as_posix()}"))
    ETAT["modele"] = mlflow.pyfunc.load_model(MODEL_URI)
    ETAT["infos_modele"] = _infos_modele(MODEL_URI)
    med = pd.read_parquet(DATA_DIR / "medicaments.parquet")
    med["code"] = med["code"].astype(str)
    ETAT["med"] = med
    ETAT["med_par_code"] = med.set_index("code", drop=False)
    ETAT["taille_groupe"] = med[med["dosage_connu"]].groupby("cle_equivalence")["nom"].size()
    ETAT["etab"] = pd.read_parquet(DATA_DIR / "etablissements.parquet")
    FEEDBACK_DIR.mkdir(parents=True, exist_ok=True)
    yield
    ETAT.clear()


app = FastAPI(
    title="PharmaMaroc API",
    description="Recherche intelligente de médicaments, équivalents génériques et établissements "
                "de santé publics au Maroc (données data.gov.ma).",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# Site web (interface utilisateur) servi par la même application
WEB_DIR = RACINE / "web"
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.get("/", include_in_schema=False)
def accueil():
    return FileResponse(WEB_DIR / "index.html")


# Métriques Prometheus (latence, nombre de requêtes…) exposées sur /metrics
try:
    from prometheus_fastapi_instrumentator import Instrumentator
    Instrumentator().instrument(app).expose(app, include_in_schema=False)
except ImportError:  # optionnel en local
    pass


# ---------------------------------------------------------------------------
@app.get("/health", response_model=Sante, tags=["Supervision"])
def sante():
    """Vérifie que l'API, le modèle et les données sont chargés."""
    return Sante(statut="ok", modele=ETAT["infos_modele"], nb_medicaments=len(ETAT["med"]),
                 nb_etablissements=len(ETAT["etab"]))


@app.get("/search", response_model=ReponseRecherche, tags=["Médicaments"])
def rechercher(q: str = Query(..., min_length=1, max_length=100,
                              description="Nom, molécule ou nom + dosage. Fautes et arabe acceptés.",
                              examples=["doliprane 1000"]),
               k: int = Query(10, ge=1, le=50)):
    """Recherche intelligente : tolère les fautes de frappe, l'écriture arabe et lit le dosage."""
    res = ETAT["modele"].predict(pd.DataFrame({"requete": [q]}), params={"k": k}).head(k)
    med = ETAT["med_par_code"]
    sorties = []
    for _, r in res.iterrows():
        ligne = med.loc[str(r["code"])]
        if isinstance(ligne, pd.DataFrame):
            ligne = ligne.iloc[0]
        n = int(ETAT["taille_groupe"].get(ligne["cle_equivalence"], 1)) if ligne["dosage_connu"] else 1
        sorties.append(ResultatRecherche(**_medicament(ligne), rang=int(r["rang"]),
                                         nb_equivalents=max(n - 1, 0)))
    return ReponseRecherche(requete=q, nb_resultats=len(sorties), resultats=sorties,
                            modele_version=str(ETAT["infos_modele"].get("version", "?")))


def _produit(code: str) -> pd.Series:
    try:
        ligne = ETAT["med_par_code"].loc[code]
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Médicament {code} introuvable")
    return ligne.iloc[0] if isinstance(ligne, pd.DataFrame) else ligne


@app.get("/medicaments/{code}", response_model=Medicament, tags=["Médicaments"])
def fiche_medicament(code: str):
    """Fiche complète d'un médicament."""
    return Medicament(**_medicament(_produit(code)))


@app.get("/medicaments/{code}/equivalents", response_model=ReponseEquivalents, tags=["Médicaments"])
def equivalents(code: str):
    """Produits strictement équivalents (même molécule, dosage et forme), du moins cher au plus cher.
    L'économie n'est calculée qu'entre conditionnements de même nature (prix par comprimé, par gélule…)."""
    p = _produit(code)
    med = ETAT["med"]
    groupe = med[med["cle_equivalence"] == p["cle_equivalence"]] if p["dosage_connu"] else med[med["code"] == code]
    groupe = groupe.sort_values(["ppv_manquant", "ppv_unitaire", "ppv"], na_position="last")

    ref_unit = p["ppv_unitaire"] if _propre(p["ppv_unitaire"]) is not None else None
    liste = []
    for _, r in groupe.iterrows():
        e = Equivalent(**_medicament(r), ppv_unitaire=_propre(r["ppv_unitaire"]),
                       est_le_produit_demande=(str(r["code"]) == code))
        if (ref_unit and e.ppv_unitaire is not None and r["type_unite"] == p["type_unite"]
                and not e.est_le_produit_demande):
            e.economie_par_unite = round(ref_unit - e.ppv_unitaire, 3)
            e.economie_pct = round(100 * e.economie_par_unite / ref_unit, 1)
        liste.append(e)

    moins_cher = next((e for e in liste if e.ppv_unitaire is not None
                       and e.economie_par_unite is not None and e.economie_par_unite > 0), None)
    return ReponseEquivalents(produit=Medicament(**_medicament(p)), nb_equivalents=len(liste) - 1,
                              equivalents=liste, moins_cher=moins_cher)


@app.get("/etablissements", response_model=ReponseEtablissements, tags=["Établissements"])
def etablissements(region: str | None = None, delegation: str | None = None,
                   commune: str | None = None,
                   type: str | None = Query(None, description="Hôpital ou Soins de santé primaire"),
                   q: str | None = Query(None, description="Texte libre dans le nom"),
                   limit: int = Query(50, ge=1, le=500)):
    """Hôpitaux et centres de santé publics, filtrables par région, délégation, commune et type."""
    d = ETAT["etab"]
    for col, val in [("region", region), ("delegation", delegation), ("commune_nom", commune),
                     ("type_etablissement", type)]:
        if val:
            d = d[d[col].str.contains(val, case=False, na=False, regex=False)]
    if q:
        d = d[d["nom"].str.contains(q, case=False, na=False, regex=False)]
    items = [Etablissement(nom=r["nom"], type_etablissement=r["type_etablissement"],
                           categorie=r["categorie"], categorie_libelle=r["categorie_libelle"],
                           region=r["region"], delegation=r["delegation"], commune=r["commune_nom"])
             for _, r in d.head(limit).iterrows()]
    return ReponseEtablissements(nb_resultats=len(d), etablissements=items)


@app.get("/regions", response_model=list[str], tags=["Établissements"])
def regions():
    return sorted(ETAT["etab"]["region"].dropna().unique().tolist())


@app.post("/feedback", status_code=201, tags=["Boucle de retour"])
def feedback(f: Feedback):
    """Enregistre un 👍/👎 sur un résultat. Ces retours enrichiront le jeu de test (MLOps)."""
    _produit(f.code)  # 404 si le code n'existe pas
    fichier = FEEDBACK_DIR / "feedback.csv"
    nouveau = not fichier.exists()
    with fichier.open("a", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if nouveau:
            w.writerow(["horodatage", "requete", "code", "utile", "modele_version"])
        w.writerow([datetime.now(timezone.utc).isoformat(), f.requete, f.code, f.utile,
                    ETAT["infos_modele"].get("version", "?")])
    return {"statut": "enregistré"}
