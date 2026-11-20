/**
 * What the genomics page shows of an analysis: one test for every gene, and Guardian's one
 * decision for the matrix.
 *
 * The page used to describe a choice of test gene by gene ("Guardian switched 2 of 3 genes away
 * from Student's t-test"), a confidence score per gene that was the module's own, and it showed a
 * gene that had not been tested as "NS", not significant. The server no longer does the first two,
 * and says of the third that it was not computed.
 *
 * The answer rendered here is the server's own (fixtures/genomicsAnswers.json, captured from the
 * route; a test of the server posts the captured request again and compares). Its five genes: two
 * that differ, one that does not, one that is silent in the reference group (no fold change on a
 * linear scale), and one with the same value in every sample (no test).
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, within } from '@testing-library/react';
import GenomicsAnalysisPage from '../GenomicsAnalysisPage';
import { describeTestUsed, nameOfTest } from '../../utils/genomicsTestUsed';
import captured from './fixtures/genomicsAnswers.json';

// Each test renders the whole page and waits on its data flow (FileReader, mocked API) for up to
// 5 s per step. Jest's default budget is 5 s for the whole test, which ran out under a loaded
// full-suite run ("Exceeded timeout of 5000 ms"), and CI runners can be slower.
jest.setTimeout(30000);

jest.mock('recharts', () => {
  const Stub = ({ children }) => <div>{children}</div>;
  return {
    ScatterChart: Stub, Scatter: Stub, XAxis: Stub, YAxis: Stub, CartesianGrid: Stub,
    Tooltip: Stub, ResponsiveContainer: Stub, ReferenceLine: Stub, Cell: Stub,
  };
});

const ANSWER = captured.tested.answer;
const originalFetch = global.fetch;
afterEach(() => {
  global.fetch = originalFetch;
});

const showResults = async (answer = ANSWER) => {
  global.fetch = jest.fn(async () => ({ ok: true, json: async () => answer }));
  render(<GenomicsAnalysisPage />);
  const file = new File([captured.csv], 'matrix.csv', { type: 'text/csv' });
  fireEvent.change(screen.getByLabelText(/choose csv file/i), { target: { files: [file] } });
  // FileReader is asynchronous; under a loaded test run the step change can exceed the default
  // 1 s wait.
  await screen.findByText('Configure Groups', {}, { timeout: 5000 });
  fireEvent.click(screen.getByLabelText('Every sample comes from a different subject (patient, animal or culture)'));
  fireEvent.click(screen.getByRole('button', { name: /run differential expression/i }));
  await screen.findByText(/Gene Results/, {}, { timeout: 5000 });
};

test('the fixture is the kind of answer these tests are about', () => {
  expect(ANSWER.summary).toMatchObject({ test: 'welch_t', n_genes: 5, n_tested: 4, n_not_computed: 1, n_significant: 3 });
  const byName = Object.fromEntries(ANSWER.gene_results.map((gene) => [gene.gene_name, gene]));
  expect(byName.FLAT).toMatchObject({ test_failed: true, significant: null, adjusted_p_value: null });
  expect(byName.SILENT).toMatchObject({ test_failed: false, significant: true, log2_fold_change: null });
  expect(byName.SAME.significant).toBe(false);
});

test('the page says what it does, in words that are true of the server', () => {
  render(<GenomicsAnalysisPage />);
  const description = screen.getByTestId('page-description');
  expect(description).toHaveTextContent(
    "Every gene gets the same test, Welch's t-test, with Benjamini-Hochberg correction over the genes."
  );
  expect(description).toHaveTextContent(
    'No gene is moved to another test, and when the samples do not allow the test, no gene is tested and the page says why.'
  );
  expect(description).not.toHaveTextContent(/Mann-Whitney|Student|per gene|normality/i);
});

describe('an analysis in which the genes were tested', () => {
  test('the summary: the one test, the genes that were tested, and those that were not', async () => {
    await showResults();
    expect(screen.getByTestId('the-one-test')).toHaveTextContent("Welch's t-test");
    expect(screen.getByTestId('card-genes-tested')).toHaveTextContent(/^Genes Tested4/);
    expect(screen.getByTestId('not-computed-count')).toHaveTextContent('1 could not be computed and have no p-value');
    expect(screen.getByTestId('card-significant')).toHaveTextContent(/^Significant \(FDR < 0\.05\)3$/);
    expect(screen.getByTestId('card-total-genes')).toHaveTextContent(/^Total Genes5$/);
    expect(screen.getByText('treatment against control')).toBeInTheDocument();
  });

  test('Guardian is shown as one decision for the matrix, in the words of the server', async () => {
    await showResults();
    const summary = screen.getByTestId('guardian-summary');
    expect(within(summary).getByText('Guardian: one decision for the whole matrix')).toBeInTheDocument();
    expect(screen.getByTestId('guardian-decision')).toHaveTextContent(ANSWER.guardian_summary.reason);
    expect(screen.getByTestId('guardian-decision')).toHaveTextContent(
      "Welch's t-test for every feature. No feature is switched to another test."
    );
    expect(screen.getByTestId('guardian-unit')).toHaveTextContent('declared: every sample comes from a different subject');
    // nobody declared what the values are, and they are whole numbers: the server points it out
    expect(screen.getByTestId('guardian-outcome-type')).toHaveTextContent(ANSWER.outcome_type_note);
    expect(screen.getByTestId('guardian-outcome-type')).toHaveTextContent('if they are counts, declare it.');
    expect(summary).toHaveTextContent(`Rules: ${ANSWER.guardian_summary.ruleset}`);
  });

  test('the normality grades are counted for information, and said to decide nothing', async () => {
    await showResults();
    const counts = screen.getByTestId('normality-counts');
    expect(counts).toHaveTextContent("no gene's test depends on its grade");
    // the grades are of the genes that take part; the fifth gene has the same value in every sample
    expect(ANSWER.guardian_summary).toMatchObject({ n_features: 5, not_tested: { too_few_values: [], beyond_double_precision: [], no_variation: [4] } });
    expect(counts).toHaveTextContent(
      'Of 4 genes: 0 critical, 0 warning, 0 minor, 3 no finding, 1 not assessable. 1 gene of the matrix is not graded, because a single test of it would be refused: 1 with no variation in either group.'
    );
    expect(counts).not.toHaveTextContent('by chance');       // the server expects none here
  });

  test('the number expected by chance is shown when the server expects some', async () => {
    const answer = JSON.parse(JSON.stringify(ANSWER));
    answer.guardian_summary.normality = { critical: 2, warning: 1, minor: 0, none: 1, not_evaluable: 0 };
    answer.guardian_summary.expected_critical_by_chance = 1.4;
    await showResults(answer);
    expect(screen.getByTestId('normality-counts')).toHaveTextContent(
      'Of 4 genes: 2 critical, 1 warning, 0 minor, 1 no finding, 0 not assessable. 1 gene of the matrix is not graded, because a single test of it would be refused: 1 with no variation in either group. About 1.4 would be graded critical by chance if every gene were normal.'
    );
  });

  test('the genes that are not graded are counted by the reason, and a matrix without such a gene says nothing of them', async () => {
    const several = JSON.parse(JSON.stringify(ANSWER));
    several.guardian_summary.n_features = 9;
    several.guardian_summary.not_tested = { too_few_values: [5, 6], beyond_double_precision: [7], no_variation: [4, 8] };
    await showResults(several);
    expect(screen.getByTestId('normality-counts')).toHaveTextContent(
      'Of 4 genes: 0 critical, 0 warning, 0 minor, 3 no finding, 1 not assessable. 5 genes of the matrix are not graded, because a single test of them would be refused: 2 with fewer than two usable values in a group, 2 with no variation in either group, 1 with values beyond double precision.'
    );
  });

  test('every gene of the matrix is graded when the server lists none as not to be tested', async () => {
    const every = JSON.parse(JSON.stringify(ANSWER));
    every.guardian_summary.not_tested = { too_few_values: [], beyond_double_precision: [], no_variation: [] };
    every.guardian_summary.normality = { critical: 0, warning: 0, minor: 0, none: 4, not_evaluable: 1 };
    await showResults(every);
    const counts = screen.getByTestId('normality-counts');
    expect(counts).toHaveTextContent('Of 5 genes: 0 critical, 0 warning, 0 minor, 4 no finding, 1 not assessable.');
    expect(counts).not.toHaveTextContent('not graded');
  });

  test('a gene that could not be computed is not shown as not significant', async () => {
    await showResults();
    const flat = screen.getByRole('row', { name: /FLAT/ });
    expect(within(flat).getByText('not computed')).toBeInTheDocument();
    expect(within(flat).queryByText('NS')).not.toBeInTheDocument();
    expect(within(flat).queryByText('DEG')).not.toBeInTheDocument();
    // its reason is the server's, on the chip
    expect(
      screen.getByLabelText('Not computed: every group is constant; there is no within-group variation to test')
    ).toHaveTextContent('not computed');
    // a gene that was tested and does not differ is "NS"; one that differs is "DEG"
    expect(within(screen.getByRole('row', { name: /^SAME / })).getByText('NS')).toBeInTheDocument();
    expect(within(screen.getByRole('row', { name: /^UP / })).getByText('DEG')).toBeInTheDocument();
    expect(screen.getByTestId('gene-table-note')).toHaveTextContent(
      'A gene that could not be computed has no p-value and is neither significant nor not significant'
    );
  });

  test('every computed gene is labelled with the one test', async () => {
    await showResults();
    expect(screen.getAllByLabelText("Welch's t-test, as for every gene")).toHaveLength(4);
    ['UP', 'DOWN', 'SAME', 'SILENT'].forEach((name) => {
      expect(within(screen.getByRole('row', { name: new RegExp(`^${name} `) })).getByText("Welch's t-test")).toBeInTheDocument();
    });
  });

  test('a gene whose fold change is undefined shows a dash, and the table still renders', async () => {
    // On a linear scale log2(mean2 / mean1) does not exist when a group mean is 0, and the server
    // says so with null. The table once called null.toFixed(2) and unmounted the page.
    await showResults();
    const silent = screen.getByRole('row', { name: /^SILENT / });
    expect(within(silent).getByText('—')).toBeInTheDocument();
    expect(within(silent).getByText('DEG')).toBeInTheDocument();
    expect(within(screen.getByRole('row', { name: /^UP / })).getByText('+2.05')).toBeInTheDocument();
    expect(within(screen.getByRole('row', { name: /^DOWN / })).getByText('-3.14')).toBeInTheDocument();
  });

  test('the plot says how many genes it draws', async () => {
    await showResults();
    expect(screen.getByTestId('volcano-note')).toHaveTextContent(
      'A gene is drawn when it has a fold change and a p-value: 3 of 5 genes.'
    );
  });

  test('the level shown is the level of the answer', async () => {
    const answer = JSON.parse(JSON.stringify(ANSWER));
    answer.summary.alpha = 0.01;
    await showResults(answer);
    expect(screen.getByText('Significant (FDR < 0.01)')).toBeInTheDocument();
    expect(screen.queryByText('Significant (FDR < 0.05)')).not.toBeInTheDocument();
  });

  test('nothing of the old rule is on the page', async () => {
    await showResults();
    // ("switched" alone is the server's own word: "No feature is switched to another test.")
    expect(document.body).not.toHaveTextContent(/cascad|confidence|Guardian switched|Mann-Whitney|Student's|Levene|Shapiro/i);
  });
});

describe('the name of a test', () => {
  test('the key of the registry is shown as a name', () => {
    expect(nameOfTest('welch_t')).toBe("Welch's t-test");
  });

  test('a key the page has no name for is shown as it is, not guessed at', () => {
    expect(nameOfTest('some_new_test')).toBe('some_new_test');
    expect(describeTestUsed({ test_used: 'some_new_test', test_failed: false })).toBe('some_new_test, as for every gene');
  });

  test('a gene that was not computed is described by its reason', () => {
    expect(
      describeTestUsed({ test_used: 'welch_t', test_failed: true, test_failure_reason: 'group 1 has 1 usable observation(s); at least 2 are required' })
    ).toBe('Not computed: group 1 has 1 usable observation(s); at least 2 are required');
    expect(describeTestUsed({ test_used: 'welch_t', test_failed: true, test_failure_reason: '' })).toBe(
      'Not computed: no reason was given'
    );
  });
});
