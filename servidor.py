"""
Central de Ajuda - Elétrica Triângulo
Servidor web interno com chat de IA (Claude) dividido por áreas e agentes.

- Os agentes são arquivos .md dentro de  areas/<area>/
- Configuração em config.json (porta, modelo, chave da API, redes liberadas)
- Só responde a computadores das redes listadas em "redes_permitidas"
"""

import csv
import ipaddress
import json
import mimetypes
import os
import socket
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import anthropic

# --------------------------------------------------------------------------
# Pastas: quando vira .exe (PyInstaller), os arquivos editáveis (config,
# areas, logs) ficam AO LADO do .exe; o site (static) vai dentro do .exe.
# --------------------------------------------------------------------------
if getattr(sys, "frozen", False):
    PASTA_BASE = Path(sys.executable).resolve().parent
    PASTA_STATIC = Path(getattr(sys, "_MEIPASS", PASTA_BASE)) / "static"
else:
    PASTA_BASE = Path(__file__).resolve().parent
    PASTA_STATIC = PASTA_BASE / "static"

PASTA_AREAS = PASTA_BASE / "areas"
PASTA_COMUM = PASTA_BASE / "conhecimento_comum"
PASTA_LOGS = PASTA_BASE / "logs"
ARQ_CONFIG = PASTA_BASE / "config.json"

CONFIG_PADRAO = {
    "nome_empresa": "Elétrica Triângulo",
    "titulo": "Central de Ajuda",
    "porta": 8080,
    "modelo": "claude-opus-5-5",
    "esforco": "medium",
    "max_tokens": 16000,
    "anthropic_api_key": "",
    "redes_permitidas": [
        "127.0.0.0/8",
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "::1/128",
        "fc00::/7",
    ],
    "max_mensagens_historico": 40,
    "instrucoes_gerais": (
        "Você é o assistente interno de ajuda da empresa {empresa}. "
        "Responda sempre em português do Brasil, de forma clara, objetiva e em passos numerados "
        "quando for um procedimento. Use somente as instruções e a base de conhecimento abaixo como "
        "fonte sobre processos da empresa e do ERP Sankhya. Se a resposta não estiver nas instruções, "
        "diga que não tem essa informação e oriente a pessoa a procurar o responsável da área. "
        "Nunca invente telas, campos, códigos de TOP ou valores."
    ),
}

_trava_log = threading.Lock()


def carregar_config():
    cfg = dict(CONFIG_PADRAO)
    if ARQ_CONFIG.exists():
        with open(ARQ_CONFIG, encoding="utf-8-sig") as f:
            cfg.update(json.load(f))
    else:
        with open(ARQ_CONFIG, "w", encoding="utf-8") as f:
            json.dump(CONFIG_PADRAO, f, ensure_ascii=False, indent=2)
    return cfg


CONFIG = carregar_config()
REDES = [ipaddress.ip_network(r, strict=False) for r in CONFIG["redes_permitidas"]]


def chave_api():
    chave = (os.environ.get("ANTHROPIC_API_KEY") or CONFIG.get("anthropic_api_key") or "").strip()
    return "" if chave.upper().startswith("COLE_AQUI") else chave


# --------------------------------------------------------------------------
# Leitura das áreas e agentes (relido a cada pedido: editou o .md, já vale)
# --------------------------------------------------------------------------
def ler_md(caminho: Path):
    """Lê um .md com cabeçalho opcional entre linhas '---' (nome:, descricao:)."""
    texto = caminho.read_text(encoding="utf-8-sig")
    meta = {}
    if texto.startswith("---"):
        partes = texto.split("---", 2)
        if len(partes) == 3:
            for linha in partes[1].splitlines():
                if ":" in linha:
                    k, v = linha.split(":", 1)
                    meta[k.strip().lower()] = v.strip().strip('"')
            texto = partes[2].lstrip()
    return meta, texto


def ler_pasta_conhecimento(pasta: Path):
    blocos = []
    if pasta.is_dir():
        for arq in sorted(pasta.rglob("*")):
            if arq.is_file() and arq.suffix.lower() in (".md", ".txt"):
                _, txt = ler_md(arq)
                blocos.append(f'<documento nome="{arq.name}">\n{txt}\n</documento>')
    return blocos


