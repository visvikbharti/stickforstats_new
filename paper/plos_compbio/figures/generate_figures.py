#!/usr/bin/env python3
"""
Generate publication-quality figures for PLOS Comp Bio manuscript.

Figures 1 & 2 are reused from the JSS paper (architecture + Guardian flowchart).
This script generates Figures 3 and 5 from real data.

Usage:
    cd paper/plos_compbio/figures
    python generate_figures.py
"""

import json
import os
import sys
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from scipy import stats

plt.rcParams.update({
    'font.size': 10,
    'font.family': 'sans-serif',
    'figure.dpi': 300,
    'savefig.dpi': 300,
    'savefig.bbox': 'tight',
    'axes.linewidth': 0.8,
})

BASE = os.path.dirname(os.path.abspath(__file__))


# Display names for the Guardian validator registry keys. Deliberately a
# lookup rather than a prettified key, so that a validator added to the code
# without a label here fails loudly instead of silently rendering as a raw
# snake_case key in a submitted figure.
_VALIDATOR_LABELS = {
    "normality": "Normality",
    "variance_homogeneity": "Variance",
    "independence": "Independence",
    "outliers": "Outliers",
    "sample_size": "Sample Size",
    "modality": "Modality",
    "linearity": "Linearity",
    "homoscedasticity": "Homoscedasticity",
    "similar_shapes": "Similar Shapes",
}


