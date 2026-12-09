import assert from "node:assert/strict";
import test from "node:test";

import { formaterNombre, signe } from "./nombres.js";

test("formate un score avec une virgule", () => {
  assert.equal(formaterNombre(60.93), "60,93");
  assert.equal(formaterNombre(null), "—");
});

test("préfixe le sens d'un écart", () => {
  assert.equal(signe(2.7), "+2,70");
  assert.equal(signe(-1.5), "−1,50");
});
