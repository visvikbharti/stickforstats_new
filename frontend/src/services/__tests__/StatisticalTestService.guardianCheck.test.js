/**
 * A Guardian answer that does not come, or that holds no verdict, is no permission.
 *
 * `performGuardianCheck` read every answer without the field `can_proceed` as "can proceed", and
 * when the request itself failed it answered "can proceed" too, under a warning that said
 * "proceeding with caution". `executeTest` then ran the test as one Guardian had let through.
 */
import service from '../StatisticalTestService';

// The service makes its client with axios.create(); the requests of this test are its `post`.
jest.mock('axios', () => ({
  __esModule: true,
  default: { create: () => ({ get: jest.fn(), post: jest.fn() }) },
}));

describe('the Guardian check of the test service', () => {
  let post;

  beforeEach(() => {
    post = service.apiClient.post;
    post.mockReset();
    jest.spyOn(console, 'warn').mockImplementation(() => {});
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it('reads an answer without a verdict as no permission', async () => {
    post.mockResolvedValue({ data: { passed: true } });

    const report = await service.performGuardianCheck([[1, 2, 3], [2, 3, 4]], 'tTest');

    expect(report.canProceed).toBe(false);
    expect(report.checked).toBe(true);
  });

  it('reads a verdict of true and a verdict of false as they came', async () => {
    post.mockResolvedValue({ data: { can_proceed: true } });
    expect((await service.performGuardianCheck([[1, 2, 3]], 'tTest')).canProceed).toBe(true);

    post.mockResolvedValue({ data: { can_proceed: false } });
    expect((await service.performGuardianCheck([[1, 2, 3]], 'tTest')).canProceed).toBe(false);
  });

  it('reads a request that failed as no permission, and says that Guardian could not be asked', async () => {
    post.mockRejectedValue(new Error('Network Error'));

    const report = await service.performGuardianCheck([[1, 2, 3], [2, 3, 4]], 'tTest');

    expect(report.canProceed).toBe(false);
    expect(report.checked).toBe(false);
    expect(report.warnings).toEqual(['Guardian could not be asked, so the test was not run.']);
  });

  it('does not run the test when Guardian could not be asked', async () => {
    post.mockRejectedValue(new Error('Network Error'));

    const outcome = await service.executeTest('parametric', 'tTest', { data: [[1, 2, 3], [2, 3, 4]] });

    expect(outcome.success).toBe(false);
    expect(outcome.error).toBe('Guardian could not be asked');
    // one request was made, the one to Guardian; the test itself was not sent
    expect(post).toHaveBeenCalledTimes(1);
    expect(post.mock.calls[0][0]).toBe('/guardian/check/');
  });

  it('does not run the test when the answer holds no verdict', async () => {
    post.mockResolvedValue({ data: {} });

    const outcome = await service.executeTest('parametric', 'tTest', { data: [[1, 2, 3], [2, 3, 4]] });

    expect(outcome.success).toBe(false);
    expect(outcome.error).toBe('Guardian validation failed');
    expect(post).toHaveBeenCalledTimes(1);
  });

  it('runs the test when Guardian says it can proceed', async () => {
    post.mockResolvedValueOnce({ data: { can_proceed: true } });
    post.mockResolvedValueOnce({ data: { p_value: 0.2 } });

    await service.executeTest('parametric', 'tTest', { data: [[1, 2, 3], [2, 3, 4]] });

    expect(post).toHaveBeenCalledTimes(2);
    expect(post.mock.calls[1][0]).toBe('/v1/stats/ttest/');
  });
});
