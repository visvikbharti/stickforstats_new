import React, { useState } from 'react';
import {
  Alert, AlertTitle, Box, Button, Collapse, Typography,
  List, ListItem, ListItemIcon, ListItemText, Chip,
  Dialog, DialogTitle, DialogContent, DialogActions,
  LinearProgress, IconButton, Tooltip, Paper,
  useTheme
} from '@mui/material';
import {
  Warning as WarningIcon,
  Error as ErrorIcon,
  Info as InfoIcon,
  CheckCircle as CheckIcon,
  ExpandMore as ExpandIcon,
  ExpandLess as CollapseIcon,
  Shield as ShieldIcon,
  ShowChart as ChartIcon,
  School as LearnIcon,
  SwapHoriz as AlternativeIcon,
  Visibility as ViewIcon,
  PictureAsPdf as PdfIcon,
  Code as JsonIcon,
  AutoFixHigh as TransformIcon
} from '@mui/icons-material';
import { motion, AnimatePresence } from 'framer-motion';
import guardianService from '../../services/GuardianService';
import TransformationWizard from './TransformationWizard';
import TheStatementsOfTheUser from './TheStatementsOfTheUser';
import { asksFor } from './declaration';
import { CHOOSING_AFTER_THE_CHECK, doesNotRun, notAssessed, testAssessed, testReplaced, testsNamed } from './theAnswer';
import { WHERE_A_TEST_RUNS } from './whereATestRuns';
import { formatPClause, formatPValue } from '../../utils/formatStats';

// Golden Ratio for confidence calculations
const PHI = 1.618033988749;

// The levels of an answer, and the colour of the panel for each.
const LEVEL_COLOURS = { success: 'success', info: 'info', warning: 'warning', danger: 'error' };

