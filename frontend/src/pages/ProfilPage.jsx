import { useState } from "react";

import { useAuth } from "../auth";
import { MessageErreur } from "../components/Avertissement";
import { useNavigation } from "../navigation";
import * as api from "../services/api";

export function ProfilPage() {
  const { utilisateur, setUtilisateur, deconnecter } = useAuth();
  const { aller } = useNavigation();
  const [nom, setNom] = useState(utilisateur.nom_complet);
  const [ancien, setAncien] = useState("");
  const [nouveau, setNouveau] = useState("");
  const [message, setMessage] = useState("");
  const [erreur, setErreur] = useState(null);

  async function enregistrerNom(event) {
    event.preventDefault();
    setErreur(null);
    try {
      const compte = await api.modifierNom(nom);
      setUtilisateur(compte);
      setMessage("Nom enregistré.");
    } catch (error) {
      setErreur(error);
    }
  }

  async function enregistrerMotDePasse(event) {
    event.preventDefault();
    setErreur(null);
    try {
      await api.changerMotDePasse(ancien, nouveau);
      setAncien("");
      setNouveau("");
      setMessage("Mot de passe modifié.");
    } catch (error) {
      setErreur(error);
    }
  }

  async function supprimer() {
    if (!window.confirm("Supprimer définitivement le compte et toutes ses prédictions ?")) {
      return;
    }
    try {
      await api.supprimerCompte();
      deconnecter();
      aller("/");
    } catch (error) {
      setErreur(error);
    }
  }

  const initiales = utilisateur.nom_complet
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((mot) => mot[0]?.toUpperCase() || "")
    .join("");
  const role = utilisateur.role === "administrateur" ? "Administrateur" : "Étudiant";

  return (
    <div className="profil-page">
      {(erreur || message) && (
        <div className="profil-alerte">
          <MessageErreur erreur={erreur} />
          {message && <p className="succes">{message}</p>}
        </div>
      )}
      <section className="carte profil-identite">
        <div className="entete-profil">
          <div className="avatar-grand" aria-hidden="true">
            {initiales}
          </div>
          <div>
            <h2>{utilisateur.nom_complet}</h2>
            <p className="email">{utilisateur.email}</p>
            <p className="meta">{role}</p>
          </div>
        </div>
        <form onSubmit={enregistrerNom} className="formulaire">
          <label className="champ" htmlFor="nom">
            <span>Nom complet</span>
            <input id="nom" value={nom} onChange={(event) => setNom(event.target.value)} required />
          </label>
          <button type="submit">Enregistrer le nom</button>
        </form>
      </section>
      <section className="carte">
        <h2>Mot de passe</h2>
        <p className="meta">Au moins 8 caractères. La session en cours reste ouverte.</p>
        <form onSubmit={enregistrerMotDePasse} className="formulaire">
          <label className="champ" htmlFor="ancien">
            <span>Mot de passe actuel</span>
            <input id="ancien" type="password" value={ancien} onChange={(event) => setAncien(event.target.value)} autoComplete="current-password" required />
          </label>
          <label className="champ" htmlFor="nouveau">
            <span>Nouveau mot de passe</span>
            <input id="nouveau" type="password" value={nouveau} onChange={(event) => setNouveau(event.target.value)} autoComplete="new-password" required />
          </label>
          <button type="submit">Changer le mot de passe</button>
        </form>
      </section>
      <section className="carte profil-zone">
        <div>
          <h2>Supprimer le compte</h2>
          <p>Le compte et les prédictions enregistrées sont retirés.</p>
        </div>
        <button type="button" className="danger" onClick={supprimer}>
          Supprimer le compte
        </button>
      </section>
    </div>
  );
}
