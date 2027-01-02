document.querySelectorAll<HTMLCanvasElement>('canvas[data-source]').forEach(canvas=>{
    if (!canvas.dataset.source) return;
    const source = document.getElementById(canvas.dataset.source);
    if (source?.textContent) Workspace.preview(canvas,JSON.parse(source.textContent));
});
