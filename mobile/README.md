# PharmaMaroc — application mobile (Expo / React Native)

L'application mobile utilise **la même API** que le site web (FastAPI). Elle ne contient aucune donnée :
tout passe par le serveur qui tourne sur le PC.

| Onglet | Ce qu'il fait | Route de l'API |
|---|---|---|
| 💊 Médicaments | Recherche (fautes, arabe, dosage), fiche, usage, équivalents moins chers, avis 👍/👎 | `/search`, `/medicaments/{code}/equivalents`, `/feedback` |
| 💊 Médicaments | Scanner une ordonnance avec l'appareil photo ou la galerie (imprimée ou écrite à la main) | `POST /ordonnance` |
| 🏥 Hôpitaux | Hôpitaux et centres de santé par région et type, itinéraire Google Maps | `/regions`, `/etablissements` |
| 📍 Pharmacies | Pharmacies proches par GPS (ou par ville), distance, appel, itinéraire, lien des gardes | `/pharmacies` |

## Lancer l'application sur son téléphone

1. Installer **Node.js LTS** (https://nodejs.org) puis, sur le téléphone, l'application **Expo Go** (Play Store ou App Store).
2. Démarrer l'API sur le PC : `docker compose up -d` (ou `uvicorn api.main:app --host 0.0.0.0 --port 8000`).
3. Dans un terminal, dans le dossier `mobile` :
   ```powershell
   npm install
   npx expo start
   ```
4. Scanner le QR code avec Expo Go (Android) ou avec l'appareil photo (iPhone).
5. Au premier lancement, saisir l'adresse du serveur : `http://<IPv4 du PC>:8000` (commande `ipconfig`), puis **Tester** et **Enregistrer**.

Le téléphone et le PC doivent être sur le **même Wi-Fi**, et le pare-feu Windows doit autoriser le port 8000.

## Vérifier que le code compile

```powershell
npx expo export --platform android
```
