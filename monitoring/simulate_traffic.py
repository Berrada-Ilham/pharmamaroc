"""
Simulateur de trafic pour la DÉMO : envoie des recherches réalistes à l'API afin d'alimenter
Grafana (compteurs) et le rapport de dérive (journal des recherches).

Deux scénarios :
  normal : recherches proches du jeu de test (pas de dérive attendue)
  derive : beaucoup de recherches en arabe et de phrases longues ("dawa dyal ras", symptômes...)
           -> le rapport Evidently doit détecter une dérive

Usage :
    python monitoring/simulate_traffic.py --scenario normal --n 200
    python monitoring/simulate_traffic.py --scenario derive --n 200
    (option --url http://127.0.0.1:8000 si l'API est ailleurs)
"""
import argparse
import random
import time
import urllib.parse
import urllib.request
import json
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]

DERIVE = [
    "دوليبران للأطفال", "دواء ديال الراس", "شراب ديال الكحة", "أموكسيسيلين 1 غرام", "دوا ديال السكر",
    "médicament pour mal de tête enfant", "sirop toux sèche bébé", "quelque chose pour la fièvre",
    "antibiotique gorge pas cher", "crème pour brûlure", "دوا ديال الضغط", "فيتامين د",
    "insuline lantus stylo", "pilule contraceptive", "dwa dyal lkoha", "dwa dyal sokkar",
]


def appeler(url, chemin):
    try:
        with urllib.request.urlopen(url + chemin, timeout=10) as r:
            return json.loads(r.read())
    except Exception as e:  # noqa: BLE001
        print("  erreur :", e)
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", choices=["normal", "derive"], default="normal")
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--pause", type=float, default=0.05, help="secondes entre deux requêtes")
    a = ap.parse_args()

    import csv
    with open(RACINE / "data" / "eval" / "requetes_test.csv", encoding="utf-8") as f:
        normales = [r["requete"] for r in csv.DictReader(f)]
    rng = random.Random(7)
    for i in range(a.n):
        if a.scenario == "derive" and rng.random() < 0.7:
            q = rng.choice(DERIVE)
        else:
            q = rng.choice(normales)
        d = appeler(a.url, "/search?" + urllib.parse.urlencode({"q": q, "k": 5}))
        if d and d["resultats"]:
            code = d["resultats"][0]["code"]
            if rng.random() < 0.4:   # 40 % des utilisateurs ouvrent les équivalents
                appeler(a.url, f"/medicaments/{code}/equivalents")
            if rng.random() < 0.15:  # 15 % donnent un avis
                utile = rng.random() < (0.85 if a.scenario == "normal" else 0.45)
                req = urllib.request.Request(a.url + "/feedback", method="POST",
                                             data=json.dumps({"requete": q, "code": code, "utile": utile}).encode(),
                                             headers={"Content-Type": "application/json"})
                try:
                    urllib.request.urlopen(req, timeout=10)
                except Exception:  # noqa: BLE001
                    pass
        if (i + 1) % 50 == 0:
            print(f"{i + 1}/{a.n} recherches envoyées")
        time.sleep(a.pause)
    print("Terminé.")


if __name__ == "__main__":
    main()
