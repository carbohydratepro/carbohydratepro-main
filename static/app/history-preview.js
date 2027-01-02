"use strict";
document.querySelectorAll('canvas[data-source]').forEach(canvas => {
    if (!canvas.dataset.source)
        return;
    const source = document.getElementById(canvas.dataset.source);
    if (source === null || source === void 0 ? void 0 : source.textContent)
        Workspace.preview(canvas, JSON.parse(source.textContent));
});
