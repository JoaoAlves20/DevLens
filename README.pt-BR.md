# DevLens

[![CI](https://github.com/JoaoAlves20/DevLens/actions/workflows/ci.yml/badge.svg)](https://github.com/JoaoAlves20/DevLens/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/devlens-analyzer)](https://pypi.org/project/devlens-analyzer/)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13%20%7C%203.14-blue)
[![Licença: MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green.svg)](LICENSE)

[English](README.md) · **Português**

> Análise estática de engenharia para repositórios de código.

O DevLens recebe um repositório Git (uma URL pública ou uma pasta local) e gera um relatório
técnico sobre ele: como está estruturado, com o que foi construído, como os arquivos dependem
uns dos outros, onde formam ciclos, até onde a mudança de um arquivo se propaga, quais funções
são as mais complexas e o que olhar primeiro.

**Não é um chatbot que lê código.** Tudo vem de análise determinística (parsing, grafos de
dependência e métricas), aponta o arquivo e a linha exatos, e a mesma entrada sempre gera o
mesmo relatório (só as checagens online das dependências acompanham o que é publicado;
`--offline` as desliga). Nada do repositório analisado é executado.

![devlens analyze lobsters/lobsters](docs/images/demo.gif)

**Experimente sem instalar nada:** a [demo online](https://joaoalves20.github.io/DevLens/) é o painel do `devlens serve` com os
relatórios do flask, express, lobsters, vite e do próprio DevLens
([como é feita](docs/demo.md), em inglês).

## O que ele faz hoje

| Área | O que o DevLens reporta |
|---|---|
| **Estrutura** | Arquivos e linhas (código, comentário, em branco) por linguagem, a árvore de pastas com o tamanho de cada uma, os maiores arquivos, e se cada arquivo é escrito pelo projeto, gerado ou de terceiros (vendored) |
| **Higiene do projeto** | README, licença, testes, CI, lockfile, documentação, changelog e guia de contribuição, cada um com os arquivos que comprovam |
| **Stack** | Dependências declaradas em `pyproject.toml`, `requirements*.txt`, `Pipfile`, `package.json`, `Gemfile`, `*.gemspec`, `go.mod`, `Cargo.toml` e `composer.json`; frameworks, bancos de dados, ferramentas de teste e qualidade, gerenciadores de pacotes, CI e containers, com a evidência de cada um |
| **Grafo de imports** | Qual arquivo importa qual, em **Python**, **JavaScript / TypeScript** e **Ruby / Rails**, e cada import externo classificado como biblioteca padrão, terceiros (uma dependência declarada) ou não resolvido |
| **Funções** | Cada função e método por arquivo, com as linhas, as linhas de código e a complexidade ciclomática |
| **Arquitetura** | Dependências circulares com o menor ciclo, fan-in / fan-out e instabilidade de cada arquivo e pasta, e o **raio de impacto** de cada arquivo: quantos arquivos dependem dele, direta ou indiretamente, e a que distância |
| **Camadas** | A sua arquitetura como camadas num [`devlens.toml`](docs/configuration.md) (controllers → services → models) e cada import que sobe uma camada; aplicações Rails já vêm com uma regra mínima (models não podem depender de controllers, helpers ou views) |
| **Rails** | Versões do Rails sem suporte (pelo `Gemfile.lock`), controllers e models inchados, actions de controller com lógica demais |
| **Diagramas** | `devlens diagram`: a arquitetura em Mermaid ou Graphviz, pastas e os imports entre elas, com ciclos, camadas e violações destacados |
| **Duplicação** | Código copiado em Python, JavaScript / TypeScript e Ruby, mesmo com os identificadores renomeados: quanto do código se repete, e cada grupo de cópias com todos os lugares |
| **Dependências** | As versões exatas de `package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `uv.lock`, `poetry.lock` e `Gemfile.lock`: vulnerabilidades conhecidas ([OSV.dev](https://osv.dev)) de pacotes diretos e transitivos com a versão que corrige, o quanto os diretos estão atrasados e as licenças deles. O que não dá para checar é listado |
| **Histórico do Git** | Quantas vezes cada arquivo mudou no último ano, quem mudou, e os **pontos críticos** (hotspots): arquivos que mudam muito e são complexos, onde refatorar rende mais. Só nomes, nunca e-mails |
| **Nota de saúde** | Uma nota de 0 a 100 e um conceito, a partir de cinco áreas (arquitetura, código, dependências, duplicação, higiene), com [fórmula pública](docs/health-score.md) (em inglês). O que não pôde ser medido é avisado, nunca contado como saudável |
| **Relatórios** | Uma página web num arquivo só, em português e inglês, um resumo em Markdown para pull requests, SARIF para o code scanning do GitHub e editores, e JSON |
| **Achados** | Pacotes vulneráveis e desatualizados, pontos críticos, ciclos, violações de camadas, "god modules", funções complexas demais, código duplicado, problemas de Rails, arquivos grandes, itens de higiene e lockfiles ausentes, manifestos que não podem ser lidos, cada um com severidade e localização. Todos os limites podem ser mudados no `devlens.toml` |

O terminal mostra um resumo; `-o relatorio.html` grava uma página com tudo e
`-o relatorio.json` os dados completos, descritos em
[docs/report-format.md](docs/report-format.md) (em inglês) e validados por um
[JSON Schema](schema/report.schema.json).

### Números que você pode conferir

A complexidade de cada função é o mesmo número que a ferramenta de referência da linguagem
dá, verificado em projetos reais:

| Linguagem | Igual a | Conferido em |
|---|---|---|
| Python | [Radon](https://radon.readthedocs.io/) | No próprio DevLens: 240 de 240 funções |
| JavaScript / TypeScript | Regra `complexity` do ESLint | express, axios, zod, vite: 28 403 de 28 403 funções |
| Ruby | `Metrics/CyclomaticComplexity` do RuboCop | mastodon, lobsters, devise, sidekiq: 12 027 de 12 027 métodos |

Os imports são resolvidos como cada linguagem faz:
- **Python:** pacotes, layout `src/` e monorepos.
- **JavaScript / TypeScript:** caminhos relativos, `paths` do `tsconfig.json` / `jsconfig.json`, workspaces e `imports` do `package.json`.
- **Ruby:** `require`, `require_relative` e constantes do Rails / Zeitwerk, procuradas pelos módulos ao redor como o Ruby faz.

O que não dá para saber sem executar o código é marcado como `unresolved`, nunca adivinhado.

Repositórios grandes cabem num notebook (Intel i5-12450H): o django/django, com 7 109 arquivos e
550 000 linhas de código, leva 11 s e 320 MB de memória; o discourse/discourse, com 29 420 arquivos
e 2,9 milhões de linhas, leva cerca de um minuto e 1,1 GB.

## Instalação

O DevLens precisa do Python 3.11 ou mais recente; para analisar um repositório remoto,
também do `git`.

```bash
pipx install devlens-analyzer     # ou: uv tool install devlens-analyzer
devlens --version
```

O pacote se chama `devlens-analyzer` no PyPI porque `devlens` já estava em uso
([D-041](DECISIONS.md)); o comando é `devlens`.

## Como usar

```bash
devlens analyze dono/repo                       # um repositório do GitHub: resumo no terminal
devlens analyze https://gitlab.com/grupo/repo   # qualquer URL Git https:// pública
devlens analyze ./meu-projeto                   # uma pasta local
devlens analyze ./meu-projeto -o relatorio.html # uma página para abrir no navegador
devlens analyze . -o dados.json -o resumo.md    # vários formatos numa análise só
devlens analyze dono/repo --format json | jq .  # JSON na saída padrão (o progresso vai para o stderr)
devlens analyze ./meu-projeto --offline         # sem checagem online das dependências
devlens analyze dono/repo --history 90          # só os últimos 90 dias do histórico do Git
devlens analyze ./meu-projeto -c regras.toml    # a sua configuração no lugar da do repositório
devlens diagram dono/repo                       # a arquitetura como diagrama Mermaid
devlens diagram relatorio.json -f dot -o arq.dot # Graphviz, a partir de um relatório salvo
devlens compare base.json head.json             # o que mudou entre dois relatórios salvos
devlens compare base.json head.json --fail-on high # código de saída 1 para um achado alto ou crítico novo
devlens info                                    # o que esta versão analisa
```

| Opção | Padrão | Significado |
|---|---|---|
| `-f`, `--format` | `text` | `text`: resumo no terminal; `json`: o relatório completo; `html`: uma página; `markdown`: um resumo curto; `sarif`: os achados |
| `-o`, `--output` | | Grava o relatório num arquivo `.json`, `.html`, `.md` ou `.sarif`; pode ser repetida |
| `--max-size` | `500MB` | Maior repositório aceito |
| `--max-files` | `50000` | Máximo de arquivos aceitos |
| `--max-file-size` | `1MB` | Arquivos maiores são listados, mas não analisados |
| `--timeout` | `300` | Segundos permitidos para o clone |
| `--offline` | | Não consulta vulnerabilidades, últimas versões e licenças online |
| `--history` | `365` | Histórico do Git a ler, em dias antes do commit analisado; `all` (tudo) ou `off` (nada) |
| `--no-cache` | | Analisa de novo um repositório remoto, mesmo que esse commit já tenha sido analisado |
| `-c`, `--config` | | Um `devlens.toml` para usar no lugar do do repositório ([configuração](docs/configuration.md)) |

O `devlens diagram` aceita as mesmas opções, mais `--format mermaid|dot`, `--depth N` (níveis
de pasta; por padrão abre primeiro as pastas com mais imports, enquanto o diagrama couber em 30
nós) e `-o arquivo`.

**No navegador:** `devlens serve` abre um painel local para analisar repositórios e pastas e guardar
os relatórios, mostrando como a nota de cada projeto mudou. O grafo de dependências interativo
acende o raio de impacto de um arquivo: todos os arquivos que uma mudança nele pode atingir. Um
treemap mostra onde estão os arquivos grandes e complexos, uma matriz conta os imports entre pastas,
e todos os achados podem ser filtrados por severidade, área, regra, pasta e texto. Só este
computador consegue abrir ([detalhes](docs/serve.md), em inglês).

![O grafo de dependências de pallets/flask no devlens serve, com o raio de impacto de signals.py aceso](docs/images/dashboard.pt-BR.png)

**Nos pull requests:** a GitHub Action analisa a base e o pull request e mantém um único comentário
atualizado com a variação da nota de saúde, os achados que o pull request cria e os que ele
resolve. Ela envia os achados para o code scanning e, com `fail-on: high`, reprova o check quando o
pull request cria um achado alto ou crítico ([detalhes](action/README.md), em inglês). Fora do
GitHub, `devlens compare base.json head.json` faz a mesma comparação.

**O mesmo commit só é analisado uma vez.** O relatório de um repositório remoto fica na sua pasta
de cache (`%LOCALAPPDATA%\devlens\cache`, `~/Library/Caches/devlens` ou `~/.cache/devlens`; dá para
mudar com `DEVLENS_CACHE_DIR`): o vite leva 5 s na primeira vez e 1,5 s na seguinte. As
vulnerabilidades e as últimas versões são sempre consultadas de novo.

**Seguro por padrão** ([ADR 0006](docs/adr/0006-safe-repository-ingestion.md)):
- Repositórios remotos são clonados de forma rasa numa pasta temporária, apagada no final.
- Do histórico, só são baixados os commits e os nomes dos arquivos que eles mudaram, não os conteúdos antigos.
- O clone roda sem hooks, submódulos, LFS ou as suas credenciais do Git.
- Os arquivos são lidos como dados e nunca executados.
- Num repositório Git local, o que o `.gitignore` ignora é pulado.
- Tudo roda na sua máquina: não existe serviço hospedado.
- As checagens de dependências enviam nomes e versões de pacotes, e nada mais, para OSV.dev, PyPI, npm e RubyGems. Pacotes que o lockfile situa num registro privado não são enviados; `pnpm-lock.yaml`, arquivos `yarn.lock` recentes e manifestos em geral não dizem o registro, então, com pacotes privados neles, use `--offline`, que não envia nada.

## Como ficam os resultados

O relatório em HTML de `lobsters/lobsters`:

![Relatório em HTML de lobsters/lobsters](docs/images/report.pt-BR.png)

<details>
<summary>O resumo completo no terminal de <code>devlens analyze lobsters/lobsters</code></summary>

![Resumo do DevLens para lobsters/lobsters](docs/images/summary.png)

</details>

Um trecho do relatório JSON do mesmo repositório:

```json
{
  "files": [
    {
      "path": "app/controllers/about_controller.rb",
      "language": "Ruby",
      "origin": "authored",
      "lines": { "code": 34, "comment": 0, "blank": 4 },
      "functions": [
        {
          "name": "AboutController#four_oh_four",
          "line": 5,
          "end_line": 9,
          "code_lines": 5,
          "complexity": 1
        }
      ]
    }
  ],
  "graph": {
    "edges": [
      {
        "source": "Rakefile",
        "target": "config/application.rb",
        "imports": [
          { "module": "config/application", "line": 4, "type_only": false },
          { "module": "Lobsters::Application", "line": 6, "type_only": false }
        ]
      }
    ],
    "external": [
      {
        "path": ".active_record_doctor.rb",
        "line": 1,
        "module": "ActiveRecordDoctor",
        "kind": "third_party",
        "package": "active_record_doctor"
      }
    ]
  },
  "architecture": {
    "files": [
      {
        "path": "app/models/application_record.rb",
        "fan_in": 41,
        "fan_out": 0,
        "instability": 0.0,
        "functions": 0,
        "complexity": 0,
        "max_complexity": 0,
        "dependents": 354,
        "depth": 4
      }
    ]
  }
}
```

A arquitetura do próprio DevLens, desenhada por `devlens diagram JoaoAlves20/DevLens` (o
GitHub renderiza Mermaid; setas vermelhas fecham um ciclo, as laranja tracejadas quebram uma
regra de camadas):

```mermaid
flowchart TB
  n0["scripts<br/><small>2 files</small>"]
  n1["src/devlens<br/><small>9 files</small>"]
  n2["src/devlens/architecture<br/><small>1 file</small>"]
  n3["src/devlens/code<br/><small>8 files</small>"]
  n4["src/devlens/dependencies<br/><small>5 files</small>"]
  n5["src/devlens/duplication<br/><small>1 file</small>"]
  n6["src/devlens/ingest<br/><small>4 files</small>"]
  n7["src/devlens/rails<br/><small>1 file</small>"]
  n8["src/devlens/stack<br/><small>4 files</small>"]
  n9["src/devlens/structure<br/><small>5 files</small>"]
  n10["tests<br/><small>26 files</small>"]
  n0 -->|2| n1
  n1 -->|2| n2
  n1 -->|1| n3
  n1 -->|1| n4
  n1 -->|1| n5
  n1 -->|3| n6
  n1 -->|1| n7
  n1 -->|2| n8
  n1 -->|2| n9
  n2 -->|2| n1
  n2 -->|1| n3
  n2 -->|1| n9
  n3 -->|6| n1
  n3 -->|5| n9
  n4 -->|5| n1
  n4 -->|1| n8
  n5 -->|1| n1
  n5 -->|1| n3
  n6 -->|4| n1
  n7 -->|1| n1
  n7 -->|1| n8
  n8 -->|4| n1
  n9 -->|5| n1
  n10 -->|33| n1
  n10 -->|1| n2
  n10 -->|13| n3
  n10 -->|6| n4
  n10 -->|1| n5
  n10 -->|3| n6
  n10 -->|1| n7
  n10 -->|5| n8
  n10 -->|6| n9
```

## Desenvolvimento

Requer o [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/JoaoAlves20/DevLens.git
cd DevLens
uv sync                       # cria o virtualenv e instala as dependências
uv run pre-commit install     # roda lint e checagem de tipos antes de cada commit

uv run devlens --version
uv run pytest                 # testes + cobertura
uv run ruff check .           # lint
uv run mypy                   # checagem de tipos estrita
uv run python -m devlens.schema         # regenera schema/report.schema.json após mudar os modelos
uv run python scripts/pypi_readme.py    # regenera a página do PyPI após editar um README
uv run --with pillow python scripts/readme_assets.py   # regenera as prévias acima
```

A interface do `devlens serve` fica em [web/](web/README.md) (Node 24); a mesma interface gera a
[demo estática](docs/demo.md).

## Como este projeto é construído

O DevLens é construído por **João Alves atuando como dono e orquestrador de IA**, com o
Claude como implementador. Toda decisão de produto e de arquitetura é tomada pelo dono e
registrada:

- [AI_WORKFLOW.md](AI_WORKFLOW.md): papéis, regras e o ciclo de cada sessão
- [DECISIONS.md](DECISIONS.md): registro de todas as decisões
- [docs/adr/](docs/adr/): registros de decisões de arquitetura (ADRs)
- [ROADMAP.md](ROADMAP.md): escopo de cada sessão
- [CHANGELOG.md](CHANGELOG.md): o que mudou em cada versão

## Roadmap

O escopo de cada sessão está no [ROADMAP.md](ROADMAP.md), com uma issue por Day e um
[milestone](https://github.com/JoaoAlves20/DevLens/milestones) por versão.

| Fase | Milestone | Conteúdo |
|---|---|---|
| 1. Motor e CLI | v0.1.0 ✅ | Ingestão segura, contrato do relatório, estrutura e detecção de tecnologias |
| | v0.2.0 ✅ | Grafos de imports (Python, JS/TS, Ruby/Zeitwerk), funções por arquivo, métricas de arquitetura, raio de impacto, regras de camadas e de Rails, diagramas |
| | v0.3.0 ✅ | Duplicação, dependências e vulnerabilidades, churn / autoria / hotspots, nota de saúde, relatórios, cache por commit |
| 2. Interface web local | v0.4.0 ✅ | `devlens serve`, painel HUD, grafo interativo, treemap, matriz, explorador de achados |
| 3. Lançamento | v1.0.0 ✅ | GitHub Action, [demo estática](https://joaoalves20.github.io/DevLens/), robustez |
| 4. Análises novas | v1.1.0 | Arquivos mortos, exports não usados, cobertura de testes, evolução no tempo |
| 5. Versão 2 | v2.0.0 | Schema do relatório 2.0, API pública de plugins, health score v2; Go, Rust, Java, Kotlin, C# e PHP |
| 6. Integrações | v2.1.0 | Hook de pre-commit, GitLab CI, extensão de VS Code |

## Licença

[MIT](LICENSE)
