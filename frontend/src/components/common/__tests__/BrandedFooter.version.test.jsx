/**
 * The footer gives the version of the software, and not a number typed into it ("Version 1.0", "v1.0").
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen } from '@testing-library/react';
import BrandedFooter from '../BrandedFooter';
import { VERSION } from '../../../version';

test('the footer shows the version that the build was given', () => {
  render(<BrandedFooter showLinks={true} />);
  expect(VERSION).toMatch(/^\d+\.\d+\.\d+$/);
  expect(screen.getAllByText(`Version ${VERSION}`).length).toBeGreaterThanOrEqual(1);
  expect(screen.queryByText('Version 1.0')).toBeNull();
  expect(screen.queryByText('v1.0')).toBeNull();
});
