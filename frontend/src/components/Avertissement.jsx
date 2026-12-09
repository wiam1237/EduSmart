export function Avertissement({ children }) {
  if (!children) {
    return null;
  }
  return <p className="avertissement">{children}</p>;
}

export function MessageErreur({ erreur }) {
  if (!erreur) {
    return null;
  }
  return (
    <p className="health-error" role="alert">
      {erreur.message || "Une erreur est survenue."}
    </p>
  );
}

export function Niveau({ niveau }) {
  if (!niveau) {
    return null;
  }
  return <span className={`pastille niveau-${niveau.code}`}>{niveau.libelle}</span>;
}
