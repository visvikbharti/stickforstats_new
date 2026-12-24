# What other software answers

Short scripts behind statements of the manuscript and of Additional file 1 about what other software answers,
and what they printed (`what_they_printed.txt`).

- `t_test_default.R`: what R's `t.test` runs for two samples when nothing is said of the variances,
  and with `var.equal = TRUE`.

      Rscript paper/replication/other_software/t_test_default.R

- `a_design_that_cannot_be_estimated.R`: what edgeR, DESeq2 and limma answer to a design that cannot
  be estimated (four subjects with two samples each, every subject under one condition only, and a
  design of subject and condition), and to paired samples whose sheet does not say which samples
  come from one patient. It needs the three packages; the image of the backend that runs count
  models holds them.

      Rscript paper/replication/other_software/a_design_that_cannot_be_estimated.R

- `wilcox_test_with_ties.R`: what R's `wilcox.test` gives for the two samples of part S1.2.3 of
  Additional file 1, which hold ties: the method, the p-value and the warning.

      Rscript paper/replication/other_software/wilcox_test_with_ties.R

- `chi_square_of_a_2_by_2_table.R` and `chi_square_of_a_2_by_2_table.py`: what R's `chisq.test` and SciPy's
  `chi2_contingency` give for one 2 x 2 table when nothing is said of the continuity correction, and without
  it; the Python script also asks the route of StickForStats for the same table, in its own process.

      Rscript paper/replication/other_software/chi_square_of_a_2_by_2_table.R
      .venv-django/bin/python paper/replication/other_software/chi_square_of_a_2_by_2_table.py

- `jmv_t_test_default.R`: what the t-test for independent samples of the R package jmv, which holds the
  analyses of jamovi, answers for the data of part S1.2.3 of Additional file 1 when nothing else is set: the
  test, and whether a check of normality or of equal variances is made. jmv is installed into a library of its
  own and is no part of the lock of the article.

      Rscript -e 'install.packages("jmv", lib = "/tmp/jmv_library")'
      R_LIBS_USER=/tmp/jmv_library Rscript paper/replication/other_software/jmv_t_test_default.R

The counts of the second script are drawn with a fixed seed. The messages are those of the versions
that the output names.
