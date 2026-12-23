/**
 * ReviewerReport — Reviewer Mode (Pillar 2)
 * ==========================================
 *
 * Compact, editor-facing rendering of a ManuscriptReviewReport. Designed
 * to be absorbed in 60 seconds:
 *
 *   1. What the checks found: the number of findings, by the severity that each rule gives its finding.
 *      No verdict on the manuscript: no "pass", no grade, no word on its quality, no advice to accept or revise.
 *   2. At-a-glance stats: checklist score, consistency rate, decision / gross errors.
 *   3. Top 3 Concerns: triaged from `findings[]` by severity weight.
 *   4. What the manuscript does well: a collapsed summary of positive_findings.
 *   5. All findings: a collapsed accordion for editors who want the full list.
 *
 * Sibling component to `ManuscriptAnalyzer.jsx`, which is author-facing and
 * deliberately exposes the full 45-rule detail. Both consume the same
 * `/api/v1/manuscript/analyze/` payload; this one triages.
 */

import React, { useMemo, useState } from 'react';
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Alert,
  AlertTitle,
  Box,
  Button,
  Chip,
  IconButton,
  LinearProgress,
  Paper,
  Snackbar,
  Stack,
  Tooltip,
  Typography,
} from '@mui/material';
import {
  Assignment as ChecklistIcon,
  ContentCopy,
  ErrorOutline,
  ExpandMore,
  InfoOutlined,
  Print as PrintIcon,
  Share as ShareIcon,
  Upload as UploadIcon,
  WarningAmber,
} from '@mui/icons-material';
import { CHECKLIST_SCORE, CHECKLIST_SCORE_MEANS } from './names';

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

// Severity order matches ManuscriptAnalyzer.jsx. Lower index = higher priority.
export const SEVERITY_ORDER = [
  'blocking',
  'critical',
  'major',
  'moderate',
  'minor',
];

const SEVERITY_CFG = {
  blocking: { color: 'error', label: 'Blocking', Icon: ErrorOutline },
  critical: { color: 'error', label: 'Critical', Icon: ErrorOutline },
  major: { color: 'warning', label: 'Major', Icon: WarningAmber },
  moderate: { color: 'info', label: 'Moderate', Icon: InfoOutlined },
  minor: { color: 'info', label: 'Minor', Icon: InfoOutlined },
};

// Pretty-print finding categories. Backend emits snake_case keys like
// "multiple_testing" from the 7 advanced validators; the fallback below
// humanises anything not explicitly listed.
const CATEGORY_LABELS = {
  consistency: 'Consistency',
  reporting: 'Reporting',
  methodology: 'Methodology',
  sqs: 'Reporting checklist',
  multiple_testing: 'Multiple testing',
  effect_size: 'Effect size',
  power: 'Statistical power',
  reproducibility: 'Reproducibility',
  checklist: 'Guideline checklist',
};

export const formatCategory = (cat) => {
  if (!cat) return '';
  const key = String(cat).toLowerCase();
  if (CATEGORY_LABELS[key]) return CATEGORY_LABELS[key];
  // Fallback: underscore→space, capitalise first letter.
  const words = key.replace(/_/g, ' ').trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
};

// What stands over a report: what the checks found, and what a finding is. The answer's `overall_assessment` and
// `sqs_grade` are fields of the API still; this report does not print them, because each reads as a verdict on the
// quality of the manuscript, and the checks give none.
export const WHAT_A_FINDING_IS =
  'A finding is a rule of the checks that matched the text, or a reported number that the other reported numbers do ' +
  'not reproduce. The findings are listed below. They are no verdict on the manuscript.';

// ---------------------------------------------------------------------------
// Pure helpers (exported so tests can hit them directly)
// ---------------------------------------------------------------------------

/** Rank a severity string. Unknown severities sort after 'minor'. */
const severityRank = (sev) => {
  const idx = SEVERITY_ORDER.indexOf(String(sev || '').toLowerCase());
  return idx === -1 ? SEVERITY_ORDER.length : idx;
};

