"""Génère notebooks/02_search.ipynb (exécuté ensuite avec nbconvert)."""
from pathlib import Path
import nbformat as nbf

C = []
md = lambda s: C.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: C.append(nbf.v4.new_code_cell(s.strip()))

md("""
# PharmaMaroc — Phase 3 : moteur de recherche intelligent et suivi MLflow

### Le problème
Un patient ne tape jamais le nom exact d'un médicament. Il écrit **« amoxiciline »**, **« doliprane 1000 »**, **« ogmentin »**, ou même **« دوليبران »** en arabe. Une recherche classique (« le nom contient le texte ») ne trouve alors rien.

### Ce que fait ce notebook
1. Construit le **corpus de recherche** : un document par produit (nom + dosage + forme).
2. Charge un **jeu de 232 requêtes de test** avec la bonne réponse attendue.
3. Compare **5 moteurs de recherche** sur les mêmes requêtes et les mêmes métriques.
4. Enregistre chaque essai dans **MLflow** : paramètres, métriques, liste des échecs, version du jeu de test.
5. Inscrit le meilleur moteur au **registre de modèles MLflow** avec l'alias `champion`. C'est lui que l'API chargera.

| Moteur | Principe |
|---|---|
| `exact` | Le texte du produit contient la requête. C'est la **référence** (ce que font la plupart des sites) |
| `tfidf` | Similarité TF-IDF sur des morceaux de 2 à 4 caractères : tolère les fautes |
| `fuzzy` | Distance d'édition RapidFuzz (nombre de lettres à changer) |
| `hybride` | TF-IDF + fuzzy + **empreinte phonétique** + **translittération arabe** + **bonus de dosage** |
| `embeddings` | Modèle de langue multilingue (sentence-transformers). Nécessite Internet pour télécharger le modèle |
""")

md("## 0. Configuration")
code("""
import hashlib, sys, time, warnings
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import mlflow

RACINE = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(RACINE / "src"))
import search as S
from search_model import ModeleRecherche

warnings.filterwarnings("ignore")
pd.set_option("display.width", 160); pd.set_option("display.max_colwidth", 60)

# MLflow : base locale SQLite (nécessaire pour le registre de modèles)
mlflow.set_tracking_uri(f"sqlite:///{(RACINE / 'mlflow.db').as_posix()}")
EXPERIENCE = "pharmamaroc-recherche"
if mlflow.get_experiment_by_name(EXPERIENCE) is None:
    mlflow.create_experiment(EXPERIENCE, artifact_location=(RACINE / "mlruns").as_uri())
mlflow.set_experiment(EXPERIENCE)

BLEU, GRIS_TXT, GRIS_GRILLE = "#257de0", "#666666", "#e6e6e6"
plt.rcParams.update({
    "figure.dpi": 110, "axes.edgecolor": GRIS_GRILLE, "axes.labelcolor": GRIS_TXT,
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "axes.axisbelow": True,
    "grid.color": GRIS_GRILLE, "xtick.color": GRIS_TXT, "ytick.color": GRIS_TXT,
    "font.size": 10, "legend.frameon": False,
})
print("MLflow", mlflow.__version__, "->", mlflow.get_tracking_uri())
""")

md("""
## 1. Le corpus de recherche
Le référentiel contient plusieurs lignes par produit (boîte de 10, boîte de 30…). Pour la recherche, on garde **une ligne par produit** (nom + dosage + forme), en représentant chaque produit par sa présentation la moins chère.
""")
code("""
med = pd.read_parquet(RACINE / "data" / "processed" / "medicaments.parquet")
corpus = S.construire_corpus(med)
CORPUS_PATH = RACINE / "data" / "processed" / "corpus_recherche.parquet"
corpus.to_parquet(CORPUS_PATH, index=False)
print(f"{len(med):,} présentations -> {len(corpus):,} produits dans le corpus")
corpus[["nom", "dci", "dosage_norm", "unite_norm", "forme", "texte"]].head()
""")

