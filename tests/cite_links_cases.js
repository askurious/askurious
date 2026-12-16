// Runs the linking of short references written into a text (app/static/app.js) for tests/ui/test_cite_links.py in a
// small stand-in DOM: one reference list entry per work, a few text nodes. Prints each text as the pieces it became.
const fs = require("node:fs"), vm = require("node:vm");
const source = fs.readFileSync("app/static/app.js", "utf8");
const start = source.indexOf("// short references written into a text by hand");
const body = source.slice(source.indexOf("(function () {", start), source.indexOf("})();", start) + 5);

const TEXTS = [
  "nach Witzel (2000): Einstieg, zwei Themenblöcke",
  "nach Gläser & Laudel (2010): Rolle der Person",
  "Stichprobe nach Kish, 1965, Abschnitt 2",
  "Orme (2010, S. 4) und Unbekannt (1999)",
];
const ENTRIES = ["ref-witzel2000-das", "ref-glaser2010-experteninterviews", "ref-kish1965-survey", "ref-orme2010-getting"];
const nodes = TEXTS.map(function (text) {
  const node = { nodeValue: text, pieces: null, parentElement: { closest: function () { return null; } } };
  node.parentNode = { replaceChild: function (frag) { node.pieces = frag.children; } };
  return node;
});
const ctx = {
  document: {
    querySelectorAll: function () { return ENTRIES.map(function (id) { return { id: id }; }); },
    querySelector: function () { return {}; },
    createTreeWalker: function (root, what, filter) {
      const accepted = nodes.filter(function (n) { return filter.acceptNode(n) === 1; });
      let i = -1;
      return { nextNode: function () { i += 1; return i < accepted.length; }, get currentNode() { return accepted[i]; } };
    },
    createDocumentFragment: function () { const f = { children: [] }; f.appendChild = function (c) { f.children.push(c); }; return f; },
    createTextNode: function (t) { return { text: t }; },
    createElement: function () { return {}; },
  },
  NodeFilter: { SHOW_TEXT: 4, FILTER_ACCEPT: 1, FILTER_REJECT: 2 },
};
vm.createContext(ctx);
vm.runInContext(body, ctx);
console.log(JSON.stringify(nodes.map(function (n) {
  return (n.pieces || [{ text: n.nodeValue }]).map(function (p) { return p.href ? { link: p.textContent, href: p.href } : p.text; });
})));