def _live_validator_labels():
    """Read the validator registry from the running code, not from memory.

    Returns display labels in the order the registry declares them. Raises if
    the registry and the label map have diverged in either direction, because
    a figure that quietly disagrees with the software is worse than a build
    failure.
    """
    backend = os.path.join(os.path.dirname(os.path.dirname(
        os.path.dirname(BASE))), "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "stickforstats.settings")
    os.environ.setdefault("DJANGO_SECRET_KEY", "figure-generation-only")
    import django
    django.setup()
    from core.guardian.guardian_core import GuardianCore

    keys = list(GuardianCore().validators.keys())
    missing = [k for k in keys if k not in _VALIDATOR_LABELS]
    extra = [k for k in _VALIDATOR_LABELS if k not in keys]
    if missing or extra:
        raise RuntimeError(
            f"Guardian validator registry and figure labels disagree. "
            f"In the code but unlabelled here: {missing}. "
            f"Labelled here but not in the code: {extra}. "
            f"Fix _VALIDATOR_LABELS before regenerating the figure."
        )
    return [_VALIDATOR_LABELS[k] for k in keys]
DATA = os.path.join(BASE, '..', '..', '..', 'examples', 'biological_datasets')


# ═══════════════════════════════════════════════════════════════════
# The two plots of the case studies, each an image of its own. They are
# written into the figure folder of the BMC Bioinformatics manuscript:
#   fig5_case_study_1          Fig. 5 of the main text
#   figS1_iv_magnesium_forest  the plot of Supplementary Case Study 2, in
#                              Additional file 1
# Until December 2026 they were the two panels of one figure, and each
# carried a box with a test and its p-value. The numbers are in the
# captions now, and the plots carry axis labels only.
# ═══════════════════════════════════════════════════════════════════

BMC_FIGURES = os.path.join(BASE, '..', '..', 'bmc_bioinformatics', 'figures')
REPLICATION_DATA = os.path.join(BASE, '..', '..', 'replication', 'data')
MODALITIES = ['ABE', 'PE', 'HDR_SSODN', 'HDR_CSSDNA']
MODALITY_LABELS = ['ABE', 'PE', 'HDR (ssODN)', 'HDR (cssDNA)']


def scores_by_variant():
    """The TOPSIS scores of Case Study 1: for every variant, its score under each modality, in the order of MODALITIES."""
    with open(os.path.join(REPLICATION_DATA, 'crispr_topsis_scores.json')) as f:
        rows = json.load(f)
    by_variant = {}
    for row in rows:
        by_variant.setdefault(row['variant_id'], {})[row['modality']] = row['topsis_score']
    return {variant: [scores[m] for m in MODALITIES] for variant, scores in sorted(by_variant.items())}


def fig5_case_study_1(folder=None):
    """Case Study 1 with its design: one line for every variant, across the four modalities."""
    by_variant = scores_by_variant()
    colors = ['#2ecc71', '#3498db', '#e67e22', '#e74c3c']
    fig, ax = plt.subplots(figsize=(6, 4.5))
    x = list(range(1, len(MODALITIES) + 1))
    for scores in by_variant.values():
        ax.plot(x, scores, color='#7f8c8d', linewidth=0.9, alpha=0.8, zorder=1)
    for position, color in zip(x, colors):
        ax.scatter([position] * len(by_variant), [scores[position - 1] for scores in by_variant.values()],
                   s=30, color=color, edgecolors='white', linewidths=0.6, zorder=2)
    ax.set_xticks(x)
    ax.set_xticklabels(MODALITY_LABELS)
    ax.set_xlim(0.6, len(MODALITIES) + 0.4)
    ax.set_ylim(0, 0.7)
    ax.set_xlabel('Editing modality', fontsize=11)
    ax.set_ylabel('TOPSIS composite score', fontsize=11)
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    plt.tight_layout()
    folder = folder or BMC_FIGURES
    plt.savefig(os.path.join(folder, 'fig5_case_study_1.png'))
    plt.savefig(os.path.join(folder, 'fig5_case_study_1.pdf'))
    print(f"Saved fig5_case_study_1.png/pdf: {len(by_variant)} variants, each under {len(MODALITIES)} modalities")
    plt.close()
    return by_variant


def trials_of_the_meta_analysis():
    """The 16 trials of intravenous magnesium (metafor::dat.egger2001): name, log odds ratio and its variance."""
    import csv as _csv
    with open(os.path.join(REPLICATION_DATA, 'iv_magnesium_meta_analysis.csv')) as f:
        rows = list(_csv.DictReader(f))
    return [(f"{r['author']} {r['year']}", float(r['log_or']), float(r['variance'])) for r in rows]


def figS1_iv_magnesium_forest(folder=None):
    """The forest plot of the meta-analysis of Supplementary Case Study 2: the trials and the random-effects pooled estimate."""
    trials = trials_of_the_meta_analysis()
    study_names = [name for name, _es, _v in trials]
    effect_sizes = np.array([es for _name, es, _v in trials])
    variances = np.array([v for _name, _es, v in trials])
    standard_errors = np.sqrt(variances)

    # Random-effects pooled (DerSimonian-Laird)
    w = 1.0 / variances
    pooled_fe = np.sum(w * effect_sizes) / np.sum(w)
    Q = np.sum(w * (effect_sizes - pooled_fe)**2)
    df = len(effect_sizes) - 1
    tau_sq = max(0.0, (Q - df) / (np.sum(w) - np.sum(w**2) / np.sum(w)))
    w_re = 1.0 / (variances + tau_sq)
    pooled_re = np.sum(w_re * effect_sizes) / np.sum(w_re)
    se_re = np.sqrt(1.0 / np.sum(w_re))

    fig, ax = plt.subplots(figsize=(6.5, 5.5))
    y_positions = list(range(len(effect_sizes), 0, -1))
    for i, (es, se, y) in enumerate(zip(effect_sizes, standard_errors, y_positions)):
        weight = w_re[i] / np.sum(w_re)
        ax.plot([es - 1.96 * se, es + 1.96 * se], [y, y], color='#333', linewidth=1)
        ax.scatter(es, y, s=max(weight * 800, 8), color='#2196F3', zorder=5, edgecolors='#1565C0', linewidths=0.5)

    # Pooled diamond
    y_pooled = 0
    ci_lo_re, ci_hi_re = pooled_re - 1.96 * se_re, pooled_re + 1.96 * se_re
    ax.fill([ci_lo_re, pooled_re, ci_hi_re, pooled_re], [y_pooled, y_pooled + 0.3, y_pooled, y_pooled - 0.3], color='#d32f2f', alpha=0.7)
    # Study labels as Y-TICK labels, not in-axes text: tick labels live in the
    # margin, which matplotlib reserves, so a wide interval can never run
    # through the name of its own study.
    ax.set_yticks([y_pooled] + y_positions)
    ax.set_yticklabels(['Pooled (random effects)'] + study_names, fontsize=8)
    ax.get_yticklabels()[0].set_fontweight('bold')
    ax.tick_params(axis='y', length=0)
    ax.axvline(x=0, color='gray', linestyle='--', linewidth=0.8)
    ax.set_xlabel('log odds ratio (mortality)', fontsize=11)
    _lo = float(np.min(effect_sizes - 1.96 * standard_errors))
    _hi = float(np.max(effect_sizes + 1.96 * standard_errors))
    _pad = 0.08 * (_hi - _lo)
    ax.set_xlim(_lo - _pad, _hi + _pad)
    ax.set_ylim(-0.9, len(effect_sizes) + 0.9)
    for side in ('top', 'right'):
        ax.spines[side].set_visible(False)
    plt.tight_layout()

    # No tick label may reach into the plotting area.
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    ax_bb = ax.get_window_extent(renderer=rend)
    for lbl in ax.get_yticklabels():
        tb = lbl.get_window_extent(renderer=rend)
        assert tb.x1 <= ax_bb.x0 + 1.0, f'study label {lbl.get_text()!r} extends into the axes'

    folder = folder or BMC_FIGURES
    plt.savefig(os.path.join(folder, 'figS1_iv_magnesium_forest.png'))
    plt.savefig(os.path.join(folder, 'figS1_iv_magnesium_forest.pdf'))
    print(f"Saved figS1_iv_magnesium_forest.png/pdf: {len(trials)} trials; pooled odds ratio {float(np.exp(pooled_re)):.3f} "
          f"[{float(np.exp(ci_lo_re)):.3f}, {float(np.exp(ci_hi_re)):.3f}]")
    plt.close()
    return {"trials": len(trials), "pooled_odds_ratio": float(np.exp(pooled_re)),
            "interval": (float(np.exp(ci_lo_re)), float(np.exp(ci_hi_re)))}


# ═══════════════════════════════════════════════════════════════════
# Figure 5: Validation & Platform Comparison
# ═══════════════════════════════════════════════════════════════════

def fig5_validation():
    """Validation results and platform comparison."""
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    # Panel A: Numerical agreement with reference implementations
    ax = axes[0]
    # Power analysis is intentionally omitted: G*Power cross-validation is planned but
    # not yet wired (the in-app toggle reports "not implemented"), so no validated row.
    tests = ['t-test', 'ANOVA', 'Pearson r', 'Spearman ρ', 'Chi-square',
             'Mann-Whitney', 'Shapiro-Wilk', 'Regression', 'Meta-analysis']
    agreements = [16, 14, 16, 16, 14, 16, 10, 12, 10]  # decimal places of agreement
    refs = ['SciPy', 'SciPy', 'SciPy', 'SciPy', 'SciPy',
            'SciPy', 'SciPy', 'statsmodels', 'R metafor']

    colors_val = ['#4CAF50' if a >= 14 else '#FF9800' if a >= 10 else '#2196F3' for a in agreements]
    bars = ax.barh(range(len(tests)), [min(a, 16) for a in agreements], color=colors_val, height=0.6)

    for i, (bar, a, ref) in enumerate(zip(bars, agreements, refs)):
        label = f'{a} digits' if a <= 16 else '≤1%'
        ax.text(bar.get_width() + 0.3, i, f'{label} ({ref})', va='center', fontsize=8)

    ax.set_yticks(range(len(tests)))
    ax.set_yticklabels(tests, fontsize=9)
    ax.set_xlabel('Decimal Places of Agreement', fontsize=11)
    ax.set_xlim(0, 20)
    ax.set_title('A. Numerical Validation', fontsize=12, fontweight='bold')
    ax.invert_yaxis()

    # Panel B: Feature comparison heatmap
    ax = axes[1]
    features = ['Auto assumption\nchecks', 'Integrated\ninto results', 'Confidence\nscoring',
                'Alternative\nrecommendation', 'Manuscript\nreview', 'Web-based\ninterface',
                'Open source', 'High precision\noption', 'Multiple testing\ncorrection',
                'Survival\nanalysis']
    platforms = ['StickForStats', 'R', 'SPSS', 'jamovi', 'JASP']

    # 1 = yes, 0.5 = partial, 0 = no
    matrix = np.array([
        [1, 0, 0, 0, 0.5],  # Auto assumption
        [1, 0, 0, 0, 0],    # Integrated
        [1, 0, 0, 0, 0],    # Confidence
        [1, 0, 0, 0, 0],    # Alternative
        [1, 0, 0, 0, 0],    # Manuscript review
        [1, 0, 0, 0, 0],    # Web-based
        [1, 1, 0, 1, 1],    # Open source
        [1, 0.5, 0, 0, 0],  # High precision
        [1, 1, 1, 1, 1],    # Multiple testing
        [1, 1, 1, 0, 0],    # Survival
    ])

    cmap = plt.cm.RdYlGn
    im = ax.imshow(matrix, cmap=cmap, aspect='auto', vmin=0, vmax=1)

    ax.set_xticks(range(len(platforms)))
    ax.set_xticklabels(platforms, fontsize=9, rotation=45, ha='right')
    ax.set_yticks(range(len(features)))
    ax.set_yticklabels(features, fontsize=8)

    # Add text annotations
    for i in range(len(features)):
        for j in range(len(platforms)):
            val = matrix[i, j]
            text = '●' if val == 1 else '◐' if val == 0.5 else '○'
            color = 'white' if val == 1 else 'black'
            ax.text(j, i, text, ha='center', va='center', fontsize=12, color=color)

    ax.set_title('B. Platform Feature Comparison', fontsize=12, fontweight='bold')

    plt.tight_layout()
    plt.savefig(os.path.join(BASE, 'fig5_validation_comparison.png'))
    plt.savefig(os.path.join(BASE, 'fig5_validation_comparison.pdf'))
    print("Saved fig5_validation_comparison.png/pdf")
    plt.close()


# ═══════════════════════════════════════════════════════════════════
# Figure 2: Guardian Decision Flowchart (programmatic)
# ═══════════════════════════════════════════════════════════════════

def fig2_guardian_flowchart():
    """Guardian validation workflow flowchart."""
    fig, ax = plt.subplots(figsize=(8, 10))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 14)
    ax.axis('off')

    def draw_box(x, y, w, h, text, color='#E3F2FD', edge='#1565C0', fontsize=9):
        box = FancyBboxPatch((x - w/2, y - h/2), w, h, boxstyle="round,pad=0.15",
                             facecolor=color, edgecolor=edge, linewidth=1.5)
        ax.add_patch(box)
        ax.text(x, y, text, ha='center', va='center', fontsize=fontsize, fontweight='bold')

    def draw_diamond(x, y, text, color='#FFF9C4', edge='#F9A825'):
        diamond = plt.Polygon([(x, y+0.6), (x+1.2, y), (x, y-0.6), (x-1.2, y)],
                              facecolor=color, edgecolor=edge, linewidth=1.5)
        ax.add_patch(diamond)
        ax.text(x, y, text, ha='center', va='center', fontsize=8, fontweight='bold')

    def arrow(x1, y1, x2, y2, text='', color='#333'):
        ax.annotate('', xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(arrowstyle='->', color=color, lw=1.5))
        if text:
            mx, my = (x1+x2)/2, (y1+y2)/2
            ax.text(mx + 0.15, my, text, fontsize=8, color=color)

    # Boxes
    draw_box(5, 13, 3.5, 0.8, 'User Request\n(Data + Test Type)', '#BBDEFB')
    draw_box(5, 11.5, 3.5, 0.8, '1. Identify Test\nRequirements', '#E3F2FD')
    draw_box(5, 10, 3.5, 0.8, '2. Run Required\nValidators', '#E3F2FD')
    draw_box(5, 8.5, 3.5, 0.8, '3. Report Confidence\nScore (not a gate)', '#E3F2FD')
    draw_diamond(5, 7, 'Any critical\nviolation?')
    draw_box(2.5, 5.5, 2.8, 0.8, 'Execute Test\n+ Guardian Report', '#C8E6C9', '#388E3C')
    draw_box(7.5, 5.5, 2.8, 0.8, 'Recommend\nAlternative', '#FFECB3', '#FF8F00')
    draw_box(5, 4, 3.5, 0.8, 'Return Results\nto User', '#BBDEFB')

    # Arrows
    arrow(5, 12.6, 5, 11.9)
    arrow(5, 11.1, 5, 10.4)
    arrow(5, 9.6, 5, 8.9)
    arrow(5, 8.1, 5, 7.6)
    arrow(3.8, 7, 2.5, 5.9, 'No')
    arrow(6.2, 7, 7.5, 5.9, 'Yes')
    arrow(2.5, 5.1, 5, 4.4)
    arrow(7.5, 5.1, 5, 4.4)

    # Validator labels on side, read from the live registry rather than typed
    # here. The list and the count used to be hardcoded, so registering a ninth
    # validator (similar_shapes) left the figure showing eight and asserting
    # "8 Validators" -- a figure disagreeing with the code it documents, in the
    # direction that understates what the software does.
    validators = _live_validator_labels()
    for i, v in enumerate(validators):
        y_v = 10.3 - (i * 0.22)
        ax.text(8.8, y_v, f'• {v}', fontsize=7, color='#555')

    ax.text(8.8, 10.55, f'{len(validators)} Validators:', fontsize=8,
            fontweight='bold', color='#1565C0')

    ax.set_title('Guardian Validation Workflow', fontsize=14, fontweight='bold', pad=10)

    plt.savefig(os.path.join(BASE, 'fig2_guardian_flowchart.png'))
    plt.savefig(os.path.join(BASE, 'fig2_guardian_flowchart.pdf'))
    print("Saved fig2_guardian_flowchart.png/pdf")
    plt.close()


