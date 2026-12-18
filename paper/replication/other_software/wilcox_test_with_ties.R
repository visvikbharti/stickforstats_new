# What R's wilcox.test gives for the two samples of part S1.2.3 of Additional file 1 (ToothGrowth, tooth length by
# supplement), which hold ties: the method, the statistic, the p-value and the warning.
cat(R.version.string, "\n")
r <- suppressWarnings(wilcox.test(len ~ supp, data = ToothGrowth))
cat("wilcox.test(len ~ supp, data = ToothGrowth): method =", dQuote(r$method, FALSE), "; W =", r$statistic, "; p =", format(r$p.value, digits = 10), "\n")
w <- tryCatch(wilcox.test(len ~ supp, data = ToothGrowth), warning = function(w) conditionMessage(w))
cat("its warning:", if (is.character(w)) w else "none", "\n")
e <- suppressWarnings(wilcox.test(len ~ supp, data = ToothGrowth, exact = TRUE))
cat("with exact = TRUE: method =", dQuote(e$method, FALSE), "; p =", format(e$p.value, digits = 10), "\n")
