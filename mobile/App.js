// PharmaMaroc — application mobile (Expo / React Native)
// Elle utilise la même API FastAPI que le site web : /search, /medicaments/{code}/equivalents,
// /ordonnance, /etablissements, /regions, /pharmacies, /feedback, /health.
import { useEffect, useState } from "react";
import {
  ActivityIndicator, Alert, FlatList, KeyboardAvoidingView, Linking, Modal, Platform,
  Pressable, ScrollView, StyleSheet, Switch, Text, TextInput, View,
} from "react-native";
import { StatusBar } from "expo-status-bar";
import { SafeAreaProvider, SafeAreaView } from "react-native-safe-area-context";
import AsyncStorage from "@react-native-async-storage/async-storage";
import * as ImagePicker from "expo-image-picker";
import * as Location from "expo-location";
import { ImageManipulator, SaveFormat } from "expo-image-manipulator";
import { File, UploadType } from "expo-file-system";

// ---------- Couleurs (mêmes que le site) ----------
const C = {
  vert: "#0e6e52", vertClair: "#e3f1ec", safran: "#c98a06", safranClair: "#fbf1d9",
  encre: "#1d2a26", gris: "#5d6b66", ligne: "#dfe5e2", fond: "#f6f8f7", blanc: "#ffffff", rouge: "#b3261e",
};

const CLE_URL = "pharmamaroc_api_url";
const URL_PAR_DEFAUT = "http://192.168.1.10:8000";

const VILLES = [
  ["Rabat", 34.0209, -6.8416], ["Salé", 34.0331, -6.7985], ["Témara", 33.9287, -6.9063],
  ["Kénitra", 34.261, -6.5802], ["Casablanca", 33.5731, -7.5898], ["Fès", 34.0181, -5.0078],
  ["Meknès", 33.8935, -5.5473], ["Marrakech", 31.6295, -7.9811], ["Tanger", 35.7595, -5.834],
  ["Tétouan", 35.5889, -5.3626], ["Agadir", 30.4278, -9.5981], ["Oujda", 34.6814, -1.9086],
];

// ---------- Appels à l'API ----------
async function appelerApi(base, chemin, options = {}, delaiMs = 20000) {
  const ctrl = new AbortController();
  const minuteur = setTimeout(() => ctrl.abort(), delaiMs);
  try {
    const r = await fetch(base.replace(/\/+$/, "") + chemin, { ...options, signal: ctrl.signal });
    const texte = await r.text();
    let donnees = null;
    try { donnees = JSON.parse(texte); } catch { /* réponse non JSON */ }
    if (!r.ok) {
      const detail = donnees?.detail;
      throw new Error(typeof detail === "string" ? detail : `Erreur ${r.status}`);
    }
    if (donnees === null) throw new Error("Réponse inattendue du serveur : vérifiez l'adresse dans ⚙️ (sans /health à la fin).");
    return donnees;
  } catch (e) {
    if (e.name === "AbortError") throw new Error("Le serveur met trop de temps à répondre.");
    if (/network request failed|fetch failed|canceled|cancelled/i.test(e.message || ""))
      throw new Error("Serveur injoignable. Vérifiez l'adresse dans ⚙️ et que le téléphone est sur le même Wi-Fi que le PC.");
    throw e;
  } finally {
    clearTimeout(minuteur);
  }
}

const prix = (v) => (v == null ? "prix non renseigné" : `${Number(v).toFixed(2)} DH`);

// ---------- Petits composants ----------
function Bouton({ titre, onPress, variante = "plein", desactive, style }) {
  const plein = variante === "plein";
  return (
    <Pressable
      onPress={onPress}
      disabled={desactive}
      accessibilityRole="button"
      style={({ pressed }) => [
        s.bouton, plein ? s.boutonPlein : s.boutonContour,
        (pressed || desactive) && { opacity: 0.6 }, style,
      ]}
    >
      <Text style={[s.boutonTexte, !plein && { color: C.vert }]}>{titre}</Text>
    </Pressable>
  );
}

function Puce({ texte, actif, onPress }) {
  return (
    <Pressable onPress={onPress} style={[s.puce, actif && s.puceActive]}>
      <Text style={[s.puceTexte, actif && { color: C.blanc }]}>{texte}</Text>
    </Pressable>
  );
}

