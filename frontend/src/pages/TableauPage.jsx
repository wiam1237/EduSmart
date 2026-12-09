import { useEffect, useState } from "react";

import { Avertissement, MessageErreur, Niveau } from "../components/Avertissement";
import { BarresImportance, Repartition } from "../components/Barres";
import { CourbeEvolution } from "../components/Courbe";
import { formaterDate, formaterNombre, signe } from "../lib/nombres";
import * as api from "../services/api";

export function TableauPage() {
  const [kaggle, setKaggle] = useState(null);
  const [shap, setShap] = useState(null);
  const [perso, setPerso] = useState(null);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    let ignore = false;
    Promise.all([api.indicateurs(), api.shapGlobal(), api.statistiquesPersonnelles()])
      .then(([indicateurs, importance, statistiques]) => {
        if (ignore) {
          return;
        }
        setKaggle(indicateurs);
        setShap(importance);
        setPerso(statistiques);
      })
      .catch((error) => {
        if (!ignore) {
          setErreur(error);
        }
      });
    return () => {
      ignore = true;
    };
  }, []);

  return (
    <>
      <section className="panel">
        <h2>Vos prédictions</h2>
        <MessageErreur erreur={!perso ? erreur : null} />
        {!perso && !erreur && <p>Chargement…</p>}
        {perso && (
          <>
            <Avertissement>{perso.avertissement}</Avertissement>
            <p className="meta-source">Source : {perso.source.description}</p>
            {perso.nombre_predictions === 0 ? (
              <p>Aucune prédiction enregistrée.</p>
            ) : (
              <>
                <div className="chiffres">
                  <article>
                    <span>Dernier score</span>
                    <strong>{formaterNombre(perso.dernier_score)}</strong>
                    <Niveau niveau={perso.dernier_niveau} />
                  </article>
                  <article>
                    <span>Score moyen</span>
                    <strong>{formaterNombre(perso.score_moyen)}</strong>
                  </article>
                  <article>
                    <span>Écart avec la précédente</span>
                    <strong>{perso.variation_depuis_precedente == null ? "—" : signe(perso.variation_depuis_precedente)}</strong>
                  </article>
                </div>
                <p>Dernière prédiction : {formaterDate(perso.derniere_prediction_le)}</p>
                <CourbeEvolution points={perso.evolution} />
              </>
            )}
          </>
        )}
      </section>
      <section className="panel">
        <h2>Jeu d&apos;entraînement</h2>
        <MessageErreur erreur={!kaggle ? erreur : null} />
        {kaggle && (
          <>
            <Avertissement>{kaggle.avertissement}</Avertissement>
            <p className="meta-source">
              Source : {kaggle.source.description} ({kaggle.source.lignes} lignes)
            </p>
            <div className="chiffres">
              <article>
                <span>Étudiants analysés</span>
                <strong>{kaggle.indicateurs.nombre_etudiants_analyses}</strong>
              </article>
              <article>
                <span>Score moyen</span>
                <strong>{formaterNombre(kaggle.indicateurs.score_moyen_productivite)}</strong>
              </article>
              <article>
                <span>Heures d&apos;étude</span>
                <strong>{formaterNombre(kaggle.indicateurs.moyenne_heures_etude)} h</strong>
              </article>
              <article>
                <span>Heures de sommeil</span>
                <strong>{formaterNombre(kaggle.indicateurs.moyenne_heures_sommeil)} h</strong>
              </article>
            </div>
            <h3>Niveaux de productivité</h3>
            <Repartition bloc={kaggle.indicateurs.repartition_niveaux_productivite} />
            <h3>Niveaux de concentration</h3>
            <Repartition bloc={kaggle.indicateurs.repartition_niveaux_concentration} />
            <h3>Facteurs associés</h3>
            <p>Corrélations avec le score, pas des causes.</p>
            <ul className="liste-simple">
              {kaggle.indicateurs.facteurs_les_plus_associes.map((facteur) => (
                <li key={facteur.variable}>
                  {facteur.variable} : {formaterNombre(facteur.correlation, 3)} ({facteur.sens})
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
      <section className="panel">
        <h2>Importance des variables dans le modèle</h2>
        {shap && (
          <>
            <Avertissement>{shap.avertissement}</Avertissement>
            <p className="meta-source">Source : {shap.source.description}</p>
            <BarresImportance variables={shap.variables} />
          </>
        )}
      </section>
    </>
  );
}
