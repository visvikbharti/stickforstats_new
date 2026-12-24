/**
 * The server's statement that Guardian did not assess an analysis reaches the page.
 *
 * The routes of the mixed models and of causal inference wrap their payload in
 * { success, method, results }. The two services laid `results` flat for their pages and dropped
 * every other field of the envelope, so the statement "guardian": { assessed: false, ... } that the
 * routes now send did not arrive. One function does the flattening for both, and keeps it.
 */

import { flattenEnvelope } from '../flattenEnvelope';
import mixedModelsService from '../MixedModelsService';
import causalInferenceService from '../CausalInferenceService';

// The HTTP client is replaced by one that only keeps what a service registers on it. (Plain
// functions: CRA's resetMocks would clear a jest.fn before the test.)
jest.mock('axios', () => ({
  __esModule: true,
  default: {
    create: () => {
      const registered = { request: [], response: [] };
      return {
        registered,
        interceptors: {
          request: { use: (fulfilled, rejected) => registered.request.push({ fulfilled, rejected }) },
          response: { use: (fulfilled, rejected) => registered.response.push({ fulfilled, rejected }) },
        },
      };
    },
  },
}));

const marker = {
  assessed: false,
  status: 'not assessed by Guardian',
  analysis: 'mixed_model',
  message: 'Guardian did not assess this analysis. It is not one of the procedures Guardian has rules for, so none of its assumptions was checked.',
};

test('the fields of results are laid flat, and the statement is kept', () => {
  const sent = { success: true, method: 'icc', results: { icc_value: 0.82, ci_lower: 0.6 }, guardian: marker };
  expect(flattenEnvelope(sent)).toEqual({ icc_value: 0.82, ci_lower: 0.6, success: true, method: 'icc', guardian: marker });
});

test('an answer without the statement gets none', () => {
  const flat = flattenEnvelope({ success: true, method: 'icc', results: { icc_value: 0.82 } });
  expect(flat).toEqual({ icc_value: 0.82, success: true, method: 'icc' });
  expect('guardian' in flat).toBe(false);
});

test('an answer without such an envelope, and one whose results are a list, is left as it is', () => {
  const plain = { icc_value: 0.82, guardian: marker };
  expect(flattenEnvelope(plain)).toBe(plain);
  const listed = { success: true, results: [1, 2, 3], guardian: marker };
  expect(flattenEnvelope(listed)).toBe(listed);
  expect(flattenEnvelope(null)).toBe(null);
  expect(flattenEnvelope('text')).toBe('text');
});

test('both services hand the statement to their pages', () => {
  [mixedModelsService, causalInferenceService].forEach((service) => {
    const handlers = service.client.registered.response;
    expect(handlers.length).toBe(1);
    const response = handlers[0].fulfilled({ data: { success: true, method: 'm', results: { estimate: 1.5 }, guardian: marker } });
    expect(response.data).toEqual({ estimate: 1.5, success: true, method: 'm', guardian: marker });
  });
});
