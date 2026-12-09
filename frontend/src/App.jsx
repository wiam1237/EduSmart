import { useEffect } from "react";

import { AuthProvider, useAuth } from "./auth";
import { AppLayout } from "./layouts/AppLayout";
import { NavigationProvider, useNavigation } from "./navigation";
import { PAGES_PUBLIQUES } from "./lib/routes";
import { AccueilPage } from "./pages/AccueilPage";
import { AdminPage } from "./pages/AdminPage";
import { AssistantPage } from "./pages/AssistantPage";
import { ConnexionPage, InscriptionPage, OubliPage, ReinitialiserPage } from "./pages/AuthPages";
import { HistoriquePage } from "./pages/HistoriquePage";
import { FormulairePredictionPage, PredictionPage } from "./pages/PredictionPages";
import { ProfilPage } from "./pages/ProfilPage";
import { TableauPage } from "./pages/TableauPage";
import { Lien } from "./components/Lien";

function Ecran() {
  const { route, aller } = useNavigation();
  const { utilisateur, pret } = useAuth();

  const doitConnecter = pret && !utilisateur && !PAGES_PUBLIQUES.has(route.page);
  const dejaConnecte = pret && utilisateur && (route.page === "connexion" || route.page === "inscription");

  useEffect(() => {
    if (doitConnecter) {
      aller("/connexion");
    } else if (dejaConnecte) {
      aller("/");
    }
  }, [doitConnecter, dejaConnecte, aller]);

  if (!pret || doitConnecter || dejaConnecte) {
    return <p className="panel">Chargement de la session…</p>;
  }

  if (route.page === "admin" && utilisateur?.role !== "administrateur") {
    return (
      <section className="panel">
        <h2>Administration</h2>
        <p>Cette partie est réservée aux administrateurs.</p>
      </section>
    );
  }

  switch (route.page) {
    case "accueil":
      return <AccueilPage />;
    case "connexion":
      return <ConnexionPage />;
    case "inscription":
      return <InscriptionPage />;
    case "oublie":
      return <OubliPage />;
    case "reinitialiser":
      return <ReinitialiserPage />;
    case "predire":
      return <FormulairePredictionPage />;
    case "prediction":
      return <PredictionPage id={route.id} />;
    case "historique":
      return <HistoriquePage />;
    case "tableau":
      return <TableauPage />;
    case "profil":
      return <ProfilPage />;
    case "assistant":
      return <AssistantPage />;
    case "admin":
      return <AdminPage onglet={route.onglet} />;
    default:
      return (
        <section className="panel">
          <h2>Page introuvable</h2>
          <p>
            <Lien vers="/">Retour à l&apos;accueil</Lien>
          </p>
        </section>
      );
  }
}

export default function App() {
  return (
    <NavigationProvider>
      <AuthProvider>
        <AppLayout>
          <Ecran />
        </AppLayout>
      </AuthProvider>
    </NavigationProvider>
  );
}
