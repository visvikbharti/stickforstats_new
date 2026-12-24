#!/usr/bin/env Rscript
# The analysis of one request to StickForStats, to be run outside the site.
#
#     Rscript --vanilla count_model_analysis.R [FOLDER]
#
# FOLDER (the folder it is run in, if none is named) holds two files:
#   counts.csv    A line of sample names, then a line for every gene: its name and its raw count
#                 in every sample.
#   samples.csv   The columns sample and condition, the column subject unless every sample is
#                 another subject, and the column batch if the analysis has one.
# The script writes results.csv, diagnostics.json and session_info.txt into FOLDER, and the three
# files that the model read into FOLDER/count_model_run. The two files may hold more samples than
# this analysis uses, and samples.csv more columns. What the runner refuses, the script refuses:
# it then writes refusal.json, with the sentence, and nothing else.
#
# This analysis: engine limma_voom; design random_block (the condition, with the subject as a random block);
# Metastasis against Primary_tumor; alpha 0.05; 91 samples.
#
# Everything from the next line to the line "This analysis" is the count-model runner of
# StickForStats, as the site runs it.

#!/usr/bin/env Rscript
# Count models for a table of RNA-seq counts: edgeR, DESeq2 or limma-voom, with a design that
# says which samples come from the same subject.
#
#     Rscript --vanilla count_model_runner.R INPUT_FOLDER [OUTPUT_FOLDER]
#
# INPUT_FOLDER holds three files.
#
#   counts.csv    A line of sample names, then a line for every gene: its name and its raw count
#                 in every sample.
#   samples.csv   The columns sample, condition and subject and, if there is one, batch. A line
#                 for every sample of counts.csv.
#   design.json   {"engine":   "edger_ql" | "deseq2" | "limma_voom",
#                  "design":   "independent" | "paired" | "random_block",
#                  "contrast": {"level": "treated", "against": "control"},
#                  "alpha":    0.05}
#
# The engines
#   edger_ql      DGEList, filterByExpr on the design, TMM, estimateDisp (robust), glmQLFit
#                 (robust), glmQLFTest of the condition.
#   deseq2        The genes that filterByExpr keeps on the design, DESeqDataSetFromMatrix with
#                 the same design, DESeq, results for the contrast. The adjusted p-values are
#                 over the genes kept: the independent filtering of results is off, because the
#                 genes are filtered already.
#   limma_voom    The same filter and TMM, then voom, lmFit and eBayes. With a random block:
#                 duplicateCorrelation, voom with the correlation, duplicateCorrelation again,
#                 and lmFit with the block, as the user's guide of limma does it (section
#                 18.1.9, Linear modeling, in the guide revised on 22 April 2023).
#
# The designs
#   independent   The condition, and the batch if there is one.
#   paired        The subject and the condition. Every subject gave every condition.
#   random_block  The condition, and the batch if there is one, with the subject as a random
#                 block. For limma_voom only.
#
# The log2 fold change is that of the contrast's "level" over its "against". Adjusted p-values
# are Benjamini-Hochberg.
#
# OUTPUT_FOLDER (INPUT_FOLDER if none is named) gets three files.
#
#   results.csv       gene, log2_fold_change, statistic, p_value, adjusted_p_value, mean: a line
#                     for every gene that was kept. diagnostics.json says what the statistic and
#                     the mean of the engine are.
#   diagnostics.json  The genes read and kept, the genes that came back without a p-value
#                     (DESeq2 gives none to a gene with an extreme count), the library sizes,
#                     the dispersion or the consensus correlation, and what the model held.
#   session_info.txt  The versions of R and of the packages.
#
# What is refused
#   The runner refuses, before any model is fitted, a table that is not whole numbers of zero or
#   more, a sample without reads, a condition with one sample, a design that cannot be
#   estimated, a paired design in which a subject lacks a condition, and a name that holds
#   anything but letters, digits, dots, dashes and underscores. It then writes refusal.json,
#   with the sentence, and nothing else, and ends with status 2. Status 0 is an analysis. Any other status is an error of R, whose
#   message is on the standard error.
#
# Nothing that the three files hold is ever run as code. The model formulas are the ones written
# in this file. The names of a request never become part of a formula, of a contrast or of a
# file name: conditions, subjects and batches are numbered before a model sees them.

options(warn = 1)

