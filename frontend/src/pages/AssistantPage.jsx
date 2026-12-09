import { useEffect, useState } from "react";

import { useAuth } from "../auth";
import { Avertissement, MessageErreur } from "../components/Avertissement";
import { formaterDate, formaterNombre } from "../lib/nombres";
import { useNavigation } from "../navigation";
import * as api from "../services/api";

const RACCOURCIS = [
  {
    titre: "Expliquer mon score",
    detail: "Les contributions déjà calculées pour votre prédiction.",
    question: "Pourquoi ai-je ce score ?",
    icone: "etoile",
  },
  {
    titre: "Mes recommandations",
    detail: "Les conseils enregistrés par le moteur de règles.",
    question: "Quel conseil me donner ?",
    icone: "crayon",
  },
  {
    titre: "Indicateurs du jeu",
    detail: "Les chiffres du jeu d'entraînement, séparés de vos saisies.",
    question: "Que disent les indicateurs du jeu Kaggle ?",
    icone: "formes",
  },
];

function Symbole({ nom }) {
  const traces = {
    etoile: <path d="M12 3l2.2 6.2L21 12l-6.8 2.8L12 21l-2.2-6.2L3 12l6.8-2.8z" />,
    crayon: <path d="M4 20l4.2-1.1L19 8.1 15.9 5 5.1 15.8 4 20zM14.5 6.4l3.1 3.1" />,
    formes: (
      <>
        <circle cx="8" cy="8" r="3" />
        <path d="M14 6h6v6h-6zM8 14l4 6H4z" />
      </>
    ),
    fleche: <path d="M12 16V8M8 11l4-4 4 4" />,
  };
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      {traces[nom]}
    </svg>
  );
}

export function AssistantPage() {
  const { utilisateur } = useAuth();
  const { route } = useNavigation();
  const [predictions, setPredictions] = useState([]);
  const [predictionId, setPredictionId] = useState("");
  const [question, setQuestion] = useState(() => route.params.get("q") || "");
  const [messages, setMessages] = useState([]);
  const [filtre, setFiltre] = useState("");
  const [enCours, setEnCours] = useState(false);
  const [erreur, setErreur] = useState(null);
  const prenom = utilisateur?.nom_complet?.split(" ")[0] || "";

  useEffect(() => {
    let ignore = false;
    api
      .historique(1)
      .then((page) => {
        if (!ignore) {
          setPredictions(page.elements);
        }
      })
      .catch(() => {});
    return () => {
      ignore = true;
    };
  }, []);

  const questions = messages.filter((message) => message.role === "vous");
  const texteFiltre = filtre.trim().toLowerCase();
  const questionsFiltrees = texteFiltre
    ? questions.filter((message) => message.texte.toLowerCase().includes(texteFiltre))
    : questions;

  async function envoyer(texte) {
    const propre = texte.trim();
    if (!propre || enCours) {
      return;
    }
    setQuestion("");
    setEnCours(true);
    setErreur(null);
    setMessages((courant) => [...courant, { role: "vous", texte: propre }]);
    try {
      const reponse = await api.poserQuestion(propre, predictionId ? Number(predictionId) : null);
      setMessages((courant) => [
        ...courant,
        {
          role: "assistant",
          texte: reponse.reponse,
          sources: reponse.sources,
          avertissement: reponse.avertissement,
        },
      ]);
    } catch (error) {
      setErreur(error);
    } finally {
      setEnCours(false);
    }
  }

  function nouvelleQuestion() {
    setMessages([]);
    setQuestion("");
    setErreur(null);
    setFiltre("");
  }

  return (
    <div className="assistant-ecran">
      <section className="assistant-centre">
        {messages.length === 0 ? (
          <div className="assistant-accueil">
            <div className="assistant-marque" aria-hidden="true">
              <Symbole nom="etoile" />
            </div>
            <h2>Bonjour, {prenom} !</h2>
            <p>Comment puis-je vous aider ?</p>
            <div className="assistant-raccourcis">
              {RACCOURCIS.map((raccourci) => (
                <button key={raccourci.titre} type="button" className="assistant-raccourci" onClick={() => envoyer(raccourci.question)}>
                  <span className="assistant-icone">
                    <Symbole nom={raccourci.icone} />
                  </span>
                  <strong>{raccourci.titre}</strong>
                  <span>{raccourci.detail}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="fil assistant-fil" aria-live="polite">
            {messages.map((message, index) => (
              <article key={`${message.role}-${index}`} className={`bulle ${message.role}`}>
                <p className="carte-meta">{message.role === "vous" ? "Vous" : "Assistant"}</p>
                <p className="texte-preserve">{message.texte}</p>
                {message.sources?.length > 0 && (
                  <ul className="sources">
                    {message.sources.map((source) => (
                      <li key={`${source.type}-${source.description}`}>
                        Source ({source.type}) : {source.description}
                      </li>
                    ))}
                  </ul>
                )}
                {message.avertissement && <Avertissement>{message.avertissement}</Avertissement>}
              </article>
            ))}
          </div>
        )}
        <MessageErreur erreur={erreur} />
        <form
          className="assistant-saisie"
          onSubmit={(event) => {
            event.preventDefault();
            envoyer(question);
          }}
        >
          <label className="champ" htmlFor="question">
            <span className="sr">Question</span>
            <textarea
              id="question"
              rows={2}
              placeholder="Posez une question à partir de vos résultats…"
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
            />
          </label>
          <div className="assistant-barre">
            <label className="assistant-choix" htmlFor="prediction-cible">
              Prédiction
              <select id="prediction-cible" value={predictionId} onChange={(event) => setPredictionId(event.target.value)}>
                <option value="">La plus récente</option>
                {predictions.map((element) => (
                  <option key={element.id} value={element.id}>
                    n°{element.id} — {formaterNombre(element.score)}
                  </option>
                ))}
              </select>
            </label>
            <button type="submit" className="assistant-envoyer" disabled={enCours || !question.trim()} aria-label="Envoyer">
              <Symbole nom="fleche" />
            </button>
          </div>
        </form>
      </section>
      <aside className="assistant-historique">
        <div className="entete-carte">
          <h2>Historique</h2>
        </div>
        <input
          type="search"
          value={filtre}
          placeholder="Rechercher…"
          aria-label="Filtrer l'historique"
          onChange={(event) => setFiltre(event.target.value)}
        />
        <ul className="assistant-liste">
          {questionsFiltrees.map((message, index) => (
            <li key={`${message.texte}-${index}`}>
              <strong>{message.texte}</strong>
              <span>Cette session</span>
            </li>
          ))}
          {questionsFiltrees.length === 0 &&
            predictions.slice(0, 4).map((element) => (
              <li key={element.id}>
                <strong>Prédiction n°{element.id}</strong>
                <span>
                  {formaterNombre(element.score)} · {formaterDate(element.cree_le)}
                </span>
              </li>
            ))}
          {questionsFiltrees.length === 0 && predictions.length === 0 && <li>Aucune question pour le moment.</li>}
        </ul>
        <button type="button" className="assistant-nouveau" onClick={nouvelleQuestion}>
          Nouvelle question
        </button>
      </aside>
    </div>
  );
}
