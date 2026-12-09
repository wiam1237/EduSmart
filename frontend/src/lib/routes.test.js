import assert from "node:assert/strict";
import test from "node:test";

import { analyserChemin } from "./routes.js";

test("reconnaît une prédiction et le jeton de réinitialisation", () => {
  assert.equal(analyserChemin("/predictions/12").page, "prediction");
  assert.equal(analyserChemin("/predictions/12").id, 12);
  const reset = analyserChemin("/reinitialiser-mot-de-passe?jeton=abc");
  assert.equal(reset.page, "reinitialiser");
  assert.equal(reset.params.get("jeton"), "abc");
});

test("reconnaît les onglets d'administration", () => {
  assert.equal(analyserChemin("/admin").onglet, "comptes");
  assert.equal(analyserChemin("/admin/profils-faibles").onglet, "profils-faibles");
  assert.equal(analyserChemin("/admin/inconnu").page, "introuvable");
});
