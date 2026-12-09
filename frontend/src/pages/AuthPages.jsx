import { useState } from "react";

import { useAuth } from "../auth";
import { Lien } from "../components/Lien";
import { MessageErreur } from "../components/Avertissement";
import { useNavigation } from "../navigation";
import * as api from "../services/api";

function Champ({ id, label, type = "text", value, onChange, erreur, autoComplete, placeholder }) {
  return (
    <label className="champ" htmlFor={id}>
      <span>{label}</span>
      <input
        id={id}
        name={id}
        type={type}
        value={value}
        placeholder={placeholder}
        autoComplete={autoComplete}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={erreur ? "true" : undefined}
        required
      />
      {erreur && <small className="health-error">{erreur}</small>}
    </label>
  );
}

export function ConnexionPage() {
  const { connecter } = useAuth();
  const { aller } = useNavigation();
  const [email, setEmail] = useState("");
  const [motDePasse, setMotDePasse] = useState("");
  const [souvenir, setSouvenir] = useState(false);
  const [erreur, setErreur] = useState(null);
  const [enCours, setEnCours] = useState(false);

  async function soumettre(event) {
    event.preventDefault();
    setEnCours(true);
    setErreur(null);
    try {
      await connecter(email, motDePasse, souvenir);
      aller("/");
    } catch (error) {
      setErreur(error);
    } finally {
      setEnCours(false);
    }
  }

  return (
    <div className="porte-bloc">
      <h2>Bon retour</h2>
      <p className="porte-sous">Saisissez vos informations.</p>
      <form onSubmit={soumettre} className="formulaire">
        <Champ
          id="email"
          label="Email"
          type="email"
          value={email}
          onChange={setEmail}
          autoComplete="username"
          placeholder="Votre email"
        />
        <Champ
          id="password"
          label="Mot de passe"
          type="password"
          value={motDePasse}
          onChange={setMotDePasse}
          autoComplete="current-password"
          placeholder="••••••••"
        />
        <div className="porte-ligne">
          <label className="porte-check">
            <input type="checkbox" checked={souvenir} onChange={(event) => setSouvenir(event.target.checked)} />
            Se souvenir de moi
          </label>
          <Lien vers="/mot-de-passe-oublie">Mot de passe oublié</Lien>
        </div>
        <MessageErreur erreur={erreur} />
        <button type="submit" disabled={enCours}>
          {enCours ? "Connexion…" : "Se connecter"}
        </button>
      </form>
      <p className="porte-bas">
        Pas encore de compte ? <Lien vers="/inscription">Créer un compte</Lien>
      </p>
    </div>
  );
}

export function InscriptionPage() {
  const { connecter } = useAuth();
  const { aller } = useNavigation();
  const [nom, setNom] = useState("");
  const [email, setEmail] = useState("");
  const [motDePasse, setMotDePasse] = useState("");
  const [erreur, setErreur] = useState(null);
  const [enCours, setEnCours] = useState(false);

  async function soumettre(event) {
    event.preventDefault();
    setEnCours(true);
    setErreur(null);
    try {
      await api.inscrire({ email, mot_de_passe: motDePasse, nom_complet: nom });
      await connecter(email, motDePasse);
      aller("/");
    } catch (error) {
      setErreur(error);
    } finally {
      setEnCours(false);
    }
  }

  return (
    <div className="porte-bloc">
      <h2>Créer un compte</h2>
      <p className="porte-sous">Le compte créé est un compte étudiant.</p>
      <form onSubmit={soumettre} className="formulaire">
        <Champ id="nom" label="Nom complet" value={nom} onChange={setNom} autoComplete="name" erreur={erreur?.champs?.nom_complet} />
        <Champ id="email" label="Email" type="email" value={email} onChange={setEmail} autoComplete="email" erreur={erreur?.champs?.email} />
        <Champ
          id="motdepasse"
          label="Mot de passe (8 caractères au moins)"
          type="password"
          value={motDePasse}
          onChange={setMotDePasse}
          autoComplete="new-password"
          erreur={erreur?.champs?.mot_de_passe}
        />
        <MessageErreur erreur={erreur?.champs ? null : erreur} />
        <button type="submit" disabled={enCours}>
          {enCours ? "Création…" : "Créer le compte"}
        </button>
      </form>
      <p className="porte-bas">
        Déjà un compte ? <Lien vers="/connexion">Se connecter</Lien>
      </p>
    </div>
  );
}

export function OubliPage() {
  const [email, setEmail] = useState("");
  const [message, setMessage] = useState("");
  const [erreur, setErreur] = useState(null);

  async function soumettre(event) {
    event.preventDefault();
    setErreur(null);
    try {
      const reponse = await api.demanderReinitialisation(email);
      setMessage(reponse.message);
    } catch (error) {
      setErreur(error);
    }
  }

  return (
    <div className="porte-bloc">
      <h2>Mot de passe oublié</h2>
      <p className="porte-sous">
        En développement, le lien est écrit dans les journaux de l&apos;API.
      </p>
      <form onSubmit={soumettre} className="formulaire">
        <Champ
          id="email"
          label="Email"
          type="email"
          value={email}
          onChange={setEmail}
          autoComplete="email"
          placeholder="Votre email"
        />
        <MessageErreur erreur={erreur} />
        {message && <p className="succes">{message}</p>}
        <button type="submit">Demander un lien</button>
      </form>
      <p className="porte-bas">
        <Lien vers="/connexion">Retour à la connexion</Lien>
      </p>
    </div>
  );
}

export function ReinitialiserPage() {
  const { route, aller } = useNavigation();
  const jeton = route.params.get("jeton") ?? "";
  const [motDePasse, setMotDePasse] = useState("");
  const [message, setMessage] = useState("");
  const [erreur, setErreur] = useState(null);

  async function soumettre(event) {
    event.preventDefault();
    setErreur(null);
    try {
      const reponse = await api.confirmerReinitialisation(jeton, motDePasse);
      setMessage(reponse.message);
    } catch (error) {
      setErreur(error);
    }
  }

  return (
    <div className="porte-bloc">
      <h2>Nouveau mot de passe</h2>
      <p className="porte-sous">Choisissez un mot de passe d&apos;au moins 8 caractères.</p>
      {!jeton && <p className="health-error">Le lien ne contient pas de jeton. Refaire une demande.</p>}
      <form onSubmit={soumettre} className="formulaire">
        <Champ
          id="nouveau"
          label="Nouveau mot de passe"
          type="password"
          value={motDePasse}
          onChange={setMotDePasse}
          autoComplete="new-password"
          erreur={erreur?.champs?.nouveau_mot_de_passe}
        />
        <MessageErreur erreur={erreur?.champs ? null : erreur} />
        {message && <p className="succes">{message}</p>}
        <button type="submit" disabled={!jeton}>
          Enregistrer
        </button>
      </form>
      {message && (
        <p className="porte-bas">
          <button type="button" className="secondaire" onClick={() => aller("/connexion")}>
            Aller à la connexion
          </button>
        </p>
      )}
    </div>
  );
}
