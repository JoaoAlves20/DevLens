"""The HTML report in Brazilian Portuguese (D-107, D-108).

The report contract is in English. The words of the page are looked up in :data:`UI`; the
sentences the analyzers write are recognized by their shape and written again around the same
names and numbers. A sentence with no known shape stays in English: better than a wrong one.
"""

from __future__ import annotations

import re

from devlens.rules import Rule

#: Every phrase of the page. ``{...}`` are filled by the caller, the same in both languages.
UI: dict[str, str] = {
    # Score and areas
    "Health score": "Nota de saúde",
    "Health score: {score} of 100": "Nota de saúde: {score} de 100",
    "Health score: not available": "Nota de saúde: não disponível",
    "Grade {grade}": "Conceito {grade}",
    "Partial score. Not measured:": "Nota parcial. Não foi medido:",
    "Areas": "Áreas",
    "{weight}% of the score": "{weight}% da nota",
    "Architecture": "Arquitetura",
    "Code": "Código",
    "Dependencies": "Dependências",
    "Duplication": "Duplicação",
    "Hygiene": "Higiene",
    # Main numbers
    "Files": "Arquivos",
    "Lines of code": "Linhas de código",
    "Functions": "Funções",
    "Import cycles": "Ciclos de imports",
    "Repeated code": "Código repetido",
    "Packages": "Pacotes",
    "Vulnerable packages": "Pacotes vulneráveis",
    "Commits": "Commits",
    "Commits since {date}": "Commits desde {date}",
    # Findings
    "Findings": "Achados",
    "Findings ({count})": "Achados ({count})",
    "None.": "Nenhum.",
    "Search files and messages": "Buscar em arquivos e mensagens",
    "Rule": "Regra",
    "All rules": "Todas as regras",
    "List of findings": "Lista de achados",
    "Severity": "Severidade",
    "Finding": "Achado",
    "Where": "Onde",
    "No finding matches these filters.": "Nenhum achado corresponde a esses filtros.",
    "{count} other place": "{count} outro lugar",
    "{count} other places": "{count} outros lugares",
    "and {count} more in the JSON report": "e mais {count} no relatório JSON",
    "critical": "crítica",
    "high": "alta",
    "medium": "média",
    "low": "baixa",
    "info": "info",
    # Panels
    "Languages, by lines of code": "Linguagens, por linhas de código",
    "{count} lines": "{count} linhas",
    "Hotspots: change often and are complex": "Pontos críticos: mudam muito e são complexos",
    "File": "Arquivo",
    "Complexity": "Complexidade",
    "Main author": "Autor principal",
    "Vulnerable packages ({shown} of {count})": "Pacotes vulneráveis ({shown} de {count})",
    "Package": "Pacote",
    "Worst vulnerability": "Pior vulnerabilidade",
    "Fixed in": "Corrigido em",
    "direct": "direto",
    "transitive": "transitivo",
    "no fix": "sem correção",
    "Blast radius: files a change can reach": "Raio de impacto: arquivos que uma mudança alcança",
    "Imported by": "Importado por",
    "Reaches": "Alcança",
    "Most complex functions": "Funções mais complexas",
    "Function": "Função",
    "Largest repeated blocks": "Maiores blocos repetidos",
    "Largest repeated blocks ({shown} of {count})": "Maiores blocos repetidos ({shown} de {count})",
    "First two places": "Dois primeiros lugares",
    "Lines": "Linhas",
    "Copies": "Cópias",
    "Technologies": "Tecnologias",
    "Framework": "Framework",
    "Library": "Biblioteca",
    "Database": "Banco de dados",
    "Testing": "Testes",
    "Quality": "Qualidade",
    "Build": "Build",
    "Package manager": "Gerenciador de pacotes",
    "CI": "CI",
    "Container": "Contêiner",
    "Infrastructure": "Infraestrutura",
    "Project hygiene": "Higiene do projeto",
    "Item": "Item",
    "Status": "Situação",
    "Evidence": "Evidência",
    "yes": "sim",
    "missing": "falta",
    "does not apply": "não se aplica",
    "Readme": "README",
    "License": "Licença",
    "Tests": "Testes",
    "Lockfile": "Lockfile",
    "Docs": "Documentação",
    "Changelog": "Changelog",
    "Contributing": "Guia de contribuição",
}

