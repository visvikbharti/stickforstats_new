/**
 * /modules/nonparametric-real: what a data field holds, what the page sends, and what it refuses.
 *
 * A field holds the text as it was entered. The text is read when "Perform Test" is pressed. A
 * line that is no number, an empty line before the last value, and (for the two tests that read a
 * line as one subject) fields of different lengths stop the request: the page says which field,
 * which line and what stands there, sends nothing, and the fields keep their text.
 *
 * A key is given to a field as the browser gives it to a controlled field: a change event with
 * the field's text and the character added. A paste is one change event with all of the text.
 * The request is read at the page's service, which is replaced here; nothing is sent.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent, act } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import NonParametricTestsRealProfessional from '../NonParametricTestsRealProfessional';
import { REAL_EXAMPLE_DATASETS } from '../../data/RealExampleDatasets';

jest.setTimeout(10 * 60 * 1000);

const settle = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });

const mockRequests = [];
// With an answer set, the stand-in service gives it; without one it answers with an error that says what it is.
const mockAnswer = { value: null };
const mockRead = (test) => (...args) => {
  mockRequests.push({ test, args });
  return mockAnswer.value
    ? Promise.resolve({ ...mockAnswer.value })
    : Promise.reject(new Error('the request was read by the test and not sent'));
};

jest.mock('../../services/NonParametricTestsService', () => ({
  // A plain class: CRA's resetMocks would clear a jest.fn implementation defined here.
  NonParametricTestsService: class {
    mannWhitneyU(...args) { return mockRead('mann-whitney')(...args); }

    wilcoxonSignedRank(...args) { return mockRead('wilcoxon')(...args); }

    kruskalWallis(...args) { return mockRead('kruskal-wallis')(...args); }

    friedmanTest(...args) { return mockRead('friedman')(...args); }

    dunnsTest(...args) { return mockRead('dunn')(...args); }
  },
}));
// The page frame needs the app's dark-mode context; it is not under test.
jest.mock('../../components/common/ProfessionalContainer', () => ({ children }) => <div>{children}</div>);

const NAME = {
  'mann-whitney': 'Mann-Whitney U Test',
  wilcoxon: 'Wilcoxon Signed-Rank Test',
  'kruskal-wallis': 'Kruskal-Wallis Test',
  friedman: 'Friedman Test',
};
const FIELDS = {
  'mann-whitney': ['Control', 'Treatment'],
  wilcoxon: ['Before/Group 1', 'After/Group 2'],
  'kruskal-wallis': ['Placebo', 'Iron Only', 'Iron + Vit C'],
  friedman: ['Self Study', 'Online Course', 'In-Person'],
};
const SAME_SUBJECT = 'Line 1 of every field belongs to the same subject, line 2 to the next, and so on.';
const NEAR = 'One number on each line, with a decimal point. A missing value cannot be entered on this page: '
  + 'every line up to the last value holds one number.';

const open = async (test, state) => {
  render(
    <MemoryRouter initialEntries={[{ pathname: '/modules/nonparametric-real', state }]}>
      <NonParametricTestsRealProfessional />
    </MemoryRouter>
  );
  await settle();
  if (test && test !== 'mann-whitney') {
    // the one menu of the page: the choice of the test
    fireEvent.mouseDown(screen.getByRole('combobox'));
    fireEvent.click(await screen.findByRole('option', { name: new RegExp(NAME[test]) }));
    await settle();
  }
};
const field = (label) => screen.getByLabelText(label);
const paste = (label, text) => fireEvent.change(field(label), { target: { value: text } });
const press = (label, key) => fireEvent.change(field(label), { target: { value: field(label).value + key } });
const run = async () => {
  fireEvent.click(screen.getByRole('button', { name: 'Perform Test' }));
  await settle();
};
// what the page shows as its error; the title of the box is "Error"
const shown = () => {
  const boxes = screen.queryAllByRole('alert').filter((alert) => alert.textContent.startsWith('Error'));
  return boxes.length === 1 ? boxes[0].textContent.slice('Error'.length) : null;
};
const requestsOfTheTest = () => mockRequests.filter((request) => request.test !== 'dunn');

beforeEach(() => {
  mockRequests.length = 0;
  mockAnswer.value = null;
});

describe('what a field holds', () => {
  test('the keys 1 . 5 Enter - 2 leave two lines, and the page sends 1.5 and -2', async () => {
    await open('wilcoxon');
    paste('Before/Group 1', '');
    ['1', '.', '5', '\n', '-', '2'].forEach((key) => press('Before/Group 1', key));
    expect(field('Before/Group 1').value).toBe('1.5\n-2');
    paste('After/Group 2', '');
    ['3', '\n', '0'].forEach((key) => press('After/Group 2', key));
    expect(field('After/Group 2').value).toBe('3\n0');
    await run();
    expect(requestsOfTheTest()).toHaveLength(1);
    expect(mockRequests[0].test).toBe('wilcoxon');
    expect(mockRequests[0].args.slice(0, 2)).toEqual([[1.5, -2], [3, 0]]);
  });

  test.each(['mann-whitney', 'kruskal-wallis', 'friedman'])('the same keys in a field of the %s test', async (test) => {
    await open(test);
    const label = FIELDS[test][0];
    paste(label, '');
    ['1', '.', '5', '\n', '-', '2', '\n', '0', '\n', '.', '5', 'e', '1'].forEach((key) => press(label, key));
    expect(field(label).value).toBe('1.5\n-2\n0\n.5e1');
  });

  test('a field keeps what no number can be, until the test is asked for', async () => {
    await open('mann-whitney');
    paste('Control', '1,5\nabc\n\n7');
    expect(field('Control').value).toBe('1,5\nabc\n\n7');
    expect(mockRequests).toHaveLength(0);
  });

  test('the page says near the fields how they are read', async () => {
    await open('mann-whitney');
    expect(screen.getByTestId('how-the-fields-are-read').textContent).toBe(NEAR);
    fireEvent.mouseDown(screen.getByRole('combobox'));
    fireEvent.click(await screen.findByRole('option', { name: /Friedman Test/ }));
    await settle();
    expect(screen.getByTestId('how-the-fields-are-read').textContent).toBe(`${NEAR} ${SAME_SUBJECT}`);
  });
});

describe('a line that is no number stops the request', () => {
  const GENERIC = 'Write one number on each line.';
  const LINES = [
    ['1,5', 'A decimal comma is not read: write the number with a decimal point.'],
    ['1 000', GENERIC],
    ['1_000', GENERIC],
    ['12abc', GENERIC],
    ['0x10', GENERIC],
    ['NaN', GENERIC],
    ['Infinity', GENERIC],
    ['−2', 'Its minus sign is not the hyphen of the keyboard: type the sign again.'],
  ];
  // the three kinds of field: the first of a pair, the second of a pair, and a field of a group
  const KINDS = [
    ['wilcoxon', 'Before/Group 1'],
    ['wilcoxon', 'After/Group 2'],
    ['kruskal-wallis', 'Iron Only'],
  ];
  const cases = KINDS.flatMap(([test, label]) => LINES.map(([line, why]) => [line, label, test, why]));

  test.each(cases)('"%s" in the field "%s"', async (line, label, test, why) => {
    await open(test);
    const text = `11\n12\n${line}\n14`;
    paste(label, text);
    await run();
    expect(mockRequests).toHaveLength(0);
    expect(shown()).toBe(`"${label}", line 3: "${line}" is not a number. ${why}`);
    // after a refusal the fields keep their text
    expect(field(label).value).toBe(text);
  });

  test('an empty line in the middle stops the request: nothing moves up', async () => {
    await open('friedman');
    paste('Online Course', '5\n2\n\n6\n7');
    await run();
    expect(mockRequests).toHaveLength(0);
    expect(shown()).toBe('"Online Course", line 3 is empty, and values follow it. A missing value cannot be entered on this page: '
      + 'every line up to the last value holds one number.');
    expect(field('Online Course').value).toBe('5\n2\n\n6\n7');
  });

  test('a field without a value stops the request', async () => {
    await open('mann-whitney');
    paste('Treatment', ' \n');
    await run();
    expect(mockRequests).toHaveLength(0);
    expect(shown()).toBe('"Treatment" holds no value. Write one number on each line.');
  });

  test('a refusal takes an earlier result of the page away, and a corrected field is sent', async () => {
    mockAnswer.value = { statistic: '2.5', p_value: 0.03, precision: 50 };
    await open('mann-whitney');
    paste('Control', '1\n2\n3');
    paste('Treatment', '4\n5\n6');
    await run();
    expect(requestsOfTheTest()).toHaveLength(1);
    expect(screen.getByText('Test Results: Mann-Whitney U Test')).toBeInTheDocument();
    expect(shown()).toBeNull();
    // one line is changed into a word: the result on the page was not computed from what the fields hold now
    paste('Treatment', '4\n5\nsix');
    await run();
    expect(requestsOfTheTest()).toHaveLength(1);
    expect(shown()).toBe('"Treatment", line 3: "six" is not a number. Write one number on each line.');
    expect(screen.queryByText('Test Results: Mann-Whitney U Test')).toBeNull();
    // corrected, it is sent, and the sentence of the refusal is gone
    paste('Treatment', '4\n5\n7');
    await run();
    expect(requestsOfTheTest()).toHaveLength(2);
    expect(requestsOfTheTest()[1].args.slice(0, 2)).toEqual([[1, 2, 3], [4, 5, 7]]);
    expect(shown()).toBeNull();
    expect(screen.getByText('Test Results: Mann-Whitney U Test')).toBeInTheDocument();
  });

  test.each([[null], ['nan']])('an answer with a p-value of %p is called neither significant nor not', async (pValue) => {
    mockAnswer.value = { statistic: '2.5', p_value: pValue, precision: 50 };
    await open('mann-whitney');
    paste('Control', '1\n2\n3');
    paste('Treatment', '4\n5\n6');
    await run();
    expect(screen.getByText('Test Results: Mann-Whitney U Test')).toBeInTheDocument();
    expect(screen.getByText('No p-value came with this answer, so the result is called neither significant nor not significant.')).toBeInTheDocument();
    expect(screen.queryByText(/Result is (not )?statistically significant/)).toBeNull();
  });

  test('the Descriptives tab describes the columns the result was computed from', async () => {
    mockAnswer.value = { statistic: '2.5', p_value: 0.03, precision: 50 };
    await open('wilcoxon');
    paste('Before/Group 1', '1\n2\n3\n4');
    paste('After/Group 2', '0\n0\n0\n10');
    await run();
    expect(requestsOfTheTest()).toHaveLength(1);
    // the fields change after the result; the tab still describes what was tested
    paste('After/Group 2', '100\n100\n100\nword');
    fireEvent.click(screen.getByRole('tab', { name: 'Descriptives' }));
    await settle();
    const cells = screen.getAllByRole('row').map((row) => row.textContent);
    const after = cells.find((text) => text.startsWith('After / Group 2'));
    expect(after).toBeDefined();
    // four values, mean 2.5, as tested; not the three hundreds and the word that the field holds now
    expect(after.startsWith('After / Group 242.5')).toBe(true);
  });
});

describe('fields of different lengths', () => {
  test('the signed-rank test refuses them and gives the count of each field', async () => {
    await open('wilcoxon');
    paste('Before/Group 1', '1\n2\n3\n4\n5\n6\n7\n8');
    paste('After/Group 2', '2\n3\n4\n5\n6\n7\n8');
    await run();
    expect(mockRequests).toHaveLength(0);
    expect(shown()).toBe('The Wilcoxon Signed-Rank Test needs the same number of values in every field: "Before/Group 1" has 8 '
      + `and "After/Group 2" has 7. ${SAME_SUBJECT}`);
    expect(field('After/Group 2').value).toBe('2\n3\n4\n5\n6\n7\n8');
  });

  test('the Friedman test refuses them and gives the count of each field', async () => {
    await open('friedman');
    paste('Self Study', '3\n0\n5\n4\n6\n2\n7\n1');
    paste('Online Course', '5\n2\n6\n6\n7\n4\n9\n3');
    paste('In-Person', '8\n4\n9\n7\n9\n6\n12');
    await run();
    expect(mockRequests).toHaveLength(0);
    expect(shown()).toBe('The Friedman Test needs the same number of values in every field: "Self Study" has 8, '
      + `"Online Course" has 8 and "In-Person" has 7. ${SAME_SUBJECT}`);
  });

  test('the Mann-Whitney test takes them as they are', async () => {
    await open('mann-whitney');
    paste('Control', '1\n2\n3\n4\n5');
    paste('Treatment', '6\n7\n0');
    await run();
    expect(requestsOfTheTest()).toHaveLength(1);
    expect(mockRequests[0].test).toBe('mann-whitney');
    expect(mockRequests[0].args.slice(0, 2)).toEqual([[1, 2, 3, 4, 5], [6, 7, 0]]);
  });

  test('the Kruskal-Wallis test takes them as they are', async () => {
    await open('kruskal-wallis');
    paste('Placebo', '1\n2\n3\n4');
    paste('Iron Only', '5\n0\n7');
    paste('Iron + Vit C', '8\n9\n10\n11\n12');
    await run();
    expect(requestsOfTheTest()).toHaveLength(1);
    expect(mockRequests[0].test).toBe('kruskal-wallis');
    expect(mockRequests[0].args[0]).toEqual([[1, 2, 3, 4], [5, 0, 7], [8, 9, 10, 11, 12]]);
    expect(mockRequests[0].args[1].group_names).toEqual(['Placebo', 'Iron Only', 'Iron + Vit C']);
  });
});

describe('a paste', () => {
  test('that ends in a line break sends its values and no more', async () => {
    await open('friedman');
    paste('Self Study', '3\n0\n5\n');
    paste('Online Course', '5\n2\n6\n\n\n');
    paste('In-Person', '8\n4\n9');
    await run();
    expect(requestsOfTheTest()).toHaveLength(1);
    expect(mockRequests[0].test).toBe('friedman');
    // one row for each subject, and the subject with the 0 among them
    expect(mockRequests[0].args[0]).toEqual([[3, 5, 8], [0, 2, 4], [5, 6, 9]]);
    expect(mockRequests[0].args[1].condition_names).toEqual(['Self Study', 'Online Course', 'In-Person']);
  });

  test('from a spreadsheet of another system: carriage returns, tabs and spaces at the ends of the lines', async () => {
    await open('wilcoxon');
    paste('Before/Group 1', '1.5\r\n 2.5\t\r\n-3\r\n');
    paste('After/Group 2', '\t2\r\n3 \r\n4\r\n');
    await run();
    expect(requestsOfTheTest()).toHaveLength(1);
    expect(mockRequests[0].args.slice(0, 2)).toEqual([[1.5, 2.5, -3], [2, 3, 4]]);
    // The field holds what was pasted, not what was read from it: the space and the tab are still there.
    // (A text field of several lines gives every line break as \n, whatever was pasted.)
    expect(field('Before/Group 1').value).toBe('1.5\n 2.5\t\n-3\n');
  });
});

describe('data handed over by a parametric page', () => {
  const from = (rest) => ({ fromGuardian: true, autoRun: true, ...rest });

  test('a pair of samples of the t-test page is shown as text and sent as the same numbers', async () => {
    const before = [1.5, 0, -2, 1e-7, 0.1 + 0.2];
    const after = [2, 3, 4, 5, 6];
    await open(null, from({ selectedTest: 'wilcoxon', datasetLabel: 'Imported from your t-test', pairedData: { before, after } }));
    await settle();
    expect(field('Before/Group 1').value).toBe('1.5\n0\n-2\n1e-7\n0.30000000000000004');
    expect(requestsOfTheTest()).toHaveLength(1);
    expect(mockRequests[0].test).toBe('wilcoxon');
    expect(mockRequests[0].args.slice(0, 2)).toEqual([before, after]);
  });

  test('the groups of the ANOVA page', async () => {
    const groups = [[5.1, 0, 4.7], [6.2, 5.9], [7.4, 7.1, 6.8, 0]];
    await open(null, from({
      selectedTest: 'kruskal-wallis',
      datasetLabel: 'Imported from your ANOVA',
      dataGroups: groups.map((values, i) => ({ name: `Group ${i + 1}`, values })),
    }));
    await settle();
    expect(field('Group 3').value).toBe('7.4\n7.1\n6.8\n0');
    expect(requestsOfTheTest()).toHaveLength(1);
    expect(mockRequests[0].test).toBe('kruskal-wallis');
    expect(mockRequests[0].args[0]).toEqual(groups);
    expect(mockRequests[0].args[1].group_names).toEqual(['Group 1', 'Group 2', 'Group 3']);
  });

  test('a value that is no number is refused by its line; it is not sent and not dropped', async () => {
    await open(null, from({
      selectedTest: 'mann-whitney',
      dataGroups: [{ name: 'Sample 1', values: [1, null, 3] }, { name: 'Sample 2', values: [4, 5, 6] }],
    }));
    await settle();
    expect(mockRequests).toHaveLength(0);
    expect(shown()).toBe('"Sample 1", line 2: "null" is not a number. Write one number on each line.');
  });
});

describe('the example data', () => {
  const medical = REAL_EXAMPLE_DATASETS.medical;
  const sat = REAL_EXAMPLE_DATASETS.education.satScores;
  const EXAMPLE = {
    'mann-whitney': [medical.bloodPressure.control, medical.bloodPressure.treatment],
    wilcoxon: [medical.cholesterol.before, medical.cholesterol.after],
    'kruskal-wallis': [medical.hemoglobin.placebo, medical.hemoglobin.ironOnly, medical.hemoglobin.ironPlusVitC],
    friedman: [sat.selfStudy, sat.onlineCourse, sat.inPersonTutoring],
  };

  // what the page hands to its service: two columns, a list of columns, or one row for each subject
  const SENT = {
    'mann-whitney': (args) => args.slice(0, 2),
    wilcoxon: (args) => args.slice(0, 2),
    'kruskal-wallis': (args) => args[0],
    friedman: (args) => args[0],
  };
  const rowsOfSubjects = (columns) => columns[0].map((_, subject) => columns.map((column) => column[subject]));

  test.each(Object.keys(EXAMPLE))('of the %s test is shown one number a line and sent as it is', async (test) => {
    await open(test);
    const columns = EXAMPLE[test];
    FIELDS[test].forEach((label, i) => {
      expect(field(label).value).toBe(columns[i].join('\n'));
    });
    await run();
    expect(requestsOfTheTest()).toHaveLength(1);
    expect(mockRequests[0].test).toBe(test);
    expect(SENT[test](mockRequests[0].args)).toEqual(test === 'friedman' ? rowsOfSubjects(columns) : columns);
    expect(columns.every((column) => column.length === columns[0].length) || test === 'mann-whitney' || test === 'kruskal-wallis').toBe(true);
  });
});
