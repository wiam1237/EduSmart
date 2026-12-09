import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { useNavigation } from "./navigation";
import * as api from "./services/api";
import { effacerSession, enregistrerSession, lireJeton } from "./services/session";

const ContexteAuth = createContext(null);

export function AuthProvider({ children }) {
  const { aller } = useNavigation();
  const [utilisateur, setUtilisateur] = useState(null);
  const [pret, setPret] = useState(false);

  useEffect(() => {
    let ignore = false;
    if (!lireJeton()) {
      setPret(true);
      return undefined;
    }
    api
      .moi()
      .then((compte) => {
        if (!ignore) {
          setUtilisateur(compte);
        }
      })
      .catch(() => {
        effacerSession();
        if (!ignore) {
          setUtilisateur(null);
        }
      })
      .finally(() => {
        if (!ignore) {
          setPret(true);
        }
      });
    return () => {
      ignore = true;
    };
  }, []);

  useEffect(() => {
    const oublier = () => {
      setUtilisateur(null);
      aller("/connexion");
    };
    window.addEventListener("edusmart-session-expiree", oublier);
    return () => window.removeEventListener("edusmart-session-expiree", oublier);
  }, [aller]);

  const connecter = useCallback(async (email, motDePasse, souvenir = false) => {
    const jeton = await api.connexion(email, motDePasse);
    enregistrerSession(jeton.access_token, jeton.expires_in, souvenir);
    const compte = await api.moi();
    setUtilisateur(compte);
    return compte;
  }, []);

  const deconnecter = useCallback(() => {
    effacerSession();
    setUtilisateur(null);
    aller("/");
  }, [aller]);

  const valeur = useMemo(
    () => ({ utilisateur, pret, connecter, deconnecter, setUtilisateur }),
    [utilisateur, pret, connecter, deconnecter],
  );

  return <ContexteAuth.Provider value={valeur}>{children}</ContexteAuth.Provider>;
}

export function useAuth() {
  const contexte = useContext(ContexteAuth);
  if (!contexte) {
    throw new Error("Authentification hors contexte.");
  }
  return contexte;
}