ENGINES <- c("edger_ql", "deseq2", "limma_voom")
DESIGNS <- c("independent", "paired", "random_block")
OUTPUTS <- c("results.csv", "diagnostics.json", "session_info.txt", "refusal.json")
A_NAME <- "^[A-Za-z0-9._-]+$"
A_NUMBER <- "^[0-9]+(\\.[0-9]*)?([eE][+-]?[0-9]+)?$"
STATISTIC <- c(edger_ql = "the quasi-likelihood F statistic of edgeR",
               deseq2 = "the Wald statistic of DESeq2",
               limma_voom = "the moderated t statistic of limma")
MEAN <- c(edger_ql = "the average log2 counts per million of edgeR",
          deseq2 = "the mean of the normalised counts of DESeq2",
          limma_voom = "the average log2 counts per million of voom")

output_folder <- NULL

refuse <- function(code, sentence) {
  writeLines(jsonlite::toJSON(list(refused = code, sentence = sentence), auto_unbox = TRUE, pretty = TRUE),
             file.path(output_folder, "refusal.json"))
  message("Refused: ", sentence)
  quit(save = "no", status = 2)
}

is_a_name <- function(x) grepl(A_NAME, x, useBytes = TRUE)

# ---------------------------------------------------------------------------------------------
# Reading. Every cell is read as text, and nothing is converted before it has been checked.
# ---------------------------------------------------------------------------------------------

# A table is read with tabs or with commas between its cells. As the site reads an upload: a tab in
# the line of names says that the cells of the table are parted by tabs, and a table without one
# is read with commas. So a count table that was uploaded with tabs is read by the exported
# script as it was read by the site.
the_separator_of <- function(path) {
  first <- readLines(path, n = 1, warn = FALSE)
  if (length(first) == 1 && grepl("\t", first, fixed = TRUE)) "\t" else ","
}

read_a_table <- function(folder, name) {
  path <- file.path(folder, name)
  if (!file.exists(path)) {
    refuse("missing_file", sprintf("%s is missing. The runner reads counts.csv, samples.csv and design.json.", name))
  }
  separator <- the_separator_of(path)
  cells <- count.fields(path, sep = separator, quote = "\"", comment.char = "")
  if (length(cells) < 2 || anyNA(cells) || any(cells != cells[1]) || cells[1] < 2) {
    refuse("not_a_table", sprintf(
      "%s is not a table: it needs a line of names and at least one more line, at least two cells in a line, and the same number of cells in every line.", name))
  }
  table <- read.csv(path, header = TRUE, sep = separator, check.names = FALSE, colClasses = "character", na.strings = character(0),
                    quote = "\"", comment.char = "", strip.white = TRUE, stringsAsFactors = FALSE)
  # A file saved by a spreadsheet may begin with a byte order mark, which is no part of a name.
  names(table)[1] <- sub("^\xef\xbb\xbf", "", names(table)[1], useBytes = TRUE)
  table
}

read_the_design <- function(folder) {
  path <- file.path(folder, "design.json")
  if (!file.exists(path)) {
    refuse("missing_file", "design.json is missing. The runner reads counts.csv, samples.csv and design.json.")
  }
  # parse_json reads its text as JSON and as nothing else. (fromJSON takes a text that is an
  # address, or the path of a file, and reads from there.)
  design <- tryCatch(jsonlite::parse_json(paste(readLines(path, warn = FALSE), collapse = "\n")), error = function(e) NULL)
  keys <- c("engine", "design", "contrast", "alpha")
  if (!setequal(names(design), keys) || length(design) != length(keys)) {
    refuse("design_not_understood", "design.json must be one object with the four keys engine, design, contrast and alpha, and no other.")
  }
  if (!is.character(design$engine) || !design$engine %in% ENGINES) {
    refuse("unknown_engine", "The engine must be edger_ql, deseq2 or limma_voom.")
  }
  if (!is.character(design$design) || !design$design %in% DESIGNS) {
    refuse("unknown_design", "The design must be independent, paired or random_block.")
  }
  if (design$design == "random_block" && design$engine != "limma_voom") {
    refuse("design_does_not_fit_the_engine",
           "A random block is fitted by limma_voom only. edger_ql and deseq2 fit the independent and the paired design.")
  }
  contrast <- design$contrast
  if (!setequal(names(contrast), c("level", "against")) || length(contrast) != 2 ||
      !is.character(contrast$level) || !is.character(contrast$against)) {
    refuse("contrast_not_understood", "The contrast must name two conditions: {\"level\": one, \"against\": the other}.")
  }
  alpha <- design$alpha
  if (!is.numeric(alpha) || alpha <= 0 || alpha >= 1) {
    refuse("alpha_out_of_range", "alpha must be one number above 0 and below 1.")
  }
  design
}

