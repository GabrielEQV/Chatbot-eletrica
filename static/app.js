"use strict";

const $ = (id) => document.getElementById(id);
const estado = {
  dados: null,       // resposta de /api/areas
  area: null,        // área escolhida
  senha: "",         // senha da área (se protegida)
  agente: null,      // agente escolhido
  conversas: {},     // histórico por agente: { agenteId: [{role, content}] }
  ocupado: false,
};

// ---------------- Markdown simples e seguro ----------------
function esc(s) {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function inline(s) {
  return s
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[\s(])_([^_]+)_(?=[\s).,!?:;]|$)/g, "$1<em>$2</em>")
    .replace(/(^|[\s(])\*([^*]+)\*(?=[\s).,!?:;]|$)/g, "$1<em>$2</em>");
}
function markdown(texto) {
  const linhas = esc(texto).split("\n");
  let html = "", lista = null, emCodigo = false, codigo = [], tabela = [];
  const fechaLista = () => { if (lista) { html += `</${lista}>`; lista = null; } };
  const fechaTabela = () => {
    if (!tabela.length) return;
    const linhasT = tabela.filter((l) => !/^\|?\s*:?-{2,}/.test(l));
    html += "<table>" + linhasT.map((l, i) => {
      const cel = l.replace(/^\||\|$/g, "").split("|").map((c) => inline(c.trim()));
      const tag = i === 0 ? "th" : "td";
      return "<tr>" + cel.map((c) => `<${tag}>${c}</${tag}>`).join("") + "</tr>";
    }).join("") + "</table>";
    tabela = [];
  };
  for (const l of linhas) {
    if (l.trim().startsWith("```")) {
      if (emCodigo) { html += `<pre><code>${codigo.join("\n")}</code></pre>`; codigo = []; emCodigo = false; }
      else { fechaLista(); fechaTabela(); emCodigo = true; }
      continue;
    }
    if (emCodigo) { codigo.push(l); continue; }
    if (/^\s*\|.*\|\s*$/.test(l)) { fechaLista(); tabela.push(l.trim()); continue; } else fechaTabela();
    let m;
    if ((m = l.match(/^(#{1,4})\s+(.*)/))) { fechaLista(); const n = Math.min(m[1].length + 1, 4); html += `<h${n}>${inline(m[2])}</h${n}>`; }
    else if ((m = l.match(/^\s*[-*•]\s+(.*)/))) { if (lista !== "ul") { fechaLista(); html += "<ul>"; lista = "ul"; } html += `<li>${inline(m[1])}</li>`; }
    else if ((m = l.match(/^\s*(\d+)[.)]\s+(.*)/))) { if (lista !== "ol") { fechaLista(); html += `<ol start="${m[1]}">`; lista = "ol"; } html += `<li>${inline(m[2])}</li>`; }
    else if (l.trim() === "") { fechaLista(); }
    else { fechaLista(); html += `<p>${inline(l)}</p>`; }
  }
  if (emCodigo) html += `<pre><code>${codigo.join("\n")}</code></pre>`;
  fechaLista(); fechaTabela();
  return html;
}

// ---------------- Telas ----------------
async function carregar() {
  const r = await fetch("/api/areas");
  estado.dados = await r.json();
  $("empresa").textContent = estado.dados.empresa;
  $("titulo").textContent = estado.dados.titulo;
  document.title = `${estado.dados.titulo} - ${estado.dados.empresa}`;
  if (!estado.dados.configurado) {
    $("aviso").hidden = false;
    $("aviso").textContent = "⚠️ O servidor ainda não tem a chave da API configurada. Avise o administrador.";
  }
  const lista = $("listaAreas");
  lista.innerHTML = "";
  if (!estado.dados.areas.length) {
    lista.innerHTML = '<p class="sub">Nenhuma área cadastrada ainda (pasta <code>areas</code>).</p>';
  }
  for (const a of estado.dados.areas) {
    const b = document.createElement("button");
    b.className = "card";
    b.innerHTML = `<div class="ic">${esc(a.icone)}</div><div class="nm">${esc(a.nome)}${a.protegida ? " 🔒" : ""}</div>
      <div class="ds">${esc(a.descricao)}</div><div class="qt">${a.agentes.length} assistente(s)</div>`;
    b.onclick = () => escolherArea(a);
    lista.appendChild(b);
  }
}

function pedirSenha(area) {
  return new Promise((resolve) => {
    const dlg = $("dlgSenha");
    $("dlgSenhaTexto").textContent = `Digite a senha da área ${area.nome}.`;
    $("campoSenha").value = "";
    $("erroSenha").hidden = true;
    $("formSenha").onsubmit = async (e) => {
      e.preventDefault();
      const senha = $("campoSenha").value;
      const r = await fetch("/api/entrar", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ area: area.id, senha }) });
      if (r.ok) { dlg.close(); resolve(senha); } else { $("erroSenha").hidden = false; }
    };
    $("btnCancelarSenha").onclick = () => { dlg.close(); resolve(null); };
    dlg.showModal();
    $("campoSenha").focus();
  });
}

