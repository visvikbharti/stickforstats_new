# What R's t.test runs for two samples when nothing is said of the variances, and with var.equal = TRUE.
cat(R.version.string, "\n")
x <- c(5.1, 4.8, 6.0, 5.5, 4.9, 5.7, 6.2, 5.0)
y <- c(7.9, 9.4, 6.6, 10.8, 8.1, 7.2, 11.5, 9.0)
a <- t.test(x, y)
b <- t.test(x, y, var.equal = TRUE)
cat("t.test(x, y):                   method = \"", trimws(a$method), "\"; t = ", format(a$statistic, digits = 6), "; df = ", format(a$parameter, digits = 6), "; p = ", format(a$p.value, digits = 4), "\n", sep = "")
cat("t.test(x, y, var.equal = TRUE): method = \"", trimws(b$method), "\"; t = ", format(b$statistic, digits = 6), "; df = ", format(b$parameter, digits = 6), "; p = ", format(b$p.value, digits = 4), "\n", sep = "")
cat("the default of the argument: var.equal = ", deparse(formals(stats:::t.test.default)$var.equal), "\n", sep = "")
