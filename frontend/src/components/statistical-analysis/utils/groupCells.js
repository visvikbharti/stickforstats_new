/**
 * The cells of a group, factor or category column in the hub.
 *
 * 0 is a value like any other. An empty cell is a missing value: its row takes no part in the
 * analysis, no group is made for it, and it joins no other group. The module says how many rows
 * were left out, and for which column.
 *
 * The upload gives a cell "0" as the number 0 and an empty cell as an empty text. A test by truth
 * (`cell || 'Unknown'`) cannot tell the two apart: it named the group coded 0 "Unknown" and
 * counted the rows without a group with it.
 */

/** An empty cell: nothing, an empty text, or a text of spaces. A 0 is not empty. */
export const isEmptyCell = (cell) =>
  cell === null
  || cell === undefined
  || (typeof cell === 'number' && Number.isNaN(cell))
  || (typeof cell === 'string' && cell.trim() === '');

/** The name of the group that a cell stands for. For a cell that is not empty. */
export const groupName = (cell) => String(cell);

/** The label of the class that a chart may make of the rows whose cell is empty. It says what they are. */
export const EMPTY_CELL_LABEL = '(empty cell)';

/**
 * The class of a cell in a chart: its group, or a class of its own for an empty cell. A chart
 * describes the file and tests nothing, so it may show these rows; an analysis leaves them out.
 */
export const classOfCell = (cell) => (isEmptyCell(cell) ? EMPTY_CELL_LABEL : groupName(cell));

/**
 * The rows that take part in an analysis that groups by `columns`: those with a cell in every one
 * of them. Also the number of rows left out, and for each column the number of rows whose cell
 * in it is empty.
 */
export function rowsThatTakePart(data, columns) {
  const all = Array.isArray(data) ? data : [];
  const named = (columns || []).filter(Boolean);
  const emptyIn = Object.fromEntries(named.map((column) => [column, 0]));
  const rows = [];
  let leftOut = 0;
  all.forEach((row) => {
    const empty = named.filter((column) => isEmptyCell(row[column]));
    if (empty.length === 0) {
      rows.push(row);
      return;
    }
    leftOut += 1;
    empty.forEach((column) => {
      emptyIn[column] += 1;
    });
  });
  return { rows, leftOut, emptyIn, total: all.length };
}

const rowsOf = (n) => (n === 1 ? '1 row' : `${n} rows`);

/** The sentence a module shows when rows were left out; null when none was. */
export function leftOutSentence(partaking) {
  if (!partaking || !partaking.leftOut) return null;
  const { leftOut, emptyIn, total } = partaking;
  const columns = Object.keys(emptyIn).filter((column) => emptyIn[column] > 0);
  const start = `${leftOut} of ${total} rows ${leftOut === 1 ? 'takes' : 'take'} no part in this analysis: `;
  if (columns.length === 1) {
    return `${start}${leftOut === 1 ? 'its' : 'their'} cell in the column "${columns[0]}" is empty.`;
  }
  const parts = columns.map((column, i) => (
    i === 0
      ? `the cell in the column "${column}" is empty in ${rowsOf(emptyIn[column])}`
      : `the cell in the column "${column}" in ${rowsOf(emptyIn[column])}`
  ));
  return `${start}${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}.`;
}