function Etat({ chargement, erreur, vide }) {
  if (chargement) return <ActivityIndicator style={{ marginTop: 24 }} color={C.vert} size="large" />;
  if (erreur) return <Text style={s.erreur}>{erreur}</Text>;
  if (vide) return <Text style={s.vide}>{vide}</Text>;
  return null;
}

// ---------- Onglet Médicaments ----------
function OngletMedicaments({ api }) {
  const [q, setQ] = useState("");
  const [resultats, setResultats] = useState(null);
  const [chargement, setChargement] = useState(false);
  const [erreur, setErreur] = useState("");
  const [manuscrite, setManuscrite] = useState(false);
  const [ordo, setOrdo] = useState(null);
  const [lecture, setLecture] = useState(false);
  const [detail, setDetail] = useState(null);

  async function chercher(texte = q) {
    const requete = texte.trim();
    if (!requete) return;
    setChargement(true); setErreur("");
    try {
      const d = await appelerApi(api, `/search?q=${encodeURIComponent(requete)}&k=10`);
      setResultats(Array.isArray(d.resultats) ? d.resultats : []);
    } catch (e) { setErreur(e.message); setResultats(null); }
    finally { setChargement(false); }
  }

  async function scanner(source) {
    const autorisation = source === "camera"
      ? await ImagePicker.requestCameraPermissionsAsync()
      : await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!autorisation.granted) {
      Alert.alert("Autorisation refusée", "Autorisez l'accès dans les réglages du téléphone pour scanner une ordonnance.");
      return;
    }
    const options = { mediaTypes: ["images"], quality: 0.8 };
    const choix = source === "camera"
      ? await ImagePicker.launchCameraAsync(options)
      : await ImagePicker.launchImageLibraryAsync(options);
    if (choix.canceled || !choix.assets?.length) return;

    const image = choix.assets[0];
    setLecture(true); setErreur(""); setOrdo(null);

    // Conversion en JPEG (les iPhone donnent souvent du HEIC) et réduction de taille
    let uriJpeg = image.uri;
    try {
      let ctx = ImageManipulator.manipulate(image.uri);
      if ((image.width || 0) > 2000) ctx = ctx.resize({ width: 2000 });
      const rendu = await ctx.renderAsync();
      const sortie = await rendu.saveAsync({ format: SaveFormat.JPEG, compress: 0.85 });
      uriJpeg = sortie.uri;
    } catch {
      setLecture(false);
      setErreur("Impossible de préparer la photo. Réessayez avec une autre image.");
      return;
    }

    try {
      const envoi = new File(uriJpeg).upload(`${api.replace(/\/+$/, "")}/ordonnance`, {
        httpMethod: "POST",
        uploadType: UploadType.MULTIPART,
        fieldName: "fichier",
        mimeType: "image/jpeg",
        parameters: {
          manuscrite: manuscrite ? "true" : "false",
          consentement: manuscrite ? "true" : "false",
        },
      });
      const delai = new Promise((_, rejeter) =>
        setTimeout(() => rejeter(new Error("Le serveur met trop de temps à répondre.")), 90000));
      const rep = await Promise.race([envoi, delai]);
      let d = null;
      try { d = JSON.parse(rep.body); } catch { /* réponse non JSON */ }
      if (rep.status < 200 || rep.status >= 300) {
        throw new Error(typeof d?.detail === "string" ? d.detail : `Erreur ${rep.status}`);
      }
      if (!d) throw new Error("Réponse inattendue du serveur : vérifiez l'adresse dans ⚙️.");
      setOrdo(d);
      const premier = d.noms_lus?.[0]?.texte || d.medicaments?.[0]?.nom;
      if (premier) { setQ(premier); chercher(premier); }
    } catch (e) {
      setErreur(/network|fetch|canceled|cancelled|connect/i.test(e.message || "")
        ? "Serveur injoignable. Vérifiez l'adresse dans ⚙️." : e.message);
    }
    finally { setLecture(false); }
  }

  const entete = (
    <View>
      <View style={s.ligneRecherche}>
        <TextInput
          style={s.champ}
          value={q}
          onChangeText={setQ}
          placeholder="Nom, molécule ou dosage (ex. doliprane 1000)"
          placeholderTextColor={C.gris}
          returnKeyType="search"
          onSubmitEditing={() => chercher()}
          autoCorrect={false}
        />
        <Bouton titre="Chercher" onPress={() => chercher()} />
      </View>

      <View style={s.carteScan}>
        <Text style={s.titreBloc}>Scanner une ordonnance</Text>
        <View style={s.ligne}>
          <Bouton titre="📷 Photographier" onPress={() => scanner("camera")} desactive={lecture} style={{ flex: 1 }} />
          <Bouton titre="🖼️ Galerie" variante="contour" onPress={() => scanner("galerie")} desactive={lecture} style={{ flex: 1 }} />
        </View>
        <View style={[s.ligne, { justifyContent: "space-between", marginTop: 10 }]}>
          <Text style={s.texte}>Ordonnance écrite à la main</Text>
          <Switch value={manuscrite} onValueChange={setManuscrite}
            trackColor={{ true: C.vert, false: C.ligne }} thumbColor={C.blanc} />
        </View>
        {lecture && (
          <View style={[s.ligne, { marginTop: 10 }]}>
            <ActivityIndicator color={C.vert} />
            <Text style={s.petit}>Lecture de l'ordonnance{manuscrite ? " par l'IA (quelques secondes)" : ""}…</Text>
          </View>
        )}
      </View>

      {ordo && (
        <View style={s.carteOrdo}>
          <Text style={s.titreBloc}>
            {ordo.noms_lus?.length || ordo.nb_medicaments
              ? `Médicaments lus (${ordo.methode === "ia-vision" ? "IA" : "OCR"})`
              : "Aucun médicament reconnu"}
          </Text>
          <View style={s.puces}>
            {(ordo.noms_lus?.length ? ordo.noms_lus.map((n) => n.texte) : (ordo.medicaments || []).map((m) => m.nom))
              .map((nom, i) => (
                <Puce key={`${nom}-${i}`} texte={nom} actif={q === nom} onPress={() => { setQ(nom); chercher(nom); }} />
              ))}
          </View>
          <Text style={s.petit}>Touchez un nom pour le chercher. {ordo.confidentialite}</Text>
        </View>
      )}
      <Etat chargement={chargement} erreur={erreur}
        vide={resultats && resultats.length === 0 ? "Aucun médicament trouvé. Essayez une autre orthographe." : ""} />
    </View>
  );

  return (
    <>
      <FlatList
        data={resultats || []}
        keyExtractor={(m) => m.code}
        ListHeaderComponent={entete}
        contentContainerStyle={s.liste}
        keyboardShouldPersistTaps="handled"
        renderItem={({ item: m }) => (
          <Pressable style={s.carte} onPress={() => setDetail(m)}>
            <View style={[s.ligne, { justifyContent: "space-between" }]}>
              <Text style={s.nom}>{m.nom}</Text>
              <Text style={[s.badge, m.type === "Générique" ? s.badgeGenerique : s.badgePrinceps]}>{m.type || "—"}</Text>
            </View>
            <Text style={s.texte}>{[m.dci, m.dosage && `${m.dosage} ${m.unite || ""}`, m.forme].filter(Boolean).join(" • ")}</Text>
            <View style={[s.ligne, { justifyContent: "space-between", marginTop: 6 }]}>
              <Text style={s.prix}>{prix(m.ppv)}</Text>
              {m.taux_remboursement != null && <Text style={s.petit}>Remboursé {m.taux_remboursement}%</Text>}
            </View>
            {m.usages?.length > 0 && (
              <View style={s.puces}>
                {(m.usages || []).slice(0, 2).map((u) => <Text key={u.code_atc} style={s.usage}>{u.groupe}</Text>)}
              </View>
            )}
            {m.nb_equivalents > 0 && (
              <Text style={s.lien}>{m.nb_equivalents} équivalent(s) : comparer les prix</Text>
            )}
          </Pressable>
        )}
      />
      <FicheMedicament api={api} med={detail} requete={q} onFermer={() => setDetail(null)} />
    </>
  );
}

