// Report the whole repository. Keep legacy findings separate by file and rule.
import { spawnSync } from 'node:child_process';
import { readFileSync, writeFileSync, readdirSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { tmpdir } from 'node:os';
import ts from 'typescript';
import { inspectProgram } from './typescript-quality.mjs';

const baseline = 'quality-baseline.json';
const update = process.argv.includes('--write-baseline');
const strict = process.argv.includes('--strict');
const roots = ['app', 'auth_app', 'project', 'scripts', 'tests'];
const files = (dir, suffix) => readdirSync(dir, { recursive: true, withFileTypes: true })
    .filter(x => x.isFile() && x.name.endsWith(suffix))
    .map(x => join(x.parentPath, x.name))
    .filter(x => !x.split(sep).includes('migrations'));
const python = [...roots.flatMap(d => files(d, '.py')), 'manage.py'].sort();
const html = ['app/templates','auth_app/templates','templates'].flatMap(d => files(d, '.html')).sort();
const interpreter = spawnSync(process.env.PYTHON || 'python', ['-c', 'import sys; print(sys.executable)'], {encoding: 'utf8'});
if (interpreter.status !== 0 || !interpreter.stdout.trim()) throw Error('Python interpreter unavailable');
const executable = interpreter.stdout.trim();
const env = {
    ...process.env,
    DJANGO_SETTINGS_MODULE: 'project.settings.test', APP_LOG_DIR: tmpdir(),
    SECRET_KEY: 'quality-local', ALLOWED_HOSTS: '127.0.0.1,localhost,testserver',
    DB_HOST: '127.0.0.1', DB_PORT: '1', DB_USER: 'quality', DB_NAME: 'quality', DB_PASS: 'unused',
};
const findings = [];
function add(tool, rule, path, line, text) {
    findings.push({tool, rule, path: relative(process.cwd(), path).split(sep).join('/'), line, text: text.split('\n')[0]});
}
function check(tool, command, args, validStatus = [0, 1]) {
    const run = spawnSync(command, args, { env, encoding:'utf8', maxBuffer: 64 * 1024 * 1024 });
    if (run.error) throw run.error;
    if (run.stderr.trim()) console.error(run.stderr.trim().slice(0, 2000));
    if (!validStatus.includes(run.status)) throw Error(tool + ' failed to run (' + run.status + ')');
    const data = JSON.parse(run.stdout);
    if (run.status !== 0 && !data.length && !data.summary?.errorCount && !data.runs?.[0]?.results?.length) {
        throw Error(tool + ' failed without producing diagnostics');
    }
    return data;
}
function typescript(configFile) {
    const {config, error} = ts.readConfigFile(configFile, ts.sys.readFile);
    if (error) throw Error(error.messageText);
    const {fileNames, options, errors} = ts.parseJsonConfigFileContent(config, ts.sys, process.cwd());
    const required = ['noUncheckedIndexedAccess', 'exactOptionalPropertyTypes', 'noImplicitReturns',
        'noFallthroughCasesInSwitch', 'noImplicitOverride'];
    if (errors.length || !fileNames.length || !options.strict ||
        (configFile === 'tsconfig.json' && required.some(key => !options[key]))) {
        throw Error('TypeScript strict configuration missing in ' + configFile);
    }
    const program = ts.createProgram(fileNames, options);
    inspectProgram(program, (rule, path, line, text) => add('TypeScript', rule, path, line, text));
}

typescript('tsconfig.json');
typescript('tsconfig.e2e.json');
const pyright = check('Pyright', 'pyright', ['--pythonpath', executable, '--outputjson', ...roots, 'manage.py']);
if (pyright.summary.filesAnalyzed !== python.length + roots.flatMap(d => files(d, '.pyi')).length) throw Error('Unexpected Pyright file count');
for (const d of pyright.generalDiagnostics) add('Pyright', d.rule || d.severity, d.file, d.range.start.line+1, d.message);
const ruff = check('Ruff', executable, ['-m','ruff','check','--no-cache','--output-format=json', ...python]);
for (const d of ruff) add('Ruff', d.code, d.filename, d.location.row, d.message);
const lint = check('djLint', executable, ['-m','djlint','--lint','--sarif',...html]);
for (const d of lint.runs[0].results) {
    const loc = d.locations[0].physicalLocation;
    add('djLint', d.ruleId, loc.artifactLocation.uri, loc.region.startLine, d.message.text);
}
const pylint = check('Pylint', executable, ['-m','pylint','-j','1','--enable=all','--output-format=json',...python],
    Array.from({length:16},(_,i)=>i*2));
for (const d of pylint) add('Pylint', d['message-id'], d.path, d.line, d.symbol + ' ' + d.message);
const actual = {};
const prior = strict || update ? {} : JSON.parse(readFileSync(baseline,'utf8'));
let errors = 0;
for (const {tool,rule,path,line,text} of findings) {
    const key = tool + '/' + rule;
    const counts = (actual[path] ??= {});
    counts[key] = (counts[key] || 0) + 1;
    const required = tool === 'TypeScript' ||
        (tool === 'Ruff' && /^(ANN|F401|F811|F82|F841|E9|invalid-syntax)/.test(rule)) ||
        (tool === 'Pylint' && /^[FE]/.test(rule)) ||
        tool === 'djLint' ||
        (tool === 'Pyright' && ['reportUndefinedVariable', 'reportPossiblyUnboundVariable', 'reportMissingParameterType',
            'reportUnusedVariable', 'reportUnusedImport'].includes(rule));
    if (required || (!update && counts[key] > (prior[path]?.[key] || 0))) {
        if (errors++ < 100) console.error(path + ':' + line, key, text.slice(0, 160));
    }
}
for (const tool of ['TypeScript','Ruff','Pylint','Pyright','djLint']) {
    console.log(tool, findings.filter(d=>d.tool===tool).length);
}
if (process.argv.includes('--report')) {
    // Exclude diagnostic messages, which can include literal values from source files.
    const rows = findings.map(({tool, rule, path, line}) => ({tool, rule, path, line}));
    writeFileSync('quality-findings.json', JSON.stringify(rows, null, 2) + '\n', { flag: 'wx' });
}
if (errors) {
    console.error(errors, 'blocking diagnostics');
    process.exitCode=1;
} else if (update) {
    const sorted = Object.keys(actual).sort().map(path =>
        '  ' + JSON.stringify(path) + ': ' + JSON.stringify(Object.fromEntries(Object.entries(actual[path]).sort())));
    writeFileSync(baseline, '{\n' + sorted.join(',\n') + '\n}\n');
} else if (!strict) {
    console.log('No increases by file and rule. Use --strict to fail on remaining findings.');
}