async function escolherArea(area) {
  let senha = "";
  if (area.protegida) {
    const salva = sessionStorage.getItem("senha_" + area.id);
    senha = salva !== null ? salva : await pedirSenha(area);
    if (senha === null) return;
    sessionStorage.setItem("senha_" + area.id, senha);
  }
  estado.area = area;
  estado.senha = senha;
  estado.conversas = {};
  $("telaAreas").hidden = true;
  $("telaChat").hidden = false;
  $("btnInicio").hidden = false;
  $("nomeArea").textContent = `${area.icone} ${area.nome}`;
  const lista = $("listaAgentes");
  lista.innerHTML = "";
  for (const ag of area.agentes) {
    const b = document.createElement("button");
    b.className = "agente";
    b.dataset.id = ag.id;
    b.innerHTML = `<span>${esc(ag.icone)}</span><span><div class="nm">${esc(ag.nome)}</div><div class="ds">${esc(ag.descricao)}</div></span>`;
    b.onclick = () => escolherAgente(ag);
    lista.appendChild(b);
  }
  escolherAgente(area.agentes[0]);
}

function escolherAgente(ag) {
  if (estado.ocupado) return;
  estado.agente = ag;
  document.querySelectorAll(".agente").forEach((b) => b.classList.toggle("ativo", b.dataset.id === ag.id));
  $("iconeAgente").textContent = ag.icone;
  $("nomeAgente").textContent = ag.nome;
  $("descAgente").textContent = ag.descricao;
  desenharConversa();
  $("pergunta").focus();
}

function historico() {
  const id = estado.agente.id;
  return (estado.conversas[id] = estado.conversas[id] || []);
}

function desenharConversa() {
  const box = $("mensagens");
  box.innerHTML = "";
  const h = historico();
  if (!h.length) {
    box.innerHTML = `<div class="boas-vindas"><div class="ic">${esc(estado.agente.icone)}</div>
      <p>Olá! Sou o assistente <strong>${esc(estado.agente.nome)}</strong>.</p><p>${esc(estado.agente.descricao || "Como posso ajudar?")}</p></div>`;
  }
  for (const m of h) adicionarBalao(m.role, m.content);
}

function adicionarBalao(tipo, texto) {
  const box = $("mensagens");
  box.querySelector(".boas-vindas")?.remove();
  const d = document.createElement("div");
  d.className = "msg " + tipo;
  if (tipo === "assistant") d.innerHTML = markdown(texto); else d.textContent = texto;
  box.appendChild(d);
  box.scrollTop = box.scrollHeight;
  return d;
}

async function enviar(texto) {
  if (estado.ocupado || !texto.trim()) return;
  estado.ocupado = true;
  $("btnEnviar").disabled = true;
  const h = historico();
  h.push({ role: "user", content: texto });
  adicionarBalao("user", texto);
  const balao = adicionarBalao("assistant", "");
  balao.classList.add("digitando");
  let resposta = "";
  try {
    const r = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ area: estado.area.id, agente: estado.agente.id, senha: estado.senha, mensagens: h }),
    });
    if (!r.ok || !(r.headers.get("Content-Type") || "").includes("ndjson")) {
      let msg = `Erro ${r.status}`;
      try { msg = (await r.json()).erro || msg; } catch (_) {}
      throw new Error(msg);
    }
    const leitor = r.body.getReader();
    const dec = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await leitor.read();
      if (done) break;
      buffer += dec.decode(value, { stream: true });
      let i;
      while ((i = buffer.indexOf("\n")) >= 0) {
        const linha = buffer.slice(0, i); buffer = buffer.slice(i + 1);
        if (!linha.trim()) continue;
        const ev = JSON.parse(linha);
        if (ev.t) { resposta += ev.t; balao.innerHTML = markdown(resposta); $("mensagens").scrollTop = $("mensagens").scrollHeight; }
        if (ev.erro) throw new Error(ev.erro);
      }
    }
    h.push({ role: "assistant", content: resposta || "(sem resposta)" });
  } catch (e) {
    if (!resposta) { balao.remove(); h.pop(); }
    else h.push({ role: "assistant", content: resposta });
    adicionarBalao("erro", "⚠️ " + e.message);
  } finally {
    balao.classList.remove("digitando");
    estado.ocupado = false;
    $("btnEnviar").disabled = false;
    $("pergunta").focus();
  }
}

// ---------------- Eventos ----------------
$("form").onsubmit = (e) => { e.preventDefault(); const t = $("pergunta").value; $("pergunta").value = ""; enviar(t); };
$("pergunta").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("form").requestSubmit(); }
});
$("btnNova").onclick = () => { if (!estado.ocupado) { estado.conversas[estado.agente.id] = []; desenharConversa(); } };
$("btnInicio").onclick = () => {
  if (estado.ocupado) return;
  $("telaChat").hidden = true; $("telaAreas").hidden = false; $("btnInicio").hidden = true;
};

carregar().catch((e) => { $("listaAreas").innerHTML = `<p class="erro">Não foi possível carregar: ${esc(e.message)}</p>`; });