/** Triaged top-N findings. Stable-sorted: severity first, original order second. */
export const pickTopConcerns = (findings = [], n = 3) => {
  const indexed = findings.map((f, i) => ({ f, i }));
  indexed.sort((a, b) => {
    const sev = severityRank(a.f.severity) - severityRank(b.f.severity);
    return sev !== 0 ? sev : a.i - b.i;
  });
  return indexed.slice(0, n).map((x) => x.f);
};

/** Format a 0–100 score as a compact string. */
const fmtScore = (v) =>
  typeof v === 'number' && Number.isFinite(v) ? `${Math.round(v)}/100` : '—';

/** The findings of a report counted by their severity, in the order of SEVERITY_ORDER; an unknown severity is "other". */
export const findingsBySeverity = (findings = []) => {
  const counts = new Map(SEVERITY_ORDER.map((severity) => [severity, 0]));
  let other = 0;
  findings.forEach((finding) => {
    const severity = String(finding?.severity || '').toLowerCase();
    if (counts.has(severity)) counts.set(severity, counts.get(severity) + 1);
    else other += 1;
  });
  const listed = [...counts.entries()].filter(([, n]) => n > 0);
  return other > 0 ? [...listed, ['other', other]] : listed;
};

/** The one line over a report: how many findings the checks reported, and of which severities. */
export const whatTheChecksFound = (report) => {
  const findings = report?.findings || [];
  if (findings.length === 0) return 'The checks reported no finding';
  const counted = findingsBySeverity(findings).map(([severity, n]) => `${n} ${severity}`).join(', ');
  return `The checks reported ${findings.length} finding${findings.length === 1 ? '' : 's'}: ${counted}`;
};

// ---------------------------------------------------------------------------
// Sub-components
// ---------------------------------------------------------------------------

const WhatTheChecksFound = ({ report }) => (
  <Paper
    variant="outlined"
    data-testid="what-the-checks-found"
    sx={{ p: 3, display: 'flex', alignItems: 'center', gap: 2, borderLeft: 6, borderLeftColor: 'divider' }}
  >
    <InfoOutlined sx={{ fontSize: 40, flexShrink: 0 }} color="action" />
    <Box sx={{ flex: 1 }}>
      <Typography variant="h5" fontWeight={600} sx={{ lineHeight: 1.2 }}>
        {whatTheChecksFound(report)}
      </Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
        {WHAT_A_FINDING_IS}
      </Typography>
    </Box>
  </Paper>
);

const StatChip = ({ label, value, helperText, tone = 'default' }) => (
  <Tooltip title={helperText || ''} arrow placement="bottom" disableHoverListener={!helperText}>
    <Paper
      variant="outlined"
      sx={{ px: 2, py: 1.25, minWidth: 140, textAlign: 'left' }}
    >
      <Typography variant="caption" color="text.secondary" sx={{ textTransform: 'uppercase', letterSpacing: 0.6 }}>
        {label}
      </Typography>
      <Typography
        variant="h6"
        fontWeight={600}
        color={tone === 'default' ? 'text.primary' : `${tone}.main`}
        sx={{ mt: 0.25 }}
      >
        {value}
      </Typography>
    </Paper>
  </Tooltip>
);

