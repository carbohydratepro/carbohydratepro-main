import ts from 'typescript';

function assertion(node) {
    return ts.isAsExpression(node) || ts.isTypeAssertionExpression(node);
}

function ungroup(node) {
    while (ts.isParenthesizedExpression(node)) node = node.expression;
    return node;
}

export function inspectProgram(program, add) {
    const checker = program.getTypeChecker();
    for (const diagnostic of ts.getPreEmitDiagnostics(program)) {
        const {file, start, messageText, code} = diagnostic;
        const line = file && start !== undefined ? file.getLineAndCharacterOfPosition(start).line + 1 : 1;
        add('TS' + code, file?.fileName ?? 'tsconfig.json', line, ts.flattenDiagnosticMessageText(messageText, '\n'));
    }
    for (const name of program.getRootFileNames()) {
        const source = program.getSourceFile(name);
        if (!source) throw Error('TypeScript source missing ' + name);
        function visit(node) {
            const flag = (rule, message) => {
                const line = source.getLineAndCharacterOfPosition(node.getStart(source)).line + 1;
                add(rule, name, line, message);
            };
            if (ts.isNonNullExpression(node)) flag('non-null-assertion', 'Check for a missing value first');
            if (node.kind === ts.SyntaxKind.AnyKeyword) flag('any', 'Explicit any');
            if (ts.isVariableDeclaration(node) && node.initializer && !node.type && ts.isIdentifier(node.name) &&
                (checker.getTypeAtLocation(node.name).flags & ts.TypeFlags.Any)) {
                flag('inferred-any', 'Variable inferred as any');
            }
            if (assertion(node)) {
                const inner = ungroup(node.expression);
                if (assertion(inner) && inner.type.kind === ts.SyntaxKind.UnknownKeyword) {
                    flag('double-assertion', 'Double assertion via unknown');
                }
            }
            ts.forEachChild(node, visit);
        }
        visit(source);
    }
}
