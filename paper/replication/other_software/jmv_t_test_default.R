# What jamovi's analyses, as the R package jmv holds them, answer for two independent samples when
# nothing is said: which test, and whether a check of normality or of equal variances is made.
# The data are those of part S1.2.3 of Additional file 1 (ToothGrowth, len by supp).
# jmv is installed into a library of its own and is no part of the lock of the article:
#     Rscript -e 'install.packages("jmv", lib = "<a new directory>")'
#     R_LIBS_USER=<that directory> Rscript paper/replication/other_software/jmv_t_test_default.R
cat(R.version.string, "\n")
cat("jmv ", as.character(packageVersion("jmv")), "; jmvcore ", as.character(packageVersion("jmvcore")), "\n", sep = "")
data(ToothGrowth)
cat("\njmv::ttestIS(formula = len ~ supp, data = ToothGrowth)\n")
r <- jmv::ttestIS(formula = len ~ supp, data = ToothGrowth)
print(r)
f <- formals(jmv::ttestIS)
cat("the defaults of the arguments: ")
for (a in c("students", "welchs", "mann", "norm", "eqv", "qq")) cat(a, " = ", deparse(f[[a]]), "; ", sep = "")
cat("\n")
cat("the tables of the answer that hold rows: ")
for (n in c("ttest", "assum$norm", "assum$eqv")) {
  t <- eval(parse(text = paste0("r$", n)))
  cat(n, " (visible: ", t$visible, ", rows: ", t$rowCount, "); ", sep = "")
}
cat("\n")
cat("the tests of the first table that hold a value: ")
d <- r$ttest$asDF
for (k in c("stat[stud]", "stat[welc]", "stat[mann]")) cat(k, " = ", if (k %in% names(d)) format(d[[k]], digits = 6) else "no such column", "; ", sep = "")
cat("\n")
