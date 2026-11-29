// Turning text into HTML safely (static/markup.js).
import assert from "node:assert/strict";
import test from "node:test";

import { load } from "./load.js";

const { escHtml, renderRulesText } = load("markup.js");

test("escHtml escapes everything that could open a tag or end an attribute", () => {
  assert.equal(
    escHtml(`<img src="x" onerror=alert(1)>`),
    "&lt;img src=&quot;x&quot; onerror=alert(1)&gt;"
  );
});

test("escHtml escapes ampersands first, so nothing is unescaped twice", () => {
  assert.equal(escHtml("&lt; & >"), "&amp;lt; &amp; &gt;");
});

test("escHtml takes anything, not just strings", () => {
  assert.equal(escHtml(42), "42");
  assert.equal(escHtml(null), "null");
});

test("Rules text: blank lines separate paragraphs", () => {
  assert.equal(
    renderRulesText("One.\n\nTwo,\nstill two."),
    "<p>One.</p><p>Two,\nstill two.</p>"
  );
});

test("Rules text: a block of '- ' lines is a list", () => {
  assert.equal(
    renderRulesText("Pick one:\n\n- Fire\n- Cold"),
    "<p>Pick one:</p><ul><li>Fire</li><li>Cold</li></ul>"
  );
});

test("Rules text: **bold**, in paragraphs and list items", () => {
  assert.equal(
    renderRulesText("**Using a Higher-Level Spell Slot.** More.\n\n- **Acid.** Burns."),
    "<p><strong>Using a Higher-Level Spell Slot.</strong> More.</p><ul><li><strong>Acid.</strong> Burns.</li></ul>"
  );
});

test("Rules text is escaped before it's rendered", () => {
  assert.equal(
    renderRulesText("**<script>x</script>**"),
    "<p><strong>&lt;script&gt;x&lt;/script&gt;</strong></p>"
  );
});
