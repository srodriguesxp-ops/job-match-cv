# Job Agent (Currículo)

Agente em Python para buscar vagas de emprego, avaliar aderência ao currículo e gerar versões adaptadas do currículo para vagas relevantes. **O agente nunca envia candidatura sozinho** — toda candidatura depende de aprovação manual.

## Requisitos
- Python 3.11+ (testado com 3.12)
- Windows/Linux/macOS

## Setup (Windows / PowerShell)
```powershell
# usar o venv existente
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# edite .env e preencha LLM_API_KEY e os modelos por etapa
```

## Setup (Linux/macOS)
```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
# edite .env e preencha LLM_API_KEY e os modelos por etapa
```

## Configuração
- `config.yaml`: cargos-alvo, palavras-chave, nota mínima, limite de chamadas LLM, intervalo entre chamadas HTTP, `boards_greenhouse` (lista de `{name, token}`; token é o último trecho de `boards.greenhouse.io/{token}`) e `boards_lever` (lista de `{name, company}`; company é o trecho após `jobs.lever.co/`).
- `data/curriculo_base.md`: seu currículo mestre (fonte única de verdade).
- `.env`: `LLM_API_KEY` e modelos por etapa (não commitar).
- Fontes públicas: Remotive, RemoteOK, Himalayas, Greenhouse, Lever e We Work Remotely. No Himalayas, o link salvo é o `applicationLink` da própria Himalayas, conforme os termos da API.

### Filtro de vagas

O pré-filtro roda **antes** de qualquer chamada ao LLM e exige duas condições ao mesmo tempo:

1. `nivel`: pelo menos um termo aparece **no título** da vaga (configurado para apenas estágio: `estagio`, `estagiario`, `intern`, `internship`, `trainee`).
2. `palavras_chave`: pelo menos um termo de área também aparece **no título** — desenvolvimento de software, engenharia de IA, dados e DevOps/infra.

As duas condições precisam ser satisfeitas no título, para não selecionar vagas de outras áreas que apenas citam "AI" ou "data" na descrição.

A comparação ignora acentos e maiúsculas (ex.: `Estágio` bate com `estagio`), e termos curtos como `ia` só casam como palavra inteira (não casam dentro de `engenharia`). Vagas de nível sênior/pleno são descartadas mesmo que a descrição mencione estágio.

### Modelos por etapa
| Etapa | Variável | Modelo sugerido | Por quê |
|---|---|---|---|
| Avaliar vagas (muitas chamadas) | `LLM_MODEL_AVALIACAO` | `gemini-3.5-flash-lite` | Mais barato/leve para volume |
| Adaptar currículo (poucas chamadas) | `LLM_MODEL_ADAPTACAO` | `gemini-3.8-flash` | Mais capaz para não inventar conteúdo |

`LLM_MODEL` funciona como fallback: se uma variável específica estiver vazia, essa etapa usa `LLM_MODEL`. O valor é passado direto ao `litellm`; se o provedor exigir prefixo, configure com o nome completo aceito por ele (ex.: `gemini/gemini-3.5-flash-lite`).

## Uso
Execute a partir da raiz do projeto (com o `.venv` ativo ou chamando o Python do `.venv`).

```powershell
# Windows (PowerShell)
.\.venv\Scripts\python.exe -m src.main --dry-run
.\.venv\Scripts\python.exe -m src.main --max-vagas 10 --nota-minima 7
```

```bash
# Linux/macOS
./.venv/bin/python -m src.main --dry-run
./.venv/bin/python -m src.main --max-vagas 10 --nota-minima 7
```

Opções da CLI:
- `--max-vagas N`: limita a quantidade de vagas avaliadas após o pré-filtro.
- `--nota-minima X`: nota mínima (0-10) para adaptar currículo (sobrepõe `config.yaml`).
- `--dry-run`: não chama LLM e não gera `.docx`; apenas coleta/filtra e gera relatório.
- `--config CAMINHO`: caminho do `config.yaml` (padrão: `config.yaml`).
- `--curriculo CAMINHO`: caminho do currículo base (padrão: `data/curriculo_base.md`).
- `--log-level NIVEL`: `DEBUG`, `INFO`, `WARNING`, `ERROR`.

Saídas:
- `output/relatorio.md`: relatório com nota, empresa, cargo, link, status e motivo.
- `output/*.docx`: currículos adaptados (um por vaga aprovada pela nota mínima).
- `logs/execucao_YYYYMMDD_HHMMSS.log`: log da execução.
- `data/vagas_vistas.json`: IDs já processados (deduplicação).

## Rodar todo dia

### Windows (Agendador de Tarefas)
1. Abra **Agendador de Tarefas** > **Criar Tarefa...**
2. Aba **Geral**: dê um nome (ex.: `Job Agent Diario`).
3. Aba **Disparadores**: **Novo...** > Diariamente > defina o horário.
4. Aba **Ações**: **Novo...**
   - **Programa/script**: `C:\Users\srodr\PycharmProjects\Curriculo\.venv\Scripts\python.exe`
   - **Adicionar argumentos**: `-m src.main --max-vagas 20`
   - **Iniciar em**: `C:\Users\srodr\PycharmProjects\Curriculo`
5. Salve. (Opcional: marque "Executar estando o usuário conectado ou não", conforme sua preferência.)

Você também pode testar o comando manualmente no PowerShell antes de agendar:
```powershell
Set-Location C:\Users\srodr\PycharmProjects\Curriculo
.\.venv\Scripts\python.exe -m src.main --max-vagas 20
```

### Linux/macOS (cron)
1. Abra o crontab:
```bash
crontab -e
```
2. Adicione uma linha (exemplo: todo dia às 08:00):
```cron
0 8 * * * cd /caminho/para/Curriculo && ./.venv/bin/python -m src.main --max-vagas 20 >> ./logs/cron.log 2>&1
```
3. Garanta que a pasta `logs/` existe e que o `.env` está configurado.

## Qualidade (antes de finalizar mudanças)
```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m bandit -r src
```

## Estrutura
- `src/llm.py`: única função que chama o LLM (`chamar_llm`), com modelo opcional por chamada.
- `src/fontes.py`: coleta de vagas (Remotive, RemoteOK, Himalayas, Greenhouse, Lever e We Work Remotely, via API/RSS pública).
- `src/avaliar.py`: avaliação de aderência.
- `src/adaptar.py`: adaptação do currículo (sem inventar conteúdo).
- `src/exportar.py`: geração de `.docx` e relatório.
- `src/main.py`: CLI/orquestração.
- `data/`: currículo base e histórico de vagas vistas.
- `output/`: currículos gerados e relatório.
- `logs/`: logs de execução.
