(function () {
    const clientside = window.dash_clientside = window.dash_clientside || {};
    clientside.taskSuggestions = {
        activities(subcategory, options) {
            const key = (subcategory || "").trim().toLowerCase();
            const labels = options && options[key];
            if (!Array.isArray(labels)) return [];
            return labels.map(value => ({
                namespace: "dash_html_components",
                type: "Option",
                props: {value}
            }));
        }
    };
})();
