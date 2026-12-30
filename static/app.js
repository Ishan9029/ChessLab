const APP_VERSION = "5.1";
const RELEASE_CANDIDATE = false;

const PIECES = {
  P: "/static/pieces/chessnut/wP.svg",
  N: "/static/pieces/chessnut/wN.svg",
  B: "/static/pieces/chessnut/wB.svg",
  R: "/static/pieces/chessnut/wR.svg",
  Q: "/static/pieces/chessnut/wQ.svg",
  K: "/static/pieces/chessnut/wK.svg",
  p: "/static/pieces/chessnut/bP.svg",
  n: "/static/pieces/chessnut/bN.svg",
  b: "/static/pieces/chessnut/bB.svg",
  r: "/static/pieces/chessnut/bR.svg",
  q: "/static/pieces/chessnut/bQ.svg",
  k: "/static/pieces/chessnut/bK.svg",
};

const app = document.getElementById("app");
const state = {
  view: "home",
  datasetMode:"local",archivePreviewMeta:null,archiveSettings:{url:"",format:"zstd",zip_member:"",max_games:10000,network_mib:32,expanded_mib:128},hubMappingOpen:false,hubPreviewMeta:null,hubSettings:{repo:"Lichess/standard-chess-games",config:"default",split:"train",revision:"main",layout:"moves",pgn_column:"movetext",result_column:"Result",white_rating_column:"WhiteElo",black_rating_column:"BlackElo",max_rows:10000},datasetFile:null,datasetResult:null,datasetBusy:false,datasetError:"",datasetEpoch:0,datasetSettings:{min_rating:0,max_rating:4000,min_plies:1,max_plies:1000,validation_percent:20,seed:42,outcomes:["1-0","0-1","1/2-1/2"]},
  dashboard:null,dashboardEpoch:0,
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
    modelA: "",
    modelB: "",
    levelA: 2,
    levelB: 2,
    colors: "a_white",
  },
  pendingArchiveSource:null,pendingHubSource:null,pendingTrainingDataset:null,datasetTransferTarget:"",trainingSpec:null,trainingCatalog:null,trainingValidation:null,trainingTab:"workflow",trainingSelected:null,trainingBusy:false,trainingExporting:false,trainingEpoch:0,trainingError:"",trainingMessage:"",notebook:null,notebookIndex:0,notebookName:"",notebookImporting:false,notebookImportEpoch:0,
  graphViewportZoom:1,graphFullscreen:false,graphFullLibrary:true,graphFullInspector:true, graphSpec:null,graphOps:{},graphTemplates:[],graphLibrary:[],graphAnalysis:null,graphSelected:null,graphConnect:null,graphSaved:null,graphParent:null,graphTemplate:"blank",graphBusy:false,graphSaving:false,graphEpoch:0,graphError:"",
  studioDesign:{name:"SONOX Small",channels:128,blocks:10,parent_id:null}, studioTemplates:[], studioDesigns:[], studioAnalysis:null, studioStage:"trunk", studioParent:null, studioSaved:null, studioEpoch:0, studioBusy:false, studioSaving:false, studioError:"",
  game: null,
  gamePaint: null, gamePending: null, gameFlip: null, spectatorPaint: null, benchmarkRequest: 0,
  dragStart: null, suppressBoardClick: false,
  ws: null,
  sel: null,
  promo: null,
  history: [], historyError:"", historyLoading:false, historyRequest:0,
  replay: null,
  benchmarkRuns: [],
  benchmarkRun: null,
  benchmarkReplay: null, benchmarkReplayRequest: 0,
  benchmarkActive: false,
  benchmarkGames: 2,
  benchmarkPlies: 160, benchmarkOpeningId:"initial-v1", benchmarkOpeningSuites:[], benchmarkSource:null, benchmarkReuseBusy:false,
  benchmarkError: "",
  benchmarkTimer: null,
  benchmarkStarting: false,
  diagRuns: [], diagRun: null, diagSuites:[], diagSuiteId:"mate-in-one-v1", diagProofRoot:0, diagProofReply:0, diagActive:false, diagTimer:null, diagError:"", diagStarting:false, diagPosition:0, diagBoardMode:"before",
};

