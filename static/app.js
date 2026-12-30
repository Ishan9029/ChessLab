const PIECES = {
  P: "/static/pieces/wp.png",
  N: "/static/pieces/wknight.png",
  B: "/static/pieces/wb.png",
  R: "/static/pieces/wr.png",
  Q: "/static/pieces/wq.png",
  K: "/static/pieces/wk.png",
  p: "/static/pieces/bp.png",
  n: "/static/pieces/bknight.png",
  b: "/static/pieces/bb.png",
  r: "/static/pieces/br.png",
  q: "/static/pieces/bq.png",
  k: "/static/pieces/bk.png",
};

const app = document.getElementById("app");
const state = {
  view: "home",
  engines: [],
  timeControls: [],
  health: null,
  setupMode: "vs_engine",
  form: {
    engineId: "",
    level: 2,
    modelFile: "",
    side: "white",
    time: 180,
    eval: true,
    autoRotate: true,
    names: { white: "", black: "" },
    engineA: "",
    engineB: "",
    levelA: 2,
    levelB: 2,
    colors: "a_white",
  },
  game: null,
  ws: null,
  sel: null,
  promo: null,
  history: [],
  replay: null,
};

const esc = (value) => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

function api(path, opts) {
  return fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  }).then(async (r) => {
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.detail || r.statusText);
    return data;
  });
}

function fenMap(fen) {
  const board = {};
  const placement = fen.split(" ")[0];
  let r = 7, f = 0;
  for (const ch of placement) {
    if (ch === "/") { r -= 1; f = 0; continue; }
    if (/\d/.test(ch)) { f += Number(ch); continue; }
    board[r * 8 + f] = ch;
    f += 1;
  }
  return board;
}

function sqName(i) {
  return "abcdefgh"[i % 8] + (Math.floor(i / 8) + 1);
}
function nameToSq(n) {
  return n.charCodeAt(0) - 97 + (Number(n[1]) - 1) * 8;
}

function clockFmt(s) {
  s = Math.max(0, s);
  const m = Math.floor(s / 60);
  const sec = Math.floor(s % 60);
  const ds = Math.floor((s % 1) * 10);
  if (s < 10) return `${m}:${String(sec).padStart(2, "0")}.${ds}`;
  return `${m}:${String(sec).padStart(2, "0")}`;
}

function evalFill(ev) {
  if (!ev) return 50;
  if (ev.mate != null) return ev.mate > 0 ? 100 : 0;
  const cp = ev.cp ?? 0;
  return Math.round((0.5 + 0.5 * Math.tanh(cp / 400)) * 100);
}

function evalLabel(ev) {
  if (!ev) return "0.0";
  if (ev.mate != null) return `M${Math.abs(ev.mate)}`;
  const cp = ev.cp ?? 0;
  return (Math.abs(cp) / 100).toFixed(1);
}

function evalWhiteWinning(ev) {
  if (!ev) return true;
  if (ev.mate != null) return ev.mate > 0;
  return (ev.cp ?? 0) >= 0;
}

function isFlipped(g) {
  if (g.humanColor === "black") return true;
  if (g.players?.black?.kind === "human" && g.players?.white?.kind !== "human") return true;
  return !!(g.autoRotate && g.turn === "black");
}

function el(html) {
  const t = document.createElement("template");
  t.innerHTML = html.trim();
  return t.content;
}

function render() {
  if (state.view === "home") renderHome();
  else if (state.view === "setup") renderSetup();
  else if (state.view === "game") renderGame();
  else if (state.view === "history") renderHistory();
  else if (state.view === "replay") renderReplay();
}

function nav() {
  return `<div class="topbar">
    <div class="brand" onclick="goHome()" style="cursor:pointer">Chess<span>Lab</span></div>
    <div>
      <button class="ghost" onclick="goHistory()">History</button>
      <button class="ghost" onclick="goHome()">Home</button>
    </div>
  </div>`;
}

function goHome() {
  if (state.ws) { state.ws.close(); state.ws = null; }
  state.view = "home";
  loadMeta().then(render);
}

function goHistory() {
  api("/api/games").then((d) => {
    state.history = d.games || [];
    state.view = "history";
    render();
  });
}