RULES: dict[str, Rule] = {
    "architecture.cycle": Rule(
        "Ciclo de imports",
        "Esses arquivos se importam em círculo, então nenhum pode ser entendido, testado ou "
        "alterado sozinho. Mova o que eles compartilham para um arquivo que não importe nenhum "
        "deles.",
    ),
    "architecture.god-module": Rule(
        "Módulo central demais",
        "Muitos arquivos dependem deste, e ele depende de muitos outros: uma mudança em qualquer "
        "lado alcança o resto. Divida por responsabilidade.",
    ),
    "architecture.layer-violation": Rule(
        "Violação de camada",
        "Um arquivo importa uma camada acima da sua. Mova o código para baixo ou receba da "
        "camada de cima o que ele precisa.",
    ),
    "code.complex-function": Rule(
        "Função complexa",
        "A função tem muitos caminhos, e cada um é um caso para entender e testar. Extraia "
        "partes dela para funções com nome próprio.",
    ),
    "config.invalid": Rule(
        "devlens.toml inválido",
        "O arquivo de configuração não pôde ser usado, então valeram os padrões.",
    ),
    "deps.outdated": Rule(
        "Dependências desatualizadas",
        "Dependências diretas estão pelo menos uma versão principal atrás da mais recente.",
    ),
    "deps.unread-lockfile": Rule(
        "Lockfile não lido",
        "O lockfile é inválido ou grande demais, então os pacotes dele não foram verificados.",
    ),
    "deps.vulnerable": Rule(
        "Dependência vulnerável",
        "A versão exata em uso tem vulnerabilidades conhecidas. Atualize para a versão corrigida.",
    ),
    "duplication.clone": Rule(
        "Código duplicado",
        "O mesmo código está em mais de um lugar: é fácil corrigir uma cópia e esquecer as outras.",
    ),
    "history.hotspot": Rule(
        "Ponto crítico",
        "O arquivo muda muito e é complexo: simplificar aqui compensa mais do que em outros "
        "lugares.",
    ),
    "rails.complex-action": Rule(
        "Método complexo no controller",
        "Um controller só deveria ligar a requisição ao domínio. Mova a lógica para um model ou "
        "um service.",
    ),
    "rails.eol-version": Rule(
        "Versão do Rails sem suporte",
        "Esta versão do Rails já não recebe todas as correções. Planeje a atualização.",
    ),
    "rails.fat-controller": Rule(
        "Controller grande demais",
        "O controller tem muitas linhas ou métodos. Divida por recurso ou mova a lógica para fora.",
    ),
    "rails.fat-model": Rule(
        "Model grande demais",
        "O model tem muitas linhas ou métodos. Extraia dele conceitos do domínio.",
    ),
    "stack.invalid-manifest": Rule(
        "Manifesto inválido",
        "O manifesto não pôde ser lido, então as dependências dele são desconhecidas.",
    ),
    "structure.large-file": Rule(
        "Arquivo grande",
        "O arquivo tem muitas linhas de código. Divida por responsabilidade.",
    ),
    "structure.missing-changelog": Rule(
        "Sem changelog", "Um changelog conta aos usuários o que mudou em cada versão."
    ),
    "structure.missing-ci": Rule(
        "Sem integração contínua", "Sem CI, nada confere cada mudança automaticamente."
    ),
    "structure.missing-contributing": Rule(
        "Sem guia de contribuição", "O guia explica às pessoas como propor mudanças."
    ),
    "structure.missing-docs": Rule(
        "Sem pasta de documentação", "Não há documentação além do README."
    ),
    "structure.missing-license": Rule(
        "Sem licença", "Sem uma licença, ninguém mais pode usar o código legalmente."
    ),
    "structure.missing-lockfile": Rule(
        "Sem lockfile", "Sem um lockfile, duas instalações podem receber versões diferentes."
    ),
    "structure.missing-readme": Rule("Sem README", "Nada explica o que é o projeto."),
    "structure.missing-tests": Rule("Sem testes", "Nenhum arquivo ou pasta de testes encontrado."),
}

#: A shape, and its translation: groups whose name starts with ``n`` are numbers, and the ones
#: that start with ``t`` are translated as well.
_Shapes = list[tuple[re.Pattern[str], str]]


