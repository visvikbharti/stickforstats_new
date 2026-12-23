/**
 * The pages of this site that put a request to Guardian, as the landing page lists them.
 *
 * A test holds the list to the routes of the client: every path is a route, and the source of its page asks Guardian
 * (through GuardianService, through a route of the server that asks Guardian first, or through Guardian's design check
 * for count models).
 */
import { ANOVA_PAGE, HUB, RANK_TESTS_PAGE } from '../Guardian/whereATestRuns';

export const PAGES_THAT_ASK_GUARDIAN = [
  { path: HUB, name: 'The analysis hub' },
  { path: RANK_TESTS_PAGE, name: 'The rank tests' },
  { path: ANOVA_PAGE, name: 'The analysis of variance' },
  { path: '/modules/t-test', name: 'The t-test' },
  { path: '/modules/t-test-real', name: 'The t-test, with a typed sample' },
  { path: '/modules/correlation-regression', name: 'Correlation and regression' },
  { path: '/enhanced-analysis', name: 'The enhanced analysis' },
  { path: '/genomics-analysis', name: 'Count models for RNA-seq (Guardian\'s design check)' },
];