function FicheMedicament({ api, med, requete, onFermer }) {
  const [donnees, setDonnees] = useState(null);
  const [erreur, setErreur] = useState("");
  const [avis, setAvis] = useState(null);

  useEffect(() => {
    if (!med) return;
    setDonnees(null); setErreur(""); setAvis(null);
    appelerApi(api, `/medicaments/${encodeURIComponent(med.code)}/equivalents`)
      .then(setDonnees).catch((e) => setErreur(e.message));
  }, [med, api]);

  async function donnerAvis(utile) {
    setAvis(utile);
    try {
      await appelerApi(api, "/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ requete: requete || med.nom, code: med.code, utile }),
      });
    } catch { /* l'avis est facultatif */ }
  }

  return (
    <Modal visible={!!med} animationType="slide" onRequestClose={onFermer} presentationStyle="pageSheet">
      <SafeAreaView style={{ flex: 1, backgroundColor: C.fond }}>
        <View style={s.barreFiche}>
          <Text style={s.titreFiche} numberOfLines={1}>{med?.nom}</Text>
          <Pressable onPress={onFermer} hitSlop={12}><Text style={s.fermer}>Fermer</Text></Pressable>
        </View>
        <ScrollView contentContainerStyle={s.liste}>
          {med && (
            <View style={s.carte}>
              <Text style={s.texte}>{[med.dci, med.dosage && `${med.dosage} ${med.unite || ""}`, med.forme].filter(Boolean).join(" • ")}</Text>
              <Text style={[s.prix, { marginTop: 6 }]}>{prix(med.ppv)}</Text>
              {med.presentation ? <Text style={s.petit}>{med.presentation}</Text> : null}
            </View>
          )}

          {med?.usages?.length > 0 && (
            <View style={s.carte}>
              <Text style={s.titreBloc}>À quoi sert ce médicament ?</Text>
              {(med.usages || []).map((u) => (
                <View key={u.code_atc} style={{ marginTop: 6 }}>
                  <Text style={s.nomPetit}>{u.groupe}</Text>
                  <Text style={s.texte}>{u.explication}</Text>
                </View>
              ))}
            </View>
          )}

          <Etat chargement={!donnees && !erreur} erreur={erreur} />
          {donnees && (
            <View style={s.carte}>
              <Text style={s.titreBloc}>Équivalents ({donnees.nb_equivalents})</Text>
              <Text style={s.petit}>{donnees.regle}</Text>
              {donnees.moins_cher && !donnees.moins_cher.est_le_produit_demande && donnees.moins_cher.economie_pct > 0 && (
                <View style={s.vignette}>
                  <Text style={s.vignetteTitre}>Le moins cher : {donnees.moins_cher.nom}</Text>
                  <Text style={s.texte}>
                    {prix(donnees.moins_cher.ppv)} — économie de {donnees.moins_cher.economie_pct.toFixed(0)} % par {donnees.moins_cher.conditionnement || "unité"}
                  </Text>
                </View>
              )}
              {(donnees.equivalents || []).map((e) => (
                <View key={e.code} style={s.ligneEquiv}>
                  <View style={{ flex: 1 }}>
                    <Text style={[s.nomPetit, e.est_le_produit_demande && { color: C.vert }]}>
                      {e.nom}{e.est_le_produit_demande ? " (ce produit)" : ""}
                    </Text>
                    <Text style={s.petit}>{e.type} • {e.presentation || ""}</Text>
                  </View>
                  <View style={{ alignItems: "flex-end" }}>
                    <Text style={s.prixPetit}>{prix(e.ppv)}</Text>
                    {e.economie_pct > 0 && <Text style={s.economie}>−{e.economie_pct.toFixed(0)} %</Text>}
                  </View>
                </View>
              ))}
              {donnees.nb_equivalents === 0 && <Text style={s.texte}>Aucun autre produit strictement équivalent.</Text>}
            </View>
          )}

          <View style={s.carte}>
            <Text style={s.texte}>Ce résultat vous a-t-il aidé ?</Text>
            {avis === null ? (
              <View style={[s.ligne, { marginTop: 8 }]}>
                <Bouton titre="👍 Oui" variante="contour" onPress={() => donnerAvis(true)} style={{ flex: 1 }} />
                <Bouton titre="👎 Non" variante="contour" onPress={() => donnerAvis(false)} style={{ flex: 1 }} />
              </View>
            ) : <Text style={s.petit}>Merci, votre avis améliore la recherche.</Text>}
          </View>
          <Text style={s.avertissement}>{donnees?.avertissement}</Text>
        </ScrollView>
      </SafeAreaView>
    </Modal>
  );
}

