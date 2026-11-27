"""Génère notebooks/01_eda.ipynb (le notebook est ensuite exécuté avec nbconvert)."""
from pathlib import Path
import nbformat as nbf

nb = nbf.v4.new_notebook()
C = []
md = lambda s: C.append(nbf.v4.new_markdown_cell(s.strip()))
code = lambda s: C.append(nbf.v4.new_code_cell(s.strip()))

md("""
# PharmaMaroc — Phase 1 : exploration et nettoyage des données

**Module :** Déploiement d'applications intelligentes (MLOps) — EMSI Rabat, 4IIR
**Projet :** PharmaMaroc, application web et mobile pour trouver les médicaments génériques équivalents, comparer les prix et localiser les établissements de santé.

### Objectifs de ce notebook
1. Charger les trois jeux de données publiés sur **data.gov.ma**.
2. Évaluer leur qualité (valeurs manquantes, incohérences, formats).
3. Nettoyer et normaliser les données avec un module réutilisable (`src/data_prep.py`).
4. Mesurer le potentiel du projet : combien de génériques, quelles économies possibles.
5. Produire les données nettoyées (`data/processed/`) qui alimenteront le moteur de recherche et l'API.

| Source (data.gov.ma) | Fichier | Contenu |
|---|---|---|
| Référentiel des médicaments (CNOPS) | `ref-des-medicaments-cnops-2014.xlsx` | Nom, molécule (DCI), dosage, forme, présentation, prix public (PPV), prix hôpital (PH), prix de base de remboursement, princeps/générique, taux de remboursement |
| Liste des hôpitaux 2022 | `repartition-des-hopitaux-par-region-et-province-2022.xlsx` | Région, délégation, commune, nom, catégorie |
| Établissements de soins de santé primaire 2022 | `etablissements-de-soins-de-sante-primaire-2022.xlsx` | Région, délégation, commune, nom, catégorie |

> ⚠️ **Avertissement :** le référentiel des médicaments date de 2014 (publié en 2017). Les prix ont changé depuis. L'application l'affiche clairement et ne remplace jamais l'avis d'un médecin ou d'un pharmacien.
""")

md("## 0. Configuration")
code("""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick

RACINE = Path.cwd().parent if Path.cwd().name == "notebooks" else Path.cwd()
sys.path.insert(0, str(RACINE / "src"))
import data_prep as dp

RAW = RACINE / "data" / "raw"
PROCESSED = RACINE / "data" / "processed"
PROCESSED.mkdir(parents=True, exist_ok=True)

F_MED = next(RAW.glob("*ref-des-medicaments*.xlsx"))
F_HOP = next(RAW.glob("*hopitaux*.xlsx"))
F_ESSP = next(RAW.glob("*soins-de-sante-primaire*.xlsx"))

pd.set_option("display.max_columns", 30)
pd.set_option("display.width", 160)
pd.set_option("display.float_format", "{:,.2f}".format)

# Style des graphiques : marques fines, grille discrète, palette validée (daltonisme)
BLEU, ORANGE, GRIS_TXT, GRIS_GRILLE = "#257de0", "#f47230", "#666666", "#e6e6e6"
COULEURS_TYPE = {"Princeps": BLEU, "Générique": ORANGE}
plt.rcParams.update({
    "figure.dpi": 110, "figure.facecolor": "white", "axes.facecolor": "white",
    "axes.edgecolor": GRIS_GRILLE, "axes.labelcolor": GRIS_TXT, "axes.titlesize": 12,
    "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.spines.top": False,
    "axes.spines.right": False, "axes.grid": True, "axes.axisbelow": True, "grid.color": GRIS_GRILLE,
    "grid.linewidth": 0.8, "xtick.color": GRIS_TXT, "ytick.color": GRIS_TXT,
    "font.size": 10, "legend.frameon": False,
})
print("Fichiers :", F_MED.name, F_HOP.name, F_ESSP.name, sep="\\n - ")
""")

