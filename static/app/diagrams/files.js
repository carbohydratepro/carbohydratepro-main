"use strict";
var Workspace;
(function (Workspace) {
    function download(name, file) {
        const a = document.createElement('a');
        a.href = URL.createObjectURL(file);
        a.download = name.replace(/[\\/:*?"<>|\u202a-\u202e]/g, '_');
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    }
    function backup(doc) {
        download(doc.title + '.workspace.json', new Blob([JSON.stringify(doc)], { type: 'application/json' }));
    }
    Workspace.backup = backup;
    // 画像だけを埋め込む1ページのPDF。タイトルや入力文はPDF命令に渡さない。
    async function pdf(jpeg, w, h, vertical) {
        const [pw, ph] = vertical ? [595, 842] : [842, 595];
        const z = Math.min((pw - 36) / w, (ph - 36) / h);
        const stream = 'q\n' +
            [w * z, 0, 0, h * z, (pw - w * z) / 2, (ph - h * z) / 2].map((v) => v.toFixed(4)).join(' ') +
            ' cm\n/Im Do\nQ\n';
        const chunks = ['%PDF-1.4\n'];
        const offsets = [];
        function object(data) {
            offsets.push(new Blob(chunks).size);
            chunks.push(offsets.length + ' 0 obj\n', ...data, '\nendobj\n');
        }
        object(['<< /Type /Catalog /Pages 2 0 R >>']);
        object(['<< /Type /Pages /Kids [3 0 R] /Count 1 >>']);
        object([
            '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ' +
                pw +
                ' ' +
                ph +
                '] /Resources << /XObject << /Im 4 0 R >> >> /Contents 5 0 R >>',
        ]);
        object([
            '<< /Type /XObject /Subtype /Image /Width ' +
                w +
                ' /Height ' +
                h +
                ' /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ' +
                jpeg.size +
                ' >>\nstream\n',
            jpeg,
            '\nendstream',
        ]);
        object(['<< /Length ' + stream.length + ' >>\nstream\n' + stream + 'endstream']);
        const start = new Blob(chunks).size;
        chunks.push('xref\n0 6\n0000000000 65535 f \n', ...offsets.map((n) => String(n).padStart(10, '0') + ' 00000 n \n'), 'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n' + start + '\n%%EOF\n');
        return new Blob(chunks, { type: 'application/pdf' });
    }
    function preview(canvas, doc) {
        const ctx = Workspace.drawingContext(canvas);
        const map = Workspace.indexOf(doc.items), b = Workspace.area(doc.items, map);
        const scale = Math.min(2, (canvas.width - 40) / (b.w || 1), (canvas.height - 40) / (b.h || 1));
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.save();
        ctx.translate(canvas.width / 2, canvas.height / 2);
        ctx.scale(scale, scale);
        ctx.translate(-Workspace.center(b).x, -Workspace.center(b).y);
        Workspace.paint(ctx, doc.items, map);
        ctx.restore();
    }
    Workspace.preview = preview;
    function output(doc, ids) {
        const ui = Workspace.dialog('output'), format = Workspace.field('format'), selection = Workspace.field('selection');
        const items = Workspace.subset(doc.items, ids);
        selection.disabled = !items.length;
        selection.checked = false;
        const save = Workspace.field('download');
        function settings() {
            const json = format.value === 'json', png = format.value === 'png';
            const list = selection.checked ? items : doc.items;
            const map = Workspace.indexOf(list), b = Workspace.area(list, map);
            const scale = png ? Number(Workspace.field('scale').value) : Math.min(2, 2400 / (Math.max(b.w, b.h) + 80));
            const w = Math.ceil((b.w + 80) * scale), h = Math.ceil((b.h + 80) * scale);
            Workspace.el('png').hidden = !png;
            Workspace.el('pdf').hidden = format.value !== 'pdf';
            Workspace.el('image').hidden = json;
            Workspace.el('plain').hidden = !json;
            const transparent = png && Workspace.field('transparent').checked;
            Workspace.field('export-grid').disabled = transparent;
            const tooBig = w > 8192 || h > 8192 || w * h > 16000000;
            save.disabled = !json && (tooBig || !list.length);
            Workspace.el('estimate').textContent = json
                ? Workspace.size(JSON.stringify(doc)) + ' バイト'
                : !list.length
                    ? '図形を追加してください。'
                    : tooBig
                        ? '出力上限を超えます。倍率か範囲を小さくしてください。'
                        : w + ' × ' + h + ' px';
            return { list, map, b, scale, w, h, transparent };
        }
        ui.onchange = settings;
        save.onclick = async () => {
            if (format.value === 'json') {
                backup(doc);
                ui.close();
                return;
            }
            const { list, map, b, scale, w, h, transparent } = settings();
            if (save.disabled)
                return;
            save.disabled = true;
            const canvas = document.createElement('canvas');
            try {
                canvas.width = w;
                canvas.height = h;
                const ctx = Workspace.drawingContext(canvas);
                if (!transparent) {
                    ctx.fillStyle = '#fff';
                    ctx.fillRect(0, 0, w, h);
                }
                ctx.scale(scale, scale);
                ctx.translate(40 - b.x, 40 - b.y);
                if (!transparent && Workspace.field('export-grid').checked)
                    Workspace.grid(ctx, { x: b.x - 40, y: b.y - 40, w: w / scale, h: h / scale }, scale);
                Workspace.paint(ctx, list, map);
                const print = format.value === 'pdf', vertical = Workspace.field('vertical').checked;
                const blob = await new Promise((ok, fail) => canvas.toBlob((f) => (f ? ok(f) : fail()), print ? 'image/jpeg' : 'image/png', 0.95));
                download(doc.title + (print ? '.pdf' : '.png'), print ? await pdf(blob, w, h, vertical) : blob);
                ui.close();
            }
            catch (_a) {
                Workspace.el('estimate').textContent = '作成できませんでした。倍率か範囲を小さくしてください。';
            }
            finally {
                canvas.width = 0;
                save.disabled = false;
            }
        };
        settings();
        ui.showModal();
    }
    Workspace.output = output;
})(Workspace || (Workspace = {}));
