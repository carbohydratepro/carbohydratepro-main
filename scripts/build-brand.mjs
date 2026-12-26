// ロゴの原本を残し、HTML と Web App Manifest 用のサイズ別配信ファイルだけを生成する。
// 再生成時のみ Playwright の Chromium が必要。
import { chromium } from 'playwright';
import { readFile, writeFile } from 'node:fs/promises';
const assets = new URL('../static/app/', import.meta.url);
const browser = await chromium.launch();
try {
    const page = await browser.newPage();
    for (const [name, sizes] of [['rice-icon-mono', [80, 128]], ['rice-icon', [32, 180, 192, 512]]]) {
        const source = await readFile(new URL(name + '.png', assets), 'base64');
        for (const size of sizes) {
            const png = await page.evaluate(async ({source, size}) => {
                const image = new Image();
                image.src = 'data:image/png;base64,' + source;
                await image.decode();
                const canvas = document.createElement('canvas');
                canvas.width = canvas.height = size;
                const ctx = canvas.getContext('2d');
                ctx.imageSmoothingQuality = 'high';
                ctx.drawImage(image, 0, 0, size, size);
                return canvas.toDataURL().split(',')[1];
            }, {source, size});
            await writeFile(new URL(name + '-' + size + '.png', assets), png, 'base64');
        }
    }
} finally {
    await browser.close();
}
