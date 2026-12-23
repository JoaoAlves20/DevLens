"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export type Language = "en" | "pt";

const WORDS = {
  // Home
  analyze: ["Analyze", "Analisar"],
  source: ["owner/repo, https:// address or folder", "dono/repo, endereço https:// ou pasta"],
  offline: ["Do not look up vulnerabilities online", "Não consultar vulnerabilidades online"],
  noCache: [
    "Analyze again even if this commit is saved",
    "Analisar de novo mesmo que este commit esteja salvo",
  ],
  queue: ["Queue", "Fila"],
  saved: ["Saved analyses", "Análises salvas"],
  none: [
    "None yet. Try pallets/flask, or the folder of one of your projects.",
    "Nenhuma ainda. Experimente pallets/flask ou a pasta de um projeto seu.",
  ],
  // Home of the static demo (D-137)
  demo: ["Demo", "Demonstração"],
  demoText: [
    "DevLens analyzed these open-source projects, each at a fixed commit. Open one to explore its graph, treemap, dependency matrix and findings. To analyze your own repositories and folders, on your computer:",
    "O DevLens analisou estes projetos de código aberto, cada um num commit fixo. Abra um para explorar o grafo, o treemap, a matriz de dependências e os achados. Para analisar os seus repositórios e pastas, no seu computador:",
  ],
  demoProjects: ["Analyzed projects", "Projetos analisados"],
  demoSource: ["Source code and documentation", "Código e documentação"],
  project: ["Project", "Projeto"],
  score: ["Score", "Nota"],
  findings: ["Findings", "Achados"],
  when: ["When", "Quando"],
  partial: ["partial", "parcial"],
  remove: ["Delete", "Apagar"],
  sure: ["Delete?", "Apagar?"],
  stop: ["Cancel", "Cancelar"],
  dismiss: ["Hide", "Ocultar"],
  queued: ["Waiting", "Na fila"],
  running: ["Starting", "Começando"],
  cancelling: ["Stopping", "Parando"],
  cancelled: ["Cancelled", "Cancelada"],
  failed: ["Failed", "Falhou"],
  done: ["Done", "Pronta"],
  changeSince: ["{n} since the previous analysis", "{n} desde a análise anterior"],
  lost: [
    "DevLens is not answering: is it still running?",
    "O DevLens não responde: ele ainda está aberto?",
  ],
  // Dashboard
  back: ["Analyses", "Análises"],
  loading: ["Reading the report", "Lendo o relatório"],
  missing: ["This analysis does not exist.", "Esta análise não existe."],
  report: ["Report", "Relatório"],
  healthScore: ["Health score", "Nota de saúde"],
  grade: ["Grade {grade}", "Conceito {grade}"],
  notMeasured: ["Partial score. Not measured:", "Nota parcial. Não foi medido:"],
  numbers: ["Numbers", "Números"],
  files: ["Files", "Arquivos"],
  codeLines: ["Lines of code", "Linhas de código"],
  functions: ["Functions", "Funções"],
  packages: ["Packages", "Pacotes"],
  vulnerable: ["Vulnerable packages", "Pacotes vulneráveis"],
  cycles: ["Import cycles", "Ciclos de imports"],
  repeated: ["Repeated code", "Código repetido"],
  commits: ["Commits", "Commits"],
  languages: ["Languages", "Linguagens"],
  other: ["Other", "Outras"],
  explorer: ["Explorer", "Explorador"],
  overview: ["Overview", "Visão geral"],
  areas: ["Areas", "Áreas"],
  weight: ["{n}% of the score", "{n}% da nota"],
  architecture: ["Architecture", "Arquitetura"],
  code: ["Code", "Código"],
  dependencies: ["Dependencies", "Dependências"],
  duplication: ["Duplication", "Duplicação"],
  hygiene: ["Hygiene", "Higiene"],
  mostSevere: ["Most severe findings", "Achados mais graves"],
  ofTotal: ["{shown} of {total}", "{shown} de {total}"],
  noFindings: ["No findings.", "Nenhum achado."],
  inspector: ["Inspector", "Inspetor"],
  analysis: ["Analysis", "Análise"],
  commit: ["Commit", "Commit"],
  branch: ["Branch", "Branch"],
  analyzedAt: ["Analyzed", "Analisado"],
  version: ["DevLens", "DevLens"],
  technologies: ["Technologies", "Tecnologias"],
  history: ["Git history", "Histórico do Git"],
  authors: ["Authors", "Autores"],
  skipped: ["Skipped files", "Arquivos pulados"],
  folder: ["Folder", "Pasta"],
  size: ["Size", "Tamanho"],
  imports: ["Imports", "Imports"],
  fanIn: ["Imported by files of other folders", "Importada por arquivos de outras pastas"],
  fanOut: ["Imports files of other folders", "Importa arquivos de outras pastas"],
  finding: ["Finding", "Achado"],
  where: ["Where", "Onde"],
  otherPlaces: ["Other places", "Outros lugares"],
  close: ["Close", "Fechar"],
  root: ["(root)", "(raiz)"],
  collapse: ["Collapse", "Recolher"],
  expand: ["Expand", "Expandir"],
  // Graph (Day 16)
  graph: ["Graph", "Grafo"],
  graphLabel: [
    "Dependency graph: {files} files, {links} imports. Use the search to select a file.",
    "Grafo de dependências: {files} arquivos, {links} imports. Use a busca para selecionar um arquivo.",
  ],
  colourBy: ["Colour by", "Cor por"],
  byFolder: ["Folder", "Pasta"],
  byChurn: ["Changes", "Mudanças"],
  byLayer: ["Layer", "Camada"],
  noHistory: ["No Git history in this analysis", "Sem histórico do Git nesta análise"],
  noLayers: [
    "No layers: define them in devlens.toml",
    "Sem camadas: defina no devlens.toml",
  ],
  noLayer: ["No layer", "Sem camada"],
  fewer: ["fewer commits", "menos commits"],
  more: ["more commits", "mais commits"],
  noCommits: ["no commits", "sem commits"],
  search: ["Find a file", "Buscar arquivo"],
  zoom: ["Zoom", "Zoom"],
  zoomIn: ["Zoom in", "Aproximar"],
  zoomOut: ["Zoom out", "Afastar"],
  fit: ["Fit to screen", "Ajustar à tela"],
  filesN: ["{n} files", "{n} arquivos"],
  linksN: ["{n} imports", "{n} imports"],
  affectedN: ["{n} affected", "{n} afetados"],
  filesInFolder: ["{n} files", "{n} arquivos"],
  clickToOpen: ["click to open", "clique para abrir"],
  closeFolder: ["Close the folder in the graph", "Fechar a pasta no grafo"],
  openFolder: ["Open the folder in the graph", "Abrir a pasta no grafo"],
  importedBy: ["imported by {n}", "importado por {n}"],
  reaches: ["reaches {n}", "alcança {n}"],
  commitsN: ["{n} commits", "{n} commits"],
  noGraph: [
    "No file in a supported language: there is no import graph.",
    "Nenhum arquivo numa linguagem suportada: não há grafo de imports.",
  ],
  file: ["File", "Arquivo"],
  language: ["Language", "Linguagem"],
  origin: ["Origin", "Origem"],
  generated: ["generated", "gerado"],
  vendored: ["vendored", "de terceiros"],
  blastRadius: ["Blast radius", "Raio de impacto"],
  blastHelp: [
    "Files that depend on this one, directly or not: what a change here can reach.",
    "Arquivos que dependem deste, direta ou indiretamente: o que uma mudança aqui pode atingir.",
  ],
  ofFiles: ["{share} of the files", "{share} dos arquivos"],
  noneAffected: ["No file depends on this one.", "Nenhum arquivo depende deste."],
  andMore: ["and {n} more", "e mais {n}"],
  connections: ["Connections", "Conexões"],
  importsList: ["Imports ({n})", "Importa ({n})"],
  importedByList: ["Imported by ({n})", "Importado por ({n})"],
  ownership: ["Ownership", "Autoria"],
  lastChange: ["Last change", "Última mudança"],
  ownershipNone: [
    "No commit changed this file in the period read.",
    "Nenhum commit mudou este arquivo no período lido.",
  ],
  complexity: ["complexity {n}", "complexidade {n}"],
  linesRange: ["lines {from}-{to}", "linhas {from}-{to}"],
  findingsHere: ["Findings in this file", "Achados neste arquivo"],
  // Treemap, matrix and findings (Day 17)
  treemap: ["Treemap", "Treemap"],
  treemapLabel: [
    "Treemap of {folder}: {files} files sized by lines of code. Use the search to select a file.",
    "Treemap de {folder}: {files} arquivos com o tamanho pelas linhas de código. Use a busca para selecionar um arquivo.",
  ],
  byComplexity: ["Complexity", "Complexidade"],
  noFunctions: ["No functions measured in this analysis", "Nenhuma função medida nesta análise"],
  noFileFindings: ["No finding points to a file", "Nenhum achado aponta para um arquivo"],
  trail: ["Folder shown", "Pasta mostrada"],
  noCode: ["No code in this folder.", "Nenhum código nesta pasta."],
  linesN: ["{n} lines of code", "{n} linhas de código"],
  maxComplexity: ["highest complexity {n}", "maior complexidade {n}"],
  findingsN: ["{n} findings", "{n} achados"],
  clickToZoom: ["click to zoom in", "clique para aproximar"],
  noFunctionsShort: ["no functions", "sem funções"],
  aboveComplexity: ["above {n}", "acima de {n}"],
  noFinding: ["no findings", "sem achados"],
  matrix: ["Matrix", "Matriz"],
  matrixHelp: [
    "Imports from the folder of each row to the folder of each column. Click a cell to see the files.",
    "Imports da pasta de cada linha para a pasta de cada coluna. Clique numa célula para ver os arquivos.",
  ],
  noMatrix: [
    "The matrix needs files in at least two folders of the graph.",
    "A matriz precisa de arquivos em pelo menos duas pastas do grafo.",
  ],
  fromTo: ["from ↓ to →", "de ↓ para →"],
  cell: ["{from} imports {to}: {n} imports", "{from} importa {to}: {n} imports"],
  cellInside: ["Inside {from}: {n} imports", "Dentro de {from}: {n} imports"],
  tangled: ["in an import cycle", "num ciclo de imports"],
  legend: ["Legend", "Legenda"],
  fewImports: ["fewer imports", "menos imports"],
  manyImports: ["more imports", "mais imports"],
  insideFolder: ["inside the folder", "dentro da pasta"],
  pickCell: ["Click a cell to list its imports.", "Clique numa célula para listar os imports."],
  filters: ["Filters", "Filtros"],
  severity: ["Severity", "Severidade"],
  area: ["Area", "Área"],
  rule: ["Rule", "Regra"],
  allAreas: ["All areas", "Todas as áreas"],
  allRules: ["All rules", "Todas as regras"],
  allFolders: ["All folders", "Todas as pastas"],
  otherArea: ["Other", "Outros"],
  filterText: ["Filter by text", "Filtrar por texto"],
  shownOf: ["{shown} of {total} findings", "{shown} de {total} achados"],
  clearFilters: ["Clear the filters", "Limpar os filtros"],
  noMatch: ["No finding matches these filters.", "Nenhum achado com esses filtros."],
  showMore: ["Show {n} more", "Mostrar mais {n}"],
  seeAll: ["see all", "ver todos"],
  info: ["info", "info"],
  low: ["low", "baixa"],
  medium: ["medium", "média"],
  high: ["high", "alta"],
  critical: ["critical", "crítica"],
} as const satisfies Record<string, readonly [string, string]>;