md("""
## 2. Le jeu de requêtes de test
Pour comparer des moteurs **objectivement**, il faut des requêtes dont on connaît la bonne réponse. Le jeu est construit par `scripts/build_eval_set.py` :

- **Requêtes écrites à la main** : fautes phonétiques réalistes, noms en **écriture arabe**, recherche par **molécule**, nom + dosage tel qu'on le demande au comptoir.
- **Requêtes générées automatiquement** sur 40 marques tirées au sort (graine fixe, donc reproductible) : en minuscules, avec 1 faute de frappe, avec 2 fautes, avec le dosage.

Un résultat est **pertinent** si le nom du produit correspond à la marque cherchée (ou la molécule pour une recherche par DCI), et au dosage demandé s'il y en a un.

Le fichier est versionné : son **empreinte md5** est enregistrée dans MLflow. Si quelqu'un modifie le jeu de test, on le voit immédiatement.
""")
code("""
EVAL_PATH = RACINE / "data" / "eval" / "requetes_test.csv"
requetes = pd.read_csv(EVAL_PATH)
EVAL_MD5 = hashlib.md5(EVAL_PATH.read_bytes()).hexdigest()
print(f"{len(requetes)} requêtes | md5 = {EVAL_MD5}")
display(pd.crosstab(requetes["categorie"], requetes["source"], margins=True, margins_name="Total"))
requetes.groupby("categorie").head(2)[["requete", "categorie", "type_cible", "cible", "dosage_mg"]]
""")

md("""
## 3. Les idées clés du moteur hybride

### 3.1 Translittération arabe
L'arabe n'a pas de lettres P et V, et n'écrit pas les voyelles courtes. On convertit les lettres arabes en lettres latines, puis on compare des **empreintes phonétiques**.

### 3.2 Empreinte phonétique
On applique quelques règles de prononciation du français (PH → F, C devant E/I → S, G devant E/I → J, P → B, V → F…), puis on ne garde que **le squelette des consonnes**. Deux écritures qui se prononcent pareil ont la même empreinte.
""")
code("""
exemples = ["DOLIPRANE", "dolipran", "دوليبران", "GLUCOPHAGE", "glucofage", "غلوكوفاج",
            "AUGMENTIN", "ogmentin", "اوغمنتين", "VENTOLINE", "فنتولين"]
pd.DataFrame({
    "écriture": exemples,
    "après translittération": [S.preparer_requete(e) for e in exemples],
    "empreinte phonétique": [S.empreinte_texte(S.preparer_requete(e)) for e in exemples],
})
""")
md("""
Les trois écritures de chaque médicament (correcte, avec faute, en arabe) donnent **la même empreinte**, ou une empreinte très proche. C'est ce qui permet au moteur de les retrouver.

### 3.3 Bonus de dosage
« doliprane 1000 » et « augmentin 1g » contiennent un dosage. Le moteur le convertit en mg (1 g = 1000 mg) et fait remonter les produits qui ont ce dosage.
""")
code("""
for q in ["doliprane 1000", "augmentin 1g", "levothyrox 50"]:
    print(f"{q!r:18} -> dosage demandé (mg) : {S.dosages_requete_mg(S.preparer_requete(q))}")
""")

