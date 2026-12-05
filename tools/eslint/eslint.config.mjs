// ESLint for the browser scripts app/static/*.js (code quality review 2026-12-02, E9), run by tests/ui/test_eslint.py
// from the repository's root: `npm ci --prefix tools/eslint`, then
//   node tools/eslint/node_modules/eslint/bin/eslint.js -c tools/eslint/eslint.config.mjs app/static/*.js
// The scripts are classic scripts that share the page's global scope: what app.js, participant.js and the few
// modules of their own define is named below, so a name used in one file and defined in another is no error, and a
// name defined nowhere is one. The file that defines a name sees it as its own (its entry below is off there).
import js from "@eslint/js";
import globals from "globals";

// app.js: the helpers of every researcher page
const APP = ["actionFailed", "askConfirm", "autosaveSettle", "copyText", "csrfToken", "de_en", "esc", "flash",
  "foldAllShow", "pageError", "pointerDrag", "postAndGo", "rowEdges", "safeDecode", "saveClock", "saveState", "say",
  "stale", "uiNum", "uiPercent", "undoArrows"];
// participant.js: the helpers of the participant pages
const PARTICIPANT = ["back", "focusGap", "forward", "interruptibleTask", "messageSummary", "roundHalfUp", "taskKey", "uiT"];
// scripts that publish one object each
const MODULES = {"audiostore.js": ["AskuriousAudioStore"], "interview-offline.js": ["AskuriousOffline"],
  "mic.js": ["AskuriousMic"], "richtext.js": ["QRichText"]};

const shared = Object.fromEntries([...APP, ...PARTICIPANT, ...Object.values(MODULES).flat()]
  .map((name) => [name, "readonly"]));
// set as `window.name = ...` (or `root.name`) in the file that defines them: a global there too
const ASSIGNED = ["askConfirm", "uiT", "QRichText"];
const own = (names) => Object.fromEntries(names.filter((name) => !ASSIGNED.includes(name))
  .map((name) => [name, "off"]));

export default [
  js.configs.recommended,
  {
    files: ["app/static/*.js"],
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: "script",
      // module: the few scripts the Node tests also load (`if (typeof module ...) module.exports = ...`)
      globals: {...globals.browser, ...shared, module: "readonly"},
    },
    rules: {
      // loose comparison only against null (== null is null or undefined)
      eqeqeq: ["error", "always", {null: "ignore"}],
      // a top-level function is the page's global, called from another script or the HTML
      "no-unused-vars": ["error", {vars: "local", args: "after-used", caughtErrors: "none"}],
    },
  },
  {files: ["app/static/app.js"], languageOptions: {globals: own(APP)}},
  {files: ["app/static/participant.js"], languageOptions: {globals: own(PARTICIPANT)}},
  ...Object.entries(MODULES).map(([file, names]) => ({files: ["app/static/" + file],
    languageOptions: {globals: own(names)}})),
];
