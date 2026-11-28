# PharmaMaroc

Application web et mobile qui aide à trouver les médicaments génériques équivalents,
à comparer leurs prix et à localiser les établissements de santé publics au Maroc.
Données : data.gov.ma (référentiel des médicaments CNOPS, hôpitaux 2022, établissements de soins de santé primaire 2022).

> Information uniquement. Ne changez jamais de traitement sans l'avis de votre médecin ou pharmacien.

## Structure
```
pharmamaroc/
├── data/raw/                  fichiers originaux data.gov.ma (ne pas modifier)
├── data/processed/            données nettoyées (générées par 01_eda)
├── data/eval/requetes_test.csv  232 requêtes de test du moteur (versionné)
├── notebooks/01_eda.ipynb     phase 1 : exploration et nettoyage
├── notebooks/02_search.ipynb  phase 3 : moteurs de recherche + MLflow
├── src/data_prep.py           nettoyage (réutilisé par le pipeline)
├── src/search.py              5 moteurs de recherche + évaluation
├── src/search_model.py        modèle MLflow pyfunc ("modèle à partir du code")
├── models/champion/           modèle champion exporté du registre MLflow (copié dans Docker)
├── web/                       site web (servi par l'API sur http://127.0.0.1:8000)
├── api/main.py                API FastAPI (phase 4)
├── api/schemas.py             formats des réponses
├── tests/test_api.py          tests automatiques de l'API
├── scripts/                   génération des notebooks, du jeu de test, export du champion
├── Dockerfile, docker-compose.yml, requirements-api.txt
```

## Commandes utiles (à la racine, environnement activé)
| But | Commande |
|---|---|
| Installer | `pip install -r requirements.txt` |
| Notebooks | `jupyter notebook` (01_eda puis 02_search, "Run All") |
| Interface MLflow | `mlflow ui --backend-store-uri sqlite:///mlflow.db` → http://127.0.0.1:5000 |
| Exporter le champion | `python scripts/export_champion.py` |
| Lancer le site + l'API | `uvicorn api.main:app --reload` → site : http://127.0.0.1:8000 · doc API : /docs |
| Tests | `python -m pytest -q` |
| Docker | `docker compose up --build` → http://127.0.0.1:8000/docs |

## Endpoints de l'API
| Méthode | Route | Rôle |
|---|---|---|
| GET | `/health` | État de l'API et version du modèle |
| GET | `/search?q=doliprane 1000&k=10` | Recherche intelligente (fautes, arabe, dosage) |
| GET | `/medicaments/{code}` | Fiche d'un médicament |
| GET | `/medicaments/{code}/equivalents` | Équivalents stricts, du moins cher au plus cher, avec l'économie |
| GET | `/etablissements?region=Rabat&type=Hôpital` | Hôpitaux et centres de santé |
| GET | `/regions` | Liste des régions |
| POST | `/feedback` | 👍/👎 sur un résultat (boucle de retour MLOps) |
| GET | `/metrics` | Métriques Prometheus (latence, requêtes) |

## Pipeline MLOps (phase 5)
```
data/raw ──prepare──► data/processed ──eval_set──► data/eval ──train──► MLflow + metrics/search.json ──export──► models/champion
                                                                         │
                                                       quality_gate (seuils de params.yaml)
```
| Commande | Rôle |
|---|---|
| `dvc repro` | Relance seulement les étapes dont une entrée a changé |
| `dvc dag` | Affiche le graphe des étapes |
| `dvc metrics show` | Affiche les métriques du champion |
| `dvc params diff` | Montre les paramètres modifiés depuis le dernier commit |
| `python pipeline/quality_gate.py` | Contrôle qualité (échoue si le modèle régresse) |

**Champion / challenger** : un nouveau modèle n'est promu `champion` que si son MRR est au moins
égal à celui du champion actuel ; sinon il reste `challenger`.

**GitHub Actions** (`.github/workflows/mlops.yml`) : à chaque push, le pipeline est reconstruit depuis
les données brutes, le contrôle qualité est appliqué, l'API est testée, l'image Docker est construite,
testée, puis publiée sur `ghcr.io` (branche `main` uniquement).

## Surveillance (phase 6)
| Outil | Adresse | Rôle |
|---|---|---|
| Prometheus | http://127.0.0.1:9090 | Relève les compteurs de l'API toutes les 5 s (`/metrics`) |
| Grafana | http://127.0.0.1:3000 | Tableau de bord « PharmaMaroc » (admin / pharmamaroc pour modifier) |
| Evidently | `python monitoring/drift_report.py` | Rapport de dérive des recherches (HTML dans `monitoring/rapports/`) |

Compteurs métier : recherches par langue, avis 👍/👎, fiches d'équivalents avec économie, économie affichée, version du modèle.

Démo : `docker compose up --build`, puis
`python monitoring/simulate_traffic.py --scenario normal --n 200` (pas de dérive) et
`python monitoring/simulate_traffic.py --scenario derive --n 200` (dérive détectée par Evidently).
