// Position each newly mounted calendar once. Minute updates preserve the user's scroll.
(function () {
    function initialize() {
        const current = document.querySelector(".day-now");
        if (current && !current.dataset.ready) {
            current.dataset.ready = "true";
            const scroller = current.closest(".day-scroll");
            const x = current.offsetLeft;
            if (x < scroller.scrollLeft + 6 || x > scroller.scrollLeft + scroller.clientWidth - 6) {
                scroller.scrollLeft = x - scroller.clientWidth / 2;
            }
        }
        const view = document.querySelector(".week-scroll");
        if (!view || view.dataset.ready) return;
        const day = view.querySelector(".week-day");
        if (!day) return;
        view.dataset.ready = "true";
        view.scrollTop = Number(view.dataset.hour) * day.offsetHeight / 24;
        const now = view.querySelector(".week-now");
        if (now) {
            const bounds = view.getBoundingClientRect();
            const marker = now.getBoundingClientRect();
            const header = view.querySelector(".week-heading").offsetHeight;
            if (marker.top < bounds.top + header + 12 || marker.top > bounds.bottom - 12) {
                view.scrollTop += marker.top - bounds.top - (view.clientHeight + header) / 2;
            }
            if (marker.right > bounds.right) view.scrollLeft += marker.right - bounds.right + 2;
        }
        function clearDetails() {
            const line = document.getElementById("week-inspect");
            if (line) line.textContent = "";
        }
        function inspect(event) {
            const block = event.target.closest(".week-block");
            const line = document.getElementById("week-inspect");
            if (line) line.textContent = block ? block.title : "";
        }
        view.addEventListener("mouseover", inspect);
        view.addEventListener("focusin", inspect);
        view.addEventListener("mouseleave", clearDetails);
        view.addEventListener("focusout", clearDetails);
    }
    new MutationObserver(initialize).observe(document.body, {childList: true, subtree: true});
    initialize();
})();