export type Word = keyof typeof WORDS;

/** What the engine says at each step (devlens.analyze), by how the sentence starts. */
const STEPS: [string, string][] = [
  ["Looking for the latest commit of", "Procurando o último commit de"],
  ["Cloning", "Clonando"],
  ["Reading the Git history", "Lendo o histórico do Git"],
  ["Reading", "Lendo"],
  ["Listing files", "Listando arquivos"],
  ["Counting lines", "Contando linhas"],
  ["Detecting technologies", "Detectando tecnologias"],
  ["Parsing code", "Lendo o código"],
  ["Measuring architecture", "Medindo a arquitetura"],
  ["Looking for duplicated code", "Procurando código duplicado"],
  ["Checking known vulnerabilities", "Consultando vulnerabilidades conhecidas"],
  ["Looking up latest versions and licenses", "Consultando últimas versões e licenças"],
];

export function translate(
  language: Language,
  word: Word,
  values: Record<string, string | number> = {},
): string {
  const text = WORDS[word][language === "pt" ? 1 : 0];
  return text.replace(/\{(\w+)\}/g, (_, name: string) => String(values[name] ?? ""));
}

export function step(language: Language, text: string): string {
  if (language === "en") return text;
  const known = STEPS.find(([start]) => text.startsWith(start));
  return known ? known[1] + text.slice(known[0].length) : text;
}

