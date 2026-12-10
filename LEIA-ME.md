# Central de Ajuda — Elétrica Triângulo

Chat de ajuda interno com IA (Claude), dividido por **áreas** (Compras, Vendas...) e **agentes**
(Classificador de Itens, Custo, Bonificação...). Roda no servidor da empresa e só responde a
computadores da rede interna.

```
Computadores da rede ──► http://SERVIDOR:8080 ──► CentralAjuda.exe ──► API da Anthropic (Claude)
                         (só IPs da rede interna)    (lê areas/*.md)     (precisa de internet)
```

---

## 1. Instalar no servidor (Windows)

1. Baixe o pacote `CentralAjuda-windows.zip` (GitHub → aba **Actions** → último build → *Artifacts*,
   ou aba **Releases**) e extraia em, por exemplo, `C:\CentralAjuda\`.
2. Abra `config.json` e cole sua chave da API em `"anthropic_api_key"`
   (crie em https://console.anthropic.com → *API Keys*).
3. Dê dois cliques em `CentralAjuda.exe`. A janela mostra os endereços de acesso, por exemplo
   `http://192.168.0.10:8080`.
4. Libere a porta no firewall do Windows (PowerShell como Administrador, uma vez só):

   ```powershell
   New-NetFirewallRule -DisplayName "Central de Ajuda" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow -Profile Domain,Private
   ```

5. Nos outros computadores, abra o navegador no endereço mostrado (dica: crie um atalho na área de trabalho).

### Iniciar junto com o servidor
Agendador de Tarefas → *Criar Tarefa* → Disparador **Ao iniciar o sistema** → Ação: iniciar
`C:\CentralAjuda\CentralAjuda.exe` com *Iniciar em* `C:\CentralAjuda` → marque
**Executar estando o usuário conectado ou não**.

---

## 2. Cadastrar áreas e agentes (sem programar)

```
CentralAjuda\
├── CentralAjuda.exe
├── config.json
├── conhecimento_comum\        ← .md/.txt que valem para TODOS os agentes
└── areas\
    ├── compras\
    │   ├── area.json          ← nome, ícone, descrição e senha (opcional) da área
    │   ├── classificador-itens.md   ← cada .md = 1 agente
    │   ├── custos.md
    │   └── base\              ← .md/.txt que valem para todos os agentes de Compras
    └── vendas\
        ├── area.json
        └── bonificacao.md
```

- **Nova área**: crie uma pasta em `areas\` com um `area.json` (copie de Compras) e pelo menos um `.md`.
- **Novo agente**: coloque o seu arquivo `.md` de instruções dentro da pasta da área. O topo opcional define nome/descrição/ícone:

  ```markdown
  ---
  nome: Lançar Bonificação
  descricao: Passo a passo para lançar uma bonificação no Sankhya.
  icone: 🎁
  ---
  (suas instruções aqui)
  ```

- **Senha por área**: preencha `"senha": "..."` no `area.json` (ex.: deixar Custos só para Compras).
- Alterações nos `.md` valem **na hora** (não precisa reiniciar). Alterou `config.json`? Reinicie o `.exe`.

---

## 3. Configurações (`config.json`)

| Campo | Para que serve |
|---|---|
| `porta` | Porta do site (padrão 8080). |
| `modelo` | Modelo do Claude. Padrão `claude-opus-5-5` (mais capaz). Mais barato: `claude-sonnet-5-5` ou `claude-haiku-5-5`. |
| `esforco` | `low`, `medium` ou `high` — quanto o modelo “pensa” antes de responder (mais = mais lento/caro). |
| `anthropic_api_key` | Chave da API (também aceita a variável de ambiente `ANTHROPIC_API_KEY`). |
| `redes_permitidas` | Faixas de IP que podem acessar. Restrinja à rede da empresa, ex.: `["127.0.0.1/32", "192.168.0.0/24"]`. |
| `instrucoes_gerais` | (opcional) Texto base aplicado a todos os agentes. |

## 4. Métricas de uso

Cada pergunta é registrada em `logs\uso.csv` (abre no Excel): data/hora, IP, área, agente e tokens
consumidos — dá para ver quem mais usa e estimar o custo por área.

## 5. Segurança
- Só IPs de `redes_permitidas` acessam; qualquer outro recebe “Acesso permitido somente pela rede interna”.
- A chave da API fica só no servidor (nunca vai para o navegador).
- Não exponha a porta 8080 para a internet no roteador.
- O servidor precisa de saída para a internet em `api.anthropic.com` (HTTPS 443).

## 6. Gerar o .exe por conta própria
- Automático: cada push no GitHub gera o pacote em **Actions → Artifacts**. Criando uma tag `v1.0`, ele vira uma **Release**.
- Manual (Windows com Python): rode `build_windows.bat` → pasta `pacote\CentralAjuda`.
- Sem .exe: `iniciar_com_python.bat`.
