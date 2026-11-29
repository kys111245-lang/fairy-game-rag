const $ = (id) => document.getElementById(id);
const DEFAULT_SOURCES = ["HoYoLAB", "Bilibili", "SKPORT", "인벤", "게임 위키", "일반 웹"];
let games = [];

async function api(path, payload) {
  const response = await fetch(path, payload ? {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)} : {});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "요청에 실패했습니다.");
  return data;
}
function showError(message) { $("error").textContent = message; $("error").hidden = false; }
function clearError() { $("error").hidden = true; $("error").textContent = ""; }
function selectedGame() { return games.find(g => g.game_id === $("game").value); }
function renderGame() { const g=selectedGame(); $("game-detail").textContent=g ? `${g.genre} · ${g.store}` : ""; }
async function init() {
  try {
    const [health, catalog] = await Promise.all([api("/api/health"), api("/api/games")]);
    games=catalog.games; const select=$("game"); select.innerHTML="";
    for (const g of games) { const o=document.createElement("option");o.value=g.game_id;o.textContent=g.title;select.append(o); }
    select.disabled=!games.length;select.addEventListener("change",renderGame);renderGame();
    $("health").textContent=health.api_key_configured?`연결됨 · 게임 ${health.counts.games}개`:"AI 키 설정 확인 필요";
    $("health").style.color=health.api_key_configured?"#23836b":"#a63548";
    const box=$("source-options");for(const source of DEFAULT_SOURCES){const label=document.createElement("label");label.className="source-option";label.innerHTML=`<input type="checkbox" value="${source}" checked>${source}`;box.append(label);}
  } catch(e) { showError(e.message); $("health").textContent="서버 연결 실패"; }
}
$("ask").addEventListener("click",async()=>{
  clearError();const game=selectedGame(),question=$("question").value.trim();if(!game)return showError("게임을 먼저 선택하세요.");if(!question)return showError("질문을 입력하세요.");
  const button=$("ask");button.disabled=true;button.textContent="자료를 찾고 있어요…";$("answer-panel").hidden=true;
  try { const web_sources=[...document.querySelectorAll("#source-options input:checked")].map(x=>x.value);const data=await api("/api/chat",{game_id:game.game_id,question,mode:$("mode").value,web_sources,custom_domain:$("domain").value});
    $("answer").textContent=data.answer;const list=$("citations");list.replaceChildren();for(const c of data.citations){const a=document.createElement("a");a.className="citation";a.textContent=`[근거 ${c.number}] ${c.title}`;a.href=c.url||"#";if(c.url){a.target="_blank";a.rel="noopener noreferrer";}const small=document.createElement("small");small.textContent=c.source_type;a.append(small);list.append(a);}$("answer-panel").hidden=false;$("answer-panel").scrollIntoView({behavior:"smooth",block:"start"});
  } catch(e){showError(e.message);} finally{button.disabled=false;button.innerHTML='답변 찾기 <span aria-hidden="true">→</span>';}
});
$("find").addEventListener("click",async()=>{clearError();const query=$("condition").value.trim();if(query.length<2)return showError("검색 조건을 2자 이상 입력하세요.");const button=$("find");button.disabled=true;button.textContent="검색 중…";try{const data=await api("/api/condition",{query});const out=$("results");out.replaceChildren();for(const g of data.results){const card=document.createElement("article");card.className="result-card";const title=document.createElement("strong");title.textContent=g.title;card.append(title);const desc=document.createElement("p");desc.textContent=(g.description||"").slice(0,220);card.append(desc);if(g.url){const link=document.createElement("a");link.href=g.url;link.target="_blank";link.rel="noopener noreferrer";link.textContent="스토어 원문 보기 ↗";card.append(link);}out.append(card);}if(!data.results.length)out.textContent="조건에 맞는 게임을 찾지 못했습니다.";}catch(e){showError(e.message);}finally{button.disabled=false;button.textContent="찾기";}});
init();