// ---------- Onglet Hôpitaux ----------
function OngletHopitaux({ api }) {
  const [regions, setRegions] = useState([]);
  const [region, setRegion] = useState("");
  const [type, setType] = useState("");
  const [q, setQ] = useState("");
  const [liste, setListe] = useState(null);
  const [chargement, setChargement] = useState(false);
  const [erreur, setErreur] = useState("");

  useEffect(() => {
    appelerApi(api, "/regions").then((d) => setRegions(Array.isArray(d) ? d : [])).catch((e) => setErreur(e.message));
  }, [api]);

  async function chercher() {
    setChargement(true); setErreur("");
    const p = new URLSearchParams({ limit: "100" });
    if (region) p.append("region", region);
    if (type) p.append("type", type);
    if (q.trim()) p.append("q", q.trim());
    try {
      const d = await appelerApi(api, `/etablissements?${p.toString()}`);
      setListe(Array.isArray(d.etablissements) ? d.etablissements : []);
    } catch (e) { setErreur(e.message); }
    finally { setChargement(false); }
  }

  useEffect(() => { chercher(); }, [region, type, api]); // eslint-disable-line react-hooks/exhaustive-deps

  const ouvrirCarte = (e) => {
    const lieu = encodeURIComponent(`${e.nom}, ${e.commune}, Maroc`);
    Linking.openURL(`https://www.google.com/maps/dir/?api=1&destination=${lieu}`);
  };

  return (
    <FlatList
      data={liste || []}
      keyExtractor={(e, i) => `${e.nom}-${e.commune}-${i}`}
      contentContainerStyle={s.liste}
      keyboardShouldPersistTaps="handled"
      ListHeaderComponent={
        <View>
          <View style={s.ligneRecherche}>
            <TextInput style={s.champ} value={q} onChangeText={setQ} placeholder="Nom ou ville (ex. Ibn Sina)"
              placeholderTextColor={C.gris} returnKeyType="search" onSubmitEditing={chercher} />
            <Bouton titre="Chercher" onPress={chercher} />
          </View>
          <View style={s.puces}>
            {[["", "Tous"], ["Hôpital", "Hôpitaux"], ["Soins de santé primaire", "Centres de santé"]].map(([v, t]) => (
              <Puce key={t} texte={t} actif={type === v} onPress={() => setType(v)} />
            ))}
          </View>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginVertical: 6 }}>
            <Puce texte="Toutes les régions" actif={!region} onPress={() => setRegion("")} />
            {(regions || []).map((r) => <Puce key={r} texte={r} actif={region === r} onPress={() => setRegion(r)} />)}
          </ScrollView>
          <Etat chargement={chargement} erreur={erreur} vide={liste && liste.length === 0 ? "Aucun établissement pour ces filtres." : ""} />
          {liste && liste.length > 0 && <Text style={s.petit}>{liste.length} établissement(s) — localisation au niveau de la commune.</Text>}
        </View>
      }
      renderItem={({ item: e }) => (
        <View style={s.carte}>
          <Text style={s.nom}>{e.nom}</Text>
          <Text style={s.texte}>{e.categorie_libelle}</Text>
          <Text style={s.petit}>{[e.commune, e.delegation, e.region].filter(Boolean).join(", ")}</Text>
          <Bouton titre="🧭 Itinéraire" variante="contour" onPress={() => ouvrirCarte(e)} style={{ marginTop: 8, alignSelf: "flex-start" }} />
        </View>
      )}
    />
  );
}

