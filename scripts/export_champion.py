"""
Copie le modèle "champion" du registre MLflow dans models/champion/.

Pourquoi : le conteneur Docker de l'API ne doit pas dépendre de la base MLflow de ton PC.
On "fige" donc la version champion dans un dossier, qui est copié dans l'image Docker.
C'est l'étape de PROMOTION : registre MLflow -> artefact déployable.

Usage (à la racine du projet, environnement activé) :
    python scripts/export_champion.py
"""
import json
import shutil
from pathlib import Path

import mlflow
from mlflow import MlflowClient

RACINE = Path(__file__).resolve().parents[1]
NOM_MODELE = "pharmamaroc-recherche"
DEST = RACINE / "models" / "champion"


def main():
    mlflow.set_tracking_uri(f"sqlite:///{(RACINE / 'mlflow.db').as_posix()}")
    client = MlflowClient()
    version = client.get_model_version_by_alias(NOM_MODELE, "champion")
    run = client.get_run(version.run_id)

    if DEST.exists():
        shutil.rmtree(DEST)
    DEST.parent.mkdir(parents=True, exist_ok=True)
    mlflow.artifacts.download_artifacts(artifact_uri=f"models:/{NOM_MODELE}@champion",
                                        dst_path=str(DEST))

    infos = {
        "nom": NOM_MODELE, "version": version.version, "alias": "champion",
        "run_id": version.run_id, "moteur": run.data.params.get("moteur"),
        "eval_set_md5": run.data.params.get("eval_set_md5"),
        "metriques": {k: round(v, 4) for k, v in run.data.metrics.items()
                      if k in ("recall_at_1", "recall_at_5", "mrr_at_10", "latence_p95_ms")},
    }
    (DEST / "champion.json").write_text(json.dumps(infos, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Champion v{version.version} ({infos['moteur']}) exporté dans {DEST}")
    print(json.dumps(infos["metriques"], indent=2))


if __name__ == "__main__":
    main()
