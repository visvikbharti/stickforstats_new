import fs from 'fs';
import path from 'path';

/**
 * "Expert Mode" let a result through that a critical finding held back. No finding holds a result back any more, so the
 * mode is gone, and with it every sentence that says that a finding stops a test. This reads every file of the client.
 */
const SOURCES = path.join(__dirname, '..', '..');
const files = (folder) => fs.readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
  const full = path.join(folder, entry.name);
  if (entry.isDirectory()) return entry.name === '__tests__' ? [] : files(full);
  return /\.(js|jsx)$/.test(entry.name) && !/\.test\./.test(entry.name) ? [full] : [];
});

const WORDS = [
  /expert[ _-]?mode/i, /protected mode/i, /shouldBlock/, /isTestBlocked/, /test execution blocked/i, /expert_overrides/,
  /block(s|ed|ing)? (the |a |an |this |inappropriate )(test|analysis|calculation|t-test|ANOVA)/i,
  /do not proceed with this test/i,
];

it('no file of the client names the mode, or says that a finding stops a test', () => {
  const all = files(SOURCES);
  expect(all.length).toBeGreaterThan(400);
  const named = all.flatMap((file) => {
    const text = fs.readFileSync(file, 'utf8');
    return WORDS.filter((word) => word.test(text)).map((word) => `${path.relative(SOURCES, file)}: ${word}`);
  });
  expect(named).toEqual([]);
});
