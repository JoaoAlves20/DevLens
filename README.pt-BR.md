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
mesmo relatório. Nada do repositório analisado é executado.

![devlens analyze lobsters/lobsters](docs/images/demo.gif)

## O que ele faz hoje

| Área | O que o DevLens reporta |
|---|---|
| **Estrutura** | Arquivos e linhas (código, comentário, em branco) por linguagem, a árvore de pastas com o tamanho de cada uma, os maiores arquivos, e se cada arquivo é escrito pelo projeto, gerado ou de terceiros (vendored) |
| **Higiene do projeto** | README, licença, testes, CI, lockfile, documentação, changelog e guia de contribuição, cada um com os arquivos que comprovam |
| **Stack** | Dependências declaradas em `pyproject.toml`, `requirements*.txt`, `Pipfile`, `package.json`, `Gemfile`, `*.gemspec`, `go.mod`, `Cargo.toml` e `composer.json`; frameworks, bancos de dados, ferramentas de teste e qualidade, gerenciadores de pacotes, CI e containers, com a evidência de cada um |
| **Grafo de imports** | Qual arquivo importa qual, em **Python**, **JavaScript / TypeScript** e **Ruby / Rails**, e cada import externo classificado como biblioteca padrão, terceiros (uma dependência declarada) ou não resolvido |
| **Funções** | Cada função e método por arquivo, com as linhas, as linhas de código e a complexidade ciclomática |
| **Arquitetura** | Dependências circulares com o menor ciclo, fan-in / fan-out e instabilidade de cada arquivo e pasta, e o **raio de impacto** de cada arquivo: quantos arquivos dependem dele, direta ou indiretamente, e a que distância |
| **Achados** | Ciclos, "god modules", funções complexas demais, arquivos grandes, itens de higiene e lockfiles ausentes, manifestos que não podem ser lidos, cada um com severidade e localização |

O terminal mostra um resumo; `--format json` gera o relatório completo, descrito em
[docs/report-format.md](docs/report-format.md) (em inglês) e validado por um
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

## Instalação

O DevLens precisa do Python 3.11 ou mais recente; para analisar um repositório remoto,
também do `git`.

```bash
pipx install devlens-analyzer     # ou: uv tool install devlens-analyzer
devlens --version
```

O pacote se chama `devlens-analyzer` no PyPI porque `devlens` já estava em uso
([D-041](DECISIONS.md)); o comando é `devlens`.

> **Sobre as versões:** a versão no PyPI é a 0.1.0 (estrutura e stack). O grafo de imports, as
> funções e as métricas de arquitetura chegam ao PyPI na 0.2.0; para usar agora, instale pelo GitHub:
> `pipx install git+https://github.com/JoaoAlves20/DevLens`.

## Como usar

```bash
devlens analyze dono/repo                       # um repositório do GitHub: resumo no terminal
devlens analyze https://gitlab.com/grupo/repo   # qualquer URL Git https:// pública
devlens analyze ./meu-projeto                   # uma pasta local
devlens analyze ./meu-projeto -o relatorio.json # o relatório completo salvo em JSON
devlens analyze dono/repo --format json | jq .  # JSON na saída padrão (o progresso vai para o stderr)
devlens info                                    # o que esta versão analisa
```

| Opção | Padrão | Significado |
|---|---|---|
| `-f`, `--format` | `text` | `text`: resumo no terminal; `json`: o relatório completo |
| `-o`, `--output` | | Grava o relatório num arquivo (o formato vem da extensão) |
| `--max-size` | `500MB` | Maior repositório aceito |
| `--max-files` | `50000` | Máximo de arquivos aceitos |
| `--max-file-size` | `1MB` | Arquivos maiores são listados, mas não analisados |
| `--timeout` | `300` | Segundos permitidos para o clone |

**Seguro por padrão** ([ADR 0006](docs/adr/0006-safe-repository-ingestion.md)):
- Repositórios remotos são clonados de forma rasa numa pasta temporária, apagada no final.
- O clone roda sem hooks, submódulos, LFS ou as suas credenciais do Git.
- Os arquivos são lidos como dados e nunca executados.
- Num repositório Git local, o que o `.gitignore` ignora é pulado.
- Tudo roda na sua máquina: não existe serviço hospedado.

## Como ficam os resultados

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

## O que vem a seguir

| Área | O que o DevLens vai reportar |
|---|---|
| **Camadas** | Regras de quais pastas podem importar quais (`devlens.toml`) e as suas violações |
| **Rails** | Controllers e models inchados, versões do Rails sem suporte |
| **Histórico** | Churn, autoria e hotspots (arquivos que mudam muito e são complexos), a partir do histórico do Git |
| **Duplicação** | Código copiado e colado, inclusive clones com identificadores renomeados |
| **Diagramas** | Diagramas de arquitetura em Mermaid / Graphviz |
| **Dependências** | Vulnerabilidades conhecidas (OSV.dev), pacotes desatualizados, licenças |
| **Relatório** | Nota de saúde, relatórios em Markdown / HTML / SARIF |
| **Interface web** | `devlens serve`: um painel local no estilo "HUD" escuro, centrado no grafo ([direção visual](docs/design/visual-direction.md)), com grafo interativo, treemap e matriz de dependências |
| **CI** | Uma GitHub Action que comenta nos pull requests a variação da nota de saúde |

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
| | v0.2.0 | Grafos de imports (Python, JS/TS, Ruby/Zeitwerk) ✅, funções por arquivo ✅, métricas de arquitetura ✅, raio de impacto ✅, regras de camadas, diagramas |
| | v0.3.0 | Duplicação, dependências e vulnerabilidades, churn / autoria / hotspots, nota de saúde, relatórios |
| 2. Interface web local | v0.4.0 | `devlens serve`, painel HUD, grafo interativo, treemap, matriz, explorador de achados |
| 3. Lançamento | v1.0.0 | GitHub Action, demo estática |

## Licença

[MIT](LICENSE)
