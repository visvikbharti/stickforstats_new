# What edgeR, DESeq2 and limma answer (1) to a design that cannot be estimated, and (2) to counts of paired samples
# whose sheet does not say that two samples come from one patient. Run in the image of the count models.
suppressPackageStartupMessages({library(edgeR); library(DESeq2); library(limma)})
cat(R.version.string, "; edgeR ", as.character(packageVersion("edgeR")), "; DESeq2 ", as.character(packageVersion("DESeq2")),
    "; limma ", as.character(packageVersion("limma")), "\n", sep = "")
set.seed(20261218)
genes <- 300
say <- function(name, expr) {
  heard <- character(0)
  out <- tryCatch(withCallingHandlers({ force(expr); "no error" },
                                      warning = function(w) { heard <<- c(heard, conditionMessage(w)); invokeRestart("muffleWarning") }),
                  error = function(e) paste0("ERROR: ", conditionMessage(e)))
  cat(name, ": ", gsub("\n", " ", out), "\n", sep = "")
  for (w in unique(heard)) cat(name, ": WARNING: ", gsub("\n", " ", w), "\n", sep = "")
}

cat("\n== (1) a design that cannot be estimated: four subjects with two samples each, and every subject under one condition only; design ~ subject + condition\n")
counts <- matrix(rnbinom(genes * 8, mu = 100, size = 5), ncol = 8, dimnames = list(paste0("g", 1:genes), paste0("s", 1:8)))
sheet <- data.frame(subject = factor(rep(paste0("p", 1:4), each = 2)), condition = factor(rep(c("a", "b"), each = 4)), row.names = colnames(counts))
design <- model.matrix(~ subject + condition, sheet)
cat("the design has ", ncol(design), " columns and rank ", qr(design)$rank, ", for ", nrow(design), " samples\n", sep = "")
y <- calcNormFactors(DGEList(counts))
say("edgeR, estimateDisp(y, design)", estimateDisp(y, design))
say("edgeR, glmQLFit(y, design, dispersion = 0.1)", glmQLFit(y, design, dispersion = 0.1))
say("DESeq2, DESeqDataSetFromMatrix(counts, sheet, ~ subject + condition)", DESeqDataSetFromMatrix(counts, sheet, ~ subject + condition))
say("limma, voom(y, design)", voom(y, design))
say("limma, lmFit(log2 counts per million, design)", {
  fit <- lmFit(cpm(y, log = TRUE), design)
  cat("limma, lmFit: columns whose coefficient is NA for every gene: ",
      paste(colnames(fit$coefficients)[colSums(!is.na(fit$coefficients)) == 0], collapse = ", "), "\n", sep = "")
})

cat("\n== (2) three patients, each with two samples (one under each condition); the sheet names the condition alone, design ~ condition\n")
patient <- rep(1:3, times = 2)
level <- matrix(rep(rgamma(genes * 3, shape = 2, rate = 0.02), times = 2), ncol = 6)      # each patient has a level of its own for each gene
paired <- matrix(rnbinom(genes * 6, mu = level, size = 20), ncol = 6, dimnames = list(paste0("g", 1:genes), paste0("s", 1:6)))
alone <- data.frame(condition = factor(rep(c("a", "b"), each = 3)), row.names = colnames(paired))
d2 <- model.matrix(~ condition, alone)
y2 <- calcNormFactors(DGEList(paired))
say("edgeR, estimateDisp and glmQLFit on ~ condition", { y2 <- estimateDisp(y2, d2); fit <- glmQLFit(y2, d2); glmQLFTest(fit, coef = 2) })
say("DESeq2, DESeq on ~ condition", suppressMessages(DESeq(DESeqDataSetFromMatrix(paired, alone, ~ condition), quiet = TRUE)))
say("limma, voom, lmFit and eBayes on ~ condition", eBayes(lmFit(voom(y2, d2), d2)))
cat("None of the three calls was given the patient, and none said anything about it.\n")
