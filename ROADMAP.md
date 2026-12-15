# Roadmap

**English** · [Português](#português)

DevLens is built in numbered sessions ("Days"), each one a pull request
(see [AI_WORKFLOW.md](AI_WORKFLOW.md)). Every Day has an issue with its checklist, and
every version has a [milestone](https://github.com/JoaoAlves20/DevLens/milestones).
The scope of a Day can change: when it does, the change is a decision recorded in
[DECISIONS.md](DECISIONS.md) and this file is updated in the same PR.

| Day | Scope | Version | Issue | Status |
|---|---|---|---|---|
| 1 | Project foundation: package, CLI skeleton, tooling, CI, docs | v0.0.1 | [#1](https://github.com/JoaoAlves20/DevLens/pull/1) | Done |
| 1.5 | Foundation hardening: D-021 – D-028, ADR 0006, roadmap, CI on 3 OSes, Dependabot, release workflow, visual direction | v0.1.0 | [#3](https://github.com/JoaoAlves20/DevLens/issues/3) | In review |
| 2 | `devlens analyze`, safe ingestion (ADR 0006), report contract (D-022), JSON output | v0.1.0 | [#4](https://github.com/JoaoAlves20/DevLens/issues/4) | Planned |
| 3 | Structure: tree, lines of code per language, largest files, project hygiene | v0.1.0 | [#5](https://github.com/JoaoAlves20/DevLens/issues/5) | Planned |
| 4 | Technology detection from manifests · **release v0.1.0** | v0.1.0 | [#6](https://github.com/JoaoAlves20/DevLens/issues/6) | Planned |
| 5 | Language plugin interface, tree-sitter, Python import graph, functions per file | v0.2.0 | [#7](https://github.com/JoaoAlves20/DevLens/issues/7) | Planned |
| 6 | JavaScript / TypeScript import graph | v0.2.0 | [#8](https://github.com/JoaoAlves20/DevLens/issues/8) | Planned |
| 7 | Ruby and Rails: `require` + Zeitwerk constant inference | v0.2.0 | [#9](https://github.com/JoaoAlves20/DevLens/issues/9) | Planned |
| 8 | Architecture metrics (cycles, god modules, instability, complexity) and blast radius | v0.2.0 | [#10](https://github.com/JoaoAlves20/DevLens/issues/10) | Planned |
| 9 | Layer rules, Rails rules, Mermaid / Graphviz diagrams · **release v0.2.0** | v0.2.0 | [#11](https://github.com/JoaoAlves20/DevLens/issues/11) | Planned |
| 10 | Duplication, including clones with renamed identifiers | v0.3.0 | [#12](https://github.com/JoaoAlves20/DevLens/issues/12) | Planned |
| 11 | Dependencies: vulnerabilities (OSV.dev), outdated packages, licenses | v0.3.0 | [#13](https://github.com/JoaoAlves20/DevLens/issues/13) | Planned |
| 12 | Git history: churn, ownership, hotspots | v0.3.0 | [#14](https://github.com/JoaoAlves20/DevLens/issues/14) | Planned |
| 13 | Health score, Markdown / HTML / SARIF reports, cache by commit · **release v0.3.0** | v0.3.0 | [#15](https://github.com/JoaoAlves20/DevLens/issues/15) | Planned |
| 14 | `devlens serve` back end: FastAPI, SQLite, in-process jobs | v0.4.0 | [#16](https://github.com/JoaoAlves20/DevLens/issues/16) | Planned |
| 15 | Web foundation and HUD design system (D-028), dashboard | v0.4.0 | [#17](https://github.com/JoaoAlves20/DevLens/issues/17) | Planned |
| 16 | Interactive dependency graph and file inspector | v0.4.0 | [#18](https://github.com/JoaoAlves20/DevLens/issues/18) | Planned |
| 17 | Treemap, dependency matrix, findings explorer · **release v0.4.0** | v0.4.0 | [#19](https://github.com/JoaoAlves20/DevLens/issues/19) | Planned |
| 18 | GitHub Action: PR comment with the health score change, SARIF upload | v1.0.0 | [#20](https://github.com/JoaoAlves20/DevLens/issues/20) | Planned |
| 19 | Static demo on GitHub Pages | v1.0.0 | [#21](https://github.com/JoaoAlves20/DevLens/issues/21) | Planned |
| 20 | Hardening, documentation review · **release v1.0.0** | v1.0.0 | [#22](https://github.com/JoaoAlves20/DevLens/issues/22) | Planned |

---

## Português

O DevLens é construído em sessões numeradas ("Dias"), cada uma um pull request
(veja o [AI_WORKFLOW.md](AI_WORKFLOW.md)). Cada Dia tem uma issue com o seu checklist e
cada versão tem um [milestone](https://github.com/JoaoAlves20/DevLens/milestones).
O escopo de um Dia pode mudar: quando muda, a mudança é uma decisão registrada no
[DECISIONS.md](DECISIONS.md) e este arquivo é atualizado no mesmo PR.

| Dia | Escopo | Versão |
|---|---|---|
| 1 | Fundação do projeto: pacote, esqueleto da CLI, ferramentas, CI, docs | v0.0.1 |
| 1.5 | Reforço da fundação: D-021 – D-028, ADR 0006, roadmap, CI em 3 sistemas, Dependabot, workflow de release, direção visual | v0.1.0 |
| 2 | `devlens analyze`, ingestão segura (ADR 0006), contrato do relatório (D-022), saída em JSON | v0.1.0 |
| 3 | Estrutura: árvore, linhas de código por linguagem, maiores arquivos, higiene do projeto | v0.1.0 |
| 4 | Detecção de tecnologias pelos manifests · **release v0.1.0** | v0.1.0 |
| 5 | Interface de plugins de linguagem, tree-sitter, grafo de imports Python, funções por arquivo | v0.2.0 |
| 6 | Grafo de imports JavaScript / TypeScript | v0.2.0 |
| 7 | Ruby e Rails: `require` + inferência de constantes do Zeitwerk | v0.2.0 |
| 8 | Métricas de arquitetura (ciclos, god modules, instabilidade, complexidade) e raio de impacto | v0.2.0 |
| 9 | Regras de camadas, regras de Rails, diagramas Mermaid / Graphviz · **release v0.2.0** | v0.2.0 |
| 10 | Duplicação, inclusive com identificadores renomeados | v0.3.0 |
| 11 | Dependências: vulnerabilidades (OSV.dev), pacotes desatualizados, licenças | v0.3.0 |
| 12 | Histórico do Git: churn, autoria, hotspots | v0.3.0 |
| 13 | Health score, relatórios Markdown / HTML / SARIF, cache por commit · **release v0.3.0** | v0.3.0 |
| 14 | Back end do `devlens serve`: FastAPI, SQLite, jobs no próprio processo | v0.4.0 |
| 15 | Base da interface web e design system HUD (D-028), dashboard | v0.4.0 |
| 16 | Grafo de dependências interativo e inspetor de arquivos | v0.4.0 |
| 17 | Treemap, matriz de dependências, explorador de achados · **release v0.4.0** | v0.4.0 |
| 18 | GitHub Action: comentário no PR com a variação do health score, envio de SARIF | v1.0.0 |
| 19 | Demo estática no GitHub Pages | v1.0.0 |
| 20 | Reforço final, revisão da documentação · **release v1.0.0** | v1.0.0 |
