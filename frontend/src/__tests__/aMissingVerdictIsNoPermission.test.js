/**
 * No file of the client reads a missing Guardian verdict as "can proceed".
 *
 * Five places did: a hook, a badge, a report display, the ANOVA module and the test service
 * each put `true` where the answer held no `can_proceed`, or where no answer came at all. A check
 * that was never made then read as one that had passed. This test reads every source file of the
 * client, comments left out, and fails on the forms in which that was written.
 */

const fs = require('fs');
const path = require('path');

const SRC_DIR = path.join(__dirname, '..');

const FORMS = [
  [/can_?[pP]roceed\s*\?\?\s*true/, 'a missing verdict is replaced by true'],
  [/can_?[pP]roceed\s*\|\|\s*true/, 'a missing or false verdict is replaced by true'],
  [/can_?[pP]roceed\s*!==?\s*false/, 'everything but false is taken for a permission'],
  [/canProceed\s*=\s*true\s*[,)]/, 'the verdict defaults to true'],
  [/canProceed:\s*true\b/, 'a verdict of true is written by the client itself'],
  // and a score that the answer does not give is not replaced by a number
  [/confidence_?[sS]core\s*(\?\?|\|\|)\s*\(?\d/, 'a missing score is replaced by a number'],
  [/confidence_?[sS]core\s*=\s*\d+(\.\d+)?\s*[,)}]/, 'the score defaults to a number'],
];

function stripComments(src) {
  return src
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
    .replace(/(^|[^:])\/\/[^\n]*/g, '$1');
}

function collectSourceFiles(dir) {
  const out = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      if (['node_modules', 'build', '__tests__', '__mocks__', 'fixtures'].includes(entry.name)) continue;
      out.push(...collectSourceFiles(full));
    } else if (/\.(js|jsx|ts|tsx)$/.test(entry.name) && !/\.test\.(js|jsx|ts|tsx)$/.test(entry.name)) {
      out.push(full);
    }
  }
  return out;
}

describe('a missing Guardian verdict is no permission', () => {
  const files = collectSourceFiles(SRC_DIR);

  it('reads the source files of the client', () => {
    expect(files.length).toBeGreaterThan(300);
    const names = files.map((file) => path.relative(SRC_DIR, file));
    for (const known of ['components/Guardian/theAnswer.js', 'components/Guardian/GuardiansAnswer.jsx', 'components/Guardian/TheTestDoesNotRun.jsx',
      'components/Guardian/GuardianWarning.jsx', 'modules/ANOVACompleteModule.jsx', 'services/StatisticalTestService.js']) {
      expect(names).toContain(known);
    }
  });

  it('finds the forms where they are written', () => {
    for (const written of ['canProceed: response.can_proceed ?? true,', 'canProceed={report.can_proceed || true}',
      'canProceed: response.data.can_proceed !== false,', '  canProceed = true,', 'return { canProceed: true };',
      'confidenceScore: response.confidence_score ?? 0,', '  confidenceScore = 0,', '    confidence_score = 0,',
      'confidenceScore={(guardianReport.confidence_score ?? 0) * 100}', 'const score = report.confidence_score || 1.0;']) {
      expect(FORMS.some(([form]) => form.test(written))).toBe(true);
    }
    for (const allowed of ['canProceed: response.can_proceed ?? null,', 'canProceed: response.data.can_proceed === true,', '  canProceed = null,',
      'if (canProceed !== true) {', 'if (guardianProps.canProceed === false) {', 'confidenceScore: response.confidence_score ?? null,',
      '  confidenceScore = null,', "typeof guardianReport.confidence_score === 'number' ? guardianReport.confidence_score * 100 : null"]) {
      expect(FORMS.some(([form]) => form.test(allowed))).toBe(false);
    }
  });

  it('no source file holds one of the forms', () => {
    const found = [];
    for (const file of files) {
      const source = stripComments(fs.readFileSync(file, 'utf8'));
      source.split('\n').forEach((line, index) => {
        for (const [form, what] of FORMS) {
          if (form.test(line)) found.push(`${path.relative(SRC_DIR, file)}:${index + 1}: ${what}: ${line.trim()}`);
        }
      });
    }
    expect(found).toEqual([]);
  });
});
