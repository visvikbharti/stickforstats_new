/**
 * GuardianBadge Component
 * =======================
 *
 * A compact badge indicator for Guardian status.
 * Can be placed next to statistical results to show at-a-glance assumption status.
 *
 * @author StickForStats Development Team
 * @date 2026-01-26
 */

import React from 'react';
import {
  Box,
  Chip,
  Tooltip,
} from '@mui/material';
import {
  Shield as ShieldIcon,
  CheckCircle as CheckCircleIcon,
  Warning as WarningIcon,
  Error as ErrorIcon,
  HelpOutline as HelpOutlineIcon,
} from '@mui/icons-material';

/**
 * GuardianBadge Component
 */
const GuardianBadge = ({
  // null where no score is given. It used to default to 0 and was printed as "0%".
  confidenceScore = null,
  // whether the answer says that every assumption was assessed and none is violated
  assumptionsSatisfied = null,
  violations = [],
  // null: the caller holds no verdict. It used to default to true, and a badge that was given
  // nothing read "Valid", "All assumptions validated".
  canProceed = null,
  expertModeOverride = false,
  size = 'small',
  showScore = true,
  onClick,
}) => {
  // Count violations by severity
  const criticalCount = violations.filter((v) => v.severity === 'critical').length;
  const warningCount = violations.filter((v) => v.severity === 'warning').length;

  // Determine badge status
  const getStatus = () => {
    if (expertModeOverride) {
      return {
        color: 'warning',
        icon: ShieldIcon,
        label: 'Override',
        tooltip: 'Expert mode override active',
      };
    }
    if (canProceed === false || criticalCount > 0) {
      return {
        color: 'error',
        icon: ErrorIcon,
        label: criticalCount > 0 ? `${criticalCount} Critical` : 'Blocked',
        tooltip: `Critical violations: ${criticalCount}`,
      };
    }
    if (warningCount > 0) {
      return {
        color: 'warning',
        icon: WarningIcon,
        label: `${warningCount} Warning`,
        tooltip: `Warning violations: ${warningCount}`,
      };
    }
    if (canProceed !== true || assumptionsSatisfied !== true) {
      return {
        color: 'warning',
        icon: HelpOutlineIcon,
        label: 'Not verified',
        tooltip: 'The answer does not say that every assumption holds',
      };
    }
    return {
      color: 'success',
      icon: CheckCircleIcon,
      label: 'Valid',
      tooltip: 'All assumptions validated',
    };
  };

  const status = getStatus();
  const StatusIcon = status.icon;
  const hasScore = typeof confidenceScore === 'number' && Number.isFinite(confidenceScore);

  // Build tooltip content
  const tooltipContent = (
    <Box>
      <Box fontWeight="bold" mb={0.5}>
        Guardian Status: {status.label}
      </Box>
      <Box>Confidence: {hasScore ? `${confidenceScore.toFixed(0)}%` : 'no score is given'}</Box>
      {criticalCount > 0 && (
        <Box color="error.main">Critical violations: {criticalCount}</Box>
      )}
      {warningCount > 0 && (
        <Box color="warning.main">Warnings: {warningCount}</Box>
      )}
    </Box>
  );

  return (
    <Tooltip title={tooltipContent} arrow>
      <Chip
        size={size}
        icon={<StatusIcon fontSize="small" />}
        label={showScore && hasScore ? `${confidenceScore.toFixed(0)}%` : status.label}
        color={status.color}
        variant="outlined"
        onClick={onClick}
        sx={{
          cursor: onClick ? 'pointer' : 'default',
          fontWeight: 'bold',
          '& .MuiChip-icon': {
            color: `${status.color}.main`,
          },
        }}
      />
    </Tooltip>
  );
};

export default GuardianBadge;
