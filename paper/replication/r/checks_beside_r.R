# Every check that Guardian computes from the values, computed in base R (part 0.5 of the block of 23 Dec 2026).
#
#   cd paper/replication && Rscript r/checks_beside_r.R > r/checks_beside_r.out.tsv
#
# One line for each line of paper/replication/checks_beside_r.py: the procedure, the check, the statistic and the
# p-value as base R 4.4.1 computes them, and how. The datasets are R's own (package datasets); the 40 scores of
# Case Study 1 are read from data/case_study_1_scores.csv; the table of counts is typed here as it is there.
# A check that base R has no function for is computed from its definition:
#   Brown-Forsythe: the one-way analysis of variance of the absolute distances from the group medians;
#   Grubbs: the value farthest from the mean, divided by the standard deviation; its p-value is that of the same
#     value as a deleted residual (its distance from the mean of the others, in standard errors estimated without
#     it), on n - 2 degrees of freedom, two-sided, times the number of values, at most 1; over several samples the
#     smallest such p-value times the number of samples, at most 1;
#   Breusch-Pagan (Koenker's form): the number of rows times the R-squared of the squared residuals regressed on
#     the predictors, against chi-square with one degree of freedom for each predictor;
#   the median-centred Kolmogorov-Smirnov test: the statistic of ks.test on the two samples, each less its own
#     median, with the p-value from the exact distribution of the statistic for samples without ties (psmirnov);
#     for more than two samples the pair with the largest statistic. Where centred values are tied, ks.test of
#     R 4.4.1 gives another exact p-value, which counts the ties: that line is printed too, marked as a
#     difference of method.
# The Anderson-Darling statistic (Guardian's normality check above 5,000 values) is left out.
options(warn = -1)
fmt <- function(v) if (is.null(v) || is.na(v)) "-" else format(unname(v), digits = 10, scientific = NA)
cat("procedure", "check", "statistic", "p", "how", sep = "\t"); cat("\n")
line <- function(procedure, check, statistic, p, how) {
  cat(procedure, check, fmt(statistic), fmt(p), how, sep = "\t"); cat("\n")
}

shapiro_smallest <- function(samples) {
  tests <- lapply(samples, shapiro.test)
  i <- which.min(sapply(tests, function(t) t$p.value))
  c(tests[[i]]$statistic, tests[[i]]$p.value)
}
brown_forsythe <- function(samples) {
  group <- factor(rep(seq_along(samples), lengths(samples)))
  distance <- unlist(lapply(samples, function(x) abs(x - median(x))))
  a <- anova(lm(distance ~ group))
  c(a[["F value"]][1], a[["Pr(>F)"]][1])
}
grubbs <- function(x) {
  n <- length(x)
  i <- which.max(abs(x - mean(x)))
  deleted <- abs(x[i] - mean(x[-i])) / (sd(x[-i]) * sqrt(1 + 1 / (n - 1)))
  c(abs(x[i] - mean(x)) / sd(x), min(1, 2 * n * pt(-deleted, n - 2)))
}
far_value <- function(samples) {
  each <- lapply(samples, grubbs)
  distance <- sapply(each, function(v) v[1]); p <- sapply(each, function(v) v[2])
  i <- order(p, distance)[1]
  c(distance[i], min(1, p[i] * length(samples)))
}
shapes <- function(samples) {
  best <- c(-1, NA)
  for (i in seq_along(samples)) for (j in seq_along(samples)) if (i < j) {
    t <- ks.test(samples[[i]] - median(samples[[i]]), samples[[j]] - median(samples[[j]]))
    sizes <- c(length(samples[[i]]), length(samples[[j]]))
    if (t$statistic > best[1]) best <- c(t$statistic, psmirnov(t$statistic, sizes = sizes, lower.tail = FALSE), t$p.value)
  }
  best
}
shapes_lines <- function(procedure, samples, how) {
  v <- shapes(samples)
  line(procedure, "similar_shapes", v[1], v[2], paste0(how, "; the p-value from the exact distribution of the statistic for samples without ties (psmirnov)"))
  if (abs(v[2] - v[3]) > 1e-6 * v[2])
    line(procedure, "similar_shapes [a difference of method]", v[1], v[3],
         "ks.test of R 4.4.1, whose exact p-value counts the ties among the centred values; Guardian's does not")
}
squared_terms <- function(y, predictors) {
  line_fit <- lm(y ~ ., data = predictors)
  with_squares <- cbind(predictors, setNames(as.data.frame(predictors^2), paste0(names(predictors), "_squared")))
  a <- anova(line_fit, lm(y ~ ., data = with_squares))
  c(a$F[2], a[["Pr(>F)"]][2])
}
breusch_pagan <- function(y, predictors) {
  e2 <- resid(lm(y ~ ., data = predictors))^2
  statistic <- length(y) * summary(lm(e2 ~ ., data = predictors))$r.squared
  c(statistic, pchisq(statistic, df = ncol(predictors), lower.tail = FALSE))
}
lag_1 <- function(e) {
  t <- cor.test(e[-length(e)], e[-1])
  c(t$estimate, t$p.value)
}

