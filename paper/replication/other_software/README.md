# What other software answers

Two short R scripts behind two statements of the manuscript's paragraph "Comparison with alternative
approaches", and what they printed (`what_they_printed.txt`).

- `t_test_default.R`: what R's `t.test` runs for two samples when nothing is said of the variances,
  and with `var.equal = TRUE`.

      Rscript paper/replication/other_software/t_test_default.R

- `a_design_that_cannot_be_estimated.R`: what edgeR, DESeq2 and limma answer to a design that cannot
  be estimated (four subjects with two samples each, every subject under one condition only, and a
  design of subject and condition), and to paired samples whose sheet does not say which samples
  come from one patient. It needs the three packages; the image of the backend that runs count
  models holds them.

      Rscript paper/replication/other_software/a_design_that_cannot_be_estimated.R

The counts of the second script are drawn with a fixed seed. The messages are those of the versions
that the output names.
