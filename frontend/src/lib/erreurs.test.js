import assert from "node:assert/strict";
import test from "node:test";

import { erreursChamps, messageDe } from "./erreurs.js";

test("place le message sous le champ refusé", () => {
  const detail = [{ loc: ["body", "focus_score"], msg: "150 hors des bornes [0 ; 100]" }];
  assert.equal(erreursChamps(detail).focus_score, "150 hors des bornes [0 ; 100]");
  assert.match(messageDe(detail, 422), /bornes/);
});

test("restitue un message d'authentification", () => {
  assert.equal(messageDe("Authentification requise.", 401), "Authentification requise.");
});
