import { useState } from "react";

import { useAuth } from "../auth";
import { Lien } from "../components/Lien";
import { useNavigation } from "../navigation";

const LIENS = [
  ["/", "accueil", "Accueil", "grille"],
  ["/predire", "predire", "Prédiction", "cible"],
  ["/historique", "historique", "Historique", "liste"],
  ["/tableau-de-bord", "tableau", "Tableau de bord", "courbe"],
  ["/assistant", "assistant", "Assistant", "bulle"],
  ["/profil", "profil", "Profil", "personne"],
];

function Icone({ nom }) {
  const traits = {
    grille: (
      <>
        <rect x="4" y="4" width="7" height="7" rx="1.5" />
        <rect x="13" y="4" width="7" height="7" rx="1.5" />
        <rect x="4" y="13" width="7" height="7" rx="1.5" />
        <rect x="13" y="13" width="7" height="7" rx="1.5" />
      </>
    ),
    cible: (
      <>
        <circle cx="12" cy="12" r="8" />
        <circle cx="12" cy="12" r="3" />
      </>
    ),
    liste: (
      <>
        <path d="M8 7h12M8 12h12M8 17h12" />
        <path d="M4 7h.01M4 12h.01M4 17h.01" />
      </>
    ),
    courbe: <path d="M4 16c2-6 4-6 6 0s4 6 6 0 4-8 4-8" />,
    bulle: <path d="M5 16.5V7.5A2.5 2.5 0 0 1 7.5 5h9A2.5 2.5 0 0 1 19 7.5v6A2.5 2.5 0 0 1 16.5 16H9l-4 3z" />,
    personne: (
      <>
        <circle cx="12" cy="8" r="3" />
        <path d="M6 19c1.2-3 3.2-4.5 6-4.5S16.8 16 18 19" />
      </>
    ),
    reglages: (
      <>
        <circle cx="12" cy="12" r="3" />
        <path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4" />
      </>
    ),
    sortie: <path d="M10 7V5H5v14h5v-2M10 12h9M16 9l3 3-3 3" />,
    cloche: (
      <>
        <path d="M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15z" />
        <path d="M10 19a2 2 0 0 0 4 0" />
      </>
    ),
    loupe: (
      <>
        <circle cx="11" cy="11" r="6" />
        <path d="M16 16l4 4" />
      </>
    ),
  };
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      {traits[nom]}
    </svg>
  );
}

function initiales(nom) {
  const morceaux = (nom || "?").trim().split(/\s+/).slice(0, 2);
  return morceaux.map((mot) => mot[0]?.toUpperCase() || "").join("");
}

function Marque() {
  return (
    <Lien vers="/" className="porte-marque">
      <svg viewBox="0 0 32 32" aria-hidden="true">
        <circle cx="16" cy="16" r="3.2" />
        <path d="M16 3.5v4.2M16 24.3v4.2M3.5 16h4.2M24.3 16h4.2M6.4 6.4l3 3M22.6 22.6l3 3M25.6 6.4l-3 3M9.4 22.6l-3 3" />
      </svg>
      <strong>EduSmart</strong>
    </Lien>
  );
}

function VisuelChemin() {
  const trace =
    "M40 860 C 30 680, 280 700, 270 540 C 260 390, 40 420, 110 270 C 160 160, 360 140, 430 250 C 510 380, 400 470, 330 520 C 240 590, 200 720, 280 880";
  return (
    <svg className="porte-chemin" viewBox="0 0 560 800" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <defs>
        <filter id="porte-ombre" x="-50%" y="-50%" width="200%" height="200%">
          <feDropShadow dx="0" dy="10" stdDeviation="8" floodColor="#7f9a82" floodOpacity="0.4" />
        </filter>
      </defs>
      <path d={trace} fill="none" stroke="#b7c9b5" strokeWidth="118" strokeLinecap="round" />
      <path d={trace} fill="none" stroke="#d4e3d2" strokeWidth="86" strokeLinecap="round" />
      <path d={trace} fill="none" stroke="#e8f1e7" strokeWidth="52" strokeLinecap="round" />
      <path d={trace} fill="none" stroke="#a9bda8" strokeWidth="2.5" strokeLinecap="butt" strokeDasharray="1 54" />
      <circle cx="372" cy="255" r="26" fill="#f7faf7" filter="url(#porte-ombre)" />
    </svg>
  );
}

