// Turning text into HTML safely. Pure functions, no DOM: tests/js checks them.
// Loaded as a classic script on every page; tests/js/load.js loads it in Node.

// Escape text for use inside HTML, attribute values included.
function escHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// A spell's Rules text (spells.py) → HTML. Escapes first, then renders the
// small markdown subset spells.py uses: blank-line paragraphs, "- " list
// items, **bold**.
function renderRulesText(md) {
  const inline = (s) => escHtml(s).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  return String(md)
    .split(/\n\s*\n/)
    .map((block) => {
      const lines = block.split("\n");
      if (lines.every((l) => l.startsWith("- "))) {
        return `<ul>${lines.map((l) => `<li>${inline(l.slice(2))}</li>`).join("")}</ul>`;
      }
      return `<p>${inline(block)}</p>`;
    })
    .join("");
}
