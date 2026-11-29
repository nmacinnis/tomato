// Load one of the page's pure classic scripts (static/rules.js, static/markup.js)
// and return its top-level functions. The script runs as-is: no export code in
// the file, and no DOM here, so a script that reaches for `document` or
// `window` throws, which keeps those files pure.
import { readFileSync } from "node:fs";
import vm from "node:vm";

export function load(file) {
  const src = readFileSync(new URL(`../../static/${file}`, import.meta.url), "utf8");
  const names = [...src.matchAll(/^function (\w+)/gm)].map((m) => m[1]);
  return vm.compileFunction(`${src}\nreturn { ${names.join(", ")} };`, [], {
    filename: file,
  })();
}