# ---------------------------------------------------------------------------------------------
# The checks. Each ends the run with a sentence, and all of them come before any model.
# ---------------------------------------------------------------------------------------------

check_the_names <- function(values, what) {
  bad <- which(!is_a_name(values))
  if (length(bad) > 0) {
    refuse("name_not_allowed", sprintf(
      "A name may hold letters (A to Z, a to z), digits, dots, dashes and underscores, and nothing else. %s does not: %s.",
      what(bad[1]), if (length(bad) == 1) "it is the only one" else sprintf("it is the first of %d", length(bad))))
  }
}

check_no_name_twice <- function(values, what) {
  twice <- values[duplicated(values)]
  if (length(twice) > 0) refuse("name_twice", sprintf("%s: %s.", what, twice[1]))
}

check_the_sheet <- function(sheet, samples_of_the_counts) {
  columns <- names(sheet)
  needed <- c("sample", "condition", "subject")
  if (!all(needed %in% columns) || !all(columns %in% c(needed, "batch")) || anyDuplicated(columns)) {
    refuse("columns_of_the_samples", "samples.csv must have the columns sample, condition and subject, may have the column batch, and no other.")
  }
  for (column in columns) {
    check_the_names(sheet[[column]], function(line) sprintf("The %s in line %d of samples.csv", column, line + 1))
  }
  check_no_name_twice(sheet$sample, "A sample occurs twice in samples.csv")
  only_counts <- setdiff(samples_of_the_counts, sheet$sample)
  only_sheet <- setdiff(sheet$sample, samples_of_the_counts)
  if (length(only_counts) > 0 || length(only_sheet) > 0) {
    refuse("samples_differ", sprintf(
      "counts.csv and samples.csv must name the same samples. %d of counts.csv are not in samples.csv, and %d of samples.csv are not in counts.csv.",
      length(only_counts), length(only_sheet)))
  }
}

check_the_counts <- function(cells, genes, samples) {
  # "1e+05" is how R itself writes 100000 into a file, so a count is read as a number and then
  # asked whether it is whole.
  written_as_a_number <- grepl(A_NUMBER, cells, useBytes = TRUE)
  values <- matrix(suppressWarnings(as.numeric(cells)), nrow(cells), ncol(cells))
  a_count <- written_as_a_number & values == floor(values) & values <= .Machine$integer.max
  bad <- which(!a_count, arr.ind = TRUE)
  if (nrow(bad) > 0) {
    first <- bad[order(bad[, "row"], bad[, "col"])[1], ]
    refuse("not_counts", sprintf(
      "counts.csv must hold whole numbers of zero or more, none above %d. %d of its %d cells do not; the first is gene %s in sample %s. A count model needs raw counts: counts per million, TPM, FPKM and logarithms are not counts.",
      .Machine$integer.max, nrow(bad), length(cells), genes[first["row"]], samples[first["col"]]))
  }
  empty <- which(colSums(values) == 0)
  if (length(empty) > 0) {
    refuse("sample_without_reads", sprintf(
      "Every sample needs reads, and %d of the %d samples have none: all their counts are 0. The first is sample %s.",
      length(empty), ncol(values), samples[empty[1]]))
  }
  storage.mode(values) <- "integer"
  dimnames(values) <- list(genes, samples)
  values
}

check_the_conditions <- function(sheet, contrast) {
  conditions <- unique(sheet$condition)
  if (contrast$level == contrast$against || !all(c(contrast$level, contrast$against) %in% conditions)) {
    refuse("contrast_not_in_the_samples", "The contrast needs two different conditions of samples.csv, one as \"level\" and one as \"against\".")
  }
  size <- table(sheet$condition)
  if (any(size < 2)) {
    refuse("condition_with_one_sample", sprintf(
      "Every condition needs at least two samples, and the condition %s has one.", names(size)[size < 2][1]))
  }
}

full_rank <- function(model) qr(model)$rank == ncol(model)

