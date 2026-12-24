/**
 * Guardian's answer about the test that a page computes, asked in a request of the page's own.
 *
 * For the pages whose route computes a test and does not ask Guardian itself. The page names the test that it computes
 * and gives the columns that it is computed on; this asks Guardian, shows the answer in the panel of the analysis hub,
 * with the statements that the user can declare, and asks again when the test, the data or a declaration changes.
 *
 * An answer that does not come is said to have not come. It is no permission, and it is no finding either.
 */
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Alert, Box, CircularProgress, Typography } from '@mui/material';
import guardianService from '../../services/GuardianService';
import GuardianWarning from './GuardianWarning';
import { declaredOptions, useDeclaration } from './declaration';

/**
 * @param {Object|null} request - { data, testType, alpha, options }: what the check is asked; null while there is nothing to ask
 * @param {Function} [onAnswer] - is given every answer, and null while there is none, so that the page can hold back a
 *   result whose test does not run
 * The other properties are those of the panel (onSelectAlternative, runsHere, ...).
 */
const GuardiansAnswer = ({ request, onAnswer, sx, ...panel }) => {
  // The same request has the same text, whatever object holds it: a page that builds the object anew on every render
  // asks once.
  const asked = request ? JSON.stringify(request) : null;
  const [declared, declare] = useDeclaration(asked, request?.testType);
  const [answer, setAnswer] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const tell = useRef(onAnswer);
  tell.current = onAnswer;
  const body = useMemo(() => {
    if (!asked) return null;
    const { data, testType, alpha, options } = JSON.parse(asked);
    return { data, testType, alpha, options: { ...options, ...declaredOptions(testType, declared) } };
  }, [asked, declared]);

  useEffect(() => {
    let current = true;
    const keep = (report) => {
      setAnswer(report);
      if (tell.current) tell.current(report);
    };
    keep(null);
    setError(null);
    setLoading(Boolean(body));
    if (body) {
      guardianService.checkAssumptions(body.data, body.testType, body.alpha, body.options)
        .then((report) => { if (current) keep(report); })
        .catch((problem) => { if (current) setError(problem.message || 'no answer came'); })
        .finally(() => { if (current) setLoading(false); });
    }
    return () => { current = false; };
  }, [body]);

  // A page that takes this off has no answer any more.
  useEffect(() => () => { if (tell.current) tell.current(null); }, []);

  if (!body) return null;
  return (
    <Box sx={sx} data-testid="guardians-answer">
      {loading && (
        <Typography variant="body2" color="text.secondary">
          <CircularProgress size={16} sx={{ mr: 1 }} />Guardian is asked about the assumptions of this test...
        </Typography>
      )}
      {error && (
        <Alert severity="warning" data-testid="guardian-did-not-answer">
          Guardian did not answer ({error}). The assumptions of this test were not checked.
        </Alert>
      )}
      {answer && <GuardianWarning guardianReport={answer} declaration={{ declared, onDeclare: declare }} {...panel} />}
    </Box>
  );
};

export default GuardiansAnswer;
