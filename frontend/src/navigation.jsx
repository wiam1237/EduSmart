import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

import { analyserChemin } from "./lib/routes";

const ContexteNavigation = createContext(null);

export function NavigationProvider({ children }) {
  const [href, setHref] = useState(() => window.location.pathname + window.location.search);

  useEffect(() => {
    const synchroniser = () => setHref(window.location.pathname + window.location.search);
    window.addEventListener("popstate", synchroniser);
    return () => window.removeEventListener("popstate", synchroniser);
  }, []);

  const aller = useCallback((vers) => {
    window.history.pushState({}, "", vers);
    setHref(window.location.pathname + window.location.search);
  }, []);

  const route = useMemo(() => analyserChemin(href), [href]);
  const valeur = useMemo(() => ({ href, route, aller }), [href, route, aller]);
  return <ContexteNavigation.Provider value={valeur}>{children}</ContexteNavigation.Provider>;
}

export function useNavigation() {
  const contexte = useContext(ContexteNavigation);
  if (!contexte) {
    throw new Error("Navigation hors contexte.");
  }
  return contexte;
}