const GuardianWarning = ({
  guardianReport,
  onSelectAlternative = null,  // after a stop: runs the test that the answer names, in place or on the page that runs it
  runsHere = null,             // whether the page can do so on its data: (the test's name) => true or false
  onViewEvidence,
  educationalMode = false,
  data = null,  // the column the transformation wizard works on (the export does not read it)
  declaration = null,  // { declared, onDeclare }: where the page lets its user declare what Guardian cannot see
  onTransformComplete = null  // Callback when transformation is applied
}) => {
  const theme = useTheme();
  const isDarkMode = theme.palette.mode === 'dark';

  const [expanded, setExpanded] = useState(false);
  const [showEducation, setShowEducation] = useState(false);
  const [selectedViolation, setSelectedViolation] = useState(null);
  const [exporting, setExporting] = useState(false);
  const [wizardOpen, setWizardOpen] = useState(false);

  if (!guardianReport) return null;

  const {
    test_type,
    violations = [],
    // null where the answer gives no score: a test whose assumptions were not all assessed has
    // none, and neither has a test that does not run. It used to default to 0 here, and a null
    // was multiplied by 100, so both read "Confidence Score: 0.0%".
    confidence_score = null,
    assumptions_satisfied = null,
    visual_evidence = {},
    guardian_status = {}
  } = guardianReport;
  const hasScore = typeof confidence_score === 'number' && Number.isFinite(confidence_score);

  // Debug data available in component state

  // Check if there are transformable violations (normality, variance)
  const hasTransformableViolations = violations.some(v =>
    v.assumption.toLowerCase().includes('normality') ||
    v.assumption.toLowerCase().includes('variance')
  );

  // Handle transformation completion
  const handleTransformComplete = (transformedData, transformationType, parameters) => {
    // Transformation applied
    setWizardOpen(false);

    // Notify parent component if callback provided
    if (onTransformComplete) {
      onTransformComplete(transformedData, transformationType, parameters);
    }
  };

  // The export is the decision shown here: the service sends the request of this report again,
  // unchanged. (It used to build a new request from the `data` prop, which for a two-group test
  // is one column.) A report that did not come from a check of this session cannot be exported.
  const sentRequest = guardianService.requestFor(guardianReport);
  const canExport = Boolean(sentRequest);
  // What the user can declare for this test. The test is that of the request which this report answers.
  const asks = declaration && sentRequest ? asksFor(sentRequest.test_type) : [];

  // Handle PDF export
  const handleExportPDF = async () => {
    setExporting(true);
    try {
      const pdfBlob = await guardianService.exportPDF(guardianReport);
      guardianService.downloadPDF(pdfBlob, test_type);
    } catch (error) {
      console.error('PDF export failed:', error);
      alert(`PDF export failed: ${error.message}`);
    } finally {
      setExporting(false);
    }
  };

  // Handle JSON export
  const handleExportJSON = async () => {
    setExporting(true);
    try {
      const jsonData = await guardianService.exportJSON(guardianReport);
      guardianService.downloadJSON(jsonData, test_type);
    } catch (error) {
      console.error('JSON export failed:', error);
      alert(`JSON export failed: ${error.message}`);
    } finally {
      setExporting(false);
    }
  };

  // The colour of the panel is the level that the answer gives itself ("success", "info",
  // "warning", "danger"). It used to be worked out here from `can_proceed` and the violations
  // alone, so an answer whose assumptions were not all assessed, with no violation among those
  // that were, was shown in the green of a test whose assumptions all hold. An answer without a
  // level is still read as before. Green is for an answer that says every assumption holds.
  const getSeverityColor = () => {
    const fromTheAnswer = LEVEL_COLOURS[guardian_status.level] || (
      doesNotRun(guardianReport) ? 'error'
        : violations.some(v => v.severity === 'warning') ? 'warning'
          : violations.length === 0 ? 'success' : 'info'
    );
    return fromTheAnswer === 'success' && assumptions_satisfied !== true ? 'info' : fromTheAnswer;
  };

  const getSeverityIcon = () => {
    const severity = getSeverityColor();
    switch (severity) {
      case 'error': return <ErrorIcon />;
      case 'warning': return <WarningIcon />;
      case 'success': return <CheckIcon />;
      default: return <InfoIcon />;
    }
  };

  // Format confidence score with golden ratio reference
  const formatConfidence = (score) => {
    const percentage = (score * 100).toFixed(1);
    const phiRatio = (score / (1 / PHI)).toFixed(2);
    return { percentage, phiRatio };
  };

  const confidence = hasScore ? formatConfidence(confidence_score) : null;

  // The answer's own words: the status, the test that was assessed, what was not assessed, and the
  // tests that it names with the reason for each. A name leads to a request of this page where the
  // page can run the test on its data, and to the page that runs it otherwise.
  const assessed = testAssessed(guardianReport);
  const replaced = testReplaced(guardianReport);
  const assessedOnes = guardianReport.assumptions_checked || [];
  const missing = notAssessed(guardianReport);
  const information = guardianReport.information || [];
  const named = testsNamed(guardianReport);
  const canRunHere = (test) => Boolean(onSelectAlternative) && (runsHere ? runsHere(test) === true : true);

  return (
    <AnimatePresence>
      <motion.div
        initial={{ opacity: 0, y: -20 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: 20 }}
        transition={{ duration: 0.5 }}
      >
        <Alert
          severity={getSeverityColor()}
          icon={<ShieldIcon />}
          action={
            <Box sx={{ display: 'flex', gap: 1 }}>
              {violations.length > 0 && (
                <IconButton
                  size="small"
                  onClick={() => setExpanded(!expanded)}
                >
                  {expanded ? <CollapseIcon /> : <ExpandIcon />}
                </IconButton>
              )}
            </Box>
          }
          sx={{
            mb: 2,
            border: '2px solid',
            borderColor: getSeverityColor() === 'error'
              ? theme.palette.error.main
              : theme.palette.warning.main,
            boxShadow: isDarkMode
              ? `0 4px 20px ${theme.palette.warning.dark}40`
              : `0 4px 20px ${theme.palette.warning.light}40`
          }}
        >
          <AlertTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            {getSeverityIcon()}
            <Typography variant="h6" component="span">
              Guardian Statistical Protection System
            </Typography>
            {guardianReport.status && (
              <Chip label={guardianReport.status} size="small" variant="outlined" data-testid="guardian-status" />
            )}
          </AlertTitle>

          {assessed && (
            <Typography variant="body2" data-testid="the-test-assessed">
              Test assessed: <strong>{assessed}</strong>
              {replaced && ` (requested: ${replaced})`}
            </Typography>
          )}

          {/* Main Status Message */}
          <Typography variant="body1" sx={{ mt: 1, mb: 2 }}>
            {guardian_status.message || 'Assumption check complete'}
          </Typography>

          {/* The assumptions that were assessed, as the answer lists them: by a check, or by what was declared */}
          {assessedOnes.length > 0 && (
            <Typography variant="body2" sx={{ mb: 1 }} data-testid="assessed">
              Assessed: {assessedOnes.map((name) => name.replace(/_/g, ' ')).join(', ')}.
            </Typography>
          )}

          {/* The assumptions that were not assessed, each with the sentence of the answer */}
          {missing.length > 0 && (
            <Box component="ul" sx={{ mt: 0, mb: 2, pl: 3 }} data-testid="not-assessed">
              {missing.map((each) => (
                <li key={each.assumption}>
                  <Typography variant="body2">
                    Not assessed: {each.assumption.replace(/_/g, ' ')}. {each.message}
                  </Typography>
                </li>
              ))}
            </Box>
          )}

          {/* What Guardian cannot see in the values, and the user declares */}
          {asks.length > 0 && (
            <TheStatementsOfTheUser
              asks={asks}
              declared={declaration.declared}
              onDeclare={declaration.onDeclare}
              sent={sentRequest}
              clear={guardianReport.status === 'clear'}
            />
          )}

          {/* What the answer gives for information only: a check that is no assumption of this test */}
          {information.map((each) => (
            <Typography key={each.assumption} variant="body2" sx={{ mb: 1 }} data-testid="for-information">
              For information: {each.assumption.replace(/_/g, ' ')}. {each.message}
              {each.p_value != null && ` ${each.test_name}: ${formatPClause(each.p_value)}.`}
            </Typography>
          ))}

          {/* Confidence Score Display */}
          {!hasScore && (
            <Typography variant="body2" sx={{ mb: 2 }} data-testid="no-confidence-score">
              Confidence Score: none.{' '}
              {doesNotRun(guardianReport)
                ? 'The test does not run.'
                : 'A score is given only when every assumption of the test was assessed.'}
            </Typography>
          )}
          {hasScore && (
          <Box sx={{ mb: 2 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 2 }}>
              <Typography variant="body2">
                Confidence Score:
              </Typography>
              <Box sx={{ flexGrow: 1 }}>
                <LinearProgress
                  variant="determinate"
                  value={confidence_score * 100}
                  sx={{
                    height: 10,
                    borderRadius: 5,
                    bgcolor: theme.palette.grey[isDarkMode ? 700 : 300],
                    '& .MuiLinearProgress-bar': {
                      borderRadius: 5,
                      background: confidence_score > 0.618
                        ? `linear-gradient(90deg, ${theme.palette.success.main}, ${theme.palette.success.light})`
                        : confidence_score > 0.382
                        ? `linear-gradient(90deg, ${theme.palette.warning.main}, ${theme.palette.warning.light})`
                        : `linear-gradient(90deg, ${theme.palette.error.main}, ${theme.palette.warning.main})`
                    }
                  }}
                />
              </Box>
              <Typography variant="body2" fontWeight="bold">
                {confidence.percentage}%
              </Typography>
              <Tooltip title={`φ-ratio: ${confidence.phiRatio}`}>
                <Chip
                  label="φ"
                  size="small"
                  sx={{
                    bgcolor: theme.palette.warning.main,
                    color: theme.palette.warning.contrastText,
                    fontWeight: 'bold'
                  }}
                />
              </Tooltip>
            </Box>
          </Box>
          )}

          {/* Quick Action Buttons */}
          <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
            {/* Transformation Wizard Button - Show if there are transformable violations */}
            {hasTransformableViolations && data && (
              <Tooltip title="Use data transformation to fix normality or variance violations">
                <Button
                  size="small"
                  variant="contained"
                  color="warning"
                  startIcon={<TransformIcon />}
                  onClick={() => setWizardOpen(true)}
                  sx={{
                    background: `linear-gradient(90deg, ${theme.palette.warning.main}, ${theme.palette.warning.light})`,
                    '&:hover': {
                      background: `linear-gradient(90deg, ${theme.palette.warning.dark}, ${theme.palette.warning.main})`
                    }
                  }}
                >
                  Fix Data
                </Button>
              </Tooltip>
            )}

            {Object.keys(visual_evidence).length > 0 && (
              <Button
                size="small"
                variant="outlined"
                startIcon={<ViewIcon />}
                onClick={onViewEvidence}
              >
                Visual Evidence
              </Button>
            )}

            {educationalMode && (
              <Button
                size="small"
                variant="outlined"
                startIcon={<LearnIcon />}
                onClick={() => setShowEducation(!showEducation)}
              >
                Learn More
              </Button>
            )}

            {/* Export Buttons */}
            <Tooltip title={
              canExport
                ? "Export this decision as PDF: the same request is sent again"
                : "Run the check again to export it"
            }>
              <span>
                <Button
                  size="small"
                  variant="outlined"
                  color="secondary"
                  startIcon={<PdfIcon />}
                  onClick={handleExportPDF}
                  disabled={exporting || !canExport}
                >
                  Export PDF
                </Button>
              </span>
            </Tooltip>

            <Tooltip title={
              canExport
                ? "Export this decision as JSON: the same request is sent again"
                : "Run the check again to export it"
            }>
              <span>
                <Button
                  size="small"
                  variant="outlined"
                  color="secondary"
                  startIcon={<JsonIcon />}
                  onClick={handleExportJSON}
                  disabled={exporting || !canExport}
                >
                  Export JSON
                </Button>
              </span>
            </Tooltip>
          </Box>

          {/* Expanded Violations Detail */}
          <Collapse in={expanded}>
            <Box sx={{ mt: 2, p: 2, bgcolor: 'background.paper', borderRadius: 1 }}>
              <Typography variant="subtitle2" fontWeight="bold" sx={{ mb: 1 }}>
                Assumption Check Details:
              </Typography>
              <List dense>
                {violations.map((violation, index) => (
                  <ListItem
                    key={index}
                    onClick={() => setSelectedViolation(violation)}
                    sx={{
                      cursor: 'pointer',
                      borderRadius: 1,
                      '&:hover': { bgcolor: 'action.hover' }
                    }}
                  >
                    <ListItemIcon>
                      {violation.severity === 'critical' ? <ErrorIcon color="error" /> :
                       violation.severity === 'warning' ? <WarningIcon color="warning" /> :
                       <InfoIcon color="info" />}
                    </ListItemIcon>
                    <ListItemText
                      primary={violation.assumption}
                      secondary={
                        <Box>
                          <Typography variant="body2">{violation.message}</Typography>
                          {violation.p_value != null && (
                            <Typography variant="caption" color="text.secondary">
                              p-value: {formatPValue(violation.p_value)} | Test: {violation.test_name}
                            </Typography>
                          )}
                        </Box>
                      }
                    />
                    <Chip
                      label={violation.severity}
                      size="small"
                      color={
                        violation.severity === 'critical' ? 'error' :
                        violation.severity === 'warning' ? 'warning' : 'default'
                      }
                    />
                  </ListItem>
                ))}
              </List>
            </Box>
          </Collapse>

          {/* The tests that the answer names, each with its reason */}
          {named.length > 0 && (
            <Paper sx={{ mt: 2, p: 2, bgcolor: 'background.paper' }} data-testid="tests-named">
              <Typography variant="subtitle2" fontWeight="bold" sx={{ mb: 1 }}>
                Guardian names {named.length === 1 ? 'another test' : 'other tests'}. None of them runs by itself:
              </Typography>
              {named.map(({ test, label, because }) => (
                <Box key={test} sx={{ mb: 1 }} data-testid={`named-${test}`}>
                  <Typography variant="body2">
                    <strong>{label}</strong>{because && `. ${because}`}
                  </Typography>
                  {/* A way to run a named test stands after a stop only: there the answer names the test that fits the
                      design. Beside a reported finding the name and its reason stand, and the sentence under them. */}
                  {doesNotRun(guardianReport) && canRunHere(test) && (
                    <Button size="small" variant="outlined" startIcon={<AlternativeIcon />}
                      onClick={() => onSelectAlternative(test)} sx={{ textTransform: 'none' }}>
                      Run {label}
                    </Button>
                  )}
                  {doesNotRun(guardianReport) && !canRunHere(test) && WHERE_A_TEST_RUNS[test] && (
                    <Button size="small" variant="text" startIcon={<AlternativeIcon />}
                      href={WHERE_A_TEST_RUNS[test].path} target="_blank" rel="noopener noreferrer"
                      sx={{ textTransform: 'none' }}>
                      It runs on the page {WHERE_A_TEST_RUNS[test].page}
                    </Button>
                  )}
                </Box>
              ))}
              {/* Beside a reported finding, and not after a stop: what choosing one of these tests now means */}
              {!doesNotRun(guardianReport) && (
                <Typography variant="caption" color="text.secondary" component="p" sx={{ mt: 1, mb: 0 }} data-testid="choosing-after-the-check">
                  {CHOOSING_AFTER_THE_CHECK}
                </Typography>
              )}
            </Paper>
          )}

          {/* Educational Content */}
          {educationalMode && (
            <Collapse in={showEducation}>
              <Paper sx={{
                mt: 2,
                p: 2,
                bgcolor: isDarkMode
                  ? theme.palette.warning.dark + '20'
                  : theme.palette.warning.light + '30'
              }}>
                <Typography variant="subtitle2" fontWeight="bold" sx={{ mb: 1, color: theme.palette.warning.main }}>
                  📚 Why These Assumptions Matter:
                </Typography>
                {violations.map((violation, index) => (
                  <Box key={index} sx={{ mb: 2 }}>
                    <Typography variant="body2" fontWeight="bold">
                      {violation.assumption}:
                    </Typography>
                    <Typography variant="body2" sx={{ ml: 2, mt: 0.5 }}>
                      {getEducationalContent(violation.assumption)}
                    </Typography>
                    {violation.recommendation && (
                      <Typography variant="body2" sx={{ ml: 2, mt: 0.5, fontStyle: 'italic' }}>
                        💡 {violation.recommendation}
                      </Typography>
                    )}
                  </Box>
                ))}
              </Paper>
            </Collapse>
          )}
        </Alert>

        {/* Violation Detail Dialog */}
        <Dialog
          open={Boolean(selectedViolation)}
          onClose={() => setSelectedViolation(null)}
          maxWidth="sm"
          fullWidth
        >
          {selectedViolation && (
            <>
              <DialogTitle>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                  <ShieldIcon sx={{ color: theme.palette.warning.main }} />
                  {selectedViolation.assumption} Violation Details
                </Box>
              </DialogTitle>
              <DialogContent>
                <Alert severity={selectedViolation.severity === 'critical' ? 'error' : 'warning'} sx={{ mb: 2 }}>
                  {selectedViolation.message}
                </Alert>
                <Typography variant="body2" sx={{ mb: 2 }}>
                  <strong>Test Used:</strong> {selectedViolation.test_name}
                </Typography>
                {selectedViolation.p_value != null && (
                  <Typography variant="body2" sx={{ mb: 2 }}>
                    <strong>P-value:</strong> {formatPValue(selectedViolation.p_value)}
                  </Typography>
                )}
                {selectedViolation.statistic && (
                  <Typography variant="body2" sx={{ mb: 2 }}>
                    <strong>Test Statistic:</strong> {selectedViolation.statistic}
                  </Typography>
                )}
                {selectedViolation.recommendation && (
                  <Typography variant="body2" sx={{ mb: 2 }}>
                    <strong>Recommendation:</strong> {selectedViolation.recommendation}
                  </Typography>
                )}
                {selectedViolation.visual_evidence && (
                  <Button
                    variant="outlined"
                    startIcon={<ChartIcon />}
                    onClick={() => onViewEvidence(selectedViolation.visual_evidence)}
                  >
                    View Visual Evidence
                  </Button>
                )}
              </DialogContent>
              <DialogActions>
                <Button onClick={() => setSelectedViolation(null)}>Close</Button>
              </DialogActions>
            </>
          )}
        </Dialog>

        {/* Transformation Wizard */}
        <TransformationWizard
          open={wizardOpen}
          onClose={() => setWizardOpen(false)}
          data={data}
          violations={violations}
          onTransformComplete={handleTransformComplete}
        />
      </motion.div>
    </AnimatePresence>
  );
};

// Helper function for educational content
const getEducationalContent = (assumption) => {
  const content = {
    'normality': 'Many parametric tests assume your data follows a normal (bell-shaped) distribution. Violations can lead to incorrect p-values and confidence intervals.',
    'variance_homogeneity': 'Equal variances across groups ensure fair comparison. Unequal variances can make one group appear more significant than it actually is.',
    'independence': 'Each observation should be independent. Violations (like repeated measures) can artificially reduce p-values.',
    'outliers': 'Extreme values can dramatically affect means and standard deviations, leading to false conclusions.',
    'sample_size': 'Small samples may not represent the population well and reduce the power to detect real effects.',
    'modality': 'Multiple peaks in your distribution suggest distinct subgroups that should be analyzed separately.'
  };
  return content[assumption] || 'This assumption helps ensure the validity of your statistical test.';
};

export default GuardianWarning;