async function loadMeta() {
  const [eng, health] = await Promise.all([api("/api/engines"), api("/api/health")]);
  state.health = health;
  state.engines = (eng.engines || []).filter(e => !health.publicDemo || e.available);
  state.timeControls = eng.timeControls || [];
  const avail = state.engines.filter((e) => e.available);
  if (!state.form.engineId && avail[0]) state.form.engineId = avail[0].id;
  if (!state.form.engineA && avail[0]) state.form.engineA = avail[0].id;
  if (!state.form.engineB && (avail[1] || avail[0])) state.form.engineB = (avail[1] || avail[0]).id;
}

function renderHome() {
  const cards = [
    { mode: "vs_engine", title: "Play vs computer", tag: "You vs engine", blurb: state.health?.publicDemo ? "Play against the available chess engine." : "Face Stockfish, SONOX, or any UCI engine you dropped in." },
    { mode: "arena", title: "Arena", tag: "Engine vs engine", blurb: "Pit two models against each other with independent strength." },
    { mode: "pass_and_play", title: "Pass and play", tag: "Two humans", blurb: "Share a screen. Optional nicknames for Player 1 and Player 2." },
  ];
  app.innerHTML = nav() + `
    <div class="hero">
      <h1>ChessLab</h1>
      <p>${state.health?.publicDemo ? "Version 1.0 · Public CPU demo. Use pseudonyms; shared history is temporary." : "Play on this laptop or from any device on the Wi‑Fi."}</p>
    </div>
    <div class="cards">${cards.map((c) => `
      <div class="card" onclick="openSetup('${c.mode}')">
        <div class="tag">${c.tag}</div>
        <h2>${c.title}</h2>
        <p>${c.blurb}</p>
        <span class="chip">${state.health?.liveGames ?? 0} / ${state.health?.maxGames ?? 2} live</span>
      </div>`).join("")}
    </div>`;
}

window.openSetup = (mode) => {
  state.setupMode = mode;
  state.view = "setup";
  render();
};
window.goHome = goHome;
window.goHistory = goHistory;

function engineSelect(id, selected) {
  const opts = state.engines.map((e) => {
    const mark = e.available ? "" : " (unavailable)";
    return `<option value="${e.id}" ${e.id === selected ? "selected" : ""} ${e.available ? "" : "disabled"}>${e.name}${mark}</option>`;
  }).join("");
  return `<select id="${id}">${opts}</select>`;
}

function levelsFor(engineId) {
  return (state.engines.find((e) => e.id === engineId) || {}).levels || [];
}

