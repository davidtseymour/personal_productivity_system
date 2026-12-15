// Category grouping changes display order. Drop the lowest ranked presets first.
(function () {
    const maxGrowthPerButton = 12; // CSS pixels

    function fit(row) {
        if (!row.clientWidth) return;
        // Measure natural widths again after each resize.
        row.classList.remove("quick-log-fitted");
        const ranked = Array.from(row.querySelectorAll("[data-rank]"))
            .sort((a, b) => Number(b.dataset.rank) - Number(a.dataset.rank));
        for (const group of row.children) group.hidden = false;
        for (const label of ranked) label.closest("button").hidden = false;

        for (const label of ranked) {
            if (row.scrollWidth <= row.clientWidth || label.dataset.rank === "0") break;
            const button = label.closest("button");
            button.hidden = true;
            const group = button.closest(".quick-log-category");
            group.hidden = !group.querySelector("button:not([hidden])");
        }

        const visible = row.querySelectorAll("button:not([hidden])");
        if (!visible.length) return;
        const last = visible[visible.length - 1];
        const free = row.getBoundingClientRect().right - last.getBoundingClientRect().right;
        if (free <= 0 || free > visible.length * maxGrowthPerButton) return;

        // Weight each category by its button count so every preset grows equally.
        for (const group of row.querySelectorAll(".quick-log-category:not([hidden])")) {
            group.style.setProperty("--preset-count", group.querySelectorAll("button:not([hidden])").length);
        }
        row.classList.add("quick-log-fitted");
    }

    const resize = new ResizeObserver(entries => {
        for (const entry of entries) fit(entry.target);
    });
    function observe(row) {
        resize.observe(row);
        fit(row);
    }
    // Dash mounts the editor on demand and can replace presets in an existing row.
    new MutationObserver(records => {
        const changed = new Set();
        for (const record of records) {
            const row = record.target.parentElement?.closest(".quick-log-row") ||
                record.target.closest?.(".quick-log-row");
            if (row) changed.add(row);
            for (const node of record.addedNodes) {
                if (node.matches?.(".quick-log-row")) changed.add(node);
                node.querySelectorAll?.(".quick-log-row").forEach(el => changed.add(el));
            }
        }
        changed.forEach(observe);
    }).observe(document.body, {childList: true, subtree: true, characterData: true});
    document.querySelectorAll(".quick-log-row").forEach(observe);
    document.fonts.ready.then(() => document.querySelectorAll(".quick-log-row").forEach(fit));
})();