// ---------- Onglet Pharmacies ----------
function OngletPharmacies({ api }) {
  const [rayon, setRayon] = useState(3000);
  const [position, setPosition] = useState(null);
  const [donnees, setDonnees] = useState(null);
  const [chargement, setChargement] = useState(false);
  const [erreur, setErreur] = useState("");

  async function chercher(lat, lon, libelle, r = rayon) {
    setPosition({ lat, lon, libelle });
    setChargement(true); setErreur("");
    try {
      const d = await appelerApi(api, `/pharmacies?lat=${lat}&lon=${lon}&rayon=${r}&limite=30`, {}, 40000);
      setDonnees(d);
    } catch (e) { setErreur(e.message); setDonnees(null); }
    finally { setChargement(false); }
  }

  async function meLocaliser() {
    setErreur("");
    const { granted } = await Location.requestForegroundPermissionsAsync();
    if (!granted) { setErreur("Localisation refusée : choisissez une ville ci-dessous."); return; }
    setChargement(true);
    try {
      const pos = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced });
      const { latitude, longitude } = pos.coords;
      if (latitude < 20 || latitude > 37 || longitude < -18 || longitude > 0) {
        setChargement(false);
        setErreur("Votre position est hors du Maroc : choisissez une ville ci-dessous.");
        return;
      }
      await chercher(latitude.toFixed(5), longitude.toFixed(5), "Ma position");
    } catch {
      setChargement(false);
      setErreur("Position introuvable (GPS désactivé ?) : choisissez une ville ci-dessous.");
    }
  }

  function changerRayon(r) {
    setRayon(r);
    if (position) chercher(position.lat, position.lon, position.libelle, r);
  }

  return (
    <FlatList
      data={donnees?.pharmacies || []}
      keyExtractor={(p, i) => `${p.nom}-${p.latitude}-${i}`}
      contentContainerStyle={s.liste}
      ListHeaderComponent={
        <View>
          <Bouton titre="📍 Pharmacies autour de moi" onPress={meLocaliser} desactive={chargement} />
          <Text style={[s.petit, { marginTop: 10 }]}>Ou choisissez une ville :</Text>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginVertical: 6 }}>
            {VILLES.map(([nom, lat, lon]) => (
              <Puce key={nom} texte={nom} actif={position?.libelle === nom} onPress={() => chercher(lat, lon, nom)} />
            ))}
          </ScrollView>
          <View style={s.puces}>
            {[1000, 3000, 5000, 10000].map((r) => (
              <Puce key={r} texte={`${r / 1000} km`} actif={rayon === r} onPress={() => changerRayon(r)} />
            ))}
          </View>
          <Etat chargement={chargement} erreur={erreur}
            vide={donnees && donnees.nb_resultats === 0 ? "Aucune pharmacie connue dans ce rayon : élargissez la recherche." : ""} />
          {donnees && (
            <View style={s.vignette}>
              <Text style={s.vignetteTitre}>Pharmacies de garde</Text>
              <Text style={s.texte}>{donnees.note_garde}</Text>
              <Pressable onPress={() => Linking.openURL(donnees.lien_pharmacies_de_garde)}>
                <Text style={s.lien}>Voir les pharmacies de garde du jour</Text>
              </Pressable>
            </View>
          )}
          {donnees?.nb_resultats > 0 && (
            <Text style={s.petit}>{donnees.nb_resultats} pharmacie(s) près de : {position?.libelle}</Text>
          )}
        </View>
      }
      ListFooterComponent={donnees ? <Text style={s.avertissement}>{donnees.source}</Text> : null}
      renderItem={({ item: p }) => (
        <View style={s.carte}>
          <View style={[s.ligne, { justifyContent: "space-between" }]}>
            <Text style={[s.nom, { flex: 1 }]}>{p.nom}</Text>
            <Text style={s.distance}>{p.distance_m < 1000 ? `${p.distance_m} m` : `${(p.distance_m / 1000).toFixed(1)} km`}</Text>
          </View>
          {p.nom_ar && p.nom_ar !== p.nom ? <Text style={s.texte}>{p.nom_ar}</Text> : null}
          {p.adresse ? <Text style={s.petit}>{p.adresse}</Text> : null}
          {p.ouverte_24h && <Text style={[s.badge, s.badgeGenerique, { alignSelf: "flex-start", marginTop: 4 }]}>Ouverte 24h/24</Text>}
          {p.horaires && !p.ouverte_24h ? <Text style={s.petit}>Horaires : {p.horaires}</Text> : null}
          <View style={[s.ligne, { marginTop: 8 }]}>
            <Bouton titre="🧭 Itinéraire" onPress={() => Linking.openURL(p.itineraire)} style={{ flex: 1 }} />
            {p.telephone ? (
              <Bouton titre="📞 Appeler" variante="contour" style={{ flex: 1 }}
                onPress={() => Linking.openURL(`tel:${p.telephone.split(";")[0].replace(/\s/g, "")}`)} />
            ) : null}
          </View>
        </View>
      )}
    />
  );
}