md("""
## 1. Référentiel des médicaments

### 1.1 Données brutes
On regarde d'abord le fichier tel qu'il est publié, sans aucune transformation.
""")
code("""
brut = pd.read_excel(F_MED, dtype={"CODE": str})
print(f"{brut.shape[0]:,} lignes × {brut.shape[1]} colonnes")
brut.head()
""")
code("""
qualite = pd.DataFrame({
    "type": brut.dtypes.astype(str),
    "valeurs manquantes": brut.isna().sum(),
    "% manquant": (100 * brut.isna().mean()).round(1),
    "valeurs distinctes": brut.nunique(),
})
qualite
""")
code("""
print("Codes en double :", brut["CODE"].duplicated().sum())
print("Lignes entièrement en double :", brut.duplicated().sum())
print("Noms commerciaux distincts :", brut["NOM"].nunique())
print("Molécules (DCI) distinctes :", brut["DCI1"].nunique())
print("Formes distinctes :", brut["FORME"].nunique())
print()
for col in ["PPV", "PH", "PRIX_BR"]:
    print(f"{col:8s} = 0 DH : {(brut[col] == 0).sum():4d} lignes")
""")
md("""
**Constats sur la qualité :**
- Le fichier est **propre sur sa structure** : aucun doublon, aucun code manquant, les prix sont tous numériques.
- **Dosage manquant** pour environ 3 % des lignes (dispositifs, solutions sans dosage unique). Ces produits restent consultables, mais ils sont **exclus du calcul d'équivalence** par prudence.
- **Prix à 0 DH** : il s'agit de prix non renseignés, pas de médicaments gratuits. Ils sont marqués `ppv_manquant` / `ph_manquant` et exclus des comparaisons de prix.
- Les **associations de molécules** (« PARACETAMOL / CAFEINE ») et les **dosages composés** (« 500 / 50 ») sont écrits avec des « / » et des espaces variables : il faut normaliser.
- Le **symbole µ** et les accents varient : normalisation en majuscules sans accents (µG → MCG).
""")

md("""
### 1.2 Nettoyage avec `src/data_prep.py`
Le nettoyage est codé dans un module Python, pas dans le notebook. Ainsi, **le pipeline MLOps réutilisera exactement le même code** (reproductibilité). Transformations appliquées :

| Transformation | Exemple |
|---|---|
| Colonnes renommées en minuscules | `DCI1` → `dci` |
| Texte normalisé (majuscules, sans accents) | `µG` → `MCG` |
| Dosage normalisé | `240 / 3,2` → `240/3.2` |
| Famille de forme (affichage) | `COMPRIME PELLICULE SECABLE` → *Comprimé* |
| Nombre et type d'unités extraits de la présentation | `1 BOITE 30 COMPRIME` → 30 × COMPRIME |
| Prix par unité | `PPV / nb_unites` |
| Clé d'équivalence stricte | molécule(s) + dosage + unité + **forme exacte** |
| Texte de recherche | nom + molécule + dosage + forme (pour le moteur de recherche) |
""")
code("""
med = dp.charger_medicaments(F_MED)
print(f"{len(med):,} médicaments chargés")
med[["nom", "dci", "dosage_norm", "unite_norm", "forme", "famille_forme",
     "nb_unites", "type_unite", "ppv", "ppv_unitaire", "type_libelle", "taux_remb"]].head(8)
""")
code("""
# Vérification : part des présentations dont on a pu extraire le nombre d'unités
taux = med["nb_unites"].notna().mean()
print(f"Nombre d'unités extrait pour {taux:.1%} des médicaments")
print("Exemples non extraits :")
print(med.loc[med["nb_unites"].isna(), "presentation"].value_counts().head(8).to_string())
""")
md("""
Les présentations non extraites (bidons, kits, cartouches, pastilles) sont des cas rares. Pour ces produits, les prix sont comparés **par boîte** et non par unité.
""")