const AtAGlance = ({ report }) => {
  const consistencyPct =
    typeof report?.consistency_rate === 'number'
      ? `${Math.round(report.consistency_rate * 100)}%`
      : 'none: no claim could be computed again';
  return (
    <>
    <Stack direction="row" spacing={1.5} flexWrap="wrap" useFlexGap>
      <StatChip
        label={CHECKLIST_SCORE}
        value={fmtScore(report?.sqs_score)}
        helperText={CHECKLIST_SCORE_MEANS}
      />
      <StatChip
        label="Claims"
        value={
          report?.claims_found != null
            ? `${report.claims_consistent ?? 0}/${report.claims_found}`
            : '—'
        }
        helperText={`${report?.claims_consistent ?? 0} consistent, ${report?.claims_inconsistent ?? 0} inconsistent of ${report?.claims_found ?? 0} statistical claims extracted.`}
      />
      <StatChip
        label="Consistency"
        value={consistencyPct}
        helperText="Fraction of extracted statistical claims that pass STATCHECK-style recomputation."
      />
      <StatChip
        label="Decision errors"
        value={report?.decision_errors ?? '—'}
        tone={(report?.decision_errors ?? 0) > 0 ? 'warning' : 'default'}
        helperText="Reported p-value crosses a significance threshold that the recomputed value does not — the conclusion would flip."
      />
      <StatChip
        label="Gross errors"
        value={report?.gross_errors ?? '—'}
        tone={(report?.gross_errors ?? 0) > 0 ? 'error' : 'default'}
        helperText="Recomputed statistic differs from reported value by an order of magnitude or more."
      />
      {typeof report?.checklist_completion_pct === 'number' && (
        <StatChip
          label="Guideline checklist"
          value={`${Math.round(report.checklist_completion_pct)}%`}
          tone={
            report.checklist_completion_pct >= 80
              ? 'success'
              : report.checklist_completion_pct >= 50
              ? 'warning'
              : 'error'
          }
          helperText={
            report?.discipline_guideline
              ? `Compliance with the ${report.discipline_guideline} reporting checklist.`
              : 'Discipline-specific reporting-checklist completion.'
          }
        />
      )}
    </Stack>
    <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>
      {CHECKLIST_SCORE}: {CHECKLIST_SCORE_MEANS[0].toLowerCase() + CHECKLIST_SCORE_MEANS.slice(1)}
    </Typography>
    </>
  );
};

export const DisciplineCompliancePanel = ({ report }) => {
  const profile = report?.discipline_profile;
  const guideline = report?.discipline_guideline;
  const pct = report?.checklist_completion_pct;
  const missing = report?.checklist_missing_required || [];

  // If no discipline profile was applied (field='general' or unknown),
  // the panel is a no-op. Keeps the UI honest: we only make CONSORT-style
  // compliance claims when a profile was actually selected.
  if (!profile && pct == null) return null;

  const pctNum = typeof pct === 'number' && Number.isFinite(pct) ? pct : null;
  const tone = pctNum == null
    ? 'info'
    : pctNum >= 80 ? 'success' : pctNum >= 50 ? 'warning' : 'error';

  return (
    <Paper
      variant="outlined"
      data-testid="discipline-panel"
      data-guideline={guideline || ''}
      sx={{ p: 2.5 }}
    >
      <Stack direction="row" spacing={1.5} alignItems="center" sx={{ mb: 1 }}>
        <ChecklistIcon color={tone} />
        <Typography variant="subtitle1" fontWeight={600}>
          {guideline
            ? `${guideline} compliance`
            : 'Discipline checklist'}
        </Typography>
        {profile && (
          <Chip
            size="small"
            label={profile}
            variant="outlined"
            sx={{ textTransform: 'capitalize' }}
          />
        )}
        {pctNum != null && (
          <Chip
            size="small"
            label={`${Math.round(pctNum)}%`}
            color={tone}
            variant="outlined"
          />
        )}
      </Stack>

      {pctNum != null && (
        <LinearProgress
          variant="determinate"
          value={Math.max(0, Math.min(100, pctNum))}
          color={tone}
          sx={{ mb: missing.length > 0 ? 1.5 : 0, height: 6, borderRadius: 3 }}
        />
      )}

      {missing.length > 0 && (
        <Alert severity="warning" variant="outlined" sx={{ mt: 1 }}>
          <AlertTitle sx={{ mb: 0.5 }}>
            {missing.length} required item{missing.length === 1 ? '' : 's'} missing
          </AlertTitle>
          <Box component="ul" sx={{ m: 0, pl: 2.5 }}>
            {missing.map((name) => (
              <li key={name}>
                <Typography variant="body2">{name}</Typography>
              </li>
            ))}
          </Box>
        </Alert>
      )}
    </Paper>
  );
};

