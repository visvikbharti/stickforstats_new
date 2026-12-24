# What edgeR, DESeq2 and limma answer for the fixture when they are called directly, with the
# formulas and the names written out as their guides write them. The tests compare the runner
# with these answers, gene by gene.
#
#     Rscript --vanilla direct_calls.R FIXTURE_FOLDER OUTPUT_FOLDER
#
# One file for every engine and design: OUTPUT_FOLDER/<engine>_<design>.csv, and
# OUTPUT_FOLDER/numbers.csv with the common dispersion or the consensus correlation of each.
# The script knows the fixture: its two conditions are control and treated.

suppressPackageStartupMessages({
  library(edgeR)
  library(limma)
  library(DESeq2)
})

arguments <- commandArgs(trailingOnly = TRUE)
counts <- as.matrix(read.csv(file.path(arguments[1], "counts.csv"), row.names = 1, check.names = FALSE))
sheet <- read.csv(file.path(arguments[1], "samples.csv"))
stopifnot(identical(colnames(counts), sheet$sample))

condition <- factor(sheet$condition, levels = c("control", "treated"))
subject <- factor(sheet$subject)
numbers <- data.frame()

save <- function(engine, design, table, what = NA, number = NA) {
  write.csv(table, file.path(arguments[2], sprintf("%s_%s.csv", engine, design)), row.names = FALSE, quote = FALSE, na = "")
  numbers <<- rbind(numbers, data.frame(engine = engine, design = design, what = what, number = number))
}

filtered <- function(model) {
  y <- DGEList(counts)
  y <- y[filterByExpr(y, model), , keep.lib.sizes = FALSE]
  calcNormFactors(y)
}

for (design in c("independent", "paired")) {
  model <- if (design == "paired") model.matrix(~ subject + condition) else model.matrix(~ condition)
  y <- filtered(model)

  d <- estimateDisp(y, model, robust = TRUE)
  fit <- glmQLFit(d, model, robust = TRUE)
  t <- topTags(glmQLFTest(fit, coef = "conditiontreated"), n = Inf, sort.by = "none")$table
  save("edger_ql", design, data.frame(gene = rownames(t), log2_fold_change = t$logFC, statistic = t$F,
                                      p_value = t$PValue, adjusted_p_value = t$FDR, mean = t$logCPM),
       "dispersion", d$common.dispersion)

  v <- voom(y, model)
  t <- topTable(eBayes(lmFit(v, model)), coef = "conditiontreated", number = Inf, sort.by = "none")
  save("limma_voom", design, data.frame(gene = rownames(t), log2_fold_change = t$logFC, statistic = t$t,
                                        p_value = t$P.Value, adjusted_p_value = t$adj.P.Val, mean = t$AveExpr))

  dds <- DESeqDataSetFromMatrix(y$counts, data.frame(subject = subject, condition = condition),
                                design = if (design == "paired") ~ subject + condition else ~ condition)
  dds <- DESeq(dds, quiet = TRUE)
  r <- results(dds, contrast = c("condition", "treated", "control"), independentFiltering = FALSE)
  save("deseq2", design, data.frame(gene = rownames(r), log2_fold_change = r$log2FoldChange, statistic = r$stat,
                                    p_value = r$pvalue, adjusted_p_value = r$padj, mean = r$baseMean),
       "dispersion", median(dispersions(dds), na.rm = TRUE))
}

# The random block, as section 18.1.9 (Linear modeling) of the user's guide of limma does it for
# RNA-seq, in the guide revised on 22 April 2023.
model <- model.matrix(~ condition)
y <- filtered(model)
v <- voom(y, model)
corfit <- duplicateCorrelation(v, model, block = subject)
v <- voom(y, model, block = subject, correlation = corfit$consensus.correlation)
corfit <- duplicateCorrelation(v, model, block = subject)
fit <- eBayes(lmFit(v, model, block = subject, correlation = corfit$consensus.correlation))
t <- topTable(fit, coef = "conditiontreated", number = Inf, sort.by = "none")
save("limma_voom", "random_block", data.frame(gene = rownames(t), log2_fold_change = t$logFC, statistic = t$t,
                                              p_value = t$P.Value, adjusted_p_value = t$adj.P.Val, mean = t$AveExpr),
     "consensus_correlation", corfit$consensus.correlation)

write.csv(numbers, file.path(arguments[2], "numbers.csv"), row.names = FALSE, quote = FALSE, na = "")
