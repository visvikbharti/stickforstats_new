"""
Guardian Module - Statistical Assumption Validation System
=========================================================

Guardian has rules for the procedures of its registry (procedures.py) and for nothing else.

- A request that names one of them is decided by the router (router.py): the test runs, or the
  request stops and says why. What the checks found is reported with the result. GuardianCore.check
  returns that decision as a GuardianReport.
- A request that names another analysis has no report. GuardianCore.check raises
  NotAssessedByGuardian, and the answer carries the marker "not assessed by Guardian" (scope.py)
  with none of the fields of a report.

Exports:
- GuardianCore: reads a request and asks the router
- GuardianReport: the decision of the router with what the checks found
- NotAssessedByGuardian: raised for an analysis outside the registry
- AssumptionViolation: Individual violation details
- GuardianServiceWrapper: runs a computation behind the check of one of the procedures
- GuardianEnrichedResult: the result of that computation with the report
- guardian_protected: Decorator for the same
- GuardianIntegratedService: Base class for services that compute procedures
"""

from .guardian_core import (
    GuardianCore,
    GuardianReport,
    NotAssessedByGuardian,
    AssumptionViolation,
    GuardianAuditEntry,
    ContextualSeverityAdjuster,
    NormalityValidator,
    VarianceHomogeneityValidator,
    IndependenceValidator,
    OutlierDetector,
    SampleSizeValidator,
    ModalityDetector,
    LinearityValidator,
    HomoscedasticityValidator,
    SEVERITY_WEIGHTS,
    GUARDIAN_CITATIONS,
)

from .service_integration import (
    GuardianServiceWrapper,
    GuardianEnrichedResult,
    GuardianIntegratedService,
    guardian_protected,
    resolve_test_type,
    TEST_TYPE_ALIASES,
)

__all__ = [
    # Core classes
    "GuardianCore",
    "GuardianReport",
    "NotAssessedByGuardian",
    "AssumptionViolation",
    "GuardianAuditEntry",
    "ContextualSeverityAdjuster",
    # Validators
    "NormalityValidator",
    "VarianceHomogeneityValidator",
    "IndependenceValidator",
    "OutlierDetector",
    "SampleSizeValidator",
    "ModalityDetector",
    "LinearityValidator",
    "HomoscedasticityValidator",
    # Constants
    "SEVERITY_WEIGHTS",
    "GUARDIAN_CITATIONS",
    # Service integration
    "GuardianServiceWrapper",
    "GuardianEnrichedResult",
    "GuardianIntegratedService",
    "guardian_protected",
    "resolve_test_type",
    "TEST_TYPE_ALIASES",
]