md("## 2. Exploration du référentiel")
md("### 2.1 Princeps et génériques")
code("""
rep = med["type_libelle"].value_counts()
remb = pd.crosstab(med["type_libelle"], med["taux_remb"].astype(str) + " %", normalize="index") * 100
display(pd.concat([rep.rename("nombre"), (100 * rep / rep.sum()).rename("% du total")], axis=1))
display(remb.round(1).rename_axis(index="Type", columns="Taux de remboursement"))
""")
code("""
fig, ax = plt.subplots(figsize=(7, 2.6))
vals = rep.reindex(["Princeps", "Générique"])
gauche = 0
for typ, v in vals.items():
    ax.barh([0], [v], left=gauche, color=COULEURS_TYPE[typ], height=0.5, edgecolor="white", linewidth=2)
    ax.text(gauche + v / 2, 0, f"{typ}\\n{v:,} ({v / vals.sum():.0%})".replace(",", " "), ha="center", va="center",
            color="white", fontsize=10, fontweight="bold")
    gauche += v
ax.set_xlim(0, vals.sum()); ax.set_yticks([]); ax.grid(False)
ax.set_title("Répartition des 5 917 médicaments du référentiel")
ax.spines["left"].set_visible(False)
plt.tight_layout(); plt.show()
""")
md("""
Le référentiel est presque **équilibré** entre princeps et génériques. Un médicament sur trois n'est pas remboursé (taux de 0 %).
""")

md("### 2.2 Molécules les plus représentées")
code("""
top_dci = (med.groupby("dci")
              .agg(produits=("nom", "size"),
                   generiques=("type", lambda s: (s == "G").sum()))
              .sort_values("produits", ascending=False).head(15))
top_dci
""")
code("""
t = top_dci.iloc[::-1]
fig, ax = plt.subplots(figsize=(8, 5.2))
ax.barh(t.index, t["produits"] - t["generiques"], color=BLEU, height=0.65, label="Princeps",
        edgecolor="white", linewidth=1)
ax.barh(t.index, t["generiques"], left=t["produits"] - t["generiques"], color=ORANGE, height=0.65,
        label="Générique", edgecolor="white", linewidth=1)
for i, v in enumerate(t["produits"]):
    ax.text(v + 1.5, i, str(v), va="center", color="#191919", fontsize=9)
ax.set_xlabel("Nombre de produits (toutes formes et dosages)")
ax.set_title("Les 15 molécules avec le plus de produits commercialisés")
ax.grid(axis="y", visible=False); ax.legend(loc="lower right")
plt.tight_layout(); plt.show()
""")
md("""
Les antibiotiques (amoxicilline, amoxicilline + acide clavulanique), les anti-inflammatoires et les antalgiques dominent. Ce sont aussi les médicaments **les plus achetés** par les patients : ce sont les cas d'usage prioritaires de l'application.
""")

md("### 2.3 Formes pharmaceutiques")
code("""
fam = med["famille_forme"].value_counts()
fig, ax = plt.subplots(figsize=(8, 3.8))
f = fam.iloc[::-1]
ax.barh(f.index, f.values, color=BLEU, height=0.65)
for i, v in enumerate(f.values):
    ax.text(v + 15, i, f"{v:,}", va="center", fontsize=9, color="#191919")
ax.set_xlabel("Nombre de médicaments"); ax.grid(axis="y", visible=False)
ax.set_title(f"Familles de formes ({med['forme'].nunique()} formes exactes regroupées)")
plt.tight_layout(); plt.show()
""")