// ---------- Réglage de l'adresse du serveur ----------
function Reglages({ visible, url, onEnregistrer, onFermer }) {
  const [valeur, setValeur] = useState(url);
  const [test, setTest] = useState("");
  useEffect(() => { setValeur(url); setTest(""); }, [url, visible]);

  async function tester() {
    setTest("Test en cours…");
    try {
      const d = await appelerApi(valeur.trim(), "/health", {}, 8000);
      setTest(`✅ Connecté : ${d.nb_medicaments} médicaments, ${d.nb_etablissements} établissements.`);
    } catch (e) { setTest(`❌ ${e.message}`); }
  }

  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onFermer}>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={s.voile}>
        <View style={s.boite}>
          <Text style={s.titreBloc}>Adresse du serveur PharmaMaroc</Text>
          <Text style={s.petit}>Sur le PC, tapez ipconfig et notez l'« Adresse IPv4 ». Exemple : http://192.168.1.10:8000</Text>
          <TextInput style={[s.champ, { marginVertical: 10 }]} value={valeur} onChangeText={setValeur}
            autoCapitalize="none" autoCorrect={false} keyboardType="url" />
          {test ? <Text style={s.texte}>{test}</Text> : null}
          <View style={[s.ligne, { marginTop: 12 }]}>
            <Bouton titre="Tester" variante="contour" onPress={tester} style={{ flex: 1 }} />
            <Bouton titre="Enregistrer" onPress={() => onEnregistrer(valeur.trim())} style={{ flex: 1 }} />
          </View>
          <Pressable onPress={onFermer} style={{ marginTop: 12, alignSelf: "center" }}>
            <Text style={s.lien}>Annuler</Text>
          </Pressable>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

