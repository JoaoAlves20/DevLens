# Roadmap

**English** · [Português](#português)

DevLens is built in numbered sessions ("Days"), each one a pull request
(see [AI_WORKFLOW.md](AI_WORKFLOW.md)). Every Day has an issue with its checklist, and
every version has a [milestone](https://github.com/JoaoAlves20/DevLens/milestones).
The scope of a Day can change: when it does, the change is a decision recorded in
[DECISIONS.md](DECISIONS.md) and this file is updated in the same PR.

After v1.0.0 (D-140): new analyses in v1.1.0, report schema 2.0, a public plugin API, health score v2 and
six more languages in v2.0.0 (D-141, D-142), integrations in v2.1.0. Feedback from developers may change
the order.

| Day | Scope | Version | Issue | Status |
|---|---|---|---|---|
| 1 | Project foundation: package, CLI skeleton, tooling, CI, docs | v0.0.1 | [#1](https://github.com/JoaoAlves20/DevLens/pull/1) | Done |
| 1.5 | Foundation hardening: D-021 – D-029, ADR 0006, roadmap, CI on 3 OSes, Dependabot, release workflow, visual direction | v0.1.0 | [#3](https://github.com/JoaoAlves20/DevLens/issues/3) | Done |
| 2 | `devlens analyze`, safe ingestion (ADR 0006), report contract (D-022), JSON output | v0.1.0 | [#4](https://github.com/JoaoAlves20/DevLens/issues/4) | Done |
| 3 | Structure: tree, lines of code per language, largest files, project hygiene | v0.1.0 | [#5](https://github.com/JoaoAlves20/DevLens/issues/5) | Done |
| 4 | Technology detection from manifests · **release v0.1.0** | v0.1.0 | [#6](https://github.com/JoaoAlves20/DevLens/issues/6) | Done |
| 5 | Language plugin interface, tree-sitter, Python import graph, functions per file | v0.2.0 | [#7](https://github.com/JoaoAlves20/DevLens/issues/7) | Done |
| 6 | JavaScript / TypeScript import graph | v0.2.0 | [#8](https://github.com/JoaoAlves20/DevLens/issues/8) | Done |
| 7 | Ruby and Rails: `require` + Zeitwerk constant inference | v0.2.0 | [#9](https://github.com/JoaoAlves20/DevLens/issues/9) | Done |
| 8 | Architecture metrics (cycles, god modules, instability, complexity) and blast radius | v0.2.0 | [#10](https://github.com/JoaoAlves20/DevLens/issues/10) | Done |
| 9 | Layer rules, Rails rules, Mermaid / Graphviz diagrams · **release v0.2.0** | v0.2.0 | [#11](https://github.com/JoaoAlves20/DevLens/issues/11) | Done |
| 10 | Duplication, including clones with renamed identifiers | v0.3.0 | [#12](https://github.com/JoaoAlves20/DevLens/issues/12) | Done |
| 11 | Dependencies: vulnerabilities (OSV.dev), outdated packages, licenses | v0.3.0 | [#13](https://github.com/JoaoAlves20/DevLens/issues/13) | Done |
| 12 | Git history: churn, ownership, hotspots | v0.3.0 | [#14](https://github.com/JoaoAlves20/DevLens/issues/14) | Done |
| 13 | Health score, Markdown / HTML / SARIF reports, cache by commit · **release v0.3.0** | v0.3.0 | [#15](https://github.com/JoaoAlves20/DevLens/issues/15) | Done |
| 14 | `devlens serve` back end: FastAPI, SQLite, in-process jobs | v0.4.0 | [#16](https://github.com/JoaoAlves20/DevLens/issues/16) | Done |
| 15 | Web foundation and HUD design system (D-028), dashboard | v0.4.0 | [#17](https://github.com/JoaoAlves20/DevLens/issues/17) | Done |
| 16 | Interactive dependency graph and file inspector | v0.4.0 | [#18](https://github.com/JoaoAlves20/DevLens/issues/18) | Done |
| 17 | Treemap, dependency matrix, findings explorer · **release v0.4.0** | v0.4.0 | [#19](https://github.com/JoaoAlves20/DevLens/issues/19) | Done |
| 18 | GitHub Action: PR comment with the health score change, SARIF upload | v1.0.0 | [#20](https://github.com/JoaoAlves20/DevLens/issues/20) | Done |
| 19 | Static demo on GitHub Pages | v1.0.0 | [#21](https://github.com/JoaoAlves20/DevLens/issues/21) | Done |
| 20 | Hardening, documentation review · **release v1.0.0** | v1.0.0 | [#22](https://github.com/JoaoAlves20/DevLens/issues/22) | Done |
| 21 | Dead files: files nothing imports that are not entry points | v1.1.0 | [#58](https://github.com/JoaoAlves20/DevLens/issues/58) | Planned |
| 22 | Unused exports (JS/TS, Python, Ruby) | v1.1.0 | [#59](https://github.com/JoaoAlves20/DevLens/issues/59) | Planned |
| 23 | Test coverage from existing reports (Cobertura, lcov, SimpleCov), crossed with hotspots; informative only (D-143) | v1.1.0 | [#60](https://github.com/JoaoAlves20/DevLens/issues/60) | Planned |
| 24 | Health over time: `devlens trend` | v1.1.0 | [#61](https://github.com/JoaoAlves20/DevLens/issues/61) | Planned |
| 25 | Interface of the new analyses · **release v1.1.0** | v1.1.0 | [#62](https://github.com/JoaoAlves20/DevLens/issues/62) | Planned |
| 26 | Report schema 2.0: finding fingerprints, complexity reference per language (D-142) | v2.0.0 | [#63](https://github.com/JoaoAlves20/DevLens/issues/63) | Planned |
| 27 | Public plugin API (entry points) and parallel parsing | v2.0.0 | [#64](https://github.com/JoaoAlves20/DevLens/issues/64) | Planned |
| 28 | Go, part 1: `go.mod` imports, functions, complexity (`gocyclo`) | v2.0.0 | [#65](https://github.com/JoaoAlves20/DevLens/issues/65) | Planned |
| 29 | Go, part 2: `go.sum` dependencies, duplication, checks | v2.0.0 | [#66](https://github.com/JoaoAlves20/DevLens/issues/66) | Planned |
| 30 | Rust, part 1: modules, `use`, Cargo workspaces | v2.0.0 | [#67](https://github.com/JoaoAlves20/DevLens/issues/67) | Planned |
| 31 | Rust, part 2: complexity, `Cargo.lock`, duplication, checks | v2.0.0 | [#68](https://github.com/JoaoAlves20/DevLens/issues/68) | Planned |
| 32 | Java, part 1: packages, Maven / Gradle source sets, complexity (PMD) | v2.0.0 | [#69](https://github.com/JoaoAlves20/DevLens/issues/69) | Planned |
| 33 | Java, part 2: Maven / Gradle dependencies, Spring layers | v2.0.0 | [#70](https://github.com/JoaoAlves20/DevLens/issues/70) | Planned |
| 34 | Kotlin, part 1: shared JVM resolver, mixed projects, complexity (detekt) | v2.0.0 | [#71](https://github.com/JoaoAlves20/DevLens/issues/71) | Planned |
| 35 | Kotlin, part 2: Gradle `.kts`, Android layout, checks | v2.0.0 | [#72](https://github.com/JoaoAlves20/DevLens/issues/72) | Planned |
| 36 | C#, part 1: `using` through `.csproj` / `.sln`, complexity (Roslyn metrics) | v2.0.0 | [#73](https://github.com/JoaoAlves20/DevLens/issues/73) | Planned |
| 37 | C#, part 2: NuGet, ASP.NET layers, checks | v2.0.0 | [#74](https://github.com/JoaoAlves20/DevLens/issues/74) | Planned |
| 38 | PHP: PSR-4, complexity (PHPMD), `composer.lock` | v2.0.0 | [#75](https://github.com/JoaoAlves20/DevLens/issues/75) | Planned |
| 39 | Laravel layer rules, checks | v2.0.0 | [#76](https://github.com/JoaoAlves20/DevLens/issues/76) | Planned |
| 40 | Health score v2, migration guide, demo · **release v2.0.0** | v2.0.0 | [#77](https://github.com/JoaoAlves20/DevLens/issues/77) | Planned |
| 41 | pre-commit hook | v2.1.0 | [#78](https://github.com/JoaoAlves20/DevLens/issues/78) | Planned |
| 42 | GitLab CI and Code Quality report | v2.1.0 | [#79](https://github.com/JoaoAlves20/DevLens/issues/79) | Planned |
| 43 | VS Code extension, part 1: findings and hovers | v2.1.0 | [#80](https://github.com/JoaoAlves20/DevLens/issues/80) | Planned |
| 44 | VS Code extension, part 2: publishing · **release v2.1.0** | v2.1.0 | [#81](https://github.com/JoaoAlves20/DevLens/issues/81) | Planned |

---

## Português

O DevLens é construído em sessões numeradas ("Dias"), cada uma um pull request
(veja o [AI_WORKFLOW.md](AI_WORKFLOW.md)). Cada Dia tem uma issue com o seu checklist e
cada versão tem um [milestone](https://github.com/JoaoAlves20/DevLens/milestones).
O escopo de um Dia pode mudar: quando muda, a mudança é uma decisão registrada no
[DECISIONS.md](DECISIONS.md) e este arquivo é atualizado no mesmo PR.

Depois do v1.0.0 (D-140): análises novas no v1.1.0; schema do relatório 2.0, API pública de plugins,
health score v2 e mais seis linguagens no v2.0.0 (D-141, D-142); integrações no v2.1.0. O feedback de
programadores pode mudar a ordem.

| Dia | Escopo | Versão |
|---|---|---|
| 1 | Fundação do projeto: pacote, esqueleto da CLI, ferramentas, CI, docs | v0.0.1 |
| 1.5 | Reforço da fundação: D-021 – D-029, ADR 0006, roadmap, CI em 3 sistemas, Dependabot, workflow de release, direção visual | v0.1.0 |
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
| 21 | Arquivos mortos: arquivos que nada importa e que não são pontos de entrada | v1.1.0 |
| 22 | Exports não usados (JS/TS, Python, Ruby) | v1.1.0 |
| 23 | Cobertura de testes a partir de relatórios existentes (Cobertura, lcov, SimpleCov), cruzada com os hotspots; só informativa (D-143) | v1.1.0 |
| 24 | Evolução no tempo: `devlens trend` | v1.1.0 |
| 25 | Interface das análises novas · **release v1.1.0** | v1.1.0 |
| 26 | Schema do relatório 2.0: fingerprints dos achados, referência de complexidade por linguagem (D-142) | v2.0.0 |
| 27 | API pública de plugins (entry points) e parsing paralelo | v2.0.0 |
| 28 | Go, parte 1: imports via `go.mod`, funções, complexidade (`gocyclo`) | v2.0.0 |
| 29 | Go, parte 2: dependências do `go.sum`, duplicação, validação | v2.0.0 |
| 30 | Rust, parte 1: módulos, `use`, workspaces do Cargo | v2.0.0 |
| 31 | Rust, parte 2: complexidade, `Cargo.lock`, duplicação, validação | v2.0.0 |
| 32 | Java, parte 1: pacotes, pastas do Maven / Gradle, complexidade (PMD) | v2.0.0 |
| 33 | Java, parte 2: dependências do Maven / Gradle, camadas do Spring | v2.0.0 |
| 34 | Kotlin, parte 1: resolvedor da JVM compartilhado, projetos mistos, complexidade (detekt) | v2.0.0 |
| 35 | Kotlin, parte 2: Gradle `.kts`, estrutura do Android, validação | v2.0.0 |
| 36 | C#, parte 1: `using` via `.csproj` / `.sln`, complexidade (métricas do Roslyn) | v2.0.0 |
| 37 | C#, parte 2: NuGet, camadas do ASP.NET, validação | v2.0.0 |
| 38 | PHP: PSR-4, complexidade (PHPMD), `composer.lock` | v2.0.0 |
| 39 | Regras de camadas do Laravel, validação | v2.0.0 |
| 40 | Health score v2, guia de migração, demo · **release v2.0.0** | v2.0.0 |
| 41 | Hook de pre-commit | v2.1.0 |
| 42 | GitLab CI e relatório Code Quality | v2.1.0 |
| 43 | Extensão de VS Code, parte 1: achados e hovers | v2.1.0 |
| 44 | Extensão de VS Code, parte 2: publicação · **release v2.1.0** | v2.1.0 |