def _shapes(*pairs: tuple[str, str]) -> _Shapes:
    return [(re.compile(shape, re.DOTALL), text) for shape, text in pairs]


_N = r"\d[\d,]*"
_MORE = _shapes((rf"(?P<list>.*) and (?P<n>{_N}) more", "{list} e mais {n}"))
_VULNERABLE = _shapes(
    ("no fixed version yet", "ainda sem versão corrigida"),
    (rf"(?P<n>{_N}) fixed in (?P<v>.*), the others have no fix yet",
     "{n} com correção em {v}, as outras ainda sem correção"),
    ("fixed in (?P<v>.*)", "corrigido em {v}"),
)  # fmt: skip
_CONFIG = _shapes(
    (r"(?P<f>.*?) is larger than (?P<n>\d+) KB", "{f} tem mais de {n} KB"),
    ("(?P<f>.*?) cannot be read: (?P<e>.*)", "{f} não pôde ser lido: {e}"),
    ("(?P<f>.*?) is not valid TOML: (?P<e>.*)", "{f} não é um TOML válido: {e}"),
    ("(?P<f>.*?) is not a valid DevLens configuration: (?P<e>.*)",
     "{f} não é uma configuração válida do DevLens: {e}"),
)  # fmt: skip

_MESSAGES: dict[str, _Shapes] = {
    "architecture.cycle": _shapes(
        (rf"(?P<n>{_N}) files import each other in a cycle: (?P<c>.*)",
         "{n} arquivos se importam em ciclo: {c}"),
    ),
    "architecture.god-module": _shapes(
        (rf"(?P<f>.*) is imported by (?P<n>{_N}) files and imports (?P<n2>{_N})",
         "{f} é importado por {n} arquivos e importa {n2}"),
    ),
    "architecture.layer-violation": _shapes(
        (r"(?P<f>.*) imports (?P<g>.*), a layer above it",
         "{f} importa {g}, uma camada acima da sua"),
    ),
    "code.complex-function": _shapes(
        (rf"(?P<f>.*) in (?P<g>.*) has a cyclomatic complexity of (?P<n>{_N})",
         "{f} em {g} tem complexidade ciclomática de {n}"),
    ),
    "config.invalid": _shapes(
        ("(?P<tconfig>.*); the defaults were used", "{tconfig}; foram usados os padrões"),
    ),
    "deps.outdated": _shapes(
        ("(?P<f>.*?): 1 direct dependency is at least one major version behind: (?P<tlatest>.*)",
         "{f}: 1 dependência direta está pelo menos uma versão principal atrás: {tlatest}"),
        (rf"(?P<f>.*?): (?P<n>{_N}) direct dependencies are at least one major version behind: "
         "(?P<tlatest>.*)",
         "{f}: {n} dependências diretas estão pelo menos uma versão principal atrás: {tlatest}"),
    ),
    "deps.unread-lockfile": _shapes(
        (r"(?P<f>.*) is larger than the file size limit, so its packages were not checked "
         r"\(raise --max-file-size\)",
         "{f} passa do limite de tamanho de arquivo, então os pacotes dele não foram verificados "
         "(aumente o --max-file-size)"),
        ("(?P<f>.*?) could not be read: (?P<e>.*)", "{f} não pôde ser lido: {e}"),
    ),
    "deps.vulnerable": _shapes(
        (r"(?P<p>\S+ \S+) \(transitive\) has a known vulnerability: (?P<v>.*); (?P<tfix>.*)",
         "{p} (transitivo) tem uma vulnerabilidade conhecida: {v}; {tfix}"),
        (r"(?P<p>\S+ \S+) has a known vulnerability: (?P<v>.*); (?P<tfix>.*)",
         "{p} tem uma vulnerabilidade conhecida: {v}; {tfix}"),
        (rf"(?P<p>\S+ \S+) \(transitive\) has (?P<n>{_N}) known vulnerabilities: (?P<tmore>.*); "
         "(?P<tfix>.*)",
         "{p} (transitivo) tem {n} vulnerabilidades conhecidas: {tmore}; {tfix}"),
        (rf"(?P<p>\S+ \S+) has (?P<n>{_N}) known vulnerabilities: (?P<tmore>.*); (?P<tfix>.*)",
         "{p} tem {n} vulnerabilidades conhecidas: {tmore}; {tfix}"),
    ),
    "duplication.clone": _shapes(
        (rf"(?P<n>{_N}) lines at (?P<f>.*) are repeated with renamed identifiers at (?P<tmore>.*)",
         "{n} linhas em {f} se repetem, com identificadores renomeados, em {tmore}"),
        (rf"(?P<n>{_N}) lines at (?P<f>.*) are repeated at (?P<tmore>.*)",
         "{n} linhas em {f} se repetem em {tmore}"),
    ),
    "history.hotspot": _shapes(
        (rf"(?P<f>.*) changes often and is complex: (?P<n>{_N}) commits, and (?P<g>.*) has a "
         rf"complexity of (?P<n2>{_N})",
         "{f} muda muito e é complexo: {n} commits, e {g} tem complexidade {n2}"),
    ),
    "rails.complex-action": _shapes(
        (rf"(?P<f>.*) has a cyclomatic complexity of (?P<n>{_N}): move the logic to a model or a "
         "service",
         "{f} tem complexidade ciclomática de {n}: mova a lógica para um model ou um service"),
    ),
    "rails.eol-version": _shapes(
        (r"(?P<v>Rails .*) no longer gets security fixes \(since (?P<d>[\d-]+)\)",
         "{v} não recebe mais correções de segurança (desde {d})"),
        ("(?P<v>Rails .*) no longer gets security fixes",
         "{v} não recebe mais correções de segurança"),
        (r"(?P<v>Rails .*) only gets security fixes, until (?P<d>[\d-]+)",
         "{v} só recebe correções de segurança, até {d}"),
    ),
    "rails.fat-controller": _shapes(
        (rf"(?P<f>.*) has (?P<n>{_N}) lines of code and (?P<n2>{_N}) methods",
         "{f} tem {n} linhas de código e {n2} métodos"),
    ),
    "stack.invalid-manifest": _shapes(
        ("(?P<f>.*?) could not be read: (?P<e>.*)", "{f} não pôde ser lido: {e}"),
    ),
    "structure.large-file": _shapes(
        (rf"(?P<f>.*) has (?P<n>{_N}) lines of code\.", "{f} tem {n} linhas de código."),
    ),
    "structure.missing-lockfile": _shapes(
        (r"(?P<f>.*) has no lockfile \((?P<tor>.*)\)\.", "{f} não tem lockfile ({tor})."),
    ),
    "structure.missing-readme": _shapes(
        (r"The repository has no README at its root\.", "O repositório não tem README na raiz."),
    ),
    "structure.missing-license": _shapes(
        (r"The repository has no license file at its root\.",
         "O repositório não tem arquivo de licença na raiz."),
    ),
    "structure.missing-tests": _shapes(
        (r"No tests were found \(no test folder and no test files\)\.",
         "Nenhum teste foi encontrado (nem pasta, nem arquivos de teste)."),
    ),
    "structure.missing-ci": _shapes(
        (r"No continuous integration configuration was found\.",
         "Nenhuma configuração de integração contínua foi encontrada."),
    ),
    "structure.missing-docs": _shapes(
        (r"The repository has no documentation folder\.",
         "O repositório não tem pasta de documentação."),
    ),
    "structure.missing-changelog": _shapes(
        (r"The repository has no changelog at its root\.",
         "O repositório não tem changelog na raiz."),
    ),
    "structure.missing-contributing": _shapes(
        (r"The repository has no contributing guide\.",
         "O repositório não tem guia de contribuição."),
    ),
}  # fmt: skip
_MESSAGES["rails.fat-model"] = _MESSAGES["rails.fat-controller"]