// ---------- Application ----------
const ONGLETS = [
  { id: "medicaments", titre: "Médicaments", icone: "💊" },
  { id: "hopitaux", titre: "Hôpitaux", icone: "🏥" },
  { id: "pharmacies", titre: "Pharmacies", icone: "📍" },
];

export default function App() {
  const [onglet, setOnglet] = useState("medicaments");
  const [api, setApi] = useState(URL_PAR_DEFAUT);
  const [reglages, setReglages] = useState(false);

  useEffect(() => {
    AsyncStorage.getItem(CLE_URL).then((u) => {
      if (u) setApi(u); else setReglages(true);
    }).catch(() => setReglages(true));
  }, []);

  async function enregistrerUrl(u) {
    const propre = /^https?:\/\//.test(u) ? u : `http://${u}`;
    setApi(propre);
    setReglages(false);
    try { await AsyncStorage.setItem(CLE_URL, propre); } catch { /* sans gravité */ }
  }

  return (
    <SafeAreaProvider>
      <SafeAreaView style={s.ecran} edges={["top", "bottom"]}>
        <StatusBar style="light" />
        <View style={s.entete}>
          <View>
            <Text style={s.marque}>PharmaMaroc</Text>
            <Text style={s.slogan}>Médicaments, génériques et soins près de vous</Text>
          </View>
          <Pressable onPress={() => setReglages(true)} hitSlop={12} accessibilityLabel="Réglages du serveur">
            <Text style={{ fontSize: 22 }}>⚙️</Text>
          </Pressable>
        </View>

        <View style={{ flex: 1 }}>
          {onglet === "medicaments" && <OngletMedicaments api={api} />}
          {onglet === "hopitaux" && <OngletHopitaux api={api} />}
          {onglet === "pharmacies" && <OngletPharmacies api={api} />}
        </View>

        <View style={s.onglets}>
          {ONGLETS.map((o) => (
            <Pressable key={o.id} style={s.onglet} onPress={() => setOnglet(o.id)} accessibilityRole="tab"
              accessibilityState={{ selected: onglet === o.id }}>
              <Text style={{ fontSize: 20, opacity: onglet === o.id ? 1 : 0.5 }}>{o.icone}</Text>
              <Text style={[s.ongletTexte, onglet === o.id && s.ongletActif]}>{o.titre}</Text>
            </Pressable>
          ))}
        </View>

        <Reglages visible={reglages} url={api} onEnregistrer={enregistrerUrl} onFermer={() => setReglages(false)} />
      </SafeAreaView>
    </SafeAreaProvider>
  );
}