// Pass wall-clock minutes to Dash. The server owns date arithmetic and validation.
(function () {
    const snap = 15;
    const horizontal = day => day.classList.contains("day-strip");
    // Pointer coordinates use the visible range. Saved times remain minutes from midnight.
    const firstMinute = day => Number(day.dataset.first ?? 0);
    const lastMinute = day => Number(day.dataset.last ?? 1440);
    const minutes = (day, event) => {
        const bounds = day.getBoundingClientRect();
        const fraction = horizontal(day)
            ? (event.clientX - bounds.left) / bounds.width
            : (event.clientY - bounds.top) / bounds.height;
        const first = firstMinute(day);
        return first + Math.max(0, Math.min(1, fraction)) * (lastMinute(day) - first);
    };
    const time = n => [Math.floor(n / 60), n % 60].map(v => String(v).padStart(2, "0")).join(":");
    function previewRange(day, node, from, to) {
        const across = horizontal(day);
        const first = firstMinute(day);
        const last = lastMinute(day);
        const visibleStart = Math.max(first, from);
        const visibleEnd = Math.min(last, to);
        if (visibleEnd <= visibleStart) return node.remove();
        node.style[across ? "left" : "top"] = ((visibleStart - first) / (last - first) * 100) + "%";
        node.style[across ? "width" : "height"] = ((visibleEnd - visibleStart) / (last - first) * 100) + "%";
        const label = time(Math.floor(from)) + " – " + time(Math.floor(to));
        if (across) day.closest(".day-view").querySelector(".day-detail").textContent = label;
        else node.textContent = label;
        if (!node.isConnected) day.appendChild(node);
    }

    function inspectDay(day, block) {
        const line = day.closest(".day-view")?.querySelector(".day-detail");
        if (line) line.textContent = block?.title || "";
    }
    for (const name of ["mouseover", "focusin", "mouseout", "focusout"]) {
        document.addEventListener(name, event => {
            const block = event.target.closest(".day-strip .week-block");
            if (block) inspectDay(block, name.endsWith("out") ? null : block);
        });
    }
    function select(data) {
        window.dash_clientside.set_props("calendar-selection", {data: {...data, at: Date.now()}});
    }

    let dragged = null;
    document.addEventListener("keydown", event => {
        const page = document.getElementById("calendar-page");
        if (!page || event.defaultPrevented || event.altKey || event.shiftKey ||
            document.querySelector(".modal.show") || event.target.closest("input, textarea, select, [contenteditable], [role=combobox]")) return;
        const key = event.key.toLowerCase();
        let button;
        if (event.ctrlKey || event.metaKey) {
            if (key === "z") button = page.querySelector("#calendar-undo:enabled");
        } else if (key === "t") {
            button = page.querySelector("#calendar-today");
        } else if (key === "arrowleft" || key === "arrowright") {
            button = page.querySelector(".bi-chevron-" + key.slice(5)).closest("button");
        }
        if (button) {
            event.preventDefault();
            button.click();
        }
    });

    document.addEventListener("click", event => {
        const zoom = event.target.closest("#day-zoom");
        if (zoom) {
            const view = document.querySelector(".day-scroll");
            const center = (view.scrollLeft + view.clientWidth / 2) / view.scrollWidth;
            const enlarged = document.getElementById("day-timeline").classList.toggle("enlarged");
            zoom.setAttribute("aria-pressed", String(enlarged));
            zoom.classList.toggle("active", enlarged);
            const marker = view.querySelector(".day-now");
            const target = enlarged && marker ? marker.offsetLeft : center * view.scrollWidth;
            view.scrollLeft = target - view.clientWidth / 2;
            return;
        }
        const header = event.target.closest("button.week-heading");
        if (header) {
            window.dash_clientside.set_props("calendar-jump", {data: {day: header.dataset.date, at: Date.now()}});
        }
        if (event.target.closest("#calendar-today")) {
            document.querySelector(".week-now")?.scrollIntoView({block: "center", inline: "nearest"});
        }
        const block = event.target.closest(".week-block");
        if (!block || block === dragged) return;
        if (block.classList.contains("running")) document.getElementById("current-task-edit").click();
        else select({task_id: Number(block.dataset.task)});
    });

    // Work in minutes from the first midnight so either half of an overnight task
    // can be grabbed without losing the part outside the displayed day.
    function adjust(event, block, day) {
        const view = day.closest(".week-scroll, .day-scroll");
        const days = horizontal(day) ? [day] : Array.from(view.querySelectorAll(".week-day"));
        const offset = days.indexOf(day) * 1440;
        const origin = offset + minutes(day, event);
        const start = offset + Number(block.dataset.startMinute);
        const end = offset + Number(block.dataset.endMinute);
        const action = event.target.dataset.edge || "move";
        const previews = days.map(() => {
            const node = document.createElement("div");
            node.className = "week-selection";
            return node;
        });
        let active = false;
        let cancelled = false;
        function target(e) {
            const bounds = view.getBoundingClientRect();
            if (e.clientY > bounds.bottom || e.clientX > bounds.right || e.clientX < bounds.left) return null;
            if (horizontal(day)) {
                if (e.clientY < day.getBoundingClientRect().top) return null;
            } else if (e.clientY < view.querySelector(".week-heading").getBoundingClientRect().bottom ||
                       e.clientX < view.querySelector(".week-hours").getBoundingClientRect().right) return null;
            const index = days.findIndex(column => {
                const rect = column.getBoundingClientRect();
                return e.clientX >= rect.left && e.clientX <= rect.right;
            });
            if (index < 0) return null;
            const pointer = index * 1440 + minutes(days[index], e);
            const value = Math.round((action === "move" ? pointer - origin + start : pointer) / snap) * snap;
            const from = action === "end" ? start : value;
            const to = action === "move" ? value + (end - start) : action === "end" ? value : end;
            return from < to ? {from, to, value} : null;
        }
        function move(e) {
            if (e.pointerId !== event.pointerId) return;
            if (cancelled) return;
            if (!active && Math.hypot(e.clientX - event.clientX, e.clientY - event.clientY) < 5) return;
            active = true;
            block.classList.add("dragging");
            const range = target(e);
            previews.forEach((node, i) => {
                if (!range) return node.remove();
                const from = Math.max(0, range.from - i * 1440);
                const to = Math.min(1440, range.to - i * 1440);
                if (from >= to) return node.remove();
                previewRange(days[i], node, from, to);
            });
        }
        function escape(e) {
            if (e.key === "Escape") {
                active = true;
                cancelled = true;
                previews.forEach(node => node.remove());
                block.classList.remove("dragging");
            }
        }
        function finish(e) {
            if (e.pointerId !== undefined && e.pointerId !== event.pointerId) return;
            document.removeEventListener("keydown", escape);
            block.removeEventListener("pointermove", move);
            block.removeEventListener("pointerup", finish);
            block.removeEventListener("lostpointercapture", finish);
            if (!active) return;
            block.classList.remove("dragging");
            previews.forEach(node => node.remove());
            inspectDay(day, null);
            dragged = block;
            setTimeout(() => { dragged = null; }, 0);
            if (cancelled || e.type !== "pointerup") return;
            const range = target(e);
            if (!range) return;
            const index = Math.floor(range.value / 1440);
            const date = new Date(days[0].dataset.date + "T00:00:00Z");
            date.setUTCDate(date.getUTCDate() + index);
            window.dash_clientside.set_props("calendar-change", {data: {
                action, day: date.toISOString().slice(0, 10), minute: range.value - index * 1440,
                task_id: Number(block.dataset.task), expected: [block.dataset.start, block.dataset.end],
                at: Date.now()
            }});
        }
        block.setPointerCapture(event.pointerId);
        block.addEventListener("pointermove", move);
        block.addEventListener("pointerup", finish);
        block.addEventListener("lostpointercapture", finish);
        document.addEventListener("keydown", escape);
    }

    document.addEventListener("pointerdown", event => {
        const day = event.target.closest(".week-day, .day-strip");
        if (!day || event.button !== 0 || !event.isPrimary) return;
        const block = event.target.closest(".week-block");
        if (block) {
            if (!block.classList.contains("running")) adjust(event, block, day);
            return;
        }
        const origin = minutes(day, event);
        const preview = document.createElement("div");
        preview.className = "week-selection";
        day.setPointerCapture(event.pointerId);

        function range(e) {
            const first = Math.ceil(firstMinute(day) / snap) * snap;
            const last = Math.floor(lastMinute(day) / snap) * snap;
            const start = Math.max(first, Math.min(last - snap, Math.floor(origin / snap) * snap));
            const delta = horizontal(day) ? e.clientX - event.clientX : e.clientY - event.clientY;
            if (Math.abs(delta) < 5) return [start, horizontal(day) ? Math.min(start + 30, last) : start + 30];
            const snapped = value => Math.max(first, Math.min(last, Math.round(value / snap) * snap));
            const anchor = snapped(origin);
            const end = snapped(minutes(day, e));
            if (anchor === end) return [start, start + snap];
            return [Math.min(anchor, end), Math.max(anchor, end)];
        }
        function move(e) {
            if (e.pointerId !== event.pointerId) return;
            const [start, end] = range(e);
            previewRange(day, preview, start, end);
        }
        function finish(e) {
            if (e.pointerId !== event.pointerId) return;
            day.removeEventListener("pointermove", move);
            day.removeEventListener("pointerup", finish);
            day.removeEventListener("lostpointercapture", finish);
            preview.remove();
            inspectDay(day, null);
            if (e.type !== "pointerup") return;
            const [start, end] = range(e);
            select({day: day.dataset.date, start, end});
        }
        day.addEventListener("pointermove", move);
        day.addEventListener("pointerup", finish);
        day.addEventListener("lostpointercapture", finish);
    });
})();
