import { erreursChamps, messageDe } from "../lib/erreurs.js";
import { effacerSession, lireJeton } from "./session.js";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "";

export class ApiError extends Error {
  constructor(status, detail) {
    super(messageDe(detail, status));
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.champs = erreursChamps(detail);
  }
}

export async function appeler(chemin, options = {}) {
  const { method = "GET", json, formulaire, auth = true, signal, statutsOk = [] } = options;
  const headers = {};
  const jeton = auth ? lireJeton() : null;
  if (jeton) {
    headers.Authorization = `Bearer ${jeton}`;
  }
  let body;
  if (formulaire instanceof FormData || formulaire instanceof URLSearchParams) {
    body = formulaire;
  } else if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  }
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${chemin}`, { method, headers, body, signal });
  } catch (error) {
    if (error?.name === "AbortError") {
      throw error;
    }
    throw new ApiError(0, "L'API est injoignable. Démarrez le backend, puis réessayez.");
  }
  if (response.status === 204) {
    return null;
  }
  const charge = await response.json().catch(() => ({}));
  if (!response.ok && !statutsOk.includes(response.status)) {
    if (response.status === 401 && jeton) {
      effacerSession();
      window.dispatchEvent(new CustomEvent("edusmart-session-expiree"));
    }
    throw new ApiError(response.status, charge.detail);
  }
  return charge;
}

export function fetchHealth(signal) {
  return appeler("/api/health", { auth: false, signal });
}

export function inscrire(compte) {
  return appeler("/api/auth/register", { method: "POST", json: compte, auth: false });
}

export function connexion(email, motDePasse) {
  return appeler("/api/auth/login", {
    method: "POST",
    formulaire: new URLSearchParams({ username: email, password: motDePasse }),
    auth: false,
  });
}

export function moi() {
  return appeler("/api/auth/me");
}

export function demanderReinitialisation(email) {
  return appeler("/api/auth/password-reset/request", { method: "POST", json: { email }, auth: false });
}

export function confirmerReinitialisation(jeton, nouveauMotDePasse) {
  return appeler("/api/auth/password-reset/confirm", {
    method: "POST",
    json: { jeton, nouveau_mot_de_passe: nouveauMotDePasse },
    auth: false,
  });
}

export function modifierNom(nomComplet) {
  return appeler("/api/users/me", { method: "PATCH", json: { nom_complet: nomComplet } });
}

export function changerMotDePasse(ancien, nouveau) {
  return appeler("/api/users/me/password", {
    method: "POST",
    json: { ancien_mot_de_passe: ancien, nouveau_mot_de_passe: nouveau },
  });
}

export function supprimerCompte() {
  return appeler("/api/users/me", { method: "DELETE" });
}

export function schemaPrediction() {
  return appeler("/api/predictions/schema");
}

export function creerPrediction(saisie) {
  return appeler("/api/predictions", { method: "POST", json: saisie });
}

export function historique(page = 1) {
  return appeler(`/api/predictions/me?page=${page}&taille=20`);
}

export function prediction(id) {
  return appeler(`/api/predictions/${id}`);
}

export function supprimerPrediction(id) {
  return appeler(`/api/predictions/${id}`, { method: "DELETE" });
}

export function recommandations(id) {
  return appeler(`/api/predictions/${id}/recommendations`);
}

export function simuler(corps) {
  return appeler("/api/recommendations/simulation", { method: "POST", json: corps });
}

export function indicateurs() {
  return appeler("/api/dashboard/indicators");
}

export function shapGlobal() {
  return appeler("/api/dashboard/shap-global");
}

export function statistiquesPersonnelles() {
  return appeler("/api/dashboard/me");
}

export function poserQuestion(question, predictionId) {
  return appeler("/api/assistant/questions", {
    method: "POST",
    json: { question, prediction_id: predictionId ?? null },
  });
}

export function comptesAdmin(page = 1) {
  return appeler(`/api/admin/users?page=${page}&taille=20`);
}

export function modifierCompte(id, modification) {
  return appeler(`/api/admin/users/${id}`, { method: "PATCH", json: modification });
}

export function supprimerCompteAdmin(id) {
  return appeler(`/api/admin/users/${id}`, { method: "DELETE" });
}

export function reinitialiserCompte(id) {
  return appeler(`/api/admin/users/${id}/password-reset`, { method: "POST" });
}

export function predictionsAdmin(page = 1) {
  return appeler(`/api/admin/predictions?page=${page}&taille=20`);
}

export function envoyerJeu(fichier) {
  const formulaire = new FormData();
  formulaire.append("fichier", fichier);
  return appeler("/api/admin/dataset", { method: "POST", formulaire, statutsOk: [422] });
}

export function importsJeu(page = 1) {
  return appeler(`/api/admin/dataset?page=${page}&taille=20`);
}

export function recalculerImport(id) {
  return appeler(`/api/admin/dataset/${id}/recalcul`, { method: "POST" });
}

export function revenirJeuReference() {
  return appeler("/api/admin/dataset/actif", { method: "DELETE" });
}

export function profilsFaibles(page = 1) {
  return appeler(`/api/admin/profils-faibles?page=${page}&taille=20`);
}

export function statistiquesPlateforme() {
  return appeler("/api/admin/statistiques");
}
