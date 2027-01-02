import {strict as assert} from 'node:assert';
import {test} from 'node:test';
import ts from 'typescript';
import {inspectProgram} from '../typescript-quality.mjs';

function inspect(input) {
    const options = {strict: true, noEmit: true, types: [], target: ts.ScriptTarget.ES2022, skipLibCheck: true};
    const host = ts.createCompilerHost(options);
    const getSourceFile = host.getSourceFile.bind(host);
    const fixture = 'quality-fixture.ts';
    host.getSourceFile = (name, ...args) => name === fixture
        ? ts.createSourceFile(name, input, options.target, true)
        : getSourceFile(name, ...args);
    const findings = [];
    inspectProgram(ts.createProgram([fixture], options, host), (rule, name, line) => {
        findings.push([rule, name, line]);
    });
    return findings;
}

test('型検査のエラー、any、非null断定を行番号付きで検出する', () => {
    const rows = inspect([
        'const bad: number = "1";',
        'const explicit: any = 1;',
        'const parsed = JSON.parse("1");',
        'declare const maybe: string | null;',
        'const unsafe = maybe!;',
    ].join('\n'));
    assert.deepEqual(rows.map(([rule,,line]) => [rule, line]), [
        ['TS2322', 1], ['any', 2], ['inferred-any', 3], ['non-null-assertion', 5],
    ]);
});

test('括弧や別の記法で囲んだ二重の型断定も検出する', () => {
    const rows = inspect('const a = (1 as unknown) as string; const b = <number>(<unknown>"1");');
    assert.deepEqual(rows.map(([rule]) => rule), ['double-assertion', 'double-assertion']);
});

test('外部入力の型を検証してから使う処理を受け入れる', () => {
    assert.deepEqual(inspect('const value: unknown = JSON.parse("1"); if (typeof value === "number") value.toFixed();'), []);
});