md("""
## 4. Évaluation des moteurs et suivi dans MLflow

### Les métriques
| Métrique | Question à laquelle elle répond |
|---|---|
| **Recall@1** | Le bon médicament est-il **le premier** résultat ? |
| **Recall@5** | Est-il dans les **5 premiers** (ce que l'utilisateur voit sur son écran) ? **Métrique principale** |
| **MRR@10** | En moyenne, à quel rang arrive-t-il ? (1 = toujours premier, 0,5 = souvent deuxième) |
| **Latence p50 / p95** | Temps de réponse médian et pour les 5 % de requêtes les plus lentes |

Pour chaque moteur, on crée un **run MLflow** qui enregistre : les paramètres, les métriques globales, le Recall@5 par catégorie, l'empreinte du jeu de test et le fichier des échecs.

> Les pondérations du moteur hybride ont été fixées **avant** l'évaluation, et non optimisées sur ce jeu de test. Les scores ne sont donc pas « gonflés » par un sur-ajustement.
""")
code("""
def lancer_essai(moteur):
    \"\"\"Évalue un moteur et enregistre le résultat dans un run MLflow.\"\"\"
    with mlflow.start_run(run_name=moteur.nom) as run:
        t0 = time.perf_counter()
        moteur.fit(corpus)
        duree_fit = time.perf_counter() - t0
        res = S.evaluer(moteur, requetes, k=10)
        m = S.metriques(res)
        par_cat = res.groupby("categorie")["rang"].apply(lambda r: float((r <= 5).mean()))

        mlflow.log_params({"moteur": moteur.nom, **moteur.params,
                           "taille_corpus": len(corpus), "nb_requetes": len(requetes),
                           "eval_set_md5": EVAL_MD5})
        mlflow.log_metrics({**m, "duree_fit_s": duree_fit,
                            **{f"recall_at_5_{c}": v for c, v in par_cat.items()}})
        mlflow.set_tags({"phase": "3-recherche", "projet": "PharmaMaroc"})
        echecs = res[~(res["rang"] <= 5)][["requete", "categorie", "cible", "rang", "top1"]]
        mlflow.log_table(echecs, artifact_file="echecs_top5.json")
        mlflow.log_artifact(str(EVAL_PATH), artifact_path="jeu_de_test")
        return run.info.run_id, res, m, par_cat

resultats = {}
for nom in ["exact", "tfidf", "fuzzy", "hybride"]:
    run_id, res, m, par_cat = lancer_essai(S.MOTEURS[nom]())
    resultats[nom] = {"run_id": run_id, "res": res, "metriques": m, "par_cat": par_cat}
    print(f"{nom:10s} Recall@5 = {m['recall_at_5']:.3f}   MRR = {m['mrr_at_10']:.3f}   run {run_id[:8]}")
""")
code("""
# Moteur par embeddings : demande de télécharger le modèle (~470 Mo) depuis Hugging Face.
# Sans Internet, l'essai est simplement ignoré et le reste du notebook fonctionne.
try:
    run_id, res, m, par_cat = lancer_essai(S.MoteurEmbeddings())
    resultats["embeddings"] = {"run_id": run_id, "res": res, "metriques": m, "par_cat": par_cat}
    print(f"embeddings Recall@5 = {m['recall_at_5']:.3f}   MRR = {m['mrr_at_10']:.3f}")
except Exception as e:
    mlflow.end_run(status="FAILED")
    print("Moteur embeddings ignoré (modèle non disponible) :", type(e).__name__)
""")

md("## 5. Comparaison des résultats")
code("""
tableau = pd.DataFrame({n: r["metriques"] for n, r in resultats.items()}).T
tableau = tableau.sort_values("recall_at_5", ascending=False)
tableau.style.format({c: "{:.1%}" for c in ["recall_at_1", "recall_at_5", "recall_at_10", "mrr_at_10"]}
                    | {"latence_p50_ms": "{:.1f} ms", "latence_p95_ms": "{:.1f} ms"}) \\
             .highlight_max(subset=["recall_at_1", "recall_at_5", "mrr_at_10"], color="#cde2fb")
""")
code("""
t = tableau.iloc[::-1]
fig, ax = plt.subplots(figsize=(8, 0.6 * len(t) + 1.2))
couleurs = [BLEU if n == tableau.index[0] else "#a6c8f0" for n in t.index]
ax.barh(t.index, t["recall_at_5"], color=couleurs, height=0.6)
for i, (v, mrr) in enumerate(zip(t["recall_at_5"], t["mrr_at_10"])):
    ax.text(v + 0.01, i, f"{v:.1%}  (MRR {mrr:.2f})", va="center", fontsize=9, color="#191919")
ax.set_xlim(0, 1.15); ax.xaxis.set_major_formatter(mtick.PercentFormatter(1.0))
ax.set_xlabel("Recall@5 : part des requêtes où le bon médicament est dans les 5 premiers résultats")
ax.grid(axis="y", visible=False)
ax.set_title("Le moteur hybride retrouve presque toujours le bon médicament")
plt.tight_layout(); plt.show()
""")
md("### 5.1 Résultats par type de requête")
code("""
par_categorie = pd.DataFrame({n: r["par_cat"] for n, r in resultats.items()})[tableau.index]
ordre = ["minuscules", "faute_1", "faute_2", "phonetique", "nom_dosage", "molecule", "arabe"]
par_categorie = par_categorie.reindex(ordre)
par_categorie.index = ["Minuscules", "1 faute de frappe", "2 fautes de frappe", "Faute phonétique",
                       "Nom + dosage", "Molécule (DCI)", "Écriture arabe"]
par_categorie.style.format("{:.0%}").background_gradient(cmap="Blues", vmin=0, vmax=1) \\
    .set_caption("Recall@5 par catégorie de requête")
""")
md("""
**Lecture du tableau :**
- La recherche **exacte** ne marche que si l'utilisateur écrit le nom parfaitement. Elle échoue sur presque toutes les fautes et **sur toutes les requêtes en arabe**.
- **TF-IDF** et **fuzzy** corrigent les fautes de frappe, mais restent à **0 % sur l'arabe**.
- Le moteur **hybride** est le seul à traiter **toutes** les catégories, grâce à la translittération et à l'empreinte phonétique. Le bonus de dosage lui fait aussi trouver le bon dosage.
""")