#: The parts of ``health.areas[].detail``, separated by ``; `` (see :mod:`devlens.health`).
_DETAILS = _shapes(
    ("no file in a supported language", "nenhum arquivo numa linguagem suportada"),
    ("no code to compare in a supported language",
     "nenhum código para comparar numa linguagem suportada"),
    ("no dependency declared", "nenhuma dependência declarada"),
    ("no dependency with a known exact version", "nenhuma dependência com versão exata conhecida"),
    (r"not checked \(--offline\)", "não verificado (--offline)"),
    ("not checked", "não verificado"),
    ("the vulnerabilities could not be checked", "as vulnerabilidades não puderam ser verificadas"),
    ("without the Git history", "sem o histórico do Git"),
    ("the Git history is incomplete", "o histórico do Git está incompleto"),
    ("the online checks are incomplete", "as consultas online estão incompletas"),
    (rf"no findings in (?P<n>{_N}) lines of program and markup code",
     "nenhum achado em {n} linhas de código e marcação"),
    (rf"1 finding worth 1 point in (?P<n>{_N}) lines of program and markup code",
     "1 achado, que vale 1 ponto, em {n} linhas de código e marcação"),
    (rf"1 finding worth (?P<n>{_N}) points in (?P<n2>{_N}) lines of program and markup code",
     "1 achado, que vale {n} pontos, em {n2} linhas de código e marcação"),
    (rf"(?P<n>{_N}) findings worth 1 point in (?P<n2>{_N}) lines of program and markup code",
     "{n} achados, que valem 1 ponto, em {n2} linhas de código e marcação"),
    (rf"(?P<n>{_N}) findings worth (?P<n2>{_N}) points in (?P<n3>{_N}) lines of program and "
     "markup code",
     "{n} achados, que valem {n2} pontos, em {n3} linhas de código e marcação"),
    (r"(?P<n>[\d.]+)% of the code is repeated", "{n}% do código se repete"),
    (r"(?P<tdetail>.*), 1 manifest with outdated packages",
     "{tdetail}, 1 manifesto com pacotes desatualizados"),
    (rf"(?P<tdetail>.*), (?P<n>{_N}) manifests with outdated packages",
     "{tdetail}, {n} manifestos com pacotes desatualizados"),
    ("1 of 1 package vulnerable", "1 de 1 pacote vulnerável"),
    ("0 of 1 package vulnerable", "0 de 1 pacote vulnerável"),
    (rf"1 of (?P<n>{_N}) packages vulnerable", "1 de {n} pacotes vulnerável"),
    (rf"(?P<n>{_N}) of (?P<n2>{_N}) packages vulnerable", "{n} de {n2} pacotes vulneráveis"),
    ("1 dependency not checked", "1 dependência não verificada"),
    (rf"(?P<n>{_N}) dependencies not checked", "{n} dependências não verificadas"),
    (rf"(?P<n>{_N}) of (?P<n2>{_N}) items", "{n} de {n2} itens"),
    ("missing: (?P<titems>.*)", "faltam: {titems}"),
)  # fmt: skip


