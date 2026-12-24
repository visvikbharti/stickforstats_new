/**
 * A page whose route does not ask Guardian asks for itself, about the test that it computes, and shows the answer.
 */
import React, { useState } from 'react';
import '@testing-library/jest-dom';
import { act, render, screen, fireEvent, waitFor } from '@testing-library/react';
import GuardiansAnswer from '../GuardiansAnswer';
import guardianService from '../../../services/GuardianService';
import fixture from './fixtures/guardianExport.json';

// Plain functions and jest.fn set in beforeEach: CRA's resetMocks clears an implementation given here.
jest.mock('../../../services/GuardianService', () => ({
  __esModule: true,
  default: { checkAssumptions: jest.fn(), requestFor: jest.fn() },
}));
jest.mock('../TransformationWizard', () => () => null);

const answers = Object.fromEntries(fixture.cases.map((c) => [c.label, c.check]));
const A = [5.1, 4.9, 6.2, 5.8];
const B = [6.9, 7.2, 6.5, 7.8];
const request = () => ({ data: { first: [...A], second: [...B] }, testType: 'welch_t_test', alpha: 0.01, options: { design: 'independent' } });

beforeEach(() => {
  guardianService.checkAssumptions.mockResolvedValue(answers['nothing is declared']);
  guardianService.requestFor.mockReturnValue({ test_type: 'welch_t_test' });
});

test('it asks about the data, the test and the level of the request, and shows the answer', async () => {
  const onAnswer = jest.fn();
  render(<GuardiansAnswer request={request()} onAnswer={onAnswer} />);
  expect(await screen.findByTestId('guardian-status')).toHaveTextContent('unverified');
  expect(guardianService.checkAssumptions.mock.calls).toEqual([[{ first: A, second: B }, 'welch_t_test', 0.01, { design: 'independent' }]]);
  expect(onAnswer.mock.calls.map(([report]) => report && report.status)).toEqual([null, 'unverified']);
});

test('the same request in a new object is asked once', async () => {
  const { rerender } = render(<GuardiansAnswer request={request()} />);
  await screen.findByTestId('guardian-status');
  rerender(<GuardiansAnswer request={request()} />);
  rerender(<GuardiansAnswer request={request()} />);
  expect(guardianService.checkAssumptions).toHaveBeenCalledTimes(1);
});

test('what the user declares goes with the next request, and is gone with other data', async () => {
  const { rerender } = render(<GuardiansAnswer request={request()} />);
  await screen.findByTestId('declaration');
  fireEvent.click(screen.getByRole('checkbox', { name: 'Every row is another subject' }));
  await waitFor(() => expect(guardianService.checkAssumptions).toHaveBeenCalledTimes(2));
  expect(guardianService.checkAssumptions.mock.calls[1][3]).toEqual({ design: 'independent', declaredIndependent: true });
  await screen.findByTestId('guardian-status');
  rerender(<GuardiansAnswer request={{ ...request(), data: { first: B, second: A } }} />);
  await waitFor(() => expect(guardianService.checkAssumptions).toHaveBeenCalledTimes(3));
  expect(guardianService.checkAssumptions.mock.calls[2][3]).toEqual({ design: 'independent' });
  await screen.findByTestId('guardian-status');
});

test('nothing is asked while there is no request, and nothing is shown', () => {
  const { container } = render(<GuardiansAnswer request={null} />);
  expect(guardianService.checkAssumptions).not.toHaveBeenCalled();
  expect(container).toBeEmptyDOMElement();
});

test('an answer that does not come is said to have not come, and is neither a permission nor a finding', async () => {
  guardianService.checkAssumptions.mockRejectedValue(new Error('Guardian API error: Bad Gateway'));
  const onAnswer = jest.fn();
  render(<GuardiansAnswer request={request()} onAnswer={onAnswer} />);
  expect(await screen.findByTestId('guardian-did-not-answer')).toHaveTextContent(
    'Guardian did not answer (Guardian API error: Bad Gateway). The assumptions of this test were not checked.'
  );
  expect(screen.queryByTestId('guardian-status')).toBeNull();
  expect(onAnswer.mock.calls).toEqual([[null]]);
});

test('an answer to an earlier request does not take the place of the later one', async () => {
  let answerTheFirst;
  guardianService.checkAssumptions
    .mockImplementationOnce(() => new Promise((resolve) => { answerTheFirst = resolve; }))
    .mockResolvedValueOnce(answers['nothing is violated']);
  const { rerender } = render(<GuardiansAnswer request={request()} />);
  rerender(<GuardiansAnswer request={{ ...request(), data: { first: B, second: A } }} />);
  expect(await screen.findByTestId('guardian-status')).toHaveTextContent('clear');
  await act(async () => { answerTheFirst(answers['the request is stopped']); });
  expect(screen.getByTestId('guardian-status')).toHaveTextContent('clear');
});

test('a page that takes it off has no answer any more', async () => {
  guardianService.checkAssumptions.mockResolvedValue(answers['the request is stopped']);
  const Page = () => {
    const [asked, setAsked] = useState(request());
    const [report, setReport] = useState(null);
    return (
      <>
        <span data-testid="held">{report ? report.status : 'none'}</span>
        <button type="button" onClick={() => setAsked(null)}>clear</button>
        {asked && <GuardiansAnswer request={asked} onAnswer={setReport} />}
      </>
    );
  };
  render(<Page />);
  await waitFor(() => expect(screen.getByTestId('held')).toHaveTextContent('blocked'));
  fireEvent.click(screen.getByRole('button', { name: 'clear' }));
  expect(screen.getByTestId('held')).toHaveTextContent('none');
});
