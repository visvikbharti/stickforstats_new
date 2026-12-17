import React, { useState, useEffect } from 'react';
import guardianChecks from './guardianChecks.json';
import { motion } from 'framer-motion';
import './ProfessionalLanding.css';

// What a check of guardianChecks.json is called on this page, and its method where the page names
// one. The file is written from Guardian's registry of procedures, so the number of checks and the
// number of tests that have each are not typed here, and a check that no test has is not listed.
const CHECKS_IN_WORDS = {
  independence: { words: 'Independence of the units or rows' },
  outcome_type: { words: 'Type of the outcome' },
  normality: { words: 'Normality', method: 'Shapiro-Wilk (Anderson-Darling above 5,000 observations); Q-Q plots in the PDF report' },
  variance_homogeneity: { words: 'Homogeneity', method: "Levene's test for equal variances" },
  outliers: { words: 'Outliers', method: 'IQR and Z-score detection methods' },
  rank_resolution: { words: 'Smallest p-value a rank test can reach' },
  similar_shapes: { words: 'Similar shapes', method: 'Kolmogorov-Smirnov on median-centred groups, for rank tests' },
  linearity: { words: 'Linearity', method: 'Runs test on the residuals, and a linear versus quadratic fit' },
  expected_frequencies: { words: 'Expected counts of a table' },
  table_is_2x2: { words: 'A table of two rows and two columns' },
  homoscedasticity: { words: 'Homoscedasticity', method: 'Breusch-Pagan test on regression residuals' },
  serial_independence: { words: 'Serial independence', method: 'Lag-1 autocorrelation, when a request declares its data time-ordered' },
};

