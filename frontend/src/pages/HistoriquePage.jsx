import { useEffect, useState } from "react";

import { MessageErreur, Niveau } from "../components/Avertissement";
import { Lien } from "../components/Lien";
import { formaterDate, formaterNombre } from "../lib/nombres";
import * as api from "../services/api";

export function HistoriquePage() {
  const [page, setPage] = useState(null);
  const [numero, setNumero] = useState(1);
  const [erreur, setErreur] = useState(null);

  useEffect(() => {
    let ignore = false;
    api
      .historique(numero)
      .then((data) => {
        if (!ignore) {
          setPage(data);
        }
      })
      .catch((error) => {
        if (!ignore) {
          setErreur(error);
        }
      });
    return () => {
      ignore = true;
    };
  }, [numero]);

  async function supprimer(id) {
    if (!window.confirm("Supprimer cette prédiction ?")) {
      return;
    }
    await api.supprimerPrediction(id);
    setPage(null);
    const data = await api.historique(numero);
    setPage(data);
  }

  return (
    <section className="panel">
      <h2>Historique</h2>
      <p>Vos prédictions, de la plus récente à la plus ancienne. Celles d&apos;un autre compte ne sont pas accessibles.</p>
      <MessageErreur erreur={erreur} />
      {!page && !erreur && <p>Chargement…</p>}
      {page && page.elements.length === 0 && <p>Aucune prédiction enregistrée.</p>}
      {page && page.elements.length > 0 && (
        <table className="tableau">
          <thead>
            <tr>
              <th>Date</th>
              <th>Score</th>
              <th>Niveau</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {page.elements.map((element) => (
              <tr key={element.id}>
                <td>{formaterDate(element.cree_le)}</td>
                <td>{formaterNombre(element.score)}</td>
                <td>
                  <Niveau niveau={element.niveau} />
                </td>
                <td className="actions-ligne">
                  <Lien vers={`/predictions/${element.id}`}>Voir</Lien>
                  <button type="button" className="secondaire" onClick={() => supprimer(element.id)}>
                    Supprimer
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {page && page.pages > 1 && (
        <p className="pagination">
          <button type="button" className="secondaire" disabled={numero <= 1} onClick={() => setNumero((n) => n - 1)}>
            Page précédente
          </button>
          <span>
            {page.page} / {page.pages}
          </span>
          <button
            type="button"
            className="secondaire"
            disabled={numero >= page.pages}
            onClick={() => setNumero((n) => n + 1)}
          >
            Page suivante
          </button>
        </p>
      )}
    </section>
  );
}
