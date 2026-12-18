/** Degrees of freedom as a page prints them: whole as they are, fractional (Welch's) with two decimals. */
export const formatDegreesOfFreedom = (df) => {
  if (df === null || df === undefined || df === '') return '—';
  const value = Number(df);
  if (!Number.isFinite(value)) return '—';
  return Number.isInteger(value) ? String(value) : value.toFixed(2);
};