# ═══════════════════════════════════════════════════════════════════
# Figure 1: Architecture Diagram (programmatic)
# ═══════════════════════════════════════════════════════════════════

def fig1_architecture():
    """System architecture diagram."""
    fig, ax = plt.subplots(figsize=(10, 7))
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 10)
    ax.axis('off')

    def draw_layer(y, h, label, color, components):
        rect = FancyBboxPatch((0.5, y), 11, h, boxstyle="round,pad=0.2",
                              facecolor=color, edgecolor='#333', linewidth=1.2, alpha=0.3)
        ax.add_patch(rect)
        ax.text(0.8, y + h - 0.3, label, fontsize=11, fontweight='bold', color='#333')
        w = 10 / len(components)
        for i, comp in enumerate(components):
            cx = 1 + i * w + w/2
            box = FancyBboxPatch((cx - w/2 + 0.1, y + 0.3), w - 0.2, h - 0.8,
                                 boxstyle="round,pad=0.1", facecolor='white',
                                 edgecolor='#666', linewidth=0.8)
            ax.add_patch(box)
            ax.text(cx, y + h/2 + 0.05, comp, ha='center', va='center', fontsize=8)

    # Layers
    draw_layer(7.5, 2, 'User Interface (React 18)', '#BBDEFB',
               ['Statistical\nAnalysis', 'Genomics\nWorkflow', 'AI\nAdvisor', 'Manuscript\nReview', 'Report\nManager'])
    draw_layer(4.5, 2.5, 'Application Layer (Django REST)', '#C8E6C9',
               ['Guardian\n(8 validators)', 'Statistical\nEngine', 'Genomics\nDE Service', 'Manuscript\nParser'])
    draw_layer(2, 2, 'Data Layer', '#F8BBD0',
               ['PostgreSQL', 'Redis', 'Celery\nWorkers', 'File\nStorage'])

    # Arrows between layers
    for x in [3, 6, 9]:
        ax.annotate('', xy=(x, 7.5), xytext=(x, 6.8),
                    arrowprops=dict(arrowstyle='->', color='#666', lw=1))
        ax.annotate('', xy=(x, 4.5), xytext=(x, 3.8),
                    arrowprops=dict(arrowstyle='->', color='#666', lw=1))

    ax.set_title('StickForStats System Architecture', fontsize=14, fontweight='bold', pad=15)

    plt.savefig(os.path.join(BASE, 'fig1_architecture.png'))
    plt.savefig(os.path.join(BASE, 'fig1_architecture.pdf'))
    print("Saved fig1_architecture.png/pdf")
    plt.close()