md("""
### 2.4 Distribution des prix
Les prix vont de quelques dirhams à plusieurs dizaines de milliers (anticancéreux). Une échelle logarithmique est nécessaire.
""")
code("""
prix = med.loc[~med["ppv_manquant"]]
display(prix.groupby("type_libelle")["ppv"].describe(percentiles=[.25, .5, .75, .95]).round(1))
print("Les 5 médicaments les plus chers :")
display(prix.nlargest(5, "ppv")[["nom", "dci", "forme", "ppv", "type_libelle"]])
""")
code("""
fig, ax = plt.subplots(figsize=(8, 3.6))
bins = np.logspace(np.log10(prix["ppv"].min()), np.log10(prix["ppv"].max()), 45)
for typ in ["Princeps", "Générique"]:
    ax.hist(prix.loc[prix["type_libelle"] == typ, "ppv"], bins=bins, histtype="step",
            linewidth=2, color=COULEURS_TYPE[typ], label=typ)
ax.set_xscale("log")
ax.xaxis.set_major_formatter(mtick.FuncFormatter(lambda x, _: f"{x:,.0f}"))
ax.set_xlabel("Prix public de vente (DH, échelle logarithmique)")
ax.set_ylabel("Nombre de médicaments")
ax.set_title("Distribution des prix publics : princeps et génériques")
ax.legend()
plt.tight_layout(); plt.show()
""")
md("""
Le prix médian d'un princeps est plus élevé que celui d'un générique. Mais cette comparaison globale mélange des molécules différentes. **La vraie question est : pour un même médicament, combien coûte le générique ?** C'est l'objet de la section suivante.
""")

md("""
## 3. Groupes d'équivalence et économies possibles

### 3.1 Règle d'équivalence
Deux produits sont considérés comme **équivalents** seulement s'ils ont :
1. exactement la même molécule (ou la même association de molécules) ;
2. le même dosage et la même unité ;
3. **exactement la même forme** (un comprimé à libération prolongée n'est pas interchangeable avec un comprimé simple).

Cette règle stricte est un **garde-fou médical** : on préfère rater une équivalence plutôt qu'en proposer une fausse. Les produits sans dosage connu sont exclus.
""")
code("""
grp = dp.groupes_equivalence(med)
resume = pd.Series({
    "Groupes d'équivalence (dosage connu)": len(grp),
    "Groupes avec au moins 2 produits": int((grp["nb_produits"] >= 2).sum()),
    "Groupes avec un princeps ET un générique": int(grp["princeps_et_generique"].sum()),
    "Médicaments couverts par ces groupes": int(grp.loc[grp["princeps_et_generique"], "nb_produits"].sum()),
})
resume.to_frame("valeur")
""")
code("""
# Exemple concret : tous les produits équivalents à l'oméprazole 20 mg gélule
cle = "OMEPRAZOLE | 20 MG | GELULE"
ex = (med[med["cle_equivalence"] == cle]
      .sort_values("ppv_unitaire")[["nom", "type_libelle", "presentation", "ppv", "ppv_unitaire", "taux_remb"]])
print(f"{len(ex)} produits équivalents pour « {cle} »")
ex.head(10)
""")