function renderSetup() {
  const f = state.form;
  const titles = {
    vs_engine: ["Play vs computer", "Pick an engine, a strength, and a colour."],
    arena: ["Arena", "Two engines play. Choose strengths and colours."],
    pass_and_play: ["Pass and play", "Optional nicknames, or Player 1 / Player 2."],
  };
  const [title, sub] = titles[state.setupMode];
  let body = "";
  const tc = `<div class="field"><label>Time control</label><div class="seg">
    ${(state.timeControls.length ? state.timeControls : [{label:"3 min",seconds:180}]).map((t) =>
      `<button class="${f.time===t.seconds?"on":""}" onclick="setForm('time',${t.seconds})">${t.label}</button>`
    ).join("")}</div></div>`;

  if (state.setupMode === "vs_engine") {
    const eng = state.engines.find((e) => e.id === f.engineId);
    const levels = levelsFor(f.engineId);
    body += `<div class="field"><label>Engine</label>${engineSelect("eng", f.engineId)}</div>`;
    if (eng?.protocol === "alphazero" && eng.models?.length) {
      body += `<div class="field"><label>Checkpoint</label><select id="model">${eng.models.map((m)=>`<option ${m===f.modelFile?"selected":""}>${m}</option>`).join("")}</select></div>`;
    }
    body += `<div class="field"><label>Strength</label><div class="seg">${levels.map((lv)=>
      `<button class="${f.level===lv.index?"on":""}" onclick="setForm('level',${lv.index})">${lv.label}</button>`
    ).join("")}</div>
    <div class="note">${(levels[f.level]||levels[0]||{}).blurb||""}</div></div>`;
    body += `<div class="field"><label>Play as</label><div class="seg">
      ${["white","black","random"].map((s)=>`<button class="${f.side===s?"on":""}" onclick="setForm('side','${s}')">${s}</button>`).join("")}
    </div></div>`;
    if (eng && !eng.available) body += `<p class="err">${eng.reason}</p>`;
  } else if (state.setupMode === "arena") {
    body += `<div class="field"><label>Engine A (default White)</label>${engineSelect("engA", f.engineA)}</div>`;
    body += `<div class="field"><label>A strength</label><div class="seg">${levelsFor(f.engineA).map((lv)=>
      `<button class="${f.levelA===lv.index?"on":""}" onclick="setForm('levelA',${lv.index})">${lv.label}</button>`).join("")}</div></div>`;
    body += `<div class="field"><label>Engine B (default Black)</label>${engineSelect("engB", f.engineB)}</div>`;
    body += `<div class="field"><label>B strength</label><div class="seg">${levelsFor(f.engineB).map((lv)=>
      `<button class="${f.levelB===lv.index?"on":""}" onclick="setForm('levelB',${lv.index})">${lv.label}</button>`).join("")}</div></div>`;
    body += `<div class="field"><label>Colours</label><div class="seg">
      <button class="${f.colors==="a_white"?"on":""}" onclick="setForm('colors','a_white')">A white</button>
      <button class="${f.colors==="a_black"?"on":""}" onclick="setForm('colors','a_black')">A black</button>
      <button class="${f.colors==="random"?"on":""}" onclick="setForm('colors','random')">Random</button>
    </div></div>`;
  } else {
    body += `<div class="field"><label>White nickname</label><input id="nw" type="text" placeholder="Player 1" maxlength="40" value="${esc(f.names.white)}"></div>`;
    body += `<div class="field"><label>Black nickname</label><input id="nb" type="text" placeholder="Player 2" maxlength="40" value="${esc(f.names.black)}"></div>`;
    body += `<div class="field"><label>Board</label><div class="seg">
      <button class="${f.autoRotate?"on":""}" onclick="setForm('autoRotate',true)">Auto-rotate</button>
      <button class="${!f.autoRotate?"on":""}" onclick="setForm('autoRotate',false)">Fixed</button>
    </div></div>`;
  }
  body += tc;
  body += `<div class="field"><label>Evaluation bar (Stockfish max)</label><div class="seg">
    <button class="${f.eval?"on":""}" onclick="setForm('eval',true)">On</button>
    <button class="${!f.eval?"on":""}" onclick="setForm('eval',false)">Off</button>
  </div></div>`;

  app.innerHTML = nav() + `<div class="setup">
    <h1>${title}</h1><p class="sub">${sub}</p>
    ${body}
    <div class="row-btns">
      <button class="ghost" onclick="goHome()">Back</button>
      <button class="primary" onclick="startGame()">Start game</button>
    </div>
  </div>`;

  const bind = (id, key) => {
    const n = document.getElementById(id);
    if (n) n.onchange = () => { state.form[key] = n.value; renderSetup(); };
  };
  bind("eng", "engineId");
  bind("engA", "engineA");
  bind("engB", "engineB");
  bind("model", "modelFile");
}

window.setForm = (k, v) => { state.form[k] = v; renderSetup(); };

async function startGame() {
  const f = state.form;
  const body = {
    mode: state.setupMode,
    time_control_seconds: f.time,
    eval: f.eval,
  };
  if (state.setupMode === "vs_engine") {
    body.engine = { id: f.engineId, level: f.level, model_file: f.modelFile || undefined };
    body.side = f.side;
  } else if (state.setupMode === "arena") {
    body.engine_a = { id: f.engineA, level: f.levelA };
    body.engine_b = { id: f.engineB, level: f.levelB };
    body.colors = f.colors;
  } else {
    const nw = document.getElementById("nw")?.value;
    const nb = document.getElementById("nb")?.value;
    body.names = { white: nw, black: nb };
    body.auto_rotate = f.autoRotate;
  }
  try {
    const res = await api("/api/games", { method: "POST", body: JSON.stringify(body) });
    connectGame(res.id, res.state);
  } catch (e) {
    alert(e.message);
  }
}
window.startGame = startGame;

