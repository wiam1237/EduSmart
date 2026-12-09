import { formaterNombre, signe } from "../lib/nombres";

export function BarresContribution({ contributions }) {
  if (!contributions?.length) {
    return <p>Aucune contribution enregistrée.</p>;
  }
  const maximum = Math.max(...contributions.map((item) => Math.abs(item.contribution)), 0.01);
  return (
    <ul className="barres">
      {contributions.map((item) => {
        const largeur = `${(Math.abs(item.contribution) / maximum) * 100}%`;
        const sens = item.contribution >= 0 ? "positive" : "negative";
        return (
          <li key={item.variable}>
            <div className="barre-legende">
              <span>{item.libelle}</span>
              <strong>{signe(item.contribution)} pts</strong>
            </div>
            <div className="barre-piste" aria-hidden="true">
              <span className={`barre-remplissage ${sens}`} style={{ width: largeur }} />
            </div>
            {item.explication && <p className="barre-detail">{item.explication}</p>}
          </li>
        );
      })}
    </ul>
  );
}

export function BarresImportance({ variables }) {
  if (!variables?.length) {
    return null;
  }
  const maximum = Math.max(...variables.map((item) => item.part_pourcent), 1);
  return (
    <ul className="barres">
      {variables.map((item) => (
        <li key={item.variable}>
          <div className="barre-legende">
            <span>
              {item.rang}. {item.libelle}
            </span>
            <strong>{formaterNombre(item.part_pourcent, 1)} %</strong>
          </div>
          <div className="barre-piste" aria-hidden="true">
            <span className="barre-remplissage positive" style={{ width: `${(item.part_pourcent / maximum) * 100}%` }} />
          </div>
          <p className="barre-detail">{item.sens}</p>
        </li>
      ))}
    </ul>
  );
}

export function Repartition({ bloc }) {
  if (!bloc?.niveaux?.length) {
    return null;
  }
  return (
    <div className="repartition" aria-label="Répartition">
      {bloc.niveaux.map((niveau) => (
        <div key={niveau.niveau} className={`part niveau-${niveau.niveau}`} style={{ flexGrow: niveau.effectif }}>
          <span>
            {niveau.niveau} {formaterNombre(niveau.pourcentage, 1)} %
          </span>
        </div>
      ))}
    </div>
  );
}
