/**
 * The cells of a group, factor or category column in the hub: 0 is a value, an empty cell is a
 * missing value, and a row with an empty cell takes no part.
 */
import { groupName, isEmptyCell, leftOutSentence, rowsThatTakePart } from '../groupCells';

describe('an empty cell', () => {
  test.each([[''], ['   '], ['\t'], [null], [undefined], [NaN]])('%p is empty', (cell) => {
    expect(isEmptyCell(cell)).toBe(true);
  });

  test.each([[0], [-0], ['0'], [false], ['NA'], ['none'], [' a '], [1], [0.0], ['Missing'], ['Unknown']])('%p is not empty', (cell) => {
    expect(isEmptyCell(cell)).toBe(false);
  });
});

test('a group coded 0 has the name "0", and no cell gets the name of a missing value', () => {
  expect(groupName(0)).toBe('0');
  expect(groupName('0')).toBe('0');
  expect(groupName(1)).toBe('1');
  expect(groupName('high')).toBe('high');
  expect(groupName(false)).toBe('false');
});

describe('the rows that take part', () => {
  const rows = [
    { dose: 0, sex: 'f', y: 1 }, { dose: 'high', sex: 'm', y: 2 }, { dose: '', sex: 'f', y: 3 },
    { dose: 0, sex: '', y: 4 }, { dose: null, sex: ' ', y: 5 }, { sex: 'm', y: 6 },
  ];

  test('one column: the rows with a cell in it, in their order, and the count of the others', () => {
    const partaking = rowsThatTakePart(rows, ['dose']);
    expect(partaking.rows.map((row) => row.y)).toEqual([1, 2, 4]);
    expect(partaking).toMatchObject({ leftOut: 3, total: 6, emptyIn: { dose: 3 } });
  });

  test('two columns: a row needs a cell in both, and each column has its own count', () => {
    const partaking = rowsThatTakePart(rows, ['dose', 'sex']);
    expect(partaking.rows.map((row) => row.y)).toEqual([1, 2]);
    expect(partaking).toMatchObject({ leftOut: 4, total: 6, emptyIn: { dose: 3, sex: 2 } });
  });

  test('a column that is not chosen yet leaves every row in', () => {
    expect(rowsThatTakePart(rows, ['', undefined]).rows).toHaveLength(6);
    expect(rowsThatTakePart(rows, []).leftOut).toBe(0);
    expect(rowsThatTakePart(undefined, ['dose'])).toEqual({ rows: [], leftOut: 0, emptyIn: { dose: 0 }, total: 0 });
  });

  test('the rows themselves are not changed', () => {
    const copy = JSON.stringify(rows);
    rowsThatTakePart(rows, ['dose', 'sex']);
    expect(JSON.stringify(rows)).toBe(copy);
  });
});

describe('the sentence', () => {
  test('no row left out: no sentence', () => {
    expect(leftOutSentence({ rows: [], leftOut: 0, emptyIn: { dose: 0 }, total: 12 })).toBeNull();
    expect(leftOutSentence(null)).toBeNull();
  });

  test('one column', () => {
    expect(leftOutSentence({ leftOut: 3, emptyIn: { dose: 3 }, total: 15 }))
      .toBe('3 of 15 rows take no part in this analysis: their cell in the column "dose" is empty.');
    expect(leftOutSentence({ leftOut: 1, emptyIn: { dose: 1 }, total: 13 }))
      .toBe('1 of 13 rows takes no part in this analysis: its cell in the column "dose" is empty.');
  });

  test('two columns, of which one has empty cells: as for one column', () => {
    expect(leftOutSentence({ leftOut: 8, emptyIn: { smoker: 8, outcome: 0 }, total: 48 }))
      .toBe('8 of 48 rows take no part in this analysis: their cell in the column "smoker" is empty.');
  });

  test('two columns with empty cells: the count of each', () => {
    expect(leftOutSentence({ leftOut: 11, emptyIn: { smoker: 9, outcome: 3 }, total: 51 }))
      .toBe('11 of 51 rows take no part in this analysis: the cell in the column "smoker" is empty in 9 rows '
        + 'and the cell in the column "outcome" in 3 rows.');
    expect(leftOutSentence({ leftOut: 2, emptyIn: { a: 1, b: 1 }, total: 9 }))
      .toBe('2 of 9 rows take no part in this analysis: the cell in the column "a" is empty in 1 row '
        + 'and the cell in the column "b" in 1 row.');
  });
});