const ConcernCard = ({ finding }) => {
  const cfg = SEVERITY_CFG[String(finding.severity).toLowerCase()] || SEVERITY_CFG.minor;
  const { Icon } = cfg;
  return (
    <Paper
      variant="outlined"
      sx={{
        p: 2,
        borderLeft: 4,
        borderLeftColor: `${cfg.color}.main`,
      }}
    >
      <Stack direction="row" spacing={1.5}>
        <Icon color={cfg.color} sx={{ mt: 0.25 }} />
        <Box sx={{ flex: 1 }}>
          <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 0.5 }}>
            <Chip size="small" label={cfg.label} color={cfg.color} variant="outlined" />
            {finding.category && (
              <Chip
                size="small"
                label={formatCategory(finding.category)}
                variant="outlined"
              />
            )}
          </Stack>
          <Typography variant="subtitle2" fontWeight={600}>
            {finding.title}
          </Typography>
          {finding.description && (
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
              {finding.description}
            </Typography>
          )}
          {finding.recommendation && (
            <Alert severity="info" variant="outlined" sx={{ mt: 1 }}>
              <strong>Recommendation:</strong> {finding.recommendation}
            </Alert>
          )}
          {finding.evidence && (
            <Typography
              variant="caption"
              color="text.secondary"
              component="pre"
              sx={{
                mt: 1,
                p: 1,
                background: 'background.subtle',
                borderRadius: 0.5,
                whiteSpace: 'pre-wrap',
                fontFamily: 'monospace',
              }}
            >
              {finding.evidence}
            </Typography>
          )}
        </Box>
      </Stack>
    </Paper>
  );
};

// ---------------------------------------------------------------------------
// Main component
// ---------------------------------------------------------------------------

