// Runs goAnew and postAndGo of app/static/app.js for tests/ui/test_go_anew.py with a stand-in window.location that
// behaves like a browser's: an address that differs in "#..." only is a jump within the page, not a load.
// Prints per case the final address and how often the page was loaded.
const fs = require("node:fs"), vm = require("node:vm");
const source = fs.readFileSync("app/static/app.js", "utf8").replace(/\r\n/g, "\n");  // a Windows checkout
const start = source.indexOf("function goAnew(url)"), post = source.indexOf("function postAndGo(url, body)");
const body = source.slice(start, source.indexOf("\n}\n", post) + 3);

async function run(open, target) {
  let href = open, loads = 0;
  function go(url) {
    const to = new URL(url, href).href;
    if (!to.includes("#") || to.split("#")[0] !== href.split("#")[0]) loads++;
    href = to;
  }
  const location = { get href() { return href; }, set href(v) { go(v); }, replace: go, reload() { loads++; } };
  const ctx = {
    URL, window: { location },
    actionFailed(status) { throw new Error("failed " + status); },
    fetch: async () => ({ ok: true, headers: { get: () => "1" }, json: async () => ({ location: target }) }),
  };
  vm.createContext(ctx);
  vm.runInContext(body, ctx);
  await ctx.postAndGo("/add", null);
  return { href, loads };
}

(async function () {
  const page = "http://x.test/surveys/abc/editor/?lang=de";
  console.log(JSON.stringify({
    first: await run(page, "/surveys/abc/editor/?lang=de#item-5"),
    next: await run(page + "#item-5", "/surveys/abc/editor/?lang=de#item-6"),
    again: await run(page + "#item-5", "/surveys/abc/editor/?lang=de#item-5"),
    plain: await run(page + "#item-5", "/surveys/abc/editor/?lang=de"),
    language: await run("http://x.test/surveys/abc/editor/", "/surveys/abc/editor/?lang=de#item-5"),
    other: await run(page, "/surveys/abc/editor/items/7?lang=de"),
  }));
})();