function api(path, opts) {
  return fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  }).then(async (r) => {
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(Array.isArray(data.detail)?data.detail.map(x=>x.msg||String(x)).join("; "):data.detail || r.statusText);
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
  if (g.orientation != null) return g.orientation === "black";
  if (state.game === g && state.gameFlip != null) return state.gameFlip;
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
  else if (state.view === "catalog") renderCatalog();
  else if (state.view === "benchmarks") renderBenchmarks();
  else if (state.view === "diagnostics") renderDiagnostics();
  else if (state.view === "studio") renderStudio();
  else if (state.view === "graph") renderGraph();
  else if (state.view === "training") renderTraining();
  else if (state.view === "datasets") renderDatasets();
  else if (state.view === "game") renderGame();
  else if (state.view === "history") renderHistory();
  else if (state.view === "replay") renderReplay();
}

let previousNavigationKey = "";
function ensureActiveNavigation(){
  const nav=app.querySelector?.(".research-nav nav"),item=nav?.querySelector(".nav-current");
  if(!nav||!item)return;
  const r=nav.getBoundingClientRect(),b=item.getBoundingClientRect();
  if(b.right>r.right)nav.scrollLeft+=b.right-r.right+7;
  else if(b.left<r.left)nav.scrollLeft-=r.left-b.left+7;
  if(window.matchMedia?.("(min-width: 1180px)").matches){
    if(b.bottom>r.bottom)nav.scrollTop+=b.bottom-r.bottom+7;
    else if(b.top<r.top)nav.scrollTop-=r.top-b.top+7;
  }
}
function setNavigationExpanded(open,restoreFocus=false){
  const header=app.querySelector?.(".research-nav"),button=header?.querySelector(".nav-toggle");
  if(!header||!button)return;
  header.classList.toggle("nav-expanded",open);
  button.setAttribute("aria-expanded",String(open));
  button.querySelector("span").textContent=open?"Close tools":"All tools";
  if(!open)window.requestAnimationFrame?.(ensureActiveNavigation);
  if(restoreFocus)button.focus();
}
window.toggleNavigation=()=>setNavigationExpanded(!app.querySelector?.(".research-nav")?.classList.contains("nav-expanded"));
document.addEventListener?.("keydown",e=>{
  if(e.key==="Escape"&&app.querySelector?.(".research-nav.nav-expanded")){
    setNavigationExpanded(false,true);e.preventDefault();
  }
});
window.addEventListener?.("resize",()=>{
  if(window.matchMedia?.("(min-width: 1180px)").matches)setNavigationExpanded(false);
  window.requestAnimationFrame?.(ensureActiveNavigation);
});
function nav(){
  if(state.view!=="graph"&&state.graphFullscreen){
    state.graphFullscreen=false;
    document.body?.classList.remove("graph-screen-open");
    if(graphOwnNativeFullscreen&&document.fullscreenElement){graphOwnNativeFullscreen=false;document.exitFullscreen?.().catch(()=>{});}
  }
  const groups=[
    ["Workspace",[["Overview","goHome()","home","overview"],["Models","goCatalog()","catalog","layers"]]],
    ["Develop",[["Studio","goGraph()","graph","graph"],["Data","goDatasets()","datasets","data"],["Training","goTraining()","training","train"]]],
    ["Evaluate",[["Compare","openSetup('arena')","setup","compare"],["Benchmarks","goBenchmarks()","benchmarks","chart"],["Diagnostics","goDiagnostics()","diagnostics","target"],["History","goHistory()","history","history"]]],
    ["Play",[["Vs computer","openSetup('vs_engine')","play-computer","play"],["Pass and play","openSetup('pass_and_play')","play-local","people"]]]
  ];
  const playMode=state.view==="game"?state.game?.mode:state.setupMode;
  const active=state.view==="studio"?"graph":state.view==="replay"?"history":
    (state.view==="setup"||state.view==="game")?(playMode==="arena"?"setup":playMode==="pass_and_play"?"play-local":"play-computer"):state.view;
  const group=groups.find(([,items])=>items.some(([, ,view])=>view===active));
  const current=group?.[1].find(([, ,view])=>view===active)?.[0]||"Workspace";
  const key=state.view+":"+active+(state.view==="datasets"?":"+state.datasetMode:"");
  const changed=key!==previousNavigationKey;previousNavigationKey=key;
  window.requestAnimationFrame?.(()=>{
    ensureActiveNavigation();
    if(changed){window.scrollTo?.(0,0);document.title=current+" | ChessLab";}
  });
  return `<header class="topbar research-nav"><div class="brand-row"><button class="brand research-brand" onclick="goHome()" aria-label="ChessLab home"><span class="brand-mark"><svg viewBox="0 0 32 32" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M10 23V9h14"/><rect x="5" y="19" width="10" height="9" rx="2" fill="currentColor" stroke="none"/><rect x="5" y="4" width="10" height="10" rx="2" fill="currentColor" stroke="none"/><rect x="19" y="4" width="9" height="10" rx="2" fill="currentColor" stroke="none"/><circle cx="24" cy="24" r="3.2"/></svg></span><span class="brand-word">Chess<span>Lab</span></span><small class="version-tag">v${APP_VERSION}</small></button><button type="button" class="nav-toggle" aria-expanded="false" aria-controls="workspace-navigation" onclick="toggleNavigation()"><span>All tools</span><svg viewBox="0 0 24 24" aria-hidden="true" stroke="currentColor" stroke-width="2" fill="none"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button></div>
  <div class="nav-caption">RESEARCH WORKSPACE</div><nav id="workspace-navigation" aria-label="Main navigation">${groups.map(([name,items])=>`<div class="nav-group"><span class="nav-group-label">${name}</span>${items.map(([label,action,view,icon])=>`<button class="ghost nav-item ${["home","graph","benchmarks"].includes(view)?"nav-primary":""} ${active===view?"nav-current":""}" onclick="${action}" ${active===view?'aria-current="page"':""}>${dashIcon(icon)}<span>${label}</span></button>`).join("")}</div>`).join("")}</nav><div class="nav-foot"><span class="nav-local"><i></i> ${state.health?.publicDemo?"Private browser workspace":"Local workspace"}</span><small>Model training is designed here, not executed.</small>${RELEASE_CANDIDATE?'<span class="nav-candidate">Design candidate · not released</span>':""}</div></header><div class="workspace-context"><span>${group?.[0]||"Workspace"} <i>/</i> <strong>${escapeHTML(current)}</strong></span>${RELEASE_CANDIDATE?'<span class="candidate-badge">'+APP_VERSION+' candidate <span>· not released</span></span>':(state.health?.publicDemo?'<span class="candidate-badge">Public demo</span>':'<span class="candidate-badge">Local workspace</span>')}</div>`;
}

function goHome() {
  clearBoardDrag();
  if (state.ws) { state.ws.close(); state.ws = null; }
  stopBenchmarkPolling();stopDiagPolling();
  state.gamePaint = null;
  state.view = "home";
  loadMeta().then(render);
}

async function goHistory() {
  if (state.ws) { alert("Leave the current game before opening History."); return; }
  stopBenchmarkPolling();stopDiagPolling();
  const request=++state.historyRequest;
  state.view="history";state.historyError="";state.historyLoading=true;renderHistory();
  try{
    const d=await api("/api/games");
    if(state.view!=="history"||request!==state.historyRequest)return;
    state.history=d.games||[];
  }catch(e){
    if(state.view==="history"&&request===state.historyRequest)state.historyError=e.message;
  }finally{
    if(state.view==="history"&&request===state.historyRequest){state.historyLoading=false;renderHistory();}
  }
}

async function loadMeta() {
  const [eng, health] = await Promise.all([api("/api/engines"), api("/api/health")]);
  state.engines = (eng.engines || []).filter(e => !health.publicDemo || e.available);
  state.timeControls = (eng.timeControls || []).filter(t => !health.publicDemo || [60,180,600].includes(t.seconds));
  state.health = health;
  const avail = state.engines.filter((e) => e.available);
  if (!state.form.engineId && avail[0]) state.form.engineId = avail[0].id;
  if (!state.form.engineA && avail[0]) state.form.engineA = avail[0].id;
  if (!state.form.engineB && (avail[1] || avail[0])) state.form.engineB = (avail[1] || avail[0]).id;
}

const dashIcon=(kind)=>{
  const paths={
    overview:'<rect x="3" y="3" width="8" height="8" rx="1.5"/><rect x="13" y="3" width="8" height="8" rx="1.5"/><rect x="3" y="13" width="8" height="8" rx="1.5"/><rect x="13" y="13" width="8" height="8" rx="1.5"/>',
    data:'<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v7c0 2 3.6 3 8 3s8-1 8-3V5M4 12v7c0 2 3.6 3 8 3s8-1 8-3v-7"/>',
    graph:'<rect x="3" y="3" width="7" height="6" rx="1.4"/><rect x="14" y="15" width="7" height="6" rx="1.4"/><rect x="14" y="3" width="7" height="6" rx="1.4"/><path d="M10 6h4M6.5 9v9H14M17.5 9v6"/>',
    layers:'<path d="M3 7 12 3l9 4-9 4-9-4Zm0 5 9 4 9-4M3 17l9 4 9-4"/>',
    compare:'<path d="M5 5h14M5 19h14M8 5v14m8-14v14M3 10h18M3 14h18"/>',
    chart:'<path d="M3 20V4m0 16h18M7 16l4-5 4 2 5-7"/><circle cx="20" cy="6" r="1"/>',
    target:'<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.2"/>',
    train:'<path d="M3 18h4l4-12 4 12 3-8 3 8M3 21h18"/>',
    history:'<path d="M3 11a9 9 0 1 1 3 7M3 11V4m0 7h7M12 7v6l4 2"/>',
    play:'<path d="m8 5 12 7-12 7V5Z"/>',
    people:'<circle cx="7" cy="8" r="3"/><circle cx="17" cy="8" r="3"/><path d="M2 20v-3a5 5 0 0 1 10 0v3m0-3a5 5 0 0 1 10 0v3"/>'
  };
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[kind]||paths.graph}</svg>`;
};
const dashNum=n=>n==null?"—":Number(n).toLocaleString();
function dashSnapshot(){
  const available=state.engines.filter(e=>e.available).length;
  const checkpoints=state.engines.reduce((sum,e)=>sum+(e.models?.length||0),0);
  const d=state.dashboard;
  const designs=d?.graphs&&d?.studio?d.graphs.designs.length+d.studio.designs.length:null;
  const runs=d?.bench?.runs.length??null;
  return `<div class="dash-indicator"><span>Engines available</span><strong>${available}</strong><small>Installed engine inventory</small></div>
  <div class="dash-indicator"><span>Model checkpoints</span><strong>${checkpoints}</strong><small>Local neural weights</small></div>
  <div class="dash-indicator"><span>Design revisions</span><strong>${dashNum(designs)}</strong><small>Saved architecture blueprints</small></div>
  <div class="dash-indicator"><span>Benchmark runs</span><strong>${dashNum(runs)}</strong><small>Recorded experiments</small></div>`;
}
function dashTool(action,icon,title,desc){
  return `<button class="research-tool" onclick="${action}"><span class="tool-icon">${dashIcon(icon)}</span><span class="tool-copy"><strong>${title}</strong><span>${desc}</span></span><span class="tool-arrow" aria-hidden="true">↗</span></button>`;
}
const ENGINE_NAMES={stockfish:"Stockfish",alphazero:"SONOX",reckless:"Reckless",plentychess:"PlentyChess",torch:"Torch",obsidian:"Obsidian",caissa:"Caissa",berserk:"Berserk",dragon:"Dragon by Komodo"};
function friendlyEngine(e){
  if(!e)return "Chess engine";
  return ENGINE_NAMES[e.id||e.engineId]||e.name||"Chess engine";
}
function checkpointInfo(file){
  const name=String(file||"");
  const iter=name.match(/^sonox_iter_(\d+)\.p(?:t|th)$/i);
  if(iter)return {label:"Self-play iteration "+iter[1],description:"A SONOX model saved after self-play training. The iteration number identifies the checkpoint."};
  if(/^sonox_sl_best\.p(?:t|th)$/i.test(name))return {label:"Supervised best checkpoint",description:"SONOX checkpoint labeled best during supervised learning on recorded games. Playing strength is not independently guaranteed."};
  const sl=name.match(/^sonox_sl_(\d+)\.p(?:t|th)$/i);
  if(sl)return {label:"Supervised checkpoint "+sl[1],description:"SONOX saved during supervised learning. The number is its saved identifier, not a chess rating."};
  const stem=name.replace(/\.(pt|pth)$/i,"").replace(/^sonox[_ -]*/i,"").replace(/[_-]+/g," ").trim();
  return {label:stem? "Saved model: "+stem:"Saved neural model",description:"A local trained-weight file. Its training method and playing strength are not established by the filename."};
}
function engineName(e){
  if(!e)return "Unknown engine";
  const name=friendlyEngine(e),raw=e.name||name;
  return raw===name?name:raw.startsWith(name)?name+" · version "+raw.slice(name.length).trim().replace(/^v(?=\d)/i,""):raw;
}
function engineDescription(e){
  if(e.protocol==="alphazero")return "ChessLab's AlphaZero-inspired neural model. Select a saved set of learned weights.";
  if(e.id==="stockfish")return "General-purpose chess analysis and comparison engine; a useful reference opponent.";
  return e.protocol==="uci"?"External chess engine connected through the Universal Chess Interface (UCI).":"Remote chess engine; requires configuration.";
}
function competitorName(e,fallback="Model"){
  if(!e)return fallback;
  const file=e.model_file||e.modelFile;
  return file?"SONOX · "+checkpointInfo(file).label:friendlyEngine(e);
}
function gamePlayerName(name,engineId){
  if(!engineId)return name||"Player";
  const match=String(name||"").match(/^SONOX \(([^)]+\.p(?:t|th))\)$/i);
  return match?"SONOX · "+checkpointInfo(match[1]).label:competitorName({id:engineId,name});
}
function diagnosticSuiteName(id){return {"mate-in-one-v1":"Checkmate in one","mate-in-two-v1":"Forced checkmate in two","defend-mate-v1":"Avoid immediate checkmate"}[id]||id;}
function openingSuiteName(id){return {"initial-v1":"Starting position","mixed-openings-v1":"Mixed openings"}[id]||id;}
function dashRunLabel(run){return escapeHTML(competitorName(run?.engine_a,"Model A"))+" vs "+escapeHTML(competitorName(run?.engine_b,"Model B"));}

function dashBenchmark(d){
  const run=d?.bench?.runs?.[0];
  if(!d)return '<p class="dash-empty">Loading saved benchmark data…</p>';
  if(!d.bench)return '<p class="dash-empty">Benchmark records could not be loaded.</p>';
  if(!run)return '<div class="dash-empty"><strong>No benchmark results yet.</strong><p>Run a color-balanced comparison to measure outcomes and latency.</p><button class="ghost" onclick="goBenchmarks()">Start a benchmark ↗</button></div>';
  const s=run.summary,segments=[["A",s.a_wins,"outcome-a"],["Draw",s.draws,"outcome-draw"],["B",s.b_wins,"outcome-b"],["Excluded",s.truncated+s.errors+s.cancelled,"outcome-excluded"]];
  const attempts=segments.reduce((n,x)=>n+x[1],0);
  return `<div class="dash-run"><small>${escapeHTML(run.status.toUpperCase())} · LATEST RUN</small><strong>${dashRunLabel(run)}</strong><div class="dash-run-stat">${s.completed}<small> / ${run.requested_games} games scored</small></div>
    ${attempts?`<div class="outcome-bar" role="img" aria-label="${segments.map(x=>x[0]+" "+x[1]).join(", ")}">${segments.filter(x=>x[1]).map(x=>`<span class="${x[2]}" style="flex:${x[1]}"></span>`).join("")}</div>`:"<p class='quiet'>Waiting for recorded games.</p>"}
    <div class="chart-legend">${segments.map(x=>`<span><i class="${x[2]}"></i>${x[0]} ${x[1]}</span>`).join("")}</div><p class="quiet">${s.completed?"A score "+(s.a_score*100).toFixed(1)+"% on scored outcomes":"No scored outcomes yet. Exclusions are not draws."}</p><button class="ghost" onclick="goBenchmarks()">Open benchmark lab ↗</button></div>`;
}
function dashDiagnostic(d){
  if(!d)return '<p class="dash-empty">Loading diagnostic evidence…</p>';
  if(!d.diag)return '<p class="dash-empty">Diagnostic records could not be loaded.</p>';
  const r=d.diag.runs[0];
  if(!r)return '<div class="dash-empty"><strong>Find the weak spots.</strong><p>Run exact position tests and inspect each missed move with evidence.</p><button class="ghost" onclick="goDiagnostics()">Start a diagnostic ↗</button></div>';
  return `<div class="dash-run"><small>${escapeHTML(r.status.toUpperCase())} · LATEST SUITE</small><strong>${dashRunLabel(r)}</strong>${["a","b"].map(k=>{const v=r.summary[k];return `<div class="dash-diagnostic-row"><span>Model ${k.toUpperCase()}</span><strong>${v.solved} / ${v.tested}</strong><progress max="${Math.max(1,v.tested)}" value="${v.solved}" aria-label="Model ${k.toUpperCase()} solved positions"></progress></div>`;}).join("")}<p class="quiet">Exact suite: ${escapeHTML(diagnosticSuiteName(r.suite))}. Not a general strength rating.</p><button class="ghost" onclick="goDiagnostics()">Inspect evidence ↗</button></div>`;
}
function dashHistory(d){
  if(!d)return '<p class="dash-empty">Loading local game history…</p>';
  if(!d.history)return '<p class="dash-empty">Game history could not be loaded.</p>';
  const rows=d.history.games.slice(0,3);
  return rows.length?rows.map(g=>`<div class="dash-history-row"><span><strong>${escapeHTML(gamePlayerName(g.white_name,g.white_engine))} vs ${escapeHTML(gamePlayerName(g.black_name,g.black_engine))}</strong><small>${escapeHTML(String(g.created_at||"").slice(0,10))}</small></span><span class="chip">${escapeHTML(resultLabel(g.result))}</span></div>`).join(""):'<div class="dash-empty"><strong>No recorded games.</strong><p>Play a game or run an arena session to start your history.</p></div>';
}
function dashDesigns(d){
  if(!d)return '<p class="dash-empty">Loading design revisions…</p>';
  if(!d.graphs||!d.studio)return '<p class="dash-empty">Design library could not be fully loaded.</p>';
  const g=d.graphs.designs[0],s=d.studio.designs[0],latest=!g?s:!s?g:g.created_at>s.created_at?g:s;
  return latest?`<div class="dash-run"><small>LATEST SAVED DESIGN</small><strong>${escapeHTML(latest.graph?.name||latest.design?.name||"Design")}</strong><div class="dash-run-stat">${dashNum(latest.analysis.total_parameters)}<small> parameters</small></div><span class="quiet">Revision ${latest.revision} · ${escapeHTML(latest.status||"Validated design")}</span><button class="ghost" onclick="goGraph()">Open Model Studio ↗</button></div>`:'<div class="dash-empty"><strong>Your next architecture starts here.</strong><p>Choose a template or build a neural network from an empty canvas.</p><button class="ghost" onclick="goGraph()">Open Model Studio ↗</button></div>';
}
function dashActivity(d){
  if(!d)return '<p class="dash-empty">Loading activity records…</p>';
  const sources=[d.bench?.runs,d.diag?.runs,d.graphs?.designs,d.studio?.designs,d.history?.games];
  const partial=sources.some(x=>!x);
  const key=date=>date.getFullYear()+"-"+String(date.getMonth()+1).padStart(2,"0")+"-"+String(date.getDate()).padStart(2,"0");
  const counts=new Map();
  for(const source of sources)for(const item of source||[]){
    const date=new Date(item.created_at);if(Number.isNaN(date.valueOf()))continue;
    const k=key(date);counts.set(k,(counts.get(k)||0)+1);
  }
  const days=Array.from({length:28},(_,i)=>{const date=new Date();date.setDate(date.getDate()-27+i);const k=key(date);return {k,n:counts.get(k)||0};});
  const total=days.reduce((a,b)=>a+b.n,0),max=Math.max(1,...days.map(d=>d.n));
  return `<div class="dash-activity"><div class="dash-run-stat">${dashNum(total)} <small>recorded actions</small></div><div class="dash-heatmap" role="img" aria-label="Daily activity count, last 28 days. ${days.map(x=>x.k+" "+x.n).join(", ")}">${days.map(x=>`<span title="${x.k}: ${x.n} saved item(s)" class="heat-cell ${x.n?"heat-"+Math.max(1,Math.ceil(x.n/max*4)):"heat-empty"}"></span>`).join("")}</div><div class="dash-heat-legend"><span>4 weeks ago</span><span>Today</span></div><p class="quiet">${partial?"Partial data: some records unavailable.":"Based on saved runs, designs and games. No simulated activity."}</p></div>`;
}
function dashBento(){
  const d=state.dashboard,active=state.health?.liveGames??0;
  return `<article class="dash-box dash-benchmark"><div class="dash-card-head"><div><span class="eyebrow">01 / EVALUATE</span><h2>Benchmark results</h2></div><span class="dash-card-icon">${dashIcon("chart")}</span></div>${dashBenchmark(d)}</article>
  <article class="dash-box dash-diagnostic"><div class="dash-card-head"><div><span class="eyebrow">02 / INSPECT</span><h2>Tactical diagnostics</h2></div><span class="dash-card-icon">${dashIcon("target")}</span></div>${dashDiagnostic(d)}</article>
  <article class="dash-box dash-designs"><div class="dash-card-head"><div><span class="eyebrow">03 / BUILD</span><h2>Architecture library</h2></div><span class="dash-card-icon">${dashIcon("layers")}</span></div>${dashDesigns(d)}</article>
  <article class="dash-box dash-activity-box"><div class="dash-card-head"><div><span class="eyebrow">04 / TRACK</span><h2>Research activity</h2></div><span class="dash-card-icon">${dashIcon("chart")}</span></div>${dashActivity(d)}</article>
  <article class="dash-box dash-history"><div class="dash-card-head"><div><span class="eyebrow">05 / PLAY</span><h2>Recent games</h2></div><span class="dash-card-icon">${dashIcon("history")}</span></div>${dashHistory(d)}<div class="dash-history-footer"><span class="quiet">${active} active play session(s)</span><button class="ghost" onclick="goHistory()">History ↗</button></div></article>`;
}
async function refreshDashboard(){
  const ticket=++state.dashboardEpoch;
  const endpoints={bench:"/api/benchmarks",diag:"/api/diagnostics",graphs:"/api/graph/designs",studio:"/api/studio/designs",history:"/api/games",health:"/api/health"};
  const names=Object.keys(endpoints),answers=await Promise.allSettled(names.map(k=>api(endpoints[k])));
  if(state.view!=="home"||ticket!==state.dashboardEpoch)return;
  state.dashboard=Object.fromEntries(names.map((k,i)=>[k,answers[i].status==="fulfilled"?answers[i].value:null]));
  if(state.dashboard.health)state.health=state.dashboard.health;
  const metrics=document.getElementById("workspace-snapshot"),bento=document.getElementById("dashboard-bento"),stamp=document.getElementById("dashboard-stamp");
  if(metrics)metrics.innerHTML=dashSnapshot();
  if(bento)bento.innerHTML=dashBento();
  if(stamp)stamp.textContent="Updated "+new Date().toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"});
}
window.refreshDashboard=refreshDashboard;
function renderHome() {
  app.innerHTML = nav() + `
    <main class="research-shell dashboard-shell">
      <section class="research-hero dash-hero">
        <div class="hero-copy"><div class="eyebrow"><span class="status-dot"></span> CHESSLAB / ${state.health?.publicDemo?"PUBLIC RESEARCH DEMO":"LOCAL RESEARCH WORKSPACE"}</div><h1>Build chess AI.<br><em>Prove it.</em></h1>
          <p>Design neural architectures, prepare training workflows, evaluate models and turn weaknesses into the next experiment.</p>
          <div class="hero-actions"><button class="primary" onclick="goGraph()">Open Model Studio <span aria-hidden="true">↗</span></button><button class="ghost" onclick="goBenchmarks()">Run a benchmark</button></div>
          <div class="hero-meta"><span><i></i> ${state.health?.publicDemo?"Private browser workspace":"Local workspace"}</span><span>${state.health?.publicDemo?"Your browser has a separate, temporary workspace. Export important work before leaving.":"Training designed, never started here"}</span></div>
        </div>
        <div class="hero-art" aria-hidden="true"><svg class="hero-orbit" viewBox="0 0 360 260" fill="none"><circle cx="180" cy="130" r="113" stroke="currentColor" opacity=".23"/><circle cx="180" cy="130" r="92" stroke="currentColor" opacity=".34" stroke-dasharray="3 7"/><circle cx="180" cy="130" r="136" stroke="currentColor" opacity=".13"/><path d="M23 130H337M180 5v250" stroke="currentColor" opacity=".18" stroke-dasharray="3 8"/><path d="M78 80 112 58 145 88 184 53 239 110 282 85M78 193 126 168 153 205 210 179 269 201" stroke="currentColor" opacity=".25" stroke-width="1.4"/>${[[78,80],[112,58],[145,88],[184,53],[239,110],[282,85],[78,193],[126,168],[153,205],[210,179],[269,201]].map(([x,y])=>`<circle cx="${x}" cy="${y}" r="3" fill="currentColor" opacity=".63"/>`).join("")}</svg><div class="hero-art-grid">${Array.from({length:64},(_,i)=>`<span class="${(Math.floor(i/8)+i%8)%2?"art-dark":"art-light"} ${i===19||i===36?"art-cell-selected":""}">${i===19?`<img src="${PIECES.N}" alt="">`:i===36?`<img src="${PIECES.k}" alt="">`:""}</span>`).join("")}</div><div class="hero-art-label"><i></i> CHESS × RESEARCH</div></div>
        <div class="hero-network" aria-label="Research workflow"><div class="hero-network-head"><span>RESEARCH LOOP</span><span>Design · prepare · evaluate · refine</span></div>
          <div class="hero-network-grid"><button onclick="goGraph()"><small>01</small>${dashIcon("graph")}<span><strong>Design</strong><small>Architecture</small></span></button><button onclick="goTraining()"><small>02</small>${dashIcon("train")}<span><strong>Prepare</strong><small>Training workflow</small></span></button><button onclick="goBenchmarks()"><small>03</small>${dashIcon("chart")}<span><strong>Evaluate</strong><small>Benchmark</small></span></button><button onclick="goDiagnostics()"><small>04</small>${dashIcon("target")}<span><strong>Refine</strong><small>Diagnostics</small></span></button></div>
        </div>
      </section>
      <section class="dash-metric-strip" id="workspace-snapshot" aria-label="Workspace metrics">${dashSnapshot()}</section>
      <section class="research-section dashboard-insights"><div class="section-heading"><div><div class="eyebrow">RESEARCH INTELLIGENCE</div><h2>Your workspace, at a glance.</h2></div><div class="dashboard-refresh"><small id="dashboard-stamp">Loading local records…</small><button class="ghost" onclick="refreshDashboard()">Refresh</button></div></div><div id="dashboard-bento" class="dashboard-bento">${dashBento()}</div></section>
      <section class="research-section"><div class="section-heading"><div><div class="eyebrow">WORKBENCH</div><h2>Tools for every step.</h2></div><span class="quiet">Choose where to begin</span></div>
        <div class="research-tools">
          ${dashTool("goCatalog()","layers","Model library","Browse available engines and trained checkpoints.")}
          ${dashTool("openSetup('arena')","compare","Comparison arena","Choose two independent model versions and presets.")}
          ${dashTool("goBenchmarks()","chart","Benchmark lab","Color-balanced trial runs with live viewing.")}
          ${dashTool("goDiagnostics()","target","Position diagnostics","Pinpoint missed tactics with replayable evidence.")}
          ${dashTool("goGraph()","graph","Model Studio","Build novel architectures with a graphical canvas.")}
          ${dashTool("goDatasets()","layers","Dataset workspace","Inspect PGN games, remove duplicates and prepare training data.")}
          ${dashTool("goTraining()","train","Training workflow","Compose learning stages; export executable notebooks.")}
          ${dashTool("goHistory()","history","Result history","Review completed games and archived PGN.")}
        </div>
      </section>
      <section class="research-section secondary-tools"><div class="section-heading"><div><div class="eyebrow">THE BOARD</div><h2>Play a game.</h2></div></div><div class="research-tools two">
        ${dashTool("openSetup('vs_engine')","play","Play vs computer","Challenge an installed engine.")}
        ${dashTool("openSetup('pass_and_play')","people","Pass and play","Share a local two-player board.")}
      </div></section>
      <footer class="dash-footer"><span>CHESSLAB · VERSION ${APP_VERSION}${RELEASE_CANDIDATE?" - CANDIDATE (NOT RELEASED)":""}</span><span>Research first. Every result is evidence.</span></footer>
    </main>`;
  refreshDashboard();
}

function goCatalog() {
  if (state.ws) { alert("Leave the current game before opening Models."); return; }
  stopBenchmarkPolling();
  state.view = "catalog";
  loadMeta().then(render).catch(e => {
    app.innerHTML = nav() + `<main class="research-shell"><p class="err">${escapeHTML(e.message)}</p></main>`;
  });
}
window.goCatalog = goCatalog;
function renderCatalog() {
  const items = [];
  for (const e of state.engines) {
    if (e.protocol === "alphazero" && e.models?.length) {
      for (const model of e.models) items.push({engine:e, model});
    } else items.push({engine:e, model:null});
  }
  const cards=(filter)=>items.map(({engine:e,model},i)=>({e,model,i})).filter(filter).map(({e,model,i})=>`
      <article class="model-card" data-model-file="${escapeHTML(model||"")}" data-engine-id="${escapeHTML(e.id)}">
        <div class="model-card-top"><span class="tool-icon">${e.protocol==="alphazero"?"AI":"ENGINE"}</span><span class="chip ${e.available?"":"warn"}">${e.available?"Ready to use":e.protocol==="uci"?"Not installed":"Unavailable"}</span></div>
        <h2>${escapeHTML(model?"SONOX · "+checkpointInfo(model).label:friendlyEngine(e))}</h2>
        <p>${escapeHTML(model?checkpointInfo(model).description:engineDescription(e))}</p>
        <div class="model-technical"><small>${model?"SAVED FILE":"REGISTERED ENGINE / VERSION"}</small><code>${escapeHTML(model||e.name)}</code></div>
        ${!e.available?`<p class="model-reason">${e.protocol==="uci"?"Engine program is not installed in the local library.":escapeHTML(e.reason)}</p><details class="model-detail"><summary>Technical details</summary><p>${escapeHTML(e.reason)}</p></details>`:`<p class="model-reason">${e.levels?.length||0} configurable search presets · ${state.health?.publicDemo?"shared CPU":"runs locally"}</p>`}
        <button class="ghost" data-compare-index="${i}" ${e.available?"":"disabled"}>Compare this ${model?"model":"engine"} <span aria-hidden="true">→</span></button>
      </article>`).join("");
  app.innerHTML=nav()+`<main class="research-shell catalog">
    <div class="catalog-heading"><div><div class="eyebrow">MODEL INVENTORY</div><h1>Model library</h1><p>Choose a saved neural network or a chess engine to compare. Files and registered versions remain visible for reproducible experiments.</p></div><button class="ghost" onclick="goCatalog()">Refresh inventory</button></div>
    <section class="catalog-group"><div class="section-heading"><div><div class="eyebrow">NEURAL NETWORKS</div><h2>Saved chess AI models</h2><p class="quiet">A checkpoint is a saved set of learned model weights. Compare different versions of the same architecture.</p></div></div><div class="catalog-grid">${cards(x=>x.e.protocol==="alphazero")||'<p class="quiet">No saved neural models available.</p>'}</div></section>
    <section class="catalog-group"><div class="section-heading"><div><div class="eyebrow">REFERENCE OPPONENTS</div><h2>Chess engines</h2><p class="quiet">Installed chess programs for play and comparison. Their registered versions are shown for traceability.</p></div></div><div class="catalog-grid">${cards(x=>x.e.protocol!=="alphazero")||'<p class="quiet">No external engine registry entries found.</p>'}</div></section>
    </main>`;
  app.querySelectorAll("[data-compare-index]").forEach(btn => {
    btn.addEventListener("click", () => {
      const {engine, model} = items[Number(btn.dataset.compareIndex)];
      state.form.engineA = engine.id;
      state.form.modelA = model || "";
      const alternate = items.find(x => x.engine.available && (x.engine.id !== engine.id || x.model !== model));
      state.form.engineB = alternate?.engine.id || engine.id;
      state.form.modelB = alternate?.model || "";
      window.openSetup("arena");
    });
  });
}


function stopBenchmarkPolling() {
  if (state.benchmarkTimer) clearTimeout(state.benchmarkTimer);
  state.benchmarkTimer = null;
  state.benchmarkRequest++;
}
function benchmarkInProgress(run) {
  return run && ["queued","running"].includes(run.status);
}
async function goBenchmarks() {
  if (state.ws) { alert("Leave the current game before opening Benchmarks."); return; }
  stopBenchmarkPolling();
  state.view = "benchmarks";
  state.benchmarkError = "";
  try {
    await loadMeta();
    const result = await api("/api/benchmarks");
    state.benchmarkRuns = result.runs || [];state.benchmarkOpeningSuites=result.opening_suites||[];
    state.benchmarkActive = result.active;
    if (state.view !== "benchmarks") return;
    if (state.benchmarkRun) await openBenchmark(state.benchmarkRun.id);
    else renderBenchmarks();
  } catch (e) {
    state.benchmarkError = e.message;
    if (state.view === "benchmarks") renderBenchmarks();
  }
}
window.goBenchmarks = goBenchmarks;
window.newBenchmark = () => { stopBenchmarkPolling(); state.benchmarkRun = null; state.benchmarkSource=null; state.benchmarkReplay=null; state.benchmarkReplayRequest++; goBenchmarks(); };
async function openBenchmark(id) {
  stopBenchmarkPolling();
  const request = state.benchmarkRequest;
  try {
    const run = await api("/api/benchmarks/" + encodeURIComponent(id));
    if (state.view !== "benchmarks" || request !== state.benchmarkRequest) return;
    if(state.benchmarkRun?.id!==run.id){state.benchmarkReplay=null;state.benchmarkReplayRequest++;}
    state.benchmarkRun = run;
    state.benchmarkError = "";
    renderBenchmarks();
    if (benchmarkInProgress(run)) state.benchmarkTimer = setTimeout(() => openBenchmark(id), 650);
    else state.benchmarkActive = false;
  } catch (e) {
    if (request !== state.benchmarkRequest) return;
    state.benchmarkError = e.message;
    if (state.view === "benchmarks") {
      renderBenchmarks();
      if (benchmarkInProgress(state.benchmarkRun)) state.benchmarkTimer = setTimeout(() => openBenchmark(id), 1800);
    }
  }
}
window.openBenchmark = openBenchmark;
window.cancelBenchmark = async () => {
  if (!state.benchmarkRun) return;
  try {
    await api("/api/benchmarks/" + encodeURIComponent(state.benchmarkRun.id) + "/cancel", {method:"POST"});
    await openBenchmark(state.benchmarkRun.id);
  } catch(e) {state.benchmarkError=e.message; renderBenchmarks();}
};
window.startBenchmark = async () => {
  if (state.benchmarkStarting) return;
  const f = state.form;
  state.benchmarkStarting = true;
  state.benchmarkError = "";
  renderBenchmarks();
  try {
    const run = await api("/api/benchmarks",{method:"POST",body:JSON.stringify({
      engine_a:{id:f.engineA,level:f.levelA,model_file:f.modelA||undefined},
      engine_b:{id:f.engineB,level:f.levelB,model_file:f.modelB||undefined},
      games:state.benchmarkGames,max_plies:state.benchmarkPlies,opening_suite:state.benchmarkOpeningId,source_run_id:state.benchmarkSource?.id||null
    })});
    state.benchmarkActive = true;
    await openBenchmark(run.id);
  } catch(e) { state.benchmarkError=e.message; }
  finally { state.benchmarkStarting=false; if(state.view==="benchmarks")renderBenchmarks(); }
};
function benchmarkPreset(engineId,level) {
  const e=state.engines.find(e=>e.id===engineId);
  if(e?.protocol==="alphazero") return level.simulations===0?"Model prediction only (no search)":`${level.simulations} simulations · limit ${level.max_seconds}s`;
  return `${Math.round((level.movetime_seconds??0)*1000)} ms move budget${level.depth?" · depth "+level.depth:""}`;
}
function benchmarkCompetitor(side) {
  const f=state.form, engineKey="engine"+side, levelKey="level"+side, modelKey="model"+side;
  const levels=levelsFor(f[engineKey]).filter(l=>!state.health?.publicDemo || l.index<=1);
  if(levels.length&&!levels.some(l=>l.index===f[levelKey])) f[levelKey]=levels.find(l=>l.index===2)?.index??levels[0].index;
  return `<section class="competitor-card"><div class="competitor-heading"><span class="competitor-badge ${side==="B"?"competitor-b":""}">${side}</span><div><h2>Competitor ${side}</h2><p>Independent preset</p></div></div>
    <div class="field"><label for="benchEng${side}">Engine</label>${engineSelect("benchEng"+side,f[engineKey])}</div>
    ${checkpointSelect(f[engineKey],modelKey,"benchModel"+side,"Checkpoint")}
    <div class="field"><label for="benchLevel${side}">Strength preset</label><select id="benchLevel${side}">${levels.map(l=>`<option value="${l.index}" ${l.index===f[levelKey]?"selected":""}>${escapeHTML(l.label)} — ${escapeHTML(benchmarkPreset(f[engineKey],l))}</option>`).join("")}</select></div>
    </section>`;
}

function stopDiagPolling(){if(state.diagTimer)clearTimeout(state.diagTimer);state.diagTimer=null;}
async function goDiagnostics(){
  if(state.ws){alert("Leave the current game before opening diagnostics.");return;}
  stopBenchmarkPolling();stopDiagPolling();state.view="diagnostics";state.diagError="";
  try{
    await loadMeta();const data=await api("/api/diagnostics");state.diagRuns=data.runs;state.diagActive=data.active;state.diagSuites=data.suites||[];
    if(state.view!=="diagnostics")return;
    if(state.diagRun)await openDiagnostic(state.diagRun.id);else renderDiagnostics();
  }catch(e){state.diagError=e.message;if(state.view==="diagnostics")renderDiagnostics();}
}
window.goDiagnostics=goDiagnostics;
window.newDiagnostic=()=>{stopDiagPolling();state.diagRun=null;goDiagnostics();};
async function openDiagnostic(id){
  stopDiagPolling();
  try{
    const run=await api("/api/diagnostics/"+encodeURIComponent(id));
    if(state.view!=="diagnostics")return;
    if(state.diagRun?.id!==id){state.diagPosition=0;state.diagBoardMode="before";state.diagProofRoot=0;state.diagProofReply=0;}
    state.diagRun=run;state.diagError="";renderDiagnostics();
    if(["queued","running"].includes(run.status))state.diagTimer=setTimeout(()=>openDiagnostic(id),1200);
    else state.diagActive=false;
  }catch(e){state.diagError=e.message;if(state.view==="diagnostics")renderDiagnostics();}
}
window.openDiagnostic=openDiagnostic;
window.startDiagnostic=async()=>{
  if(state.diagStarting)return;
  state.diagStarting=true;state.diagError="";renderDiagnostics();
  const f=state.form;
  try{
    const run=await api("/api/diagnostics",{method:"POST",body:JSON.stringify({engine_a:{id:f.engineA,level:f.levelA,model_file:f.modelA||undefined},engine_b:{id:f.engineB,level:f.levelB,model_file:f.modelB||undefined},suite:state.diagSuiteId})});
    state.diagActive=true;await openDiagnostic(run.id);
  }catch(e){state.diagError=e.message;}
  finally{state.diagStarting=false;if(state.view==="diagnostics")renderDiagnostics();}
};
window.cancelDiagnostic=async()=>{try{await api("/api/diagnostics/"+encodeURIComponent(state.diagRun.id)+"/cancel",{method:"POST"});await openDiagnostic(state.diagRun.id);}catch(e){state.diagError=e.message;renderDiagnostics();}};
function renderDiagnostics(){
  if(state.diagRun){renderDiagResult();return;}
  const suites=state.diagSuites.length?state.diagSuites:[{id:"mate-in-one-v1",title:"Mate in one",objective:"Deliver immediate checkmate.",description:"Four motifs, both colors.",positions:8}];
  const chosen=suites.find(x=>x.id===state.diagSuiteId)||suites[0];
  const valid=state.engines.some(e=>e.available&&e.id===state.form.engineA)&&state.engines.some(e=>e.available&&e.id===state.form.engineB);
  app.innerHTML=nav()+`<main class="research-shell">
   <div class="catalog-heading"><div><div class="eyebrow">RESEARCH / POSITION SUITES</div><h1>Position diagnostics</h1><p>Compare tactical accuracy on the same positions. Inspect every result on the board.</p></div><button class="ghost" onclick="goDiagnostics()">Refresh runs</button></div>
   <section class="benchmark-config">
    <div class="diag-suite"><div><span class="eyebrow">EXACT TACTICS / VERSIONED SUITES</span><h2>${escapeHTML(chosen.title)}</h2><p>${escapeHTML(chosen.objective)} ${escapeHTML(chosen.description)}</p></div><span class="chip">${chosen.positions} positions</span></div>
    <div class="diag-suite-picker" aria-label="Choose diagnostic objective">${suites.map(s=>`<button type="button" class="ghost ${s.id===chosen.id?"selected":""}" aria-pressed="${s.id===chosen.id}" onclick="chooseDiagSuite('${escapeHTML(s.id)}')"><strong>${escapeHTML(s.title)}</strong><small>${s.positions} positions · ${escapeHTML(s.id)}</small></button>`).join("")}</div>
    <div class="comparison-grid">${benchmarkCompetitor("A")}${benchmarkCompetitor("B")}</div>
    <p class="benchmark-method">This is a narrow tactical check, not a general-strength or Elo estimate. Errors and illegal moves are reported separately from legal moves that fail the objective. Each model uses its own selected preset.</p>
    <p class="err" role="status">${escapeHTML(state.diagError)}</p>
    <button class="primary" onclick="startDiagnostic()" ${!valid||state.diagStarting||state.diagActive||(!state.health?.publicDemo&&state.health?.liveGames>0)?"disabled":""}>${state.diagStarting?"Starting…":"Run position suite"}</button>
    <span class="quiet">${state.health?.publicDemo?"Public CPU demo: quick presets and a 70-second time budget.":"Runs locally with the chosen engine settings."}</span>
   </section>
   <section class="benchmark-list"><h2>Saved diagnostics</h2>${state.diagRuns.map(r=>`<button class="benchmark-row" data-diag-id="${escapeHTML(r.id)}"><span><strong>${escapeHTML(competitorName(r.engine_a))} vs ${escapeHTML(competitorName(r.engine_b))}</strong><small>${escapeHTML(diagnosticSuiteName(r.suite))} · ${r.requested_positions} positions</small></span><span class="chip">${escapeHTML(r.status)}</span><span>→</span></button>`).join("")||'<p class="quiet">No diagnostic runs yet.</p>'}</section>
  </main>`;
  for(const side of ["A","B"]){
    const f=state.form;
    document.getElementById("benchEng"+side).onchange=e=>{f["engine"+side]=e.target.value;f["model"+side]="";renderDiagnostics();};
    const model=document.getElementById("benchModel"+side);if(model)model.onchange=e=>{f["model"+side]=e.target.value;const file=document.getElementById("benchModel"+side+"-file");if(file)file.textContent="Saved file: "+e.target.value;};
    document.getElementById("benchLevel"+side).onchange=e=>f["level"+side]=Number(e.target.value);
  }
  app.querySelectorAll("[data-diag-id]").forEach(btn=>btn.onclick=()=>openDiagnostic(btn.dataset.diagId));
}
window.chooseDiagSuite=id=>{if(state.diagSuites.some(s=>s.id===id)){state.diagSuiteId=id;renderDiagnostics();}};
function diagStatus(x){return {solved:"Solved",missed:state.diagRun?.suite==="defend-mate-v1"?"Missed defense":"Missed mate",illegal:"Illegal move",error:"Engine error"}[x]||"Not tested";}
function diagChosen(position){
  const mode=state.diagBoardMode;
  const root=position.expected[state.diagProofRoot]||position.expected[0];
  const branch=root?.proof?.[state.diagProofReply];
  const chosen=mode==="before"?null:mode==="expected"?root:mode==="proof_reply"?branch:mode==="proof_mate"?branch?.mate:mode==="a_counter"?position.a.counterexample:mode==="b_counter"?position.b.counterexample:position[mode];
  return chosen;
}
function diagBoard(position){
  const chosen=diagChosen(position);
  const map=fenMap(chosen?.fen||position.fen);const move=chosen?.uci||"";

  const flip=position.side==="black";let html="";
  for(let i=0;i<64;i++){
    const rank=flip?Math.floor(i/8):7-Math.floor(i/8),file=flip?7-i%8:i%8,key=rank*8+file,name=sqName(key),piece=map[key];
    html+=`<div class="diag-square ${(rank+file)%2===0?"diag-dark":"diag-light"} ${[move.slice(0,2),move.slice(2,4)].includes(name)?"diag-highlight":""}" title="${name}" aria-label="${name} ${piece||"empty"}">${piece?`<img src="${PIECES[piece]}" alt="${escapeHTML(piece)} ${name}">`:""}${i%8===0?`<span class="board-coord rank">${rank+1}</span>`:""}${i>=56?`<span class="board-coord file">${name[0]}</span>`:""}</div>`;
  }
  return html;
}
window.diagSelect=(i)=>{state.diagPosition=i;state.diagBoardMode="before";state.diagProofRoot=0;state.diagProofReply=0;renderDiagResult();};
window.diagMode=m=>{state.diagBoardMode=m;renderDiagResult();if(m.endsWith("_counter"))document.querySelector(".diag-board")?.scrollIntoView({block:"center"});};
window.diagProofRoot=i=>{state.diagProofRoot=i;state.diagProofReply=0;state.diagBoardMode="expected";renderDiagResult();};
window.diagProofReply=i=>{state.diagProofReply=i;state.diagBoardMode="proof_reply";renderDiagResult();};
function diagProofHTML(p){
  const root=p.expected[state.diagProofRoot]||p.expected[0],branches=root?.proof;
  if(!branches?.length)return "";
  const chosen=branches[state.diagProofReply]||branches[0];
  return `<div class="diag-proof"><div class="eyebrow">EXACT FORCED-MATE PROOF</div><p>${branches.length} legal replies after ${escapeHTML(root.san)}. Each has a verified mating continuation.</p><label for="diag-proof-root">Accepted first move</label><select id="diag-proof-root" onchange="diagProofRoot(Number(this.value))">${p.expected.map((m,i)=>`<option value="${i}" ${i===state.diagProofRoot?"selected":""}>${escapeHTML(m.san)}</option>`).join("")}</select><label for="diag-proof-reply">Defending reply and verified mate</label><select id="diag-proof-reply" onchange="diagProofReply(Number(this.value))">${branches.map((b,i)=>`<option value="${i}" ${i===state.diagProofReply?"selected":""}>${escapeHTML(b.san)} then ${escapeHTML(b.mate.san)}</option>`).join("")}</select><div class="diag-proof-line"><button class="${state.diagBoardMode==="expected"?"primary":"ghost"}" onclick="diagMode('expected')">${escapeHTML(root.san)}</button><span>→</span><button class="${state.diagBoardMode==="proof_reply"?"primary":"ghost"}" onclick="diagMode('proof_reply')">${escapeHTML(chosen.san)}</button><span>→</span><button class="${state.diagBoardMode==="proof_mate"?"primary":"ghost"}" onclick="diagMode('proof_mate')">${escapeHTML(chosen.mate.san)}</button></div></div>`;
}
function renderDiagResult(){
  const r=state.diagRun,s=r.summary,p=r.positions[state.diagPosition],running=["queued","running"].includes(r.status);
  const motifs=Array.from(new Set(r.positions.map(x=>x.motif)));
  const label=m=>r.positions.find(x=>x.motif===m)?.title||m;
  const evidence=p?`<div class="diag-evidence"><div><h3>${escapeHTML(p.title)} · ${escapeHTML(p.side)} to move</h3><div class="diag-board" role="group" aria-label="Position replay">${diagBoard(p)}</div><p class="diag-view-caption" aria-live="polite">${diagChosen(p)?escapeHTML(diagChosen(p).san||"Selected move"):"Initial position"}</p><div class="diag-controls">${[["before","Original"],["a","Model A"],["b","Model B"],["expected",r.suite==="mate-in-one-v1"?"Verified mate":"Accepted move"]].map(([m,t])=>`<button class="${state.diagBoardMode===m?"primary":"ghost"}" onclick="diagMode('${m}')" ${m==="a"||m==="b"?(!p[m].fen?"disabled":""):""}>${t}</button>`).join("")}</div>${diagProofHTML(p)}</div><div class="diag-detail"><span class="eyebrow">REPLAYABLE EVIDENCE</span><h2>${escapeHTML(p.id)}</h2><p>${escapeHTML(p.objective||"Deliver immediate checkmate.")}</p><p>Accepted moves: <strong>${p.expected.map(x=>escapeHTML(x.san)).join(", ")}</strong></p>
    ${["a","b"].map(k=>`<article class="diag-outcome"><strong>${k.toUpperCase()} · ${escapeHTML(diagStatus(p[k].status))}</strong><p>${escapeHTML(p[k].san||p[k].uci||p[k].error||"No move")}</p><small>${p[k].elapsed_ms==null?"—":Math.round(p[k].elapsed_ms)+" ms"}</small>${p[k].explanation?`<p class="quiet">${escapeHTML(p[k].explanation)}</p>`:""}${p[k].counterexample?`<button class="ghost" onclick="diagMode('${k}_counter')">Inspect reply: ${escapeHTML(p[k].counterexample.san)}</button>`:""}</article>`).join("")}
    <p class="quiet">FEN</p><code>${escapeHTML(p.fen)}</code>
    ${[p.a,p.b].some(x=>x.status==="missed")?'<p class="benchmark-method">A legal move failed the exact objective. Re-run this motif with more search; inspect policy or search behavior before attributing the miss to model weights.</p>':""}
    ${[p.a,p.b].some(x=>["illegal","error"].includes(x.status))?'<p class="benchmark-method">Investigate move encoding, legal masking or engine configuration before drawing a strength conclusion.</p>':""}
   </div></div>`:"";
  app.innerHTML=nav()+`<main class="research-shell">
   <div class="catalog-heading"><div><div class="eyebrow">DIAGNOSTIC RUN</div><h1>Tactical evidence</h1><p>${escapeHTML(competitorName(r.engine_a))} vs ${escapeHTML(competitorName(r.engine_b))} · ${escapeHTML(diagnosticSuiteName(r.suite))}</p></div><span class="chip">${escapeHTML(r.status)}</span></div>
   <section class="benchmark-result"><div class="diag-progress"><strong>${r.positions.length} / ${r.requested_positions} positions</strong><progress value="${r.positions.length}" max="${r.requested_positions}"></progress></div><div class="benchmark-metrics diag-metrics">${["a","b"].map(k=>`<article><span>Model ${k.toUpperCase()} · solved</span><strong>${s[k].solved}/${s[k].tested}</strong><small>${s[k].missed} missed · ${s[k].illegal} illegal · ${s[k].error} errors</small></article>`).join("")}</div>
   <div class="diag-motif"><h3>By tactical motif</h3>${motifs.map(m=>`<div class="diag-motif-row"><strong>${escapeHTML(label(m))}</strong>${["a","b"].map(k=>{const x=s[k].by_motif[m];const total=Object.values(x).reduce((a,b)=>a+b,0);return `<span>${k.toUpperCase()} ${x.solved}/${total}</span>`;}).join("")}</div>`).join("")||'<p class="quiet">Waiting for results.</p>'}</div>
   <p class="quiet">Observed results for this exact suite and presets only; not an Elo measurement.</p>
   <div class="hero-actions"><button class="ghost" onclick="newDiagnostic()">Back to runs</button>${running?`<button class="ghost" onclick="cancelDiagnostic()" ${r.cancel_requested?"disabled":""}>Cancel run</button>`:""}<a class="ghost benchmark-link" href="/api/diagnostics/${encodeURIComponent(r.id)}" download="chesslab-diagnostic-${escapeHTML(r.id)}.json">Download evidence JSON</a></div><p class="err" role="status">${escapeHTML(state.diagError||r.error||"")}</p></section>
   ${p?`<section class="benchmark-result"><h2>Inspect positions</h2><div class="diag-position-list">${r.positions.map((x,i)=>`<button class="ghost ${i===state.diagPosition?"selected":""}" onclick="diagSelect(${i})">${escapeHTML(x.title)} · ${escapeHTML(x.side)} <small>A: ${escapeHTML(diagStatus(x.a.status))} · B: ${escapeHTML(diagStatus(x.b.status))}</small></button>`).join("")}</div>${evidence}</section>`:""}
  </main>`;
}
function benchmarkRunList() {
  return `<div class="benchmark-list"><h2>Saved runs</h2>
    ${state.benchmarkRuns.map(run=>`<button class="benchmark-row" data-run-id="${escapeHTML(run.id)}"><span><strong>${escapeHTML(competitorName(run.engine_a))} vs ${escapeHTML(competitorName(run.engine_b))}</strong><small>${escapeHTML(run.created_at.slice(0,16).replace("T"," "))} · ${run.requested_games} games · ${escapeHTML(openingSuiteName(run.opening_suite||"initial-v1"))}${run.source_run_id?` · from ${escapeHTML(run.source_run_id.slice(0,8))}`:""}</small></span><span class="chip">${escapeHTML(run.status)}</span><span>↗</span></button>`).join("")||'<p class="quiet">No runs yet. Start a paired comparison to see its results here.</p>'}</div>`;
}
const reuseLabels={"games":"Games","max_plies":"Engine ply cap","opening_suite":"Opening suite","a.id":"A engine","a.model_file":"A checkpoint","a.level":"A strength preset","b.id":"B engine","b.model_file":"B checkpoint","b.level":"B strength preset"};
function benchmarkConfiguration(run){
  return {games:run.requested_games,max_plies:run.max_plies,opening_suite:run.opening_suite||"initial-v1",
          "a.id":run.engine_a.id,"a.model_file":run.engine_a.model_file||null,"a.level":run.engine_a.level,
          "b.id":run.engine_b.id,"b.model_file":run.engine_b.model_file||null,"b.level":run.engine_b.level};
}
function currentBenchmarkConfiguration(){
  const f=state.form;
  return {games:state.benchmarkGames,max_plies:state.benchmarkPlies,opening_suite:state.benchmarkOpeningId,
          "a.id":f.engineA,"a.model_file":f.modelA||null,"a.level":f.levelA,
          "b.id":f.engineB,"b.model_file":f.modelB||null,"b.level":f.levelB};
}
function reuseChangesHTML(changes,oldPresets={},newPresets={}){
  const display=(c,after)=>{
    const value=after?c.after:c.before;
    if(c.field.endsWith(".level")){
      const preset=(after?newPresets:oldPresets)[c.field[0]];
      if(preset?.label)return preset.label+" ("+value+")";
    }
    return value??"None";
  };
  return changes.length?`<div class="reuse-delta">${changes.map(c=>`<div><strong>${escapeHTML(reuseLabels[c.field]||c.field)}</strong><span>${escapeHTML(display(c,false))}</span><span aria-hidden="true">→</span><b>${escapeHTML(display(c,true))}</b></div>`).join("")}</div>`:'<p class="quiet">No configuration changes.</p>';
}
function reuseSetupChanges(changes,source){
  const f=state.form;
  return reuseChangesHTML(changes,{a:source.engine_a.preset,b:source.engine_b.preset},
      {a:levelsFor(f.engineA).find(l=>l.index===f.levelA),b:levelsFor(f.engineB).find(l=>l.index===f.levelB)});
}
function benchmarkReuseHTML(){
  const source=state.benchmarkSource;if(!source)return "";
  const old=benchmarkConfiguration(source),current=currentBenchmarkConfiguration();
  const changes=Object.keys(old).filter(k=>old[k]!==current[k]).map(k=>({field:k,before:old[k],after:current[k]}));
  return `<section class="reuse-panel"><div class="section-heading"><div><div class="eyebrow">FOLLOW-UP EXPERIMENT</div><h3>Reusing a recorded configuration</h3><p class="quiet">${escapeHTML(competitorName(source.engine_a))} vs ${escapeHTML(competitorName(source.engine_b))} · source ${escapeHTML(source.id.slice(0,8))}</p></div><button class="ghost" onclick="clearBenchmarkSource()">Remove link</button></div><div id="benchmark-reuse-changes">${reuseSetupChanges(changes,source)}</div><p class="quiet">Nothing runs automatically. Edit any settings, then Start benchmark. The next run fingerprints the actual artifacts again; same settings do not guarantee identical results.</p></section>`;
}
function refreshBenchmarkReuse(){
  const el=document.getElementById("benchmark-reuse-changes"),source=state.benchmarkSource;if(!el||!source)return;
  const old=benchmarkConfiguration(source),current=currentBenchmarkConfiguration();
  el.innerHTML=reuseSetupChanges(Object.keys(old).filter(k=>old[k]!==current[k]).map(k=>({field:k,before:old[k],after:current[k]})),source);
}
window.clearBenchmarkSource=()=>{state.benchmarkSource=null;renderBenchmarks();};
window.reuseBenchmark=async()=>{
  const source=state.benchmarkRun;
  if(!source||benchmarkInProgress(source)||state.benchmarkReuseBusy)return;
  state.benchmarkReuseBusy=true;state.benchmarkError="";
  try{
    await loadMeta();
    if(state.view!=="benchmarks"||state.benchmarkRun?.id!==source.id)return;
    for(const side of ["a","b"]){
      const saved=source["engine_"+side],current=state.engines.find(e=>e.id===saved.id&&e.available);
      if(!current||!current.levels?.some(l=>l.index===saved.level)||(saved.model_file&&!current.models?.includes(saved.model_file))){
        throw new Error("Cannot reuse competitor "+side.toUpperCase()+": the recorded engine, checkpoint or preset is unavailable. Choose a new configuration manually.");
      }
    }
    const f=state.form;
    for(const side of ["a","b"]){const s=source["engine_"+side],k=side.toUpperCase();f["engine"+k]=s.id;f["model"+k]=s.model_file||"";f["level"+k]=s.level;}
    state.benchmarkGames=source.requested_games;state.benchmarkPlies=source.max_plies;state.benchmarkOpeningId=source.opening_suite||"initial-v1";
    stopBenchmarkPolling();state.benchmarkRun=null;state.benchmarkReplay=null;state.benchmarkReplayRequest++;state.benchmarkSource=source;
    await goBenchmarks();
  }catch(e){state.benchmarkError=e.message;if(state.view==="benchmarks")renderBenchmarks();}
  finally{state.benchmarkReuseBusy=false;}
};
function lineageHTML(r){
  const l=r.lineage;if(!l)return "";
  const labels={pending:"Fingerprint pending",changed:"Artifact hash changed",unchanged:"Identical primary SHA-256",not_recorded:"Source hash unavailable",different_selection:"Different engine/checkpoint"};
  return `<section class="benchmark-result reuse-panel"><div class="section-heading"><div><div class="eyebrow">EXPERIMENT LINEAGE</div><h2>Compared with source run</h2><p class="quiet">Source ${escapeHTML(l.source_id.slice(0,8))} · ${escapeHTML(l.source_created_at.slice(0,16).replace("T"," "))}</p></div><button class="ghost" onclick="openBenchmark('${escapeHTML(l.source_id)}')">Open source run</button></div>${reuseChangesHTML(l.changes,l.source_presets,{a:r.engine_a.preset,b:r.engine_b.preset})}<div class="pair-grid">${["a","b"].map(s=>`<article><span>Competitor ${s.toUpperCase()}</span><strong>${escapeHTML(labels[l.artifact_comparison[s]]||"Unknown")}</strong><small>Primary artifact comparison</small></article>`).join("")}</div><p class="quiet">Identical hashes cover only the primary recorded binary or checkpoint, not all resources or stochastic behavior. Differences are descriptive evidence, not guaranteed causation.</p></section>`;
}
function openingPlanHTML(){
  const suite=state.benchmarkOpeningSuites.find(s=>s.id===state.benchmarkOpeningId);
  if(!suite)return "";
  const pairs=Array.from({length:state.benchmarkGames/2},(_,i)=>suite.openings[i%suite.openings.length]);
  return `<section class="opening-plan"><div class="section-heading"><div><span class="eyebrow">MATCH DESIGN</span><h3>Identical opening, reversed colors</h3><p class="quiet">${escapeHTML(suite.description)} Each pair is played once with A as White and once as Black.${suite.openings.length>1?` ${Math.min(pairs.length,suite.openings.length)} of ${suite.openings.length} distinct openings; ${suite.openings.length*2} games covers every opening once.`:""}</p></div><span class="chip">${pairs.length} pair${pairs.length===1?"":"s"}</span></div><div class="opening-plan-grid">${pairs.map((o,i)=>`<article><small>PAIR ${i+1} · GAMES ${i*2+1} & ${i*2+2}</small><strong>${escapeHTML(o.title)}</strong><code>${escapeHTML(o.san.join(" ")||"Standard start")}</code></article>`).join("")}</div></section>`;
}
function recordedOpeningPlan(r){
  if(!r.opening_plan)return "";
  return `<section class="benchmark-result"><div class="eyebrow">REPRODUCIBLE MATCH DESIGN</div><h2>Opening pair coverage</h2><p class="quiet">${escapeHTML(openingSuiteName(r.opening_suite))} · ${r.max_plies} engine half-moves maximum. Prescribed moves are not counted as engine decisions.</p><div class="opening-plan-grid">${r.opening_plan.map(o=>{const pair=r.games.filter(g=>o.games.includes(g.game)),scored=pair.filter(g=>["a_win","b_win","draw"].includes(g.outcome));return `<article><small>PAIR ${o.pair} · ${pair.length}/2 RECORDED</small><strong>${escapeHTML(o.title)}</strong><code>${escapeHTML(o.san.join(" ")||"Standard start")}</code><span>${scored.length}/2 scored · ${pair.length-scored.length} excluded</span></article>`;}).join("")}</div></section>`;
}
function renderBenchmarks() {
  if(state.benchmarkRun){renderBenchmarkResult();return;}
  const publicDemo=!!state.health?.publicDemo;
  if(publicDemo){state.benchmarkGames=2;if(state.benchmarkPlies>40)state.benchmarkPlies=40;}
  const paused=state.benchmarkActive||(!publicDemo&&state.health?.liveGames>0);
  const valid=state.engines.some(e=>e.available&&e.id===state.form.engineA)&&state.engines.some(e=>e.available&&e.id===state.form.engineB);
  app.innerHTML=nav()+`<main class="research-shell benchmarks">
    <div class="catalog-heading"><div><div class="eyebrow">EXPERIMENTS / BENCHMARK LAB</div><h1>Benchmark lab</h1><p>Run a controlled series of games with alternating colors and compare actual outcomes.</p></div><button class="ghost" onclick="goBenchmarks()">Refresh runs</button></div>
    <div class="benchmark-config">
      ${benchmarkReuseHTML()}
      <div class="comparison-grid">${benchmarkCompetitor("A")}${benchmarkCompetitor("B")}</div>
      <div class="benchmark-settings"><div class="field"><label for="benchGames">Games (even for color balance)</label><select id="benchGames">${(publicDemo?[2]:[2,4,6,8,10,12,20]).map(n=>`<option value="${n}" ${n===state.benchmarkGames?"selected":""}>${n} games</option>`).join("")}</select></div>
      <div class="field"><label for="benchPlies">Maximum engine moves (half-moves)</label><select id="benchPlies">${(publicDemo?[20,40]:Array.from(new Set([40,80,120,160,200,300,state.benchmarkPlies])).sort((a,b)=>a-b)).map(n=>`<option value="${n}" ${n===state.benchmarkPlies?"selected":""}>${n} half-moves</option>`).join("")}</select></div></div>
      <div class="field"><label for="benchOpening">Opening suite</label><select id="benchOpening">${state.benchmarkOpeningSuites.map(s=>`<option value="${escapeHTML(s.id)}" ${s.id===state.benchmarkOpeningId?"selected":""}>${escapeHTML(s.title)}</option>`).join("")}</select></div>
      ${openingPlanHTML()}
      <p class="benchmark-method"><strong>Method:</strong> each pair starts with the same prescribed opening and swaps colors. Each uses its selected strength preset, not a calibrated equal-compute budget. Prescribed opening moves are excluded from engine latency and ply limit. Games reaching the limit, errors, and cancellations are excluded from scoring. This is not an Elo estimate.</p>
      ${paused?'<p class="comparison-hint">End active play sessions or wait for the current benchmark before starting another run.</p>':""}
      <p class="err" role="status">${escapeHTML(state.benchmarkError)}</p>
      <button class="primary" onclick="startBenchmark()" ${paused||!valid||state.benchmarkStarting?"disabled":""}>${state.benchmarkStarting?"Starting…":"Start benchmark"}</button>
      <span class="quiet">${publicDemo?"Public CPU demo: one paired experiment, up to 90 seconds. Larger experiments run locally.":"This will run the selected engines on your computer."}</span>
    </div>${benchmarkRunList()}</main>`;
  for(const side of ["A","B"]){
    const eng=document.getElementById("benchEng"+side),model=document.getElementById("benchModel"+side),level=document.getElementById("benchLevel"+side);
    if(eng)eng.onchange=()=>{state.form["engine"+side]=eng.value;state.form["model"+side]="";renderBenchmarks();};
    if(model)model.onchange=()=>{state.form["model"+side]=model.value;const file=document.getElementById("benchModel"+side+"-file");if(file)file.textContent="Saved file: "+model.value;refreshBenchmarkReuse();};
    if(level)level.onchange=()=>{state.form["level"+side]=Number(level.value);refreshBenchmarkReuse();};
  }
  document.getElementById("benchGames").onchange=e=>{state.benchmarkGames=Number(e.target.value);renderBenchmarks();};
  document.getElementById("benchPlies").onchange=e=>{state.benchmarkPlies=Number(e.target.value);refreshBenchmarkReuse();};
  document.getElementById("benchOpening").onchange=e=>{state.benchmarkOpeningId=e.target.value;renderBenchmarks();};
  app.querySelectorAll("[data-run-id]").forEach(btn=>btn.onclick=()=>openBenchmark(btn.dataset.runId));
  refreshBenchmarkReuse();
}
function spectatorHTML(r) {
  const p = r.spectator;
  if (!p) return '<section class="benchmark-result spectator-section"><div class="eyebrow">SPECTATOR</div><h2>Waiting for the first position</h2><p class="quiet">New runs show the actual board as the engines play. Older runs may not have position snapshots.</p></section>';
  const white = p.a_color === "white" ? r.engine_a : r.engine_b;
  const black = p.a_color === "white" ? r.engine_b : r.engine_a;
  const live = benchmarkInProgress(r);
  return `<section class="benchmark-result spectator-section"><div class="section-heading"><div><div class="eyebrow">SPECTATOR / GAME ${p.game} OF ${r.requested_games}</div><h2>${live?"Live board":"Last recorded position"}</h2></div><span class="chip ${live?"live-indicator":""}">${live?"LIVE":"FINISHED"}</span></div>
    <div class="spectator-grid"><div class="spectator-boardcol"><div class="spectator-player"><span class="color-token black-token"></span><strong>${escapeHTML(competitorName(black))}</strong><small>Black / ${p.a_color==="black"?"A":"B"}</small></div>
      ${renderBoard({fen:p.fen,lastMove:p.last_move,check:p.check,turn:p.turn,orientation:"white"},false)}
      <div class="spectator-player"><span class="color-token white-token"></span><strong>${escapeHTML(competitorName(white))}</strong><small>White / ${p.a_color==="white"?"A":"B"}</small></div></div>
    <div class="spectator-details"><div class="eyebrow">POSITION</div><strong class="spectator-ply">Ply ${p.ply}</strong><p>${live?escapeHTML(p.turn)+" to move":"Final snapshot"}</p>
      ${p.opening?`<p class="quiet">Opening: ${escapeHTML(p.opening)} · ${p.engine_ply} engine plies</p>`:""}<div class="last-move-label"><span>Last move</span><strong>${escapeHTML(p.last_san||"Starting position")}</strong><small>${p.last_move?escapeHTML(p.last_move.slice(0,2))+" to "+escapeHTML(p.last_move.slice(2,4)):""}</small></div>
      <div class="spectator-progress"><strong>${r.games.length} / ${r.requested_games} recorded</strong><progress max="${r.requested_games}" value="${r.games.length}"></progress>${live?`<button class="ghost" onclick="cancelBenchmark()" ${r.cancel_requested?"disabled":""}>${r.cancel_requested?"Cancellation requested":"Cancel after current search"}</button>`:""}</div><p class="quiet">Tracks the authoritative game position without affecting engine search. Fast games may advance several moves between updates.</p></div></div></section>`;
}
function pairedEvidenceHTML(r) {
  const e=r.paired_evidence;
  if(!e)return "";
  const pct=n=>n==null?"Not scored":(100*n).toFixed(1)+"%";
  return `<section class="benchmark-result pair-evidence"><div class="eyebrow">CONTROLLED COMPARISON</div><h2>Color balance and pair coverage</h2><div class="pair-grid">${["white","black"].map(c=>{const s=e.by_color[c];return `<article><span>A as ${c}</span><strong>${pct(s.score)}</strong><small>${s.scored} / ${s.recorded} scored</small></article>`;}).join("")}<article><span>Fully scored pairs</span><strong>${e.complete_pairs} / ${r.requested_games/2}</strong><small>${e.incomplete_pairs} attempted pairs incomplete or excluded</small></article><article><span>A score · complete pairs only</span><strong>${pct(e.pair_score_a)}</strong><small>Both colors must finish in each pair</small></article></div><p class="quiet">Descriptive evidence, not statistical significance or Elo. Incomplete pairs are excluded from the paired score but valid individual games still count in the overall score above.</p></section>`;
}
function benchmarkReplayHTML(r) {
  if(benchmarkInProgress(r)||!r.games.length) return "";
  const game=state.benchmarkReplay?.game;
  return `<section class="benchmark-result benchmark-replay"><div class="section-heading"><div><div class="eyebrow">RECORDED EVIDENCE</div><h2>Replay a benchmark game</h2><p class="quiet">Inspect every recorded move, including games excluded from scoring.</p></div></div>
    <div class="field"><label for="benchmarkReplayGame">Recorded game</label><select id="benchmarkReplayGame" onchange="loadBenchmarkReplay(Number(this.value))"><option value="0">Choose a game</option>${r.games.map(g=>`<option value="${g.game}" ${g.game===game?"selected":""}>Game ${g.game} · A as ${escapeHTML(g.a_color)} · ${escapeHTML(g.opening?.title||"Starting position")} · ${escapeHTML(g.reason)}</option>`).join("")}</select></div>
    <p id="benchmarkReplayStatus" class="quiet" role="status"></p><div id="benchmarkReplayContent"></div></section>`;
}
window.loadBenchmarkReplay = async (game) => {
  const r=state.benchmarkRun;
  if(!r||benchmarkInProgress(r))return;
  const epoch=++state.benchmarkReplayRequest;
  state.benchmarkReplay=null;
  const content=document.getElementById("benchmarkReplayContent"), status=document.getElementById("benchmarkReplayStatus");
  if(!content||!status)return;
  content.innerHTML="";
  if(!game){status.textContent="";return;}
  status.textContent="Loading recorded moves…";
  try {
    const result=await api("/api/benchmarks/"+encodeURIComponent(r.id)+"/games/"+game+"/replay");
    if(state.view!=="benchmarks"||state.benchmarkRun?.id!==r.id||epoch!==state.benchmarkReplayRequest)return;
    state.benchmarkReplay={...result,index:0,flip:false,runId:r.id};
    status.textContent="";
    paintBenchmarkReplay(true);
  } catch(e) {
    if(epoch===state.benchmarkReplayRequest&&state.view==="benchmarks")status.textContent=e.message;
  }
};
function paintBenchmarkReplay(build=false) {
  const replay=state.benchmarkReplay, r=state.benchmarkRun, container=document.getElementById("benchmarkReplayContent");
  if(!replay||!r||replay.runId!==r.id||!container)return;
  const frame=replay.frames[replay.index], last=replay.frames.length-1;
  if(build||!container.querySelector(".benchmark-replay-board")){
    container.innerHTML=`<div class="spectator-grid"><div class="spectator-boardcol"><div class="benchmark-replay-board"></div><div class="replay-nav"><button class="ghost" id="brFirst" onclick="seekBenchmarkReplay(0)" aria-label="First position">First</button><button class="ghost" id="brPrev" onclick="stepBenchmarkReplay(-1)" aria-label="Previous move">Prev</button><button class="ghost" id="brNext" onclick="stepBenchmarkReplay(1)" aria-label="Next move">Next</button><button class="ghost" id="brLast" onclick="seekBenchmarkReplay(${last})" aria-label="Last position">Last</button><button class="ghost" onclick="flipBenchmarkReplay()">Flip</button></div><label for="brSlider" class="quiet">Position in recorded game</label><input type="range" id="brSlider" min="0" max="${last}" value="0" oninput="seekBenchmarkReplay(Number(this.value))"></div>
      <div class="spectator-details"><div class="eyebrow">GAME ${replay.game} / A AS ${escapeHTML(replay.a_color.toUpperCase())}</div><strong id="brPosition" class="spectator-ply" aria-live="polite"></strong><p id="brMove"></p><p class="quiet">${escapeHTML(replay.reason)} · ${last} recorded plies</p>${replay.opening?`<p class="quiet">${escapeHTML(replay.opening.title)} · ${replay.opening.book_plies} prescribed plies, then engine moves.</p>`:""}<div class="benchmark-replay-moves" aria-label="Recorded moves">${replay.frames.map((f,i)=>`<button class="ghost" data-replay-ply="${i}" onclick="seekBenchmarkReplay(${i})">${i?i+". "+escapeHTML(f.last_san)+(i<=(replay.opening?.book_plies||0)?" · Book":""):"Start"}</button>`).join("")}</div></div></div>`;
  }
  const slot=container.querySelector(".benchmark-replay-board");
  const previous=replay.paint, current={id:r.id+":replay:"+replay.game,fen:frame.fen,ply:frame.ply,lastMove:frame.last_move,flip:replay.flip};
  slot.innerHTML=renderBoard({fen:frame.fen,lastMove:frame.last_move,check:frame.check,turn:frame.turn,orientation:replay.flip?"black":"white"},false);
  if(previous&&previous.flip===current.flip)animateMove(slot.querySelector(".board"),previous,current);
  replay.paint=current;
  container.querySelector("#brPosition").textContent="Ply "+replay.index+" / "+last;
  container.querySelector("#brMove").textContent=frame.last_san?frame.last_san+" · "+frame.turn+" to move":"Starting position";
  container.querySelector("#brSlider").value=replay.index;
  for(const id of ["brFirst","brPrev"])container.querySelector("#"+id).disabled=replay.index===0;
  for(const id of ["brLast","brNext"])container.querySelector("#"+id).disabled=replay.index===last;
  container.querySelectorAll("[data-replay-ply]").forEach(btn=>{const on=Number(btn.dataset.replayPly)===replay.index;btn.classList.toggle("selected",on);btn.setAttribute("aria-pressed",String(on));});
}
window.seekBenchmarkReplay = (i) => {const r=state.benchmarkReplay;if(!r)return;r.index=Math.max(0,Math.min(r.frames.length-1,i));paintBenchmarkReplay();};
window.stepBenchmarkReplay = delta => {if(state.benchmarkReplay)window.seekBenchmarkReplay(state.benchmarkReplay.index+delta);};
window.flipBenchmarkReplay = () => {if(state.benchmarkReplay){state.benchmarkReplay.flip=!state.benchmarkReplay.flip;paintBenchmarkReplay();}};
function renderBenchmarkResult(){
  const r=state.benchmarkRun,s=r.summary,active=benchmarkInProgress(r),attempts=r.games.length;
  const percent=n=>n==null?"—":(n*100).toFixed(1)+"%";
  const ms=n=>n==null?"—":Math.round(n)+" ms";
  const pct=r.requested_games?Math.round(attempts/r.requested_games*100):0;
  const labels={a_win:"A win",b_win:"B win",draw:"Draw",truncated:"Ply limit",error:"Error",cancelled:"Cancelled"};
  const excluded=s.truncated+s.errors+s.cancelled;
  const segments=[{k:"a",label:"A wins",n:s.a_wins},{k:"draw",label:"Draws",n:s.draws},{k:"b",label:"B wins",n:s.b_wins},{k:"excluded",label:"Excluded",n:excluded}];
  const latencyMax=Math.max(s.average_move_ms.a||0,s.average_move_ms.b||0,1);
  const fingerprint=(e)=>`<article class="manifest-competitor"><h3>${escapeHTML(e.name)}</h3><p>Preset: ${escapeHTML(e.preset.label)}</p><p>${escapeHTML(e.artifact.filename)} · ${(e.artifact.size_bytes/1024/1024).toFixed(1)} MiB</p><code>${escapeHTML(e.artifact.sha256||"Fingerprint pending")}</code></article>`;
  const renderKey = JSON.stringify([r,state.benchmarkError]);
  if (state.spectatorRenderKey===renderKey && app.querySelector(".spectator-section")) return;
  state.spectatorRenderKey=renderKey;
  const previous = state.spectatorPaint;
  const current = r.spectator ? {id:r.id+":"+r.spectator.game,fen:r.spectator.fen,ply:r.spectator.ply,lastMove:r.spectator.last_move,flip:false} : null;
  const oldBoard = app.querySelector(".spectator-section .board");
  const sameBoard = oldBoard && previous && current && previous.id===current.id && previous.fen===current.fen;
  const expanded = app.querySelector(".benchmark-result details")?.open;
  app.innerHTML=nav()+`<main class="research-shell benchmarks">
    <div class="catalog-heading"><div><div class="eyebrow">BENCHMARK RUN</div><h1>Comparison results</h1><p>${escapeHTML(competitorName(r.engine_a))} vs ${escapeHTML(competitorName(r.engine_b))}</p></div><button class="ghost" onclick="newBenchmark()">Back to runs</button></div>
    ${spectatorHTML(r)}
    <section class="benchmark-result"><div class="section-heading"><div><div class="eyebrow">PROGRESS</div><h2>${attempts} / ${r.requested_games} games recorded</h2></div><span class="chip">${escapeHTML(r.status)}</span></div>
      <progress max="100" value="${pct}">${pct}%</progress>
      ${active?`<p class="quiet">Current game ${r.current_game||"—"} · ply ${r.current_ply} · refreshes automatically</p><button class="ghost" onclick="cancelBenchmark()" ${r.cancel_requested?"disabled":""}>${r.cancel_requested?"Cancellation requested":"Cancel after current search"}</button>`:""}
      ${r.error?`<p class="err">${escapeHTML(r.error)}</p>`:""}
      <div class="benchmark-metrics"><article><span>A wins</span><strong>${s.a_wins}</strong><small>${percent(s.a_score)} score</small></article><article><span>Draws</span><strong>${s.draws}</strong><small>${s.completed} scored games</small></article><article><span>B wins</span><strong>${s.b_wins}</strong><small>${percent(s.b_score)} score</small></article><article><span>Excluded games</span><strong>${s.truncated+s.errors+s.cancelled}</strong><small>${s.truncated} limits · ${s.errors} errors · ${s.cancelled} cancelled</small></article></div>
      ${!s.completed && !active ? `<p class="comparison-hint">No games produced a scored outcome. Review the excluded-game reasons; a higher ply limit may allow more games to finish naturally.</p>` : ""}
      <div class="benchmark-charts">
        <article><h3>Recorded outcome distribution</h3>
          ${attempts?`<div class="outcome-bar" role="img" aria-label="${segments.map(x=>x.label+' '+x.n).join(', ')}">${segments.filter(x=>x.n).map(x=>`<span class="outcome-${x.k}" style="flex:${x.n}"></span>`).join("")}</div>`:'<div class="outcome-bar empty"></div>'}
          <div class="chart-legend">${segments.map(x=>`<span><i class="outcome-${x.k}"></i>${x.label}: ${x.n}</span>`).join("")}</div>
        </article>
        <article><h3>Observed move latency</h3>
          ${["a","b"].map(k=>`<div class="latency-row"><span>${k.toUpperCase()}</span><div class="latency-track"><span class="outcome-${k}" style="width:${(s.average_move_ms[k]||0)/latencyMax*100}%"></span></div><strong>${ms(s.average_move_ms[k])}</strong></div>`).join("")}
          <p class="quiet">Lower is faster; local times are not hardware-normalized.</p>
        </article>
      </div>
      <p class="quiet">${escapeHTML(r.protocol)}</p>
      <div class="hero-actions">${!active?`<button class="primary" onclick="reuseBenchmark()">Reuse settings</button>`:""}<a class="ghost benchmark-link" href="/api/benchmarks/${encodeURIComponent(r.id)}/pgn" download>Download PGN</a><a class="ghost benchmark-link" href="/api/benchmarks/${encodeURIComponent(r.id)}" download="chesslab-run-${escapeHTML(r.id)}.json">Download run manifest (JSON)</a></div>
    </section>
    ${lineageHTML(r)}
    ${pairedEvidenceHTML(r)}
    ${recordedOpeningPlan(r)}
    ${benchmarkReplayHTML(r)}
    <section class="benchmark-result"><details><summary>Run configuration and artifact fingerprints</summary><div class="comparison-grid manifest-grid">${fingerprint(r.engine_a)}${fingerprint(r.engine_b)}</div><p class="quiet">SHA-256 identifies the selected checkpoint or primary engine binary at run start. Additional UCI resources, random seeds, and hardware metadata will be added in a later reproducibility release.</p></details></section>
    <section class="benchmark-result"><h2>Game results</h2><div class="table-scroll"><table class="benchmark-table"><thead><tr><th>Game</th><th>A color</th><th>Opening</th><th>Outcome</th><th>Engine plies</th><th>Reason</th></tr></thead><tbody>${r.games.map(g=>`<tr><td>${g.game}</td><td>${escapeHTML(g.a_color)}</td><td>${escapeHTML(g.opening?.title||"Starting position")}</td><td>${escapeHTML(labels[g.outcome]||g.outcome)}</td><td>${g.engine_plies??g.plies}</td><td>${escapeHTML(g.reason)}</td></tr>`).join("")||'<tr><td colspan="6">Waiting for the first game</td></tr>'}</tbody></table></div></section>
    <p class="err" role="status">${escapeHTML(state.benchmarkError)}</p></main>`;
  const board = app.querySelector(".spectator-section .board");
  if (sameBoard && board) board.replaceWith(oldBoard);
  else if (board) animateMove(board,previous,current);
  state.spectatorPaint = current;
  if(state.benchmarkReplay?.runId===r.id)paintBenchmarkReplay(true);
  if (expanded) app.querySelector(".benchmark-result details").open = true;
}

window.openSetup = (mode) => {
  if (state.ws) { alert("Leave the current game before starting another one."); return; }
  stopBenchmarkPolling();
  state.setupMode = mode;
  state.view = "setup";
  render();
};
window.goHome = goHome;
window.goHistory = goHistory;

function engineSelect(id, selected) {
  const opts = state.engines.map((e) => {
    const mark = e.available ? "" : " (unavailable)";
    return `<option value="${escapeHTML(e.id)}" ${e.id === selected ? "selected" : ""} ${e.available ? "" : "disabled"}>${escapeHTML(e.protocol==="alphazero"?"SONOX · neural model":engineName(e))}${mark}</option>`;
  }).join("");
  return `<select id="${id}">${opts}</select>`;
}

function levelsFor(engineId) {
  return (state.engines.find((e) => e.id === engineId) || {}).levels || [];
}

function escapeHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
}
function checkpointSelect(engineId, key, id, label) {
  const eng = state.engines.find(e => e.id === engineId);
  if (eng?.protocol !== "alphazero" || !eng.models?.length) {
    state.form[key] = "";
    return "";
  }
  if (!eng.models.includes(state.form[key])) state.form[key] = eng.models[0];
  return `<div class="field"><label for="${id}">${label}</label><select id="${id}">${eng.models.map(m => `<option value="${escapeHTML(m)}" title="${escapeHTML(m)}" ${m===state.form[key]?"selected":""}>${escapeHTML(checkpointInfo(m).label)}</option>`).join("")}</select><small id="${id}-file" class="checkpoint-file">Saved file: ${escapeHTML(state.form[key])}</small></div>`;
}

function renderSetup() {
  const f = state.form;
  const titles = {
    vs_engine: ["Play vs computer", "Pick an engine, a strength, and a colour."],
    arena: ["Compare models", "Configure two independent competitors, then watch them play under the same time control."],
    pass_and_play: ["Pass and play", "Optional nicknames, or Player 1 / Player 2."],
  };
  const [title, sub] = titles[state.setupMode];
  for (const [engineKey, levelKey] of [["engineId","level"],["engineA","levelA"],["engineB","levelB"]]) {
    const choices = levelsFor(f[engineKey]);
    if (choices.length && !choices.some(l => l.index === f[levelKey])) f[levelKey] = choices.find(l => l.index===2)?.index ?? choices[0].index;
  }
  let body = "";
  const tc = `<div class="field"><label>Time control</label><div class="seg">
    ${(state.timeControls.length ? state.timeControls : [{label:"3 min",seconds:180}]).map((t) =>
      `<button class="${f.time===t.seconds?"on":""}" onclick="setForm('time',${t.seconds})">${t.label}</button>`
    ).join("")}</div></div>`;

  if (state.setupMode === "vs_engine") {
    const eng = state.engines.find((e) => e.id === f.engineId);
    const levels = levelsFor(f.engineId);
    body += `<div class="field"><label>Engine</label>${engineSelect("eng", f.engineId)}</div>`;
    body += checkpointSelect(f.engineId, "modelFile", "model", "Checkpoint");
    body += `<div class="field"><label>Strength</label><div class="seg">${levels.map((lv)=>
      `<button class="${f.level===lv.index?"on":""}" onclick="setForm('level',${lv.index})">${lv.label}</button>`
    ).join("")}</div>
    <div class="note">${(levels[f.level]||levels[0]||{}).blurb||""}</div></div>`;
    body += `<div class="field"><label>Play as</label><div class="seg">
      ${["white","black","random"].map((s)=>`<button class="${f.side===s?"on":""}" onclick="setForm('side','${s}')">${s}</button>`).join("")}
    </div></div>`;
    if (eng && !eng.available) body += `<p class="err">${escapeHTML(eng.reason)}</p>`;
  } else if (state.setupMode === "arena") {
    body += '<div class="comparison-grid"><section class="competitor-card"><div class="competitor-heading"><span class="competitor-badge">A</span><div><h2>Competitor A</h2><p>First model</p></div></div>';
    body += `<div class="field"><label for="engA">Engine A</label>${engineSelect("engA", f.engineA)}</div>`;
    body += checkpointSelect(f.engineA, "modelA", "modelA", "A checkpoint");
    body += `<div class="field"><label>A strength</label><div class="seg">${levelsFor(f.engineA).map((lv)=>
      `<button class="${f.levelA===lv.index?"on":""}" onclick="setForm('levelA',${lv.index})">${lv.label}</button>`).join("")}</div></div>`;
    body += '</section><section class="competitor-card"><div class="competitor-heading"><span class="competitor-badge competitor-b">B</span><div><h2>Competitor B</h2><p>Second model</p></div></div>';
    body += `<div class="field"><label for="engB">Engine B</label>${engineSelect("engB", f.engineB)}</div>`;
    body += checkpointSelect(f.engineB, "modelB", "modelB", "B checkpoint");
    body += `<div class="field"><label>B strength</label><div class="seg">${levelsFor(f.engineB).map((lv)=>
      `<button class="${f.levelB===lv.index?"on":""}" onclick="setForm('levelB',${lv.index})">${lv.label}</button>`).join("")}</div></div>`;
    body += '</section></div>';
    if (f.engineA === f.engineB && f.modelA === f.modelB && f.levelA === f.levelB) {
      body += '<p class="comparison-hint">Both competitors use the same model and strength. Change one configuration for a meaningful comparison.</p>';
    }
    body += `<div class="field"><label>Colours</label><div class="seg">
      <button class="${f.colors==="a_white"?"on":""}" onclick="setForm('colors','a_white')">A white</button>
      <button class="${f.colors==="a_black"?"on":""}" onclick="setForm('colors','a_black')">A black</button>
      <button class="${f.colors==="random"?"on":""}" onclick="setForm('colors','random')">Random</button>
    </div></div>`;
  } else {
    body += `<div class="field"><label>White nickname</label><input id="nw" type="text" placeholder="Player 1" maxlength="40" value="${escapeHTML(f.names.white)}"></div>`;
    body += `<div class="field"><label>Black nickname</label><input id="nb" type="text" placeholder="Player 2" maxlength="40" value="${escapeHTML(f.names.black)}"></div>`;
    body += `<div class="field"><label>Board</label><div class="seg">
      <button class="${f.autoRotate?"on":""}" onclick="setForm('autoRotate',true)">Auto-rotate</button>
      <button class="${!f.autoRotate?"on":""}" onclick="setForm('autoRotate',false)">Fixed</button>
    </div></div>`;
  }
  body += tc;
  body += `<div class="field"><label>Position evaluation (Stockfish analysis)</label><div class="seg">
    <button class="${f.eval?"on":""}" onclick="setForm('eval',true)">On</button>
    <button class="${!f.eval?"on":""}" onclick="setForm('eval',false)">Off</button>
  </div></div>`;

  app.innerHTML = nav() + `<div class="setup ${state.setupMode === "arena" ? "comparison-setup" : ""}">
    ${state.setupMode === "arena" ? '<div class="eyebrow">NEW COMPARISON</div>' : ''}
    <h1>${title}</h1><p class="sub">${sub}</p>
    ${body}
    <div class="row-btns">
      <button class="ghost" onclick="goHome()">Back</button>
      <button class="primary" onclick="startGame()">${state.setupMode==="arena"?"Start comparison":"Start game"}</button>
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
  bind("modelA", "modelA");
  bind("modelB", "modelB");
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
    body.engine_a = { id: f.engineA, level: f.levelA, model_file: f.modelA || undefined };
    body.engine_b = { id: f.engineB, level: f.levelB, model_file: f.modelB || undefined };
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
  state.gamePaint = null; state.gamePending = null; state.gameFlip = null; state.promo = null;
  state.sel = null;
  state.view = "game";
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/games/${id}`);
  state.ws = ws;
  ws.onopen = () => { if (state.ws === ws) { state.gamePaint=null; renderGame(); } };
  ws.onmessage = (ev) => {
    if (state.ws !== ws || state.view !== "game") return;
    const msg = JSON.parse(ev.data);
    if (msg.type !== "state" && msg.type !== "error") return;
    const oldPly = state.game.livePly, oldView = state.game.viewPly;
    if (msg.type === "error") {
      state.gamePending = null;
      state.game = { ...state.game, ...msg, error: msg.message || msg.error };
    } else {
      state.game = msg;
      if (msg.livePly !== oldPly || msg.viewPly !== oldView) { clearBoardDrag(); state.gamePending = null; state.sel = null; state.promo = null; }
    }
    renderGame();
  };
  ws.onclose = () => { if (state.ws === ws && state.view === "game") { state.gamePending = null; state.game.error = "Connection closed. Return home to start a new game."; renderGame(); } };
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
  const legal = new Set(interactive && canPlay(g) ? g.legalUci || [] : []);
  const order = [];
  for (let r = 7; r >= 0; r--) for (let f = 0; f < 8; f++) order.push(flipped ? (7 - r) * 8 + (7 - f) : r * 8 + f);
  let html = `<div class="board ${interactive?"play-board":"read-only-board"}" aria-label="${interactive?"Chess game board":"Spectator chess board"}">`;
  for (const i of order) {
    const light = ((Math.floor(i / 8) + (i % 8)) % 2) === 1;
    const cls = [
      "sq", light ? "light" : "dark",
      i === from || i === to ? "last" : "",
      interactive && state.sel === i ? "sel" : "",
      interactive && [...legal].some(u=>u.startsWith(sqName(i))) ? "draggable-source" : "",
      g.check && map[i] === (g.fen.split(" ")[1]==="w"?"K":"k") ? "check" : "",
    ].join(" ");
    const p = map[i];
    const name = sqName(i);
    let inner = p ? `<img class="piece" src="${PIECES[p]}" alt="${p}" draggable="false">` : "";
    if (interactive && state.sel != null) {
      const u = sqName(state.sel) + name;
      const uq = u + "q";
      if (legal.has(u) || legal.has(uq) || [...legal].some((x) => x.startsWith(u))) {
        inner += p ? `<span class="capture-dot"></span>` : `<span class="dot"></span>`;
      }
    }
    const rank = Math.floor(i/8), file = i%8;
    if (file === (flipped?7:0)) inner += `<span class="board-coord rank">${rank+1}</span>`;
    if (rank === (flipped?7:0)) inner += `<span class="board-coord file">${name[0]}</span>`;
    const names={p:"pawn",n:"knight",b:"bishop",r:"rook",q:"queen",k:"king"};
    const label = name + (p ? interactive?" "+(p===p.toUpperCase()?"White ":"Black ")+names[p.toLowerCase()]:" "+p : " empty");
    html += interactive
      ? `<button type="button" class="${cls}" data-sq="${i}" aria-label="${label}" aria-pressed="${state.sel===i}" onclick="onSq(${i})">${inner}</button>`
      : `<div class="${cls}" data-sq="${i}" aria-label="${label}">${inner}</div>`;
  }
  html += `</div>`;
  return html;
}

function canPlay(g) {
  return state.ws?.readyState === 1 && g.status === "playing" && g.viewPly === g.livePly &&
    g.players?.[g.turn]?.kind === "human" && state.gamePending == null;
}
function animateMove(board, before, after) {
  if (!before || !after || before.id !== after.id || after.ply !== before.ply+1 || !after.lastMove ||
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
  const from = nameToSq(after.lastMove.slice(0,2)), to = nameToSq(after.lastMove.slice(2,4));
  function slide(a,b) {
    const source=board.querySelector(`[data-sq="${a}"]`), dest=board.querySelector(`[data-sq="${b}"]`);
    const piece=dest?.querySelector(".piece");
    if (!source || !piece || !piece.animate) return;
    const r=source.getBoundingClientRect(), d=dest.getBoundingClientRect();
    dest.classList.add("animating");
    const anim=piece.animate([{transform:`translate(${r.x-d.x}px,${r.y-d.y}px)`},{transform:"translate(0,0)"}],
      {duration:190,easing:"cubic-bezier(.2,.75,.2,1)"});
    anim.onfinish=anim.oncancel=()=>dest.classList.remove("animating");
  }
  slide(from,to);
  const previous=fenMap(before.fen);
  if (previous[from]?.toLowerCase()==="k" && Math.abs(to-from)===2)
    slide(to>from?from+3:from-4,to>from?from+1:from-1);
}
window.onSq = (i) => {
  const g = state.game;
  if (!g || !canPlay(g) || state.promo) return;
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
  if (!matches.length) { if (legal.some(u=>nameToSq(u.slice(0,2))===i)) state.sel=i; renderGame(); return; }
  if (matches.length > 1) {
    state.promo = { matches };
    renderGame();
    return;
  }
  state.gamePending = matches[0];
  send({ type: "move", uci: matches[0] });
  renderGame();
};

window.promote = (uci) => { state.promo = null; state.gamePending = uci; send({ type: "move", uci }); renderGame(); };
window.flipGame = () => { clearBoardDrag(); state.gameFlip = !isFlipped(state.game); renderGame(); };

function renderGame() {
  const g = state.game;
  if (!g) return;
  const next = {id:g.id,fen:g.fen,ply:g.viewPly,lastMove:g.lastMove,flip:isFlipped(g)};
  const key = JSON.stringify([g.id,g.fen,g.viewPly,g.livePly,g.status,g.statusText,g.endReason,g.evalOn,
    g.turn,next.flip,state.sel,state.promo,state.gamePending,g.legalUci,g.moveLog,g.material,state.ws?.readyState]);
  const previous = state.gamePaint;
  const existing = app.querySelector(".game-wrap");
  if (existing && previous?.key === key) {
    // Clock and engine telemetry snapshots never replace the board, move list, or focus.
    updateGameTelemetry(g);
    return;
  }
  const scroll = app.querySelector(".moves")?.scrollTop || 0;
  const fill = evalFill(g.eval);
  const whiteWin = evalWhiteWinning(g.eval);
  const lab = evalLabel(g.eval);
  const evalHtml = g.evalOn ? `<div class="eval-slot"><div class="evalbar ${next.flip?"flipped":""}" role="img" aria-label="Position evaluation">
      <div class="black" style="flex:${100-fill} 1 0">${whiteWin ? "" : `<span class="lab">${lab}</span>`}</div>
      <div class="white" style="flex:${fill} 1 0">${whiteWin ? `<span class="lab">${lab}</span>` : ""}</div>
    </div></div>` : "";
  const moves = g.moveLog || [];
  let moveHtml = "";
  for (let i = 0; i < moves.length; i += 2) {
    const n = i / 2 + 1;
    moveHtml += `<div>${n}.
      <button class="${g.viewPly===i+1?"on":""}" onclick="viewPly(${i+1})">${escapeHTML(moves[i].san)}</button>
      ${moves[i+1] ? `<button class="${g.viewPly===i+2?"on":""}" onclick="viewPly(${i+2})">${escapeHTML(moves[i+1].san)}</button>` : ""}
    </div>`;
  }
  const overlay = g.status !== "playing" ? `<div class="overlay"><div class="box">
    <h2>${escapeHTML(g.statusText || "Game over")}</h2>
    <p>${escapeHTML(g.endReason || "")}</p>
    <button class="primary" onclick="goHome()">Home</button>
  </div></div>` : "";
  const promo = state.promo ? `<div class="overlay"><div class="box"><h2>Promote</h2>
    ${state.promo.matches.map((u) => {
      const p = u[4] || "q";
      const map = { q: "Queen", r: "Rook", b: "Bishop", n: "Knight" };
      return `<button class="primary" style="margin:6px" onclick="promote('${u}')">${map[p] || p}</button>`;
    }).join("")}
  </div></div>` : "";

  const markup = nav() + `
    <main class="game-wrap">
      <div class="game-board-panel">
      <div class="game-heading"><div><div class="eyebrow">PLAY / ARENA</div><h1>${g.mode==="pass_and_play"?"Local chess":g.mode==="arena"?"Engine arena":"Play vs computer"}</h1></div><button class="ghost" onclick="flipGame()">Flip board</button></div>
      <div class="game-board-row ${g.evalOn?"with-eval":""}">${evalHtml}<div class="board-col">
        ${playerBar(g, isFlipped(g) ? "white" : "black")}
        ${renderBoard(g, true)}
        ${playerBar(g, isFlipped(g) ? "black" : "white")}
      </div></div>
      <div class="game-status"><span class="chip">${g.viewPly!==g.livePly?"REPLAY":g.status!=="playing"?"FINISHED":state.gamePending?"MOVE SENT":escapeHTML(g.turn.toUpperCase())+" TO MOVE"}</span>
      <span>${state.sel!=null?"Selected "+sqName(state.sel)+": choose a highlighted square":g.lastMove?"Last: "+escapeHTML(g.moveLog?.[g.viewPly-1]?.san||g.lastMove)+" ("+escapeHTML(g.lastMove.slice(0,2))+" to "+escapeHTML(g.lastMove.slice(2,4))+")":"Starting position"}</span></div>
      </div>
      <aside class="side game-side">
        <div class="section-heading"><div><div class="eyebrow">GAME RECORD</div><h2>Moves</h2></div><span class="chip">${g.livePly} ${g.livePly===1?"ply":"plies"}</span></div>
        <div class="move-columns" aria-hidden="true"><span>#</span><span>White</span><span>Black</span></div><div class="moves">${moveHtml || "<span class='note'>No moves yet</span>"}</div>
        <div class="think">${escapeHTML(g.thinking || "")}</div>
        <div class="err">${escapeHTML(g.error || "")}</div>
        <div class="row-btns replay-buttons">
          <button class="ghost" aria-label="Previous move" ${g.viewPly<=0?"disabled":""} onclick="viewPly(${(g.viewPly||0)-1})">◀</button>
          <button class="ghost" aria-label="Next move" ${g.viewPly>=g.livePly?"disabled":""} onclick="viewPly(${(g.viewPly||0)+1})">▶</button>
          <button class="ghost" onclick="viewPly(${g.livePly})">Live</button>
          <button class="ghost" onclick="send({type:'set_eval',on:${!g.evalOn}})">${g.evalOn?"Hide eval":"Show eval"}</button>
        </div>
        <div class="row-btns">
          <button class="ghost" onclick="send({type:'resign'})">Resign</button>
          <button class="ghost" onclick="goHome()">Leave</button>
        </div>
      </aside>
    </main>${overlay}${promo}`;
  const sameGame = existing && previous?.id === next.id;
  if (sameGame) {
    // Keep the actual clickable targets present throughout tap, drag, and clock updates.
    // A detached element between pointerdown and pointerup may lose the native click.
    const tpl=document.createElement("template");
    tpl.innerHTML=markup;
    const fresh=tpl.content.querySelector(".game-wrap");
    patchPlayView(existing,fresh,tpl.content,previous,next);
  } else {
    app.innerHTML=markup;
    bindBoardInput(app.querySelector(".play-board"));
  }
  const board = app.querySelector(".play-board");
  if (board) animateMove(board,previous,next);
  const list=app.querySelector(".moves");
  if (list && previous?.ply!==next.ply) list.scrollTop=g.viewPly===g.livePly ? list.scrollHeight : scroll;
  state.gamePaint = {...next,key};
  updateGameTelemetry(g);
}

function patchContent(target,source) {
  if (target && source && target.innerHTML!==source.innerHTML) target.innerHTML=source.innerHTML;
}
function patchPlayView(current,fresh,fragment,before,after) {
  const board=current.querySelector(".play-board"), nextBoard=fresh.querySelector(".play-board");
  const squares=new Map(Array.from(board.children).map(el=>[el.dataset.sq,el]));
  for (const square of nextBoard.children) {
    const target=squares.get(square.dataset.sq);
    if (!target) continue;
    const animating=target.classList.contains("animating"), dragging=target.classList.contains("drag-origin");
    target.className=square.className+(animating?" animating":"")+(dragging?" drag-origin":"");
    target.setAttribute("aria-label",square.getAttribute("aria-label"));
    target.setAttribute("aria-pressed",square.getAttribute("aria-pressed"));
    patchContent(target,square);
    if (before.flip!==after.flip) board.append(target);
  }
  const row=current.querySelector(".game-board-row"), freshRow=fresh.querySelector(".game-board-row");
  row.className=freshRow.className;
  const oldEval=row.querySelector(".eval-slot"), newEval=freshRow.querySelector(".eval-slot");
  if (!oldEval && newEval) row.prepend(newEval);
  else if (oldEval && !newEval) oldEval.remove();
  if (before.flip!==after.flip) {
    const oldBars=current.querySelectorAll(".playerbar"), newBars=fresh.querySelectorAll(".playerbar");
    oldBars.forEach((bar,i)=>bar.replaceWith(newBars[i]));
  } else {
    for (const color of ["white","black"]) {
      const selector=`[data-captures="${color}"]`;
      const old=current.querySelector(selector), updated=fresh.querySelector(selector);
      if(old&&updated){
        patchContent(old,updated);
        old.setAttribute("aria-label",updated.getAttribute("aria-label"));
        old.dataset.advantage=updated.dataset.advantage;
      }
    }
  }
  for(const selector of [".game-status",".game-side .section-heading",".game-side .moves",".game-side .think",".game-side .err",".game-side .replay-buttons"]) {
    patchContent(current.querySelector(selector),fresh.querySelector(selector));
  }
  const oldOverlay=app.querySelector(".overlay"), newOverlay=fragment.querySelector(".overlay");
  if (oldOverlay && !newOverlay) oldOverlay.remove();
  else if (!oldOverlay && newOverlay) app.append(newOverlay);
  else if(oldOverlay && newOverlay) patchContent(oldOverlay,newOverlay);
}
function clearBoardDrag() {
  const drag=state.dragStart;
  state.dragStart=null;
  if(!drag)return;
  drag.ghost?.remove();
  drag.square?.classList.remove("drag-origin");
  if(drag.board?.hasPointerCapture?.(drag.pointer)) drag.board.releasePointerCapture(drag.pointer);
}
function bindBoardInput(board) {
  if (!board) return;
  const valid=drag=>drag && canPlay(state.game) && state.game.id===drag.id && state.game.livePly===drag.ply && !state.promo;
  board.addEventListener("pointerdown",ev=>{
    if(!ev.isPrimary || ev.button!==0)return;
    clearBoardDrag(); state.suppressBoardClick=false;
    if(!canPlay(state.game) || state.promo)return;
    const square=ev.target.closest("[data-sq]");
    if(!square)return;
    const src=Number(square.dataset.sq);
    if((state.game.legalUci||[]).some(u=>u.startsWith(sqName(src)))) {
      state.dragStart={src,x:ev.clientX,y:ev.clientY,id:state.game.id,ply:state.game.livePly,pointer:ev.pointerId,square,board,ghost:null};
    }
  });
  board.addEventListener("pointermove",ev=>{
    const drag=state.dragStart;
    if(!valid(drag) || ev.pointerId!==drag.pointer)return;
    if(!drag.ghost && Math.hypot(ev.clientX-drag.x,ev.clientY-drag.y)<7)return;
    if(!drag.ghost){
      const piece=drag.square.querySelector(".piece");
      if(!piece)return;
      const rect=piece.getBoundingClientRect();
      const ghost=piece.cloneNode(true);
      ghost.className="drag-ghost";ghost.alt="";ghost.setAttribute("aria-hidden","true");
      ghost.style.width=rect.width+"px";ghost.style.height=rect.height+"px";
      drag.ghost=ghost;document.body.append(ghost);
      // Capture after a drag is recognized, never during a normal tap.
      try{board.setPointerCapture(ev.pointerId);}catch{}
      state.sel=drag.src;renderGame();drag.square.classList.add("drag-origin");
    }
    drag.ghost.style.left=ev.clientX+"px";
    drag.ghost.style.top=ev.clientY+"px";
    if(ev.cancelable)ev.preventDefault();
  });
  board.addEventListener("pointerup",ev=>{
    const drag=state.dragStart;
    if(!drag || ev.pointerId!==drag.pointer)return;
    const moved=!!drag.ghost, allowed=valid(drag);
    const target=document.elementFromPoint(ev.clientX,ev.clientY)?.closest("[data-sq]");
    clearBoardDrag();
    if(!moved)return; // The following native click handles tap-to-move.
    state.suppressBoardClick=true;
    if(ev.cancelable)ev.preventDefault();
    if(!allowed)return;
    state.sel=drag.src;
    const dest=target && board.contains(target)?Number(target.dataset.sq):-1;
    if(dest!==-1 && (state.game.legalUci||[]).some(u=>u.startsWith(sqName(drag.src)+sqName(dest))))window.onSq(dest);
    else renderGame(); // Invalid drop keeps the source selected and highlights legal choices.
  });
  board.addEventListener("pointercancel",()=>clearBoardDrag());
  board.addEventListener("lostpointercapture",ev=>{if(ev.target===board && state.dragStart?.pointer===ev.pointerId)clearBoardDrag();});
  board.addEventListener("click",ev=>{
    if(state.suppressBoardClick){state.suppressBoardClick=false;if(ev.detail>0){ev.preventDefault();ev.stopImmediatePropagation();}}
  },true);
}
function updateGameTelemetry(g) {
  for (const color of ["white","black"]) {
    const clock=app.querySelector(`[data-clock="${color}"]`);
    if (clock) { const value=g.clocks?.[color]||0; clock.textContent=clockFmt(value);
      clock.classList.toggle("active",g.turn===color);
      clock.classList.toggle("low",value<30); }
  }
  const think=app.querySelector(".game-side .think"), err=app.querySelector(".game-side .err");
  if (think) think.textContent=g.status==="playing" && g.players?.[g.turn]?.kind==="engine" ?
    (g.thinking || (g.players[g.turn].name+" is thinking...")) : (g.thinking||"");
  if (err) err.textContent=g.error||"";
  const bar=app.querySelector(".game-wrap .evalbar");
  if (bar) {
    const fill=evalFill(g.eval), white=evalWhiteWinning(g.eval), label=g.eval?evalLabel(g.eval):"-";
    const blackEl=bar.querySelector(".black"), whiteEl=bar.querySelector(".white");
    bar.classList.toggle("flipped",isFlipped(g));
    bar.setAttribute("aria-label",g.eval?"Position evaluation: "+(white?"White":"Black")+" "+label:"Position evaluation unavailable");
    blackEl.style.flex=(100-fill)+" 1 0"; whiteEl.style.flex=fill+" 1 0";
    blackEl.textContent=white?"":label; whiteEl.textContent=white?label:"";
  }
}

function capturedMaterial(g,color) {
  const record=g.material?.[color];
  const symbols=(record?.captured||[]).filter(p=>Object.hasOwn(PIECES,p));
  const order="pnbrq";
  symbols.sort((a,b)=>order.indexOf(a.toLowerCase())-order.indexOf(b.toLowerCase()));
  const names={p:"pawn",n:"knight",b:"bishop",r:"rook",q:"queen"};
  const counts={};
  for(const p of symbols){const name=names[p.toLowerCase()];counts[name]=(counts[name]||0)+1;}
  const advantage=Number(record?.advantage||0);
  const captures=Object.entries(counts).map(([name,count])=>count+" "+name+(count===1?"":"s")).join(", ");
  const description=record?((captures?"Captured "+captures:"No captures")+(advantage>0?"; material advantage +"+advantage:advantage<0?"; material deficit "+advantage:"; equal material")):"Captured-piece record unavailable";
  return `<span class="captured-material" data-captures="${color}" data-advantage="${advantage}" role="img" aria-label="${escapeHTML(description)}">${symbols.length?symbols.map(p=>`<img class="captured-piece" src="${PIECES[p]}" alt="" aria-hidden="true" />`).join(""):`<span class="captured-empty">${record?"No captures":"Captures unavailable"}</span>`}${advantage>0?`<span class="material-advantage">+${advantage}</span>`:""}</span>`;
}

function playerBar(g, color) {
  const player=g.players?.[color];
  const name=player?.kind==="engine"?competitorName(player):player?.name||(color==="white"?"White":"Black");
  const clock = g.clocks?.[color] || 0;
  return `<div class="playerbar">
    <span class="player-identity"><span class="player-token ${color}" aria-hidden="true">${color==="white"?"♔":"♚"}</span><span class="player-description"><strong>${escapeHTML(name)}</strong><small>${color==="white"?"White":"Black"} · ${player?.kind==="engine"?"Engine":"Human"}</small>${capturedMaterial(g,color)}</span></span>
    <span data-clock="${color}" class="clock ${g.turn===color?"active":""} ${clock<30?"low":""}">${clockFmt(clock)}</span>
  </div>`;
}

window.viewPly = (ply) => send({ type: "view_ply", ply });
window.send = send;

function modeLabel(mode){return {arena:"Engine arena",pass_and_play:"Pass and play",vs_engine:"Play vs computer"}[mode]||mode||"Chess game";}
function resultLabel(result){return {"1-0":"White won","0-1":"Black won","1/2-1/2":"Draw","*":"Unfinished"}[result]||result||"Not recorded";}
function renderHistory() {
  const rows=(state.history||[]).map(g=>`<article class="history-card"><div class="history-card-main"><div class="eyebrow">${escapeHTML(modeLabel(g.mode))}</div><h2>${escapeHTML(gamePlayerName(g.white_name,g.white_engine))} <span class="quiet">vs</span> ${escapeHTML(gamePlayerName(g.black_name,g.black_engine))}</h2><p class="quiet">${escapeHTML((g.created_at||"").slice(0,19).replace("T"," "))} · ${escapeHTML(g.end_reason||"No recorded reason")}</p></div><div class="history-result"><strong>${escapeHTML(g.result||"—")}</strong><small>${escapeHTML(resultLabel(g.result))}</small></div><button class="ghost" data-history-id="${escapeHTML(g.id)}">Review PGN →</button></article>`).join("");
  app.innerHTML=nav()+`<main class="research-shell history-shell">
    <div class="catalog-heading"><div><div class="eyebrow">RESEARCH / GAME ARCHIVE</div><h1>Game history</h1><p>Review the latest saved games, results and complete PGN records. Benchmarks have their own separate run history.</p></div><button class="ghost" onclick="goHistory()">Refresh games</button></div>
    <section class="benchmark-list"><div class="section-heading"><h2>Recent games</h2><span class="chip">${state.history.length} shown · up to 80</span></div><p class="err" role="status">${escapeHTML(state.historyError)}</p>${state.historyLoading?'<p class="quiet">Loading saved games…</p>':rows||'<p class="quiet">No saved games yet. Complete a game to see it here.</p>'}</section></main>`;
  app.querySelectorAll("[data-history-id]").forEach(btn=>btn.onclick=()=>openReplay(btn.dataset.historyId));
}
window.openReplay=async id=>{
  if(state.view!=="history"&&state.view!=="home")return;
  const origin=state.view,request=++state.historyRequest;state.historyError="";
  try{
    const row=await api("/api/games/"+encodeURIComponent(id));
    if(state.view!==origin||request!==state.historyRequest)return;
    state.replay=row;state.view="replay";renderReplay();
  }catch(e){if(state.view===origin&&request===state.historyRequest){state.historyError=e.message;state.view="history";state.historyLoading=false;renderHistory();}}
};
function renderReplay(){
  const row=state.replay;
  app.innerHTML=nav()+`<main class="research-shell history-shell"><div class="catalog-heading"><div><div class="eyebrow">GAME RECORD / ${escapeHTML(modeLabel(row.mode))}</div><h1>${escapeHTML(gamePlayerName(row.white_name,row.white_engine))} vs ${escapeHTML(gamePlayerName(row.black_name,row.black_engine))}</h1><p>${escapeHTML(resultLabel(row.result))} · ${escapeHTML(row.end_reason||"No recorded reason")}</p></div><button class="ghost" onclick="goHistory()">Back to history</button></div><section class="benchmark-result"><div class="section-heading"><div><div class="eyebrow">PORTABLE GAME NOTATION</div><h2>Complete recorded PGN</h2></div><span class="chip">${escapeHTML(row.result||"—")}</span></div><pre class="history-pgn">${escapeHTML(row.pgn||"No PGN recorded")}</pre><div class="hero-actions"><button class="primary" id="copy-pgn" ${!row.pgn?"disabled":""}>Copy PGN</button><button class="ghost" id="download-pgn" ${!row.pgn?"disabled":""}>Download PGN</button></div><p class="quiet" id="history-copy-status" role="status"></p></section></main>`;
  document.getElementById("copy-pgn").onclick=async()=>{
    const status=document.getElementById("history-copy-status");
    try{await navigator.clipboard.writeText(row.pgn||"");status.textContent="PGN copied.";}
    catch{status.textContent="Clipboard access is unavailable. Download the PGN or select the text to copy it.";}
  };
  document.getElementById("download-pgn").onclick=()=>{
    const blob=new Blob([row.pgn],{type:"application/x-chess-pgn"});
    const url=URL.createObjectURL(blob),link=document.createElement("a");
    link.href=url;link.download="chesslab-"+String(row.id).replace(/[^a-zA-Z0-9_-]/g,"_")+".pgn";document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
}


// Model Studio: declarative supported architecture design, no training or arbitrary code execution.
async function goStudio(){
  if(state.ws){alert("Leave the current game before opening Model Studio.");return;}
  stopBenchmarkPolling();stopDiagPolling();state.view="studio";state.studioError="";
  renderStudio();
  try{
    const [t,d]=await Promise.all([api("/api/studio/templates"),api("/api/studio/designs")]);
    if(state.view!=="studio")return;
    state.studioTemplates=t.templates;state.studioDesigns=d.designs;
    await validateStudio();
  }catch(e){state.studioError=e.message;if(state.view==="studio")renderStudio();}
}
window.goStudio=goStudio;
async function validateStudio(){
  const epoch=++state.studioEpoch;
  state.studioBusy=true;state.studioError="";
  renderStudio();
  try{
    const result=await api("/api/studio/validate",{method:"POST",body:JSON.stringify(state.studioDesign)});
    if(epoch!==state.studioEpoch||state.view!=="studio")return;
    state.studioAnalysis=result;state.studioBusy=false;renderStudio();
  }catch(e){if(epoch===state.studioEpoch&&state.view==="studio"){state.studioError=e.message;state.studioBusy=false;state.studioAnalysis=null;renderStudio();}}
}
window.studioTemplate=i=>{
  if(state.studioSaving)return;
  const t=state.studioTemplates[i];if(!t)return;
  state.studioDesign={name:t.name,channels:t.channels,blocks:t.blocks,parent_id:null};
  state.studioParent=null;state.studioStage="trunk";state.studioSaved=null;state.studioAnalysis=null;
  validateStudio();
};
window.studioAdjust=(key,delta)=>{
  if(state.studioSaving)return;
  const value=state.studioDesign[key]+delta;
  if(key==="channels"&&(value<16||value>256||value%16))return;
  if(key==="blocks"&&(value<0||value>24))return;
  if(!["channels","blocks"].includes(key))return;
  state.studioDesign[key]=value;state.studioSaved=null;state.studioAnalysis=null;validateStudio();
};
window.studioStage=id=>{state.studioStage=id;renderStudio();};
window.studioOpen=id=>{
  if(state.studioSaving)return;
  const record=state.studioDesigns.find(x=>x.id===id);if(!record)return;
  state.studioParent=record;state.studioDesign={name:record.design.name,channels:record.design.channels,blocks:record.design.blocks,parent_id:record.id};
  state.studioAnalysis=record.analysis;state.studioSaved=record;state.studioError="";state.studioStage="trunk";renderStudio();
};
window.studioSave=async()=>{
  if(state.studioBusy||!state.studioAnalysis?.valid)return;
  state.studioBusy=true;state.studioSaving=true;state.studioError="";renderStudio();
  try{
    const row=await api("/api/studio/designs",{method:"POST",body:JSON.stringify(state.studioDesign)});
    state.studioDesigns=[row,...state.studioDesigns];
    state.studioSaved=row;state.studioParent=row;state.studioDesign.parent_id=row.id;
    state.studioBusy=false;
  }catch(e){state.studioError=e.message;state.studioBusy=false;}
  state.studioSaving=false;
  if(state.view==="studio")renderStudio();
};
const studioDetails={
  input:["BOARD INPUT","The fixed 19-plane, side-to-move board encoding: pieces, castling rights and move counters. Keeping it fixed makes the design compatible with the supported SONOX family."],
  stem:["STEM","A 3×3 convolution projects the board into the selected number of channels. Batch normalisation and ReLU follow. Width determines the shape of the entire residual trunk."],
  trunk:["RESIDUAL TRUNK","Each block adds two 3×3 convolutions and a skip connection. Add depth to study the complexity trade-off; larger designs are not automatically stronger."],
  policy:["POLICY HEAD","Projects to 32 channels, flattens 8×8, then produces 4,672 move logits. Legal masking is performed during inference; these scores are not calibrated probabilities."],
  value:["VALUE HEAD","Projects to 32 channels, flattens, produces 256 hidden features and a single tanh output estimating the position from the side to move."],
  material:["AUXILIARY HEAD","A scalar material prediction from the value hidden features. This auxiliary output is part of the existing SONOX architecture and is not directly used to choose moves."]
};
function studioNode(id,tag,title,body,shape,params){
  return `<button type="button" onclick="studioStage('${id}')" class="studio-node ${state.studioStage===id?"studio-selected":""}" data-studio-node="${id}"><span class="studio-node-tag">${tag}</span><strong>${title}</strong><span>${body}</span><div><code>${shape}</code><small>${params==null?"—":params.toLocaleString()+" params"}</small></div></button>`;
}
function renderStudio(){
  const d=state.studioDesign,a=state.studioAnalysis;
  const stage=id=>a?.stages.find(x=>x.id===id);
  const param=id=>stage(id)?.params;
  const shape=id=>stage(id)?.shape.join(" × ")||"—";
  const baseline=state.studioParent?.analysis?.total_parameters;
  const delta=a&&baseline!=null?a.total_parameters-baseline:null;
  const details=studioDetails[state.studioStage];
  const adjust=(key,value,min,max,step,label)=>`<div class="studio-adjust"><div><strong>${label}</strong><small>${key==="channels"?"Feature maps per layer":"Repeated residual units"}</small></div><div class="stepper"><button onclick="studioAdjust('${key}',-${step})" aria-label="Decrease ${label}" ${value<=min?"disabled":""}>−</button><output id="studio-${key}">${value}</output><button onclick="studioAdjust('${key}',${step})" aria-label="Increase ${label}" ${value>=max?"disabled":""}>+</button></div></div>`;
  app.innerHTML=nav()+`<main class="research-shell studio-shell">
    <div class="studio-heading"><div><div class="eyebrow">CHESSLAB / BUILD STAGE</div><h1>Model Studio<span>.</span></h1><p>Shape a chess neural network visually. See every tensor, understand its size, and save an immutable design to develop later.</p></div><div class="studio-badge"><span>●</span> DESIGN MODE <small>Training disabled</small></div></div>
    <div class="studio-template-row">${state.studioTemplates.map((t,i)=>`<button class="studio-template ${t.channels===d.channels&&t.blocks===d.blocks?"picked":""}" onclick="studioTemplate(${i})"><small>TEMPLATE ${String(i+1).padStart(2,"0")}</small><strong>${escapeHTML(t.name)}</strong><span>${t.channels} channels · ${t.blocks} blocks</span></button>`).join("")}</div>
    <div class="studio-metrics"><article><small>TRAINABLE PARAMETERS</small><strong id="studio-total">${a?a.total_parameters.toLocaleString():"—"}</strong><span>${delta==null?"Architecture estimate":(delta>=0?"+":"")+delta.toLocaleString()+" vs saved parent"}</span></article><article><small>32-BIT WEIGHT MEMORY</small><strong>${a?a.weights_fp32_mib.toFixed(1)+" MiB":"—"}</strong><span>Excludes runtime and training memory</span></article><article><small>VALIDATION</small><strong class="studio-valid">${state.studioBusy?"Checking…":a?.valid?"Compatible":"Not validated"}</strong><span>Fixed board + policy/value encoding</span></article></div>
    <div class="studio-workspace">
      <section class="studio-canvas"><div class="studio-panel-head"><div><div class="eyebrow">ARCHITECTURE GRAPH</div><h2>Network topology</h2></div><span class="studio-pill">NCHW · batch omitted</span></div>
        <div class="studio-flow">
          ${studioNode("input","01 / INPUT","Chess position","19 encoded planes",shape("input"),param("input"))}
          <div class="studio-connector" aria-hidden="true"></div>
          ${studioNode("stem","02 / FEATURES","Convolution stem","3×3 convolution · BN · ReLU",shape("stem"),param("stem"))}
          <div class="studio-connector" aria-hidden="true"></div>
          ${studioNode("trunk","03 / BACKBONE",d.blocks+" residual blocks",d.channels+" channels · identity skip",shape("trunk"),param("trunk"))}
          <div class="studio-split" aria-hidden="true"><i></i><i></i></div>
          <div class="studio-branches"><div>${studioNode("policy","04A / POLICY","Move preference","4,672 move logits",shape("policy"),param("policy"))}</div><div>${studioNode("value","04B / VALUE","Position value","Win/loss estimate",shape("value"),param("value"))}<div class="studio-connector" aria-hidden="true"></div>${studioNode("material","05 / AUXILIARY","Material","Scalar prediction",shape("material"),param("material"))}</div></div>
        </div><p class="studio-hint">Select any block to inspect its role. Change width or depth in the inspector to update the graph and parameter count.</p>
      </section>
      <aside class="studio-inspector"><div class="studio-panel-head"><div><div class="eyebrow">MODEL INSPECTOR</div><h2>Configure</h2></div><span class="studio-pill">v1 family</span></div>
        <label class="studio-label" for="studio-name">Design name</label><input id="studio-name" type="text" maxlength="80" ${state.studioSaving?"disabled":""} value="${escapeHTML(d.name)}" placeholder="Name your design">
        ${adjust("channels",d.channels,16,256,16,"Channels")}${adjust("blocks",d.blocks,0,24,1,"Residual blocks")}
        <div class="studio-explain"><small>SELECTED BLOCK</small><h3>${details[0]}</h3><p>${details[1]}</p><code>${shape(state.studioStage)}</code><div>${param(state.studioStage)==null?"—":param(state.studioStage).toLocaleString()+" trainable parameters"}</div></div>
        <p class="err" role="status">${escapeHTML(state.studioError)}</p>
        <button id="studio-save" class="primary" onclick="studioSave()" ${state.studioBusy||!a?.valid?"disabled":""}>${state.studioBusy?"Working…":state.studioParent?"Save new revision":"Save design"}</button>
        ${state.studioSaved?`<p class="studio-saved">Saved revision ${state.studioSaved.revision}</p><a class="ghost studio-export" href="/api/studio/designs/${state.studioSaved.id}" download="chesslab-design-${state.studioSaved.id}.json">Export design JSON</a>`:""}
        <p class="studio-hint">A design is a blueprint, not a trained checkpoint. It cannot play games yet. Training remains a later stage.</p>
      </aside>
    </div>
    <section class="studio-library"><div class="studio-panel-head"><div><div class="eyebrow">LOCAL DESIGN LIBRARY</div><h2>Saved revisions</h2></div><span class="studio-pill">${state.studioDesigns.length} designs</span></div>
      <div class="studio-library-grid">${state.studioDesigns.map(r=>`<button class="studio-saved-card" onclick="studioOpen('${r.id}')"><small>REVISION ${r.revision}</small><strong>${escapeHTML(r.design.name)}</strong><span>${r.design.channels} channels · ${r.design.blocks} blocks</span><span>${r.analysis.total_parameters.toLocaleString()} parameters</span><code>${r.analysis.sha256.slice(0,12)}</code></button>`).join("")||'<p class="studio-hint">No designs yet. Choose a template and save your first revision.</p>'}</div></section>
  </main>`;
  document.getElementById("studio-name").oninput=e=>{state.studioDesign.name=e.target.value;state.studioSaved=null;app.querySelector(".studio-saved")?.remove();app.querySelector(".studio-export")?.remove();};
}


// Free-form Model Studio: editable DAG. Exact fixed-family editor remains available.
let graphResize=null,graphCounter=0;
const graphCopy=value=>JSON.parse(JSON.stringify(value));
const graphHistoryLimit=50;
let graphPast=[],graphFuture=[],graphHistoryMessage="No edits yet";
function graphCapture(){
  const spec=graphCopy(state.graphSpec);
  delete spec.parent_id;
  return {spec,selected:state.graphSelected,template:state.graphTemplate};
}
function graphClearHistory(){
  graphPast=[];graphFuture=[];graphHistoryMessage="New canvas history";
}
function graphRefreshHistoryControls(){
  const undo=document.getElementById("graph-undo"),redo=document.getElementById("graph-redo"),message=document.getElementById("graph-history-message");
  if(undo){undo.disabled=state.graphSaving||!graphPast.length;undo.title=graphPast.length?"Undo "+graphPast.at(-1).label:"No edits to undo";undo.setAttribute("aria-label",undo.title);}
  if(redo){redo.disabled=state.graphSaving||!graphFuture.length;redo.title=graphFuture.length?"Redo "+graphFuture.at(-1).label:"No edits to redo";redo.setAttribute("aria-label",redo.title);}
  if(message)message.textContent=graphHistoryMessage;
}
function graphRecord(label){
  if(!state.graphSpec)return;
  graphPast.push({label,snapshot:graphCapture()});
  if(graphPast.length>graphHistoryLimit)graphPast.shift();
  graphFuture=[];
  graphHistoryMessage=label;
  graphRefreshHistoryControls();
}
function graphRestore(snapshot){
  state.graphSpec=graphCopy(snapshot.spec);
  state.graphSpec.parent_id=state.graphParent?.id||null;
  state.graphSelected=graphNode(snapshot.selected)?snapshot.selected:state.graphSpec.nodes[0]?.id||null;
  state.graphTemplate=snapshot.template;
  state.graphConnect=null;
  state.graphSaved=null;
  state.graphAnalysis=null;
}
async function graphHistoryStep(redo){
  if(state.view!=="graph"||state.graphSaving||!state.graphSpec)return;
  const from=redo?graphFuture:graphPast,to=redo?graphPast:graphFuture;
  if(!from.length)return;
  const oldFocus=document.activeElement?.id;
  const item=from.pop();
  to.push({label:item.label,snapshot:graphCapture()});
  if(to.length>graphHistoryLimit)to.shift();
  graphRestore(item.snapshot);graphHistoryMessage=(redo?"Redid ":"Undid ")+item.label;
  const promise=validateGraph();
  const restoreFocus=()=>{
    if(oldFocus==="graph-undo"||oldFocus==="graph-redo"){
      const btn=document.getElementById(oldFocus);
      if(btn&&!btn.disabled)btn.focus({preventScroll:true});
      else document.getElementById(oldFocus==="graph-undo"?"graph-redo":"graph-undo")?.focus({preventScroll:true});
    }
  };
  restoreFocus();await promise;
  if(state.view==="graph"&&(document.activeElement===document.body||document.activeElement?.id===oldFocus))restoreFocus();
}
window.graphUndo=()=>graphHistoryStep(false);
window.graphRedo=()=>graphHistoryStep(true);
document.addEventListener?.("keydown",ev=>{
  if(state.view!=="graph"||state.graphSaving||!(ev.ctrlKey||ev.metaKey)||ev.altKey)return;
  if(ev.target?.closest?.("input, textarea, select, [contenteditable]:not([contenteditable=false])"))return;
  const key=ev.key.toLowerCase(),redo=key==="y"||(key==="z"&&ev.shiftKey),undo=key==="z"&&!ev.shiftKey;
  if(!(redo||undo)||(redo?!graphFuture.length:!graphPast.length))return;
  ev.preventDefault();graphHistoryStep(redo);
});
async function goGraph(){
  if(state.ws){alert("Leave the current game before designing a model.");return;}
  stopBenchmarkPolling();stopDiagPolling();state.view="graph";state.graphError="";
  renderGraph();
  try{
    const [catalog,library]=await Promise.all([api("/api/graph/catalog"),api("/api/graph/designs")]);
    if(state.view!=="graph")return;
    state.graphOps=catalog.operators;state.graphTemplates=catalog.templates;state.graphLibrary=library.designs;
    if(!state.graphSpec)state.graphSpec=graphCopy(catalog.templates[0].graph);
    await validateGraph();
  }catch(e){state.graphError=e.message;if(state.view==="graph")renderGraph();}
}
window.goGraph=goGraph;
async function validateGraph(){
  if(!state.graphSpec)return;
  const epoch=++state.graphEpoch;
  state.graphBusy=true;state.graphError="";
  renderGraph();
  try{
    const analysis=await api("/api/graph/validate",{method:"POST",body:JSON.stringify(state.graphSpec)});
    if(state.view!=="graph"||epoch!==state.graphEpoch)return;
    state.graphAnalysis=analysis;state.graphBusy=false;renderGraph();
  }catch(e){if(epoch===state.graphEpoch&&state.view==="graph"){state.graphError=e.message;state.graphBusy=false;renderGraph();}}
}
function graphChanged(){state.graphSaved=null;state.graphAnalysis=null;validateGraph();}
function graphNode(id){return state.graphSpec?.nodes.find(n=>n.id===id);}
function graphFields(node){return state.graphOps[node.kind]?.fields||{};}
function graphDefaults(kind){return Object.fromEntries(Object.entries(state.graphOps[kind].fields).map(([k,f])=>[k,graphCopy(f.default)]));}
window.graphTemplate=id=>{
  if(state.graphSaving)return;
  const item=state.graphTemplates.find(t=>t.id===id);if(!item)return;
  if(state.graphSpec?.nodes.length&&!state.graphSaved&&!confirm("Replace the unsaved canvas with this template?")){renderGraph();return;}
  graphClearHistory();resetGraphViewport();state.graphSpec=graphCopy(item.graph);state.graphSelected=state.graphSpec.nodes[0]?.id||null;
  state.graphConnect=null;state.graphSaved=null;state.graphTemplate=id;state.graphParent=null;graphChanged();
};
window.graphSelect=id=>{state.graphSelected=id;renderGraph();};
window.graphAdd=kind=>{
  if(state.graphSaving||!state.graphOps[kind]||!state.graphSpec||state.graphSpec.nodes.length>=100)return;
  const definition=state.graphOps[kind],source=graphNode(state.graphSelected);
  graphRecord("Add "+definition.label);
  const id="n"+Date.now().toString(36)+"_"+(++graphCounter);
  const inputs=definition.inputs!==0&&source?[source.id]:[];
  state.graphSpec.nodes.push({id,kind,label:"",inputs,params:graphDefaults(kind)});
  if(Object.keys(state.graphSpec.layout||{}).length){const points=Object.values(state.graphSpec.layout);state.graphSpec.layout[id]={x:source&&state.graphSpec.layout[source.id]?state.graphSpec.layout[source.id].x:24,y:Math.min(19800,Math.max(0,...points.map(p=>p.y))+185)};}
  state.graphSelected=id;state.graphConnect=null;graphChanged();
};
window.graphRemove=id=>{
  if(state.graphSaving)return;
  const removed=graphNode(id);if(!removed)return;graphRecord("Remove "+(removed.label||state.graphOps[removed.kind]?.label||removed.kind));
  state.graphSpec.nodes=state.graphSpec.nodes.filter(n=>n.id!==id);
  if(state.graphSpec.layout)delete state.graphSpec.layout[id];
  for(const n of state.graphSpec.nodes)n.inputs=n.inputs.filter(x=>x!==id);
  state.graphSelected=state.graphSpec.nodes[0]?.id||null;state.graphConnect=null;graphChanged();
};
window.graphConnectFrom=id=>{
  if(state.graphSaving)return;
  state.graphConnect=state.graphConnect===id?null:id;renderGraph();
};
window.graphConnectTo=(source,target)=>{
  if(state.graphSaving)return;
  const src=graphNode(source),dest=graphNode(target);
  if(!src||!dest||src===dest||state.graphOps[dest.kind].inputs===0)return;
  const many=state.graphOps[dest.kind].inputs==="many";
  const next=many?Array.from(new Set([...dest.inputs,source])):[source];
  if(JSON.stringify(next)===JSON.stringify(dest.inputs)){state.graphConnect=null;state.graphSelected=target;renderGraph();return;}
  graphRecord("Connect layers");dest.inputs=next;
  state.graphSelected=target;state.graphConnect=null;graphChanged();
};
window.graphDisconnect=(id,index)=>{
  if(state.graphSaving)return;
  const n=graphNode(id);if(!n||index<0||index>=n.inputs.length)return;graphRecord("Disconnect input");n.inputs.splice(index,1);graphChanged();
};
window.graphReorder=(id,index,delta)=>{
  if(state.graphSaving)return;const n=graphNode(id),j=index+delta;if(!n||j<0||j>=n.inputs.length)return;
  graphRecord("Reorder inputs");[n.inputs[index],n.inputs[j]]=[n.inputs[j],n.inputs[index]];graphChanged();
};
window.graphField=(id,key,value)=>{
  if(state.graphSaving)return;
  const n=graphNode(id);if(!n)return;
  if(JSON.stringify(n.params[key]??graphFields(n)[key].default)===JSON.stringify(value))return;
  graphRecord("Change "+(graphFields(n)[key]?.label||key));n.params[key]=value;graphChanged();
};
window.graphDimension=(id,key,index,value)=>{
  if(state.graphSaving)return;const n=graphNode(id);if(!n)return;
  const list=graphCopy(n.params[key]??graphFields(n)[key].default);
  if(list[index]===Number(value))return;graphRecord("Change tensor dimension");list[index]=Number(value);n.params[key]=list;graphChanged();
};
window.graphRank=(id,key,delta)=>{
  if(state.graphSaving)return;const n=graphNode(id);if(!n)return;
  const list=graphCopy(n.params[key]??graphFields(n)[key].default);
  if(delta>0&&list.length<4)list.push(8);else if(delta<0&&list.length>1)list.pop();else return;
  graphRecord("Change tensor rank");n.params[key]=list;graphChanged();
};
window.graphOpen=id=>{
  if(state.graphSaving)return;
  if(state.graphSpec?.nodes.length&&!state.graphSaved&&!confirm("Replace the unsaved canvas with this saved revision?"))return;
  const record=state.graphLibrary.find(r=>r.id===id);if(!record)return;
  graphClearHistory();resetGraphViewport();state.graphSpec=graphCopy(record.graph);state.graphSpec.parent_id=record.id;
  state.graphSaved=record;state.graphParent=record;state.graphAnalysis=record.analysis;state.graphSelected=record.graph.nodes[0]?.id||null;
  state.graphTemplate=null;state.graphConnect=null;state.graphError="";renderGraph();
};
window.graphSave=async()=>{
  if(state.graphSaving||state.graphBusy||!state.graphSpec||!state.graphAnalysis)return;
  if(!state.graphSpec.name.trim()){state.graphError="Please enter a design name.";renderGraph();return;}
  state.graphSaving=true;state.graphError="";renderGraph();
  try{
    const row=await api("/api/graph/designs",{method:"POST",body:JSON.stringify(state.graphSpec)});
    state.graphLibrary=[row,...state.graphLibrary];state.graphSaved=row;state.graphParent=row;state.graphSpec.parent_id=row.id;
  }catch(e){state.graphError=e.message;}
  state.graphSaving=false;if(state.view==="graph")renderGraph();
};
function graphNum(value){return value==null?"—":value.toLocaleString();}
window.graphAutoLayout=()=>{
  if(state.graphSaving||!state.graphSpec)return;
  if(Object.keys(state.graphSpec.layout||{}).length){
    graphRecord("Auto arrange");state.graphSpec.layout={};state.graphSaved=null;
  }
  renderGraph();
  window.requestAnimationFrame(()=>{if(state.view==="graph")graphFit();});
};
function graphScale(canvas) {
  return canvas.getBoundingClientRect().width/Math.max(1,canvas.offsetWidth) || 1;
}
let graphScreenSavedView=null,graphOwnNativeFullscreen=false;
function applyGraphScreen(){
  const root=app.querySelector("main.graph-shell");
  if(!root||state.view!=="graph")return;
  root.classList.toggle("graph-screen",state.graphFullscreen);
  root.classList.toggle("show-library",state.graphFullLibrary);
  root.classList.toggle("show-inspector",state.graphFullInspector);
  document.body.classList.toggle("graph-screen-open",state.graphFullscreen);
  for(const child of app.children){if(child!==root)child.inert=state.graphFullscreen;}
  for(const [id,pressed,label] of [["graph-full-library",state.graphFullLibrary,"Layer library"],["graph-full-inspector",state.graphFullInspector,"Inspector"]]){
    const button=document.getElementById(id);
    if(button){button.setAttribute("aria-pressed",String(pressed));button.textContent=label;}
  }
}
window.graphTogglePanel=panel=>{
  if(!state.graphFullscreen)return;
  const narrow=window.matchMedia("(max-width:850px)").matches;
  if(panel==="library"){
    state.graphFullLibrary=!state.graphFullLibrary;
    if(narrow&&state.graphFullLibrary)state.graphFullInspector=false;
  }else{
    state.graphFullInspector=!state.graphFullInspector;
    if(narrow&&state.graphFullInspector)state.graphFullLibrary=false;
  }
  applyGraphScreen();
  requestAnimationFrame(()=>{graphSizeCanvas();if(!state.graphFullLibrary&&!state.graphFullInspector)graphFit();else{graphDrawEdges();graphDrawMap();}});
};
function closeGraphScreen(){
  if(!state.graphFullscreen)return;
  state.graphFullscreen=false;applyGraphScreen();
  if(graphOwnNativeFullscreen&&document.fullscreenElement){graphOwnNativeFullscreen=false;document.exitFullscreen?.().catch(()=>{});}
  const saved=graphScreenSavedView;graphScreenSavedView=null;
  requestAnimationFrame(()=>{
    graphSizeCanvas();
    if(saved){graphSetZoom(saved.zoom,false);const vp=app.querySelector(".graph-viewport");if(vp){vp.scrollLeft=saved.x;vp.scrollTop=saved.y;}window.scrollTo(0,saved.page);}
    graphDrawEdges();graphDrawMap();
    document.getElementById("graph-fullscreen-open")?.focus({preventScroll:true});
  });
}
window.graphToggleScreen=()=>{
  if(state.graphFullscreen){closeGraphScreen();return;}
  if(state.view!=="graph"||!state.graphSpec)return;
  const vp=app.querySelector(".graph-viewport");
  graphScreenSavedView={zoom:state.graphViewportZoom,x:vp?.scrollLeft||0,y:vp?.scrollTop||0,page:window.scrollY};
  state.graphFullscreen=true;
  state.graphFullLibrary=state.graphFullInspector=!window.matchMedia("(max-width:850px)").matches;
  applyGraphScreen();
  if(document.fullscreenEnabled&&!document.fullscreenElement&&navigator.userActivation?.isActive){
    document.documentElement.requestFullscreen?.().then(()=>{graphOwnNativeFullscreen=true;if(!state.graphFullscreen)document.exitFullscreen?.().catch(()=>{});}).catch(()=>{});
  }
  requestAnimationFrame(()=>{graphSizeCanvas();graphFit();document.getElementById("graph-fullscreen-close")?.focus({preventScroll:true});});
};
document.addEventListener?.("fullscreenchange",()=>{if(graphOwnNativeFullscreen&&!document.fullscreenElement){graphOwnNativeFullscreen=false;closeGraphScreen();}});
document.addEventListener?.("keydown",e=>{if(e.key==="Escape"&&state.graphFullscreen){e.preventDefault();closeGraphScreen();}});
window.addEventListener?.("resize",()=>{if(state.graphFullscreen&&window.matchMedia("(max-width:850px)").matches&&state.graphFullLibrary&&state.graphFullInspector){state.graphFullInspector=false;applyGraphScreen();}});
function graphSizeCanvas(){
  const canvas=document.getElementById("graph-canvas"),vp=app.querySelector(".graph-viewport");
  if(!canvas||!vp)return;
  const width=Math.max(vp.clientWidth,Number(canvas.dataset.minWidth)||0);
  if(width>0&&canvas.style.width!==width+"px")canvas.style.width=width+"px";
}
function resetGraphViewport(){
  state.graphViewportZoom=1;
  const vp=app.querySelector(".graph-viewport");if(vp){vp.scrollLeft=0;vp.scrollTop=0;}
}
function graphSetZoom(value,center=true){
  const canvas=document.getElementById("graph-canvas"),vp=app.querySelector(".graph-viewport");
  if(!canvas||!vp)return;
  const old=graphScale(canvas),x=(vp.scrollLeft+vp.clientWidth/2)/old,y=(vp.scrollTop+vp.clientHeight/2)/old;
  state.graphViewportZoom=Math.max(.25,Math.min(1.75,Math.round(value*100)/100));
  canvas.style.zoom=state.graphViewportZoom;
  const next=graphScale(canvas);
  if(center){vp.scrollLeft=x*next-vp.clientWidth/2;vp.scrollTop=y*next-vp.clientHeight/2;}
  const label=document.getElementById("graph-zoom-label");
  if(label)label.textContent=Math.round(state.graphViewportZoom*100)+"%";
  graphDrawEdges();graphDrawMap();
}
window.graphZoom=delta=>graphSetZoom(state.graphViewportZoom+delta);
window.graphZoomReset=()=>graphSetZoom(1);
window.graphFit=()=>{
  const canvas=document.getElementById("graph-canvas"),vp=app.querySelector(".graph-viewport");
  if(!canvas||!vp)return;
  const maxHeight=parseFloat(getComputedStyle(vp).maxHeight)||vp.clientHeight;
  graphSetZoom(Math.min(1,vp.clientWidth/Math.max(1,canvas.offsetWidth),maxHeight/Math.max(1,canvas.offsetHeight))-.01,false);
  vp.scrollLeft=0;vp.scrollTop=0;graphDrawMap();
};
window.graphFocusLayer=id=>{
  if(!graphNode(id))return;
  state.graphSelected=id;renderGraph();
  const vp=app.querySelector(".graph-viewport"),card=document.querySelector('[data-graph-node="'+CSS.escape(id)+'"]');
  if(!vp||!card)return;
  const r=card.getBoundingClientRect(),v=vp.getBoundingClientRect();
  vp.scrollLeft+=r.left-v.left+(r.width-vp.clientWidth)/2;
  vp.scrollTop+=r.top-v.top+(r.height-vp.clientHeight)/2;
  graphDrawMap();
  document.getElementById("graph-find-layer")?.focus({preventScroll:true});
};
function graphDrawMap(){
  const canvas=document.getElementById("graph-canvas"),vp=app.querySelector(".graph-viewport"),map=document.getElementById("graph-minimap");
  if(!canvas||!vp||!map)return;
  const scale=graphScale(canvas),base=canvas.getBoundingClientRect(),w=Math.max(1,canvas.offsetWidth),h=Math.max(1,canvas.offsetHeight);
  map.setAttribute("viewBox",`0 0 ${w} ${h}`);
  const nodes=[...canvas.querySelectorAll("[data-graph-node]")].map(card=>{
    const r=card.getBoundingClientRect();
    return `<rect x="${(r.left-base.left)/scale}" y="${(r.top-base.top)/scale}" width="${r.width/scale}" height="${r.height/scale}" rx="7" fill="${card.dataset.graphNode===state.graphSelected?"var(--accent)":"var(--edge-node)"}"/>`;
  });
  map.innerHTML=`<rect width="${w}" height="${h}" fill="var(--canvas)"/>${nodes.join("")}<rect x="${vp.scrollLeft/scale}" y="${vp.scrollTop/scale}" width="${Math.min(w,vp.clientWidth/scale)}" height="${Math.min(h,vp.clientHeight/scale)}" fill="var(--accent-soft)" stroke="var(--accent)" vector-effect="non-scaling-stroke" stroke-width="1.5"/>`;
}
function bindGraphViewport(vp){
  const map=document.getElementById("graph-minimap");
  vp.addEventListener("scroll",graphDrawMap,{passive:true});
  if(!map)return;
  map.addEventListener("click",ev=>{
    const ctm=map.getScreenCTM();if(!ctm)return;
    const point=new DOMPoint(ev.clientX,ev.clientY).matrixTransform(ctm.inverse());
    const canvas=document.getElementById("graph-canvas"),scale=graphScale(canvas);
    vp.scrollLeft=point.x*scale-vp.clientWidth/2;vp.scrollTop=point.y*scale-vp.clientHeight/2;graphDrawMap();
  });
  map.addEventListener("keydown",ev=>{
    const moves={ArrowUp:[0,-100],ArrowDown:[0,100],ArrowLeft:[-100,0],ArrowRight:[100,0]};
    if(!moves[ev.key])return;ev.preventDefault();vp.scrollLeft+=moves[ev.key][0];vp.scrollTop+=moves[ev.key][1];graphDrawMap();
  });
}
function graphPositions(canvas){
  const base=canvas.getBoundingClientRect(),scale=graphScale(canvas),result={};
  for(const card of canvas.querySelectorAll("[data-graph-node]")){
    const r=card.getBoundingClientRect();result[card.dataset.graphNode]={x:Math.max(0,Math.round((r.left-base.left)/scale-canvas.clientLeft)),y:Math.max(0,Math.round((r.top-base.top)/scale-canvas.clientTop))};
  }
  return result;
}
function bindGraphMovement(canvas){
  let drag=null;
  const clamp=(v)=>Math.max(0,Math.min(19800,Math.round(v)));
  canvas.addEventListener("pointerdown",ev=>{
    const handle=ev.target.closest(".graph-move-handle");
    if(!handle||ev.button!==0||!ev.isPrimary||state.graphSaving)return;
    const card=handle.closest("[data-graph-node]"),base=canvas.getBoundingClientRect();
    drag={card,handle,id:card.dataset.graphNode,pointer:ev.pointerId,x:ev.clientX,y:ev.clientY,baseLeft:base.left,baseTop:base.top,scale:graphScale(canvas),positions:graphPositions(canvas),dx:0,dy:0};
    try{handle.setPointerCapture(ev.pointerId);}catch{}
  });
  canvas.addEventListener("pointermove",ev=>{
    if(!drag||drag.pointer!==ev.pointerId)return;
    const base=canvas.getBoundingClientRect(),p=drag.positions[drag.id];
    drag.dx=clamp(p.x+(ev.clientX-drag.x+drag.baseLeft-base.left)/drag.scale)-p.x;
    drag.dy=clamp(p.y+(ev.clientY-drag.y+drag.baseTop-base.top)/drag.scale)-p.y;
    drag.card.classList.add("graph-moving");
    drag.card.style.transform=`translate(${drag.dx}px,${drag.dy}px)`;
    graphDrawEdges();
    if(ev.cancelable)ev.preventDefault();
  });
  const finish=(ev,cancel)=>{
    if(!drag||drag.pointer!==ev.pointerId)return;
    const data=drag;drag=null;
    data.card.style.transform="";data.card.classList.remove("graph-moving");
    if(!cancel&&(Math.abs(data.dx)+Math.abs(data.dy)>=5)){
      data.positions[data.id]={x:clamp(data.positions[data.id].x+data.dx),y:clamp(data.positions[data.id].y+data.dy)};
      graphRecord("Move layer");state.graphSpec.layout=data.positions;state.graphSaved=null;state.graphSelected=data.id;renderGraph();
    }else graphDrawEdges();
  };
  canvas.addEventListener("pointerup",ev=>finish(ev,false));
  canvas.addEventListener("pointercancel",ev=>finish(ev,true));
  canvas.addEventListener("keydown",ev=>{
    const handle=ev.target.closest(".graph-move-handle");
    if(!handle||!["ArrowUp","ArrowDown","ArrowLeft","ArrowRight"].includes(ev.key)||state.graphSaving)return;
    ev.preventDefault();const id=handle.closest("[data-graph-node]").dataset.graphNode;
    const layout=graphPositions(canvas),pos=layout[id], step=ev.shiftKey?60:20,oldX=pos.x,oldY=pos.y;
    if(ev.key==="ArrowUp")pos.y=clamp(pos.y-step);if(ev.key==="ArrowDown")pos.y=clamp(pos.y+step);
    if(ev.key==="ArrowLeft")pos.x=clamp(pos.x-step);if(ev.key==="ArrowRight")pos.x=clamp(pos.x+step);
    if(pos.x===oldX&&pos.y===oldY)return;graphRecord("Move layer");state.graphSpec.layout=layout;state.graphSelected=id;state.graphSaved=null;renderGraph();
    document.querySelector('[data-graph-node="'+id+'"] .graph-move-handle')?.focus({preventScroll:true});
  });
}
function graphDrawEdges(){
  const canvas=document.querySelector(".graph-canvas"),svg=document.getElementById("graph-edges");
  if(!canvas||!svg||!state.graphSpec)return;
  const rect=canvas.getBoundingClientRect(),scale=graphScale(canvas);
  svg.setAttribute("viewBox",`0 0 ${rect.width/scale} ${rect.height/scale}`);
  svg.setAttribute("width",rect.width/scale);svg.setAttribute("height",rect.height/scale);
  let html='<defs><marker id="graph-arrow" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0 0L7 3.5L0 7Z" fill="var(--edge)"/></marker></defs>';
  const traceSet=new Set(),visitedUp=new Set(),visitedDown=new Set();
  const byId=new Map(state.graphSpec.nodes.map(n=>[n.id,n]));
  const traceRoot=state.graphConnect||state.graphSelected;
  function upstream(id){if(visitedUp.has(id))return;visitedUp.add(id);for(const src of byId.get(id)?.inputs||[]){traceSet.add(src+">"+id);upstream(src);}}
  function downstream(id){if(visitedDown.has(id))return;visitedDown.add(id);for(const n of state.graphSpec.nodes)if(n.inputs.includes(id)){traceSet.add(id+">"+n.id);downstream(n.id);}}
  if(traceRoot){upstream(traceRoot);downstream(traceRoot);}
  let animated=0;
  for(const target of state.graphSpec.nodes)for(const source of target.inputs){
    const s=canvas.querySelector('[data-graph-node="'+CSS.escape(source)+'"]'),t=canvas.querySelector('[data-graph-node="'+target.id+'"]');
    if(!s||!t)continue;
    const a=s.getBoundingClientRect(),b=t.getBoundingClientRect(),x=(a.left+a.width/2-rect.left)/scale,y=(a.bottom-rect.top)/scale,xx=(b.left+b.width/2-rect.left)/scale,yy=(b.top-rect.top)/scale;
    const curve=Math.max(20,Math.abs(yy-y)*.5),path=`M${x} ${y} C${x} ${y+curve},${xx} ${yy-curve},${xx} ${yy}`,trace=traceSet.has(source+">"+target.id);
    html+=`<path d="${path}" fill="none" stroke="${trace?"var(--accent)":"var(--edge)"}" stroke-width="${trace?2.0:1.6}" marker-end="url(#graph-arrow)"/>`;
    if(trace&&animated++<16)html+=`<path class="graph-edge-trace" d="${path}" fill="none" aria-hidden="true"/>`;
  }
  svg.innerHTML=html;graphDrawMap();
}
function graphDepth(node,visit=new Set(),memo=new Map()){
  if(memo.has(node.id))return memo.get(node.id);
  if(visit.has(node.id))return 0;visit.add(node.id);
  const depth=node.inputs.length?Math.min(12,1+Math.max(0,...node.inputs.map(id=>{const n=graphNode(id);return n?graphDepth(n,new Set(visit),memo):0;}))):0;
  memo.set(node.id,depth);return depth;
}
function graphCard(n){
  const data=state.graphAnalysis?.nodes[n.id],kind=state.graphOps[n.kind],selected=n.id===state.graphSelected;
  const issues=state.graphAnalysis?.errors.filter(e=>e.node===n.id)||[];
  const point=state.graphSpec.layout?.[n.id];
  return `<article class="graph-card ${selected?"graph-selected":""} ${issues.length?"graph-invalid":""} ${state.graphConnect===n.id?"graph-source":""}" data-graph-node="${n.id}" ${point?`style="left:${point.x}px;top:${point.y}px"`:""}>
    <button class="graph-move-handle" title="Drag to move layer. Arrow keys move by 20 pixels." aria-label="Move ${escapeHTML(n.label||kind?.label||n.id)}">⠿ Move</button>
    <button class="graph-card-main" onclick="graphSelect('${n.id}')"><small>${escapeHTML(kind?.group||"Unknown")}</small><strong>${escapeHTML(n.label||kind?.label||n.kind)}</strong><code>${data?data.shape.join(" × "):"Unresolved shape"}</code><span>${data?graphNum(data.parameters)+" params":issues.length?"Check connections":"Waiting for validation"}</span></button>
    <div class="graph-ports">${kind?.inputs!==0?`<button aria-label="Connect to ${n.id}" onclick="${state.graphConnect?`graphConnectTo('${state.graphConnect}','${n.id}')`:`graphSelect('${n.id}')`}" ${state.graphConnect===n.id?"disabled":""}>◀ IN</button>`:"<span></span>"}<button onclick="graphConnectFrom('${n.id}')" aria-label="Connect from ${n.id}" class="${state.graphConnect===n.id?"on":""}">OUT ●</button></div>
  </article>`;
}
const graphGroupLabel={Sources:"Model inputs",Spatial:"Board feature layers",Sequence:"Sequence and attention",Core:"Dense and shape layers",Activation:"Activation functions",Normalization:"Normalization",Connections:"Merge connections",Heads:"Model outputs"};
const outputRoleLabel={custom:"Custom output",policy:"Move scores (policy)",value:"Position value (score)",wdl:"Win / draw / loss scores",material:"Material estimate",moves_left:"Estimated moves remaining",embedding:"Learned feature representation"};
function renderGraphField(n,key,field){
  const value=n.params[key]??field.default;
  if(field.type==="dims")return `<div class="graph-field"><label>${escapeHTML(field.label)} (without batch)</label><div class="graph-dims">${value.map((v,i)=>`<input type="number" min="1" max="65536" value="${v}" aria-label="Dimension ${i+1}" onchange="graphDimension('${n.id}','${key}',${i},this.value)">`).join("")}</div><div class="graph-dim-actions"><button class="ghost" onclick="graphRank('${n.id}','${key}',-1)" ${value.length<=1?"disabled":""}>− axis</button><button class="ghost" onclick="graphRank('${n.id}','${key}',1)" ${value.length>=4?"disabled":""}>+ axis</button></div></div>`;
  if(field.type==="bool")return `<label class="graph-checkbox"><input type="checkbox" ${value?"checked":""} onchange="graphField('${n.id}','${key}',this.checked)">${escapeHTML(field.label)}</label>`;
  if(field.type==="choice")return `<div class="graph-field"><label>${escapeHTML(field.label)}</label><select onchange="graphField('${n.id}','${key}',this.value)">${field.values.map(v=>`<option value="${escapeHTML(v)}" ${value===v?"selected":""}>${escapeHTML(key==="role"?outputRoleLabel[v]||v:v)}</option>`).join("")}</select></div>`;
  return `<div class="graph-field"><label for="param-${n.id}-${key}">${escapeHTML(field.label)}</label><input id="param-${n.id}-${key}" type="number" min="${field.min}" max="${field.max}" step="1" value="${value}" onchange="graphField('${n.id}','${key}',Number(this.value))"></div>`;
}
function renderGraph(){
  if(state.view!=="graph")return;
  if(graphResize){graphResize.disconnect();graphResize=null;}
  const focusedLayer=document.activeElement?.closest?.(".graph-move-handle")?.closest("[data-graph-node]")?.dataset.graphNode;
  const existingLibrary=app.querySelector(".graph-library-disclosure");
  const libraryOpen=existingLibrary?.open??!window.matchMedia?.("(max-width: 1050px)").matches;
  const viewport=app.querySelector(".graph-viewport");const viewportX=viewport?.scrollLeft||0,viewportY=viewport?.scrollTop||0;
  const spec=state.graphSpec,a=state.graphAnalysis,ops=state.graphOps,n=graphNode(state.graphSelected);
  if(!spec){app.innerHTML=nav()+'<main class="research-shell studio-shell"><h1>Model Studio</h1><p class="quiet">'+escapeHTML(state.graphError||"Loading architecture workspace…")+'</p></main>';return;}
  const groups=Array.from(new Set(Object.values(ops).map(o=>o.group)));
  const rows=new Map(),depthMemo=new Map();
  for(const node of spec.nodes){const depth=a?.nodes[node.id]?.depth??graphDepth(node,new Set(),depthMemo);if(!rows.has(depth))rows.set(depth,[]);rows.get(depth).push(node);}
  const manual=Object.keys(spec.layout||{}).length>0;
  if(manual){let y=Math.max(0,...Object.values(spec.layout).map(p=>p.y))+190;for(const node of spec.nodes)if(!spec.layout[node.id]){spec.layout[node.id]={x:24,y:Math.min(19800,y)};y+=190;}}
  const manualW=manual?Math.max(350,...Object.values(spec.layout).map(p=>p.x+190)):0;
  const manualH=manual?Math.max(300,...Object.values(spec.layout).map(p=>p.y+175)):0;
  const selectedTemplate=state.graphTemplates.find(t=>t.id===state.graphTemplate);
  const source=graphNode(state.graphConnect);
  const issueCount=a?.errors.length||0;
  const valid=a?.valid===true;
  app.innerHTML=nav()+`<main class="graph-shell studio-shell">
    <div class="graph-screen-toolbar"><div><div class="eyebrow">ARCHITECTURE EDITOR / FULL SCREEN</div><strong>${escapeHTML(spec.name)}</strong><small id="graph-screen-validation">${state.graphBusy?"Checking":valid?"Valid graph":issueCount?issueCount+(issueCount===1?" issue":" issues"):"Draft"} · ${spec.nodes.length} ${spec.nodes.length===1?"layer":"layers"}</small></div><div class="graph-screen-actions"><button class="ghost" id="graph-full-library" onclick="graphTogglePanel('library')" aria-pressed="true">Layer library</button><button class="ghost" id="graph-full-inspector" onclick="graphTogglePanel('inspector')" aria-pressed="true">Inspector</button><button class="primary" id="graph-full-save" onclick="graphSave()" ${state.graphBusy||state.graphSaving||!a?"disabled":""}>${state.graphSaving?"Saving.":valid?"Save design":"Save draft"}</button><button class="ghost" id="graph-fullscreen-close" onclick="graphToggleScreen()" aria-label="Exit full screen">Exit full screen</button></div></div>
    <div class="graph-header"><div><div class="eyebrow">MODEL STUDIO / OPEN ARCHITECTURE</div><h1>Architecture editor</h1><p>Start blank or remix a research-inspired template. Add and connect layers, inspect tensor shapes, and version your design without code.</p></div><div class="graph-header-actions"><button class="ghost" onclick="goStudio()">Configure SONOX network</button><button class="ghost" onclick="goTraining(true)">Training workflow</button><button class="ghost" id="graph-fullscreen-open" onclick="graphToggleScreen()" title="Open the full-screen architecture editor">Full screen</button><button class="primary" id="graph-save-top" onclick="graphSave()" ${state.graphBusy||state.graphSaving||!a?"disabled":""}>${state.graphSaving?"Saving…":valid?"Save design":"Save draft"}</button></div></div>
    <div class="graph-templates"><div class="graph-field"><label for="graph-template">STARTING POINT</label><select id="graph-template"><option value="" disabled ${!state.graphTemplate?"selected":""}>Select a starting template (replaces graph)</option>${state.graphTemplates.map(t=>`<option value="${t.id}" ${t.id===state.graphTemplate?"selected":""}>${escapeHTML(t.title)}</option>`).join("")}</select></div><div><strong>${escapeHTML(selectedTemplate?.title||"Custom design")}</strong><p>${escapeHTML(selectedTemplate?.description||"Build a custom network by joining the available layer blocks.")} ${selectedTemplate?.source?`<a href="${selectedTemplate.source}" target="_blank" rel="noopener">Read architecture reference ↗</a>`:""}</p>${selectedTemplate?.technical_basis?`<small class="quiet">Technical background: ${escapeHTML(selectedTemplate.technical_basis)}</small>`:""}</div></div>
    <div class="graph-status"><div><small>VALIDATION</small><strong class="${valid?"graph-valid-text":"graph-warning-text"}" id="graph-valid">${state.graphBusy?"Checking…":valid?"Valid graph":issueCount?issueCount+(issueCount===1?" issue":" issues"):"Draft"}</strong></div><div><small>TRAINABLE PARAMETERS</small><strong id="graph-total">${valid?graphNum(a.total_parameters):"—"}</strong></div><div><small>32-BIT WEIGHT MEMORY</small><strong>${valid?a.weights_fp32_mib.toFixed(1)+" MiB":"—"}</strong></div><div><small>LAYERS</small><strong>${spec.nodes.length}</strong></div></div>
    <div class="graph-workspace">
    <aside class="graph-palette"><h2>Layer library</h2><p>Choose a layer. It branches from the selected node, or starts unconnected.</p><label for="graph-add-kind">Add layer</label><select id="graph-add-kind">${groups.map(g=>`<optgroup label="${escapeHTML(graphGroupLabel[g]||g)}">${Object.entries(ops).filter(([k,o])=>o.group===g).map(([k,o])=>`<option value="${k}">${escapeHTML(o.label)}</option>`).join("")}</optgroup>`).join("")}</select><button class="primary" onclick="graphAdd(document.getElementById('graph-add-kind').value)">+ Add layer</button><details class="graph-library-disclosure" ${libraryOpen?"open":""}><summary>Browse all layer categories</summary><div class="graph-library-list">${groups.map(g=>`<details ${g==="Sources"||g==="Core"?"open":""}><summary>${escapeHTML(graphGroupLabel[g]||g)}</summary>${Object.entries(ops).filter(([k,o])=>o.group===g).map(([k,o])=>`<button draggable="true" data-add-kind="${k}" onclick="graphAdd('${k}')">＋ ${escapeHTML(o.label)}</button>`).join("")}</details>`).join("")}</div></details></aside>
    <section class="graph-center"><div class="graph-panel-head"><div><div class="eyebrow">ARCHITECTURE CANVAS</div><h2>${escapeHTML(spec.name)}</h2></div><div class="graph-layout-controls"><button class="ghost" id="graph-undo" onclick="graphUndo()" aria-keyshortcuts="Control+Z Meta+Z">↶ Undo</button><button class="ghost" id="graph-redo" onclick="graphRedo()" aria-keyshortcuts="Control+Shift+Z Control+Y Meta+Shift+Z">↷ Redo</button><span class="graph-layout-status" role="status">Layout: ${manual?"custom":"automatic"}</span><button class="ghost" id="graph-auto-arrange" onclick="graphAutoLayout()" title="Automatically position all layers and fit the graph to the canvas" ${state.graphSaving?"disabled":""}>Auto arrange</button></div></div>
    <div class="graph-edit-history"><span class="eyebrow">EDIT HISTORY</span><span id="graph-history-message" role="status">${escapeHTML(graphHistoryMessage)}</span><small>Up to 50 edits · saved revisions stay unchanged</small></div>
    <div class="graph-connect-note ${source?"is-connecting":""}">${source?`<strong>Connecting from ${escapeHTML(source.label||ops[source.kind]?.label||source.id)}.</strong> Click another layer’s IN port. Single-input connections replace the current input. <button class="ghost" onclick="graphConnectFrom('${source.id}')">Cancel</button>`:"Drag a layer by its Move handle to position it. Click OUT then another layer’s IN to wire them together. Luminous paths trace the selected layer, not running training."}</div>
    <div class="graph-navigation"><div class="graph-nav-actions"><div class="eyebrow">CANVAS NAVIGATION</div><div class="graph-zoom-controls"><button class="ghost" onclick="graphZoom(-.15)" aria-label="Zoom out">-</button><output id="graph-zoom-label">${Math.round(state.graphViewportZoom*100)}%</output><button class="ghost" onclick="graphZoom(.15)" aria-label="Zoom in">+</button><button class="ghost" onclick="graphFit()">Fit</button><button class="ghost" onclick="graphZoomReset()">100%</button></div><label for="graph-find-layer">Jump to layer</label><select id="graph-find-layer" onchange="graphFocusLayer(this.value)"><option value="">Choose layer</option>${spec.nodes.map((node,i)=>`<option value="${node.id}" ${node.id===state.graphSelected?"selected":""}>${i+1}. ${escapeHTML(node.label||ops[node.kind]?.label||node.kind)}</option>`).join("")}</select></div><div class="graph-map-panel"><small>OVERVIEW</small><svg id="graph-minimap" tabindex="0" role="group" aria-label="Architecture minimap, click or use arrow keys to navigate" preserveAspectRatio="xMidYMid meet"></svg><small>Click map to navigate</small></div></div>
    <div class="graph-viewport" tabindex="0" aria-label="Scrollable architecture canvas"><div class="graph-canvas ${manual?"graph-manual":""}" id="graph-canvas" data-min-width="${manualW}" style="zoom:${state.graphViewportZoom};${manual?`min-height:${manualH}px`:""}"><svg id="graph-edges" aria-hidden="true"></svg>${manual?spec.nodes.map(graphCard).join(""):rows.size?Array.from(rows.entries()).sort((x,y)=>x[0]-y[0]).map(([depth,list])=>`<div class="graph-row">${list.map(graphCard).join("")}</div>`).join(""):`<div class="graph-empty"><h3>Your canvas is empty.</h3><p>Add an input tensor, then build the architecture one block at a time.</p><button class="primary" onclick="graphAdd('input')">+ Add input</button></div>`}</div></div>
    ${a?.errors.length?`<details class="graph-errors" open><summary>${a.errors.length} validation message${a.errors.length===1?"":"s"}</summary><ul>${a.errors.slice(0,20).map(e=>`<li>${e.node?escapeHTML(graphNode(e.node)?.label||ops[graphNode(e.node)?.kind]?.label||e.node)+": ":""}${escapeHTML(e.message)}</li>`).join("")}</ul></details>`:""}
    <p class="graph-foot">Shape inference is static and excludes batch; supported operators are declarative. No weights are created. A board encoder converts a chess position into the input numbers. Training and connecting a playable engine are separate steps.</p>
    </section>
    <aside class="graph-inspector"><div class="graph-panel-head"><div><div class="eyebrow">INSPECTOR</div><h2>Configure</h2></div></div>
      <label class="graph-label" for="graph-name">Design name</label><input id="graph-name" type="text" maxlength="80" value="${escapeHTML(spec.name)}">
      ${n?`<article class="graph-inspect-node"><small>${escapeHTML(ops[n.kind]?.group||"")}</small><h3>${escapeHTML(ops[n.kind]?.label||n.kind)}</h3><p>${escapeHTML(ops[n.kind]?.description||"Unsupported operator")}</p><label class="graph-label" for="graph-node-name">Layer label</label><input id="graph-node-name" type="text" maxlength="80" value="${escapeHTML(n.label||"")}" placeholder="${escapeHTML(ops[n.kind]?.label||n.kind)}">
        ${Object.entries(graphFields(n)).map(([k,f])=>renderGraphField(n,k,f)).join("")}
        ${ops[n.kind]?.inputs!==0?`<h4>Inputs · ordered</h4><div class="graph-input-list">${n.inputs.map((id,i)=>`<div><span>${escapeHTML(graphNode(id)?.label||ops[graphNode(id)?.kind]?.label||id)} <small>${id}</small></span><button aria-label="Move input earlier" onclick="graphReorder('${n.id}',${i},-1)" ${i===0?"disabled":""}>↑</button><button aria-label="Move input later" onclick="graphReorder('${n.id}',${i},1)" ${i===n.inputs.length-1?"disabled":""}>↓</button><button aria-label="Remove input" onclick="graphDisconnect('${n.id}',${i})">×</button></div>`).join("")||'<p>No inputs connected.</p>'}</div><select id="graph-input-source"><option value="">Select upstream layer</option>${spec.nodes.filter(x=>x.id!==n.id&&!n.inputs.includes(x.id)).map(x=>`<option value="${x.id}">${escapeHTML(x.label||ops[x.kind]?.label||x.kind)} · ${x.id}</option>`).join("")}</select><button class="ghost graph-full" onclick="graphConnectTo(document.getElementById('graph-input-source').value,'${n.id}')">Connect selected source</button>`:""}
        <div class="graph-result"><strong>Output shape</strong><code>${a?.nodes[n.id]?.shape?.join(" × ")||"Unresolved"}</code><small>${a?.nodes[n.id]?graphNum(a.nodes[n.id].parameters)+" parameters":""}</small></div><button class="ghost graph-remove" onclick="graphRemove('${n.id}')">Remove layer</button>
      </article>`:"<p>Select a layer to inspect its settings.</p>"}
      <p class="err" role="status">${escapeHTML(state.graphError)}</p>
      ${state.graphSaved?`<p class="graph-saved">Saved ${state.graphSaved.status} revision ${state.graphSaved.revision}</p><a class="ghost graph-full" href="/api/graph/designs/${state.graphSaved.id}" download="chesslab-graph-${state.graphSaved.id}.json">Export graph JSON</a>`:""}
      <p class="graph-foot">Drafts may contain unresolved connections. Validated designs have compatible shapes, not proven playing strength.</p></aside>
    </div>
    <section class="graph-versions"><div class="graph-panel-head"><div><div class="eyebrow">DESIGN LIBRARY</div><h2>Saved graph revisions</h2></div></div><div class="studio-library-grid">${state.graphLibrary.map(r=>`<button class="studio-saved-card" onclick="graphOpen('${r.id}')"><small>${r.status.toUpperCase()} · revision ${r.revision}</small><strong>${escapeHTML(r.graph.name)}</strong><span>${r.graph.nodes.length} blocks · ${r.analysis.valid?graphNum(r.analysis.total_parameters)+" params":"draft"}</span><code>${r.analysis.sha256.slice(0,12)}</code></button>`).join("")||'<p class="quiet">Save your first graph to keep a versioned blueprint.</p>'}</div></section>
  </main>`;
  applyGraphScreen();
  document.getElementById("graph-template").onchange=e=>graphTemplate(e.target.value);
  let nameRecorded=false;
  const nameInput=document.getElementById("graph-name");
  nameInput.onfocus=()=>{nameRecorded=false;};
  nameInput.oninput=e=>{
    if(state.graphSpec.name===e.target.value)return;
    if(!nameRecorded){graphRecord("Rename design");nameRecorded=true;}
    state.graphSpec.name=e.target.value;state.graphSaved=null;
    for(const heading of app.querySelectorAll(".graph-center .graph-panel-head h2,.graph-screen-toolbar>div:first-child>strong"))heading.textContent=e.target.value;
    app.querySelector(".graph-saved")?.remove();app.querySelector(".graph-inspector a[download]")?.remove();
  };
  if(n)document.getElementById("graph-node-name").onchange=e=>{if(n.label===e.target.value)return;graphRecord("Rename layer");n.label=e.target.value;graphChanged();};
  graphRefreshHistoryControls();
  document.querySelectorAll("[data-add-kind]").forEach(b=>b.ondragstart=e=>e.dataTransfer.setData("text/plain",b.dataset.addKind));
  const canvas=document.getElementById("graph-canvas");
  bindGraphMovement(canvas);
  if(focusedLayer){Array.from(canvas.querySelectorAll("[data-graph-node]")).find(n=>n.dataset.graphNode===focusedLayer)?.querySelector(".graph-move-handle")?.focus({preventScroll:true});}
  const nextViewport=app.querySelector(".graph-viewport");if(nextViewport){graphSizeCanvas();nextViewport.scrollLeft=viewportX;nextViewport.scrollTop=viewportY;bindGraphViewport(nextViewport);}
  canvas.ondragover=e=>e.preventDefault();canvas.ondrop=e=>{e.preventDefault();const kind=e.dataTransfer.getData("text/plain");if(Object.hasOwn(ops,kind))graphAdd(kind);};
  graphResize=new ResizeObserver(()=>{graphSizeCanvas();graphDrawEdges();});graphResize.observe(canvas);if(nextViewport)graphResize.observe(nextViewport);
  requestAnimationFrame(graphDrawEdges);
}


// Visual training workflow and notebook editor. Notebooks are never executed by ChessLab.
let trainingCounter=0;
async function goTraining(useGraph=false){
  if(state.ws){alert("Leave the current game before designing a training workflow.");return;}
  stopBenchmarkPolling();stopDiagPolling();state.view="training";state.trainingTab="workflow";state.trainingError="";
  const requestedGraph=useGraph?graphCopy(state.graphSpec):null;
  renderTraining();
  try{
    const catalog=await api("/api/training/catalog");
    if(state.view!=="training")return;
    state.trainingCatalog=catalog;
    if(!state.trainingSpec){state.trainingSpec=graphCopy(catalog.presets[0].workflow);state.trainingSelected=state.trainingSpec.stages[0]?.id;}
    if(requestedGraph)state.trainingSpec.architecture={kind:"graph",channels:64,blocks:4,graph:requestedGraph};
    await validateTraining();
  }catch(e){state.trainingError=e.message;if(state.view==="training")renderTraining();}
}
window.goTraining=goTraining;
async function validateTraining(){
  if(!state.trainingSpec)return;
  const epoch=++state.trainingEpoch;state.trainingBusy=true;state.trainingError="";
  renderTraining();
  try{
    const result=await api("/api/training/validate",{method:"POST",body:JSON.stringify(state.trainingSpec)});
    if(state.view!=="training"||epoch!==state.trainingEpoch)return;
    state.trainingValidation=result;state.trainingBusy=false;renderTraining();
  }catch(e){if(epoch===state.trainingEpoch&&state.view==="training"){state.trainingError=e.message;state.trainingBusy=false;renderTraining();}}
}
function trainingChanged(){state.trainingValidation=null;return validateTraining();}
window.trainingTab=tab=>{state.trainingTab=tab;state.trainingError="";renderTraining();};
window.trainingPreset=id=>{
  if(state.trainingExporting)return;const template=state.trainingCatalog.presets.find(x=>x.id===id);if(!template)return;
  const architecture=state.trainingSpec.architecture;
  state.trainingSpec=graphCopy(template.workflow);state.trainingSpec.architecture=architecture;state.trainingSelected=state.trainingSpec.stages[0]?.id;trainingChanged();
};
window.trainingArchitecture=id=>{
  if(state.trainingExporting)return;
  const s=state.trainingSpec;
  if(id==="sonox"){s.architecture={kind:"sonox",channels:64,blocks:4,graph:null};}
  else if(id==="embedded")return;
  else{const record=state.trainingCatalog.graph_designs.find(x=>x.id===id);if(!record)return;s.architecture={kind:"graph",channels:64,blocks:4,graph:graphCopy(record.graph)};}
  trainingChanged();
};
window.trainingGlobal=(key,value)=>{if(state.trainingExporting)return;state.trainingSpec[key]=value;trainingChanged();};
window.trainingArchField=(key,value)=>{if(state.trainingExporting)return;state.trainingSpec.architecture[key]=value;trainingChanged();};
window.trainingAdd=kind=>{
  if(state.trainingExporting||!state.trainingCatalog.stages[kind]||state.trainingSpec.stages.length>=20)return;
  const p=Object.fromEntries(Object.entries(state.trainingCatalog.stages[kind].fields).map(([k,f])=>[k,f.default]));
  const id="stage"+Date.now().toString(36)+"_"+(++trainingCounter);
  state.trainingSpec.stages.push({id,kind,params:p});state.trainingSelected=id;trainingChanged();
};
window.trainingSelect=id=>{state.trainingSelected=id;renderTraining();};
window.trainingRemove=id=>{
  if(state.trainingExporting)return;
  state.trainingSpec.stages=state.trainingSpec.stages.filter(s=>s.id!==id);
  state.trainingSelected=state.trainingSpec.stages[0]?.id||null;trainingChanged();
};
window.trainingMove=(id,index)=>{
  if(state.trainingExporting)return;
  const list=state.trainingSpec.stages,old=list.findIndex(s=>s.id===id);
  if(old<0||index<0||index>=list.length||old===index)return;
  const [item]=list.splice(old,1);list.splice(index,0,item);state.trainingSelected=id;trainingChanged();
};
window.trainingSetting=(id,key,value)=>{
  if(state.trainingExporting)return;
  const s=state.trainingSpec.stages.find(x=>x.id===id);if(!s)return;
  if(key==="pgn_path"&&typeof value==="string"){
    value=value.trim();
    if(value.length>=2&&value[0]===value.at(-1)&&["'",'"'].includes(value[0]))value=value.slice(1,-1);
  }
  s.params[key]=value;trainingChanged();
};
function downloadNotebook(notebook,name){
  const file=(name||"chesslab-workflow").replace(/[^a-zA-Z0-9_-]/g,"_").slice(0,100)||"chesslab-workflow";
  const blob=new Blob([JSON.stringify(notebook,null,2)],{type:"application/x-ipynb+json"});
  const url=URL.createObjectURL(blob),link=document.createElement("a");
  link.href=url;link.download=file+".ipynb";document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
window.trainingExport=async()=>{
  if(state.trainingExporting||state.trainingBusy||!state.trainingValidation?.valid)return;
  state.trainingExporting=true;state.trainingError="";renderTraining();
  try{
    const notebook=await api("/api/training/notebook",{method:"POST",body:JSON.stringify(state.trainingSpec)});
    downloadNotebook(notebook,state.trainingSpec.name);
    state.trainingMessage="Notebook downloaded. Training remains disabled until you explicitly enable it inside Jupyter.";
  }catch(e){state.trainingError=e.message;}
  state.trainingExporting=false;if(state.view==="training")renderTraining();
};
function nbSource(cell){return Array.isArray(cell.source)?cell.source.join(""):typeof cell.source==="string"?cell.source:"";}
window.trainingImport=async file=>{
  if(!file||state.notebookImporting)return;
  state.trainingError="";state.notebookImporting=true;renderTraining();
  try{
    if(file.size>25*1024*1024)throw new Error("Notebook too large for this local editor (25 MiB limit). Save a copy with outputs cleared first.");
    const nb=JSON.parse(await file.text());
    if(nb.nbformat!==4||!Array.isArray(nb.cells)||nb.cells.length>1000||!nb.metadata||nb.cells.some(c=>!["code","markdown","raw"].includes(c.cell_type)||!(typeof c.source==="string"||Array.isArray(c.source))))throw new Error("Expected a valid Jupyter v4 notebook, at most 1000 cells.");
    state.notebook=nb;state.notebookName=file.name.replace(/\.ipynb$/i,"");state.notebookIndex=0;state.notebookImportEpoch++;
    state.trainingTab="notebook";
  }catch(e){state.trainingError=e.message;}
  state.notebookImporting=false;renderTraining();
};
window.notebookSelect=i=>{state.notebookIndex=i;renderTraining();};
window.notebookMove=(from,to)=>{
  const cells=state.notebook?.cells;
  if(!cells||from===to||from<0||to<0||from>=cells.length||to>=cells.length)return;
  const [cell]=cells.splice(from,1);cells.splice(to,0,cell);state.notebookIndex=to;renderTraining();
};
window.notebookDelete=i=>{
  if(!state.notebook?.cells[i]||!confirm("Remove this cell from the edited copy? The original file is unchanged."))return;
  state.notebook.cells.splice(i,1);state.notebookIndex=Math.max(0,Math.min(i,state.notebook.cells.length-1));renderTraining();
};
window.notebookAdd=()=>{
  if(!state.notebook)return;
  const cell={cell_type:"markdown",id:"cell-"+Date.now().toString(36),metadata:{},source:["# New note\n"]};
  state.notebook.cells.splice(state.notebookIndex+1,0,cell);
  state.notebookIndex=Math.min(state.notebookIndex+1,state.notebook.cells.length-1);renderTraining();
};
window.notebookEdit=(i,value)=>{
  const cell=state.notebook?.cells[i];if(!cell)return;
  if(nbSource(cell)===value)return;
  cell.source=value;
  if(cell.cell_type==="code"){cell.outputs=[];cell.execution_count=null;}
  const card=app.querySelector('[data-nb-index="'+i+'"]');
  if(card){card.querySelector(".training-stage-main strong").textContent=nbSource(cell).split("\n").find(t=>t.trim())?.slice(0,90)||"Empty cell";card.querySelector(".training-stage-main span").textContent=nbSource(cell).split("\n").length+" lines"+(cell.cell_type==="code"?" · "+(cell.outputs?.length||0)+" outputs preserved":"");}
};
window.notebookDownload=()=>{if(state.notebook)downloadNotebook(state.notebook,state.notebookName+"-edited");};
window.notebookWorkflow=async()=>{
  const spec=state.notebook?.metadata?.chesslab_training?.workflow;
  if(!spec||state.notebookImporting)return;
  try{
    const result=await api("/api/training/validate",{method:"POST",body:JSON.stringify(spec)});
    state.trainingSpec=graphCopy(spec);state.trainingSelected=spec.stages[0]?.id||null;state.trainingTab="workflow";state.trainingValidation=result;state.trainingError="";
    state.trainingMessage="Imported the managed workflow as a new design. The original notebook and custom code remain separately available in Notebook editor.";
    renderTraining();
  }catch(e){state.trainingError="Managed workflow cannot be imported: "+e.message;renderTraining();}
};
const trainingChoiceLabel={adamw:"AdamW (adaptive learning rates)",sgd:"SGD (stochastic gradient descent)"};
function trainingField(stage,key,field){
  const value=stage.params[key]??field.default;
  const handler=`trainingSetting('${stage.id}','${key}',`;
  if(field.type==="select")return `<div class="graph-field"><label for="train-${key}">${escapeHTML(field.label)}</label><select id="train-${key}" onchange="${handler}this.value)">${field.options.map(o=>`<option value="${escapeHTML(o)}" ${value===o?"selected":""}>${escapeHTML(trainingChoiceLabel[o]||o)}</option>`).join("")}</select></div>`;
  const numeric=field.type==="number";
  return `<div class="graph-field"><label for="train-${key}">${escapeHTML(field.label)}</label><input id="train-${key}" type="${numeric?"number":"text"}" ${numeric?`min="${field.min}" max="${field.max}" step="${field.step}"`:`maxlength="${field.max}"`} value="${escapeHTML(value)}" onchange="${handler}${numeric?"Number(this.value)":"this.value"})"></div>`;
}
function renderTrainingNotebook(){
  const nb=state.notebook,index=state.notebookIndex,c=nb?.cells[index];
  return `<section class="training-import"><div><div class="eyebrow">LOCAL NOTEBOOK EDITOR</div><h2>Open an existing training notebook.</h2><p>Files stay in your browser. Reorder cells visually, add notes, remove cells, or edit their source; metadata and unmodified outputs are preserved. Arbitrary Python is not executed or automatically converted into a reliable training graph.</p></div><label class="training-file">Choose .ipynb<input type="file" accept=".ipynb,application/json" onchange="trainingImport(this.files[0])" ${state.notebookImporting?"disabled":""}></label></section>
    ${state.notebookImporting?`<p role="status" class="training-note">Reading the selected notebook. Please wait…</p>`:nb?`<div class="training-workspace notebook-workspace" data-import-epoch="${state.notebookImportEpoch}"><section class="training-flow"><div class="graph-panel-head"><div><div class="eyebrow">NOTEBOOK CELL FLOW</div><h2>${escapeHTML(state.notebookName)}</h2></div><div class="training-links"><button class="ghost" onclick="notebookAdd()">+ Markdown</button><button class="primary" id="notebook-download" onclick="notebookDownload()">Download edited .ipynb</button></div></div>
    ${nb.metadata?.chesslab_training?.workflow?`<div class="training-note"><strong>ChessLab-managed workflow detected.</strong> Extract its editable stage settings to generate a new notebook. Your imported cells and custom code stay available here; the new generation does not silently merge custom changes. <button class="ghost" onclick="notebookWorkflow()">Open workflow</button></div>`:""}
    <div class="notebook-cells">${nb.cells.map((cell,i)=>`<article draggable="true" data-nb-index="${i}" class="training-stage ${i===index?"training-selected":""}"><button class="training-stage-main" onclick="notebookSelect(${i})"><small>CELL ${i+1} · ${escapeHTML(cell.cell_type.toUpperCase())}</small><strong>${escapeHTML(nbSource(cell).split("\n").find(t=>t.trim())?.slice(0,90)||"Empty cell")}</strong><span>${nbSource(cell).split("\n").length} lines ${cell.cell_type==="code"?" · "+(cell.outputs?.length||0)+" outputs preserved":""}</span></button><div class="training-stage-controls"><button title="Move earlier" onclick="notebookMove(${i},${i-1})" ${i===0?"disabled":""}>↑</button><button title="Move later" onclick="notebookMove(${i},${i+1})" ${i===nb.cells.length-1?"disabled":""}>↓</button></div></article>`).join("")||"<p>No cells in this notebook.</p>"}</div></section>
    <aside class="training-inspector"><div class="eyebrow">CELL INSPECTOR</div><h2>${c?"Edit cell "+(index+1):"Select cell"}</h2>${c?`<label class="graph-label" for="nb-source">${escapeHTML(c.cell_type.toUpperCase())} SOURCE</label><textarea id="nb-source" spellcheck="false" onchange="notebookEdit(${index},this.value)">${escapeHTML(nbSource(c))}</textarea><p class="graph-foot">Changing a code cell clears its old output and execution count so stale results are not presented as current. Unmodified cells retain their metadata and outputs.</p><button class="ghost graph-remove" onclick="notebookDelete(${index})">Remove this cell</button>`:""}</aside></div>`:""}
  `;
}
function renderTraining(){
  if(state.view!=="training")return;
  const s=state.trainingSpec,catalog=state.trainingCatalog,a=state.trainingValidation;
  if(!s||!catalog){app.innerHTML=nav()+'<main class="research-shell"><h1>Training Workflow</h1><p class="quiet">'+escapeHTML(state.trainingError||"Loading the workflow builder…")+'</p></main>';return;}
  const selected=s.stages.find(x=>x.id===state.trainingSelected);
  const fields=selected?catalog.stages[selected.kind]?.fields||{}:{};
  const arch=s.architecture,valid=a?.valid===true;
  const settingsOpen=app.querySelector(".training-settings-disclosure")?.open??!window.matchMedia?.("(max-width: 700px)").matches;
  app.innerHTML=nav()+`<main class="graph-shell studio-shell training-shell"><div class="graph-header"><div><div class="eyebrow">CHESSLAB / STAGE THREE · TRAINING DESIGN</div><h1>Training workflow</h1><p>Compose your training strategy visually, then export a portable Jupyter notebook to run yourself. ChessLab never starts training here.</p></div><span class="studio-badge"><span>●</span> EXPORT ONLY <small>No training running</small></span></div>
  <div class="training-tabs"><button class="${state.trainingTab==="workflow"?"active":""}" onclick="trainingTab('workflow')">Training workflow</button><button class="${state.trainingTab==="notebook"?"active":""}" onclick="trainingTab('notebook')">Import / edit notebook</button></div>
  ${state.trainingTab==="notebook"?renderTrainingNotebook():`
  ${trainingDatasetPanel(s)}${trainingHubPanel(s)}${trainingArchivePanel(s)}<details class="training-settings-disclosure" ${settingsOpen?"open":""}><summary><span>Workflow settings</span><small>${escapeHTML(s.name)} · ${arch.kind==="sonox"?"SONOX network":"Custom graph"}</small></summary><section class="training-setup"><div class="graph-field"><label>Workflow name</label><input type="text" maxlength="80" value="${escapeHTML(s.name)}" onchange="trainingGlobal('name',this.value)"></div><div class="graph-field"><label>Starting workflow</label><select id="training-preset" onchange="trainingPreset(this.value)"><option value="" selected disabled>Choose a preset</option>${catalog.presets.map(p=>`<option value="${p.id}">${escapeHTML(p.label)}</option>`).join("")}</select></div><div class="graph-field"><label>Architecture</label><select id="training-architecture" onchange="trainingArchitecture(this.value)"><option value="sonox" ${arch.kind==="sonox"?"selected":""}>SONOX network (fixed design)</option>${arch.kind==="graph"?`<option value="embedded" selected>${escapeHTML(arch.graph?.name||"Current graph")}</option>`:""}${catalog.graph_designs.filter(g=>g.status==="validated").map(g=>`<option value="${g.id}">${escapeHTML(g.graph.name)} · rev ${g.revision}</option>`).join("")}</select></div>
    ${arch.kind==="sonox"?`<div class="graph-field"><label>Channels (multiple of 16)</label><input type="number" min="16" max="256" step="16" value="${arch.channels}" onchange="trainingArchField('channels',Number(this.value))"></div><div class="graph-field"><label>Residual blocks</label><input type="number" min="0" max="24" value="${arch.blocks}" onchange="trainingArchField('blocks',Number(this.value))"></div>`:`<div class="training-note"><strong>Custom graph selected</strong><p>Training export currently requires one 19 × 8 × 8 input, 4,672 raw policy logits and an optional scalar value head (required for MCTS). Other valid architecture designs stay available in Studio.</p></div>`}
    <div class="graph-field"><label>Device in your notebook</label><select onchange="trainingGlobal('device',this.value)">${["auto","cpu","cuda"].map(v=>`<option value="${v}" ${s.device===v?"selected":""}>${{auto:"Automatic (GPU if available)",cpu:"CPU",cuda:"NVIDIA GPU (CUDA)"}[v]}</option>`).join("")}</select></div><div class="graph-field"><label>Random seed</label><input type="number" min="0" max="2147483647" value="${s.seed}" onchange="trainingGlobal('seed',Number(this.value))"></div><div class="graph-field"><label>Checkpoint path (optional; on your training machine)</label><input type="text" maxlength="300" value="${escapeHTML(s.start_checkpoint)}" onchange="trainingGlobal('start_checkpoint',this.value)"></div><div class="graph-field"><label>Output directory on your training machine</label><input type="text" maxlength="300" value="${escapeHTML(s.output_dir)}" onchange="trainingGlobal('output_dir',this.value)"></div>
  </section></details>
  <div class="training-workspace"><aside class="training-palette"><div class="eyebrow">STAGE LIBRARY</div><h2>Add learning stages</h2>${Object.entries(catalog.stages).map(([k,t])=>`<button class="training-add" draggable="true" data-training-kind="${k}" onclick="trainingAdd('${k}')"><strong>＋ ${escapeHTML(t.label)}</strong><small>${escapeHTML(t.description)}</small></button>`).join("")}<p class="graph-foot">Arrange stages in the order they should run. Initialization and final checkpoint are included in the export.</p></aside>
    <section class="training-flow"><div class="graph-panel-head"><div><div class="eyebrow">EDITABLE TRAINING FLOW</div><h2>Pipeline</h2></div><span class="studio-pill">${s.stages.length} stages</span></div><div class="training-stage locked"><div class="training-stage-main"><small>START / INITIALIZATION</small><strong>${s.start_checkpoint?"Load trusted local checkpoint":"Initialize random model"}</strong><span>${arch.kind==="sonox"?"SONOX-compatible network":escapeHTML(arch.graph?.name||"Custom graph")}</span></div></div>
    <div class="training-stage-list" id="training-stage-list">${s.stages.map((st,i)=>`<div class="training-arrow" aria-hidden="true">↓</div><article draggable="true" data-training-id="${st.id}" class="training-stage ${st.id===state.trainingSelected?"training-selected":""}"><button class="training-stage-main" onclick="trainingSelect('${st.id}')"><small>STAGE ${String(i+1).padStart(2,"0")}</small><strong>${escapeHTML(catalog.stages[st.kind]?.label||st.kind)}</strong><span>${escapeHTML(catalog.stages[st.kind]?.description||"")}</span>${st.dataset_binding?`<small class="dataset-linked-chip">Prepared dataset linked</small>`:st.hub_source?`<small class="dataset-linked-chip">Public dataset stream linked</small>`:st.archive_source?`<small class="dataset-linked-chip">Direct file stream linked</small>`:""}</button><div class="training-stage-controls"><button title="Move earlier" onclick="trainingMove('${st.id}',${i-1})" ${i===0?"disabled":""}>↑</button><button title="Move later" onclick="trainingMove('${st.id}',${i+1})" ${i===s.stages.length-1?"disabled":""}>↓</button></div></article>`).join("")}</div>
    <div class="training-arrow">↓</div><div class="training-stage locked"><div class="training-stage-main"><small>END / OUTPUT</small><strong>Save final checkpoint &amp; metrics</strong><span>Notebook output directory</span></div></div>
    <p class="graph-foot">Drag stages to reorder them or use the arrow controls. The sequence is the execution order in the exported notebook.</p></section>
    <aside class="training-inspector"><div class="eyebrow">STAGE INSPECTOR</div><h2>${selected?escapeHTML(catalog.stages[selected.kind]?.label||selected.kind):"Select a stage"}</h2>
    ${selected?`<p>${escapeHTML(catalog.stages[selected.kind]?.description||"")}</p>${trainingBoundDataset(selected)}${Object.entries(fields).filter(([k])=>!((selected.hub_source||selected.archive_source)&&k==="pgn_path")).map(([k,f])=>trainingField(selected,k,f)).join("")}<button class="ghost graph-remove" onclick="trainingRemove('${selected.id}')">Remove stage</button>`:"<p>Choose any stage to edit its settings.</p>"}
    <div class="training-validation"><div class="eyebrow">NOTEBOOK VALIDATION</div><strong id="training-valid" class="${valid?"graph-valid-text":"graph-warning-text"}">${state.trainingBusy?"Checking…":valid?"Ready to export":"Resolve settings"}</strong>${a?.errors.length?`<ul>${a.errors.map(e=>`<li>${escapeHTML(e)}</li>`).join("")}</ul>`:""}${a?.warnings.length?`<details><summary>Notes &amp; limitations</summary><ul>${a.warnings.map(e=>`<li>${escapeHTML(e)}</li>`).join("")}</ul></details>`:""}</div>
    <button id="training-export" class="primary graph-full" onclick="trainingExport()" ${state.trainingBusy||state.trainingExporting||!valid?"disabled":""}>${state.trainingExporting?"Generating…":"Download training .ipynb"}</button><p class="graph-foot">Portable reference implementation, disabled by default. Set RUN_TRAINING=True deliberately in Jupyter after reviewing settings. Training Studio stores no dataset or checkpoint files.</p></aside></div>`}
  <p class="err" role="status">${escapeHTML(state.trainingError)}</p><p class="graph-saved" role="status">${escapeHTML(state.trainingMessage||"")}</p></main>`;
  document.querySelectorAll("[data-training-kind]").forEach(el=>el.ondragstart=e=>e.dataTransfer.setData("text/plain","kind:"+el.dataset.trainingKind));
  document.querySelectorAll("[data-training-id]").forEach(el=>{
    el.ondragstart=e=>e.dataTransfer.setData("text/plain","stage:"+el.dataset.trainingId);
    el.ondragover=e=>e.preventDefault();
    el.ondrop=e=>{e.preventDefault();e.stopPropagation();const data=e.dataTransfer.getData("text/plain");if(data.startsWith("stage:"))trainingMove(data.slice(6),state.trainingSpec.stages.findIndex(st=>st.id===el.dataset.trainingId));else if(data.startsWith("kind:"))trainingAdd(data.slice(5));};
  });
  const list=document.getElementById("training-stage-list");
  if(list){list.ondragover=e=>e.preventDefault();list.ondrop=e=>{e.preventDefault();const data=e.dataTransfer.getData("text/plain");if(data.startsWith("kind:"))trainingAdd(data.slice(5));};}
  document.querySelectorAll("[data-nb-index]").forEach(el=>{
    el.ondragstart=e=>e.dataTransfer.setData("text/plain","cell:"+el.dataset.nbIndex);
    el.ondragover=e=>e.preventDefault();el.ondrop=e=>{e.preventDefault();const data=e.dataTransfer.getData("text/plain");if(data.startsWith("cell:"))notebookMove(Number(data.slice(5)),Number(el.dataset.nbIndex));};
  });
}

loadMeta().then(render).catch((e) => {
  app.innerHTML = `<div class="setup"><h1>Cannot reach API</h1><p>${escapeHTML(e.message)}</p></div>`;
});

function goDatasets(){
  if(state.ws){alert("Leave the current game before opening the dataset workspace.");return;}
  stopBenchmarkPolling();stopDiagPolling();
  state.view="datasets";renderDatasets();
}
window.goDatasets=goDatasets;
const DATASET_MAX_BYTES=512*1024;
const datasetReasons={
  partial_sample_tail:"Incomplete game at the sample boundary",parse_error:"Could not parse legal moves",too_long:"Exceeds the 1,000 half-move limit",
  unfinished_or_missing_result:"Missing or unfinished game result",conflicting_result:"Conflicting recorded result",nonstandard_start:"Non-standard starting position or variant",
  no_legal_moves:"No usable moves",duplicate_result_conflict:"Identical moves with contradictory results",outcome_filter:"Outcome not selected",
  length_filter:"Outside the selected length",missing_rating:"One or both player ratings missing",rating_filter:"Outside the selected rating range",duplicate_game:"Duplicate move sequence"
};
const datasetOutcome={"1-0":"White wins","0-1":"Black wins","1/2-1/2":"Draws"};
function datasetBytes(n){return n<1024?n+" B":n<1024*1024?(n/1024).toFixed(1)+" KiB":(n/(1024*1024)).toFixed(1)+" MiB";}
function datasetField(key,value){
  state.datasetSettings[key]=Number(value);state.datasetResult=null;state.hubPreviewMeta=null;state.archivePreviewMeta=null;state.datasetError="";
  document.querySelector(".dataset-controls [role=alert]")?.remove();const output=document.getElementById("dataset-output");if(output)output.innerHTML=datasetEmpty();
}
window.datasetField=datasetField;
window.datasetOutcomeChange=(key,checked)=>{
  const out=state.datasetSettings.outcomes;
  state.datasetSettings.outcomes=checked?[...new Set([...out,key])]:out.filter(x=>x!==key);
  state.datasetResult=null;state.hubPreviewMeta=null;state.archivePreviewMeta=null;state.datasetError="";
  document.querySelector(".dataset-controls [role=alert]")?.remove();const output=document.getElementById("dataset-output");if(output)output.innerHTML=datasetEmpty();
};
window.datasetFileChange=file=>{
  ++state.datasetEpoch;state.datasetFile=file||null;state.datasetResult=null;state.hubPreviewMeta=null;state.archivePreviewMeta=null;state.datasetError="";state.datasetBusy=false;renderDatasets();
};
window.datasetInspect=async()=>{
  const file=state.datasetFile;if(!file||state.datasetBusy)return;
  const epoch=++state.datasetEpoch,settings=JSON.parse(JSON.stringify(state.datasetSettings));
  state.datasetBusy=true;state.datasetResult=null;state.hubPreviewMeta=null;state.archivePreviewMeta=null;state.datasetError="";renderDatasets();
  try{
    if(!file.name.toLowerCase().endsWith(".pgn"))throw new Error("Choose an uncompressed .pgn file.");
    if(!file.size)throw new Error("This file is empty. Choose a PGN containing recorded games.");
    const bytes=new Uint8Array(await file.slice(0,DATASET_MAX_BYTES).arrayBuffer());
    let binary="";for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
    const result=await api("/api/datasets/inspect",{method:"POST",body:JSON.stringify({...settings,filename:file.name,source_bytes:file.size,sample:btoa(binary)})});
    if(epoch!==state.datasetEpoch)return;
    state.datasetResult=result;
  }catch(e){if(epoch===state.datasetEpoch)state.datasetError=e.message;}
  finally{if(epoch===state.datasetEpoch){state.datasetBusy=false;if(state.view==="datasets"){renderDatasets();const title=document.getElementById("dataset-result-title");if(title){title.focus({preventScroll:true});title.scrollIntoView({block:"nearest"});}}}}
};
function datasetExport(kind){
  const d=state.datasetResult;if(!d||!d.eligible)return;
  const names={clean:"chesslab-cleaned.pgn",train:"chesslab-train.pgn",validation:"chesslab-validation.pgn",manifest:"chesslab-dataset-manifest.json"};
  if(!(kind in names))return;
  const data=kind==="manifest"?JSON.stringify(Object.fromEntries(Object.entries(d).filter(([k])=>k!=="exports")),null,2):d.exports[kind];
  if(!data)return;
  const blob=new Blob([data],{type:kind==="manifest"?"application/json":"application/x-chess-pgn"});
  const url=URL.createObjectURL(blob),link=document.createElement("a");link.href=url;link.download=names[kind];
  document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
window.datasetExport=datasetExport;
function datasetEmpty(){
  if(state.datasetBusy)return '<div class="dataset-empty"><div class="status-dot"></div><h2>Inspecting recorded games…</h2><p>Checking the local sample, not running a model.</p></div>';
  if(state.datasetMode==="hub")return hubEmpty();
  if(state.datasetMode==="archive")return archiveExplainer();
  return '<div class="dataset-empty"><div class="dataset-emblem" aria-hidden="true">PGN</div><h2>Start with your game data.</h2><p>Select a file, set your filters and inspect the sample. You will see real game counts, exclusions and the training / validation split before exporting.</p></div>';
}
function datasetResults(){
  const d=state.datasetResult;if(!d)return datasetEmpty();
  const train=d.split.train,valid=d.split.validation,eligible=d.eligible,positions=train.positions+valid.positions;
  const trainWidth=eligible?100*train.games/eligible:0;
  const limited=d.source.prefix_only||d.source.game_limit_reached;
  const warning=!eligible?"No eligible games. Adjust filters or choose another file.":!train.games?"No training games in this split. Change the seed or use more data.":d.settings.validation_percent&&!valid.games?"No validation games in this split. Change the seed or use more data.":"";
  return `<section class="dataset-panel dataset-results"><div class="section-heading"><div><div class="eyebrow">INSPECTION COMPLETE</div><h2 id="dataset-result-title" tabindex="-1">${eligible} usable game${eligible===1?"":"s"}</h2><p class="quiet">${escapeHTML(d.source.repository||d.source.filename)} · ${datasetBytes(d.source.sample_bytes)} inspected</p></div><span class="status-pill ${limited?"muted":"good"}">${d.source.remote_archive_preview?"Archive sample":d.source.remote_preview?"API sample":limited?"Sample only":"File inspected"}</span></div>
  ${d.source.remote_archive_preview?archivePreviewNotice():d.source.remote_preview?hubPreviewNotice():limited?'<p class="dataset-notice">Only a bounded beginning of the file was inspected (up to 512 KiB / 250 games). These counts describe the sample, not the full dataset. Export contains only these selected games.</p>':""}
  <div class="dataset-metrics"><article><small>Games inspected</small><strong>${d.inspected}</strong></article><article><small>Games retained</small><strong>${eligible}</strong></article><article><small>Games excluded</small><strong>${d.excluded}</strong></article><article><small>Move positions</small><strong>${positions.toLocaleString()}</strong></article></div>
  <div class="dataset-detail-grid"><article><h3>Game outcomes</h3>${Object.entries(datasetOutcome).map(([key,label])=>`<div class="dataset-bar-row"><span>${label}</span><b>${d.outcomes[key]}</b><div class="dataset-track"><i style="width:${eligible?100*d.outcomes[key]/eligible:0}%"></i></div></div>`).join("")}</article>
  <article><h3>${(d.source.remote_preview||d.source.remote_archive_preview)?"Cleaned sample split":"Training and validation"}</h3><div class="dataset-split-bar" aria-label="Training ${train.games} games; validation ${valid.games} games"><i style="width:${trainWidth}%"></i><i style="width:${eligible?100-trainWidth:0}%"></i></div><dl><div><dt>Training</dt><dd>${train.games} game${train.games===1?"":"s"} · ${train.positions} position${train.positions===1?"":"s"}</dd></div><div><dt>Validation</dt><dd>${valid.games} game${valid.games===1?"":"s"} · ${valid.positions} position${valid.positions===1?"":"s"}</dd></div></dl><p class="quiet">Entire games stay together. Exact duplicate move sequences cannot cross the split. Identical positions from different games can still overlap.</p></article></div>
  ${warning?`<p role="status" class="dataset-notice">${warning}</p>`:""}
  <section class="dataset-exclusions"><h3>Why games were excluded</h3>${Object.keys(d.exclusions).length?Object.entries(d.exclusions).map(([key,count])=>`<div><span>${escapeHTML(datasetReasons[key]||key)}</span><b>${count}</b></div>`).join(""):'<p class="quiet">No exclusions in this inspected sample.</p>'}</section>
  ${eligible?`<section class="dataset-export"><div><div class="eyebrow">READY TO EXPORT</div><h3>Prepare your training files</h3><p class="quiet">Downloads include only the retained legal mainline, result and available player ratings. Names, comments and alternative moves are removed. Your original file stays unchanged.</p></div><div class="dataset-buttons"><button class="primary" id="dataset-clean" onclick="datasetExport('clean')">Download cleaned PGN</button><button class="ghost" onclick="datasetExport('train')" ${train.games?"":"disabled"}>Training PGN</button><button class="ghost" onclick="datasetExport('validation')" ${valid.games?"":"disabled"}>Validation PGN</button><button class="ghost" onclick="datasetExport('manifest')">Inspection report (.json)</button></div><p class="quiet">For the supervised stage in Training, use <code>chesslab-cleaned.pgn</code> in your notebook directory, seed <b>${d.settings.seed}</b>, validation <b>${d.settings.validation_percent}%</b> and a position limit at least ${Math.max(10,positions).toLocaleString()} to reproduce this split. Training stays disabled in ChessLab.</p><button class="ghost" id="dataset-link" onclick="datasetPrepareTraining()" ${datasetLinkReady(d)?"":"disabled"}>${(d.source.remote_preview||d.source.remote_archive_preview)?"Download &amp; link cleaned sample →":"Download &amp; link to training →"}</button>${datasetLinkReady(d)?"":`<p class="quiet">A usable training split, a nonempty requested validation split and at most 200,000 positions are needed to link this dataset.</p>`}</section>`:""}
  <details class="dataset-provenance"><summary>Technical details &amp; fingerprints</summary><p>Parser: ${escapeHTML(d.parser)}. Outcome labels come from the PGN; this does not verify who actually won games ended by resignation or agreement.</p><p>SHA-256 of inspected bytes:</p><code>${escapeHTML(d.source.sample_sha256)}</code><p>SHA-256 of cleaned export:</p><code>${escapeHTML(d.clean_sha256)}</code></details></section>`;
}
function renderDatasets(){
  if(state.datasetMode==="hub"){renderHubDatasets();return;}
  if(state.datasetMode==="archive"){renderArchiveDatasets();return;}
  const f=state.datasetFile,s=state.datasetSettings,disabled=state.datasetBusy?"disabled":"";
  const field=(key,label,min,max)=>`<label class="graph-field"><span>${label}</span><input type="number" min="${min}" max="${max}" value="${s[key]}" ${disabled} onchange="datasetField('${key}',this.value)"></label>`;
  app.innerHTML=nav()+`<main class="research-shell dataset-shell"><div class="graph-header"><div><div class="eyebrow">CHESSLAB / DATA PREPARATION</div><h1>Dataset workspace</h1><p>Inspect recorded chess games, clean a sample, and create reproducible training and validation files. Nothing is trained or uploaded to an external service.</p></div><span class="studio-badge">LOCAL FILES<small>Original stays unchanged</small></span></div>${datasetTabs()}
  <div class="dataset-grid"><section class="dataset-panel dataset-controls"><div class="eyebrow">01 / SOURCE &amp; FILTERS</div><h2>Choose your games</h2><p class="quiet">Use an uncompressed UTF-8 PGN (Portable Game Notation) file. For large collections, only the first 512 KiB and up to 250 games are inspected.</p>
  <label class="dataset-file"><strong>${f?"Change PGN file":"Choose PGN file"}</strong><span class="dataset-file-action" aria-hidden="true">${f?"Browse for another file":"Browse files"}</span><input id="dataset-file" type="file" accept=".pgn" aria-label="${f?"Change PGN file":"Choose PGN file"}" ${disabled} onchange="datasetFileChange(this.files[0])"><small>${f?escapeHTML(f.name)+" · "+datasetBytes(f.size):"No file selected"}</small></label>
  <h3>Game filters</h3><p class="quiet">The rating range applies to both players (Elo). Games without ratings are excluded only when the range is narrowed. Count each White or Black move as one.</p>
  <div class="dataset-fields">${field("min_rating","Minimum rating",0,4000)}${field("max_rating","Maximum rating",0,4000)}${field("min_plies","Minimum game moves",1,1000)}${field("max_plies","Maximum game moves",1,1000)}</div>
  <fieldset class="dataset-outcomes"><legend>Keep game outcomes</legend>${Object.entries(datasetOutcome).map(([key,label])=>`<label><input type="checkbox" ${s.outcomes.includes(key)?"checked":""} ${disabled} onchange="datasetOutcomeChange('${key}',this.checked)">${label}</label>`).join("")}</fieldset>
  <h3>Reproducible split</h3><div class="dataset-fields">${field("validation_percent","Validation games (%)",0,50)}${field("seed","Random seed",0,2147483647)}</div><p class="quiet">Validation games are kept aside to measure model performance. The same cleaned games and random seed produce the same assignment.</p>
  <button id="dataset-inspect" class="primary" ${!f||state.datasetBusy?"disabled":""} onclick="datasetInspect()">${state.datasetBusy?"Inspecting…":"Inspect game sample"}</button>
  ${state.datasetError?`<p class="dataset-notice" role="alert">${escapeHTML(state.datasetError)}</p>`:""}<p class="graph-foot">Local sample is held in memory only. No model training or changes to the source file.</p></section>
  <div id="dataset-output" aria-label="Inspection results">${datasetResults()}</div></div></main>`;
}

function datasetLinkReady(d){
  return !!(d?.eligible&&d.split.train.games&&(!d.settings.validation_percent||d.split.validation.games)&&
    d.split.train.positions+d.split.validation.positions<=200000&&d.settings.seed<=2147483647);
}
function datasetBindingFromResult(d){
  return {schema_version:1,source_filename:d.source.filename,source_sample_sha256:d.source.sample_sha256,
    cleaned_sha256:d.clean_sha256,cleaned_bytes:new TextEncoder().encode(d.exports.clean).length,
    sample_only:!!(d.source.prefix_only||d.source.game_limit_reached),split_seed:d.settings.seed,
    validation_percent:d.settings.validation_percent,train_games:d.split.train.games,validation_games:d.split.validation.games,
    train_positions:d.split.train.positions,validation_positions:d.split.validation.positions};
}
window.datasetPrepareTraining=async()=>{
  const d=state.datasetResult;if(!datasetLinkReady(d))return;
  state.pendingArchiveSource=null;state.pendingHubSource=null;state.pendingTrainingDataset=datasetBindingFromResult(d);
  const stages=state.trainingSpec?.stages||[];
  state.datasetTransferTarget=stages.find(st=>st.kind==="supervised")?.id||"";
  datasetExport("clean");
  await goTraining();
  focusTrainingDataset("training-dataset-review");
};
function trainingDatasetPanel(spec){
  const b=state.pendingTrainingDataset;if(!b)return "";
  const supervised=spec.stages.map((st,i)=>({st,i})).filter(({st})=>st.kind==="supervised");
  const target=supervised.find(({st})=>st.id===state.datasetTransferTarget)?.st.id||
    (state.datasetTransferTarget==="new"?"new":supervised[0]?.st.id||"new");
  state.datasetTransferTarget=target;
  const positions=b.train_positions+b.validation_positions;
  const disabled=target==="new"&&spec.stages.length>=20||state.trainingBusy||state.trainingExporting;
  return `<section class="training-dataset-transfer" id="training-dataset-review" tabindex="-1"><div class="section-heading"><div><div class="eyebrow">DATA → TRAINING / REVIEW CONNECTION</div><h2>Link your prepared games</h2><p class="quiet">The cleaned PGN was requested for download. Review which stage uses it; nothing has changed in the workflow yet.</p></div><button class="ghost" onclick="trainingDatasetCancel()">Dismiss</button></div>
  <div class="training-dataset-summary"><div><small>Source ${b.sample_only?"(sample only)":"file"}</small><strong>${escapeHTML(b.source_filename)}</strong></div><div><small>Training / validation</small><strong>${b.train_games} / ${b.validation_games} games</strong></div><div><small>Position count</small><strong>${positions.toLocaleString()}</strong></div><div><small>Data split seed</small><strong>${b.split_seed}</strong></div></div>
  <div class="training-dataset-target"><label class="graph-field"><span>Choose supervised learning stage</span><select id="training-dataset-target" onchange="trainingDatasetTarget(this.value)" ${state.trainingBusy||state.trainingExporting?"disabled":""}>${supervised.map(({st,i})=>`<option value="${escapeHTML(st.id)}" ${target===st.id?"selected":""}>Stage ${i+1}: supervised learning${st.dataset_binding?" (replaces linked dataset)":""}</option>`).join("")}<option value="new" ${target==="new"?"selected":""} ${spec.stages.length>=20?"disabled":""}>Add supervised learning before current stages</option></select></label>
  <div class="training-dataset-change"><strong>Settings that will change</strong><p>PGN path: <code>chesslab-cleaned.pgn</code> · Position limit: ${Math.max(10,positions).toLocaleString()} · Validation: ${b.validation_percent}%.</p><p>Other stages, architecture, optimizer and model seed remain unchanged. The notebook verifies the downloaded file before training.</p></div></div>
  <button id="training-dataset-apply" class="primary" ${disabled?"disabled":""} onclick="trainingDatasetApply()">${target==="new"?"Add and link supervised stage":"Link to selected stage"}</button>
  ${target==="new"&&spec.stages.length>=20?'<p class="dataset-notice">Remove an unused stage before adding another.</p>':""}</section>`;
}
window.trainingDatasetTarget=id=>{state.datasetTransferTarget=id;renderTraining();};
window.trainingDatasetCancel=()=>{state.pendingTrainingDataset=null;state.datasetTransferTarget="";renderTraining();};
window.trainingDatasetApply=async()=>{
  const b=state.pendingTrainingDataset,s=state.trainingSpec;
  if(!b||!s||state.trainingBusy||state.trainingExporting)return;
  let stage=s.stages.find(st=>st.kind==="supervised"&&st.id===state.datasetTransferTarget);
  if(!stage){
    if(state.datasetTransferTarget!=="new"||s.stages.length>=20)return;
    const params=Object.fromEntries(Object.entries(state.trainingCatalog.stages.supervised.fields).map(([k,f])=>[k,f.default]));
    stage={id:"stage"+Date.now().toString(36)+"_"+(++trainingCounter),kind:"supervised",params};
    s.stages.unshift(stage);
  }
  delete stage.archive_source;delete stage.hub_source;stage.dataset_binding=graphCopy(b);
  stage.params={...stage.params,pgn_path:"chesslab-cleaned.pgn",max_positions:Math.max(10,b.train_positions+b.validation_positions),validation_percent:b.validation_percent};
  state.pendingTrainingDataset=null;state.datasetTransferTarget="";
  state.trainingSelected=stage.id;state.trainingMessage="Prepared dataset linked. Put the exact cleaned PGN next to your notebook (or edit the local path). No training has started.";
  await trainingChanged();
  if(state.trainingSelected===stage.id)focusTrainingDataset("training-dataset-bound");
};
function focusTrainingDataset(id){
  if(state.view!=="training"||state.trainingTab!=="workflow")return;
  const item=document.getElementById(id);if(item){item.focus({preventScroll:true});item.scrollIntoView({block:"start"});}
}
function trainingBoundDataset(stage){
  if(stage.archive_source)return trainingArchiveBound(stage);
  if(stage.hub_source)return trainingHubBound(stage);
  const b=stage.dataset_binding;
  if(!b)return stage.kind==="supervised"?'<div class="training-dataset-bound"><strong>Prepare recorded games first</strong><p>Use Data to clean and identify a reproducible set of games, or enter your local PGN path below.</p><button class="ghost" onclick="goDatasets()">Open Data workspace</button></div>':"";
  return `<div class="training-dataset-bound" id="training-dataset-bound" tabindex="-1"><div class="eyebrow">PREPARED DATASET LINKED</div><strong>${escapeHTML(b.source_filename)}</strong><p>${b.train_games} training game${b.train_games===1?"":"s"} · ${b.validation_games} validation game${b.validation_games===1?"":"s"} · ${(b.train_positions+b.validation_positions).toLocaleString()} positions.</p><p>Split seed: ${b.split_seed}. This is separate from the model seed. The exact downloaded PGN is checked inside the notebook before training.</p><details><summary>File fingerprint &amp; provenance</summary><code>${escapeHTML(b.cleaned_sha256)}</code><p>${b.sample_only?"Bounded source sample":"Inspected source file"} · ${datasetBytes(b.cleaned_bytes)} cleaned file.</p></details>
  <div class="training-dataset-actions"><button class="ghost" onclick="trainingDatasetRestore('${stage.id}')">Restore linked split settings</button><button class="ghost" onclick="trainingDatasetUnlink('${stage.id}')">Unlink dataset</button></div><p class="quiet">You can change the local PGN path. Changing the split requires unlinking or preparing a new dataset.</p></div>`;
}
window.trainingDatasetRestore=id=>{
  const stage=state.trainingSpec?.stages.find(st=>st.id===id),b=stage?.dataset_binding;
  if(!b||state.trainingExporting)return;
  stage.params.validation_percent=b.validation_percent;
  stage.params.max_positions=Math.max(10,b.train_positions+b.validation_positions);
  trainingChanged();
};
window.trainingDatasetUnlink=id=>{
  const stage=state.trainingSpec?.stages.find(st=>st.id===id);
  if(!stage?.dataset_binding||state.trainingExporting)return;
  delete stage.dataset_binding;
  state.trainingMessage="Dataset unlinked. Current learning settings are retained; the file fingerprint is no longer required.";
  trainingChanged();
};

function datasetTabs(){return `<div class="training-tabs dataset-tabs"><button class="${state.datasetMode==="local"?"active":""}" onclick="datasetModeChange('local')">Local PGN file</button><button class="${state.datasetMode==="hub"?"active":""}" onclick="datasetModeChange('hub')">Public dataset API</button><button class="${state.datasetMode==="archive"?"active":""}" onclick="datasetModeChange('archive')">Direct file link</button></div>`;}
window.datasetModeChange=mode=>{
  if(!["local","hub","archive"].includes(mode))return;
  ++state.datasetEpoch;state.datasetMode=mode;state.datasetResult=null;state.hubPreviewMeta=null;state.archivePreviewMeta=null;state.datasetError="";state.datasetBusy=false;renderDatasets();
};
function hubEmpty(){
  const m=state.hubPreviewMeta;
  if(m&&!m.converted_rows)return `<div class="dataset-panel"><div class="eyebrow">API SAMPLE</div><h2>No usable mapped rows</h2><p class="dataset-notice">${m.api_rows} rows returned, ${m.truncated_rows} truncated and ${m.skipped_rows} not convertible. Check the column mapping or link a supported stream directly.</p><p>Columns: ${escapeHTML(m.columns.join(", "))}</p></div>`;
  return '<div class="dataset-empty"><div class="dataset-emblem" aria-hidden="true">API</div><h2>Inspect remote chess data.</h2><p>Preview up to 100 public rows with Hugging Face’s dataset API. No archive or dataset is downloaded in full. Configure your notebook to stream from the source without uploading a local file.</p></div>';
}
function hubPreviewNotice(){
  const m=state.hubPreviewMeta;if(!m)return "";
  return `<p class="dataset-notice">Public API preview only: ${m.api_rows} rows returned, ${m.converted_rows} mapped to PGN, ${m.truncated_rows} truncated and ${m.skipped_rows} not convertible. ${m.byte_limit_reached?"The sample byte limit was reached. ":""}These results describe converted preview games, not the entire dataset or the notebook's streamed split. Preview uses the published default revision.</p>`;
}
function hubSpec(){
  const s=state.datasetSettings;
  return {...state.hubSettings,max_rows:Number(state.hubSettings.max_rows),split_seed:s.seed,validation_percent:s.validation_percent,min_rating:s.min_rating,max_rating:s.max_rating,min_plies:s.min_plies,max_plies:s.max_plies,outcomes:[...s.outcomes]};
}
window.hubMappingToggle=open=>{state.hubMappingOpen=open;};
window.hubField=(key,value)=>{
  state.hubSettings[key]=key==="max_rows"?Number(value):value;
  state.datasetResult=null;state.hubPreviewMeta=null;state.archivePreviewMeta=null;state.datasetError="";
  if(key==="layout"){state.hubMappingOpen=true;
    state.hubSettings.pgn_column=value==="moves"?"movetext":"text";renderDatasets();
  }else{
    document.querySelector(".dataset-controls [role=alert]")?.remove();
    const el=document.getElementById("dataset-output");if(el)el.innerHTML=datasetEmpty();
  }
};
function renderHubDatasets(){
  const h=state.hubSettings,s=state.datasetSettings,disabled=state.datasetBusy?"disabled":"";
  const field=(key,label)=>`<label class="graph-field"><span>${label}</span><input value="${escapeHTML(h[key])}" maxlength="${key==="repo"?255:128}" ${disabled} onchange="hubField('${key}',this.value)"></label>`;
  const num=(key,label,min,max)=>`<label class="graph-field"><span>${label}</span><input type="number" min="${min}" max="${max}" value="${s[key]}" ${disabled} onchange="datasetField('${key}',this.value)"></label>`;
  app.innerHTML=nav()+`<main class="research-shell dataset-shell"><div class="graph-header"><div><div class="eyebrow">CHESSLAB / REMOTE DATA PREPARATION</div><h1>Dataset workspace</h1><p>Preview public chess datasets by link or repository ID. Configure the training notebook to stream data directly without a local archive.</p></div><span class="studio-badge">PUBLIC DATA API<small>No full download</small></span></div>${datasetTabs()}
  <div class="dataset-grid"><section class="dataset-panel dataset-controls"><div class="eyebrow">01 / PUBLIC DATA SOURCE</div><h2>Connect a dataset</h2><p class="quiet">The public Lichess rated-games dataset on Hugging Face is selected by default. No sign-in, tokens or private data.</p>
  <div class="hub-source-fields">${field("repo","Dataset link or repository ID")}<div class="dataset-fields">${field("config","Dataset subset")}${field("split","Dataset split")}</div>${field("revision","Dataset version (main or commit ID)")}<p class="quiet">Main is the latest published default. An exact commit ID pins the version. API preview is available for the default version only.</p><details class="hub-mapping" ${state.hubMappingOpen?"open":""} ontoggle="hubMappingToggle(this.open)"><summary>Column mapping · advanced</summary><p class="quiet">The default settings match Lichess. Expand this to map PGN or move and result fields from a different dataset.</p><div class="hub-source-fields"><label class="graph-field"><span>How games are stored</span><select id="hub-layout" ${disabled} onchange="hubField('layout',this.value)"><option value="moves" ${h.layout==="moves"?"selected":""}>Moves and result in separate columns</option><option value="pgn" ${h.layout==="pgn"?"selected":""}>Complete PGN text in one column</option></select></label>
  ${field("pgn_column",h.layout==="moves"?"Moves column":"PGN text column")}${h.layout==="moves"?`${field("result_column","Result column")}<div class="dataset-fields">${field("white_rating_column","White rating column (optional)")}${field("black_rating_column","Black rating column (optional)")}</div>`:""}</div></details></div>
  <h3>Game filters</h3><p class="quiet">Ratings apply to both players. Count each move by either side as one.</p><div class="dataset-fields">${num("min_rating","Minimum rating",0,4000)}${num("max_rating","Maximum rating",0,4000)}${num("min_plies","Minimum game moves",1,1000)}${num("max_plies","Maximum game moves",1,1000)}</div>
  <fieldset class="dataset-outcomes"><legend>Keep game outcomes</legend>${Object.entries(datasetOutcome).map(([key,label])=>`<label><input type="checkbox" ${s.outcomes.includes(key)?"checked":""} ${disabled} onchange="datasetOutcomeChange('${key}',this.checked)">${label}</label>`).join("")}</fieldset>
  <h3>Streaming limits</h3><div class="hub-source-fields"><label class="graph-field"><span>Maximum rows to stream in the notebook</span><input type="number" min="1" max="100000" value="${h.max_rows}" ${disabled} onchange="hubField('max_rows',this.value)"></label></div><div class="dataset-fields">${num("validation_percent","Validation games (%)",0,50)}${num("seed","Data split seed",0,2147483647)}</div><p class="quiet">The notebook also respects its learning-stage position limit. Provider caching may read additional bytes. Preview uses the first 100 API rows, not the full training split.</p>
  <button id="hub-inspect" class="primary graph-full" ${disabled} onclick="hubInspect()">${state.datasetBusy?"Working…":"Preview API sample"}</button><button class="ghost graph-full" id="hub-link" ${disabled} onclick="hubPrepareTraining()">Use streamed source in training →</button>
  ${state.datasetError?`<p class="dataset-notice" role="alert">${escapeHTML(state.datasetError)}</p>`:""}<p class="graph-foot">Viewer preview is optional. Your notebook reads remote data only when you enable the connectivity probe or training. No repository scripts or tokens.</p></section><div id="dataset-output" aria-label="Inspection results">${datasetResults()}</div></div></main>`;
}
window.hubInspect=async()=>{
  if(state.datasetBusy)return;
  const epoch=++state.datasetEpoch;state.datasetBusy=true;state.datasetResult=null;state.hubPreviewMeta=null;state.archivePreviewMeta=null;state.datasetError="";renderDatasets();
  try{
    const r=await api("/api/datasets/hub-preview",{method:"POST",body:JSON.stringify(hubSpec())});
    if(epoch!==state.datasetEpoch)return;
    state.hubPreviewMeta=r.preview;state.datasetResult=r.inspection;
  }catch(e){if(epoch===state.datasetEpoch)state.datasetError=e.message;}
  finally{if(epoch===state.datasetEpoch){state.datasetBusy=false;if(state.view==="datasets"){renderDatasets();const title=document.getElementById("dataset-result-title");if(title){title.focus({preventScroll:true});title.scrollIntoView({block:"nearest"});}}}}
};
window.hubPrepareTraining=async()=>{
  if(state.datasetBusy)return;
  const epoch=++state.datasetEpoch;state.datasetBusy=true;state.datasetError="";renderDatasets();
  try{
    const source=await api("/api/datasets/hub-validate",{method:"POST",body:JSON.stringify(hubSpec())});
    if(epoch!==state.datasetEpoch)return;
    state.datasetBusy=false;if(state.view!=="datasets"||state.datasetMode!=="hub")return;state.pendingArchiveSource=null;state.pendingTrainingDataset=null;state.pendingHubSource=source;
    state.datasetTransferTarget=state.trainingSpec?.stages.find(st=>st.kind==="supervised")?.id||"";
    await goTraining();focusTrainingDataset("training-hub-review");
  }catch(e){if(epoch===state.datasetEpoch){state.datasetBusy=false;state.datasetError=e.message;if(state.view==="datasets")renderDatasets();}}
};
function trainingHubPanel(spec){
  const h=state.pendingHubSource;if(!h)return "";
  const supervised=spec.stages.map((st,i)=>({st,i})).filter(({st})=>st.kind==="supervised");
  const target=supervised.find(({st})=>st.id===state.datasetTransferTarget)?.st.id||(state.datasetTransferTarget==="new"?"new":supervised[0]?.st.id||"new");
  state.datasetTransferTarget=target;
  const disabled=target==="new"&&spec.stages.length>=20||state.trainingBusy||state.trainingExporting;
  return `<section class="training-dataset-transfer" id="training-hub-review" tabindex="-1"><div class="section-heading"><div><div class="eyebrow">DATA → TRAINING / PUBLIC STREAM</div><h2>Link the remote dataset</h2><p class="quiet">No full dataset download. Review which supervised stage will stream data in your own notebook. No workflow changes yet.</p></div><button class="ghost" onclick="trainingHubCancel()">Dismiss</button></div>
  <div class="training-dataset-summary"><div><small>Public repository</small><strong>${escapeHTML(h.repo)}</strong></div><div><small>Subset / split</small><strong>${escapeHTML(h.config)} / ${escapeHTML(h.split)}</strong></div><div><small>Maximum rows</small><strong>${h.max_rows.toLocaleString()}</strong></div><div><small>Data split seed</small><strong>${h.split_seed}</strong></div></div>
  <div class="training-dataset-target"><label class="graph-field"><span>Choose supervised learning stage</span><select id="training-hub-target" onchange="trainingDatasetTarget(this.value)">${supervised.map(({st,i})=>`<option value="${escapeHTML(st.id)}" ${target===st.id?"selected":""}>Stage ${i+1}: supervised learning${st.dataset_binding||st.hub_source?" (replace dataset source)":""}</option>`).join("")}<option value="new" ${target==="new"?"selected":""} ${spec.stages.length>=20?"disabled":""}>Add supervised learning before current stages</option></select></label>
  <div class="training-dataset-change"><strong>Settings that will change</strong><p>Remote source, validation ${h.validation_percent}% and data split seed. Existing position limit, architecture, optimizer and model seed stay unchanged.</p><p>Notebook requires optional Python package <code>datasets</code> and internet access. You can run a small no-training source probe in Jupyter; the viewer sample is not the full training split.</p></div></div>
  <button id="training-hub-apply" class="primary" ${disabled?"disabled":""} onclick="trainingHubApply()">${target==="new"?"Add and link a supervised stage":"Link streamed source to stage"}</button></section>`;
}
window.trainingHubCancel=()=>{state.pendingHubSource=null;state.datasetTransferTarget="";renderTraining();};
window.trainingHubApply=async()=>{
  const h=state.pendingHubSource,s=state.trainingSpec;if(!h||!s||state.trainingBusy||state.trainingExporting)return;
  let stage=s.stages.find(st=>st.kind==="supervised"&&st.id===state.datasetTransferTarget);
  if(!stage){
    if(state.datasetTransferTarget!=="new"||s.stages.length>=20)return;
    const params=Object.fromEntries(Object.entries(state.trainingCatalog.stages.supervised.fields).map(([k,f])=>[k,f.default]));
    stage={id:"stage"+Date.now().toString(36)+"_"+(++trainingCounter),kind:"supervised",params};s.stages.unshift(stage);
  }
  delete stage.archive_source;delete stage.dataset_binding;stage.hub_source=graphCopy(h);stage.params.validation_percent=h.validation_percent;
  state.pendingHubSource=null;state.datasetTransferTarget="";state.trainingSelected=stage.id;
  state.trainingMessage="Public dataset stream linked. The generated notebook loads rows only after you enable a probe or training; no full dataset was downloaded.";
  await trainingChanged();if(state.trainingSelected===stage.id)focusTrainingDataset("training-hub-bound");
};
function trainingHubBound(stage){
  const h=stage.hub_source;
  return `<div class="training-dataset-bound" id="training-hub-bound" tabindex="-1"><div class="eyebrow">PUBLIC DATASET STREAM LINKED</div><strong>${escapeHTML(h.repo)}</strong><p>${escapeHTML(h.config)} / ${escapeHTML(h.split)} · Revision: ${escapeHTML(h.revision)} · Up to ${h.max_rows.toLocaleString()} rows.</p><p>Data split seed: ${h.split_seed}. Validation: ${h.validation_percent}%. No local PGN needed. The notebook consumes up to the requested rows and positions after training is enabled; the provider library may buffer additional bytes.</p><p class="quiet">${h.revision==="main"?"Main may change; pin a repository commit for stable source identity. ":""}Requires public access and optional datasets package.</p>
  <div class="training-dataset-actions"><button class="ghost" onclick="trainingHubRestore('${stage.id}')">Restore source split settings</button><button class="ghost" onclick="trainingHubUnlink('${stage.id}')">Unlink stream</button></div></div>`;
}
window.trainingHubRestore=id=>{const st=state.trainingSpec?.stages.find(x=>x.id===id);if(!st?.hub_source||state.trainingExporting)return;st.params.validation_percent=st.hub_source.validation_percent;trainingChanged();};
window.trainingHubUnlink=id=>{const st=state.trainingSpec?.stages.find(x=>x.id===id);if(!st?.hub_source||state.trainingExporting)return;delete st.hub_source;state.trainingMessage="Remote source unlinked. Your original local PGN setting is available again.";trainingChanged();};

const archiveFormats={pgn:"Uncompressed PGN (.pgn)",gzip:"Gzip compressed PGN (.pgn.gz)",zstd:"Zstandard compressed PGN (.pgn.zst)",zip:"ZIP archive containing PGN (.zip)"};
function archiveFormatFromURL(url){
  const path=String(url).toLowerCase().split("?")[0].split("#")[0];
  return path.endsWith(".zip")?"zip":path.endsWith(".zst")?"zstd":path.endsWith(".gz")?"gzip":path.endsWith(".pgn")?"pgn":null;
}
window.archiveField=(key,value)=>{
  state.archiveSettings[key]=["max_games","network_mib","expanded_mib"].includes(key)?Number(value):value;
  state.datasetResult=null;state.archivePreviewMeta=null;state.datasetError="";
  if(key==="url"){
    const format=archiveFormatFromURL(value);
    if(format&&format!==state.archiveSettings.format){
      state.archiveSettings.format=format;if(format!=="zip")state.archiveSettings.zip_member="";renderDatasets();return;
    }
  }
  if(key==="format"){if(value!=="zip")state.archiveSettings.zip_member="";renderDatasets();return;}
  document.querySelector(".dataset-controls [role=alert]")?.remove();
  const supported=archiveSupported(state.archiveSettings);
  const preview=document.getElementById("archive-preview"),link=document.getElementById("archive-link"),out=document.getElementById("dataset-output");
  if(preview)preview.disabled=!supported;
  if(link)link.className=(supported?"ghost":"primary")+" graph-full";
  if(out)out.innerHTML=datasetEmpty();
};function archiveSupported(a){try{const u=new URL(a.url);return u.origin==="https://database.lichess.org"&&!u.username&&!u.password&&!u.search&&!u.hash&&/^\/(broadcast\/lichess_db_broadcast|standard\/lichess_db_standard_rated)_\d{4}-(0[1-9]|1[0-2])\.pgn\.(zip|zst)$/.test(u.pathname)&&archiveFormatFromURL(a.url)===a.format;}catch{return false;}}
window.archiveExample=()=>{state.archiveSettings.url="https://database.lichess.org/broadcast/lichess_db_broadcast_2026-11.pgn.zip";state.archiveSettings.format="zip";state.archiveSettings.zip_member="";state.datasetResult=null;state.archivePreviewMeta=null;state.datasetError="";renderDatasets();};
function archiveSpec(){
  const s=state.datasetSettings;
  return {...state.archiveSettings,split_seed:s.seed,validation_percent:s.validation_percent,min_rating:s.min_rating,max_rating:s.max_rating,min_plies:s.min_plies,max_plies:s.max_plies,outcomes:[...s.outcomes]};
}
function renderArchiveDatasets(){
  const a=state.archiveSettings,s=state.datasetSettings,disabled=state.datasetBusy?"disabled":"";
  const num=(key,label,min,max,local=false)=>`<label class="graph-field"><span>${label}</span><input type="number" min="${min}" max="${max}" value="${local?s[key]:a[key]}" ${disabled} onchange="${local?"datasetField":"archiveField"}('${key}',this.value)"></label>`;
  app.innerHTML=nav()+`<main class="research-shell dataset-shell"><div class="graph-header"><div><div class="eyebrow">CHESSLAB / DIRECT ARCHIVE STREAMING</div><h1>Dataset workspace</h1><p>Link a public HTTPS chess-game file, define safe read limits, then stream it from your own training notebook without a complete local download.</p></div><span class="studio-badge">NOTEBOOK STREAM<small>Official Lichess preview</small></span></div>${datasetTabs()}
  <div class="dataset-grid"><section class="dataset-panel dataset-controls"><div class="eyebrow">01 / DIRECT FILE LINK</div><h2>Connect a chess archive</h2><p class="quiet">Paste a direct public HTTPS file URL, not a website page. No private tokens, signed query strings or local network addresses. Official Lichess monthly archives can be previewed here; other file links use your notebook probe.</p><button class="ghost graph-full" onclick="archiveExample()" ${disabled}>Use a public Lichess ZIP example</button>
  <div class="hub-source-fields"><label class="graph-field"><span>Direct PGN or archive URL</span><input id="archive-url" type="url" maxlength="2000" placeholder="https://…/games.pgn.zst" value="${escapeHTML(a.url)}" ${disabled} onchange="archiveField('url',this.value)"></label><label class="graph-field"><span>File format</span><select id="archive-format" ${disabled} onchange="archiveField('format',this.value)">${Object.entries(archiveFormats).map(([k,v])=>`<option value="${k}" ${a.format===k?"selected":""}>${v}</option>`).join("")}</select></label>${a.format==="zip"?`<label class="graph-field"><span>PGN member inside ZIP (optional if exactly one)</span><input id="archive-member" maxlength="400" placeholder="folder/games.pgn" value="${escapeHTML(a.zip_member)}" ${disabled} onchange="archiveField('zip_member',this.value)"></label><p class="dataset-notice">ZIP needs HTTP partial-file (byte-range) support. If the host ignores Range, the notebook stops without reading the complete archive.</p>`:a.format==="zstd"?'<p class="quiet">Zstandard support uses the optional zstandard package in your notebook environment. Lichess monthly game archives use this format.</p>':""}</div>
  <h3>Read limits</h3><div class="dataset-fields">${num("network_mib","Download limit (MiB)",1,512)}${num("expanded_mib","Uncompressed data limit (MiB)",1,1024)}${num("max_games","Notebook game limit",1,100000)}</div><p class="quiet">The notebook stops at these budgets or the supervised stage's position limit. Only complete parsed games before a limit are retained.</p>
  <h3>Game filters &amp; split</h3><div class="dataset-fields">${num("min_rating","Minimum rating",0,4000,true)}${num("max_rating","Maximum rating",0,4000,true)}${num("min_plies","Minimum game moves",1,1000,true)}${num("max_plies","Maximum game moves",1,1000,true)}${num("validation_percent","Validation games (%)",0,50,true)}${num("seed","Data split seed",0,2147483647,true)}</div>
  <fieldset class="dataset-outcomes"><legend>Keep game outcomes</legend>${Object.entries(datasetOutcome).map(([key,label])=>`<label><input type="checkbox" ${s.outcomes.includes(key)?"checked":""} ${disabled} onchange="datasetOutcomeChange('${key}',this.checked)">${label}</label>`).join("")}</fieldset>
  <button class="primary graph-full" id="archive-preview" ${!archiveSupported(a)||state.datasetBusy?"disabled":""} onclick="archiveInspect()">${state.datasetBusy?"Working…":"Preview official archive sample"}</button><button class="${archiveSupported(a)?"ghost":"primary"} graph-full" id="archive-link" ${disabled} onclick="archivePrepareTraining()">Review archive in Training →</button>${state.datasetError?`<p class="dataset-notice" role="alert">${escapeHTML(state.datasetError)}</p>`:""}<p class="graph-foot">Only official Lichess archive URLs are previewed by the website. Link validation does not fetch other sources; use the notebook probe.</p></section>
  <div id="dataset-output">${datasetResults()}</div></div></main>`;
}
window.archivePrepareTraining=async()=>{
  if(state.datasetBusy)return;const epoch=++state.datasetEpoch;state.datasetBusy=true;state.datasetError="";renderDatasets();
  try{
    const source=await api("/api/datasets/archive-validate",{method:"POST",body:JSON.stringify(archiveSpec())});
    if(epoch!==state.datasetEpoch)return;state.datasetBusy=false;
    if(state.view!=="datasets"||state.datasetMode!=="archive")return;
    state.pendingTrainingDataset=null;state.pendingHubSource=null;state.pendingArchiveSource=source;
    state.datasetTransferTarget=state.trainingSpec?.stages.find(st=>st.kind==="supervised")?.id||"";
    await goTraining();focusTrainingDataset("training-archive-review");
  }catch(e){if(epoch===state.datasetEpoch){state.datasetBusy=false;state.datasetError=e.message;if(state.view==="datasets")renderDatasets();}}
};
function archiveShortName(a){try{return new URL(a.url).pathname.split("/").pop()||"Direct chess file";}catch{return "Direct chess file";}}
function trainingArchivePanel(spec){
  const a=state.pendingArchiveSource;if(!a)return "";
  const supervised=spec.stages.map((st,i)=>({st,i})).filter(({st})=>st.kind==="supervised");
  const target=supervised.find(({st})=>st.id===state.datasetTransferTarget)?.st.id||(state.datasetTransferTarget==="new"?"new":supervised[0]?.st.id||"new");
  state.datasetTransferTarget=target;
  const disabled=target==="new"&&spec.stages.length>=20||state.trainingBusy||state.trainingExporting;
  return `<section class="training-dataset-transfer" id="training-archive-review" tabindex="-1"><div class="section-heading"><div><div class="eyebrow">DATA → TRAINING / DIRECT STREAM</div><h2>Review the linked archive</h2><p class="quiet">No file has been fetched. Choose a supervised stage for your notebook to read only after you enable the probe or training.</p></div><button class="ghost" onclick="trainingArchiveCancel()">Dismiss</button></div>
  <div class="training-dataset-summary"><div><small>Source name</small><strong>${escapeHTML(archiveShortName(a))}</strong></div><div><small>Format</small><strong>${escapeHTML(archiveFormats[a.format])}</strong></div><div><small>Read / expand limits</small><strong>${a.network_mib} / ${a.expanded_mib} MiB</strong></div><div><small>Maximum games</small><strong>${a.max_games.toLocaleString()}</strong></div></div>
  <div class="training-dataset-target"><label class="graph-field"><span>Choose supervised learning stage</span><select id="training-archive-target" onchange="trainingDatasetTarget(this.value)">${supervised.map(({st,i})=>`<option value="${escapeHTML(st.id)}" ${target===st.id?"selected":""}>Stage ${i+1}: supervised learning${st.dataset_binding||st.hub_source||st.archive_source?" (replace dataset source)":""}</option>`).join("")}<option value="new" ${target==="new"?"selected":""} ${spec.stages.length>=20?"disabled":""}>Add supervised learning before current stages</option></select></label>
  <div class="training-dataset-change"><strong>Settings that will change</strong><p>Direct archive source, validation ${a.validation_percent}% and data split seed ${a.split_seed}. Position limit, architecture, optimizer and model seed stay unchanged.</p><p>The notebook includes an optional no-training probe. ${a.format==="zip"?"ZIP fails if byte-range requests are unavailable.":a.format==="zstd"?"Zstandard requires the optional zstandard package.":""}</p></div></div>
  <details class="dataset-provenance"><summary>Exact public source URL</summary><code>${escapeHTML(a.url)}</code></details><button id="training-archive-apply" class="primary" ${disabled?"disabled":""} onclick="trainingArchiveApply()">${target==="new"?"Add and link a supervised stage":"Link archive stream to stage"}</button></section>`;
}
window.trainingArchiveCancel=()=>{state.pendingArchiveSource=null;state.datasetTransferTarget="";renderTraining();};
window.trainingArchiveApply=async()=>{
  const a=state.pendingArchiveSource,s=state.trainingSpec;if(!a||!s||state.trainingBusy||state.trainingExporting)return;
  let stage=s.stages.find(st=>st.kind==="supervised"&&st.id===state.datasetTransferTarget);
  if(!stage){
    if(state.datasetTransferTarget!=="new"||s.stages.length>=20)return;
    const params=Object.fromEntries(Object.entries(state.trainingCatalog.stages.supervised.fields).map(([k,f])=>[k,f.default]));
    stage={id:"stage"+Date.now().toString(36)+"_"+(++trainingCounter),kind:"supervised",params};s.stages.unshift(stage);
  }
  delete stage.dataset_binding;delete stage.hub_source;stage.archive_source=graphCopy(a);stage.params.validation_percent=a.validation_percent;
  state.pendingArchiveSource=null;state.datasetTransferTarget="";state.trainingSelected=stage.id;
  state.trainingMessage="Direct archive stream linked. No archive has been downloaded. You can run the small data probe separately from training in the notebook.";
  await trainingChanged();if(state.trainingSelected===stage.id)focusTrainingDataset("training-archive-bound");
};
function trainingArchiveBound(stage){
  const a=stage.archive_source;
  return `<div class="training-dataset-bound" id="training-archive-bound" tabindex="-1"><div class="eyebrow">DIRECT ARCHIVE STREAM LINKED</div><strong>${escapeHTML(archiveShortName(a))}</strong><p>${escapeHTML(archiveFormats[a.format])} · Up to ${a.network_mib} MiB download, ${a.expanded_mib} MiB expanded, ${a.max_games.toLocaleString()} games.</p><p>Split seed: ${a.split_seed}. Validation: ${a.validation_percent}%. Optional probe uses a tiny bounded read with training disabled.</p><details><summary>Source URL ${a.zip_member?"&amp; ZIP member":""}</summary><code>${escapeHTML(a.url)}</code>${a.zip_member?`<p>${escapeHTML(a.zip_member)}</p>`:""}</details><div class="training-dataset-actions"><button class="ghost" onclick="trainingArchiveRestore('${stage.id}')">Restore source split settings</button><button class="ghost" onclick="trainingArchiveUnlink('${stage.id}')">Unlink archive</button></div></div>`;
}
window.trainingArchiveRestore=id=>{const st=state.trainingSpec?.stages.find(x=>x.id===id);if(!st?.archive_source||state.trainingExporting)return;st.params.validation_percent=st.archive_source.validation_percent;trainingChanged();};
window.trainingArchiveUnlink=id=>{const st=state.trainingSpec?.stages.find(x=>x.id===id);if(!st?.archive_source||state.trainingExporting)return;delete st.archive_source;state.trainingMessage="Archive unlinked. Your original local PGN setting is available again.";trainingChanged();};
function archiveExplainer(){return `<section class="dataset-panel archive-explainer"><div class="eyebrow">HOW STREAMING WORKS</div><h2>Read what you need.</h2><p class="quiet">Even if the remote archive is 30 GB, the reference notebook never asks to save the entire archive. It reads progressively or requests only the required ZIP byte ranges.</p>
  <div class="archive-flow"><article><span>01</span><div><strong>Link a public file</strong><p>Use a direct PGN, gzip, Zstandard, or ZIP link.</p></div></article><article><span>02</span><div><strong>Set resource limits</strong><p>Control downloaded bytes, decompressed bytes, games and encoded positions. ZIP members are read, never extracted to disk.</p></div></article><article><span>03</span><div><strong>Check connectivity without training</strong><p>In your exported notebook, set CHECK_REMOTE_DATA to True and keep RUN_TRAINING False. It tests a small bounded set of games.</p></div></article><article><span>04</span><div><strong>Train only when ready</strong><p>Enable training yourself. Source filters and a repeatable game-level split are included. The reference trainer buffers only its configured position budget.</p></div></article></div>
  <details class="dataset-provenance"><summary>Supported links and limitations</summary><p>Public HTTPS links; no signed URLs, private data credentials or encrypted archives. ZIP must support byte ranges and contain one selected PGN. A file may change; this is not an immutable fingerprint of the entire remote source. Package Zstandard is optional in Jupyter.</p></details></section>`;}


function archivePreviewNotice(){
  const m=state.archivePreviewMeta;if(!m)return "";
  return `<p class="dataset-notice">Official Lichess archive sample only: ${datasetBytes(m.sample_bytes)} of decoded PGN inspected, at most ${m.network_mib_limit} MiB of compressed response data and ${m.expanded_mib_limit} MiB expanded data. ${m.truncated?"Any potentially incomplete final game is excluded. ":""}Counts describe this sample, not the whole archive or streamed training split. Source hash refers to the decoded sample bytes.</p>`;
}
window.archiveInspect=async()=>{
  if(state.datasetBusy||!archiveSupported(state.archiveSettings))return;
  const epoch=++state.datasetEpoch;state.datasetBusy=true;state.datasetResult=null;state.archivePreviewMeta=null;state.datasetError="";renderDatasets();
  try{
    const response=await api("/api/datasets/archive-preview",{method:"POST",body:JSON.stringify(archiveSpec())});
    if(epoch!==state.datasetEpoch)return;
    state.datasetResult=response.inspection;state.archivePreviewMeta=response.preview;
  }catch(e){if(epoch===state.datasetEpoch)state.datasetError=e.message;}
  finally{if(epoch===state.datasetEpoch){state.datasetBusy=false;if(state.view==="datasets"){renderDatasets();const title=document.getElementById("dataset-result-title");if(title){title.focus({preventScroll:true});title.scrollIntoView({block:"nearest"});}}}}
};
