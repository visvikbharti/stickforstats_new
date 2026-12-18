# What R's chisq.test gives for a 2 x 2 table when nothing is said of the continuity correction, and with correct = FALSE.
table <- matrix(c(30, 15, 20, 35), nrow = 2)      # the rows 30, 20 and 15, 35
cat(R.version.string, "\n")
cat("the table, by rows:", paste(apply(table, 1, paste, collapse = ", "), collapse = " / "), "\n")
with_it <- chisq.test(table)
without <- chisq.test(table, correct = FALSE)
cat("chisq.test(table):                  method =", dQuote(with_it$method, FALSE), "; X-squared =", format(with_it$statistic, digits = 10), "; p =", format(with_it$p.value, digits = 6), "\n")
cat("chisq.test(table, correct = FALSE): method =", dQuote(without$method, FALSE), "; X-squared =", format(without$statistic, digits = 10), "; p =", format(without$p.value, digits = 6), "\n")
cat("the default of the argument: correct =", as.character(formals(chisq.test)$correct), "\n")
