import { useEffect, useState } from "react";

import { useAuth } from "../auth";
import { Avertissement } from "../components/Avertissement";
import { CourbeEvolution } from "../components/Courbe";
import { Lien } from "../components/Lien";
import { formaterDate, formaterNombre, signe } from "../lib/nombres";
import * as api from "../services/api";

function Puce({ children }) {
  return (
    <span className="puce" aria-hidden="true">
      {children}
    </span>
  );
}

function IconeMini({ d }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

function Delta({ valeur }) {
  if (valeur == null) {
    return null;
  }
  return <span className={valeur < 0 ? "delta baisse" : "delta hausse"}>{signe(valeur)}</span>;
}

function Jauge({ score }) {
  const part = Math.max(0, Math.min(100, Number(score) || 0));
  const angle = (part / 100) * 180;
  const rad = ((180 - angle) * Math.PI) / 180;
  const x = 80 + Math.cos(rad) * 58;
  const y = 88 - Math.sin(rad) * 58;
  const grand = angle > 180 ? 1 : 0;
  return (
    <svg className="jauge" viewBox="0 0 160 100" role="img" aria-label={`Score ${formaterNombre(part)} sur 100`}>
      <path d="M22 88 A58 58 0 0 1 138 88" fill="none" stroke="#e6ebe7" strokeWidth="14" strokeLinecap="round" />
      {part > 0 && (
        <path
          d={`M22 88 A58 58 0 ${grand} 1 ${x} ${y}`}
          fill="none"
          stroke="#6d8b76"
          strokeWidth="14"
          strokeLinecap="round"
        />
      )}
      <text x="80" y="82" textAnchor="middle" fontSize="22" fontWeight="700" fill="#1e2430">
        {Math.round(part)}%
      </text>
    </svg>
  );
}

export function AccueilPage() {
  const { utilisateur } = useAuth();
  const [stats, setStats] = useState(null);
  const [historique, setHistorique] = useState([]);

  useEffect(() => {
    if (!utilisateur) {
      return undefined;
    }
    let ignore = false;
    Promise.all([api.statistiquesPersonnelles(), api.historique(1)])
      .then(([personnelles, page]) => {
        if (ignore) {
          return;
        }
        setStats(personnelles);
        setHistorique(page.elements.slice(0, 3));
      })
      .catch(() => {
        if (!ignore) {
          setStats(null);
        }
      });
    return () => {
      ignore = true;
    };
  }, [utilisateur]);

  if (!utilisateur) {
    return (
      <section className="panel">
        <h2>Estimer et comprendre sa productivité</h2>
        <p>
          EduSmart calcule un score à partir d&apos;habitudes déclarées, montre les facteurs qui pèsent dans ce calcul
          et propose des conseils. Le score est une estimation, pas une note.
        </p>
        <p className="actions">
          <Lien vers="/connexion" className="bouton">
            Se connecter
          </Lien>
          <Lien vers="/inscription" className="bouton secondaire">
            Créer un compte
          </Lien>
        </p>
      </section>
    );
  }

  const aDesScores = stats && stats.nombre_predictions > 0;
  const initiales = utilisateur.nom_complet
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((mot) => mot[0]?.toUpperCase() || "")
    .join("");

  return (
    <div className="tableau-bord">
      <section className="kpis">
        <article className="carte kpi">
          <Puce>
            <IconeMini d="M5 19V9M10 19V5M15 19v-7M20 19V8" />
          </Puce>
          <div>
            <span>Dernier score</span>
            <strong>{aDesScores ? formaterNombre(stats.dernier_score) : "—"}</strong>
          </div>
        </article>
        <article className="carte kpi">
          <Puce>
            <IconeMini d="M8 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM16 13a3 3 0 1 0 0-6M3 20c.6-3 2.6-4.5 5-4.5s4.4 1.5 5 4.5M14 20c.4-2 1.6-3.2 3.2-3.6" />
          </Puce>
          <div>
            <span>Prédictions</span>
            <strong>{stats ? stats.nombre_predictions : "—"}</strong>
          </div>
        </article>
        <article className="carte kpi">
          <Puce>
            <IconeMini d="M12 3v18M7 8c0-2 2-3 5-3s5 1 5 3-2 3-5 3-5 1-5 3 2 3 5 3 5-1 5-3" />
          </Puce>
          <div>
            <span>Score moyen</span>
            <strong>{aDesScores ? formaterNombre(stats.score_moyen) : "—"}</strong>
          </div>
        </article>
        <article className="carte kpi verte">
          <Puce>
            <IconeMini d="M4 16c2-5 4-5 6 0s4 5 6 0 4-7 4-7" />
          </Puce>
          <div>
            <span>Écart récent</span>
            <strong>{aDesScores && stats.variation_depuis_precedente != null ? signe(stats.variation_depuis_precedente) : "—"}</strong>
          </div>
          <svg className="spark" viewBox="0 0 72 36" aria-hidden="true">
            <path d="M2 24c8-10 12-2 18-8s10 6 16-2 12 4 18-8 10 2 16 6" fill="none" stroke="#fff" strokeWidth="2" />
          </svg>
        </article>
      </section>

      <section className="carte span-2">
        <div className="entete-carte">
          <h2>
            Évolution {aDesScores && <span className="badge"><span className="point" />{stats.dernier_niveau?.libelle}</span>}
          </h2>
          <span className="meta">Vos saisies</span>
        </div>
        {aDesScores ? (
          <>
            <div className="mini-stats">
              <div className="mini">
                <span>Score moyen</span>
                <strong>
                  {formaterNombre(stats.score_moyen)}
                </strong>
              </div>
              <div className="mini">
                <span>Dernier score</span>
                <strong>
                  {formaterNombre(stats.dernier_score)}
                  <Delta valeur={stats.variation_depuis_precedente} />
                </strong>
              </div>
            </div>
            <CourbeEvolution points={stats.evolution} />
            <Avertissement>{stats.avertissement}</Avertissement>
          </>
        ) : (
          <p>Aucune prédiction enregistrée. Le formulaire reprend les variables du modèle.</p>
        )}
      </section>

      <section className="carte">
        <h2>Score</h2>
        <p className="meta">Part du score sur 100. Ce n&apos;est pas une note.</p>
        <Jauge score={aDesScores ? stats.dernier_score : 0} />
        {aDesScores && <p>Plus haut : {formaterNombre(stats.meilleur_score)}. Plus bas : {formaterNombre(stats.score_le_plus_bas)}.</p>}
      </section>

      <section className="carte profil-carte">
        <div className="avatar-grand" aria-hidden="true">{initiales}</div>
        <h2>{utilisateur.nom_complet}</h2>
        <p className="email">{utilisateur.email}</p>
        <div className="trois">
          <div>
            <strong>{stats?.nombre_predictions ?? "—"}</strong>
            <span>Prédictions</span>
          </div>
          <div>
            <strong>{aDesScores ? formaterNombre(stats.dernier_score, 0) : "—"}</strong>
            <span>Dernier</span>
          </div>
          <div>
            <strong>{utilisateur.role === "administrateur" ? "Admin" : "Étudiant"}</strong>
            <span>Rôle</span>
          </div>
        </div>
      </section>

      <section className="carte">
        <h2>Estimer un score</h2>
        <p className="meta">Six habitudes, un score expliqué, au plus trois conseils.</p>
        <div className="empilement" aria-hidden="true">
          <div className="fausse-carte une">
            <small>Niveau</small>
            <strong>Moyen</strong>
          </div>
          <div className="fausse-carte deux">
            <small>Estimation</small>
            <strong>0 – 100</strong>
          </div>
          <div className="fausse-carte fond">
            <small>EduSmart</small>
            <strong>SHAP</strong>
          </div>
        </div>
        <Lien vers="/predire" className="bouton">
          Nouvelle prédiction
        </Lien>
      </section>

      <section className="carte">
        <h2>Dernières prédictions</h2>
        {historique.length === 0 && <p>Rien d&apos;enregistré pour le moment.</p>}
        {historique.map((element) => (
          <Lien key={element.id} vers={`/predictions/${element.id}`} className="ligne-transfert">
            <span>
              <strong>{formaterNombre(element.score)}</strong>
              <small className="meta"> {formaterDate(element.cree_le)}</small>
            </span>
            <span className={element.niveau?.code === "faible" ? "delta baisse" : "delta hausse"}>
              {element.niveau?.libelle}
            </span>
          </Lien>
        ))}
      </section>

      <section className="carte securite">
        <div className="empreinte" aria-hidden="true">
          <svg viewBox="0 0 24 24">
            <path d="M12 3a7 7 0 0 0-7 7c0 2 .4 3.2 1 4.2M12 3a7 7 0 0 1 7 7c0 1.2-.2 2.2-.5 3.1" />
            <path d="M8 11a4 4 0 0 1 8 0c0 2.2-.6 3.6-1.4 5" />
            <path d="M12 11v4c0 2 .4 3.4 1 4.6" />
            <path d="M9 19c.4 1 1 1.8 1.6 2.4" />
          </svg>
        </div>
        <h2>Protégez le compte</h2>
        <p className="meta">Mettez à jour le mot de passe depuis le profil.</p>
        <Lien vers="/profil" className="bouton">
          Mettre à jour
        </Lien>
      </section>
    </div>
  );
}
