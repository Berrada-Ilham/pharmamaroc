"""
Rapport de DÉRIVE DES DONNÉES avec Evidently.

Question : les recherches des vrais utilisateurs ressemblent-elles encore à celles sur
lesquelles le moteur a été validé (jeu de test) ? Si non (dérive), les métriques de
validation ne sont plus garanties : il faut enrichir le jeu de test et réévaluer.

Usage (à la racine, environnement activé) :
    python monitoring/drift_report.py
Sorties :
    monitoring/rapports/derive_AAAAMMJJ_HHMM.html   rapport visuel (à ouvrir dans le navigateur)
    monitoring/rapports/derive_derniere.json         résumé (dérive oui/non)
Code de sortie 2 si une dérive est détectée (utilisable par un pipeline automatique).
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
import pandas as pd  # noqa: E402

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))
from monitoring_features import caracteristiques_requete  # noqa: E402

COLONNES = ["longueur", "nb_mots", "langue", "avec_dosage", "avec_chiffre",
            "top1_famille_forme", "top1_type"]
SEUIL_PART_DERIVE = 0.5   # dérive globale si au moins la moitié des colonnes dérivent
MIN_REQUETES = 30


def reference() -> pd.DataFrame:
    """Caractéristiques du jeu de test, avec le 1er résultat du modèle champion."""
    import mlflow.pyfunc
    modele = mlflow.pyfunc.load_model(str(RACINE / "models" / "champion"))
    req = pd.read_csv(RACINE / "data" / "eval" / "requetes_test.csv")["requete"].tolist()
    res = modele.predict(pd.DataFrame({"requete": req}), params={"k": 1})
    top1 = {r["requete"]: r for _, r in res.iterrows()}
    return pd.DataFrame([caracteristiques_requete(q, top1.get(q)) for q in req])


def main() -> int:
    journal = Path(os.getenv("FEEDBACK_DIR", RACINE / "data" / "feedback")) / "requetes.csv"
    if not journal.exists():
        print(f"Aucun journal de recherches ({journal}). Lancez l'API et faites des recherches,"
              " ou : python monitoring/simulate_traffic.py")
        return 1
    courant = pd.read_csv(journal)
    if len(courant) < MIN_REQUETES:
        print(f"Seulement {len(courant)} recherches journalisées : il en faut au moins {MIN_REQUETES}.")
        return 1
    ref = reference()

    from evidently import Dataset, DataDefinition, Report
    from evidently.presets import DataDriftPreset
    definition = DataDefinition(numerical_columns=["longueur", "nb_mots"],
                                categorical_columns=["langue", "avec_dosage", "avec_chiffre",
                                                     "top1_famille_forme", "top1_type"])
    ds_ref = Dataset.from_pandas(ref[COLONNES], data_definition=definition)
    ds_cur = Dataset.from_pandas(courant[COLONNES], data_definition=definition)
    resultat = Report([DataDriftPreset(drift_share=SEUIL_PART_DERIVE)]).run(ds_cur, ds_ref)

    sortie = RACINE / "monitoring" / "rapports"
    sortie.mkdir(parents=True, exist_ok=True)
    html = sortie / f"derive_{datetime.now():%Y%m%d_%H%M}.html"
    resultat.save_html(str(html))

    # Lecture du résumé : nombre de colonnes en dérive
    d = resultat.dict()
    nb_derive, part = None, None
    for m in d.get("metrics", []):
        v = m.get("value")
        if isinstance(v, dict) and "count" in v and "share" in v:
            nb_derive, part = v["count"], v["share"]
            break
    derive = part is not None and part >= SEUIL_PART_DERIVE
    resume = {
        "date": datetime.now().isoformat(timespec="seconds"), "nb_requetes_courantes": len(courant),
        "nb_requetes_reference": len(ref), "colonnes_en_derive": nb_derive, "part_en_derive": part,
        "derive_detectee": bool(derive), "rapport": html.name,
        "langue_arabe_reference": round(float((ref["langue"] == "arabe").mean()), 3),
        "langue_arabe_courant": round(float((courant["langue"] == "arabe").mean()), 3),
        "longueur_moyenne_reference": round(float(ref["longueur"].mean()), 1),
        "longueur_moyenne_courant": round(float(courant["longueur"].mean()), 1),
    }
    (sortie / "derive_derniere.json").write_text(json.dumps(resume, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
    print(json.dumps(resume, indent=2, ensure_ascii=False))
    print(f"\nRapport : {html}")
    if derive:
        print("⚠️  DÉRIVE DÉTECTÉE : les recherches des utilisateurs ont changé. Action recommandée :"
              " ajouter des requêtes représentatives au jeu de test, puis `dvc repro`.")
        return 2
    print("✅ Pas de dérive significative.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