export function AppLayout({ children }) {
  const { utilisateur, pret, deconnecter } = useAuth();
  const { route, aller } = useNavigation();
  const [recherche, setRecherche] = useState("");
  const admin = utilisateur?.role === "administrateur";
  const prenom = utilisateur?.nom_complet?.split(" ")[0] || "";

  function envoyerRecherche(event) {
    event.preventDefault();
    const texte = recherche.trim();
    aller(texte ? `/assistant?q=${encodeURIComponent(texte)}` : "/assistant");
  }

  if (!pret) {
    return (
      <div className="toile">
        <p className="panel">Chargement de la session…</p>
      </div>
    );
  }

  if (!utilisateur) {
    return (
      <div className="porte-toile">
        <div className="porte-fenetre">
          <div className="porte-barre" aria-hidden="true">
            <span />
            <span />
            <span />
          </div>
          <div className="porte-corps">
            <section className="porte-form">
              <Marque />
              <div className="porte-centre">{children}</div>
              <p className="porte-copyright">© EduSmart {new Date().getFullYear()}</p>
            </section>
            <aside className="porte-visuel">
              <VisuelChemin />
            </aside>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="toile">
      <div className="cadre">
        <nav className="rail" aria-label="Principal">
            {LIENS.map(([vers, page, libelle, icone]) => (
              <Lien
                key={vers}
                vers={vers}
                className="icone"
                actif={route.page === page || (page === "predire" && route.page === "prediction")}
              >
                <span className="sr">{libelle}</span>
                <Icone nom={icone} />
              </Lien>
            ))}
            {admin && (
              <Lien vers="/admin" className="icone" actif={route.page === "admin"}>
                <span className="sr">Administration</span>
                <Icone nom="reglages" />
              </Lien>
            )}
            <span className="spacer" />
            <button type="button" className="icone" onClick={deconnecter} aria-label="Se déconnecter">
              <Icone nom="sortie" />
            </button>
            <Lien vers="/profil" className="avatar-mini" actif={route.page === "profil"}>
              {initiales(utilisateur.nom_complet)}
            </Lien>
          </nav>
        <div className="colonne">
          <header className="entete">
            <div className="marque">
              <Lien vers="/" className="logo" aria-label="EduSmart">
                <svg viewBox="0 0 48 48" aria-hidden="true">
                  <circle cx="24" cy="24" r="5" />
                  <path d="M24 6v6M24 36v6M6 24h6M36 24h6M11 11l4 4M33 33l4 4M37 11l-4 4M15 33l-4 4" />
                </svg>
              </Lien>
              <div>
                <h1>Bonjour, {prenom} !</h1>
                <p>Suivez votre score, vos habitudes et vos recommandations</p>
              </div>
            </div>
            <div className="outils">
                <form className="recherche" onSubmit={envoyerRecherche}>
                  <input
                    type="search"
                    value={recherche}
                    placeholder="Rechercher…"
                    aria-label="Question pour l'assistant"
                    onChange={(event) => setRecherche(event.target.value)}
                  />
                  <button type="submit" aria-label="Envoyer à l'assistant">
                    <Icone nom="loupe" />
                  </button>
                </form>
                <Lien vers="/assistant" className="rond clair" aria-label="Assistant">
                  <Icone nom="bulle" />
                  <span className="pastille-notif" />
                </Lien>
                <Lien vers="/historique" className="rond clair" aria-label="Historique">
                  <Icone nom="cloche" />
                </Lien>
              </div>
          </header>
          <main className="app-main">{children}</main>
        </div>
      </div>
    </div>
  );
}
