(() => {
  const root = document.documentElement;

  // The page is written in English; data-pt and data-pt-<attribute> have the Portuguese text.
  const texts = [...document.querySelectorAll("[data-pt]")].map((node) => ({
    set: (value) => { node.textContent = value; },
    en: node.textContent,
    pt: node.dataset.pt,
  }));
  for (const name of ["title", "placeholder", "aria-label"]) {
    for (const node of document.querySelectorAll(`[data-pt-${name}]`)) {
      texts.push({
        set: (value) => node.setAttribute(name, value),
        en: node.getAttribute(name),
        pt: node.getAttribute(`data-pt-${name}`),
      });
    }
  }
  let language = "en";
  let refresh = () => {};

  const show = (chosen) => {
    language = chosen;
    root.lang = chosen === "pt" ? "pt-BR" : "en";
    for (const text of texts) text.set(text[chosen]);
    for (const button of document.querySelectorAll("#language button")) {
      button.setAttribute("aria-pressed", String(button.value === chosen));
    }
    refresh();
  };

  const filters = document.getElementById("filters");
  if (filters) {
    const nodes = [...document.querySelectorAll("#findings tbody tr")];
    const rows = nodes.map((row) => ({ row, text: row.textContent.toLowerCase() }));
    show("pt");
    // Both languages are searched, whatever the one on the screen.
    for (const item of rows) item.text += `\n${item.row.textContent.toLowerCase()}`;
    const search = document.getElementById("search");
    const rule = document.getElementById("rule");
    const boxes = [...filters.querySelectorAll("input[type=checkbox]")];
    const shown = document.getElementById("shown");
    const empty = document.getElementById("empty");

    const apply = () => {
      const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
      const severities = new Set(boxes.filter((b) => b.checked).map((b) => b.value));
      let count = 0;
      for (const { row, text } of rows) {
        const visible =
          severities.has(row.dataset.severity) &&
          (!rule.value || row.dataset.rule === rule.value) &&
          words.every((w) => text.includes(w));
        row.hidden = !visible;
        if (visible) count += 1;
      }
      const [part, all] = [count, rows.length].map((n) => n.toLocaleString(root.lang));
      shown.textContent = `${part} ${language === "pt" ? "de" : "of"} ${all}`;
      empty.hidden = count > 0;
    };
    refresh = () => {
      const chosen = rule.value;
      const [first, ...others] = rule.options;
      others.sort((a, b) => a.text.localeCompare(b.text, root.lang));
      rule.replaceChildren(first, ...others);
      rule.value = chosen;
      apply();
    };
    filters.addEventListener("input", apply);
    filters.hidden = false;
  }

  const switcher = document.getElementById("language");
  switcher.addEventListener("click", (event) => {
    if (event.target.value) show(event.target.value);
  });
  switcher.hidden = false;
  show(/^pt\b/i.test(navigator.language) ? "pt" : "en");
})();