interface Context {
  language: Language;
  setLanguage: (language: Language) => void;
  t: (word: Word, values?: Record<string, string | number>) => string;
  /** Numbers in the language of the page: 1,184 or 1.184. */
  n: (value: number, options?: Intl.NumberFormatOptions) => string;
  date: (iso: string) => string;
}

const LanguageContext = createContext<Context | null>(null);
const KEY = "devlens.language";

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguage] = useState<Language>("en");
  useEffect(() => {
    const saved = localStorage.getItem(KEY);
    const chosen = saved === "en" || saved === "pt" ? saved : null;
    setLanguage(chosen ?? (/^pt\b/i.test(navigator.language) ? "pt" : "en"));
  }, []);
  useEffect(() => {
    document.documentElement.lang = language === "pt" ? "pt-BR" : "en";
  }, [language]);
  const locale = language === "pt" ? "pt-BR" : "en";
  const value: Context = {
    language,
    setLanguage: (chosen) => {
      localStorage.setItem(KEY, chosen);
      setLanguage(chosen);
    },
    t: (word, values) => translate(language, word, values),
    n: (number, options) => number.toLocaleString(locale, options),
    date: (iso) =>
      new Date(iso).toLocaleString(locale, { dateStyle: "short", timeStyle: "short" }),
  };
  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>;
}

export function useLanguage(): Context {
  const found = useContext(LanguageContext);
  if (!found) throw new Error("useLanguage outside LanguageProvider");
  return found;
}