check_the_design <- function(design, frame, model, subjects) {
  cannot <- function(why) refuse("design_cannot_be_estimated", paste("The design cannot be estimated:", why))
  if (!is.null(frame$batch) && !full_rank(model.matrix(~ batch + condition, frame))) {
    cannot("the condition is confounded with the batch, so a difference between the conditions cannot be told from a difference between the batches.")
  }
  if (design == "paired" && !full_rank(model)) {
    cannot("the condition is confounded with the subject. With the samples as they are, a difference between the conditions cannot be told from a difference between the subjects.")
  }
  if (nrow(model) - ncol(model) < 1) {
    cannot("it has as many coefficients as there are samples, so nothing is left from which to estimate the variation between samples.")
  }
  if (design == "random_block" && max(table(frame$subject)) < 2) {
    cannot("no subject has more than one sample, so there is no correlation within a subject to estimate. That is the independent design.")
  }
  if (design == "paired") {
    gave <- table(frame$subject, frame$condition) > 0
    lacking <- which(rowSums(gave) < ncol(gave))
    if (length(lacking) > 0) {
      refuse("subject_lacks_a_condition", sprintf(
        "The paired design needs every condition from every subject. %d of the %d subjects lack one; the first is subject %s. The design random_block of limma_voom takes subjects that gave unequal sets of samples.",
        length(lacking), nrow(gave), subjects[lacking[1]]))
    }
  }
}

# ---------------------------------------------------------------------------------------------
# The model. Conditions, subjects and batches are numbered, the contrast's "against" first and
# its "level" second, so the coefficient of the contrast is always the one named conditionc2.
# ---------------------------------------------------------------------------------------------

numbered <- function(values, prefix, first = character(0)) {
  order_of_levels <- c(first, setdiff(unique(values), first))
  factor(match(values, order_of_levels), levels = seq_along(order_of_levels), labels = paste0(prefix, seq_along(order_of_levels)))
}

the_frame <- function(sheet, contrast) {
  frame <- data.frame(row.names = sheet$sample,
                      condition = numbered(sheet$condition, "c", c(contrast$against, contrast$level)),
                      subject = numbered(sheet$subject, "s"))
  if (!is.null(sheet$batch)) frame$batch <- numbered(sheet$batch, "b")
  frame
}

the_formula <- function(design, has_batch) {
  if (design == "paired") return(~ subject + condition)
  if (has_batch) return(~ batch + condition)
  ~ condition
}

COEFFICIENT <- "conditionc2"

kept_and_normalised <- function(counts, model) {
  y <- edgeR::DGEList(counts = counts)
  keep <- edgeR::filterByExpr(y, model)
  if (!any(keep)) {
    refuse("no_gene_kept", sprintf("No gene has enough reads to be tested: filterByExpr of edgeR kept none of the %d genes.", nrow(counts)))
  }
  y <- y[keep, , keep.lib.sizes = FALSE]
  edgeR::calcNormFactors(y, method = "TMM")
}

run_edger_ql <- function(y, model) {
  y <- edgeR::estimateDisp(y, model, robust = TRUE)
  fit <- edgeR::glmQLFit(y, model, robust = TRUE)
  test <- edgeR::glmQLFTest(fit, coef = COEFFICIENT)
  table <- edgeR::topTags(test, n = Inf, adjust.method = "BH", sort.by = "none")$table
  list(results = data.frame(gene = rownames(table), log2_fold_change = table$logFC, statistic = table$F,
                            p_value = table$PValue, adjusted_p_value = table$FDR, mean = table$logCPM),
       dispersion = list(what = "the common dispersion of edgeR", value = y$common.dispersion))
}

run_deseq2 <- function(y, frame, formula) {
  data <- DESeq2::DESeqDataSetFromMatrix(countData = y$counts, colData = frame, design = formula)
  data <- DESeq2::DESeq(data, quiet = TRUE)
  table <- DESeq2::results(data, contrast = c("condition", "c2", "c1"), independentFiltering = FALSE, pAdjustMethod = "BH")
  list(results = data.frame(gene = rownames(table), log2_fold_change = table$log2FoldChange, statistic = table$stat,
                            p_value = table$pvalue, adjusted_p_value = table$padj, mean = table$baseMean),
       dispersion = list(what = "the median of the dispersions that DESeq2 gives the genes",
                         value = stats::median(DESeq2::dispersions(data), na.rm = TRUE)))
}