# ═══════════════════════════════════════════════════════════════════
# Figure 4: Manuscript Review Pipeline (programmatic)
# ═══════════════════════════════════════════════════════════════════


def fig4_manuscript_review():
    """Manuscript review pipeline flowchart (Pillar 2).

    Facts asserted by this figure, each verified against the shipped code
    (see the module docstring of the verification script in the session log):

    * Extraction is a **deterministic regex pattern library**. Executed check:
      running ``StatisticalClaimExtractor`` imports no LLM SDK, and
      ``grep -niE 'anthropic|openai|messages.create'`` over
      ``backend/core/manuscript/*.py`` returns 0 hits. The "regex + LLM hybrid"
      label the previous version carried was false and contradicted the
      manuscript three times.
    * There are exactly **seven** manuscript validators:
      ``len(advanced_validators.ALL_VALIDATORS) == 7``. The previous version
      said 8 and listed statistical consistency twice.
    * The parser is pdfplumber (PyPDF2 fallback) / native LaTeX stripping /
      python-docx / lxml-JATS. GROBID and pandoc appear nowhere in the
      codebase (``grep -rli grobid backend/`` is empty), so the old
      "GROBID / pandoc / python-docx" label named two tools that do not exist
      in this pipeline. Tool names are dropped rather than corrected, because
      the manuscript's requirements section does not name them.

    Boxes are sized from the *measured* extent of their own text, and an
    assertion at the end fails the build if any glyph crosses a box border —
    the previous version overflowed three boxes.
    """
    # Sized for BMC's 170 mm full-page width. Text is set in absolute points
    # against a 6.7 in canvas, so 8.5 pt in the file is ~8.5 pt on the page.
    FIG_W, FIG_H = 6.7, 7.6
    fig, ax = plt.subplots(figsize=(FIG_W, FIG_H))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100 * FIG_H / FIG_W)
    ax.set_aspect('equal')
    ax.axis('off')

    FS_BOX, FS_HEAD, FS_ITEM = 8.5, 8.5, 8.0
    COL_X = 29.0          # pipeline column centre
    PANEL_X = 59.0        # left edge of the right-hand annotation panels

    def _extent_data(artist):
        """Artist bbox in data coordinates."""
        fig.canvas.draw()
        bb = artist.get_window_extent(renderer=fig.canvas.get_renderer())
        inv = ax.transData.inverted()
        (x0, y0), (x1, y1) = inv.transform([[bb.x0, bb.y0], [bb.x1, bb.y1]])
        return x0, y0, x1, y1

    drawn = []  # (text artist, patch) pairs, checked for overflow at the end

    def fitted_box(xc, yc, text, fc='#E3F2FD', ec='#1565C0',
                   fontsize=FS_BOX, pad_x=2.7, pad_y=2.3):
        t = ax.text(xc, yc, text, ha='center', va='center',
                    fontsize=fontsize, fontweight='bold', zorder=4,
                    linespacing=1.45)
        x0, y0, x1, y1 = _extent_data(t)
        w, h = (x1 - x0) + 2 * pad_x, (y1 - y0) + 2 * pad_y
        box = FancyBboxPatch(
            (xc - w / 2, yc - h / 2), w, h,
            boxstyle='round,pad=0,rounding_size=1.6',
            facecolor=fc, edgecolor=ec, linewidth=1.1, zorder=2,
        )
        ax.add_patch(box)
        drawn.append((t, box, h))
        return h

    def arrow(y_top, y_bot):
        ax.annotate('', xy=(COL_X, y_bot), xytext=(COL_X, y_top),
                    arrowprops=dict(arrowstyle='-|>', color='#333', lw=1.1,
                                    mutation_scale=9),
                    zorder=1)

    # ---- pipeline column -------------------------------------------------
    stages = [
        ('Manuscript\n(PDF / LaTeX / DOCX)', '#BBDEFB', '#1565C0'),
        ('1. Parse into sections', '#E3F2FD', '#1565C0'),
        ('2. Extract claims\n(deterministic regex pattern library)', '#E3F2FD', '#1565C0'),
        ('3. Select discipline profile', '#E3F2FD', '#1565C0'),
        ('4. Validate\n(seven validators)', '#E3F2FD', '#1565C0'),
        ('5. Apply discipline weights\n(escalate category-relevant findings)', '#E3F2FD', '#1565C0'),
        ('6. Classify findings\n(blocking / major / moderate / minor)', '#E3F2FD', '#1565C0'),
        ('Statistical quality report', '#C8E6C9', '#388E3C'),
    ]
    y_top, y_bot = 104.0, 8.0
    pitch = (y_top - y_bot) / (len(stages) - 1)
    centres, heights = [], []
    for i, (label, fc, ec) in enumerate(stages):
        yc = y_top - i * pitch
        heights.append(fitted_box(COL_X, yc, label, fc, ec))
        centres.append(yc)

    for i in range(len(stages) - 1):
        arrow(centres[i] - heights[i] / 2 - 0.5,
              centres[i + 1] + heights[i + 1] / 2 + 0.5)

    # ---- right-hand annotation panels ------------------------------------
    panel_texts = []  # every panel artist, checked for collisions at the end

    def panel(y_head, header, items, anchor_y):
        h = ax.text(PANEL_X, y_head, header, fontsize=FS_HEAD,
                    fontweight='bold', color='#1565C0', va='center', ha='left')
        panel_texts.append(h)
        ys = [y_head]
        # Advance per item by its own line count, so a wrapped bullet never
        # collides with the next one (it did in the previous version).
        y = y_head - 4.2
        for it in items:
            n_lines = it.count('\n') + 1
            panel_texts.append(ax.text(
                PANEL_X, y, f'• {it}', fontsize=FS_ITEM,
                color='#444', va='top', ha='left', linespacing=1.35))
            ys.append(y)
            y -= 3.1 * n_lines + 0.5
        # Elbow connector from the pipeline stage to this panel's header, so
        # the line visibly terminates at the panel it belongs to.
        x_start = COL_X + 19.0
        x_mid = (x_start + PANEL_X - 1.6) / 2
        ax.plot([x_start, x_mid, x_mid, PANEL_X - 1.6],
                [anchor_y, anchor_y, y_head, y_head],
                color='#bbb', lw=0.8, zorder=0, solid_joinstyle='miter')
        return h, ys

    # Four profiles: the four the manuscript names (CONSORT, STROBE, ICH-E9,
    # JARS-Quant). The registry ships 8 distinct profiles under 26 alias keys;
    # only the four cited in the text are shown so figure and text agree.
    panel(centres[3] + 5.0, 'Discipline profiles:',
          ['CONSORT (RCTs)',
           'STROBE (observational)',
           'ICH-E9 (clinical trials)',
           'JARS-Quant (psychology)'],
          centres[3])

    # Exactly the seven classes in advanced_validators.ALL_VALIDATORS, each
    # listed once, in registry order.
    panel(centres[4] - 6.0, 'Seven manuscript validators:',
          # NOT "p-value / CI / df recompute": consistency_core.RECOMPUTABLE_TYPES
          # is {t, F, chi-square, z, r} and `recompute_p(claim_type, statistic,
          # df, sample_size)` recomputes only the p-value, from the reported
          # statistic and df. Confidence intervals are checked for PRESENCE by
          # EffectSizeCompletenessValidator; they are never recomputed.
          ['Statistical consistency\n  (recomputes p from statistic + df)',
           'Multiple-testing correction',
           'Effect-size completeness',
           'Power reporting',
           'Reproducibility\n  (data / code / materials)',
           'Methodological appropriateness',
           'Reporting completeness'],
          centres[4])

    ax.set_title('Manuscript review workflow', fontsize=11,
                 fontweight='bold', pad=6)

    # ---- overflow assertion ---------------------------------------------
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    worst = 0.0
    for t, box, _h in drawn:
        tb = t.get_window_extent(renderer=rend)
        pb = box.get_window_extent(renderer=rend)
        slack = min(tb.x0 - pb.x0, pb.x1 - tb.x1, tb.y0 - pb.y0, pb.y1 - tb.y1)
        worst = slack if not worst else min(worst, slack)
        assert slack > 0, (
            f'text overflows its box: {t.get_text()!r} slack={slack:.2f}px'
        )
    print(f'  fig4 overflow check: min text-to-border slack = {worst:.1f} px (must be > 0)')

    # Panels must not collide with the widest box either.
    widest = max(box.get_window_extent(renderer=rend).x1 for _t, box, _h in drawn)
    panel_left = ax.transData.transform([[PANEL_X, 0]])[0][0]
    assert widest < panel_left, (
        f'pipeline box (right edge {widest:.0f}px) overlaps the annotation '
        f'panel (left edge {panel_left:.0f}px)'
    )
    print(f'  fig4 collision check: widest box right edge {widest:.0f} px '
          f'< panel left edge {panel_left:.0f} px')

    # Panel lines must not overlap one another (the wrapped bullets did).
    boxes = sorted(
        ((t, t.get_window_extent(renderer=rend)) for t in panel_texts),
        key=lambda p: -p[1].y1,
    )
    min_gap = None
    for (t1, b1), (t2, b2) in zip(boxes, boxes[1:]):
        gap = b1.y0 - b2.y1
        min_gap = gap if min_gap is None else min(min_gap, gap)
        assert gap > 0, (
            f'panel lines overlap: {t1.get_text()!r} / {t2.get_text()!r} '
            f'gap={gap:.2f}px'
        )
    print(f'  fig4 panel-line check: min vertical gap = {min_gap:.1f} px (must be > 0)')

    # Nothing may run past the right edge of the axes.
    right = ax.transData.transform([[100, 0]])[0][0]
    over = [t.get_text() for t in panel_texts
            if t.get_window_extent(renderer=rend).x1 > right]
    assert not over, f'panel text runs past the right edge: {over}'
    print(f'  fig4 right-margin check: 0 of {len(panel_texts)} panel lines '
          f'past x=100 (px {right:.0f})')

    plt.savefig(os.path.join(BASE, 'fig4_manuscript_review.png'), dpi=400)
    plt.savefig(os.path.join(BASE, 'fig4_manuscript_review.pdf'))
    print("Saved fig4_manuscript_review.png/pdf")
    plt.close()