def listar_areas():
    areas = []
    if not PASTA_AREAS.is_dir():
        return areas
    for pasta in sorted(PASTA_AREAS.iterdir()):
        if not pasta.is_dir() or pasta.name.startswith(("_", ".")):
            continue
        info = {}
        arq_area = pasta / "area.json"
        if arq_area.exists():
            with open(arq_area, encoding="utf-8-sig") as f:
                info = json.load(f)
        agentes = []
        for md in sorted(pasta.glob("*.md")):
            meta, _ = ler_md(md)
            agentes.append({
                "id": md.stem,
                "nome": meta.get("nome", md.stem.replace("-", " ").replace("_", " ").title()),
                "descricao": meta.get("descricao", ""),
                "icone": meta.get("icone", "🤖"),
            })
        if not agentes:
            continue
        areas.append({
            "id": pasta.name,
            "nome": info.get("nome", pasta.name.title()),
            "descricao": info.get("descricao", ""),
            "icone": info.get("icone", "📁"),
            "protegida": bool(info.get("senha")),
            "ordem": info.get("ordem", 100),
            "agentes": agentes,
            "_senha": info.get("senha", ""),
        })
    areas.sort(key=lambda a: (a["ordem"], a["nome"]))
    return areas


def montar_system(area_id: str, agente_id: str):
    pasta = PASTA_AREAS / area_id
    md = pasta / f"{agente_id}.md"
    meta, instrucoes = ler_md(md)
    partes = [CONFIG["instrucoes_gerais"].replace("{empresa}", CONFIG["nome_empresa"])]
    partes.append(f"<instrucoes_do_agente nome=\"{meta.get('nome', agente_id)}\">\n{instrucoes}\n</instrucoes_do_agente>")
    base = ler_pasta_conhecimento(pasta / "base") + ler_pasta_conhecimento(PASTA_COMUM)
    if base:
        partes.append("<base_de_conhecimento>\n" + "\n\n".join(base) + "\n</base_de_conhecimento>")
    return "\n\n".join(partes), meta.get("nome", agente_id)


# --------------------------------------------------------------------------
# Log de uso (métricas por área/agente) -> logs/uso.csv
# --------------------------------------------------------------------------
def registrar_uso(ip, area, agente, entrada, saida, cache_lido, status):
    PASTA_LOGS.mkdir(exist_ok=True)
    arq = PASTA_LOGS / "uso.csv"
    novo = not arq.exists()
    with _trava_log, open(arq, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        if novo:
            w.writerow(["data_hora", "ip", "area", "agente", "tokens_entrada", "tokens_saida", "tokens_cache_lido", "status"])
        w.writerow([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), ip, area, agente, entrada, saida, cache_lido, status])


