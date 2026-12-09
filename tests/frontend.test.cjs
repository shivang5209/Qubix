const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const html = fs.readFileSync("backend/app/static/index.html", "utf8");
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];

function harness(fetch) {
  const nodes = {};
  const context = {URLSearchParams, AbortController, setTimeout, clearTimeout,
    setInterval: () => {}, fetch, location: {search: ""},
    document: {getElementById(id) {
      return nodes[id] ||= {innerHTML: "", textContent: "", value: "", scrollHeight: 0};
    }}};
  context.window = context;
  vm.createContext(context);
  // Initialize explicitly so no polling or startup request races the test.
  vm.runInContext(script.replace('init().catch(e => log(e.message));', ''), context);
  return {context, nodes, run: code => vm.runInContext(code, context)};
}
const ok = data => ({ok: true, status: 200, json: async () => data});
const health = {gateway_reachable: true, configured_agent_engine: "rules"};

test("reset clears selected incident, details, chat and empty feed", async () => {
  const app = harness(async p => ok(p === "/health" ? health : p === "/incidents" ? [] : {}));
  app.run('selected = "old"; document.getElementById("detail").innerHTML = "stale"; document.getElementById("chat").innerHTML = "old chat";');
  await app.context.resetDemo();
  assert.equal(app.run("selected"), null);
  assert.equal(app.nodes.detail.innerHTML, "");
  assert.equal(app.nodes.chat.innerHTML, "");
  assert.match(app.nodes.incidents.innerHTML, /No incidents yet/);
});

test("late incident detail cannot repaint after a reset", async () => {
  let resolve;
  const app = harness(p => p === "/incidents/old" ? new Promise(r => {resolve = r;})
    : Promise.resolve(ok(p === "/health" ? health : p === "/incidents" ? [] : {})));
  const pending = app.context.show("old");
  await app.context.resetDemo();
  resolve(ok({id: "old"}));
  await pending;
  assert.equal(app.nodes.detail.innerHTML, "");
  assert.equal(app.run("selected"), null);
});

test("request failures reach visible status and chat can retry", async () => {
  const app = harness(async () => ({ok: false, status: 401,
    json: async () => ({detail: "invalid key"})}));
  app.run('document.getElementById("q").value = "help";');
  await app.context.ask();
  assert.match(app.nodes.log.textContent, /401.*invalid key/);
  assert.equal(app.run("sending"), false);
});

test("non-JSON errors produce readable status", async () => {
  const app = harness(async () => ({ok: false, status: 502,
    json: async () => {throw Error("invalid JSON");}}));
  await app.context.detect(0);
  assert.match(app.nodes.log.textContent, /unreadable response.*502/);
});