run_limma_voom <- function(y, model, block = NULL) {
  correlation <- NULL
  v <- limma::voom(y, model)
  if (is.null(block)) {
    fit <- limma::lmFit(v, model)
  } else {
    correlation <- limma::duplicateCorrelation(v, model, block = block)$consensus.correlation
    v <- limma::voom(y, model, block = block, correlation = correlation)
    correlation <- limma::duplicateCorrelation(v, model, block = block)$consensus.correlation
    fit <- limma::lmFit(v, model, block = block, correlation = correlation)
  }
  table <- limma::topTable(limma::eBayes(fit), coef = COEFFICIENT, number = Inf, adjust.method = "BH", sort.by = "none")
  list(results = data.frame(gene = rownames(table), log2_fold_change = table$logFC, statistic = table$t,
                            p_value = table$P.Value, adjusted_p_value = table$adj.P.Val, mean = table$AveExpr),
       consensus_correlation = correlation)
}

# ---------------------------------------------------------------------------------------------

main <- function(arguments) {
  if (!length(arguments) %in% 1:2) {
    message("usage: Rscript --vanilla count_model_runner.R INPUT_FOLDER [OUTPUT_FOLDER]")
    quit(save = "no", status = 1)
  }
  input_folder <- arguments[1]
  if (!dir.exists(input_folder)) {
    message("INPUT_FOLDER is not a folder.")
    quit(save = "no", status = 1)
  }
  output_folder <<- arguments[length(arguments)]
  dir.create(output_folder, recursive = TRUE, showWarnings = FALSE)
  unlink(file.path(output_folder, OUTPUTS))

  design <- read_the_design(input_folder)
  counts_as_read <- read_a_table(input_folder, "counts.csv")
  sheet <- read_a_table(input_folder, "samples.csv")

  genes <- counts_as_read[[1]]
  samples <- names(counts_as_read)[-1]
  check_the_names(genes, function(line) sprintf("The name of the gene in line %d of counts.csv", line + 1))
  check_the_names(samples, function(column) sprintf("The name of the sample in column %d of counts.csv", column + 1))
  check_the_names(c(design$contrast$level, design$contrast$against), function(i) "A condition of the contrast in design.json")
  check_no_name_twice(genes, "A gene occurs twice in counts.csv")
  check_no_name_twice(samples, "A sample occurs twice in counts.csv")
  check_the_sheet(sheet, samples)

  counts <- check_the_counts(as.matrix(counts_as_read[-1]), genes, samples)
  sheet <- sheet[match(samples, sheet$sample), , drop = FALSE]
  check_the_conditions(sheet, design$contrast)

  frame <- the_frame(sheet, design$contrast)
  formula <- the_formula(design$design, !is.null(frame$batch))
  model <- model.matrix(formula, frame)
  check_the_design(design$design, frame, model, unique(sheet$subject))

  y <- kept_and_normalised(counts, model)
  answer <- switch(design$engine,
                   edger_ql = run_edger_ql(y, model),
                   deseq2 = run_deseq2(y, frame, formula),
                   limma_voom = run_limma_voom(y, model, if (design$design == "random_block") frame$subject))
  results <- answer$results

  notes <- character(0)
  repeated <- sum(table(frame$subject) > 1)
  if (design$design == "independent" && repeated > 0) {
    notes <- c(notes, sprintf(
      "The independent design was fitted although %d of the %d subjects gave more than one sample. It treats their samples as unrelated.",
      repeated, nlevels(frame$subject)))
  }
  if (design$design == "paired" && !is.null(frame$batch)) {
    notes <- c(notes, "samples.csv names a batch, and the paired design does not hold it: its terms are the subject and the condition.")
  }

  write.csv(results, file.path(output_folder, "results.csv"), row.names = FALSE, quote = FALSE, na = "")
  jsonlite::write_json(list(
    engine = design$engine,
    design = design$design,
    terms = as.list(attr(terms(formula), "term.labels")),
    random_block = if (design$design == "random_block") "subject",
    contrast = design$contrast,
    alpha = design$alpha,
    samples = nrow(frame),
    subjects = nlevels(frame$subject),
    samples_of_each_condition = as.list(table(sheet$condition)),
    genes_read = nrow(counts),
    genes_kept = nrow(results),
    genes_with_a_p_value = sum(!is.na(results$p_value)),
    genes_without_a_p_value = sum(is.na(results$p_value)),
    genes_called = sum(results$adjusted_p_value < design$alpha, na.rm = TRUE),
    library_sizes = as.list(colSums(counts)),
    dispersion = answer$dispersion,
    consensus_correlation = answer$consensus_correlation,
    statistic = STATISTIC[[design$engine]],
    mean = MEAN[[design$engine]],
    notes = as.list(notes)
  ), file.path(output_folder, "diagnostics.json"), auto_unbox = TRUE, digits = NA, null = "null", pretty = TRUE)
  used <- Filter(isNamespaceLoaded, c("edgeR", "limma", "DESeq2"))
  writeLines(c(sprintf("The engine %s, run by count_model_runner.R.", design$engine),
               R.version.string,
               sprintf("%s %s", used, vapply(used, function(package) as.character(utils::packageVersion(package)), "")),
               "",
               capture.output(print(utils::sessionInfo()))),
             file.path(output_folder, "session_info.txt"))
}