const ReviewerReport = ({ report, submissionId, onAnalyzeAnother }) => {
  const [snackbar, setSnackbar] = useState(null);
  const topConcerns = useMemo(
    () => pickTopConcerns(report?.findings || [], 3),
    [report]
  );
  const remainingCount = Math.max((report?.findings?.length || 0) - topConcerns.length, 0);

  if (!report) {
    return (
      <Alert severity="info" variant="outlined">
        No report loaded.
      </Alert>
    );
  }

  const handlePrint = () => window.print();

  const handleShare = async () => {
    if (!submissionId) {
      setSnackbar('No submission ID yet — analyze a manuscript first.');
      return;
    }
    const url = `${window.location.origin}/review/${submissionId}`;
    try {
      await navigator.clipboard.writeText(url);
      setSnackbar(`Copied ${url}`);
    } catch {
      setSnackbar(url);
    }
  };

  return (
    <Stack spacing={2.5} className="reviewer-report" data-testid="reviewer-report">
      {/* Print CSS — hide action buttons and accordions-collapsed-state for print */}
      <style>{`
        @media print {
          .reviewer-action-bar { display: none !important; }
          .reviewer-report .MuiAccordion-root { page-break-inside: avoid; }
          .reviewer-report { color: #000; }
          .MuiPaper-root { box-shadow: none !important; border-color: #999 !important; }
        }
      `}</style>

      {/* Heading line — title + submission id */}
      <Box>
        <Typography variant="h4" fontWeight={700} sx={{ lineHeight: 1.2 }}>
          {report.title || 'Untitled manuscript'}
        </Typography>
        <Stack direction="row" spacing={1.5} alignItems="center" sx={{ mt: 0.5 }} flexWrap="wrap">
          {(report.authors || []).slice(0, 4).map((a, i) => (
            <Typography key={`${a}-${i}`} variant="body2" color="text.secondary">
              {a}{i < Math.min(report.authors.length, 4) - 1 ? ';' : ''}
            </Typography>
          ))}
          {(report.authors || []).length > 4 && (
            <Typography variant="body2" color="text.secondary">
              …and {report.authors.length - 4} more
            </Typography>
          )}
          {submissionId && (
            <Typography
              variant="caption"
              color="text.secondary"
              sx={{ fontFamily: 'monospace' }}
            >
              submission {submissionId.slice(0, 8)}
            </Typography>
          )}
        </Stack>
      </Box>

      <WhatTheChecksFound report={report} />
      <AtAGlance report={report} />
      <DisciplineCompliancePanel report={report} />

      {/* Top concerns */}
      <Box>
        <Typography variant="h6" fontWeight={600} sx={{ mb: 1 }}>
          Top concerns
        </Typography>
        {topConcerns.length === 0 ? (
          <Alert severity="success" variant="outlined">
            No concerns detected above the minor threshold.
          </Alert>
        ) : (
          <Stack spacing={1.5}>
            {topConcerns.map((f, i) => (
              <ConcernCard key={`${f.title}-${i}`} finding={f} />
            ))}
          </Stack>
        )}
      </Box>

      {/* What the manuscript does well */}
      {(report.positive_findings || []).length > 0 && (
        <Accordion variant="outlined" disableGutters elevation={0}>
          <AccordionSummary expandIcon={<ExpandMore />}>
            <Typography variant="subtitle1" fontWeight={600}>
              What the manuscript does well ({report.positive_findings.length})
            </Typography>
          </AccordionSummary>
          <AccordionDetails>
            <Stack spacing={1}>
              {report.positive_findings.map((p, i) => (
                <Alert key={`${p.title}-${i}`} severity="success" variant="outlined">
                  <strong>{p.title}</strong>
                  {p.description ? ` — ${p.description}` : ''}
                </Alert>
              ))}
            </Stack>
          </AccordionDetails>
        </Accordion>
      )}

      {/* All findings */}
      {remainingCount > 0 && (
        <Accordion variant="outlined" disableGutters elevation={0}>
          <AccordionSummary expandIcon={<ExpandMore />}>
            <Typography variant="subtitle1" fontWeight={600}>
              All findings ({report.findings.length})
            </Typography>
          </AccordionSummary>
          <AccordionDetails>
            <Stack spacing={1.5}>
              {report.findings.map((f, i) => (
                <ConcernCard key={`${f.title}-${i}`} finding={f} />
              ))}
            </Stack>
          </AccordionDetails>
        </Accordion>
      )}

      {/* Action bar */}
      <Stack
        direction="row"
        spacing={1}
        className="reviewer-action-bar"
        sx={{ pt: 1, flexWrap: 'wrap' }}
      >
        <Button
          variant="outlined"
          startIcon={<PrintIcon />}
          onClick={handlePrint}
        >
          Download PDF
        </Button>
        <Button
          variant="outlined"
          startIcon={<ShareIcon />}
          onClick={handleShare}
          disabled={!submissionId}
        >
          Share link
        </Button>
        {submissionId && (
          <Tooltip title={`Submission ${submissionId}`}>
            <IconButton
              size="small"
              aria-label="copy submission id"
              onClick={() => {
                navigator.clipboard?.writeText(submissionId);
                setSnackbar(`Copied ${submissionId}`);
              }}
            >
              <ContentCopy fontSize="small" />
            </IconButton>
          </Tooltip>
        )}
        {onAnalyzeAnother && (
          <Button variant="text" startIcon={<UploadIcon />} onClick={onAnalyzeAnother}>
            Analyze another manuscript
          </Button>
        )}
      </Stack>

      <Snackbar
        open={Boolean(snackbar)}
        autoHideDuration={3000}
        onClose={() => setSnackbar(null)}
        message={snackbar || ''}
      />
    </Stack>
  );
};

export default ReviewerReport;
