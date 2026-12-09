import { useEffect, useState } from "react";

import { Avertissement, MessageErreur, Niveau } from "../components/Avertissement";
import { Lien } from "../components/Lien";
import { formaterDate, formaterNombre } from "../lib/nombres";
import { useNavigation } from "../navigation";
import * as api from "../services/api";

const ONGLET = [
  ["comptes", "Comptes"],
  ["donnees", "Données"],
  ["profils-faibles", "Profils faibles"],
  ["statistiques", "Statistiques"],
  ["predictions", "Prédictions"],
];

export function AdminPage({ onglet }) {
  return (
    <>
      <nav className="onglets" aria-label="Administration">
        {ONGLET.map(([id, libelle]) => (
          <Lien key={id} vers={id === "comptes" ? "/admin" : `/admin/${id}`} actif={onglet === id}>
            {libelle}
          </Lien>
        ))}
      </nav>
      {onglet === "comptes" && <Comptes />}
      {onglet === "donnees" && <Donnees />}
      {onglet === "profils-faibles" && <Profils />}
      {onglet === "statistiques" && <Stats />}
      {onglet === "predictions" && <Predictions />}
    </>
  );
}

function Comptes() {
  const [page, setPage] = useState(null);
  const [erreur, setErreur] = useState(null);
  const [message, setMessage] = useState("");

  function charger() {
    return api.comptesAdmin().then(setPage);
  }

  useEffect(() => {
    charger().catch(setErreur);
  }, []);

  async function action(travail) {
    setErreur(null);
    setMessage("");
    try {
      const resultat = await travail();
      if (resultat?.message) {
        setMessage(resultat.message);
      }
      await charger();
    } catch (error) {
      setErreur(error);
    }
  }

  return (
    <section className="panel">
      <h2>Comptes</h2>
      <p>Le dernier administrateur actif ne peut pas être désactivé, rétrogradé ni supprimé.</p>
      <MessageErreur erreur={erreur} />
      {message && <p className="succes">{message}</p>}
      {!page && !erreur && <p>Chargement…</p>}
      {page && (
        <table className="tableau">
          <thead>
            <tr>
              <th>Nom</th>
              <th>Email</th>
              <th>Rôle</th>
              <th>État</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {page.elements.map((compte) => (
              <tr key={compte.id}>
                <td>{compte.nom_complet}</td>
                <td>{compte.email}</td>
                <td>
                  <select
                    value={compte.role}
                    aria-label={`Rôle de ${compte.email}`}
                    onChange={(event) => action(() => api.modifierCompte(compte.id, { role: event.target.value }))}
                  >
                    <option value="etudiant">étudiant</option>
                    <option value="administrateur">administrateur</option>
                  </select>
                </td>
                <td>{compte.actif ? "actif" : "désactivé"}</td>
                <td className="actions-ligne">
                  <button
                    type="button"
                    className="secondaire"
                    onClick={() => action(() => api.modifierCompte(compte.id, { actif: !compte.actif }))}
                  >
                    {compte.actif ? "Désactiver" : "Activer"}
                  </button>
                  <button type="button" className="secondaire" onClick={() => action(() => api.reinitialiserCompte(compte.id))}>
                    Réinitialiser
                  </button>
                  <button type="button" className="danger" onClick={() => action(() => api.supprimerCompteAdmin(compte.id))}>
                    Supprimer
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function Donnees() {
  const [page, setPage] = useState(null);
  const [rapport, setRapport] = useState(null);
  const [erreur, setErreur] = useState(null);
  const [enCours, setEnCours] = useState(false);

  function charger() {
    return api.importsJeu().then(setPage);
  }

  useEffect(() => {
    charger().catch(setErreur);
  }, []);

  async function envoyer(event) {
    event.preventDefault();
    const fichier = event.target.elements.fichier.files[0];
    if (!fichier) {
      return;
    }
    setEnCours(true);
    setErreur(null);
    try {
      const resultat = await api.envoyerJeu(fichier);
      setRapport(resultat);
      await charger();
    } catch (error) {
      setRapport(null);
      setErreur(error);
    } finally {
      setEnCours(false);
    }
  }

  async function recalculer(id) {
    setEnCours(true);
    setErreur(null);
    try {
      setRapport(await api.recalculerImport(id));
      await charger();
    } catch (error) {
      setErreur(error);
    } finally {
      setEnCours(false);
    }
  }

  return (
    <section className="panel">
      <h2>Jeu de données</h2>
      <p>
        Un train.csv validé est stocké à part. Le fichier d&apos;origine n&apos;est pas modifié, et le modèle n&apos;est
        pas réentraîné : le recalcul met à jour les indicateurs du tableau de bord.
      </p>
      <p>Indicateurs servis par l&apos;import {page?.import_actif ?? "de référence (data/processed)"}.</p>
      <form onSubmit={envoyer} className="formulaire">
        <label className="champ" htmlFor="fichier">
          <span>Fichier train.csv</span>
          <input id="fichier" name="fichier" type="file" accept=".csv,text/csv" required />
        </label>
        <button type="submit" disabled={enCours}>
          {enCours ? "Envoi…" : "Importer"}
        </button>
      </form>
      <button
        type="button"
        className="secondaire"
        disabled={enCours || page?.import_actif == null}
        onClick={async () => {
          setErreur(null);
          try {
            await api.revenirJeuReference();
            setRapport(null);
            await charger();
          } catch (error) {
            setErreur(error);
          }
        }}
      >
        Revenir au jeu de référence
      </button>
      <MessageErreur erreur={erreur} />
      {rapport?.message && <p className={rapport.statut === "valide" ? "succes" : "health-error"}>{rapport.message}</p>}
      {rapport?.rapport && <Rapport rapport={rapport.rapport} />}
      {page && (
        <table className="tableau">
          <thead>
            <tr>
              <th>Date</th>
              <th>Fichier</th>
              <th>Statut</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {page.elements.map((element) => (
              <tr key={element.id}>
                <td>{formaterDate(element.cree_le)}</td>
                <td>
                  {element.nom_fichier}
                  {element.actif ? " · actif" : ""}
                </td>
                <td>{element.statut}</td>
                <td>
                  {element.statut === "valide" && (
                    <button type="button" className="secondaire" disabled={enCours} onClick={() => recalculer(element.id)}>
                      Recalculer les indicateurs
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function Rapport({ rapport }) {
  const lignes = [...(rapport.erreurs ?? []), ...(rapport.avertissements ?? [])];
  if (lignes.length === 0) {
    return null;
  }
  return (
    <table className="tableau">
      <thead>
        <tr>
          <th>Code</th>
          <th>Colonne</th>
          <th>Message</th>
          <th>Lignes</th>
        </tr>
      </thead>
      <tbody>
        {lignes.map((ligne, index) => (
          <tr key={`${ligne.code}-${ligne.colonne}-${index}`}>
            <td>{ligne.code}</td>
            <td>{ligne.colonne ?? "—"}</td>
            <td>{ligne.message}</td>
            <td>{(ligne.lignes_exemples ?? []).join(", ") || "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Profils() {
  const [page, setPage] = useState(null);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    api.profilsFaibles().then(setPage).catch(setErreur);
  }, []);

  return (
    <section className="panel">
      <h2>Profils à faible productivité</h2>
      {page && (
        <>
          <Avertissement>{page.avertissement}</Avertissement>
          <p className="meta-source">Source : {page.source.description}. Seuil : score inférieur à {page.seuil_faible}.</p>
        </>
      )}
      <MessageErreur erreur={erreur} />
      {page?.elements?.length === 0 && <p>Aucun profil sous le seuil.</p>}
      <ul className="cartes">
        {(page?.elements ?? []).map((profil) => (
          <li key={profil.utilisateur_id} className="carte">
            <h3>
              {profil.nom_complet} <Niveau niveau={profil.niveau} />
            </h3>
            <p>
              {profil.utilisateur_email} · score {formaterNombre(profil.score)} · {formaterDate(profil.cree_le)}
              {profil.actif ? "" : " · compte désactivé"}
            </p>
            <ul>
              {profil.facteurs_negatifs.map((facteur) => (
                <li key={facteur.variable}>{facteur.explication}</li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Stats() {
  const [stats, setStats] = useState(null);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    api.statistiquesPlateforme().then(setStats).catch(setErreur);
  }, []);

  if (!stats) {
    return (
      <section className="panel">
        <h2>Statistiques de la plateforme</h2>
        <MessageErreur erreur={erreur} />
        {!erreur && <p>Chargement…</p>}
      </section>
    );
  }

  const activite = stats.activite;
  const maximum = Math.max(...activite.predictions_par_jour.map((point) => point.predictions), 1);

  return (
    <section className="panel">
      <h2>Statistiques de la plateforme</h2>
      <Avertissement>{stats.avertissement}</Avertissement>
      <p className="meta-source">Source : {stats.source.description}. Généré le {formaterDate(stats.genere_le)}.</p>
      <div className="chiffres">
        <article>
          <span>Comptes</span>
          <strong>{stats.comptes.total}</strong>
          <small>{stats.comptes.actifs} actifs</small>
        </article>
        <article>
          <span>Prédictions</span>
          <strong>{stats.predictions.total}</strong>
          <small>moyenne {formaterNombre(stats.predictions.score_moyen)}</small>
        </article>
        <article>
          <span>7 jours</span>
          <strong>{activite["7_jours"].predictions}</strong>
          <small>{activite["7_jours"].utilisateurs_actifs} utilisateurs</small>
        </article>
        <article>
          <span>30 jours</span>
          <strong>{activite["30_jours"].predictions}</strong>
          <small>{activite["30_jours"].nouveaux_comptes} nouveaux comptes</small>
        </article>
      </div>
      <h3>Dernière prédiction de chaque utilisateur</h3>
      <ul className="liste-simple">
        {Object.entries(stats.niveaux_utilisateurs.repartition).map(([niveau, part]) => (
          <li key={niveau}>
            {niveau} : {part.nombre}
            {part.pourcentage == null ? "" : ` (${formaterNombre(part.pourcentage, 1)} %)`}
          </li>
        ))}
      </ul>
      <h3>Prédictions des 14 derniers jours</h3>
      <ul className="barres">
        {activite.predictions_par_jour.map((point) => (
          <li key={point.jour}>
            <div className="barre-legende">
              <span>{point.jour}</span>
              <strong>{point.predictions}</strong>
            </div>
            <div className="barre-piste" aria-hidden="true">
              <span className="barre-remplissage positive" style={{ width: `${(point.predictions / maximum) * 100}%` }} />
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Predictions() {
  const [page, setPage] = useState(null);
  const [erreur, setErreur] = useState(null);
  const { aller } = useNavigation();

  useEffect(() => {
    api.predictionsAdmin().then(setPage).catch(setErreur);
  }, []);

  return (
    <section className="panel">
      <h2>Prédictions de la plateforme</h2>
      <p>Liste de toutes les prédictions. Le détail d&apos;une prédiction d&apos;un autre compte reste réservé à son propriétaire.</p>
      <MessageErreur erreur={erreur} />
      {page && (
        <table className="tableau">
          <thead>
            <tr>
              <th>Date</th>
              <th>Compte</th>
              <th>Score</th>
              <th>Niveau</th>
            </tr>
          </thead>
          <tbody>
            {page.elements.map((element) => (
              <tr key={element.id}>
                <td>{formaterDate(element.cree_le)}</td>
                <td>{element.utilisateur_email}</td>
                <td>{formaterNombre(element.score)}</td>
                <td>
                  <Niveau niveau={element.niveau} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <button type="button" className="secondaire" onClick={() => aller("/historique")}>
        Voir mon historique
      </button>
    </section>
  );
}
