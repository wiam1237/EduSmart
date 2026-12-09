import { formaterNombre } from "../lib/nombres";

export function CourbeEvolution({ points }) {
  if (!points?.length) {
    return <p>Aucune prédiction enregistrée pour tracer une évolution.</p>;
  }
  if (points.length === 1) {
    return <p>Une seule prédiction : {formaterNombre(points[0].score)}. La courbe apparaît à partir de la deuxième.</p>;
  }
  const largeur = 640;
  const hauteur = 180;
  const marge = 16;
  const scores = points.map((point) => point.score);
  const min = Math.min(...scores, 0);
  const max = Math.max(...scores, 100);
  const ecart = max - min || 1;
  const coordonnees = points.map((point, index) => {
    const x = marge + (index / (points.length - 1)) * (largeur - marge * 2);
    const y = hauteur - marge - ((point.score - min) / ecart) * (hauteur - marge * 2);
    return `${x},${y}`;
  });
  return (
    <svg className="courbe" viewBox={`0 0 ${largeur} ${hauteur}`} role="img" aria-label="Évolution des scores">
      <polyline fill="none" stroke="#6d8b76" strokeWidth="3" points={coordonnees.join(" ")} />
      {coordonnees.map((point, index) => {
        const [x, y] = point.split(",");
        return <circle key={points[index].id} cx={x} cy={y} r="4" fill="#6d8b76" />;
      })}
    </svg>
  );
}
