/**
 * What a page receives from a route that wraps its payload in { success, method, results: {...} }.
 *
 * The pages read the fields of `results` directly (iccResults.icc_value, didResults.did_estimate),
 * so `results` is laid flat. The server's statement that Guardian did not assess the analysis
 * (`guardian`) is kept: without it a page could not say so. Until v1.3.0 every field of the
 * envelope but `success` and `method` was dropped here.
 *
 * An answer without such an envelope, and one whose `results` is a list, is returned as it is.
 */
export const flattenEnvelope = (data) => {
  if (data && typeof data === 'object' && data.results && typeof data.results === 'object' && !Array.isArray(data.results)) {
    return {
      ...data.results,
      success: data.success,
      method: data.method,
      ...(data.guardian ? { guardian: data.guardian } : {}),
    };
  }
  return data;
};

export default flattenEnvelope;