md("""
### 3.2 Économies : princeps contre générique le moins cher
Pour chaque groupe contenant au moins un princeps et un générique, on compare **le princeps le moins cher** au **générique le moins cher**, au prix **par unité** (par comprimé, par gélule, par ampoule…) quand c'est possible. On ne compare que des conditionnements de même nature : un prix par sachet n'est jamais comparé à un prix par flacon.
""")
code("""
eco = dp.economies_generiques(med)
print(f"{eco['cle_equivalence'].nunique()} groupes comparables ({len(eco)} comparaisons)")
display(eco["economie_pct"].describe(percentiles=[.1, .25, .5, .75, .9]).round(1).to_frame("économie (%)"))
print(f"Le générique le moins cher est moins cher que le princeps dans {(eco['economie_pct'] > 0).mean():.0%} des cas.")
print(f"Il est PLUS cher dans {(eco['economie_pct'] < 0).sum()} cas.")
""")
code("""
fig, ax = plt.subplots(figsize=(8, 3.6))
ax.hist(eco["economie_pct"].clip(-60, 100), bins=np.arange(-60, 101, 5), color=BLEU,
        edgecolor="white", linewidth=2)
med_eco = eco["economie_pct"].median()
ax.axvline(0, color="#191919", linewidth=1)
ax.axvline(med_eco, color=GRIS_TXT, linewidth=1.5, linestyle="--")
ax.text(med_eco + 1.5, ax.get_ylim()[1] * 0.9, f"médiane : {med_eco:.0f} %", color="#191919", fontsize=9)
ax.text(-58, ax.get_ylim()[1] * 0.9, "générique plus cher\\n(barre de gauche : ≤ -60 %)",
        color=GRIS_TXT, fontsize=8, va="top")
ax.xaxis.set_major_formatter(mtick.PercentFormatter())
ax.set_xlabel("Économie du générique le moins cher par rapport au princeps (prix par unité)")
ax.set_ylabel("Nombre de groupes")
ax.set_title("Combien économise-t-on en passant au générique ?")
plt.tight_layout(); plt.show()
""")
code("""
# Top 15 des économies, sur des molécules à plus de 1 générique (cas les plus utiles)
top = (eco[eco["nb_generiques"] >= 2]
       .drop_duplicates("cle_equivalence")   # une seule barre par médicament
       .head(15).copy())
top["libelle"] = (top["dci"].str.title() + " " + top["dosage"].str.lower() + ", "
                  + top["forme"].str.lower().str.split().str[0] + " — " + top["princeps"])
t = top.iloc[::-1].reset_index(drop=True)
fig, ax = plt.subplots(figsize=(9, 5.6))
ax.barh(range(len(t)), t["economie_pct"], color=BLEU, height=0.65)
ax.set_yticks(range(len(t)), t["libelle"])
for i, (v, g) in enumerate(zip(t["economie_pct"], t["generique_moins_cher"])):
    ax.text(v + 1, i, f"{v:.0f} %  ({g})", va="center", fontsize=8, color="#191919")
ax.set_xlim(0, 120); ax.xaxis.set_major_formatter(mtick.PercentFormatter())
ax.set_xlabel("Économie par unité")
ax.grid(axis="y", visible=False)
ax.set_title("Les 15 plus grosses économies (princeps → générique le moins cher)")
plt.tight_layout(); plt.show()
""")
code("""
print("Cas où le générique le moins cher coûte plus que le princeps :")
eco[eco["economie_pct"] < 0][["dci", "dosage", "forme", "base_prix", "princeps", "prix_princeps",
                               "generique_moins_cher", "prix_generique", "economie_pct"]].head(10)
""")
md("""
**Constats :**
- Passer au générique le moins cher fait économiser en médiane **environ un quart du prix** par unité, et plus de 80 % pour certains antibiotiques, antiviraux et anticancéreux.
- **Le générique n'est pas toujours moins cher** : dans une vingtaine de groupes, il coûte plus que le princeps. L'application ne doit donc pas dire « le générique est moins cher » par principe : elle **compare les prix réels**.
- Certains écarts négatifs viennent de conditionnements difficiles à comparer (sprays nasaux avec un nombre de doses différent). C'est une limite connue, à documenter dans le rapport.
""")

