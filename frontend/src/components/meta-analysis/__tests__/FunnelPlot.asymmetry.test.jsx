/**
 * The funnel plot says what Egger's and Begg's tests found, and does not call it publication bias.
 *
 * It said "Both tests suggest publication bias may be present" and "Asymmetry may indicate
 * publication bias". The two tests detect asymmetry of the funnel plot, that is, small-study
 * effects. Publication bias is one cause of them; heterogeneity between the studies, differences
 * in their methods or quality, and chance are others. The server's interpretation lists the same
 * causes (backend/tests/test_eggers_and_beggs_tests_name_asymmetry.py holds the two together).
 */
import React from 'react';
import '@testing-library/jest-dom';
import { render, screen } from '@testing-library/react';
import FunnelPlot, { CAUSES_OF_ASYMMETRY } from '../FunnelPlot';

jest.mock('recharts', () => new Proxy({}, {
  get: (target, name) => (name === '__esModule' ? true : ({ children }) => <div>{children}</div>),
}));

const plot = {
  pooled_effect: -0.73,
  points: [
    { study_name: 'Morton', effect: -0.83, se: 1.25 },
    { study_name: 'Rasmussen', effect: -1.06, se: 0.41 },
    { study_name: 'ISIS-4', effect: 0.06, se: 0.04 },
  ],
};
const answerOf = (significant, p) => ({ significant, p_value: p, intercept: -1.9, se: 0.3, t_statistic: -5.78, df: 14, tau: -0.4, z_statistic: -2.1 });
const answers = (eggers, beggs) => ({
  eggers_test: answerOf(eggers, eggers ? 0.0001 : 0.6),
  beggs_test: answerOf(beggs, beggs ? 0.03 : 0.5),
});

const show = (eggers, beggs) => render(<FunnelPlot data={plot} publicationBias={answers(eggers, beggs)} />);

test('the causes that are listed', () => {
  expect(CAUSES_OF_ASYMMETRY).toBe(
    'Publication bias is one possible cause; heterogeneity between the studies, differences in their methods or their quality, and chance are others.'
  );
});

describe.each([
  ['both tests are significant', true, true, `Both tests find funnel-plot asymmetry (small-study effects). ${CAUSES_OF_ASYMMETRY}`, 'MuiAlert-colorError'],
  ["Egger's test alone is significant", true, false, `One of the two tests finds funnel-plot asymmetry (small-study effects). ${CAUSES_OF_ASYMMETRY}`, 'MuiAlert-colorWarning'],
  ["Begg's test alone is significant", false, true, `One of the two tests finds funnel-plot asymmetry (small-study effects). ${CAUSES_OF_ASYMMETRY}`, 'MuiAlert-colorWarning'],
  ['neither test is significant', false, false, 'Neither test finds significant funnel-plot asymmetry. This is not evidence that publication bias is absent.', 'MuiAlert-colorSuccess'],
])('when %s', (_when, eggers, beggs, sentence, colour) => {
  it('says what was found, and that its cause is not known from the tests', () => {
    show(eggers, beggs);

    expect(screen.getByRole('alert')).toHaveTextContent(sentence);
    expect(screen.getByRole('alert')).toHaveClass(colour);
  });

  it('never says that publication bias was found or suggested', () => {
    show(eggers, beggs);

    const text = document.body.textContent;
    expect(text).not.toMatch(/suggests? (possible )?publication bias/i);
    expect(text).not.toMatch(/evidence of publication bias/i);
    expect(text).not.toMatch(/may indicate publication bias/i);
    expect(text).not.toMatch(/no bias evidence|possible bias/i);
  });
});

test('the words above the plot and the guide under it name small-study effects and their causes', () => {
  show(true, true);

  const text = document.body.textContent;
  expect(text).toContain('Asymmetry points to small-study effects, of which publication bias is one possible cause among several.');
  expect(text).toContain('Symmetric funnel → no sign of small-study effects');
  expect(text).toContain('Asymmetric funnel → small-study effects: publication bias, heterogeneity, differences in methods or quality, or chance');
});

test('without an answer of either test nothing is said about asymmetry', () => {
  render(<FunnelPlot data={plot} publicationBias={{}} />);

  expect(document.body.textContent).not.toMatch(/Both tests|One of the two tests|Neither test/);
});
