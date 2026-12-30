const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

test("Arena allows independent model selections and sends both to API", async () => {
  const source = fs.readFileSync(path.join(__dirname, "../static/app.js"), "utf8");
  const root = {innerHTML: ""};
  const nodes = new Map();
  const payloads = [];
  const engine = {id: "alphazero", name: "SONOX", protocol: "alphazero", available: true,
    models: ["alpha.pt", "beta.pt"], levels: [{index: 0, label: "Instant"}]};
  const document = {getElementById(id) {
    if (id === "app") return root;
    if (!nodes.has(id)) nodes.set(id, {value: "", onchange: null});
    return nodes.get(id);
  }};
  const context = vm.createContext({
    document, window: {}, alert() {},
    fetch: async (url, opts) => {
      if (url === "/api/engines") return {ok: true, json: async () => ({engines: [engine]})};
      if (url === "/api/health") return {ok: true, json: async () => ({ok: true})};
      if (url === "/api/games") {
        payloads.push(JSON.parse(opts.body));
        return {ok: false, json: async () => ({detail: "stop after request"})};
      }
      throw new Error("Unexpected URL " + url);
    }
  });
  await vm.runInContext(source + "\n;loadMeta().then(render);", context);
  vm.runInContext("window.openSetup('arena')", context);
  assert.match(root.innerHTML, /id="modelA"/);
  assert.match(root.innerHTML, /id="modelB"/);
  nodes.get("modelA").value = "alpha.pt";
  nodes.get("modelA").onchange();
  nodes.get("modelB").value = "beta.pt";
  nodes.get("modelB").onchange();
  await vm.runInContext("window.startGame()", context);
  assert.equal(payloads.length, 1);
  assert.equal(payloads[0].engine_a.model_file, "alpha.pt");
  assert.equal(payloads[0].engine_b.model_file, "beta.pt");
});



test("Human-facing names keep exact engine and checkpoint identities distinct",()=>{
 const source=fs.readFileSync(path.join(__dirname,"../static/app.js"),"utf8");
 const context=vm.createContext({document:{getElementById(){return {innerHTML:""}}},window:{},alert(){}});
 const result=JSON.parse(vm.runInContext(source+`\nJSON.stringify({
  iter:checkpointInfo("sonox_iter_18.pt"),sample:checkpointInfo("sonox_sl_2000.pt"),
  best:checkpointInfo("sonox_sl_best.pt"),torch:friendlyEngine({id:"torch",name:"Torch v4d"}),
  unknown:checkpointInfo("novel_architecture.pt"),select:competitorName({id:"alphazero",name:"SONOX",model_file:"sonox_iter_18.pt"})
 })`,context));
 assert.equal(result.iter.label,"Self-play iteration 18");
 assert.equal(result.sample.label,"Supervised checkpoint 2000");
 assert.match(result.sample.description,/not a chess rating/);
 assert.equal(result.best.label,"Supervised best checkpoint");
 assert.equal(result.torch,"Torch");
 assert.match(result.unknown.description,/not established/);
 assert.equal(result.select,"SONOX · Self-play iteration 18");
});
