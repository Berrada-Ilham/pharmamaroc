"""
Étape 3 du pipeline : évalue les moteurs de recherche, les enregistre dans MLflow,
inscrit le meilleur au registre et le promeut "champion" SEULEMENT s'il fait au moins
aussi bien que le champion actuel (stratégie champion / challenger).

Sorties : metrics/search.json (lu par DVC et par le contrôle qualité)
"""
import hashlib
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
import mlflow  # noqa: E402
import pandas as pd  # noqa: E402
import yaml  # noqa: E402
from mlflow import MlflowClient  # noqa: E402
from mlflow.models import infer_signature  # noqa: E402

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))
import search as S  # noqa: E402
from search_model import ModeleRecherche  # noqa: E402

NOM_MODELE = "pharmamaroc-recherche"
CORPUS = RACINE / "data" / "processed" / "corpus_recherche.parquet"
EVAL = RACINE / "data" / "eval" / "requetes_test.csv"
SORTIE = RACINE / "metrics" / "search.json"


def main():
    params = yaml.safe_load((RACINE / "params.yaml").read_text(encoding="utf-8"))
    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI",
                                      f"sqlite:///{(RACINE / 'mlflow.db').as_posix()}"))
    if mlflow.get_experiment_by_name("pharmamaroc-recherche") is None:
        mlflow.create_experiment("pharmamaroc-recherche", artifact_location=(RACINE / "mlruns").as_uri())
    mlflow.set_experiment("pharmamaroc-recherche")

    corpus = pd.read_parquet(CORPUS)
    requetes = pd.read_csv(EVAL)
    md5 = hashlib.md5(EVAL.read_bytes()).hexdigest()
    origine = "github-actions" if os.getenv("GITHUB_ACTIONS") else "local"

    resultats = {}
    for nom in params["moteurs_compares"]:
        cfg = params.get(nom, {}) or {}
        moteur = S.MOTEURS[nom](**cfg)
        with mlflow.start_run(run_name=nom) as run:
            moteur.fit(corpus)
            res = S.evaluer(moteur, requetes)
            m = S.metriques(res)
            par_cat = res.groupby("categorie")["rang"].apply(lambda r: float((r <= 5).mean())).to_dict()
            mlflow.log_params({"moteur": nom, **moteur.params, "eval_set_md5": md5,
                               "taille_corpus": len(corpus), "nb_requetes": len(requetes)})
            mlflow.log_metrics({**m, **{f"recall_at_5_{c}": v for c, v in par_cat.items()}})
            mlflow.set_tags({"phase": "pipeline", "origine": origine,
                             "commit": os.getenv("GITHUB_SHA", "local")[:8]})
            resultats[nom] = {"run_id": run.info.run_id, "config": cfg, **m,
                              "recall_at_5_par_categorie": par_cat}
        print(f"{nom:8s} Recall@5={m['recall_at_5']:.3f}  MRR={m['mrr_at_10']:.3f}")

    challenger = max(resultats, key=lambda n: (resultats[n]["mrr_at_10"], resultats[n]["recall_at_5"]))
    r = resultats[challenger]
    config = {"moteur": challenger, "k": 10, **r["config"]}

    # Enregistrement du challenger au registre
    exemple = pd.DataFrame({"requete": ["doliprane 1000", "دوليبران"]})
    test = ModeleRecherche()
    test.load_context(SimpleNamespace(artifacts={"corpus": str(CORPUS)}, model_config=dict(config)))
    signature = infer_signature(exemple, test.predict(None, exemple), params={"k": 10})
    with mlflow.start_run(run_id=r["run_id"]):
        info = mlflow.pyfunc.log_model(
            name="modele_recherche", python_model=str(RACINE / "src" / "search_model.py"),
            model_config=config, artifacts={"corpus": str(CORPUS)},
            code_paths=[str(RACINE / "src" / f) for f in ["search.py", "data_prep.py"]],
            signature=signature, input_example=exemple,
            pip_requirements=["pandas", "pyarrow", "numpy", "scikit-learn", "rapidfuzz"],
            registered_model_name=NOM_MODELE)
    client = MlflowClient()
    version = info.registered_model_version

    # Champion / challenger : on ne promeut que si le nouveau est au moins aussi bon
    try:
        actuel = client.get_model_version_by_alias(NOM_MODELE, "champion")
        mrr_actuel = client.get_run(actuel.run_id).data.metrics.get("mrr_at_10", 0)
    except Exception:
        actuel, mrr_actuel = None, -1
    promu = r["mrr_at_10"] >= mrr_actuel
    if promu:
        client.set_registered_model_alias(NOM_MODELE, "champion", version)
        print(f"Version {version} ({challenger}) promue 'champion' (MRR {r['mrr_at_10']:.3f} >= {mrr_actuel:.3f})")
    else:
        client.set_registered_model_alias(NOM_MODELE, "challenger", version)
        print(f"Version {version} gardée en 'challenger' : moins bonne que le champion v{actuel.version}")

    SORTIE.parent.mkdir(exist_ok=True)
    SORTIE.write_text(json.dumps({
        "champion": challenger, "version": int(version), "promu": promu,
        "recall_at_1": r["recall_at_1"], "recall_at_5": r["recall_at_5"], "mrr_at_10": r["mrr_at_10"],
        "latence_p95_ms": r["latence_p95_ms"],
        "recall_at_5_arabe": r["recall_at_5_par_categorie"].get("arabe", 0.0),
        "comparaison": {n: {k: round(v[k], 4) for k in ("recall_at_5", "mrr_at_10", "latence_p95_ms")}
                        for n, v in resultats.items()},
    }, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
