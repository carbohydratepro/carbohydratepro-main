document.querySelectorAll<HTMLCanvasElement>('canvas[data-source]').forEach(canvas=>{
    const source = document.getElementById(canvas.dataset.source!);
    if (source?.textContent) Workspace.preview(canvas,JSON.parse(source.textContent));
});
