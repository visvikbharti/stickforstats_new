# The checks of the regression mpg ~ wt of mtcars, in base R (part 0.1 of the block of 23 Dec 2026).
#
#   Rscript paper/replication/r/mtcars_regression_checks.R > paper/replication/r/mtcars_regression_checks.out.txt
#
# It prints, for the 32 rows of datasets::mtcars and for both directions of the fit, the
# quantities that Guardian's checks of a regression are compared with: the Shapiro-Wilk test of
# each column and of the residuals, the F test of a squared term, and the Breusch-Pagan test in
# Koenker's form (n times the R-squared of the squared residuals regressed on the predictor),
# which is computed here from its definition because base R has no function for it.
cat(R.version.string, "\n")
d <- datasets::mtcars
cat("rows:", nrow(d), "\n")
show <- function(label, value) cat(sprintf("%-58s %s\n", label, format(value, digits = 10)))
sw <- function(label, x) { t <- shapiro.test(x); show(paste0("Shapiro-Wilk W, ", label), unname(t$statistic)); show(paste0("Shapiro-Wilk p, ", label), t$p.value) }
sw("column wt", d$wt)
sw("column mpg", d$mpg)
one_way <- function(response, predictor) {
  y <- d[[response]]; x <- d[[predictor]]
  name <- paste0(response, " ~ ", predictor)
  line <- lm(y ~ x)
  sw(paste0("residuals of ", name), resid(line))
  a <- anova(line, lm(y ~ x + I(x^2)))
  show(paste0("squared term F, ", name), a$F[2])
  show(paste0("squared term df, ", name), paste(a$Df[2], a$Res.Df[2]))
  show(paste0("squared term p, ", name), a[["Pr(>F)"]][2])
  e2 <- resid(line)^2
  bp <- length(y) * summary(lm(e2 ~ x))$r.squared
  show(paste0("Breusch-Pagan (Koenker) statistic, ", name), bp)
  show(paste0("Breusch-Pagan (Koenker) p, ", name), pchisq(bp, df = 1, lower.tail = FALSE))
}
one_way("mpg", "wt")
one_way("wt", "mpg")
fit <- lm(mpg ~ wt, data = d)
show("intercept, mpg ~ wt", coef(fit)[1])
show("slope, mpg ~ wt", coef(fit)[2])
e <- resid(fit)
lag <- cor.test(e[-length(e)], e[-1])
show("lag-1 correlation of the residuals, mpg ~ wt", lag$estimate)
show("lag-1 correlation of the residuals p, mpg ~ wt", lag$p.value)
