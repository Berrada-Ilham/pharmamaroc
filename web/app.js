/* PharmaMaroc — interface web.
   Toutes les données viennent de l'API (même serveur) : /search, /medicaments/{code}/equivalents,
   /etablissements, /regions, /feedback, /health. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const API = "";  // même origine que le site

// ---------- Mise en forme ----------
const fmtDH = (v) => v == null ? "Prix non disponible"
  : new Intl.NumberFormat("fr-MA", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v) + " DH";
const fmtUnit = (v) => v == null ? "" : new Intl.NumberFormat("fr-MA", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v) + " DH";
const minus = (s) => (s || "").toLowerCase();
const ACCENTS = { comprime: "comprimé", gelule: "gélule", enrobe: "enrobé", pellicule: "pelliculé",
  secable: "sécable", effervescent: "effervescent", injectable: "injectable", gastro: "gastro",
  resistante: "résistante", resistant: "résistant", lyophilisat: "lyophilisat", ovule: "ovule",
  suppositoire: "suppositoire", creme: "crème", liberation: "libération", prolongee: "prolongée",
  dispersible: "dispersible", sachet: "sachet", granule: "granulé", orodispersible: "orodispersible",
  boite: "boîte", boites: "boîtes" };
const presentation = (s) => minus(s).replace(/[a-z]+/g, (m) => ACCENTS[m] || m);
const forme = (s) => minus(s).replace(/[a-z]+/g, (m) => ACCENTS[m] || m)
  .replace(/^./, (c) => c.toUpperCase());
const unite = (u) => minus(u).replace("mcg", "µg");
function dosage(m) {
  if (!m.dosage) return "";
  const u = (m.unite || "").split("/");
  const uniq = [...new Set(u)];
  return uniq.length === 1 ? `${m.dosage} ${unite(uniq[0])}` : `${m.dosage} ${unite(m.unite)}`;
}
const parUnite = (c) => c ? "par " + c.replace(/^(\w+)/, (m) => ACCENTS[m] || m) : "par boîte";
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(chemin, options) {
  const r = await fetch(API + chemin, options);
  if (!r.ok) throw new Error(`Erreur ${r.status}`);
  return r.json();
}

// ---------- Onglets ----------
document.querySelectorAll(".onglet").forEach((b) => b.addEventListener("click", () => afficherVue(b.dataset.vue)));
function afficherVue(vue) {
  document.querySelectorAll(".onglet").forEach((b) => b.toggleAttribute("aria-current", b.dataset.vue === vue));
  document.querySelectorAll(".onglet[aria-current]").forEach((b) => b.setAttribute("aria-current", "page"));
  $("#vue-medicaments").hidden = vue !== "medicaments";
  $("#vue-etablissements").hidden = vue !== "etablissements";
  if (vue === "etablissements" && !$("#f-region").dataset.charge) chargerRegions();
}

// ---------- Recherche ----------
const champ = $("#q");
let derniereRequete = "";

$("#form-recherche").addEventListener("submit", (e) => { e.preventDefault(); rechercher(champ.value); });
document.querySelectorAll(".exemple").forEach((b) => b.addEventListener("click", () => {
  champ.value = b.textContent; rechercher(b.textContent);
}));
let minuterie;
champ.addEventListener("input", () => {
  clearTimeout(minuterie);
  if (champ.value.trim().length >= 3) minuterie = setTimeout(() => rechercher(champ.value), 350);
});

async function rechercher(q) {
  q = q.trim();
  if (!q || q === derniereRequete) return;
  derniereRequete = q;
  history.replaceState(null, "", "#q=" + encodeURIComponent(q));
  const etat = $("#etat-recherche");
  etat.classList.remove("etat--erreur");
  etat.textContent = "Recherche…";
  try {
    const d = await api(`/search?q=${encodeURIComponent(q)}&k=10`);
    if (q !== derniereRequete) return;  // une recherche plus récente a été lancée
    afficherResultats(d);
  } catch (err) {
    etat.classList.add("etat--erreur");
    etat.textContent = "Le service de recherche ne répond pas. Vérifiez que l'API est lancée, puis réessayez.";
  }
}

function afficherResultats(d) {
  const liste = $("#liste-resultats");
  liste.innerHTML = "";
  $("#etat-recherche").textContent = d.nb_resultats
    ? `${d.nb_resultats} médicaments pour « ${d.requete} ». Choisissez le vôtre pour voir les équivalents.`
    : `Aucun médicament trouvé pour « ${d.requete} ». Vérifiez l'orthographe ou essayez le nom de la molécule.`;
  const tpl = $("#tpl-resultat");
  d.resultats.forEach((m) => {
    const li = tpl.content.firstElementChild.cloneNode(true);
    li.dataset.code = m.code;
    $(".res__nom", li).textContent = m.nom;
    $(".res__details", li).textContent = [dosage(m), forme(m.forme)].filter(Boolean).join(", ");
    const badges = [];
    badges.push(`<span class="badge ${m.type === "Générique" ? "badge--generique" : ""}">${esc(m.type)}</span>`);
    badges.push(`<span class="badge">${m.taux_remboursement ? `Remboursé à ${m.taux_remboursement} %` : "Non remboursé"}</span>`);
    if (m.nb_equivalents > 0) badges.push(`<span class="badge badge--equiv">${m.nb_equivalents} équivalent${m.nb_equivalents > 1 ? "s" : ""}</span>`);
    $(".res__badges", li).innerHTML = badges.join("");
    $(".res__prix", li).innerHTML = `${esc(fmtDH(m.ppv))}${m.presentation ? `<small>${esc(presentation(m.presentation))}</small>` : ""}`;
    $(".res__corps", li).addEventListener("click", () => ouvrirEquivalents(m.code, li));
    li.querySelectorAll(".avis").forEach((b) => b.addEventListener("click", () => envoyerAvis(d.requete, m.code, b)));
    liste.append(li);
  });
}

async function envoyerAvis(requete, code, bouton) {
  bouton.parentElement.querySelectorAll(".avis").forEach((b) => b.setAttribute("aria-pressed", "false"));
  bouton.setAttribute("aria-pressed", "true");
  try {
    await api("/feedback", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ requete, code, utile: bouton.dataset.utile === "true" }) });
    bouton.title = "Merci, votre avis est enregistré";
  } catch { bouton.setAttribute("aria-pressed", "false"); }
}

// ---------- Équivalents ----------
const panneau = $("#panneau");
$("#fermer-panneau").addEventListener("click", fermerPanneau);
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !panneau.hidden) fermerPanneau(); });

function fermerPanneau() {
  panneau.hidden = true;
  $(".disposition").classList.remove("avec-panneau");
  document.querySelectorAll(".res.actif").forEach((x) => x.classList.remove("actif"));
}

async function ouvrirEquivalents(code, li) {
  document.querySelectorAll(".res.actif").forEach((x) => x.classList.remove("actif"));
  li.classList.add("actif");
  $(".disposition").classList.add("avec-panneau");
  panneau.hidden = false;
  const zone = $("#contenu-panneau");
  zone.innerHTML = `<p class="etat">Recherche des équivalents…</p>`;
  try {
    const d = await api(`/medicaments/${encodeURIComponent(code)}/equivalents`);
    zone.innerHTML = rendreEquivalents(d);
    $("#fermer-panneau").focus();
  } catch {
    zone.innerHTML = `<p class="etat etat--erreur">Impossible de charger les équivalents. Réessayez.</p>`;
  }
}

function rendreEquivalents(d) {
  const p = d.produit;
  const demande = d.equivalents.find((e) => e.est_le_produit_demande) || p;
  const mc = d.moins_cher;
  let vignette;
  if (d.nb_equivalents === 0) {
    vignette = `<div class="vignette vignette--neutre">
      <div class="vignette__ligne"><div class="vignette__qui"><strong>${esc(p.nom)}</strong><span>${esc(dosage(p))}</span></div>
      <div class="vignette__ppv">${esc(fmtDH(p.ppv))}</div></div>
      <div class="vignette__gain"><p>Aucun autre produit n'a exactement la même molécule, le même dosage et la même forme dans le référentiel.</p></div></div>`;
  } else if (mc) {
    vignette = `<div class="vignette">
      <div class="vignette__ligne vignette__ligne--avant"><div class="vignette__qui"><strong>${esc(p.nom)}</strong><span>votre médicament, ${esc(p.type)}</span></div>
        <div class="vignette__ppv"><s>${esc(fmtUnit(demande.ppv_unitaire))}</s><small>${esc(parUnite(p.conditionnement))}</small></div></div>
      <div class="vignette__ligne"><div class="vignette__qui"><strong>${esc(mc.nom)}</strong><span>le moins cher, ${esc(mc.type)}</span></div>
        <div class="vignette__ppv">${esc(fmtUnit(mc.ppv_unitaire))}<small>${esc(parUnite(mc.conditionnement))}</small></div></div>
      <div class="vignette__gain"><span class="vignette__pct">−${Math.round(mc.economie_pct)} %</span>
        <p>Soit <strong>${esc(fmtUnit(mc.economie_par_unite))}</strong> de moins ${esc(parUnite(mc.conditionnement))}. Boîte de ${esc(mc.nom)} : ${esc(fmtDH(mc.ppv))}.</p></div></div>`;
  } else {
    vignette = `<div class="vignette vignette--neutre">
      <div class="vignette__ligne"><div class="vignette__qui"><strong>${esc(p.nom)}</strong><span>votre médicament</span></div>
      <div class="vignette__ppv">${esc(fmtUnit(demande.ppv_unitaire) || fmtDH(p.ppv))}<small>${esc(parUnite(p.conditionnement))}</small></div></div>
      <div class="vignette__gain"><span class="vignette__pct">Déjà le moins cher</span>
      <p>Parmi les ${d.nb_equivalents + 1} produits équivalents dont le prix est connu, aucun n'est moins cher à l'unité.</p></div></div>`;
  }

  const lignes = d.equivalents.map((e) => {
    let gain = "";
    if (e.est_le_produit_demande) gain = "votre choix";
    else if (e.economie_pct != null) gain = `<span class="${e.economie_pct > 0 ? "gain-positif" : "gain-negatif"}">${e.economie_pct > 0 ? "−" : "+"}${Math.abs(Math.round(e.economie_pct))} %</span>`;
    return `<tr class="${e.est_le_produit_demande ? "demande" : ""}">
      <td><strong>${esc(e.nom)}</strong><br><span class="etab__lieu">${esc(e.type)}${e.presentation ? ", " + esc(presentation(e.presentation)) : ""}</span></td>
      <td class="num">${esc(fmtDH(e.ppv))}</td>
      <td class="num col-optionnelle">${esc(fmtUnit(e.ppv_unitaire))}</td>
      <td class="num">${gain}</td></tr>`;
  }).join("");

  return `<h2>${esc(p.nom)}</h2>
    <p class="panneau__sous">${esc(p.dci)}, ${esc(dosage(p))}, ${esc(forme(p.forme))}</p>
    ${vignette}
    <p class="prudence"><span aria-hidden="true">⚠️</span><span>Ne changez pas de médicament sans l'avis de votre médecin ou de votre pharmacien. Les prix datent de 2014.</span></p>
    <table class="tableau">
      <caption>${d.nb_equivalents + 1} produits équivalents, du moins cher au plus cher</caption>
      <thead><tr><th>Produit</th><th class="num">Prix boîte</th><th class="num col-optionnelle">Par unité</th><th class="num">Écart</th></tr></thead>
      <tbody>${lignes}</tbody>
    </table>
    <p class="etab__lieu" style="margin-top:.75rem">Équivalent = ${esc(d.regle.toLowerCase())}.</p>`;
}

// ---------- Établissements ----------
async function chargerRegions() {
  const sel = $("#f-region");
  try {
    const regions = await api("/regions");
    regions.forEach((r) => sel.add(new Option(r, r)));
    sel.dataset.charge = "1";
    chercherEtablissements();
  } catch {
    $("#etat-etab").textContent = "Impossible de charger les régions. Vérifiez que l'API est lancée.";
  }
}
$("#form-etab").addEventListener("submit", (e) => { e.preventDefault(); chercherEtablissements(); });
["#f-region", "#f-type"].forEach((s) => $(s).addEventListener("change", chercherEtablissements));

async function chercherEtablissements() {
  const params = new URLSearchParams({ limit: "60" });
  if ($("#f-region").value) params.set("region", $("#f-region").value);
  if ($("#f-type").value) params.set("type", $("#f-type").value);
  if ($("#f-commune").value.trim()) params.set("commune", $("#f-commune").value.trim());
  const etat = $("#etat-etab");
  etat.textContent = "Chargement…";
  try {
    const d = await api("/etablissements?" + params);
    const n = d.nb_resultats;
    etat.textContent = n === 0 ? "Aucun établissement ne correspond. Essayez une autre commune ou une autre région."
      : `${n.toLocaleString("fr-MA")} établissement${n > 1 ? "s" : ""}${n > 60 ? " — les 60 premiers sont affichés, précisez la commune pour affiner" : ""}. ${d.note}`;
    $("#liste-etab").innerHTML = d.etablissements.map((e) => {
      const h = e.type_etablissement === "Hôpital";
      // Beaucoup d'établissements portent seulement le nom du lieu : on précise le type pour que
      // Google Maps trouve l'établissement et pas la ville.
      const deja = /h[oô]pital|chu|centre|dispensaire|clinique|laboratoire|csu|csr/i.test(e.nom);
      const prefixe = deja ? "" : (h ? "Hôpital " : (e.categorie === "DR" ? "Dispensaire " : "Centre de santé "));
      const lieu = encodeURIComponent(`${prefixe}${e.nom}, ${e.commune}, Maroc`);
      const carte = `https://www.google.com/maps/search/?api=1&query=${lieu}`;
      const trajet = `https://www.google.com/maps/dir/?api=1&destination=${lieu}`;
      return `<li class="etab__item"><span class="etab__icone ${h ? "etab__icone--h" : "etab__icone--c"}" title="${esc(e.categorie_libelle)}">${esc(e.categorie)}</span>
        <a class="etab__nom" href="${carte}" target="_blank" rel="noopener">${esc(e.nom)}<span class="visuellement-cache"> (ouvre Google Maps)</span></a>
        <span class="etab__lieu">${esc(e.categorie_libelle)} — ${esc(e.commune)}, ${esc(e.region)}</span>
        <a class="etab__trajet" href="${trajet}" target="_blank" rel="noopener">Itinéraire</a></li>`;
    }).join("");
  } catch {
    etat.textContent = "Le service ne répond pas. Vérifiez que l'API est lancée, puis réessayez.";
  }
}

// ---------- Démarrage ----------
api("/health").then((h) => {
  const m = h.modele || {};
  $("#pied-modele").textContent = `Moteur de recherche : ${m.moteur || "?"}, version ${m.version || "?"} (${m.alias || ""}). `
    + `${h.nb_medicaments.toLocaleString("fr-MA")} médicaments et ${h.nb_etablissements.toLocaleString("fr-MA")} établissements`;
}).catch(() => { $("#pied-modele").textContent = "Moteur de recherche : indisponible."; });

const depart = new URLSearchParams(location.hash.slice(1)).get("q");
if (depart) { champ.value = depart; rechercher(depart); }