def number(text: str) -> str:
    """``1,184.5`` -> ``1.184,5``."""
    return text.translate(str.maketrans(",.", ".,"))


def message(rule_id: str, text: str) -> str | None:
    """The message of a finding, or ``None`` when its shape is not known."""
    return _translate(text, _MESSAGES.get(rule_id, []))


def detail(text: str) -> str | None:
    """What the score of an area comes from, or ``None`` when some part is not known."""
    parts = [_translate(part, _DETAILS) for part in text.split("; ")]
    known = [part for part in parts if part is not None]
    return "; ".join(known) if len(known) == len(parts) else None


def _translate(text: str, shapes: _Shapes) -> str | None:
    for shape, translation in shapes:
        if match := shape.fullmatch(text):
            values = {k: _value(k, v) for k, v in match.groupdict().items()}
            return translation.format(**values)
    return None


def _value(name: str, text: str) -> str:
    if name.startswith("n"):
        return number(text)
    if name == "tor":
        return text.replace(" or ", " ou ")
    if name == "titems":
        return ", ".join(_item(item) for item in text.split(", "))
    if name == "tlatest":
        text = text.replace(" (latest ", " (mais recente: ")
        return _translate(text, _MORE) or text
    nested = {"tmore": _MORE, "tfix": _VULNERABLE, "tconfig": _CONFIG, "tdetail": _DETAILS}
    return (_translate(text, nested[name]) or text) if name in nested else text


def _item(hygiene_id: str) -> str:
    if hygiene_id in ("ci", "readme"):
        return hygiene_id.upper()
    return UI[hygiene_id.capitalize()].lower()
