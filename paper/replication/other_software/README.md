# What other software answers

Three short R scripts: two behind statements of the manuscript's paragraph "Comparison with alternative
approaches", one behind part S1.2.3 of Additional file 1, and what they printed (`what_they_printed.txt`).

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

The counts of the second script are drawn with a fixed seed. The messages are those of the versions
that the output names.
