const PAGES = {
  "/": "accueil",
  "/connexion": "connexion",
  "/inscription": "inscription",
  "/mot-de-passe-oublie": "oublie",
  "/reinitialiser-mot-de-passe": "reinitialiser",
  "/predire": "predire",
  "/historique": "historique",
  "/tableau-de-bord": "tableau",
  "/profil": "profil",
  "/assistant": "assistant",
};

const ONGLET_ADMIN = {
  "": "comptes",
  comptes: "comptes",
  donnees: "donnees",
  "profils-faibles": "profils-faibles",
  statistiques: "statistiques",
  predictions: "predictions",
};

export function analyserChemin(href) {
  const url = new URL(href, "http://edusmart.local");
  const chemin = url.pathname.replace(/\/+$/, "") || "/";
  const prediction = chemin.match(/^\/predictions\/(\d+)$/);
  if (prediction) {
    return {
      page: "prediction",
      id: Number(prediction[1]),
      chemin,
      params: url.searchParams,
      onglet: null,
    };
  }
  if (chemin === "/admin" || chemin.startsWith("/admin/")) {
    const reste = chemin.slice("/admin".length).replace(/^\//, "");
    const onglet = ONGLET_ADMIN[reste];
    return {
      page: onglet ? "admin" : "introuvable",
      id: null,
      chemin,
      params: url.searchParams,
      onglet: onglet ?? null,
    };
  }
  return {
    page: PAGES[chemin] ?? "introuvable",
    id: null,
    chemin,
    params: url.searchParams,
    onglet: null,
  };
}

export const PAGES_PUBLIQUES = new Set(["accueil", "connexion", "inscription", "oublie", "reinitialiser", "introuvable"]);
