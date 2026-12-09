import { formaterNombre } from "../lib/nombres";
import { Avertissement } from "./Avertissement";

export function Recommandations({ bloc }) {
  if (!bloc) {
    return <p>Recommandations non enregistrées pour cette prédiction.</p>;
  }
  const conseils = bloc.recommandations ?? [];
  return (
    <div className="recommandations">
      {bloc.message && <p>{bloc.message}</p>}
      {bloc.score_simule != null && (
        <p>
          Score estimé si tout est appliqué : <strong>{formaterNombre(bloc.score_simule)}</strong>
          {bloc.score_actuel != null && <> au lieu de {formaterNombre(bloc.score_actuel)}</>}
        </p>
      )}
      <ul className="cartes">
        {conseils.map((conseil) => (
          <li key={conseil.regle} className={`carte priorite-${conseil.priorite}`}>
            <p className="carte-meta">Priorité {conseil.priorite}</p>
            <h3>{conseil.titre}</h3>
            <p>{conseil.conseil}</p>
            <p>
              {formaterNombre(conseil.valeur_actuelle)} {conseil.unite} → {formaterNombre(conseil.valeur_cible)}{" "}
              {conseil.unite}
              {" · "}
              gain estimé {formaterNombre(conseil.gain_estime)} pts
            </p>
            <p className="mention">{conseil.mention}</p>
          </li>
        ))}
      </ul>
      <Avertissement>{bloc.avertissement}</Avertissement>
    </div>
  );
}
