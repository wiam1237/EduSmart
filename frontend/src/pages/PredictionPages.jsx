import { useEffect, useState } from "react";

import { Avertissement, MessageErreur, Niveau } from "../components/Avertissement";
import { BarresContribution } from "../components/Barres";
import { Recommandations } from "../components/Recommandations";
import { formaterDate, formaterNombre, signe } from "../lib/nombres";
import { useNavigation } from "../navigation";
import * as api from "../services/api";

export function FormulairePredictionPage() {
  const { aller } = useNavigation();
  const [schema, setSchema] = useState(null);
  const [valeurs, setValeurs] = useState({});
  const [erreur, setErreur] = useState(null);
  const [enCours, setEnCours] = useState(false);

  useEffect(() => {
    let ignore = false;
    api
      .schemaPrediction()
      .then((data) => {
        if (ignore) {
          return;
        }
        setSchema(data);
        const initial = {};
        for (const champ of data.champs) {
          initial[champ.nom] = String(champ.valeur_par_defaut ?? "");
        }
        setValeurs(initial);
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

  async function soumettre(event) {
    event.preventDefault();
    setEnCours(true);
    setErreur(null);
    const saisie = {};
    for (const champ of schema.champs) {
      const brut = valeurs[champ.nom];
      saisie[champ.nom] = brut === "" || Number.isNaN(Number(brut)) ? brut : Number(brut);
    }
    try {
      const creee = await api.creerPrediction(saisie);
      aller(`/predictions/${creee.id}`);
    } catch (error) {
      setErreur(error);
      setEnCours(false);
    }
  }

  if (!schema) {
    return (
      <section className="panel">
        <h2>Prédiction</h2>
        <MessageErreur erreur={erreur} />
        {!erreur && <p>Chargement du formulaire…</p>}
      </section>
    );
  }

  return (
    <section className="panel">
      <h2>Estimer un score</h2>
      <Avertissement>{schema.avertissement}</Avertissement>
      <form onSubmit={soumettre} className="formulaire">
        {schema.champs.map((champ) => {
          const brut = valeurs[champ.nom] ?? "";
          const nombre = Number(brut);
          const hors =
            brut !== "" &&
            Number.isFinite(nombre) &&
            (nombre < champ.minimum_observe || nombre > champ.maximum_observe);
          return (
            <label key={champ.nom} className="champ" htmlFor={champ.nom}>
              <span>
                {champ.libelle} ({champ.unite})
              </span>
              <input
                id={champ.nom}
                type="number"
                inputMode="decimal"
                min={champ.minimum}
                max={champ.maximum}
                step="any"
                value={brut}
                required
                aria-invalid={erreur?.champs?.[champ.nom] ? "true" : undefined}
                onChange={(event) => setValeurs((courant) => ({ ...courant, [champ.nom]: event.target.value }))}
              />
              {erreur?.champs?.[champ.nom] && <small className="health-error">{erreur.champs[champ.nom]}</small>}
              {hors && !erreur?.champs?.[champ.nom] && (
                <small>
                  Hors de la plage vue à l&apos;entraînement ({formaterNombre(champ.minimum_observe, 1)} –{" "}
                  {formaterNombre(champ.maximum_observe, 1)}). La prédiction reste possible : c&apos;est une
                  extrapolation.
                </small>
              )}
            </label>
          );
        })}
        <MessageErreur erreur={erreur?.champs ? null : erreur} />
        <button type="submit" disabled={enCours}>
          {enCours ? "Calcul…" : "Calculer et enregistrer"}
        </button>
      </form>
    </section>
  );
}

export function PredictionPage({ id }) {
  const { aller } = useNavigation();
  const [prediction, setPrediction] = useState(null);
  const [schema, setSchema] = useState(null);
  const [recommandations, setRecommandations] = useState(null);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    let ignore = false;
    setPrediction(null);
    setErreur(null);
    api
      .prediction(id)
      .then(async (data) => {
        if (ignore) {
          return;
        }
        setPrediction(data);
        if (data.recommandations) {
          setRecommandations(data.recommandations);
          return;
        }
        try {
          const recues = await api.recommandations(id);
          if (!ignore) {
            setRecommandations(recues);
          }
        } catch (error) {
          if (!ignore) {
            setErreur(error);
          }
        }
      })
      .catch((error) => {
        if (!ignore) {
          setErreur(error);
        }
      });
    api.schemaPrediction().then((data) => {
      if (!ignore) {
        setSchema(data);
      }
    }).catch(() => {});
    return () => {
      ignore = true;
    };
  }, [id]);

  async function supprimer() {
    if (!window.confirm("Supprimer cette prédiction ?")) {
      return;
    }
    await api.supprimerPrediction(id);
    aller("/historique");
  }

  if (!prediction) {
    return (
      <section className="panel">
        <h2>Prédiction</h2>
        <MessageErreur erreur={erreur} />
        {!erreur && <p>Chargement…</p>}
      </section>
    );
  }

  return (
    <>
      <section className="panel">
        <p className="eyebrow">{formaterDate(prediction.cree_le)}</p>
        <h2 className="score-hero">
          {formaterNombre(prediction.score)}
          <Niveau niveau={prediction.niveau} />
        </h2>
        <Avertissement>{prediction.avertissement}</Avertissement>
        {prediction.score_borne && prediction.explication?.bornage?.message && (
          <Avertissement>{prediction.explication.bornage.message}</Avertissement>
        )}
        <h3>Facteurs de cette saisie</h3>
        <BarresContribution contributions={prediction.explication?.contributions} />
        <Avertissement>{prediction.explication?.avertissement}</Avertissement>
        <button type="button" className="danger" onClick={supprimer}>
          Supprimer cette prédiction
        </button>
      </section>
      <section className="panel">
        <h2>Recommandations</h2>
        <Recommandations bloc={recommandations} />
        <MessageErreur erreur={erreur} />
      </section>
      {schema && <Simulation prediction={prediction} schema={schema} />}
    </>
  );
}

function Simulation({ prediction, schema }) {
  const [valeurs, setValeurs] = useState(() => ({ ...prediction.saisie }));
  const [resultat, setResultat] = useState(null);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    const modifications = {};
    for (const champ of schema.champs) {
      const valeur = Number(valeurs[champ.nom]);
      if (Number.isFinite(valeur) && valeur !== Number(prediction.saisie[champ.nom])) {
        modifications[champ.nom] = valeur;
      }
    }
    if (Object.keys(modifications).length === 0) {
      setResultat(null);
      setErreur(null);
      return undefined;
    }
    let ignore = false;
    const timer = setTimeout(() => {
      api
        .simuler({ prediction_id: prediction.id, modifications })
        .then((data) => {
          if (!ignore) {
            setResultat(data);
            setErreur(null);
          }
        })
        .catch((error) => {
          if (!ignore) {
            setErreur(error);
          }
        });
    }, 350);
    return () => {
      ignore = true;
      clearTimeout(timer);
    };
  }, [valeurs, prediction, schema]);

  return (
    <section className="panel">
      <h2>Et si…</h2>
      <p>Ces curseurs estiment un nouveau score sans rien enregistrer.</p>
      {schema.champs.map((champ) => (
        <label key={champ.nom} className="champ">
          <span>
            {champ.libelle} : {formaterNombre(Number(valeurs[champ.nom]), 1)} {champ.unite}
          </span>
          <input
            type="range"
            min={champ.minimum}
            max={champ.maximum}
            step={champ.maximum <= 24 ? 0.1 : 1}
            value={valeurs[champ.nom]}
            onChange={(event) => setValeurs((courant) => ({ ...courant, [champ.nom]: Number(event.target.value) }))}
          />
        </label>
      ))}
      <MessageErreur erreur={erreur} />
      {resultat && (
        <>
          <p className="score-ligne">
            Score simulé : <strong>{formaterNombre(resultat.score_simule)}</strong>{" "}
            <Niveau niveau={resultat.niveau_simule} /> ({signe(resultat.ecart)} pts)
          </p>
          {(resultat.avertissements ?? []).map((texte) => (
            <Avertissement key={texte}>{texte}</Avertissement>
          ))}
          <p className="mention">{resultat.mention}</p>
        </>
      )}
    </section>
  );
}
