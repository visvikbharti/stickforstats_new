#!/usr/bin/env python3
"""Writes the example files of docs/VERIFIER_GUIDE.md: for each example a small table and a text with one result.

    python docs/examples/verifier/make_the_examples.py

The tables are drawn from a fixed seed, and the statistic of each text is computed here from its table with SciPy, so
that the text reports what the table holds. Needs NumPy, pandas and SciPy. The files it writes are in the repository;
run it again only to change the examples.
"""
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
SEED = 20261218
rng = np.random.default_rng(SEED)


def p_as_printed(p):
    return f"p = {p:.3f}" if p >= 0.001 else "p < 0.001"


def write(name, table, text):
    table.to_csv(HERE / f"{name}.csv", index=False)
    (HERE / f"{name}.txt").write_text(text + "\n", encoding="utf-8")
    print(f"{name}: {text}")


# 1. two independent groups: one row for each animal, one column of values, one column that names the group
control = rng.normal(24.0, 2.0, 10).round(1)
treated = rng.normal(26.5, 2.0, 10).round(1)
table = pd.DataFrame({"animal": [f"a{i:02d}" for i in range(1, 21)], "group": ["control"] * 10 + ["treated"] * 10,
                      "weight": np.concatenate([control, treated])})
t, p = stats.ttest_ind(treated, control)
write("two_groups", table, f"Weight was higher in the treated group than in the control group, t({len(table) - 2}) = {t:.2f}, {p_as_printed(p)}.")

# 2. paired values: the i-th row of one level belongs to the i-th row of the other
before = rng.normal(50.0, 6.0, 12).round(1)
after = (before + rng.normal(3.0, 3.0, 12)).round(1)
table = pd.DataFrame({"subject": [f"s{i:02d}" for i in range(1, 13)] * 2, "time": ["before"] * 12 + ["after"] * 12,
                      "score": np.concatenate([before, after])})
t, p = stats.ttest_rel(after, before)
write("paired", table, f"A paired t-test showed that the score changed with time, t({len(before) - 1}) = {t:.2f}, {p_as_printed(p)}.")

# 3. two columns of numbers on the same rows
age = rng.integers(20, 70, 30)
reaction_time = (300 + 2.5 * age + rng.normal(0, 40, 30)).round(0)
table = pd.DataFrame({"participant": [f"p{i:02d}" for i in range(1, 31)], "age": age, "reaction_time": reaction_time})
r, p = stats.pearsonr(age, reaction_time)
write("two_columns", table, f"Reaction time was correlated with age, r = {r:.2f}, {p_as_printed(p)}.")

# 4. several groups
low, medium, high = (rng.normal(mean, 1.5, 10).round(2) for mean in (10.0, 11.0, 12.5))
table = pd.DataFrame({"plant": [f"k{i:02d}" for i in range(1, 31)], "dose": ["low"] * 10 + ["medium"] * 10 + ["high"] * 10,
                      "response": np.concatenate([low, medium, high])})
f, p = stats.f_oneway(low, medium, high)
write("several_groups", table, f"The response differed between the three levels of dose, F(2, {len(table) - 3}) = {f:.2f}, {p_as_printed(p)}.")

# 5. a table that cannot be matched: two columns of values, and the sentence names neither
height = rng.normal(170.0, 8.0, 20).round(1)
mass = rng.normal(70.0, 9.0, 20).round(1)
table = pd.DataFrame({"group": ["a"] * 10 + ["b"] * 10, "height": height, "mass": mass})
t, p = stats.ttest_ind(height[:10], height[10:])
write("not_matched", table, f"The two groups did not differ, t(18) = {t:.2f}, {p_as_printed(p)}.")