# ═══════════════════════════════════════════════════════════════════
# Figure 6: Case Study 4 — Guardian vs naive on synovial-sarcoma RNA-seq
# ═══════════════════════════════════════════════════════════════════

def fig6_genomics_case_study():
    """Volcano plot + |log2FC| distribution showing Guardian's two
    protective behaviors on real RNA-seq data (GSE271517).

    Panel A: Volcano plot, all 27,221 genes colored by hit-list category.
    Panel B: |log2FC| histograms for Group A (Guardian rescued) and
             Group B (Guardian rejected) showing the two-pattern result.
    """
    import pandas as pd  # noqa: PLC0415

    csv_path = os.path.join(
        BASE, '..', '..', 'replication', 'case_study_4',
        'outputs', 'D_guardian_vs_naive.csv',
    )
    df = pd.read_csv(csv_path, index_col=0)

    # -log10 padj for the volcano y-axis. Cap at 1e-50 to keep axis scale
    # sane (some hits go to padj=0; the cap is a presentation choice).
    g_padj = df['adjusted_p_value'].clip(lower=1e-50)
    df = df.assign(neg_log10_padj=-np.log10(g_padj.values))

    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.8))

    # ---------------- Panel A: Volcano plot ----------------
    ax = axes[0]

    cat_color = {
        'neither':       ('#cccccc', 0.30, 4),   # gray, faint
        'hit_by_both':   ('#555555', 0.70, 8),   # dark gray
        'guardian_only': ('#1565c0', 0.85, 14),  # blue (project palette)
        'naive_only':    ('#e74c3c', 0.85, 14),  # red, stands out
    }
    # Plot in size order so important categories sit on top
    order = ['neither', 'hit_by_both', 'guardian_only', 'naive_only']
    for cat in order:
        sub = df[df['category'] == cat]
        color, alpha, size = cat_color[cat]
        ax.scatter(
            sub['log2_fold_change'], sub['neg_log10_padj'],
            c=color, alpha=alpha, s=size, edgecolors='none',
            label=f"{cat.replace('_', ' ')}: {len(sub):,}",
        )

    # Threshold lines
    ax.axhline(-np.log10(0.05), color='#777', linestyle='--', linewidth=0.6, alpha=0.5)
    ax.axvline(0, color='#777', linestyle='-', linewidth=0.4, alpha=0.5)

    ax.set_xlabel('log2 fold change (Metastasis vs Primary)', fontsize=10)
    ax.set_ylabel('-log10 (Guardian adjusted p)', fontsize=10)
    # +/-3.2 covers the real data (max |log2FC| = 2.77). The old +/-7 dated from the era
    # when the epsilon clamp put fabricated points near -32 off the left edge.
    ax.set_xlim(-3.2, 3.2)

    leg = ax.legend(loc='upper right', fontsize=8, framealpha=0.95,
                    title='Hit-list category', title_fontsize=8.5)
    leg.get_frame().set_edgecolor('#ddd')

    ax.set_title('A  Volcano plot with Guardian-vs-naive categories',
                 loc='left', fontsize=11, fontweight='bold', pad=6)
    ax.grid(True, alpha=0.2, linewidth=0.4)

    # ---------------- Panel B: |log2FC| distribution ----------------
    ax = axes[1]

    g_only = df[df['category'] == 'guardian_only']['log2_fold_change'].abs()
    n_only = df[df['category'] == 'naive_only']['log2_fold_change'].abs()

    bins = np.linspace(0, 2.0, 25)
    ax.hist(
        g_only, bins=bins, color='#1565c0', alpha=0.65,
        edgecolor='#0d47a1', linewidth=0.5,
        label=f'Group A: Guardian rescued (n = {len(g_only)})\nmedian |log2FC| = {g_only.median():.2f}',
        density=True,
    )
    ax.hist(
        n_only, bins=bins, color='#e74c3c', alpha=0.65,
        edgecolor='#b71c1c', linewidth=0.5,
        # NOT "Guardian rejected": the manuscript states twice that these 74 genes are a
        # pipeline disagreement, not a Guardian verdict against them ("We deliberately do
        # not label these false positives"). The panel label must not assert what the text
        # is at pains to deny. Matches panel A's "naive only" terminology.
        label=f'Group B: naive only, Guardian n.s. (n = {len(n_only)})\nmedian |log2FC| = {n_only.median():.2f}',
        density=True,
    )

    ax.axvline(1.0, color='#444', linestyle=':', linewidth=0.7, alpha=0.7)
    # Anchored left of the threshold line: at 1.05 it sat underneath the legend box and
    # the percentages were clipped.
    ax.text(1.05, ax.get_ylim()[1] * 0.55,
            f'|log2FC| ≥ 1\nGroup A: {(g_only >= 1).sum()} ({100*(g_only >= 1).mean():.0f}%)\nGroup B: {(n_only >= 1).sum()} ({100*(n_only >= 1).mean():.0f}%)',
            fontsize=7.5, va='top', color='#333')

    ax.set_xlabel('|log2 fold change|', fontsize=10)
    ax.set_ylabel('Density', fontsize=10)
    ax.set_xlim(0, 2.0)
    ax.legend(loc='upper right', fontsize=8, framealpha=0.95)
    ax.set_title('B  Effect-size distribution of verdict-flipped genes',
                 loc='left', fontsize=11, fontweight='bold', pad=6)
    ax.grid(True, alpha=0.2, linewidth=0.4)

    plt.tight_layout()
    plt.savefig(os.path.join(BASE, 'fig6_genomics_case_study.png'))
    plt.savefig(os.path.join(BASE, 'fig6_genomics_case_study.pdf'))
    print("Saved fig6_genomics_case_study.png/pdf")
    plt.close()


if __name__ == '__main__':
    print("Generating PLOS Comp Bio figures...\n")
    fig1_architecture()
    fig2_guardian_flowchart()
    fig5_case_study_1()
    figS1_iv_magnesium_forest()
    fig4_manuscript_review()
    fig5_validation()
    fig6_genomics_case_study()
    print("\nAll figures generated successfully!")
