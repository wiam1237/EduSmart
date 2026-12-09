export function formaterNombre(valeur, decimales = 2) {
  if (valeur === null || valeur === undefined || Number.isNaN(Number(valeur))) {
    return "—";
  }
  return new Intl.NumberFormat("fr-FR", {
    minimumFractionDigits: decimales,
    maximumFractionDigits: decimales,
  }).format(Number(valeur));
}

export function formaterDate(valeur) {
  if (!valeur) {
    return "—";
  }
  const date = new Date(valeur);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }
  return new Intl.DateTimeFormat("fr-FR", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function signe(valeur, decimales = 2) {
  const nombre = Number(valeur);
  if (!Number.isFinite(nombre)) {
    return "—";
  }
  const texte = formaterNombre(Math.abs(nombre), decimales);
  if (nombre > 0) {
    return `+${texte}`;
  }
  if (nombre < 0) {
    return `−${texte}`;
  }
  return texte;
}
