/**
 * The page of the Verifier leads to the guide for researchers, and says that a match cannot be corrected on it.
 */
import React from 'react';
import { render, screen, within } from '@testing-library/react';
import '@testing-library/jest-dom';
import { MemoryRouter } from 'react-router-dom';
import ManuscriptVerifierPage, { THE_GUIDE } from '../ManuscriptVerifierPage';

jest.mock('../../components/manuscript/BundleVerifier', () => () => <div data-testid="the-upload" />);

describe('the page of the Verifier', () => {
  test('links to the guide for researchers in the repository', () => {
    render(
      <MemoryRouter>
        <ManuscriptVerifierPage />
      </MemoryRouter>
    );
    const line = screen.getByTestId('the-guide-to-the-verifier');
    const link = within(line).getByRole('link', { name: 'the guide for researchers' });
    expect(link).toHaveAttribute('href', THE_GUIDE);
    expect(THE_GUIDE).toBe('https://github.com/visvikbharti/stickforstats_new/blob/main/docs/VERIFIER_GUIDE.md');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');
    expect(line).toHaveTextContent(
      'How to prepare a table, how a result is matched to its columns, and which designs can be computed again: the guide for researchers. A match cannot be corrected on this page.'
    );
    // the upload itself stands under it
    expect(screen.getByTestId('the-upload')).toBeInTheDocument();
  });
});
