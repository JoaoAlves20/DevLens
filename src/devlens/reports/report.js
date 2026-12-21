(() => {
  const filters = document.getElementById("filters");
  if (!filters) return;
  const rows = [...document.querySelectorAll("#findings tbody tr")].map((row) => ({
    row,
    text: row.textContent.toLowerCase(),
  }));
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
    shown.textContent = `${count.toLocaleString("en")} of ${rows.length.toLocaleString("en")}`;
    empty.hidden = count > 0;
  };
  filters.addEventListener("input", apply);
  filters.hidden = false;
  apply();
})();
