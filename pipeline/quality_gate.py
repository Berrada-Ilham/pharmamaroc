"""
Étape 5 : CONTRÔLE QUALITÉ. Compare les métriques du champion aux seuils de params.yaml.
Si un seuil n'est pas respecté, le script échoue (code 1) : GitHub Actions s'arrête
et l'image Docker n'est PAS construite ni publiée.
"""
import json
import os
import sys
from pathlib import Path

import yaml

RACINE = Path(__file__).resolve().parents[1]


def main() -> int:
    seuils = yaml.safe_load((RACINE / "params.yaml").read_text(encoding="utf-8"))["quality_gate"]
    m = json.loads((RACINE / "metrics" / "search.json").read_text(encoding="utf-8"))
    controles = [
        ("Recall@5", m["recall_at_5"], ">=", seuils["recall_at_5_min"]),
        ("MRR@10", m["mrr_at_10"], ">=", seuils["mrr_at_10_min"]),
        ("Recall@5 arabe", m["recall_at_5_arabe"], ">=", seuils["recall_at_5_arabe_min"]),
        ("Latence p95 (ms)", m["latence_p95_ms"], "<=", seuils["latence_p95_ms_max"]),
    ]
    lignes = ["| Contrôle | Valeur | Seuil | Résultat |", "|---|---|---|---|"]
    ok_global = True
    for nom, val, op, seuil in controles:
        ok = val >= seuil if op == ">=" else val <= seuil
        ok_global &= ok
        lignes.append(f"| {nom} | {val:.3f} | {op} {seuil} | {'✅' if ok else '❌'} |")
    rapport = (f"### Contrôle qualité du moteur `{m['champion']}` (version {m['version']})\n\n"
               + "\n".join(lignes) + "\n\n"
               + ("**Validé : le modèle peut être déployé.**" if ok_global
                  else "**Refusé : le déploiement est bloqué.**") + "\n")
    print(rapport)
    if os.getenv("GITHUB_STEP_SUMMARY"):  # affiché sur la page du run GitHub Actions
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(rapport)
    return 0 if ok_global else 1


if __name__ == "__main__":
    sys.exit(main())