const ProfessionalLanding = ({ onEnter }) => {
  const [statsVisible, setStatsVisible] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => setStatsVisible(true), 500);
    return () => clearTimeout(timer);
  }, []);

  // Close mobile menu on escape key
  useEffect(() => {
    const handleEscape = (e) => {
      if (e.key === 'Escape') setMobileMenuOpen(false);
    };
    document.addEventListener('keydown', handleEscape);
    return () => document.removeEventListener('keydown', handleEscape);
  }, []);

  // Prevent body scroll when mobile menu is open
  useEffect(() => {
    if (mobileMenuOpen) {
      document.body.style.overflow = 'hidden';
    } else {
      document.body.style.overflow = '';
    }
    return () => { document.body.style.overflow = ''; };
  }, [mobileMenuOpen]);

  // Smooth scroll to section
  const scrollToSection = (sectionId) => {
    setMobileMenuOpen(false);
    const element = document.getElementById(sectionId);
    if (element) {
      element.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  return (
    <div className="professional-landing">
      {/* Navigation Bar */}
      <nav className="landing-nav">
        <div className="nav-container">
          <div className="logo" onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })} style={{ cursor: 'pointer' }}>
            <span className="logo-text">StickForStats</span>
            <span className="logo-tag">Statistical Integrity Platform</span>
          </div>

          {/* Desktop Navigation */}
          <div className="nav-links">
            <a href="#features" onClick={(e) => { e.preventDefault(); scrollToSection('features'); }}>Features</a>
            <a href="#guardian" onClick={(e) => { e.preventDefault(); scrollToSection('guardian'); }}>Guardian System</a>
            <a href="#precision" onClick={(e) => { e.preventDefault(); scrollToSection('precision'); }}>Precision</a>
            <a href="#about" onClick={(e) => { e.preventDefault(); scrollToSection('about'); }}>About</a>
          </div>

          {/* Mobile Hamburger Button */}
          <button
            className={`mobile-menu-toggle ${mobileMenuOpen ? 'open' : ''}`}
            onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
            aria-label="Toggle navigation menu"
            aria-expanded={mobileMenuOpen}
          >
            <span className="hamburger-line"></span>
            <span className="hamburger-line"></span>
            <span className="hamburger-line"></span>
          </button>
        </div>
      </nav>

      {/* Mobile Navigation Overlay */}
      {mobileMenuOpen && (
        <div className="mobile-nav-overlay" onClick={() => setMobileMenuOpen(false)}>
          <div className="mobile-nav-menu" onClick={(e) => e.stopPropagation()}>
            <a href="#features" onClick={(e) => { e.preventDefault(); scrollToSection('features'); }}>Features</a>
            <a href="#guardian" onClick={(e) => { e.preventDefault(); scrollToSection('guardian'); }}>Guardian System</a>
            <a href="#precision" onClick={(e) => { e.preventDefault(); scrollToSection('precision'); }}>Precision</a>
            <a href="#about" onClick={(e) => { e.preventDefault(); scrollToSection('about'); }}>About</a>
            <button className="mobile-cta" onClick={() => { setMobileMenuOpen(false); onEnter(); }}>
              Start Analysis →
            </button>
          </div>
        </div>
      )}

      {/* Hero Section */}
      <section className="hero-section">
        <div className="hero-container">
          <motion.div
            className="hero-content"
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.6 }}
          >
            {/* Critical Alert */}
            <div className="critical-alert">
              <span className="alert-badge">CRITICAL</span>
              {/* Nature's 2016 survey asked whether respondents had EVER tried and failed to
                  reproduce someone else's experiment -- not whether researchers fail to reproduce
                  published findings, which is what this banner used to say. */}
              <span className="alert-text">
                More than 70% of 1,576 researchers in a <em>Nature</em> survey said they had tried
                and failed to reproduce another scientist's experiments{' '}
                (<a
                  href="https://doi.org/10.1038/533452a"
                  target="_blank"
                  rel="noopener noreferrer"
                  title="Baker M. 1,500 scientists lift the lid on reproducibility. Nature 533, 452–454 (2016). doi:10.1038/533452a"
                >
                  Baker 2016, <em>Nature</em> 533:452–454
                </a>)
              </span>
            </div>

            {/* Main Headline */}
            <h1 className="main-headline">
              Publish Research with
              <br />
              <span className="highlight-text">Confidence</span>
            </h1>

            {/* Value Proposition */}
            <p className="value-proposition">
              A statistical analysis platform with built-in Guardian protection
              that guards against Type I errors before they happen. Trusted by researchers
              who value scientific integrity over p-hacking.
            </p>

            {/* Key Features Grid */}
            <div id="features" className="features-grid">
              <div className="feature-item">
                <div className="feature-icon guardian-icon">🛡️</div>
                <div className="feature-content">
                  <h3>Guardian System</h3>
                  <p>{guardianChecks.checks.length} assumption checks; each test runs the ones that apply to it</p>
                </div>
              </div>
              <div className="feature-item">
                <div className="feature-icon precision-icon">🎯</div>
                <div className="feature-content">
                  <h3>High-Precision Arithmetic</h3>
                  <p>Core test statistics carried at 50 significant digits, so a p-value of 1e-300 is reported as 1e-300 rather than rounded to zero</p>
                </div>
              </div>
              <div className="feature-item">
                <div className="feature-icon tests-icon">📊</div>
                <div className="feature-content">
                  <h3>46+ Statistical Tests</h3>
                  <p>Comprehensive suite with educational mode</p>
                </div>
              </div>
            </div>

            {/* CTA Buttons */}
            <div className="cta-group">
              <button className="primary-cta" onClick={onEnter}>
                Start Analysis
                <span className="cta-arrow">→</span>
              </button>
              <button className="secondary-cta" onClick={() => scrollToSection('documentation')}>
                View Documentation
              </button>
            </div>

            {/* Trust Indicators */}
            <div className="trust-indicators">
              <div className="trust-item">
                <span className="trust-number">46+</span>
                <span className="trust-label">Statistical Tests</span>
              </div>
              <div className="trust-item">
                <span className="trust-number">50</span>
                <span className="trust-label">Decimal Precision</span>
              </div>
              <div className="trust-item">
                <span className="trust-number">{guardianChecks.checks.length}</span>
                <span className="trust-label">Guardian Checks</span>
              </div>
            </div>
          </motion.div>
        </div>
      </section>

      {/* Guardian System Section */}
      <section id="guardian" className="guardian-section">
        <div className="section-container">
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: statsVisible ? 1 : 0 }}
            transition={{ duration: 0.8 }}
          >
            <h2 className="section-title">
              Statistical Validation
              <br />
              <span className="emphasis">Before Publication</span>
            </h2>

            <div className="guardian-demo">
              <div className="demo-card">
                <h3>Without Guardian</h3>
                <ul className="demo-list negative">
                  <li>❌ Assumptions unchecked</li>
                  <li>❌ p = 0.048 published</li>
                  <li>❌ False discovery</li>
                  <li>❌ Retraction required</li>
                </ul>
              </div>
              <div className="demo-card">
                <h3>With Guardian</h3>
                <ul className="demo-list positive">
                  <li>✅ Normality violation detected</li>
                  <li>✅ Alternative test suggested</li>
                  <li>✅ Correct p = 0.082</li>
                  <li>✅ Scientific integrity preserved</li>
                </ul>
              </div>
            </div>

            <div className="guardian-features">
              <div className="guardian-feature">
                <h4>Normality Check</h4>
                <p>Shapiro-Wilk or Anderson-Darling; Q-Q plots in the PDF report</p>
              </div>
              <div className="guardian-feature">
                <h4>Variance Homogeneity</h4>
                <p>Levene's test, median-centred</p>
              </div>
              <div className="guardian-feature">
                <h4>Independence Test</h4>
                <p>Lag-1 autocorrelation, run only when a request declares its data time-ordered (no screen does yet)</p>
              </div>
              <div className="guardian-feature">
                <h4>Outlier Detection</h4>
                <p>IQR fences and z-scores</p>
              </div>
              <div className="guardian-feature">
                <h4>Similar Group Shapes</h4>
                <p>Kolmogorov-Smirnov on median-centred groups, before a rank test</p>
              </div>
            </div>
          </motion.div>
        </div>
      </section>

      {/* Our Commitment */}
      <section id="about" className="credibility-section">
        <div className="section-container">
          <div className="credibility-content">
            <h2 className="commitment-title">Our Commitment to Statistical Integrity</h2>
            <p className="commitment-text">
              In a world where p-hacking and false positives plague scientific literature,
              StickForStats checks the assumptions of a test before it runs it, tells you when
              they fail, and reroutes to a test whose assumptions hold.
            </p>
            <p className="commitment-subtext">
              Assumptions are checked before the test runs, the decision trail is recorded, and
              where a quantity is mathematically undefined it is reported as undefined rather than
              as a plausible-looking number.
            </p>
          </div>
        </div>
      </section>

      {/* Documentation Section */}
      <section id="documentation" className="documentation-section">
        <div className="section-container">
          <h2 className="section-title">Platform Documentation</h2>
          <p className="section-subtitle">
            Comprehensive guide to using StickForStats for statistical analysis
          </p>

          <div className="documentation-grid">
            {/* Getting Started */}
            <div className="doc-card">
              <h3 className="doc-title">🚀 Getting Started</h3>
              <div className="doc-content">
                <h4>Quick Start</h4>
                <ol className="doc-list">
                  <li>Click "Start Analysis" to access the platform</li>
                  <li>Navigate to "Statistical Analysis Tools" for comprehensive suite</li>
                  <li>Begin with Module 1 (Data Profiling) to upload and analyze your CSV data</li>
                  <li>Progress through modules 2-7 for complete analysis workflow</li>
                </ol>
                <h4>Data Requirements</h4>
                <ul className="doc-list">
                  <li>Format: CSV files with headers</li>
                  <li>Size: Up to 1M observations supported</li>
                  <li>Columns: Numeric and categorical variables</li>
                  <li>Missing values: Handled automatically with multiple imputation options</li>
                </ul>
              </div>
            </div>

            {/* Guardian System */}
            <div className="doc-card">
              <h3 className="doc-title">🛡️ Guardian Statistical Protection</h3>
              <div className="doc-content">
                <h4>What It Does</h4>
                <p>
                  Guardian validates statistical assumptions BEFORE running tests, guarding
                  against the Type I errors and false positives that plague published research.
                </p>
                <h4>{guardianChecks.checks.length} Checks</h4>
                <ul className="doc-list">
                  {guardianChecks.checks.map((check) => (
                    <li key={check.name}>
                      <strong>{CHECKS_IN_WORDS[check.name].words}:</strong>{' '}
                      {CHECKS_IN_WORDS[check.name].method ? `${CHECKS_IN_WORDS[check.name].method}; ` : ''}
                      for {check.tests} of the {guardianChecks.tests} tests
                    </li>
                  ))}
                </ul>
                <h4>Confidence Scoring</h4>
                <p>
                  Each finding has a severity (minor, warning or critical). No finding stops a test: it is
                  reported with the result, and where the rules name another test for it, the answer names
                  that test with the reason. The confidence score summarises the severities: 100% with no
                  finding, 72% if all are minor, 44% if all are warnings and 17% if all are critical. A test
                  whose assumptions were not all assessed has no score, and neither has a test that does
                  not run.
                </p>
              </div>
            </div>

            {/* Available Modules */}
            <div className="doc-card">
              <h3 className="doc-title">📊 Analysis Modules</h3>
              <div className="doc-content">
                <h4>Module 1: Data Profiling</h4>
                <p>Comprehensive dataset overview with distributions and summary statistics</p>

                <h4>Module 2: Data Preprocessing</h4>
                <p>Handle missing values, scale features, encode categoricals, export cleaned data</p>

                <h4>Module 3: Visualization Suite</h4>
                <p>Interactive charts: distributions, scatter plots, box plots, heatmaps, time series</p>

                <h4>Module 4: Statistical Tests</h4>
                <p>40+ tests: normality, t-tests, ANOVA, correlation, chi-square, non-parametric</p>

                <h4>Module 5: Advanced Statistics</h4>
                <p>Two-way ANOVA, repeated measures, post-hoc tests, effect sizes</p>

                <h4>Module 6: Machine Learning</h4>
                <p>Regression, classification, clustering with cross-validation and metrics</p>

                <h4>Module 7: Advanced Regression</h4>
                <p>High-precision regression with robust methods (Huber, RANSAC, Theil-Sen)</p>
              </div>
            </div>

            {/* Statistical Tests */}
            <div className="doc-card">
              <h3 className="doc-title">📈 Statistical Tests Available</h3>
              <div className="doc-content">
                <h4>Parametric Tests</h4>
                <ul className="doc-list">
                  <li>One-sample t-test</li>
                  <li>Independent samples t-test</li>
                  <li>Paired samples t-test</li>
                  <li>One-way ANOVA</li>
                  <li>Two-way ANOVA</li>
                  <li>Repeated measures ANOVA</li>
                </ul>
                <h4>Non-Parametric Tests</h4>
                <ul className="doc-list">
                  <li>Mann-Whitney U test</li>
                  <li>Wilcoxon signed-rank test</li>
                  <li>Kruskal-Wallis H test</li>
                  <li>Friedman test</li>
                </ul>
                <h4>Correlation & Association</h4>
                <ul className="doc-list">
                  <li>Pearson correlation</li>
                  <li>Spearman rank correlation</li>
                  <li>Kendall's tau</li>
                  <li>Chi-square test of independence</li>
                </ul>
              </div>
            </div>

            {/* Technical Specs */}
            <div className="doc-card">
              <h3 className="doc-title">⚙️ Technical Details</h3>
              <div className="doc-content">
                <h4>Architecture</h4>
                <ul className="doc-list">
                  <li>Frontend: React 18 + Material-UI 5</li>
                  <li>Backend: Django REST Framework + Python 3.11</li>
                  <li>Statistical Computing: NumPy, SciPy, Statsmodels</li>
                  <li>Precision: mpmath / Python Decimal, 50 significant digits on the core tests</li>
                  <li>Real-time: WebSocket support for long computations</li>
                </ul>
                <h4>Data Privacy</h4>
                <ul className="doc-list">
                  <li>
                    Analyses run on our server, so the data you upload is sent there; a few
                    calculations run in your browser instead. What is kept, and for how long, is on
                    the <a href="/privacy">Privacy &amp; data</a> page
                  </li>
                  <li>Open source for transparency and auditability</li>
                </ul>
              </div>
            </div>

            {/* Usage Tips */}
            <div className="doc-card">
              <h3 className="doc-title">💡 Best Practices</h3>
              <div className="doc-content">
                <h4>Workflow Recommendations</h4>
                <ol className="doc-list">
                  <li><strong>Always start with profiling:</strong> Understand your data before testing</li>
                  <li><strong>Trust the Guardian:</strong> Don't ignore assumption violation warnings</li>
                  <li><strong>Use visualizations:</strong> Verify assumptions visually (Q-Q plots, residuals)</li>
                  <li><strong>Report confidence scores:</strong> Include Guardian scores in publications</li>
                  <li><strong>Export cleaned data:</strong> Save preprocessed datasets for reproducibility</li>
                </ol>
                <h4>Common Pitfalls to Avoid</h4>
                <ul className="doc-list">
                  <li>❌ Running parametric tests on non-normal data</li>
                  <li>❌ Ignoring unequal variance warnings</li>
                  <li>❌ Using t-tests with sample sizes &lt; 30</li>
                  <li>❌ P-hacking by running multiple tests without correction</li>
                  <li>✅ Use Guardian recommendations for alternative tests</li>
                  <li>✅ Apply Bonferroni correction for multiple comparisons</li>
                </ul>
              </div>
            </div>
          </div>

          {/* Quick Reference */}
          <div className="quick-reference">
            <h3>Quick Reference</h3>
            <div className="reference-grid">
              <div className="ref-item">
                <strong>Sample Size Guidelines</strong>
                <p>t-test: n ≥ 30 per group | ANOVA: n ≥ 20 per group | Regression: n ≥ 10×predictors</p>
              </div>
              <div className="ref-item">
                <strong>Significance Levels</strong>
                <p>Standard: α = 0.05 | Conservative: α = 0.01 | Exploratory: α = 0.10</p>
              </div>
              <div className="ref-item">
                <strong>Effect Size Interpretation</strong>
                <p>Small: d = 0.2 | Medium: d = 0.5 | Large: d = 0.8 (Cohen's guidelines)</p>
              </div>
              <div className="ref-item">
                <strong>Supported File Formats</strong>
                <p>CSV (recommended) | TSV | Excel (.xlsx via export)</p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Technical Specifications */}
      <section id="precision" className="specs-section">
        <div className="section-container">
          <h2 className="section-title">Technical Excellence</h2>
          <div className="specs-grid">
            <div className="spec-item">
              <h4>Precision</h4>
              <p>Arbitrary-precision arithmetic (mpmath and Python's Decimal) on the core test statistics and their tail probabilities, where 64-bit floats cancel to zero</p>
            </div>
            <div className="spec-item">
              <h4>Architecture</h4>
              <p>Django REST API backend with React frontend, WebSocket support</p>
            </div>
            <div className="spec-item">
              <h4>Validation</h4>
              <p>The core tests are checked against reference calculations in R and SciPy</p>
            </div>
            <div className="spec-item">
              <h4>Performance</h4>
              <p>Guardian&rsquo;s checks take under 4 s on a million observations per group (measured on a laptop)</p>
            </div>
          </div>
        </div>
      </section>

      {/* Final CTA */}
      <section className="final-cta-section">
        <div className="section-container">
          <h2 className="cta-headline">
            Ready to Ensure Statistical Integrity?
          </h2>
          <p className="cta-subtext">
            Join researchers who refuse to compromise on scientific accuracy
          </p>
          <button className="primary-cta large" onClick={onEnter}>
            Access Platform
            <span className="cta-arrow">→</span>
          </button>
          <p className="cta-note">
            No registration required • Free for academic use • Open source
          </p>
        </div>
      </section>
    </div>
  );
};

export default ProfessionalLanding;