// ---------- Styles ----------
const s = StyleSheet.create({
  ecran: { flex: 1, backgroundColor: C.vert },
  entete: {
    backgroundColor: C.vert, paddingHorizontal: 16, paddingVertical: 12,
    flexDirection: "row", justifyContent: "space-between", alignItems: "center",
  },
  marque: { color: C.blanc, fontSize: 22, fontWeight: "800" },
  slogan: { color: "#cfe7de", fontSize: 12 },
  liste: { padding: 14, paddingBottom: 30, backgroundColor: C.fond, flexGrow: 1 },
  ligne: { flexDirection: "row", alignItems: "center", gap: 8 },
  ligneRecherche: { flexDirection: "row", gap: 8, marginBottom: 12 },
  champ: {
    flex: 1, backgroundColor: C.blanc, borderWidth: 1, borderColor: C.ligne, borderRadius: 10,
    paddingHorizontal: 12, paddingVertical: 10, fontSize: 15, color: C.encre,
  },
  bouton: { borderRadius: 10, paddingVertical: 11, paddingHorizontal: 14, alignItems: "center", justifyContent: "center" },
  boutonPlein: { backgroundColor: C.vert },
  boutonContour: { borderWidth: 1.5, borderColor: C.vert, backgroundColor: C.blanc },
  boutonTexte: { color: C.blanc, fontWeight: "700", fontSize: 14 },
  carte: { backgroundColor: C.blanc, borderRadius: 12, padding: 14, marginBottom: 10, borderWidth: 1, borderColor: C.ligne },
  carteScan: { backgroundColor: C.vertClair, borderRadius: 12, padding: 14, marginBottom: 12 },
  carteOrdo: { backgroundColor: C.blanc, borderRadius: 12, padding: 14, marginBottom: 12, borderLeftWidth: 4, borderLeftColor: C.safran },
  titreBloc: { fontSize: 16, fontWeight: "700", color: C.encre, marginBottom: 6 },
  nom: { fontSize: 16, fontWeight: "700", color: C.encre },
  nomPetit: { fontSize: 14, fontWeight: "700", color: C.encre },
  texte: { fontSize: 14, color: C.encre, lineHeight: 20 },
  petit: { fontSize: 12, color: C.gris, lineHeight: 17 },
  prix: { fontSize: 16, fontWeight: "800", color: C.vert },
  prixPetit: { fontSize: 14, fontWeight: "700", color: C.vert },
  economie: { fontSize: 12, fontWeight: "700", color: C.safran },
  distance: { fontSize: 14, fontWeight: "700", color: C.safran },
  lien: { color: C.vert, fontWeight: "700", marginTop: 6, textDecorationLine: "underline" },
  badge: { fontSize: 11, fontWeight: "700", paddingHorizontal: 8, paddingVertical: 3, borderRadius: 6, overflow: "hidden" },
  badgeGenerique: { backgroundColor: C.vertClair, color: C.vert },
  badgePrinceps: { backgroundColor: C.safranClair, color: "#7a5300" },
  usage: { fontSize: 12, color: C.vert, backgroundColor: C.vertClair, paddingHorizontal: 8, paddingVertical: 3, borderRadius: 6, overflow: "hidden" },
  puces: { flexDirection: "row", flexWrap: "wrap", gap: 6, marginVertical: 6 },
  puce: { borderWidth: 1, borderColor: C.vert, borderRadius: 16, paddingHorizontal: 12, paddingVertical: 6, marginRight: 6, backgroundColor: C.blanc },
  puceActive: { backgroundColor: C.vert },
  puceTexte: { color: C.vert, fontSize: 13, fontWeight: "600" },
  vignette: { backgroundColor: C.safranClair, borderRadius: 10, padding: 12, marginVertical: 8 },
  vignetteTitre: { fontWeight: "800", color: "#7a5300", marginBottom: 2 },
  ligneEquiv: { flexDirection: "row", paddingVertical: 8, borderTopWidth: 1, borderTopColor: C.ligne, gap: 8 },
  erreur: { color: C.rouge, marginVertical: 12, fontSize: 14 },
  vide: { color: C.gris, marginVertical: 12, fontSize: 14, textAlign: "center" },
  avertissement: { fontSize: 11, color: C.gris, marginTop: 8, fontStyle: "italic" },
  onglets: { flexDirection: "row", backgroundColor: C.blanc, borderTopWidth: 1, borderTopColor: C.ligne },
  onglet: { flex: 1, alignItems: "center", paddingVertical: 8 },
  ongletTexte: { fontSize: 12, color: C.gris, marginTop: 2 },
  ongletActif: { color: C.vert, fontWeight: "800" },
  barreFiche: {
    flexDirection: "row", justifyContent: "space-between", alignItems: "center", padding: 16,
    backgroundColor: C.blanc, borderBottomWidth: 1, borderBottomColor: C.ligne,
  },
  titreFiche: { fontSize: 18, fontWeight: "800", color: C.encre, flex: 1, marginRight: 12 },
  fermer: { color: C.vert, fontWeight: "700", fontSize: 15 },
  voile: { flex: 1, backgroundColor: "rgba(0,0,0,0.45)", justifyContent: "center", padding: 20 },
  boite: { backgroundColor: C.blanc, borderRadius: 14, padding: 18 },
});
