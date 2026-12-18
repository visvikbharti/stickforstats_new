/**
 * The routes of the client that ask for an account, held as a list, so that no guard comes or goes unseen.
 *
 * No page that computes or shows an analysis asks for an account. A login stays where a page shows or stores what
 * belongs to one account (saved workflows and reports, the administration of an organisation and of the site), and on
 * the sample views and mock-ups under four addresses, which compute nothing. The page of the advanced tests computes
 * tests: it stood behind the guard of '/statistics/*' and has an entry of its own now.
 */
import React from 'react';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, useLocation } from 'react-router-dom';
import '@testing-library/jest-dom';

const mockAuth = { user: null, loading: false, isAuthenticated: false };
jest.mock('../../context/AuthContext', () => ({ __esModule: true, useAuth: () => mockAuth }));
jest.mock('../../pages/statistics/AdvancedTestsPage', () => ({ __esModule: true, default: () => <div>THE ADVANCED TESTS</div> }));
jest.mock('../../pages/StatisticsPage', () => ({ __esModule: true, default: () => <div>THE SAMPLE VIEWS</div> }));
jest.mock('../../pages/LoginPage', () => ({
  __esModule: true,
  default: () => {
    // eslint-disable-next-line global-require
    const from = require('react-router-dom').useLocation().state?.from?.pathname;
    return <div>THE LOGIN PAGE, asked for {from}</div>;
  },
}));
jest.mock('../../components/common/LoadingFallback', () => ({ __esModule: true, default: () => <div>loading</div> }));
// the four pages that the routes import directly, and that are not looked at here
jest.mock('../../pages/NotFoundPage', () => ({ __esModule: true, default: () => <div>NOT FOUND</div> }));
jest.mock('../../pages/AccessDeniedPage', () => ({ __esModule: true, default: () => <div>denied</div> }));
jest.mock('../../pages/TermsOfServicePage', () => ({ __esModule: true, default: () => <div>terms</div> }));
jest.mock('../../pages/PrivacyPolicyPage', () => ({ __esModule: true, default: () => <div>privacy</div> }));
jest.mock('../../pages/ReceiptVerifyPage', () => ({ __esModule: true, default: () => <div>verify</div> }));

// eslint-disable-next-line import/first
import ROUTE_CONFIG from '../routeConfig';
// eslint-disable-next-line import/first
import AppRoutes from '../AppRoutes';

const GUARDED = {
  // sample views and mock-ups: they compute nothing
  '/statistics/*': undefined,
  '/advanced-statistics/*': undefined,
  '/visualization-studio/*': undefined,
  // what belongs to one account: saved work, and the administration of an organisation
  '/workflows/*': undefined,
  '/reports/*': undefined,
  '/reporting-studio/*': undefined,
  '/enterprise': undefined,
  // the administration of the site
  '/security': 'admin',
  '/monitoring/websocket': 'admin',
  '/monitoring/rag-performance': 'admin',
  '/admin/branding': 'admin',
};

const Where = () => <div data-testid="where">{useLocation().pathname}</div>;
const at = (path) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
      <Where />
    </MemoryRouter>
  );

beforeEach(() => {
  Object.assign(mockAuth, { user: null, loading: false, isAuthenticated: false });
});

test('the guarded routes are these eleven, and each role is the one listed', () => {
  const guarded = Object.fromEntries(ROUTE_CONFIG.filter((route) => route.protected).map((route) => [route.path, route.requiredRole]));
  expect(guarded).toEqual(GUARDED);
  expect(Object.keys(guarded)).toHaveLength(11);
  // no entry asks for a role without asking for an account
  expect(ROUTE_CONFIG.filter((route) => route.requiredRole && !route.protected)).toEqual([]);
});

test('the page of the advanced tests has an entry of its own, without a guard', () => {
  const entry = ROUTE_CONFIG.filter((route) => route.path === '/statistics/advanced-tests');
  expect(entry).toHaveLength(1);
  expect(entry[0].protected).toBeUndefined();
  expect(entry[0].requiredRole).toBeUndefined();
});

test('a visitor without an account opens the page of the advanced tests and is not sent to the login', async () => {
  at('/statistics/advanced-tests');
  expect(await screen.findByText('THE ADVANCED TESTS')).toBeInTheDocument();
  expect(screen.getByTestId('where')).toHaveTextContent('/statistics/advanced-tests');
  expect(screen.queryByText(/THE LOGIN PAGE/)).not.toBeInTheDocument();
  expect(screen.queryByText('THE SAMPLE VIEWS')).not.toBeInTheDocument();
});

test.each(['/statistics', '/statistics/upload', '/statistics/exploration', '/statistics/tests', '/workflows', '/reports', '/enterprise'])(
  'a visitor without an account who asks for %s is sent to the login',
  async (path) => {
    at(path);
    expect(await screen.findByText(`THE LOGIN PAGE, asked for ${path}`)).toBeInTheDocument();
    expect(screen.getByTestId('where')).toHaveTextContent('/login');
    expect(screen.queryByText('THE ADVANCED TESTS')).not.toBeInTheDocument();
  }
);

test('with an account the sample views open, and the page of the advanced tests is the same page', async () => {
  Object.assign(mockAuth, { user: { email: 'reader@example.invalid' }, isAuthenticated: true });
  const { unmount } = at('/statistics/tests');
  expect(await screen.findByText('THE SAMPLE VIEWS')).toBeInTheDocument();
  unmount();
  at('/statistics/advanced-tests');
  expect(await screen.findByText('THE ADVANCED TESTS')).toBeInTheDocument();
  expect(screen.queryByText('THE SAMPLE VIEWS')).not.toBeInTheDocument();
});
