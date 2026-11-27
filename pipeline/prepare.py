"""Étape 1 du pipeline : données brutes data.gov.ma -> données nettoyées (data/processed).
Même code que le notebook 01_eda, sans les graphiques."""
import sys
from pathlib import Path

import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))
import data_prep as dp  # noqa: E402
from search import construire_corpus  # noqa: E402

RAW, OUT = RACINE / "data" / "raw", RACINE / "data" / "processed"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    med = dp.charger_medicaments(next(RAW.glob("*ref-des-medicaments*.xlsx")))
    hop = dp.charger_hopitaux(next(RAW.glob("*hopitaux*.xlsx")))
    essp = dp.charger_essp(next(RAW.glob("*soins-de-sante-primaire*.xlsx")))

    med.to_parquet(OUT / "medicaments.parquet", index=False)
    dp.groupes_equivalence(med).to_parquet(OUT / "groupes_equivalence.parquet", index=False)
    dp.economies_generiques(med).to_parquet(OUT / "economies_generiques.parquet", index=False)
    pd.concat([hop, essp], ignore_index=True).to_parquet(OUT / "etablissements.parquet", index=False)
    construire_corpus(med).to_parquet(OUT / "corpus_recherche.parquet", index=False)
    print(f"OK : {len(med)} médicaments, {len(hop) + len(essp)} établissements -> {OUT}")


if __name__ == "__main__":
    main()
