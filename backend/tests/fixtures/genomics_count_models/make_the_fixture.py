"""
Writes the fixture of the count-model runner: counts.csv, samples.csv and truth.csv.

    python make_the_fixture.py [FOLDER]

Without a folder the three files are written beside this script, where they are kept. A test
writes them again into another folder and compares, so the files that are kept are the ones this
script gives.

What the fixture is
-------------------
300 genes by 12 samples. Six subjects each give two samples, a control and a treated one.

- 20 genes have almost no reads (a mean of 0.15 a sample). A filter on expression drops them.
- 280 genes are expressed, with a mean between 100 and 3,000 reads.
- 30 of the 280 differ between the conditions. The treatment multiplies the mean of 5 of them by
  8 and divides the mean of 5 by 8; it doubles the mean of 10 and halves the mean of 10.
  truth.csv says which, as the log2 fold change of treated over control.
- Every subject has a level of its own for every gene (a standard deviation of 0.6 on the natural
  log scale). That is far more than the variation between the two samples of one subject (a
  negative binomial dispersion of 0.03), so an analysis that knows which samples come from the
  same subject sees the 30 genes far better than one that does not: the difference between
  subjects hides a doubling, and does not hide a factor of 8.

The numbers come from numpy's RandomState, whose stream does not change between versions of
numpy.
"""

import csv
import sys
from pathlib import Path

import numpy as np

SEED = 20261214
GENES = 300
SUBJECTS = 6
CONDITIONS = ("control", "treated")
LOW = 20
DIFFER = 30
# 5 genes at each of the two large changes, 10 at each of the two small ones.
LOG2_FOLD_CHANGES = (3.0, -3.0, 1.0, 1.0, -1.0, -1.0)
LOW_MEAN = 0.15
MEAN_FROM, MEAN_TO = 100.0, 3000.0
SUBJECT_SD = 0.6
DISPERSION = 0.03
DEPTH_FROM, DEPTH_TO = 0.7, 1.4


def build(seed=SEED):
    """The genes, the samples (name, condition, subject), the counts and what is true of each gene."""
    rng = np.random.RandomState(seed)
    genes = [f"gene{number:03d}" for number in range(1, GENES + 1)]
    subjects = [f"P{number}" for number in range(1, SUBJECTS + 1)]
    samples = [(f"{subject}_{condition}", condition, subject) for subject in subjects for condition in CONDITIONS]

    low = np.zeros(GENES, dtype=bool)
    low[rng.choice(GENES, LOW, replace=False)] = True
    chosen = rng.choice(np.flatnonzero(~low), DIFFER, replace=False)
    log2_fold_change = np.zeros(GENES)
    log2_fold_change[chosen] = np.repeat(LOG2_FOLD_CHANGES, DIFFER // len(LOG2_FOLD_CHANGES))

    mean_of_gene = np.where(low, LOW_MEAN, np.exp(rng.uniform(np.log(MEAN_FROM), np.log(MEAN_TO), GENES)))
    level_of_subject = np.exp(rng.normal(0.0, SUBJECT_SD, (GENES, SUBJECTS)))
    depth = rng.uniform(DEPTH_FROM, DEPTH_TO, len(samples))

    counts = np.zeros((GENES, len(samples)), dtype=np.int64)
    for column, (_, condition, subject) in enumerate(samples):
        effect = 2.0 ** log2_fold_change if condition == "treated" else 1.0
        mean = mean_of_gene * level_of_subject[:, subjects.index(subject)] * depth[column] * effect
        # A gamma mixture of Poisson counts is negative binomial, with this mean and dispersion.
        counts[:, column] = rng.poisson(rng.gamma(1.0 / DISPERSION, mean * DISPERSION))
    return genes, samples, counts, log2_fold_change, low


def write(folder):
    genes, samples, counts, log2_fold_change, low = build()
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)

    with open(folder / "counts.csv", "w", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["gene"] + [name for name, _, _ in samples])
        for gene, row in zip(genes, counts):
            writer.writerow([gene] + [int(count) for count in row])

    with open(folder / "samples.csv", "w", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["sample", "condition", "subject"])
        writer.writerows(samples)

    with open(folder / "truth.csv", "w", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["gene", "expressed", "log2_fold_change"])
        for gene, is_low, change in zip(genes, low, log2_fold_change):
            writer.writerow([gene, "no" if is_low else "yes", int(change)])


if __name__ == "__main__":
    write(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent)