tooth <- datasets::ToothGrowth
oj <- tooth$len[tooth$supp == "OJ"]; vc <- tooth$len[tooth$supp == "VC"]
for (procedure in c("welch_t", "independent_t")) {
  v <- shapiro_smallest(list(oj, vc)); line(procedure, "normality", v[1], v[2], "shapiro.test, the group with the smaller p")
  v <- brown_forsythe(list(oj, vc)); line(procedure, "equal_variance", v[1], v[2], "anova(lm(|x - median| ~ group))")
  v <- far_value(list(oj, vc)); line(procedure, "outliers", v[1], v[2], "from the definition")
}
line("mann_whitney_u", "rank_resolution", 2 / choose(length(oj) + length(vc), length(oj)), NA, "2 / choose(n1 + n2, n1)")
shapes_lines("mann_whitney_u", list(oj, vc), "the Kolmogorov-Smirnov statistic of the median-centred samples")

sleep <- datasets::sleep
first <- sleep$extra[sleep$group == "1"]; second <- sleep$extra[sleep$group == "2"]
d <- first - second
v <- shapiro.test(d); line("paired_t", "normality_of_differences", v$statistic, v$p.value, "shapiro.test on the differences")
v <- far_value(list(d)); line("paired_t", "outliers_of_differences", v[1], v[2], "from the definition")
for (procedure in c("wilcoxon_signed_rank", "sign_test")) line(procedure, "rank_resolution", 2 / 2^sum(d != 0), NA, "2 / 2^(number of differences that are not zero)")

mtcars <- datasets::mtcars
v <- shapiro.test(mtcars$mpg); line("one_sample_t", "normality", v$statistic, v$p.value, "shapiro.test")
v <- far_value(list(mtcars$mpg)); line("one_sample_t", "outliers", v[1], v[2], "from the definition")

plant <- datasets::PlantGrowth
plants <- split(plant$weight, plant$group)[c("ctrl", "trt1", "trt2")]
for (procedure in c("welch_anova", "one_way_anova")) {
  v <- shapiro_smallest(plants); line(procedure, "normality", v[1], v[2], "shapiro.test, the group with the smallest p")
  v <- brown_forsythe(plants); line(procedure, "equal_variance", v[1], v[2], "anova(lm(|x - median| ~ group))")
  v <- far_value(plants); line(procedure, "outliers", v[1], v[2], "from the definition")
}
shapes_lines("kruskal_wallis", plants, "the Kolmogorov-Smirnov statistic of the median-centred samples, the pair with the largest statistic")

scores <- read.csv("data/case_study_1_scores.csv")
modalities <- setdiff(names(scores), "variant")
long <- data.frame(score = unlist(scores[modalities]), variant = factor(rep(scores$variant, length(modalities))),
                   modality = factor(rep(modalities, each = nrow(scores))))
fit <- lm(score ~ variant + modality, data = long)
e <- resid(fit)
v <- shapiro.test(e); line("repeated_measures_anova", "normality_of_residuals", v$statistic, v$p.value, "shapiro.test(resid(lm(score ~ variant + modality)))")
i <- which.max(abs(e)); df <- fit$df.residual
line("repeated_measures_anova", "outliers_of_residuals", abs(e[i]) / sqrt(sum(e^2) / df),
     min(1, 2 * length(e) * pt(-abs(rstudent(fit)[i]), df - 1)), "rstudent of the residual farthest from zero, times the number of residuals")

two_variables <- function(procedure, a, b) {
  v <- shapiro_smallest(list(a, b)); line(procedure, "normality", v[1], v[2], "shapiro.test, the variable with the smaller p")
  one <- squared_terms(a, data.frame(x = b)); other <- squared_terms(b, data.frame(x = a))
  v <- if (one[2] <= other[2]) one else other
  line(procedure, "linearity", v[1], min(1, 2 * v[2]), "anova of the fit with and without a squared term, each variable on the other; the smaller p, doubled")
  v <- far_value(list(a, b)); line(procedure, "outliers", v[1], v[2], "from the definition")
}
two_variables("pearson", mtcars$mpg, mtcars$wt)
two_variables("pearson (columns in the other order)", mtcars$wt, mtcars$mpg)

table_of_counts <- matrix(c(12, 5, 7, 9, 14, 6), nrow = 2, byrow = TRUE)
line("chi_square_independence", "expected_frequencies", min(chisq.test(table_of_counts)$expected), NA, "the smallest expected count of chisq.test")

regression <- function(procedure, y, predictors) {
  v <- squared_terms(y, predictors); line(procedure, "linearity", v[1], v[2], "anova of the fit with and without the squared predictors")
  v <- breusch_pagan(y, predictors); line(procedure, "homoscedasticity", v[1], v[2], "from the definition (Koenker's form)")
  e <- resid(lm(y ~ ., data = predictors))
  v <- shapiro.test(e); line(procedure, "residual_normality", v$statistic, v$p.value, "shapiro.test(resid(lm(...)))")
  v <- lag_1(e); line(procedure, "serial_independence", v[1], v[2], "cor.test of each residual with the one before it")
}
regression("linear_regression", mtcars$mpg, data.frame(wt = mtcars$wt))
regression("linear_regression (two predictors)", mtcars$mpg, data.frame(wt = mtcars$wt, hp = mtcars$hp))
cat("# ", R.version.string, "\n", sep = "")