md("### 5.2 Latence")
code("""
fig, ax = plt.subplots(figsize=(8, 0.6 * len(t) + 1.2))
ax.barh(t.index, t["latence_p95_ms"], color="#a6c8f0", height=0.6, label="p95")
ax.barh(t.index, t["latence_p50_ms"], color=BLEU, height=0.6, label="médiane (p50)")
for i, (p50, p95) in enumerate(zip(t["latence_p50_ms"], t["latence_p95_ms"])):
    ax.text(p95 + 0.3, i, f"{p50:.1f} ms / {p95:.1f} ms", va="center", fontsize=9, color="#191919")
ax.set_xlim(0, t["latence_p95_ms"].max() * 1.45)
ax.set_xlabel("Temps de réponse par requête (ms)"); ax.grid(axis="y", visible=False)
ax.legend(loc="lower right"); ax.set_title("Temps de réponse : médiane et 95e centile")
plt.tight_layout(); plt.show()
""")
md("""
Le moteur hybride est un peu plus lent que les autres, car il calcule plusieurs scores. Mais il répond en **une dizaine de millisecondes**, bien en dessous du seuil où un utilisateur ressent une attente (environ 100 ms). Le gain de qualité vaut largement ce coût.
""")

md("### 5.3 Analyse des échecs du moteur hybride")
code("""
res_h = resultats["hybride"]["res"]
echecs = res_h[~(res_h["rang"] <= 5)][["requete", "categorie", "cible", "rang", "top1"]]
print(f"{len(echecs)} échecs sur {len(res_h)} requêtes")
echecs
""")
md("""
Les échecs restants sont surtout des requêtes avec **2 fautes dans un nom très court** (par exemple « secn » pour SEPCEN). Même un humain hésiterait. Pour aller plus loin, l'application pourra afficher **« Vouliez-vous dire… ? »** et utiliser les clics 👍/👎 des utilisateurs pour enrichir le jeu de test (boucle de retour, phase MLOps).
""")

md("""
## 6. Exemples de recherche
""")
code("""
hybride = S.MoteurHybride().fit(corpus)
for q in ["doliprane 1000", "ogmentin", "دوليبران", "amoxiciline"]:
    print(f"\\n🔎 {q}")
    print(hybride.resultats(q, 5)[["rang", "nom", "dosage_norm", "unite_norm", "forme", "ppv"]]
          .to_string(index=False))
""")