# ---------------------------------------------------------------------------------------------
# This analysis.
# ---------------------------------------------------------------------------------------------

DESIGN <- '{"engine": "limma_voom", "design": "random_block", "contrast": {"level": "Metastasis", "against": "Primary_tumor"}, "alpha": 0.05}'
SAMPLES <- c("T1", "T3", "T5", "T6", "T18", "T21", "T31", "T10", "T11", "T15", "T29", "T30", "T22", "T83", "T26", "T16", "T28", "T24", "T17", "T23", "T25", "T34", "T35", "T36", "T37", "T38", "T52", "T45", "T73", "T39", "T57", "T44", "T43", "T40", "T42", "T46", "T49", "T65", "T63", "T48", "T74", "T75", "T53", "T66", "T55", "T67", "T110", "T103", "T58", "T56", "T54", "T59", "T62", "T70", "T60", "T64", "T72", "T61", "T88", "T114", "T68", "T71", "T2", "T104", "T105", "T108", "T94", "T96", "T111", "T112", "T76", "T7", "T8", "T77", "T92", "T100", "T117", "T79", "T89", "T115", "T80", "T113", "T82", "T118", "T97", "T87", "T14", "T116", "T102", "T109", "T85")
COLUMNS <- c("sample", "condition", "subject")
EVERY_SAMPLE_IS_ANOTHER_SUBJECT <- FALSE

this_analysis <- function(folder) {
  output_folder <<- folder
  unlink(file.path(folder, OUTPUTS))
  counts <- read_a_table(folder, "counts.csv")
  sheet <- read_a_table(folder, "samples.csv")
  needed <- if (EVERY_SAMPLE_IS_ANOTHER_SUBJECT) setdiff(COLUMNS, "subject") else COLUMNS
  if (!all(needed %in% names(sheet))) {
    refuse("columns_of_the_samples", sprintf("samples.csv must have the columns %s.", paste(needed, collapse = ", ")))
  }
  check_no_name_twice(names(counts)[-1], "A sample occurs twice in counts.csv")
  check_no_name_twice(sheet[["sample"]], "A sample occurs twice in samples.csv")
  absent <- c(sum(!SAMPLES %in% names(counts)[-1]), sum(!SAMPLES %in% sheet[["sample"]]))
  if (any(absent > 0)) {
    refuse("samples_differ", sprintf(
      "counts.csv and samples.csv must hold the %d samples of this analysis. %d of them are not in counts.csv, and %d are not in samples.csv.",
      length(SAMPLES), absent[1], absent[2]))
  }
  sheet <- sheet[match(SAMPLES, sheet[["sample"]]), , drop = FALSE]
  if (EVERY_SAMPLE_IS_ANOTHER_SUBJECT) sheet[["subject"]] <- sheet[["sample"]]
  run <- file.path(folder, "count_model_run")
  dir.create(run, showWarnings = FALSE)
  write.csv(counts[c(1, 1 + match(SAMPLES, names(counts)[-1]))], file.path(run, "counts.csv"), row.names = FALSE)
  write.csv(sheet[COLUMNS], file.path(run, "samples.csv"), row.names = FALSE)
  writeLines(DESIGN, file.path(run, "design.json"))
  main(c(run, folder))
}

arguments <- commandArgs(trailingOnly = TRUE)
this_analysis(if (length(arguments) > 0) arguments[1] else ".")
