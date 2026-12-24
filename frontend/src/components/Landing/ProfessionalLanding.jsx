import React, { useState, useEffect } from 'react';
import guardianChecks from './guardianChecks.json';
import checksInWords from './guardianChecksInWords.json';
import { PAGES_THAT_ASK_GUARDIAN } from './pagesThatAskGuardian';
import './ProfessionalLanding.css';

// The page says what the article says of Guardian, and no more. The sentences on what Guardian does and
// does not do are those of the article (paper/bmc_bioinformatics/manuscript.md). The checks are read from two
// files that are written from Guardian's registry of procedures: no number and no method is typed here.
const THE_FOUR_WORDS = [
  { word: 'clear', means: 'Every assumption of the test was assessed, and no finding is reported.' },
  { word: 'caveats', means: 'The test ran, and at least one finding is reported beside its result, with its severity (minor, warning or critical).' },
  { word: 'unverified', means: 'The test ran, and at least one assumption was not assessed: for example, the unit of analysis was not declared.' },
  { word: 'blocked', means: 'The test does not run. The answer gives the reason and, where the rule names one, the test that fits.' },
];

const ProfessionalLanding = ({ onEnter }) => {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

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

  const sections = [
    { id: 'guardian', label: 'What Guardian does' },
    { id: 'checks', label: 'The checks' },
    { id: 'pages', label: 'Where it is asked' },
    { id: 'about', label: 'The other parts' },
  ];

  return (
    <div className="professional-landing">
      {/* Navigation Bar */}
      <nav className="landing-nav">
        <div className="nav-container">
          <div className="logo" onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })} style={{ cursor: 'pointer' }}>
            <span className="logo-text">StickForStats</span>
            <span className="logo-tag">Statistical analysis with assumption checks</span>
          </div>

          {/* Desktop Navigation */}
          <div className="nav-links">
            {sections.map((section) => (
              <a key={section.id} href={`#${section.id}`} onClick={(e) => { e.preventDefault(); scrollToSection(section.id); }}>
                {section.label}
              </a>
            ))}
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
            {sections.map((section) => (
              <a key={section.id} href={`#${section.id}`} onClick={(e) => { e.preventDefault(); scrollToSection(section.id); }}>
                {section.label}
              </a>
            ))}
            <button className="mobile-cta" onClick={() => { setMobileMenuOpen(false); onEnter(); }}>
              Start Analysis →
            </button>
          </div>
        </div>
      )}

      {/* Hero Section */}
      <section className="hero-section">
        <div className="hero-container">
          <div className="hero-content">
            <h1 className="main-headline">
              StickForStats
              <br />
              <span className="highlight-text">Assumption checks before a statistical test</span>
            </h1>

            <p className="value-proposition">
              StickForStats is an open-source web platform for statistical analysis. Its Guardian system checks the
              assumptions of a test before the test is run, for the {guardianChecks.tests} procedures of its registry,
              on the routes that ask it, and reports what it found with the result; an analysis outside the registry
              is said to be not assessed.
            </p>

            <div className="cta-group">
              <button className="primary-cta" onClick={onEnter}>
                Start Analysis
                <span className="cta-arrow">→</span>
              </button>
              <button className="secondary-cta" onClick={() => scrollToSection('guardian')}>
                What Guardian does
              </button>
            </div>

            <div className="trust-indicators">
              <div className="trust-item">
                <span className="trust-number">{guardianChecks.tests}</span>
                <span className="trust-label">procedures in the registry</span>
              </div>
              <div className="trust-item">
                <span className="trust-number">{guardianChecks.checks.length}</span>
                <span className="trust-label">kinds of check</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* What Guardian does, and what it does not do */}
      <section id="guardian" className="guardian-section">
        <div className="section-container">
          <h2 className="section-title">What Guardian does</h2>
          <div className="guardian-demo">
            <div className="demo-card">
              <h3>It does</h3>
              <ul className="demo-list">
                <li>It checks the assumptions of the requested test before the test is run.</li>
                <li>It reports every finding with its severity beside the result of the test.</li>
                <li>
                  It stops a test only for a reason of design (the unit of analysis, the type of the outcome, the
                  shape of the request) or because the statistic is not defined on the data.
                </li>
                <li>It asks for the unit of analysis where the values cannot show it.</li>
              </ul>
            </div>
            <div className="demo-card">
              <h3>It does not</h3>
              <ul className="demo-list">
                <li>It names a test that fits, and runs none in place of the requested one.</li>
                <li>It does not verify an analysis: what it could not check it reports as not assessed.</li>
                <li>It does not choose a test by a preliminary test of an assumption.</li>
                <li>It does not test from the values whether observations are independent: that is declared.</li>
              </ul>
            </div>
          </div>

          <h3 className="commitment-title">The four words of a result</h3>
          <div className="guardian-features">
            {THE_FOUR_WORDS.map((entry) => (
              <div className="guardian-feature" key={entry.word}>
                <h4>{entry.word}</h4>
                <p>{entry.means}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* The checks, from the registry */}
      <section id="checks" className="documentation-section">
        <div className="section-container">
          <h2 className="section-title">The {checksInWords.rows.length} kinds of check</h2>
          <p className="section-subtitle">
            Each test has the checks that its assumptions call for. The list is written from Guardian's registry of
            procedures, with the method under the name that a report gives it.
          </p>
          <div className="documentation-grid">
            {checksInWords.rows.map((row) => (
              <div className="doc-card" key={row.check}>
                <h3 className="doc-title">{row.check}</h3>
                <div className="doc-content">
                  <p>{row.how}.</p>
                  <p><strong>Method:</strong> {row.method}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* The pages that ask Guardian */}
      <section id="pages" className="specs-section">
        <div className="section-container">
          <h2 className="section-title">The pages that ask Guardian</h2>
          <div className="specs-grid">
            {PAGES_THAT_ASK_GUARDIAN.map((page) => (
              <div className="spec-item" key={page.path}>
                <h4>{page.name}</h4>
                <p><a href={page.path}>{page.path}</a></p>
              </div>
            ))}
          </div>
          <p className="section-subtitle">
            A page or a route that is not listed here does not ask Guardian. The file KNOWN_ISSUES.md of the
            repository names them.
          </p>
        </div>
      </section>

      {/* The other parts of the platform, and the data */}
      <section id="about" className="credibility-section">
        <div className="section-container">
          <div className="credibility-content">
            <h2 className="commitment-title">The other parts of the platform</h2>
            <p className="commitment-text">
              The platform has other parts: teaching modules, further analysis modules, and two tools for
              manuscripts. Guardian does not assess them.
            </p>
            <p className="commitment-subtext">
              Analyses run on our server, so the data you upload is sent there; a few calculations run in your
              browser instead. What is kept, and for how long, is on the <a href="/privacy">Privacy &amp; data</a> page.
              The software is open source under the MIT licence.
            </p>
          </div>
        </div>
      </section>

      {/* Final CTA */}
      <section className="final-cta-section">
        <div className="section-container">
          <button className="primary-cta large" onClick={onEnter}>
            Start Analysis
            <span className="cta-arrow">→</span>
          </button>
          <p className="cta-note">No registration is needed to run an analysis.</p>
        </div>
      </section>
    </div>
  );
};

export default ProfessionalLanding;
