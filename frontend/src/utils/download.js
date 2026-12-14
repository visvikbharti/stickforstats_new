/**
 * Hand a text to the browser as a file to save.
 */
export const downloadText = (name, text, type = 'text/plain') => {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
};

/** The rows of a table as CSV: a line of names, then a line for every row; an empty cell for null. */
export const asCsv = (columns, rows) =>
  [columns.join(','), ...rows.map((row) => columns.map((column) => (row[column] === null || row[column] === undefined ? '' : String(row[column]))).join(','))]
    .join('\n') + '\n';