function connectGame(id, snap) {
  state.game = snap;
  state.sel = null;
  state.view = "game";
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/games/${id}`);
  state.ws = ws;
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "error") {
      state.game = { ...state.game, ...msg, error: msg.message || msg.error };
    } else {
      state.game = msg;
    }
    renderGame();
  };
  ws.onclose = () => {};
  renderGame();
}

function send(obj) {
  if (state.ws && state.ws.readyState === 1) state.ws.send(JSON.stringify(obj));
}

function renderBoard(g, interactive) {
  const flipped = isFlipped(g);
  const map = fenMap(g.fen);
  const last = g.lastMove;
  const from = last ? nameToSq(last.slice(0, 2)) : -1;
  const to = last ? nameToSq(last.slice(2, 4)) : -1;
  const legal = new Set(g.legalUci || []);
  const order = [];
  for (let r = 7; r >= 0; r--) for (let f = 0; f < 8; f++) order.push(flipped ? (7 - r) * 8 + (7 - f) : r * 8 + f);
  let html = `<div class="board">`;
  for (const i of order) {
    const light = ((Math.floor(i / 8) + (i % 8)) % 2) === 1;
    const cls = [
      "sq", light ? "light" : "dark",
      i === from || i === to ? "last" : "",
      state.sel === i ? "sel" : "",
      g.check && map[i] && map[i].toLowerCase() === "k" ? "check" : "",
    ].join(" ");
    const p = map[i];
    const name = sqName(i);
    let inner = p ? `<img class="piece" src="${PIECES[p]}" alt="${p}" draggable="false">` : "";
    if (state.sel != null) {
      const u = sqName(state.sel) + name;
      const uq = u + "q";
      if (legal.has(u) || legal.has(uq) || [...legal].some((x) => x.startsWith(u))) {
        if (!p) inner += `<span class="dot"></span>`;
      }
    }
    html += `<div class="${cls}" data-sq="${i}" onclick="onSq(${i})">${inner}</div>`;
  }
  html += `</div>`;
  return html;
}

window.onSq = (i) => {
  const g = state.game;
  if (!g || g.status !== "playing") return;
  const legal = g.legalUci || [];
  if (!legal.length) return;
  if (state.sel == null) {
    const starts = legal.some((u) => nameToSq(u.slice(0, 2)) === i);
    if (starts) { state.sel = i; renderGame(); }
    return;
  }
  if (state.sel === i) { state.sel = null; renderGame(); return; }
  const from = sqName(state.sel);
  const to = sqName(i);
  const matches = legal.filter((u) => u.startsWith(from + to));
  state.sel = null;
  if (!matches.length) { renderGame(); return; }
  if (matches.length > 1) {
    state.promo = { matches };
    renderGame();
    return;
  }
  send({ type: "move", uci: matches[0] });
};

window.promote = (uci) => { state.promo = null; send({ type: "move", uci }); };

function renderGame() {
  const g = state.game;
  if (!g) return;
  const fill = evalFill(g.eval);
  const whiteWin = evalWhiteWinning(g.eval);
  const lab = evalLabel(g.eval);
  const evalHtml = g.evalOn ? `<div><div class="evalbar">
      <div class="black" style="flex:${100-fill} 1 0">${whiteWin ? "" : `<span class="lab">${lab}</span>`}</div>
      <div class="white" style="flex:${fill} 1 0">${whiteWin ? `<span class="lab">${lab}</span>` : ""}</div>
    </div></div>` : "";
  const moves = g.moveLog || [];
  let moveHtml = "";
  for (let i = 0; i < moves.length; i += 2) {
    const n = i / 2 + 1;
    moveHtml += `<div>${n}.
      <button class="${g.viewPly===i+1?"on":""}" onclick="viewPly(${i+1})">${moves[i].san}</button>
      ${moves[i+1] ? `<button class="${g.viewPly===i+2?"on":""}" onclick="viewPly(${i+2})">${moves[i+1].san}</button>` : ""}
    </div>`;
  }
  const overlay = g.status !== "playing" ? `<div class="overlay"><div class="box">
    <h2>${esc(g.statusText || "Game over")}</h2>
    <p>${esc(g.endReason)}</p>
    <button class="primary" onclick="goHome()">Home</button>
  </div></div>` : "";
  const promo = state.promo ? `<div class="overlay"><div class="box"><h2>Promote</h2>
    ${state.promo.matches.map((u) => {
      const p = u[4] || "q";
      const map = { q: "Queen", r: "Rook", b: "Bishop", n: "Knight" };
      return `<button class="primary" style="margin:6px" onclick="promote('${u}')">${map[p] || p}</button>`;
    }).join("")}
  </div></div>` : "";

  app.innerHTML = nav() + `
    <div class="game-wrap">
      ${evalHtml}
      <div class="board-col">
        ${playerBar(g, isFlipped(g) ? "white" : "black")}
        ${renderBoard(g, true)}
        ${playerBar(g, isFlipped(g) ? "black" : "white")}
      </div>
      <div class="side">
        <h3>Moves</h3>
        <div class="moves">${moveHtml || "<span class='note'>No moves yet</span>"}</div>
        <div class="think">${esc(g.thinking)}</div>
        <div class="err">${esc(g.error)}</div>
        <div class="row-btns">
          <button class="ghost" onclick="viewPly(${(g.viewPly||0)-1})">◀</button>
          <button class="ghost" onclick="viewPly(${(g.viewPly||0)+1})">▶</button>
          <button class="ghost" onclick="send({type:'set_eval',on:${!g.evalOn}})">${g.evalOn?"Hide eval":"Show eval"}</button>
        </div>
        <div class="row-btns">
          <button class="ghost" onclick="send({type:'resign'})">Resign</button>
          <button class="ghost" onclick="goHome()">Leave</button>
        </div>
      </div>
    </div>${overlay}${promo}`;
}

function playerBar(g, color) {
  const name = g.players?.[color]?.name || (color === "white" ? "White" : "Black");
  const clock = g.clocks?.[color] || 0;
  return `<div class="playerbar">
    <strong>${esc(name)}</strong>
    <span class="clock ${g.turn===color?"active":""} ${clock<30?"low":""}">${clockFmt(clock)}</span>
  </div>`;
}

window.viewPly = (ply) => send({ type: "view_ply", ply });
window.send = send;

function renderHistory() {
  const rows = (state.history || []).map((g) => `
    <tr onclick="openReplay('${g.id}')">
      <td>${(g.created_at||"").slice(0,19).replace("T"," ")}</td>
      <td>${esc(g.white_name)} vs ${esc(g.black_name)}</td>
      <td>${esc(g.result)}</td>
      <td>${esc(g.end_reason)}</td>
    </tr>`).join("");
  app.innerHTML = nav() + `<div class="hist">
    <h1>History</h1>${state.health?.publicDemo ? "<p class=\"note\">Public, temporary demonstration history.</p>" : ""}
    <table><thead><tr><th>When</th><th>Players</th><th>Result</th><th>Reason</th></tr></thead>
    <tbody>${rows || "<tr><td colspan=4>No games yet</td></tr>"}</tbody></table>
  </div>`;
}

window.openReplay = async (id) => {
  const row = await api(`/api/games/${id}`);
  state.replay = row;
  state.view = "replay";
  renderReplay();
};

function renderReplay() {
  const row = state.replay;
  app.innerHTML = nav() + `<div class="setup">
    <h1>${esc(row.white_name)} vs ${esc(row.black_name)}</h1>
    <p class="sub">${esc(row.result)} — ${esc(row.end_reason)}</p>
    <pre style="white-space:pre-wrap;color:#ddd">${esc(row.pgn)}</pre>
    <div class="row-btns">
      <button class="ghost" id="copy-pgn">Copy PGN</button>
      <button class="ghost" onclick="goHistory()">Back</button>
    </div>
    </div>`;
  document.getElementById("copy-pgn").onclick = () => navigator.clipboard.writeText(String(row.pgn || ""));
}

loadMeta().then(render).catch((e) => {
  app.innerHTML = `<div class="setup"><h1>Cannot reach API</h1><p>${esc(e.message)}</p></div>`;
});
