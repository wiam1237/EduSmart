const JETON = "edusmart.jeton";
const EXPIRATION = "edusmart.expiration";
const SOUVENIR = "edusmart.souvenir";

function stockActif() {
  return localStorage.getItem(SOUVENIR) === "1" ? localStorage : sessionStorage;
}

export function lireJeton() {
  const stock = stockActif();
  const jeton = stock.getItem(JETON);
  const expiration = Number(stock.getItem(EXPIRATION));
  if (!jeton) {
    return null;
  }
  if (Number.isFinite(expiration) && expiration > 0 && Date.now() > expiration) {
    effacerSession();
    return null;
  }
  return jeton;
}

export function enregistrerSession(jeton, expiresIn, souvenir = false) {
  effacerSession();
  const stock = souvenir ? localStorage : sessionStorage;
  if (souvenir) {
    localStorage.setItem(SOUVENIR, "1");
  }
  stock.setItem(JETON, jeton);
  stock.setItem(EXPIRATION, String(Date.now() + Number(expiresIn) * 1000));
}

export function effacerSession() {
  for (const stock of [sessionStorage, localStorage]) {
    stock.removeItem(JETON);
    stock.removeItem(EXPIRATION);
  }
  localStorage.removeItem(SOUVENIR);
}