md("## 4. Établissements de santé")
code("""
hop = dp.charger_hopitaux(F_HOP)
essp = dp.charger_essp(F_ESSP)
print(f"Hôpitaux : {len(hop)} | Établissements de soins de santé primaire : {len(essp):,}")
display(hop.head())
display(essp.head())
""")
code("""
for nom, df in [("Hôpitaux", hop), ("Soins de santé primaire", essp)]:
    print(f"--- {nom} : valeurs manquantes par colonne")
    print(df[["region", "delegation", "commune", "nom", "categorie"]].isna().sum().to_string(), "\\n")
display(hop["categorie_libelle"].value_counts().to_frame("hôpitaux"))
display(essp["categorie_libelle"].value_counts().to_frame("établissements"))
""")
code("""
par_region = pd.concat([hop["region"].value_counts().rename("Hôpitaux"),
                        essp["region"].value_counts().rename("Soins primaires")], axis=1).fillna(0).astype(int)
par_region = par_region.sort_values("Soins primaires")
fig, axes = plt.subplots(1, 2, figsize=(10, 4.6), sharey=True)
for ax, col in zip(axes, par_region.columns):
    ax.barh(par_region.index, par_region[col], color=BLEU, height=0.65)
    for i, v in enumerate(par_region[col]):
        ax.text(v * 1.01 + 0.3, i, str(v), va="center", fontsize=8, color="#191919")
    ax.set_title(col); ax.grid(axis="y", visible=False)
    ax.set_xlim(0, par_region[col].max() * 1.15)
fig.suptitle("Établissements de santé publics par région (2022)", x=0.01, ha="left", fontweight="bold")
plt.tight_layout(); plt.show()
""")
md("""
**Constats :**
- Les deux fichiers sont **complets** (pas de valeur manquante sur les colonnes utiles) et partagent la même structure : région → délégation → commune.
- ⚠️ **Il n'y a pas de coordonnées GPS.** Pour afficher une carte et chercher « l'établissement le plus proche », il faudra **géocoder** chaque commune (phase suivante). L'adresse précise n'étant pas fournie, la position sera celle de la commune : c'est une approximation à indiquer dans l'application.
""")

md("## 5. Export des données nettoyées")
code("""
med.to_parquet(PROCESSED / "medicaments.parquet", index=False)
grp.to_parquet(PROCESSED / "groupes_equivalence.parquet", index=False)
eco.to_parquet(PROCESSED / "economies_generiques.parquet", index=False)
etab = pd.concat([hop, essp], ignore_index=True)
etab.to_parquet(PROCESSED / "etablissements.parquet", index=False)
med.to_csv(PROCESSED / "medicaments.csv", index=False, encoding="utf-8-sig")
etab.to_csv(PROCESSED / "etablissements.csv", index=False, encoding="utf-8-sig")
for f in sorted(PROCESSED.iterdir()):
    print(f"{f.name:35s} {f.stat().st_size / 1024:8.1f} Ko")
""")

md("""
## 6. Conclusions et décisions pour la suite

| Constat | Décision pour le projet |
|---|---|
| La molécule, le dosage et la forme sont déjà dans des colonnes séparées | Pas besoin d'extraire ces informations du nom par NLP : l'effort IA se concentre sur la **recherche intelligente** (fautes de frappe, noms partiels, darija/arabe) et l'**OCR** des boîtes |
| 349 groupes contiennent un princeps et un générique | Base solide pour la fonctionnalité « trouver un générique » |
| Économie médiane d'environ 27 % par unité, parfois plus de 80 % | Argument fort pour l'utilité sociale du projet |
| Le générique est parfois plus cher | L'application compare les **prix réels**, elle ne suppose rien |
| Prix à 0 DH = non renseignés | Exclus des comparaisons, affichés « prix non disponible » |
| Données de 2014 | Avertissement visible, et pipeline prêt à recharger une nouvelle version |
| Établissements sans coordonnées GPS | Géocodage des communes à la phase suivante |

### Prochaine étape : phase 3, le moteur de recherche
1. Construire un **jeu de test** d'environ 150 requêtes réalistes (fautes de frappe, noms partiels, « doliprane 1000 », « دوليبران »…) avec la bonne réponse attendue.
2. Comparer trois approches dans **MLflow** : recherche floue (RapidFuzz), embeddings multilingues, recherche hybride.
3. Mesurer **Recall@5** et **MRR**, et garder le meilleur modèle dans le registre MLflow.
""")

nb["cells"] = C
nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
out = Path(__file__).resolve().parents[1] / "notebooks" / "01_eda.ipynb"
out.parent.mkdir(exist_ok=True)
nbf.write(nb, out)
print("écrit :", out)
