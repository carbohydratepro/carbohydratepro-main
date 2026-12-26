// 固定済みnpm依存から配信用ファイルを作る。アプリコードはsrc/tsで管理する。
import { mkdir, readFile, writeFile, copyFile } from 'node:fs/promises';

const destination = new URL('../static/app/vendor/', import.meta.url);
await mkdir(destination, { recursive: true });
const source = await readFile(new URL('../node_modules/chart.js/dist/chart.umd.js', import.meta.url), 'utf8');
await writeFile(new URL('chart.umd.js', destination), source.replace(/\/\/# sourceMappingURL=.*$/gm, '').trimEnd() + '\n');
await copyFile(new URL('../node_modules/chart.js/LICENSE.md', import.meta.url), new URL('chart-LICENSE.md', destination));

// ライセンスも配信し、外部のソースマップは参照しない。
const moduleFile = path => new URL('../node_modules/' + path, import.meta.url);
for (const [path, name] of [
    ['bootstrap/dist/css/bootstrap.min.css', 'bootstrap.min.css'],
    ['bootstrap/dist/js/bootstrap.bundle.min.js', 'bootstrap.bundle.min.js'],
    ['jquery/dist/jquery.min.js', 'jquery.min.js'],
]) {
    const text = await readFile(moduleFile(path), 'utf8');
    await writeFile(new URL(name, destination), text.replace(/^(?:\/\/|\/\*)# sourceMappingURL=.*$/gm, '').trimEnd() + '\n');
}
for (const [path, name] of [
    ['bootstrap/LICENSE', 'bootstrap-LICENSE.txt'],
    ['jquery/LICENSE.txt', 'jquery-LICENSE.txt'],
    ['@fortawesome/fontawesome-free/LICENSE.txt', 'fontawesome-LICENSE.txt'],
]) await copyFile(moduleFile(path), new URL(name, destination));
const popper = await readFile(moduleFile('popper.js/dist/umd/popper.js'), 'utf8');
await writeFile(new URL('popper-LICENSE.txt', destination), popper.slice(0, popper.indexOf('*/') + 2) + '\n');
