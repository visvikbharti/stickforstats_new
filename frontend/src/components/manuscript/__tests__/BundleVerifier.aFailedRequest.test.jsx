/**
 * A request of the Verifier's page that could not be processed: the reason, what the user can do, and how each file was read.
 *
 * The body of the answer holds all three. `apiClient` throws an error of its own for an answer of 400 and more, and that
 * error dropped the body: the page showed the reason alone, and a test that handed it the raw error of axios did not see it.
 * Here the page, the service and the client are the real ones; only the network is the test's.
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen, fireEvent } from '@testing-library/react';
import BundleVerifier from '../BundleVerifier';
import { apiClient } from '../../../services/api';
import answers from './fixtures/whyNotComputed.json';

// The real axios, in the form that this version of Jest can read.
jest.mock('axios', () => jest.requireActual('axios/dist/node/axios.cjs'));

const network = apiClient.defaults.adapter;
afterEach(() => {
  apiClient.defaults.adapter = network;
  jest.restoreAllMocks();
});

const send = () => {
  jest.spyOn(console, 'error').mockImplementation(() => {});
  render(<BundleVerifier />);
  fireEvent.change(screen.getByTestId('bundle-file-input'), { target: { files: [new File(['x'], 'paper.pdf', { type: 'application/pdf' })] } });
  fireEvent.click(screen.getByRole('button', { name: /verify bundle/i }));
};

test('the answer of 400: the reason, the fourth case with what to do, and the report on the files', async () => {
  const asked = [];
  apiClient.defaults.adapter = (config) => {
    asked.push(config.url);
    return Promise.reject(Object.assign(new Error('Request failed with status code 400'), { config, response: { status: 400, data: answers.request_failed, headers: {}, config } }));
  };
  send();
  expect(await screen.findByText(answers.request_failed.error)).toBeInTheDocument();
  expect(asked).toEqual(['/v1/verify/bundle/']);
  expect(screen.getByTestId('why-not-computed')).toHaveTextContent('The processing failed.');
  expect(screen.getByTestId('why-not-computed')).toHaveTextContent(answers.request_failed.not_computed[0].what_to_do);
  expect(screen.getByTestId('ingestion-report')).toHaveTextContent('paper.pdf');
});

test('no answer at all: the page says so, and claims no case', async () => {
  apiClient.defaults.adapter = (config) => Promise.reject(Object.assign(new Error('Network Error'), { config }));
  send();
  expect(await screen.findByText('Network error. Please check your connection.')).toBeInTheDocument();
  expect(screen.queryByTestId('why-not-computed')).not.toBeInTheDocument();
});