# --------------------------------------------------------------------------
# Servidor HTTP
# --------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "CentralAjuda/1.0"

    def log_message(self, fmt, *args):
        sys.stdout.write(f"[{datetime.now():%H:%M:%S}] {self.client_address[0]} {fmt % args}\n")

    # --- controle de acesso por rede ---
    def ip_liberado(self):
        try:
            ip = ipaddress.ip_address(self.client_address[0])
            if ip.version == 6 and ip.ipv4_mapped:
                ip = ip.ipv4_mapped
            return any(ip in rede for rede in REDES)
        except ValueError:
            return False

    def responder_json(self, obj, status=200):
        dados = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(dados)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(dados)

    def bloquear(self):
        self.send_response(403)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write("Acesso permitido somente pela rede interna da empresa.".encode("utf-8"))

    def do_GET(self):
        if not self.ip_liberado():
            return self.bloquear()
        caminho = urlparse(self.path).path
        if caminho == "/api/areas":
            areas = [{k: v for k, v in a.items() if not k.startswith("_")} for a in listar_areas()]
            return self.responder_json({
                "empresa": CONFIG["nome_empresa"],
                "titulo": CONFIG["titulo"],
                "areas": areas,
                "configurado": bool(chave_api()),
            })
        if caminho in ("/", ""):
            caminho = "/index.html"
        arq = (PASTA_STATIC / caminho.lstrip("/")).resolve()
        if PASTA_STATIC.resolve() not in arq.parents or not arq.is_file():
            self.send_error(404)
            return
        dados = arq.read_bytes()
        tipo = mimetypes.guess_type(arq.name)[0] or "application/octet-stream"
        if tipo.startswith("text/") or tipo in ("application/javascript",):
            tipo += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_POST(self):
        if not self.ip_liberado():
            return self.bloquear()
        caminho = urlparse(self.path).path
        tamanho = int(self.headers.get("Content-Length", 0) or 0)
        if tamanho > 2_000_000:
            return self.responder_json({"erro": "Mensagem muito grande."}, 413)
        try:
            corpo = json.loads(self.rfile.read(tamanho) or b"{}")
        except json.JSONDecodeError:
            return self.responder_json({"erro": "JSON inválido."}, 400)

        if caminho == "/api/entrar":
            area = next((a for a in listar_areas() if a["id"] == corpo.get("area")), None)
            if not area:
                return self.responder_json({"erro": "Área não encontrada."}, 404)
            ok = (not area["_senha"]) or corpo.get("senha") == area["_senha"]
            return self.responder_json({"ok": ok}, 200 if ok else 401)

        if caminho == "/api/chat":
            return self.chat(corpo)

        self.send_error(404)

    # --- chat com streaming ---
    def chat(self, corpo):
        area_id = str(corpo.get("area", ""))
        agente_id = str(corpo.get("agente", ""))
        area = next((a for a in listar_areas() if a["id"] == area_id), None)
        if not area or agente_id not in {ag["id"] for ag in area["agentes"]}:
            return self.responder_json({"erro": "Área ou agente não encontrado."}, 404)
        if area["_senha"] and corpo.get("senha") != area["_senha"]:
            return self.responder_json({"erro": "Senha da área incorreta."}, 401)
        if not chave_api():
            return self.responder_json({"erro": "O servidor ainda não tem a chave da API configurada (config.json)."}, 503)

        # histórico enviado pelo navegador (somente texto)
        mensagens = []
        for m in corpo.get("mensagens", [])[-int(CONFIG["max_mensagens_historico"]):]:
            if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str) and m["content"].strip():
                mensagens.append({"role": m["role"], "content": m["content"][:20000]})
        while mensagens and mensagens[0]["role"] != "user":
            mensagens.pop(0)
        if not mensagens or mensagens[-1]["role"] != "user":
            return self.responder_json({"erro": "Envie uma pergunta."}, 400)

        system, nome_agente = montar_system(area_id, agente_id)

        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        def enviar(obj):
            self.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
            self.wfile.flush()

        ip = self.client_address[0]
        try:
            cliente = anthropic.Anthropic(api_key=chave_api())
            with cliente.beta.messages.stream(
                model=CONFIG["modelo"],
                max_tokens=int(CONFIG["max_tokens"]),
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=mensagens,
                output_config={"effort": CONFIG["esforco"]},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                for texto in stream.text_stream:
                    enviar({"t": texto})
                final = stream.get_final_message()
            if final.stop_reason == "refusal":
                enviar({"t": "\n\n_Não posso ajudar com esse pedido. Procure o responsável da área._"})
            elif final.stop_reason == "max_tokens":
                enviar({"t": "\n\n_(resposta cortada por tamanho — peça para continuar)_"})
            u = final.usage
            registrar_uso(ip, area_id, agente_id, u.input_tokens + (u.cache_creation_input_tokens or 0),
                          u.output_tokens, u.cache_read_input_tokens or 0, final.stop_reason)
            enviar({"fim": True})
        except anthropic.AuthenticationError:
            enviar({"erro": "Chave da API inválida. Avise o administrador."})
            registrar_uso(ip, area_id, agente_id, 0, 0, 0, "erro_chave")
        except anthropic.RateLimitError:
            enviar({"erro": "Muitas perguntas ao mesmo tempo. Aguarde alguns segundos e tente de novo."})
            registrar_uso(ip, area_id, agente_id, 0, 0, 0, "erro_limite")
        except anthropic.APIStatusError as e:
            enviar({"erro": f"Erro no serviço de IA ({e.status_code}). Tente novamente."})
            registrar_uso(ip, area_id, agente_id, 0, 0, 0, f"erro_{e.status_code}")
        except anthropic.APIConnectionError:
            enviar({"erro": "O servidor não conseguiu acessar a internet (api.anthropic.com)."})
            registrar_uso(ip, area_id, agente_id, 0, 0, 0, "erro_conexao")
        except (BrokenPipeError, ConnectionResetError):
            pass


def ips_locais():
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(i for i in ips if not i.startswith("127."))


def main():
    porta = int(CONFIG["porta"])
    PASTA_AREAS.mkdir(exist_ok=True)
    servidor = ThreadingHTTPServer(("0.0.0.0", porta), Handler)
    servidor.daemon_threads = True
    print("=" * 60)
    print(f"  {CONFIG['titulo']} - {CONFIG['nome_empresa']}")
    print("=" * 60)
    print(f"  Modelo: {CONFIG['modelo']}  |  Áreas: {len(listar_areas())}")
    if not chave_api():
        print("  ATENÇÃO: chave da API não configurada! Edite config.json")
    print("  Acesse pelos computadores da rede em:")
    for ip in ips_locais():
        print(f"     http://{ip}:{porta}")
    print(f"     http://{socket.gethostname()}:{porta}")
    print("  (feche esta janela para desligar)")
    print("=" * 60)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