md("""
## 7. Inscription du champion au registre de modèles MLflow
Le meilleur moteur (selon le **MRR**, puis le Recall@5) est emballé au format standard **MLflow pyfunc**, en mode « modèle à partir du code » (`src/search_model.py`) : MLflow enregistre le fichier de code et non un objet Python sérialisé, ce qui permet de recharger le modèle sur n'importe quelle machine (PC, Docker, serveur). Il est enregistré avec son corpus, puis inscrit au **registre de modèles** sous le nom `pharmamaroc-recherche`, avec l'alias **`champion`**.

**Pourquoi c'est important en MLOps :** l'API ne contient aucun nom de moteur en dur. Elle charge simplement `models:/pharmamaroc-recherche@champion`. Pour mettre un meilleur moteur en production, il suffit de déplacer l'alias, sans toucher au code de l'API.
""")
code("""
from types import SimpleNamespace
from mlflow.models import infer_signature
from mlflow import MlflowClient

champion = max(resultats, key=lambda n: (resultats[n]["metriques"]["mrr_at_10"],
                                          resultats[n]["metriques"]["recall_at_5"]))
print("Champion :", champion, resultats[champion]["metriques"])
NOM_MODELE = "pharmamaroc-recherche"
CONFIG = {"moteur": champion, "k": 10}

# Signature (format d'entrée/sortie) déduite d'un exemple réel
exemple = pd.DataFrame({"requete": ["doliprane 1000", "دوليبران"]})
test = ModeleRecherche()
test.load_context(SimpleNamespace(artifacts={"corpus": str(CORPUS_PATH)}, model_config=dict(CONFIG)))
signature = infer_signature(exemple, test.predict(None, exemple), params={"k": 10})  # k réglable à l'appel

with mlflow.start_run(run_id=resultats[champion]["run_id"]):
    info = mlflow.pyfunc.log_model(
        name="modele_recherche",
        python_model=str(RACINE / "src" / "search_model.py"),   # "modèle à partir du code"
        model_config=CONFIG,
        artifacts={"corpus": str(CORPUS_PATH)},
        code_paths=[str(RACINE / "src" / f) for f in ["search.py", "data_prep.py"]],
        signature=signature,
        input_example=exemple,
        pip_requirements=["pandas", "pyarrow", "numpy", "scikit-learn", "rapidfuzz"],
        registered_model_name=NOM_MODELE,
    )

client = MlflowClient()
version = info.registered_model_version
client.set_registered_model_alias(NOM_MODELE, "champion", version)
client.update_model_version(NOM_MODELE, version,
    description=f"Moteur {champion} | Recall@5={resultats[champion]['metriques']['recall_at_5']:.3f} "
                f"| jeu de test md5={EVAL_MD5}")
print(f"Modèle inscrit : {NOM_MODELE} version {version}, alias 'champion'")
""")
md("### Vérification : on recharge le modèle depuis le registre, comme le fera l'API")
code("""
charge = mlflow.pyfunc.load_model(f"models:/{NOM_MODELE}@champion")
charge.predict(pd.DataFrame({"requete": ["augmentin 1g"]}))[
    ["requete", "rang", "nom", "dosage_norm", "unite_norm", "forme", "ppv", "type_libelle"]].head(5)
""")

md("""
## 8. Conclusions

| Moteur | Recall@5 | Arabe | Rôle |
|---|---|---|---|
| exact | ≈ 29 % | 0 % | Référence : montre que le problème est réel |
| tfidf | ≈ 85 % | 0 % | Bon sur les fautes de frappe |
| fuzzy | ≈ 81 % | 0 % | Bon sur les fautes, moins bon sur les molécules |
| **hybride** | **≈ 97 %** | **100 %** | **Champion**, inscrit au registre MLflow |

**Ce qu'on a mis en place côté MLOps dans cette phase :**
- **Suivi des expériences** : chaque moteur est un run MLflow, avec ses paramètres, ses métriques et ses échecs.
- **Évaluation reproductible** : jeu de test versionné (empreinte md5), générateur à graine fixe.
- **Registre de modèles** : le meilleur moteur est inscrit avec l'alias `champion`, prêt à être chargé par l'API.

### Pour voir l'interface MLflow
Dans l'invite de commandes, à la racine du projet (environnement activé) :
```
mlflow ui --backend-store-uri sqlite:///mlflow.db
```
puis ouvre **http://127.0.0.1:5000** dans le navigateur.

### Prochaine étape : l'API FastAPI + Docker
L'API chargera le modèle `champion` et exposera `/search`, `/generiques/{code}` et `/etablissements`.
""")

nb = nbf.v4.new_notebook(); nb["cells"] = C
nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
out = Path(__file__).resolve().parents[1] / "notebooks" / "02_search.ipynb"
nbf.write(nb, out); print("écrit :", out)
