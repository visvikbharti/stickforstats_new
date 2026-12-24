/**
 * Guardian Service
 * ================
 * Frontend service layer for the Statistical Guardian system.
 * Sends a test's name, its data and what is declared about the design, and returns the server's answer.
 *
 * The answer says which assumptions were checked and what was found, which tests are named beside the
 * one that was asked for and why, and whether the test runs. A finding stops no test: a test does not
 * run when the request does not fit it, and the answer then gives the reason.
 */

const API_BASE_URL = (process.env.REACT_APP_API_URL || 'http://localhost:8000/api') + '/guardian';

// The body that was sent for each check, by the number the check's report carries (`client_request`).
// An export re-sends exactly that body, so what is exported is the decision that is on the screen.
// The exports used to build a request of their own from whatever column the page handed them.
const sentRequests = new Map();
const REQUESTS_KEPT = 40;
let lastRequest = 0;

class GuardianService {
  /**
   * Main Guardian check - validates all assumptions for a given test
   *
   * @param {Array|Object} data - The data to validate
   * @param {string} testType - The statistical test to be performed
   * @param {number} alpha - Significance level for assumption tests (default: 0.05)
   * @param {Object} [options] - Optional { design, observationOrder } and what is declared
   *   about the design: { matched, declaredIndependent, unitIds, outcomeType }, and { mu0 }, the
   *   null value of a test on one column. `design` picks the paired / one-sample / repeated
   *   form of a t-test or ANOVA name. A test is asked for by the name of the test that is
   *   computed: "t_test" is Welch's t-test, "student_t" the pooled-variance one.
   * @returns {Promise<Object>} Guardian report: status, violations, notes, recommendations
   */
  async checkAssumptions(data, testType, alpha = 0.05, options = {}) {
    try {
      const body = this.requestBody(data, testType, alpha, options);
      const response = await fetch(`${API_BASE_URL}/check/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(body)
      });

      if (!response.ok) {
        throw new Error(`Guardian API error: ${response.statusText}`);
      }

      const report = await response.json();
      if (report && typeof report === 'object') {
        lastRequest += 1;
        report.client_request = lastRequest;
        sentRequests.set(lastRequest, body);
        if (sentRequests.size > REQUESTS_KEPT) {
          sentRequests.delete(sentRequests.keys().next().value);
        }
      }
      return report;
    } catch (error) {
      console.error('Guardian check failed:', error);
      throw error;
    }
  }

  /**
   * The body of a check request. Only what was given is sent: a yes/no field that was not
   * given is left out, not sent as false.
   */
  requestBody(data, testType, alpha = 0.05, options = {}) {
    const { design, observationOrder, matched, declaredIndependent, unitIds, outcomeType, mu0 } = options;
    return {
      data,
      test_type: testType,
      alpha,
      ...(design ? { design } : {}),
      ...(observationOrder ? { observation_order: observationOrder } : {}),
      ...(typeof matched === 'boolean' ? { matched } : {}),
      ...(typeof declaredIndependent === 'boolean' ? { declared_independent: declaredIndependent } : {}),
      ...(unitIds ? { unit_ids: unitIds } : {}),
      ...(outcomeType ? { outcome_type: outcomeType } : {}),
      ...(typeof mu0 === 'number' && Number.isFinite(mu0) ? { mu0 } : {})
    };
  }

  /**
   * The body that was sent for the check that returned `report`, or undefined when the report
   * did not come from a check of this session (or is no longer kept).
   */
  requestFor(report) {
    return report && typeof report === 'object' ? sentRequests.get(report.client_request) : undefined;
  }

  /**
   * Check normality of data
   *
   * @param {Array} data - The data array to check
   * @param {number} alpha - Significance level (default: 0.05)
   * @returns {Promise<Object>} Normality test results
   */
  async checkNormality(data, alpha = 0.05) {
    try {
      const response = await fetch(`${API_BASE_URL}/validate/normality/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          data,
          alpha
        })
      });

      if (!response.ok) {
        throw new Error(`Normality check error: ${response.statusText}`);
      }

      return await response.json();
    } catch (error) {
      console.error('Normality check failed:', error);
      throw error;
    }
  }

  /**
   * Detect outliers in data
   *
   * @param {Array} data - The data array to check
   * @returns {Promise<Object>} Outlier detection results
   */
  async detectOutliers(data) {
    try {
      const response = await fetch(`${API_BASE_URL}/detect/outliers/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          data
        })
      });

      if (!response.ok) {
        throw new Error(`Outlier detection error: ${response.statusText}`);
      }

      return await response.json();
    } catch (error) {
      console.error('Outlier detection failed:', error);
      throw error;
    }
  }

  /**
   * Get assumption requirements for a specific test
   *
   * @param {string} testType - The statistical test type
   * @returns {Promise<Object>} Test requirements
   */
  async getTestRequirements(testType) {
    try {
      const response = await fetch(`${API_BASE_URL}/requirements/${testType}/`, {
        method: 'GET',
      });

      if (!response.ok) {
        throw new Error(`Requirements fetch error: ${response.statusText}`);
      }

      return await response.json();
    } catch (error) {
      console.error('Failed to fetch test requirements:', error);
      throw error;
    }
  }

  /**
   * Get all available test requirements
   *
   * @returns {Promise<Object>} All test requirements
   */
  async getAllTestRequirements() {
    try {
      const response = await fetch(`${API_BASE_URL}/requirements/`, {
        method: 'GET',
      });

      if (!response.ok) {
        throw new Error(`Requirements fetch error: ${response.statusText}`);
      }

      return await response.json();
    } catch (error) {
      console.error('Failed to fetch all test requirements:', error);
      throw error;
    }
  }

  /**
   * Health check for Guardian system
   *
   * @returns {Promise<Object>} Guardian system status
   */
  async healthCheck() {
    try {
      const response = await fetch(`${API_BASE_URL}/health/`, {
        method: 'GET',
      });

      if (!response.ok) {
        throw new Error(`Health check error: ${response.statusText}`);
      }

      return await response.json();
    } catch (error) {
      console.error('Guardian health check failed:', error);
      throw error;
    }
  }

  /**
   * Map frontend test names to backend test types
   *
   * @param {string} frontendTestName - Test name used in frontend
   * @returns {string} Backend test type
   */
  mapTestName(frontendTestName) {
    const mapping = {
      // Parametric tests
      't-test': 't_test',
      'one-sample-t': 't_test',
      'independent-t': 't_test',
      'paired-t': 't_test',
      'anova': 'anova',
      'one-way-anova': 'anova',
      'pearson': 'pearson',
      'regression': 'regression',

      // Non-parametric tests
      'mann-whitney': 'mann_whitney',
      'wilcoxon': 'mann_whitney',
      'kruskal-wallis': 'kruskal_wallis',
      'spearman': 'pearson',  // Uses similar assumptions

      // Categorical tests
      'chi-square': 'chi_square',
      'fisher': 'chi_square'
    };

    return mapping[frontendTestName.toLowerCase()] || frontendTestName;
  }

  /**
   * Export the decision of a check as PDF: the request of that check is sent again, unchanged.
   *
   * @param {Object} report - a report returned by checkAssumptions in this session
   * @returns {Promise<Blob>} PDF file as blob
   */
  async exportPDF(report) {
    try {
      const body = this.requestFor(report);
      if (!body) {
        throw new Error('This check is no longer in memory. Run it again, then export it.');
      }
      const response = await fetch(`${API_BASE_URL}/export/pdf/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(body)
      });

      if (!response.ok) {
        throw new Error(`PDF export error: ${response.statusText}`);
      }

      // Get PDF blob
      const blob = await response.blob();
      return blob;
    } catch (error) {
      console.error('PDF export failed:', error);
      throw error;
    }
  }

  /**
   * Export the decision of a check as JSON: the request of that check is sent again, unchanged.
   *
   * @param {Object} report - a report returned by checkAssumptions in this session
   * @returns {Promise<Object>} Complete JSON validation report
   */
  async exportJSON(report) {
    try {
      const body = this.requestFor(report);
      if (!body) {
        throw new Error('This check is no longer in memory. Run it again, then export it.');
      }
      const response = await fetch(`${API_BASE_URL}/export/json/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(body)
      });

      if (!response.ok) {
        throw new Error(`JSON export error: ${response.statusText}`);
      }

      return await response.json();
    } catch (error) {
      console.error('JSON export failed:', error);
      throw error;
    }
  }

  /**
   * Helper function to trigger download of PDF report
   *
   * @param {Blob} pdfBlob - PDF file as blob
   * @param {string} testType - Test type for filename
   */
  downloadPDF(pdfBlob, testType) {
    const url = window.URL.createObjectURL(pdfBlob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `guardian_validation_report_${testType}_${new Date().toISOString().split('T')[0]}.pdf`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    window.URL.revokeObjectURL(url);
  }

  /**
   * Helper function to trigger download of JSON report
   *
   * @param {Object} jsonData - JSON report data
   * @param {string} testType - Test type for filename
   */
  downloadJSON(jsonData, testType) {
    const dataStr = JSON.stringify(jsonData, null, 2);
    const blob = new Blob([dataStr], { type: 'application/json' });
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `guardian_validation_report_${testType}_${new Date().toISOString().split('T')[0]}.json`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    window.URL.revokeObjectURL(url);
  }
}

// Export singleton instance
const guardianService = new GuardianService();
export default guardianService;
